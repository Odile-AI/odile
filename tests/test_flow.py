#!/usr/bin/python3
"""End-to-end checks for the waitlist flow.

Starts the real server against a throwaway database and speaks HTTP to it.
Standard library only, like the app.

    /usr/bin/python3 -m unittest discover -s tests -v
"""
import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
import contextlib
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from service_harness import start_on_a_free_port  # noqa: E402
from test_web_pages import script_rule_problems  # noqa: E402
WRAPPER = os.path.join(ROOT, "deploy", "attest-refresh", "refresh.sh")

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import app  # noqa: E402
from odilectl import dns, health  # noqa: E402


def load_heartbeat():
    """Load `scripts/heartbeat.py` as a module; it is a script, not a package."""
    path = os.path.join(ROOT, "scripts", "heartbeat.py")
    spec = importlib.util.spec_from_file_location("odile_heartbeat_flow", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["odile_heartbeat_flow"] = module
    spec.loader.exec_module(module)
    return module


heartbeat = load_heartbeat()

# A plausible cached report. The measurement is 48 bytes of hex; the timestamp
# has the one shape attest.py writes.
MEASUREMENT = "ab" * 48
FETCHED_AT = "2026-11-07T00:00:00Z"

# CLAIMS.md §3, in order; /verify may not reorder or reword them.
GAPS = (
    "The app layer is not hardware-measured yet.",
    "The console passes through the host.",
    "Odile keeps three powers.",
)

# The release surface is fixed by docs/runbooks/update.md §3: these names are
# the only ones a guest fetches, and the release schema refuses an unknown
# artifact name. `webapp.tar.gz` is optional, so it is absent until a release
# moves the Webapp bundle.
RELEASE_FILES = (
    ("/release.json", "release.json", "application/json"),
    ("/release.json.sig", "release.json.sig", "application/octet-stream"),
    ("/manifest.json", "manifest.json", "application/json"),
    ("/manifest.json.sig", "manifest.json.sig", "application/octet-stream"),
    ("/odile_install.py", "odile_install.py", "text/plain; charset=utf-8"),
    ("/odile_install.py.sig", "odile_install.py.sig", "application/octet-stream"),
    ("/skills.tar.gz", "skills.tar.gz", "application/gzip"),
    ("/webapp.tar.gz", "webapp.tar.gz", "application/gzip"),
)
CORE_RELEASE_FILES = (
    "release.json", "release.json.sig", "manifest.json", "manifest.json.sig",
    "odile_install.py", "odile_install.py.sig", "skills.tar.gz",
)


def start_app(**env_extra):
    """Start the real server on a free loopback port; return (process, port).

    Every caller passes its own temp ODILE_DB. app.py otherwise opens the live
    /var/lib/odile/waitlist.db, which holds real signups (AGENTS.md), and the
    explicit keyword here also beats any ODILE_DB inherited from the shell.
    """
    if "ODILE_DB" not in env_extra:
        raise AssertionError(
            "start_app needs an explicit ODILE_DB; app.py would open the live waitlist.db")
    return start_on_a_free_port(
        lambda port: [sys.executable, os.path.join(ROOT, "app.py")],
        env=lambda port: dict(
            os.environ,
            ODILE_BIND="127.0.0.1",
            ODILE_PORT=str(port),
            ODILE_RATE_LIMIT="1000",
            **env_extra,
        ),
        label="app.py", timeout=10.0, text=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def stop_app(proc) -> None:
    proc.terminate()
    try:
        proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()


def http_request(port, path, method="GET", fields=None, raw=False, host=None,
                 cookies=None):
    """One request to a test server; the body is bytes when raw=True.

    ``host`` sets the Host header explicitly: /verify is host-gated, so a
    test that wants the page rather than the redirect must name the demo host.
    ``cookies`` is the raw `Cookie` header a signed-in test carries.
    """
    body = urllib.parse.urlencode(fields) if fields is not None else None
    headers = {"Content-Type": "application/x-www-form-urlencoded"} if body else {}
    if host is not None:
        headers["Host"] = host
    if cookies:
        headers["Cookie"] = cookies
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers)
    res = conn.getresponse()
    data = res.read()
    conn.close()
    return res, data if raw else data.decode("utf-8")


def write_attestation(path: str, **overrides) -> None:
    """A cached report in the shape attest.py writes, for a test server."""
    data = {
        "available": True,
        "guest": "sev-snp",
        "measurement": MEASUREMENT,
        "report_version": 5,
        "report_size": 1184,
        "fetched_at": FETCHED_AT,
        "report_b64": "",
        "note": "test fixture",
    }
    data.update(overrides)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "waitlist.db")
        cls.attest = os.path.join(cls.tmp.name, "attestation.json")
        write_attestation(cls.attest)
        # Explicit role: /verify is host-gated only in the demo role, and an
        # ODILE_ROLE inherited from the shell must not choose what this tests.
        cls.proc, cls.port = start_app(
            ODILE_DB=cls.db, ODILE_ATTEST=cls.attest, ODILE_ROLE="demo")

    @classmethod
    def tearDownClass(cls):
        stop_app(cls.proc)
        cls.tmp.cleanup()

    @classmethod
    def url(cls, path: str) -> str:
        return "http://127.0.0.1:%d%s" % (cls.port, path)

    def request(self, path, method="GET", fields=None, raw=False, host=None):
        return http_request(self.port, path, method=method, fields=fields, raw=raw,
                            host=host)

    def verify(self, method="GET"):
        """The demo host's /verify: the shape the demo tenant serves."""
        return self.request("/verify", method, host="demo.odile.fyi")

    def signup(self, email="someone@example.com"):
        res, _ = self.request("/waitlist", "POST", {"email": email})
        self.assertEqual(res.status, 303, "a valid signup should redirect")
        location = res.getheader("Location") or ""
        self.assertTrue(location.startswith("/?t="), location)
        return location

    # -- the form ---------------------------------------------------------

    def test_index_offers_the_form(self):
        res, body = self.request("/")
        self.assertEqual(res.status, 200)
        self.assertIn('<form id="join"', body)
        self.assertIn("Join Waitlist", body)
        self.assertNotIn("You're on the list.", body)
        self.assertIn('<meta name="robots" content="index">', body)

    def test_index_has_no_unrendered_placeholders(self):
        _, body = self.request("/")
        self.assertNotIn("{{", body)
        self.assertNotIn("<!--done-->", body)

    # -- success ----------------------------------------------------------

    def test_signup_replaces_the_form_with_a_confirmation(self):
        email = "confirm@example.com"
        location = self.signup(email)
        res, body = self.request(location)
        self.assertEqual(res.status, 200)
        self.assertIn("You're on the list.", body)
        self.assertIn(email, body)
        self.assertIn("Stay tuned for your invite.", body)
        self.assertNotIn("/unsubscribe", body)
        self.assertNotIn("Remove this address", body)
        self.assertIn('<meta name="robots" content="noindex">', body)
        self.assertIn("<title>You&#x27;re on the list", body)

    def test_success_hides_the_email_field_and_join_button(self):
        _, body = self.request(self.signup("gone@example.com"))
        for leftover in ('<form', 'id="email"', 'name="email"', 'type="email"',
                         "Join Waitlist", 'placeholder="you@example.com"'):
            self.assertNotIn(leftover, body, "confirmation still contains %r" % leftover)

    def test_duplicate_signup_returns_the_same_confirmation(self):
        email = "twice@example.com"
        first = self.signup(email)
        second = self.signup(email)
        self.assertEqual(first, second)
        res, body = self.request(second)
        self.assertEqual(res.status, 200)
        self.assertIn("You're on the list.", body)

    # -- the event log ----------------------------------------------------

    def events_for(self, email):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(
                "SELECT e.kind, e.detail FROM events AS e"
                " JOIN waitlist AS w ON w.id = e.waitlist_id"
                " WHERE w.email = ? ORDER BY e.id", (email,)
            ).fetchall()
        finally:
            con.close()

    def test_a_new_signup_writes_exactly_one_event(self):
        email = "event@example.com"
        self.signup(email)
        self.signup(email)          # a duplicate is not a second signup
        events = self.events_for(email)
        self.assertEqual(len(events), 1, events)
        self.assertEqual(events[0][0], "signup")
        self.assertEqual(json.loads(events[0][1]), {"source": "web"})

    def test_a_refused_signup_writes_no_event(self):
        self.request("/waitlist", "POST", {"email": "not-an-email"})
        self.request("/waitlist", "POST", {"email": "bot@example.com", "hp": "spam"})
        self.assertEqual(self.events_for("not-an-email"), [])
        self.assertEqual(self.events_for("bot@example.com"), [])

    def test_removing_an_address_keeps_the_count_not_the_address(self):
        email = "removed@example.com"
        self.signup(email)
        result = run_manage(self.db, "rm", email)
        self.assertEqual(result.returncode, 0, result.stderr)
        con = sqlite3.connect(self.db)
        try:
            self.assertIsNone(
                con.execute("SELECT 1 FROM waitlist WHERE email = ?", (email,)).fetchone())
            columns = [r[1] for r in con.execute("PRAGMA table_info(events)")]
            signups = con.execute(
                "SELECT count(*) FROM events WHERE kind = 'signup'").fetchone()[0]
        finally:
            con.close()
        self.assertNotIn("email", columns, "the log must not keep the address")
        self.assertGreaterEqual(signups, 1, "the signup still counts")

    # -- failure ----------------------------------------------------------

    def test_invalid_email_keeps_the_value_and_marks_the_field(self):
        res, body = self.request("/waitlist", "POST", {"email": "not-an-email"})
        self.assertEqual(res.status, 422)
        self.assertIn("That doesn&#x27;t look like an email address.", body)
        self.assertIn('value="not-an-email"', body)
        self.assertIn('aria-invalid="true"', body)
        self.assertIn('aria-describedby="email-err"', body)
        self.assertIn('id="email-err"', body)
        self.assertIn(" autofocus", body)
        self.assertIn("Join Waitlist", body)

    def test_email_with_a_template_slot_is_echoed_literally(self):
        res, body = self.request("/waitlist", "POST", {"email": "a{{INVALID}}@x"})
        self.assertEqual(res.status, 422)
        self.assertIn('value="a{{INVALID}}@x"', body)
        tag = re.search(r'<input id="email"[^>]*>', body)
        assert tag is not None
        self.assertEqual(tag.group(0).count('aria-invalid="true"'), 1)

    def test_honeypot_is_silent_and_stores_nothing(self):
        res, _ = self.request("/waitlist", "POST", {"email": "bot@example.com", "hp": "spam"})
        self.assertEqual(res.status, 303)
        self.assertEqual(res.getheader("Location"), "/")
        con = sqlite3.connect(self.db)
        row = con.execute("SELECT 1 FROM waitlist WHERE email = 'bot@example.com'").fetchone()
        con.close()
        self.assertIsNone(row)

    # -- no self-service removal ------------------------------------------

    def test_removed_query_falls_back_to_the_plain_form(self):
        res, body = self.request("/?removed=1")
        self.assertEqual(res.status, 200)
        self.assertIn('<form id="join"', body)
        self.assertNotIn("Removed. Nothing kept.", body)

    def test_unsubscribe_endpoint_is_gone(self):
        res, body = self.request("/unsubscribe?t=deadbeef")
        self.assertEqual(res.status, 404)
        self.assertIn("not found", body)

    def test_unknown_token_falls_back_to_the_form(self):
        res, body = self.request("/?t=deadbeef")
        self.assertEqual(res.status, 200)
        self.assertIn('<form id="join"', body)
        self.assertNotIn("You're on the list.", body)

    # -- transport --------------------------------------------------------

    def test_head_has_headers_and_no_body(self):
        res, body = self.request("/", "HEAD")
        self.assertEqual(res.status, 200)
        self.assertEqual(body, "")
        self.assertIn("default-src 'none'", res.getheader("Content-Security-Policy"))
        self.assertEqual(res.getheader("Cache-Control") or "", "no-store")

    def test_oversized_body_is_refused(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", "/waitlist", body=b"x" * 9000,
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        res = conn.getresponse()
        text = res.read().decode("utf-8")
        conn.close()
        self.assertEqual(res.status, 413)
        self.assertIn("too large", text)
        # The refused body is still in the socket, so the answer closes the
        # connection instead of letting it become the next request line.
        self.assertEqual(res.getheader("Connection"), "close")

    def test_a_refused_post_drains_its_body_before_the_next_request(self):
        """405 must consume the body, or the next request on that connection
        parses it as its request line. Measured live on 2026-12-01: a guest's
        heartbeat body made an unrelated GET /roadmap answer 400 (ODL-980)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = b'{"at": 1796115998, "facts": {"versions": {}}, "slug": "odl-probe1"}'
        conn.request("POST", "/heartbeat", body=body,
                     headers={"Content-Type": "application/json"})
        res = conn.getresponse()
        res.read()
        self.assertEqual(res.status, 405)
        conn.request("GET", "/")
        res = conn.getresponse()
        text = res.read().decode("utf-8")
        conn.close()
        self.assertEqual(res.status, 200, text)
        self.assertIn('<form id="join"', text)

    def test_a_refused_post_too_large_to_drain_closes_the_connection(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", "/heartbeat", body=b"x" * 9000,
                     headers={"Content-Type": "application/json"})
        res = conn.getresponse()
        res.read()
        conn.close()
        self.assertEqual(res.status, 405)
        self.assertEqual(res.getheader("Connection"), "close")

    def test_a_malformed_length_closes_instead_of_leaving_bytes(self):
        """A Content-Length the parser cannot read is a body we cannot drain,
        so the refusal closes the connection instead of letting the bytes become
        the next request line on a kept-alive connection (ODL-980 follow-up)."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(
                b"POST /heartbeat HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Content-Type: application/json\r\nContent-Length: nope\r\n"
                b"Connection: keep-alive\r\n\r\n{\"slug\": \"odl-probe1\"}")
            sock.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                chunks.append(chunk)
        text = b"".join(chunks).decode("latin-1")
        self.assertTrue(text.startswith("HTTP/1.1 405"), text[:80])
        self.assertIn("Connection: close", text)

    def _chunked_exchange(self, path, body, content_type):
        """One raw HTTP/1.1 chunked POST, then EOF; return the wire text.

        Chunked means no Content-Length, so a handler that answers without
        consuming the chunks leaves them in the socket. The caller asserts on
        what came back: how many responses, and whether the socket was closed.
        """
        chunk = b"%x\r\n" % len(body) + body + b"\r\n0\r\n\r\n"
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(
                ("POST %s HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 "Content-Type: %s\r\nTransfer-Encoding: chunked\r\n"
                 "Connection: keep-alive\r\n\r\n" % (path, content_type)).encode()
                + chunk)
            sock.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                received = sock.recv(4096)
                if not received:
                    break
                chunks.append(received)
        return b"".join(chunks).decode("latin-1")

    def test_a_chunked_form_refusal_closes_instead_of_leaving_bytes(self):
        """A chunked body has no Content-Length to read by, so the 413 must
        close the connection; on a kept-alive one the leftover chunk became a
        second, unsolicited 400 and swallowed the next request (ODL-980
        follow-up, review round 1)."""
        text = self._chunked_exchange(
            "/waitlist", b"email=chunked@example.com",
            "application/x-www-form-urlencoded")
        self.assertTrue(text.startswith("HTTP/1.1 413"), text[:80])
        self.assertIn("Connection: close", text)
        self.assertEqual(text.count("HTTP/1.1 "), 1, text)
        self.assertNotIn("Bad HTTP/0.9", text)

    def test_a_chunked_recovery_push_closes_instead_of_leaving_bytes(self):
        text = self._chunked_exchange(
            "/tenant/recovery", b'{"slug": "odl-probe1"}', "application/json")
        self.assertTrue(text.startswith("HTTP/1.1 400"), text[:80])
        self.assertIn("Connection: close", text)
        self.assertEqual(text.count("HTTP/1.1 "), 1, text)
        self.assertNotIn("Bad HTTP/0.9", text)

    # -- the proof page ----------------------------------------------------

    def test_verify_page_shows_the_report_and_the_three_gaps(self):
        res, body = self.verify()
        self.assertEqual(res.status, 200)
        self.assertIn("text/html", res.getheader("Content-Type") or "")
        self.assertIn(MEASUREMENT, body, "the full measurement must be on the page")
        self.assertIn(FETCHED_AT, body)
        self.assertIn("version 5, 1184 bytes", body)
        self.assertIn('href="/attestation"', body)
        self.assertIn("./odile-verify https://odile.fyi", body)
        # the AMD chain status, tagged by where it is checked
        self.assertIn("AMD VCEK", body)
        self.assertIn("PASS or FAIL", body)
        self.assertIn("Where it is checked", body)
        self.assertIn("checked from your laptop", body)
        self.assertIn("read from the machine", body)
        self.assertEqual(
            str(body).count("<td>checked from your laptop</td>"),
            3,
            "every check row must keep the ODL-236 tag wording",
        )
        for gap in GAPS:
            self.assertIn(gap, body)
        positions = [body.index(gap) for gap in GAPS]
        self.assertEqual(positions, sorted(positions), "the gaps are out of order")

    def test_verify_on_odile_fyi_redirects_to_the_demo_tenants_own_page(self):
        # ODL-562: HQ's /verify put the demo's tenant sentence over HQ's own
        # guest. The HQ app now answers a 302 to the page where the sentence,
        # the report and the access report are the same machine.
        for method in ("GET", "HEAD"):
            with self.subTest(method=method):
                res, body = self.request("/verify", method, host="odile.fyi")
                self.assertEqual(res.status, 302)
                self.assertEqual(res.getheader("Location"),
                                 "https://demo.odile.fyi/verify")
                self.assertEqual(body, "")
                self.assertEqual(res.getheader("Cache-Control"), "no-store")

    def test_verify_redirect_does_not_depend_on_host_case_or_port(self):
        # The Host header is split on the port and lowercased: a proxy or a
        # curl -H 'Host: ODILE.FYI:443' must get the same answer.
        for host in ("ODILE.FYI", "odile.fyi:443", "127.0.0.1"):
            with self.subTest(host=host):
                res, body = self.request("/verify", host=host)
                self.assertEqual(res.status, 302)
                self.assertEqual(res.getheader("Location"),
                                 "https://demo.odile.fyi/verify")
                self.assertEqual(body, "")

    def test_verify_on_the_demo_host_renders_the_page(self):
        # The DNS fallback (demo.odile.fyi -> HQ with the demo role) must not
        # redirect to itself; case and an explicit port are part of the Host.
        for host in ("demo.odile.fyi", "DEMO.ODILE.FYI:443"):
            with self.subTest(host=host):
                res, body = self.request("/verify", host=host)
                self.assertEqual(res.status, 200)
                self.assertIn("This is Odile's tenant machine", body)
                self.assertIn(MEASUREMENT, body)
                self.assertIn(FETCHED_AT, body)

    def test_verify_page_carries_first_party_script_only_and_no_external_request(self):
        _, body = self.verify()
        self.assertEqual(script_rule_problems(body), [])
        self.assertIsNone(
            re.search(r"<(?:script|link|img)\b[^>]*\b(?:src|href)=[\"']https?://", body, re.I),
            "the page makes an external request")
        self.assertNotIn("url(http", body.replace(" ", "").lower())
        # An <a> is a click, not a request. The page names no host but ours and
        # the demo's own front door: Savio made https://demo.odile.fyi/login
        # the judge's entry surface on 2026-11-14 and /judge retires to a 301.
        allowed = re.compile(r"^https://(?:odile\.fyi|demo\.odile\.fyi)(?:/[^\s\"'<>]*)?$")
        for url in re.findall(r"https?://[^\s\"'<>]+", body):
            self.assertRegex(url, allowed, "the page names an external URL: %s" % url)

    def test_verify_page_names_no_network_record(self):
        # The product tells one story — the pin in the repository. The NEAR
        # testnet anchor left no section, link or vocabulary behind (ODL-421).
        _, body = self.verify()
        self.assertNotIn("testnet", body.lower())
        self.assertNotIn("anchor", body.lower())

    def test_verify_page_has_no_unrendered_placeholders(self):
        _, body = self.verify()
        self.assertNotIn("{{", body)
        self.assertNotIn("}}", body)

    def test_verify_page_prompt_is_decorative(self):
        # Selecting the <pre> must not copy the prompt: a pasted "$" is
        # "command not found", and this command is the page's one action.
        _, body = self.verify()
        self.assertIn('class="prompt" aria-hidden="true"', body)
        self.assertRegex(body, r"\.prompt\{[^}]*user-select:none")

    def test_verify_page_machine_notation_uses_the_machine_face(self):
        # The embedded Cormorant subset carries no U+2192 or U+2026, so a bare
        # arrow or ellipsis falls back to a third serif family. Both carry the
        # mono stack instead.
        _, body = self.verify()
        self.assertIn('<span class="mono">&rarr;</span>', body)
        self.assertIn('<span class="mono">&hellip;</span>', body)
        bare = re.sub(r'<span class="mono">(?:&rarr;|&hellip;)</span>', "", body)
        self.assertNotIn("&rarr;", bare, "an arrow would render in a fallback serif")
        self.assertNotIn("&hellip;", bare, "an ellipsis would render in a fallback serif")

    def test_verify_page_keeps_machine_tokens_whole(self):
        # At 390 a break after the hyphen reads as the start of a new row.
        _, body = self.verify()
        self.assertIn('<span class="nowrap">SHA-256</span>', body)
        self.assertIn('<span class="nowrap"><code>odile-verify.pin</code></span>', body)

    def test_verify_page_adds_no_unapproved_claim(self):
        # The refresh cadence is an implementation detail: docs/CLAIMS.md has
        # no row for it, so the page may not mention it.
        _, body = self.verify()
        self.assertNotIn("cached", body.lower())
        self.assertNotIn("timer", body.lower())

    def test_verify_without_a_report_still_serves_the_page(self):
        os.unlink(self.attest)
        try:
            res, body = self.verify()
        finally:
            write_attestation(self.attest)
        self.assertEqual(res.status, 200)
        self.assertIn("unavailable", body)
        for gap in GAPS:
            self.assertIn(gap, body)

    def test_verify_escapes_a_hostile_measurement(self):
        write_attestation(self.attest, measurement="<script>alert(1)</script>")
        try:
            res, body = self.verify()
        finally:
            write_attestation(self.attest)
        self.assertEqual(res.status, 200)
        self.assertNotIn("<script", body.lower())
        self.assertIn("unavailable", body)

    def test_attestation_is_json_and_matches_the_verify_page(self):
        res, body = self.request("/attestation")
        self.assertEqual(res.status, 200)
        self.assertIn("application/json", res.getheader("Content-Type") or "")
        data = json.loads(body)
        self.assertEqual(data["measurement"], MEASUREMENT)
        _, page_body = self.verify()
        self.assertIn(data["measurement"], page_body)

    # -- the FAQ -----------------------------------------------------------

    def test_faq_page_states_the_three_gaps_before_the_first_question(self):
        res, body = self.request("/faq")
        self.assertEqual(res.status, 200)
        self.assertIn("text/html", res.getheader("Content-Type") or "")
        for gap in GAPS:
            self.assertIn(gap, body)
        positions = [body.index(gap) for gap in GAPS]
        self.assertEqual(positions, sorted(positions), "the gaps are out of order")
        self.assertIn("<dt>", body, "the FAQ has no questions")
        self.assertLess(max(positions), body.index("<dt>"),
                        "the gaps come after the first question")

    def test_faq_page_carries_first_party_script_only_and_no_external_request(self):
        _, body = self.request("/faq")
        self.assertEqual(script_rule_problems(body), [])
        self.assertIsNone(
            re.search(r"<(?:script|link|img)\b[^>]*\b(?:src|href)=[\"']https?://", body, re.I),
            "the page makes an external request")
        self.assertEqual(re.findall(r"https?://[^\s\"'<>]+", body), [],
                         "the page names an external URL")

    def test_faq_page_has_no_unrendered_placeholders(self):
        _, body = self.request("/faq")
        self.assertNotIn("{{", body)
        self.assertNotIn("}}", body)

    def test_the_list_links_to_the_faq_in_both_states(self):
        _, body = self.request("/")
        self.assertIn('href="/faq"', body, "the landing page does not offer the FAQ")
        _, done = self.request(self.signup("faq@example.com"))
        self.assertIn('href="/faq"', done, "the confirmation does not offer the FAQ")

    def test_the_legal_pages_carry_first_party_script_only_and_no_cookie(self):
        for path, title in (
            ("/privacy", "Privacy \u2014 Odile"),
            ("/terms", "Terms \u2014 Odile"),
        ):
            with self.subTest(path=path):
                res, body = self.request(path)
                self.assertEqual(res.status, 200)
                self.assertIn("<title>%s</title>" % title, body)
                self.assertIn("text/html", res.getheader("Content-Type") or "")
                self.assertEqual(script_rule_problems(body), [])
                self.assertIsNone(res.getheader("Set-Cookie"), "a legal page set a cookie")
                self.assertEqual(re.findall(r"https?://[^\s\"'<>]+", body), [],
                                 "the page names an external URL")
                self.assertNotIn("{{", body)
                self.assertNotIn("}}", body)

    def test_the_list_links_to_privacy_and_terms_in_both_states(self):
        for path in ("/privacy", "/terms"):
            with self.subTest(path=path):
                _, body = self.request("/")
                self.assertIn('href="%s"' % path, body,
                              "the landing page does not offer %s" % path)
        _, done = self.request(self.signup("legal@example.com"))
        for path in ("/privacy", "/terms"):
            self.assertIn('href="%s"' % path, done,
                          "the confirmation does not offer %s" % path)

    def test_abuse_is_a_permanent_redirect_to_the_terms(self):
        # ODL-903 retires the page: it repeated privacy and terms in a
        # police-blotter tone, and Savio asked for it gone (2026-11-14). The
        # address stays, so a 301 — not a 404, and not the signup flow's 303.
        # The query string is not carried; HEAD matters as much as GET.
        for path in ("/abuse", "/abuse?x=1"):
            with self.subTest(path=path):
                res, body = self.request(path)
                self.assertEqual(res.status, 301)
                self.assertEqual(res.getheader("Location"), "/terms")
                self.assertEqual(body, "")
        res, body = self.request("/abuse", "HEAD")
        self.assertEqual(res.status, 301)
        self.assertEqual(res.getheader("Location"), "/terms")
        self.assertEqual(body, "")


    # -- the judge page and the verifier bundle -------------------------

    def test_first_visit_preview_is_a_read_only_screen(self):
        res, body = self.request("/first-visit-preview")
        body = body.decode() if isinstance(body, bytes) else body
        self.assertEqual(res.status, 200)
        self.assertIn("text/html", res.getheader("Content-Type") or "")
        self.assertIn("<title>First visit — Odile</title>", body)
        # B-once (ODL-925): the first visit is a login; the preview mirrors it.
        # ODL-1018 (D2-A, D3-A, D1-A) re-cuts the mirrored state: no lede, no
        # sign-in name, no no-2FA footer; one hint and the reset line as plain
        # text (the preview cannot link a machine route).
        self.assertIn("<h1>Sign in</h1>", body)
        self.assertNotIn("The first sign-in shows your recovery code once", body)
        self.assertNotIn("Sign-in name", body)
        self.assertNotIn("2FA", body)
        self.assertIn("The password you chose when you registered.", body)
        self.assertIn("Forgot it? Use your recovery code.", body)
        self.assertNotIn('href="/first-visit/reset"', body)
        # Read-only means exactly that: no form, no field, no inline or
        # third-party script.
        self.assertNotIn("<form", body.lower())
        self.assertNotIn("<input", body.lower())
        self.assertEqual(script_rule_problems(body), [])
        self.assertIsNone(
            re.search(r"<(?:script|link|img)\b[^>]*\b(?:src|href)=[\"']https?://",
                      body, re.I),
            "the page makes an external request")
        self.assertIn('type="button" disabled', body)
        self.assertIn('href="https://demo.odile.fyi/login"', body)
        self.assertNotIn("{{", body)

    def test_judge_is_a_permanent_redirect_to_the_tenant_sign_in(self):
        # /judge is printed on the title and end cards of the posted demo cut,
        # so the retirement is a 301 to the tenant's own sign-in — not a 404,
        # and not the signup flow's 303. The query string is not carried: the
        # target is one page, not a second front door to this service. HEAD
        # matters as much as GET: a link checker or `curl -I` must see it.
        for path in ("/judge", "/judge?x=1"):
            with self.subTest(path=path):
                res, body = self.request(path)
                self.assertEqual(res.status, 301)
                self.assertEqual(res.getheader("Location"),
                                 "https://demo.odile.fyi/login")
                self.assertEqual(body, "")
        res, body = self.request("/judge", "HEAD")
        self.assertEqual(res.status, 301)
        self.assertEqual(res.getheader("Location"), "https://demo.odile.fyi/login")
        self.assertEqual(body, "")

    def test_verify_page_offers_the_verifier_bundle(self):
        _, body = self.verify()
        self.assertIn("https://odile.fyi/odile-verify.tar.gz", body)
        self.assertIn("tar xzf odile-verify.tar.gz", body)
        self.assertIn("./odile-verify https://odile.fyi", body)
        self.assertEqual(len(re.findall(r"state state-[a-z]+", body)), 1)

    def test_verify_page_names_the_tenant_machine_and_links_to_the_login(self):
        # ODL-503 moved the public demo onto Odile's tenant machine, so the
        # demo block quotes the v3.8b deck row verbatim. Savio's 2026-11-14
        # decision makes the tenant's login page the judge's entry surface;
        # the header and foot links go there, not to the retiring /judge.
        _, body = self.verify()
        self.assertIn("This is Odile's tenant machine", body)
        self.assertIn("Odile holds this machine's boot key and can log in.", body)
        self.assertNotIn("It is not a tenant machine", body)
        self.assertEqual(body.count('href="https://demo.odile.fyi/login"'), 2)

    def test_verify_page_carries_no_retired_demo_note(self):
        # ODL-503 moved the public demo to the tenant; HQ's /verify is the
        # landing machine's proof page. The retired note promised a 00:00 UTC
        # reset the demo no longer has, and docs/CLAIMS.md v3.8b says the
        # opposite ("There is no nightly reset"), so the page drops it
        # (t_9c2d31f1).
        _, body = self.verify()
        self.assertNotIn("resets daily", body)
        self.assertNotIn("00:00 UTC", body)
        self.assertNotIn("This demo comes back without you", body)

    def test_the_bundle_extracts_and_the_verifier_runs(self):
        import io
        import tarfile
        import tempfile
        raw = urllib.request.urlopen(self.url("/odile-verify.tar.gz"), timeout=5).read()
        with tempfile.TemporaryDirectory() as tmp:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
                names = set(tar.getnames())
                self.assertIn("odile-verify/odile-verify", names)
                self.assertIn("odile-verify/tools/snp_report.py", names)
                self.assertIn("odile-verify/odile-verify.pin", names)
                self.assertIn("odile-verify/tests/fixtures/amd/ark.pem", names)
                self.assertIn("odile-verify/tests/fixtures/amd/ask.pem", names)
                # The chip-specific VCEK is fetched from AMD's KDS for the
                # report's chip and TCB; it is not published in the bundle.
                self.assertNotIn("odile-verify/tests/fixtures/amd/vcek.pem", names)
                tar.extractall(tmp)
            report = os.path.join(ROOT, "tests", "fixtures", "verify",
                                  "synthetic-report.json")
            with open(report, encoding="utf-8") as handle:
                expected = json.load(handle)["measurement"]
            result = subprocess.run(
                [sys.executable, os.path.join(tmp, "odile-verify", "odile-verify"),
                 "--report", report, "--expect", expected],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS", result.stdout)

    # -- the published signing key -----------------------------------------

    def test_signing_key_is_served_byte_for_byte(self):
        # CLAIMS.md §4.6 sends a stranger to this URL. The body must be the
        # committed key itself, not a second copy that can drift.
        with open(os.path.join(ROOT, "installer", "odile-signing-key.pub"), "rb") as handle:
            expected = handle.read()
        with urllib.request.urlopen(self.url("/odile-signing-key.pub"), timeout=5) as res:
            served = res.read()
            self.assertEqual(res.status, 200)
            self.assertEqual(res.headers.get("Content-Type"), "application/x-pem-file")
            self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(res.headers.get("Cache-Control"), "public, max-age=300")
        self.assertEqual(served, expected,
                         "the served key differs from installer/odile-signing-key.pub")
        self.assertTrue(served.startswith(b"-----BEGIN PUBLIC KEY-----\n"))

    def test_signing_key_head_has_the_headers_and_no_body(self):
        res, body = self.request("/odile-signing-key.pub", "HEAD")
        self.assertEqual(res.status, 200)
        self.assertEqual(body, "")
        self.assertEqual(res.getheader("Content-Type"), "application/x-pem-file")
        self.assertEqual(res.getheader("Cache-Control"), "public, max-age=300")

    def test_no_other_path_serves_the_key_file(self):
        # The route is one exact path; the installer directory stays unlisted.
        for path in ("/odile-signing-key.pub/",
                     "/installer/odile-signing-key.pub",
                     "/../installer/odile-signing-key.pub"):
            with self.subTest(path=path):
                res, _ = self.request(path)
                self.assertEqual(res.status, 404)

    # -- the signed release ------------------------------------------------

    def test_release_is_served_from_the_deployed_tree_byte_for_byte(self):
        # docs/runbooks/update.md §3: the guest fetches these exact names and
        # hashes the bytes against the signed release document. A transformed
        # byte is a refused update, so the body must be the file itself.
        release = os.path.join(ROOT, "release")
        seen = []
        for path, name, ctype in RELEASE_FILES:
            source = os.path.join(release, name)
            if not os.path.exists(source):
                continue
            seen.append(name)
            with open(source, "rb") as handle:
                expected = handle.read()
            res, served = self.request(path, raw=True)
            self.assertEqual(res.status, 200, "%s is not served" % path)
            self.assertEqual(served, expected,
                             "%s differs from the committed release" % path)
            self.assertEqual(res.getheader("Content-Length"), str(len(expected)))
            self.assertEqual(res.getheader("Content-Type"), ctype)
            self.assertEqual(res.getheader("Cache-Control"), "no-store")
            self.assertEqual(res.getheader("X-Content-Type-Options"), "nosniff")
        # update.md §3 names `webapp.tar.gz` as optional: "present only in a
        # release that moves the bundle". A cut may carry it — and `apply`
        # refuses a bundle-changing move without it — or omit it, as
        # 2026.11.28-1 does (installer and skills only; no checkout of the
        # branch carries the 16 MB bundle). So the served set is CORE plus at
        # most that one documented extra — never fewer, never anything else.
        optional = {"webapp.tar.gz"}
        self.assertLessEqual(set(CORE_RELEASE_FILES), set(seen),
                             "the committed release is incomplete")
        self.assertEqual(sorted(set(seen) - set(CORE_RELEASE_FILES) - optional), [],
                         "the committed release carries an undocumented artifact")

    def test_the_release_document_names_the_bytes_that_are_served(self):
        res, raw = self.request("/release.json", raw=True)
        self.assertEqual(res.status, 200)
        document = json.loads(raw)
        self.assertEqual(document["product"], "odile")
        self.assertEqual(document["manifest"]["url"], "manifest.json")
        _, manifest = self.request("/manifest.json", raw=True)
        self.assertEqual(hashlib.sha256(manifest).hexdigest(),
                         document["manifest"]["sha256"],
                         "the served manifest is not the one the release names")
        for name, spec in sorted(document["artifacts"].items()):
            with self.subTest(artifact=name):
                source = os.path.join(ROOT, "release", spec["url"])
                if not os.path.exists(source):
                    # `webapp.tar.gz` is a build product (`.gitignore`): a cut
                    # that moves the bundle names it and publishes it in the
                    # archive, but no checkout carries the 18 MB file. The
                    # byte-for-byte test above skips it the same way; a missing
                    # core artifact is caught by CORE_RELEASE_FILES there, and
                    # tests/test_update_release.py cuts the tarball itself.
                    self.assertEqual(name, "webapp",
                                     "%s is named by the release but absent from release/" % name)
                    res, _ = self.request("/" + spec["url"], raw=True)
                    self.assertEqual(res.status, 404, name)
                    continue
                res, body = self.request("/" + spec["url"], raw=True)
                self.assertEqual(res.status, 200, name)
                self.assertEqual(len(body), spec["size"], name)
                self.assertEqual(hashlib.sha256(body).hexdigest(), spec["sha256"], name)

    def test_the_served_release_verifies_against_the_published_key(self):
        # The route serves the signed release, not a placeholder: both detached
        # signatures verify with the key the recovery kit carries.
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("release.json", "manifest.json"):
                for suffix in ("", ".sig"):
                    _, body = self.request("/" + name + suffix, raw=True)
                    with open(os.path.join(tmp, name + suffix), "wb") as handle:
                        handle.write(body)
                result = subprocess.run(
                    [sys.executable, os.path.join(ROOT, "scripts", "manifest.py"),
                     "verify",
                     "--manifest", os.path.join(tmp, name),
                     "--signature", os.path.join(tmp, name + ".sig"),
                     "--pubkey", os.path.join(ROOT, "installer", "odile-signing-key.pub")],
                    capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("signature: OK", result.stdout)

    def test_the_served_installer_verifies_from_the_bundle_alone(self):
        # ODL-332 follow-up: a stranger who downloads the installer, its
        # detached signature and the published key from the release URLs must
        # pass --verify-signature without the repository. The signature route
        # is the missing piece; the key route is CLAIMS.md §4.6's.
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("odile_install.py", "odile_install.py.sig",
                         "odile-signing-key.pub"):
                res, body = self.request("/" + name, raw=True)
                self.assertEqual(res.status, 200, "%s is not served" % name)
                with open(os.path.join(tmp, name), "wb") as handle:
                    handle.write(body)
            result = subprocess.run(
                [sys.executable, os.path.join(tmp, "odile_install.py"),
                 "--verify-signature",
                 "--pubkey", os.path.join(tmp, "odile-signing-key.pub")],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("signature: OK", result.stdout)

    def test_the_release_key_copy_is_the_published_key(self):
        # release/ is mirrorable as one directory; its key must be the one the
        # installer and the /odile-signing-key.pub route read.
        with open(os.path.join(ROOT, "installer", "odile-signing-key.pub"), "rb") as handle:
            published = handle.read()
        with open(os.path.join(ROOT, "release", "odile-signing-key.pub"), "rb") as handle:
            carried = handle.read()
        self.assertEqual(carried, published,
                         "release/odile-signing-key.pub differs from installer/odile-signing-key.pub")

    def test_the_release_names_the_committed_installer_pair(self):
        # The download a stranger gets must be the pair this tree signs. A
        # release cut before an installer re-embed names older bytes, so
        # --verify-signature fails on the release copy while the checkout is
        # green (measured on 2026.11.09-1, re-cut by ODL-234's follow-up).
        with open(os.path.join(ROOT, "release", "release.json"), "rb") as handle:
            document = json.load(handle)
        with open(os.path.join(ROOT, "release", "manifest.json"), "rb") as handle:
            manifest = json.load(handle)
        with open(os.path.join(ROOT, "installer", "odile_install.py"), "rb") as handle:
            installer = handle.read()
        digest = hashlib.sha256(installer).hexdigest()
        self.assertEqual(document["artifacts"]["installer"]["sha256"], digest,
                         "release.json does not name the committed installer")
        self.assertEqual(document["artifacts"]["installer"]["size"], len(installer))
        self.assertEqual(manifest["installer_sha256"], digest,
                         "the release manifest does not name the committed installer")
        for name in ("odile_install.py", "odile_install.py.sig"):
            with open(os.path.join(ROOT, "installer", name), "rb") as handle:
                committed = handle.read()
            with open(os.path.join(ROOT, "release", name), "rb") as handle:
                carried = handle.read()
            self.assertEqual(carried, committed,
                             "release/%s differs from installer/%s" % (name, name))

    def test_the_release_skills_bundle_carries_every_tenant_skill(self):
        # The skills tarball is the app layer a guest applies, keyed relative
        # to $HERMES_HOME/skills. A bundle cut before a skill was embedded
        # leaves that skill off the machine even though every pin inside the
        # installer still matches (ODL-234's follow-up).
        with open(os.path.join(ROOT, "release", "skills.tar.gz"), "rb") as handle:
            bundle = handle.read()
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            names = set(archive.getnames())
        for skill in ("odile-first-run", "odile-help", "odile-recipes"):
            self.assertIn(skill + "/SKILL.md", names,
                          "%s/SKILL.md is not in the release bundle" % skill)

    def test_no_other_path_serves_the_release_directory(self):
        for path in ("/release", "/release/", "/release/skills.tar.gz.bak",
                     "/release/../app.py", "/app.py", "/odile_install.py.bak",
                     "/release.json/"):
            with self.subTest(path=path):
                res, _ = self.request(path)
                self.assertEqual(res.status, 404)

    def test_release_head_has_the_headers_and_no_body(self):
        res, body = self.request("/manifest.json", "HEAD")
        self.assertEqual(res.status, 200)
        self.assertEqual(body, "")
        self.assertEqual(res.getheader("Content-Type"), "application/json")
        self.assertEqual(res.getheader("Cache-Control"), "no-store")
        self.assertEqual(
            res.getheader("Content-Length"),
            str(os.path.getsize(os.path.join(ROOT, "release", "manifest.json"))))


class TenantVerify(unittest.TestCase):
    """ODILE_ROLE=tenant: /verify is the machine's own page, on any Host.

    The redirect is a demo-role (HQ) answer only. A tenant machine has no
    demo page to send a reader to, and its page is already the machine's own:
    the report, the access report and the public sentence are one machine.
    """

    AT = "2026-11-11T10:00:00Z"
    ROWS = (
        "  usable keys    PASS  0 usable user keys; every authorized_keys line is the measured boot key",
        "  boot key       PASS  ssh-ed25519 SHA256:LLwDfYyE3VMc9T9o+XvydfNzrXxyzaQ2lysSxCSSEWA; public key only",
        "  seal           PASS  policy 0x30000; seal_id strict-bench-v1; measurement " + "a" * 96,
        "  sign-in hash   PASS  scrypt hash present in /home/odile/.hermes/.env; no plaintext password",
        "  operator key   PASS  none (authorized_keys: 1 line(s), the measured throwaway)",
    )
    SUMMARY = ("PASS \u2014 five checks: zero usable user keys, the throwaway boot key, "
               "the seal, the sign-in hash, no operator key.")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "waitlist.db")
        cls.attest = os.path.join(cls.tmp.name, "attestation.json")
        cls.report = os.path.join(cls.tmp.name, "access-report.txt")
        write_attestation(cls.attest)
        with open(cls.report, "w", encoding="utf-8") as handle:
            handle.write("read from your machine, %s\n" % cls.AT)
            handle.write("verify_and_unlock \u2014 access report\n\n")
            handle.write("\n".join(cls.ROWS) + "\n\n")
            handle.write("  %s\n" % cls.SUMMARY)
        cls.proc, cls.port = start_app(
            ODILE_DB=cls.db, ODILE_ATTEST=cls.attest,
            ODILE_ROLE="tenant", ODILE_ACCESS_REPORT=cls.report)

    @classmethod
    def tearDownClass(cls):
        stop_app(cls.proc)
        cls.tmp.cleanup()

    def request(self, path, method="GET", host=None):
        return http_request(self.port, path, method=method, host=host)

    def test_a_tenant_renders_its_own_page_on_every_host(self):
        # No redirect: a tenant's /verify is not the demo's page, so the
        # odile.fyi Host must answer with this machine's own report.
        for host in ("odile.fyi", "demo.odile.fyi"):
            with self.subTest(host=host):
                res, body = self.request("/verify", host=host)
                self.assertEqual(res.status, 200)
                self.assertIn(MEASUREMENT, body)
                self.assertIn(FETCHED_AT, body)
                self.assertIn("read from your machine", body)
                self.assertIn("usable keys    PASS", body)
                self.assertIn("No one at Odile can log in unless you grant it.", body)
                self.assertNotIn("This is Odile's tenant machine", body)
                self.assertNotIn("from a test machine", body)

    def test_a_tenant_page_keeps_the_three_gaps(self):
        _, body = self.request("/verify", host="odile.fyi")
        for gap in GAPS:
            self.assertIn(gap, body)
        positions = [body.index(gap) for gap in GAPS]
        self.assertEqual(positions, sorted(positions), "the gaps are out of order")

    def test_a_tenant_head_verify_has_no_body(self):
        res, body = self.request("/verify", "HEAD", host="odile.fyi")
        self.assertEqual(res.status, 200)
        self.assertEqual(body, "")


class ReleaseServing(unittest.TestCase):
    """The release route against a directory the test owns, so it can change."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.release = os.path.join(cls.tmp.name, "release")
        os.makedirs(cls.release)
        # The app opens and migrates a database at startup; keep it away from
        # /var/lib/odile/waitlist.db, which holds real signups.
        cls.proc, cls.port = start_app(
            ODILE_RELEASE_DIR=cls.release,
            ODILE_DB=os.path.join(cls.tmp.name, "waitlist.db"),
            ODILE_ATTEST=os.path.join(cls.tmp.name, "attestation.json"),
        )

    @classmethod
    def tearDownClass(cls):
        stop_app(cls.proc)
        cls.tmp.cleanup()

    def setUp(self):
        for name in os.listdir(self.release):
            os.unlink(os.path.join(self.release, name))

    def write(self, name: str, data: bytes) -> None:
        with open(os.path.join(self.release, name), "wb") as handle:
            handle.write(data)

    def get(self, path):
        return http_request(self.port, path, raw=True)

    def test_a_replaced_release_is_served_without_a_restart(self):
        # A release is never served stale: each request reads the directory,
        # so publishing a new release needs no service restart.
        first_doc = b'{"release": "2026.11.08-1"}\n'
        second_doc = b'{"release": "2026.11.08-2", "notes": "a longer document"}\n'
        self.write("release.json", first_doc)
        res, first = self.get("/release.json")
        self.assertEqual((res.status, first), (200, first_doc))
        self.write("release.json", second_doc)
        res, second = self.get("/release.json")
        self.assertEqual(res.status, 200)
        self.assertEqual(second, second_doc)
        self.assertEqual(res.getheader("Cache-Control"), "no-store")
        self.assertEqual(res.getheader("Content-Length"), str(len(second_doc)))

    def test_a_missing_file_is_a_404_not_a_500(self):
        self.write("release.json", b"{}\n")
        for path in ("/release.json.sig", "/manifest.json", "/skills.tar.gz"):
            with self.subTest(path=path):
                res, body = self.get(path)
                self.assertEqual(res.status, 404)
                self.assertEqual(body, b"not found\n")
                self.assertEqual(res.getheader("Cache-Control"), "no-store")

    def test_a_file_with_another_name_is_not_served(self):
        # The release names fixed artifacts; a stray file in the directory is
        # not a URL. `webapp.tar.gz` is the optional fourth artifact.
        self.write("app.py", b"print('not a release artifact')\n")
        self.write("webapp.tar.gz", b"a webapp bundle")
        for path in ("/app.py", "/release/app.py", "/other.tar.gz"):
            with self.subTest(path=path):
                res, _ = self.get(path)
                self.assertEqual(res.status, 404)
        res, body = self.get("/webapp.tar.gz")
        self.assertEqual((res.status, body), (200, b"a webapp bundle"))
        self.assertEqual(res.getheader("Content-Type"), "application/gzip")

    def test_a_missing_release_directory_is_a_404_not_a_500(self):
        os.rmdir(self.release)
        try:
            res, body = self.get("/release.json")
        finally:
            os.makedirs(self.release)
        self.assertEqual((res.status, body), (404, b"not found\n"))

# ---------------------------------------------------------------- schema v2

LEGACY_SCHEMA = """
CREATE TABLE waitlist (
    id           INTEGER PRIMARY KEY,
    email        TEXT    NOT NULL UNIQUE,
    created_at   TEXT    NOT NULL,
    token        TEXT    NOT NULL UNIQUE,
    source       TEXT    NOT NULL DEFAULT 'web',
    unsubscribed INTEGER NOT NULL DEFAULT 0
);
"""


def iso(days_ago: float = 0) -> str:
    when = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_legacy_db(path: str, rows=()) -> None:
    """A pre-v2 database: one table, holding the signups made before the spine."""
    con = sqlite3.connect(path)
    con.executescript(LEGACY_SCHEMA)
    for n, (email, created_at) in enumerate(rows, 1):
        con.execute(
            "INSERT INTO waitlist (email, created_at, token) VALUES (?, ?, ?)",
            (email, created_at, "token-%02d" % n),
        )
    con.commit()
    con.close()


def run_manage(db_path: str, *args):
    env = dict(os.environ, ODILE_DB=db_path)
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "manage.py"), *args],
        env=env, capture_output=True, text=True, timeout=30,
    )


class Migration(unittest.TestCase):
    """The v3 schema on a copy of a v2 database, a v1 database, and an empty file."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "waitlist.db")

    def tearDown(self):
        self.tmp.cleanup()

    def migrate(self):
        result = run_manage(self.db, "migrate")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def connect(self):
        return sqlite3.connect(self.db)

    def tables(self):
        con = self.connect()
        try:
            return {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            con.close()

    def test_migrate_builds_the_spine_and_keeps_the_signups(self):
        make_legacy_db(self.db, [
            ("first@example.com", "2026-11-04T06:12:06Z"),
            ("second@example.com", "2026-11-04T08:34:06Z"),
        ])
        result = self.migrate()
        self.assertTrue(
            {"waitlist", "tenants", "claims", "events", "grants"} <= self.tables(),
            self.tables())
        con = self.connect()
        try:
            signups = con.execute(
                "SELECT email, created_at, source, unsubscribed FROM waitlist ORDER BY id"
            ).fetchall()
            events = con.execute(
                "SELECT waitlist_id, kind, created_at, detail FROM events ORDER BY id"
            ).fetchall()
            version = con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(signups, [
            ("first@example.com", "2026-11-04T06:12:06Z", "web", 0),
            ("second@example.com", "2026-11-04T08:34:06Z", "web", 0),
        ])
        self.assertEqual(
            [(row[0], row[1], row[2], json.loads(row[3])) for row in events],
            [
                (1, "signup", "2026-11-04T06:12:06Z", {"source": "web"}),
                (2, "signup", "2026-11-04T08:34:06Z", {"source": "web"}),
            ])
        self.assertEqual(version, 4)
        self.assertIn("backfilled 2 signup event(s)", result.stdout)

    def test_migrate_twice_changes_nothing(self):
        make_legacy_db(self.db, [("twice@example.com", "2026-11-04T06:12:06Z")])
        self.migrate()
        before = self.connect()
        try:
            waitlist = before.execute(
                "SELECT email, created_at, token FROM waitlist ORDER BY id").fetchall()
            events = before.execute("SELECT count(*) FROM events").fetchone()[0]
        finally:
            before.close()
        second = self.migrate()
        self.assertIn("already present", second.stdout)
        after = self.connect()
        try:
            self.assertEqual(
                after.execute("SELECT email, created_at, token FROM waitlist ORDER BY id").fetchall(),
                waitlist)
            self.assertEqual(after.execute("SELECT count(*) FROM events").fetchone()[0], events)
        finally:
            after.close()
        self.assertNotIn("backfilled", second.stdout)

    def test_migrate_twice_on_a_v2_copy_adds_release_and_keeps_rows(self):
        """A copy of the live schema gains `release`; a second run is a no-op.

        The live database is a v2 spine with tenants in it. Reproduce that
        shape by building the current schema and taking the new column away,
        then run the real `manage.py migrate` twice: the first run adds the
        column, the second says every table is already present, and the
        existing tenant row is byte-for-byte the same.
        """
        import app

        con = sqlite3.connect(self.db)
        try:
            con.executescript(app.SCHEMA)
            con.execute("ALTER TABLE tenants DROP COLUMN release")
            con.execute("PRAGMA user_version = 2")
            con.execute(
                "INSERT INTO tenants (slug, email, created_at, state, plan)"
                " VALUES ('odl-aa11bb', 'ada@example.com', ?, 'invited', 'plus')",
                (iso(),),
            )
            con.commit()
        finally:
            con.close()

        first = self.migrate()
        self.assertIn("migrate: ok", first.stdout)
        self.assertIn("added tenants.release", first.stdout)
        second = self.migrate()
        self.assertIn("already present", second.stdout)
        self.assertNotIn("added tenants.release", second.stdout)

        con = self.connect()
        try:
            columns = {row[1] for row in con.execute("PRAGMA table_info(tenants)")}
            row = con.execute(
                "SELECT slug, email, state, plan, release FROM tenants"
            ).fetchone()
            version = con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()
        self.assertIn("release", columns)
        self.assertEqual(row, ("odl-aa11bb", "ada@example.com", "invited", "plus", None))
        self.assertEqual(version, 4)

    def test_migrate_on_an_empty_file_creates_the_whole_schema(self):
        self.migrate()
        self.assertEqual(
            self.tables(),
            {"waitlist", "tenants", "claims", "events", "grants", "accounts",
             "admin_log", "email_changes", "invitation_codes"})
        funnel = run_manage(self.db, "funnel")
        self.assertEqual(funnel.returncode, 0, funnel.stderr)
        self.assertIn("signups", funnel.stdout)

    def test_the_service_boot_migrates_a_legacy_database(self):
        import app
        make_legacy_db(self.db, [("boot@example.com", "2026-11-04T06:12:06Z")])
        original = app.DB_PATH
        app.DB_PATH = self.db
        try:
            app.init_db()
        finally:
            app.DB_PATH = original
        con = self.connect()
        try:
            self.assertEqual(con.execute("SELECT count(*) FROM waitlist").fetchone()[0], 1)
            self.assertEqual(
                con.execute("SELECT count(*) FROM events WHERE kind = 'signup'").fetchone()[0], 1)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 4)
        finally:
            con.close()

    def test_no_password_or_private_key_columns(self):
        make_legacy_db(self.db)
        self.migrate()
        banned = re.compile(r"pass(word|phrase)?|private|secret", re.I)
        con = self.connect()
        try:
            columns = {
                table: [r[1] for r in con.execute("PRAGMA table_info(%s)" % table)]
                for table in ("waitlist", "tenants", "claims", "events", "grants")
            }
        finally:
            con.close()
        for table, cols in columns.items():
            for col in cols:
                self.assertIsNone(banned.search(col), "%s.%s stores a secret" % (table, col))
        self.assertIn("ssh_public_key", columns["tenants"])
        self.assertIn("setup_token_hash", columns["tenants"])
        self.assertIn("token_hash", columns["claims"])
        # A signup event points at the waitlist row, never at the address.
        self.assertIn("waitlist_id", columns["events"])
        self.assertNotIn("email", columns["events"])

    def test_events_cannot_be_updated_or_deleted(self):
        make_legacy_db(self.db)
        self.migrate()
        con = self.connect()
        try:
            con.execute(
                "INSERT INTO waitlist (email, created_at, token) VALUES (?, ?, 'token-log')",
                ("log@example.com", iso()))
            waitlist_id = con.execute("SELECT id FROM waitlist").fetchone()[0]
            con.execute(
                "INSERT INTO events (waitlist_id, kind, detail, created_at)"
                " VALUES (?, 'signup', '{}', ?)", (waitlist_id, iso()))
            con.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE events SET kind = 'churned' WHERE waitlist_id = ?",
                            (waitlist_id,))
            con.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM events WHERE waitlist_id = ?", (waitlist_id,))
            con.rollback()
            self.assertEqual(
                con.execute("SELECT count(*) FROM events").fetchone()[0], 1)
        finally:
            con.close()

    def test_a_claim_is_single_use(self):
        make_legacy_db(self.db)
        self.migrate()
        con = self.connect()
        try:
            con.execute(
                "INSERT INTO tenants (slug, email, created_at) VALUES ('alpha', 'alpha@example.com', ?)",
                (iso(),))
            tenant = con.execute("SELECT id FROM tenants").fetchone()[0]
            con.execute(
                "INSERT INTO claims (tenant_id, token_hash, created_at, expires_at)"
                " VALUES (?, 'sha256-of-the-token', ?, ?)",
                (tenant, iso(), iso(-1)))
            con.commit()
            first = con.execute(
                "UPDATE claims SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                (iso(), "sha256-of-the-token")).rowcount
            second = con.execute(
                "UPDATE claims SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                (iso(), "sha256-of-the-token")).rowcount
            self.assertEqual((first, second), (1, 0))
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE claims SET used_at = ?", (iso(),))
            con.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO claims (tenant_id, token_hash, created_at, expires_at)"
                    " VALUES (?, 'sha256-of-the-token', ?, ?)",
                    (tenant, iso(), iso(-1)))
            con.rollback()
        finally:
            con.close()


class Funnel(unittest.TestCase):
    """`manage.py funnel` reads the spine, stage by stage."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "waitlist.db")
        result = run_manage(self.db, "migrate")
        self.assertEqual(result.returncode, 0, result.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, stdout: str, label: str) -> int:
        match = re.search(r"^%s\s+(\d+)$" % re.escape(label), stdout, re.M)
        if match is None:
            self.fail("no %r stage in:\n%s" % (label, stdout))
        return int(match.group(1))

    def seed(self):
        con = sqlite3.connect(self.db)
        try:
            for email in ("one@example.com", "two@example.com", "three@example.com"):
                con.execute(
                    "INSERT INTO waitlist (email, created_at, token) VALUES (?, ?, ?)",
                    (email, iso(30), "token-" + email))
            now = iso()
            old = iso(8)
            tenants = [
                # slug, email, key, state, claimed_at, installed_at, heartbeat
                ("alpha", "alpha@example.com", "ssh-ed25519 AAAA alpha", "active", now, now, now),
                ("beta", "beta@example.com", None, "invited", None, None, None),
                ("gamma", "gamma@example.com", "ssh-ed25519 AAAA gamma",
                 "waiting_for_owner", now, now, old),
            ]
            for slug, email, key, state, claimed, installed, beat in tenants:
                con.execute(
                    "INSERT INTO tenants (slug, email, ssh_public_key, state, claimed_at,"
                    " installed_at, last_heartbeat, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (slug, email, key, state, claimed, installed, beat, iso(20)))
                tenant = con.execute("SELECT id FROM tenants WHERE slug = ?", (slug,)).fetchone()[0]
                con.execute(
                    "INSERT INTO events (tenant_id, kind, detail, created_at)"
                    " VALUES (?, 'invited', '{}', ?)", (tenant, iso(20)))
            alpha = con.execute("SELECT id FROM tenants WHERE slug = 'alpha'").fetchone()[0]
            con.execute(
                "INSERT INTO events (tenant_id, kind, detail, created_at)"
                " VALUES (?, 'activated', '{}', ?)", (alpha, now))
            con.commit()
        finally:
            con.close()

    def test_funnel_prints_every_stage_in_order_with_real_counts(self):
        self.seed()
        result = run_manage(self.db, "funnel")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertEqual(self.stage(out, "signups"), 3)
        self.assertEqual(self.stage(out, "invited"), 3)
        self.assertEqual(self.stage(out, "claimed"), 2)
        self.assertEqual(self.stage(out, "installed"), 2)
        self.assertEqual(self.stage(out, "activated"), 1)
        self.assertEqual(self.stage(out, "active in last 7 days"), 1)
        order = [out.index(label) for label in
                 ("signups", "invited", "claimed", "installed", "activated",
                  "active in last 7 days")]
        self.assertEqual(order, sorted(order))

    def test_funnel_on_an_empty_list_prints_zeros(self):
        result = run_manage(self.db, "funnel")
        self.assertEqual(result.returncode, 0, result.stderr)
        for label in ("signups", "invited", "claimed", "installed", "activated",
                      "active in last 7 days"):
            self.assertEqual(self.stage(result.stdout, label), 0)


class ActivationProducer(unittest.TestCase):
    """ODL-1064: the guest's first sign-in and first file earn one event.

    The fixture reads the wall clock **once** — `self.clock()` into `self.now`
    — and seeds the turn and every expectation from that one value, so a test
    can never straddle a whole-second boundary with the turn it seeded. The red
    this replaces (`1797258656 != 1797258657`, once in three whole-suite runs)
    was two reads: `setUp` seeded the turn from one and the test asserted
    against a second. `tearDown` pins the one-read rule, and
    `ActivationProducerAcrossASecondBoundary` re-runs these same bodies under a
    clock that steps a second per read, so a reintroduced second read reds on
    every run instead of once in three.
    """

    SLUG = "odl-act001"

    def clock(self) -> int:
        """The fixture's only wall-clock read; subclasses replace it to prove so."""
        self.clock_reads += 1
        return int(datetime.now(timezone.utc).timestamp())

    def setUp(self):
        self.clock_reads = 0
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.db = os.path.join(self.root, "waitlist.db")
        self.home = os.path.join(self.root, "home")
        os.makedirs(os.path.join(self.home, "briefs"))
        os.makedirs(os.path.join(self.home, "workspace"))
        self.state = os.path.join(self.root, "first-visit.json")
        self.hermes = os.path.join(self.root, "state.db")
        self.keys = os.path.join(self.root, "keys")
        self.private, self.public = heartbeat.keygen(self.keys)
        self.attest = os.path.join(self.root, "no-attest.json")
        result = run_manage(self.db, "migrate")
        self.assertEqual(result.returncode, 0, result.stderr)
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, claimed_at,"
                " installed_at, created_at) VALUES (?, ?, ?, 'active', ?, ?, ?)",
                (self.SLUG, "act@example.com", "ssh-ed25519 AAAA act",
                 iso(1), iso(1), iso(2)))
            con.commit()
        finally:
            con.close()
        self.now = self.clock()
        self.make_hermes(self.now - 120)

    def tearDown(self):
        self.tmp.cleanup()
        self.assertEqual(self.clock_reads, 1,
                         "the fixture reads the clock once; tests use self.now")

    def make_hermes(self, turn_at: float) -> None:
        """A minimal Hermes session store: one user turn on the Webapp surface."""
        con = sqlite3.connect(self.hermes)
        try:
            con.execute(
                "CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT NOT NULL,"
                " parent_session_id TEXT)")
            con.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT NOT NULL,"
                " role TEXT NOT NULL, content TEXT, timestamp REAL NOT NULL)")
            con.execute("INSERT INTO sessions VALUES ('s1', 'gui', NULL)")
            con.execute(
                "INSERT INTO messages (session_id, role, content, timestamp)"
                " VALUES ('s1', 'user', 'turn a page of notes into a brief', ?)",
                (turn_at,))
            # The machine talking to itself must not read as a user return.
            con.execute("INSERT INTO sessions VALUES ('cron-1', 'cron', NULL)")
            con.execute(
                "INSERT INTO messages (session_id, role, content, timestamp)"
                " VALUES ('cron-1', 'user', 'write the morning brief', ?)",
                (turn_at + 86400,))
            con.commit()
        finally:
            con.close()

    def signin(self, when: str | None) -> None:
        with open(self.state, "w", encoding="utf-8") as handle:
            json.dump({"version": 4, "token_sha256": "a" * 64,
                       "first_login_at": when}, handle)

    def first_file(self, name: str, mtime: float) -> str:
        path = os.path.join(self.home, "briefs", name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("# today\n")
        os.utime(path, (mtime, mtime))
        return path

    def collect(self, at: int) -> dict:
        args = heartbeat.build_parser().parse_args([
            "collect", "--slug", self.SLUG, "--at", str(at),
            "--disk", self.root, "--attest", self.attest,
            "--first-visit-state", self.state, "--home", self.home,
            "--hermes-state", self.hermes,
            "--public-key", str(self.public),
        ])
        return heartbeat.collect(args)

    def send(self, payload: dict, at: int) -> int:
        body = os.path.join(self.root, "body-%d.json" % at)
        with open(body, "wb") as handle:
            handle.write(json.dumps(payload, sort_keys=True).encode("utf-8"))
        with contextlib.redirect_stdout(io.StringIO()):
            return heartbeat.main([
                "record", "--db", self.db, "--body", body,
                "--key", str(self.private), "--now", str(at),
            ])

    def activated_rows(self):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        try:
            return con.execute(
                "SELECT kind, detail, created_at FROM events WHERE kind = 'activated'"
            ).fetchall()
        finally:
            con.close()

    def test_a_completed_first_run_writes_exactly_one_event(self):
        now = self.now  # the fixture's single clock read, never a second one
        self.signin(iso(0.1))  # two hours before the file below
        self.first_file("2026-12-14.md", now - 30)
        payload = self.collect(now)
        self.assertEqual(payload["facts"]["activation"]["first_file"]["path"],
                         "briefs/2026-12-14.md")
        self.assertEqual(payload["facts"]["user"]["last_turn_at"], now - 120)
        self.assertEqual(self.activated_rows(), [])
        self.assertEqual(self.send(payload, now), 0)
        rows = self.activated_rows()
        self.assertEqual(len(rows), 1)
        detail = json.loads(rows[0]["detail"])
        self.assertEqual(detail["first_file"]["path"], "briefs/2026-12-14.md")
        # A second file, on a later beat, is still the same activation.
        self.first_file("2026-12-15.md", now + 10)
        self.assertEqual(self.send(self.collect(now + 60), now + 60), 0)
        self.assertEqual(len(self.activated_rows()), 1)

    def test_a_signin_with_no_file_earns_no_event(self):
        now = self.now
        self.signin(iso(0))
        payload = self.collect(now)
        self.assertNotIn("activation", payload["facts"])
        self.assertEqual(self.send(payload, now), 0)
        self.assertEqual(self.activated_rows(), [])

    def test_a_file_without_a_first_signin_earns_no_event(self):
        now = self.now
        self.signin(None)
        self.first_file("2026-12-14.md", now - 30)
        payload = self.collect(now)
        self.assertNotIn("activation", payload["facts"])
        self.assertEqual(self.send(payload, now), 0)
        self.assertEqual(self.activated_rows(), [])

    def test_a_file_that_predates_the_signin_earns_no_event(self):
        now = self.now
        self.signin(iso(0))
        self.first_file("2026-12-14.md", now - 3600)
        payload = self.collect(now)
        self.assertNotIn("activation", payload["facts"])
        self.assertEqual(self.activated_rows(), [])


class _SteppingClock:
    """A `datetime` stand-in whose every `now()` is one second later.

    This is the boundary that red the 4-lane suite, made certain: the fixture
    seeded a turn from one read and asserted against the next, which on a real
    clock red `1797258656 != 1797258657` once in three whole-suite runs. Here
    the second read is always exactly one second later, so the same two reads
    can never agree.
    """

    def __init__(self, real, epoch: int) -> None:
        self.real = real
        self.epoch = epoch
        self.reads = 0

    def now(self, tz=None):
        self.reads += 1
        return self.real.fromtimestamp(self.epoch + self.reads - 1, tz)


class ActivationProducerAcrossASecondBoundary(ActivationProducer):
    """Every body above, run across a whole-second boundary on purpose.

    One clock read per fixture passes; a second read is a 1 s disagreement on
    every run, so the boundary is unrepresentable rather than rare. The module
    clock is stepped for the length of each test and restored in cleanup.
    """

    def setUp(self):
        self.real_datetime = globals()["datetime"]
        self.stepping = _SteppingClock(self.real_datetime, int(time.time()))
        globals()["datetime"] = self.stepping
        self.addCleanup(self.restore_datetime)
        super().setUp()

    def restore_datetime(self) -> None:
        globals()["datetime"] = self.real_datetime


class Retention(unittest.TestCase):
    """ODL-1064: week-4 retention from the event log, never a running VM."""

    DAY = 24 * 60 * 60

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "waitlist.db")
        result = run_manage(self.db, "migrate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.now_iso = self.now.strftime("%Y-%m-%dT%H:%M:%SZ")
        con = sqlite3.connect(self.db)
        try:
            con.executescript(health.HEARTBEAT_SCHEMA)
            con.commit()
        finally:
            con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def tenant(self, slug: str, weeks: float) -> None:
        activated = (self.now - timedelta(days=weeks * 7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, claimed_at,"
                " installed_at, last_heartbeat, created_at)"
                " VALUES (?, ?, ?, 'active', ?, ?, ?, ?)",
                (slug, slug + "@example.com", "ssh-ed25519 AAAA " + slug,
                 activated, activated, self.now_iso, activated))
            tenant_id = con.execute(
                "SELECT id FROM tenants WHERE slug = ?", (slug,)).fetchone()[0]
            con.execute(
                "INSERT INTO events (tenant_id, kind, detail, created_at)"
                " VALUES (?, 'activated', '{}', ?)", (tenant_id, activated))
            con.commit()
        finally:
            con.close()

    def beat(self, slug: str, turn_at: float | None = None,
             at: float | None = None) -> None:
        if at is not None:
            moment = int(at)
        elif turn_at is not None:
            moment = int(turn_at)
        else:
            raise AssertionError("a heartbeat fixture needs an at or a turn_at")
        facts = {} if turn_at is None else {"user": {"last_turn_at": int(turn_at)}}
        body = json.dumps({"slug": slug, "at": moment, "facts": facts}, sort_keys=True)
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "INSERT INTO heartbeats (slug, at, received_at, body, signature)"
                " VALUES (?, ?, ?, ?, 'fixture')",
                (slug, moment, self.now_iso, body))
            con.commit()
        finally:
            con.close()

    def seed_boundary(self) -> None:
        now = self.now.timestamp()
        # Every tenant is "live" in tenants.last_heartbeat; only the user-turn
        # fact distinguishes a return, so a query that read the machine's
        # heartbeat would count all six and fail the assertions below.
        self.tenant("odl-w0", 0)
        self.tenant("odl-w1", 1)
        self.tenant("odl-w4", 4)
        self.tenant("odl-w5", 5)
        self.tenant("odl-w5b", 5)
        self.tenant("odl-hb", 30 / 7)
        # 0 and 1 weeks: a user turn now, but week 4 has not opened.
        self.beat("odl-w0", now)
        self.beat("odl-w1", now)
        # 4 weeks: the turn is exactly at the first second of week 4.
        self.beat("odl-w4", now)
        # 5 weeks: a turn now is the first second of week 5 — outside week 4.
        self.beat("odl-w5", now)
        # 5 weeks: a turn at week 4's start (now - 7 days) is inside it.
        self.beat("odl-w5b", now - 7 * self.DAY)
        # A machine that beats in week 4 with no user turn is not retained.
        self.beat("odl-hb", None, at=int(now))

    def test_the_four_week_boundary_is_the_window_and_a_heartbeat_is_not_a_return(self):
        self.seed_boundary()
        result = run_manage(self.db, "retention", "--now", self.now_iso)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("activated            6", result.stdout)
        self.assertIn("week-4 cohort        4", result.stdout)
        self.assertIn("week-4 retained      2", result.stdout)
        self.assertIn("week-4 retention     50.0%   (2 of 4)", result.stdout)

    def test_json_emits_the_same_numbers(self):
        self.seed_boundary()
        result = run_manage(self.db, "retention", "--json", "--now", self.now_iso)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "activated": 6, "week4_cohort": 4, "week4_retained": 2,
            "week4_ratio": 0.5,
        })

    def test_zero_cohort_prints_na(self):
        result = run_manage(self.db, "retention", "--now", self.now_iso)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("week-4 retention     n/a", result.stdout)
        result = run_manage(self.db, "retention", "--json", "--now", self.now_iso)
        self.assertEqual(json.loads(result.stdout)["week4_ratio"], None)


class AttestRefresh(unittest.TestCase):
    """The refresh wrapper: one complete JSON document, never a partial write."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.out = os.path.join(self.dir, "attestation.json")
        self.wrapper = WRAPPER

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, script: str) -> dict:
        return dict(os.environ, ODILE_ATTEST_PY=script, ODILE_ATTEST_OUT=self.out)

    def run_wrapper(self, script: str, **kwargs):
        return subprocess.run(
            ["/bin/sh", self.wrapper], env=self.env(script),
            capture_output=True, text=True, timeout=30, **kwargs,
        )

    def leftovers(self) -> list[str]:
        return [name for name in os.listdir(self.dir) if name.startswith("attestation.json.")]

    def test_the_wrapper_writes_a_complete_report(self):
        result = self.run_wrapper(os.path.join(ROOT, "attest.py"))
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(self.out, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIn("available", data)
        self.assertIn("fetched_at", data)
        self.assertEqual(self.leftovers(), [], "the temp file survived the rename")

    def test_a_reader_never_sees_a_partial_report(self):
        old = {"available": False, "sentinel": "old"}
        with open(self.out, "w", encoding="utf-8") as handle:
            json.dump(old, handle)
        new = {"available": True, "measurement": MEASUREMENT, "fetched_at": FETCHED_AT}
        fake = os.path.join(self.dir, "slow_attest.py")
        with open(fake, "w", encoding="utf-8") as handle:
            handle.write(
                "import json, sys, time\n"
                "time.sleep(0.5)\n"
                "json.dump(%r, open(sys.argv[1], 'w'))\n" % (new,)
            )
        proc = subprocess.Popen(
            ["/bin/sh", self.wrapper], env=self.env(fake),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        seen = []
        saw_temp = False
        try:
            while proc.poll() is None:
                with open(self.out, encoding="utf-8") as handle:
                    seen.append(json.load(handle))
                saw_temp = saw_temp or len(self.leftovers()) == 1
                time.sleep(0.01)
        finally:
            _, err = proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 0, err.decode("utf-8", "replace"))
        self.assertGreater(len(seen), 0, "the poll loop never ran")
        for value in seen:
            self.assertIn(value, (old, new), "a reader saw a partial report")
        self.assertIn(old, seen, "the old report was never readable")
        self.assertTrue(saw_temp, "the report was written in place, not through a temp file")
        with open(self.out, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), new)
        self.assertEqual(self.leftovers(), [], "the temp file survived the rename")

    def test_a_failed_fetch_leaves_the_old_report_in_place(self):
        old = {"available": False, "sentinel": "old"}
        with open(self.out, "w", encoding="utf-8") as handle:
            json.dump(old, handle)
        fake = os.path.join(self.dir, "broken_attest.py")
        with open(fake, "w", encoding="utf-8") as handle:
            handle.write("import sys\nraise SystemExit(3)\n")
        result = self.run_wrapper(fake)
        self.assertNotEqual(result.returncode, 0)
        with open(self.out, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), old)
        self.assertEqual(self.leftovers(), [], "a failed run left its temp file behind")


class StatusPage(unittest.TestCase):
    """`/status` on the real server, from a real heartbeat history.

    The fixture is the same shape the poll writes: a tenant that reached
    `ready`, beats every five minutes, and a 90 s reboot between two beats.  The
    page is computed on every request, so these assertions are the served bytes.
    """

    @classmethod
    def setUpClass(cls):
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from odilectl import health as heartbeat_health
        from odilectl import state as tenant_state

        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "waitlist.db")
        cls.now = int(time.time())
        cls.slug = "odl-stat01"
        cls.hostname = cls.slug
        start = cls.now - 2 * 3600
        reboot = cls.now - 3600
        clock = [start]
        store = tenant_state.StateStore.open(cls.db, clock=lambda: clock[0])
        beats = heartbeat_health.HeartbeatStore.open(
            cls.db, clock=lambda: clock[0], verifier=lambda *_args: True
        )
        try:
            store.invite(cls.slug, detail={"owner_email": "ada@example.com"})
            store.claim(cls.slug)
            store.provision(
                cls.slug,
                server_id="srv-stat01",
                hostname=cls.hostname,
                ipv4="203.0.113.30",
                plan_id=113,
                expires_at=cls.now + 30 * 86400,
                initramfs_host_key="SHA256:" + "A" * 43,
            )
            store.await_boot(cls.slug)
            store.start_first_visit(cls.slug)
            store.ready(cls.slug)
            moment = start
            while moment <= cls.now:
                if not (reboot < moment < reboot + 90):
                    body = json.dumps(
                        {
                            "slug": cls.slug,
                            "at": moment,
                            "public_key": "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----",
                            "facts": {"uptime_seconds": 60},
                        },
                        sort_keys=True,
                    ).encode("utf-8")
                    beats.record(body, b"\x00" * 64, now=moment)
                moment += 300
        finally:
            beats.close()
            store.close()
        cls.proc, cls.port = start_app(ODILE_DB=cls.db)

    @classmethod
    def tearDownClass(cls):
        stop_app(cls.proc)
        cls.tmp.cleanup()

    def request(self, path, method="GET"):
        return http_request(self.port, path, method=method)

    def test_status_page_is_served_with_the_two_deck_rows(self):
        res, body = self.request("/status")
        self.assertEqual(res.status, 200)
        self.assertTrue((res.getheader("Content-Type") or "").startswith("text/html"))
        for row in (
            "Runs around the clock. Uptime is published on the status page.",
            "The status page counts uptime and names no tenant.",
        ):
            self.assertIn(row, body)
        self.assertIn("100.0%", body)
        self.assertNotIn("Waiting for its owner", body)
        self.assertNotIn("owner-waiting", body)
        self.assertNotIn("{{", body)
        self.assertEqual(script_rule_problems(body), [])
        self.assertNotRegex(body.lower(), r"(?:src|href)=[\"']https?://")
        self.assertNotIn(self.slug, body)
        self.assertNotIn("ada@example.com", body)

    def test_a_sealed_reboot_keeps_the_url_and_writes_no_incident(self):
        """The reboot is a 90 s gap: same hostname, 100% uptime, no incident."""
        con = sqlite3.connect(self.db)
        try:
            hostname = con.execute(
                "SELECT hostname FROM tenant_state WHERE slug = ?", (self.slug,)
            ).fetchone()[0]
            parked = con.execute(
                "SELECT count(*) FROM tenant_state_events WHERE to_state = 'waiting_for_owner'"
            ).fetchone()[0]
            alerts = con.execute(
                "SELECT count(*) FROM health_alerts WHERE kind = 'waiting_for_owner'"
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(hostname, self.hostname, "the Webapp URL is derived from the hostname")
        self.assertEqual(parked, 0, "the reboot wrote a waiting_for_owner event")
        self.assertEqual(alerts, 0, "the reboot wrote a waiting_for_owner alert")
        res, body = self.request("/status")
        self.assertEqual(res.status, 200)
        self.assertIn("100.0%", body)
        self.assertIn("No incidents in the last 30 days.", body)

    def test_terms_points_at_the_status_page_it_names(self):
        """The deck says 'Both published on the status page'; the terms link it.

        Rendered text is unchanged: only the phrase 'the status page' becomes
        an anchor, and the reliability row still reads verbatim once the tags
        are stripped.
        """
        res, body = self.request("/terms")
        self.assertEqual(res.status, 200)
        self.assertIn('href="/status"', body,
                      "the terms page names a status page it does not link")
        text = body.decode("utf-8") if isinstance(body, bytes) else body
        self.assertIn(
            "Runs around the clock. Uptime is published on the status page.",
            re.sub(r"<[^>]+>", "", text),
        )

    def test_head_status_has_the_headers_and_no_body(self):
        res, body = self.request("/status", method="HEAD")
        self.assertEqual(res.status, 200)
        self.assertEqual(body, "")
        self.assertTrue((res.getheader("Content-Type") or "").startswith("text/html"))

    def test_status_is_503_before_the_history_exists(self):
        """A fresh database is one line of 503, not a traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            proc, port = start_app(ODILE_DB=os.path.join(tmp, "empty.db"))
            try:
                res, body = http_request(port, "/status")
                self.assertEqual(res.status, 503)
                self.assertIn("no history yet", body)
            finally:
                stop_app(proc)


class WordlistSlugFlow(unittest.TestCase):
    """ODL-1021 / D7-A: a new registration names a readable machine.

    Medium tests: the real `app.py` on a loopback socket, a throwaway database
    and outbox, and a valid invitation code. The slug is random, so the test
    pins the shape and the tables, not one string.
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-slug-")
        cls.db = os.path.join(cls.tmp.name, "waitlist.db")
        cls.attest = os.path.join(cls.tmp.name, "attestation.json")
        write_attestation(cls.attest)
        cls.proc, cls.port = start_app(
            ODILE_DB=cls.db, ODILE_ATTEST=cls.attest,
            ODILE_OUTBOX=os.path.join(cls.tmp.name, "outbox"),
            ODILE_SESSION_KEY_FILE=os.path.join(cls.tmp.name, "session.key"),
            ODILE_ACCOUNT_HOST="https://test.odile.fyi",
            ODILE_TENANT_DOMAIN="test.odile.fyi",
            ODILE_REGISTER="open",
        )
        cls._counter = 0

    @classmethod
    def tearDownClass(cls):
        stop_app(cls.proc)
        cls.tmp.cleanup()

    def mint(self) -> str:
        """One outstanding invitation code, written the way the admin route does."""
        start = datetime.now(timezone.utc)
        for _attempt in range(20):
            plain, code_hash, prefix = app.new_invitation_code()
            con = sqlite3.connect(self.db, timeout=10)
            try:
                con.execute(
                    "INSERT INTO invitation_codes (code_hash, code_prefix,"
                    " generated_at, expires_at, days, created_by)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (code_hash, prefix, app.iso_stamp(start),
                     app.iso_stamp(start + timedelta(days=14)), 14,
                     "tests@example.com"))
                con.commit()
                return plain
            except sqlite3.IntegrityError:
                con.rollback()
            finally:
                con.close()
        self.fail("could not mint an invitation code")

    def register(self):
        type(self)._counter += 1
        email = "slug%d@example.com" % type(self)._counter
        res, body = http_request(self.port, "/register", "POST", {
            "code": self.mint(), "email": email,
            "password": "a long enough password",
            "password2": "a long enough password", "consent": "yes",
        })
        self.assertEqual(res.status, 200, body[:300])
        # The success page's one instruction is the code's own TTL: the sentence
        # and `CONFIRM_TTL_HOURS` cannot drift apart (ODL-1047).
        expected = ("Follow the link within %d hours to confirm your email address."
                    % app.CONFIRM_TTL_HOURS)
        self.assertIn(expected, body)
        self.assertNotIn("{{", body)
        con = sqlite3.connect(self.db, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            account = con.execute("SELECT * FROM accounts WHERE email = ?",
                                  (email,)).fetchone()
            tenant = con.execute("SELECT * FROM tenants WHERE email = ?",
                                 (email,)).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(account, "registration wrote no account")
        self.assertIsNotNone(tenant, "registration wrote no tenant")
        return email, account, tenant

    def test_registration_mints_a_two_word_slug_in_both_tables(self):
        _email, account, tenant = self.register()
        slug = account["slug"]
        self.assertRegex(slug, r"^[a-z]+-[a-z]+-[0-9]{2}$")
        self.assertEqual(tenant["slug"], slug)
        adjective, noun, _digits = slug.split("-")
        self.assertIn(adjective, dns.ADJECTIVES)
        self.assertIn(noun, dns.NOUNS)
        self.assertLessEqual(len(slug), 63)

    def test_the_account_page_renders_the_new_slug(self):
        email, account, _tenant = self.register()
        slug = account["slug"]
        res, body = http_request(self.port, "/login", "POST", {
            "email": email, "password": "a long enough password"})
        self.assertEqual(res.status, 303, body[:300])
        cookie = res.getheader("Set-Cookie") or ""
        self.assertIn("odile_account=", cookie)
        res, body = http_request(self.port, "/account",
                                 cookies=cookie.split(";", 1)[0])
        self.assertEqual(res.status, 200)
        self.assertIn("%s.test.odile.fyi" % slug, body)

    def test_the_redraw_predicate_sees_accounts_and_tenants(self):
        """A collision is one name in either table, not only the joined row."""
        _email, account, _tenant = self.register()
        slug = account["slug"]
        con = sqlite3.connect(self.db, timeout=10)
        try:
            # The accounts row survives alone: the predicate must still refuse it.
            con.execute("DELETE FROM tenants WHERE slug = ?", (slug,))
            con.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                " created_at) VALUES (?, ?, ?, 'invited', 'alpha', ?)",
                ("brave-otter-99", "redraw@example.com", app.throwaway_boot_key(),
                 app.iso_stamp(datetime.now(timezone.utc))))
            con.commit()
            self.assertTrue(app._slug_taken(con, slug),
                            "accounts.slug alone must refuse the name")
            self.assertTrue(app._slug_taken(con, "brave-otter-99"),
                            "tenants.slug alone must refuse the name")
            self.assertFalse(app._slug_taken(con, "brave-otter-98"))
        finally:
            con.close()

    def test_app_calls_the_one_slug_implementation(self):
        """One implementation (D7-A): app.py does not carry its own copy."""
        self.assertIs(app.new_slug, dns.new_slug)


if __name__ == "__main__":
    unittest.main()
