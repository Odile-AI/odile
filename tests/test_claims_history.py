"""Tests for the claims history check.

`tools/claims_history_check.py` compares every version-keyed row of
`docs/CLAIMS.md`'s change log between a base and a head. A re-cut may append a
new dated row; it may not rewrite or delete an existing row's bytes. These
tests drive the check over a throwaway git repository so the base and head
trees are real commits, not mocked files.

The live-tree test asks git about *this* checkout under `clean_env()`, which
blanks global config: the tool carries `-c safe.directory=<checkout>` so a
checkout written by another user (CI's runner) is still read. Two environment
conditions are a named skip with the reason printed, never a pass and never
`2 == 0`: git cannot read the checkout (rc 128 — dubious ownership or not a
git repository), or the checkout carries no base ref (CI's pull_request
checkout is a shallow, detached merge commit with neither origin/main nor
main; the tool exits 2 with `no base ref` there).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "claims_history_check.py"
DECK = Path("docs") / "CLAIMS.md"

# Every historical row of the live deck that carries the literal `20,620`.
# The 2026-12-23 rewrite replaced it with `20,623` across the deck; these
# tokens are the dated rows that rewrite would have crushed.
FLIPPED_BY_THE_2026_12_23_REWRITE = (
    "v3.13c",
    "v3.13d",
    "v3.13g",
    "v3.13m",
    "v3.13n",
    "v3.13v",
    "v3.13x",
    "v3.13ai",
    "v3.13aj",
    "v3.13an",
)


def clean_env() -> dict[str, str]:
    """The environment a fixture git repo needs: no inherited `GIT_*`."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "Claims History Fixture"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "claims-history@odile.fyi"
    return env


def checkout_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Ask git about `root` with the hermetic env and trust scoped to it.

    A checkout written by the CI runner's user and read as root answers
    ``fatal: detected dubious ownership`` (128) unless it is trusted, and
    `clean_env()` blanks the global config that would carry that trust. So the
    trust rides on the command line — for this checkout alone, never `*` — the
    same scope the tool carries.
    """
    return subprocess.run(
        ("git", "-c", f"safe.directory={root}", *args),
        cwd=root,
        capture_output=True,
        text=True,
        env=clean_env(),
    )


def live_tree_skip_reason(root: Path) -> str | None:
    """Named reason the live-tree test cannot run here, or None.

    Two environment conditions, neither a verdict on the deck:

    1. git cannot read the checkout — a 128 (``dubious ownership`` / ``not a
       git repository``) is git having no answer about the tree.
    2. the checkout carries no base ref — neither `origin/main` nor `main`
       resolves. A CI `pull_request` checkout is a shallow, detached merge
       commit with no base ref, and the tool's default base exits 2 there
       (`no base ref: ...`), the same exit code as an unreadable checkout.

    The live-tree test prints this line and skips; it never passes on it and
    never asserts `2 == 0`.
    """
    probe = checkout_git(root, "rev-parse", "--show-toplevel")
    if probe.returncode != 0:
        detail = " ".join((probe.stderr or probe.stdout).split()) or "no output"
        return f"git cannot read the checkout at {root} (rc {probe.returncode}): {detail}"
    for ref in ("origin/main", "main"):
        resolved = checkout_git(
            root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"
        )
        if resolved.returncode == 0:
            return None
    return (
        f"the checkout at {root} has no base ref to compare against "
        f"(origin/main and main do not resolve; shallow or detached checkout); "
        f"pass --base <ref>"
    )


class Fixture:
    """A temp git repo whose `docs/CLAIMS.md` starts as a copy of the live deck."""

    def __init__(self, branch: str = "main") -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="claims-history-")
        self.path = Path(self._tmp.name) / "repo"
        self.path.mkdir()
        self.git("init", "-q", "-b", branch)
        self.git("config", "user.email", "claims-history@odile.fyi")
        self.git("config", "user.name", "Claims History Fixture")
        self.git("config", "commit.gpgsign", "false")
        (self.path / "docs").mkdir()
        shutil.copyfile(ROOT / DECK, self.path / DECK)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base deck")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()

    def cleanup(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ("git", *args),
            cwd=self.path,
            check=True,
            capture_output=True,
            text=True,
            env=clean_env(),
        )

    def text(self) -> str:
        return (self.path / DECK).read_text(encoding="utf-8")

    def write(self, text: str) -> None:
        (self.path / DECK).write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            (sys.executable, str(TOOL), *args),
            cwd=self.path,
            capture_output=True,
            text=True,
            env=clean_env(),
        )


def row_line(deck: str, token: str) -> int:
    """1-based line number of the change-log row keyed by `token`."""
    pattern = re.compile(
        r"^\| \d{4}-\d{2}-\d{2} \| " + re.escape(token) + r":"
    )
    for lineno, line in enumerate(deck.splitlines(), 1):
        if pattern.match(line):
            return lineno
    raise AssertionError("no row for %s in the deck" % token)


def _next_token(deck: str) -> str:
    """The next free `v3.13<letters>` token after the newest dated row."""
    tokens = re.findall(r"^\| \d{4}-\d{2}-\d{2} \| (v3\.13[a-z]{1,2}):", deck, re.MULTILINE)
    if not tokens:
        return "v3.13a"

    def rank(suffix: str) -> int:
        n = 0
        for ch in suffix:
            n = n * 26 + (ord(ch) - 96)
        return n

    n = max(rank(tok[len("v3.13"):]) for tok in tokens) + 1
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(97 + rem) + out
    return "v3.13" + out


class ClaimsHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = Fixture()
        self.addCleanup(self.fixture.cleanup)

    def test_unchanged_tree_passes(self) -> None:
        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("claims history check: OK", result.stdout)

    def test_adding_a_dated_row_only_passes(self) -> None:
        deck = self.fixture.text()
        if not deck.endswith("\n"):
            deck += "\n"
        # The next free token is read from the deck: a fixed token collides with
        # the next real row (ODL-1081 added `v3.13at`).
        token = _next_token(deck)
        deck += ("| 2026-12-25 | " + token + ": **a new dated row is allowed.** "
                 "The check permits a re-cut to append one. | Builder |\n")
        self.fixture.write(deck)
        self.fixture.commit("add a new dated row")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("claims history check: OK", result.stdout)
        self.assertIn("1 added", result.stdout)

    def test_the_2026_12_23_bundle_size_rewrite_fails_and_names_the_flipped_rows(self) -> None:
        original = self.fixture.text()
        self.assertIn("20,620", original)
        rewritten = original.replace("20,620", "20,623")
        self.assertNotEqual(original, rewritten)
        self.fixture.write(rewritten)
        self.fixture.commit("rewrite 20,620 to 20,623 across the deck")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("dated row differs from %s" % self.fixture.base, output)
        for token in FLIPPED_BY_THE_2026_12_23_REWRITE:
            self.assertIn("%s: dated row differs from" % token, output)
        # The exact documented shape: path:line, token, base.
        for token in ("v3.13d", "v3.13m", "v3.13ai"):
            lineno = row_line(rewritten, token)
            self.assertIn(
                "docs/CLAIMS.md:%d %s: dated row differs from %s"
                % (lineno, token, self.fixture.base),
                output,
            )

    def test_a_one_character_edit_in_one_row_fails_that_row_only(self) -> None:
        original = self.fixture.text()
        lines = original.splitlines(keepends=True)
        lineno = row_line(original, "v3.13as")
        lines[lineno - 1] = lines[lineno - 1].replace(
            "re-serves `demo.odile.fyi`", "re-serves `demo.odile.fy`", 1
        )
        self.assertNotEqual("".join(lines), original)
        self.fixture.write("".join(lines))
        self.fixture.commit("one-character edit in v3.13as")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(
            "docs/CLAIMS.md:%d v3.13as: dated row differs from %s"
            % (lineno, self.fixture.base),
            output,
        )
        differing = re.findall(
            r"^docs/CLAIMS\.md:\d+ (v[0-9]+(?:\.[0-9]+)?[a-z]*): dated row differs",
            output,
            re.M,
        )
        self.assertEqual(differing, ["v3.13as"])

    def test_deleting_an_existing_row_fails(self) -> None:
        original = self.fixture.text()
        base_line = row_line(original, "v3.13c")
        lines = [
            line
            for line in original.splitlines(keepends=True)
            if not re.match(r"^\| \d{4}-\d{2}-\d{2} \| v3\.13c:", line)
        ]
        self.assertEqual(len(lines), len(original.splitlines(keepends=True)) - 1)
        self.fixture.write("".join(lines))
        self.fixture.commit("delete v3.13c")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("docs/CLAIMS.md:%d v3.13c:" % base_line, output)
        self.assertIn("deleted", output)

    def test_editing_the_unminored_v2_row_fails(self) -> None:
        # `v2:` has no dotted minor; the token grammar must still key it.
        original = self.fixture.text()
        lines = original.splitlines(keepends=True)
        lineno = row_line(original, "v2")
        lines[lineno - 1] = lines[lineno - 1].replace(
            "v2: user-only access", "v2: user-only access REWRITTEN", 1
        )
        self.assertNotEqual("".join(lines), original)
        self.fixture.write("".join(lines))
        self.fixture.commit("rewrite the v2 row")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(
            "docs/CLAIMS.md:%d v2: dated row differs from %s"
            % (lineno, self.fixture.base),
            output,
        )

    def test_deleting_the_unminored_v3_row_fails(self) -> None:
        # `v3:` carries "recovery file copied off and shredded"; deleting it
        # must not pass silently just because the token has no dotted minor.
        original = self.fixture.text()
        base_line = row_line(original, "v3")
        lines = [
            line
            for line in original.splitlines(keepends=True)
            if not re.match(r"^\| \d{4}-\d{2}-\d{2} \| v3:", line)
        ]
        self.assertEqual(len(lines), len(original.splitlines(keepends=True)) - 1)
        self.fixture.write("".join(lines))
        self.fixture.commit("delete the v3 row")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(
            "docs/CLAIMS.md:%d v3: dated row deleted (present at %s, absent at head)"
            % (base_line, self.fixture.base),
            output,
        )

    def test_the_tokenless_first_version_row_stays_unkeyed(self) -> None:
        # Documented scope: a dated row with no version token in its second
        # cell cannot be keyed by token and is not compared.
        original = self.fixture.text()
        lines = original.splitlines(keepends=True)
        lineno = next(
            i
            for i, line in enumerate(lines, 1)
            if re.match(r"^\| \d{4}-\d{2}-\d{2} \| First version;", line)
        )
        lines[lineno - 1] = lines[lineno - 1].replace(
            "First version;", "First version (edited);", 1
        )
        self.assertNotEqual("".join(lines), original)
        self.fixture.write("".join(lines))
        self.fixture.commit("edit the tokenless First version row")

        result = self.fixture.run("--base", self.fixture.base, "--head", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("claims history check: OK", result.stdout)

    def test_a_missing_explicit_base_ref_exits_2_with_the_reason(self) -> None:
        result = self.fixture.run("--base", "no-such-ref", "--head", "HEAD")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no-such-ref", result.stderr)
        self.assertNotIn("claims history check: OK", result.stdout)

    def test_no_default_base_ref_exits_2_not_a_silent_pass(self) -> None:
        # Rename main away: neither origin/main nor main resolves, so the
        # default base has nothing to compare against.
        self.fixture.git("branch", "-m", "main", "trunk")
        result = self.fixture.run()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("origin/main", result.stderr)
        self.assertIn("main", result.stderr)
        self.assertNotIn("claims history check: OK", result.stdout)

    def test_default_base_prefers_origin_main_over_main(self) -> None:
        # origin/main sits at the clean base; local main and HEAD carry a bad
        # rewrite. The check must compare against the merge-base with
        # origin/main, so the rewrite is red rather than passing against main.
        self.fixture.git("update-ref", "refs/remotes/origin/main", self.fixture.base)
        self.fixture.write(self.fixture.text().replace("20,620", "20,623"))
        self.fixture.commit("rewrite on main")

        result = self.fixture.run()
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("v3.13d: dated row differs from origin/main", output)

    def test_default_base_falls_back_to_main_when_origin_main_is_absent(self) -> None:
        self.fixture.git("checkout", "-q", "-b", "feature")
        self.fixture.write(self.fixture.text().replace("20,620", "20,623"))
        self.fixture.commit("rewrite on a feature branch")

        result = self.fixture.run()
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("v3.13d: dated row differs from main", output)

    def test_the_live_tree_at_head_passes(self) -> None:
        # No refs: --head is HEAD and the base is the default merge-base with
        # origin/main (falling back to main), the same path the card's
        # live-tree evidence runs. The tool carries
        # `git -c safe.directory=<checkout>`, so the runner-owned checkout CI
        # reads as root is still read; `clean_env()` keeps
        # GIT_CONFIG_GLOBAL=/dev/null so a developer's config cannot answer
        # for the tree. Two environment conditions are a named skip with the
        # reason printed, never a silent pass and never `2 == 0`: git cannot
        # read the checkout (rc 128: dubious ownership / not a git
        # repository), or the checkout carries no base ref (CI's pull_request
        # checkout is a shallow, detached merge commit; the tool exits 2 with
        # `no base ref`).
        reason = live_tree_skip_reason(ROOT)
        if reason is not None:
            print(f"test_claims_history: skip: {reason}", flush=True)
            self.skipTest(reason)
        result = subprocess.run(
            (sys.executable, str(TOOL)),
            cwd=ROOT,
            capture_output=True,
            text=True,
            env=clean_env(),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("claims history check: OK", result.stdout)
        self.assertRegex(result.stdout, r"\(\d+ dated rows identical to (origin/main|main)")


class ForeignOwnedCheckoutTests(unittest.TestCase):
    """The CI failure: the runner writes the checkout, root reads it."""

    def test_the_tool_reads_a_checkout_owned_by_another_uid(self) -> None:
        if os.geteuid() != 0:
            self.skipTest("needs root to hand a fixture to another uid")
        fixture = Fixture()
        self.addCleanup(fixture.cleanup)
        chowned = subprocess.run(
            ("chown", "-R", "65534:65534", str(fixture.path)),
            capture_output=True,
            text=True,
        )
        self.assertEqual(chowned.returncode, 0, chowned.stderr)
        result = subprocess.run(
            (sys.executable, str(TOOL), "--base", fixture.base, "--head", "HEAD"),
            cwd=fixture.path,
            capture_output=True,
            text=True,
            env=clean_env(),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("claims history check: OK", result.stdout)


class SkipReasonTests(unittest.TestCase):
    """Environment conditions are a named skip, never `2 == 0`."""

    def test_a_checkout_git_cannot_read_yields_a_named_reason(self) -> None:
        with tempfile.TemporaryDirectory(prefix="claims-history-unreadable-") as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            (repo / ".git").write_text(
                "gitdir: /nonexistent/claims-history\n", encoding="utf-8"
            )
            reason = live_tree_skip_reason(repo)
        self.assertIsNotNone(reason)
        self.assertIn("rc 128", reason)
        self.assertIn(str(repo), reason)
        self.assertIn("not a git repository", reason)

    def test_a_checkout_with_no_base_ref_yields_a_named_reason(self) -> None:
        # CI's pull_request checkout: a shallow, detached merge commit with no
        # origin/main and no main — the tool's default base exits 2 there.
        fixture = Fixture(branch="trunk")
        self.addCleanup(fixture.cleanup)
        reason = live_tree_skip_reason(fixture.path)
        self.assertIsNotNone(reason)
        self.assertIn("no base ref", reason)
        self.assertIn("origin/main", reason)
        self.assertIn("main", reason)

    def test_a_readable_checkout_with_a_base_has_no_skip_reason(self) -> None:
        fixture = Fixture()
        self.addCleanup(fixture.cleanup)
        self.assertIsNone(live_tree_skip_reason(fixture.path))

    def test_the_probe_trusts_this_checkout_and_stays_hermetic(self) -> None:
        with mock.patch("subprocess.run") as spawn:
            spawn.return_value = subprocess.CompletedProcess(
                ["git"], 0, str(ROOT) + "\n", ""
            )
            checkout_git(ROOT, "rev-parse", "--show-toplevel")
        command, kwargs = spawn.call_args[0][0], spawn.call_args[1]
        self.assertEqual(
            command,
            ("git", "-c", f"safe.directory={ROOT}", "rev-parse", "--show-toplevel"),
        )
        self.assertEqual(kwargs["cwd"], ROOT)
        self.assertEqual(kwargs["env"]["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(kwargs["env"]["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertNotIn("safe.directory=*", command)


if __name__ == "__main__":
    unittest.main()
