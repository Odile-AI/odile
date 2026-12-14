#!/usr/bin/python3
"""The gate suite runs as lanes, and the lanes are still the suite.

`make test-unit` used to be one `unittest discover` process. On this box that
was the whole wall of a `make check` hold — one hold did not fit under the
900 s queue cap most callers have — so `tools/check_shard.py` runs one
`unittest discover -p <module>.py` child per module, N lanes at a time, inside
that same single host-lock hold.

These tests pin what makes that safe, on two one-test modules, never the real
suite:

- the plan is `unittest`'s own discovery set, once per module, heavy-first and
  identical run to run;
- a child that skips nothing prints bare `OK`, and that is a pass — the first
  aggregator required `OK (...)` and reported every no-skip module as failed
  (2026-12-14);
- a failing child exits 1 and the failing module is named, with its output;
- a lane that raises on its own scratch records a failed row instead of losing
  the module it had already popped, and an empty plan is a failure — a shrunken
  suite that still prints `OK` is the one result this runner exists to prevent
  (2026-12-14 review);
- the aggregate's `skipped=N` is the children's sum, not a constant;
- each lane gets its own scratch directory under the gate's scratch root, so
  two lanes' fixtures cannot share a `TMPDIR`;
- the child command is exactly the command the Makefile hands in, with only
  `-p <module>.py` appended, so `-E -m unittest` stays in the plan
  (`tests/test_makefile_gate.py::test_the_suite_runs_isolated`).

The plan lists `tests/test*.py` one level deep, verbatim (it is the file the
2026-12-14 probe ran). `test_no_test_module_lives_in_a_subdirectory` is the
tripwire: `unittest discover` recurses, so the day a module moves under
`tests/<pkg>/`, that test goes red and the listing has to widen with it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "tools" / "check_shard.py"
PYTHON = sys.executable

PASSING = """\
import unittest


class Tests(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)
"""

FAILING = """\
import unittest


class Tests(unittest.TestCase):
    def test_ok(self):
        pass

    def test_broken(self):
        self.fail("fixture failure")
"""

# One real test and one skipped one, so the child's own tail is
# `OK (skipped=1)`: the aggregate's figure has to be the children's sum.
SKIPPING = """\
import unittest


class Tests(unittest.TestCase):
    def test_runs(self):
        pass

    @unittest.skip("fixture skip")
    def test_skipped(self):
        pass
"""

# Writes the scratch it was handed and lingers long enough for the second lane
# to take the other module, so both lanes are used in one run.
RECORDING = """\
import json
import os
import time
import unittest


class Recorder(unittest.TestCase):
    def test_records_its_scratch(self):
        time.sleep(0.6)
        with open(os.path.join(os.environ["RECORD_DIR"], "%s.json"), "w") as handle:
            json.dump({
                "lane": os.environ.get("ODILE_SHARD_LANE"),
                "tmpdir": os.environ.get("TMPDIR"),
                "tmp": os.environ.get("TMP"),
                "temp": os.environ.get("TEMP"),
            }, handle)
"""

# A stand-in for the interpreter: records its own argv and answers like a
# unittest child that ran nothing, so the only thing measured is the command.
RECORDER = """\
import json
import os
import sys

with open(os.environ["RECORD_ARGV"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(sys.argv) + "\\n")
print("Ran 0 tests in 0.001s")
print("OK")
"""

# unittest's own discovery is the oracle for the plan; a separate process keeps
# the fixture modules out of this suite's `sys.modules`.
ORACLE = """\
import json
import sys
import unittest


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


suite = unittest.defaultTestLoader.discover(sys.argv[1])
names = sorted({case.id().split(".")[0] for case in flatten(suite)})
print(json.dumps(names))
"""


def write_module(directory: Path, name: str, body: str) -> None:
    (directory / f"{name}.py").write_text(textwrap.dedent(body), encoding="utf-8")


class ShardFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="odile-shard-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.tests = self.root / "tests"
        self.tests.mkdir()
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()

    def run_runner(self, args: list[str], env: dict[str, str] | None = None,
                   script: Path = RUNNER) -> subprocess.CompletedProcess:
        merged = dict(os.environ)
        for name in ("SHARDS", "ODILE_GATE_TMPDIR", "ODILE_SHARD_LANE",
                     "ODILE_SHARD_TIMINGS", "ODILE_CHECK_LOCK",
                     "TMPDIR", "TMP", "TEMP"):
            merged.pop(name, None)
        if env:
            merged.update(env)
        return subprocess.run([PYTHON, "-E", str(script)] + args, cwd=ROOT,
                              env=merged, capture_output=True, text=True,
                              timeout=120)

    def discover_command(self) -> list[str]:
        return [PYTHON, "-E", "-m", "unittest", "discover", "-s", str(self.tests), "-v"]

    def plan(self) -> list[str]:
        result = self.run_runner(["--plan-only", "--tests", str(self.tests)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)["order"]

    def test_the_plan_is_unittest_discoverys_set_once_each_and_deterministic(self) -> None:
        for name in ("test_alpha", "test_beta", "test_gamma", "test_sealed_image"):
            write_module(self.tests, name, PASSING)
        first = self.plan()
        self.assertEqual(first, self.plan(), "the plan is not deterministic")
        self.assertEqual(len(first), len(set(first)), "a module is planned twice")
        oracle = subprocess.run([PYTHON, "-E", "-c", ORACLE, str(self.tests)],
                                cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(oracle.returncode, 0, oracle.stdout + oracle.stderr)
        self.assertEqual(set(first), set(json.loads(oracle.stdout)),
                         "the plan is not the set unittest discover imports")
        self.assertEqual(first[0], "test_sealed_image",
                         "a heavy module is not planned first")

    def test_the_plan_lists_the_repositorys_modules_exactly_once(self) -> None:
        result = self.run_runner(["--plan-only"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        plan = json.loads(result.stdout)["order"]
        expected = sorted(path.name[: -len(".py")]
                          for path in (ROOT / "tests").glob("test*.py"))
        self.assertEqual(sorted(plan), expected,
                         "the plan and tests/test*.py disagree")
        self.assertEqual(len(plan), len(set(plan)), "a module is planned twice")

    def test_no_test_module_lives_in_a_subdirectory(self) -> None:
        tests = ROOT / "tests"
        flat = sorted(path.relative_to(tests) for path in tests.glob("test*.py"))
        nested = sorted(path.relative_to(tests) for path in tests.rglob("test*.py"))
        self.assertEqual(
            flat, nested,
            "a test module under a tests/ subdirectory would be dropped by "
            "tools/check_shard.py: tighten its listing to rglob (and the plan "
            "oracle in this file) in the same change",
        )

    def test_a_child_that_skips_nothing_is_a_pass(self) -> None:
        write_module(self.tests, "test_pass", PASSING)
        result = self.run_runner(
            ["--shards", "1", "--tests", str(self.tests), "--"] + self.discover_command())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Ran 1 test", result.stdout,
                      "the aggregate line does not count the child's tests")
        self.assertNotIn("FAILED", result.stdout,
                         "a child that printed bare OK was reported as failed")

    def test_a_failing_child_exits_one_and_names_the_module(self) -> None:
        write_module(self.tests, "test_broken", FAILING)
        result = self.run_runner(
            ["--shards", "1", "--tests", str(self.tests), "--"] + self.discover_command())
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAILED (modules=test_broken)", result.stdout,
                      "the failure does not name the module")
        self.assertIn("fixture failure", result.stdout,
                      "the failing child's own output is not printed")

    def test_the_aggregate_carries_the_childrens_skips(self) -> None:
        write_module(self.tests, "test_plain", PASSING)
        write_module(self.tests, "test_skipping", SKIPPING)
        result = self.run_runner(
            ["--shards", "1", "--tests", str(self.tests), "--"] + self.discover_command())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Ran 3 tests", result.stdout,
                      "the aggregate does not count the children's tests")
        self.assertIn("OK (skipped=1)", result.stdout,
                      "the aggregate's skip figure is not the children's sum")

    def test_a_lane_that_cannot_make_its_scratch_fails_the_gate(self) -> None:
        planned = ["test_a", "test_b", "test_c", "test_d"]
        for name in planned:
            write_module(self.tests, name, PASSING)
        # A file where lane 1 wants its directory: its every `mkdir` raises
        # after the module has already been popped from the queue.
        (self.scratch / "shard-1").write_text("not a directory", encoding="utf-8")
        result = self.run_runner(
            ["--shards", "2", "--tests", str(self.tests), "--"] + self.discover_command(),
            env={"TMPDIR": str(self.scratch)})
        self.assertEqual(result.returncode, 1,
                         "a lane that died on its own scratch left the gate green\n"
                         + result.stdout + result.stderr)
        rows = re.findall(r"^--- lane \d+ (test_\w+)  ", result.stdout, re.MULTILINE)
        self.assertEqual(sorted(rows), planned,
                         "a module the lane popped produced no row, or a row twice")
        self.assertNotIn("OK (skipped=", result.stdout,
                         "the aggregate printed OK with a module lost")
        self.assertRegex(result.stdout, r"(?m)^FAILED \(modules=.*test_",
                         "the aggregate does not name the lost module")
        self.assertIn("FileExistsError", result.stdout,
                      "the lane's traceback is not in the failure output")

    def test_an_unusable_scratch_root_fails_the_gate(self) -> None:
        write_module(self.tests, "test_one", PASSING)
        blocker = self.root / "blocker"
        blocker.write_text("a file, not a directory", encoding="utf-8")
        result = self.run_runner(
            ["--shards", "1", "--tests", str(self.tests), "--"] + self.discover_command(),
            env={"ODILE_GATE_TMPDIR": str(blocker / "tmp")})
        self.assertEqual(result.returncode, 1,
                         "an unusable gate scratch left the gate green\n"
                         + result.stdout + result.stderr)
        self.assertIn("test_one", result.stdout, "the aggregate does not name the module")
        self.assertNotIn("OK (skipped=", result.stdout)

    def test_an_empty_plan_is_a_failure(self) -> None:
        result = self.run_runner(
            ["--shards", "2", "--tests", str(self.tests), "--"] + self.discover_command())
        self.assertEqual(result.returncode, 1,
                         "an empty plan printed a green gate\n"
                         + result.stdout + result.stderr)
        self.assertIn("none planned", result.stdout,
                      "an empty plan does not say so")

    def test_each_lane_gets_its_own_scratch_directory(self) -> None:
        records = self.root / "records"
        records.mkdir()
        write_module(self.tests, "test_first", RECORDING % "first")
        write_module(self.tests, "test_second", RECORDING % "second")
        result = self.run_runner(
            ["--shards", "2", "--tests", str(self.tests), "--"] + self.discover_command(),
            env={"TMPDIR": str(self.scratch), "RECORD_DIR": str(records)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        seen = [json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(records.glob("*.json"))]
        self.assertEqual(len(seen), 2, "a fixture module did not run")
        lanes = {row["lane"] for row in seen}
        self.assertEqual(lanes, {"0", "1"}, "the two lanes did not both run a module")
        for row in seen:
            expected = self.scratch / f"shard-{row['lane']}"
            self.assertEqual(row["tmpdir"], str(expected),
                             "a lane's TMPDIR is not its own directory")
            self.assertEqual(row["tmp"], str(expected))
            self.assertEqual(row["temp"], str(expected))
            self.assertTrue(expected.is_dir(), "the lane scratch was never created")
        self.assertEqual(len({row["tmpdir"] for row in seen}), 2)

    def test_the_child_command_is_the_one_handed_in_with_only_the_pattern(self) -> None:
        write_module(self.tests, "test_one", PASSING)
        recorder = self.root / "recorder.py"
        recorder.write_text(textwrap.dedent(RECORDER), encoding="utf-8")
        argv_log = self.root / "argv.jsonl"
        command = [PYTHON, "-E", str(recorder)]
        result = self.run_runner(
            ["--shards", "1", "--tests", str(self.tests), "--"] + command,
            env={"RECORD_ARGV": str(argv_log)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        recorded = [json.loads(line) for line in
                    argv_log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(recorded, [[str(recorder), "-p", "test_one.py"]],
                         "the child command is not the one handed in + `-p`")


if __name__ == "__main__":
    unittest.main()
