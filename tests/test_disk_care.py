#!/usr/bin/python3
"""Tests for the disk-care sweeper's /tmp rule (docs/ops/DISK-CARE.md).

A regular file under /tmp of at least 1 GB, older than two hours, with no open
fd is removed and logged with its path, size and mtime; a younger file, or one
a process holds open, is kept. `/tmp` is a tmpfs, so the rule removes outright
and never quarantines.

The tests drive the committed script itself — deploy/disk-care/hermes-disk-care.sh
— in its `--tmp-only` mode over a fixture directory, so a change to the predicate
is a change these tests see. Nothing here reads or writes the real /tmp:
TMP_ROOT, TMP_MIN_BYTES, TMP_STALE_HOURS, TMP_FD_CHECK and LOG are the script's
own overrides, and a 1 GiB fixture is a sparse file, so the suite costs no disk.

DISK_CARE_SH points the suite at a mutant copy of the script; the default is the
committed one. That is how the card proves the suite fails when the age check or
the fd check is removed.

The subprocess budget is measured, not a constant: `sweep_timeout()` times one
proc-mode sweep of a one-file fixture on this host and allows 60 of them (floor
60 s, capped at 300 s). The old 120 s constant was outrun by the host: the
`/proc` fallback forked a `readlink` per fd per candidate, so under a gate with
seven suites at once one sweep took longer than two minutes (t_031c589a).
`ProcScanCostTest` is the regression guard and is red on that pre-fix script.

ODL-1125 adds the release-retention step: at ≥90 % used the sweeper runs
`deploy_releases.py --retention` (dry run logged first, then `--apply`) over a
temporary release root and a pins fixture, so stale images are pruned while the
panel-named pair stays byte-identical; below the wall nothing is deleted and
the log says why; an empty pin set is refused. Those cases drive the committed
script in its `--releases-only` mode through `RELEASES_ROOT`, `RELEASE_PINS`,
`USED_PCT` and `WALL_PCT`.

ODL-1125 follow-up adds the recycle guard: while `/var/lib/odile/recycle.lock`
is held by a recycle (or any publish-in-flight writer), the sweeper skips the
release-retention prune and logs why, because the freshly published pair is
unpinned until the panel write at the end of the recycle. The fixture points
`RECYCLE_LOCK_PATH` at a lock file inside its own scratch directory so the
suite never probes or creates the host's real lock.
"""

from __future__ import annotations

import glob
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_disk_care.py`
    import test_suite_isolation  # noqa: E402

DEFAULT_SCRIPT = ROOT / "deploy" / "disk-care" / "hermes-disk-care.sh"
SCRIPT = pathlib.Path(os.environ.get("DISK_CARE_SH") or DEFAULT_SCRIPT)
GIB = 1024**3
PYTHON = "/usr/bin/python3"
LOG_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z (?P<message>.*)$")
# The proc scan must cost a fraction of one forked readlink per fd — the
# pre-fix shape spent two process creations per fd per candidate. Seventeen
# candidates ride on that budget to prove the scan is not repeated per candidate.
CANDIDATES = 16
FORK_FRACTION = 0.4
_SWEEP_TIMEOUT: list[float] = []


def fd_links() -> list[str]:
    """Every `/proc/<pid>/fd/<n>` link this host carries — the scan's population."""
    return glob.glob("/proc/[0-9]*/fd/*")


def forked_readlink_seconds(sample: int = 24) -> float:
    """Seconds one forked `readlink` costs on this host: the pre-fix per-fd unit."""
    links = fd_links()[:sample]
    loop = 'for fd in "$@"; do [ "$(readlink "$fd" 2>/dev/null)" = "/nonexistent" ] || :; done'
    best = float("inf")
    for _ in range(2):  # twice, best: a scheduler hiccup must not inflate the unit
        start = time.monotonic()
        subprocess.run(["bash", "-c", loop, "unit-probe", *links], capture_output=True, text=True)
        best = min(best, time.monotonic() - start)
    return best / max(len(links), 1)


def measured_sweep_seconds(script: pathlib.Path = SCRIPT) -> float:
    """Seconds one proc-mode sweep of a one-file fixture costs on this host."""
    work = pathlib.Path(tempfile.mkdtemp(prefix="odile-disk-care-unit-"))
    try:
        root = work / "tmp"
        root.mkdir()
        probe = root / "probe.raw"
        probe.write_bytes(b"x")
        stamp = time.time() - 3 * 3600
        os.utime(probe, (stamp, stamp))
        env = dict(os.environ)
        env.update(
            {
                "TMP_ROOT": str(root),
                "LOG": str(work / "unit.log"),
                "TMP_MIN_BYTES": "1",
                "TMP_STALE_HOURS": "2",
                "TMP_FD_CHECK": "proc",
            }
        )
        start = time.monotonic()
        subprocess.run(
            ["bash", str(script), "--tmp-only"],
            capture_output=True, text=True, env=env, timeout=600,
        )
        return time.monotonic() - start
    finally:
        shutil.rmtree(work, ignore_errors=True)


def sweep_timeout(script: pathlib.Path = SCRIPT) -> float:
    """A subprocess budget of 60 measured sweeps: the host cannot outrun its own clock."""
    if not _SWEEP_TIMEOUT:
        _SWEEP_TIMEOUT.append(min(300.0, max(60.0, 60.0 * measured_sweep_seconds(script))))
    return _SWEEP_TIMEOUT[0]


class SweepFixture(unittest.TestCase):
    """One fixture directory standing in for /tmp, and one log outside it."""

    def setUp(self) -> None:
        self.work = pathlib.Path(tempfile.mkdtemp(prefix="odile-disk-care-"))
        self.root = self.work / "tmp"
        self.root.mkdir()
        self.log = self.work / "sweeper.log"
        self.holders: list[subprocess.Popen[str]] = []

    def tearDown(self) -> None:
        for holder in self.holders:
            if holder.stdout is not None:
                holder.stdout.close()
            holder.terminate()
            try:
                holder.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover - a wedged child
                holder.kill()
                holder.wait()
        shutil.rmtree(self.work, ignore_errors=True)

    # --- fixture helpers

    def big_file(self, name: str, size: int = GIB, age_seconds: float = 3 * 3600) -> pathlib.Path:
        """A sparse file of `size` bytes whose mtime is `age_seconds` old."""
        path = self.root / name
        with open(path, "wb") as handle:
            handle.truncate(size)
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))
        return path

    def hold_open(self, path: pathlib.Path) -> subprocess.Popen[str]:
        """A child that keeps `path` open until tearDown, and has opened it."""
        holder = subprocess.Popen(
            [
                PYTHON,
                "-c",
                "import sys, time\n"
                "handle = open(sys.argv[1], 'rb')\n"
                "print('open', flush=True)\n"
                "time.sleep(120)\n",
                str(path),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.holders.append(holder)
        assert holder.stdout is not None
        self.assertEqual(holder.stdout.readline().strip(), "open")
        return holder

    def stat_meta(self, path: pathlib.Path) -> tuple[int, str]:
        """Exactly what the sweeper logs: `stat -c %s` and `%y` cut at the dot."""
        asked = subprocess.run(
            ["stat", "-c", "%s|%y", str(path)], capture_output=True, text=True, check=True
        )
        size, mtime = asked.stdout.strip().split("|", 1)
        return int(size), mtime.split(".", 1)[0]

    # --- runner

    def sweep(self, dry: bool = False, **overrides: object) -> str:
        env = dict(os.environ)
        env.update(
            {
                "TMP_ROOT": str(self.root),
                "LOG": str(self.log),
                "TMP_MIN_BYTES": str(GIB),
                "TMP_STALE_HOURS": "2",
            }
        )
        env.update({key: str(value) for key, value in overrides.items()})
        command = ["bash", str(SCRIPT), "--tmp-only"]
        if dry:
            command.append("--dry-run")
        done = subprocess.run(
            command, capture_output=True, text=True, env=env, timeout=sweep_timeout(SCRIPT)
        )
        self.assertEqual(
            done.returncode, 0, f"sweeper exited {done.returncode}: {done.stderr or done.stdout}"
        )
        return self.log.read_text() if self.log.exists() else ""

    def timed_sweep(self, dry: bool = False, **overrides: object) -> tuple[float, str]:
        """The log, and how long the sweep that produced it took on this host."""
        start = time.monotonic()
        log = self.sweep(dry=dry, **overrides)
        return time.monotonic() - start, log

    def messages(self, log: str) -> list[str]:
        """The log lines with the UTC timestamp stripped."""
        out = []
        for line in log.splitlines():
            match = LOG_LINE.match(line)
            if match:
                out.append(match.group("message"))
        return out

    def decisions_about(self, log: str, path: pathlib.Path) -> list[str]:
        return [message for message in self.messages(log) if str(path) in message]


class SelectionTest(SweepFixture):
    """≥ 1 GB, > 2 h, no fd: listed by a dry run, unlinked by a real one."""

    def test_dry_run_lists_the_stale_file_and_leaves_it(self) -> None:
        path = self.big_file("image.raw")
        size, mtime = self.stat_meta(path)
        log = self.sweep(dry=True)

        self.assertEqual(
            [message for message in self.messages(log) if str(path) in message],
            [f"would remove {self.root} file {path} ({size} bytes, mtime {mtime})"],
        )
        self.assertTrue(path.exists(), "a dry run must not unlink anything")

    def test_real_run_unlinks_the_stale_file_and_logs_path_size_mtime(self) -> None:
        path = self.big_file("image.raw")
        size, mtime = self.stat_meta(path)
        log = self.sweep()

        self.assertIn(f"rm {self.root} file {path} ({size} bytes, mtime {mtime})", log)
        self.assertFalse(path.exists())
        self.assertIn(f"tmpfs {self.root} used ", log, "the run must end with the tmpfs counter")

    def test_dry_run_and_real_run_agree_on_the_set(self) -> None:
        first = self.big_file("one.raw")
        second = self.big_file("two.raw", size=2 * GIB)
        young = self.big_file("young.raw", age_seconds=60)
        held = self.big_file("held.raw")
        self.hold_open(held)

        dry = self.sweep(dry=True)
        listed = {
            message.split(" file ", 1)[1].rsplit(" (", 1)[0]
            for message in self.messages(dry)
            if message.startswith("would remove ")
        }
        self.assertEqual(listed, {str(first), str(second)}, dry)

        real = self.sweep()
        removed = {
            message.split(" file ", 1)[1].rsplit(" (", 1)[0]
            for message in self.messages(real)
            if message.startswith("rm ")
        }
        self.assertEqual(removed, listed, real)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())
        self.assertTrue(young.exists())
        self.assertTrue(held.exists())

    def test_young_file_is_kept(self) -> None:
        path = self.big_file("young.raw", age_seconds=60)
        log = self.sweep()

        self.assertEqual(self.decisions_about(log, path), [], log)
        self.assertTrue(path.exists())

    def test_file_below_the_size_floor_is_kept(self) -> None:
        path = self.big_file("small.raw", size=GIB - 1)
        log = self.sweep()

        self.assertEqual(self.decisions_about(log, path), [], log)
        self.assertTrue(path.exists())

    def test_held_open_file_is_kept(self) -> None:
        path = self.big_file("guest.raw")
        self.hold_open(path)
        size, mtime = self.stat_meta(path)
        log = self.sweep()

        self.assertIn(
            f"keep {self.root} file (held open) {path} ({size} bytes, mtime {mtime})", log
        )
        self.assertTrue(path.exists())

    def test_held_open_file_is_kept_by_the_proc_scan(self) -> None:
        path = self.big_file("guest.raw")
        self.hold_open(path)
        log = self.sweep(TMP_FD_CHECK="proc")

        self.assertIn(f"keep {self.root} file (held open) {path} ", log)
        self.assertTrue(path.exists())

    def test_a_second_name_of_a_held_file_is_kept(self) -> None:
        """The scan compares files, not path strings: removing one name frees nothing."""
        path = self.big_file("image.raw")
        alias = self.root / "alias.raw"
        os.link(path, alias)
        self.hold_open(alias)
        log = self.sweep(TMP_FD_CHECK="proc")

        self.assertIn(f"keep {self.root} file (held open) {path} ", log)
        self.assertTrue(path.exists(), "the inode is still held open through alias.raw")


class ThresholdOverrideTest(SweepFixture):
    """TMP_MIN_BYTES and TMP_STALE_HOURS are the documented overrides."""

    def test_byte_and_hour_overrides_change_the_selection(self) -> None:
        eligible = self.big_file("scratch.bin", size=2048, age_seconds=90 * 60)
        young = self.big_file("fresh.bin", size=2048, age_seconds=30 * 60)
        log = self.sweep(TMP_MIN_BYTES="1024", TMP_STALE_HOURS="1")

        self.assertIn(f"rm {self.root} file {eligible} ", log)
        self.assertFalse(eligible.exists())
        self.assertTrue(young.exists())


class ProcScanCostTest(SweepFixture):
    """The /proc fallback walks /proc once per run, not once per fd per candidate.

    The pre-fix scan forked a `readlink` per fd, per candidate: at load 15 one
    pass over this host's ~2000 fd links cost 30 s, so the held-open fixture —
    one candidate — crossed the gate's 120 s constant (t_031c589a). The budget
    here is the host's own measured fork cost rather than a wall-clock number:
    the sweep must cost less than `FORK_FRACTION` of one forked `readlink` per fd,
    which no fork-per-fd scan can do at any number of candidates.
    """

    def test_the_proc_scan_costs_less_than_a_forked_readlink_per_fd(self) -> None:
        released = [self.big_file(f"stale-{index}.raw") for index in range(CANDIDATES)]
        held = self.big_file("held.raw")
        self.hold_open(held)
        population = len(fd_links())
        unit = forked_readlink_seconds()
        budget = max(1.0, FORK_FRACTION * population * unit)

        elapsed, log = self.timed_sweep(TMP_FD_CHECK="proc")

        for path in released:
            self.assertFalse(path.exists(), f"{path.name} was released and must be removed\n{log}")
        self.assertTrue(held.exists(), "a held-open file must survive the /proc scan")
        self.assertIn(f"keep {self.root} file (held open) {held} ", log)
        self.assertLess(
            elapsed,
            budget,
            f"the proc sweep for {CANDIDATES + 1} candidates took {elapsed:.2f}s over "
            f"{population} fd links; one forked readlink costs {unit * 1000:.2f} ms here, "
            f"so a scan that forks per fd costs {population * unit:.2f}s per candidate "
            f"(budget {FORK_FRACTION} x {population} x {unit * 1000:.2f} ms = {budget:.2f}s)",
        )


class ReleaseRetentionFixture(unittest.TestCase):
    """A temporary /srv/odile-releases root and a panel-pins TSV beside it.

    Files are content-addressed like the real directory: the name is the first
    16 hex of the SHA-256 and a `.sha256` sidecar names the file and full
    digest. The pins fixture writes the panel's `server disk disk_sha256 uki
    uki_sha256` TSV with the served URLs, which is what `--pins` reads.
    """

    def setUp(self) -> None:
        self.work = pathlib.Path(tempfile.mkdtemp(prefix="odile-disk-care-rel-"))
        self.releases = self.work / "releases"
        (self.releases / "disks").mkdir(parents=True)
        (self.releases / "uki").mkdir()
        self.log = self.work / "sweeper.log"
        self.pins_path = self.work / "pins.tsv"
        self.lock_path = self.work / "recycle.lock"
        self.holders: list[subprocess.Popen[str]] = []

    def tearDown(self) -> None:
        for holder in self.holders:
            if holder.stdout is not None:
                holder.stdout.close()
            holder.terminate()
            try:
                holder.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover - a wedged child
                holder.kill()
                holder.wait()
        shutil.rmtree(self.work, ignore_errors=True)

    def hold_recycle_lock(self, path: pathlib.Path) -> subprocess.Popen[str]:
        """A child holding an exclusive flock on `path`, as odilectl/recycle.py does."""
        holder = subprocess.Popen(
            [
                PYTHON,
                "-c",
                "import fcntl, os, sys, time\n"
                "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600)\n"
                "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
                "print('locked', flush=True)\n"
                "time.sleep(120)\n",
                str(path),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.holders.append(holder)
        assert holder.stdout is not None
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        return holder

    def image(self, directory: str, suffix: str, data: bytes) -> tuple[pathlib.Path, str]:
        digest = hashlib.sha256(data).hexdigest()
        path = self.releases / directory / f"{digest[:16]}{suffix}"
        path.write_bytes(data)
        path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
        return path, digest

    def write_pins(self, rows: list[tuple[str, pathlib.Path | None, pathlib.Path | None]]) -> pathlib.Path:
        lines = ["# server\tdisk\tdisk_sha256\tuki\tuki_sha256"]
        for server, disk, uki in rows:
            if disk is None:
                disk_field = ["-", "-"]
            else:
                disk_field = [
                    f"https://odile.fyi/releases/disks/{disk.name}",
                    hashlib.sha256(disk.read_bytes()).hexdigest(),
                ]
            if uki is None:
                uki_field = ["-", "-"]
            else:
                uki_field = [
                    f"https://odile.fyi/releases/uki/{uki.name}",
                    hashlib.sha256(uki.read_bytes()).hexdigest(),
                ]
            lines.append("\t".join([server, *disk_field, *uki_field]))
        self.pins_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.pins_path

    def sweep(self, dry: bool = False, **overrides: object) -> str:
        env = dict(os.environ)
        env.update(
            {
                "RELEASES_ROOT": str(self.releases),
                "RELEASE_PINS": str(self.pins_path),
                "REPO": str(ROOT),
                "LOG": str(self.log),
                "TMP_ROOT": str(self.work / "tmp"),
                "RECYCLE_LOCK_PATH": str(self.lock_path),
            }
        )
        env.update({key: str(value) for key, value in overrides.items()})
        command = ["bash", str(SCRIPT), "--releases-only"]
        if dry:
            command.append("--dry-run")
        done = subprocess.run(command, capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(
            done.returncode, 0, f"sweeper exited {done.returncode}: {done.stderr or done.stdout}"
        )
        return self.log.read_text() if self.log.exists() else ""

    def kept_pair(self) -> tuple[pathlib.Path, str, pathlib.Path, str]:
        disk, disk_digest = self.image("disks", ".raw", b"keep-disk-image")
        uki, uki_digest = self.image("uki", ".efi", b"keep-uki")
        self.write_pins([("e444ed7d", disk, uki)])
        return disk, disk_digest, uki, uki_digest


class ReleaseRetentionTest(ReleaseRetentionFixture):
    """At the wall the sweeper runs the ODL-356 retention rule itself."""

    def test_at_the_wall_dry_run_is_logged_then_apply_prunes_stale_and_keeps_pair(self) -> None:
        keep_disk, keep_disk_digest, keep_uki, keep_uki_digest = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")
        stale_uki, _ = self.image("uki", ".efi", b"stale-uki")
        stale_disk_sidecar = stale_disk.with_name(stale_disk.name + ".sha256")
        stale_uki_sidecar = stale_uki.with_name(stale_uki.name + ".sha256")

        log = self.sweep(USED_PCT="91")

        self.assertFalse(stale_disk.exists(), log)
        self.assertFalse(stale_disk_sidecar.exists(), log)
        self.assertFalse(stale_uki.exists(), log)
        self.assertFalse(stale_uki_sidecar.exists(), log)
        self.assertEqual(keep_disk.read_bytes(), b"keep-disk-image", "the kept disk must be byte-identical")
        self.assertEqual(keep_uki.read_bytes(), b"keep-uki", "the kept UKI must be byte-identical")
        self.assertEqual(hashlib.sha256(keep_disk.read_bytes()).hexdigest(), keep_disk_digest)
        self.assertEqual(hashlib.sha256(keep_uki.read_bytes()).hexdigest(), keep_uki_digest)
        self.assertIn("release retention: dry run", log)
        self.assertIn(f"would     rm {stale_disk}", log)
        self.assertIn("release retention: apply", log)
        self.assertIn(
            f"kept      {keep_disk.name} sha256 {keep_disk_digest} (byte-identical to the panel)", log
        )
        self.assertIn(f"kept      {keep_uki.name} sha256 {keep_uki_digest} (byte-identical to the panel)", log)
        self.assertRegex(log, r"freed\s+\d+\.\d GB; images ")
        self.assertLess(
            log.index("release retention: dry run"),
            log.index(f"would     rm {stale_disk}"),
            "the dry-run plan must be logged before the apply",
        )
        self.assertLess(
            log.index(f"would     rm {stale_disk}"),
            log.index("release retention: apply"),
            "the dry-run plan must be logged before the apply",
        )

    def test_nothing_stale_logs_nothing_to_prune_and_deletes_nothing(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()

        log = self.sweep(USED_PCT="91")

        self.assertIn("nothing to prune", log)
        self.assertEqual(keep_disk.read_bytes(), b"keep-disk-image", log)
        self.assertEqual(keep_uki.read_bytes(), b"keep-uki", log)
        self.assertNotIn("would     rm ", log)
        self.assertNotIn("rm        ", log)

    def test_below_the_wall_logs_why_and_deletes_nothing(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")

        log = self.sweep(USED_PCT="40")

        self.assertTrue(stale_disk.exists(), log)
        self.assertTrue(keep_disk.exists() and keep_uki.exists(), log)
        self.assertIn("release retention: skipped", log)
        self.assertIn("below the 90% wall", log)
        self.assertNotIn("would     rm ", log)
        self.assertNotIn("release retention: apply", log)

    def test_empty_keep_set_is_refused_and_deletes_nothing(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")
        self.write_pins([("e444ed7d", None, None)])

        log = self.sweep(USED_PCT="91")

        self.assertTrue(stale_disk.exists(), log)
        self.assertTrue(keep_disk.exists() and keep_uki.exists(), log)
        self.assertIn("keep set is empty", log)
        self.assertIn("refused", log)
        self.assertIn("dry run exit 2", log)
        self.assertIn("not applying", log)
        self.assertNotIn("release retention: apply", log)

    def test_sweeper_dry_run_plans_the_prune_and_deletes_nothing(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")

        log = self.sweep(dry=True, USED_PCT="91")

        self.assertTrue(stale_disk.exists(), "a sweeper --dry-run must not unlink anything")
        self.assertTrue(keep_disk.exists() and keep_uki.exists(), log)
        self.assertIn(f"would     rm {stale_disk}", log)
        self.assertIn("nothing deleted", log)
        self.assertNotIn("release retention: apply", log)

    def test_recycle_lock_held_skips_the_prune_and_keeps_everything(self) -> None:
        keep_disk, keep_disk_digest, keep_uki, keep_uki_digest = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")
        stale_uki, _ = self.image("uki", ".efi", b"stale-uki")
        stale_disk_sidecar = stale_disk.with_name(stale_disk.name + ".sha256")
        stale_uki_sidecar = stale_uki.with_name(stale_uki.name + ".sha256")
        self.hold_recycle_lock(self.lock_path)

        log = self.sweep(USED_PCT="91")

        self.assertTrue(stale_disk.exists(), log)
        self.assertTrue(stale_disk_sidecar.exists(), log)
        self.assertTrue(stale_uki.exists(), log)
        self.assertTrue(stale_uki_sidecar.exists(), log)
        self.assertEqual(keep_disk.read_bytes(), b"keep-disk-image", log)
        self.assertEqual(keep_uki.read_bytes(), b"keep-uki", log)
        self.assertEqual(hashlib.sha256(keep_disk.read_bytes()).hexdigest(), keep_disk_digest)
        self.assertEqual(hashlib.sha256(keep_uki.read_bytes()).hexdigest(), keep_uki_digest)
        self.assertIn("release retention: skipped — a recycle is in flight", log)
        self.assertNotIn("release retention: dry run", log)
        self.assertNotIn("would     rm ", log)
        self.assertNotIn("release retention: apply", log)

    def test_a_stale_lock_file_with_no_holder_does_not_skip_the_prune(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")
        self.lock_path.write_text("left behind by a finished recycle\n", encoding="utf-8")

        log = self.sweep(USED_PCT="91")

        self.assertFalse(stale_disk.exists(), log)
        self.assertTrue(keep_disk.exists() and keep_uki.exists(), log)
        self.assertIn("release retention: apply", log)
        self.assertNotIn("a recycle is in flight", log)

    def test_absent_recycle_lock_is_not_created_by_the_probe(self) -> None:
        keep_disk, _, keep_uki, _ = self.kept_pair()
        stale_disk, _ = self.image("disks", ".raw", b"stale-disk-image")
        self.assertFalse(self.lock_path.exists())

        log = self.sweep(USED_PCT="91")

        self.assertFalse(self.lock_path.exists(), "the probe must be read-only and never create the lock")
        self.assertFalse(stale_disk.exists(), log)
        self.assertTrue(keep_disk.exists() and keep_uki.exists(), log)
        self.assertIn("release retention: apply", log)


class SuiteLockDefaultTests(unittest.TestCase):
    """ODL-1126: importing this module installs the suite's temp lock default."""

    def test_the_suite_default_lock_path_is_not_the_host_recycle_lock(self) -> None:
        self.assertEqual(os.environ.get("RECYCLE_LOCK_PATH"),
                         str(test_suite_isolation.ISOLATED_LOCK_PATH))
        self.assertNotEqual(os.environ.get("RECYCLE_LOCK_PATH"),
                            str(test_suite_isolation.LIVE_LOCK_PATH))


if __name__ == "__main__":
    unittest.main()
