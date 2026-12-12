#!/usr/bin/python3
"""The v3 home page: the bench-only flag, the two door states, the served route.

The card (`t_a7052e95`) serves `web/home.html` — the Designer's quiet split
(`docs/design/homepage-v3/`) — at `/` on the bench and leaves production's `/`
on the waitlist. Four properties are proved here:

* the template is the comp's page: one `<h1>`, the named regions in document
  order, the deck's links, the access row verbatim, no script, no cookie and no
  third-party request;
* the door state comes from `register_open()`, not from a hard-coded label, so
  the same template renders "Join waitlist" and the band when the door closes
  (the bench door is open, so only a unit render can show it);
* `ODILE_HOME` is the bench unit's line and only the bench unit's: a real
  server started with it answers `/` with the home page, and one without it
  answers `/` with the shipped waitlist.

Run it alone:

    /usr/bin/python3 -m unittest tests.test_home -v
"""

from __future__ import annotations

import http.client
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402

HOME = ROOT / "web" / "home.html"

# The access row, verbatim from docs/CLAIMS.md §1 (D-3). The home page is the
# page that lands its tail; §1a no longer holds it (v3.12a).
ACCESS_ROW = ("No one at Odile holds a key to your machine: no standing key, "
              "no root password, no disk passphrase. The password you chose is "
              "the only sign-in.")

# Every destination the card names. The demo login is absolute and off-site;
# everything else is this app's.
LINKS = ("/register", "/signin", "/verify", "/faq", "/privacy", "/terms",
         "/status", "https://demo.odile.fyi/login")

REGION = re.compile(r'<(?:section|nav|aside|form)\b[^>]*\baria-labelledby="([^"]+)"')


def door_env(**values: str):
    """A context manager that sets `ODILE_*` values and restores the old ones."""
    class _Door:
        def __enter__(self):
            self.saved = {key: os.environ.get(key) for key in values}
            os.environ.update(values)
            return self

        def __exit__(self, *exc):
            for key, value in self.saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            return False

    return _Door()


class PageShapeTests(unittest.TestCase):
    def test_the_page_exists_and_parses(self):
        self.assertTrue(HOME.is_file(), "web/home.html is missing")
        document = HOME.read_text(encoding="utf-8")
        parser = HTMLParser(convert_charrefs=True)  # raises on malformed input
        parser.feed(document)
        parser.close()
        self.assertTrue(document.startswith("<!doctype html>"))
        self.assertIn("</html>", document)

    def test_one_h1_one_header_and_the_landmarks_in_order(self):
        document = HOME.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"<h1\b", document)), 1)
        self.assertEqual(len(re.findall(r"<header\b", document)), 1)
        self.assertEqual(len(re.findall(r"<main\b", document)), 1)
        self.assertEqual(REGION.findall(document),
                         ["hero-h", "own-h", "how-h", "conf-h", "demo-h",
                          "wait-h"])

    def test_no_script_no_cookie_no_third_party_request(self):
        document = HOME.read_text(encoding="utf-8")
        self.assertNotIn("<script", document.lower())
        self.assertNotIn("document.cookie", document)
        for request in ("<img", "@import", "url(http", 'src="http', "src='http"):
            if request == "<img":
                # the plate is one first-party image (spec §4a); no other image
                self.assertEqual(document.count("<img"), 1)
                continue
            self.assertNotIn(request, document, "the page makes a third-party request")
        self.assertIn(
            "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "font-src data:; form-action 'self'; base-uri 'none'", document)

    def test_the_card_s_links_are_all_on_the_rendered_page(self):
        with door_env(ODILE_REGISTER="open"):
            page = app.render_home()
        for link in LINKS:
            self.assertIn('href="%s"' % link, page, link)

    def test_the_static_links_are_in_the_template(self):
        # `/register` arrives through `{{DOOR_HREF}}`; the rest are the
        # template's own anchors.
        document = HOME.read_text(encoding="utf-8")
        for link in ("/signin", "/verify", "/faq", "/privacy", "/terms",
                     "/status", "https://demo.odile.fyi/login"):
            self.assertIn('href="%s"' % link, document, link)

    def test_the_header_puts_register_primary_and_sign_in_secondary(self):
        with door_env(ODILE_REGISTER="open"):
            page = app.render_home()
        header = page[page.index("<header"):page.index("</header>")]
        self.assertIn('<a class="login" href="/signin">Sign in</a>', header)
        self.assertIn('<a class="enter" href="/register">Register</a>', header)

    def test_the_access_row_is_verbatim(self):
        self.assertIn(ACCESS_ROW, HOME.read_text(encoding="utf-8"))

    def test_the_three_icon_links_carry_their_credit(self):
        document = HOME.read_text(encoding="utf-8")
        for link in ("/favicon.ico", "/icon-32.png", "/apple-touch-icon.png"):
            self.assertIn('href="%s"' % link, document)
        self.assertIn("Lucas Cranach the Elder", document)


class CompNumbersTests(unittest.TestCase):
    """The five numbers the Designer's handoff says cannot be rediscovered."""

    def setUp(self) -> None:
        self.document = HOME.read_text(encoding="utf-8")

    def test_the_split_and_the_content_height(self):
        self.assertIn("grid-template-columns:minmax(0,0.74fr) minmax(0,1fr)",
                      self.document)
        self.assertNotIn("100svh", self.document)
        self.assertNotIn("min-height:100vh", self.document)

    def test_the_plate_is_one_ink_frame_and_one_card_mat(self):
        # The two tokens are the one component sheet's (ODL-1049); the plate's
        # own rule stays the page's.
        sheet = (ROOT / "web" / "odile.css").read_text(encoding="utf-8")
        self.assertIn("--frame:4px", sheet)
        self.assertIn("--mat:16px", sheet)
        self.assertIn(
            ".plate img{width:100%;height:auto;background:var(--card);"
            "border:var(--frame) solid var(--ink);padding:var(--mat)}",
            self.document)
        self.assertNotIn("object-fit:cover", self.document)

    def test_the_plate_is_the_whole_canvas(self):
        with door_env(ODILE_REGISTER="open"):
            page = app.render_home()
        self.assertIn('<img src="/bg-ruysch.webp" alt="" width="1400" height="875"',
                      page)

    def test_the_notice_steps_from_18_to_16(self):
        self.assertIn("@media (min-width:981px){.hero-copy .trust{font-size:18px;"
                      "max-width:38ch}}", self.document)
        self.assertIn(".hero-copy .trust{margin:24px 0 0;font-size:16px;",
                      self.document)

    def test_the_primary_action_is_the_landing_variant(self):
        # `.btn`/`.ghost` are the sheet's landing classes now (ODL-1049), at
        # the sheet's `.28em` — the page keeps only its margins and arrows.
        sheet = (ROOT / "web" / "odile.css").read_text(encoding="utf-8")
        self.assertIn("min-height:52px", sheet)
        self.assertIn("font:600 12px/1 var(--text);text-transform:uppercase;"
                      "letter-spacing:.28em", sheet)
        self.assertNotIn(".btn{display:inline-flex", self.document,
                         "the page kept its private copy of the landing button")


class DoorStateTests(unittest.TestCase):
    """`render_home()` is one template, two doors — and the door is not a copy."""

    def test_an_open_door_reads_register_and_ships_no_band(self):
        with door_env(ODILE_REGISTER="open"):
            page = app.render_home()
        self.assertEqual(page.count('href="/register"'), 2,
                         "the header and hero primaries are not both /register")
        self.assertIn(">Register</a>", page)
        self.assertNotIn('href="#waitlist"', page)
        self.assertNotIn('aria-labelledby="wait-h"', page,
                         "the closed door's band is in the open page")
        self.assertNotIn("The waitlist hears first.", page)

    def test_a_closed_door_reads_join_waitlist_and_carries_the_band(self):
        with door_env(ODILE_REGISTER="closed"):
            page = app.render_home()
        self.assertEqual(page.count('href="#waitlist"'), 2,
                         "the header and hero primaries are not both #waitlist")
        self.assertIn(">Join waitlist</a>", page)
        self.assertNotIn('href="/register"', page)
        self.assertIn('aria-labelledby="wait-h"', page)
        self.assertIn("The waitlist hears first.", page)
        self.assertIn('action="/waitlist"', page)
        self.assertIn("method=\"post\"", page)
        # The band keeps the shipped field's attributes and its honeypot
        # (docs/product/HOMEPAGE.md §4.8).
        for attribute in ('type="email"', 'name="email"', "required",
                          'maxlength="254"', 'autocomplete="email"',
                          'inputmode="email"', 'spellcheck="false"'):
            self.assertIn(attribute, page, attribute)
        self.assertIn("Email address", page)
        self.assertIn('name="hp"', page)
        self.assertIn('tabindex="-1"', page)
        self.assertIn('aria-hidden="true"', page)

    def test_an_absent_flag_is_a_closed_door(self):
        saved = os.environ.pop("ODILE_REGISTER", None)
        try:
            page = app.render_home()
        finally:
            if saved is not None:
                os.environ["ODILE_REGISTER"] = saved
        self.assertIn(">Join waitlist</a>", page)
        self.assertIn('aria-labelledby="wait-h"', page)

    def test_the_page_is_noindex_while_it_is_bench_only(self):
        with door_env(ODILE_REGISTER="open"):
            page = app.render_home()
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn("<title>Odile \u2014 your own computer, with an agent "
                      "inside it.</title>", page)
        self.assertIn("Always-on agents running on confidential computers and "
                      "powered by confidential models.", page)


class UnitFlagTests(unittest.TestCase):
    """Only the bench's unit sets `ODILE_HOME`; production's sets nothing."""

    def _lines(self, path: str) -> list[str]:
        text = (ROOT / path).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines()
                if line.strip().startswith("Environment=ODILE_HOME=")]

    def test_the_bench_unit_template_says_home(self):
        self.assertEqual(self._lines("deploy/bench/odile-bench.service.in"),
                         ["Environment=ODILE_HOME=home"])

    def test_the_production_unit_carries_no_home_flag(self):
        self.assertEqual(self._lines("odile.service"), [])


# --------------------------------------------------------------- a real server


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def request(port: int, path: str):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", path, headers={"Connection": "close"})
    response = connection.getresponse()
    data = response.read()
    headers = dict(response.getheaders())
    connection.close()
    return response.status, headers, data


def wait_health(port: int, proc: subprocess.Popen, seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            output = proc.stdout.read().decode() if proc.stdout else ""
            raise RuntimeError("app.py exited: %s" % output)
        try:
            status, _headers, _body = request(port, "/health")
        except OSError:
            time.sleep(0.1)
            continue
        if status == 200:
            return
        time.sleep(0.1)
    raise RuntimeError("app.py did not answer /health")


class ServerBase(unittest.TestCase):
    HOME_ENV: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-home-")
        cls.dir = Path(cls.tmp.name)
        cls.db = cls.dir / "waitlist.db"
        cls.port = free_port()
        env = dict(
            os.environ,
            ODILE_BIND="127.0.0.1",
            ODILE_PORT=str(cls.port),
            ODILE_RATE_LIMIT="1000",
            ODILE_DB=str(cls.db),
            ODILE_ATTEST=str(cls.dir / "attestation.json"),
            ODILE_ROADMAP=str(cls.dir / "roadmap.html"),
            ODILE_TENANT_DOMAIN="test.odile.fyi",
        )
        env.pop("ODILE_HOME", None)
        env.pop("ODILE_REGISTER", None)
        env.update(cls.HOME_ENV)
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")], env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        wait_health(cls.port, cls.proc)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()


class HomeFlagSetTests(ServerBase):
    """The bench's line: `ODILE_HOME=home`, with its door open."""

    HOME_ENV = {"ODILE_HOME": "home", "ODILE_REGISTER": "open"}

    def test_slash_serves_the_homepage(self):
        status, _headers, body = request(self.port, "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("Full agent with full privacy.", text)
        self.assertIn(">Register</a>", text)
        self.assertIn(">Sign in</a>", text)
        self.assertNotIn('aria-labelledby="wait-h"', text)
        self.assertNotIn("Join Waitlist", text)

    def test_index_html_serves_the_same_page(self):
        status, _headers, body = request(self.port, "/index.html")
        self.assertEqual(status, 200)
        with door_env(ODILE_REGISTER="open"):
            self.assertEqual(body.decode("utf-8"), app.render_home())

    def test_the_bench_door_register_is_served(self):
        status, _headers, _body = request(self.port, "/register")
        self.assertEqual(status, 200)

    def test_login_is_served(self):
        status, _headers, _body = request(self.port, "/login")
        self.assertEqual(status, 200)

    def test_a_confirmation_token_still_renders_the_shipped_done_state(self):
        connection = sqlite3.connect(self.db, timeout=10)
        try:
            connection.execute(
                "INSERT INTO waitlist (email, created_at, token) VALUES (?, ?, ?)",
                ("token@example.com", "2026-12-02T00:00:00Z", "tok-home-1"))
            connection.commit()
        finally:
            connection.close()
        status, _headers, body = request(self.port, "/?t=tok-home-1")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("You're on the list.", text)
        self.assertIn("token@example.com", text)
        self.assertNotIn("Open the demo", text)
        self.assertIn('<meta name="robots" content="noindex">', text)


class HomeFlagAbsentTests(ServerBase):
    """Production's shape: no `ODILE_HOME`, so `/` is the shipped waitlist."""

    HOME_ENV = {}

    def test_slash_is_the_waitlist(self):
        status, _headers, body = request(self.port, "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn('action="/waitlist"', text)
        self.assertIn("Join Waitlist", text)
        self.assertNotIn("Full agent with full privacy.</h1>", text)

    def test_the_waitlist_page_is_the_one_render_index_writes(self):
        status, _headers, body = request(self.port, "/")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8"), app.render_index())

    def test_the_bench_only_page_is_not_reachable_from_a_closed_host(self):
        status, _headers, _body = request(self.port, "/register")
        self.assertEqual(status, 302)


if __name__ == "__main__":
    unittest.main()
