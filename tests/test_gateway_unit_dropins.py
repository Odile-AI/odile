#!/usr/bin/python3
"""The unit that owns the host gateway must not restart-loop, and must stay the
command `hermes gateway ensure` can verify.

Measured 2026-11-25 (ODL-355): a gateway launched from a console TTY owned the
host; when `hermes-gateway.service` started, `gateway run` without `--replace`
**attached** to that owner, printed "nothing to start" and exited 0. The unit's
`Restart=always` read the clean exit as "bring me back" and logged 135
`Scheduled restart job` rows in 21 minutes; when the ad-hoc owner was then
killed, the 03:00 pulse run was recorded `interrupted`.

`restart.conf` is the host-level half of the fix, and it is text, so a future
edit can silently undo it. The test pins the restart contract and the property
that keeps the unit startable:

* `restart.conf` sets `Restart=on-failure` and does not set a restart contract
  that would override `RestartForceExitStatus=75` / `RestartPreventExitStatus=78`
  from the base unit;
* no drop-in overrides `ExecStart` or adds an identity-changing directive.
  Hermes' service-identity check (`hermes_cli/gateway_runtime_service_identity.py
  ::verify_gateway_argv`) accepts `gateway run` plus only `--quiet` and
  `--external-supervisor`; anything else — `--replace` included — makes
  `hermes gateway ensure` exit 7 `service_identity_unverified` whenever the
  gateway is not already answering, so the CLI cannot start the unit. Measured
  in drill A on 2026-11-25: an `ExecStart=... gateway run --replace` drop-in
  produced exactly that refusal. The base unit Hermes generates is already
  `gateway run`; drop-ins must leave it alone.

The drop-ins are installed by hand (the unit is Hermes-managed and rewritten by
updates); `docs/ops/OPERATING.md` §“One gateway — the unit owns it” is the
install and check procedure this test guards.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DROPINS = ROOT / "deploy" / "hermes-gateway"

# `systemctl show` properties Hermes' verifier refuses when a drop-in sets them:
# they can change the execution identity, environment or namespace at start.
IDENTITY_DIRECTIVES = (
    "ExecStartPre=",
    "ExecCondition=",
    "DynamicUser=",
    "EnvironmentFiles=",
    "PAMName=",
    "RootDirectory=",
    "RootImage=",
    "User=",
)


def directives(name: str) -> list[str]:
    """The non-comment lines of a drop-in, in order."""
    text = (DROPINS / name).read_text(encoding="utf-8")
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def all_directives() -> list[tuple[str, str]]:
    return [
        (path.name, line)
        for path in sorted(DROPINS.glob("*.conf"))
        for line in directives(path.name)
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


class ServiceIdentityTests(unittest.TestCase):
    def test_no_drop_in_overrides_the_execstart(self) -> None:
        overrides = [
            f"{name}: {line}"
            for name, line in all_directives()
            if line.startswith("ExecStart=")
        ]
        self.assertEqual([], overrides, overrides)

    def test_no_drop_in_sets_an_identity_changing_directive(self) -> None:
        changing = [
            f"{name}: {line}"
            for name, line in all_directives()
            if line.startswith(IDENTITY_DIRECTIVES)
        ]
        self.assertEqual([], changing, changing)

    def test_no_drop_in_passes_replace(self) -> None:
        # `--replace` is the flag that broke `hermes gateway ensure`; the unit
        # takes the host by starting against an empty host, not by adopting one.
        replace = [
            f"{name}: {line}"
            for name, line in all_directives()
            if "--replace" in line
        ]
        self.assertEqual([], replace, replace)


if __name__ == "__main__":
    unittest.main()
