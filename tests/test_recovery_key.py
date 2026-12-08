#!/usr/bin/python3
"""The derivation that makes one recovery code open the backup.

The vector in `docs/architecture/ADR-backup.md` §5 and §11 is pinned here, and
reproduced **from scratch** in a subprocess with the standard library only —
not by calling the module — so the pin is to the algorithm and not to a
function that could drift. The test also pins the module's code alphabet and
normalisation to the first-visit page's own constants, because the page mints
and accepts the code and this module derives the key: one code, one grammar.

    /usr/bin/python3 -m unittest tests.test_recovery_key -v
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import recovery_key  # noqa: E402

FIRST_VISIT = ROOT / "installer" / "first_visit.py"


def load_first_visit():
    spec = importlib.util.spec_from_file_location("odile_first_visit_recovery_key",
                                                  FIRST_VISIT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ThePinnedVector(unittest.TestCase):
    """ADR-backup §5: the code the ADR prints and the key it must produce."""

    CODE = "K7QM-3XPA-9RWD-2FHN-5TCB"
    KEY = "7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA"

    def test_the_pinned_code_derives_the_pinned_key(self) -> None:
        self.assertEqual(recovery_key.derive_repo_password(self.CODE), self.KEY)

    def test_the_vector_reproduces_without_this_module(self) -> None:
        """The years-later guard: base32(HMAC-SHA256(label, code)), stdlib only."""
        program = (
            "import base64, hashlib, hmac\n"
            "print(base64.b32encode(hmac.new(b'odile-recovery-v1',\n"
            "      b'K7QM3XPA9RWD2FHN5TCB', hashlib.sha256).digest())\n"
            "      .decode('ascii').rstrip('='))\n"
        )
        done = subprocess.run([sys.executable, "-c", program], capture_output=True,
                              text=True, check=True)
        self.assertEqual(done.stdout.strip(), self.KEY)

    def test_the_label_is_pinned(self) -> None:
        self.assertEqual(recovery_key.KDF_LABEL, b"odile-recovery-v1")

    def test_a_different_code_derives_a_different_key(self) -> None:
        other = recovery_key.derive_repo_password("K7QM-3XPA-9RWD-2FHN-5TCC")
        self.assertNotEqual(other, self.KEY)
        self.assertEqual(other, "ZDG6S2ZQPCPYATG2KFKSRG6Q37743XLIH7XGGPHVWNC2SLZLPEEA")

    def test_the_key_is_not_the_code(self) -> None:
        """Option B — the code as the password — is rejected, and this is why."""
        normalised = recovery_key.normalise_code(self.CODE)
        self.assertNotIn(normalised, self.KEY)
        self.assertNotIn(normalised.lower(), self.KEY.lower())


class Normalisation(unittest.TestCase):
    """A code pasted with dashes, spaces or lower case is the same code."""

    def test_pasted_forms_derive_the_same_key(self) -> None:
        expected = recovery_key.derive_repo_password("K7QM-3XPA-9RWD-2FHN-5TCB")
        for raw in ("k7qm 3xpa 9rwd 2fhn 5tcb", "k7qm3xpa9rwd2fhn5tcb",
                    " K7QM-3XPA-9RWD-2FHN-5TCB\n", "K7QM--3XPA--9RWD--2FHN--5TCB"):
            with self.subTest(raw=raw):
                self.assertEqual(recovery_key.derive_repo_password(raw), expected)

    def test_the_page_and_this_module_share_one_grammar(self) -> None:
        page = load_first_visit()
        self.assertEqual(page.CODE_ALPHABET, recovery_key.CODE_ALPHABET)
        self.assertEqual(page.CODE_GROUPS, recovery_key.CODE_GROUPS)
        self.assertEqual(page.CODE_GROUP_LEN, recovery_key.CODE_GROUP_LEN)
        for raw in ("K7QM-3XPA-9RWD-2FHN-5TCB", "k7qm 3xpa 9rwd 2fhn 5tcb",
                    "ABC", "K7QM-3XPA-9RWD-2FHN-5TC", "K7QM-3XPA-9RWD-2FHN-5TCBB"):
            with self.subTest(raw=raw):
                self.assertEqual(page.normalise_code(raw),
                                 recovery_key.normalise_code(raw))

    def test_looks_like_code_tells_the_two_pastes_apart(self) -> None:
        self.assertTrue(recovery_key.looks_like_code("K7QM-3XPA-9RWD-2FHN-5TCB"))
        self.assertTrue(recovery_key.looks_like_code("k7qm 3xpa 9rwd 2fhn 5tcb"))
        self.assertFalse(recovery_key.looks_like_code("Odile recovery file\n"))
        self.assertFalse(recovery_key.looks_like_code("ABC"))
        self.assertFalse(recovery_key.looks_like_code(""))


class Refusals(unittest.TestCase):
    """A malformed code never reaches restic: it is refused here by name."""

    def test_bad_shapes_are_refused(self) -> None:
        for raw in ("", "   ", "ABC", "K7QM-3XPA-9RWD-2FHN-5TC",
                    "K7QM-3XPA-9RWD-2FHN-5TCBB", "K7QM-3XPA-9RWD-2FHN-5TC1",
                    "K7QM-3XPA-9RWD-2FHN-5TCI", "K7QM-3XPA-9RWD-2FHN-5TCO"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    recovery_key.derive_repo_password(raw)

    def test_every_character_of_the_alphabet_is_accepted(self) -> None:
        code = (recovery_key.CODE_ALPHABET * 2)[:recovery_key.CODE_LENGTH]
        key = recovery_key.derive_repo_password(code)
        self.assertEqual(len(key), 52)


class TheKeyShape(unittest.TestCase):
    """What restic receives: 52 characters, base32, no padding or whitespace."""

    def test_shape(self) -> None:
        key = recovery_key.derive_repo_password("K7QM-3XPA-9RWD-2FHN-5TCB")
        self.assertEqual(len(key), 52)
        self.assertRegex(key, r"^[A-Z2-7]{52}$")
        self.assertEqual(key, key.strip())


if __name__ == "__main__":
    unittest.main()
