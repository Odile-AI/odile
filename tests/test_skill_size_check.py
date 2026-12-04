#!/usr/bin/python3
"""Tests for ODL-366: the 90,000-character budget on every seat's SKILL.md.

t_c384adf0 (2026-12-03) could not patch the verifier's `sdlc-review` SKILL.md
because it had passed `skill_manage`'s 100,000-character cap (100,601
characters); the pitfall log was re-cut into `references/` and the skill was
editable again at 17,138. Nothing measured the next file, so the cap was still
discovered only when an edit was refused.

These tests lay out a throwaway Hermes home the way the host lays one out — a
default `skills/` tree and `profiles/<name>/skills/` — and pin the budget
(90,000 characters, not bytes), the `<profile> <chars> <path>` finding, the
skip for a missing tree and the exit codes. The live trees are never read: the
default and the profiles carry their own files and their own sizes.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "skill_size_check.py"
sys.path.insert(0, str(ROOT / "tools"))

import skill_size_check  # noqa: E402

BUDGET = 90_000


def write_skill(tree: Path, chars: int, *, topic: str = "") -> Path:
    """A SKILL.md of exactly `chars` characters under `tree`."""
    path = tree / topic / "SKILL.md" if topic else tree / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x" * chars, encoding="utf-8")
    return path


def run_check(*trees: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *[str(tree) for tree in trees]],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


class BudgetTest(unittest.TestCase):
    def test_a_skill_at_the_budget_is_green(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            path = write_skill(tree, BUDGET)
            result = run_check(tree)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"1 skills, largest {BUDGET} {path}", result.stdout)
            self.assertNotIn(f"default {BUDGET}", result.stdout)

    def test_one_character_over_is_red_naming_profile_chars_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "profiles" / "builder" / "skills"
            path = write_skill(tree, BUDGET + 1, topic="software-development/odile-builder")
            result = run_check(tree)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"builder {BUDGET + 1} {path}", result.stdout)
            self.assertIn(f"1 skills, largest {BUDGET + 1} {path}", result.stdout)

    def test_the_budget_counts_characters_not_bytes(self) -> None:
        """The live files carry em dashes: a byte budget would red them early.

        Two files on this host measure ~99.8k characters and ~100.4k bytes, so
        the unit matters; a 90,000-character file of multibyte text is green.
        """
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            path = tree / "SKILL.md"
            tree.mkdir(parents=True)
            path.write_text("\u00e9" * BUDGET, encoding="utf-8")
            self.assertGreater(len(path.read_bytes()), BUDGET)
            result = run_check(tree)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"1 skills, largest {BUDGET} {path}", result.stdout)

    def test_only_skill_md_counts_a_large_reference_is_not_a_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            (tree / "topic" / "references").mkdir(parents=True)
            (tree / "topic" / "references" / "pitfalls.md").write_text(
                "x" * (BUDGET * 2), encoding="utf-8"
            )
            result = run_check(tree)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("0 skills, largest 0 (none)", result.stdout)


class StoreTest(unittest.TestCase):
    def test_default_and_profile_trees_are_read_together(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / ".hermes"
            green_tree = home / "skills"
            green = write_skill(green_tree, 120, topic="autonomous-ai-agents/codex")
            red_tree = home / "profiles" / "chief-of-staff" / "skills"
            red = write_skill(red_tree, BUDGET + 5, topic="devops/odile-chief-of-staff")
            result = run_check(green_tree, red_tree)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"chief-of-staff {BUDGET + 5} {red}", result.stdout)
            self.assertIn(f"2 skills, largest {BUDGET + 5} {red}", result.stdout)
            self.assertNotIn(f"default {BUDGET + 5}", result.stdout)

    def test_live_layout_labels_the_default_tree_default(self) -> None:
        """A tree under `.hermes/` is the default profile, not a directory name."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            path = write_skill(tree, BUDGET + 2)
            result = run_check(tree)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"default {BUDGET + 2} {path}", result.stdout)
            self.assertEqual(skill_size_check.profile_name(tree), "default")

    def test_missing_tree_is_a_skip_naming_the_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / ".hermes" / "profiles" / "builder" / "skills"
            result = run_check(missing)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"SKIP {missing} \u2014 no skill tree", result.stdout)
            self.assertIn("no skills checked (1 skipped)", result.stdout)
            self.assertNotIn("0 skills, largest", result.stdout)

    def test_one_present_tree_and_one_missing_tree_still_names_the_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            path = write_skill(tree, 50)
            missing = Path(tmp) / ".hermes" / "profiles" / "finance" / "skills"
            result = run_check(tree, missing)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"SKIP {missing}", result.stdout)
            self.assertIn(f"1 skills, largest 50 {path}", result.stdout)

    def test_unreadable_skill_exits_2_and_names_the_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / ".hermes" / "skills"
            tree.mkdir(parents=True)
            path = tree / "SKILL.md"
            path.write_bytes(b"\xff\xfe not utf-8")
            result = run_check(tree)
            self.assertEqual(result.returncode, 2)
            self.assertIn(f"ERROR {path}", result.stderr)
            self.assertNotIn("1 skills", result.stdout)


if __name__ == "__main__":
    unittest.main()
