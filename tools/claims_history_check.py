#!/usr/bin/python3
"""Claims deck history check — a re-cut adds a dated row, never rewrites one.

Every row of `docs/CLAIMS.md`'s §6 change-log table is a dated measurement at
its own head. A re-cut may append a row; it may not change or delete a row an
earlier revision already published. This check keys every dated row that
carries a version token in its second cell (`v2:`, `v3:`, `v3.1:`, `v3.13c:`)
on the base tree and on the head tree, compares the rows present on both sides
byte for byte, and fails on the first rewrite or deletion.

Every git call carries `-c safe.directory=<checkout>`: CI writes the checkout
as the runner's user and runs the check as root, so git answers
`fatal: detected dubious ownership` (128) unless the checkout is trusted, and
the hermetic config (`GIT_CONFIG_GLOBAL=/dev/null`) drops any global
`safe.directory` entry. The command-line trust reaches exactly this checkout,
never `*`.

A dated row whose second cell has no version token (the `| 2026-11-05 | First
version; ... |` row) stays unkeyed: it cannot be keyed by token, so it is not
compared. Every other dated row is keyed.

Usage:
    tools/claims_history_check.py [--base <ref>] [--head <ref>]

`--head` defaults to `HEAD`. `--base` defaults to
`git merge-base <head> origin/main`, falling back to `main` when
`origin/main` is absent or shares no history with the head. A ref that does
not resolve is an error, never a silent pass.

Exit codes: 0 every existing dated row is byte-identical (new rows pass),
1 a row differs or was deleted, 2 the refs or docs/CLAIMS.md could not be read.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

DECK = "docs/CLAIMS.md"

# The change-log row's second cell starts with the version token, colon
# included (`| 2026-12-09 | v3.13c: ... | Product lead |`). The minor part is
# optional because the two oldest dated rows are `v2:` and `v3:`. The bytes
# are matched as bytes so "byte-identical" means exactly that.
ROW_RE = re.compile(
    rb"^\|\s*[0-9]{4}-[0-9]{2}-[0-9]{2}\s*\|\s*(v[0-9]+(?:\.[0-9]+)?[a-z]*):"
)


class CheckError(Exception):
    """A ref, a tree or the deck could not be read: exit 2, never pass."""


def checkout_root(cwd: Path) -> Path:
    """The checkout that holds `cwd`: the nearest ancestor with a `.git` entry.

    `safe.directory` matches the repository's top-level, not a subdirectory, so
    the trust has to name the directory that holds `.git`.
    """
    cwd = cwd.resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".git").exists():
            return candidate
    return cwd


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Run git in `root`, trusting exactly this checkout and no other.

    CI writes the checkout as the runner's user and reads it as root, so git
    answers `fatal: detected dubious ownership` (128) unless the checkout is
    trusted. The callers here (CI, the tests) run with
    `GIT_CONFIG_GLOBAL=/dev/null`, which drops the global `safe.directory`
    trust the workflow records; the trust therefore rides on the command line,
    scoped to this checkout (`-c safe.directory=<root>`), never `*`.
    """
    return subprocess.run(
        ("git", "-c", f"safe.directory={root}", *args),
        cwd=str(root),
        capture_output=True,
    )


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").strip()


def find_root() -> Path:
    result = run_git(checkout_root(Path.cwd()), "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        raise CheckError("not inside a git checkout: %s" % decode(result.stderr))
    return Path(result.stdout.decode("utf-8", errors="replace").strip())


def resolve_commit(root: Path, ref: str) -> str | None:
    result = run_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if result.returncode != 0:
        return None
    return result.stdout.decode("ascii", errors="replace").strip()


def default_base(root: Path, head: str) -> tuple[str, str]:
    """`git merge-base <head> origin/main`, falling back to `main`."""
    reasons: list[str] = []
    for candidate in ("origin/main", "main"):
        if resolve_commit(root, candidate) is None:
            reasons.append("%s does not resolve" % candidate)
            continue
        result = run_git(root, "merge-base", head, candidate)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.decode("ascii", errors="replace").strip(), candidate
        reasons.append(
            "git merge-base %s %s failed: %s"
            % (head, candidate, decode(result.stderr))
        )
    raise CheckError(
        "no base ref: %s; pass --base <ref>" % "; ".join(reasons)
    )


def read_deck(root: Path, sha: str, role: str, label: str) -> bytes:
    result = run_git(root, "show", f"{sha}:{DECK}")
    if result.returncode != 0:
        raise CheckError(
            "%s tree %s (%s) has no %s: %s"
            % (role, label, sha[:12], DECK, decode(result.stderr))
        )
    return result.stdout


def parse_rows(data: bytes, where: str) -> dict[str, tuple[int, bytes]]:
    """`{token: (line number, row bytes)}` for every dated change-log row."""
    rows: dict[str, tuple[int, bytes]] = {}
    for lineno, raw in enumerate(data.split(b"\n"), 1):
        line = raw[:-1] if raw.endswith(b"\r") else raw
        match = ROW_RE.match(line)
        if not match:
            continue
        token = match.group(1).decode("ascii")
        if token in rows:
            raise CheckError(
                "%s: duplicate dated row token %s on lines %d and %d"
                % (where, token, rows[token][0], lineno)
            )
        rows[token] = (lineno, line)
    if not rows:
        raise CheckError("%s: no dated changelog rows found" % where)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="claims_history_check.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--base",
        help="base ref (default: git merge-base <head> origin/main, else main)",
    )
    parser.add_argument("--head", help="head ref (default: HEAD)")
    args = parser.parse_args(argv)

    try:
        root = find_root()
        head_ref = args.head or "HEAD"
        head_sha = resolve_commit(root, head_ref)
        if head_sha is None:
            raise CheckError("head ref %r does not resolve to a commit" % head_ref)

        if args.base is not None:
            base_label = args.base
            base_sha = resolve_commit(root, base_label)
            if base_sha is None:
                raise CheckError(
                    "base ref %r does not resolve to a commit" % base_label
                )
        else:
            base_sha, base_label = default_base(root, head_sha)

        base_rows = parse_rows(
            read_deck(root, base_sha, "base", base_label),
            "%s at %s" % (DECK, base_label),
        )
        head_rows = parse_rows(
            read_deck(root, head_sha, "head", head_ref),
            "%s at %s" % (DECK, head_ref),
        )
    except CheckError as exc:
        print("claims history check: FAIL: %s" % exc, file=sys.stderr)
        return 2

    problems: list[tuple[int, str]] = []
    for token, (line, row) in base_rows.items():
        if token not in head_rows:
            problems.append(
                (
                    line,
                    "%s:%d %s: dated row deleted (present at %s, absent at head)"
                    % (DECK, line, token, base_label),
                )
            )
            continue
        head_line, head_row = head_rows[token]
        if head_row != row:
            problems.append(
                (
                    head_line,
                    "%s:%d %s: dated row differs from %s"
                    % (DECK, head_line, token, base_label),
                )
            )

    if problems:
        print("claims history check: FAIL", file=sys.stderr)
        for _, message in sorted(problems, key=lambda item: item[0]):
            print(message, file=sys.stderr)
        return 1

    added = sum(1 for token in head_rows if token not in base_rows)
    print(
        "claims history check: OK (%d dated rows identical to %s; %d added)"
        % (len(base_rows), base_label, added)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
