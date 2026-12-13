#!/usr/bin/python3
"""The tenant machine's serial console — the root transport.

From 2026-12-08 the demo's `odile-agent.service` ran its Webapp with
`NoNewPrivileges=true` (Security's response to the published `judge` login
having root), so a `sudo` through the Webapp's `shell.exec` is refused by the
kernel:

    sudo: The "no new privileges" flag is set, which prevents sudo from running
    as root.

(The installer's shipped unit sets none, and the demo now runs that copy — D12
needs `sudo` inside the agent's own terminal; the transport below does not care
which way the flag is set.) The
machine still has one shell outside that sandbox: its serial port. The
getty on `ttyS0` auto-logs-in as `tenant`, the same account, with the same
NOPASSWD sudo — and no `NoNewPrivileges` — so `sudo` answers there (measured
2026-12-10 on the demo, `sudo -n true` → 0). Servury's panel serves that port
as an xterm over a WebSocket carrying the raw serial bytes:

    POST /manage/<id>/console/?action=console_ticket   -> {vmid, ticket}
    wss://servury.com/console/<relay>/<vmid>/serial?ticket=<ticket>

So: the Webapp console for the RPC and for everything that needs no root, this
console for every `sudo` (`tenant_console.set_root()` wires the two together).
The panel cookie and credential live at HQ in `/root/.odile/`; nothing new is
installed on the machine and no standing credential is added to it.

A serial line has no exit codes and no reply framing, so `run()` builds both:
the command's stdout and stderr go to two files on the machine, the shell
prints a nonce'd start marker, the exit code, then each file between its own
marker. The pty's echo is turned off for the session (restored on close), so
what comes back is the command's output and the markers, not a re-typed
command.

    ./deploy/demo-host/serial_console.py --run 'id -un; sudo -n true'
    ./deploy/demo-host/serial_console.py --run 'sudo systemctl status odile-agent --no-pager' \\
        --server <id>

Standard library only. The machine is named by its Servury server id, read from
`/root/.odile/demo-servury-server-id` (one id per line) unless `--server` names
one: the id is a live value and the tree carries none (docs/ops/PUBLIC-TREE.md),
the same rule `tools/servury_panel.py` follows for `<server:ukitest>`.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools"))

import servury_panel  # noqa: E402  — the panel's login, cookie jar and audit
import tenant_console  # noqa: E402  — the one WebSocket client

#: The panel, and the relay path its console page builds the socket from. The
#: relay node is read out of that page (`sv-mtl-bb-4` on 2026-12-10) so a
#: vendor move is a page edit and not a patch here; this is the fallback.
PANEL = "https://servury.com"
RELAY_FALLBACK = "sv-mtl-bb-4"
#: The demo machine's Servury server id. Live value, so not in the tree.
SERVER_ID_FILE = Path("/root/.odile/demo-servury-server-id")
#: The panel's own login and cookie jar — the same pair `tools/servury_panel.py`
#: uses, because it is the same session.
CREDENTIAL_FILE = servury_panel.CREDENTIAL_FILE
COOKIE_FILE = servury_panel.COOKIE_FILE
#: The renewal path: a browser's `Cookie` header, pasted (one line, 0600).
#: The login page is captcha-gated, so `--login` cannot fill this in.
COOKIE_HEADER = servury_panel.COOKIE_HEADER
#: How long one command may run. The apply this transport carries restarts
#: Caddy and takes tens of seconds; a serial line has no 30-second ceiling of
#: its own the way `shell.exec` does.
DEFAULT_TIMEOUT = 300.0
#: The pty is asked for a wide terminal so the shell does not fold a long line,
#: and told not to echo what is typed at it.
SETUP = "stty -echo rows 50 cols 1000 2>/dev/null"
PROMPT = re.compile(r"[#$] ?$")
ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


class SerialError(tenant_console.ConsoleError):
    """A failure on the serial line; a ConsoleError too, so a caller that
    already handles "the console failed" does not have to learn a new type."""


def server_id(explicit: str = "") -> str:
    """The machine's Servury id: the flag, else the untracked HQ file."""
    if explicit:
        return explicit.strip()
    try:
        text = SERVER_ID_FILE.read_text(encoding="utf-8")
    except OSError:
        raise SerialError(
            f"no Servury server id: pass --console-server, or write the demo "
            f"machine's id (one line) to {SERVER_ID_FILE}") from None
    ids = [line.strip() for line in text.splitlines() if line.strip()]
    if len(ids) != 1:
        raise SerialError(f"{SERVER_ID_FILE} must hold exactly one server id, "
                          f"found {len(ids)}")
    return ids[0]


def ticket(server: str) -> dict:
    """Ask the panel for one console ticket: {vmid, ticket, relay}."""
    if not CREDENTIAL_FILE.is_file() and not COOKIE_FILE.is_file():
        raise SerialError(
            f"no panel session: {COOKIE_FILE} (or {CREDENTIAL_FILE}) is missing")
    opener, _jar = servury_panel.opener_for(COOKIE_FILE)
    url = f"{PANEL}/manage/{server}/console/"
    try:
        page = servury_panel.get(opener, url)
    except OSError as exc:
        raise SerialError(f"the panel answered nothing for {url}: {exc}") from exc
    token = servury_panel.parse_csrf(page)
    if not token:
        raise SerialError(
            f"no csrf_token on {url}: the panel session has expired — renew "
            f"{COOKIE_HEADER} from a browser (docs/runbooks/demo-public.md §11); "
            f"the login is captcha-gated, so --login cannot renew it")
    try:
        reply = servury_panel.post(opener, url + "?action=console_ticket",
                                   {"csrf_token": token},
                                   permitted_actions=("console_ticket",))
    except OSError as exc:
        raise SerialError(f"the panel refused a console ticket: {exc}") from exc
    try:
        opened = json.loads(reply)
    except ValueError:
        raise SerialError(f"the console ticket was not JSON: {reply[:200]}") from None
    if not opened.get("success"):
        raise SerialError(f"the panel refused a console ticket: {opened.get('error')}")
    relay = re.search(r"/console/([A-Za-z0-9-]+)/", page)
    opened["relay"] = relay.group(1) if relay else RELAY_FALLBACK
    return opened


class SerialConsole:
    """One serial session: commands as the auto-logged-in `tenant`."""

    def __init__(self, ws: tenant_console.WebSocket, *, server: str = "",
                 relay: str = "", timeout: float = DEFAULT_TIMEOUT) -> None:
        self.ws = ws
        self.server = server
        self.relay = relay
        self.timeout = timeout

    # -- the wire --------------------------------------------------------
    def _drain(self, seconds: float) -> bytes:
        """Everything the line says for `seconds` (empty on a quiet line)."""
        out = b""
        deadline = time.monotonic() + seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return out
            self.ws.settimeout(max(0.1, min(2.0, remaining)))
            try:
                opcode, payload = self.ws.recv_frame()
            except TimeoutError:
                continue
            except tenant_console.ConsoleError as exc:
                raise SerialError(f"the serial socket closed: {exc}") from exc
            if opcode == 8:
                raise SerialError("the serial socket was closed by the relay")
            if opcode in (9, 10):        # ping/pong carry no console bytes
                continue
            out += payload

    def _until(self, marker: bytes, timeout: float) -> bytes:
        """Read until `marker` arrives; raise after `timeout` seconds."""
        out = b""
        deadline = time.monotonic() + timeout
        while marker not in out:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                tail = ANSI.sub("", out.decode("utf-8", "replace"))[-300:]
                raise SerialError(f"no {marker.decode()} within {timeout:g}s "
                                  f"on the serial console; last bytes: {tail!r}")
            out += self._drain(min(2.0, remaining))
        return out

    def _until_prompt(self, timeout: float) -> bytes:
        """Read until a shell prompt (`$ ` or `# `) ends the line."""
        out = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            out += self._drain(min(2.0, max(0.1, deadline - time.monotonic())))
            if PROMPT.search(ANSI.sub("", out.decode("utf-8", "replace")).rstrip()):
                return out
        raise SerialError(
            "the serial console answered no shell prompt in "
            f"{timeout:g}s; last bytes: "
            f"{ANSI.sub('', out.decode('utf-8', 'replace'))[-300:]!r}")

    def _send(self, text: str) -> None:
        self.ws.send_text(text.encode())

    # -- commands --------------------------------------------------------
    def run(self, command: str, *, check: bool = True,
            timeout: float | None = None) -> dict:
        """Run one command on the serial line; returns {stdout, stderr, code}.

        The exit code is the shell's own — read after the subshell, not guessed
        from the text — and stdout and stderr come back in separate windows so
        a warning on stderr cannot corrupt a JSON reply on stdout.
        """
        nonce = secrets.token_hex(6)
        beg, rc = f"__ODILE_B_{nonce}__", f"__ODILE_R_{nonce}__"
        eo, ez = f"__ODILE_O_{nonce}__", f"__ODILE_Z_{nonce}__"
        out, err = f"/tmp/.odile-serial-{nonce}.out", f"/tmp/.odile-serial-{nonce}.err"
        self._send(f"printf '\\n{beg}\\n'; ( {command} ) >{out} 2>{err}; "
                   f"printf '{rc}%d\\n' $?; cat {out}; printf '\\n{eo}\\n'; "
                   f"cat {err}; printf '\\n{ez}\\n'; rm -f {out} {err}\n")
        text = self._until(ez.encode(),
                           timeout if timeout is not None else self.timeout
                           ).decode("utf-8", "replace").replace("\r", "")
        body = text.split(beg, 1)[1] if beg in text else text
        status = re.search(re.escape(rc) + r"(-?\d+)", body)
        if status is None:
            raise SerialError(f"the serial console gave no exit code for "
                              f"{command[:60]!r}: {body[-300:]!r}")
        code = int(status.group(1))
        after = body[status.end():]
        stdout, _, rest = after.partition(eo)
        stderr, _, _tail = rest.partition(ez)
        result = {"stdout": _clean(stdout), "stderr": _clean(stderr), "code": code}
        if check and code != 0:
            raise SerialError(
                f"{command} -> code {code}: "
                f"{(result['stderr'] or result['stdout']).strip()[-400:]}")
        return result

    def close(self) -> None:
        """Hand the line back: echo on (the pty outlives this session)."""
        if self.ws is None or self.ws.tls is None:
            return
        try:
            self._send("stty echo\n")
            self._drain(0.4)
        except (SerialError, OSError):
            pass
        self.ws.close()


def _clean(text: str) -> str:
    """The command's own bytes: no prompt escapes, no leading blank line."""
    return ANSI.sub("", text).strip("\n")


def connect(server: str = "", *, credential=None, cookie_file=None,
            timeout: float = DEFAULT_TIMEOUT) -> SerialConsole:
    """Open one serial session on the machine, as the getty's own `tenant`."""
    number = server_id(server)
    opened = ticket(number)
    vmid, tk = opened.get("vmid"), opened.get("ticket")
    if not vmid or not tk:
        raise SerialError(f"the panel's ticket carries no vmid/ticket: {opened}")
    url = (f"wss://servury.com/console/{opened['relay']}/"
           f"{urllib.parse.quote(str(vmid))}/serial"
           f"?ticket={urllib.parse.quote(str(tk))}")
    ws = tenant_console.WebSocket(url, origin=PANEL, timeout=30).open()
    console = SerialConsole(ws, server=number, relay=opened["relay"], timeout=timeout)
    greeting = console._drain(2.0)
    console._send("\n")
    try:
        greeting += console._until_prompt(20.0)
    except SerialError:
        seen = ANSI.sub("", greeting.decode("utf-8", "replace")).strip()
        if "login:" in seen:
            raise SerialError(
                "the serial console is at a `login:` prompt, not an "
                f"auto-logged-in shell: {seen[-200:]!r}") from None
        raise
    nonce = secrets.token_hex(4)
    console._send(f"{SETUP}; printf '{nonce}\\n'\n")
    console._until(nonce.encode(), 20.0)
    return console


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run commands on the demo machine's serial console (root).")
    # `--console-server` is the spelling this program's error message and the
    # runbook's by-hand command use, and the one deploy_demo_public.py and
    # check_demo_public.py accept; the alias keeps one spelling across all
    # three (a missing id file is exactly when a reader needs the flag).
    parser.add_argument("--server", "--console-server", dest="server", default="",
                        help="the Servury server id "
                        f"(default: the one in {SERVER_ID_FILE})")
    parser.add_argument("--run", action="append", default=[], help="a command to run")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"seconds one command may run (default {DEFAULT_TIMEOUT:g})")
    args = parser.parse_args(argv)
    try:
        console = connect(args.server, timeout=args.timeout)
    except SerialError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"serial       servury {console.server} relay {console.relay} "
          f"as the getty's tenant")
    code = 0
    try:
        for command in args.run:
            result = console.run(command, check=False, timeout=args.timeout)
            print(f"$ {command}\n[code {result['code']}]")
            if result["stdout"]:
                print(result["stdout"])
            if result["stderr"]:
                print("stderr:", result["stderr"])
            code = code or (0 if result["code"] == 0 else 1)
    finally:
        console.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
