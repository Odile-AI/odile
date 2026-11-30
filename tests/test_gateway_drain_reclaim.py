#!/usr/bin/python3
"""ADR-008 §3.5 — a planned drain hands a card attempt back instead of leaving it owned.

Measured 2026-11-28 on this host (Hermes checkout `e89b13c77b`). A `systemctl --user restart`
with a card running started a drain that waited its full 300 s for a turn that can never finish
inside the envelope; the card's submitter redialled the draining owner for its 180 s patience and
died with `Kanban owner silent for 181s: Gateway draining: not_ready`, the run was booked
`crashed` (the board's breaker is one failure here), and the owner's own teardown then missed the
shutdown watchdog at 360 s. The fix is entirely in the three files ADR-008 §6 assigns to `0002`:

* `session_kanban.record_drain_handoff` writes the run's `worker_lost` evidence and closes the run
  `reclaimed` in one board transaction: the card returns to its source lane (``ready``, or
  ``review`` for a reviewer run) with ``consecutive_failures`` reset, so a host restart neither
  leaves a card owned nor blocks one that merely happened to be in flight;
* `session_managed_worker.hand_off_kanban_turns` finds every live card attempt (a ``kanban_json``
  policy, spawned or still spawning), writes that hand-off, and only then sends the turn's Stop.
  Its return value is the number of writes that landed (the drain's INFO line reports it), a write
  that answered ``False`` — the row had already moved past the run — is retried once inside the
  same bounded call, and the attempt is only marked ``kanban_handed_off`` once a write landed, so
  a failed write is retried by the next drain instead of leaving the card owned until the
  stale-lock sweep. The writes share one deadline, so N in-flight cards cost the bounded stop at
  most ``write_timeout``, not N × it;
* `run_shutdown._drain_work_counts` subtracts those attempts, so the drain waits for cron/API work
  and not for a card run it has already handed back (``_hand_off_kanban_turns`` gives a turn that
  is just finishing a five-second grace first);
* `run_shutdown._settle_cron_before_the_hard_drain` holds the reversible external drain for the
  whole hand-out window (``_external_drain_hold``): the supervised ``_drain_control_watcher`` polls
  ``.drain_request.json`` every second, finds no marker (a shutdown writes none) and calls
  ``_exit_external_drain``, which must not release the flag until ``_stop_begin_teardown`` starts
  the hard drain. Without the hold the window re-opened every new-work gate ~1 s in (drill-2:
  ENGAGED 05:07:13.708, RELEASED 05:07:14.375) for the remaining 64.4 s, and work started there
  was cut at the hard drain — the ``interrupted`` outcome this card removes.

The ledger half needs no edit: the clean-exit funnel (`gateway/run.py::_exit_after_graceful_shutdown`
→ `_mark_exited`, and the watchdogs) already stamps `phase=exited`.

The behavioural group drives the real modules in a child interpreter (the same shape as
`test_gateway_unit_dropins.LockHeldStartPathTests`): a throwaway HERMES_HOME owns a real Kanban
board, and a fake authority exposes one live managed worker. It skips without a Hermes checkout
carrying the patch, so a public clone and a sibling card's worktree stay green.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "deploy" / "hermes-gateway" / "patches" / "0002-drain-and-reclaim.patch"
CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))

#: ADR-008 §6: the only paths `0002` may touch.
ADR_FILES = {
    "gateway/run_shutdown.py",
    "gateway/session_managed_worker.py",
    "gateway/session_kanban.py",
}


def clean_env(**overrides: str) -> dict[str, str]:
    """This process's environment without git's hook plumbing (the 0001 test's rule)."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(overrides)
    return env


def patch_paths() -> set[str]:
    return {
        line.split(" b/", 1)[1].strip()
        for line in PATCH.read_text(encoding="utf-8").splitlines()
        if line.startswith("+++ b/")
    }


def checkout_carries_patch() -> bool:
    """The checkout exists and this patch is applied to it (the deployed state)."""
    if not (CHECKOUT / "gateway" / "run_shutdown.py").is_file() or not PATCH.is_file():
        return False
    done = subprocess.run(
        ["git", "-C", str(CHECKOUT), "apply", "--reverse", "--check", str(PATCH)],
        capture_output=True, text=True, env=clean_env(),
    )
    return done.returncode == 0


class PatchArtifactTests(unittest.TestCase):
    def test_the_patch_touches_exactly_the_adr_files(self) -> None:
        self.assertEqual(ADR_FILES, patch_paths())

    def test_the_patch_applies_to_the_measured_checkout(self) -> None:
        if not (CHECKOUT / "gateway" / "run_shutdown.py").is_file():
            self.skipTest("needs a Hermes checkout")
        with tempfile.TemporaryDirectory(prefix="odile-drain-patch-") as tmp:
            for rel in ADR_FILES:
                done = subprocess.run(
                    ["git", "-C", str(CHECKOUT), "show", f"HEAD:{rel}"],
                    capture_output=True, env=clean_env(),
                )
                if done.returncode != 0:
                    self.skipTest(f"{rel} is not at HEAD in the checkout")
                target = Path(tmp) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(done.stdout)
            done = subprocess.run(
                ["git", "apply", "--check", str(PATCH)], cwd=tmp, capture_output=True, text=True,
                env=clean_env(),
            )
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_the_patch_does_not_edit_the_exit_funnel(self) -> None:
        # ADR-008 §3.5: the ledger funnel is in gateway/run.py and needs no change.
        self.assertNotIn("gateway/run.py", patch_paths())


# The child drives the real modules (not mocks) in its own interpreter, under a throwaway
# HERMES_HOME that owns a real board. Each mode prints one JSON object.
DRIVER = r'''
import asyncio, concurrent.futures, json, os, sqlite3, sys, threading, time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.environ["HERMES_CHECKOUT"])
import hermes_bootstrap
from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from gateway.session_kanban import record_drain_handoff
from gateway.session_managed_worker import hand_off_kanban_turns, kanban_turn_count
from gateway.run_shutdown import GatewayShutdownMixin

MODE = sys.argv[1]


def board(tid, lock, *, status="running", run_current=True):
    kb.init_db()
    db = str(kb.kanban_db_path())
    conn = kbc.connect()
    now = int(time.time())
    run_id = conn.execute(
        "INSERT INTO task_runs (task_id, profile, status, claim_lock, claim_expires, worker_pid, started_at) "
        "VALUES (?, 'builder', 'running', ?, ?, 5555, ?)", (tid, lock, now + 900, now - 60)).lastrowid
    conn.execute(
        "INSERT INTO tasks (id, title, assignee, status, created_at, claim_lock, claim_expires, "
        "worker_pid, worker_started_at, current_run_id, started_at, priority, consecutive_failures) "
        "VALUES (?, ?, 'builder', ?, ?, ?, ?, 5555, 'fp', ?, ?, 5, 3)",
        (tid, tid, status, now - 86400, lock, now + 900, run_id if run_current else None, now - 60))
    conn.execute("INSERT INTO task_events (task_id, run_id, kind, payload, created_at) VALUES (?,?,?,?,?)",
                 (tid, run_id, "claimed", json.dumps({"lock": lock, "source_status": "ready"}), now - 60))
    conn.commit()
    conn.close()
    return db, run_id


def policy_for(tid, run_id, lock, db):
    return SimpleNamespace(kanban_json=json.dumps(
        {"task_id": tid, "run_id": run_id, "claim_lock": lock, "db": db}))


def read(db, tid, run_id):
    conn = sqlite3.connect(db); conn.row_factory = sqlite3.Row
    task = dict(conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())
    run = dict(conn.execute("SELECT * FROM task_runs WHERE id=?", (run_id,)).fetchone())
    events = [dict(row) for row in conn.execute(
        "SELECT kind, payload FROM task_events WHERE task_id=? ORDER BY id", (tid,))]
    conn.close()
    return task, run, events


class Worker:
    def __init__(self):
        self.worker = (5555, "birth")
        self.process = SimpleNamespace(pid=5555)
        self.closed = __import__("threading").Event()
        self.kanban_handed_off = False
        self.stop_cause = None
        self.frames = []

    def control(self, frame):
        self.frames.append(frame)


def status_of(db, tid):
    conn = sqlite3.connect(db)
    try:
        row = conn.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def async_handoff(runner, timeout, *, workers=None, release=None):
    """Run one drain hand-off in a fresh loop; time it from inside the call.

    ``workers`` pins the loop's thread pool, so the shape under test is this fixture's
    and not the host's CPU count. ``release`` is set once the call has returned, so a
    write that was cut at the deadline stops occupying its thread instead of holding the
    interpreter's executor shutdown for its whole sleep.
    """
    async def _drive():
        if workers is not None:
            asyncio.get_running_loop().set_default_executor(
                concurrent.futures.ThreadPoolExecutor(max_workers=workers))
        started = time.monotonic()
        closed = await hand_off_kanban_turns(runner, "Gateway restarting", write_timeout=timeout)
        elapsed = time.monotonic() - started
        if release is not None:
            release.set()
        return closed, elapsed
    return asyncio.run(_drive())


class Authority:
    def __init__(self):
        self._managed_workers = {}
        self._managed_policies = {}
        self.sessions = {}
        self._mutation_tasks = set()
        self._side_agents = {}


class Runner:
    def __init__(self, authority):
        self.session_authority = authority
        self._running_agents = {}
    _running_agent_count = lambda self: 0
    _active_cron_job_count = lambda self: 1
    _active_api_run_count = lambda self: 0
    _active_deferred_agent_worker_count = lambda self: 0


out = {}
tid = "t_drain_probe"
lock = f"{kb._host_prefix()}770010"
db, run_id = board(tid, lock, status="review" if MODE == "moved" else "running",
                   run_current=(MODE != "moved"))
policy = policy_for(tid, run_id, lock, db)

if MODE == "handoff":
    out["ok"] = record_drain_handoff(policy, "Gateway restarting", pid=5555, bound=True)
    out["again"] = record_drain_handoff(policy, "Gateway restarting", pid=5555, bound=True)
    task, run, events = read(db, tid, run_id)
    out.update(task={k: task[k] for k in (
        "status", "claim_lock", "worker_pid", "current_run_id",
        "consecutive_failures", "last_failure_error")},
        run={k: run[k] for k in ("status", "outcome", "error")},
        kinds=[event["kind"] for event in events],
        lost=json.loads([event for event in events if event["kind"] == "worker_lost"][0]["payload"]))
elif MODE == "moved":
    out["ok"] = record_drain_handoff(policy, "Gateway restarting", pid=5555, bound=True)
    task, run, events = read(db, tid, run_id)
    out.update(status=task["status"], kinds=[event["kind"] for event in events])
elif MODE == "stop":
    authority = Authority()
    worker = Worker()
    authority._managed_workers["s1"] = worker
    authority._managed_policies["s1"] = policy
    runner = Runner(authority)
    out["count_before"] = kanban_turn_count(runner)
    out["closed"] = asyncio.run(hand_off_kanban_turns(runner, "Gateway restarting"))
    out["closed_again"] = asyncio.run(hand_off_kanban_turns(runner, "Gateway restarting"))
    out["frames"] = worker.frames
    out["stop_cause"] = worker.stop_cause
    out["counts"] = GatewayShutdownMixin._drain_work_counts(runner)
    task, run, events = read(db, tid, run_id)
    out.update(status=task["status"], kinds=[event["kind"] for event in events])
    authority._managed_policies.pop("s1")  # the turn settles and the policy map forgets it
    worker.closed.set()
    out["count_after_settle"] = kanban_turn_count(runner)
elif MODE in ("flaky", "dead"):
    # A board write answers ``False`` when it did not land (the row moved past the run). The
    # hand-off must count landed writes only, must not mark the attempt before the write lands,
    # and must retry a write that did not land — inside the same bounded call.
    import gateway.session_kanban as session_kanban
    real = session_kanban.record_drain_handoff
    authority = Authority()
    worker = Worker()
    authority._managed_workers["s1"] = worker
    authority._managed_policies["s1"] = policy
    runner = Runner(authority)
    calls = []

    def board_write(policy_, reason_, **kwargs):
        calls.append({"handed_off": worker.kanban_handed_off, "frames": len(worker.frames)})
        if MODE == "dead" or len(calls) == 1:
            return False
        return real(policy_, reason_, **kwargs)

    session_kanban.record_drain_handoff = board_write
    out["closed"], out["elapsed"] = async_handoff(runner, 2.0)
    out["calls"] = list(calls)
    out["handed_off"] = worker.kanban_handed_off
    out["frames"] = list(worker.frames)
    out["stop_cause"] = worker.stop_cause
    task, run, events = read(db, tid, run_id)
    out.update(status=task["status"], kinds=[event["kind"] for event in events])
    before = len(calls)
    out["closed_again"], _ = async_handoff(runner, 2.0)
    out["calls_again"] = len(calls) - before
    out["handed_off_again"] = worker.kanban_handed_off
elif MODE in ("slow", "deadline", "queued"):
    # N in-flight cards must not cost N x the per-write budget: the writes share one deadline.
    # ``slow`` sleeps inside every write and lets it land (6 x 0.5 s sequential vs concurrent);
    # ``deadline`` has one write that never returns inside a 2.0 s budget; ``queued`` asks the
    # same of a two-worker pool, so the five writes that land spend time queued for a thread.
    # 0.4 s against a 2.0 s budget is 1.6 s of slack — a loaded host cannot cut a write that
    # landed by 0.4 s, the way the old 0.5 s/0.6 s pair (0.1 s of slack) did.
    import gateway.session_kanban as session_kanban
    real = session_kanban.record_drain_handoff
    fast_sleep = {"deadline": 0.4, "queued": 0.3}.get(MODE, 0.5)
    budget = 2.0 if MODE in ("deadline", "queued") else 4.0
    workers = 2 if MODE == "queued" else 6
    authority = Authority()
    cards = []
    for index in range(6):
        card_id = f"t_drain_{MODE}_{index}"
        card_lock = f"{kb._host_prefix()}77{MODE[:2]}{index:02d}"
        card_db, card_run = board(card_id, card_lock)
        card_policy = policy_for(card_id, card_run, card_lock, card_db)
        card_worker = Worker()
        # The spawning shape: the run is the owner's, the child is not registered yet.
        authority._managed_workers[f"s{index}"] = card_worker
        authority._managed_policies[f"s{index}"] = card_policy
        cards.append((card_id, card_db, card_worker))
    runner = Runner(authority)
    # The hung card is last: a two-worker pool spends its workers on the five writes that land
    # before it reaches the one that never does (a FIFO executor serves submissions in order).
    hung_policy = authority._managed_policies["s5"]
    release = threading.Event()

    def slow_write(policy_, reason_, **kwargs):
        if MODE in ("deadline", "queued") and policy_ is hung_policy:
            release.wait(30.0)   # never returns inside the shared deadline
            return False
        time.sleep(fast_sleep)
        return real(policy_, reason_, **kwargs)

    session_kanban.record_drain_handoff = slow_write
    out["closed"], out["elapsed"] = async_handoff(
        runner, budget, workers=workers, release=None if MODE == "slow" else release)
    out["statuses"] = [status_of(card_db, card_id) for card_id, card_db, _worker in cards]
    out["handed_off"] = [card_worker.kanban_handed_off for _card_id, _db, card_worker in cards]
    out["frames"] = [len(card_worker.frames) for _card_id, _db, card_worker in cards]
    out["stop_causes"] = [card_worker.stop_cause for _card_id, _db, card_worker in cards]
elif MODE == "cron":
    class CronRunner(Runner):
        _external_drain_active = False
        HARD_STOP_RESERVE_S = GatewayShutdownMixin.HARD_STOP_RESERVE_S

        def __init__(self):
            super().__init__(Authority())
            self.cron_until = time.monotonic() + 0.5
            self.statuses = []

        def _active_cron_job_count(self):
            return 1 if time.monotonic() < self.cron_until else 0

        _active_work_count = lambda self: 0

        def _update_runtime_status(self, state, *_a, **_k):
            self.statuses.append(state)

    CronRunner._enter_external_drain = GatewayShutdownMixin._enter_external_drain

    runner = CronRunner()
    budget, spent = asyncio.run(
        GatewayShutdownMixin._settle_cron_before_the_hard_drain(runner, 300.0, 360.0))
    out = {"budget": budget, "spent": spent, "external_drain": runner._external_drain_active,
           "statuses": runner.statuses}
    idle = CronRunner()
    idle.cron_until = 0.0
    out["idle"] = asyncio.run(
        GatewayShutdownMixin._settle_cron_before_the_hard_drain(idle, 300.0, 360.0))
    out["idle_drain"] = idle._external_drain_active
elif MODE == "watcher":
    # The real supervised watcher, polling during the hand-out window with no drain marker on
    # disk (the shutdown's own case). Without a hold the watcher's 1 s tick calls
    # ``_exit_external_drain`` and re-opens every new-work gate for the rest of the window.
    import gateway.drain_control as drain_control

    class WatchRunner(Runner):
        _external_drain_active = False
        _draining = False
        _external_drain_hold = False
        _running = True
        HARD_STOP_RESERVE_S = GatewayShutdownMixin.HARD_STOP_RESERVE_S

        def __init__(self):
            super().__init__(Authority())
            self.cron_until = time.monotonic() + 0.6
            self.statuses = []

        def _active_cron_job_count(self):
            return 1 if time.monotonic() < self.cron_until else 0

        _active_work_count = lambda self: 0
        _persist_active_agents = lambda self: None
        _serving_state = lambda self: "running"

        def _update_runtime_status(self, state, *_a, **_k):
            self.statuses.append(state)

    for _name in ("_enter_external_drain", "_exit_external_drain", "_drain_control_watcher"):
        setattr(WatchRunner, _name, getattr(GatewayShutdownMixin, _name))

    ticks = {"n": 0}

    def _no_marker():
        ticks["n"] += 1
        return False

    drain_control.drain_requested = _no_marker
    runner = WatchRunner()

    async def _drive():
        task = asyncio.create_task(runner._drain_control_watcher(interval=0.05))
        await asyncio.sleep(0.02)   # one watcher tick before the window opens
        budget, spent = await GatewayShutdownMixin._settle_cron_before_the_hard_drain(
            runner, 300.0, 360.0)
        during = {"engaged": runner._external_drain_active, "draining": runner._draining,
                  "statuses": list(runner.statuses)}
        await asyncio.sleep(0.2)    # several watcher ticks after the window closed
        after = {"engaged": runner._external_drain_active, "statuses": list(runner.statuses)}
        runner._running = False
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return budget, spent, during, after

    budget, spent, during, after = asyncio.run(_drive())
    out = {"budget": budget, "spent": spent, "ticks": ticks["n"],
           "during": during, "after": after}
print(json.dumps(out))
'''


def driver_interpreter() -> str:
    """An interpreter that can import the checkout: this one, after ``hermes_bootstrap``."""
    probe = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); import hermes_bootstrap; "
         "import gateway.session_kanban; print('ok')", str(CHECKOUT)],
        capture_output=True, text=True, timeout=120, env=clean_env(),
    )
    return sys.executable if probe.returncode == 0 else ""


@unittest.skipUnless(checkout_carries_patch(), "needs a Hermes checkout carrying the patch")
class DrainHandoffTests(unittest.TestCase):
    maxDiff = None

    def drive(self, mode: str) -> dict:
        home = tempfile.mkdtemp(prefix=f"odile-drain-{mode}-")
        self.addCleanup(shutil.rmtree, home, True)
        interpreter = driver_interpreter()
        if not interpreter:
            self.skipTest("this interpreter cannot import the Hermes checkout")
        env = clean_env(
            HERMES_HOME=home,
            HERMES_KANBAN_HOME=home,
            HERMES_CHECKOUT=str(CHECKOUT),
            HERMES_DISABLE_LAZY_INSTALLS="1",
        )
        env.pop("HERMES_DELEGATED_CHILD_CONTEXT", None)
        env.pop("HERMES_KANBAN_DB", None)
        done = subprocess.run(
            [interpreter, "-c", DRIVER, mode], cwd=str(CHECKOUT), capture_output=True,
            text=True, timeout=300, env=env,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_a_planned_loss_writes_worker_lost_and_reclaims_the_card(self) -> None:
        out = self.drive("handoff")
        self.assertTrue(out["ok"], "the hand-off did not close the attempt")
        self.assertFalse(out["again"], "a second hand-off re-closed the same attempt")
        self.assertEqual("ready", out["task"]["status"])
        self.assertEqual((None, None, None), (
            out["task"]["claim_lock"], out["task"]["worker_pid"], out["task"]["current_run_id"]))
        self.assertEqual(0, out["task"]["consecutive_failures"], "a host restart charged the breaker")
        self.assertIsNone(out["task"]["last_failure_error"])
        self.assertEqual(("reclaimed", "reclaimed"), (out["run"]["status"], out["run"]["outcome"]))
        self.assertIn("managed worker lost: Gateway restarting", out["run"]["error"])
        self.assertEqual(["claimed", "worker_lost", "reclaimed"], out["kinds"])
        self.assertEqual("Gateway restarting", out["lost"]["reason"])
        self.assertTrue(out["lost"]["drain"])

    def test_a_card_that_moved_past_the_run_is_not_touched(self) -> None:
        out = self.drive("moved")
        self.assertFalse(out["ok"])
        self.assertEqual("review", out["status"])
        self.assertEqual(["claimed"], out["kinds"])

    def test_the_drain_hands_the_attempt_back_and_does_not_wait_it(self) -> None:
        out = self.drive("stop")
        self.assertEqual(1, out["count_before"])
        self.assertEqual(1, out["closed"])
        self.assertEqual(0, out["closed_again"], "the hand-off is not idempotent")
        self.assertEqual([{"type": "stop"}], out["frames"])
        self.assertEqual("Gateway restarting", out["stop_cause"], "the turn did not carry the drain cause")
        # One cron job is still waited for; the card attempt is not.
        self.assertEqual((0, 1, 0, 0, 0), tuple(out["counts"]))
        self.assertEqual("ready", out["status"])
        self.assertEqual(["claimed", "worker_lost", "reclaimed"], out["kinds"])
        self.assertEqual(0, out["count_after_settle"])

    def test_a_write_that_did_not_land_is_retried_once_and_not_counted(self) -> None:
        # ``record_drain_handoff`` answers ``False`` when the write did not land (the row moved
        # past the run). The returned count is what the drain's INFO line reports, so it must
        # equal the writes that landed; the retry belongs inside the same bounded call; and the
        # attempt may only be marked ``kanban_handed_off`` once a write has landed.
        out = self.drive("flaky")
        self.assertEqual(1, out["closed"], "the count overstates the writes that landed")
        self.assertEqual([False, False], [call["handed_off"] for call in out["calls"]],
                         "kanban_handed_off was set before a write landed")
        self.assertEqual([0, 0], [call["frames"] for call in out["calls"]],
                         "the turn was stopped before a write landed")
        self.assertTrue(out["handed_off"])
        self.assertEqual("ready", out["status"])
        self.assertEqual(["claimed", "worker_lost", "reclaimed"], out["kinds"])
        self.assertEqual([{"type": "stop"}], out["frames"])
        self.assertEqual("Gateway restarting", out["stop_cause"])
        self.assertEqual(0, out["closed_again"], "the landed attempt was handed off twice")
        self.assertEqual(0, out["calls_again"], "a landed attempt was written again")

    def test_a_write_that_never_lands_is_not_counted_nor_marked(self) -> None:
        out = self.drive("dead")
        self.assertEqual(0, out["closed"], "a write that never landed was counted")
        self.assertEqual(2, len(out["calls"]), "the retry is not bounded inside one drain")
        self.assertFalse(out["handed_off"], "an attempt whose write never landed was marked handed off")
        self.assertEqual([], out["frames"], "the turn was stopped without a landed board write")
        self.assertEqual("running", out["status"])
        self.assertEqual(["claimed"], out["kinds"])
        # The flag stayed clear, so the next drain call retries instead of skipping forever.
        self.assertEqual(0, out["closed_again"])
        self.assertEqual(2, out["calls_again"], "an unlanded attempt is never retried again")
        self.assertFalse(out["handed_off_again"])

    def test_six_attempts_share_one_deadline_instead_of_six(self) -> None:
        out = self.drive("slow")
        self.assertEqual(6, out["closed"], "a landed write was not counted")
        self.assertEqual(["ready"] * 6, out["statuses"])
        self.assertEqual([True] * 6, out["handed_off"])
        self.assertEqual([1] * 6, out["frames"])
        self.assertEqual(["Gateway restarting"] * 6, out["stop_causes"])
        self.assertGreaterEqual(out["elapsed"], 0.5, "the write's own sleep did not happen")
        self.assertLess(out["elapsed"], 1.8, "six 0.5 s writes were not concurrent")

    def test_a_write_that_hangs_does_not_hold_the_other_cards_hand_off(self) -> None:
        # Five writes land after 0.4 s of board latency and the sixth never returns. The five
        # therefore have 1.6 s of a 2.0 s shared budget, not the 0.1 s (a 0.5 s write against a
        # 0.6 s budget) that failed a loaded gate at 5403544 with `AssertionError: 5 != 4`.
        out = self.drive("deadline")
        self.assertEqual(5, out["closed"], "a write cut at the shared deadline was counted")
        self.assertEqual(["ready"] * 5 + ["running"], out["statuses"])
        self.assertEqual([True] * 5 + [False], out["handed_off"])
        self.assertEqual([1] * 5 + [0], out["frames"])
        self.assertGreaterEqual(out["elapsed"], 1.8,
                                "the hung write was not held to the shared deadline")
        self.assertLess(out["elapsed"], 3.0,
                        "the writes stopped sharing one deadline: five 0.4 s writes plus one "
                        "2.0 s budget is 4.0 s")

    def test_a_busy_executor_still_lands_every_write_inside_the_shared_deadline(self) -> None:
        # The same five writes against a two-worker pool: 0.3 s each is three waves and 0.9 s of
        # work, so they spend most of the budget queued for a thread and still land inside the one
        # deadline. A fixture that re-tightens the slack is red here — 0.5 s writes against a 0.6 s
        # budget is 1.5 s of work for two workers, and the fifth write is cut.
        out = self.drive("queued")
        self.assertEqual(5, out["closed"], "a queued write was cut at the shared deadline")
        self.assertEqual(["ready"] * 5 + ["running"], out["statuses"])
        self.assertEqual([True] * 5 + [False], out["handed_off"])
        self.assertEqual([1] * 5 + [0], out["frames"])
        self.assertLess(out["elapsed"], 3.0, "the queued writes paid more than one shared budget")

    def test_a_cron_run_inside_the_envelope_finishes_before_the_hard_drain(self) -> None:
        out = self.drive("cron")
        self.assertTrue(out["external_drain"], "the hand-out window did not refuse new platform work")
        self.assertEqual("draining", out["statuses"][0])
        self.assertGreater(out["spent"], 0.2, "the window did not wait for the cron run")
        self.assertLess(out["budget"], 300.0, "the hard drain kept the full budget after the wait")
        self.assertGreaterEqual(out["budget"], 1.0)
        self.assertEqual([300.0, 0.0], out["idle"], "an idle gateway paid the window")
        self.assertFalse(out["idle_drain"])

    def test_the_watcher_cannot_release_the_hand_out_drain(self) -> None:
        # The supervised watcher polls ``.drain_request.json`` every second. A shutdown's window
        # has no marker, so an unguarded exit tick flipped the flag off ~1 s in (drill-2 measured
        # ENGAGED 05:07:13.708 then RELEASED 05:07:14.375) and every new-work gate re-opened for
        # the remaining 64.4 s: a due cron job started inside the window and was cut at the hard
        # drain — the ``interrupted`` outcome this card removes. This drives the real watcher.
        out = self.drive("watcher")
        self.assertGreaterEqual(out["ticks"], 3, "the real drain watcher never ticked in the window")
        self.assertTrue(out["during"]["engaged"], "the window did not refuse new platform work")
        self.assertFalse(out["during"]["draining"], "the hold must carry the gate, not the hard drain")
        self.assertTrue(out["after"]["engaged"], "a watcher tick released the drain inside the window")
        self.assertEqual(
            ["draining"], sorted(set(out["after"]["statuses"])),
            "a watcher tick published a serving state while the window was still open")
        self.assertEqual("draining", out["after"]["statuses"][-1])
        self.assertGreater(out["spent"], 0.2, "the window did not wait for the cron run")


if __name__ == "__main__":
    unittest.main()
