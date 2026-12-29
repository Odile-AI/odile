#!/usr/bin/python3
"""The password reveal on the four password surfaces (ODL-1115).

`BRAND.md` §Brand review row 2 and `docs/design/COMPONENTS-SPEC.md` §3.1 pin
one control per password field: a text button (`class="quiet reveal"`,
`type="button"`, `aria-controls` the field, `hidden` in the source) placed
after the field's error slot, revealed by the first-party `/reveal.js`, with
each page's CSP naming `script-src 'self'` and nothing else.

Pinned here:

* every password field on `/register`, `/forgot`, `/account` and
  `/first-visit` carries exactly one reveal button, after its error slot,
  `hidden` in the source, `Show password` in DOM text, no `aria-label`, no
  `aria-pressed`;
* the four pages load `<script src="/reveal.js" defer></script>` once and
  their meta CSP carries `default-src 'none'; script-src 'self'` — no
  `'unsafe-inline'`, no third-party origin; a script-free page keeps no
  `script-src`;
* `web/odile.css` holds the three `.reveal` rules — the two §3.1 declarations
  and the `.quiet.reveal:hover,.quiet.reveal:active` override that keeps the
  quiet role unfilled on hover/active — and `web/reveal.js` toggles only the
  field's `type` and the button's label — no cookie, no request, no
  `-webkit-text-security`;
* the served app answers `/reveal.js` as the committed bytes (same-origin,
  immutable) and sends the script grant only with a page that carries the
  script tag (header follows the body); script-free pages keep the header
  without `script-src`.

    /usr/bin/python3 -m unittest tests.test_reveal -v
"""

from __future__ import annotations

import http.client
import os
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from service_harness import start_on_a_free_port  # noqa: E402
from test_web_pages import CSP_META, script_rule_problems  # noqa: E402

WEB = ROOT / "web"
REVEAL = WEB / "reveal.js"
SHEET = WEB / "odile.css"
SCRIPT_TAG = '<script src="/reveal.js" defer></script>'
REVEAL_CACHE = "public, max-age=31536000, immutable"

# The four password surfaces and the password ids each template carries.
SURFACES = {
    "register.html": ["password", "password2"],
    "forgot.html": ["password", "password2"],
    "account.html": ["current_password", "delete_password"],
    "first-visit.html": ["password", "password2"],
}
# Every password input in the whole template: first-visit carries its states
# in one file (setup 2, sign-in 1, reset 2, replace 1), so its ids repeat.
INPUTS = {
    "register.html": ["password", "password2"],
    "forgot.html": ["password", "password2"],
    "account.html": ["current_password", "delete_password"],
    "first-visit.html": (["password"] * 4) + (["password2"] * 2),
}

# The error slot a button sits immediately after, per file and field id.
ANCHORS = {
    "register.html": {"password": "{{PASSWORD_ERROR}}",
                      "password2": "{{PASSWORD2_ERROR}}"},
    "forgot.html": {"password": "{{PASSWORD_ERROR}}",
                    "password2": "{{PASSWORD2_ERROR}}"},
    "account.html": {"current_password": "{{CURRENT_PASSWORD_ERROR}}",
                     "delete_password": "{{DELETE_PASSWORD_ERROR}}"},
    "first-visit.html": {"password": "<!--password-error-->",
                         "password2": "<!--password2-error-->"},
}


class _RevealScan(HTMLParser):
    """Every password input and every reveal button in a document."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.inputs: list[str] = []
        self.buttons: list[dict] = []
        self._button: dict | None = None

    def handle_starttag(self, tag, attrs):
        attributes = {name: (value if value is not None else "") for name, value in attrs}
        if tag == "input" and attributes.get("type") == "password":
            self.inputs.append(attributes.get("id", ""))
        if tag == "button":
            self._button = {"attrs": attributes, "text": ""}

    def handle_data(self, data):
        if self._button is not None:
            self._button["text"] += data

    def handle_endtag(self, tag):
        if tag == "button" and self._button is not None:
            self.buttons.append(self._button)
            self._button = None


def scan(document: str) -> _RevealScan:
    parser = _RevealScan()
    parser.feed(document)
    parser.close()
    return parser


def csp_directives(document: str) -> list[str]:
    match = CSP_META.search(document)
    if match is None:
        raise AssertionError("the page carries no CSP meta")
    return [part.strip() for part in match.group(1).split(";") if part.strip()]


class TemplateRevealTests(unittest.TestCase):
    """The four password surfaces carry the pinned control, in source order."""

    def test_every_password_field_has_exactly_one_reveal_button(self) -> None:
        for name, expected_ids in INPUTS.items():
            text = (WEB / name).read_text(encoding="utf-8")
            parsed = scan(text)
            with self.subTest(page=name):
                self.assertEqual(sorted(parsed.inputs), sorted(expected_ids), name)
                reveal = [b for b in parsed.buttons
                          if "reveal" in b["attrs"].get("class", "").split()]
                self.assertEqual(len(reveal), len(parsed.inputs), name)
                for button in reveal:
                    attrs = button["attrs"]
                    self.assertEqual(attrs.get("type"), "button", name)
                    self.assertEqual(attrs.get("class"), "quiet reveal", name)
                    self.assertIn(attrs.get("aria-controls"), parsed.inputs, name)
                    self.assertIn("hidden", attrs, name)
                    self.assertEqual(button["text"].strip(), "Show password", name)
                    self.assertNotIn("aria-label", attrs, name)
                    self.assertNotIn("aria-pressed", attrs, name)

    def test_each_button_sits_immediately_after_its_fields_error_slot(self) -> None:
        for name, expected_ids in SURFACES.items():
            text = (WEB / name).read_text(encoding="utf-8")
            for field_id in expected_ids:
                with self.subTest(page=name, field=field_id):
                    input_tag = re.search(
                        r'<input\b[^>]*\bid="%s"[^>]*>' % re.escape(field_id), text)
                    self.assertIsNotNone(input_tag, "no input #%s" % field_id)
                    assert input_tag is not None
                    button = re.search(
                        r'<button type="button" class="quiet reveal" '
                        r'aria-controls="%s" hidden>Show password</button>'
                        % re.escape(field_id), text[input_tag.end():])
                    self.assertIsNotNone(button, "no reveal button for #%s" % field_id)
                    assert button is not None
                    between = re.sub(r"\s+", " ", text[input_tag.end():
                                                        input_tag.end() + button.start()]).strip()
                    self.assertEqual(between, ANCHORS[name][field_id],
                                     "%s #%s: the slot between field and control" %
                                     (name, field_id))

    def test_first_visit_carries_the_six_controls_of_its_four_states(self) -> None:
        text = (WEB / "first-visit.html").read_text(encoding="utf-8")
        button = ('<button type="button" class="quiet reveal" '
                  'aria-controls="%s" hidden>Show password</button>')
        # setup, reset and replace each have a password field behind the
        # password-error marker; sign-in's slot is `<!--signin-error-->`.
        self.assertEqual(text.count("<!--password-error-->\n      "
                                    + button % "password"), 3)
        self.assertEqual(text.count("<!--password2-error-->\n      "
                                    + button % "password2"), 2)
        self.assertEqual(text.count("<!--signin-error-->\n      "
                                    + button % "password"), 1)
        self.assertEqual(text.count('class="quiet reveal"'), 6)

    def test_every_password_surface_loads_the_one_first_party_script(self) -> None:
        for name in INPUTS:
            text = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                self.assertEqual(script_rule_problems(text), [], name)
                self.assertEqual(text.count(SCRIPT_TAG), 1, name)
                self.assertNotIn("<script>", text, name)
                script_srcs = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', text)
                self.assertEqual(script_srcs, ["/reveal.js"], name)

    def test_each_password_surface_csp_names_only_its_own_origin_for_script(self) -> None:
        for name in INPUTS:
            text = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                directives = csp_directives(text)
                self.assertIn("default-src 'none'", directives, name)
                self.assertEqual([d for d in directives if d.startswith("script-src")],
                                 ["script-src 'self'"], name)
                self.assertNotIn("unsafe-inline",
                                 " ".join(d for d in directives
                                          if d.startswith("script-src")), name)
                csp = CSP_META.search(text).group(1)
                self.assertNotIn("http://", csp, name)
                self.assertNotIn("https://", csp, name)

    def test_a_script_free_page_names_no_script_source(self) -> None:
        for name in ("index.html", "faq.html", "privacy.html", "terms.html"):
            text = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                directives = csp_directives(text)
                self.assertIn("default-src 'none'", directives, name)
                self.assertEqual([d for d in directives if d.startswith("script-src")],
                                 [], name)


class StylesheetAndScriptTests(unittest.TestCase):
    """The three sheet rules and the script's own contract (COMPONENTS-SPEC §3.1)."""

    def test_the_component_sheet_carries_the_three_reveal_rules(self) -> None:
        sheet = SHEET.read_text(encoding="utf-8")
        rule = re.search(r"\.reveal\{([^}]*)\}", sheet)
        self.assertIsNotNone(rule, "web/odile.css has no .reveal rule")
        declarations = rule.group(1)
        for wanted in ("display:flex", "width:max-content", "max-width:100%",
                       "margin:8px 0", "transition:none"):
            self.assertIn(wanted, declarations)
        self.assertRegex(sheet, r"\.reveal\[hidden\]\{display:none\}")
        # The base hover/active rule skips `button.quiet` and `button.secondary`
        # (t_fd8b4275), so their own sheet rows apply: the quiet reveal stays
        # transparent with an `--ink` label and underline. The scoped rule
        # below states that for the reveal directly as well (BRAND.md
        # *Password reveal Hover / active*).
        self.assertIn("button:not(:disabled):not(.quiet):not(.secondary):hover",
                      sheet)
        self.assertIn("button:not(:disabled):not(.quiet):not(.secondary):active",
                      sheet)
        override = (".quiet.reveal:hover,.quiet.reveal:active{background:transparent;"
                    "color:var(--ink);border-color:var(--ink)}")
        self.assertIn(override, sheet)
        # Equivalent to `.quiet:hover` + `.quiet` now the base skips `.quiet`;
        # it stays in the reveal block after `.reveal[hidden]` as the
        # reveal's own declaration.
        self.assertLess(sheet.index(".reveal[hidden]{display:none}"),
                        sheet.index(override))

    def test_the_script_toggles_only_the_field_type_and_the_label(self) -> None:
        source = REVEAL.read_text(encoding="utf-8")
        self.assertIn("querySelectorAll('button.reveal[aria-controls]')", source)
        self.assertIn("document.getElementById(btn.getAttribute('aria-controls'))", source)
        self.assertIn("field.type = field.type === 'password' ? 'text' : 'password';",
                      source)
        self.assertIn("btn.textContent = field.type === 'text' ? 'Hide password' : "
                      "'Show password';", source)
        self.assertIn("btn.addEventListener('click'", source)
        self.assertIn("btn.hidden = false;", source)
        # First-party and quiet: no request, no cookie, no storage, no eval and
        # no masking trick — the script never writes -webkit-text-security.
        for banned in ("http://", "https://", "//", "cookie", "fetch(", "XMLHttpRequest",
                       "localStorage", "sessionStorage", "eval(", "Function(",
                       "innerHTML", "document.write", "-webkit-text-security",
                       "navigator.sendBeacon"):
            self.assertNotIn(banned, source, banned)

    def test_the_installed_script_is_the_committed_one(self) -> None:
        self.assertTrue(REVEAL.is_file())
        self.assertTrue(REVEAL.read_text(encoding="utf-8").strip())


class AppRevealRouteTests(unittest.TestCase):
    """The HQ app: served pages, their header policy, and the script route."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odl-reveal-")
        cls.attest = os.path.join(cls.tmp.name, "attestation.json")
        with open(cls.attest, "w", encoding="utf-8") as handle:
            handle.write('{"available": false, "guest": "sev-snp"}\n')
        cls.proc, cls.port = start_on_a_free_port(
            lambda port: [sys.executable, os.path.join(ROOT, "app.py")],
            env=lambda port: dict(
                os.environ,
                ODILE_BIND="127.0.0.1",
                ODILE_PORT=str(port),
                ODILE_DB=os.path.join(cls.tmp.name, "waitlist.db"),
                ODILE_ATTEST=cls.attest,
                ODILE_ROLE="demo",
                ODILE_REGISTER="open",
                ODILE_RATE_LIMIT="1000",
            ),
            label="app.py",
            timeout=10.0,
            text=False,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=5)
        except Exception:
            cls.proc.kill()
            cls.proc.communicate()
        if cls.proc.stdout is not None:
            cls.proc.stdout.close()
        cls.tmp.cleanup()

    def request(self, path: str, method: str = "GET"):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_the_password_pages_name_script_src_self_in_meta_and_header(self) -> None:
        # /signin renders the account template's signed-out state, so the
        # account surface's head (script tag, meta CSP) is served anonymously;
        # the two reveal controls sit in its signed-in actions block and are
        # pinned on the template above.
        for path, buttons in (("/register", 2), ("/forgot", 2), ("/signin", 0)):
            status, headers, raw = self.request(path)
            body = raw.decode("utf-8")
            with self.subTest(path=path):
                self.assertEqual(status, 200, path)
                self.assertIn(SCRIPT_TAG, body, path)
                self.assertEqual(body.count(SCRIPT_TAG), 1, path)
                directives = csp_directives(body)
                self.assertIn("default-src 'none'", directives, path)
                self.assertEqual(
                    [d for d in directives if d.startswith("script-src")],
                    ["script-src 'self'"], path)
                header = headers.get("Content-Security-Policy", "")
                header_directives = [p.strip() for p in header.split(";") if p.strip()]
                self.assertIn("default-src 'none'", header_directives, path)
                self.assertEqual(
                    [d for d in header_directives if d.startswith("script-src")],
                    ["script-src 'self'"], path)
                self.assertNotIn("unsafe-inline", " ".join(
                    d for d in header_directives if d.startswith("script-src")), path)
                parsed = scan(body)
                reveal = [b for b in parsed.buttons
                          if "reveal" in b["attrs"].get("class", "").split()]
                self.assertEqual(len(reveal), buttons, path)

    def test_a_page_without_the_script_keeps_a_header_without_script_src(self) -> None:
        for path in ("/", "/faq", "/privacy"):
            status, headers, _raw = self.request(path)
            with self.subTest(path=path):
                self.assertEqual(status, 200, path)
                header = headers.get("Content-Security-Policy", "")
                self.assertIn("default-src 'none'", header, path)
                self.assertNotIn("script-src", header, path)
                self.assertNotIn("unsafe-inline", " ".join(
                    d.strip() for d in header.split(";")
                    if d.strip().startswith("script-src")), path)

    def test_reveal_js_is_served_same_origin_from_the_committed_bytes(self) -> None:
        status, headers, body = self.request("/reveal.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "text/javascript; charset=utf-8")
        self.assertEqual(headers.get("Cache-Control"), REVEAL_CACHE)
        self.assertEqual(headers.get("Content-Length"), str(len(body)))
        self.assertEqual(body, REVEAL.read_bytes())

    def test_head_answers_reveal_js_with_no_body(self) -> None:
        status, headers, body = self.request("/reveal.js", "HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "text/javascript; charset=utf-8")
        self.assertEqual(headers.get("Cache-Control"), REVEAL_CACHE)
        self.assertEqual(int(headers.get("Content-Length")), REVEAL.stat().st_size)
        self.assertEqual(body, b"")

    def test_only_the_one_path_reaches_the_script(self) -> None:
        for path in ("/reveal.js/", "/REVEAL.JS", "/js/reveal.js", "/../reveal.js",
                     "/reveal.js%00"):
            with self.subTest(path=path):
                status, _headers, _body = self.request(path)
                self.assertEqual(status, 404, path)


if __name__ == "__main__":
    unittest.main()
