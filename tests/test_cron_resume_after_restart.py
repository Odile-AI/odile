#!/usr/bin/python3
"""`resume_after_restart` (ADR-008 §3.5): one re-fire of the occurrence a planned drain cut.

Measured 2026-11-29: the gateway's 300 s stop envelope bounds shutdown latency, not job length.
The longest completed run is 57 m 8 s (observed max 65 m 3 s, cut by an ownership loss) and the
CoS pulse's own max is 43 m 7 s, so a restart mid-run cuts the occurrence. A job that declares
``resume_after_restart: true`` gets ONE re-fire
of the cut occurrence by the successor, for the same ``scheduled_instant``, counted once.
Other jobs must fit the envelope or accept the cut.

The funnel is ``cron/jobs.py::mark_job_run`` — the single place every failed fire lands
(the scheduler crash path, ``scheduler_worker_failure.record_unknown_worker_outcome``, and
shutdown's ``mark_running_jobs_interrupted``). These tests drive that funnel against the live
Hermes checkout with a throwaway cron store, so they pin the behaviour and not a mock of it.
They skip cleanly when the checkout is absent (a public clone, or a sibling card's worktree).

Interval schedules are used here, not cron expressions: ``croniter`` is a dependency of the
gateway runtime, not of this repository's test interpreter, so an interval schedule keeps the
"natural next slot" assertions exact; the funnel branch is identical for both kinds.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "hermes-gateway"
PATCH = DEPLOY / "patches" / "0003-cron-resume-after-restart.patch"
CHECK_TOOL = DEPLOY / "check-takeover.py"
APPLY_TOOL = DEPLOY / "apply-patches.sh"
CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))


def have_checkout() -> bool:
    return (CHECKOUT / "cron" / "jobs.py").is_file()


def clean_env(**overrides: str) -> dict[str, str]:
    """This process's environment without git's hook plumbing (it would retarget a temp repo)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(overrides)
    return env


def run_tool(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECK_TOOL), *args],
        capture_output=True, text=True, timeout=120, env=clean_env(),
    )


def checkout_carries_patch() -> bool:
    if not have_checkout() or not PATCH.is_file():
        return False
    done = subprocess.run(
        ["git", "-C", str(CHECKOUT), "apply", "--reverse", "--check", str(PATCH)],
        capture_output=True, text=True, env=clean_env(),
    )
    return done.returncode == 0


@unittest.skipUnless(have_checkout(), "needs the live Hermes checkout")
class ResumeAfterRestartTests(unittest.TestCase):
    """The funnel's contract, against the checkout under a throwaway cron store."""

    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(CHECKOUT))
        from cron import jobs  # the live module, not a stub
        cls.jobs = jobs

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odile-resume-")
        self.home = Path(self.tmp.name) / "home"
        (self.home / "cron").mkdir(parents=True)
        self._store = self.jobs.use_cron_store(self.home)
        self._store.__enter__()
        self.now = datetime.now(timezone.utc)
        # The cut occurrence: a minute in the past, so the successor's due scan sees it due
        # inside the interval grace window (60 min cadence -> 1800 s grace).
        self.consumed = (self.now - timedelta(seconds=60)).replace(microsecond=0).isoformat()

    def tearDown(self) -> None:
        self._store.__exit__(None, None, None)
        self.tmp.cleanup()

    # -- fixtures ---------------------------------------------------------------------------

    def _job(self, **overrides) -> dict:
        job = {
            "id": "job1",
            "name": "probe",
            "prompt": "say something",
            "enabled": True,
            "state": "scheduled",
            "schedule": {"kind": "interval", "minutes": 60, "display": "every 60m"},
            "repeat": {"times": None, "completed": 5},
            # The claim already advanced next_run_at (at-most-once), so the stored value is the
            # NEXT slot; the consumed one lives in last_dispatch.scheduled_at.
            "next_run_at": (self.now + timedelta(minutes=59)).replace(microsecond=0).isoformat(),
            "last_dispatch": {
                "scheduled_at": self.consumed,
                "dispatched_at": self.now.isoformat(),
                "lateness_seconds": 0.0,
                "kind": "on_time",
            },
            "fire_claim": {"at": self.now.isoformat(), "by": "probe-host:token"},
            "timezone": "UTC",
        }
        job.update(overrides)
        self.jobs.save_jobs([job])
        return job

    def _get(self) -> dict:
        job = self.jobs.get_job("job1")
        assert job is not None
        return job

    def _assert_natural_next(self, job: dict) -> None:
        """The slot is the one after the failed fire (interval 60m from now, to the microsecond)."""
        stored = datetime.fromisoformat(job["next_run_at"])
        expected = datetime.now(timezone.utc) + timedelta(minutes=60)
        self.assertLess(abs((stored - expected).total_seconds()), 10, job["next_run_at"])

    # -- 1. flag off: no re-fire -----------------------------------------------------------

    def test_flag_off_leaves_the_natural_next_slot(self) -> None:
        self._job()
        self.assertTrue(self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1"))
        job = self._get()
        self._assert_natural_next(job)
        self.assertNotIn("resume_attempts", job)
        self.assertNotIn("last_resume", job)
        self.assertEqual(6, job["repeat"]["completed"])  # a plain failed fire still counts

    # -- 2. flag on: the cut occurrence is due again ---------------------------------------

    def test_flag_on_re_arms_the_consumed_occurrence_without_counting_it(self) -> None:
        self._job(resume_after_restart=True)
        self.assertTrue(self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1"))
        job = self._get()
        self.assertEqual(self.consumed, job["next_run_at"])
        self.assertEqual(1, job["resume_attempts"])
        self.assertEqual("exec1", job["last_resume"]["of"])
        self.assertEqual(1, job["last_resume"]["attempt"])
        self.assertIn("at", job["last_resume"])
        # The cut attempt did not complete the occurrence; the re-fire will count it once.
        self.assertEqual(5, job["repeat"]["completed"])

    # -- 3. the successor fires it once and the occurrence completes once --------------------

    def test_successor_due_scan_fires_the_same_occurrence_once(self) -> None:
        self._job(resume_after_restart=True)
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")

        due = self.jobs.get_due_jobs()
        self.assertEqual(["job1"], [d["id"] for d in due])
        self.assertEqual(self.consumed, due[0].get("_scheduled_instant"))

        self.assertTrue(self.jobs.claim_job_for_fire("job1"))

        self.assertTrue(self.jobs.mark_job_run("job1", True, execution_id="exec2"))
        job = self._get()
        self.assertEqual(6, job["repeat"]["completed"])  # the occurrence counts exactly once
        self.assertNotIn("resume_attempts", job)
        self.assertEqual("exec1", job["last_resume"]["of"])  # sticky audit survives success
        self._assert_natural_next(job)

    # -- 4. one cut, two marks: the dying gateway's no-id mark and the successor's reconcile ----

    def test_the_two_marks_of_one_cut_count_once(self) -> None:
        """One drain marks the same cut twice; only one ``resume_attempt`` may be spent.

        Measured 2026-11-29 (§7.14 of the drill evidence): the dying gateway's
        worker-exit mark has no execution id (``fire ?``), and the successor's receipt
        recovery then names the same execution for the same consumed slot. That is one cut.
        """
        self._job(resume_after_restart=True)
        # The dying gateway's mark cannot name the execution.
        self.jobs.mark_job_run("job1", False, "interrupted")
        job = self._get()
        self.assertEqual(1, job["resume_attempts"])
        self.assertEqual(self.consumed, job["next_run_at"])
        self.assertEqual(self.consumed, job["last_resume"]["slot"])
        self.assertIsNone(job["last_resume"]["of"])

        # The successor's receipt recovery marks the same execution and the same consumed slot.
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self.assertEqual(1, job["resume_attempts"], "one cut is one resume_attempt")
        self.assertEqual("exec1", job["last_resume"]["of"])  # the id-carrying mark names it
        self.assertEqual(1, job["last_resume"]["attempt"])
        self.assertEqual(self.consumed, job["next_run_at"])
        self.assertEqual(5, job["repeat"]["completed"])  # neither mark completed anything

        # One re-fire is planned for that instant, and completing it counts the occurrence once.
        due = self.jobs.get_due_jobs()
        self.assertEqual(["job1"], [d["id"] for d in due])
        self.assertEqual(self.consumed, due[0].get("_scheduled_instant"))
        self.assertTrue(self.jobs.claim_job_for_fire("job1"))
        self.assertTrue(self.jobs.mark_job_run("job1", True, execution_id="exec2"))
        job = self._get()
        self.assertEqual(6, job["repeat"]["completed"])
        self.assertNotIn("resume_attempts", job)
        self.assertEqual("exec1", job["last_resume"]["of"])
        self._assert_natural_next(job)

    def test_the_second_mark_coalesces_after_the_successor_claimed_the_slot(self) -> None:
        """The real successor order: no-id mark, then the due scan's claim, then the id mark.

        Measured 2026-11-30 (§7.15): the dying gateway marks the cut with no execution id,
        then the successor's due scan claims the re-armed slot — ``claim_job_for_fire``
        advances ``next_run_at`` to the natural next slot before the receipt recovery marks
        the same execution. A discriminator keyed on ``next_run_at`` therefore missed the
        second mark and spent a second attempt on one cut (journal ``resume 1/3`` then
        ``resume 2/3``). The audit pair is the discriminator: same ``last_resume.slot`` and
        the same execution id is the same cut.
        """
        self._job(resume_after_restart=True)
        # The dying gateway's mark cannot name the execution; it re-arms the cut occurrence.
        self.jobs.mark_job_run("job1", False, "interrupted")
        job = self._get()
        self.assertEqual(1, job["resume_attempts"])
        self.assertEqual(self.consumed, job["next_run_at"])

        # The successor's due scan claims that slot first; the claim advances next_run_at to
        # the natural next slot, so the stored value is no longer the consumed instant.
        self.assertTrue(self.jobs.claim_job_for_fire("job1"))
        job = self._get()
        self.assertNotEqual(self.consumed, job["next_run_at"])

        # The receipt recovery now names the cut execution for the same consumed slot.
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self.assertEqual(1, job["resume_attempts"], "one cut is one resume_attempt")
        self.assertEqual("exec1", job["last_resume"]["of"])
        self.assertEqual(1, job["last_resume"]["attempt"])
        self.assertEqual(self.consumed, job["next_run_at"])  # the re-arm still stands
        self.assertEqual(5, job["repeat"]["completed"])  # neither mark completed anything

        # The successor fires the slot exactly once and completing it counts the occurrence once.
        due = self.jobs.get_due_jobs()
        self.assertEqual(["job1"], [d["id"] for d in due])
        self.assertEqual(self.consumed, due[0].get("_scheduled_instant"))
        self.assertTrue(self.jobs.claim_job_for_fire("job1"))
        self.assertTrue(self.jobs.mark_job_run("job1", True, execution_id="exec2"))
        job = self._get()
        self.assertEqual(6, job["repeat"]["completed"])
        self.assertNotIn("resume_attempts", job)
        self.assertEqual("exec1", job["last_resume"]["of"])
        self._assert_natural_next(job)

    def test_a_re_fire_cut_after_the_claim_earns_its_own_attempt(self) -> None:
        """A different execution at the same slot is a new cut, even after a claim advanced it."""
        self._job(resume_after_restart=True)
        # Cut A: the no-id mark, the successor's claim, then the receipt recovery of A.
        self.jobs.mark_job_run("job1", False, "interrupted")
        self.assertTrue(self.jobs.claim_job_for_fire("job1"))
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        self.assertEqual(1, self._get()["resume_attempts"])

        # The re-fire itself is claimed and cut: a different execution at the same slot.
        due = self.jobs.get_due_jobs()
        self.assertEqual(self.consumed, due[0].get("_scheduled_instant"))
        self.assertTrue(self.jobs.claim_job_for_fire("job1"))
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec2")
        job = self._get()
        self.assertEqual(2, job["resume_attempts"], "a cut re-fire earns its own attempt")
        self.assertEqual("exec2", job["last_resume"]["of"])
        self.assertEqual(2, job["last_resume"]["attempt"])
        self.assertEqual(self.consumed, job["next_run_at"])
        self.assertEqual(5, job["repeat"]["completed"])

    # -- 5. the cap: three re-fires, then a named exhaustion -------------------------------

    def test_three_re_fires_then_resume_exhausted(self) -> None:
        self._job(resume_after_restart=True)
        for attempt in (1, 2, 3):
            self.jobs.mark_job_run("job1", False, "interrupted", execution_id=f"exec{attempt}")
            job = self._get()
            self.assertEqual(self.consumed, job["next_run_at"], f"attempt {attempt}")
            self.assertEqual(attempt, job["resume_attempts"], f"attempt {attempt}")
            self.assertEqual(5, job["repeat"]["completed"])

        # The fourth failed fire finds the cap reached: the natural slot stands, the dropped
        # occurrence is named, and no further re-fire is planned.
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec4")
        job = self._get()
        self.assertEqual(3, job["resume_attempts"])
        self._assert_natural_next(job)
        self.assertIn("resume_exhausted", job["last_error"])
        self.assertIn("resume_exhausted", job["last_failure"]["detail"])

    def test_a_capped_failure_without_a_dispatch_stamp_names_no_occurrence(self) -> None:
        """A capped mark with neither stamp cannot name a cut; it must not say "occurrence None"."""
        natural = (self.now + timedelta(minutes=59)).replace(microsecond=0).isoformat()
        self._job(resume_after_restart=True, resume_attempts=3,
                  last_resume={"of": "exec3", "slot": self.consumed,
                               "at": self.now.isoformat(), "attempt": 3},
                  next_run_at=natural, last_dispatch=None, pending_slot=None)
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec4")
        job = self._get()
        self.assertEqual(3, job["resume_attempts"])
        self._assert_natural_next(job)
        self.assertIn("resume_exhausted", job["last_error"])
        self.assertIn("named no occurrence", job["last_error"])
        self.assertNotIn("occurrence None", job["last_error"])

    # -- 6. a queued/delivered send is never duplicated ------------------------------------

    def test_queued_delivery_suppresses_the_re_fire(self) -> None:
        self._job(resume_after_restart=True,
                  last_delivery_queued={"canonical": {"status": "queued", "execution_id": "exec1"}})
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self._assert_natural_next(job)
        self.assertNotIn("resume_attempts", job)
        self.assertNotIn("last_resume", job)
        self.assertEqual("delivery_queued", job["resume_skipped"]["reason"])

    # -- 7. a run-now and a one-shot are not scheduled occurrences -------------------------

    def test_a_manual_extra_fire_is_untouched(self) -> None:
        future = (self.now + timedelta(minutes=30)).replace(microsecond=0).isoformat()
        self._job(
            resume_after_restart=True,
            next_run_at=future,
            fire_claim={"at": self.now.isoformat(), "by": "probe-host:token", "extra_slot": future},
        )
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self.assertEqual(future, job["next_run_at"])
        self.assertNotIn("resume_attempts", job)
        self.assertNotIn("last_resume", job)
        self.assertEqual(5, job["repeat"]["completed"])

    def test_a_manual_run_does_not_consume_a_pending_re_fire(self) -> None:
        """A run-now that succeeds leaves the owed re-fire's counter and audit in place."""
        future = (self.now + timedelta(minutes=30)).replace(microsecond=0).isoformat()
        self._job(
            resume_after_restart=True,
            resume_attempts=1,
            last_resume={"of": "exec0", "at": self.now.isoformat(), "attempt": 1},
            next_run_at=future,
            fire_claim={"at": self.now.isoformat(), "by": "probe-host:token", "extra_slot": future},
        )
        self.jobs.mark_job_run("job1", True, execution_id="exec1")
        job = self._get()
        self.assertEqual(1, job["resume_attempts"])
        self.assertEqual("exec0", job["last_resume"]["of"])
        self.assertEqual(future, job["next_run_at"])

    def test_a_fire_without_a_dispatch_stamp_plans_no_re_fire(self) -> None:
        """Neither last_dispatch nor pending_slot: the occurrence cannot be named, so no re-fire."""
        natural = (self.now + timedelta(minutes=59)).replace(microsecond=0).isoformat()
        self._job(resume_after_restart=True, next_run_at=natural,
                  last_dispatch=None, pending_slot=None)
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self._assert_natural_next(job)  # never the stored (next) slot fired early
        self.assertNotIn("resume_attempts", job)
        self.assertNotIn("last_resume", job)

    def test_a_one_shot_is_untouched(self) -> None:
        self._job(
            resume_after_restart=True,
            schedule={"kind": "once", "run_at": self.consumed, "display": "once"},
            repeat={"times": 1, "completed": 0},
        )
        self.jobs.mark_job_run("job1", False, "interrupted", execution_id="exec1")
        job = self._get()
        self.assertIsNone(job["next_run_at"])
        self.assertNotIn("resume_attempts", job)
        self.assertNotIn("last_resume", job)

    # -- 8. storage and the tracked artifact ------------------------------------------------

    def test_the_store_round_trips_the_flag_without_a_migration(self) -> None:
        self._job()
        self.assertIsNone(self._get().get("resume_after_restart"))
        updated = self.jobs.update_job("job1", {"resume_after_restart": True})
        self.assertIs(True, updated.get("resume_after_restart"))
        job = self._get()
        self.assertIs(True, job.get("resume_after_restart"))
        # The rest of the record survives: this is an ordinary field, not a schema change.
        self.assertEqual("probe", job["name"])
        self.assertEqual("say something", job["prompt"])
        raw = self.jobs._current_cron_store().jobs_file.read_text(encoding="utf-8")
        self.assertIn('"resume_after_restart": true', raw)


@unittest.skipUnless(have_checkout() and PATCH.is_file(), "needs the checkout and patch 0003")
class PatchArtifactTests(unittest.TestCase):
    """The artifact applies, is idempotent and reverses — and the checker accepts its path."""

    def test_apply_patches_round_trip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="odile-resume-patch-") as tmp:
            checkout = Path(tmp) / "checkout"
            (checkout / "cron").mkdir(parents=True)
            shutil.copyfile(CHECKOUT / "cron" / "jobs.py", checkout / "cron" / "jobs.py")
            git = ["git", "-C", str(checkout), "-c", "user.email=t@example.invalid",
                   "-c", "user.name=t"]
            env = clean_env()
            subprocess.run(["git", "init", "-q", str(checkout)], check=True, env=env)
            # The deployed copy carries the patch; reverse it so the fixture starts pristine.
            subprocess.run(["git", "-C", str(checkout), "apply", "--reverse", str(PATCH)],
                           check=True, env=env)
            subprocess.run([*git, "add", "."], check=True, env=env)
            subprocess.run([*git, "commit", "-qm", "pre-patch"], check=True, env=env)

            tool = Path(tmp) / "deploy" / "hermes-gateway"
            shutil.copytree(DEPLOY, tool)
            for other in (tool / "patches").glob("*.patch"):
                if other.name != PATCH.name:
                    other.unlink()
            before = (checkout / "cron" / "jobs.py").read_bytes()

            dry = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout),
                                  "--dry-run"], capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, dry.returncode, dry.stderr)
            self.assertIn("would apply", dry.stdout)
            self.assertEqual(before, (checkout / "cron" / "jobs.py").read_bytes())

            first = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout)],
                                   capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, first.returncode, first.stderr)
            self.assertIn("applied", first.stdout)
            second = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout)],
                                    capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, second.returncode, second.stderr)
            self.assertIn("already applied", second.stdout)
            self.assertEqual((CHECKOUT / "cron" / "jobs.py").read_bytes(),
                             (checkout / "cron" / "jobs.py").read_bytes())

            revert = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout),
                                     "--reverse"], capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, revert.returncode, revert.stderr)
            self.assertEqual(before, (checkout / "cron" / "jobs.py").read_bytes())

    def test_the_checker_accepts_the_new_path_row(self) -> None:
        done = run_tool("--checkout", "/nonexistent/hermes-agent")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("SKIP checkout", done.stdout)
        self.assertIn("cron/jobs.py", done.stdout)

    @unittest.skipUnless(checkout_carries_patch(), "needs the checkout carrying patch 0003")
    def test_the_checker_is_green_on_the_deployed_checkout(self) -> None:
        done = run_tool()
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
