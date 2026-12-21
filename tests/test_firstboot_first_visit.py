"""t_d5ce3f13: the first-visit probe reads the whole page, not the seed cap.

ODL-1051 inlined a font into `web/first-visit.html`, which pushed the document
past `MAX_SEED_BYTES = 64 * 1024` and the `<form>` past byte 64 KiB. The
first-boot probe reused that seed cap for its page GET, so it saw 200 and no
form and recorded `ok:false` (`first-visit page did not answer (health 200,
page status 200)`). The seed-body cap stays where it is; the page has its own.
"""

from __future__ import annotations

import http.server
import importlib.util
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRSTBOOT = ROOT / "deploy" / "image" / "odile-firstboot.py"
FIRST_VISIT_HTML = ROOT / "web" / "first-visit.html"
SEED_CAP = 64 * 1024


def load_firstboot():
    spec = importlib.util.spec_from_file_location("firstboot_under_test_first_visit", FIRSTBOOT)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load %s" % FIRSTBOOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FirstVisitPageCapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.firstboot = load_firstboot()

    def _serve_page(self, page: bytes) -> int:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                if self.path == "/health":
                    body = b'{"ok": true}'
                elif self.path == "/first-visit":
                    body = page
                else:
                    body = b""
                self.send_response(200 if body else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def test_a_page_past_the_seed_cap_answers_with_its_form_past_64k(self) -> None:
        padding = b"x" * (70 * 1024)
        page = (b"<html><body><!-- " + padding + b" -->"
                b'<form method="post" action="/first-visit">'
                b'<label for="password">Your sign-in</label></form></body></html>')
        self.assertGreater(len(page), SEED_CAP)
        self.assertGreater(page.index(b"<form"), SEED_CAP)
        self.assertGreater(page.index(b"sign-in"), SEED_CAP)

        port = self._serve_page(page)
        ok, detail = self.firstboot.wait_first_visit(port, seconds=2)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "200")

    def test_the_real_first_visit_template_answers(self) -> None:
        page = FIRST_VISIT_HTML.read_bytes()
        port = self._serve_page(page)
        ok, detail = self.firstboot.wait_first_visit(port, seconds=2)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "200")

    def test_the_seed_body_cap_is_not_widened(self) -> None:
        # The page cap is separate: a seed cache over 64 KiB still truncates
        # at the seed cap and fails to parse, which is the fail-closed shape.
        firstboot = self.firstboot
        import tempfile
        import shutil
        directory = tempfile.mkdtemp(prefix="odile-firstboot-seedcap-")
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        cache = Path(directory) / "seed.json"
        body = ('{"instance_id": "i1", "padding": "' + "y" * (70 * 1024) + '"}').encode()
        self.assertGreater(len(body), SEED_CAP)
        cache.write_bytes(body)
        self.assertIsNone(firstboot.cached_seed_bytes(str(cache), "i1"))


if __name__ == "__main__":
    unittest.main()
