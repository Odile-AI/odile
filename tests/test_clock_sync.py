#!/usr/bin/python3
"""The clock guard: a tenant clock behind the reference breaks the NVIDIA JWT.

ODL-1084 measured the demo tenant 3.86 s behind HQ; a fresh NVIDIA NRAS
attestation JWT then fails ``nearai-inference-sdk`` 0.6.0's PyJWT check
(``nbf``/``iat``, leeway 0) as ``not_yet_valid``. The installer checks the
clock against a trusted reference before the smoke turn, steps a root install
0.5 s ahead, and refuses an unprivileged install outside the tolerance naming
the clock.

Hermetic: every reference is a loopback UDP/HTTP server or an injected
callable; no real clock is changed and no external host is contacted.
"""

from __future__ import annotations

import contextlib
import dataclasses
import email.utils
import http.server
import importlib.util
import io
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer" / "odile_install.py"
IMAGE = ROOT / "deploy" / "image"


def load_installer():
    spec = importlib.util.spec_from_file_location("odile_install_clock_test", INSTALLER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def ntp_reply(moment: float) -> bytes:
    """A 48-byte SNTP reply whose receive and transmit stamps are `moment`."""
    packet = bytearray(48)
    packet[0] = 0x1C  # LI=0, VN=3, mode=4 (server)
    seconds = int(moment)
    fraction = int((moment - seconds) * (2 ** 32))
    stamp = struct.pack("!II", seconds + 2208988800, fraction)
    packet[32:40] = stamp  # receive timestamp
    packet[40:48] = stamp  # transmit timestamp
    return bytes(packet)


class FakeSntpServer:
    """One query answer on a loopback ephemeral port."""

    def __init__(self, moment: float):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(2.0)
        self.port = self.sock.getsockname()[1]
        self.moment = moment
        self.received = b""
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        try:
            data, peer = self.sock.recvfrom(64)
            self.received = data
            self.sock.sendto(ntp_reply(self.moment), peer)
        except OSError:
            pass

    def close(self) -> None:
        self.sock.close()


class FakeDateServer:
    """A loopback HTTP server answering every path with a fixed Date header."""

    def __init__(self, moment: float):
        self.date_header = email.utils.formatdate(moment, usegmt=True)
        self.paths: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _answer(self) -> None:
                outer.paths.append(self.path)
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def date_time_string(self, timestamp=None):  # noqa: D401 - stdlib hook
                return outer.date_header

            do_GET = _answer
            do_HEAD = _answer

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class SntpMathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_installer()

    def test_a_server_behind_the_local_clock_is_a_negative_offset(self) -> None:
        # local send 1000.0, receive 1000.1; the true time at the server is
        # 1003.91, so the local clock is 3.86 s behind (local - reference).
        server = FakeSntpServer(1003.91)
        self.addCleanup(server.close)
        ticks = iter([1000.0, 1000.1])
        offset, rtt = self.module.sntp_query(
            "127.0.0.1", 2.0, now=lambda: next(ticks), port=server.port)
        self.assertAlmostEqual(offset, -3.86, places=5)
        self.assertAlmostEqual(rtt, 0.1, places=5)
        self.assertEqual(server.received[0] & 0x07, 3, "SNTP client mode")
        self.assertEqual(server.received[0] >> 3 & 0x07, 3, "SNTP version 3")

    def test_a_reply_without_a_transmit_stamp_is_refused(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(2.0)
        port = sock.getsockname()[1]
        self.addCleanup(sock.close)

        def answer() -> None:
            try:
                _, peer = sock.recvfrom(64)
                sock.sendto(b"\x1c" + b"\x00" * 47, peer)
            except OSError:
                pass

        threading.Thread(target=answer, daemon=True).start()
        with self.assertRaises(ValueError) as caught:
            self.module.sntp_query("127.0.0.1", 2.0, now=time.time, port=port)
        self.assertIn("transmit timestamp", str(caught.exception))


class HttpDateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_installer()

    def test_the_date_header_offset_uses_the_request_midpoint(self) -> None:
        server = FakeDateServer(2000)
        self.addCleanup(server.close)
        ticks = iter([1000.0, 1000.2])
        offset, header = self.module.http_date_offset(
            server.url, 2.0, now=lambda: next(ticks))
        # The header is a whole second (2000); the local midpoint is 1000.1.
        self.assertAlmostEqual(offset, -999.9, places=5)
        self.assertIn("00:33:20", header)  # epoch 2000
        self.assertEqual(server.paths, ["/"])

    def test_an_answer_without_a_date_header_is_refused(self) -> None:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):  # noqa: N802 - stdlib signature
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                # BaseHTTPRequestHandler.send_response adds a Date only through
                # send_header; strip it by overriding date_time_string.
            def date_time_string(self, timestamp=None):  # noqa: D401
                return ""
            def log_message(self, format, *args):  # noqa: A002
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        with self.assertRaises(ValueError) as caught:
            self.module.http_date_offset(url, 2.0)
        self.assertIn("no Date header", str(caught.exception))


class ReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_installer()

    def test_an_explicit_reference_url_is_asked_for_its_date_header(self) -> None:
        server = FakeDateServer(1500)
        self.addCleanup(server.close)
        offset, label, truncated = self.module.clock_reference(
            server.url, "http://127.0.0.1:1/seed", ntp_servers=())
        self.assertTrue(truncated)
        self.assertIn(server.url, label)
        self.assertGreater(offset, 1_000_000_000)  # local is far ahead of a 1970 epoch

    def test_without_ntp_the_seed_origin_health_date_is_the_reference(self) -> None:
        server = FakeDateServer(1500)
        self.addCleanup(server.close)
        offset, label, truncated = self.module.clock_reference(
            None, f"{server.url}/seed", ntp_servers=())
        self.assertTrue(truncated)
        self.assertIn("/health", label)
        self.assertEqual(server.paths, ["/health"])
        self.assertGreater(offset, 1_000_000_000)


class DecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_installer()

    def test_the_documented_tolerance_is_minus_a_quarter_second_to_plus_three(self) -> None:
        m = self.module
        self.assertEqual(m.CLOCK_TOLERANCE_BEHIND_S, 0.25)
        self.assertEqual(m.CLOCK_TOLERANCE_AHEAD_S, 3.0)
        self.assertAlmostEqual(m.CLOCK_STEP_AHEAD_S, 0.5)
        self.assertTrue(m.clock_in_tolerance(-0.25))
        self.assertTrue(m.clock_in_tolerance(3.0))
        self.assertFalse(m.clock_in_tolerance(-0.26))
        self.assertFalse(m.clock_in_tolerance(3.01))

    def test_a_root_install_steps_anything_less_than_a_quarter_second_ahead(self) -> None:
        m = self.module
        self.assertTrue(m.clock_needs_step(-3.86), "the measured incident steps")
        self.assertTrue(m.clock_needs_step(0.0), "not ahead of the reference steps")
        self.assertTrue(m.clock_needs_step(0.10), "less than 250 ms ahead steps")
        self.assertFalse(m.clock_needs_step(0.25))
        self.assertFalse(m.clock_needs_step(0.50))
        self.assertFalse(m.clock_needs_step(3.0))
        self.assertTrue(m.clock_needs_step(3.01), "too far ahead steps back")


class EnsureClockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_installer()
        self.tmp = tempfile.TemporaryDirectory(prefix="odile-clock-")
        self.addCleanup(self.tmp.cleanup)
        self.scratch = self.module.Layout.scratch(
            root=Path(self.tmp.name), user="clocktest", webapp_port=9150,
            public_url="http://clock.test:9150")
        self.tenant = dataclasses.replace(self.scratch, mode="tenant")

    def run_clock(self, layout, offset, *, truncated=False, setter=None, now=(1000.0,), label="NTP 127.0.0.1"):
        ticks = iter(now)
        calls: list[float] = []

        def default_setter(target: float) -> None:
            calls.append(target)
            raise PermissionError(1, "Operation not permitted")

        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            changed = self.module.ensure_clock(
                layout, "http://127.0.0.1:1/seed", False,
                query=lambda: (offset, label, truncated),
                now=lambda: next(ticks),
                set_clock=setter or default_setter,
            )
        return changed, captured.getvalue(), calls

    def test_a_clock_five_hundred_ms_ahead_is_accepted_without_stepping(self) -> None:
        changed, output, calls = self.run_clock(self.scratch, 0.50)
        self.assertFalse(changed)
        self.assertEqual(calls, [])
        self.assertIn("ok           clock", output)
        self.assertIn("offset +0.50 s", output)

    def test_an_unprivileged_simulation_accepts_within_tolerance_after_a_refused_step(self) -> None:
        changed, output, calls = self.run_clock(self.scratch, -0.10)
        self.assertFalse(changed)
        self.assertTrue(calls, "it tried to step a clock that was not ahead")
        self.assertIn("ok           clock", output)
        self.assertIn("not stepped", output)
        self.assertIn("-0.25 s to +3 s", output)

    def test_a_root_install_steps_the_clock_half_a_second_ahead(self) -> None:
        targets: list[float] = []

        def setter(target: float) -> None:
            targets.append(target)

        changed, output, _ = self.run_clock(
            self.tenant, -3.86, setter=setter, now=(1000.0, 1000.0),
            label="NTP time.cloudflare.com")
        self.assertTrue(changed)
        self.assertEqual(len(targets), 1)
        # local 1000.0, offset -3.86 -> reference 1003.86; target +0.5 ahead.
        self.assertAlmostEqual(targets[0], 1004.36, places=6)
        self.assertIn("set          clock", output)
        self.assertIn("3.86 s behind", output)

    def test_an_http_date_target_clears_the_whole_reference_second(self) -> None:
        targets: list[float] = []
        changed, output, _ = self.run_clock(
            self.tenant, -3.86, truncated=True,
            setter=targets.append, now=(1000.0, 1000.0),
            label="HTTP Date https://odile.fyi/health")
        self.assertTrue(changed)
        # local 1000.0, header second 1003.86 -> top of second 1004.86 + 0.5.
        self.assertAlmostEqual(targets[0], 1005.36, places=6)
        self.assertIn("set          clock", output)

    def test_an_unprivileged_clock_outside_tolerance_refuses_naming_the_clock(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_clock(self.scratch, -3.86, now=(1000.0, 1000.0),
                           label="NTP time.cloudflare.com")
        message = str(caught.exception)
        self.assertIn("clock", message)
        self.assertIn("3.86 s behind", message)
        self.assertIn("NTP time.cloudflare.com", message)
        self.assertIn("tolerance", message)
        self.assertIn("0.25", message)
        self.assertIn("cannot set", message)

    def test_a_root_install_that_cannot_step_a_behind_clock_refuses_it(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_clock(self.tenant, -0.20, now=(1000.0, 1000.0))
        message = str(caught.exception)
        self.assertIn("0.20 s behind", message)
        self.assertIn("clock", message)

    def test_a_second_run_reads_the_stepped_clock_as_within_tolerance(self) -> None:
        targets: list[float] = []
        state = {"offset": -3.86}

        def setter(target: float) -> None:
            targets.append(target)
            # The settable clock now reads reference + 0.5.
            state["offset"] = 0.50

        first_changed, _, _ = self.run_clock(
            self.tenant, state["offset"], setter=setter, now=(1000.0, 1000.0))
        self.assertTrue(first_changed)
        second_changed, output, calls = self.run_clock(
            self.tenant, state["offset"], setter=setter, now=(1000.0,))
        self.assertFalse(second_changed)
        self.assertEqual(len(targets), 1, "the stepped clock is not stepped again")
        self.assertEqual(calls, [])
        self.assertIn("ok           clock", output)

    def test_dry_run_names_the_check_and_queries_nothing(self) -> None:
        called = {"query": False}

        def query():
            called["query"] = True
            return (0.0, "NTP x", False)

        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            changed = self.module.ensure_clock(
                self.tenant, "http://127.0.0.1:1/seed", True, query=query)
        self.assertFalse(changed)
        self.assertFalse(called["query"])
        self.assertIn("would check  the clock", captured.getvalue())


class ImageClockTests(unittest.TestCase):
    """The tenant image runs systemd-timesyncd from the pinned snapshot."""

    def test_the_image_installs_systemd_timesyncd_and_enables_it(self) -> None:
        text = (IMAGE / "sealed-image.sh").read_text(encoding="utf-8")
        include = next(line for line in text.splitlines() if line.startswith("INCLUDE="))
        packages = include.split("=", 1)[1].split(",")
        self.assertIn("systemd-timesyncd", packages)
        self.assertIn('systemctl enable "$unit"', text)
        enable = text.index("for unit in systemd-networkd.service")
        block = text[enable:text.index("; do", enable)]
        self.assertIn("systemd-timesyncd.service", block)
        self.assertIn('"$MNT/etc/systemd/timesyncd.conf"', text)

    def test_the_timesyncd_config_names_trusted_ntp_servers(self) -> None:
        conf = (IMAGE / "timesyncd.conf").read_text(encoding="utf-8")
        self.assertIn("[Time]", conf)
        line = next(line for line in conf.splitlines() if line.startswith("NTP="))
        servers = line.split("=", 1)[1].split()
        self.assertIn("time.cloudflare.com", servers)
        self.assertTrue(any(name.endswith("debian.pool.ntp.org") for name in servers),
                        f"no Debian pool server in {servers}")

    def test_the_production_dry_run_plan_names_the_ntp_client(self) -> None:
        import subprocess
        result = subprocess.run(
            ["bash", str(IMAGE / "sealed-image.sh"), "--dry-run", "--production"],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("systemd-timesyncd", result.stdout)


if __name__ == "__main__":
    unittest.main()
