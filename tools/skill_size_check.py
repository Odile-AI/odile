#!/usr/bin/python3
"""Skill size check — every seat's SKILL.md under the 90,000-character budget.

`skill_manage` refuses an edit once a SKILL.md passes 100,000 characters, and
the cap is discovered only when an edit is refused. t_c384adf0 (2026-12-03)
could not patch the verifier's `sdlc-review` SKILL.md until the pitfall log was
re-cut into `references/` (100,601 -> 17,138 characters); nothing measured the
next file, so a seat could lose a session mid-card.

This check is that measurement, one budget below the cap. It reads the default
store and every profile store on this host — /root/.hermes/skills and every
/root/.hermes/profiles/*/skills — and counts the characters of every SKILL.md
it finds. A file over the budget is named with its profile and path, so it can
be re-cut into `references/` before the cap refuses the next edit.

A store that does not exist is skipped by path, never counted as clean; the
live stores are HQ-only, so a checkout without them prints the skip.

Usage:
    ./tools/skill_size_check.py                  # every store this host has
    ./tools/skill_size_check.py PATH [PATH ...]  # only the trees named (fixtures)

Exit codes: 0 clean or nothing to check, 1 a SKILL.md is over the budget,
2 a skill file exists but cannot be read.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERMES_HOME = Path("/root/.hermes")
# `skill_manage` refuses above 100,000 characters; 90,000 leaves room to re-cut
# a file into `references/` before the next edit is refused.
BUDGET = 90_000
CAP = 100_000

EM_DASH = "\u2014"


def default_trees() -> list[Path]:
    """The default skill tree plus every profile tree, in a stable order."""
    return [HERMES_HOME / "skills", *sorted(HERMES_HOME.glob("profiles/*/skills"))]


def profile_name(tree: Path) -> str:
    """The seat a skill tree belongs to, by the tree's own layout.

    `/root/.hermes/skills` is the default profile; a tree under
    `/root/.hermes/profiles/<name>/skills/` is `<name>`. A fixture may copy that
    layout, so the label comes from the path rather than a hardcoded map.
    """
    owner = tree.parent
    if owner.name == ".hermes":
        return "default"
    return owner.name


def skill_files(tree: Path) -> list[Path]:
    """Every SKILL.md in one tree, in a stable order."""
    return sorted(path for path in tree.rglob("SKILL.md") if path.is_file())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            f"Fail when a SKILL.md is over {BUDGET:,} characters, before the "
            f"{CAP:,}-character skill_manage cap refuses an edit."
        )
    )
    parser.add_argument(
        "trees",
        nargs="*",
        type=Path,
        help="skill tree paths; default: /root/.hermes and every profile",
    )
    args = parser.parse_args(argv)

    trees = args.trees or default_trees()

    checked = 0
    skipped = 0
    findings: list[str] = []
    largest = 0
    largest_path: Path | None = None
    for tree in trees:
        if not tree.is_dir():
            print(f"SKIP {tree} {EM_DASH} no skill tree")
            skipped += 1
            continue
        profile = profile_name(tree)
        for path in skill_files(tree):
            try:
                chars = len(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError) as exc:
                print(f"ERROR {path}: {exc}", file=sys.stderr)
                return 2
            checked += 1
            if chars > largest:
                largest, largest_path = chars, path
            if chars > BUDGET:
                findings.append(f"{profile} {chars} {path}")

    for line in findings:
        print(line)

    if checked == 0 and skipped:
        print(f"no skills checked ({skipped} skipped)")
        return 0

    if largest_path is None:
        print("0 skills, largest 0 (none)")
    else:
        print(f"{checked} skills, largest {largest} {largest_path}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
