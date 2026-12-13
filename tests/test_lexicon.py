#!/usr/bin/python3
"""Tests for the lexicon lint.

`tools/lexicon_lint.py` is the mechanical half of `BRAND.md` §Lexicon and of
ODL-1046's four retired terms: "log in" as a control label or in the product's
voice, "instance", "click" and "repeat the password". These tests prove both
directions — the shipped tree is clean, and a planted term in copy fails the
lint with the term, the file and the line named.

They also pin the two exceptions that keep the gate honest:

* the deck's own quoted sentences (`docs/CLAIMS.md` lines 53, 81 and 382) are
  allowed verbatim, by normalised prefix match — the retirement is of the label
  and the product's voice, not of the deck;
* a CSS comment, an HTML comment, a Python comment or a docstring carrying
  "click" or "instance" is not copy and does not fail.

Run it alone:

    /usr/bin/python3 -m unittest tests.test_lexicon -v
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import lexicon_lint  # noqa: E402

TOOL = ROOT / "tools" / "lexicon_lint.py"
MAKEFILE = ROOT / "Makefile"


def run_lint(root: Path, *paths: str) -> subprocess.CompletedProcess[str]:
    """The lint as a command, because its exit code is part of the contract."""
    command = [sys.executable, str(TOOL), "--root", str(root)]
    command.extend(paths)
    return subprocess.run(command, capture_output=True, text=True, cwd=ROOT)


def fixture(directory: str, name: str, body: str) -> Path:
    path = Path(directory) / name
    path.write_text(body, encoding="utf-8")
    return path


class ShippedTreeTests(unittest.TestCase):
    def test_the_shipped_tree_is_clean(self) -> None:
        result = run_lint(ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 findings", result.stdout)

    def test_the_makefile_wires_the_lint_into_both_gates(self) -> None:
        lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
        for gate in ("check-inner:", "check-fast:"):
            rule = next((line for line in lines if line.startswith(gate)), "")
            self.assertTrue(rule, "the Makefile has no %r rule" % gate)
            self.assertIn("lexicon", rule.split(":", 1)[1].split(),
                          "make %s does not run the lexicon gate" % gate[:-1])
        recipe = " ".join(
            line for line in lines
            if line.startswith("lexicon:") or line.lstrip().startswith("$(PYTHON) tools/lexicon_lint.py")
        )
        self.assertIn("tools/lexicon_lint.py", recipe,
                      "the lexicon target does not run tools/lexicon_lint.py")


class FixtureTests(unittest.TestCase):
    """One fixture per retired term: each fails, naming term, file and line."""

    def assert_fails(self, name: str, body: str, term: str, line: int) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, name, body)
            result = run_lint(Path(directory), name)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("%s:%d: retired term %r" % (name, line, term), result.stderr)
        self.assertIn("lexicon lint: FAIL", result.stderr)

    def test_a_log_in_control_label_fails(self) -> None:
        self.assert_fails(
            "label.html",
            '<!doctype html>\n<title>Fixture</title>\n'
            '<p><a href="/signin">Log in</a></p>\n',
            "log in", 3,
        )

    def test_an_instance_in_copy_fails(self) -> None:
        self.assert_fails(
            "instance.html",
            "<!doctype html>\n<title>Fixture</title>\n"
            "<p>Your instance is ready.</p>\n",
            "instance", 3,
        )

    def test_a_click_in_copy_fails(self) -> None:
        self.assert_fails(
            "click.html",
            "<!doctype html>\n<title>Fixture</title>\n"
            "<p>Click the link within 24 hours to confirm your email address.</p>\n",
            "click", 3,
        )

    def test_repeat_the_password_fails(self) -> None:
        self.assert_fails(
            "repeat.html",
            "<!doctype html>\n<title>Fixture</title>\n"
            "<label>Repeat the password</label>\n",
            "repeat the password", 3,
        )


class DeckSentenceTests(unittest.TestCase):
    """The allow-list is proven from the passing side too."""

    DECK = ("No one at Odile can log in unless you grant it: no standing key, "
            "no root password, no disk passphrase.")

    def test_the_decks_own_sentence_passes_in_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "deck.html",
                    "<!doctype html>\n<title>Deck</title>\n<li>%s</li>\n" % self.DECK)
            result = run_lint(Path(directory), "deck.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 findings", result.stdout)

    def test_the_allow_list_is_whitespace_normalised(self) -> None:
        wrapped = self.DECK.replace(" unless", "\n      unless")
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "wrapped.html",
                    "<!doctype html>\n<title>Deck</title>\n<li>%s</li>\n" % wrapped)
            result = run_lint(Path(directory), "wrapped.html")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_tenant_machine_sentence_passes(self) -> None:
        sentence = ("This is Odile's tenant machine: one shared workspace on our "
                    "measured AMD SEV-SNP machine. Odile holds this machine's boot "
                    "key and can log in.")
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "verify.html",
                    "<!doctype html>\n<title>Verify</title>\n<p>%s</p>\n" % sentence)
            result = run_lint(Path(directory), "verify.html")
        self.assertEqual(result.returncode, 0, result.stderr)


class AllowListTests(unittest.TestCase):
    """The allow-list is exactly five entries: the deck's three and two protocol lines."""

    EXPECTED_FILES = {
        "web/home.html", "web/terms.html", "web/faq.html", "web/verify.html",
        "web/verify-public.html", "web/privacy.html", "templates/verify.html",
        "installer/first_visit.py",
    }

    @staticmethod
    def flat(text: str) -> str:
        return lexicon_lint.normalise(text)[0]

    def test_the_list_is_exactly_four_entries(self) -> None:
        # A dead entry (a sentence no site carries) or a fifth entry is a
        # change to the lexicon, not a tidy-up: pin the shape and the terms.
        # v3.13 (t_6b4d8cc5) retires the fifth: the recovery file's
        # `Instance: {instance_id}` label left `installer/first_visit.py` with
        # the file the page no longer writes.
        self.assertEqual(len(lexicon_lint.ALLOWED), 4)
        self.assertEqual([entry.term for entry in lexicon_lint.ALLOWED],
                         ["log in", "log in", "log in", "instance"])
        self.assertEqual([entry.source for entry in lexicon_lint.ALLOWED], [
            "docs/CLAIMS.md:53", "docs/CLAIMS.md:81", "docs/CLAIMS.md:382",
            "installer/first_visit.py:1171",
        ])

    def test_every_allowed_sentence_is_a_row_of_its_source(self) -> None:
        deck = self.flat((ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8"))
        for entry in lexicon_lint.ALLOWED[:3]:
            self.assertIn(self.flat(entry.text), deck, entry.source)
        first_visit = self.flat(
            (ROOT / "installer" / "first_visit.py").read_text(encoding="utf-8"))
        for entry in lexicon_lint.ALLOWED[3:]:
            self.assertIn(self.flat(entry.text), first_visit, entry.source)

    def test_no_entry_is_dead(self) -> None:
        # Remove one entry at a time: the shipped tree must go red, so every
        # entry is load-bearing and none is a leftover.
        for index in range(len(lexicon_lint.ALLOWED)):
            entries = (lexicon_lint.ALLOWED[:index]
                       + lexicon_lint.ALLOWED[index + 1:])
            findings, _covered, _scanned = lexicon_lint.scan_tree(ROOT, entries)
            self.assertTrue(findings, "allow-list entry %d is dead" % index)

    def test_no_unlisted_site_is_allowed(self) -> None:
        # Every suppressed hit is a site this card classified, and its entry
        # names its term: a new page quoting a deck sentence is a deliberate
        # classification, not a silent pass.
        findings, covered, _scanned = lexicon_lint.scan_tree(ROOT)
        self.assertEqual(findings, [])
        self.assertEqual({name for name, _term, _line, _entry in covered},
                         self.EXPECTED_FILES)
        for name, term, line, entry in covered:
            self.assertEqual(term, entry.term, "%s:%d claimed by %r" % (name, line, entry))
        self.assertEqual({entry.source for _name, _term, _line, entry in covered},
                         {entry.source for entry in lexicon_lint.ALLOWED})

    def test_neither_protocol_entry_covers_a_deck_sentence(self) -> None:
        deck = [entry for entry in lexicon_lint.ALLOWED if entry.term == "log in"]
        protocol = [entry for entry in lexicon_lint.ALLOWED
                    if entry.term == "instance"]
        self.assertEqual((len(deck), len(protocol)), (3, 1))
        for protocol_entry in protocol:
            for deck_entry in deck:
                self.assertNotIn(self.flat(deck_entry.text),
                                 self.flat(protocol_entry.text))
                self.assertNotIn(self.flat(protocol_entry.text),
                                 self.flat(deck_entry.text))

    def test_compound_identifiers_are_not_the_retired_noun(self) -> None:
        body = ("<!doctype html>\n<title>Columns</title>\n"
                "<p>seed_tokens.instance_id, tenant_keys.instance_id, "
                "previous_instance, isinstance(row, dict).</p>\n")
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "columns.html", body)
            result = run_lint(Path(directory), "columns.html")
        self.assertEqual(result.returncode, 0, result.stderr)


class NotCopyTests(unittest.TestCase):
    """A comment or a docstring says "instance"; the lint must not read it."""

    def test_html_style_script_and_comments_are_not_copy(self) -> None:
        body = (
            "<!doctype html>\n<title>Fixture</title>\n"
            "<style>/* one click selects the whole body */</style>\n"
            "<script>// an instance of a click handler</script>\n"
            "<!-- an instance comment with a click -->\n"
            "<p>Clean copy.</p>\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "comments.html", body)
            result = run_lint(Path(directory), "comments.html")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_python_comments_and_docstrings_are_not_copy(self) -> None:
        body = (
            '"""A docstring that mentions an instance and a click."""\n'
            "# a comment about a click on the instance\n"
            "VALUE = 1\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "comments.py", body)
            result = run_lint(Path(directory), "comments.py")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_python_string_constant_is_copy_and_fails(self) -> None:
        body = '"""A clean docstring."""\nLABEL = "Your instance is ready."\n'
        with tempfile.TemporaryDirectory() as directory:
            fixture(directory, "copy.py", body)
            result = run_lint(Path(directory), "copy.py")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("copy.py:2: retired term 'instance'", result.stderr)


if __name__ == "__main__":
    unittest.main()
