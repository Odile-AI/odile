#!/usr/bin/python3
"""Tests for the gateway dead-man (ODL-972).

Hermetic: the state machine runs on fake observations, a fake ``systemctl
start`` and a fake ping, in a temporary state directory.  No Hermes checkout,
no user manager, no network, no sleeps.

The card's line is "acts only when zero gateways serve": the tests are
organised around the cases a second supervisor would get wrong.

  * a live unit, a console owner and an owner that answers without a local
    process are all left untouched;
  * only the conjunction — unit inactive/failed, no `gateway run` process, the
    CLI's discovery answering `absent` — starts the unit, and only after the
    second confirming tick;
  * a start is not repeated before the retry interval, and three attempts cap
    a park-then-fail loop;
  * an owner returning resets the budget, a supervised tick does not;
  * an ambiguous probe (no unit, no process, a control node that refuses) never
    starts the unit, and stops the dead-man ping so the silence pages Savio;
  * a held host is left alone and still pings;
  * `--dry-run` starts nothing, pings nothing and writes nothing;
  * the process scan counts argv-adjacent `gateway run` tokens, not a shell
    that greps for the string;
  * the tracked unit and timer carry the contract (system unit, root's bus,
    hardening, every-minute cadence), including the sandbox facts the probe
    needs: write access to the lock the CLI opens `r+`, and the `--self-check`
    canary that fails the tick (and so pages) when that lock is not writable.

    /usr/bin/python3 -m unittest tests.test_gateway_deadman -v
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy" / "hermes-gateway"
TOOL = DEPLOY / "gateway-deadman.py"
SERVICE = DEPLOY / "odile-gateway-deadman.service"
TIMER = DEPLOY / "odile-gateway-deadman.timer"

spec = importlib.util.spec_from_file_location("gateway_deadman", TOOL)
if spec is None or spec.loader is None:  # pragma: no cover - a missing file is a hard error
    raise SystemExit(f"cannot import {TOOL}")
deadman = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = deadman
spec.loader.exec_module(deadman)

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc).timestamp()
STEP = 60


def owned(**overrides):
    unit = deadman.UnitObservation(active_state="active", sub_state="running", main_pid=4242)
    values = dict(unit=unit, processes=(deadman.Process(4242, ("hermes", "gateway", "run")),),
                  probe="ready")
    values.update(overrides)
    return deadman.Observation(**values)


def console_owner():
    """The 2026-11-28 state: the unit parked, a console owner still serving."""
    unit = deadman.UnitObservation(active_state="failed", sub_state="failed", main_pid=0,
                                   result="exit-code", exec_main_status="78")
    return deadman.Observation(
        unit=unit,
        processes=(deadman.Process(624470, ("hermes", "-p", "default", "gateway", "run", "--quiet")),),
        probe="ready",
    )


def zero_owner():
    """No unit, no process, discovery answers absent: the dead-man's only action."""
    unit = deadman.UnitObservation(active_state="inactive", sub_state="dead", main_pid=0)
    return deadman.Observation(unit=unit, processes=(), probe="absent")


def stopped_unreachable():
    """No unit, no process, but a control node refuses: a human repair, not a start."""
    unit = deadman.UnitObservation(active_state="inactive", sub_state="dead", main_pid=0)
    return deadman.Observation(unit=unit, processes=(), probe="inaccessible",
                               probe_error="authorization")


def unit_unreadable():
    return deadman.Observation(unit=deadman.UnitObservation(error="Failed to connect to bus: No such file or directory"),
                               processes=(), probe="unknown")


class Recorder:
    def __init__(self, start_outcomes=None, ping_outcome=(True, "")):
        self.starts = 0
        self.pings = 0
        self.start_outcomes = list(start_outcomes or [])
        self.ping_outcome = ping_outcome

    def start(self, _config):
        self.starts += 1
        return self.start_outcomes.pop(0) if self.start_outcomes else (True, "")

    def ping(self, _config):
        self.pings += 1
        return self.ping_outcome


class StateMachineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "state.json"
        self.config = deadman.load_config(None)
        self.config["hold_file"] = str(Path(self.temp.name) / "hold")
        self.recorder = Recorder()

    def tick(self, observation, index, *, dry_run=False, recorder=None):
        recorder = recorder or self.recorder
        return deadman.run_once(
            self.config,
            self.state,
            observe_fn=lambda _config: observation,
            start_fn=recorder.start,
            ping_fn=recorder.ping,
            now=NOW + index * STEP,
            dry_run=dry_run,
            stream=io.StringIO(),
        )

    def test_two_zero_owner_ticks_start_the_unit_once(self):
        first = self.tick(zero_owner(), 0)
        self.assertEqual("zero-owner", first["classification"])
        self.assertIsNone(first["action"])
        self.assertEqual(0, self.recorder.starts)

        second = self.tick(zero_owner(), 1)
        self.assertEqual("start", second["action"])
        self.assertEqual(1, self.recorder.starts)

        # The start is recorded, and the ping stayed off while the loss held.
        self.assertEqual(1, second["state"]["starts_total"])
        self.assertEqual("ok", second["state"]["last_start_result"])
        self.assertEqual(0, self.recorder.pings)

    def test_a_console_owner_is_left_untouched(self):
        result = None
        for index in range(10):
            result = self.tick(console_owner(), index)
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual("owned", result["classification"])
        self.assertEqual(10, self.recorder.pings, "a serving console owner must keep the dead-man ping")

    def test_a_live_unit_is_left_untouched(self):
        unit = deadman.UnitObservation(active_state="active", sub_state="running", main_pid=9)
        observation = deadman.Observation(unit=unit, processes=(), probe="absent")
        result = None
        for index in range(10):
            result = self.tick(observation, index)
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual("supervised", result["classification"])
        self.assertEqual(10, self.recorder.pings)

    def test_an_owner_that_answers_without_a_local_process_is_left_untouched(self):
        unit = deadman.UnitObservation(active_state="inactive", sub_state="dead", main_pid=0)
        observation = deadman.Observation(unit=unit, processes=(), probe="ready")
        result = None
        for index in range(5):
            result = self.tick(observation, index)
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual("owned", result["classification"])

    def test_an_ambiguous_probe_never_starts_and_stops_the_ping(self):
        result = None
        for index in range(10):
            result = self.tick(stopped_unreachable(), index)
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual("ambiguous", result["classification"])
        self.assertEqual(0, self.recorder.pings, "an unprovable owner must page through silence")

    def test_an_unreadable_user_manager_is_ambiguous(self):
        result = self.tick(unit_unreadable(), 0)
        self.assertEqual("ambiguous", result["classification"])
        self.assertEqual(0, self.recorder.starts)

    def test_an_update_in_progress_is_left_alone_and_still_pings(self):
        observation = deadman.Observation(unit=deadman.UnitObservation(active_state="inactive"),
                                          processes=(), probe="absent", update=True)
        result = None
        for index in range(5):
            result = self.tick(observation, index)
        self.assertEqual(0, self.recorder.starts, "a dead-man must not start into a live update")
        self.assertEqual("updating", result["classification"])
        self.assertEqual(5, self.recorder.pings)

    def test_a_held_host_is_left_alone_and_still_pings(self):
        Path(self.config["hold_file"]).write_text("drill\n", encoding="utf-8")
        observation = deadman.Observation(unit=deadman.UnitObservation(active_state="inactive"),
                                          processes=(), probe="held", hold=True)
        result = None
        for index in range(5):
            result = self.tick(observation, index)
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual("held", result["classification"])
        self.assertEqual(5, self.recorder.pings)

    def test_a_start_is_not_repeated_before_the_retry_interval(self):
        recorder = self.recorder
        self.tick(zero_owner(), 0)
        self.tick(zero_owner(), 1)  # start 1
        self.tick(zero_owner(), 2)  # 60 s later: waiting
        self.tick(zero_owner(), 3)  # 120 s: waiting
        self.assertEqual(1, recorder.starts)

        # 300 s after the attempt, one more start is allowed.
        self.tick(zero_owner(), 6)
        self.assertEqual(2, recorder.starts)

    def test_three_attempts_cap_a_park_then_fail_loop(self):
        for index in range(40):
            self.tick(zero_owner(), index)
        self.assertEqual(3, self.recorder.starts, "the dead-man must not become a restart loop")
        # After the budget is spent it keeps the window and stays silent.
        result = self.tick(zero_owner(), 60)
        self.assertEqual(3, self.recorder.starts)
        self.assertIsNone(result["action"])

    def test_an_owner_returning_resets_the_attempt_budget(self):
        for index in range(2):
            self.tick(zero_owner(), index)
        self.assertEqual(1, self.recorder.starts)
        self.tick(owned(), 3)
        self.assertEqual(1, self.recorder.pings)
        # A new outage gets a fresh confirmation and a fresh start.
        self.tick(zero_owner(), 4)
        result = self.tick(zero_owner(), 5)
        self.assertEqual("start", result["action"])
        self.assertEqual(2, self.recorder.starts)

    def test_a_supervised_tick_does_not_reset_the_attempt_budget(self):
        self.tick(zero_owner(), 0)
        self.tick(zero_owner(), 1)  # start 1
        unit = deadman.UnitObservation(active_state="activating", sub_state="start", main_pid=77)
        for index in (2, 3, 4):
            self.tick(deadman.Observation(unit=unit, processes=(), probe="absent"), index)
        # The unit parks again; the second attempt waits out the retry interval
        # instead of looking like a fresh outage.
        self.tick(zero_owner(), 5)
        self.assertEqual(1, self.recorder.starts)
        self.tick(zero_owner(), 7)  # 360 s after the first attempt
        self.assertEqual(2, self.recorder.starts)

    def test_a_failed_start_is_recorded_and_retried(self):
        recorder = Recorder(start_outcomes=[(False, "Unit hermes-gateway.service not found."),
                                            (True, "")])
        self.tick(zero_owner(), 0, recorder=recorder)
        second = self.tick(zero_owner(), 1, recorder=recorder)
        self.assertEqual("start", second["action"])
        self.assertIn("not found", second["state"]["last_start_result"])
        self.assertEqual(0, second["state"]["starts_total"])
        self.tick(zero_owner(), 6, recorder=recorder)
        self.assertEqual("ok", deadman.load_state(self.state)["last_start_result"])
        self.assertEqual(1, deadman.load_state(self.state)["starts_total"])

    def test_the_dry_run_starts_nothing_and_writes_nothing(self):
        self.tick(zero_owner(), 0)  # confirm once for real
        before = self.state.read_bytes()
        output = io.StringIO()
        result = deadman.run_once(
            self.config, self.state,
            observe_fn=lambda _config: zero_owner(),
            start_fn=self.recorder.start, ping_fn=self.recorder.ping,
            now=NOW + STEP, dry_run=True, stream=output,
        )
        self.assertEqual("start", result["action"])
        self.assertEqual(0, self.recorder.starts)
        self.assertEqual(0, self.recorder.pings)
        self.assertEqual(before, self.state.read_bytes())
        self.assertIn("DRY-RUN would run: systemctl --user start hermes-gateway.service",
                      output.getvalue())

    def test_state_round_trips_as_json(self):
        self.tick(zero_owner(), 0)
        raw = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema"], 1)
        self.assertEqual(raw["last_classification"], "zero-owner")
        self.assertEqual(deadman.load_state(self.state)["ticks_total"], 1)

    def test_corrupt_state_is_moved_aside(self):
        self.state.write_text("{not json", encoding="utf-8")
        result = self.tick(zero_owner(), 0)
        self.assertEqual("zero-owner", result["classification"])
        self.assertEqual(1, result["state"]["zero_owner_ticks"])
        moved = list(self.state.parent.glob("state.json.corrupt-*"))
        self.assertEqual(len(moved), 1)


class ClassificationTest(unittest.TestCase):
    def test_the_only_action_requires_all_three_signals(self):
        self.assertEqual("zero-owner", deadman.classify(zero_owner()))
        # Drop any one of the three and an owner exists.
        unit = deadman.UnitObservation(active_state="active", main_pid=1)
        self.assertEqual("supervised", deadman.classify(
            deadman.Observation(unit=unit, processes=(), probe="absent")))
        self.assertEqual("owned", deadman.classify(
            deadman.Observation(unit=deadman.UnitObservation(active_state="failed"),
                                processes=(deadman.Process(1, ("hermes", "gateway", "run")),),
                                probe="absent")))
        self.assertEqual("owned", deadman.classify(
            deadman.Observation(unit=deadman.UnitObservation(active_state="failed"),
                                processes=(), probe="ready")))

    def test_refusing_and_unknown_probes_are_ambiguous(self):
        for probe in ("inaccessible", "incompatible", "conflict", "unknown"):
            self.assertEqual("ambiguous", deadman.classify(
                deadman.Observation(unit=deadman.UnitObservation(active_state="inactive"),
                                    processes=(), probe=probe)), probe)

    def test_hold_wins_over_every_other_signal(self):
        observation = deadman.Observation(
            unit=deadman.UnitObservation(active_state="inactive"),
            processes=(deadman.Process(1, ("hermes", "gateway", "run")),),
            probe="absent", hold=True)
        self.assertEqual("held", deadman.classify(observation))

    def test_an_update_does_not_outrank_a_serving_owner(self):
        unit = deadman.UnitObservation(active_state="active", main_pid=1)
        observation = deadman.Observation(
            unit=unit, processes=(deadman.Process(1, ("hermes", "gateway", "run")),),
            probe="ready", update=True)
        self.assertEqual("owned", deadman.classify(observation))

    def test_ping_rule(self):
        for name in ("owned", "supervised", "held", "updating"):
            self.assertTrue(deadman.pings_dead_man(name), name)
        for name in ("zero-owner", "ambiguous"):
            self.assertFalse(deadman.pings_dead_man(name), name)


class ProcessScanTest(unittest.TestCase):
    def fake_proc(self, processes):
        """A /proc tree with one numeric dir per (pid, argv) pair."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for pid, argv in processes.items():
            directory = root / str(pid)
            directory.mkdir()
            (directory / "cmdline").write_bytes(b"\0".join(part.encode() for part in argv) + b"\0")
        return root

    def test_adjacent_tokens_are_an_owner_a_grep_is_not(self):
        proc = self.fake_proc({
            100: ("hermes", "-p", "default", "gateway", "run", "--quiet"),
            101: ("/usr/bin/python3", "-I", "-c", "bootstrap", "gateway", "run"),
            102: ("/bin/sh", "-c", "journalctl -u hermes-gateway | grep 'gateway run'"),
            103: ("/bin/sh", "-c", "pgrep -af '[g]ateway run'"),
            104: ("hermes", "gateway", "status"),
            105: ("git", "gateway", "runner"),
        })
        found = deadman.scan_gateway_processes(proc)
        self.assertEqual([100, 101], sorted(process.pid for process in found))


class UnitArtifactTest(unittest.TestCase):
    """The tracked artifacts carry the contract the ADR records."""

    def directives(self, path):
        return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")]

    def test_the_service_is_a_hardened_system_unit_on_root_s_bus(self):
        lines = self.directives(SERVICE)
        self.assertIn("Type=oneshot", lines)
        self.assertIn("User=root", lines)
        self.assertIn("Environment=XDG_RUNTIME_DIR=/run/user/0", lines)
        self.assertIn("Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/0/bus", lines)
        self.assertIn("ProtectSystem=strict", lines)
        self.assertIn("ProtectHome=read-only", lines)
        self.assertIn("NoNewPrivileges=yes", lines)
        self.assertIn("StateDirectory=odile-gateway-deadman", lines)
        self.assertIn("ExecStart=/usr/bin/python3 /opt/odile-gateway-deadman/gateway-deadman.py", lines)
        # The third signal opens `gateway.lock` r+ (flock probe + 0644→0600
        # upgrade); a read-only home makes discovery answer `inaccessible` for
        # ever, and the dead-man then never starts anything. Measured in drill 1.
        self.assertIn("ReadWritePaths=/root/.hermes /root/.local/state/hermes", lines)
        # The canary: a probe that cannot answer fails the tick (no ping → page).
        self.assertIn("ExecStartPre=/usr/bin/python3 /opt/odile-gateway-deadman/gateway-deadman.py --self-check",
                      lines)
        # A system unit must not try to order after a user unit of the same name.
        self.assertFalse([line for line in lines if line == "After=hermes-gateway.service"])

    def test_the_timer_runs_every_minute_outside_the_gateway(self):
        lines = self.directives(TIMER)
        self.assertIn("OnCalendar=*:0/1", lines)
        self.assertIn("Unit=odile-gateway-deadman.service", lines)
        self.assertIn("WantedBy=timers.target", lines)

    def test_the_script_defaults_name_the_installed_paths(self):
        config = deadman.load_config(None)
        self.assertEqual("/var/lib/odile-gateway-deadman/state.json", config["state_file"])
        self.assertEqual("/etc/odile-gateway-deadman/hold", config["hold_file"])
        self.assertEqual("hermes-gateway.service", config["unit"])
        self.assertEqual(["/usr/local/sbin/odile-deadman-ping", "gateway"], config["ping_command"])
        self.assertEqual(2, config["confirmations"])
        self.assertEqual(300, config["retry_interval_s"])
        self.assertEqual(3, config["max_attempts"])


class SandboxTest(unittest.TestCase):
    """The probe runs inside the unit's filesystem view, not the operator's shell.

    Drill 1 (2026-11-29) failed here: as root in a normal shell the probe works,
    but the unit mounts `/root` read-only, `_is_gateway_runtime_lock_active_strict`
    opens `gateway.lock` `r+`, the open raised EROFS, discovery answered
    `inaccessible`, and sixteen zero-owner ticks never started the unit.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.config = deadman.load_config(None)
        self.config["hermes_home"] = str(self.home)

    def test_a_fresh_home_passes(self):
        code, message = deadman.self_check(self.config)
        self.assertEqual(0, code, message)
        self.assertIn("fresh home", message)

    def test_a_writable_lock_passes(self):
        lock = self.home / "gateway.lock"
        lock.write_text("", encoding="utf-8")
        lock.chmod(0o600)
        code, message = deadman.self_check(self.config)
        self.assertEqual(0, code, message)
        self.assertIn("writable", message)
        self.assertIn("0600", message)

    def test_a_lock_the_sandbox_cannot_open_fails_the_tick(self):
        lock = self.home / "gateway.lock"
        lock.write_text("", encoding="utf-8")
        lock.chmod(0o600)
        code, message = deadman.self_check(self.config, access_fn=lambda _path, _mode: False)
        self.assertEqual(1, code)
        self.assertIn("ReadWritePaths=", message)
        self.assertIn("0600", message)

    def test_the_tick_line_names_the_lock_when_the_probe_is_not_an_owner(self):
        state = dict(deadman.STATE_DEFAULTS)
        state["last_tick_at"] = "2026-11-29T15:31:00Z"
        state["last_classification"] = "ambiguous"
        line = deadman.describe(stopped_unreachable(), state, self.config, None)
        self.assertIn("probe=inaccessible", line)
        self.assertIn("lock=none", line)

        (self.home / "gateway.lock").write_text("", encoding="utf-8")
        (self.home / "gateway.lock").chmod(0o600)
        line = deadman.describe(stopped_unreachable(), state, self.config, None)
        self.assertIn("lock=0600/rw", line)

    def test_the_probe_report_names_all_three_signals_and_the_lock(self):
        self.config["state_file"] = str(self.home / "state.json")
        stream = io.StringIO()
        with mock.patch.object(deadman, "observe", lambda _config: stopped_unreachable()):
            self.assertEqual(0, deadman.probe_report(self.config, stream=stream))
        report = json.loads(stream.getvalue())
        self.assertEqual("ambiguous", report["classification"])
        self.assertEqual("inaccessible", report["probe"])
        self.assertEqual("authorization", report["probe_reason"])
        self.assertEqual("inactive", report["unit"]["active_state"])
        self.assertEqual([], report["processes"])
        self.assertFalse(report["lock"]["exists"])
        self.assertIsNone(report["action_would_be"])


if __name__ == "__main__":
    unittest.main()
