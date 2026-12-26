#!/usr/bin/python3
"""Tests for the P1 performance budget gate (ODL-992).

`tools/perf_budget.py` reads the measured snapshot of the tenant-served first
route (`docs/benchmarks/p1-first-route.json`) and exits non-zero when a P1
budget regresses. These tests prove both directions and the pin:

* the committed snapshot passes, and a boundary fixture — every value exactly
  at its limit — passes too (the limits are inclusive `<=`), while one unit
  more on any single budget fails with that budget named and rc 1;
* every budget the tool defines has a breach fixture, so a new budget cannot
  be added without one (the sets are compared, not the count);
* the composer budgets read the median of the run times, not one run;
* a snapshot that is not a pristine first route (clicks, a visible splash, a
  hidden composer) or lacks a measured field is refused as invalid (rc 2),
  never scored;
* the snapshot is pinned to the tenant build it measured: its commit and the
  two Webapp hashes must match `installer/odile_install.py`'s `HERMES_COMMIT`
  and `release/manifest.json`, so a pin move re-measures instead of going
  green on a build the snapshot never measured;
* `make check`, `make check-fast` and the CI workflow run the budget.

Run it alone:

    /usr/bin/python3 -m unittest tests.test_perf_budget -v
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import perf_budget  # noqa: E402

TOOL = ROOT / "tools" / "perf_budget.py"
SNAPSHOT = ROOT / "docs" / "benchmarks" / "p1-first-route.json"
MAKEFILE = ROOT / "Makefile"
WORKFLOW = ROOT / ".github" / "workflows" / "check.yml"


def run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    """The tool as a command, because its exit code is part of the contract."""
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, cwd=ROOT, timeout=60)


def load_snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def set_path(data: dict, path: tuple[str, ...], value: object) -> None:
    current: object = data
    for key in path[:-1]:
        current = current[key]  # type: ignore[index]
    current[path[-1]] = value  # type: ignore[index]


def write_fixture(directory: str, data: dict) -> Path:
    path = Path(directory) / "snapshot.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# The value that pushes each budget one step over its limit. The keys must
# equal the tool's budget keys — `EveryBudgetHasABreachFixture` compares the
# sets, so a budget added to the tool without a fixture here reds the suite.
BREACH: dict[str, tuple[tuple[str, ...], object]] = {
    "first_route_assets": (("first_route", "unique_assets"), 61),
    "first_route_transfer_bytes": (("first_route", "transfer_bytes"), 3_500_001),
    "html_entry_gzip9_bytes": (("html_entry", "gzip9_bytes"), 1_200_001),
    "first_message_prose_highlighter_gzip9_bytes": (
        ("first_message", "prose", "new_highlighter_gzip9_bytes"), 1),
    "first_message_prose_shiki_requests": (
        ("first_message", "prose", "shiki_requests"), 1),
    "first_message_fence_highlighter_gzip9_bytes": (
        ("first_message", "fence", "new_highlighter_gzip9_bytes"), 1_000_001),
    "first_message_reply_max_longtask_ms": (
        ("first_message", "fence", "reply_max_longtask_ms"), 301),
    "composer_warm_4x_p50_ms": (("composer", "warm_4x_cpu", "runs_ms"), [12001, 12002, 12003]),
    "composer_cold_fast3g_p50_ms": (("composer", "cold_fast3g", "runs_ms"), [15501, 15502, 15503]),
}


def budget_keys() -> list[str]:
    return [row.key for row in perf_budget.budgets(load_snapshot())]


class TheCommittedSnapshotPasses(unittest.TestCase):
    def test_the_budget_gate_is_green_on_the_committed_snapshot(self) -> None:
        result = run_tool()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("perf-budget: PASS", result.stdout)
        self.assertNotRegex(result.stdout, r"(?m)^\s+FAIL")
        rows = re.findall(r"(?m)^  ok\s+(\S+)\s", result.stdout)
        self.assertEqual(sorted(rows), sorted(budget_keys()),
                         "the tool did not print one ok row per budget")

    def test_a_boundary_fixture_passes_at_every_limit(self) -> None:
        # Every value exactly at its limit: `<=` is inclusive.
        data = load_snapshot()
        set_path(data, ("first_route", "unique_assets"), 60)
        set_path(data, ("first_route", "transfer_bytes"), 3_500_000)
        set_path(data, ("html_entry", "gzip9_bytes"), 1_200_000)
        set_path(data, ("first_message", "prose", "new_highlighter_gzip9_bytes"), 0)
        set_path(data, ("first_message", "prose", "shiki_requests"), 0)
        set_path(data, ("first_message", "fence", "new_highlighter_gzip9_bytes"), 1_000_000)
        set_path(data, ("first_message", "prose", "reply_max_longtask_ms"), 300)
        set_path(data, ("first_message", "fence", "reply_max_longtask_ms"), 300)
        set_path(data, ("composer", "warm_4x_cpu", "runs_ms"), [11000, 12000, 12000, 11000, 11500])
        set_path(data, ("composer", "cold_fast3g", "runs_ms"), [15000, 15500, 15500])
        with tempfile.TemporaryDirectory() as tmp:
            result = run_tool("--snapshot", str(write_fixture(tmp, data)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"perf-budget: PASS — {len(budget_keys())} budget(s)", result.stdout)


class EveryBudgetHasABreachFixture(unittest.TestCase):
    def test_the_breach_fixture_table_covers_every_budget(self) -> None:
        self.assertEqual(set(BREACH), set(budget_keys()),
                         "a budget has no fail fixture, or the fixture names a budget the tool no longer has")

    def test_each_breach_fixture_fails_with_its_own_row_named(self) -> None:
        total = len(BREACH)
        for key, (path, value) in BREACH.items():
            with self.subTest(budget=key), tempfile.TemporaryDirectory() as tmp:
                data = load_snapshot()
                set_path(data, path, value)
                result = run_tool("--snapshot", str(write_fixture(tmp, data)))
                self.assertEqual(result.returncode, 1, f"{key}: {result.stdout}{result.stderr}")
                self.assertRegex(result.stdout, rf"(?m)^  FAIL\s+{re.escape(key)}\s",
                                 f"{key} is over its limit but the FAIL row does not name it")
                self.assertIn(f"perf-budget: FAIL — 1 of {total} budget(s) over the P1 limit: {key}",
                              result.stdout,
                              "the summary line must name the failing budget and count only it")
                self.assertEqual(result.stdout.count("  FAIL"), 1,
                                 "one breached budget must not fail a second row")


class TheMedianIsWhatTheComposerBudgetsRead(unittest.TestCase):
    def test_the_median_not_one_run_is_scored(self) -> None:
        data = load_snapshot()
        # Warm: one 5000 ms run beside four fast ones — the median (990) is
        # what the row scores, so a single slow run does not red the gate.
        set_path(data, ("composer", "warm_4x_cpu", "runs_ms"), [900, 950, 1000, 990, 5000])
        # Cold: the median (15600) is over the limit while the slowest is 15800,
        # so the FAIL row must print the median, not the maximum.
        set_path(data, ("composer", "cold_fast3g", "runs_ms"), [15100, 15600, 15800])
        with tempfile.TemporaryDirectory() as tmp:
            path = write_fixture(tmp, data)
            result = run_tool("--snapshot", str(path))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertRegex(result.stdout, r"(?m)^  ok\s+composer_warm_4x_p50_ms\s+990\s")
            self.assertRegex(result.stdout, r"(?m)^  FAIL\s+composer_cold_fast3g_p50_ms\s+15600\s",
                             "the cold budget must read the median run (15600), not the slowest (15800)")
            # And with a fast cold median it passes, even though the slowest
            # run is over the limit (4 runs: median = mean(15400, 15400) = 15400).
            set_path(data, ("composer", "cold_fast3g", "runs_ms"), [15000, 15400, 15400, 16000])
            path.write_text(json.dumps(data), encoding="utf-8")
            result = run_tool("--snapshot", str(path))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertRegex(result.stdout, r"(?m)^  ok\s+composer_cold_fast3g_p50_ms\s+15400\s")
            self.assertIn("perf-budget: PASS", result.stdout)


class TheMeasurementStateIsChecked(unittest.TestCase):
    def _refused(self, data: dict, mention: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_tool("--snapshot", str(write_fixture(tmp, data)))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INVALID snapshot", result.stderr)
        self.assertIn(mention, result.stderr)

    def test_clicks_are_not_a_pristine_first_route(self) -> None:
        data = load_snapshot()
        set_path(data, ("first_route", "clicks"), 1)
        self._refused(data, "clicks=1")

    def test_a_visible_splash_is_not_the_odl1071_first_route(self) -> None:
        data = load_snapshot()
        set_path(data, ("first_route", "splash_visible"), True)
        self._refused(data, "splash_visible=True")

    def test_a_hidden_composer_is_not_a_measured_composer(self) -> None:
        data = load_snapshot()
        set_path(data, ("first_route", "composer_visible"), False)
        self._refused(data, "composer_visible=False")

    def test_a_missing_field_is_invalid_not_a_pass(self) -> None:
        data = load_snapshot()
        del data["html_entry"]["gzip9_bytes"]
        self._refused(data, "html_entry.gzip9_bytes")

    def test_an_empty_run_list_is_invalid(self) -> None:
        data = load_snapshot()
        set_path(data, ("composer", "warm_4x_cpu", "runs_ms"), [])
        self._refused(data, "composer.warm_4x_cpu.runs_ms")

    def test_a_missing_snapshot_file_exits_2(self) -> None:
        result = run_tool("--snapshot", str(ROOT / "no-such-snapshot.json"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)


class TheSnapshotIsPinnedToTheTenantBuild(unittest.TestCase):
    def test_the_snapshot_names_the_current_pin_and_manifest_hashes(self) -> None:
        snapshot = load_snapshot()
        installer = (ROOT / "installer" / "odile_install.py").read_text(encoding="utf-8")
        found = re.search(r'^HERMES_COMMIT = "([0-9a-f]{40})"', installer, re.MULTILINE)
        self.assertIsNotNone(found, "installer/odile_install.py carries no HERMES_COMMIT")
        pin = found.group(1)
        manifest = json.loads((ROOT / "release" / "manifest.json").read_text(encoding="utf-8"))
        release = json.loads((ROOT / "release" / "release.json").read_text(encoding="utf-8"))
        message = (
            f"the P1 snapshot (docs/benchmarks/p1-first-route.json) was measured on "
            f"release {snapshot.get('release_id')} at {snapshot.get('hermes_commit')}; the tree is "
            f"release {release.get('release')} at {pin}. A pin move re-measures the first route: "
            "rebuild at the new pin, re-run the probes in docs/evidence/p1-perf-gate.md "
            "(Reproduce), and update the snapshot in the same card."
        )
        self.assertEqual(snapshot["hermes_commit"], pin, message)
        self.assertEqual(snapshot["hermes_commit"], manifest["hermes"]["commit"], message)
        self.assertEqual(snapshot["release_id"], release["release"], message)
        self.assertEqual(snapshot["build"]["source_sha256"],
                         manifest["hermes"]["webapp"]["source_sha256"], message)
        self.assertEqual(snapshot["build"]["plain_output_sha256"],
                         manifest["hermes"]["webapp"]["output_sha256"], message)


class TheBudgetRunsInMakeCheckAndCi(unittest.TestCase):
    def test_make_check_and_check_fast_depend_on_perf_budget(self) -> None:
        text = MAKEFILE.read_text(encoding="utf-8")
        for gate in ("check-fast:", "check-inner:"):
            lines = [line for line in text.splitlines() if line.startswith(gate)]
            self.assertEqual(len(lines), 1, f"the Makefile has no single {gate} rule")
            prerequisites = lines[0].split(":", 1)[1].split()
            self.assertIn("perf-budget", prerequisites, f"{gate} does not run perf-budget")
        rule = text.split("\nperf-budget:", 1)
        self.assertEqual(len(rule), 2, "the Makefile has no perf-budget target")
        self.assertIn("tools/perf_budget.py", rule[1].split("\n\n", 1)[0])

    def test_make_plans_the_budget(self) -> None:
        make = shutil.which("make")
        if make is None:
            self.skipTest("make is not installed")
        result = subprocess.run([make, "--no-print-directory", "-n", "perf-budget"],
                                cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tools/perf_budget.py", result.stdout)

    def test_ci_runs_make_check_and_names_the_budget(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("run: make check", workflow)
        self.assertIn("tools/perf_budget.py", workflow,
                      "the CI workflow does not run the P1 performance budget")


if __name__ == "__main__":
    unittest.main()
