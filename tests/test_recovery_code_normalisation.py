#!/usr/bin/python3
"""The recovery code's normalisation is one property, in three places.

ODL-926: the first-visit page prints a code in groups and the machine hashes
its upper-case letters and digits only, so HQ's /forgot must read the same
value from a pasted code.  The behaviour is a pure function and a
one-expression regex, which makes it a good subject for a property test: the
example suite proves the pasted form once, while the property pins the
alphabet, idempotence and byte-equality with the guest's own implementation
for every input the corpus can reach.

The corpus is deterministic (`random.Random(20261205)`) and standard library
only, so a failure names its input and a rerun reproduces it.

    /usr/bin/python3 -m unittest tests.test_recovery_code_normalisation -v
"""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from installer import first_visit  # noqa: E402

# The recovery-code alphabet: A-Z without I and O look-alikes removed by the
# code generator, and no 0 or 1 (installer/first_visit.py:CODE_ALPHABET).
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ23456789"
# A hostile alphabet: both cases, the two excluded digits, separators, the
# characters a copy-paste can add, a NUL, and non-ASCII whose .upper() may
# expand or fall outside A-Z.
FUZZ_ALPHABET = "aAbBzZ0192-3456789 _-.<>/\\\t\n\x00éÉΩ中ß"


def reference(raw) -> str:
    """The spec as a filter, independent of the regex under test."""
    text = (raw or "").upper()
    return "".join(char for char in text if char in ALPHABET)


def corpus(count: int = 20000):
    """The edge cases first, then a seeded random stream."""
    for raw in (None, "", "0", "1", "9", "A", "Z", "a", "z",
                "0011", "-", " ", "ABCD-EFGH-2345",
                "m3xk-9pvt 2qwr 7hcl 5bsd", "M3XK9PVT2QWR7HCL5BSD",
                "\x00", "é", "É", "Ω", "中", "ß", "<>", "{}"):
        yield raw
    rng = random.Random(20261205)
    for _ in range(count):
        length = rng.randrange(0, 65)
        yield "".join(rng.choice(FUZZ_ALPHABET) for _ in range(length))


class RecoveryCodeNormalisationTests(unittest.TestCase):
    """The property, not an example: every input maps through one filter."""

    def test_the_pinned_table_names_the_excluded_characters(self):
        table = {
            "ABCD-EFGH-2345": "ABCDEFGH2345",
            "m3xk-9pvt 2qwr 7hcl 5bsd": "M3XK9PVT2QWR7HCL5BSD",
            "0011": "",
            "": "",
            None: "",
        }
        for raw, expected in table.items():
            with self.subTest(raw=raw):
                self.assertEqual(app.normalise_recovery_code(raw), expected)

    def test_every_corpus_input_is_the_reference_filter(self):
        for raw in corpus():
            expected = reference(raw)
            got = app.normalise_recovery_code(raw)
            where = "input %r" % (raw,)
            self.assertEqual(got, expected, where)
            self.assertLessEqual(set(got), set(ALPHABET), where)
            self.assertEqual(app.normalise_recovery_code(got), got,
                             where + " is not idempotent")
            if isinstance(raw, str):
                # The guest's own function is the second implementation; the
                # account reset and the machine must read one value (ODL-926).
                self.assertEqual(got, first_visit.normalise_code(raw), where)


if __name__ == "__main__":
    unittest.main()
