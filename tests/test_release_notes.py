#!/usr/bin/python3
"""The signed release document must name the artifact the cut ships.

t_e23f3288's round-4 cut (`2026.11.19-7`) said `first_visit.py is main's
ODL-579 file, b0cac695...` while the installer shipped `b36cebe8...` — main's
pre-merge copy named in the document that names the cut, next to an
`install.md` §12.6 that named the shipped file, so the two documents cut
together disagreed about the artifact. A note that mentions a file has to name
the bytes this cut carries; naming the other side of a merge is not enough.

    /usr/bin/python3 -m unittest tests.test_release_notes -v
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release" / "release.json"
FIRST_VISIT = ROOT / "installer" / "first_visit.py"


class ReleaseNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = json.loads(RELEASE.read_text(encoding="utf-8"))
        self.notes = self.document["notes"]

    def test_the_notes_name_the_first_visit_file_this_cut_ships(self) -> None:
        shipped = hashlib.sha256(FIRST_VISIT.read_bytes()).hexdigest()[:8]
        if "first_visit.py" not in self.notes:
            self.skipTest("this cut's note does not mention first_visit.py")
        self.assertIn(
            shipped, self.notes,
            "release.json's note mentions first_visit.py but does not name the "
            f"file this cut ships ({shipped}…); the document and the "
            "installer disagree about the artifact",
        )

    def test_the_notes_name_the_artifact_set_the_document_declares(self) -> None:
        """The prose names the bytes the same document's hashes name.

        t_0b7dbcff: the seventh cut of `2026.12.13-1` re-derived the installer
        and manifest digests and re-signed them, but left the sixth cut's prose
        in the document, so the live notes named installer `dddb64db…`
        (1,881,259 bytes) while the document itself — and the site — served
        `5a7478da…` (1,892,013 bytes), and the notes still ended by calling the
        cut committed and not yet live. A signed, live release document has to
        describe the artifact set it declares, so a cut that moves a digest
        must move the sentence that quotes it.

        Every value is read from the document (and from the manifest file it
        names), so the check follows the next cut instead of pinning one.
        """
        declared = (
            ("installer", self.document["artifacts"]["installer"]),
            ("skills", self.document["artifacts"]["skills"]),
            ("manifest", {"sha256": self.document["manifest"]["sha256"],
                          "size": (ROOT / "release" / "manifest.json").stat().st_size}),
        )
        for name, artifact in declared:
            self.assertIn(
                artifact["sha256"], self.notes,
                f"the notes do not name the {name} sha256 this document declares",
            )
            self.assertTrue(
                f"{artifact['size']:,}" in self.notes or str(artifact["size"]) in self.notes,
                f"the notes do not name the {name} size this document declares "
                f"({artifact['size']} bytes)",
            )
        self.assertNotIn(
            "not deployed", self.notes,
            "the notes still describe the cut as not deployed; the site and its "
            "per-release archive serve this document",
        )


if __name__ == "__main__":
    unittest.main()
