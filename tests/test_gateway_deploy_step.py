#!/usr/bin/python3
"""ADR-008 §6's deploy step after the patch artifacts retired (`t_62997dfb`).

The three artifacts no longer apply or reverse on the live checkout (3 of 3) because their
behaviour is in the checkout's own commits on `odile/v1.0.0` (`b83ebb22834`, `fc41600a53d`).
`apply-patches.sh` stays as the deploy step, and over an empty `patches/` it is a no-op that
prints `no patches` and exits 0. A stale patch added back would exit 1 and red this module, which
is the point: the deploy path and the tree agree.

The script itself may disappear — the pin card (`t_6e5d4367`) deletes it — so the script tests
skip when it is absent; the retirement assertion holds either way.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "hermes-gateway"
APPLY_TOOL = DEPLOY / "apply-patches.sh"
CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))

#: Retired 11 December 2026 (`t_62997dfb`); their behaviour is at HEAD (ADR-011 §3.4.5).
RETIRED = (
    "0001-supervised-takeover.patch",
    "0002-drain-and-reclaim.patch",
    "0003-cron-resume-after-restart.patch",
)


def clean_env(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(overrides)
    return env


class RetiredArtifactTests(unittest.TestCase):
    def test_the_three_patch_artifacts_stay_retired(self) -> None:
        for name in RETIRED:
            self.assertFalse(
                (DEPLOY / "patches" / name).exists(),
                f"{name} is back beside the commit that carries its behaviour; the retired copy "
                f"had rotted and the checkout is the pin now (ADR-011 §3.4.5)",
            )


@unittest.skipUnless(APPLY_TOOL.is_file(), "apply-patches.sh is retired by t_6e5d4367")
class DeployStepTests(unittest.TestCase):
    def test_an_empty_patches_directory_is_a_no_op(self) -> None:
        with tempfile.TemporaryDirectory(prefix="odile-deploy-step-") as tmp:
            checkout = Path(tmp) / "checkout"
            checkout.mkdir()
            done = subprocess.run(
                [str(APPLY_TOOL), "--checkout", str(checkout), "--dry-run"],
                capture_output=True, text=True, timeout=120, env=clean_env(),
            )
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            self.assertIn("no patches", done.stdout)

    def test_the_live_checkout_is_green(self) -> None:
        if not (CHECKOUT / "cron" / "jobs.py").is_file():
            self.skipTest("needs a Hermes checkout")
        done = subprocess.run(
            [str(APPLY_TOOL), "--checkout", str(CHECKOUT), "--dry-run"],
            capture_output=True, text=True, timeout=120, env=clean_env(),
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertNotIn("FAILED", done.stdout)


if __name__ == "__main__":
    unittest.main()
