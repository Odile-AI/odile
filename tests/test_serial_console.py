"""The root transport: a serial line, and the console's split at `sudo`.

Why this exists (measured 2026-12-10): `odile-agent.service` carries
`NoNewPrivileges=true`, so a `sudo` through the Webapp's `shell.exec` answers
*The "no new privileges" flag is set, which prevents sudo from running as root*
— and `deploy_demo_public.py` / `check_demo_public.py` could not run. The
machine's serial port is the shell outside that sandbox; Servury's panel serves
it as a WebSocket carrying the raw serial bytes.

The tests below drive a **real shell on a real pty** through a fake relay, so
what is asserted is what a caller observes: the exit code, stdout and stderr as
three separate facts, a long line in one piece, and the refusal of a line that
is at a `login:` prompt instead of a shell. The panel is faked at
`servury_panel`, the one module that talks to the vendor.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import pty
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "deploy" / "demo-host"


def load(name: str, path: Path):
    """Load one program once, under its own module name."""
    key = f"odile_{name}_test"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


def console_module():
    """The real module by its own name: `serial_console` imports the same one,
    so `SerialError` really is a `ConsoleError` here and not a lookalike."""
    if "tenant_console" in sys.modules:
        return sys.modules["tenant_console"]
    sys.path.insert(0, str(DEMO))
    import tenant_console  # noqa: PLC0415 — by name, on purpose
    return tenant_console


def serial_module():
    module = load("serial_console", DEMO / "serial_console.py")
    return module


# --------------------------------------------------------------------------
# A serial line: one pty with a shell on it, one WebSocket in front of it.
# --------------------------------------------------------------------------
class Relay:
    """Servury's relay, as far as the console can tell: bytes both ways.

    A pty with `sh` on the far end is the machine's serial port; the relay
    speaks the panel's WebSocket (binary frames one way, text frames the other)
    and nothing else, which is what the real one does with a serial line.
    """

    def __init__(self, *, banner: str = "", shell: str = "/bin/sh") -> None:
        self.master, slave = pty.openpty()
        environment = {"PS1": "$ ", "LANG": "C.UTF-8", "PATH": os.environ["PATH"],
                       "HOME": "/tmp"}
        self.shell = subprocess.Popen([shell], stdin=slave, stdout=slave,
                                      stderr=slave, start_new_session=True,
                                      env=environment, close_fds=True)
        os.close(slave)
        self.banner = banner.encode()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.paths: list[str] = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    # -- the relay ------------------------------------------------------
    def url(self, vmid: str = "20271") -> str:
        return f"ws://127.0.0.1:{self.port}/console/test-relay/{vmid}/serial?ticket=t"

    def _serve(self) -> None:
        try:
            client, _ = self.listener.accept()
        except OSError:
            return
        with client:
            self._handshake(client)
            self._pump(client)

    def _handshake(self, client: socket.socket) -> None:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = client.recv(4096)
            if not chunk:
                return
            data += chunk
        head, _, rest = data.partition(b"\r\n\r\n")
        self.paths.append(head.split(b"\r\n", 1)[0].decode("latin-1"))
        client.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                       b"Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        if self.banner:
            self._send_frame(client, 2, self.banner)
        if rest:
            self._to_shell(rest)

    def _pump(self, client: socket.socket) -> None:
        while True:
            try:
                readable, _, _ = select.select([client, self.master], [], [], 5.0)
            except (OSError, ValueError):
                return
            if not readable:
                return
            if client in readable:
                try:
                    frame = self._read_frame(client)
                except (OSError, ValueError):
                    return
                if frame is None:
                    return
                opcode, payload = frame
                if opcode == 8:
                    return
                if opcode in (1, 2):
                    self._to_shell(payload)
            if self.master in readable:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    return
                if not data:
                    return
                self._send_frame(client, 2, data)

    def _to_shell(self, data: bytes) -> None:
        os.write(self.master, data)

    # -- framing --------------------------------------------------------
    @staticmethod
    def _send_frame(client: socket.socket, opcode: int, payload: bytes) -> None:
        size = len(payload)
        if size < 126:
            header = bytes([0x80 | opcode, size])
        elif size < 65536:
            header = bytes([0x80 | opcode, 126]) + struct.pack("!H", size)
        else:
            header = bytes([0x80 | opcode, 127]) + struct.pack("!Q", size)
        client.sendall(header + payload)

    @staticmethod
    def _read_exactly(client: socket.socket, count: int) -> bytes:
        out = b""
        while len(out) < count:
            chunk = client.recv(count - len(out))
            if not chunk:
                raise OSError("closed")
            out += chunk
        return out

    def _read_frame(self, client: socket.socket):
        head = self._read_exactly(client, 2)
        opcode = head[0] & 0x0F
        masked = bool(head[1] & 0x80)
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._read_exactly(client, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._read_exactly(client, 8))[0]
        mask = self._read_exactly(client, 4) if masked else b""
        payload = self._read_exactly(client, length)
        if masked:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return opcode, payload

    def close(self) -> None:
        self.shell.kill()
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            self.shell.wait(timeout=5)
        self.listener.close()
        with contextlib.suppress(OSError):
            os.close(self.master)


def line(**kwargs) -> tuple[object, Relay]:
    """A SerialConsole on a fresh line, and the relay behind it."""
    relay = Relay(**kwargs)
    websocket = console_module().WebSocket(relay.url(), timeout=10).open()
    console = serial_module().SerialConsole(websocket, server="test", relay="test",
                                            timeout=15)
    return console, relay


class SerialRunTests(unittest.TestCase):
    """`run()` answers what the shell answered, and no more."""

    def setUp(self) -> None:
        self.console, self.relay = line()
        self.addCleanup(self.relay.close)
        self.addCleanup(self.console.close)

    def test_stdout_the_exit_code_and_stderr_are_three_separate_facts(self) -> None:
        result = self.console.run(
            "echo out-line; echo err-line >&2; exit 7", check=False)
        self.assertEqual(result["code"], 7)
        self.assertIn("out-line", result["stdout"])
        self.assertIn("err-line", result["stderr"])
        self.assertNotIn("err-line", result["stdout"])

    def test_a_zero_exit_code_is_zero(self) -> None:
        result = self.console.run("true")
        self.assertEqual(result["code"], 0)
        self.assertEqual(result["stdout"].strip(), "")

    def test_check_raises_with_the_code_and_the_reason(self) -> None:
        module = serial_module()
        with self.assertRaises(module.SerialError) as caught:
            self.console.run("echo the-reason >&2; exit 3")
        self.assertIn("code 3", str(caught.exception))
        self.assertIn("the-reason", str(caught.exception))
        # It is a ConsoleError too: the deploy's handlers already catch those.
        self.assertIsInstance(caught.exception, console_module().ConsoleError)

    def test_a_long_line_arrives_in_one_piece(self) -> None:
        """The pty is wide (`stty cols 1000`); nothing may be folded mid-line."""
        result = self.console.run("printf '%s\\n' $(printf 'x%.0s' $(seq 1 400))")
        self.assertEqual(result["stdout"].strip(), "x" * 400)

    def test_a_compound_command_keeps_its_own_quoting(self) -> None:
        result = self.console.run(
            "cd /tmp && printf '%s|%s\\n' \"$(pwd)\" \"$(printf 'a b')\"")
        self.assertEqual(result["stdout"].strip(), "/tmp|a b")

    def test_the_markers_do_not_escape_into_the_answer(self) -> None:
        result = self.console.run("printf 'value\\n'")
        self.assertEqual(result["stdout"].strip(), "value")
        self.assertNotIn("__ODILE", result["stdout"])
        self.assertNotIn("__ODILE", result["stderr"])

    def test_two_commands_in_a_row_do_not_bleed(self) -> None:
        self.console.run("printf 'first\\n'")
        second = self.console.run("printf 'second\\n'")
        self.assertEqual(second["stdout"].strip(), "second")


class SerialConnectTests(unittest.TestCase):
    """A line at a `login:` prompt is refused, not waited on forever."""

    def test_a_login_prompt_is_named(self) -> None:
        module = serial_module()
        relay = Relay(banner="\r\ntestbox login: ")
        self.addCleanup(relay.close)
        websocket = console_module().WebSocket(relay.url(), timeout=10).open()
        console = module.SerialConsole(websocket, server="test", relay="test",
                                       timeout=15)
        self.addCleanup(console.close)
        with self.assertRaises(module.SerialError) as caught:
            console._drain(0.2)
            console._until_prompt(3.0)
        self.assertIn("no shell prompt", str(caught.exception))


class TicketTests(unittest.TestCase):
    """The panel half: one ticket, from the page's own csrf, and its relay."""

    def a_panel_session(self, module):
        """A cookie file that exists, so the "no session" guard is not the test."""
        path = Path(os.environ.get("TMPDIR", "/tmp")) / f"panel-{time.time_ns()}"
        path.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        self.addCleanup(path.unlink)
        patch = unittest.mock.patch.multiple(module, CREDENTIAL_FILE=path,
                                             COOKIE_FILE=path)
        return patch

    def page(self, relay: str = "sv-mtl-bb-4") -> str:
        ticket_script = ("fetch(window.location.pathname + '?action=console_ticket'"
                         ), (f"var url = base + '/console/{relay}/'")
        return (f"<input type=\"hidden\" name=\"csrf_token\" value=\"tok123\">"
                f"<script>{''.join(ticket_script)}</script>")

    def fake_panel(self, page: str, reply: str):
        module = serial_module()
        calls: list[tuple] = []

        class Panel:
            CREDENTIAL_FILE = Path("/nonexistent/credential")
            COOKIE_FILE = Path("/nonexistent/cookies")
            post = staticmethod(lambda opener, url, fields, **kw: (
                calls.append((url, fields, kw.get("permitted_actions"))), reply)[1])
            parse_csrf = staticmethod(lambda html: "tok123" if "csrf_token" in html else "")
            opener_for = staticmethod(lambda path: (object(), object()))
            get = staticmethod(lambda opener, url: page)

        patcher = unittest.mock.patch.object(module, "servury_panel", Panel)
        patcher.start()
        self.addCleanup(patcher.stop)
        return module, calls

    def test_the_ticket_comes_from_the_console_page(self) -> None:
        module, calls = self.fake_panel(
            self.page(), json.dumps({"success": True, "vmid": 20271, "ticket": "abc"}))
        with self.a_panel_session(module):
            opened = module.ticket("11112222")
        self.assertEqual(opened["vmid"], 20271)
        self.assertEqual(opened["relay"], "sv-mtl-bb-4")
        url, fields, permitted = calls[0]
        self.assertTrue(url.endswith("?action=console_ticket"), url)
        self.assertEqual(fields, {"csrf_token": "tok123"})
        self.assertEqual(permitted, ("console_ticket",))

    def test_a_missing_relay_in_the_page_falls_back(self) -> None:
        module, _ = self.fake_panel(
            "<input name=\"csrf_token\" value=\"tok123\">",
            json.dumps({"success": True, "vmid": 1, "ticket": "t"}))
        with self.a_panel_session(module):
            opened = module.ticket("11112222")
        self.assertEqual(opened["relay"], module.RELAY_FALLBACK)

    def test_a_refusal_is_named_not_swallowed(self) -> None:
        module, _ = self.fake_panel(
            self.page(), json.dumps({"success": False, "error": "no console"}))
        with self.a_panel_session(module):
            with self.assertRaises(module.SerialError) as caught:
                module.ticket("11112222")
        self.assertIn("no console", str(caught.exception))

    def test_a_page_with_no_csrf_names_the_header_file(self) -> None:
        """The renewal is a pasted browser header, not `--login`.

        The login page is captcha-gated, so `--login` posts the credential,
        prints its refusal and exits 1 — naming it here sent the reader to a
        command that cannot renew the session (measured 2026-12-13).
        """
        module, _ = self.fake_panel("<html>expired</html>", "{}")
        with self.a_panel_session(module):
            with self.assertRaises(module.SerialError) as caught:
                module.ticket("11112222")
        message = str(caught.exception)
        self.assertIn("/root/.odile/servury_panel.cookie", message)
        self.assertIn("docs/runbooks/demo-public.md §11", message)
        self.assertIn("captcha-gated", message)
        self.assertNotIn("servury_panel.py --login", message)


class ServerIdTests(unittest.TestCase):
    """The machine is named by an untracked file, and a missing one is named."""

    def setUp(self) -> None:
        self.module = serial_module()

    def test_the_flag_wins(self) -> None:
        self.assertEqual(self.module.server_id(" 11112222 "), "11112222")

    def test_console_server_is_an_alias_for_the_server_flag(self) -> None:
        """The runbook's by-hand command and the error message say
        `--console-server`; the deploy and the check already take it. The CLI
        must accept the same spelling or the sentence points at a flag that
        exits 2 (measured on main: `unrecognized arguments: --console-server`)."""
        seen: list[str] = []

        def connect(server: str = "", **kwargs):
            seen.append(server)
            raise self.module.SerialError("stop here")

        with unittest.mock.patch.object(self.module, "connect", connect), \
                contextlib.redirect_stderr(io.StringIO()):
            code = self.module.main(["--console-server", "11112222", "--run", "true"])
        self.assertEqual(seen, ["11112222"])
        self.assertEqual(code, 1)

    def test_the_file_is_read_when_no_flag_is_given(self) -> None:
        with unittest.mock.patch.object(self.module, "SERVER_ID_FILE",
                                        self._file("11112222\n")):
            self.assertEqual(self.module.server_id(""), "11112222")

    def test_a_missing_file_says_what_to_write(self) -> None:
        missing = Path("/nonexistent/demo-servury-server-id")
        with unittest.mock.patch.object(self.module, "SERVER_ID_FILE", missing):
            with self.assertRaises(self.module.SerialError) as caught:
                self.module.server_id("")
        self.assertIn(str(missing), str(caught.exception))
        self.assertIn("--console-server", str(caught.exception))

    def test_two_ids_are_refused(self) -> None:
        with unittest.mock.patch.object(self.module, "SERVER_ID_FILE",
                                        self._file("one\ntwo\n")):
            with self.assertRaises(self.module.SerialError) as caught:
                self.module.server_id("")
        self.assertIn("exactly one", str(caught.exception))

    def _file(self, text: str) -> Path:
        path = Path(os.environ.get("TMPDIR", "/tmp")) / f"server-id-{time.time_ns()}"
        path.write_text(text, encoding="utf-8")
        self.addCleanup(path.unlink)
        return path


class DispatchTests(unittest.TestCase):
    """`Console.run()` sends a `sudo` to the root transport and the rest home."""

    def setUp(self) -> None:
        self.module = console_module()
        self.module.ROOT["console"] = None
        self.addCleanup(self.module.ROOT.update, {"console": None})
        self.console = self.module.Console("https://demo.example")
        self.webapp: list[str] = []
        self.root_seen: list[str] = []

        def webapp_shell(command, **kwargs):
            self.webapp.append(command)
            return {"stdout": "webapp", "stderr": "", "code": 0}

        root = unittest.mock.Mock()

        def root_run(command, check=False, **_kwargs):
            self.root_seen.append(command)
            return {"stdout": "root", "stderr": "", "code": 0}

        root.run = root_run
        self.console.shell = webapp_shell
        self.root = root

    def test_a_plain_command_stays_on_the_webapp(self) -> None:
        self.module.set_root(self.root)
        self.console.run("printf ok")
        self.assertEqual(self.webapp, ["printf ok"])
        self.assertEqual(self.root_seen, [])

    def test_a_sudo_command_goes_to_the_root_transport(self) -> None:
        self.module.set_root(self.root)
        self.console.run("sudo install -m 0644 a b")
        self.assertEqual(self.root_seen, ["sudo install -m 0644 a b"])
        self.assertEqual(self.webapp, [])

    def test_a_compound_command_with_sudo_goes_to_root(self) -> None:
        """`cd … && sudo rm` needs root for the same reason `sudo rm` does."""
        self.module.set_root(self.root)
        self.console.run("cd /tmp && sudo rm -f name")
        self.assertEqual(self.root_seen, ["cd /tmp && sudo rm -f name"])

    def test_sudo_after_a_semicolon_or_pipe_or_then_goes_to_root(self) -> None:
        self.module.set_root(self.root)
        for command in ("true; sudo true", "true | sudo tee x",
                        "if true; then sudo true; fi", "( sudo true )"):
            self.assertEqual(self.module.needs_root(command), True, command)
            self.console.run(command)
        self.assertEqual(len(self.root_seen), 4)
        self.assertEqual(self.webapp, [])

    def test_the_word_sudo_alone_is_not_a_sudo_command(self) -> None:
        """`printf %s <password>` must not be routed by a password's text."""
        self.module.set_root(self.root)
        self.assertEqual(self.module.needs_root("printf %s sudont"), False)
        self.assertEqual(self.module.needs_root("echo 'a sudo b'"), False)

    def test_one_root_transport_serves_every_console_in_the_process(self) -> None:
        """A reconnect builds a fresh Console; it must still route to root."""
        self.module.set_root(self.root)
        fresh = self.module.Console("https://demo.example")
        fresh.shell = self.console.shell
        fresh.run("sudo true")
        self.assertEqual(self.root_seen, ["sudo true"])

    def test_a_per_console_root_wins_over_the_process_one(self) -> None:
        self.module.set_root(self.root)
        other: list[str] = []
        mine = unittest.mock.Mock()
        mine.run = lambda command, check=False, **_: (
            other.append(command), {"stdout": "", "stderr": "", "code": 0})[1]
        self.console.root = mine
        self.console.run("sudo true")
        self.assertEqual(other, ["sudo true"])
        self.assertEqual(self.root_seen, [])

    def test_a_non_zero_root_command_still_raises_console_error(self) -> None:
        failing = unittest.mock.Mock()
        failing.run = lambda command, check=False, **_: {
            "stdout": "", "stderr": "the reason", "code": 1}
        self.module.set_root(failing)
        with self.assertRaises(self.module.ConsoleError) as caught:
            self.console.run("sudo true")
        self.assertIn("code 1", str(caught.exception))
        self.assertIn("the reason", str(caught.exception))

    def test_no_root_transport_leaves_the_old_behaviour(self) -> None:
        self.console.run("sudo true")
        self.assertEqual(self.webapp, ["sudo true"])


class ReapedSessionTests(unittest.TestCase):
    """A session the gateway reaped is replaced, and the new row is recorded.

    Hermes evicts an idle runtime (LRU / idle TTL), and `shell.exec` then
    answers 4001 *session not found or not owned by this transport*. The check
    met it on 2026-12-10: its own console session went idle through the seed's
    model turn, and `--persistence` died on its first command with
    `shell.exec -> 4001 not_found` — on a machine whose sudo path had just
    been fixed. The console opens a fresh session and retries once; the hook
    is how its caller records the new row, so the replacement cannot leak into
    a judge's sidebar.
    """

    def make(self, answers: list[dict]):
        module = console_module()
        console = module.Console("https://demo.example")
        console.ws = object()          # `call()` refuses a console with no socket
        console.session_id = "local-reaped"
        opened: list[str] = []
        console.on_session = opened.append
        replies = iter(answers)
        calls: list[tuple[str, dict]] = []

        def call(method: str, params: dict, *, timeout=None) -> dict:
            calls.append((method, dict(params)))
            return next(replies)

        console.call = call
        return module, console, opened, calls

    def test_a_reaped_session_is_replaced_and_the_command_runs(self) -> None:
        module, console, opened, calls = self.make([
            {"error": {"code": 4001, "message": "session not found or not owned by this transport"}},
            {"result": {"session_id": "local-fresh"}},
            {"result": {"stdout": "ok\n", "stderr": "", "code": 0}},
        ])
        result = console.shell("printf ok")
        self.assertEqual(result["stdout"], "ok\n")
        self.assertEqual([method for method, _ in calls],
                         ["shell.exec", "session.create", "shell.exec"])
        self.assertEqual(calls[0][1]["session_id"], "local-reaped")
        self.assertEqual(calls[2][1]["session_id"], "local-fresh")
        # The replacement is recorded, so the caller can delete it.
        self.assertEqual(opened, ["local-fresh"])

    def test_any_other_refusal_is_raised_not_retried(self) -> None:
        module, console, opened, calls = self.make([
            {"error": {"code": 4002, "message": "not a sudo command"}},
        ])
        with self.assertRaises(module.ConsoleError) as caught:
            console.shell("printf ok")
        self.assertIn("4002", str(caught.exception))
        self.assertEqual(len(calls), 1)
        self.assertEqual(opened, [])

    def test_a_second_reap_is_the_truth_and_not_a_loop(self) -> None:
        module, console, opened, calls = self.make([
            {"error": {"code": 4001, "message": "reaped"}},
            {"result": {"session_id": "local-fresh"}},
            {"error": {"code": 4001, "message": "reaped again"}},
        ])
        with self.assertRaises(module.ConsoleError) as caught:
            console.shell("printf ok")
        self.assertIn("4001", str(caught.exception))
        self.assertEqual(len(calls), 3)
        self.assertEqual(opened, ["local-fresh"])

    def test_open_session_tells_the_caller_every_session_it_opens(self) -> None:
        module, console, opened, calls = self.make([
            {"result": {"session_id": "local-one"}},
            {"result": {"session_id": "local-two"}},
        ])
        self.assertEqual(console.open_session(), "local-one")
        self.assertEqual(console.open_session(), "local-two")
        self.assertEqual(opened, ["local-one", "local-two"])


class DeployIconsRootTests(unittest.TestCase):
    """The icons deploy attaches the serial root before its first write.

    With `NoNewPrivileges=true` the icons deploy used to stop at its first
    `sudo sha256sum` (the demo's shape from 2026-12-08). What a caller observes
    is asserted here: the root transport is opened before any console exists,
    the first `sudo` reaches it, and it is closed on the way out even when the
    body raises.
    """

    def setUp(self) -> None:
        self.tenant = console_module()
        self.tenant.ROOT["console"] = None
        self.addCleanup(self.tenant.ROOT.update, {"console": None})
        self.icons = load("deploy_demo_icons", DEMO / "deploy_demo_icons.py")

    def test_root_is_opened_before_the_first_write_and_closed(self) -> None:
        tenant = self.tenant
        events: list[tuple[str, str]] = []
        closed: list[bool] = []

        class Stop(Exception):
            pass

        root = unittest.mock.Mock()
        root.server, root.relay = "test-console-server", "sv-test"

        def root_run(command, check=False, **kwargs):
            events.append(("root", command))
            raise Stop

        root.run = root_run
        root.close = lambda: closed.append(True)

        class FakeConsole:
            def __init__(self, base):
                self.base = base
                self.sessions = []

            def connect(self, user, password):
                events.append(("console", user))

            def open_session(self):
                self.sessions.append("local-test")
                return "local-test"

            def run(self, command, check=True):
                if tenant.root_console() is root:
                    return root.run(command, check=check)
                events.append(("webapp", command))
                return {"stdout": "", "stderr": "", "code": 0}

            def close_sessions(self, *, keep=False):
                # `console_scope` sweeps this run's sessions on the way out;
                # this console mints none of its own.
                return []

        def open_root(*args, **kwargs):
            events.append(("open", "serial"))
            return root

        with unittest.mock.patch.object(self.icons.serial_console, "connect", open_root), \
                unittest.mock.patch.object(self.icons.tenant_console, "Console", FakeConsole):
            with self.assertRaises(Stop):
                self.icons.main([])

        self.assertEqual(events[0], ("open", "serial"))
        self.assertIn(("console", "judge"), events)
        self.assertEqual(
            events[-1],
            ("root", f"sudo install -d -m 0755 -o root -g root {self.icons.ICON_ROOT}"))
        self.assertEqual(closed, [True])

    def test_a_missing_root_transport_stops_before_the_console(self) -> None:
        opened: list[str] = []

        class FakeConsole:
            def __init__(self, base):
                opened.append(base)

        reason = self.icons.serial_console.SerialError("no panel session")
        error = io.StringIO()
        with unittest.mock.patch.object(self.icons.serial_console, "connect",
                                        side_effect=reason), \
                unittest.mock.patch.object(self.icons.tenant_console, "Console", FakeConsole), \
                contextlib.redirect_stderr(error):
            code = self.icons.main([])
        self.assertEqual(code, 2)
        self.assertEqual(opened, [])
        self.assertIn("no panel session", error.getvalue())

    def test_the_console_server_flag_reaches_the_transport(self) -> None:
        """`server_id()` says *pass --console-server*; this program's parser
        rejected it (measured on main: rc 2, `unrecognized arguments`), so a
        run without `/root/.odile/demo-servury-server-id` had no rescue."""
        class Stop(Exception):
            pass

        connect = unittest.mock.Mock(side_effect=Stop)
        with unittest.mock.patch.object(self.icons.serial_console, "connect", connect):
            with self.assertRaises(Stop):
                self.icons.main(["--console-server", "abc12345"])
        connect.assert_called_once_with("abc12345")

        # No switch: the id file (or its absence) is the transport's own call.
        connect = unittest.mock.Mock(side_effect=Stop)
        with unittest.mock.patch.object(self.icons.serial_console, "connect", connect):
            with self.assertRaises(Stop):
                self.icons.main([])
        connect.assert_called_once_with("")


class PutStagingTests(unittest.TestCase):
    """An upload stages where the root transport can see it, not in its /tmp."""

    def test_the_staged_copy_is_not_in_the_private_tmp(self) -> None:
        module = console_module()
        console = module.Console("https://demo.example")
        seen: list[str] = []
        console.run = lambda command, check=True: (
            seen.append(command), {"stdout": "", "stderr": "", "code": 0})[1]
        path = Path(os.environ.get("TMPDIR", "/tmp")) / f"stage-{time.time_ns()}.txt"
        path.write_text("hello", encoding="utf-8")
        self.addCleanup(path.unlink)
        console.put(str(path), "/usr/local/lib/x/y", mode="0644")
        installs = [command for command in seen if command.startswith("sudo install")]
        self.assertEqual(len(installs), 1, seen)
        self.assertIn(module.STAGE, installs[0])
        self.assertNotIn(" /tmp/", installs[0])
        self.assertTrue(any(module.STAGE in command and "mkdir -p" in command
                            for command in seen))


if __name__ == "__main__":
    unittest.main()
