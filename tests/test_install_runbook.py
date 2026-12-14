#!/usr/bin/python3
"""`docs/runbooks/install.md` §6.1's pin transcript is measured at this tree.

The block's own sentence says its excerpt "is measured at this tree's head" and
"must be re-cut whenever `installer/odile_install.py` is re-signed" — and until
this module nothing enforced it. The block is not in `app.VERIFIER_BUNDLE_FILES`,
so no gate ever compared the printed digest with the file. On ODL-1051 it drifted
twice inside one card: the round-4 head still printed the superseded installer
hash after the cut had moved it, and a review round had to reject on it.

The transcript is the only thing asserted. The prose around it legitimately
quotes superseded hashes — it is the change history — so a whole-file grep for a
digest would either pin the wrong bytes or forbid history. The fence is located
by its own first line, not by a line number, so the block can move in the
document without reding this module.

The digests are read with `hashlib` from the two files. The installer is not
run: several of its paths need root, and the property under test is the document
against the tree, not the installer's own behaviour (`--self-test` and
`tests/test_manifest.py` cover that).

    /usr/bin/python3 -m unittest tests.test_install_runbook -v
"""

from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "runbooks" / "install.md"

#: The fence's own first line. It is the locator: the fence that starts here is
#: §6.1's `sha256sum` transcript, wherever in the document it sits.
SUM_COMMAND = "$ sha256sum installer/odile_install.py scripts/backup.py"

#: The fence's `--manifest` line. Its presence is asserted on its own so that a
#: future edit cannot delete the excerpt to make the digest comparison pass.
MANIFEST_COMMAND = "$ ./installer/odile_install.py --manifest"

#: `(path in the tree, key in the manifest excerpt)`, in the fence's order.
PINNED = (
    ("installer/odile_install.py", "installer_sha256"),
    ("scripts/backup.py", "backup_sha256"),
)


def digest(relative: str) -> str:
    """The SHA-256 of a tracked file, as `sha256sum` would print it."""
    return hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()


def fence_starting_at(text: str, anchor: str) -> list[str]:
    """The lines of the fenced block whose first body line is `anchor`.

    The block is found structurally, in two steps that each fail loudly: the
    anchor appears exactly once in the document, and exactly one line above it
    is the opening fence. A fixed line number would red on any prose edit
    above; an unanchored search would happily read a different block.
    """
    lines = text.splitlines()
    hits = [index for index, line in enumerate(lines) if line == anchor]
    if len(hits) != 1:
        raise AssertionError(
            f"{len(hits)} line(s) of {RUNBOOK.name} equal {anchor!r}; "
            "the pin transcript must be the only one"
        )
    first = hits[0]
    if first == 0 or not lines[first - 1].startswith("```sh"):
        raise AssertionError(
            f"{anchor!r} is not the first line of a ```sh fence "
            f"(the line above is {lines[first - 1]!r})"
        )
    body: list[str] = []
    for line in lines[first:]:
        if line.startswith("```"):
            return body
        body.append(line)
    raise AssertionError(f"the fence starting at {anchor!r} never closes")


class PinTranscriptTest(unittest.TestCase):
    """§6.1's transcript, against the tree it claims to be measured at."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fence = fence_starting_at(
            RUNBOOK.read_text(encoding="utf-8"), SUM_COMMAND
        )

    def test_the_sha256sum_lines_are_the_trees_own_digests(self) -> None:
        for offset, (relative, _key) in enumerate(PINNED, start=1):
            expected = f"{digest(relative)}  {relative}"
            self.assertGreater(
                len(self.fence),
                offset,
                f"the fence ends before the {relative} line",
            )
            self.assertEqual(
                self.fence[offset],
                expected,
                f"§6.1's transcript prints a superseded digest for {relative}; "
                f"re-cut the fence from this tree's `{SUM_COMMAND[2:]}`",
            )

    def test_the_manifest_excerpt_names_the_same_two_digests(self) -> None:
        for relative, key in PINNED:
            pattern = re.compile(r'^\s*"%s": "([0-9a-f]{64})",$' % re.escape(key))
            found = [line for line in self.fence if pattern.match(line)]
            self.assertEqual(
                len(found),
                1,
                f"the fence carries {len(found)} {key!r} line(s), expected one",
            )
            self.assertIn(
                digest(relative),
                found[0],
                f"§6.1's `--manifest` excerpt disagrees with {relative} in this tree",
            )

    def test_the_fence_still_carries_the_manifest_command(self) -> None:
        self.assertIn(
            MANIFEST_COMMAND,
            self.fence,
            "§6.1's fence must still show the `--manifest` command it quotes",
        )


if __name__ == "__main__":
    unittest.main()
