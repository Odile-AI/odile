"""The HQ half of the handoff gate, proved on a fixture HQ and a fixture branch.

A card worktree is a fresh checkout, so `unittest discover -s tests` there never
sees the modules that exist only at HQ: measured at `main` `2b4fb01`, 79 test
modules on disk against 64 tracked, so a handoff quoting "1947 tests" was a
subset gate against the merge gate's 2293. `tools/hq_gate.py` closes that gap:
it builds a throwaway worktree from the branch's *commit*, overlays every file
HQ's git does not track (the private machinery — `docs/backlog.yaml`,
`docs/craft/`, `tools/board_sync.py` …), and runs the HQ-only modules there, so
they read the branch's own documents rather than main's.

These tests pin the properties the gate's answer depends on:

* the branch's committed tree is what is under test — a violation that only
  exists in the commit is red, and the same tree without it is green;
* `main`'s side of the merge arrives: what main gained after the branch was cut
  (ODL-941), what main repaired while the branch left it alone (ODL-479), a path
  only the branch changed keeps the branch's bytes, a path both sides changed
  gets the merge's own text (`git merge-file`) while a real conflict keeps the
  branch's bytes, a path the branch deleted is not resurrected, and a path
  `main` deleted while the branch left it alone is removed from the preview (or
  the gate reds on a tree the merge never makes), together with the directories
  the removal leaves empty — a rule that asks `TREE.exists()` sees an empty
  directory as present (t_672a5462);
* the committed bytes arrive, not HQ's working copy, which is often dirty;
* an HQ-only path the branch also tracks keeps the branch's bytes (the overlay
  must never overwrite a tracked file);
* a file staged at HQ and never committed — `git add`ed, absent from HQ's HEAD
  and from `main` — arrives in the preview from HQ's *index* (bytes and mode),
  so a seat's staged upskill batch no longer reds another card's gate (measured
  2026-11-21: a staged `docs/craft/security.md` reded `test_craft` on every
  card for hours, on the branch and on `main`);
* the overlay really is there: a module that only exists at HQ runs at all;
* no HQ checkout means "skipped", not "failed", so a public clone still passes;
* the throwaway worktree does not survive the run.

Every fixture repo runs with `GIT_*` scrubbed, or `.githooks/pre-commit`'s
exported `GIT_DIR` makes the fixture commits land on the outer branch.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import hq_gate  # noqa: E402

# The module HQ carries and the branch cannot: its assertions are the proof that
# the branch's documents are what the gate examined.
HQ_ONLY_MODULE = '''\
"""Fixture: runs only where the HQ-only machinery is overlaid."""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OverlayTest(unittest.TestCase):
    def test_the_private_document_is_overlaid(self):
        self.assertEqual((ROOT / "docs" / "backlog.yaml").read_text().strip(), "hq-only")

    def test_the_branch_document_is_the_one_under_test(self):
        self.assertEqual((ROOT / "docs" / "branch.md").read_text().strip(), "GOOD")

    def test_a_tracked_branch_file_keeps_the_branch_bytes(self):
        self.assertEqual((ROOT / "tools" / "owned.py").read_text().strip(), "BRANCH")

    def test_a_file_only_main_tracks_is_overlaid(self):
        # The branch was cut before main gained this playbook (ODL-941's shape).
        path = ROOT / "docs" / "craft" / "finance.md"
        self.assertTrue(path.is_file(), f"missing {path}")
        self.assertEqual(path.read_text().strip(), "main-only")

    def test_a_file_only_main_tracks_keeps_its_mode(self):
        self.assertTrue(os.access(ROOT / "tools" / "moved.py", os.X_OK),
                        "main's executable bit did not survive the overlay")
'''


def clean_env() -> dict[str, str]:
    """The environment minus `GIT_*` (the hook exports the outer repository)."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git(*args: str, cwd: Path) -> None:
    subprocess.run(("git", *args), cwd=str(cwd), check=True, capture_output=True,
                   text=True, env=clean_env())


def quiet_main(args: list[str]) -> tuple[int, str]:
    """`hq_gate.main` with its own output captured into a string."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = hq_gate.main(args)
    return code, buffer.getvalue()


def unlink_only(destination: Path, files: list[str]) -> list[str]:
    """`remove_paths` as it shipped before t_672a5462: unlink, never prune.

    Kept as the mutation control: the files go, the directories they leave stay
    on disk, and `Path.exists()` answers true for an empty directory.
    """
    removed: list[str] = []
    for relative in files:
        target = destination / relative
        if target.is_symlink() or target.exists():
            target.unlink()
            removed.append(relative)
    return removed


class FixtureCase(unittest.TestCase):
    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-test-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = base
        self.hq = base / "hq"
        self.tree = base / "tree"
        self.make_hq()
        self.make_tree()

    def make_hq(self) -> None:
        """A fixture HQ: tracked docs, and the private files git there ignores."""
        self.hq.mkdir(parents=True)
        git("init", "-q", "-b", "main", cwd=self.hq)
        git("config", "user.email", "fixture@example.com", cwd=self.hq)
        git("config", "user.name", "fixture", cwd=self.hq)
        (self.hq / "docs").mkdir()
        (self.hq / "docs" / "README.md").write_text("public\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "hq", cwd=self.hq)
        # `main` moves after the card's branch was cut — ODL-941's shape, where
        # main had gained docs/craft/finance.md and the branch's HEAD never did.
        (self.hq / "docs" / "craft").mkdir()
        (self.hq / "docs" / "craft" / "finance.md").write_text("main-only\n", encoding="utf-8")
        (self.hq / "tools").mkdir()
        (self.hq / "tools" / "moved.py").write_text("#!/usr/bin/python3\n", encoding="utf-8")
        (self.hq / "tools" / "moved.py").chmod(0o755)
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "main gains a playbook", cwd=self.hq)
        (self.hq / ".git" / "info" / "exclude").write_text(
            "docs/backlog.yaml\n"
            "tests/test_hq_only.py\n"
            "tools/owned.py\n"
            "tests/__pycache__/\n"
            ".worktrees/\n",
            encoding="utf-8",
        )
        (self.hq / "docs" / "backlog.yaml").write_text("hq-only\n", encoding="utf-8")
        (self.hq / "tests").mkdir()
        (self.hq / "tests" / "test_hq_only.py").write_text(HQ_ONLY_MODULE, encoding="utf-8")
        (self.hq / "tools").mkdir(exist_ok=True)
        (self.hq / "tools" / "owned.py").write_text("HQ\n", encoding="utf-8")
        (self.hq / "tests" / "__pycache__").mkdir()
        (self.hq / "tests" / "__pycache__" / "stale.pyc").write_bytes(b"\0")
        sibling = self.hq / ".worktrees" / "sibling" / "tests"
        sibling.mkdir(parents=True)
        (sibling / "test_sibling.py").write_text(
            "raise SystemExit('the sibling worktree was overlaid')\n", encoding="utf-8")

    def make_tree(self) -> None:
        """A fixture card worktree: the branch's own commit, plus its own tool."""
        self.tree.mkdir(parents=True)
        git("init", "-q", "-b", "main", cwd=self.tree)
        git("config", "user.email", "fixture@example.com", cwd=self.tree)
        git("config", "user.name", "fixture", cwd=self.tree)
        (self.tree / "docs").mkdir()
        (self.tree / "docs" / "branch.md").write_text("GOOD\n", encoding="utf-8")
        (self.tree / "tools").mkdir()
        (self.tree / "tools" / "owned.py").write_text("BRANCH\n", encoding="utf-8")
        git("add", "-A", cwd=self.tree)
        git("commit", "-q", "-m", "branch", cwd=self.tree)

    def commit_branch_doc(self, text: str) -> None:
        (self.tree / "docs" / "branch.md").write_text(text + "\n", encoding="utf-8")
        git("commit", "-q", "-am", f"branch doc {text}", cwd=self.tree)

    def run_gate(self, *args: str) -> tuple[int, str]:
        return quiet_main(["--hq", str(self.hq), "--tree", str(self.tree), *args])


class HqOnlySetTest(FixtureCase):
    def test_the_hq_only_set_is_the_ignored_files_without_noise(self):
        tracked = hq_gate.tracked_files(self.tree)
        found = hq_gate.hq_only_files(self.hq, tracked)
        self.assertIn("tests/test_hq_only.py", found)
        self.assertIn("docs/backlog.yaml", found)
        # A path the branch tracks is the branch's business, even when HQ
        # ignores a file at the same path.
        self.assertNotIn("tools/owned.py", found)
        # Noise: byte-code caches and sibling worktrees are not HQ-only files.
        self.assertFalse([path for path in found if "__pycache__" in path], found)
        self.assertFalse([path for path in found if path.startswith(".worktrees/")], found)

    def test_the_hq_only_modules_are_found_by_name(self):
        tracked = hq_gate.tracked_files(self.tree)
        self.assertEqual(hq_gate.hq_only_modules(self.hq, tracked), ["test_hq_only"])


class GateRunTest(FixtureCase):
    def test_a_clean_branch_passes_and_names_what_it_ran(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"pass\s+test_hq_only \(Ran \d+ tests? in ")
        self.assertIn("Ran 5 tests", output)
        self.assertIn("hq-gate: OK", output)

    def test_a_violation_only_in_the_commit_is_red(self):
        self.commit_branch_doc("BAD")
        code, output = self.run_gate()
        self.assertEqual(code, 1, output)
        self.assertRegex(output, r"FAIL\s+test_hq_only")
        self.assertIn("the_branch_document_is_the_one_under_test", output)
        self.assertIn("hq-gate: FAILED", output)

    def test_an_uncommitted_edit_is_not_what_is_tested(self):
        # The gate runs the branch's commit — the artifact the verifier merges —
        # so a working-tree edit can change neither verdict.
        (self.tree / "docs" / "branch.md").write_text("BAD\n", encoding="utf-8")
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)

    def test_the_throwaway_worktree_is_removed(self):
        before = hq_gate.git("worktree", "list", "--porcelain", cwd=self.tree).stdout
        self.run_gate()
        after = hq_gate.git("worktree", "list", "--porcelain", cwd=self.tree).stdout
        self.assertEqual(before, after)

    def test_no_hq_checkout_is_a_skip_not_a_failure(self):
        # The public tree's case: `tools/hq_gate.py` ships, the HQ checkout does not.
        empty = self.base / "empty-hq"
        empty.mkdir()
        code, output = quiet_main(["--hq", str(empty), "--tree", str(self.tree)])
        self.assertEqual(code, 0, output)
        self.assertIn("skipped", output)

    def test_the_default_hq_is_this_repositorys_primary_checkout(self):
        # A card worktree configures nothing: `--git-common-dir` names the
        # primary checkout, which is where the private machinery lives. In the
        # fixture the tree is its own primary checkout, so the default resolves
        # to it — and it holds no HQ-only module, which is the public tree's
        # answer too.
        self.assertEqual(hq_gate.main_checkout(self.tree), self.tree.resolve())
        code, output = quiet_main(["--tree", str(self.tree)])
        self.assertEqual(code, 0, output)
        self.assertIn("no HQ-only test module", output)

    def test_a_tree_is_required(self):
        empty = self.base / "empty-tree"
        empty.mkdir()
        code, output = quiet_main(["--hq", str(self.hq), "--tree", str(empty)])
        self.assertEqual(code, 2, output)


class MainAheadTest(FixtureCase):
    """A branch cut before `main` moved — ODL-941, 2026-11-20.

    `main` had gained `docs/craft/finance.md`; the branch's HEAD never had it.
    HQ *tracks* the file, so the ignored-and-untracked list does not name it and
    the gate's throwaway tree went without it: `test_craft` failed on a card
    that had touched no craft document. The overlay has to carry `main`'s files
    too, or the gate runs a tree the merge will never produce.
    """

    def test_a_file_only_main_tracks_is_in_the_overlay(self):
        self.assertFalse((self.tree / "docs" / "craft" / "finance.md").exists())
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        self.assertIn("docs/craft/finance.md", output.splitlines())

    def test_the_ignored_and_untracked_list_cannot_carry_it(self):
        # Why the fix exists: a tracked file is in neither set the gate read
        # before — HQ's ignored files and the branch's HEAD.
        tracked = hq_gate.tracked_files(self.tree)
        self.assertNotIn("docs/craft/finance.md", hq_gate.hq_only_files(self.hq, tracked))

    def test_main_bytes_come_from_the_commit_not_the_working_tree(self):
        # HQ's checkout is a working copy; an uncommitted edit there is not what
        # the merge carries. The fixture module asserts the committed text.
        (self.hq / "docs" / "craft" / "finance.md").write_text("dirty\n", encoding="utf-8")
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)

    def test_no_main_branch_overlays_nothing_from_main(self):
        # A clone whose default branch is not named main: no crash and no
        # invented history, just the HQ-only set.
        git("branch", "-m", "main", "trunk", cwd=self.hq)
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        self.assertNotIn("docs/craft/finance.md", output.splitlines())
        self.assertIn("docs/backlog.yaml", output.splitlines())


PREVIEW_MODULE = '''\
"""Fixture: what the merge takes from main, and what stays the branch's."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PreviewTest(unittest.TestCase):
    def test_a_document_main_gained_arrives(self):
        self.assertEqual((ROOT / "docs" / "gained.md").read_text().strip(), "GAINED")

    def test_a_document_main_repaired_arrives(self):
        self.assertEqual((ROOT / "docs" / "rule.md").read_text().strip(), "REPAIRED")

    def test_a_document_the_branch_changed_keeps_the_branch_bytes(self):
        self.assertEqual((ROOT / "docs" / "mine.md").read_text().strip(), "BRANCH")

    def test_a_document_the_branch_deleted_stays_deleted(self):
        self.assertFalse((ROOT / "docs" / "gone.md").exists())

    def test_a_document_the_branch_wrote_is_here(self):
        self.assertEqual((ROOT / "docs" / "branch.md").read_text().strip(), "GOOD")

    def test_main_s_file_is_tracked_in_the_preview_index(self):
        # `git ls-files` must answer the merge, not the branch's index: main's
        # `test_make_scope` pins the gate's own scope to it.
        listing = subprocess.run(("git", "ls-files", "--", "docs/gained.md"),
                                 cwd=str(ROOT), capture_output=True, text=True).stdout
        self.assertEqual(listing.strip(), "docs/gained.md")
'''


class MergePreviewCase(unittest.TestCase):
    """HQ and the card's branch share one git directory, as they do on this host.

    The branch is a linked worktree, so `merge-base` is answerable: this is the
    only fixture shape that can tell "main moved" from "the branch decided".
    """

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-merge-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = base
        self.hq = base / "hq"
        self.tree = base / "tree"
        self.make_hq()
        self.branch_it()
        self.main_moves()

    def make_hq(self) -> None:
        self.hq.mkdir(parents=True)
        git("init", "-q", "-b", "main", cwd=self.hq)
        git("config", "user.email", "fixture@example.com", cwd=self.hq)
        git("config", "user.name", "fixture", cwd=self.hq)
        (self.hq / "docs").mkdir()
        (self.hq / "docs" / "rule.md").write_text("GOOD\n", encoding="utf-8")
        (self.hq / "docs" / "mine.md").write_text("BASE\n", encoding="utf-8")
        (self.hq / "docs" / "gone.md").write_text("KEPT\n", encoding="utf-8")
        (self.hq / "docs" / "kept.md").write_text("BASE\n", encoding="utf-8")
        (self.hq / "docs" / "README.md").write_text("public\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "hq base", cwd=self.hq)
        (self.hq / ".git" / "info" / "exclude").write_text(
            "docs/backlog.yaml\n"
            "tests/test_hq_only.py\n",
            encoding="utf-8",
        )
        (self.hq / "docs" / "backlog.yaml").write_text("hq-only\n", encoding="utf-8")
        (self.hq / "tests").mkdir()
        (self.hq / "tests" / "test_hq_only.py").write_text(PREVIEW_MODULE, encoding="utf-8")

    def branch_it(self) -> None:
        """The card's commit: one document written, one changed, one deleted."""
        git("worktree", "add", "-q", "-b", "card", str(self.tree), cwd=self.hq)
        (self.tree / "docs" / "branch.md").write_text("GOOD\n", encoding="utf-8")
        (self.tree / "docs" / "mine.md").write_text("BRANCH\n", encoding="utf-8")
        (self.tree / "docs" / "kept.md").write_text("BRANCH\n", encoding="utf-8")
        (self.tree / "docs" / "gone.md").unlink()
        git("add", "-A", cwd=self.tree)
        git("commit", "-q", "-m", "the card", cwd=self.tree)

    def main_moves(self) -> None:
        """Main after the fork: a document gained, a repair, a competing edit."""
        (self.hq / "docs" / "gained.md").write_text("GAINED\n", encoding="utf-8")
        (self.hq / "docs" / "rule.md").write_text("REPAIRED\n", encoding="utf-8")
        (self.hq / "docs" / "mine.md").write_text("MAIN-EDITED\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "main moves", cwd=self.hq)

    def carried(self) -> list[str]:
        revision = hq_gate.integration_commit(self.hq)
        shared = hq_gate.merge_base(self.tree, revision)
        return hq_gate.carried_paths(
            hq_gate.tree_entries(self.hq, revision),
            hq_gate.tree_entries(self.tree, shared) if shared else {},
            hq_gate.tree_entries(self.tree, "HEAD"),
        )

    def run_gate(self, *args: str) -> tuple[int, str]:
        return quiet_main(["--hq", str(self.hq), "--tree", str(self.tree), *args])


class MergePreviewTest(MergePreviewCase):
    def test_main_side_is_added_and_untouched_paths_only(self):
        carried = self.carried()
        # Main gained it; the branch never had it.
        self.assertIn("docs/gained.md", carried)
        # The branch left it at the base's bytes and main repaired it.
        self.assertIn("docs/rule.md", carried)
        # Both sides changed it: the branch's bytes stay.
        self.assertNotIn("docs/mine.md", carried)
        # The branch deleted it: the merge deletes it.
        self.assertNotIn("docs/gone.md", carried)
        # Private machinery is not in HQ's HEAD; the HQ-only overlay owns it.
        self.assertNotIn("docs/backlog.yaml", carried)

    def test_the_gate_runs_the_merge_preview_not_the_stale_branch(self):
        # Without the carry, two of the six assertions red: main's gained
        # document and main's repair of a file the branch left alone.
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("hq-gate: OK", output)
        self.assertIn("Ran 6 tests", output)

    def test_the_preview_index_is_what_makes_the_index_rule_green(self):
        # Pin the second defect: without the staging, `git ls-files` in the
        # preview answers the branch's index and the rule that reads it reds on
        # a file the merge does carry (main's `test_make_scope`, ODL-479).
        original = hq_gate.stage_overlay
        hq_gate.stage_overlay = lambda destination, files: None  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.stage_overlay = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("test_main_s_file_is_tracked_in_the_preview_index", output)

    def test_the_committed_bytes_arrive_not_the_dirty_working_copy(self):
        (self.hq / "docs" / "gained.md").write_text("UNCOMMITTED\n", encoding="utf-8")
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)

    def test_a_violation_in_the_branchs_own_commit_is_still_red(self):
        # The carry only fills paths the branch left alone; it cannot excuse a
        # document the branch itself wrote wrong.
        (self.tree / "docs" / "branch.md").write_text("BAD\n", encoding="utf-8")
        git("commit", "-q", "-am", "break the branch", cwd=self.tree)
        code, output = self.run_gate()
        self.assertEqual(code, 1, output)
        self.assertRegex(output, r"FAIL\s+test_hq_only")

    def test_the_default_hq_is_the_primary_checkout_of_a_linked_worktree(self):
        self.assertEqual(hq_gate.main_checkout(self.tree), self.hq.resolve())


DELETION_MODULE = '''\
"""Fixture: main deleted a document; the preview must delete it too."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DeletionTest(unittest.TestCase):
    def test_a_document_main_deleted_is_gone_from_the_preview(self):
        # The branch left it at the base bytes, so the merge deletes it.
        self.assertFalse((ROOT / "docs" / "README.md").exists())

    def test_a_document_the_branch_changed_survives_main_deleting_it(self):
        # A modify/delete conflict keeps the branch's bytes; card_acceptance
        # owns the conflict, the preview must not invent the deletion.
        self.assertEqual((ROOT / "docs" / "kept.md").read_text().strip(), "BRANCH")

    def test_main_repairs_still_arrive(self):
        self.assertEqual((ROOT / "docs" / "rule.md").read_text().strip(), "REPAIRED")

    def test_the_branch_document_is_here(self):
        self.assertEqual((ROOT / "docs" / "branch.md").read_text().strip(), "GOOD")
'''


class MainDeletesTest(MergePreviewCase):
    """`main` deletes documents after the cut — ODL-941's mirror image.

    A path `main` deleted and the branch left at the base bytes is neither
    carried nor overlaid, so the preview kept it: an HQ-only rule that requires
    it gone red on a tree nobody's merge produces. The preview has to remove it,
    and only it: the branch's own edits and deletions stay the branch's answer.
    """

    def setUp(self) -> None:
        super().setUp()
        (self.hq / "docs" / "README.md").unlink()
        (self.hq / "docs" / "kept.md").unlink()
        git("commit", "-q", "-am", "main deletes", cwd=self.hq)
        (self.hq / "tests" / "test_hq_only.py").write_text(DELETION_MODULE, encoding="utf-8")

    def deleted(self) -> list[str]:
        revision = hq_gate.integration_commit(self.hq)
        shared = hq_gate.merge_base(self.tree, revision)
        return hq_gate.deleted_paths(
            hq_gate.tree_entries(self.hq, revision),
            hq_gate.tree_entries(self.tree, shared) if shared else {},
            hq_gate.tree_entries(self.tree, "HEAD"),
        )

    def test_only_the_path_the_branch_left_alone_is_deleted(self):
        deleted = self.deleted()
        # Main deleted it; the branch never touched it.
        self.assertIn("docs/README.md", deleted)
        # Main deleted it; the branch changed it — the branch's bytes survive.
        self.assertNotIn("docs/kept.md", deleted)
        # The branch deleted it itself; no second removal is needed.
        self.assertNotIn("docs/gone.md", deleted)

    def test_the_preview_removes_what_main_deleted(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("1 path(s) main deleted removed from the preview", output)
        self.assertIn("Ran 4 tests", output)

    def test_the_removal_is_what_turns_the_gate_green(self):
        # Pin the failure the fix removes: with the removal disabled, the
        # fixture's first assertion reds on the file the merge would delete.
        original = hq_gate.remove_paths
        hq_gate.remove_paths = lambda destination, files: []  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.remove_paths = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("a_document_main_deleted_is_gone_from_the_preview", output)

    def test_list_names_the_removal(self):
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        self.assertIn("-docs/README.md", output.splitlines())
        self.assertIn("1 deleted by main", output)


BOTH_CHANGED_MODULE = '''\
"""Fixture: a path both sides changed is the merge's text, not either side's."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BothChangedTest(unittest.TestCase):
    def test_the_branchs_edit_survives(self):
        self.assertIn("branch-line", (ROOT / "docs" / "plan.md").read_text())

    def test_mains_edit_also_arrives(self):
        # The preview used to keep the branch's whole file, so main's hunk was
        # missing and main's newer tests — which arrive by `carried_paths` —
        # failed on a tree no merge produces.
        self.assertIn("main-line", (ROOT / "docs" / "plan.md").read_text())

    def test_a_real_conflict_keeps_the_branchs_bytes(self):
        self.assertEqual((ROOT / "docs" / "clash.md").read_text().strip(), "BRANCH")
'''


class BothChangedCase(unittest.TestCase):
    """A file both sides edited — the `Makefile` shape measured on ODL-479.

    `main` added a `.githooks/pre-push` entry to the `Makefile` after the card
    was cut while the branch added `check-hq` to the same file; the preview kept
    the branch's whole file, so `test_forbid_gate` and `test_make_scope`
    (main's newer tests, arriving correctly by `carried_paths`) failed there
    while `git merge-tree --write-tree main card` was clean.
    """

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-both-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.hq = base / "hq"
        self.tree = base / "tree"
        self.hq.mkdir()
        git("init", "-q", "-b", "main", cwd=self.hq)
        git("config", "user.email", "fixture@example.com", cwd=self.hq)
        git("config", "user.name", "fixture", cwd=self.hq)
        (self.hq / "docs").mkdir()
        (self.hq / "docs" / "plan.md").write_text(
            "one\ntwo\nthree\nfour\nfive\nsix\n", encoding="utf-8")
        (self.hq / "docs" / "clash.md").write_text("BASE\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "base", cwd=self.hq)
        (self.hq / ".git" / "info" / "exclude").write_text(
            "docs/backlog.yaml\ntests/test_hq_only.py\n", encoding="utf-8")
        (self.hq / "docs" / "backlog.yaml").write_text("hq-only\n", encoding="utf-8")
        (self.hq / "tests").mkdir()
        (self.hq / "tests" / "test_hq_only.py").write_text(BOTH_CHANGED_MODULE,
                                                            encoding="utf-8")
        git("worktree", "add", "-q", "-b", "card", str(self.tree), cwd=self.hq)
        # The card edits the first line; main edits the last one, so a merge
        # keeps both hunks — `clash.md` is a same-line edit either way.
        (self.tree / "docs" / "plan.md").write_text(
            "branch-line\ntwo\nthree\nfour\nfive\nsix\n", encoding="utf-8")
        (self.tree / "docs" / "clash.md").write_text("BRANCH\n", encoding="utf-8")
        git("commit", "-q", "-am", "the card", cwd=self.tree)
        (self.hq / "docs" / "plan.md").write_text(
            "one\ntwo\nthree\nfour\nfive\nmain-line\n", encoding="utf-8")
        (self.hq / "docs" / "clash.md").write_text("MAIN\n", encoding="utf-8")
        git("commit", "-q", "-am", "main moves", cwd=self.hq)

    def changed(self) -> list[str]:
        revision = hq_gate.integration_commit(self.hq)
        shared = hq_gate.merge_base(self.tree, revision)
        return hq_gate.both_changed_paths(
            hq_gate.tree_entries(self.hq, revision),
            hq_gate.tree_entries(self.tree, shared) if shared else {},
            hq_gate.tree_entries(self.tree, "HEAD"),
        )

    def run_gate(self, *args: str) -> tuple[int, str]:
        return quiet_main(["--hq", str(self.hq), "--tree", str(self.tree), *args])


class BothChangedTest(BothChangedCase):
    def test_both_changed_paths_are_named(self):
        # A path one side alone changed is carried or stays the branch's; only
        # the other three-way case needs the merge's own text.
        self.assertEqual(self.changed(), ["docs/clash.md", "docs/plan.md"])

    def test_the_preview_carries_both_sides_hunks(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("Ran 3 tests", output)
        self.assertIn("hq-gate: OK", output)

    def test_keeping_the_branchs_file_is_what_turns_it_red(self):
        # Pin the defect: with the three-way merge disabled the preview keeps
        # the branch's whole file, main's hunk is missing, and the rule that
        # reads it fails.
        original = hq_gate.combine_paths
        hq_gate.combine_paths = lambda *args, **kwargs: ([], [])  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.combine_paths = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("test_mains_edit_also_arrives", output)

    def test_list_names_a_both_changed_path(self):
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        self.assertIn("~docs/plan.md", output.splitlines())
        self.assertIn("2 both sides changed", output)


STAGED_MODULE = '''\
"""Fixture: a playbook staged at HQ and never committed — the red window."""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StagedAtHqTest(unittest.TestCase):
    def test_a_playbook_staged_at_hq_is_in_the_preview(self):
        # `git add`ed at HQ and never committed: `ls-files --others` skips an
        # index path and `main` has not got it, so the preview carried a rule
        # (`tests/test_craft.py`) without the playbook it reads.
        path = ROOT / "docs" / "craft" / "security.md"
        self.assertTrue(path.is_file(), f"missing {path}")
        self.assertEqual(path.read_text().strip(), "STAGED")

    def test_a_staged_tool_keeps_its_mode(self):
        self.assertTrue(os.access(ROOT / "tools" / "staged.py", os.X_OK),
                        "the index's executable bit did not survive the overlay")

    def test_the_branchs_own_document_is_untouched(self):
        # A path the branch tracks is the branch's, even when HQ stages one at
        # the same name: a merge keeps the branch's bytes.
        self.assertEqual((ROOT / "docs" / "branch.md").read_text().strip(), "GOOD")
'''


class StagedAtHqCase(FixtureCase):
    """A seat stages an upskill batch at HQ and runs its own gate before committing.

    Measured 2026-11-21: `docs/craft/security.md` sat `AM` in the HQ checkout
    (staged 06:57Z, uncommitted) while `tests/test_craft.py` — HQ-only, already
    naming `security` — was overlaid. Every card's `make check-hq` then reded on
    a file it never touched, on the branch and on `main`, and the card-merge
    tool refused every merge for the same window. A staged path is in neither
    set the gate read: `git ls-files --others` skips it (it is in the index) and
    `main` does not carry it yet.
    """

    STAGED = "docs/craft/security.md"

    def setUp(self) -> None:
        super().setUp()
        # `docs/craft/` is excluded at HQ on this host, so staging takes -f.
        exclude = self.hq / ".git" / "info" / "exclude"
        exclude.write_text(exclude.read_text() + "docs/craft/\n", encoding="utf-8")
        (self.hq / "docs" / "craft").mkdir(exist_ok=True)
        (self.hq / "docs" / "craft" / "security.md").write_text("STAGED\n", encoding="utf-8")
        (self.hq / "tools" / "staged.py").write_text("#!/usr/bin/python3\n", encoding="utf-8")
        (self.hq / "tools" / "staged.py").chmod(0o755)
        (self.hq / "docs" / "branch.md").write_text("HQ-STAGED\n", encoding="utf-8")
        (self.hq / "tests" / "__pycache__" / "staged.pyc").write_bytes(b"\0")
        git("add", "-f", self.STAGED, "tools/staged.py", "docs/branch.md",
            "tests/__pycache__/staged.pyc", cwd=self.hq)
        (self.hq / "tests" / "test_hq_only.py").write_text(STAGED_MODULE, encoding="utf-8")

    def test_the_staged_path_is_not_in_the_ignored_and_untracked_set(self):
        # Why the third source exists: the set the gate read before cannot name
        # an index path, and `main` has no such path to take bytes from.
        tracked = hq_gate.tracked_files(self.tree)
        self.assertNotIn(self.STAGED, hq_gate.hq_only_files(self.hq, tracked))

    def test_a_staged_path_is_in_the_overlay_list(self):
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        listed = output.splitlines()
        self.assertIn(self.STAGED, listed)
        self.assertIn("tools/staged.py", listed)
        # Filtered like the other two sets: a path the branch tracks keeps the
        # branch's bytes, and a byte-code cache is not a merge decision.
        self.assertNotIn("docs/branch.md", listed)
        self.assertFalse([path for path in listed if "__pycache__" in path], listed)

    def test_the_preview_carries_the_staged_file(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("hq-gate: OK", output)
        self.assertIn("Ran 3 tests", output)

    def test_the_same_file_untracked_and_ignored_still_works(self):
        # The seat has not staged it yet, or has unstaged it: HQ's ignored list
        # named it all along, so the answer must not change.
        git("rm", "--cached", "--", self.STAGED, cwd=self.hq)
        self.assertEqual((self.hq / self.STAGED).read_text(encoding="utf-8"), "STAGED\n")
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("Ran 3 tests", output)

    def test_the_third_source_is_what_turns_the_gate_green(self):
        # Pin the shipped defect: with the staged set empty the preview carries
        # the rule and not the playbook, and the rule reds — the exact window.
        original = hq_gate.staged_files
        hq_gate.staged_files = lambda *args, **kwargs: []  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.staged_files = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("test_a_playbook_staged_at_hq_is_in_the_preview", output)


KEPT_MODULE = '''\
"""Fixture: main deleted paths HQ still carries — on disk or in its index."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tracked(path: str) -> str:
    return subprocess.run(("git", "ls-files", "--", path), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


class HqKeptTest(unittest.TestCase):
    def test_a_path_main_deleted_that_hq_ignores_keeps_hq_bytes(self):
        # HQ's disk holds the playbook under .git/info/exclude; the branch's
        # base bytes are not what HQ's own checkout runs against.
        self.assertEqual((ROOT / "docs" / "README.md").read_text().strip(), "HQ-PLAYBOOK")

    def test_a_path_main_deleted_that_hq_staged_keeps_the_index_bytes(self):
        # `git add`ed at HQ and absent from HQ's HEAD: the index is the seat's
        # bytes, and HQ's working copy has them.
        self.assertEqual((ROOT / "docs" / "staged.md").read_text().strip(), "HQ-STAGED")

    def test_a_path_the_overlay_does_not_carry_is_still_removed(self):
        self.assertFalse((ROOT / "docs" / "old.md").exists())

    def test_the_kept_paths_are_untracked_like_hq(self):
        # A merge deletes them from the index; HQ keeps them only because they
        # are ignored (or staged). `git ls-files` must answer HQ's shape.
        self.assertEqual(tracked("docs/README.md"), "")
        self.assertEqual(tracked("docs/staged.md"), "")

    def test_the_branch_document_is_here(self):
        self.assertEqual((ROOT / "docs" / "branch.md").read_text().strip(), "GOOD")
'''


class MainDeletesHqKeepsCase(unittest.TestCase):
    """`main` deleted paths HQ still carries — measured 2026-11-21.

    `main` `7ce0f2b` deleted the private machinery (`docs/craft/*.md`,
    `docs/ops/LEARNING-LOG.md`, …) from the public tree while HQ kept the same
    paths on disk under `.git/info/exclude`. A card cut before that commit still
    tracks them, so `deleted_paths` named them and the preview removed them:
    `test_craft` then failed on `docs/craft/security.md` for a card that touched
    no craft document, while the HQ checkout ran the same test green because
    HQ's disk has the playbook. A path `main` deleted but HQ still carries
    exists at HQ after the merge, so the preview keeps HQ's bytes and removes
    only what HQ no longer has.
    """

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-kept-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = base
        self.hq = base / "hq"
        self.tree = base / "tree"
        self.hq.mkdir()
        git("init", "-q", "-b", "main", cwd=self.hq)
        git("config", "user.email", "fixture@example.com", cwd=self.hq)
        git("config", "user.name", "fixture", cwd=self.hq)
        (self.hq / "docs").mkdir()
        (self.hq / "docs" / "README.md").write_text("PUBLIC\n", encoding="utf-8")
        (self.hq / "docs" / "staged.md").write_text("PUBLIC-STAGED\n", encoding="utf-8")
        (self.hq / "docs" / "old.md").write_text("OLD\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "hq base", cwd=self.hq)
        (self.hq / ".git" / "info" / "exclude").write_text(
            "docs/README.md\n"
            "tests/test_hq_only.py\n",
            encoding="utf-8",
        )
        (self.hq / "tests").mkdir()
        (self.hq / "tests" / "test_hq_only.py").write_text(KEPT_MODULE, encoding="utf-8")
        # The card is cut here, then `main` deletes every document.
        git("worktree", "add", "-q", "-b", "card", str(self.tree), cwd=self.hq)
        (self.tree / "docs").mkdir(exist_ok=True)
        (self.tree / "docs" / "branch.md").write_text("GOOD\n", encoding="utf-8")
        git("add", "-A", cwd=self.tree)
        git("commit", "-q", "-m", "the card", cwd=self.tree)
        (self.hq / "docs" / "README.md").unlink()
        (self.hq / "docs" / "staged.md").unlink()
        (self.hq / "docs" / "old.md").unlink()
        git("commit", "-q", "-am", "main deletes the private machinery", cwd=self.hq)
        # HQ's own checkout after the merge: README.md stays on disk (ignored),
        # staged.md is the seat's staged batch, old.md is gone.
        (self.hq / "docs" / "README.md").write_text("HQ-PLAYBOOK\n", encoding="utf-8")
        (self.hq / "docs" / "staged.md").write_text("HQ-STAGED\n", encoding="utf-8")
        git("add", "-f", "docs/staged.md", cwd=self.hq)

    def run_gate(self, *args: str) -> tuple[int, str]:
        return quiet_main(["--hq", str(self.hq), "--tree", str(self.tree), *args])


class MainDeletesHqKeepsTest(MainDeletesHqKeepsCase):
    def test_the_hq_only_module_sees_hq_bytes_and_the_removal(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("Ran 5 tests", output)
        self.assertIn("hq-gate: OK", output)

    def test_list_names_the_kept_paths_and_the_removal(self):
        code, output = self.run_gate("--list")
        self.assertEqual(code, 0, output)
        listed = output.splitlines()
        # Both kept paths are overlaid from HQ, so main's deletion cannot win.
        self.assertIn("docs/README.md", listed)
        self.assertIn("docs/staged.md", listed)
        self.assertNotIn("-docs/README.md", listed)
        self.assertNotIn("-docs/staged.md", listed)
        # A path HQ does not carry keeps the ODL-941 deletion semantics.
        self.assertIn("-docs/old.md", listed)
        self.assertIn("1 deleted by main", output)
        self.assertIn("2 kept from HQ", output)

    def test_the_retention_is_what_turns_the_gate_green(self):
        # Pin the shipped defect: with the retention removed, the preview
        # deletes what main deleted and the fixture's first assertion reds.
        original = hq_gate.hq_retained_files
        hq_gate.hq_retained_files = lambda *args, **kwargs: ([], [])  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.hq_retained_files = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  test_hq_only", output)
        self.assertIn("hq-gate: FAILED", output)


RETIRED_MODULE = '''\
"""Fixture: a tree main retired is gone — files and directories (t_672a5462)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / "deploy" / "image" / "hermes-mini"


class RetiredTreeTest(unittest.TestCase):
    def test_the_retired_tree_is_gone(self):
        # `exists()` is true for an empty directory, so unlinking every file
        # main deleted is not the same answer as the tree being gone.
        self.assertFalse(TREE.exists(), f"{TREE} is still here")

    def test_a_directory_main_kept_survives_the_pruning(self):
        # The walk stops at the first directory that still holds a file.
        self.assertTrue((ROOT / "deploy" / "image" / "kept" / "keep.txt").is_file())

    def test_a_document_main_repaired_still_arrives(self):
        self.assertEqual((ROOT / "docs" / "rule.md").read_text().strip(), "REPAIRED")
'''


class MainDeletesNestedTreeCase(unittest.TestCase):
    """`main` retires a whole tracked tree — ODL-1040's shape, measured 2026-12-10.

    the ODL-1040 merge `89b329f1` deleted 144 tracked files under
    `deploy/image/hermes-mini`, and the HQ-only rule
    `tests/test_mobile_route.RetiredTreeTests.test_the_vendored_tree_is_not_tracked`
    asserts `assertFalse(TREE.exists())`. `remove_paths` unlinked the files and
    left the directories, so a card cut before the deletion reded `check-hq` on
    a module its diff never touched (`AssertionError: True is not false : …
    /tree/deploy/image/hermes-mini is still here`) and `make acceptance`
    aborted before `card_acceptance --full` stamped anything.
    """

    VENDORED = (
        "deploy/image/hermes-mini/index.html",
        "deploy/image/hermes-mini/static/app.js",
        "deploy/image/hermes-mini/static/vendor/lib.js",
    )

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-tree-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = base
        self.hq = base / "hq"
        self.tree = base / "tree"
        self.hq.mkdir()
        git("init", "-q", "-b", "main", cwd=self.hq)
        git("config", "user.email", "fixture@example.com", cwd=self.hq)
        git("config", "user.name", "fixture", cwd=self.hq)
        for relative in self.VENDORED:
            path = self.hq / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("retired\n", encoding="utf-8")
        # A sibling directory main keeps: the pruning must stop here.
        (self.hq / "deploy" / "image" / "kept").mkdir(parents=True)
        (self.hq / "deploy" / "image" / "kept" / "keep.txt").write_text(
            "KEPT\n", encoding="utf-8")
        (self.hq / "docs").mkdir()
        (self.hq / "docs" / "rule.md").write_text("GOOD\n", encoding="utf-8")
        (self.hq / "docs" / "branch.md").write_text("GOOD\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "hq base carries the vendored tree", cwd=self.hq)
        (self.hq / ".git" / "info" / "exclude").write_text(
            "tests/test_hq_only.py\n", encoding="utf-8")
        # The card is cut here: its base still carries the whole tree.
        git("worktree", "add", "-q", "-b", "card", str(self.tree), cwd=self.hq)
        # main retires the tree and repairs one document the branch left alone.
        shutil.rmtree(self.hq / "deploy" / "image" / "hermes-mini")
        (self.hq / "docs" / "rule.md").write_text("REPAIRED\n", encoding="utf-8")
        git("add", "-A", cwd=self.hq)
        git("commit", "-q", "-m", "main retires the vendored tree", cwd=self.hq)
        # HQ's own checkout carries the rule that asks whether it is gone.
        (self.hq / "tests").mkdir()
        (self.hq / "tests" / "test_hq_only.py").write_text(RETIRED_MODULE, encoding="utf-8")

    def deleted(self) -> list[str]:
        revision = hq_gate.integration_commit(self.hq)
        shared = hq_gate.merge_base(self.tree, revision)
        return hq_gate.deleted_paths(
            hq_gate.tree_entries(self.hq, revision),
            hq_gate.tree_entries(self.tree, shared) if shared else {},
            hq_gate.tree_entries(self.tree, "HEAD"),
        )

    def run_gate(self, *args: str) -> tuple[int, str]:
        return quiet_main(["--hq", str(self.hq), "--tree", str(self.tree), *args])


class MainDeletesNestedTreeTest(MainDeletesNestedTreeCase):
    def test_the_whole_tree_is_named_for_removal(self):
        deleted = self.deleted()
        for relative in self.VENDORED:
            self.assertIn(relative, deleted)

    def test_the_preview_removes_the_files_and_their_directories(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("Ran 3 tests", output)
        self.assertIn("hq-gate: OK", output)

    def test_unlink_only_is_what_turns_it_red(self):
        # Pin the shipped defect: the files are unlinked, the directories stay,
        # and the rule that asks whether the tree is gone reds — on a tree no
        # merge produces. Measured on t_1739c99d at a pre-ODL-1040 base.
        original = hq_gate.remove_paths
        hq_gate.remove_paths = unlink_only  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.remove_paths = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("test_the_retired_tree_is_gone", output)
        self.assertIn("is still here", output)


class HqKeepsAnIgnoredLeftoverTest(MainDeletesNestedTreeCase):
    """HQ's checkout keeps an ignored copy of the tree the merge retired.

    Measured at HQ 2026-12-10 (t_a7a1bac5): commit `9c727b00` deleted every tracked
    file under `deploy/image/hermes-mini`, `git ls-files` answered none, and the
    directory was still on disk — ignored, so `git status` stayed clean. The
    overlay read it as private machinery and put it back in front of
    `test_mobile_route.RetiredTreeTests.test_the_vendored_tree_is_not_tracked`,
    which asks whether the tree is gone. The tree is retired by decision, so the
    preview must not carry it whatever HQ's disk holds.
    """

    LEFTOVER = "deploy/image/hermes-mini/leftover.py"

    def setUp(self) -> None:
        super().setUp()
        path = self.hq / self.LEFTOVER
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("an ignored working copy\n", encoding="utf-8")
        with (self.hq / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("deploy/image/hermes-mini/\n")

    def raw_ignored(self) -> list[str]:
        """What `git ls-files --others --ignored` names, before the gate filters."""
        done = subprocess.run(
            ("git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z"),
            cwd=str(self.hq), capture_output=True, text=True, env=clean_env(),
        )
        return [path for path in done.stdout.split("\0") if path]

    def test_git_offers_the_leftover_and_the_gate_drops_it(self):
        # The fixture is real: git does call the file an ignored HQ-only path.
        self.assertIn(self.LEFTOVER, self.raw_ignored())
        self.assertNotIn(self.LEFTOVER, hq_gate.ignored_files(self.hq))

    def test_the_preview_does_not_carry_the_retired_tree(self):
        code, output = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("hq-gate: OK", output)

    def test_without_the_exclusion_the_rule_reds(self):
        # Mutation control: the same fixture with `is_retired` answering false
        # is the defect the card measured — a rule red on a tree the merge
        # never produces.
        original = hq_gate.is_retired
        hq_gate.is_retired = lambda path: False  # type: ignore[assignment]
        try:
            code, output = self.run_gate()
        finally:
            hq_gate.is_retired = original  # type: ignore[assignment]
        self.assertEqual(code, 1, output)
        self.assertIn("test_the_retired_tree_is_gone", output)
        self.assertIn("is still here", output)


class RemovePathsTest(unittest.TestCase):
    """`remove_paths` removes the file *and* the directories it leaves empty.

    The bound is the preview root: `destination` itself is never removed, a
    directory that still holds a file (an overlay's, or one main kept) stops the
    walk, and a symlinked component is never pruned through — `rmdir` through it
    would empty a directory outside the preview.
    """

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-prune-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = base
        self.destination = base / "tree"
        self.destination.mkdir()

    def write(self, relative: str, text: str = "x") -> Path:
        path = self.destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_nested_chain_is_removed_up_to_the_destination(self):
        files = ["a/b/c/one.txt", "a/b/c/two.txt"]
        for relative in files:
            self.write(relative)
        self.assertEqual(sorted(hq_gate.remove_paths(self.destination, files)), files)
        self.assertFalse((self.destination / "a").exists())
        self.assertTrue(self.destination.is_dir(), "the destination itself was removed")

    def test_a_directory_holding_an_overlay_file_survives(self):
        self.write("a/b/gone.txt")
        self.write("a/kept.txt", "an overlay put this here")
        self.assertEqual(hq_gate.remove_paths(self.destination, ["a/b/gone.txt"]),
                         ["a/b/gone.txt"])
        self.assertFalse((self.destination / "a" / "b").exists())
        self.assertTrue((self.destination / "a" / "kept.txt").is_file())

    def test_a_symlinked_component_is_not_pruned_through(self):
        outside = self.base / "outside"
        (outside / "sub").mkdir(parents=True)
        (outside / "sub" / "gone.txt").write_text("x", encoding="utf-8")
        (self.destination / "link").symlink_to(outside, target_is_directory=True)
        hq_gate.remove_paths(self.destination, ["link/sub/gone.txt"])
        self.assertTrue((outside / "sub").is_dir(),
                        "pruned a directory outside the preview")
        self.assertTrue((self.destination / "link").is_symlink())

    def test_a_file_at_the_destination_root_prunes_nothing(self):
        self.write("gone.txt")
        self.assertEqual(hq_gate.remove_paths(self.destination, ["gone.txt"]),
                         ["gone.txt"])
        self.assertTrue(self.destination.is_dir())

    def test_a_path_that_is_already_absent_is_not_reported(self):
        self.write("a/gone.txt")
        self.assertEqual(hq_gate.remove_paths(
            self.destination, ["a/gone.txt", "a/never-there.txt"]), ["a/gone.txt"])


CHILD_PROBE_MODULE = '''\
"""Fixture: what the gate's child interpreter can see (t_c36798fd)."""
import os
import sys
import unittest


class ChildTest(unittest.TestCase):
    def test_the_callers_pythonpath_does_not_reach_the_child(self):
        self.assertNotIn("PYTHONPATH", os.environ)
        with self.assertRaises(ImportError):
            import gate_shadow  # noqa: F401  (the caller's PYTHONPATH names it)

    def test_no_bytecode_is_written(self):
        # -B, not merely PYTHONDONTWRITEBYTECODE=1: -E ignores the variable.
        self.assertTrue(sys.flags.dont_write_bytecode)
'''


class GateChildEnvironmentTest(unittest.TestCase):
    """The gate's interpreters must not see the caller's PYTHONPATH (t_c36798fd).

    A Hermes worker shell exports
    `PYTHONPATH=/root/.hermes/installs/<id>/environments/<id>/venv/lib/python3.14/site-packages`,
    so `/usr/bin/python3` resolves `markdown_it` to the toolchain's 4.2.0
    instead of Debian's `python3-markdown-it` 3.0.0. `tests/test_doc_tables.py`
    names 3.0.0 as its renderer-parity oracle and the `"source is a block tag"`
    fixture diverges between the two versions, so every card's `make check-hq`
    reded with `hq-gate: FAILED — 1 of 20 module(s): test_doc_tables`. The gate
    owns its children's environment, so the answer cannot depend on which shell
    started it.
    """

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="hq-gate-child-"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.tree = base / "tree"
        (self.tree / "tests").mkdir(parents=True)
        (self.tree / "tests" / "test_child_env.py").write_text(
            CHILD_PROBE_MODULE, encoding="utf-8")
        self.shadow = base / "shadow"
        self.shadow.mkdir()
        (self.shadow / "gate_shadow.py").write_text("VALUE = 1\n", encoding="utf-8")
        # The worker shell's shape: a PYTHONPATH the child must not inherit.
        original = os.environ.get("PYTHONPATH")

        def restore() -> None:
            if original is None:
                os.environ.pop("PYTHONPATH", None)
            else:
                os.environ["PYTHONPATH"] = original

        os.environ["PYTHONPATH"] = str(self.shadow)
        self.addCleanup(restore)

    def run_probe(self) -> tuple[list[str], int, str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            failed, total = hq_gate.run_modules(self.tree, ["test_child_env"])
        return failed, total, buffer.getvalue()

    def test_the_caller_pythonpath_does_not_reach_the_child(self):
        failed, total, output = self.run_probe()
        self.assertEqual(failed, [], output)
        self.assertEqual(total, 2, output)

    def test_the_child_writes_no_bytecode(self):
        self.run_probe()
        self.assertEqual(list((self.tree / "tests").glob("__pycache__")), [])


if __name__ == "__main__":
    unittest.main()
