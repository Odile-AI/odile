"""Odile Mobile comps — the design record is reproducible by its generator.

MOBILE.md §10 makes one promise a clone can check: `docs/design/mobile/build.py`
renders the certified comps (`font.css`, `states/*`, `odile-mobile.css`) from
the sources beside it. It held for the comps but not for the overlay — the tpl
fell two review rounds behind the certified asset while every source-text test
stayed green (ODL-1029 tpl drift). These tests run the real generator, from a
throwaway fakeroot at the depth `build.py`'s `ROOT` expects, and compare the
bytes it wrote with the committed record and the tree the installer ships.

Nothing here reaches a network, a tenant or a paid service; `build.py` inlines
the repo's own Cormorant subset from `web/`.
"""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "docs" / "design" / "mobile"
WEB = ROOT / "web"
TREE = ROOT / "deploy" / "image" / "hermes-mini"
DASH = TREE / "dashboard"


class ReproducibleOverlayTests(unittest.TestCase):
    """MOBILE.md §10: `build.py` reproduces the certified overlay byte-for-byte.

    The generator writes the overlay into its own directory, so a source-text
    test cannot see this drift — the tpl fell two review rounds behind the
    certified overlay while every other comp was reproduced exactly. This class
    runs the real generator, from a throwaway fakeroot at the depth `build.py`'s
    `ROOT` expects (`<root>/docs/design/mobile` plus `<root>/web` for the
    Cormorant subset), and compares the bytes it wrote with the committed
    record and the tree the installer ships.
    """

    def generator(self, tpl_text: str) -> tuple[bytes, bytes]:
        """The overlay and font.css `build.py` writes for this tpl, from a clean root."""
        root = Path(tempfile.mkdtemp(prefix="odile-mobile-build-"))
        self.addCleanup(shutil.rmtree, root, True)
        design = root / "docs" / "design" / "mobile"
        design.mkdir(parents=True)
        # ROOT is the fakeroot, so build.py inlines the repo's own subset.
        (root / "web").symlink_to(WEB)
        shutil.copy2(DESIGN / "build.py", design / "build.py")
        (design / "odile-mobile.css.tpl").write_text(tpl_text, encoding="utf-8")
        done = subprocess.run([sys.executable, "build.py"], cwd=design,
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        return ((design / "odile-mobile.css").read_bytes(),
                (design / "font.css").read_bytes())

    def test_the_template_renders_the_certified_overlay(self) -> None:
        overlay, _ = self.generator(
            (DESIGN / "odile-mobile.css.tpl").read_text(encoding="utf-8"))
        certified = (DESIGN / "odile-mobile.css").read_bytes()
        self.assertEqual(
            hashlib.sha256(overlay).hexdigest(), hashlib.sha256(certified).hexdigest(),
            f"build.py renders {len(overlay):,} B; the record is {len(certified):,} B"
            " — the tpl has drifted from the certified overlay (MOBILE.md §10)")

    def test_the_design_record_and_the_shipped_tree_are_one_blob(self) -> None:
        record = (DESIGN / "odile-mobile.css").read_bytes()
        shipped = (DASH / "odile-mobile.css").read_bytes()
        self.assertEqual(hashlib.sha256(record).hexdigest(),
                         hashlib.sha256(shipped).hexdigest(),
                         f"the design record is {len(record):,} B, the tree copy "
                         f"{len(shipped):,} B")

    def test_the_generator_leaves_the_inlined_face_unchanged(self) -> None:
        _, font = self.generator(
            (DESIGN / "odile-mobile.css.tpl").read_text(encoding="utf-8"))
        record = (DESIGN / "font.css").read_bytes()
        self.assertEqual(hashlib.sha256(font).hexdigest(),
                         hashlib.sha256(record).hexdigest(),
                         f"the generated face is {len(font):,} B, the record "
                         f"{len(record):,} B")

    def test_a_mutated_declaration_moves_the_rendered_bytes(self) -> None:
        """The pin is on the rendered overlay: one changed declaration reddens it."""
        tpl = (DESIGN / "odile-mobile.css.tpl").read_text(encoding="utf-8")
        head, _ = self.generator(tpl)
        mutant = tpl.replace("min-height: 52px;", "min-height: 44px;", 1)
        self.assertNotEqual(mutant, tpl,
                            "the tpl no longer carries the drawer row's 52 px")
        moved, _ = self.generator(mutant)
        self.assertNotEqual(hashlib.sha256(moved).hexdigest(),
                            hashlib.sha256(head).hexdigest(),
                            "a changed declaration did not move the overlay")
