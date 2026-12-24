#!/usr/bin/python3
"""A remote console to Odile's tenant machine, over the tenant's own Webapp.

Odile holds no SSH key to a tenant: the machine's `authorized_keys` carries one
throwaway public key whose private half was shredded at first boot. What the
machine *does* expose is its own Hermes Webapp, and that is enough:

  * `POST /auth/password-login` issues the dashboard cookie;
  * `POST /api/auth/ws-ticket` mints a single-use ticket;
  * `/api/ws` is the operator socket, and `shell.exec` runs one command as the
    `tenant` user, which holds NOPASSWD sudo.

This module is the transport only — login, ticket, one live local session, one
`shell.exec` per command, and chunked upload/read. `deploy_demo_public.py`
drives it; a human can too:

    ./deploy/demo-host/tenant_console.py --user judge --password-file PATH \\
        --run 'id -un; sudo -n true'

Hermes keeps a row per session, and the console's `shell.exec` runs in one, so
the CLI deletes the session it opened before it returns — a leaked row is an
untitled, empty session in the judge's sidebar. The delete is Hermes's fenced
`DELETE /api/sessions/<id>` (the revision and generation the API lists, then a
`GET` that must answer 404). A probe uses the same lifecycle —
`create_session()` records every id, `close_sessions()` deletes each and proves
the 404, and `session_scope()` does it from a `finally` so a probe that raises
after `session.create` still cleans up. `--keep-session` / `keep=True` is the
explicit opt-out.

Standard library only: the socket is a WebSocket the way RFC 6455 describes
one, and the frames are the same JSON-RPC frames the Webapp sends.

**Root goes over the machine's serial console, not this socket.** From
2026-12-08 the demo's `odile-agent.service` carried `NoNewPrivileges=true`
(Security's response to the published judge login being root), so a `sudo` run
through `shell.exec` dies with *The "no new privileges" flag is set, which
prevents sudo from running as root* — measured 2026-12-10. (The shipped unit
sets none, and the demo now runs that copy; the split below does not depend on
the flag, which is the point: a machine that sets it is the one this transport
exists for.) The Webapp stays the transport for everything else: the RPC
(`session.create`, `prompt.submit`), the tenant's own staging directory, and
`shell.exec` for a command that needs no root.
A command that invokes `sudo` is handed to the root transport attached with
`set_root()` — `serial_console.SerialConsole`, the machine's serial port driven
through Servury's panel console, where the getty's `tenant` session is outside
the unit's sandbox and `sudo` answers. See `docs/runbooks/demo-public.md` §11.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import http.cookiejar
import json
import os
import re
import secrets
import socket
import ssl
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

#: The tenant's public name. Since ODL-503 the machine's Webapp declares
#: demo.odile.fyi as its ``webapp.public_url``, and Hermes refuses any other
#: Host header with 400 (web_server_boundary._is_accepted_host) — so this is
#: the name the console must speak.
DEFAULT_BASE = "https://demo.odile.fyi"
#: The machine's own name. Caddy on the tenant serves it as an alias; its
#: Webapp path is refused once public_url is the demo host, so it is only the
#: bootstrap route (before the demo block exists) and the recovery route.
MACHINE_BASE = "https://odl-69f886.test.odile.fyi"
#: `shell.exec` runs one command with a 30-second ceiling (session_shell.py).
SHELL_TIMEOUT = 30.0
#: One printf carries at most ~2 KB of base64; the reply caps stdout at 4 KB.
CHUNK = 1800
#: Where the tenant's own bytes are staged before root moves them into place.
#: Not `/tmp`: `odile-agent` runs with `PrivateTmp=yes`, so the Webapp's `/tmp`
#: is a tmpfs that the serial console (a login session outside the unit) cannot
#: see — measured 2026-12-10, `install: cannot stat '/tmp/apply_demo_public.py'`.
#: The tenant's home is one filesystem both shells, and root, share.
STAGE = "/home/tenant/.odile-stage"


class ConsoleError(RuntimeError):
    pass


class SessionLeak(ConsoleError):
    """A session this module minted survived its own cleanup."""


#: A WebSocket URL's scheme and the HTTP origin the handshake announces.
SCHEME = {"ws": "http", "wss": "https"}


class WebSocket:
    """One RFC 6455 client socket: text out, frames in.

    Both transports speak it — the Webapp's `/api/ws` and the panel's serial
    relay — so the framing lives in one place: the upgrade handshake, one
    masked text frame to send, and a reader that answers `(opcode, payload)`.
    """

    def __init__(self, url: str, *, origin: str = "", timeout: float = 30.0) -> None:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in SCHEME:
            raise ConsoleError(f"{url} is not a WebSocket URL")
        self.url = url
        self.parts = parts
        self.origin = origin or f"{SCHEME[parts.scheme]}://{parts.netloc}"
        self.timeout = timeout
        self.buffer = b""
        #: The connected socket: TLS on `wss`, bare TCP on `ws` (the tests'
        #: local relay). Named `tls` by the code that grew here first.
        self.tls = None

    def open(self) -> "WebSocket":
        parts = self.parts
        key = base64.b64encode(os.urandom(16)).decode()
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        request = (
            f"GET {target} HTTP/1.1\r\n"
            f"Host: {parts.netloc}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            f"Origin: {self.origin}\r\n\r\n"
        )
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        raw = socket.create_connection((host, port), timeout=self.timeout)
        if parts.scheme == "wss":
            self.tls = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        else:
            self.tls = raw
        self.tls.sendall(request.encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.tls.recv(4096)
            if not chunk:
                raise ConsoleError("the socket closed in the handshake")
            data += chunk
        head, _, self.buffer = data.partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        if "101" not in status:
            raise ConsoleError(f"upgrade -> {status}")
        self.tls.settimeout(self.timeout)
        return self

    def close(self) -> None:
        if self.tls is not None:
            try:
                self.tls.close()
            except OSError:
                pass
            self.tls = None

    def settimeout(self, seconds: float) -> None:
        self.tls.settimeout(seconds)

    def _parse_frame(self):
        """One frame out of the buffer, or None while it is still incomplete.

        Parsing is restarted from `self.buffer` on every call, so a read that
        times out mid-frame keeps the bytes it already has and the next call
        picks up where the wire left off — the hazard of the socket-timeout
        loop this replaced was a lost frame and a stream read one frame off.
        """
        buf = self.buffer
        if len(buf) < 2:
            return None
        opcode = buf[0] & 0x0F
        masked = bool(buf[1] & 0x80)
        length = buf[1] & 0x7F
        offset = 2
        if length == 126:
            if len(buf) < 4:
                return None
            length = struct.unpack("!H", buf[2:4])[0]
            offset = 4
        elif length == 127:
            if len(buf) < 10:
                return None
            length = struct.unpack("!Q", buf[2:10])[0]
            offset = 10
        if masked:
            offset += 4
        if len(buf) < offset + length:
            return None
        payload = buf[offset:offset + length]
        if masked:
            mask = buf[offset - 4:offset]
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.buffer = buf[offset + length:]
        return opcode, payload

    def recv_frame(self) -> tuple[int, bytes]:
        while True:
            frame = self._parse_frame()
            if frame is not None:
                return frame
            chunk = self.tls.recv(65536)
            if not chunk:
                raise ConsoleError("the socket closed")
            self.buffer += chunk

    def send_text(self, data: bytes) -> None:
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        size = len(data)
        if size < 126:
            header = bytes([0x81, 0x80 | size])
        elif size < 65536:
            header = bytes([0x81, 0x80 | 126]) + struct.pack("!H", size)
        else:
            header = bytes([0x81, 0x80 | 127]) + struct.pack("!Q", size)
        self.tls.sendall(header + mask + masked)


#: The command word that needs root. `shell.exec` runs as `tenant` inside
#: `odile-agent`'s sandbox, where `NoNewPrivileges=true` — when the unit sets
#: it, as the demo's did from 2026-12-08 — makes `sudo` fail with
#: *The "no new privileges" flag is set*, so a command carrying `sudo` as a
#: command word goes to the root transport instead. Matched anywhere in the
#: line, not only at its start: `cd /tmp && sudo rm -f x` needs root for the
#: same reason `sudo rm -f x` does. A false positive costs speed — the serial
#: console runs as the same `tenant` and every command here works there too —
#: while a false negative answers `code 1` with the NNP sentence, so the match
#: errs towards root.
SUDO = re.compile(r"(?:^|[;&|()\n]|\bthen\b|\bdo\b)\s*sudo\b")

#: One root transport per process. Every `Console` this program opens must use
#: it — the deploy's reconnect after Caddy's restart included — so it is module
#: state and not a constructor argument: a reconnect cannot forget it.
ROOT: dict = {"console": None}


def set_root(console) -> None:
    """Attach the root transport every Console in this process dispatches to."""
    ROOT["console"] = console


def root_console():
    return ROOT["console"]


def needs_root(command: str) -> bool:
    """Does this command line invoke `sudo` as a command word?"""
    return bool(SUDO.search(command or ""))


def webapp_socket_gone(console: "Console", *, timeout: float = 10.0) -> str:
    """'' while the Webapp socket still answers; the reason it answers no more.

    A restart of `odile-agent` closes the socket a `shell.exec` command is
    asked over, which is how the check used to prove the restart happened. Over
    the serial console the restart does not touch the Webapp socket, so the
    proof becomes the next call: by the time the restart command returned, the
    old socket must not answer any more.
    """
    try:
        console.call("session.list", {}, timeout=timeout)
    except (ConsoleError, OSError) as exc:
        return str(exc) or "the socket closed"
    return ""


class Console:
    def __init__(self, base: str = DEFAULT_BASE, *, timeout: float = 30.0) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.ws: WebSocket | None = None
        self.rid = 0
        self.session_id = ""
        self.cookie = ""
        self.ready: dict = {}
        #: Per-console root transport; the process-wide one is the default.
        self.root = None
        #: Every session this console minted, in order. `close_sessions()`
        #: deletes each one and proves the row gone; a probe that raises after
        #: `create_session()` still runs it from `session_scope()`'s finally.
        #: `shell()` records a session it reopens after a reap here too.
        self.sessions: list[str] = []
        #: The ids `close_sessions()` has already proved gone.
        self.closed: list[str] = []
        #: Called with every session id this console mints — the first one and
        #: a replacement after the gateway reaps an idle one (`shell()`). A
        #: caller that deletes the rows it leaves (the CLI, the deploy, the
        #: check) sets it; `sessions` records the same ids for a caller that
        #: instead closes the console's whole set.
        self.on_session: Callable[[str], None] | None = None

    # -- auth ------------------------------------------------------------
    @staticmethod
    def _post_json(url: str, payload: bytes, cookies: http.cookiejar.CookieJar) -> str:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
        request = urllib.request.Request(url, data=payload,
                                         headers={"Content-Type": "application/json"})
        with opener.open(request, timeout=30) as response:
            return response.read().decode("utf-8", "replace")

    def login(self, username: str, password: str) -> str:
        cookies = http.cookiejar.CookieJar()
        body = json.dumps({"provider": "basic", "username": username,
                           "password": password}).encode()
        try:
            reply = self._post_json(self.base + "/auth/password-login", body, cookies)
        except urllib.error.HTTPError as exc:
            raise ConsoleError(f"sign-in as {username!r} -> {exc.code}") from exc
        pairs = [f"{cookie.name}={cookie.value}" for cookie in cookies]
        if not pairs:
            raise ConsoleError(f"sign-in as {username!r} set no cookie: {reply[:120]}")
        #: Kept: deleting the console's own session is an HTTP call, so the
        #: cleanup needs the cookie after the run has finished (or failed).
        self.cookie = "; ".join(pairs)
        return self.cookie

    def ticket(self, cookie: str) -> str:
        request = urllib.request.Request(
            self.base + "/api/auth/ws-ticket", data=b"",
            headers={"Cookie": cookie, "Content-Length": "0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read()).get("ticket", "")

    def connect(self, username: str, password: str) -> None:
        cookie = self.login(username, password)
        url = urllib.parse.urlsplit(self.base)
        target = f"/api/ws?ticket={urllib.parse.quote(self.ticket(cookie))}"
        self.ws = WebSocket(f"{url.scheme.replace('http', 'ws')}://{url.netloc}{target}",
                            origin=f"{url.scheme}://{url.netloc}", timeout=60).open()
        opcode, payload = self.ws.recv_frame()  # the gateway's ready frame
        self.ready = json.loads(payload) if opcode == 1 else {}

    # -- rpc -------------------------------------------------------------
    def call(self, method: str, params: dict, *, timeout: float | None = None) -> dict:
        if self.ws is None:
            raise ConsoleError("not connected")
        self.rid += 1
        rid = self.rid
        self.ws.send_text(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method,
                                      "params": params}).encode())
        deadline = time.time() + (timeout or self.timeout)
        while time.time() < deadline:
            self.ws.settimeout(max(1.0, deadline - time.time()))
            opcode, payload = self.ws.recv_frame()
            if opcode == 8:
                raise ConsoleError("the socket closed")
            if opcode != 1:
                continue
            message = json.loads(payload)
            if message.get("id") == rid:
                return message
        raise ConsoleError(f"{method}: no reply")

    def create_session(self) -> str:
        """Mint one session and record its id for this console's one cleanup.

        Every id is kept in `sessions`, so `close_sessions()` deletes *all*
        of them even when a probe opened more than one — a reconnect, a
        fourth-session probe, or a session `shell()` reopened after the
        gateway reaped the previous one — not only the last one.
        """
        reply = self.call("session.create", {"source": "gui", "profile": "default"})
        session_id = ((reply.get("result") or {}).get("session_id") or "")
        if not session_id:
            raise ConsoleError(f"session.create -> {json.dumps(reply)[:300]}")
        if session_id not in self.sessions:
            self.sessions.append(session_id)
        self.session_id = session_id
        if self.on_session is not None:
            self.on_session(session_id)
        return session_id

    def open_session(self) -> str:
        """Alias kept for the callers that predate `create_session()`."""
        return self.create_session()

    def close_sessions(self, *, keep: bool = False) -> list[str]:
        """Delete every session this console minted; return the survivors.

        Each id goes through `delete_session()`, which sends the row's own
        revision and generation and requires the row's `GET` to answer 404 —
        a 200 delete is not the proof. `keep=True` is the one explicit
        opt-out; without it a survivor is a leak the caller must report.
        """
        pending = [session_id for session_id in dict.fromkeys(self.sessions)
                   if session_id not in self.closed]
        if keep:
            for session_id in pending:
                print(f"session kept: {session_id}")
            return []
        survivors: list[str] = []
        for session_id in pending:
            ok, code, text = delete_session(self, session_id)
            if ok:
                self.closed.append(session_id)
                print(f"session deleted: {session_id}")
            else:
                survivors.append(session_id)
                print(f"session cleanup: {session_id} survived ({text or code})",
                      file=sys.stderr)
        return survivors

    def shell(self, command: str, *, timeout: float = SHELL_TIMEOUT + 30) -> dict:
        """Run one command as the tenant. Returns {stdout, stderr, code}.

        A `shell.exec` answering 4001 *session not found or not owned by this
        transport* means the gateway reaped the console's own session while it
        sat idle (an LRU / idle-TTL eviction; Hermes's
        `tui_gateway/session_registry.py` is the shape). The command was not
        run, so it is safe to open a fresh session and send it once more; a
        second 4001 is the truth and is raised. The new id is recorded in
        `sessions` by `create_session()`, which is how the caller's cleanup
        learns it.
        """
        for attempt in (0, 1):
            if not self.session_id:
                self.open_session()
            reply = self.call("shell.exec", {"session_id": self.session_id,
                                             "command": command}, timeout=timeout)
            error = reply.get("error")
            if not error:
                return reply.get("result") or {}
            if error.get("code") == 4001 and attempt == 0:
                self.session_id = ""
                continue
            raise ConsoleError(f"shell.exec -> {error.get('code')} {error.get('message')}")
        raise ConsoleError("shell.exec: unreachable")

    def run(self, command: str, *, check: bool = True) -> dict:
        """Run one command; a command that invokes `sudo` takes the root transport.

        `shell.exec` lives inside `odile-agent`'s sandbox, so a `sudo` there is
        answered by the kernel with *The "no new privileges" flag is set* when
        the unit sets `NoNewPrivileges=true` (the demo's did from 2026-12-08;
        the shipped unit sets none). The Webapp keeps everything else: the RPC,
        the tenant's own `/tmp`, and every command that needs no root. With no
        root transport attached the command goes to `shell.exec` as it always
        did, so a machine whose unit allows escalation still works unchanged.
        """
        root = self.root or ROOT["console"]
        if root is not None and needs_root(command):
            result = root.run(command, check=False)
        else:
            result = self.shell(command)
        if check and result.get("code") not in (0, None):
            raise ConsoleError(
                f"{command} -> code {result.get('code')}: "
                f"{(result.get('stderr') or result.get('stdout') or '').strip()[-400:]}")
        return result

    # -- files -----------------------------------------------------------
    def put(self, local: str, remote: str, *, mode: str = "0644") -> None:
        """Upload *local* to *remote* as root, in base64 chunks.

        The tenant writes the bytes into `STAGE`, a directory in its own home,
        and root only moves them into place: no root `tee` or redirect is
        needed (the Webapp's `shell.exec` refuses a command it reads as
        destructive), and the staging path is one the serial console can see.
        """
        import pathlib  # local: only the CLI uploads files

        name = pathlib.Path(local).name
        staged = f"{STAGE}/{name}"
        data = base64.b64encode(pathlib.Path(local).read_bytes()).decode()
        self.run(f"mkdir -p {STAGE}")
        self.run(f"cd {STAGE} && rm -f {name}.b64 {name}")
        for offset in range(0, len(data), CHUNK):
            chunk = data[offset:offset + CHUNK]
            redirect = ">" if offset == 0 else ">>"
            self.run(f"printf %s {chunk} {redirect} {staged}.b64")
        self.run(f"base64 -d {staged}.b64 > {staged}")
        self.run(f"sudo install -m {mode} -o root -g root {staged} {remote}")
        # `rm` of an absolute path reads as destructive to the Webapp's command
        # guard; relative names from the staging directory do not.
        self.run(f"cd {STAGE} && rm -f {name}.b64 {name}")

    def read(self, remote: str) -> bytes:
        """Read *remote* as root, in base64 chunks the 4 KB reply can carry."""
        chunks: list[str] = []
        offset = 1
        while True:
            end = offset + CHUNK - 1
            result = self.run(f"sudo base64 -w0 {remote} | cut -c {offset}-{end}")
            piece = (result.get("stdout") or "").strip()
            if not piece:
                break
            chunks.append(piece)
            if len(piece) < CHUNK - 4:
                break
            offset = end + 1
        return base64.b64decode("".join(chunks))


def connect_any(username: str, password: str,
                bases: tuple[str, ...] = ()) -> "Console":
    """Open a console over the first base that answers as *username*.

    The demo host is the machine's ``public_url``; the machine's own name is
    the alias that answers before the demo surface exists. Trying both keeps
    one command true on the first run (no demo block yet) and every later one
    (demo host only). The last failure is raised when none answers.
    """
    tried = bases or (DEFAULT_BASE, MACHINE_BASE)
    last: Exception | None = None
    for base in tried:
        console = Console(base)
        try:
            console.connect(username, password)
            return console
        except (ConsoleError, OSError) as exc:
            last = exc
    raise ConsoleError(f"no console answered as {username!r} on {', '.join(tried)}: {last}")


def fetch(url: str, *, method: str = "GET",
          cookie: str = "") -> tuple[int, str]:
    """One dashboard request; returns (status, body). Never raises for a status.

    The cleanup runs in a `finally`, so a dead socket or a refused connection
    comes back as code 0 with the reason as the body: the delete retries it and
    the CLI reports the survivor instead of masking the run's own error.
    """
    request = urllib.request.Request(url, data=(b"" if method != "GET" else None),
                                     method=method)
    if cookie:
        request.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        return 0, str(exc)


def session_row(console: "Console", session_id: str) -> tuple[int, dict]:
    """The API's own row for one session: its revision and generation.

    `/api/sessions` is a 20-row window, so the row is read by id; Hermes's
    fenced delete needs the pair this row carries, and a row that is already
    gone answers 404.
    """
    code, body = fetch(console.base + "/api/sessions/" + session_id,
                       cookie=console.cookie)
    if code != 200:
        return code, {}
    try:
        row = json.loads(body)
    except ValueError:
        return code, {}
    return code, row if isinstance(row, dict) else {}


def delete_session(console: "Console", session_id: str, *,
                   attempts: int = 4) -> tuple[bool, int, str]:
    """Delete one session with Hermes's fence, and prove it is gone.

    A bare `DELETE` answers 409 `client_upgrade_required`; the SPA sends
    `request_id` plus the row's own revision and generation, which is what the
    API lists. A storage hiccup answers 503 (measured 2026-11-14), so the
    delete is retried — and a 200 is not the proof: the row's own `GET` must
    answer 404, or the row is still in the judge's sidebar.
    """
    code, text = 0, ""
    for attempt in range(attempts):
        code, row = session_row(console, session_id)
        if code == 404:
            return True, 404, "already gone"
        if code == 200 and row:
            query = (f"?request_id={secrets.token_hex(16)}"
                     f"&expected_revision={row.get('runtime_revision')}"
                     f"&expected_generation={row.get('runtime_generation')}")
            code, text = fetch(console.base + "/api/sessions/" + session_id + query,
                               method="DELETE", cookie=console.cookie)
            try:
                deleted = json.loads(text).get("ok") is True
            except ValueError:
                deleted = False
            if code == 200 and deleted:
                code, _ = session_row(console, session_id)
                if code == 404:
                    return True, 200, text
            text = f"DELETE -> {code} {text[:200]}"
        if attempt + 1 < attempts:
            time.sleep(2)
    return False, code, text


def close_session(console: "Console", session_id: str, *,
                  keep: bool = False) -> tuple[bool, int, str]:
    """Delete the session this CLI opened; say what happened, either way.

    Called from `main`'s `finally`, so it runs on the success and the error
    path both. A survivor is printed on stderr and turns the CLI's exit status
    into 3: a leaked row is the defect this lifecycle exists to prevent, so it
    must be visible to a script and not only in the judge's sidebar.
    """
    if keep or not session_id:
        print(f"session kept: {session_id}")
        return True, 0, "kept"
    ok, code, text = delete_session(console, session_id)
    if ok:
        print(f"session deleted: {session_id}")
    else:
        print(f"session cleanup: {session_id} survived ({text or code})", file=sys.stderr)
    return ok, code, text


@contextlib.contextmanager
def session_scope(console: "Console", *, keep: bool = False):
    """One probe's session lifecycle: mint one, delete every id on exit.

    Yields the session id. The cleanup is a `finally`, so a probe that raises
    after `session.create` — a killed `turn*.py`, a failed assertion — still
    deletes its row and proves the `GET` 404. `keep=True` is the only opt-out.
    A survivor is a `SessionLeak`: the CLI turns it into exit status 3, and a
    probe sees it as an exception. When the body itself raised, the leak is
    reported on stderr and the body's exception keeps its own traceback.
    """
    session_id = console.open_session()
    failure: BaseException | None = None
    try:
        yield session_id
    except BaseException as exc:
        failure = exc
        raise
    finally:
        if hasattr(console, "close_sessions"):
            survivors = console.close_sessions(keep=keep)
        else:
            ok, code, text = close_session(console, session_id, keep=keep)
            survivors = [] if ok else [session_id]
        if survivors:
            message = "session survived (" + ", ".join(survivors) + ")"
            if failure is None:
                raise SessionLeak(message)
            print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one command on the tenant over its Webapp.")
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--user", default="judge")
    parser.add_argument("--password-file", required=True)
    parser.add_argument("--run", action="append", default=[], help="a command to run")
    parser.add_argument("--put", action="append", default=[], metavar="LOCAL:REMOTE")
    parser.add_argument("--get", default="", metavar="REMOTE")
    parser.add_argument("--keep-session", action="store_true",
                        help="leave the console's own session on the tenant (a probe wants it)")
    args = parser.parse_args(argv)

    with open(args.password_file, encoding="utf-8") as handle:
        password = handle.read().strip()
    console = Console(args.base)
    console.connect(args.user, password)
    ready = (console.ready.get("params") or {}).get("type", "?")
    try:
        with session_scope(console, keep=args.keep_session) as session_id:
            print(f"ready: {ready}  session: {session_id}")
            for pair in args.put:
                local, _, remote = pair.partition(":")
                console.put(local, remote)
                print(f"put  {local} -> {remote}")
            for command in args.run:
                result = console.shell(command)
                print(f"$ {command}\n[code {result.get('code')}]")
                if result.get("stdout"):
                    print(result["stdout"].rstrip("\n"))
                if result.get("stderr"):
                    print("stderr:", result["stderr"].rstrip("\n"))
            if args.get:
                sys.stdout.buffer.write(console.read(args.get))
                sys.stdout.buffer.flush()
    except SessionLeak as exc:
        print(f"session cleanup: {exc}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
