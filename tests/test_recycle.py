"""Tests for the recycle: the line, the build's pin, the fence and the order.

ADR-009 §5. No test touches the network, runs a real build or writes outside a
temporary directory: `RUN`, `PROVIDER_GET`, `VERIFY_FETCH`, `SLEEP`, `Fence` and
`ensure_dns` are the module's seams, so each property is driven directly.

The two that matter most are the ones a plausible implementation gets wrong:
`bb.key` must not carry the person's email comment, and a build must refuse a
stand-in `snpreport` rather than bake one that never answers /verify.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
import http.client
from pathlib import Path
from unittest import mock

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_recycle.py`
    import test_suite_isolation  # noqa: E402

import odilectl
from odilectl import dns, pool, recycle
from odilectl.config import Config

ROOT = Path(__file__).resolve().parent.parent

RELEASE = "2026.12.04-3"
SLUG = "odl-69f886"
SERVER = "deadbeef"
IPV4 = "203.0.113.87"
TOKEN = "ab" * 32

# The email in the comment is the exact leak this line must not carry: it ends
# up in a published UKI's command line.
KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILineFixtureKeyBytes"
    "ForTheCar d alice@example.com"
)
KEY_BODY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILineFixtureKeyBytesForTheCar"

NETWORK = {
    "interface": "ens18",
    "ipv4": "203.0.113.87/24",
    "gateway4": "203.0.113.1",
    "ipv6": "2001:db8:0:263::1/64",
    "gateway6": "2001:db8::1",
    "nameservers": ["1.1.1.1", "9.9.9.9", "2606:4700:4700::1111"],
    "suggested_cmdline": (
        "console=ttyS0,115200"
        " ip=203.0.113.87::203.0.113.1:255.255.255.0:odl-old:ens18:off"
    ),
}

# The exact token order of ADR-009 §5 step 2, and nothing else.
TOKEN_ORDER = [
    "root", "ro", "console", "console", "consoleblank", "systemd.show_status",
    "ip", "bb.release", "bb.host", "bb.iid", "bb.ip4", "bb.gw4", "bb.ip6",
    "bb.gw6", "bb.dns", "bb.key", "seal_id", "odile.token", "odile.seed_url",
    "odile.public_url",
]


def compose(network=None, **overrides) -> str:
    fields = dict(
        slug=SLUG,
        server_id=SERVER,
        public_key=KEY,
        release=RELEASE,
        token=TOKEN,
        seed_url="https://test.odile.fyi/seed",
        public_url=f"https://{SLUG}.test.odile.fyi",
    )
    fields.update(overrides)
    return recycle.compose_line(NETWORK if network is None else network, **fields)


def values(line: str) -> dict[str, str]:
    """The line's `key=value` tokens; the bare flags (`ro`) have no value."""
    return dict(
        item.split("=", 1) for item in line.split(" ") if "=" in item
    )


class ComposeLineTests(unittest.TestCase):
    def test_tokens_are_the_adr_line_in_order_and_nothing_else(self) -> None:
        line = compose()
        self.assertNotIn("\n", line)
        tokens = line.split(" ")
        self.assertEqual([item.split("=", 1)[0] for item in tokens], TOKEN_ORDER)
        values = dict(item.split("=", 1) for item in tokens if "=" in item)
        self.assertEqual(values["bb.release"], RELEASE)
        self.assertEqual(values["bb.host"], SLUG)
        self.assertEqual(values["bb.iid"], SERVER)
        self.assertEqual(values["bb.ip4"], "203.0.113.87/24")
        self.assertEqual(values["bb.gw4"], "203.0.113.1")
        self.assertEqual(values["bb.ip6"], "2001:db8:0:263::1/64")
        self.assertEqual(values["bb.gw6"], "2001:db8::1")
        self.assertEqual(values["bb.dns"], "1.1.1.1,9.9.9.9,2606:4700:4700::1111")
        self.assertEqual(values["odile.token"], TOKEN)
        self.assertEqual(values["odile.seed_url"], "https://test.odile.fyi/seed")
        self.assertEqual(values["odile.public_url"], f"https://{SLUG}.test.odile.fyi")

    def test_the_key_is_type_and_bytes_only(self) -> None:
        line = compose()
        self.assertNotIn("alice@example.com", line)
        self.assertNotIn(b"alice@example.com", line.encode())
        encoded = values(line)["bb.key"]
        self.assertEqual(base64.b64decode(encoded).decode(), KEY_BODY)

    def test_seal_id_is_sixteen_hex_and_fresh(self) -> None:
        first = values(compose())
        second = values(compose())
        self.assertRegex(first["seal_id"], r"\A[0-9a-f]{16}\Z")
        self.assertNotEqual(first["seal_id"], second["seal_id"])

    def test_the_ip_token_keeps_every_other_field(self) -> None:
        line = compose()
        token = next(item for item in line.split(" ") if item.startswith("ip="))
        fields = token[len("ip="):].split(":")
        self.assertEqual(
            fields,
            ["203.0.113.87", "", "203.0.113.1", "255.255.255.0", SLUG,
             "ens18", "off"],
        )

    def test_a_bare_address_takes_its_prefix_from_the_netmask(self) -> None:
        network = dict(NETWORK, ipv4=IPV4)
        line = compose(network)
        self.assertIn("bb.ip4=203.0.113.87/24", line.split(" "))

    def test_missing_network_facts_are_refused_before_any_write(self) -> None:
        for name in ("ipv4", "gateway4", "gateway6"):
            with self.subTest(missing=name):
                network = {key: value for key, value in NETWORK.items() if key != name}
                with self.assertRaises(recycle.RecycleError) as caught:
                    compose(network)
                self.assertEqual(caught.exception.step, "line")
                self.assertIn(name, caught.exception.reason)

    def test_a_suggested_line_without_ip_is_refused(self) -> None:
        network = dict(NETWORK, suggested_cmdline="console=ttyS0,115200")
        with self.assertRaises(recycle.RecycleError) as caught:
            compose(network)
        self.assertEqual(caught.exception.step, "line")


class WriteSecretTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-recycle-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.directory, True))

    def test_the_line_file_is_0600_inside_a_0700_directory(self) -> None:
        path = self.directory / "line.txt"
        recycle.write_secret(path, compose())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertIn("bb.host=" + SLUG, path.read_text(encoding="utf-8"))

    def test_a_planted_target_is_refused(self) -> None:
        # O_EXCL refuses an existing file and O_NOFOLLOW refuses a link: the
        # line is the only copy and must not follow anything planted there.
        target = self.directory / "line.txt"
        target.write_text("planted", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            recycle.write_secret(target, compose())
        self.assertEqual(target.read_text(encoding="utf-8"), "planted")


class BuildFixture(unittest.TestCase):
    """A temp release root, chroot and source, with a recording RUN."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="odile-build-root-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, True))
        (self.root / "release").mkdir()
        (self.root / "release" / "release.json").write_text(
            json.dumps({"release": RELEASE}), encoding="utf-8"
        )
        self.chroot = Path(tempfile.mkdtemp(prefix="odile-chroot-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.chroot, True))
        (self.chroot / "usr/local/lib/bb").mkdir(parents=True)
        self.snp = self.chroot / "usr/local/lib/bb/snpreport"
        self.snp.write_bytes(b"servury release snpreport\n")
        self.snp_sha = hashlib.sha256(self.snp.read_bytes()).hexdigest()
        self.source = Path(tempfile.mkdtemp(prefix="odile-source-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.source, True))
        self.out = Path(tempfile.mkdtemp(prefix="odile-out-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.out, True))
        self.cache = self.root / "rootfs-cache"
        self.config = Config(
            Path("/nonexistent/config.yaml"),
            {"pool_recycle_root": str(self.root), "reseller_key": "k",
             "rootfs_cache": str(self.cache)},
        )
        self.calls: list[list[str]] = []

    def recording_run(self, argv, env=None):
        self.calls.append([str(item) for item in argv])
        name = Path(str(argv[0])).name
        out = Path(str(argv[argv.index("--out") + 1])) if "--out" in argv else self.out
        if name == "sealed-image.sh":
            (out / "odile-tenant-sealed.raw").write_bytes(b"disk bytes")
        elif name == "uki.sh":
            (out / "odile-tenant.efi").write_bytes(b"uki bytes")
        return mock.Mock(returncode=0, stdout="", stderr="")


class BuildPairTests(BuildFixture):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.dict(
            os.environ,
            {
                "ODILE_BLACKBOX_CHROOT": str(self.chroot),
                "ODILE_BLACKBOX_SOURCE": str(self.source),
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self):
        line = self.out / "line.txt"
        line.write_text(compose(), encoding="utf-8")
        return recycle.build_pair(self.config, line=line, release=RELEASE, out=self.out)

    def test_the_real_snpreport_is_passed_explicitly(self) -> None:
        with mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.object(recycle, "RUN", self.recording_run):
            pair = self.build()
        self.assertEqual(pair.root, self.root)
        self.assertEqual(pair.disk, self.out / "odile-tenant-sealed.raw")
        self.assertEqual(pair.uki, self.out / "odile-tenant.efi")
        self.assertEqual(
            pair.disk_sha,
            hashlib.sha256(b"disk bytes").hexdigest(),
        )
        initrd = self.calls[0]
        self.assertTrue(initrd[0].endswith("deploy/image/sealed-initrd.sh"))
        self.assertEqual(initrd[initrd.index("--chroot") + 1], str(self.chroot))
        self.assertEqual(initrd[initrd.index("--source") + 1], str(self.source))
        self.assertEqual(initrd[initrd.index("--snpreport") + 1], str(self.snp))
        image = self.calls[1]
        self.assertTrue(image[0].endswith("deploy/image/sealed-image.sh"))
        self.assertIn("--production", image)
        self.assertIn("--cmdline-file", image)
        self.assertEqual(image[image.index("--rootfs-cache") + 1], str(self.cache))
        self.assertTrue(self.calls[2][0].endswith("deploy/image/uki.sh"))

    def test_the_default_rootfs_cache_is_the_disk_backed_recycle_cache(self) -> None:
        config = Config(Path("/nonexistent/config.yaml"),
                        {"pool_recycle_root": str(self.root), "reseller_key": "k"})
        line = self.out / "line.txt"
        line.write_text(compose(), encoding="utf-8")
        with mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.object(recycle, "RUN", self.recording_run):
            recycle.build_pair(config, line=line, release=RELEASE, out=self.out)
        image = self.calls[1]
        cache = Path(image[image.index("--rootfs-cache") + 1])
        self.assertEqual(cache, recycle.DEFAULT_ROOTFS_CACHE)
        # Not the per-run build dir: the cache outlives one recycle.
        self.assertNotIn(str(self.out), str(cache))

    def test_the_digests_are_streamed_not_read_into_memory(self) -> None:
        disk_bytes = b"d" * (2 * 1024 * 1024 + 17)
        uki_bytes = b"u" * (1024 * 1024 + 3)

        def recording(argv, env=None):
            self.calls.append([str(item) for item in argv])
            name = Path(str(argv[0])).name
            out = Path(str(argv[argv.index("--out") + 1])) if "--out" in argv else self.out
            if name == "sealed-image.sh":
                (out / "odile-tenant-sealed.raw").write_bytes(disk_bytes)
            elif name == "uki.sh":
                (out / "odile-tenant.efi").write_bytes(uki_bytes)
            return mock.Mock(returncode=0, stdout="", stderr="")

        original = Path.read_bytes

        def guarded(path):
            if path.suffix in (".raw", ".efi"):
                raise AssertionError(f"read_bytes() loaded {path} into memory")
            return original(path)

        with mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.object(recycle, "RUN", recording), \
                mock.patch.object(Path, "read_bytes", guarded):
            pair = self.build()
        self.assertEqual(pair.disk_sha, hashlib.sha256(disk_bytes).hexdigest())
        self.assertEqual(pair.uki_sha, hashlib.sha256(uki_bytes).hexdigest())

    def test_two_lines_share_the_cache_but_keep_per_machine_outputs_distinct(self) -> None:
        def recording(argv, env=None):
            self.calls.append([str(item) for item in argv])
            name = Path(str(argv[0])).name
            out = Path(str(argv[argv.index("--out") + 1])) if "--out" in argv else self.out
            if name == "sealed-image.sh":
                line_path = Path(str(argv[argv.index("--cmdline-file") + 1]))
                line = line_path.read_text(encoding="utf-8")
                (out / "odile-tenant-sealed.raw").write_bytes(
                    b"disk:" + hashlib.sha256(line.encode()).digest())
                (out / "boot").mkdir(parents=True, exist_ok=True)
                (out / "boot" / "cmdline").write_text(line, encoding="utf-8")
                (out / "boot" / "luks-vol.key.sealed").write_bytes(
                    b"blob:" + hashlib.sha256(b"seal:" + line.encode()).digest())
            elif name == "uki.sh":
                target = Path(str(argv[argv.index("--in") + 1]))
                cmdline = (target / "boot" / "cmdline").read_bytes()
                blob = (target / "boot" / "luks-vol.key.sealed").read_bytes()
                (target / "odile-tenant.efi").write_bytes(
                    b"uki:" + hashlib.sha256(cmdline + blob).digest())
            return mock.Mock(returncode=0, stdout="", stderr="")

        first = self.out
        second = Path(tempfile.mkdtemp(prefix="odile-out2-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(second, True))
        line_one = self.out / "line-one.txt"
        line_two = second / "line-two.txt"
        line_one.write_text(compose(), encoding="utf-8")
        other_key = KEY.replace("LineFixtureKeyBytesForTheCar",
                                "SecondFixtureKeyBytesForThe")
        line_two.write_text(compose(public_key=other_key), encoding="utf-8")
        with mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.object(recycle, "RUN", recording):
            pair_one = recycle.build_pair(
                self.config, line=line_one, release=RELEASE, out=first)
            pair_two = recycle.build_pair(
                self.config, line=line_two, release=RELEASE, out=second)
        caches = [
            argv[argv.index("--rootfs-cache") + 1] for argv in self.calls
            if Path(argv[0]).name == "sealed-image.sh"
        ]
        self.assertEqual(caches, [str(self.cache), str(self.cache)])
        self.assertNotEqual(pair_one.disk_sha, pair_two.disk_sha)
        self.assertNotEqual(pair_one.uki_sha, pair_two.uki_sha)
        blob_one = (first / "boot" / "luks-vol.key.sealed").read_bytes()
        blob_two = (second / "boot" / "luks-vol.key.sealed").read_bytes()
        self.assertNotEqual(blob_one, blob_two)
        self.assertNotEqual((first / "boot" / "cmdline").read_text(),
                            (second / "boot" / "cmdline").read_text())

    def test_a_stand_in_snpreport_is_refused(self) -> None:
        # The real pin, the fixture's bytes: the exact first measured recycle.
        self.snp.write_bytes(b"the TCG stand-in, not Servury's release binary")
        with mock.patch.object(recycle, "RUN", self.recording_run):
            with self.assertRaises(recycle.RecycleError) as caught:
                self.build()
        self.assertEqual(caught.exception.step, "build")
        self.assertIn("is not 1e2a6c07", caught.exception.reason)
        self.assertEqual(self.calls, [], "nothing may be built with a stand-in")

    def test_an_absent_snpreport_is_refused(self) -> None:
        self.snp.unlink()
        with mock.patch.object(recycle, "RUN", self.recording_run):
            with self.assertRaises(recycle.RecycleError) as caught:
                self.build()
        self.assertEqual(caught.exception.step, "build")
        self.assertEqual(
            caught.exception.reason, f"no real snpreport at {self.snp}"
        )
        self.assertEqual(self.calls, [])

    def test_a_release_that_differs_from_the_root_is_refused(self) -> None:
        line = self.out / "line.txt"
        line.write_text(compose(), encoding="utf-8")
        with mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.object(recycle, "RUN", self.recording_run):
            with self.assertRaises(recycle.RecycleError) as caught:
                recycle.build_pair(
                    self.config, line=line, release="2020.01.01-1", out=self.out
                )
        self.assertEqual(caught.exception.step, "build")
        self.assertIn(RELEASE, caught.exception.reason)


class BuildRootTests(BuildFixture):
    def test_the_root_defaults_to_the_running_package(self) -> None:
        config = Config(Path("/nonexistent/config.yaml"), {"reseller_key": "k"})
        fake = self.root
        (fake / "odilectl").mkdir()
        with mock.patch.object(
            odilectl, "__file__", str(fake / "odilectl" / "__init__.py")
        ), mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha), \
                mock.patch.dict(os.environ, {
                    "ODILE_BLACKBOX_CHROOT": str(self.chroot),
                    "ODILE_BLACKBOX_SOURCE": str(self.source),
                }), mock.patch.object(recycle, "RUN", self.recording_run):
            line = self.out / "line.txt"
            line.write_text(compose(), encoding="utf-8")
            pair = recycle.build_pair(config, line=line, release=RELEASE, out=self.out)
        self.assertEqual(pair.root, fake)
        self.assertTrue(self.calls[0][0].startswith(str(fake)))

    def test_a_missing_release_json_is_refused(self) -> None:
        config = Config(Path("/nonexistent/config.yaml"), {})
        fake = self.root
        (fake / "odilectl").mkdir()
        (fake / "release/release.json").unlink()
        with mock.patch.object(
            odilectl, "__file__", str(fake / "odilectl" / "__init__.py")
        ), mock.patch.object(recycle, "RUN", self.recording_run):
            line = self.out / "line.txt"
            line.write_text(compose(), encoding="utf-8")
            with self.assertRaises(recycle.RecycleError) as caught:
                recycle.build_pair(config, line=line, release=RELEASE, out=self.out)
        self.assertEqual(caught.exception.step, "build")
        self.assertIn("release.json", caught.exception.reason)


class FenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-fence-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.directory, True))
        self.path = self.directory / "servury_uki_server_id"
        self.resting = b"deadbeef\naa11bb22\n"
        self.path.write_bytes(self.resting)
        self.path.chmod(0o600)

    def test_widen_then_restore_reproduces_the_resting_bytes(self) -> None:
        fence = recycle.Fence(self.path)
        fence.widen("deadbeef")
        self.assertEqual(self.path.read_bytes(), b"deadbeef\n")
        self.assertEqual(
            stat.S_IMODE(Path(str(self.path) + ".resting").stat().st_mode), 0o600
        )
        marker = json.loads(Path(str(self.path) + ".trimmed").read_text())
        self.assertEqual(marker["pid"], os.getpid())
        self.assertEqual(
            marker["sha256"], hashlib.sha256(self.resting).hexdigest()
        )

        result = fence.restore()
        self.assertTrue(result["match"])
        self.assertEqual(self.path.read_bytes(), self.resting)
        self.assertEqual(
            hashlib.sha256(self.path.read_bytes()).hexdigest(),
            hashlib.sha256(self.resting).hexdigest(),
        )
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        if os.geteuid() == 0:
            self.assertEqual(self.path.stat().st_uid, 0)
        self.assertFalse(Path(str(self.path) + ".resting").exists())
        self.assertFalse(Path(str(self.path) + ".trimmed").exists())

    def dead_pid(self) -> int:
        """A real pid that has already exited, so os.kill(pid, 0) raises."""
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        return process.pid

    def write_marker(self, pid: int) -> None:
        # The shape a killed `widen` leaves: the trimmed fence, a resting copy
        # and a marker whose pid is gone.
        Path(str(self.path) + ".resting").write_bytes(self.resting)
        Path(str(self.path) + ".resting").chmod(0o600)
        Path(str(self.path) + ".trimmed").write_text(
            json.dumps({
                "pid": pid,
                "boot": recycle._boot_id(),
                "sha256": hashlib.sha256(self.resting).hexdigest(),
            }),
            encoding="utf-8",
        )
        self.path.write_bytes(b"deadbeef\n")

    def test_a_dead_pid_is_recovered_on_the_next_entry(self) -> None:
        self.write_marker(self.dead_pid())
        recycle.Fence(self.path).recover()
        self.assertEqual(self.path.read_bytes(), self.resting)
        self.assertFalse(Path(str(self.path) + ".trimmed").exists())
        self.assertFalse(Path(str(self.path) + ".resting").exists())

    def test_a_live_pid_defers_the_entry(self) -> None:
        self.write_marker(os.getpid())
        with self.assertRaises(recycle.RecycleError) as caught:
            recycle.Fence(self.path).recover()
        self.assertEqual(caught.exception.step, "fence")
        self.assertEqual(
            caught.exception.reason, f"held by live pid {os.getpid()}"
        )
        self.assertEqual(self.path.read_bytes(), b"deadbeef\n")

    def test_no_marker_means_nothing_to_recover(self) -> None:
        recycle.Fence(self.path).recover()
        self.assertEqual(self.path.read_bytes(), self.resting)

    def test_a_marker_from_another_boot_is_stale(self) -> None:
        # A pid from a previous boot may now name an unrelated process.
        self.write_marker(os.getpid())
        marker = json.loads(Path(str(self.path) + ".trimmed").read_text())
        marker["boot"] = "00000000-0000-0000-0000-000000000000"
        Path(str(self.path) + ".trimmed").write_text(json.dumps(marker))
        recycle.Fence(self.path).recover()
        self.assertEqual(self.path.read_bytes(), self.resting)


class RedactTests(unittest.TestCase):
    def test_a_token_is_masked_in_a_logged_line(self) -> None:
        line = f"recycle {SLUG}: line composed ... odile.token={TOKEN} bb.iid={SERVER}"
        masked = recycle.redact(line)
        self.assertNotIn(TOKEN, masked)
        self.assertIn("odile.token=<redacted>", masked)
        self.assertIn(f"bb.iid={SERVER}", masked)
        self.assertNotIn("ab" * 32, masked)

    def test_a_token_at_the_end_of_a_parenthesised_field_keeps_the_paren(self) -> None:
        masked = recycle.redact(
            f"recycle {SLUG}: line composed (odile.token={TOKEN})"
        )
        self.assertEqual(masked, f"recycle {SLUG}: line composed "
                                 "(odile.token=<redacted>)")

    def test_an_error_reason_masks_the_token_a_tool_echoed(self) -> None:
        # The reason lands in the log, the pool row's last_failure and the
        # alert body; a tool's stderr is allowed to contain the line.
        error = recycle.RecycleError(
            "build", f"sealed-image.sh echoed odile.token={TOKEN} and failed"
        )
        self.assertNotIn(TOKEN, str(error))
        self.assertNotIn(TOKEN, error.reason)
        self.assertIn("odile.token=<redacted>", error.reason)


class RecordingFence:
    """The Fence's contract, recorded instead of enacted against /root/.odile."""

    instances: list["RecordingFence"] = []

    def __init__(self, *args, **kwargs) -> None:
        self.calls: list = []
        RecordingFence.instances.append(self)

    def recover(self) -> None:
        self.calls.append("recover")

    def widen(self, server_id: str) -> None:
        self.calls.append(("widen", server_id))

    def restore(self) -> dict:
        self.calls.append("restore")
        return {"match": True, "mode": 0o600, "sha256": "00"}


class RecycleOrderTests(unittest.TestCase):
    """The whole order against a temp database, with every seam recorded."""

    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-recycle-order-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.directory, True))
        self.db = self.directory / "waitlist.db"
        self.scratch = self.directory / "scratch"
        self.scratch.mkdir()
        self.chroot = self.directory / "chroot"
        (self.chroot / "usr/local/lib/bb").mkdir(parents=True)
        self.snp = self.chroot / "usr/local/lib/bb/snpreport"
        self.snp.write_bytes(b"servury release snpreport\n")
        self.snp_sha = hashlib.sha256(self.snp.read_bytes()).hexdigest()
        self.root = self.directory / "build-root"
        (self.root / "release").mkdir(parents=True)
        (self.root / "release/release.json").write_text(
            json.dumps({"release": RELEASE}), encoding="utf-8"
        )
        self.lock = self.directory / "recycle.lock"
        self.config = Config(
            Path("/nonexistent/config.yaml"),
            {
                "state_db": str(self.db),
                "pool_recycle_root": str(self.root),
                "reseller_key": "k",
                "dns_zone": "odile.fyi",
            },
        )
        self.lease = pool.Lease(server_id=SERVER, slug=SLUG, ipv4=IPV4)
        self.calls: list[list[str]] = []
        self.envs: list[dict | None] = []
        self.lines: list[str] = []
        # Every composed line this run handed to the panel or the builder.
        self.cmdlines: list[str] = []
        self.dns_calls: list[tuple[str, str]] = []
        self.events: list[str] = []
        RecordingFence.instances = []
        self.seed_row()

    def seed_row(self) -> None:
        connection = sqlite3.connect(self.db)
        try:
            pool.ensure(connection)
            connection.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
                " state, reserved_by, reserved_at, reserved_until)"
                " VALUES (?, ?, ?, ?, 'reserved', ?, ?, ?)",
                (SERVER, IPV4, "odl-old", "2026-12-01T00:00:00Z", SLUG,
                 "2026-12-07T12:00:00Z", "2026-12-07T14:00:00Z"),
            )
            connection.commit()
        finally:
            connection.close()

    def state(self) -> sqlite3.Row:
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        return connection.execute(
            "SELECT state, failures FROM machine_pool WHERE server_id = ?", (SERVER,)
        ).fetchone()

    def recording_run(self, argv, env=None):
        self.calls.append([str(item) for item in argv])
        self.envs.append(env)
        name = Path(str(argv[0])).name
        self.events.append("build:" + name)
        if "--cmdline-file" in argv:
            try:
                self.cmdlines.append(
                    Path(str(argv[argv.index("--cmdline-file") + 1])).read_text(
                        encoding="utf-8"))
            except OSError:
                pass
        out = Path(str(argv[argv.index("--out") + 1])) if "--out" in argv else None
        if name == "sealed-image.sh" and out is not None:
            (out / "odile-tenant-sealed.raw").write_bytes(b"disk bytes")
        elif name == "uki.sh":
            target = Path(str(argv[argv.index("--in") + 1]))
            (target / "odile-tenant.efi").write_bytes(b"uki bytes")
        return mock.Mock(returncode=0, stdout="", stderr="")

    def run_recycle(self, provider=None, config=None, dns_handler=None):
        patches = [
            mock.patch.object(pool, "LOCK_PATH", self.lock),
            mock.patch.object(dns, "DEFAULT_TOKEN_FILE", self.directory / "token"),
            mock.patch.dict(os.environ, {
                "TMPDIR": str(self.scratch),
                "ODILE_BLACKBOX_CHROOT": str(self.chroot),
                "ODILE_BLACKBOX_SOURCE": str(self.directory / "source"),
            }),
            mock.patch.object(recycle, "SNPRREPORT_SHA256", self.snp_sha),
            mock.patch.object(recycle, "RUN", self.recording_run),
            mock.patch.object(
                recycle, "PROVIDER_GET",
                provider or (lambda config, action, server_id: {"network": NETWORK}),
            ),
            mock.patch.object(recycle, "VERIFY_FETCH", lambda url: 200),
            mock.patch.object(recycle, "SLEEP", lambda seconds: None),
            mock.patch.object(recycle, "Fence", RecordingFence),
            mock.patch.object(
                recycle, "ensure_dns",
                dns_handler or (lambda config, *, slug, ipv4: (
                    self.dns_calls.append((slug, ipv4)),
                    self.events.append("dns"),
                )[-1]),
            ),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        return recycle.recycle(
            config or self.config, lease=self.lease, public_key=KEY, token=TOKEN,
            release=RELEASE, out=self.lines.append,
        )

    def test_the_panel_recycle_and_the_console_disarm_are_both_run(self) -> None:
        result = self.run_recycle()
        panel = next(argv for argv in self.calls if "--recycle" in argv)
        self.assertEqual(panel[0], str(self.root / "tools/servury_panel.py"))
        self.assertEqual(panel[panel.index("--server") + 1], SERVER)
        self.assertEqual(panel[panel.index("--os") + 1], "debian13")
        self.assertIn("--want-measured", panel)
        self.assertEqual(
            Path(panel[panel.index("--cmdline-file") + 1]).name, "line.txt"
        )
        self.assertIn("--apply", panel)
        self.assertIn("--confirm", panel)
        self.assertEqual(panel[panel.index("--wait") + 1], "420")
        self.assertTrue(
            result.urls["uki_url"].startswith(
                f"https://odile.fyi/releases/uki/{result.pair.uki_sha[:16]}.efi"
            )
        )
        self.assertTrue(
            result.urls["disk_url"].startswith(
                f"https://odile.fyi/releases/disks/{result.pair.disk_sha[:16]}.raw"
            )
        )

        console = next(argv for argv in self.calls if "--console" in argv)
        self.assertEqual(console[console.index("--action") + 1], "off")
        self.assertIn("--apply", console)

        fence = RecordingFence.instances[0]
        self.assertEqual(
            fence.calls, ["recover", ("widen", SERVER), "restore"]
        )
        self.assertEqual(self.dns_calls, [(SLUG, IPV4)])
        self.assertEqual(self.state()["state"], "wiping")
        self.assertEqual(self.state()["failures"], 0)
        # Every build/publish call ran with TMPDIR and ODILE_SEALED_ROOTFS in
        # this run's own 0700 scratch, not the unit's shared tree (ADR-009 §5.3).
        build_envs = [env for env in self.envs if env is not None]
        self.assertEqual(len(build_envs), 5, self.envs)
        for env in build_envs:
            self.assertTrue(env["TMPDIR"].startswith(str(self.scratch)))
            self.assertTrue(env["ODILE_SEALED_ROOTFS"].startswith(str(self.scratch)))
        # The build directory is 0700 and gone; nothing is left in the scratch.
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_the_log_names_the_phases_and_never_the_token(self) -> None:
        self.run_recycle()
        joined = "\n".join(self.lines)
        self.assertIn("line composed", joined)
        self.assertIn("odile.token=<redacted>", joined)
        self.assertNotIn(TOKEN, joined)
        self.assertIn("snpreport 1e2a6c07", joined)
        self.assertIn("published", joined)
        self.assertIn("fence trimmed " + SERVER, joined)
        self.assertIn("restored sha256 match=True mode 600", joined)
        self.assertIn("/verify 200 after", joined)
        self.assertTrue(all("\n" not in line for line in self.lines))

    def test_a_refused_line_returns_the_machine_and_counts_the_failure(self) -> None:
        network = {key: value for key, value in NETWORK.items() if key != "gateway4"}
        with self.assertRaises(recycle.RecycleError) as caught:
            self.run_recycle(
                provider=lambda config, action, server_id: {"network": network}
            )
        self.assertEqual(caught.exception.step, "line")
        self.assertEqual(self.state()["state"], "available")
        self.assertEqual(self.state()["failures"], 1)
        self.assertTrue(
            any("FAILED at line:" in line and "back in the pool" in line
                for line in self.lines)
        )
        self.assertIn(SERVER, next(
            line for line in self.lines if "FAILED at line:" in line
        ))
        self.assertEqual(self.dns_calls, [], "a refused line must write no DNS record")
        self.assertFalse(any("--recycle" in argv for argv in self.calls))

    def test_the_dns_record_is_written_at_the_top_before_build_and_panel(self) -> None:
        self.run_recycle()
        self.assertEqual(self.dns_calls, [(SLUG, IPV4)])
        self.assertEqual(self.events.count("dns"), 1)
        dns_at = self.events.index("dns")
        build_at = next(
            index for index, event in enumerate(self.events)
            if event in ("build:sealed-initrd.sh", "build:sealed-image.sh",
                         "build:uki.sh")
        )
        panel_at = self.events.index("build:servury_panel.py")
        self.assertLess(dns_at, build_at)
        self.assertLess(dns_at, panel_at)
        # The A record is also written before the build's first RUN call.
        first_build_call = next(
            index for index, argv in enumerate(self.calls)
            if Path(argv[0]).name in ("sealed-initrd.sh", "sealed-image.sh",
                                      "uki.sh")
        )
        self.assertEqual(first_build_call, 0, "the build is the first RUN call")
        # And it is written once: no second ensure_dns after the panel.
        self.assertEqual(self.events.count("dns"), 1)

    def test_a_dns_failure_stops_before_any_build_or_panel_call(self) -> None:
        def refuse_dns(config, *, slug, ipv4):
            self.dns_calls.append((slug, ipv4))
            self.events.append("dns")
            raise recycle.RecycleError("verify", "dns: token refused")

        with self.assertRaises(recycle.RecycleError) as caught:
            self.run_recycle(dns_handler=refuse_dns)
        self.assertEqual(caught.exception.step, "verify")
        self.assertFalse(
            any(Path(argv[0]).name in ("sealed-initrd.sh", "sealed-image.sh",
                                       "uki.sh") or "--recycle" in argv
                for argv in self.calls)
        )
        self.assertEqual(self.state()["state"], "available")
        self.assertEqual(self.state()["failures"], 1)

    def test_the_provider_s_boot_image_payload_is_read_under_boot_image(self) -> None:
        """Measured 2026-12-09T04:22:04Z: `line: no network facts: ipv4 is missing`.

        `providers/servury.boot_image()` answers the API's `data` object,
        `{"boot_image": {"network": …}, "server": …}` (the adapter returns
        `payload["data"]`; the live GET carries the previous tenant's
        `image.cmdline` beside it). The recycle read `data["network"]`, found
        nothing, and refused every drawn machine at `line` — the first live use
        of the draw path. The line must be composed from the nested object.
        """
        payload = {"boot_image": {"network": NETWORK},
                   "server": {"id": SERVER, "hostname": "odl-old"}}
        result = self.run_recycle(
            provider=lambda config, action, server_id: payload)
        self.assertEqual(result.server_id, SERVER)
        composed = next(line for line in self.cmdlines if "bb.ip4=" in line)
        self.assertIn("bb.ip4=203.0.113.87", composed)
        self.assertIn("bb.gw4=203.0.113.1", composed)
        # The previous tenant's image command line never reaches the new line.
        self.assertNotIn("odl-old:ens18:off", composed)

    def test_the_flat_network_shape_is_still_read_beside_the_nested_one(self) -> None:
        # The seam's own tests and any older capture hand `PROVIDER_GET` the
        # flat `{"network": …}` object; the adapter's real shape wins when both
        # are present, so a future payload carrying both cannot pick the stale.
        flat = self.run_recycle(
            provider=lambda config, action, server_id: {"network": NETWORK})
        self.assertIn("bb.ip4=203.0.113.87",
                      next(line for line in self.cmdlines if "bb.ip4=" in line))
        self.cmdlines.clear()
        stale = {key: value for key, value in NETWORK.items() if key != "ipv4"}
        both = self.run_recycle(provider=lambda config, action, server_id: {
            "network": stale, "boot_image": {"network": NETWORK}})
        self.assertEqual(both.server_id, SERVER)

    def test_a_busy_fence_releases_without_a_failure_count(self) -> None:
        # A second run holds the lock: the machine is ours, not the machine's.
        descriptor = os.open(str(self.lock), os.O_CREAT | os.O_RDWR, 0o600)
        self.addCleanup(os.close, descriptor)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with self.assertRaises(recycle.RecycleError) as caught:
            self.run_recycle()
        self.assertEqual(caught.exception.step, "fence")
        self.assertEqual(caught.exception.reason, "held")
        self.assertEqual(self.state()["state"], "available")
        self.assertEqual(self.state()["failures"], 0)


    def write_pin(self, releases: dict) -> Path:
        path = self.directory / "odile-verify.pin"
        path.write_text(json.dumps({"schema": 2, "releases": releases}),
                        encoding="utf-8")
        return path

    def test_an_unpinned_boot_release_prints_a_warning(self) -> None:
        # A UKI built at a release the pin has no `releases` entry for bakes
        # that id into `bb.release=`, so its tenant fails `odile-verify` at
        # `release not pinned`; the recycle names the missing entry once after
        # the pair is built instead of letting the first verify be the alarm.
        missing = self.write_pin({"2026.11.1": {}})
        config = Config(
            self.config.path,
            dict(self.config.values, release_pin=str(missing)),
        )
        line = recycle.unpinned_boot_release(config, RELEASE)
        self.assertIsInstance(line, str)
        self.assertIn(RELEASE, line)
        self.assertIn("releases", line)
        self.assertIn("release not pinned", line)
        outcome = self.run_recycle(config=config)
        self.assertEqual(outcome.server_id, SERVER)
        self.assertEqual(
            [item for item in self.lines if "release not pinned" in item],
            [line],
        )

        unreadable = self.directory / "absent" / "odile-verify.pin"
        broken = Config(
            self.config.path,
            dict(self.config.values, release_pin=str(unreadable)),
        )
        message = recycle.unpinned_boot_release(broken, RELEASE)
        self.assertIsInstance(message, str)
        self.assertIn(str(unreadable), message)
        self.assertIn("cannot be checked", message)

        pinned = self.write_pin(
            {RELEASE: {"release_url": "https://odile.fyi/releases/release-x/"}}
        )
        pinned_config = Config(
            self.config.path,
            dict(self.config.values, release_pin=str(pinned)),
        )
        self.assertIsNone(recycle.unpinned_boot_release(pinned_config, RELEASE))
        self.lines.clear()
        self.run_recycle(config=pinned_config)
        self.assertFalse(
            any("release not pinned" in item or "odile-verify.pin" in item
                for item in self.lines),
            self.lines,
        )


class FakeVerifyClock:
    """A monotonic clock whose only advance is the wait's own SLEEP."""

    def __init__(self, answer_at: float | None) -> None:
        self.now = 0.0
        self.answer_at = answer_at
        self.fetch_times: list[float] = []
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self.now > recycle.VERIFY_TIMEOUT_SECONDS:
            raise AssertionError("SLEEP advanced past the deadline")

    def fetch(self, url: str) -> int | None:
        self.fetch_times.append(self.now)
        if url != f"https://{SLUG}.test.odile.fyi/verify":
            raise AssertionError(f"unexpected url {url}")
        if self.answer_at is None:
            return None
        return 200 if self.now >= self.answer_at else None


class VerifyWaitTests(unittest.TestCase):
    """The `/verify` wait outlives the measured guest installer (ODL-1121).

    Measured 2026-12-31 on the bench (`fleet-rowan-45`): the wait began
    ~04:11:00Z, `/verify` answered 200 at 04:27:31Z — 990 s later — and the
    guest installer ran 14m 49s to `tenant: provisioned` at 04:28:48Z. At the
    old 900 s bound the wait raised at 04:26:05Z.
    """

    def test_the_bound_is_at_least_thirty_minutes_and_the_interval_stays_fifteen(self):
        self.assertGreaterEqual(recycle.VERIFY_TIMEOUT_SECONDS, 1800.0)
        self.assertEqual(recycle.VERIFY_INTERVAL_SECONDS, 15.0)

    def wait(self, world: FakeVerifyClock) -> float:
        with mock.patch.object(recycle.time, "monotonic", world.monotonic), \
                mock.patch.object(recycle, "SLEEP", world.sleep), \
                mock.patch.object(recycle, "VERIFY_FETCH", world.fetch):
            return recycle._wait_verify(SLUG, "test.odile.fyi")

    def patches(self, world: FakeVerifyClock):
        return (
            mock.patch.object(recycle.time, "monotonic", world.monotonic),
            mock.patch.object(recycle, "SLEEP", world.sleep),
            mock.patch.object(recycle, "VERIFY_FETCH", world.fetch),
        )

    def test_a_verify_that_answers_at_the_measured_990s_returns(self) -> None:
        world = FakeVerifyClock(answer_at=990.0)
        self.assertGreater(recycle.VERIFY_TIMEOUT_SECONDS, 990.0)
        elapsed = self.wait(world)
        self.assertEqual(elapsed, 990.0)
        self.assertEqual(world.fetch_times[-1], 990.0)
        self.assertEqual(world.sleeps, [15.0] * 66)

    def test_verify_returns_when_200_answers_just_before_the_deadline(self) -> None:
        just_before = (
            recycle.VERIFY_TIMEOUT_SECONDS - recycle.VERIFY_INTERVAL_SECONDS
        )
        world = FakeVerifyClock(answer_at=just_before)
        elapsed = self.wait(world)
        self.assertEqual(elapsed, just_before)
        self.assertLess(elapsed, recycle.VERIFY_TIMEOUT_SECONDS)
        self.assertEqual(
            world.fetch_times,
            [15.0 * step for step in range(int(just_before // 15.0) + 1)],
        )
        self.assertEqual(world.sleeps, [15.0] * int(just_before // 15.0))

    def test_verify_still_raises_at_the_deadline(self) -> None:
        world = FakeVerifyClock(answer_at=None)
        patcher_monotonic, patcher_sleep, patcher_fetch = self.patches(world)
        with patcher_monotonic, patcher_sleep, patcher_fetch:
            with self.assertRaises(recycle.RecycleError) as caught:
                recycle._wait_verify(SLUG, "test.odile.fyi")
        self.assertEqual(caught.exception.step, "verify")
        self.assertEqual(
            caught.exception.reason,
            f"https://{SLUG}.test.odile.fyi/verify did not answer 200 within 1800s",
        )
        deadline_step = int(1800.0 // 15.0)
        self.assertEqual(
            world.fetch_times,
            [15.0 * step for step in range(deadline_step + 1)],
        )
        self.assertEqual(world.sleeps, [15.0] * deadline_step)
        self.assertEqual(world.now, 1800.0)


class VerifyPageReadinessTests(unittest.TestCase):
    """A fresh tenant's `/verify` 200 means the installer ended (ODL-1123).

    The recycle wait (`recycle._wait_verify`) and the account queue's
    readiness probe (`health.guest_answer` -> `provision_state = ready`) both
    read a `/verify` 200 as the machine being ready. On 2026-12-31
    `fleet-rowan-45` answered 200 at 04:27:31Z while the installer ran until
    04:28:48Z (`tenant: provisioned`), so the page itself must stay non-200
    until the installer writes `/etc/odile/provisioned.json` after
    `ensure_repo_key` and `ensure_backup_repo`.

    The gate is opt-in via `--provisioned-file` (review round 1): the
    tenant's `odile-verify.service` unit passes the marker, while the demo
    host's existing unit and a fixture `--root` run without it and keep
    serving 200.
    """

    def get(self, port: int, path: str):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode(
                "utf-8", "replace")
        finally:
            connection.close()

    def test_verify_answers_503_until_the_provisioned_marker_exists(self):
        with tempfile.TemporaryDirectory(prefix="odl1123-") as tmp:
            root = Path(tmp)
            marker = root / "etc" / "odile" / "provisioned.json"
            marker.parent.mkdir(parents=True)
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "verify" / "verify.py"),
                 "--serve", "--bind", "127.0.0.1", "--port", "0",
                 "--root", str(root), "--provisioned-file", str(marker),
                 "--template", str(ROOT / "templates" / "verify.html"),
                 "--now", "2026-12-31T04:27:31Z"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                assert process.stdout is not None
                line = process.stdout.readline().strip()
                match = re.search(r"http://\S+:(\d+)/", line)
                self.assertIsNotNone(match, "no server address printed: %r" % line)
                port = int(match.group(1))

                status, headers, body = self.get(port, "/verify")
                self.assertEqual(status, 503, body)
                self.assertEqual(headers.get("Retry-After"), "15")
                self.assertIn("still finishing its install", body)
                self.assertNotIn("state-pass", body)

                marker.write_text(json.dumps({
                    "schema": "odile.provisioned.v1", "slug": SLUG,
                    "instance_id": "e444ed7d"}) + "\n", encoding="utf-8")
                status, _headers, body = self.get(port, "/verify")
                self.assertEqual(status, 200, body)
                self.assertIn("<!doctype html>", body.lower())
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                if process.stdout is not None:
                    process.stdout.close()

    def _serve(self, arguments: list[str]):
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "verify" / "verify.py"),
             "--serve", "--bind", "127.0.0.1", "--port", "0",
             "--template", str(ROOT / "templates" / "verify.html"),
             "--now", "2026-12-31T04:27:31Z", *arguments],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert process.stdout is not None
        line = process.stdout.readline().strip()
        match = re.search(r"http://\S+:(\d+)/", line)
        self.assertIsNotNone(match, "no server address printed: %r" % line)
        return process, int(match.group(1))

    def _stop(self, process) -> None:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        if process.stdout is not None:
            process.stdout.close()

    def test_without_the_provisioned_flag_the_page_is_not_gated(self):
        """The gate is opt-in: no flag, no marker, still 200 (the demo host).

        The demo host's installed `odile-verify.service` has no
        `--provisioned-file` and its installer converged before the marker
        existed. A live-root default gate would turn its `/verify` 503 on the
        next `deploy_demo_icons.py` run and fail that deploy's own 200 check.
        """
        with tempfile.TemporaryDirectory(prefix="odl1123-optin-") as tmp:
            root = Path(tmp)
            process, port = self._serve(["--root", str(root)])
            try:
                status, _headers, body = self.get(port, "/verify")
                self.assertEqual(status, 200, body)
                self.assertIn("<!doctype html>", body.lower())
            finally:
                self._stop(process)

    def test_the_tenant_verify_unit_opts_in_to_the_gate(self):
        """The tenant's unit passes the marker; the image's copy matches.

        The installer renders `VERIFY_UNIT_TEMPLATE` for the fresh tenant
        before the marker exists, so the 503 window stays closed there while
        the demo host (no flag) stays 200.
        """
        spec = importlib.util.spec_from_file_location(
            "odile_install_odl1123", ROOT / "installer" / "odile_install.py")
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        unit = module.VERIFY_UNIT_TEMPLATE.format(
            source="/usr/local/lib/odile/verify.py",
            template="/usr/local/lib/odile/verify.html",
            port=8098,
            provisioned="/etc/odile/provisioned.json")
        self.assertIn("--provisioned-file /etc/odile/provisioned.json", unit)
        image_unit = (ROOT / "deploy" / "image" / "odile-verify.service").read_text(
            encoding="utf-8")
        self.assertIn("--provisioned-file /etc/odile/provisioned.json", image_unit)


class RedactSeamTests(unittest.TestCase):
    def test_redact_leaves_other_tokens_alone(self) -> None:
        text = "bb.key=AAAA odile.token=ff" + "00" * 31 + " seal_id=0123456789abcdef"
        masked = recycle.redact(text)
        self.assertEqual(
            masked, "bb.key=AAAA odile.token=<redacted> seal_id=0123456789abcdef"
        )


if __name__ == "__main__":
    unittest.main()
