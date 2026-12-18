#!/usr/bin/python3
"""No test fixture may carry a hard-coded expiry date inside the next year.

`tests/test_admin_views.py`'s invitation-state fixture seeded the outstanding
code with `expires_at = "2026-12-15T09:00:00Z"`, so from 09:00Z that day the
state filter answered 0 outstanding and 2 expired — `main` red one process and
under four lanes (t_9d5ef0cb, fixed in commit f4a659b5). The census that found
it also found three more now-sensitive fixtures (the paging helper's `%d`
pair and `tests/test_admin.py`'s `seed_code` default and `code_row`). A
fixture's expiry derives from its own clock read, never from a calendar date.

This module is the durable scan for that class: it walks `tests/test_*.py`
with `ast` and reports every expiry-bearing keyword or dict key (`expires_at`,
`expires`, `expiry`, `deadline`, `valid_until`, `not_after`) whose value is a
hard-coded ISO-8601 datetime literal inside `(now, now + 365 days]`. A past
date is a static record and passes; a far-future sentinel (at least five years
out) passes too. A date-only literal (`2027-06-30`) is not a datetime and is
not in the class. The live tree is green, and a planted temp fixture whose
expiry is 30 days ahead of one clock read is red with its `path:line`.

Run the scan alone with `--scan [--root <checkout>]`; it exits 1 and prints
one `path:line: key='literal'` per finding.
"""

from __future__ import annotations

import argparse
import ast
import re
import shutil
import sys
import tempfile
import unittest
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: The keyword names and dict keys an expiry is written under in the suite.
EXPIRY_KEYS = frozenset({
    "expires_at", "expires", "expiry", "deadline", "valid_until", "not_after",
})

#: A hard-coded datetime this close to the wall clock is a date bomb: the
#: fixture passes today and turns the suite red on a future run.
WINDOW = timedelta(days=365)

#: A far-future sentinel is deliberate ("never expires") and passes.
FAR_FUTURE = timedelta(days=366 * 5)

#: A datetime literal carries a date, a time separator and a clock time. A bare
#: date (`2027-06-30`, as `tests/test_leak_scan.py`'s allowlist rows use) is not
#: a datetime literal and must not be flagged.
_ISO_DATETIME = re.compile(
    r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:?\d{2})?"
)


def iso_stamp(moment: datetime) -> str:
    """A UTC instant in the suite's ISO-8601 stamp shape."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_datetime(text: str) -> datetime | None:
    """The UTC instant a hard-coded ISO-8601 datetime literal names, or None."""
    if not _ISO_DATETIME.fullmatch(text):
        return None
    normalized = text
    if normalized[-1:] in ("Z", "z"):
        normalized = normalized[:-1] + "+00:00"
    normalized = normalized.replace("t", "T").replace(" ", "T")
    try:
        moment = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


@dataclass(frozen=True)
class Finding:
    """One dated expiry literal, named the way a failure prints it."""

    path: str
    line: int
    key: str
    value: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.key}={self.value!r}"


def _constant_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_date_bomb(value: str, now: datetime) -> bool:
    moment = parse_iso_datetime(value)
    return moment is not None and now < moment <= now + WINDOW


def scan_source(source: str, path: str, now: datetime) -> list[Finding]:
    """Every dated expiry literal in one module, naming `path:line`."""
    tree = ast.parse(source, filename=path)
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword):
            value = _constant_str(node.value)
            if (node.arg in EXPIRY_KEYS and value is not None
                    and _is_date_bomb(value, now)):
                findings.append(
                    Finding(path, node.value.lineno, node.arg, value))
        elif isinstance(node, ast.Dict):
            for key_node, value_node in zip(node.keys, node.values):
                key = _constant_str(key_node)
                value = _constant_str(value_node)
                if (key in EXPIRY_KEYS and value is not None
                        and _is_date_bomb(value, now)):
                    findings.append(
                        Finding(path, value_node.lineno, key, value))
        elif isinstance(node, ast.Assign):
            # `row["expires_at"] = "..."` is the same dict key, written after
            # the literal is built.
            value = _constant_str(node.value)
            if value is None or not _is_date_bomb(value, now):
                continue
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    key = _constant_str(target.slice)
                    if key in EXPIRY_KEYS:
                        findings.append(
                            Finding(path, target.lineno, key, value))
    return sorted(findings, key=lambda finding: (
        finding.path, finding.line, finding.key))


def test_modules(root: Path) -> list[Path]:
    """Every `tests/test_*.py` module under a checkout, in path order."""
    return sorted((Path(root) / "tests").glob("test_*.py"))


def scan_tree(root: Path = ROOT, *,
              now: datetime | None = None) -> list[Finding]:
    """Scan `tests/test_*.py` under `root` against one clock read."""
    if now is None:
        now = datetime.now(timezone.utc)
    root = Path(root)
    findings: list[Finding] = []
    for path in test_modules(root):
        label = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        findings.extend(scan_source(source, label, now))
    return sorted(findings, key=lambda finding: (
        finding.path, finding.line, finding.key))


def describe(findings: list[Finding]) -> str:
    return "\n  ".join(str(finding) for finding in findings)


class FixtureDateScanTests(unittest.TestCase):
    """The scan, its window, its planted bomb and its clock-derived control."""

    def setUp(self) -> None:
        self.now = datetime.now(timezone.utc)

    def stamp(self, days: float = 0, *, seconds: float = 0) -> str:
        return iso_stamp(self.now + timedelta(days=days, seconds=seconds))

    def planted(self, source: str) -> Path:
        """A throwaway checkout whose only test module is `test_planted.py`."""
        directory = Path(tempfile.mkdtemp(prefix="odile-fixture-dates-"))
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        tests_dir = directory / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_planted.py").write_text(source, encoding="utf-8")
        return directory

    def check(self, root: Path) -> list[Finding]:
        """Scan a tree and fail naming every `path:line` it finds."""
        findings = scan_tree(root, now=self.now)
        if findings:
            self.fail(
                "hard-coded expiry inside (now, now + 365 days]:\n  "
                + describe(findings))
        return findings

    def test_the_live_tree_has_no_expiry_literal_inside_the_next_year(self) -> None:
        modules = test_modules(ROOT)
        self.assertGreater(len(modules), 50,
                           "the scan is walking the wrong tree")
        self.assertIn(ROOT / "tests" / "test_admin_views.py", modules)
        self.check(ROOT)
        print(f"fixture date scan: {len(modules)} module(s) scanned, "
              "0 finding(s)")

    def test_a_planted_fixture_30_days_ahead_of_the_clock_is_red(self) -> None:
        expires = self.stamp(30)
        root = self.planted(
            "def seed():\n"
            f'    return seed_code(expires_at="{expires}")\n')
        findings = scan_tree(root, now=self.now)
        self.assertEqual(
            [str(finding) for finding in findings],
            [f"tests/test_planted.py:2: expires_at='{expires}'"])

    def test_the_clock_derived_invitations_fixture_is_the_passing_control(self) -> None:
        source = (ROOT / "tests" / "test_admin_views.py").read_text(
            encoding="utf-8")
        self.assertIn("class InvitationsStatesTests", source)
        root = Path(tempfile.mkdtemp(prefix="odile-fixture-control-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "tests").mkdir()
        (root / "tests" / "test_admin_views.py").write_text(
            source, encoding="utf-8")
        self.assertEqual(scan_tree(root, now=self.now), [])

    def test_a_clock_derived_expiry_is_not_flagged(self) -> None:
        root = self.planted(
            "from datetime import datetime, timedelta, timezone\n"
            "def seed():\n"
            "    now = datetime.now(timezone.utc)\n"
            "    expires = (now + timedelta(days=30)).strftime(\n"
            "        '%Y-%m-%dT%H:%M:%SZ')\n"
            "    return seed_code(expires_at=expires)\n")
        self.assertEqual(scan_tree(root, now=self.now), [])

    def test_each_expiry_key_is_covered_as_keyword_and_dict_key(self) -> None:
        expires = self.stamp(30)
        for key in sorted(EXPIRY_KEYS):
            with self.subTest(key=key, shape="keyword"):
                root = self.planted(
                    "def seed():\n"
                    f'    return seed_code({key}="{expires}")\n')
                findings = scan_tree(root, now=self.now)
                self.assertEqual(len(findings), 1, findings)
                self.assertEqual(findings[0].key, key)
                self.assertIn("tests/test_planted.py:2", str(findings[0]))
            with self.subTest(key=key, shape="dict"):
                root = self.planted(f'ROW = {{"{key}": "{expires}"}}\n')
                findings = scan_tree(root, now=self.now)
                self.assertEqual(len(findings), 1, findings)
                self.assertEqual(findings[0].key, key)
                self.assertIn("tests/test_planted.py:1", str(findings[0]))

    def test_a_dict_key_assignment_is_covered(self) -> None:
        expires = self.stamp(30)
        root = self.planted(
            "ROW = {}\n"
            f'ROW["expires_at"] = "{expires}"\n')
        self.assertEqual(
            [str(finding) for finding in scan_tree(root, now=self.now)],
            [f"tests/test_planted.py:2: expires_at='{expires}'"])

    def test_the_window_edges_and_static_dates(self) -> None:
        cases = (
            ("past static record", self.stamp(-30), False),
            ("the clock itself", self.stamp(0), False),
            ("one second ahead", self.stamp(0, seconds=1), True),
            ("the 365-day edge", self.stamp(365), True),
            ("after the window", self.stamp(365, seconds=1), False),
            ("far-future sentinel", self.stamp(FAR_FUTURE.days), False),
        )
        for label, expires, red in cases:
            with self.subTest(case=label):
                root = self.planted(
                    "def seed():\n"
                    f'    return seed_code(expires_at="{expires}")\n')
                findings = scan_tree(root, now=self.now)
                if red:
                    self.assertEqual(
                        [str(finding) for finding in findings],
                        [f"tests/test_planted.py:2: expires_at='{expires}'"])
                else:
                    self.assertEqual(findings, [], label)

    def test_a_far_future_sentinel_at_least_five_years_out_passes(self) -> None:
        expires = self.stamp(366 * 5)
        root = self.planted(f'ROW = {{"expires_at": "{expires}"}}\n')
        self.assertEqual(scan_tree(root, now=self.now), [])

    def test_a_date_only_expiry_is_not_a_datetime_literal(self) -> None:
        day = (self.now + timedelta(days=30)).strftime("%Y-%m-%d")
        root = self.planted(f'row = {{"expires": "{day}"}}\n')
        self.assertEqual(scan_tree(root, now=self.now), [])

    def test_unrelated_keys_and_values_are_not_flagged(self) -> None:
        expires = self.stamp(30)
        generated = self.stamp(20)
        root = self.planted(
            "def seed():\n"
            f'    return seed_code(generated_at="{generated}",\n'
            f'                     expires_at=expires, note="{expires}")\n')
        self.assertEqual(scan_tree(root, now=self.now), [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan tests/test_*.py for hard-coded expiry datetimes.")
    parser.add_argument("--root", default=str(ROOT),
                        help="checkout whose tests/test_*.py to scan")
    args = parser.parse_args(argv)
    root = Path(args.root)
    findings = scan_tree(root)
    for finding in findings:
        print(str(finding))
    count = len(test_modules(root))
    if findings:
        print(f"fixture-dates: FAIL — {len(findings)} dated expiry bomb(s) "
              f"in {count} module(s)")
        return 1
    print(f"fixture-dates: OK — {count} module(s) scanned, "
          "0 dated expiry bombs")
    return 0


if __name__ == "__main__":
    if "--scan" in sys.argv:
        raise SystemExit(main([arg for arg in sys.argv[1:]
                               if arg != "--scan"]))
    unittest.main()
