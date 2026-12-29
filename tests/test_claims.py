"""Tests for the claims lint.

The lint is part of `make check`: no public sentence about privacy, security or
reliability ships unless docs/CLAIMS.md allows it. These tests prove both
halves — the real tree is clean, and a planted forbidden phrase in any scanned
surface (a public page, the deck's own prose, a future FAQ) fails the lint.
"""

from __future__ import annotations

import bisect
import html
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import claims_lint  # noqa: E402

FAQ = ROOT / "web" / "faq.html"

# CLAIMS.md §3, in order: the FAQ states them before it answers anything.
GAP_TITLES = (
    "The app layer is not hardware-measured yet.",
    "The console passes through the host.",
    "Odile keeps three powers.",
)

# The one sentence the deck does not govern: the link back to the list. Headings
# and the brand link are page furniture and are skipped structurally; every
# other sentence in <main> must be a row in the deck.
UI_SENTENCES = ("Back to the list",)


def run_lint(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "claims_lint.py"), "--root", str(root)],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


def load_patterns() -> list[tuple[str, re.Pattern[str]]]:
    return [
        (phrase, claims_lint.phrase_pattern(phrase))
        for phrase in claims_lint.load_phrases(ROOT / "docs" / "CLAIMS.md")
    ]


def normalise(text: str) -> str:
    """One comparison space for a sentence: no markdown, curly quotes or dashes."""
    text = html.unescape(text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2014", "-").replace("\u2013", "-")
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def deck_copy(root: Path) -> str:
    """The deck's approved copy, minus the forbidden-phrase table."""
    text = (root / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
    text = re.sub(
        r"<!--\s*claims-lint:off\s*-->.*?<!--\s*claims-lint:on\s*-->",
        " ",
        text,
        flags=re.S,
    )
    return normalise(text)


class _MainText(HTMLParser):
    """The page's visible prose, as a browser would join it.

    Headings are skipped: they are page furniture (checked against the deck by
    the ordering test and by the phrase lint), and a heading has no full stop,
    so it would otherwise fuse with the sentence that follows it.
    """

    BLOCKS = {"main", "section", "p", "li", "dt", "dd", "h1", "h2", "h3", "ul", "ol", "dl", "br"}
    HEADINGS = {"h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.in_main = False
        self.in_heading = False
        self.in_brand = False
        # A table is an inventory, not prose: its cells are field names, reasons
        # and retention fragments, checked by tests/test_legal.py against the
        # schema, not by the sentence mapping. The FAQ has no table; the privacy
        # page is almost all table, so without this every cell would fuse into
        # one unreadable sentence.
        self.in_table = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "main":
            self.in_main = True
        elif tag == "a" and "brand" in (dict(attrs).get("class") or ""):
            self.in_brand = True
        elif tag == "table":
            self.in_table = True
        elif tag in self.HEADINGS:
            self.in_heading = True
        elif tag in self.BLOCKS:
            self.chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "main":
            self.in_main = False
        elif tag == "a" and self.in_brand:
            self.in_brand = False
        elif tag == "table":
            self.in_table = False
        elif tag in self.HEADINGS:
            self.in_heading = False
            self.chunks.append(" ")
        elif tag in self.BLOCKS:
            self.chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if self.in_main and not self.in_heading and not self.in_brand and not self.in_table:
            self.chunks.append(data)


def body_text(page: str) -> str:
    parser = _MainText()
    parser.feed(page)
    return normalise("".join(parser.chunks))


def sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]


class ClaimsDeckTests(unittest.TestCase):
    def test_lint_list_is_parsed_from_the_deck(self):
        phrases = claims_lint.load_phrases(ROOT / "docs" / "CLAIMS.md")
        self.assertIn("unhackable", phrases)
        self.assertIn("zero-knowledge", phrases)
        self.assertGreaterEqual(len(phrases), 10)

    def test_v2_access_phrases_are_forbidden(self):
        phrases = claims_lint.load_phrases(ROOT / "docs" / "CLAIMS.md")
        for phrase in (
            "we hold your keys",
            "we can log in",
            "operator access",
            "no one can access",
        ):
            self.assertIn(phrase, phrases)

    def test_phrase_matching_handles_hyphenation_and_case(self):
        pattern = claims_lint.phrase_pattern("zero knowledge")
        self.assertTrue(pattern.search("ZERO-KNOWLEDGE"))
        self.assertTrue(pattern.search("zero knowledge"))
        self.assertFalse(pattern.search("knowledgeless"))

    def test_off_block_is_skipped(self):
        patterns = [("unhackable", claims_lint.phrase_pattern("unhackable"))]
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.html"
            page.write_text(
                "<!-- claims-lint:off -->\n"
                "<p>unhackable</p>\n"
                "<!-- claims-lint:on -->\n"
                "<p>verifiable</p>\n",
                encoding="utf-8",
            )
            self.assertEqual(claims_lint.scan(page, patterns), [])

    def test_unclosed_off_block_is_reported(self):
        patterns = [("unhackable", claims_lint.phrase_pattern("unhackable"))]
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.html"
            page.write_text(
                "<!-- claims-lint:off -->\n<p>unhackable</p>\n",
                encoding="utf-8",
            )
            findings = claims_lint.scan(page, patterns)
        self.assertEqual(len(findings), 1)
        self.assertIn("no matching claims-lint:on", findings[0])

    def test_marker_mentioned_in_prose_does_not_toggle(self):
        patterns = [("unhackable", claims_lint.phrase_pattern("unhackable"))]
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.html"
            page.write_text(
                "<p>Fence the table with a claims-lint:off block.</p>\n"
                "<p>unhackable</p>\n",
                encoding="utf-8",
            )
            findings = claims_lint.scan(page, patterns)
        self.assertEqual(len(findings), 1)
        self.assertIn("page.html:2", findings[0])

    def test_deck_prose_is_clean_outside_the_off_block(self):
        self.assertEqual(claims_lint.scan(ROOT / "docs" / "CLAIMS.md", load_patterns()), [])

    def test_the_deck_carries_the_strict_bar_rows(self):
        # ODL-459/470/471/472 quote these; the pages and the ready email ship
        # first, so the deck must lead them. v3.9 replaced the v3.4 Model A
        # rows (a user boot key, a passphrase, a sign-in set during install);
        # v3.11 (ODL-577) replaced the first-visit sign-in row with D-1, the
        # operator row with D-3 and the HQ data row with D-8.
        text = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        for sentence in (
            "No one at Odile holds a key to your machine: no standing key, "
            "no root password, no disk passphrase. The password you chose is "
            "the only sign-in.",
            "The boot key in the command line is a public key with no private half. "
            "It is plumbing, not a credential.",
            "The disk unlocks only on the boot you verify. Change the image, and it stays locked.",
            "There is no passphrase to type. The disk key is sealed to the measured boot, "
            "and no one at Odile holds it.",
            "After a reboot, it starts itself. The seal is the key.",
            "Your Odile password opens your machine and your account page. "
            "You chose it when you registered. It is the only app-layer gate: no 2FA in alpha.0.",
            "A support grant is a time-boxed door into the running machine. It ends for "
            "new logins when it expires or you revoke it.",
            "At HQ we hold your email, the record of your machine, a boot key with "
            "no private half, a hash of your password and a hash of your recovery code. "
            "Not the disk key. Not your password itself.",
            "A repeating job — the morning brief, a watchdog — runs when the machine "
            "comes back up if it was due while it was down.",
        ):
            self.assertIn(sentence, text)

    def test_a_held_row_is_not_on_a_public_page(self):
        # ODL-466's verdict blocks these on the re-key (t_28dda3b7), the
        # sign-in window (ODL-925) and the M2 drills; CLAIMS.md §1a
        # holds them from the public pages until their card lands. The deck
        # keeps the row, the page does not quote the clause. ODL-474 landed the
        # backup and grant rows as v3.10 and t_5f10dd14 landed the retention
        # row on 19 November 2026; t_6d23b7ce re-cut it to A6's two choices on
        # 30 November 2026 (ODL-964); t_66fcaa02 landed the place row's
        # "Backups are off-site" on 28 November 2026 once ODL-938's BX11 drill
        # measured the destination, so what is left is the disk-custody
        # cluster and the dropped timing. The homepage (t_a7052e95) landed
        # D-3's tail on its trust strip, so the sign-in cluster is no longer
        # held; the disk-custody rows and the dropped timing are.
        # ODL-521/522/523 cleared the image's public bench password that
        # §0.2 named; ODL-925 is what writes the registration verifier at
        # provision and turns the first visit into a login.
        held = (
            "The disk unlocks only on the boot you verify.",
            "The disk key is sealed to the measured boot",
            "Not the disk key",
            "We can stop it. We cannot read it.",
            "On a tenant machine, Odile cannot read the disk",
            "The hosting provider sees ciphertext",
            "Claiming takes 3 minutes",
        )
        # ODL-925 landed D-1 ("It is the only app-layer gate: no 2FA in
        # alpha.0.") on the first-visit page and its preview — the card the
        # deck's §1a row named as its landing — so that clause is no longer a
        # held one. Every other page keeps every other held clause off.
        surfaces = sorted((ROOT / "web").glob("*.html")) + [ROOT / "README.md"]
        for path in surfaces:
            text = path.read_text(encoding="utf-8").lower()
            for clause in held:
                self.assertNotIn(clause.lower(), text,
                                 "%s quotes a held clause: %r" % (path.name, clause))

    def test_the_v310_landing_is_verbatim_on_its_surfaces(self):
        # The deck leads the pages: every page carries the rows the change log
        # landed (ODL-474's fourth DoD). v3.11 (ODL-577) re-cut the three
        # sentences this test pinned, so the version pin moves and the two
        # passages D-6 keeps verbatim stay. The header's own binding to the
        # change log is `HeaderTests`, below (t_4ae3d224).
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        self.assertIn("| 2026-11-14 | v3.10:", deck)
        faq = (ROOT / "web" / "faq.html").read_text(encoding="utf-8")
        terms = (ROOT / "web" / "terms.html").read_text(encoding="utf-8")
        claim = (ROOT / "web" / "claim.html").read_text(encoding="utf-8")
        first = (ROOT / "web" / "first-visit.html").read_text(encoding="utf-8")
        for passage in (
            "One recovery code is the way back: it resets your sign-in and "
            "opens your backup.",
            "We rebuild it; you type your recovery code on the rebuilt machine "
            "and it restores last night's backup. There is no file to find: the "
            "code is the only thing to keep.",
            "If the disk will not open, the machine is rebuilt and you restore from "
            "your backup.",
            "Ask the agent to run <code>odile-diag</code> and email the bundle to "
            "help@odile.fyi.",
        ):
            self.assertIn(passage, faq, "web/faq.html does not carry %r" % passage)
        self.assertIn("Backed up nightly. Rebuildable in under an hour — without a key.",
                      terms, "web/terms.html does not carry the reliability row")
        self.assertNotIn("Backed up nightly", faq,
                         "web/faq.html gained the reliability row; ODL-474 keeps it off")
        self.assertIn(
            "A support grant is a time-boxed door into the running machine. It ends "
            "for new logins when it expires or you revoke it.",
            claim, "web/claim.html does not carry A10 back",
        )
        self.assertEqual(
            first.count("One recovery code is the way back: it resets your "
                        "sign-in and opens your backup."), 2,
            "web/first-visit.html's two done pages must carry A9's sentence",
        )


MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

HEADER_RE = re.compile(r"^# Odile — claims deck \((v[0-9]+\.[0-9]+[a-z]*),")
CHANGE_LOG_HEAD = "| Date | Change | By |"
CHANGE_LOG_ROW_RE = re.compile(
    r"^\| (\d{4}-\d{2}-\d{2}) \| (v[0-9]+\.[0-9]+[a-z]*):")


def change_log_rows(deck: str) -> list[tuple[str, str]]:
    """The deck's §6 rows as ``(iso date, version token)``, in file order.

    A row without a version token (the first, ``| 2026-11-05 | First
    version…``) is not a revision, so it is skipped rather than ending the
    table; the first line that is not a table row ends it.
    """
    lines = deck.splitlines()
    try:
        start = lines.index(CHANGE_LOG_HEAD)
    except ValueError:
        return []
    rows: list[tuple[str, str]] = []
    for line in lines[start + 2:]:
        match = CHANGE_LOG_ROW_RE.match(line)
        if match:
            rows.append((match.group(1), match.group(2)))
        elif not line.startswith("|"):
            break
    return rows


def long_date(iso: str) -> str:
    """``2026-12-14`` → ``14 December 2026``, the header's own date form."""
    year, month, day = (int(part) for part in iso.split("-"))
    return "%d %s %d" % (day, MONTHS[month - 1], year)


class HeaderTests(unittest.TestCase):
    """The header names the deck's current revision, and cannot go stale.

    Every landing card and growth's queue says which revision a sentence was
    checked against by quoting the header, so a header that lags the change
    log makes every one of those citations wrong. It lagged once: the version
    and date were typed on 2 December 2026 and twenty-five v3.13 rows landed
    under them, because the pin was a literal. t_4ae3d224 replaced the literal
    with this binding (`docs/product/REVIEW-2026-12-14.md` §1).
    """

    def test_the_header_names_the_decks_last_change_log_row(self):
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        lines = deck.splitlines()
        header = HEADER_RE.match(lines[0])
        if header is None:
            self.fail(
                "line 1 is not '# Odile — claims deck (v<version>, …)': %r"
                % lines[0])
        rows = change_log_rows(deck)
        self.assertTrue(rows, "the deck's §6 change-log table did not parse")
        date, version = rows[-1]
        self.assertEqual(
            header.group(1), version,
            "the header names %s and the last change-log row is %s (%s): a deck "
            "edit moves the header with its row" % (header.group(1), version, date),
        )
        reviewed = [line for line in lines if line.startswith("**Last reviewed:**")]
        self.assertEqual(
            len(reviewed), 1, "the deck must carry one 'Last reviewed' line")
        self.assertIn(
            "**Last reviewed:** %s ·" % long_date(date), reviewed[0],
            "the header's review date is not the last change-log row's date (%s)"
            % long_date(date),
        )


class RecoveryCodeMemoTests(unittest.TestCase):
    """The deck lands the memo's rows verbatim, not a paraphrase of them.

    The rows and reductions are `docs/product/DECISION-one-recovery-code.md` §4
    (Savio, 20 November 2026). That memo is an HQ-only record — it sits in
    `.git/info/exclude` — so a public clone skips the comparison and the deck's
    own text is still asserted above; on HQ the comparison runs and a reworded
    row fails here before a page quotes it.
    """

    MEMO = ROOT / "docs" / "product" / "DECISION-one-recovery-code.md"

    def memo(self) -> str:
        if not self.MEMO.is_file():
            self.skipTest("the HQ-only memo is absent in a public clone")
        return self.MEMO.read_text(encoding="utf-8")

    def deck(self) -> str:
        return normalise((ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8"))

    def test_every_row_the_memo_approves_is_in_the_deck_verbatim(self):
        memo = self.memo()
        rows = re.findall(r'^\| \*\*(D-\d+)\*\* \| "(.*?)" \|', memo, re.M)
        self.assertGreaterEqual(len(rows), 13, "the memo's §4 table did not parse")
        deck = self.deck()
        missing = [rid for rid, sentence in rows if normalise(sentence) not in deck]
        self.assertEqual(missing, [], "rows the memo approves and the deck does not carry")
        self.assertIn("D-1", {rid for rid, _ in rows})
        self.assertIn("D-20", {rid for rid, _ in rows})

    def test_every_reduction_the_memo_records_is_in_the_deck(self):
        memo = self.memo()
        rows = re.findall(r'^\| \*\*(D-1[2-7]|D-19)\*\* \| [^|]+ \| "(.*?)" \(', memo, re.M)
        self.assertEqual(sorted(rid for rid, _ in rows),
                         ["D-13", "D-14", "D-15", "D-16", "D-17", "D-19"])
        deck = self.deck()
        missing = [rid for rid, sentence in rows if normalise(sentence) not in deck]
        self.assertEqual(missing, [], "reductions the memo records and the deck does not carry")

    def test_d12_the_change_forms_reduction_is_retired(self):
        """The account page's change form is cut (t_479aacae, ODL-1110).

        Its reduction has no surface, so the deck records the retirement in the
        reductions intro and drops the sentence; no page may quote it again.
        """
        memo = self.memo()
        self.assertTrue(
            re.search(r"^\| \*\*D-12\*\* \| retired 29 December 2026", memo, re.M),
            "the memo records D-12 as retired",
        )
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        self.assertIn("**D-12 is retired**", deck)
        self.assertNotIn("This changes your account password.", deck)
        self.assertNotIn("This changes your account password.", memo)

    def test_the_deck_names_no_row_the_memo_does_not(self):
        memo = self.memo()
        approved = set(re.findall(r"^\| \*\*(D-\d+)\*\*", memo, re.M))
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        # One or two digits only: `D-002` is the claims-deck decision's own
        # number (`docs/AGENT-ORG.md` §3), not a row in this memo.
        named = {"D-" + digits for digits in re.findall(r"\bD-(\d{1,2})\b", deck)}
        self.assertEqual(sorted(named - approved), [],
                         "a D-row the deck cites is not in the memo")


class FaqTests(unittest.TestCase):
    """The FAQ is public copy: every sentence maps to a row, gaps first."""

    def test_the_faq_exists_and_is_scanned(self):
        self.assertTrue(FAQ.is_file(), "web/faq.html is the card's page")
        scanned = {
            path.resolve()
            for path in claims_lint.iter_files(ROOT.resolve(), claims_lint.DEFAULT_PATHS)
        }
        self.assertIn(FAQ.resolve(), scanned, "the claims lint does not scan the FAQ")

    def test_every_faq_sentence_maps_to_the_deck(self):
        deck = deck_copy(ROOT)
        allowed = {normalise(sentence) for sentence in UI_SENTENCES}
        unmatched = [
            sentence
            for sentence in sentences(body_text(FAQ.read_text(encoding="utf-8")))
            if normalise(sentence) not in allowed and normalise(sentence) not in deck
        ]
        self.assertEqual(unmatched, [], "sentences with no CLAIMS.md row: %r" % (unmatched,))

    def test_the_faq_states_the_three_gaps_before_the_first_question(self):
        page = FAQ.read_text(encoding="utf-8")
        self.assertIn("<dt>", page, "the FAQ has no questions")
        first_question = page.index("<dt>")
        positions = []
        for gap in GAP_TITLES:
            self.assertIn(gap, page)
            positions.append(page.index(gap))
        self.assertEqual(positions, sorted(positions), "the gaps are out of order")
        self.assertLess(max(positions), first_question, "the gaps come after the first question")

    def test_the_short_version_scopes_the_no_login_claim(self):
        # The read-through accepted this: "No one at Odile can log in" is false
        # during a user-granted support session, so the page's summary and the
        # meta description carry the scoped row, not the absolute one.
        page = FAQ.read_text(encoding="utf-8")
        short = re.search(
            r'<section aria-labelledby="short">(.*?)</section>', page, re.S
        )
        self.assertIsNotNone(short, "the FAQ has no short version")
        assert short is not None
        self.assertIn("No one at Odile can log in unless you grant it", short.group(1))
        self.assertNotIn("No one at Odile can log in to your machine", short.group(1))
        meta = re.search(r'<meta name="description" content="([^"]+)"', page)
        self.assertIsNotNone(meta, "the FAQ has no meta description")
        assert meta is not None
        self.assertIn("No one at Odile can log in unless you grant it", meta.group(1))


class PlantedPhraseTests(unittest.TestCase):
    """A clean tree passes; a phrase planted in any scanned surface fails."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        shutil.copyfile(ROOT / "docs" / "CLAIMS.md", self.root / "docs" / "CLAIMS.md")

    def test_default_scan_covers_the_deck_and_the_future_faq(self):
        self.assertIn("docs/CLAIMS.md", claims_lint.DEFAULT_PATHS)
        self.assertIn("docs/FAQ.md", claims_lint.DEFAULT_PATHS)

    def test_clean_tree_scans_the_deck(self):
        scanned = {
            path.resolve()
            for path in claims_lint.iter_files(ROOT.resolve(), claims_lint.DEFAULT_PATHS)
        }
        self.assertIn((ROOT / "docs" / "CLAIMS.md").resolve(), scanned)

    def test_planted_phrase_in_a_public_page_fails(self):
        web = self.root / "web"
        web.mkdir()
        (web / "index.html").write_text("<p>We hold your keys.</p>\n", encoding="utf-8")
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("web/index.html:1", result.stderr)
        self.assertIn("we hold your keys", result.stderr)

    def test_planted_phrase_in_the_faq_page_fails(self):
        web = self.root / "web"
        web.mkdir()
        (web / "faq.html").write_text(
            "<p>No one can access the machine.</p>\n", encoding="utf-8"
        )
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("web/faq.html:1", result.stderr)
        self.assertIn("no one can access", result.stderr)

    def test_planted_phrase_in_deck_prose_fails(self):
        deck = self.root / "docs" / "CLAIMS.md"
        deck.write_text(
            deck.read_text(encoding="utf-8") + "\nThe operator access is included.\n",
            encoding="utf-8",
        )
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("docs/CLAIMS.md", result.stderr)
        self.assertIn("operator access", result.stderr)

    def test_planted_phrase_inside_the_off_block_is_skipped(self):
        deck = self.root / "docs" / "CLAIMS.md"
        deck.write_text(
            deck.read_text(encoding="utf-8").replace(
                "<!-- claims-lint:off -->",
                "<!-- claims-lint:off -->\n\nOperator access.\n",
                1,
            ),
            encoding="utf-8",
        )
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_planted_phrase_in_an_existing_faq_fails(self):
        (self.root / "docs" / "FAQ.md").write_text(
            "No one can access the machine.\n", encoding="utf-8"
        )
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("docs/FAQ.md:1", result.stderr)


EMAIL_DIR = ROOT / "templates" / "emails"

# The strict bar's retired copy. It is not on the deck's §2 lint list — that
# list forbids *terms* ("we hold your keys", "operator access"), not these
# sentences — so `claims_lint` alone cannot catch a template that quotes the
# v3.7 ceremony again. Measured 2026-11-23: `Paste an SSH public key you
# control.` planted in `templates/emails/invite.txt` left both the claims and
# the brand lint green (docs/evidence/a2-email-lint.md). The four sentences are
# v3.7 rows in `docs/product/CLAIMS-RECUT-STRICT.md` §2 A5/§3 and were in
# `BRAND.md` §Email's invite table (`:739-741`) and `prototype/userflow.html`;
# ODL-581 (`238c22b`), ODL-928 (`18188d7`) and `t_5be4968e` (`d5c88a7`) took
# the templates to the strict bar, by hand. This tuple is that hand step, pinned.
RETIRED_STRICT_BAR = (
    "Paste an SSH public key you control",
    "set your sign-in",
    "the machine waits for you",
    "about 20 minutes of setup",
)


def retired_hits(
    path: Path, sentences: tuple[str, ...] = RETIRED_STRICT_BAR
) -> list[str]:
    """`path:line: retired sentence` for every retired strict-bar sentence.

    The templates wrap at about 78 columns, so the match runs over the whole
    file with any run of whitespace or a hyphen between words, and the line
    number comes from the offset where the match starts: a wrapped
    reintroduction is caught as surely as a one-line one.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    hits: list[str] = []
    for sentence in sentences:
        body = r"[\s-]+".join(re.escape(word) for word in sentence.split())
        for match in re.finditer(body, text, re.IGNORECASE):
            line = bisect.bisect_right(offsets, match.start())
            hits.append(f"{path}:{line}: retired {sentence!r}")
    return hits


class EmailTemplateTests(unittest.TestCase):
    """The four templates a tester receives are inside the claims lint.

    ODL-349: `DEFAULT_PATHS` stopped at `web`, `app.py` and the deck, so the
    invitation, the confirmation, the ready email and the support reply were
    checked only by `tools/brand_lint.py` (colours, type, surfaces) and by hand
    against `BRAND.md` §Email. A phrase on the deck's lint list now fails
    inside `templates/emails/`; the strict bar's retired copy, which the deck's
    list does not name, is pinned here as well.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        shutil.copyfile(ROOT / "docs" / "CLAIMS.md", self.root / "docs" / "CLAIMS.md")

    def test_the_four_templates_a_tester_receives_are_in_the_default_scan(self):
        scanned = {
            path.resolve()
            for path in claims_lint.iter_files(ROOT.resolve(), claims_lint.DEFAULT_PATHS)
        }
        for name in ("invite.txt", "confirm.txt", "ready.txt", "support.md"):
            template = EMAIL_DIR / name
            self.assertTrue(template.is_file(), "templates/emails/%s is missing" % name)
            self.assertIn(
                template.resolve(),
                scanned,
                "the claims lint does not scan templates/emails/%s" % name,
            )

    def test_a_deck_phrase_planted_in_the_invitation_fails_the_lint(self):
        # A path in DEFAULT_PATHS is not coverage: the scan has to report the
        # file and the line. The temp tree carries the real deck and one email.
        emails = self.root / "templates" / "emails"
        emails.mkdir(parents=True)
        (emails / "invite.txt").write_text(
            "Hello,\n\nWe can log in to your machine.\n", encoding="utf-8"
        )
        result = run_lint(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("templates/emails/invite.txt:3", result.stderr)
        self.assertIn("we can log in", result.stderr)

    def test_no_retired_strict_bar_sentence_is_in_a_template(self):
        hits: list[str] = []
        for template in sorted(EMAIL_DIR.iterdir()):
            if template.suffix in {".txt", ".md"}:
                hits.extend(retired_hits(template))
        self.assertEqual(
            hits, [], "a retired strict-bar sentence is back in an email template"
        )

    def test_the_retirement_guard_reads_through_a_wrapped_line(self):
        # Nothing else proves the guard can see a sentence the template wrapped
        # at 78 columns; a per-line grep would pass and the email would ship.
        wrapped = self.root / "wrapped.txt"
        wrapped.write_text(
            "You paste an SSH public key you\ncontrol, then wait.\n", encoding="utf-8"
        )
        self.assertEqual(
            retired_hits(wrapped, ("Paste an SSH public key you control",)),
            [f"{wrapped}:1: retired 'Paste an SSH public key you control'"],
        )


class PrivacyTests(unittest.TestCase):
    """The privacy page is public copy too: prose must be a deck row."""

    PAGE = ROOT / "web" / "privacy.html"

    def test_the_page_exists_and_is_scanned(self):
        self.assertTrue(self.PAGE.is_file(), "web/privacy.html is the card's page")
        scanned = {
            path.resolve()
            for path in claims_lint.iter_files(ROOT.resolve(), claims_lint.DEFAULT_PATHS)
        }
        self.assertIn(self.PAGE.resolve(), scanned, "the claims lint does not scan the privacy page")

    def test_the_backup_retention_row_is_verbatim_on_both_pages(self):
        # ODL-982: Savio's 2026-12-01 answer to ODL-976 (06:52Z, comment on
        # t_e0eb0a1f) restores the 30-day row and retires v3.11f's two
        # choices (t_6d23b7ce / ODL-964): on either delete the encrypted
        # backup is kept 30 days, then deleted. The privacy page's retention
        # list is the row's home; the FAQ's place answer carries it beside
        # the Montreal sentence, so a reader asking "where is the machine?"
        # is told what happens to the copy when the account is deleted.
        # ODL-1036: the row is qualified — a machine deleted at hour 2 may
        # never have had a backup, so the sentence says "if there is one".
        # The row replacement keeps Savio's 2026-12-01 answer (v3.11g) and
        # weakens it only enough to be true in the measured no_backup state.
        row = (
            "When your account is deleted, the encrypted backup, if there is "
            "one, is kept 30 days, then deleted. Odile can delete it, not read "
            "it — unless an operator keeps a recovery code you entered at a "
            "password reset, which derives the backup key."
        )
        privacy = self.PAGE.read_text(encoding="utf-8")
        faq = FAQ.read_text(encoding="utf-8")
        self.assertIn(row, privacy, "web/privacy.html does not carry the retention row")
        self.assertIn(row, faq, "web/faq.html does not carry the retention row")
        # t_2abed10a: the terms state the same qualifier in both of their
        # deleted-account clauses (the end of the alpha and suspension), and
        # the first keeps v3.13's /forgot caveat beside its own "Odile can
        # delete the backup; it cannot read it" variant. Pinned here because
        # nothing else read the page: a reverted qualifier passed the whole
        # focused set at head 99f86c6e (verifier of t_2abed10a).
        terms = (ROOT / "web" / "terms.html").read_text(encoding="utf-8")
        self.assertEqual(
            terms.count("the encrypted backup, if there is one, is kept for 30 days"),
            2,
            "web/terms.html does not carry the qualified retention row in both clauses",
        )
        self.assertIn(
            "it cannot read it — unless an operator keeps a recovery code you "
            "entered at a password reset, which derives the backup key.",
            terms,
            "web/terms.html keeps an absolute read claim the /forgot caveat refutes",
        )
        # t_66fcaa02: the place row's second sentence landed once ODL-938's
        # drill measured the destination; the FAQ carries the whole row verbatim.
        self.assertIn(
            "The machine is in Montreal, Canada. Backups are off-site.",
            faq,
            "web/faq.html does not carry the place row verbatim",
        )
        # The destination cell is measured, not the old "off-site SFTP box" or
        # the HQ stand-in: ADR-004 §4.4's sentence, proved by the BX11 drill.
        self.assertIn(
            "an SFTP storage box in the European Union (Finland), operated by Hetzner",
            privacy,
        )

    def test_the_heartbeat_row_names_the_upgrade_booking_in_three_homes(self):
        # ODL-955 / ADR-005 §8 item 10: the one new fact the upgrade flow puts
        # on the wire is the booking's release and window, and the approved
        # heartbeat row names it. The prose list is bound to the deck by the
        # sentence mapping above; the two inventory cells are table text, which
        # that mapping skips, so this pin carries them.
        row = (
            "A heartbeat is a signed note from your machine: that it is up, "
            "its disk, uptime, spend and versions, the last backup, the last "
            "brief, and an upgrade's release and booked window. It carries no "
            "prompt and no file."
        )
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        privacy = self.PAGE.read_text(encoding="utf-8")
        self.assertIn(row, deck, "the deck's heartbeat row is not the approved sentence")
        self.assertIn(row, privacy, "the privacy page's prose list does not carry the row verbatim")
        for cell in (
            "that the machine is up; disk, spend, versions, the last backup "
            "and an upgrade's release and booked window",
            "state, disk, spend, versions, the last backup and an upgrade's "
            "release and booked window",
        ):
            self.assertIn(
                cell,
                privacy,
                f"the privacy page's inventory does not name the booking: {cell!r}",
            )

    def test_every_privacy_sentence_maps_to_the_deck(self):
        deck = deck_copy(ROOT)
        allowed = {normalise(sentence) for sentence in UI_SENTENCES}
        unmatched = [
            sentence
            for sentence in sentences(body_text(self.PAGE.read_text(encoding="utf-8")))
            if normalise(sentence) not in allowed and normalise(sentence) not in deck
        ]
        self.assertEqual(unmatched, [], "sentences with no CLAIMS.md row: %r" % (unmatched,))


class ReadmeTests(unittest.TestCase):
    """The README's opening is public copy: every sentence is a deck row.

    `claims_lint` catches a forbidden phrase, not an unapproved sentence. Savio
    rewrote the README on the public tree on 2026-11-14 (`2d8999d`, `a5c3428`)
    and its headline, its lede and one closing clause were privacy sentences no
    row carried; the lint stayed green (t_0d4ebfd8). The FAQ and the privacy
    page already have this test; the opening block is the part Savio rewrites by
    hand, so it gets one too. The rest of the README is component lists and the
    demo table, not claims.
    """

    PAGE = ROOT / "README.md"

    def opening(self) -> str:
        text = self.PAGE.read_text(encoding="utf-8")
        head = text.split("\n## ", 1)[0]
        # The H1 is the product name, not a sentence; a heading has no full stop
        # and would otherwise fuse with the headline under the splitter.
        body = "\n".join(line for line in head.splitlines() if not line.startswith("# "))
        # A markdown link is a citation, not copy: compare the words.
        body = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body)
        return normalise(body)

    def test_every_readme_opening_sentence_maps_to_the_deck(self):
        deck = deck_copy(ROOT)
        allowed = {normalise(sentence) for sentence in UI_SENTENCES}
        unmatched = [
            sentence
            for sentence in sentences(self.opening())
            if normalise(sentence) not in allowed and normalise(sentence) not in deck
        ]
        self.assertEqual(unmatched, [], "sentences with no CLAIMS.md row: %r" % (unmatched,))

    def test_the_opening_span_is_not_empty(self):
        # A silent pass is the failure mode: if the split stops finding the
        # opening, the mapping above would check nothing. Pin its shape.
        self.assertGreaterEqual(len(sentences(self.opening())), 3)


class PublicSurfaceTests(unittest.TestCase):
    def test_public_surfaces_pass_the_lint(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "claims_lint.py"), "--root", str(ROOT)],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("claims lint: OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
