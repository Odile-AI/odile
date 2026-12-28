"""Tests for the bench deployer's sealed-unlock hook fallback (t_f07e64d5).

Measured 2026-12-27 on ODL-1098 (release `aacab1305f03`, 1,087 files): a bench
release cut from a card worktree shipped neither `spike/sealed-unlock/initramfs`
hook, because `/spike` is host-only (`.git/info/exclude`) and the deployer
listed only tracked files plus hooks the *source* tree carries. Every recycle
from that served tree then died at build:

    sealed-initrd: missing hook /opt/odile-test/releases/<id>/spike/sealed-unlock/initramfs/bb-sealed-unlock

These tests hold both halves: a worktree release carries the hooks from its
main checkout, and a tree that carries them (or a public checkout that carries
neither) still deploys without a duplicate listing.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "deploy" / "bench" / "deploy_bench.py"

HOOKS = ("spike/sealed-unlock/initramfs/bb-sealed-unlock",
         "spike/sealed-unlock/initramfs/check-sealed-boot.sh")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy = load("odile_deploy_bench_hooks", SCRIPT)


def fixture_git_env() -> dict:
    """The environment every fixture git command runs with (no caller GIT_*)."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("GIT_")}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": env.get("GIT_AUTHOR_NAME", "Bench Fixture"),
                "GIT_AUTHOR_EMAIL": env.get("GIT_AUTHOR_EMAIL", "bench@odile.fyi"),
                "GIT_COMMITTER_NAME": env.get("GIT_COMMITTER_NAME", "Bench Fixture"),
                "GIT_COMMITTER_EMAIL": env.get("GIT_COMMITTER_EMAIL", "bench@odile.fyi")})
    return env


def git_checkout(root: Path) -> str:
    """A one-commit checkout under `root`; returns its short HEAD."""
    env = fixture_git_env()
    root.mkdir(parents=True, exist_ok=True)
    (root / "seed").mkdir(exist_ok=True)
    (root / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
    (root / "app.py").write_text("print('app')\n", encoding="utf-8")
    for command in (["git", "init", "-q", "-b", "main"],
                    ["git", "add", "-A"],
                    ["git", "commit", "-q", "-m", "fixture"]):
        subprocess.run(command, cwd=root, check=True, env=env, capture_output=True)
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                          check=True, env=env, capture_output=True,
                          text=True).stdout.strip()


class WorktreeHookTests(unittest.TestCase):
    """A release cut from a card worktree carries the HQ-only hooks."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.saved = deploy.RELEASES
        deploy.RELEASES = self.base / "releases"
        self.source = self.base / "checkout"
        git_checkout(self.source)
        # The hooks are HQ-only: present in the main working tree, in no commit.
        for relative in HOOKS:
            path = self.source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# %s\n" % Path(relative).name, encoding="utf-8")

    def tearDown(self) -> None:
        deploy.RELEASES = self.saved
        self.tmp.cleanup()

    def test_source_files_lists_each_hook_once_when_the_tree_carries_it(self) -> None:
        # A tree that carries the hooks itself still names each exactly once:
        # the git listing and the extra-files fallback must not both append it.
        listed = deploy.source_files(self.source)
        for relative in HOOKS:
            self.assertEqual(listed.count(relative), 1, listed)

    def test_a_worktree_release_carries_the_hooks_from_the_main_checkout(self) -> None:
        # A card worktree (`.worktrees/<card>`) has no `/spike`, so a release
        # cut from it shipped neither hook. The main checkout of the same
        # repository carries them; the release must too.
        worktree = self.base / "worktree"
        subprocess.run(["git", "-C", str(self.source), "worktree", "add", "-q",
                        "-b", "card", str(worktree)],
                       check=True, env=fixture_git_env(), capture_output=True)
        self.assertFalse((worktree / "spike").exists(),
                         "the fixture worktree must be shaped like a card worktree")
        listed = deploy.source_files(worktree)
        for relative in HOOKS:
            self.assertEqual(listed.count(relative), 1, listed)
        with contextlib.redirect_stdout(io.StringIO()):
            digest, changed = deploy.ensure_release(False, worktree)
        self.assertTrue(changed)
        for relative in HOOKS:
            copied = deploy.RELEASES / digest / relative
            self.assertTrue(copied.is_file(),
                            "%s is missing from the release (%s)" % (relative, copied))
            self.assertEqual(copied.read_bytes(), (self.source / relative).read_bytes())

    def test_a_public_checkout_without_the_hooks_still_deploys(self) -> None:
        # A checkout with neither tree carrying `/spike` (a public clone) is
        # not refused: the release is the tracked tree, as before.
        public = self.base / "public"
        git_checkout(public)
        listed = deploy.source_files(public)
        for relative in HOOKS:
            self.assertNotIn(relative, listed)
        with contextlib.redirect_stdout(io.StringIO()):
            digest, changed = deploy.ensure_release(False, public)
        self.assertTrue(changed)
        self.assertTrue((deploy.RELEASES / digest / "app.py").is_file())
        for relative in HOOKS:
            self.assertFalse((deploy.RELEASES / digest / relative).exists())


if __name__ == "__main__":
    unittest.main()
