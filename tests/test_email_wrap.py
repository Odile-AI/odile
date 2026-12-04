#!/usr/bin/python3
"""The plain-text account emails stay inside BRAND.md §Email's wrap band.

`BRAND.md` §Email sets the band: a prose line is at most 78 characters as
written, and at most 78 once a `{{WINDOW}}` or `{{DEADLINE}}` value is filled —
the longest value is 29 characters.  The template is hard-wrapped, so the file
is the instrument, and the sheet's own block is the same bytes.

The confirmation is the one account email with no footer and no machine
sentence (ODL-1003, 4 December 2026): its bytes are the sheet's §Confirmation
block exactly, and the tests here hold that cut against a quiet re-widening.

    /usr/bin/python3 -m unittest tests.test_email_wrap -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from odilectl import health  # noqa: E402

LIMIT = 78
WINDOW = "2026-12-01T03:10:00Z"
DEADLINE = "2026-12-15T03:10:00Z"
WINDOW_TEXT = "03:10 UTC on 1 December 2026"


def longest_line(text: str) -> int:
    return max((len(line) for line in text.splitlines()), default=0)


def fenced_block(sheet: str, heading: str) -> str:
    """The first ```text block after `heading`, byte for byte."""
    start = sheet.index(heading)
    fence = sheet.index("```", start)
    body_start = sheet.index("\n", fence) + 1
    body_end = sheet.index("```", body_start)
    return sheet[body_start:body_end]


def template_bytes(name: str) -> bytes:
    return (ROOT / "templates" / "emails" / name).read_bytes()


class WrapBandTest(unittest.TestCase):
    def test_the_booking_receipt_fits_the_band_on_both_rendered_faces(self) -> None:
        written = template_bytes("upgrade-booked.txt").decode("utf-8")
        self.assertLessEqual(longest_line(written), LIMIT, "template as written")
        for label, body in (
            ("with the deadline", health.render_upgrade_body(WINDOW, DEADLINE)),
            ("without the deadline", health.render_upgrade_body(WINDOW)),
        ):
            self.assertLessEqual(longest_line(body), LIMIT, label)

    def test_the_receipt_never_splits_the_rendered_date(self) -> None:
        body = health.render_upgrade_body(WINDOW, DEADLINE)
        self.assertTrue(
            any(WINDOW_TEXT in line for line in body.splitlines()),
            body,
        )

    def test_a_bullets_wrapped_continuation_reads_as_one_item(self) -> None:
        # A continuation line must not open a new sentence at column 0: in the
        # plain-text receipt it would read as an unmarked fourth item.
        lines = template_bytes("upgrade-booked.txt").decode("utf-8").splitlines()
        start = lines.index("What happens") + 1
        block = []
        for line in lines[start:]:
            if not line:
                break
            block.append(line)
        self.assertEqual(len([line for line in block if line.startswith("- ")]), 3)
        continuations = [line for line in block if not line.startswith("- ")]
        self.assertTrue(continuations, block)
        for line in continuations:
            self.assertTrue(line[:1].islower(), f"continuation starts a sentence: {line!r}")

    def test_the_invitation_fits_the_band(self) -> None:
        written = template_bytes("invite.txt").decode("utf-8")
        self.assertLessEqual(longest_line(written), LIMIT, "invite.txt")
        self.assertIn("Use the email address this invitation reached.", written)
        self.assertNotIn("Use the address this email reached.", written)

    def test_the_sheets_blocks_are_their_templates(self) -> None:
        sheet = (ROOT / "BRAND.md").read_text(encoding="utf-8")
        for heading, name in (
            ("### Invitation (`invite.txt`)", "invite.txt"),
            ("### Confirmation (`confirm.txt`)", "confirm.txt"),
            ("### Ready (`ready.txt`)", "ready.txt"),
            ("### Upgrade booking (`upgrade-booked.txt`)", "upgrade-booked.txt"),
        ):
            self.assertEqual(
                fenced_block(sheet, heading).encode("utf-8"),
                template_bytes(name),
                heading,
            )

    def test_the_confirmation_is_the_link_and_the_ignore_sentence_only(self) -> None:
        """ODL-1003's cut: no machine sentence, no footer, no new sentence.

        Savio's 4 December dogfood finding: the confirmation mail carries the
        link and ``If you did not register, ignore this message.`` and nothing
        about the machine or money. The landing after the click carries the
        state, so the mail does not describe it.
        """
        written = template_bytes("confirm.txt").decode("utf-8")
        # Savio's 2026-12-04 vocabulary (Product Lead, t_586bb3f5): the
        # mailbox is "email"; the subject keeps the full "email address".
        self.assertIn("Open this link to confirm your email:", written)
        self.assertNotIn("confirm your address", written)
        self.assertIn("{{CONFIRM}}", written)
        self.assertIn("If you did not register, ignore this message.", written)
        self.assertNotIn("machine is built", written)
        self.assertNotIn("starts itself", written)
        self.assertNotIn("Odile pays", written)
        self.assertNotIn("Private alpha", written)
        self.assertLessEqual(longest_line(written), LIMIT, "confirm.txt")

    def test_the_invitation_and_ready_keep_the_alpha_footer(self) -> None:
        footer = ("Private alpha · Odile pays for the machine and the inference "
                  "· no price")
        for name in ("invite.txt", "ready.txt"):
            with self.subTest(template=name):
                written = template_bytes(name).decode("utf-8")
                self.assertIn(footer, written)
                self.assertLessEqual(longest_line(written), LIMIT, name)


if __name__ == "__main__":
    unittest.main()
