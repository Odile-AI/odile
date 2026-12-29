#!/usr/bin/python3
"""Run the test modules that exist only at HQ against *this* tree.

A card worktree is a fresh checkout of its branch, so `unittest discover -s
tests` there sees only tracked modules: measured at `main` `2b4fb01`, 79 test
modules on disk and 64 tracked, and a handoff quoting "1947 tests" was a subset
gate against the merge gate's 2293 (82 against 66 at `main` `ef23edf`, 2026-11-20).
The modules that exist only at HQ carry rules about the *tree* (every `docs/*.md`
quoting the UKI `f7bc0ceb…` must name `t_c1e0f336`; every craft playbook keeps
its five sections), so a card that breaks one is green in its own worktree and
red — for everyone — in `main`.

This tool closes the gap. It:

1. reads the files the overlay needs from HQ's own git: every file `git ls-files
   --others --ignored --exclude-standard` names there, minus byte-code caches,
   sibling worktrees and other noise, **and** `main`'s side of the merge — the
   paths the branch left alone, taken as `main` has them. Both sets drop any
   path the branch tracks (the branch's bytes win, exactly as in a merge). The
   second set is ODL-941 and ODL-479: `main` gained `docs/craft/finance.md`
   after a card's branch was cut, and later repaired a citation in
   `docs/runbooks/recycle.md` the same branch never touched — HQ *tracks* both,
   so the ignored list cannot name them, and the gate ran a tree the merge would
   never produce. A third set is a seat's staged batch: a path `git add`ed at HQ
   and not committed yet is in neither of the others (the index is not "others",
   and `main` has not got it), so it is read from HQ's index (`git cat-file blob
   :<path>`, with the index's mode). Measured 2026-11-21: a staged
   `docs/craft/security.md` reded `test_craft` on every card for hours, on the
   branch and on `main`, because the preview carried the rule and not the
   playbook. HQ defaults to this repository's primary checkout, resolved
   from `git rev-parse --git-common-dir`, so a card worktree configures
   nothing;
2. creates a throwaway worktree at the branch's **commit** with `git worktree
   add --detach`, so an uncommitted edit cannot be what is tested;
3. overlays the sets on it, which is what the merged tree in `main` looks
   like: the branch's tracked files plus the private machinery plus main's side
   of the merge (bytes read from the commits, so an uncommitted edit at HQ
   changes nothing), plus the seat's staged batch read from HQ's index. A path
   the branch left alone takes `main`'s bytes; a path
   both sides changed gets the merge's own text (`git merge-file`, three-way),
   and a real conflict keeps the branch's bytes; a path the branch deleted stays
   deleted; and a path `main` deleted while the branch left it at the base bytes
   is removed from the preview, so the gate cannot run — or red on — a document
   the merge will never produce (the ODL-941 shape in the deletion direction).
   The directories a removal empties are pruned with it, bounded by the
   preview's root, so a rule that asks whether a retired tree is gone reads the
   merge's answer rather than `Path.exists()` on an empty directory (measured
   2026-12-10, t_1739c99d: `main` retired 144 files and every older card's
   `check-hq` reded on a module its diff never touched).
   Unless HQ's own checkout still carries that path: the private machinery is
   *ignored*, so `main` `7ce0f2b` deleted `docs/craft/*.md` from the tree while
   HQ's disk kept them, and the preview must keep HQ's bytes too — the merge
   deletes the tree file, HQ's ignore rules put a working copy back — and drop
   only the index entry, so `git ls-files` answers what HQ's checkout does. A
   path HQ no longer has keeps the deletion. The overlay is also *staged*, so a
   rule that asks git what the tree tracks (`git ls-files`) reads the merge's
   index rather than the branch's.
   `card_acceptance` owns the clean-merge question;
4. runs every `tests/test_*.py` module among those files there and reports one
   line per module — the branch's documents in front of HQ's rules;
5. runs each module under `-E -B` with every `PYTHON*` variable removed from
   its environment, so the caller's shell cannot choose the answer: a Hermes
   worker exports `PYTHONPATH=<toolchain venv site-packages>`, which resolves
   `markdown_it` to 4.2.0 where Debian's `python3-markdown-it` 3.0.0 is the
   renderer-parity oracle `tests/test_doc_tables.py` names, and the
   `"source is a block tag"` fixture diverges between them — so every card's
   `make check-hq` reded for whichever shell happened to start it
   (measured 2026-11-28, t_c36798fd);
6. removes the worktree and the copy, so the card's own tree is never touched.

Why the overlay rather than the card worktree directly: a bare copy of the
modules into `tests/` fails 8 of 15 at import or on `docs/backlog.yaml`, because
the HQ-only modules read the private machinery too. Measured 2026-11-20 at
`main` `2b1e60c`: 15/15 pass with the overlay.

With **no arguments** — which is what `make check-hq` runs, and so what
`make acceptance` and the merge gate run — the tool is the *gate*, and it asks
the live install a second question first: does the running process name the
checkout? ODL-1043 measured the cost of not asking: a card detached the live
checkout at an older commit, did not restart, and the gateway kept v1.0.0 in
memory while the tree went back to v0.23.3 — 40 worker runs crashed between
17:31:54Z and 18:24:02Z with `invalid_managed_worker_bootstrap`, and a second
card left a dead `hermes update` lock that made every new worker die with
`Kanban execution unknown`. So the gate fails, printing the service and the two
commits, when:

  * `/root/.hermes/hermes-agent` is not on the **newest** fork branch
    (`odile/v*`). An older fork branch whose commit the newest tip contains is
    a branch-level revert — `git switch odile/v1.0.0` plus a restart is green
    everywhere else, and is the pin restored. A fork branch the newest tip does
    not contain is a split (`odile/main`'s replay shape). A detached HEAD is a
    finding whichever commit it names: an ancestor of the fork tip is a pin or a
    revert, a commit the branch does not contain is a bare release ("staged,
    not landed"), and the tip itself is one update away from either;
  * the working tree is dirty — the interim pin shape was a patched tree, and a
    patch does not survive the updater;
  * an update marker, checkout lock, pull marker or owed
    `source-completion-pending` tail is present, live or stale;
  * the gateway's own runtime record `<HERMES_HOME>/gateway_state.json`
    (`code_sha`, live `pid`, `gateway_state`, fresh `updated_at`) or serve
    (9119) `/api/health` names another commit than the checkout's HEAD, or the
    gateway record is missing, unparseable, stale, dead-pid or not running;
  * `hermes -z "Reply with exactly: OK"` does not answer `OK`, or the first
    dispatcher pass that spawned a worker **after a restart** reports
    `crashed>0` (a later pass's crashes are board churn — three workers' callers
    killed by the host gate lock read `spawned=3 crashed=3` at 22:50:27Z on
    2026-12-11 — so only the pass inside the restart's window is the canary);
  * the checkout is absent (a public clone) → **skipped**, not failed.

Every failure line ends with `docs/ops/OPERATING.md#hermes-upgrades--forward-only`,
the section that states the order (update → branch → check-takeover → restart),
the rule (HQ runs the newest fork branch; nothing is pinned or restored) and
the canary. Nothing here writes to the checkout: the gate reads. The one write
is the canary, which runs `hermes -z` against the live `HERMES_HOME` and so
leaves a spend row there — the same question the runbook's operator asks after
a restart. The one-shot session that answered it is deleted right after
(`hermes sessions delete`), so a gate run leaves no probe chat behind in a
picker that lists one-shot sessions.

Usage:  ./tools/hq_gate.py [--hq DIR] [--tree DIR] [--list] [--keep]
        ./tools/hq_gate.py [--runtime | --no-runtime] [--runtime-only]
                           [--hermes-checkout DIR] [--hermes-home DIR]
                           [--serve-url URL] [--gateway-log PATH]
                           [--branch NAME] [--canary CMD | --no-canary]
        `--runtime`/`--no-runtime` override the default, which runs the live
        check only when neither `--hq` nor `--tree` is given (a fixture passes
        one and stays hermetic); `--runtime-only` checks the live install and
        exits, for a caller that wants the checker without the modules. The
        gateway's booted commit and liveness come from
        `<HERMES_HOME>/gateway_state.json` (`code_sha`, live `pid`,
        `gateway_state`, `updated_at`); serve is probed at `--serve-url`
        (`/api/health`).
Exit:   0 every HQ-only module and every live check passed (or HQ/the modules
        are absent); 1 a module or a live check failed; 2 the tree is not a
        checkout or the worktree could not be created.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TMP = "/var/tmp"
#: Where the throwaway worktree is built: a run copies the HQ-only set (tens of
#: MB) and removes it again, so `ODILE_HQ_GATE_TMP` can move it to a roomier disk.

NOISE_SEGMENTS = frozenset({"__pycache__", ".worktrees", ".fresh-clone", ".venv",
                            "node_modules", ".git"})
NOISE_SUFFIXES = (".pyc", ".pyo")
TESTS_ROOT = "tests/"
RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)


def clean_env() -> dict[str, str]:
    """The caller's environment minus `GIT_*`.

    `.githooks/pre-commit` exports `GIT_DIR`/`GIT_INDEX_FILE` for the outer
    repository; every command here runs with a different `cwd`, and inheriting
    them would make `git ls-tree` read the wrong history.
    """
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(("git", *args), cwd=str(cwd), capture_output=True, text=True,
                          errors="replace", env=clean_env())


def git_bytes(*args: str, cwd: Path) -> subprocess.CompletedProcess[bytes]:
    """`git` for a blob: no text decoding, so a binary file survives."""
    return subprocess.run(("git", *args), cwd=str(cwd), capture_output=True, env=clean_env())


def is_noise(path: str) -> bool:
    """A cache, a sibling worktree or an editor backup is not an HQ-only file."""
    if path.endswith(NOISE_SUFFIXES):
        return True
    return any(part in NOISE_SEGMENTS for part in Path(path).parts)


#: Trees the merge retired outright. HQ's checkout can keep an *ignored* working
#: copy after the merge deleted every tracked file — commit `9c727b00` retired
#: `deploy/image/hermes-mini`, and the directory survived at HQ (`git ls-files`
#: = 0, `ls -d` = present) — so `ignored_files` would carry
#: that leftover into the preview, where
#: `test_mobile_route.RetiredTreeTests.test_the_vendored_tree_is_not_tracked`
#: asks whether the tree is gone and reds on a tree the merge never produces
#: (measured 2026-12-10, t_a7a1bac5). A prefix, not a segment:
#: `docs/security/hermes-mini.md` is the dated record and must still arrive.
RETIRED_TREES = ("deploy/image/hermes-mini/",)


def is_retired(path: str) -> bool:
    """True for a path under a tree the merge retired (see RETIRED_TREES)."""
    return any(path.startswith(tree) for tree in RETIRED_TREES)


def main_checkout(tree: Path) -> Path:
    """The repository's primary checkout — where the HQ-only files live.

    `git rev-parse --git-common-dir` answers the shared git directory from any
    linked worktree (`<repo>/.git`), so the primary checkout is its parent. A
    card worktree therefore needs no configured path, and no operator path is
    written into the tree (the public build replaces such a path with
    `<checkout>`).
    """
    result = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=tree)
    common = Path(result.stdout.strip()) if result.stdout.strip() else None
    if result.returncode != 0 or common is None or not common.is_dir():
        raise SystemExit(f"hq-gate: cannot resolve the common git directory in {tree}: "
                         f"{result.stderr.strip()[:160]}")
    return common.parent if common.name == ".git" else common


def tracked_files(tree: Path, revision: str = "HEAD") -> set[str]:
    """Every path the revision's tree carries — by default the branch's `HEAD`."""
    result = git("ls-tree", "-r", "--name-only", "-z", revision, cwd=tree)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot read {revision} in {tree}: "
                         f"{result.stderr.strip()[:160]}")
    return {path for path in result.stdout.split("\0") if path}


def ignored_files(hq: Path) -> list[str]:
    """Every file HQ's git ignores, sorted, noise and retired trees off.

    `--ignored --exclude-standard`: the private machinery is *excluded* at HQ
    (`.git/info/exclude` and `.gitignore`), so `ls-files --others` alone finds
    none of it. This is the unfiltered set; `hq_only_files` drops the paths the
    branch tracks. A path under a retired tree is dropped too: after the merge
    deleted its tracked files, HQ's checkout can keep an ignored working copy,
    and the preview must read the merge's answer (see `RETIRED_TREES`).
    """
    result = git("ls-files", "--others", "--ignored", "--exclude-standard", "-z", cwd=hq)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot list the HQ-only files in {hq}: "
                         f"{result.stderr.strip()[:160]}")
    found = [path for path in result.stdout.split("\0") if path]
    return sorted(path for path in found if not is_noise(path) and not is_retired(path))


def hq_only_files(hq: Path, tracked: set[str]) -> list[str]:
    """Files HQ's git ignores and the branch does not track, sorted, noise off.

    A path the branch tracks is dropped even when HQ ignores a file at the same
    name — a merge would keep the branch's. The exception is a path `main`
    deleted while the branch left it: the merge deletes it, but HQ's checkout
    keeps the ignored bytes, and `hq_retained_files` names that set.
    """
    return [path for path in ignored_files(hq) if path not in tracked]


def staged_added_files(hq: Path) -> list[str]:
    """Every path staged at HQ and absent from its HEAD, sorted, noise off.

    `git diff --cached --diff-filter=A` names a path added to HQ's index that
    HQ's HEAD does not carry: `git add`ed but not committed. It is in neither
    set the gate read before — `ls-files --others` skips an index path, and
    `main` has no such path to give bytes from. A path under a retired tree is
    dropped for the same reason `ignored_files` drops one: the merge retired the
    tree, and a seat's staged copy of it is not the merge's answer.
    """
    result = git("diff", "--cached", "--name-only", "--diff-filter=A", "-z", cwd=hq)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot list the staged files in {hq}: "
                         f"{result.stderr.strip()[:160]}")
    found = [path for path in result.stdout.split("\0") if path]
    return sorted(path for path in found if not is_noise(path) and not is_retired(path))


def staged_files(hq: Path, tracked: set[str], carried: set[str] | None = None) -> list[str]:
    """Files staged at HQ, filtered like the other overlay sources.

    A staged path is the seat's uncommitted batch: an HQ-only rule that reads it
    (a seat stages a new `docs/craft/<seat>.md` and `test_craft`'s `SEATS`
    already names it) reded on a tree with the rule and no playbook. Measured
    2026-11-21: every card's `make check-hq` failed for the hours the file sat
    staged, and the card-merge tool refused every merge in the same window.

    Noise is dropped, a path the branch tracks keeps the branch's bytes, and a
    path the merge takes from `main` (`carried`) keeps main's — a commit, not an
    index entry, is what merges.
    """
    skip = set(tracked) | set(carried or ())
    return [path for path in staged_added_files(hq) if path not in skip]


def hq_retained_files(deleted: list[str], ignored: list[str],
                      staged: list[str]) -> tuple[list[str], list[str]]:
    """The paths `main` deleted that HQ still carries — (on disk, in its index).

    `deleted_paths` names a path `main` removed while the branch left the base
    bytes, and the preview must usually remove it (the ODL-941 shape in the
    deletion direction). At HQ the path can survive anyway: the private
    machinery is *ignored*, so when `main` `7ce0f2b` deleted `docs/craft/*.md`
    (2026-11-21) the files stayed on HQ's disk and every rule that reads them
    ran green there while the preview removed them and reded `test_craft` on a
    card that touched none of them. A path HQ still carries — ignored on disk,
    or staged in its index — is what HQ's own checkout has after the merge, so
    the preview keeps HQ's bytes and main's deletion loses to them.
    """
    deleted_set = set(deleted)
    kept_ignored = [path for path in ignored if path in deleted_set]
    kept_staged = [path for path in staged if path in deleted_set]
    return kept_ignored, kept_staged


def integration_commit(hq: Path) -> str | None:
    """The commit `main` names in the HQ repository, or `None`.

    The gate has to carry what the merge will carry: the files `main` tracks
    that the branch's HEAD does not. The ref is read from HQ's *git*, not from
    HQ's working tree, because a checkout can sit on another branch (during the
    ODL-941 investigation it did) while its `main` ref is still the integration
    branch. `origin/main` covers a clone that never made a local branch; with no
    `main` at all — a public clone on another default branch — the overlay takes
    nothing from it, which is what a merge there would add too.
    """
    for ref in ("main", "origin/main"):
        result = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=hq)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return None


def tree_entries(repo: Path, revision: str) -> dict[str, tuple[str, str]]:
    """`{path: (mode, blob)}` for every blob in `revision` — a tree, not a working copy."""
    result = git_bytes("ls-tree", "-r", "-z", "--full-tree", revision, cwd=repo)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot read {revision} in {repo}: "
                         f"{result.stderr.decode('utf-8', 'replace').strip()[:160]}")
    entries: dict[str, tuple[str, str]] = {}
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        meta, _, path = record.partition(b"\t")
        fields = meta.decode("ascii", "replace").split()
        if len(fields) == 3 and fields[1] == "blob":
            entries[path.decode("utf-8", "surrogateescape")] = (fields[0], fields[2])
    return entries


def merge_base(tree: Path, revision: str) -> str | None:
    """The commit the branch and `revision` last shared, or None across two repositories.

    A fixture HQ from another repository shares no history, and then nothing is
    known about what either side touched: every path `main` has and the branch
    lacks is carried, and a path the branch tracks keeps the branch's bytes.
    """
    result = git("merge-base", "HEAD", revision, cwd=tree)
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


def carried_paths(main: dict[str, tuple[str, str]], base: dict[str, tuple[str, str]],
                  branch: dict[str, tuple[str, str]]) -> list[str]:
    """The paths the merge takes from `main` because the branch left them alone.

    Three-way, path by path: `main` added it and the branch never had it → it
    arrives; the branch still carries the base's bytes and `main` moved → main's
    arrive (the repaired `docs/runbooks/recycle.md` citation reaches every card
    cut before the repair); the branch changed it → the branch's bytes stay,
    and if `main` changed it too `both_changed_paths` names it for the
    three-way text merge; the branch deleted it → it stays deleted, as a merge
    would.
    """
    carried: list[str] = []
    for path, entry in main.items():
        branch_entry = branch.get(path)
        if branch_entry is None:
            if path not in base:
                carried.append(path)
        elif branch_entry == base.get(path) and branch_entry != entry:
            carried.append(path)
    return sorted(carried)


def deleted_paths(main: dict[str, tuple[str, str]], base: dict[str, tuple[str, str]],
                  branch: dict[str, tuple[str, str]]) -> list[str]:
    """The paths the merge deletes because `main` deleted them.

    The mirror of `carried_paths`, and three-way for the same reason: `main`
    lacks the path; if the branch still carries the base's bytes, the merge
    deletes it and so must the preview. A path the branch changed survives (a
    modify/delete conflict, which `card_acceptance` reports); a path the branch
    deleted is already absent, so it needs no second removal. With no shared
    history (`base` empty) nothing is known to have been deleted on either side.
    """
    deleted: list[str] = []
    for path, entry in base.items():
        if path in main:
            continue
        branch_entry = branch.get(path)
        if branch_entry is not None and branch_entry == entry:
            deleted.append(path)
    return sorted(deleted)


def both_changed_paths(main: dict[str, tuple[str, str]], base: dict[str, tuple[str, str]],
                       branch: dict[str, tuple[str, str]]) -> list[str]:
    """The paths both sides changed: a merge combines the two edits, not one side's.

    `carried_paths` takes `main`'s bytes for a path the branch left at the
    base's, and a path only the branch changed keeps the branch's. A path *both*
    sides changed is neither: a merge applies main's hunks to the branch's text,
    and keeping the branch's whole file reds the preview on a tree nobody's
    merge produces — measured 2026-11-20 on ODL-479, where `main` added a
    `.githooks/pre-push` entry to the `Makefile` after the card was cut while
    the branch added `check-hq` to the same file: `test_forbid_gate` and
    `test_make_scope` (main's newer tests, arriving by `carried_paths`) failed
    in the preview while `git merge-tree --write-tree main <branch>` was clean.
    """
    return sorted(
        path for path, entry in main.items()
        if path in base and path in branch
        and entry != base[path] and branch[path] != base[path]
    )


def combine_paths(destination: Path, tree: Path, hq: Path,
                  base: dict[str, tuple[str, str]], main: dict[str, tuple[str, str]],
                  files: list[str]) -> tuple[list[str], list[str]]:
    """Write the merge's own text for `files`; return (merged, conflicted).

    `git merge-file` is the three-way text merge a real merge runs, so the
    preview gets the merge's answer: main's hunks and the branch's hunks
    together. On a real conflict the branch's bytes stay — `card_acceptance`
    reports the conflict, and the gate must not invent either side. The same
    applies to a binary file or a symlink, which have no text merge.
    """
    merged: list[str] = []
    conflicted: list[str] = []
    with tempfile.TemporaryDirectory(prefix="merge-", dir=str(destination.parent)) as scratch_dir:
        scratch = Path(scratch_dir)
        for index, relative in enumerate(files):
            target = destination / relative
            if not target.is_file() or target.is_symlink():
                conflicted.append(relative)
                continue
            base_entry = base.get(relative)
            main_entry = main.get(relative)
            if base_entry is None or main_entry is None or "120000" in (base_entry[0], main_entry[0]):
                conflicted.append(relative)
                continue
            ours = target.read_bytes()
            theirs = blob_bytes(hq, main_entry[1], f"{relative} at main")
            original = blob_bytes(tree, base_entry[1], f"{relative} at the merge base")
            if b"\0" in ours or b"\0" in theirs or b"\0" in original:
                conflicted.append(relative)
                continue
            ours_path, base_path, theirs_path = (scratch / f"{index}.{name}"
                                                for name in ("ours", "base", "theirs"))
            ours_path.write_bytes(ours)
            base_path.write_bytes(original)
            theirs_path.write_bytes(theirs)
            result = subprocess.run(
                ("git", "merge-file", "-p", "-L", "branch", "-L", "base", "-L", "main",
                 str(ours_path), str(base_path), str(theirs_path)),
                cwd=str(scratch), capture_output=True, env=clean_env(),
            )
            if result.returncode == 0:
                target.write_bytes(result.stdout)
                merged.append(relative)
            else:
                conflicted.append(relative)
    return merged, conflicted


def blob_bytes(repo: Path, object_id: str, what: str) -> bytes:
    """The bytes of `object_id` in `repo`'s object store."""
    result = git_bytes("cat-file", "blob", object_id, cwd=repo)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot read {what}: "
                         f"{result.stderr.decode('utf-8', 'replace').strip()[:160]}")
    return result.stdout


def main_deleted_files(hq: Path, tree: Path, revision: str | None = None) -> list[str]:
    """Paths the preview must remove: `main` deleted them, the branch left them.

    Without this set the throwaway worktree keeps a file the merge would delete,
    so an HQ-only rule that requires it gone reds on a tree nobody's merge
    produces — the ODL-941 shape in the deletion direction. Noise is dropped
    for the same reason as the overlay: a cache is not a merge decision.
    """
    if revision is None:
        revision = integration_commit(hq)
    if revision is None:
        return []
    shared = merge_base(tree, revision)
    if shared is None:
        return []
    return [path for path in deleted_paths(
        tree_entries(hq, revision),
        tree_entries(tree, shared),
        tree_entries(tree, "HEAD"),
    ) if not is_noise(path)]


def stage_overlay(destination: Path, files: list[str]) -> None:
    """Make the preview's index the merge's, so `git ls-files` answers the preview.

    The preview is a worktree at the branch's commit: main's carried files sit
    in it untracked and main's deletions stay in the index. A module that asks
    git what the tree tracks therefore reads the *branch's* answer — measured
    2026-11-20 on ODL-479, where main's `test_make_scope` pins the lint scope to
    `git ls-files -- '*.sh'` and the preview's index did not carry the
    `.githooks/pre-push` main had added: the plan (built from the merged
    Makefile and the index) and the rule disagreed on a tree the merge never
    produces. Staging the overlaid, merged and removed paths leaves the index as
    the merge would: main's files tracked, main's deletions gone, and the
    HQ-only machinery still untracked — exactly the state of a checkout of `main`
    on this host.
    """
    if not files:
        return
    git("add", "-A", "-f", "--", *files, cwd=destination)


def remove_paths(destination: Path, files: list[str]) -> list[str]:
    """Delete `files` from the throwaway tree, and the directories they leave empty.

    `Path.unlink()` takes the file and leaves its parent directories, and
    `Path.exists()` is true for an empty directory: an HQ-only rule that asks
    whether a retired tree is gone (`assertFalse(TREE.exists())`) then reds on a
    preview nobody's merge produces — measured 2026-12-10 (t_1739c99d), where
    the ODL-1040 merge `89b329f1` retired 144 files under `deploy/image/hermes-mini` and
    every card cut before that merge reded `check-hq` on a module its diff never
    touched. So the removal is the file *and* the directories it empties.
    """
    removed: list[str] = []
    for relative in files:
        target = destination / relative
        if target.is_symlink() or target.exists():
            target.unlink()
            removed.append(relative)
    prune_empty_dirs(destination, removed)
    return removed


def prune_empty_dirs(destination: Path, files: list[str]) -> list[str]:
    """Remove the directories `files` left empty, bounded by `destination`.

    The walk climbs from each path's parent towards `destination` and stops at
    the first directory `rmdir` refuses: a non-empty one still holds a file an
    overlay put there (or one `main` kept), and that file is the merge's, not
    the deletion's. `destination` itself is never removed — the preview tree has
    to exist — and a symlinked component stops the walk too: `rmdir` through it
    would empty a directory outside the preview. `rmdir` is the test, so a
    directory that is already gone (a nested path whose parent was pruned for an
    earlier entry) is not an error.
    """
    pruned: list[str] = []
    for relative in files:
        parent = (destination / relative).parent
        while parent != destination and parent.is_relative_to(destination):
            if symlinked_component(destination, parent):
                break
            try:
                parent.rmdir()
            except OSError:  # not empty, already pruned, or not a directory
                break
            pruned.append(parent.relative_to(destination).as_posix())
            parent = parent.parent
    return pruned


def symlinked_component(destination: Path, parent: Path) -> bool:
    """True when the path from `destination` down to `parent` crosses a symlink."""
    cursor = destination
    for part in parent.relative_to(destination).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return True
    return False


def unstage_paths(destination: Path, files: list[str]) -> None:
    """Drop `files` from the preview's index, leaving their bytes on disk.

    HQ's checkout after the merge has no index entry for a path `main` deleted:
    the file survives only because it is ignored (or because a seat staged it on
    top of the deletion). The preview has to answer the same way, or a rule that
    reads `git ls-files` sees a tracked file HQ calls untracked.
    `--force-remove` is index-only — unlike `remove_paths` it keeps the bytes.
    """
    if not files:
        return
    git("update-index", "--force-remove", "--", *files, cwd=destination)


def main_side_files(hq: Path, tree: Path, revision: str | None = None) -> list[str]:
    """Files the merge takes from `main`, sorted, noise off.

    A file that exists only on `main` is in neither set the gate used to read:
    HQ *tracks* it, so `ls-files --others --ignored` cannot name it, and the
    branch's HEAD has not got it — ODL-941, where `main` gained
    `docs/craft/finance.md` after the card was cut and `test_craft` failed on a
    card that touched no craft document. A file `main` *repaired* while the
    branch left it alone belongs here too, or the gate runs a document the merge
    will never produce — the other half of ODL-479. A path the branch tracks is
    dropped, so the branch's bytes still win.
    """
    if revision is None:
        revision = integration_commit(hq)
    if revision is None:
        return []
    shared = merge_base(tree, revision)
    return [path for path in carried_paths(
        tree_entries(hq, revision),
        tree_entries(tree, shared) if shared else {},
        tree_entries(tree, "HEAD"),
    ) if not is_noise(path)]


def modules_from(files: list[str]) -> list[str]:
    """The dotted module names among the overlaid files, in reading order."""
    return [
        path[len(TESTS_ROOT):-len(".py")].replace("/", ".")
        for path in files
        if path.startswith(TESTS_ROOT)
        and path.endswith(".py")
        and Path(path).name.startswith("test_")
    ]


def hq_only_modules(hq: Path, tracked: set[str]) -> list[str]:
    """The HQ-only `tests/test_*.py` modules, as dotted module names."""
    return modules_from(hq_only_files(hq, tracked))


def overlay(hq: Path, destination: Path, files: list[str]) -> list[str]:
    """Copy the HQ-only files into the throwaway tree; return the paths copied."""
    copied: list[str] = []
    for relative in files:
        source = hq / relative
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            if target.exists() or target.is_symlink():
                target.unlink()
            os.symlink(os.readlink(source), target)
        elif source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True, symlinks=True)
        else:
            shutil.copy2(source, target)
        copied.append(relative)
    return copied


def write_blobs(hq: Path, destination: Path, entries: dict[str, tuple[str, str]],
                files: list[str], source: str) -> list[str]:
    """Write `entries`' bytes for `files` into the throwaway tree; return the paths.

    `entries` is `{path: (mode, blob)}` from a tree (`tree_entries`) or from the
    index (`index_entries`). Git's mode travels with the blob, so an executable
    tool stays executable and a symlink stays a symlink.
    """
    copied: list[str] = []
    for relative in files:
        entry = entries.get(relative)
        if entry is None:  # a gitlink (submodule) has no blob to copy
            continue
        mode, object_id = entry
        blob = git_bytes("cat-file", "blob", object_id, cwd=hq)
        if blob.returncode != 0:
            raise SystemExit(f"hq-gate: cannot read {relative} at {source}: "
                             f"{blob.stderr.decode('utf-8', 'replace').strip()[:160]}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            if target.exists() or target.is_symlink():
                target.unlink()
            os.symlink(blob.stdout.decode("utf-8", "surrogateescape"), target)
        else:
            target.write_bytes(blob.stdout)
            os.chmod(target, 0o755 if mode == "100755" else 0o644)
        copied.append(relative)
    return copied


def index_entries(hq: Path, files: list[str]) -> dict[str, tuple[str, str]]:
    """`{path: (mode, blob)}` for `files` as HQ's *index* holds them.

    HQ's index, not its working copy: a staged file's bytes are the ones the
    seat wrote and `git add`ed, and an unstaged edit in the same file is not.
    """
    if not files:
        return {}
    result = git("ls-files", "--stage", "-z", "--", *files, cwd=hq)
    if result.returncode != 0:
        raise SystemExit(f"hq-gate: cannot read HQ's index in {hq}: "
                         f"{result.stderr.strip()[:160]}")
    entries: dict[str, tuple[str, str]] = {}
    for record in result.stdout.split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        fields = meta.split()
        # stage 0 is the resolved entry; an unmerged path has 1-3 and no
        # single answer, so it keeps whatever the other sets say (a merge would
        # not take an unmerged index entry either).
        if len(fields) == 3 and fields[2] == "0" and path in files:
            entries[path] = (fields[0], fields[1])
    return entries


def overlay_index(hq: Path, destination: Path, files: list[str]) -> list[str]:
    """Write the bytes of `files` from HQ's index into the throwaway tree.

    The staged set: a path a seat `git add`ed at HQ and has not committed. The
    preview keeps it untracked, exactly as the HQ-only machinery, because no
    commit carries it — the merge will add it when the seat commits.
    """
    return write_blobs(hq, destination, index_entries(hq, files), files, "HQ's index")


def overlay_commit(hq: Path, revision: str, destination: Path, files: list[str]) -> list[str]:
    """Write `revision`'s bytes for `files` into the throwaway tree; return the paths.

    The bytes come from the commit, not from HQ's working copy: an uncommitted
    edit at HQ is not what the merge carries, and the file need not be in HQ's
    checkout at all when that checkout sits on a branch without it. Git's mode
    travels with the blob, so an executable tool stays executable.
    """
    if not files:
        return []
    return write_blobs(hq, destination, tree_entries(hq, revision), files, revision)


#: Environment names that can put a directory ahead of the interpreter's own
#: search path. A Hermes worker shell exports `PYTHONPATH` pointing at its
#: toolchain's site-packages, where `markdown_it` is 4.2.0; Debian's
#: `python3-markdown-it` 3.0.0 is what `tests/test_doc_tables.py` names as its
#: renderer-parity oracle, and the `"source is a block tag"` fixture disagrees
#: between the two — so the gate reded every card's `make check-hq` depending on
#: which shell started it (measured 2026-11-28, t_c36798fd).
PYTHON_ENV_PREFIX = "PYTHON"


def child_env() -> dict[str, str]:
    """The caller's environment minus `GIT_*` and every `PYTHON*` variable.

    A rule that reads the tree must be answered by Debian's packages and the
    tree's own bytes, not by whichever virtualenv the shell happens to export:
    a worker's `PYTHONPATH` put markdown-it 4.2.0 in front of Debian's 3.0.0
    and diverged from the oracle `test_doc_tables` pins. The interpreter also
    gets `-E` (see `run_modules`), so a future caller cannot reintroduce it;
    this filter keeps the variable out of the module's own `os.environ` too,
    and out of any subprocess the module starts. `PYTHONDONTWRITEBYTECODE` is
    re-set after the filter so a stale `__pycache__` cannot answer either.
    """
    env = {key: value for key, value in clean_env().items()
           if not key.startswith(PYTHON_ENV_PREFIX)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def ran_line(output: str) -> str:
    """The module's own `Ran N tests in …` line, or a placeholder."""
    for line in output.splitlines():
        if RAN_RE.match(line):
            return line.strip()
    return ""


def run_modules(tree: Path, modules: list[str]) -> tuple[list[str], int]:
    """Run each module in its own process; return (failed modules, tests run)."""
    failed: list[str] = []
    total = 0
    for module in modules:
        # -E ignores every PYTHON* variable, so the caller's PYTHONPATH cannot
        #   shadow a Debian package (markdown_it 4.2.0 against the 3.0.0 oracle
        #   test_doc_tables names, t_c36798fd); -B keeps a stale __pycache__
        #   out of the answer. -I is not usable: it drops the cwd from sys.path
        #   too, and `-m unittest tests.<module>` then cannot import the tree.
        result = subprocess.run([sys.executable, "-E", "-B", "-m", "unittest",
                                 f"tests.{module}"],
                                cwd=str(tree), capture_output=True, text=True,
                                errors="replace", env=child_env())
        output = result.stderr + result.stdout
        match = RAN_RE.search(output)
        count = int(match.group(1)) if match else 0
        total += count
        verdict = "pass" if result.returncode == 0 else "FAIL"
        print(f"{verdict}  {module} ({ran_line(output) or 'no summary line'})")
        if result.returncode != 0:
            failed.append(module)
            lines = [line for line in output.splitlines() if line.strip()]
            # A failing rule often quotes the document it examined in one
            # assertion message; cap the line so the verdict stays readable and
            # the module's own file:line is still in the transcript.
            for line in lines[-25:]:
                print(f"      {line if len(line) <= 400 else line[:400] + ' …'}")
    return failed, total


#: The section a failed runtime check names: the order (update → branch →
#: check-takeover → restart), the rule (HQ runs the fork branch, never a commit)
#: and the canary. One anchor, so a worker that meets the failure lands on the
#: runbook rather than on a guess.
RUNTIME_ANCHOR = "docs/ops/OPERATING.md#hermes-upgrades--forward-only"

DEFAULT_HERMES_CHECKOUT = "/root/.hermes/hermes-agent"
DEFAULT_HERMES_HOME = "/root/.hermes"
DEFAULT_SERVE_URL = "http://127.0.0.1:9119/api/health"
DEFAULT_GATEWAY_LOG = "/root/.hermes/logs/gateway.log"

#: The gateway's own runtime record under `HERMES_HOME`: `code_sha` is the code
#: identity the running process booted with (`_get_code_identity_fields()` →
#: `get_code_identity()`, cached at import), `pid` its process, `gateway_state`
#: its state and `updated_at` the housekeeping heartbeat (re-stamped every 60 s).
#: This replaces the retired Webapp `/api/health` probe (ODL-1108): with
#: `webapp.enabled: false` the gateway's one listener is an ephemeral loopback
#: port (`api_origin` over `gateway.sock` `identify`), so a fixed URL stops
#: answering while this record stays current.
GATEWAY_STATE_FILE = "gateway_state.json"
#: 2x the 60 s housekeeping interval, the gateway's own staleness TTL
#: (`gateway/status.py::_RUNTIME_STATUS_STALE_TTL_S`): an older record outlived
#: an ungracefully-killed writer, or the housekeeping thread wedged.
GATEWAY_STATE_TTL_S = 120
GATEWAY_STATE_LIVE = ("running", "degraded")

#: The canary the runbook names — one cheap turn, and its answer is the verdict.
CANARY_ARGV = ("-z", "Reply with exactly: OK")
CANARY_TIMEOUT_S = 300
#: `hermes -z` is a real one-shot turn and stores a session in HERMES_HOME. The
#: usage report (`--usage-file PATH`) names it (`session_id`), so the gate can
#: delete the probe row after the answer and leave no Untitled one-shot chat in
#: a picker that lists that source.
CANARY_USAGE_FLAG = "--usage-file"

#: Branches the fork publishes. HQ runs one of these and never a commit: a
#: detached HEAD is a finding whatever commit it names, and the ancestor test
#: only says *which* finding (a pin/revert or a bare release).
FORK_PREFIX = "odile/"

#: `hermes update`'s own artifacts, by the names `hermes_cli/update_lock.py`
#: gives them: the marker `<HERMES_HOME>/.hermes-update-in-progress` (its first
#: line is the holder's pid), the checkout lock
#: `<git common dir>/hermes-update.lock` (or `<install>/.hermes-update.lock` for
#: a ZIP install), and the interrupted pull's `hermes-update-pull` marker plus
#: its `.claim`. The 2026-12-10 verifier run left the lock and the claim behind
#: with dead pids, the gateway fenced every turn with `update_paused`, and every
#: new worker died with `Kanban execution unknown`.
UPDATE_MARKER = ".hermes-update-in-progress"
#: The `.hermes-update-in-progress.lock` beside the marker is the marker's
#: *mutex* (`marker_mutex_path`), held only for a read-modify-write and present
#: on a healthy install — not a finding, so it is deliberately not checked.
CHECKOUT_LOCKS = ("hermes-update.lock", ".hermes-update.lock")
PULL_MARKERS = ("hermes-update-pull", "hermes-update-pull.claim")

#: `$HERMES_HOME/installs/<key>/source-completion-pending` is the owed update
#: tail: a gateway started with it present re-runs the tail, and the upgrade is
#: not complete until it is gone (OPERATING § Hermes upgrades — forward only).
PENDING_TAIL = "source-completion-pending"

#: `kanban dispatcher [odile]: spawned=5 reclaimed=0 crashed=0 …` — the pass
#: line the gateway writes. A pass that spawned a worker and crashed one is the
#: 2026-12-10 signature: new spawns all dying while old workers live.
DISPATCHER_RE = re.compile(r"kanban dispatcher \[[^\]]+\]: spawned=(\d+)\b.*?\bcrashed=(\d+)")

#: `Gateway running with N platform(s)` — one line per start, and the only
#: marker the canary's window has. Measured 2026-12-11T22:50:27Z: a pass hours
#: after the restart read `spawned=3 crashed=3` because three workers' callers
#: were killed by the host gate lock, not because the runtime was split. So the
#: canary is the first spawning pass *after* the last start, never a later one.
GATEWAY_START_MARKER = "Gateway running with"

COMMIT_RE = re.compile(r"[0-9a-f]{40}")


class RuntimeReport:
    """PASS/FAIL/SKIP lines for the live install, and one exit status.

    Every FAIL line carries `RUNTIME_ANCHOR`: the failure is not a mystery to be
    debugged from the transcript, it is a step in a runbook the reader can open.
    """

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.skipped = False

    def ok(self, label: str, detail: str) -> None:
        print(f"PASS  {label} — {detail}")

    def fail(self, label: str, detail: str) -> None:
        self.failures.append(label)
        print(f"FAIL  {label} — {detail} ({RUNTIME_ANCHOR})")

    def skip(self, label: str, detail: str) -> None:
        print(f"SKIP  {label} — {detail}")


def runs_runtime(*, runtime: bool | None, hq: str | None, tree: str | None,
                 listing: bool) -> bool:
    """Whether this invocation is the gate, or a fixture's overlay run.

    `make check-hq` calls the tool with **no arguments**, and that is the gate:
    the live install is checked, then the HQ-only modules run against the merge
    preview. A fixture passes `--hq`/`--tree` (test_hq_gate.py does, for every
    case) and gets the overlay alone, so the checks stay hermetic; `--list` is a
    listing, not a verdict. `--runtime`/`--no-runtime` override both ways.
    """
    if listing:
        return False
    if runtime is not None:
        return runtime
    return hq is None and tree is None


def fork_branches(checkout: Path) -> list[tuple[str, str]]:
    """The fork's local branches as `(name, commit)`, newest first.

    The release branches are replays onto upstream tags, so `odile/main` does
    *not* contain `odile/v1.0.2` (they diverge at the upstream base) — the tip a
    detached commit is compared with has to be the newest `odile/v*` branch, not
    the fork's `main`. Sorting is by the version in the name (`odile/v1.0.10` is
    newer than `odile/v1.0.9`; a string sort says the opposite), then by name.

    Local branches only, deliberately: a release being staged pushes its branch
    to the fork before HQ switches to it (the v1.0.1 stage pushed
    `odile/v1.0.1` from `/var/tmp/odile-hq-v101-stage` on 2026-12-11), so a
    remote-tracking ref would make the gate red for a branch HQ is right not to
    be on yet. The question here is which branch the checkout *can* be switched
    to, and that is the local set.
    """
    result = git("for-each-ref", "--format=%(refname:short) %(objectname)",
                 "refs/heads/", cwd=checkout)
    if result.returncode != 0:
        return []
    found: list[tuple[str, str]] = []
    for line in result.stdout.splitlines():
        name, _, commit = line.partition(" ")
        if name.startswith(FORK_PREFIX) and COMMIT_RE.fullmatch(commit.strip()):
            found.append((name, commit.strip()))
    return sorted(found, key=lambda branch: (version_key(branch[0]), branch[0]), reverse=True)


def version_key(name: str) -> tuple[int, ...]:
    """The numbers in a branch name, as a tuple: `odile/v1.0.10` → `(1, 0, 10)`."""
    return tuple(int(part) for part in re.findall(r"\d+", name))


def fork_tip(checkout: Path, branch: str | None = None) -> tuple[str, str] | None:
    """The `(name, commit)` a detached HEAD is measured against, or None."""
    if branch:
        result = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}",
                     cwd=checkout)
        return (branch, result.stdout.strip()) if result.returncode == 0 else None
    branches = fork_branches(checkout)
    return branches[0] if branches else None


def checkout_head(checkout: Path) -> str | None:
    """The commit the checkout has, or None when it is not a readable checkout."""
    result = git("rev-parse", "HEAD", cwd=checkout)
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and commit else None


def checkout_branch(checkout: Path) -> str | None:
    """The branch the checkout is on; None for a detached HEAD."""
    result = git("rev-parse", "--abbrev-ref", "HEAD", cwd=checkout)
    name = result.stdout.strip()
    return None if result.returncode != 0 or name in ("", "HEAD") else name


def is_ancestor(checkout: Path, commit: str, of: str) -> bool:
    """Whether `commit` is contained in `of` (`git merge-base --is-ancestor`)."""
    return git("merge-base", "--is-ancestor", commit, of, cwd=checkout).returncode == 0


def health_commit(url: str, timeout: float = 5.0) -> tuple[str | None, str]:
    """`(commit, detail)` for a service's `/api/health`, or (None, why not)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8", "replace"))
    except (OSError, ValueError) as error:
        return None, f"no answer at {url}: {error}"
    if not isinstance(body, dict):
        return None, f"{url} did not answer a JSON object"
    if not body.get("ok", False):
        return None, f"{url} answers ok={body.get('ok')!r} — not ok"
    commit = str(body.get("commit") or "")
    if not COMMIT_RE.fullmatch(commit):
        return None, f"{url} names no 40-hex commit (got {commit or 'nothing'!r})"
    return commit, ""


def heartbeat_age(updated_at: object) -> float | None:
    """Seconds since an ISO-8601 `updated_at` stamp, or None when unusable."""
    if not isinstance(updated_at, str) or not updated_at.strip():
        return None
    text = updated_at.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - when).total_seconds())


def gateway_state_commit(hermes_home: Path, head: str,
                         ttl_s: int = GATEWAY_STATE_TTL_S) -> tuple[bool, str]:
    """`(ok, detail)` for the gateway's runtime record `<hermes_home>/gateway_state.json`.

    The record must be readable JSON, `gateway_state` running or degraded, `pid`
    a live process (`pid_alive`), `updated_at` no older than `ttl_s` and
    `code_sha` a 40-hex commit equal to `head`. Anything else is a fail whose
    detail names the observed value — the gateway process is gone, wedged, not
    booted or running another commit than the checkout.
    """
    path = hermes_home / GATEWAY_STATE_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        return False, f"{GATEWAY_STATE_FILE} is missing or unreadable at {path}: {error}"
    try:
        record = json.loads(text)
    except ValueError as error:
        return False, f"{GATEWAY_STATE_FILE} at {path} is not JSON: {error}"
    if not isinstance(record, dict):
        return False, f"{GATEWAY_STATE_FILE} at {path} is not a JSON object"
    state = record.get("gateway_state")
    pid = record.get("pid")
    sha = record.get("code_sha")
    observed = f"pid {pid!r}, gateway_state {state!r}, code_sha {sha!r}"
    if state not in GATEWAY_STATE_LIVE:
        return False, (f"{GATEWAY_STATE_FILE} gateway_state is {state!r}, not running or "
                       f"degraded ({observed})")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False, f"{GATEWAY_STATE_FILE} has no live pid ({observed})"
    if not pid_alive(pid):
        return False, (f"{GATEWAY_STATE_FILE} pid {pid} is not a live process "
                       f"({observed}; the gateway is gone)")
    age = heartbeat_age(record.get("updated_at"))
    if age is None:
        return False, (f"{GATEWAY_STATE_FILE} updated_at {record.get('updated_at')!r} is "
                       f"missing or unparseable ({observed})")
    if age > ttl_s:
        return False, (f"{GATEWAY_STATE_FILE} updated_at is {int(age)} s old, stale after "
                       f"{ttl_s} s: the heartbeat stopped while the record still says "
                       f"{observed}")
    if not isinstance(sha, str) or not COMMIT_RE.fullmatch(sha):
        return False, (f"{GATEWAY_STATE_FILE} code_sha {sha!r} is not a 40-hex commit "
                       f"({observed})")
    if sha != head:
        return False, (f"{GATEWAY_STATE_FILE} code_sha {sha}, the checkout is {head} — "
                       f"restart the gateway onto the tree, or the tree onto the "
                       f"gateway, never leave the split")
    return True, (f"{GATEWAY_STATE_FILE} pid {pid} {state} code_sha {sha}, "
                  f"the checkout is {head}")


def canary_command(explicit: str | None, checkout: Path) -> list[str] | None:
    """The argv prefix for the canary, or None when there is nothing to run.

    `--canary ''` and `--no-canary` skip it; an explicit path wins; otherwise
    `hermes` on PATH, else the checkout's own launcher. The canary is the
    runbook's own sentence (`hermes -z "Reply with exactly: OK"`), so the gate
    asks the live CLI the same question a human asks after a restart.
    """
    if explicit == "":
        return None
    if explicit:
        return [explicit]
    found = shutil.which("hermes")
    if found:
        return [found]
    launcher = checkout / ".hermes" / "bin" / "hermes"
    return [str(launcher)] if launcher.exists() else None


def canary_session_id(usage: Path) -> str | None:
    """The session id the canary's `--usage-file` report names, or None."""
    try:
        report = json.loads(usage.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    session_id = report.get("session_id") if isinstance(report, dict) else None
    return session_id if isinstance(session_id, str) and session_id else None


def forget_canary_session(command: list[str], session_id: str) -> str:
    """Delete the one-shot session a canary turn stored; '' on success, else why not.

    The CLI that stored the session deletes it, in the same environment
    (HERMES_HOME), so the gate leaves no probe chat behind. A failed delete is a
    note, never a failed check: the canary is the answer, not the cleanup.
    """
    try:
        done = subprocess.run([*command, "sessions", "delete", session_id, "--yes"],
                              capture_output=True, text=True, errors="replace",
                              timeout=60, env=clean_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"cannot delete canary session {session_id}: {error}"
    if done.returncode == 0:
        return ""
    tail = (done.stdout + done.stderr).strip().splitlines()
    return (f"cannot delete canary session {session_id} (exit {done.returncode}): "
            f"{tail[-1][:200] if tail else 'no output'}")


def canary_reply(command: list[str], timeout: float = CANARY_TIMEOUT_S) -> tuple[bool, str]:
    """Run the canary; True only when the reply is exactly `OK`.

    The run is a real one-shot turn (`hermes -z`), so `HERMES_HOME` stores a
    session for it; `--usage-file` names that session and the gate deletes it
    once the answer is in, so a gate run leaves no probe chat behind.
    """
    with tempfile.TemporaryDirectory(prefix="hq-gate-canary-") as scratch:
        usage = Path(scratch) / "usage.json"
        try:
            done = subprocess.run([*command, *CANARY_ARGV, CANARY_USAGE_FLAG, str(usage)],
                                  capture_output=True, text=True, errors="replace",
                                  timeout=timeout, env=clean_env())
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, f"cannot run {command[0]}: {error}"
        session_id = canary_session_id(usage)
        if session_id:
            note = forget_canary_session(command, session_id)
            if note:
                print(f"hq-gate: note: {note}", file=sys.stderr)
    answer = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""
    if done.returncode == 0 and answer == "OK":
        return True, "hermes -z answered OK"
    tail = (done.stdout + done.stderr).strip().splitlines()
    return False, (f"hermes -z answered {answer or 'nothing'!r} (exit {done.returncode}), "
                   f"not OK: {tail[-1][:200] if tail else 'no output'}")


def gateway_start(gateway_log: Path) -> str | None:
    """The last `Gateway running with …` line in the log, or None.

    The canary's window opens at a restart, and this is the only line the log
    carries for one. A rotated log can start mid-life and hold no marker at all,
    and then no pass is measured: a crash hours into a run is board churn (three
    workers' callers were killed by the gate lock at 22:50:27Z on 2026-12-11),
    not the process/tree split this gate exists for.
    """
    try:
        text = gateway_log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    position = text.rfind(GATEWAY_START_MARKER)
    if position < 0:
        return None
    start = text.rfind("\n", 0, position) + 1
    end = text.find("\n", position)
    return text[start:end if end >= 0 else len(text)].strip()


def dispatcher_pass(gateway_log: Path) -> tuple[int, int, str] | None:
    """`(spawned, crashed, line)` for the first pass that spawned after a restart.

    An idle first pass (`spawned=0 crashed=0`) proves nothing about spawning, so
    the window reads forward to the first pass that spawned a worker: that is
    where "new spawns all dying" shows up, as `crashed>0`. None when the window
    holds no spawning pass, or when the log holds no start line (see
    `gateway_start`).
    """
    try:
        text = gateway_log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    position = text.rfind(GATEWAY_START_MARKER)
    window = text[position:] if position >= 0 else ""
    spawning = [(int(match.group(1)), int(match.group(2)), match.group(0))
                for match in DISPATCHER_RE.finditer(window) if int(match.group(1)) > 0]
    return spawning[0] if spawning else None


def pid_alive(pid: int) -> bool:
    """Whether `pid` names a live process (a reaped pid answers False)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holder_detail(path: Path) -> str:
    """`live (pid N)` / `stale (pid N is not running)` for an update artifact."""
    try:
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
    except OSError as error:
        return f"unreadable: {error}"
    pid_text = first[0].strip() if first else ""
    if not pid_text.isdigit():
        return "no pid in it"
    pid = int(pid_text)
    return f"live (pid {pid})" if pid_alive(pid) else f"stale (pid {pid} is not running)"


def update_artifacts(checkout: Path, hermes_home: Path) -> list[tuple[Path, str]]:
    """The update marker, checkout lock and pull markers a live install carries.

    Presence is the finding, live or stale: a live lock means an update is in
    flight (the tree and the process are about to disagree), a stale one means
    the last update was interrupted and the gateway may still fence turns with
    `update_paused`. The detail says which, so the reader knows whether to wait
    or to clear it after `ps` proves the pid dead.
    """
    candidates = [hermes_home / UPDATE_MARKER, *(checkout / name for name in CHECKOUT_LOCKS)]
    # The common dir, not the worktree's own `.git`: in a linked worktree the
    # update lock and pull markers live in the shared directory, and this is the
    # same resolution `main_checkout` uses for HQ itself.
    git_dir = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=checkout)
    if git_dir.returncode == 0 and git_dir.stdout.strip():
        directory = Path(git_dir.stdout.strip())
        candidates.extend(directory / name for name in (*CHECKOUT_LOCKS, *PULL_MARKERS))
    seen: list[tuple[Path, str]] = []
    for path in candidates:
        if path in [entry[0] for entry in seen] or not path.exists():
            continue
        seen.append((path, holder_detail(path)))
    return seen


def pending_tails(hermes_home: Path) -> list[Path]:
    """Every `$HERMES_HOME/installs/<key>/source-completion-pending` marker."""
    installs = hermes_home / "installs"
    return sorted(installs.glob(f"*/{PENDING_TAIL}")) if installs.is_dir() else []


def runtime_checks(checkout: Path, *, branch: str | None = None,
                   serve_url: str = DEFAULT_SERVE_URL,
                   hermes_home: Path = Path(DEFAULT_HERMES_HOME),
                   gateway_log: Path = Path(DEFAULT_GATEWAY_LOG),
                   canary: list[str] | None = None) -> RuntimeReport:
    """Every live-install check the card names, against `checkout`.

    Six questions, in the order a worker would ask them: whether the tree is on
    the newest fork branch at its tip; whether the tree is dirty; whether an
    update left a marker, lock or owed tail; whether the gateway (its
    `gateway_state.json` record) and serve (its `/api/health`) run that commit;
    whether the CLI still answers; and whether the first spawning dispatcher
    pass after a restart crashed anything. A missing checkout is a skip (a
    public clone has no live install). Nothing here writes to the checkout; the
    canary is the one write, a spend row under `HERMES_HOME` (the one-shot
    session it stored is deleted right after the answer).
    """
    report = RuntimeReport()
    if not checkout.is_dir():
        report.skipped = True
        return report

    head = checkout_head(checkout)
    if head is None:
        report.fail("checkout", f"{checkout} is not a readable git checkout")
        return report

    name = checkout_branch(checkout)
    tip = fork_tip(checkout, branch)
    if name is None:
        if tip is None:
            report.fail("checkout", f"detached HEAD {head}: no fork branch to compare it with")
        else:
            branch_name, branch_commit = tip
            if head == branch_commit:
                report.fail("checkout", f"detached HEAD {head} is the fork tip, not the "
                                        f"branch {branch_name}: a detach is a finding, and "
                                        f"the next update moves it")
            elif is_ancestor(checkout, head, branch_commit):
                report.fail("checkout", f"detached HEAD {head} is an ancestor of the fork "
                                        f"branch {branch_name} {branch_commit}: HQ was pinned "
                                        f"or reverted")
            else:
                report.fail("checkout", f"detached HEAD {head} is not contained in the fork "
                                        f"branch {branch_name} {branch_commit}: staged, not "
                                        f"landed — rebase the release into the branch, then "
                                        f"switch and restart")
    elif name.startswith(FORK_PREFIX) or (branch is not None and name == branch):
        # A fork branch is not enough: the checkout must be the *newest* fork
        # branch. `git switch odile/v1.0.0` and a restart is a fully green run
        # that silently restored the pin — the branch name starts with
        # `odile/`, and the older commit is an ancestor of the branch HQ is
        # supposed to run. `--branch` names the deliberate-rollback case.
        if tip is None or tip[0] == name:
            report.ok("checkout", f"branch {name} at {head}")
        elif head == tip[1]:
            report.ok("checkout", f"branch {name} at {head}, the same commit as the newest "
                                  f"fork branch {tip[0]}")
        elif is_ancestor(checkout, head, tip[1]):
            report.fail("checkout", f"the checkout is on {name} at {head}, contained in the "
                                    f"newer fork branch {tip[0]} {tip[1]}: a branch-level "
                                    f"revert (restoring the pin is not a repair)")
        else:
            report.fail("checkout", f"the checkout is on {name} at {head}, beside the newest "
                                    f"fork branch {tip[0]} {tip[1]}: a fork branch the newest "
                                    f"tip does not contain is a split, not the branch HQ runs")
    else:
        expected = f"{tip[0]} {tip[1]}" if tip else "a fork branch"
        report.fail("checkout", f"the checkout is on {name} at {head}, not the fork branch "
                                f"({expected})")

    status = git("status", "--porcelain", cwd=checkout)
    if status.returncode != 0:
        report.fail("tree", f"cannot read the working tree in {checkout}: "
                            f"{status.stderr.strip()[:160]}")
    else:
        dirty = [line for line in status.stdout.splitlines() if line.strip()]
        if dirty:
            paths = ", ".join(line[3:].strip() or line.strip() for line in dirty[:5])
            report.fail("tree", f"the working tree is dirty ({len(dirty)} path(s): {paths}"
                                f"{', …' if len(dirty) > 5 else ''}) — a patched tree is the "
                                f"pin shape, not the branch")
        else:
            report.ok("tree", f"clean at {head}")

    artifacts = update_artifacts(checkout, hermes_home)
    for path, holder in artifacts:
        report.fail("update", f"{path} is present ({holder}): an update left it behind — "
                              f"wait for it, or clear it after ps proves the pid dead, then "
                              f"restart")
    tails = pending_tails(hermes_home)
    for tail in tails:
        report.fail("update", f"{tail} is present: the update tail is owed, so the upgrade "
                              f"is not complete")
    if not artifacts and not tails:
        report.ok("update", f"no marker, lock or owed tail under {hermes_home}")

    ok, detail = gateway_state_commit(hermes_home, head)
    (report.ok if ok else report.fail)("gateway", detail)

    commit, detail = health_commit(serve_url)
    if commit is None:
        report.fail("serve 9119", detail)
    elif commit != head:
        report.fail("serve 9119", f"/api/health reports {commit}, the checkout is {head} — "
                                  f"restart serve onto the tree, or the tree onto serve, "
                                  f"never leave the split")
    else:
        report.ok("serve 9119", f"/api/health reports {commit}, the checkout is {head}")

    if canary:
        answered, detail = canary_reply(canary)
        (report.ok if answered else report.fail)("canary", detail)
    else:
        report.skip("canary", "not asked (--no-canary)")

    started = gateway_start(gateway_log)
    passed = dispatcher_pass(gateway_log)
    if started is None:
        report.skip("dispatcher", f"no gateway start in {gateway_log} (rotated?): no window "
                                  f"to measure the canary in")
    elif passed is None:
        report.skip("dispatcher", f"no dispatcher pass has spawned a worker since the "
                                  f"gateway started ({started})")
    else:
        spawned, crashed, line = passed
        if crashed:
            report.fail("dispatcher", f"the first pass that spawned a worker after the "
                                      f"restart crashed one: {line.strip()[:200]}")
        else:
            report.ok("dispatcher", f"first spawning pass after the restart: "
                                    f"spawned={spawned} crashed={crashed}")
    return report


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="Run HQ-only test modules against this checkout's commit.")
    parser.add_argument("--hq", default=os.environ.get("ODILE_HQ") or None,
                        help="the checkout carrying the private files (default: this "
                             "repository's primary checkout, from --git-common-dir)")
    parser.add_argument("--tree", default=None,
                        help="the checkout under test (default: the current directory)")
    parser.add_argument("--list", action="store_true",
                        help="print the files the overlay would carry, then exit")
    parser.add_argument("--keep", action="store_true",
                        help="keep the throwaway tree and print its path (debugging)")
    parser.add_argument("--runtime", dest="runtime", action="store_true", default=None,
                        help="also check the live install (default: the no-argument gate)")
    parser.add_argument("--no-runtime", dest="runtime", action="store_false",
                        help="skip the live-install check even in the gate's default run")
    parser.add_argument("--runtime-only", action="store_true",
                        help="check the live install and exit; no overlay, no modules")
    parser.add_argument("--hermes-checkout", default=DEFAULT_HERMES_CHECKOUT,
                        help=f"the live Hermes checkout (default: {DEFAULT_HERMES_CHECKOUT})")
    parser.add_argument("--hermes-home", default=DEFAULT_HERMES_HOME,
                        help=f"the live HERMES_HOME whose {GATEWAY_STATE_FILE} the gateway "
                             f"check reads (default: {DEFAULT_HERMES_HOME})")
    parser.add_argument("--serve-url", default=DEFAULT_SERVE_URL,
                        help=f"serve's health URL (default: {DEFAULT_SERVE_URL})")
    parser.add_argument("--gateway-log", default=DEFAULT_GATEWAY_LOG,
                        help=f"the gateway log the dispatcher pass is read from "
                             f"(default: {DEFAULT_GATEWAY_LOG})")
    parser.add_argument("--branch", default=None,
                        help="the fork branch to compare a detached HEAD with "
                             "(default: the newest odile/v* branch)")
    parser.add_argument("--canary", default=None,
                        help="the hermes CLI the canary runs ('' skips it; default: "
                             "`hermes` on PATH, else the checkout's own launcher)")
    parser.add_argument("--no-canary", action="store_true",
                        help="skip `hermes -z 'Reply with exactly: OK'`")
    args = parser.parse_args(argv)

    tree = Path(args.tree).expanduser().resolve() if args.tree else Path.cwd().resolve()

    if args.runtime_only or runs_runtime(runtime=args.runtime, hq=args.hq, tree=args.tree,
                                         listing=args.list):
        checkout = Path(args.hermes_checkout).expanduser().resolve()
        report = runtime_checks(
            checkout,
            branch=args.branch,
            serve_url=args.serve_url,
            hermes_home=Path(args.hermes_home).expanduser(),
            gateway_log=Path(args.gateway_log).expanduser(),
            canary=None if args.no_canary else canary_command(args.canary, checkout),
        )
        if report.failures:
            print(f"hq-gate: FAILED — {len(report.failures)} live-runtime check(s): "
                  f"{', '.join(report.failures)}")
            print(f"hq-gate: the runbook is {RUNTIME_ANCHOR}")
            if not args.runtime_only:
                print("hq-gate: the HQ-only modules were not run")
            return 1
        if report.skipped:
            print(f"hq-gate: skipped (no Hermes checkout at {checkout})")
            if args.runtime_only:
                return 0
        else:
            print("hq-gate: OK — the live runtime names its checkout")
            if args.runtime_only:
                return 0
            print(f"hq-gate: continuing with the HQ-only modules ({RUNTIME_ANCHOR})")

    hq = Path(args.hq).expanduser().resolve() if args.hq else None

    inside = git("rev-parse", "--is-inside-work-tree", cwd=tree)
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        print(f"FAIL  {tree} is not a git work tree")
        return 2

    if hq is None:
        hq = main_checkout(tree)
    if not (hq / ".git").exists():
        print(f"hq-gate: skipped (no HQ checkout at {hq})")
        return 0

    tracked = tracked_files(tree)
    revision = integration_commit(hq)
    ignored = ignored_files(hq)
    staged_at_hq = staged_added_files(hq)
    hq_files = hq_only_files(hq, tracked)
    main_files = main_side_files(hq, tree, revision)
    staged = staged_files(hq, tracked, carried=set(main_files))
    deleted = main_deleted_files(hq, tree, revision)
    # A path main deleted that HQ still carries (ignored on disk, or staged in
    # its index) exists at HQ after the merge: keep HQ's bytes, and remove only
    # what HQ no longer has. Measured 2026-11-21: main deleted the private
    # machinery from the tree while HQ kept it, and every stale card reded
    # `test_craft` on a playbook it never touched.
    kept_ignored, kept_staged = hq_retained_files(deleted, ignored, staged_at_hq)
    kept = set(kept_ignored) | set(kept_staged)
    main_deleted = [path for path in deleted if path not in kept]
    files = sorted(set(hq_files) | set(main_files) | set(staged) | kept)
    modules = modules_from(files)

    # A path both sides changed is not either side's file: a merge applies
    # main's hunks to the branch's text, so the preview has to do the same.
    base_entries: dict[str, tuple[str, str]] = {}
    main_entries: dict[str, tuple[str, str]] = {}
    changed: list[str] = []
    if revision is not None:
        shared = merge_base(tree, revision)
        if shared is not None:
            main_entries = tree_entries(hq, revision)
            base_entries = tree_entries(tree, shared)
            changed = [path for path in both_changed_paths(
                main_entries, base_entries, tree_entries(tree, "HEAD")) if not is_noise(path)]

    if args.list:
        for path in files:
            print(path)
        for path in changed:
            print(f"~{path}")
        for path in main_deleted:
            print(f"-{path}")
        print(f"hq-gate: {len(modules)} HQ-only module(s), {len(files)} file(s) "
              f"({len(staged)} staged at HQ), {len(changed)} both sides changed, "
              f"{len(main_deleted)} deleted by main, {len(kept)} kept from HQ")
        return 0

    if not modules:
        print(f"hq-gate: OK — no HQ-only test module (HQ {hq}, tree {tree})")
        return 0

    print(f"hq-gate: {len(modules)} module(s) to run, {len(files)} file(s) to overlay "
          f"from {hq} ({len(hq_files)} HQ-only, {len(main_files)} from main's side "
          f"of the merge, {len(staged)} staged at HQ); {len(changed)} path(s) both "
          f"sides changed; {len(main_deleted)} path(s) main deleted removed from "
          f"the preview (with the directories they leave empty), {len(kept)} kept from HQ")

    tmp_parent = Path(os.environ.get("ODILE_HQ_GATE_TMP") or DEFAULT_TMP)
    tmp_parent.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="odile-hq-gate-", dir=str(tmp_parent)))
    destination = base / "tree"
    failed: list[str] = []
    total = 0
    try:
        added = git("worktree", "add", "--detach", str(destination), "HEAD", cwd=tree)
        if added.returncode != 0:
            print(f"FAIL  cannot build a throwaway worktree from {tree} HEAD: "
                  f"{(added.stderr or added.stdout).strip()[:200]}")
            return 2
        overlay(hq, destination, hq_files)
        if revision is not None:
            overlay_commit(hq, revision, destination, main_files)
        # The seat's staged batch: bytes from HQ's index, so a rule that reads a
        # playbook still staged no longer reds on the rule alone.
        overlay_index(hq, destination, staged)
        # The merge's own text for a path both sides changed, then the
        # deletions: a path main removed wins over anything an overlay put
        # there, exactly as the merge's `ours`/`theirs` resolution would.
        merged, conflicted = combine_paths(destination, tree, hq, base_entries,
                                           main_entries, changed)
        if changed:
            print(f"hq-gate: {len(merged)} path(s) both sides changed merged as a "
                  f"merge would, {len(conflicted)} kept the branch's bytes")
        # A path main deleted but HQ still carries: HQ's bytes (its working
        # copy, or its index for a staged batch), then out of the index so the
        # preview tracks what HQ's checkout tracks — nothing.
        overlay(hq, destination, kept_ignored)
        overlay_index(hq, destination, kept_staged)
        remove_paths(destination, main_deleted)
        unstage_paths(destination, sorted(kept))
        # The index too, not just the working tree: a rule that asks git what
        # the tree tracks must read the merge's answer.
        stage_overlay(destination, sorted(set(main_files) | set(merged) | set(main_deleted)))
        failed, total = run_modules(destination, modules)
    finally:
        if args.keep:
            print(f"hq-gate: kept {destination}")
        else:
            git("worktree", "remove", "--force", str(destination), cwd=tree)
            shutil.rmtree(base, ignore_errors=True)

    if failed:
        print(f"hq-gate: FAILED — {len(failed)} of {len(modules)} module(s) "
              f"({total} test(s) ran): {', '.join(failed)}")
        return 1
    print(f"hq-gate: OK — {len(modules)} module(s), {total} test(s) ran against "
          f"{tree} HEAD plus {len(files)} overlaid file(s) ({len(main_files)} from "
          f"main's side of the merge)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
