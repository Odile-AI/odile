#!/usr/bin/python3
"""A harness must prove the server it talks to is its own (ODL-1058 follow-up).

`free_port()` binds `127.0.0.1:0`, reads the number and closes the socket, so
between the close and the child's own bind the number belongs to nobody. Under
the 4-lane gate another module can take it; the child dies on `EADDRINUSE` and
a harness that treats the first `/health` 200 as "my service is up" adopts the
stranger. Measured 2026-12-14 at commit `5617c29c`: `test_first_visit` red with
`200 != 409` in the lane run, green in one process.

These tests reproduce that deterministically — no load, no luck:

* a stand-in first-visit-shaped service occupies the exact port the harness's
  next `free_port()` returns, so the collision is certain;
* the harness must retry onto a fresh port, never answer from the stand-in.

The helper's own contract is pinned here too: a bounded number of attempts, a
fresh port per attempt, and a loud failure that names the child's exit.

    /usr/bin/python3 -m unittest discover -s tests -p test_service_harness.py -v
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import test_first_visit  # noqa: E402

#: The helper under test. Imported lazily by the pre-fix collision test, so the
#: RED run of that test is the real `200 != 409` and not an ImportError.
try:  # noqa: SIM105 - an absent helper is the point of the red run
    import service_harness
except ImportError:  # pragma: no cover - only while the card is red
    service_harness = None


class _Stranger(BaseHTTPRequestHandler):
    """A foreign service shaped like the one the harness meant to start.

    `/health` 200 is what the first-visit harness polls; `/first-visit/reset`
    200 is the seeded-state answer the 4-lane gate actually printed where an
    unseeded state answers 409. Every request is recorded, so a test can prove
    the stand-in was ready and reachable.
    """

    hits: list[str] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib shape
        pass

    def do_GET(self) -> None:  # noqa: N802 - stdlib shape
        type(self).hits.append(self.path)
        if self.path == "/health":
            status, body = 200, b"ok\n"
        elif self.path == "/first-visit/reset":
            status, body = 200, b"a seeded state's reset form"
        else:
            status, body = 404, b"a stranger"
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class StrangerOnTheFreePortTests(unittest.TestCase):
    """The exact collision, made certain: a stranger on the harness's port."""

    def setUp(self) -> None:
        _Stranger.hits = []
        self.stranger = ThreadingHTTPServer(("127.0.0.1", 0), _Stranger)
        self.stranger.daemon_threads = True
        self.port = self.stranger.server_address[1]
        threading.Thread(target=self.stranger.serve_forever, daemon=True).start()
        self.addCleanup(self.stranger.server_close)
        self.addCleanup(self.stranger.shutdown)

    def use_stranger_port_once(self):
        """A `free_port` whose *first* answer is the stranger's port."""
        ports = [self.port]
        real = test_first_visit.free_port

        def free_port() -> int:
            return ports.pop(0) if ports else real()

        return free_port

    def test_the_harness_never_answers_from_a_stranger_on_its_port(self) -> None:
        free_port = self.use_stranger_port_once()
        patches = [mock.patch.object(test_first_visit, "free_port", free_port)]
        if service_harness is not None:
            patches.append(mock.patch.object(service_harness, "free_port", free_port))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        harness = test_first_visit.FirstVisitHarness()
        self.addCleanup(harness.close)

        # The stand-in was listening and answered: the collision was live, so a
        # 200 below can only have come from it.
        self.assertIn("/health", _Stranger.hits,
                      "the stand-in never answered: this test proved nothing")
        status, _headers, page = harness.call("GET", "/first-visit/reset")
        self.assertEqual(
            status, 409,
            "the harness adopted the stranger on its port: /first-visit/reset "
            "answered %d from %r" % (status, page[:60]))
        self.assertNotEqual(
            harness.port, self.port,
            "the harness kept the contested port instead of retrying")


class StartOnAFreePortTests(unittest.TestCase):
    """The helper's contract: fresh ports, bounded attempts, a loud failure."""

    #: A child that is really an HTTP service: `/health` is 200, as the
    #: readiness probe requires. `python -m http.server` would answer 404.
    SERVER = (
        "import sys\n"
        "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
        "class Handler(BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        body = b'ok\\n'\n"
        "        self.send_response(200)\n"
        "        self.send_header('Content-Length', str(len(body)))\n"
        "        self.end_headers()\n"
        "        self.wfile.write(body)\n"
        "    def log_message(self, *args):\n"
        "        pass\n"
        "HTTPServer(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()\n"
    )

    #: A child that refuses to serve unless its environment names its own port.
    CHECKED_SERVER = (
        "import os, sys\n"
        "if os.environ.get('ODILE_PORT') != sys.argv[1]:\n"
        "    raise SystemExit(9)\n"
    ) + SERVER

    def setUp(self) -> None:
        if service_harness is None:  # pragma: no cover - the red run
            self.skipTest("service_harness is not written yet")
        self.stranger = ThreadingHTTPServer(("127.0.0.1", 0), _Stranger)
        self.stranger.daemon_threads = True
        self.port = self.stranger.server_address[1]
        threading.Thread(target=self.stranger.serve_forever, daemon=True).start()
        self.addCleanup(self.stranger.server_close)
        self.addCleanup(self.stranger.shutdown)

    def command(self, port: int) -> list[str]:
        return [sys.executable, "-c", self.SERVER, str(port)]

    def test_a_contested_port_is_retried_onto_one_the_child_owns(self) -> None:
        ports = [self.port]
        real = service_harness.free_port

        def free_port() -> int:
            return ports.pop(0) if ports else real()

        with mock.patch.object(service_harness, "free_port", free_port):
            process, port = service_harness.start_on_a_free_port(
                self.command, label="the stand-in server", attempts=3)
        self.addCleanup(service_harness.stop_service, process)
        self.assertNotEqual(port, self.port, "the helper reused the contested port")
        self.assertTrue(
            service_harness.owns_port(process.pid, port),
            "the port the helper returned is not the child's own socket")

    def test_a_child_that_exits_is_retried_a_bounded_number_of_times(self) -> None:
        asked: list[int] = []
        real = service_harness.free_port

        def free_port() -> int:
            asked.append(real())
            return asked[-1]

        with mock.patch.object(service_harness, "free_port", free_port):
            with self.assertRaises(service_harness.ServiceStartError) as caught:
                service_harness.start_on_a_free_port(
                    lambda number: [sys.executable, "-c", "raise SystemExit(3)"],
                    label="the doomed service", attempts=3)
        message = str(caught.exception)
        self.assertIn("the doomed service", message)
        self.assertIn("exited 3", message)
        self.assertEqual(len(asked), 3, "the helper did not stop at three attempts")
        self.assertEqual(len(set(asked)), 3, "the helper reused a port: %r" % (asked,))

    def test_the_env_factory_sees_the_port(self) -> None:
        # A service whose `.env` names the port must get it per attempt, not
        # the port of a first attempt it lost.
        def command(port: int) -> list[str]:
            return [sys.executable, "-c", self.CHECKED_SERVER, str(port)]

        process, port = service_harness.start_on_a_free_port(
            command, env=lambda number: dict(os.environ, ODILE_PORT=str(number)),
            label="the port-reading service")
        self.addCleanup(service_harness.stop_service, process)
        self.assertTrue(service_harness.owns_port(process.pid, port))

        with self.assertRaises(service_harness.ServiceStartError) as caught:
            service_harness.start_on_a_free_port(
                command, env=dict(os.environ, ODILE_PORT="1"), attempts=1,
                label="the mismatched service")
        self.assertIn("exited 9", str(caught.exception))

    def test_owns_port_names_the_child_and_refuses_a_foreign_listener(self) -> None:
        process, port = service_harness.start_on_a_free_port(
            self.command, label="the stand-in server")
        self.addCleanup(service_harness.stop_service, process)
        self.assertTrue(service_harness.owns_port(process.pid, port),
                        "the child's own listening socket was not named")
        self.assertFalse(
            service_harness.owns_port(process.pid, self.port),
            "the child was credited with a listener this process holds")
        self.assertTrue(
            service_harness.owns_port(os.getpid(), self.port),
            "the stranger's listener is in this process and should be named here")


if __name__ == "__main__":
    unittest.main()
