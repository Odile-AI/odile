#!/usr/bin/python3
"""Two uids on one host must be able to share the gate lock, in ticket order.

`tools/check_lock.py` serialises `make check` across worktrees on one host.
The lock file lives in a world-writable directory and is owned by whichever uid
ran the gate first, so the next uid has to be able to take it as well. On
2026-11-15 the live file was `root:root 0644`, and a suite running as any other
uid died with an uncaught `PermissionError` before the gate started -- the
opposite of "host-wide".

These tests drive the helper as two real uids, in both orders (root holder with
a nobody waiter, and the reverse), and pin the two mechanisms that make it
work: a creating holder leaves the file open to every uid, and a legacy `0644`
file falls back to `O_RDONLY` because `flock(2)` does not need write access.
The timeout is now the *queue cap* (rc 69) and caller-gone stays 75; the
re-entrant (`ODILE_CHECK_LOCK`) contract stays pinned too, so a fix cannot buy
a second uid the lock by deadlocking the gate.

The ticket queue is pinned in `TicketQueueTest`: waiters run in ascending
ticket order, a dead waiter's ticket does not block the next caller, the cap
names the holder and its elapsed hold, and a wrapper killed by SIGKILL keeps
the lock until the suite it started exits. The holder's *name* comes from
`/proc/locks`, never from a lock file that may still hold the previous
holder's stamp: both a raw `flock(1)` holder and a read-only other-uid holder
write nothing, and the tests below cover each over a stale stamp.

`GateScratchTest` pins the run scratch. `/tmp` on the HQ box is a 7.6 GB
tmpfs, and a full suite wrote restic packs, sqlite databases and pytest roots
there until a sibling suite's scratch filled it and two gate runs went red on a
green tree (2026-11-28). The gate therefore creates one directory per run under
a root on a real filesystem, exports it as `TMPDIR`/`TMP`/`TEMP`, prints it,
and removes it; a `TMPDIR` that names a tmpfs is ignored, because a tmpfs is
host memory, not the volume the suite needs.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "tools" / "check_lock.py"
PYTHON = "/usr/bin/python3"
NOBODY = 65534
WAIT_LINE = "waiting for another make check (pid "
CAP_EXIT = 69
CALLER_GONE_EXIT = 75
# Every helper run below starts from a clean slate: the gate's own variables
# (a nested run inherits the enclosing lock, scratch and event log) and the
# three temp variables, so a test's `tempfile` use is the helper's own choice,
# not the outer gate's.
SCRUB = ("ODILE_CHECK_LOCK", "ODILE_GATE_EVENT_LOG", "ODILE_GATE_PARENT_PID",
         "ODILE_GATE_TMP", "ODILE_GATE_TMPDIR", "TMPDIR", "TMP", "TEMP")
DEFAULT_GATE_TMP = "/var/tmp"

# A suite's own witness: where Python's temp files land, and the three
# variables a non-Python child (`mktemp -d`, restic) would read. `mkstemp`
# follows `tempfile.gettempdir()`, the same path the gate must keep off a
# tmpfs. The size argument lets the test ask for more than a tiny mount holds.
GATE_PROBE = (
    "import json, os, sys, tempfile\n"
    "handle, path = tempfile.mkstemp(prefix='odile-probe-')\n"
    "os.close(handle)\n"
    "with open(path, 'wb') as blob:\n"
    "    blob.write(b'x' * int(sys.argv[1]))\n"
    "print(json.dumps({'gettempdir': tempfile.gettempdir(),\n"
    "                  'probe': path,\n"
    "                  'env': {k: os.environ.get(k)\n"
    "                          for k in ('TMPDIR', 'TMP', 'TEMP', 'ODILE_GATE_TMPDIR')}}))\n"
)

# The holder's command: prove the lock is held (a marker the waiter cannot
# mistake for anything else), then keep it a moment so the waiter must queue.
HOLDER = ("import pathlib, sys, time\n"
          "pathlib.Path(sys.argv[1]).write_text('held')\n"
          "time.sleep(float(sys.argv[2]))\n")

# A holder outside the queue, like `flock(1)`: it takes the lock and writes no
# pid into the lock file, so only `/proc/locks` names it. The marker carries its
# pid so the test can prove the kernel and the process agree.
RAW_HOLDER = (
    "import fcntl, os, pathlib, sys, time\n"
    "fd = os.open(sys.argv[1], os.O_RDWR)\n"
    "fcntl.flock(fd, fcntl.LOCK_EX)\n"
    "pathlib.Path(sys.argv[2]).write_text(str(os.getpid()))\n"
    "time.sleep(float(sys.argv[3]))\n"
)

# A suite that leaves a timestamped line in a shared file while it holds the
# lock, sleeps, then leaves another. The line order is the acquisition order,
# and no two ranges may overlap if mutual exclusion holds.
RECORDER = (
    "import pathlib, sys, time\n"
    "path = pathlib.Path(sys.argv[1]); label = sys.argv[2]\n"
    "with path.open('a') as handle:\n"
    "    handle.write(f'{label} start {time.monotonic():.3f}\\n'); handle.flush()\n"
    "time.sleep(0.2)\n"
    "with path.open('a') as handle:\n"
    "    handle.write(f'{label} end {time.monotonic():.3f}\\n'); handle.flush()\n"
)


def _can_switch_uids() -> bool:
    return os.geteuid() == 0 and shutil.which("setpriv") is not None


@unittest.skipUnless(_can_switch_uids(), "needs root and setpriv to run a second uid")
class TwoUidLockTest(unittest.TestCase):
    """Drive the real helper under root and nobody."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-check-lock-", dir="/var/tmp"))
        # nobody has to create the lock file here, and traverse the copy.
        self.tmp.chmod(0o777)
        self.helper = self.tmp / "check_lock.py"
        shutil.copyfile(HELPER, self.helper)
        self.helper.chmod(0o755)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items()
               if key not in SCRUB}
        env["HOME"] = str(self.tmp)
        # The helper's run scratch lands in this test's own root, which
        # tearDown removes: a wrapper killed by SIGKILL cannot remove it.
        env["ODILE_GATE_TMP"] = str(self.tmp)
        if extra:
            env.update(extra)
        return env

    def command(self, lock: Path, argv: list[str], *, uid: int | None = None,
                wait: int = 120) -> list[str]:
        cmd = [PYTHON, str(self.helper), "--lock", str(lock), "--wait", str(wait), "--"] + argv
        if uid is not None:
            cmd = [str(shutil.which("setpriv")),
                   f"--reuid={uid}", f"--regid={uid}", "--clear-groups"] + cmd
        return cmd

    def wait_for(self, path: Path, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        while not path.exists():
            if time.monotonic() >= deadline:
                self.fail(f"the holder never wrote {path}")
            time.sleep(0.02)

    def take_pair(self, lock: Path, holder_uid: int | None, waiter_uid: int | None) -> None:
        """One uid holds the lock, the other queues and then runs."""
        marker = self.tmp / "held"
        holder = subprocess.Popen(
            self.command(lock, [PYTHON, "-c", HOLDER, str(marker), "5"], uid=holder_uid),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env())
        try:
            self.wait_for(marker)
            waiter = subprocess.run(
                self.command(lock, [PYTHON, "-c", "pass"], uid=waiter_uid),
                capture_output=True, text=True, timeout=120, env=self.env())
            holder_out, holder_err = holder.communicate(timeout=120)
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.communicate()
        self.assertEqual(holder.returncode, 0, holder_err)
        self.assertEqual(waiter.returncode, 0, waiter.stderr)
        self.assertIn(WAIT_LINE, waiter.stdout,
                      f"the waiter did not announce the queue: {waiter.stdout!r}")
        self.assertIn(f"(pid {holder.pid})", waiter.stdout,
                      f"the wait line does not name the holder: {waiter.stdout!r}")

    def test_a_root_holder_queues_a_nobody_waiter(self) -> None:
        self.take_pair(self.tmp / "lock", holder_uid=None, waiter_uid=NOBODY)

    def test_a_nobody_holder_queues_a_root_waiter(self) -> None:
        self.take_pair(self.tmp / "lock", holder_uid=NOBODY, waiter_uid=None)

    def test_a_legacy_root_owned_0644_lock_does_not_block_another_uid(self) -> None:
        """The defect exactly: a file root left behind at 0644."""
        lock = self.tmp / "lock"
        os.close(os.open(lock, os.O_RDWR | os.O_CREAT, 0o644))
        lock.chmod(0o644)  # defeat this process's umask
        info = lock.stat()
        self.assertEqual(info.st_uid, 0)
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o644)

        result = subprocess.run(
            self.command(lock, [PYTHON, "-c", "pass"], uid=NOBODY),
            capture_output=True, text=True, timeout=120, env=self.env())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_cap_names_a_read_only_holder_over_a_stale_stamp(self) -> None:
        """A holder that cannot write the file is still named by the kernel.

        The legacy `0644` path makes the nobody holder take `O_RDONLY`, so it
        records no pid and the file keeps root's old stamp. The cap must name
        the live holder and say the elapsed time is unknown, not report root's
        stale hold.
        """
        lock = self.tmp / "lock"
        lock.write_text(f"31337 {time.time() - 50:.3f}\n")
        lock.chmod(0o644)
        marker = self.tmp / "suite"
        suite = (f"import pathlib, time\n"
                 f"pathlib.Path({str(marker)!r}).write_text('held')\n"
                 f"time.sleep(30)\n")
        holder = subprocess.Popen(
            self.command(lock, [PYTHON, "-c", suite], uid=NOBODY),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env())
        try:
            self.wait_for(marker)
            result = subprocess.run(
                self.command(lock, [PYTHON, "-c", "pass"], wait=1),
                capture_output=True, text=True, timeout=60, env=self.env())
        finally:
            holder.terminate()
            holder.communicate(timeout=30)
        self.assertEqual(result.returncode, CAP_EXIT, result.stderr)
        self.assertIn(f"pid {holder.pid}", result.stderr,
                      f"the cap did not name the read-only holder: {result.stderr!r}")
        self.assertNotIn("pid 31337 has held", result.stderr,
                         "the cap named root's stale stamp")
        self.assertIn("an unknown time", result.stderr,
                      "a holder that wrote no epoch has no known elapsed time")
        self.assertIsNone(re.search(r"for \d+\.\ds", result.stderr),
                          f"the cap reported a stale elapsed hold: {result.stderr!r}")

    def test_the_creating_holder_opens_the_lock_to_every_uid(self) -> None:
        """A restrictive umask must not make the file uid-private."""
        lock = self.tmp / "lock"
        result = subprocess.run(
            self.command(lock, [PYTHON, "-c", "pass"]),
            capture_output=True, text=True, timeout=120, env=self.env(),
            preexec_fn=lambda: os.umask(0o077))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(stat.S_IMODE(lock.stat().st_mode), 0o666)


class LockContractTest(unittest.TestCase):
    """The queueing contracts a second uid must not break."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-check-lock-", dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "lock"

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items()
               if key not in SCRUB}
        env["HOME"] = str(self.tmp)
        # The helper's run scratch lands in this test's own root, which
        # tearDown removes: a wrapper killed by SIGKILL cannot remove it.
        env["ODILE_GATE_TMP"] = str(self.tmp)
        if extra:
            env.update(extra)
        return env

    def command(self, argv: list[str], *, wait: int) -> list[str]:
        return [PYTHON, str(HELPER), "--lock", str(self.lock),
                "--wait", str(wait), "--"] + argv

    def hold(self) -> int:
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(os.close, fd)
        return fd

    def test_a_waiter_that_times_out_exits_cap_without_running_the_command(self) -> None:
        self.hold()
        marker = self.tmp / "ran"
        result = subprocess.run(
            self.command([PYTHON, "-c",
                          "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('ran')",
                          str(marker)], wait=1),
            capture_output=True, text=True, timeout=120, env=self.env())
        self.assertEqual(result.returncode, CAP_EXIT, result.stderr)
        self.assertIn(WAIT_LINE, result.stdout)
        self.assertIn("gave up ticket", result.stderr)
        self.assertIn("the suite never started", result.stderr)
        self.assertFalse(marker.exists(), "the command ran without the lock")

    def test_a_nested_invocation_trusts_the_enclosing_holder(self) -> None:
        self.hold()
        marker = self.tmp / "ran"
        result = subprocess.run(
            self.command([PYTHON, "-c",
                          "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('ran')",
                          str(marker)], wait=1),
            capture_output=True, text=True, timeout=120,
            env=self.env({"ODILE_CHECK_LOCK": str(self.lock)}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), "the nested run did not reach its command")
        self.assertNotIn(WAIT_LINE, result.stdout,
                         "the nested run queued on a lock it already holds")


class QueueInstrumentTest(unittest.TestCase):
    """The wait journal and the caller's pid — the two ODL-346 instruments."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-check-queue-", dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "lock"
        self.journal = self.tmp / "journal.jsonl"

    def env(self) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items()
               if key not in SCRUB}
        env["HOME"] = str(self.tmp)
        # The helper's run scratch lands in this test's own root, which
        # tearDown removes: a wrapper killed by SIGKILL cannot remove it.
        env["ODILE_GATE_TMP"] = str(self.tmp)
        return env

    def command(self, marker: Path, *, wait: int = 30,
                parent: int | None = None) -> list[str]:
        command = [PYTHON, str(HELPER), "--lock", str(self.lock),
                   "--wait", str(wait), "--event-log", str(self.journal)]
        if parent is not None:
            command += ["--parent-pid", str(parent)]
        return command + ["--", PYTHON, "-c",
                          "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('ran')",
                          str(marker)]

    def records(self) -> list[dict]:
        if not self.journal.exists():
            return []
        return [json.loads(line) for line in self.journal.read_text().splitlines() if line]

    def test_the_journal_records_the_exact_wait_and_the_holder(self) -> None:
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.write(fd, f"{os.getpid()} {time.time():.3f}\n".encode("ascii"))
        os.lseek(fd, 0, os.SEEK_SET)

        def release() -> None:
            try:
                os.close(fd)
            except OSError:
                pass  # the timer already released it

        self.addCleanup(release)
        timer = threading.Timer(1.2, release)
        timer.start()
        self.addCleanup(timer.cancel)
        marker = self.tmp / "ran"
        result = subprocess.run(self.command(marker), capture_output=True, text=True,
                                timeout=120, env=self.env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists())
        rows = self.records()
        tickets = [row for row in rows if row["event"] == "ticket"]
        self.assertEqual(len(tickets), 1, rows)
        self.assertEqual(tickets[0]["ticket"], 1, "the first waiter did not take ticket 1")
        acquire = [row for row in rows if row["event"] == "acquire"]
        self.assertEqual(len(acquire), 1, rows)
        self.assertEqual(acquire[0]["outcome"], "acquired")
        self.assertTrue(acquire[0]["queued"], "the run did not record that it queued")
        self.assertGreaterEqual(acquire[0]["waited_s"], 0.8,
                                "the recorded wait is shorter than the hold")
        self.assertEqual(acquire[0]["holder_pid"], os.getpid(),
                         "the holder pid was not recorded")
        self.assertEqual(acquire[0]["ticket"], 1)
        self.assertEqual(acquire[0]["ahead"], 0)
        self.assertIsNotNone(acquire[0]["holder_s"],
                             "the holder's own epoch stamp was not believed")
        self.assertGreaterEqual(acquire[0]["holder_s"], 0.8,
                                "the recorded hold is shorter than the hold")
        self.assertEqual(stat.S_IMODE(os.stat(self.journal).st_mode) & 0o666, 0o666,
                         "the journal is not appendable by the next uid")

    def test_a_waiter_leaves_the_queue_when_its_caller_dies(self) -> None:
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(os.close, fd)
        parent = subprocess.Popen(["/bin/sleep", "30"])
        threading.Timer(0.6, parent.terminate).start()
        marker = self.tmp / "ran"
        started = time.monotonic()
        result = subprocess.run(self.command(marker, parent=parent.pid),
                                capture_output=True, text=True, timeout=30, env=self.env())
        parent.wait(timeout=10)
        self.assertEqual(result.returncode, CALLER_GONE_EXIT, result.stderr)
        self.assertLess(time.monotonic() - started, 10, "the waiter did not notice")
        self.assertFalse(marker.exists(), "the command ran after its caller died")
        self.assertIn("is gone", result.stderr)
        acquire = [row for row in self.records() if row["event"] == "acquire"]
        self.assertEqual(acquire[-1]["outcome"], "caller-gone", self.records())

    def test_a_running_suite_is_stopped_when_its_caller_dies(self) -> None:
        parent = subprocess.Popen(["/bin/sleep", "30"])
        child_pid_file = self.tmp / "child.pid"
        command = [PYTHON, str(HELPER), "--lock", str(self.lock), "--wait", "10",
                   "--parent-pid", str(parent.pid), "--event-log", str(self.journal),
                   "--", "/bin/sh", "-c",
                   f"echo $$ > {child_pid_file}; exec sleep 30"]
        waiter = subprocess.Popen(command, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, env=self.env())
        deadline = time.monotonic() + 20
        while not child_pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(child_pid_file.exists(), "the suite never started")
        child_pid = int(child_pid_file.read_text().strip())
        parent.terminate()
        parent.wait(timeout=10)
        out, _ = waiter.communicate(timeout=20)
        self.assertEqual(waiter.returncode, CALLER_GONE_EXIT, out)
        self.assertIn("stopped the suite", out)
        time.sleep(0.2)
        self.assertFalse(Path(f"/proc/{child_pid}").exists(),
                         "the suite outlived its caller")


class TicketQueueTest(unittest.TestCase):
    """The FIFO queue, the cap, and the lock's lifetime across a SIGKILL."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-check-ticket-", dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "lock"
        self.journal = self.tmp / "journal.jsonl"
        self.order = self.tmp / "order.txt"

    def env(self) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items()
               if key not in SCRUB}
        env["HOME"] = str(self.tmp)
        # The helper's run scratch lands in this test's own root, which
        # tearDown removes: a wrapper killed by SIGKILL cannot remove it.
        env["ODILE_GATE_TMP"] = str(self.tmp)
        return env

    def command(self, label: str, *, wait: int = 60,
                event_log: bool = True) -> list[str]:
        command = [PYTHON, str(HELPER), "--lock", str(self.lock), "--wait", str(wait)]
        if event_log:
            command += ["--event-log", str(self.journal)]
        return command + ["--", PYTHON, "-c", RECORDER, str(self.order), label]

    def hold(self, pid: int | None = None, age: float = 0.0) -> int:
        """A holder outside the queue: a raw flock with a pid+epoch stamp.

        `pid=None` stamps this process, which is the real grantee, so the
        kernel and the file agree. Passing a pid writes a *claim* that does not
        match the holder (the stale-stamp case).
        """
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        writer = os.getpid() if pid is None else pid
        os.write(fd, f"{writer} {time.time() - age:.3f}\n".encode("ascii"))
        os.lseek(fd, 0, os.SEEK_SET)
        self.addCleanup(lambda: self._close(fd))
        return fd

    @staticmethod
    def _close(fd: int) -> None:
        try:
            os.close(fd)
        except OSError:
            pass

    def records(self) -> list[dict]:
        if not self.journal.exists():
            return []
        return [json.loads(line) for line in self.journal.read_text().splitlines() if line]

    def wait_for(self, predicate, timeout: float = 20.0, what: str = "condition") -> None:
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() >= deadline:
                self.fail(f"timed out waiting for {what}: {self.records()}")
            time.sleep(0.02)

    def ticket_of(self, pid: int) -> int:
        rows = [row for row in self.records()
                if row["event"] == "ticket" and row["pid"] == pid]
        self.assertEqual(len(rows), 1, f"no ticket row for {pid}: {self.records()}")
        return rows[0]["ticket"]

    def test_waiters_take_the_lock_in_ticket_order(self) -> None:
        fd = self.hold()
        waiters: list[tuple[str, subprocess.Popen]] = []
        for label in ("a", "b", "c"):
            proc = subprocess.Popen(self.command(label), stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=self.env())
            self.wait_for(lambda pid=proc.pid: any(
                row["event"] == "ticket" and row["pid"] == pid for row in self.records()),
                what=f"the ticket row for {label}")
            waiters.append((label, proc))
        time.sleep(0.1)
        os.close(fd)  # release: the queue must now drain in number order
        outputs = []
        for label, proc in waiters:
            out, err = proc.communicate(timeout=60)
            outputs.append((label, proc.returncode, out, err))
        for label, code, out, err in outputs:
            self.assertEqual(code, 0, f"{label}: {err}")

        ticket_by_pid = {proc.pid: self.ticket_of(proc.pid) for _, proc in waiters}
        text = self.order.read_text()
        acquisitions = [line.split()[0] for line in text.splitlines() if " start " in line]
        self.assertEqual(sorted(acquisitions), ["a", "b", "c"],
                         f"not every waiter ran: {text!r}")
        by_label = {label: ticket_by_pid[proc.pid] for label, proc in waiters}
        tickets = [by_label[label] for label in acquisitions]
        self.assertEqual(tickets, sorted(tickets),
                         f"suites ran out of ticket order: {list(zip(acquisitions, tickets))}")
        self.assertEqual(len(set(tickets)), len(tickets), "two waiters shared a ticket")

        # No overlap: every start is followed by its own end before the next start.
        open_label = None
        for line in text.splitlines():
            label, phase, _stamp = line.split()
            if phase == "start":
                self.assertIsNone(open_label, f"{label} started while {open_label} held the lock")
                open_label = label
            else:
                self.assertEqual(label, open_label, "a suite ended before it started")
                open_label = None
        self.assertIsNone(open_label, "a suite never ended")

        acquire_rows = [row for row in self.records()
                        if row["event"] == "acquire" and row["outcome"] == "acquired"]
        self.assertEqual(len(acquire_rows), 3, self.records())
        self.assertEqual(sorted(row["ticket"] for row in acquire_rows), sorted(tickets))

    def test_a_dead_waiter_does_not_block_the_queue(self) -> None:
        fd = self.hold()
        dead = subprocess.Popen(self.command("dead", wait=120), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env())
        self.wait_for(lambda: any(row["event"] == "ticket" and row["pid"] == dead.pid
                                  for row in self.records()), what="the dead waiter's ticket")
        dead_ticket = self.ticket_of(dead.pid)
        dead.kill()
        dead.communicate(timeout=10)
        live = subprocess.Popen(self.command("live", wait=30), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env())
        self.wait_for(lambda: any(row["event"] == "ticket" and row["pid"] == live.pid
                                  for row in self.records()), what="the second waiter's ticket")
        self.assertEqual(self.ticket_of(live.pid), dead_ticket + 1)
        os.close(fd)
        out, err = live.communicate(timeout=30)
        self.assertEqual(live.returncode, 0, err)
        self.assertIn("live start", self.order.read_text())

    def test_the_cap_names_the_holder_and_its_elapsed_hold(self) -> None:
        self.hold(age=120)
        result = subprocess.run(self.command("never", wait=2), capture_output=True,
                                text=True, timeout=30, env=self.env())
        self.assertEqual(result.returncode, CAP_EXIT, result.stderr)
        self.assertIn("gave up ticket", result.stderr)
        self.assertIn(f"pid {os.getpid()}", result.stderr)
        self.assertIn("the suite never started", result.stderr)
        match = re.search(r"for (\d+\.\d)s", result.stderr)
        self.assertIsNotNone(match, result.stderr)
        assert match is not None
        self.assertGreaterEqual(float(match.group(1)), 100.0,
                                "the message does not report the holder's elapsed hold")
        self.assertFalse(self.order.exists(), "the command ran after the cap")
        cap = [row for row in self.records()
               if row["event"] == "acquire" and row["outcome"] == "timeout"]
        self.assertEqual(len(cap), 1, self.records())
        self.assertEqual(cap[0]["code"], CAP_EXIT)
        self.assertEqual(cap[0]["holder_pid"], os.getpid())
        self.assertGreaterEqual(cap[0]["holder_s"], 100.0)
        self.assertEqual(cap[0]["ticket"], 1)

    def test_the_cap_names_a_raw_flock_holder_from_the_kernel(self) -> None:
        """A `flock(1)` holder writes no pid; /proc/locks still names it."""
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(self._close, fd)
        result = subprocess.run(self.command("never", wait=1), capture_output=True,
                                text=True, timeout=30, env=self.env())
        self.assertEqual(result.returncode, CAP_EXIT, result.stderr)
        self.assertIn(f"pid {os.getpid()}", result.stderr,
                      "the cap did not name the kernel's flock holder")
        cap = [row for row in self.records()
               if row["event"] == "acquire" and row["outcome"] == "timeout"]
        self.assertEqual(cap[-1]["holder_pid"], os.getpid())

    def test_the_cap_names_a_raw_holder_over_a_stale_stamp(self) -> None:
        """The host's file always holds the *previous* holder's pid and epoch.

        A raw `flock(1)` holder writes nothing, so a cap that trusts the file
        names a dead pid with a dead elapsed time. The kernel names the truth.
        """
        self.lock.write_text(f"424242 {time.time() - 400:.3f}\n")
        self.lock.chmod(0o666)
        marker = self.tmp / "raw.pid"
        raw = subprocess.Popen(
            [PYTHON, "-c", RAW_HOLDER, str(self.lock), str(marker), "30"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.wait_for(marker.exists, what="the raw holder to take the lock")
            raw_pid = int(marker.read_text())
            self.assertEqual(raw_pid, raw.pid, "the marker and the process disagree")
            result = subprocess.run(self.command("never", wait=1), capture_output=True,
                                    text=True, timeout=30, env=self.env())
        finally:
            raw.terminate()
            raw.communicate(timeout=10)
        self.assertEqual(result.returncode, CAP_EXIT, result.stderr)
        self.assertIn(f"pid {raw_pid}", result.stderr,
                      "the cap named the file's stale stamp, not the kernel's holder")
        self.assertNotIn("pid 424242 has held", result.stderr, "the cap named a dead pid")
        self.assertIn("an unknown time", result.stderr,
                      "an unstamped holder's elapsed time must not be invented")
        self.assertIsNone(re.search(r"for \d+\.\ds", result.stderr),
                          f"the cap reported a stale elapsed hold: {result.stderr!r}")
        cap = [row for row in self.records()
               if row["event"] == "acquire" and row["outcome"] == "timeout"]
        self.assertEqual(cap[-1]["holder_pid"], raw_pid)
        self.assertIsNone(cap[-1]["holder_s"])

    def test_a_killed_wrapper_keeps_the_lock_until_its_suite_exits(self) -> None:
        """The flock follows the suite, not the killed wrapper (no second suite)."""
        marker = self.tmp / "suite-started"
        done = self.tmp / "suite-done"
        script = (f"import pathlib, time\n"
                  f"pathlib.Path({str(marker)!r}).write_text('held')\n"
                  f"time.sleep(3)\n"
                  f"pathlib.Path({str(done)!r}).write_text('done')\n")
        wrapper = subprocess.Popen(
            [PYTHON, str(HELPER), "--lock", str(self.lock), "--wait", "30",
             "--event-log", str(self.journal), "--", PYTHON, "-c", script],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env())
        self.wait_for(marker.exists, what="the suite to start")
        wrapper.kill()
        wrapper.wait(timeout=10)
        # `communicate` here would wait for the orphan's inherited pipe ends too.
        assert wrapper.stdout is not None and wrapper.stderr is not None
        wrapper.stdout.close()
        wrapper.stderr.close()
        self.assertFalse(done.exists(), "the suite died with the wrapper")

        second = subprocess.run(self.command("second", wait=1), capture_output=True,
                                text=True, timeout=30, env=self.env())
        self.assertEqual(second.returncode, CAP_EXIT,
                         f"a second suite started while the orphan held the lock: "
                         f"{second.stdout}\n{second.stderr}")
        self.assertNotIn("second start", self.order.read_text()
                         if self.order.exists() else "")

        self.wait_for(done.exists, timeout=15, what="the orphan suite to finish")
        time.sleep(0.5)
        third = subprocess.run(self.command("third", wait=10), capture_output=True,
                               text=True, timeout=30, env=self.env())
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertIn("third start", self.order.read_text())

    def test_the_makefile_cap_is_the_helpers_default(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        helper = HELPER.read_text(encoding="utf-8")
        wanted = re.search(r"^CHECK_LOCK_WAIT \?= (\d+)$", makefile, re.MULTILINE)
        default = re.search(r"^DEFAULT_WAIT = (\d+)$", helper, re.MULTILINE)
        self.assertIsNotNone(wanted, "the Makefile no longer states the queue cap")
        self.assertIsNotNone(default, "check_lock.py no longer states its default cap")
        assert wanted is not None and default is not None
        self.assertEqual(int(wanted.group(1)), int(default.group(1)),
                         "the Makefile cap and check_lock.py's default have drifted")
        self.assertLess(int(wanted.group(1)), 3600,
                        "the cap is back above the old one-hour wait")


class GateScratchTest(unittest.TestCase):
    """The gate's scratch: one real-filesystem directory per run.

    `/tmp` is a 7.6 GB tmpfs on the HQ box, so a suite that writes restic
    packs, sqlite databases or pytest roots there is filling RAM, and a
    sibling's scratch can empty it mid-run: two `make check` runs reddened on a
    green tree on 2026-11-28, every error `database or disk is full` or a
    restic `no space left on device`. The helper now creates one directory per
    run under a root on the volume, exports it as `TMPDIR`/`TMP`/`TEMP`, prints
    it, and removes it; a `TMPDIR` that names a tmpfs is ignored.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-gate-scratch-", dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "lock"
        self.root = self.tmp / "gate-root"
        self.root.mkdir()

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if key not in SCRUB}
        env["HOME"] = str(self.tmp)
        if extra:
            env.update(extra)
        return env

    def command(self, argv: list[str]) -> list[str]:
        return [PYTHON, str(HELPER), "--lock", str(self.lock),
                "--wait", "30", "--"] + argv

    def probe(self, *, size: int = 1024,
              extra_env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess, dict]:
        result = subprocess.run(
            self.command([PYTHON, "-c", GATE_PROBE, str(size)]),
            capture_output=True, text=True, timeout=120, env=self.env(extra_env))
        records = [json.loads(line) for line in result.stdout.splitlines()
                   if line.startswith("{")]
        self.assertEqual(len(records), 1,
                         f"the suite printed no single temp-dir line: {result.stdout!r}\n{result.stderr}")
        return result, records[0]

    def test_the_suite_writes_its_temp_files_on_the_gate_root(self) -> None:
        result, record = self.probe(extra_env={"ODILE_GATE_TMP": str(self.root)})
        self.assertEqual(result.returncode, 0, result.stderr)
        scratch = Path(record["gettempdir"])
        self.assertEqual(scratch.parent, self.root,
                         f"the run scratch is not one directory under ODILE_GATE_TMP: {scratch}")
        self.assertEqual(record["env"],
                         {"TMPDIR": str(scratch), "TMP": str(scratch),
                          "TEMP": str(scratch), "ODILE_GATE_TMPDIR": str(scratch)},
                         "the suite did not see all four scratch variables")
        self.assertEqual(Path(record["probe"]).parent, scratch)
        self.assertFalse(scratch.is_relative_to("/tmp"),
                         f"the gate's scratch is back on the tmpfs: {scratch}")
        self.assertIn(f"gate scratch {scratch}", result.stdout,
                      "the run did not name its scratch on stdout")

    def test_the_run_scratch_is_removed_when_the_suite_exits(self) -> None:
        result, record = self.probe(extra_env={"ODILE_GATE_TMP": str(self.root)})
        self.assertEqual(result.returncode, 0, result.stderr)
        scratch = Path(record["gettempdir"])
        self.assertTrue(scratch.name.startswith("odile-gate-"),
                        f"the run scratch is not recognisable: {scratch}")
        self.assertFalse(scratch.exists(), "the gate left its run scratch behind")
        self.assertEqual(list(self.root.iterdir()), [],
                         "the gate root is not empty after the suite exited")

    def test_a_tmpdir_on_disk_is_used_as_the_parent(self) -> None:
        # The Makefile exports TMPDIR for the recipes check_lock does not wrap;
        # the helper narrows whatever it inherits to one directory per run.
        result, record = self.probe(extra_env={"TMPDIR": str(self.root)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(record["gettempdir"]).parent, self.root)

    def test_a_nested_wrapper_keeps_the_outer_runs_scratch(self) -> None:
        inner = self.command([PYTHON, "-c", GATE_PROBE, "16"])
        result = subprocess.run(self.command(inner), capture_output=True, text=True,
                                timeout=120, env=self.env({"ODILE_GATE_TMP": str(self.root)}))
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r"^make check: gate scratch (\S+) ", result.stdout, re.MULTILINE)
        self.assertIsNotNone(match, f"the outer wrapper named no scratch: {result.stdout!r}")
        assert match is not None
        records = [json.loads(line) for line in result.stdout.splitlines()
                   if line.startswith("{")]
        self.assertEqual(len(records), 1, result.stdout)
        self.assertEqual(records[0]["gettempdir"], match.group(1),
                         "the nested wrapper built a second scratch instead of reusing the run's")
        self.assertFalse(Path(match.group(1)).exists(),
                         "the run scratch survived the outer wrapper")

    @unittest.skipUnless(os.geteuid() == 0, "mounting a tmpfs needs root")
    def test_a_tmpfs_tmpdir_does_not_red_the_suite(self) -> None:
        """The incident in miniature: TMPDIR on a 1 MB tmpfs, a suite needing 4 MB."""
        tiny = self.tmp / "tiny"
        tiny.mkdir()
        try:
            mounted = subprocess.run(
                ["mount", "-t", "tmpfs", "-o", "size=1m", "tmpfs", str(tiny)],
                capture_output=True, text=True, timeout=60)
        except FileNotFoundError:
            self.skipTest("mount(8) is not installed")
        if mounted.returncode != 0:
            self.skipTest(f"cannot mount a tmpfs here: {mounted.stderr.strip()}")
        self.addCleanup(subprocess.run, ["umount", str(tiny)],
                        capture_output=True, timeout=60)
        result, record = self.probe(
            size=4 * 1024 * 1024,
            extra_env={"TMPDIR": str(tiny), "TMP": str(tiny), "TEMP": str(tiny)})
        self.assertEqual(result.returncode, 0,
                         "the suite did not survive a tmpfs TMPDIR:\n"
                         f"{result.stdout}\n{result.stderr}")
        scratch = Path(record["gettempdir"])
        self.assertFalse(scratch.is_relative_to(tiny),
                         f"the gate kept its scratch on the tmpfs: {scratch}")

    def test_the_makefile_exports_the_gate_scratch_to_every_recipe(self) -> None:
        probe = self.tmp / "probe.mk"
        probe.write_text(f"include {ROOT / 'Makefile'}\n"
                         "print-gate-tmp:\n"
                         "\t@printf '%s\\n' \"$$TMPDIR\"\n", encoding="utf-8")
        make = shutil.which("make") or "/usr/bin/make"

        def run(extra: dict[str, str] | None, *arguments: str) -> str:
            result = subprocess.run([make, "-s", "-f", str(probe), "print-gate-tmp",
                                     *arguments], cwd=str(ROOT), capture_output=True,
                                    text=True, timeout=60, env=self.env(extra))
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        self.assertEqual(run(None), DEFAULT_GATE_TMP,
                         "the Makefile leaves a recipe's TMPDIR off the gate's root")
        self.assertEqual(run({"ODILE_GATE_TMP": str(self.root)}), str(self.root),
                         "ODILE_GATE_TMP does not move the Makefile's TMPDIR")
        self.assertEqual(run({"TMPDIR": "/tmp"}), DEFAULT_GATE_TMP,
                         "an inherited TMPDIR from the environment reached a recipe")
        run_scratch = self.root / "run"
        run_scratch.mkdir()
        self.assertEqual(run({"ODILE_GATE_TMPDIR": str(run_scratch)}), str(run_scratch),
                         "a sub-make replaced the enclosing run's scratch with the bare root")
        self.assertEqual(run(None, f"TMPDIR={run_scratch}"), str(run_scratch),
                         "a command-line TMPDIR no longer wins over the Makefile")


class StoppedWhileQueuedTest(unittest.TestCase):
    """A waiter killed while it queues says so, frees its ticket and exits.

    Measured 2026-11-28 (t_3f1fddc2): two transient units running
    `check_lock.py --wait 7200` were reported `Deactivated successfully` at the
    moment the host lock freed, with one `ticket` row, no `acquire` row and no
    `release` row, and the suite never ran. The mechanism is a signal: systemd
    treats a main process killed by SIGTERM as a clean exit (`Result=success`,
    `ExecMainStatus=0`), and the acquire loop used to install its handlers only
    after the lock was taken, so a waiter stopped while queued died silently and
    left its ticket in `<lock>.queue/` all day. Every waiter stopped by SIGTERM
    has to leave the same three traces: a line naming the signal, one `acquire`
    row with `outcome: "stopped"` and the ticket removed.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-check-stopped-", dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "lock"
        self.journal = self.tmp / "journal.jsonl"
        self.marker = self.tmp / "ran"

    def env(self) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items()
               if key not in ("ODILE_CHECK_LOCK", "ODILE_GATE_EVENT_LOG", "ODILE_GATE_PARENT_PID")}
        env["HOME"] = str(self.tmp)
        return env

    def command(self) -> list[str]:
        return [PYTHON, str(HELPER), "--lock", str(self.lock), "--wait", "120",
                "--event-log", str(self.journal), "--", PYTHON, "-c",
                "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('ran')",
                str(self.marker)]

    def hold(self) -> int:
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(self._close, fd)
        return fd

    @staticmethod
    def _close(fd: int) -> None:
        try:
            os.close(fd)
        except OSError:
            pass

    def records(self) -> list[dict]:
        if not self.journal.exists():
            return []
        return [json.loads(line) for line in self.journal.read_text().splitlines() if line]

    def wait_for(self, predicate, timeout: float = 20.0, what: str = "condition") -> None:
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() >= deadline:
                self.fail(f"timed out waiting for {what}: {self.records()}")
            time.sleep(0.02)

    def ticket_of(self, pid: int) -> int:
        rows = [row for row in self.records()
                if row["event"] == "ticket" and row["pid"] == pid]
        self.assertEqual(len(rows), 1, f"no ticket row for {pid}: {self.records()}")
        return rows[0]["ticket"]

    def queue_then_signal(self, signum: int) -> tuple[int, str, str, int]:
        """Queue a waiter behind a held lock, signal it, return its result."""
        fd = self.hold()
        proc = subprocess.Popen(self.command(), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env())
        self.wait_for(lambda: any(row["event"] == "ticket" and row["pid"] == proc.pid
                                  for row in self.records()), what="the waiter's ticket")
        ticket = self.ticket_of(proc.pid)
        self.assertTrue((self.tmp / "lock.queue" / f"{ticket:06d}").exists(),
                        "the waiter's ticket is not visible in the queue")
        proc.send_signal(signum)
        out, err = proc.communicate(timeout=30)
        self._close(fd)
        return proc.returncode, out, err, ticket

    def test_a_stopped_waiter_exits_cap_names_the_signal_and_frees_its_ticket(self) -> None:
        code, out, err, ticket = self.queue_then_signal(signal.SIGTERM)
        self.assertEqual(code, CAP_EXIT,
                         f"a stopped waiter is not 'the gate never started': {out!r} {err!r}")
        self.assertIn("stopped by SIGTERM", err)
        self.assertIn(f"gave up ticket {ticket}", err,
                      f"the message does not name the ticket it abandoned: {err!r}")
        self.assertIn("the suite never started", err)
        self.assertFalse(self.marker.exists(), "the command ran although the waiter was stopped")
        rows = [row for row in self.records() if row["event"] == "acquire"]
        self.assertEqual(len(rows), 1, f"a stopped waiter must leave one row: {self.records()}")
        self.assertEqual(rows[0]["outcome"], "stopped")
        self.assertEqual(rows[0]["signal"], "SIGTERM")
        self.assertEqual(rows[0]["ticket"], ticket)
        self.assertEqual(rows[0]["code"], CAP_EXIT)
        self.assertFalse((self.tmp / "lock.queue" / f"{ticket:06d}").exists(),
                         "the stopped waiter left its ticket in the queue")
        later = subprocess.run(self.command(), capture_output=True, text=True,
                               timeout=30, env=self.env())
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertTrue(self.marker.exists(), "the queue did not drain after the stop")

    def test_every_caught_signal_ends_the_wait_the_same_way(self) -> None:
        """SIGINT and SIGHUP are the same class as the measured SIGTERM."""
        for signum in (signal.SIGINT, signal.SIGHUP):
            with self.subTest(signal=signum.name):
                self.journal.unlink(missing_ok=True)
                self.marker.unlink(missing_ok=True)
                self.lock.unlink(missing_ok=True)
                shutil.rmtree(self.tmp / "lock.queue", ignore_errors=True)
                code, out, err, _ticket = self.queue_then_signal(signum)
                self.assertEqual(code, CAP_EXIT, f"{signum.name}: {out!r} {err!r}")
                self.assertIn(f"stopped by {signum.name}", err)
                self.assertFalse(self.marker.exists(), f"{signum.name}: the command ran")


if __name__ == "__main__":
    unittest.main()
