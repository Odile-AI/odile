#!/usr/bin/python3
"""The icon contract every page under web/ carries (the public tree).

`tests/test_web_icon.py` proves the raster set: the committed bytes are a
fresh `tools/icon_build.py` build, the ICO carries its three tab sizes and the
touch icon is an opaque-paper mount. That proof needs PIL and the committed
proof sheet, so the module is HQ-only (`.git/info/exclude`, named in
`docs/ops/PUBLIC-TREE.md` §3) and the public tree's gate never sees it.

The page-level half needs neither PIL nor the icon build. It lives here, in the
tree that ships, so a page that loses its icon links or brings back the
`data:image/svg+xml` favicon fails `make check` on a public runner as well as at
HQ. `docs/brand/REVIEW.md`'s art test requires the same three links and the
same credit on every page.

Run it alone:

    /usr/bin/python3 -m unittest tests.test_web_pages -v
"""

from __future__ import annotations

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
TEMPLATES = ROOT / "templates"

FOCUSABLE = re.compile(r"<(a|button|input|select|textarea)\b([^>]*)>", re.IGNORECASE)
ATTRIBUTE = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')
# A landmark is `<main>` plus the named regions. A `<header>` inside `main`
# is not a banner landmark of its own (HTML-AAM), which is where these pages
# put it; this pattern counts the regions the pages name with aria-labelledby.
REGION = re.compile(r"<(?:section|nav|aside|form)\b[^>]*\baria-labelledby=\"([^\"]+)\"")


def focus_order(document: str) -> list[dict]:
    """Every focusable element in document order, the way Tab reaches them.

    The contract is about order, so this reads the markup instead of a class
    name: an anchor with an href, a button, an input that is neither hidden
    nor disabled, a select, a textarea — minus `tabindex="-1"`.
    """
    stops = []
    for match in FOCUSABLE.finditer(document):
        tag = match.group(1).lower()
        raw = match.group(2)
        attributes = {name.lower(): value for name, value in ATTRIBUTE.findall(raw)}
        if re.search(r"(?:^|\s)disabled(?:\s|=|$)", raw):
            continue
        if attributes.get("type", "").lower() == "hidden":
            continue
        if attributes.get("tabindex") == "-1":
            continue
        stops.append({"tag": tag, "attributes": attributes, "at": match.start()})
    return stops


def main_id(document: str) -> str | None:
    """The id of the page's `<main>`, or None when it carries none."""
    element = re.search(r"<main\b([^>]*)>", document)
    if element is None:
        return None
    attribute = re.search(r'\bid="([^"]+)"', element.group(1))
    return attribute.group(1) if attribute else None


def css_block(document: str, opener: str) -> str:
    """The body of the first at-rule whose prelude is `opener`."""
    start = document.index(opener)
    opening = document.index("{", start)
    depth, index = 1, opening + 1
    while index < len(document) and depth:
        if document[index] == "{":
            depth += 1
        elif document[index] == "}":
            depth -= 1
        index += 1
    return document[opening + 1 : index - 1]


CSP_META = re.compile(
    r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]*)"',
    re.IGNORECASE,
)
# BRAND.md §Interaction, *Script is first-party, and the page stands without
# it*: a public page may carry a same-origin `<script src="…">` file — no
# inline script, no `on*` attribute, no third-party origin. A relative `src`
# is required because the pages are served from more than one origin
# (`odile.fyi`, the test host, a tenant's own machine), so an absolute URL is
# not this page's own origin everywhere.
_EVENT_ATTRIBUTE = re.compile(r"^on[a-z]+$")
_URL_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_URL_ATTRIBUTES = frozenset(("href", "src", "action", "formaction", "xlink:href"))


class _ScriptRule(HTMLParser):
    """Collect every way a document breaks §Interaction's script rule."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self._inside_script = False
        self._script_has_body = False

    def handle_starttag(self, tag, attrs):
        self._attributes(tag, attrs)
        if tag == "script":
            self._check_script(attrs)
            self._inside_script = True
            self._script_has_body = False

    def handle_startendtag(self, tag, attrs):
        self._attributes(tag, attrs)
        if tag == "script":
            self._check_script(attrs)

    def handle_endtag(self, tag):
        if tag == "script" and self._inside_script:
            if self._script_has_body:
                self.problems.append("inline script body inside <script>")
            self._inside_script = False
            self._script_has_body = False

    def handle_data(self, data):
        if self._inside_script and data.strip():
            self._script_has_body = True

    def finish(self) -> list[str]:
        if self._inside_script and self._script_has_body:
            self.problems.append("inline script body inside <script>")
            self._inside_script = False
        return self.problems

    def _check_script(self, attrs):
        src = next((value for name, value in attrs if name == "src"), None)
        if src is None:
            self.problems.append("inline <script> without a src attribute")
        elif not _same_origin_source(src):
            self.problems.append("script source outside the origin: %r" % src)

    def _attributes(self, tag, attrs):
        for name, value in attrs:
            if _EVENT_ATTRIBUTE.fullmatch(name):
                self.problems.append("%s attribute on <%s>" % (name, tag))
            if (name in _URL_ATTRIBUTES and value
                    and value.strip().lower().startswith("javascript:")):
                self.problems.append("javascript: URL in %s on <%s>" % (name, tag))


def _same_origin_source(src: str) -> bool:
    value = src.strip()
    if not value or value.startswith("//") or "\\" in value:
        return False
    return _URL_SCHEME.match(value) is None


def script_rule_problems(document: str) -> list[str]:
    """Every way `document` breaks BRAND.md §Interaction's script rule.

    Empty means the page carries only same-origin `<script src="…">` files
    (or no script at all): no inline script, no `on*` attribute, no
    `javascript:` URL and no third-party script origin.
    """
    parser = _ScriptRule()
    parser.feed(document)
    parser.close()
    return parser.finish()


class Pages(unittest.TestCase):
    def pages(self) -> list[Path]:
        found = sorted(WEB.glob("*.html"))
        # Discovery, not a count: a page added to web/ is covered the moment it
        # exists, and a glob that stops matching is caught by the anchor rather
        # than by an empty loop that asserts nothing.
        self.assertIn(WEB / "index.html", found, "the landing page is not under web/")
        return found

    def test_every_page_carries_the_three_links(self) -> None:
        for page in self.pages():
            text = page.read_text(encoding="utf-8")
            self.assertIn('href="/favicon.ico"', text, page.name)
            self.assertIn('href="/icon-32.png"', text, page.name)
            self.assertIn('href="/apple-touch-icon.png"', text, page.name)

    def test_no_page_keeps_the_old_data_uri_favicon(self) -> None:
        for page in self.pages():
            self.assertNotIn("data:image/svg+xml", page.read_text(encoding="utf-8"),
                             page.name)

    def test_the_credit_sits_beside_the_icon_link(self) -> None:
        for page in self.pages():
            lines = page.read_text(encoding="utf-8").splitlines()
            link = next(i for i, line in enumerate(lines) if 'href="/favicon.ico"' in line)
            self.assertTrue(any("Lucas Cranach the Elder" in line for line in lines[link - 2:link]),
                            "%s: the icon credit is not beside the icon link" % page.name)

    def test_every_page_obeys_the_first_party_script_rule(self) -> None:
        for page in self.pages() + sorted(TEMPLATES.glob("*.html")):
            with self.subTest(page=page.name):
                text = page.read_text(encoding="utf-8")
                self.assertEqual(script_rule_problems(text), [], page.name)

    def test_a_script_free_page_keeps_default_src_none(self) -> None:
        """BRAND.md §Interaction: a page with no script keeps `default-src 'none'`."""
        for page in self.pages() + sorted(TEMPLATES.glob("*.html")):
            text = page.read_text(encoding="utf-8")
            if "<script" in text.lower():
                continue
            with self.subTest(page=page.name):
                meta = CSP_META.search(text)
                self.assertIsNotNone(meta, "%s has no CSP meta" % page.name)
                csp = meta.group(1)
                self.assertIn("default-src 'none'", csp, page.name)
                self.assertNotIn("script-src", csp, page.name)

    def test_a_page_with_script_allows_only_its_own_origin(self) -> None:
        """BRAND.md §Interaction: a page that carries script names
        `script-src 'self'` — never `'unsafe-inline'`, never a third-party origin
        — and keeps `default-src 'none'` for everything else (ODL-1115)."""
        for page in self.pages() + sorted(TEMPLATES.glob("*.html")):
            text = page.read_text(encoding="utf-8")
            if "<script" not in text.lower():
                continue
            with self.subTest(page=page.name):
                meta = CSP_META.search(text)
                self.assertIsNotNone(meta, "%s has no CSP meta" % page.name)
                csp = meta.group(1)
                self.assertIn("default-src 'none'", csp, page.name)
                directives = [part.strip() for part in csp.split(";") if part.strip()]
                script = [d for d in directives if d.split()[0] == "script-src"]
                self.assertEqual(script, ["script-src 'self'"], page.name)
                self.assertNotIn("unsafe-inline", " ".join(script))


class ScriptRuleTests(unittest.TestCase):
    """BRAND.md §Interaction, *Script is first-party, and the page stands
    without it*: a same-origin `<script src="…">` file is allowed; inline
    script, an `on*` attribute and a third-party origin are not.
    """

    def test_a_same_origin_script_file_is_allowed(self) -> None:
        for document in (
            '<p>one</p><script src="/js/reveal.js"></script>',
            '<script defer src="js/reveal.js"></script>',
            "<script type='module' src='./js/reveal.js'></script>",
            '<script src="/js/reveal.js" />',
        ):
            with self.subTest(document=document):
                self.assertEqual(script_rule_problems(document), [])

    def test_an_inline_script_is_refused(self) -> None:
        for document in (
            "<p>one</p><script>alert(1)</script>",
            '<script type="text/javascript">alert(1)</script>',
            '<script src="/js/reveal.js">alert(1)</script>',
            "<script></script>",
            "<p>one</p><script>alert(1)",
        ):
            with self.subTest(document=document):
                self.assertNotEqual(script_rule_problems(document), [])

    def test_an_event_handler_attribute_is_refused(self) -> None:
        for document in (
            '<button onclick="go()">Go</button>',
            '<img src="/a.png" onerror="go()">',
            '<body onload="go()"></body>',
            '<form onsubmit="go()"></form>',
        ):
            with self.subTest(document=document):
                self.assertNotEqual(script_rule_problems(document), [])

    def test_a_javascript_url_is_refused(self) -> None:
        for document in (
            '<a href="javascript:void(0)">x</a>',
            '<form action="javascript:go()"></form>',
        ):
            with self.subTest(document=document):
                self.assertNotEqual(script_rule_problems(document), [])

    def test_a_third_party_or_non_relative_script_is_refused(self) -> None:
        for src in (
            "https://cdn.example/reveal.js",
            "http://cdn.example/reveal.js",
            "//cdn.example/reveal.js",
            "javascript:alert(1)",
            "data:text/javascript,alert(1)",
            r"\\cdn.example\reveal.js",
            "",
        ):
            document = '<script src="%s"></script>' % src
            with self.subTest(src=src):
                self.assertNotEqual(script_rule_problems(document), [])


class KeyboardContractTests(unittest.TestCase):
    """BRAND.md §Accessibility tokens, Keyboard row, on every page under web/.

    "A skip link is the first focusable element when a page has more than one
    landmark." The order is read from the document, not from a class name: a
    page fails when the first thing Tab reaches is anything but an anchor whose
    href is that page's own main. The rule's declarations are read one by one,
    because a selector string alone let `web/roadmap.html`'s ring-less copy
    through — its `.skip:focus` revealed the link and let the user agent paint
    the ring, not the sheet's 2 px `--ink` at 3 px.
    """

    # name: (headings, named regions in document order, headers). The claim
    # template keeps its three state blocks, so three headings and the same
    # "next" region twice are the file's shape; the rendered states are pinned
    # in test_claim_page. first-visit.html and the two /verify files carry
    # state blocks too, and their shapes are pinned by their own modules.
    SHAPE = {
        # ODL-583: the account page keeps its state blocks in the file (one
        # visible per render) — the four row states plus the signed-in 404
        # (Brand gate round 2, should 2); one <main>, no named regions and no
        # <header>. ODL-578 adds the account's own actions as one named
        # region (`account-password`: the change form, the two reset links and
        # the lost-code block). ODL-1110 drops the change form, so that
        # region is the two recovery-code reset links alone and the setting id
        # stays. ODL-582 adds the re-pointed confirm state, a
        # sixth heading in the file (one visible per render). ODL-962 adds the
        # three mailed-link answers (pending, changed, closed — one visible per
        # render) and the change-of-address form as a second named region
        # (`account-email`), so the change form is not a nameless sibling.
        # ODL-978's nit-later card adds the cross-site form refusal: the same
        # paper without the signed-in furniture, a tenth heading in the file
        # (one visible per render) and no region of its own. ODL-982 adds the
        # holder's own delete as the third signed-in region; its h2 is a
        # heading inside the actions block. ODL-982's brand round 1 moves the
        # delete's answer (an eleventh heading) into this file so it inherits
        # the selection pair and the display face, so the <h1> count is 11.
        # ODL-1002: the comp's document shell puts the wordmark in a
        # `<header class="top">` inside `<main>` — a header, not a banner
        # landmark — so the file now carries one header. The 11 headings and
        # the three named settings regions are unchanged.
        # ODL-1113 adds the `unlinked` state block (ODL-1111), a twelfth
        # heading in the file (one visible per render); the regions stay the
        # same three settings sections and the actions block moves out of
        # `ready` once, shared by `ready` and `unlinked`.
        "account.html": (12, ["account-password", "account-email", "account-delete"], 1),
        # ODL-582: the console is two states (the admin's page and the
        # refusal), one visible per render; the admin's page names the one
        # action and the account table as two regions, in that order — the
        # action leads so it is above the fold (Brand gate round 1, must 4).
        # ODL-965 adds the log as the third region, after the accounts.
        # ODL-964 adds the delete action between the re-point and the codes;
        # ODL-966 adds the invitation codes as a region of its own, between
        # the delete and the accounts table.
        # ODL-1034: the console is a shell with two blocks. The allowed block
        # is `<header>` + two slots — its `<h1>` and its named regions come
        # from the view functions (`accounts_view`, `invitations_view`,
        # `log_view`, `detail_view`), which `tests/test_admin*` renders and
        # reads; the file itself keeps the refusal's one `<h1>` and the
        # masthead of each block, so 1 heading, no named region, 2 headers.
        "admin.html": (1, [], 2),
        "ceremony.html": (1, ["visit", "machine", "support"], 1),
        "claim.html": (3, ["who", "next", "next"], 1),
        # ODL-578: the reset page is register.html's multi-state shape — the
        # form and the success page, one visible per render — with no named
        # regions of its own.
        "forgot.html": (2, [], 1),
        # ODL-341/ODL-1002: the register page is one visible state per render —
        # the form, the check-your-email page and the four confirm answers
        # (`confirm` for a rate-limited live link, `used`, `used-ready`,
        # `expired`, `invalid`). The confirm button became an answer with the
        # GET that spends (ODL-1001 §10), so the file's heading count is 7.
        "register.html": (7, [], 1),
        "faq.html": (1, ["short", "gaps", "keys", "failure", "support", "place", "when"], 0),
        # ODL-1018 (D2-A) removes the `Sign-in name` row, so the preview's one
        # state names no region and the section wrapper is gone.
        "first-visit-preview.html": (1, [], 1),
        # t_a7052e95: the bench-only home page (ODILE_HOME=home). One <h1>
        # (the hero) and one <header>; the five open-door regions plus the
        # closed door's band (wait-h), which render_home() removes when the
        # door is open. docs/design/HOMEPAGE-SPEC.md §12.1.
        "home.html": (1, ["hero-h", "own-h", "how-h", "conf-h", "demo-h", "wait-h"], 1),
        "index.html": (1, [], 0),
        "privacy.html": (1, ["short", "hq", "onboard", "leaves", "never", "retention", "access", "logs"], 0),
        "roadmap.html": (1, ["now-title", "needs-title", "gates-title"], 1),
        "terms.html": (1, ["yours", "use", "egress", "suspension", "cancel", "uptime", "changes", "content", "warranty", "liability", "indemnity", "copyright", "law", "general"], 0),
    }
    ELSEWHERE = {"first-visit.html", "verify.html", "verify-public.html"}

    def pages(self) -> list[Path]:
        found = sorted(WEB.glob("*.html"))
        self.assertIn(WEB / "index.html", found)
        return found

    def test_the_first_tab_stop_on_a_multi_landmark_page_is_the_skip_link_to_its_main(self):
        for page in self.pages():
            document = page.read_text(encoding="utf-8")
            if 1 + len(REGION.findall(document)) <= 1:
                continue
            with self.subTest(page=page.name):
                target = main_id(document)
                self.assertIsNotNone(target, "the page's <main> carries no id")
                stops = focus_order(document)
                self.assertTrue(stops, "the page has no focusable element")
                first = stops[0]
                self.assertEqual(first["tag"], "a",
                                 "the first tab stop is <%s>, not the skip link" % first["tag"])
                self.assertEqual(first["attributes"].get("href"), "#" + str(target),
                                 "the skip link points at %r, not the page's main"
                                 % first["attributes"].get("href"))
                self.assertLess(first["at"], document.index("<main"),
                                "the skip link sits inside main, not before it")
                self.assertEqual(document.count('href="#%s"' % target), 1,
                                 "more than one link targets the page's main")

    def test_every_skip_link_is_off_screen_until_a_keyboard_focus_paints_the_ring(self):
        for page in self.pages():
            document = page.read_text(encoding="utf-8")
            target = main_id(document)
            stops = focus_order(document)
            if not target or not stops:
                continue
            first = stops[0]
            if not (first["tag"] == "a" and first["attributes"].get("href") == "#" + target):
                continue
            with self.subTest(page=page.name):
                # The console's sheet carries the target floor in the same
                # rule (the comp's `.skip{…;top:0;min-height:44px}`), so the
                # assertion is the declaration, not the closing brace.
                self.assertRegex(
                    document, r"\.skip\{[^}]*position:absolute[^}]*"
                              r"left:-9999px[^}]*top:0[^}]*\}",
                    "the skip link is not the sheet's off-screen element")
                rule = re.search(r"\.skip:focus-visible\{([^}]*)\}", document)
                self.assertIsNotNone(rule, "no :focus-visible rule reveals the skip link")
                assert rule is not None  # the assertion above names the failure
                declarations = rule.group(1)
                self.assertIn("left:24px", declarations, "the link stays off screen")
                self.assertIn("min-height:44px", declarations,
                              "the link is under the target floor")
                self.assertIn("background:var(--ink)", declarations)
                self.assertIn("color:var(--paper)", declarations)
                self.assertIn("outline:2px solid var(--ink)", declarations,
                              "the focus ring is not the sheet's 2 px --ink")
                self.assertIn("outline-offset:3px", declarations,
                              "the focus ring is not at the sheet's 3 px offset")
                self.assertNotIn(".skip:focus{", document,
                                 "the link shows on a mouse focus too; the sheet says "
                                 ":focus-visible")
                # The inset lives in the narrow block that carries the skip
                # link: the console has two narrow at-rules now (the page
                # title's hold at 560, the shell's own stack at 700), and the
                # shell's block is the one that moves the link. The landing's
                # own narrow layout is 820 (a full-bleed art hero), so its
                # block is read on the same terms (ODL-1049 round 2, the
                # skip link it added to `/`).
                narrow = ""
                for opener in ("@media (max-width:560px)",
                               "@media (max-width:700px)",
                               "@media (max-width:820px)"):
                    if opener in document:
                        block = css_block(document, opener)
                        if ".skip:focus-visible" in block:
                            narrow = block
                self.assertIn(".skip:focus-visible{left:18px}", narrow,
                              "the link does not follow main's 18 px inset at 390")

    def test_each_page_keeps_its_one_heading_and_its_landmarks(self):
        for page in self.pages():
            if page.name not in self.SHAPE:
                self.assertIn(page.name, self.ELSEWHERE,
                              "%s has no pinned heading/landmark shape" % page.name)
        for name, (headings, regions, headers) in self.SHAPE.items():
            document = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                self.assertEqual(len(re.findall(r"<h1\b", document)), headings,
                                 "a heading moved")
                self.assertEqual(REGION.findall(document), regions,
                                 "a landmark was added or removed")
                self.assertEqual(len(re.findall(r"<main\b", document)), 1)
                self.assertEqual(len(re.findall(r"<header\b", document)), headers)


if __name__ == "__main__":
    unittest.main()
