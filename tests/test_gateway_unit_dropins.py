#!/usr/bin/python3
"""The unit that owns the host gateway must adopt it, and must not restart-loop.

Measured 2026-11-25 (ODL-355): a gateway launched from a console TTY owned the
host; when `hermes-gateway.service` started, `gateway run` without `--replace`
**attached** to that owner, printed "nothing to start" and exited 0. The unit's
`Restart=always` read the clean exit as "bring me back" and logged 135
`Scheduled restart job` rows in 21 minutes; when the ad-hoc owner was then
killed, the 03:00 pulse run was recorded `interrupted`.

These two drop-ins are the host-level half of the fix, and they are text, so a
future edit can silently undo them. The test pins the two properties that matter
and leaves the unit's own directives (exit 75/78) where they are:

* `restart.conf` sets `Restart=on-failure` and does not set a restart contract
  that would override `RestartForceExitStatus=75` / `RestartPreventExitStatus=78`
  from the base unit;
* `adopt.conf` resets `ExecStart=` before adding `--replace`, and names the
  launcher `hermes` publishes (`.hermes/bin/hermes`), not a versioned venv path
  that an update moves.

The drop-ins are installed by hand (the unit is Hermes-managed and rewritten by
updates); `docs/ops/OPERATING.md` §“One gateway — the unit owns it” is the
install and check procedure this test guards.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DROPINS = ROOT / "deploy" / "hermes-gateway"


def directives(name: str) -> list[str]:
    """The non-comment lines of a drop-in, in order."""
    text = (DROPINS / name).read_text(encoding="utf-8")
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


class RestartContractTests(unittest.TestCase):
    def test_a_clean_exit_parks_instead_of_restarting(self) -> None:
        lines = directives("restart.conf")
        self.assertIn("Restart=on-failure", lines)
        self.assertNotIn("Restart=always", lines)

    def test_the_exit_75_and_78_contract_stays_with_the_base_unit(self) -> None:
        # A drop-in that set either would replace the base unit's value silently:
        # 75 is the drain-aware relaunch, 78 the permanent configuration refusal.
        lines = directives("restart.conf")
        self.assertFalse(
            [line for line in lines if line.startswith("RestartForceExitStatus=")]
        )
        self.assertFalse(
            [line for line in lines if line.startswith("RestartPreventExitStatus=")]
        )


class AdoptContractTests(unittest.TestCase):
    def test_execstart_is_reset_before_the_replace_line(self) -> None:
        lines = directives("adopt.conf")
        self.assertEqual(lines[:2], ["[Service]", "ExecStart="], lines)
        starts = [line for line in lines if line.startswith("ExecStart=")]
        self.assertEqual(len(starts), 2, starts)
        self.assertTrue(starts[1].endswith("gateway run --replace"), starts[1])

    def test_the_adopt_line_uses_the_published_launcher(self) -> None:
        starts = [line for line in directives("adopt.conf") if line.startswith("ExecStart=")]
        line = starts[-1]
        self.assertIn("/.hermes/bin/hermes", line)
        # A versioned interpreter path moves on every managed update; the
        # launcher beside the checkout is the one Hermes publishes and refreshes.
        self.assertNotIn("/tools/python-", line)
        self.assertNotIn("/installs/", line)


if __name__ == "__main__":
    unittest.main()
