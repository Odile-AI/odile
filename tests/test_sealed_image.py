#!/usr/bin/python3
"""Tests for the sealed image bench (ODL-454).

Two layers, both fast and hermetic:

* the C stand-in for Servury's snpreport is compiled once and exercised
  against Python's hashlib/hmac and against the spike's reference decoder.
  This is the piece the boot chain actually calls, so it is tested by running
  it, not by reading its source;
* the harness that decides whether a boot unsealed or failed closed is driven
  from a written serial file, the same way the host reads a real QEMU serial
  log.

The QEMU, debootstrap and LUKS runs are the card's evidence, not this suite.
"""

from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import hmac
import http.client
import http.server
import importlib.util
import io
import json
import os
import pathlib
import re
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy" / "image"))

import bench  # noqa: E402

SOURCE = ROOT / "deploy" / "image" / "bench-snpreport.c"
SEAL_REF = ROOT / "spike" / "sealed-unlock" / "seal_ref.py"
PIN = ROOT / "deploy" / "image" / "tenant-image.pin"
HOOK = ROOT / "spike" / "sealed-unlock" / "initramfs" / "bb-sealed-unlock"
# The spike tree (the sealed-unlock hook, its stub harness and the reference
# decoder) is HQ-only: `/spike/` is in .git/info/exclude and is not part of the
# published tree. Tests that drive those bytes skip here, with this reason,
# instead of failing a public checkout's `make check`; at HQ they run.
SPIKE_MISSING = (
    "spike/sealed-unlock is HQ-only (excluded in .git/info/exclude) and absent "
    "from this checkout; the hook, its stub harness and the reference decoder "
    "are exercised at HQ"
)
# `sealed-initrd.sh` reads the same HQ-only hook before its dry-run branch and
# before its `--source` check, so a public checkout cannot run either of the
# two script tests below; they run at HQ.
INITRD_HOOK_MISSING = (
    "sealed-initrd.sh reads the HQ-only hook "
    "spike/sealed-unlock/initramfs/bb-sealed-unlock before it plans or checks "
    "--source, and that file is absent from this checkout; the script tests are "
    "exercised at HQ"
)
SEED = b"odile-bench-vcek-NOT-a-secret-32"
IMAGE = ROOT / "deploy" / "image"
# A rebuild fixture's previous instance. Same shape as a real instance id, and
# deliberately not one: the HQ leak deny list names the instance the ODL-938
# drill measured, so a fixture that quoted it failed the primary checkout's
# gate. No test asserts this value — the state's block is compared to the
# seed's own `backup.previous_instance` — so a synthetic stand-in loses nothing.
PREVIOUS_INSTANCE = "deadbeef-0000-4000-8000-00000000dead"
# The restore unit's sandbox test runs the unit's own ExecStart against a
# fixture restic repository in a transient systemd unit (ODL-938 §9.2); a host
# with no PID-1 systemd or no restic skips it instead of failing.
SYSTEMD_RUN = shutil.which("systemd-run") or ""
RESTIC = shutil.which("restic") or ""


def loop_claim_host_problem(mounts: str) -> str | None:
    """The skip reason `LoopClaimTests` owes on this host, or None to run it.

    `deploy/image/sealed-image.sh:427-430` refuses a host whose `/sys/fs/cgroup`
    is not a cgroup2 mount: it prints `HOST DAMAGE: /sys/fs/cgroup is not a
    cgroup2 mount` and exits 3 before the builder reaches its `loop` line, so a
    class that runs there fails in `_wait_for_luks_open` instead of skipping
    (measured in GitHub run 49083957026, 2026-12-13). The predicate is the
    script's own: `grep -q '^cgroup2 /sys/fs/cgroup ' /proc/mounts`.
    """
    for line in mounts.splitlines():
        if line.startswith("cgroup2 /sys/fs/cgroup "):
            return None
    return (
        "sealed-image.sh exits 3 on a host without this mount "
        "(deploy/image/sealed-image.sh:427-430: `grep -q '^cgroup2 "
        "/sys/fs/cgroup ' /proc/mounts` — HOST DAMAGE: /sys/fs/cgroup is not a "
        "cgroup2 mount)"
    )


def console_lines(output: str) -> list[str]:
    """The console transcript's lines (ODL-523).

    The unit prints exactly one `odile-firstboot:` line. A boot that runs the
    first-boot steps prints one `odile-hostkeys:` line in front of it — the key
    this boot generated or kept — and nothing else reaches the console.
    """
    return [line for line in output.splitlines() if line.strip()]


def firstboot_line(output: str) -> str:
    """The one `odile-firstboot:` line, with the console contract asserted."""
    lines = console_lines(output)
    boot = [line for line in lines if line.startswith("odile-firstboot:")]
    host = [line for line in lines if line.startswith("odile-hostkeys:")]
    assert len(lines) == 2 and len(boot) == 1 and len(host) == 1, output
    assert lines[0] == host[0], output
    return boot[0]


# A real ed25519 public key line; the measured `bb.key=` is its base64.
BOOT_KEY_TEXT = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFh7hQkST5vRDolO3yqwCARRugZahMdc+WgR69JsoXG "
    "odile-test throwaway boot key"
)


def _load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves a class's module through sys.modules, so a module
    # loaded by path must be registered before it is executed (the release
    # installer uses @dataclass at import time).
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


firstboot = _load("odile_firstboot", IMAGE / "odile-firstboot.py")
fixture = _load("odile_firstboot_fixture", IMAGE / "firstboot-fixture.py")

MANIFEST_CHECKER = IMAGE / "odile-manifest.py"


def ed25519_key(base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """A throwaway Ed25519 pair in the release's file shapes (PEM + SPKI)."""
    if not shutil.which("openssl"):
        raise unittest.SkipTest("openssl is missing")
    priv = base.with_suffix(".pem")
    pub = base.with_suffix(".pub")
    priv.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)],
                   check=True, capture_output=True, timeout=60)
    os.chmod(priv, 0o600)
    subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                   check=True, capture_output=True, timeout=60)
    return priv, pub


def sign_release_file(path: pathlib.Path, key: pathlib.Path) -> pathlib.Path:
    """Sign `path` the way `manifest.py sign` writes a release: base64, 76 cols."""
    result = subprocess.run(["openssl", "dgst", "-sign", str(key), str(path)],
                            check=True, capture_output=True, timeout=60)
    signature = path.parent / (path.name + ".sig")
    signature.write_bytes(base64.encodebytes(result.stdout))
    return signature


RELEASE_INSTALLER = b"#!/usr/bin/python3\nprint('the release installer')\n"
RELEASE_LISTENER = b"#!/usr/bin/python3\nprint('the release listener')\n"


def release_fixture(directory: pathlib.Path, key: pathlib.Path, *,
                    installer: bytes = RELEASE_INSTALLER) -> pathlib.Path:
    """The release/ directory shape: installer, signed manifest pair, listener.

    The manifest names the installer by hash, which is the relation the first
    boot's placement and CLAIMS 4.6 depend on.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "odile_install.py").write_bytes(installer)
    document = {
        "schema": 1,
        "mode": "scratch",
        "installer_sha256": hashlib.sha256(installer).hexdigest(),
        "generated_at": "2026-11-11T00:00:00Z",
    }
    manifest = directory / "manifest.json"
    manifest.write_bytes((json.dumps(document, indent=2, sort_keys=True) + "\n").encode())
    sign_release_file(manifest, key)
    (directory / "manifest.py").write_bytes(RELEASE_LISTENER)
    (directory / "odile-manifest.py").write_bytes(MANIFEST_CHECKER.read_bytes())
    (directory / "odile-manifest.service").write_bytes(
        (IMAGE / "odile-manifest.service").read_bytes())
    return directory


def expected_key(cmdline: str) -> bytes:
    return hmac.new(SEED, b"odile-bench-snp-v1\n" + cmdline.encode(), hashlib.sha256).digest()


class SnpreportTests(unittest.TestCase):
    """The stand-in, run as a binary: key derivation, format, exit codes."""

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("gcc"):
            raise unittest.SkipTest("gcc is not installed; the image build needs it")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.bin = cls.dir / "snpreport"
        subprocess.run(
            ["gcc", "-O2", "-static", "-s", "-o", str(cls.bin), str(SOURCE)],
            check=True, timeout=120,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_tool(self, *args: str, cmdline: str | None = None) -> subprocess.CompletedProcess:
        command = [str(self.bin), *args]
        if cmdline is not None:
            path = self.dir / "cmdline"
            path.write_text(cmdline + "\n")
            command += ["--cmdline-file", str(path)]
        return subprocess.run(command, capture_output=True, text=True, timeout=60)

    def test_selftest_passes(self) -> None:
        result = self.run_tool("--selftest")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("selftest ok", result.stdout)

    def test_fingerprint_matches_hashlib(self) -> None:
        data = self.dir / "abc"
        data.write_bytes(b"abc")
        result = self.run_tool("--fp", str(data))
        self.assertEqual(result.returncode, 0, result.stderr)
        import base64
        want = "SHA256:" + base64.b64encode(hashlib.sha256(b"abc").digest()).decode().rstrip("=")
        self.assertEqual(result.stdout.strip(), want)

    def test_the_key_is_hmac_over_the_measured_cmdline(self) -> None:
        result = self.run_tool("--key-hex", cmdline="root=/dev/mapper/root_crypt seal_id=bench")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), expected_key("root=/dev/mapper/root_crypt seal_id=bench").hex())

    def test_a_different_seal_id_derives_a_different_key(self) -> None:
        one = self.run_tool("--key-hex", cmdline="root=/dev/x seal_id=tenant-one")
        two = self.run_tool("--key-hex", cmdline="root=/dev/x seal_id=tenant-two")
        self.assertNotEqual(one.stdout, two.stdout)
        self.assertEqual(len(one.stdout.strip()), 64)

    def test_round_trip_and_fail_closed(self) -> None:
        plain = self.dir / "vol.key"
        plain.write_bytes(bytes(range(64)))
        blob = self.dir / "vol.blob"
        out = self.dir / "out.key"
        sealed = self.run_tool("--seal", str(plain), str(blob), cmdline="bb.host=one seal_id=a")
        self.assertEqual(sealed.returncode, 0, sealed.stderr)
        opened = self.run_tool("--unseal", str(blob), str(out), cmdline="bb.host=one seal_id=a")
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertEqual(out.read_bytes(), plain.read_bytes())

        # The changed command line is the card's fail-closed case: rc 6, the
        # code Servury's snpreport returns and the hook treats as "leave the
        # prompt".
        changed = self.run_tool("--unseal", str(blob), str(out), cmdline="bb.host=one seal_id=b")
        self.assertEqual(changed.returncode, 6, changed.stderr)

    def test_a_tampered_blob_returns_6(self) -> None:
        plain = self.dir / "tamper.key"
        plain.write_bytes(b"x" * 64)
        blob = self.dir / "tamper.blob"
        self.run_tool("--seal", str(plain), str(blob), cmdline="seal_id=t")
        data = bytearray(blob.read_bytes())
        data[-1] ^= 1
        blob.write_bytes(bytes(data))
        result = self.run_tool("--unseal", str(blob), str(self.dir / "nope"), cmdline="seal_id=t")
        self.assertEqual(result.returncode, 6, result.stderr)

    @unittest.skipUnless(SEAL_REF.is_file(), SPIKE_MISSING)
    def test_the_spike_reference_unseals_our_blob(self) -> None:
        plain = self.dir / "ref.key"
        plain.write_bytes(bytes(range(64)))
        blob = self.dir / "ref.blob"
        cmdline = "root=/dev/mapper/root_crypt seal_id=ref"
        self.run_tool("--seal", str(plain), str(blob), cmdline=cmdline)
        out = self.dir / "ref.out"
        result = subprocess.run(
            [sys.executable, str(SEAL_REF), expected_key(cmdline).hex(), "unseal", str(blob), str(out)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(out.read_bytes(), plain.read_bytes())

    @unittest.skipUnless(SEAL_REF.is_file(), SPIKE_MISSING)
    def test_we_unseal_the_spike_reference_blob(self) -> None:
        plain = self.dir / "back.key"
        plain.write_bytes(bytes(range(64)))
        blob = self.dir / "back.blob"
        cmdline = "root=/dev/mapper/root_crypt seal_id=back"
        result = subprocess.run(
            [sys.executable, str(SEAL_REF), expected_key(cmdline).hex(), "seal", str(plain), str(blob)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        out = self.dir / "back.out"
        opened = self.run_tool("--unseal", str(blob), str(out), cmdline=cmdline)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertEqual(out.read_bytes(), plain.read_bytes())


class SealedHarnessTests(unittest.TestCase):
    """The boot-side decision: opened, prompt, and the extra evidence line."""

    def wait(self, text: str, expect: str, timeout: float = 5) -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as tmp:
            serial = pathlib.Path(tmp) / "boot.log"
            serial.write_text(text)
            return bench.wait_sealed(serial, expect, timeout)

    def test_an_opened_boot_is_a_pass(self) -> None:
        ok, detail = self.wait(f"...\n{bench.SEALED_OPENED}\n", "opened")
        self.assertTrue(ok, detail)

    def test_a_prompt_is_the_documented_fail_closed_state(self) -> None:
        ok, detail = self.wait(
            f"bb-sealed-unlock: the blob is not sealed to this boot (unseal rc 6); leaving cryptroot's prompt\n"
            f"{bench.CRYPTROOT_PROMPT} \n",
            "prompt",
        )
        self.assertTrue(ok, detail)
        self.assertIn("failed the seal", detail)

    def test_a_prompt_without_the_hook_failure_is_not_a_fail_closed_pass(self) -> None:
        # The stock image also prompts; only the hook's own rc line proves the
        # prompt is the documented fail-closed state rather than a missing hook.
        ok, detail = self.wait(f"{bench.CRYPTROOT_PROMPT} \n", "prompt")
        self.assertFalse(ok, detail)
        self.assertIn("never reported a seal failure", detail)

    def test_a_prompt_after_an_open_is_not_a_fail_closed_pass(self) -> None:
        ok, detail = self.wait(f"{bench.SEALED_OPENED}\n{bench.CRYPTROOT_PROMPT}\n", "prompt")
        self.assertFalse(ok, detail)

    def test_a_missing_line_fails(self) -> None:
        ok, detail = self.wait("nothing here\n", "opened", timeout=0.1)
        self.assertFalse(ok)
        self.assertIn("no '", detail)

    def test_the_guest_sealed_line_is_parsed_and_is_not_a_sixth_check(self) -> None:
        text = "\n".join(
            f"ODILE-BENCH {name} PASS detail" for name in bench.CHECK_NAMES
        ) + "\nODILE-BENCH sealed-unlock PASS state opened; root_crypt active\n"
        checks, _ = bench.parse_guest(text)
        self.assertEqual(set(checks), set(bench.CHECK_NAMES))
        sealed = bench.parse_guest_sealed(text)
        self.assertIsNotNone(sealed)
        assert sealed is not None
        self.assertTrue(sealed.ok)

    def test_a_plain_image_has_no_sealed_check(self) -> None:
        with mock.patch.object(bench, "SEALED_STATE", pathlib.Path("/nonexistent/state")), \
                mock.patch.object(bench, "root_mapper_source", return_value="/dev/sda1"):
            self.assertIsNone(bench.check_sealed_unlock())

    def test_the_root_mount_is_read_from_proc_mounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mounts = pathlib.Path(tmp) / "mounts"
            mounts.write_text(
                "/dev/sda1 /boot ext4 rw 0 0\n"
                "/dev/mapper/root_crypt / ext4 rw,relatime 0 0\n"
                "proc /proc proc rw 0 0\n"
            )
            self.assertEqual(bench.root_mapper_source(mounts), "/dev/mapper/root_crypt")

    def test_a_missing_mounts_file_has_no_source(self) -> None:
        self.assertEqual(bench.root_mapper_source(pathlib.Path("/nonexistent/mounts")), "")

    @staticmethod
    def mapper_tree(tmp: str, dm_name: str) -> pathlib.Path:
        root = pathlib.Path(tmp)
        (root / "dev" / "mapper").mkdir(parents=True)
        (root / "dev" / "dm-0").write_text("")
        (root / "dev" / "mapper" / "root_crypt").symlink_to("../dm-0")
        (root / "sys" / "class" / "block" / "dm-0" / "dm").mkdir(parents=True)
        (root / "sys" / "class" / "block" / "dm-0" / "dm" / "name").write_text(dm_name + "\n")
        return root

    def test_the_mapper_name_comes_from_sysfs_not_the_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(bench.mapper_is_active("/dev/mapper/root_crypt", root=self.mapper_tree(tmp, "root_crypt")))
        with tempfile.TemporaryDirectory() as tmp:
            root = self.mapper_tree(tmp, "some_other_name")
            self.assertFalse(
                bench.mapper_is_active("/dev/mapper/root_crypt", root=root),
                "a symlink called root_crypt must not pass when the kernel's dm name differs",
            )

    def test_a_non_device_source_is_not_a_mapper(self) -> None:
        self.assertFalse(bench.mapper_is_active("overlay"))
        self.assertFalse(bench.mapper_is_active(""))

    def test_the_guest_check_names_the_root_device_without_cryptsetup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = pathlib.Path(tmp) / "state"
            state.write_text("opened\n")
            with mock.patch.object(bench, "SEALED_STATE", state), \
                    mock.patch.object(bench, "root_mapper_source", return_value="/dev/mapper/root_crypt"), \
                    mock.patch.object(bench, "mapper_is_active", return_value=True), \
                    mock.patch.object(bench.shutil, "which", return_value=None):
                check = bench.check_sealed_unlock()
        assert check is not None
        self.assertTrue(check.ok, check.detail)
        self.assertIn("/dev/mapper/root_crypt", check.detail)
        self.assertIn("dm name root_crypt", check.detail)

    def test_an_unsealed_state_fails_even_with_the_mapper_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = pathlib.Path(tmp) / "state"
            state.write_text("unseal-failed rc=6\n")
            with mock.patch.object(bench, "SEALED_STATE", state), \
                    mock.patch.object(bench, "root_mapper_source", return_value="/dev/mapper/other"), \
                    mock.patch.object(bench, "mapper_is_active", return_value=True):
                check = bench.check_sealed_unlock()
        assert check is not None
        self.assertFalse(check.ok)
        self.assertIn("unseal-failed rc=6", check.detail)

    def test_the_uki_boot_uses_ovmf_kernel_and_a_scsi_disk(self) -> None:
        captured: dict[str, list[str]] = {}

        def fake_popen(command, **kwargs):  # noqa: ANN001 - subprocess API
            captured["command"] = command
            return mock.MagicMock()

        with mock.patch.object(bench.subprocess, "Popen", side_effect=fake_popen):
            bench.boot_qemu_uki(
                pathlib.Path("/var/tmp/x.raw"), pathlib.Path("/var/tmp/x.efi"), pathlib.Path("/var/tmp/OVMF.fd"),
                pathlib.Path("/var/tmp/boot.log"), pathlib.Path("/var/tmp/bench.log"), 19132, 2048, 2,
            )
        command = captured["command"]
        self.assertEqual(command[command.index("-bios") + 1], "/var/tmp/OVMF.fd")
        self.assertEqual(command[command.index("-kernel") + 1], "/var/tmp/x.efi")
        self.assertIn("virtio-scsi-pci,id=scsi0", command)
        self.assertIn("scsi-hd,drive=disk0,bus=scsi0.0", command)
        serials = [command[i + 1] for i, value in enumerate(command) if value == "-serial"]
        self.assertEqual(serials, ["file:/var/tmp/boot.log", "file:/var/tmp/bench.log"])
        self.assertTrue(any("hostfwd=tcp:127.0.0.1:19132" in arg for arg in command))

    def test_a_tmpfs_disk_warns_and_names_var_tmp(self) -> None:
        # ODL-335: the sealed bench boots an 8 GB raw disk. On tmpfs that is
        # 8 GB of host memory plus the guest's RAM, and `df /` never shows it.
        with mock.patch.object(bench.subprocess, "Popen", return_value=mock.MagicMock()):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                bench.boot_qemu_uki(
                    pathlib.Path("/tmp/x.raw"), pathlib.Path("/var/tmp/x.efi"), pathlib.Path("/var/tmp/OVMF.fd"),
                    pathlib.Path("/var/tmp/boot.log"), pathlib.Path("/var/tmp/bench.log"), 19132, 2048, 2,
                )
        warning = err.getvalue()
        self.assertIn("/tmp/x.raw", warning)
        self.assertIn("/var/tmp", warning)
        self.assertEqual(len(warning.strip().splitlines()), 1, warning)


class ScriptTests(unittest.TestCase):
    """The shell entry points: dry runs name the right work and change nothing."""

    @unittest.skipUnless(HOOK.is_file(), INITRD_HOOK_MISSING)
    def test_sealed_initrd_dry_run_needs_no_source_and_names_it_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Only the chroot is a dry-run input; the blackbox-images source is
            # not. A host that has never had it must still get the plan — on
            # 11 Nov the check before the dry-run branch made `make check` red
            # after every reboot, because the fixture lived in /tmp (tmpfs).
            chroot = pathlib.Path(tmp) / "chroot"
            (chroot / "usr" / "sbin").mkdir(parents=True)
            mkinitramfs = chroot / "usr" / "sbin" / "mkinitramfs"
            mkinitramfs.write_text("#!/bin/sh\n")
            mkinitramfs.chmod(0o755)
            missing = pathlib.Path(tmp) / "no-such-blackbox-images"
            out = pathlib.Path(tmp) / "out"
            env = dict(os.environ, ODILE_BLACKBOX_SOURCE=str(missing))
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-initrd.sh"),
                 "--dry-run", "--out", str(out), "--chroot", str(chroot)],
                capture_output=True, text=True, timeout=60, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"no blackbox-images source at {missing}", result.stdout)
            self.assertIn("bb-sealed-unlock", result.stdout)
            self.assertIn("mkinitramfs", result.stdout)
            self.assertFalse(out.exists(), "sealed-initrd --dry-run created its output")

    @unittest.skipUnless(HOOK.is_file(), INITRD_HOOK_MISSING)
    def test_sealed_initrd_build_without_a_source_exits_2_and_names_the_flag(self) -> None:
        # The dry run plans; the build needs the tree. Removing the check must
        # not turn a missing source into a half-run build.
        with tempfile.TemporaryDirectory() as tmp:
            chroot = pathlib.Path(tmp) / "chroot"
            (chroot / "usr" / "sbin").mkdir(parents=True)
            mkinitramfs = chroot / "usr" / "sbin" / "mkinitramfs"
            mkinitramfs.write_text("#!/bin/sh\n")
            mkinitramfs.chmod(0o755)
            missing = pathlib.Path(tmp) / "no-such-blackbox-images"
            out = pathlib.Path(tmp) / "out"
            env = dict(os.environ, ODILE_BLACKBOX_SOURCE=str(missing))
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-initrd.sh"),
                 "--out", str(out), "--chroot", str(chroot)],
                capture_output=True, text=True, timeout=60, env=env,
            )
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn(f"no blackbox-images source at {missing}", result.stderr)
            self.assertIn("--source", result.stderr)
            self.assertFalse(out.exists(), "the build made its output before the source check")

    def test_sealed_image_dry_run_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "out"
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"),
                 "--dry-run", "--out", str(out)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("shred its private half", result.stdout)
            self.assertIn("luksFormat", result.stdout)
            self.assertFalse((out / "odile-tenant-sealed.raw").exists())

    def test_sealed_image_dry_run_names_the_release_placement(self) -> None:
        # ODL-472: the image must carry the release installer and the signed
        # manifest pair, or the first boot has nothing to place and CLAIMS 4.6
        # hashes a path that does not exist.
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["bash", str(IMAGE / "sealed-image.sh"), "--dry-run",
                 "--out", str(pathlib.Path(tmp) / "out")],
                capture_output=True, text=True, timeout=60,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("release/", result.stdout)
        self.assertIn("manifest", result.stdout)
        self.assertIn("odile-manifest.service", result.stdout)

    def test_uki_dry_run_names_signing_and_pinning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            boot = pathlib.Path(tmp) / "boot"
            boot.mkdir()
            for name in ("vmlinuz", "initrd.img"):
                (boot / name).write_bytes(b"x")
            (boot / "cmdline").write_text("root=/dev/x seal_id=bench\n")
            (boot / "uname").write_text("6.12.0-test\n")
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "uki.sh"),
                 "--dry-run", "--in", tmp, "--sign", "--pin", str(pathlib.Path(tmp) / "pin.json")],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("8731846c", result.stdout)
            self.assertIn("sbsign", result.stdout)
            self.assertIn("write the pin", result.stdout)

    def test_sealed_image_re_execs_into_a_private_mount_namespace(self) -> None:
        # The first fix ran `mount --make-rprivate /` in the host namespace and
        # made the *host* tree private (the demo reconcile broke until it was
        # made shared again). The re-exec must come after the dry-run exit and
        # before the first mount.
        text = (ROOT / "deploy" / "image" / "sealed-image.sh").read_text()
        reexec = 'exec unshare -m --propagation private "$0" "${ORIG_ARGS[@]}"'
        self.assertIn(reexec, text)
        self.assertIn("ODILE_SEALED_IN_NS", text)
        self.assertLess(text.index("ORIG_ARGS=(\"$@\")"), text.index("while [ $# -gt 0 ]"),
                        "the original argv must be saved before the option loop consumes it")
        self.assertLess(text.index('if [ "$DRY_RUN" = 1 ]'), text.index(reexec),
                        "--dry-run must not need a mount namespace")
        self.assertLess(text.index(reexec), text.index("\nmount --make-rprivate"))

    def test_the_namespace_re_exec_replays_the_arguments_and_leaves_the_host_alone(self) -> None:
        if os.geteuid() != 0:
            self.skipTest("sealed-image.sh refuses a non-root caller before the re-exec")
        if not shutil.which("unshare"):
            self.skipTest("unshare is missing")

        def root_propagation() -> list[str]:
            for line in pathlib.Path("/proc/self/mountinfo").read_text().splitlines():
                fields = line.split()
                if len(fields) > 6 and fields[4] == "/":
                    return [field for field in fields[6:] if field.startswith("shared:")]
            return []

        before = root_propagation()
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "out"
            boot = out / "boot"
            boot.mkdir(parents=True)
            for name in ("vmlinuz", "initrd.img"):
                (boot / name).write_bytes(b"x")
            (boot / "uname").write_text("6.12.0-test\n")
            snp = out / "bench-snpreport"
            snp.write_text("#!/bin/sh\nexit 0\n")
            snp.chmod(0o755)
            # An existing disk makes the child exit right after the re-exec, so
            # the test stops before any mount is made.
            (out / "odile-tenant-sealed.raw").write_bytes(b"")
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"), "--out", str(out)],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("private mount namespace", result.stdout)
            # The message names the --out the caller passed, not the default:
            # the re-exec replayed the command line.
            self.assertIn(str(out), result.stderr)
            self.assertIn("exists; pass --force", result.stderr)
        self.assertEqual(root_propagation(), before,
                         "the build changed the host mount propagation")

    @staticmethod
    def _cmdline_file(tmp: str, name: str, text: str) -> pathlib.Path:
        path = pathlib.Path(tmp) / name
        path.write_text(text + "\n")
        return path

    def test_sealed_image_can_reuse_an_exact_measured_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            line = (
                "root=/dev/mapper/root_crypt ro bb.host=odile-bench "
                "bb.ip4=192.0.2.10/24 bb.gw4=192.0.2.1 "
                "bb.key=c3NoLWVkMjU1MTkgQUFBQUMzTnphQzFsWkRJMU5URTVBQUFBSUFZU3o5SWVwbHJWenRXNVN5V2ZBcU9uNGlKMG5tS0NpZjhqNHlMMXExTzAgb2RpbGUtYmVuY2ggdGhyb3dhd2F5IGJvb3Qga2V5Cg== "
                "seal_id=odl454-bench-v1"
            )
            cmdline = self._cmdline_file(tmp, "cmdline", line)
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"),
                 "--dry-run", "--out", str(pathlib.Path(tmp) / "out"),
                 "--cmdline-file", str(cmdline)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("reuse the measured line", result.stdout)
            self.assertNotIn("generate a throwaway", result.stdout)

    def test_sealed_image_rejects_a_cmdline_without_an_ip4_token(self) -> None:
        """Round 4's defect: the installer's boot check needs one bb.ip4=."""
        with tempfile.TemporaryDirectory() as tmp:
            line = (
                "root=/dev/mapper/root_crypt ro bb.host=odile-bench "
                "bb.key=c3NoLWVkMjU1MTkgQUFBQUMzTnphQzFsWkRJMU5URTVBQUFBSUFZU3o5SWVwbHJWenRXNVN5V2ZBcU9uNGlKMG5tS0NpZjhqNHlMMXExTzAgb2RpbGUtYmVuY2ggdGhyb3dhd2F5IGJvb3Qga2V5Cg== "
                "seal_id=odl454-bench-v1"
            )
            cmdline = self._cmdline_file(tmp, "cmdline", line)
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"),
                 "--dry-run", "--out", str(pathlib.Path(tmp) / "out"),
                 "--cmdline-file", str(cmdline)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("bb.ip4=", result.stderr)
            self.assertIn("exactly one", result.stderr)

    def test_sealed_image_rejects_a_cmdline_without_a_seal_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmdline = self._cmdline_file(
                tmp, "cmdline", "root=/dev/mapper/root_crypt ro bb.key=c3NoZQ==")
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"),
                 "--dry-run", "--out", str(pathlib.Path(tmp) / "out"),
                 "--cmdline-file", str(cmdline)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("no seal_id=", result.stderr)

    def test_sealed_image_rejects_seal_id_with_cmdline_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmdline = self._cmdline_file(
                tmp, "cmdline", "root=/dev/mapper/root_crypt ro bb.key=c3NoZQ== seal_id=one")
            result = subprocess.run(
                ["bash", str(ROOT / "deploy" / "image" / "sealed-image.sh"),
                 "--dry-run", "--out", str(pathlib.Path(tmp) / "out"),
                 "--cmdline-file", str(cmdline), "--seal-id", "two"],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("mutually exclusive", result.stderr)


class RootfsCacheTests(unittest.TestCase):
    """ODL-1129: the rootfs is built once per release and reused from disk.

    The cache key binds the release id, the release document's sha256 and the
    bytes of every image input copied into the rootfs; a hit restores the
    cached tree into the fresh volume without running debootstrap or
    install-stack.sh. `--cache-only` is the loop-free seam: it exercises the
    same hit/miss branch against a plain directory instead of a LUKS disk.
    """

    MIRROR = "http://127.0.0.1:9/debian"

    def temp_tree(self, release_document: dict | None = None,
                  base: pathlib.Path | None = None,
                  booby_install_stack: bool = False) -> pathlib.Path:
        if base is None:
            base = pathlib.Path(tempfile.mkdtemp(prefix="odl1129-"))
            self.addCleanup(shutil.rmtree, base, True)
        tree = base / "tree"
        (tree / "deploy" / "image").mkdir(parents=True)
        (tree / "release").mkdir()
        shutil.copy2(IMAGE / "sealed-image.sh",
                     tree / "deploy" / "image" / "sealed-image.sh")
        document = release_document or {"release": "2026.12.29-1"}
        (tree / "release" / "release.json").write_text(
            json.dumps(document), encoding="utf-8")
        if booby_install_stack:
            for entry in IMAGE.iterdir():
                if entry.is_file() and entry.name not in (
                        "sealed-image.sh", "install-stack.sh"):
                    shutil.copy2(entry, tree / "deploy" / "image" / entry.name)
            stub = tree / "deploy" / "image" / "install-stack.sh"
            stub.write_text(
                "#!/bin/sh\necho ran > /install-stack-ran\nexit 42\n",
                encoding="utf-8")
            stub.chmod(0o755)
        return tree

    def dry_run(self, tree: pathlib.Path, cache: pathlib.Path) -> str:
        out = tree.parent / "out"
        result = subprocess.run(
            ["bash", str(tree / "deploy" / "image" / "sealed-image.sh"),
             "--dry-run", "--out", str(out), "--rootfs-cache", str(cache),
             "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def key_of(self, tree: pathlib.Path, cache: pathlib.Path) -> str:
        match = re.search(r"key=([0-9a-f]{64})", self.dry_run(tree, cache))
        self.assertIsNotNone(match, "the dry run did not name the cache key")
        return match.group(1)

    def disk_base(self) -> pathlib.Path:
        for candidate in ("/var/tmp", "/root", "/opt"):
            path = pathlib.Path(candidate)
            if not path.is_dir():
                continue
            fstype = subprocess.run(
                ["stat", "-f", "-c", "%T", str(path)],
                capture_output=True, text=True, check=True).stdout.strip()
            if fstype not in ("tmpfs", "ramfs"):
                return pathlib.Path(tempfile.mkdtemp(
                    prefix="odl1129-", dir=str(path)))
        self.skipTest("no disk-backed scratch directory for the rootfs cache")
        raise AssertionError("unreachable")

    def test_the_key_changes_when_the_release_id_or_document_sha_changes(self) -> None:
        base = pathlib.Path(tempfile.mkdtemp(prefix="odl1129-key-"))
        self.addCleanup(shutil.rmtree, base, True)
        cache = base / "cache"
        original = self.temp_tree(base=base / "one")
        same_id_other_doc = self.temp_tree(
            {"release": "2026.12.29-1", "notes": "a re-cut of the same id"},
            base=base / "two")
        other_id = self.temp_tree({"release": "2026.12.30-1"}, base=base / "three")
        same_again = self.temp_tree(base=base / "four")
        first = self.key_of(original, cache)
        self.assertEqual(first, self.key_of(same_again, cache))
        self.assertNotEqual(first, self.key_of(same_id_other_doc, cache),
                            "a re-cut document under the same id must move the key")
        self.assertNotEqual(first, self.key_of(other_id, cache),
                            "a new release id must move the key")

    def test_a_hit_plan_skips_debootstrap_and_install_stack(self) -> None:
        base = pathlib.Path(tempfile.mkdtemp(prefix="odl1129-plan-"))
        self.addCleanup(shutil.rmtree, base, True)
        tree = self.temp_tree(base=base)
        cache = base / "cache"
        key = self.key_of(tree, cache)
        miss = self.dry_run(tree, cache)
        self.assertIn(f"key={key} miss", miss)
        self.assertIn("debootstrap", miss)
        entry = cache / key
        (entry / "rootfs").mkdir(parents=True)
        (entry / "complete").write_text("", encoding="utf-8")
        hit = self.dry_run(tree, cache)
        self.assertIn(f"key={key} hit", hit)
        self.assertIn("skip debootstrap and install-stack.sh", hit)
        self.assertNotIn("would run debootstrap", hit)

    @unittest.skipUnless(os.geteuid() == 0, "sealed-image.sh runs as root")
    @unittest.skipUnless(shutil.which("unshare"), "the build re-execs through unshare")
    def test_a_hit_restores_the_tree_with_modes_ownership_and_setuid_bits(self) -> None:
        base = self.disk_base()
        self.addCleanup(shutil.rmtree, base, True)
        tree = self.temp_tree(base=base, booby_install_stack=True)
        cache = base / "cache"
        cache.mkdir(mode=0o755)
        os.chmod(cache, 0o755)
        key = self.key_of(tree, cache)
        rootfs = cache / key / "rootfs"
        (rootfs / "etc" / "odile").mkdir(parents=True)
        (rootfs / "usr" / "bin").mkdir(parents=True)
        secret = rootfs / "etc" / "odile" / "secret"
        secret.write_text("root-only secret\n", encoding="utf-8")
        secret.chmod(0o600)
        os.chmod(rootfs / "etc" / "odile", 0o700)
        owned = rootfs / "etc" / "odile" / "owned"
        owned.write_text("tenant uid\n", encoding="utf-8")
        owned.chmod(0o640)
        os.chown(owned, 1234, 2345)
        suid = rootfs / "usr" / "bin" / "suid-tool"
        suid.write_bytes(b"#!/bin/sh\n")
        suid.chmod(0o4755)
        link = rootfs / "usr" / "bin" / "suid-link"
        os.symlink("suid-tool", link)
        first = rootfs / "etc" / "hard-a"
        second = rootfs / "etc" / "hard-b"
        first.write_text("hardlink\n", encoding="utf-8")
        os.link(first, second)
        (cache / key / "manifest.txt").write_text(
            f"key={key}\n", encoding="utf-8")
        (cache / key / "complete").write_text("", encoding="utf-8")

        target = base / "target"
        out = base / "out"
        env = {"PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"),
               "HOME": "/root", "LANG": "C"}
        result = subprocess.run(
            ["bash", str(tree / "deploy" / "image" / "sealed-image.sh"),
             "--out", str(out),
             "--rootfs-cache", str(cache), "--cache-only",
             "--rootfs", str(target), "--force", "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"key={key} hit", result.stdout)
        self.assertIn("skip debootstrap and install-stack.sh", result.stdout)
        self.assertFalse(out.exists(),
                         "--cache-only must not create --out, the raw disk or boot files")
        # A second --cache-only run into a fresh target needs no --force: the
        # only per-out state a cache-only run rejects is the raw disk, and it
        # never writes one.
        second = subprocess.run(
            ["bash", str(tree / "deploy" / "image" / "sealed-image.sh"),
             "--out", str(out),
             "--rootfs-cache", str(cache), "--cache-only",
             "--rootfs", str(base / "target2"), "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn(f"key={key} hit", second.stdout)
        self.assertFalse(out.exists(), "--cache-only wrote under --out")
        self.assertEqual(stat.S_IMODE(cache.stat().st_mode), 0o700)
        restored_secret = target / "etc" / "odile" / "secret"
        self.assertEqual(restored_secret.read_text(), "root-only secret\n")
        self.assertEqual(stat.S_IMODE(restored_secret.stat().st_mode), 0o600)
        self.assertEqual(restored_secret.stat().st_uid, 0)
        self.assertEqual(restored_secret.stat().st_gid, 0)
        self.assertEqual(
            stat.S_IMODE((target / "etc" / "odile").stat().st_mode), 0o700)
        restored_owned = target / "etc" / "odile" / "owned"
        self.assertEqual(restored_owned.stat().st_uid, 1234)
        self.assertEqual(restored_owned.stat().st_gid, 2345)
        self.assertEqual(stat.S_IMODE(restored_owned.stat().st_mode), 0o640)
        restored_suid = target / "usr" / "bin" / "suid-tool"
        self.assertTrue(stat.S_IMODE(restored_suid.stat().st_mode) & 0o4000,
                        "the setuid bit must survive the copy")
        restored_link = target / "usr" / "bin" / "suid-link"
        self.assertTrue(restored_link.is_symlink())
        self.assertEqual(os.readlink(restored_link), "suid-tool")
        self.assertTrue(os.path.samefile(target / "etc" / "hard-a",
                                         target / "etc" / "hard-b"),
                        "hard links must survive the copy")
        self.assertFalse((target / "install-stack-ran").exists(),
                         "a cache hit must not invoke install-stack.sh")

    @unittest.skipUnless(os.geteuid() == 0, "sealed-image.sh runs as root")
    @unittest.skipUnless(shutil.which("unshare"), "the build re-execs through unshare")
    def test_a_changed_release_misses_and_does_not_restore_the_stale_tree(self) -> None:
        base = self.disk_base()
        self.addCleanup(shutil.rmtree, base, True)
        old_tree = self.temp_tree(base=base / "old")
        cache = base / "cache"
        old_key = self.key_of(old_tree, cache)
        rootfs = cache / old_key / "rootfs"
        rootfs.mkdir(parents=True)
        (rootfs / "STALE").write_text("old release\n", encoding="utf-8")
        (cache / old_key / "complete").write_text("", encoding="utf-8")
        new_tree = self.temp_tree({"release": "2026.12.30-1"},
                                  base=base / "new", booby_install_stack=True)
        target = base / "target"
        env = {"PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"),
               "HOME": "/root", "LANG": "C"}
        result = subprocess.run(
            ["bash", str(new_tree / "deploy" / "image" / "sealed-image.sh"),
             "--rootfs-cache", str(cache), "--cache-only",
             "--rootfs", str(target), "--force", "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertNotEqual(result.returncode, 0,
                            "a new release key must not hit the old entry")
        self.assertIn("miss", result.stdout + result.stderr)
        self.assertFalse((target / "STALE").exists(),
                         "the stale cached tree must not be restored")

    @unittest.skipUnless(os.geteuid() == 0, "sealed-image.sh runs as root")
    @unittest.skipUnless(shutil.which("unshare"), "the build re-execs through unshare")
    def test_a_cache_on_tmpfs_is_refused_before_anything_is_built(self) -> None:
        if not pathlib.Path("/dev/shm").is_dir():
            self.skipTest("/dev/shm is absent")
        fstype = subprocess.run(
            ["stat", "-f", "-c", "%T", "/dev/shm"],
            capture_output=True, text=True, check=True).stdout.strip()
        if fstype not in ("tmpfs", "ramfs"):
            self.skipTest("/dev/shm is not tmpfs on this host")
        base = self.disk_base()
        self.addCleanup(shutil.rmtree, base, True)
        tree = self.temp_tree(base=base)
        cache = pathlib.Path(f"/dev/shm/odl1129-cache-{os.getpid()}")
        self.addCleanup(shutil.rmtree, cache, True)
        env = {"PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"),
               "HOME": "/root", "LANG": "C"}
        out = base / "out"
        result = subprocess.run(
            ["bash", str(tree / "deploy" / "image" / "sealed-image.sh"),
             "--out", str(out),
             "--rootfs-cache", str(cache), "--cache-only",
             "--rootfs", str(base / "target"), "--force", "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("must live on disk", result.stderr)
        self.assertFalse(cache.exists(), "the refused tmpfs cache was created")
        self.assertFalse(out.exists(),
                         "the tmpfs refusal must precede any file under --out")
        self.assertEqual(list(base.glob("**/*.raw")), [],
                         "the refused cache run created a raw disk")

    @unittest.skipUnless(os.geteuid() == 0, "sealed-image.sh runs as root")
    @unittest.skipUnless(shutil.which("unshare"), "the build re-execs through unshare")
    def test_a_non_empty_target_refusal_leaves_the_directory_untouched(self) -> None:
        base = self.disk_base()
        self.addCleanup(shutil.rmtree, base, True)
        tree = self.temp_tree(base=base)
        cache = base / "cache"
        key = self.key_of(tree, cache)
        (cache / key / "rootfs").mkdir(parents=True)
        (cache / key / "complete").write_text("", encoding="utf-8")
        target = base / "target"
        target.mkdir()
        precious = target / "precious.txt"
        precious.write_text("keep\n", encoding="utf-8")
        hidden = target / ".hidden"
        hidden.write_text("", encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"),
               "HOME": "/root", "LANG": "C"}
        result = subprocess.run(
            ["bash", str(tree / "deploy" / "image" / "sealed-image.sh"),
             "--rootfs-cache", str(cache), "--cache-only",
             "--rootfs", str(target), "--mirror", self.MIRROR],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("is not empty; pass --force to discard it", result.stderr)
        self.assertTrue(target.is_dir(),
                        "the refusal deleted the directory it refused to discard")
        self.assertEqual(precious.read_text(), "keep\n",
                         "the refusal discarded a file in --rootfs")
        self.assertTrue(hidden.exists())


# ---------------------------------------------------------------------------
# The builders' copy lists, derived from the installer they feed
#
# install-stack.sh runs in the image from /usr/local/lib/odile-image/ and
# opens its units as `$HERE/<name>`. Each builder decides for itself which
# deploy/image/ files to put in that directory, so a name added to
# install-stack.sh reaches neither image until both lists learn it — and the
# lists have drifted twice: ODL-457's first-visit proxy pair reached
# sealed-image.sh and not mkdisk.sh, so on `main` at af4b65c the bench build
# died eight minutes into a debootstrap; then ODL-236's follow-up taught
# install-stack.sh to read the /verify proxy pair and mkdisk.sh did not learn
# them, which this check names. The names below are read out of
# install-stack.sh itself, so the test adds no third copy of the list.
#
# The reader is deliberately small: it walks the script's logical lines
# (backslash continuations joined), expands the `for` loops it is inside
# (resolving the shell's `${x%%:*}` / `${x##*:}` field splits), and notes the
# enclosing `if` conditions so a unit that only the guest-smoke or the seed
# branch reads is not required of a builder that never runs that branch.
IMAGE_LIB_DIR = "/usr/local/lib/odile-image"

_FOR_RE = re.compile(r"^for\s+(\w+)\s+in\s+(.*?);\s*do$")
# `while`/`until` carry no loop variable, but their `done` must not close a
# `for` this reader is tracking — sealed-image.sh has retry loops inside `if`
# blocks, and popping the wrong frame would leak the wrong gate onto a line.
_LOOP_RE = re.compile(r"^(?:while|until)\s+.*;\s*do$")
_IF_RE = re.compile(r"^(if|elif)\s+(.*?);\s*then$")
_ASSIGN_RE = re.compile(r"(\w+)=\$\{(\w+)(#{1,2}|%{1,2})(\*:|:\*)\}")
_HERE_RE = re.compile(r"\$HERE/([A-Za-z0-9_.@+-]+)")
# `[ -f "$HERE/x" ]` asks whether a file exists; it installs nothing, and a
# builder that ships none of an optional group is allowed to (install-stack.sh
# prints `skip`). A reference only counts when the line uses the file.
_PROBE_RE = re.compile(r"-[ef]\s+\"?\$HERE/[A-Za-z0-9_.@+-]+\"?")
_IMAGE_LIB_RE = re.compile(re.escape(IMAGE_LIB_DIR) + r"/([A-Za-z0-9_.@+-]+)")
# What puts a file into the image: only these commands. A `say`/`printf` line
# that prints the destination is a log line, not a copy.
_COPY_RE = re.compile(r"^\s*(?:install|cp|mv|ln|rsync)\s")
# The three files whose presence opens install-stack.sh's /verify block. A
# builder that ships none of them skips the block (mkdisk.sh's bench image);
# one that ships any must ship all three, or the image loses the page it was
# built to serve.
_VERIFY_SURFACE = ("verify.html", "access_report.sh", "verify_and_unlock.sh")


def _logical_lines(text: str) -> list[str]:
    """The script's lines with backslash continuations joined."""
    out: list[str] = []
    pending = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if pending:
            line = f"{pending} {line.strip()}"
            pending = ""
        if line.endswith("\\"):
            pending = line[:-1].rstrip()
            continue
        out.append(line)
    if pending:
        out.append(pending)
    return out


def _field_removal(value: str, op: str, pattern: str) -> str:
    """The shell's `${x#*:}`, `${x##*:}`, `${x%:*}` and `${x%%:*}`."""
    if ":" not in value:
        return value
    if pattern == "*:":            # a prefix ending at a colon
        return value.split(":", 1)[1] if op == "#" else value.rsplit(":", 1)[1]
    return value.rsplit(":", 1)[0] if op == "%" else value.split(":", 1)[0]


def _resolve(name: str, loop_var: str, item: str, env: dict, depth: int = 0) -> str | None:
    """A variable's value for one item of the enclosing `for` list."""
    if name == loop_var:
        return item
    if name not in env or depth > 8:
        return None
    src, op, pattern = env[name]
    base = _resolve(src, loop_var, item, env, depth + 1)
    return None if base is None else _field_removal(base, op, pattern)


def _bindings(stack: list[dict]) -> list[dict]:
    """Every variable binding the enclosing `for` loops make for one line."""
    combos: list[dict] = [{}]
    for frame in stack:
        if frame["kind"] != "for":
            continue
        options = []
        for item in frame["items"]:
            bind = {frame["var"]: item}
            for name in frame["env"]:
                value = _resolve(name, frame["var"], item, frame["env"])
                if value is not None:
                    bind[name] = value
            options.append(bind)
        combos = [{**combo, **bind} for combo in combos for bind in options]
    return combos


def _substitute(line: str, bind: dict) -> str:
    def repl(match: re.Match) -> str:
        name = match.group(1) or match.group(2)
        return bind.get(name, match.group(0))
    return re.sub(r"\$\{(\w+)\}|\$(\w+)", repl, line)


def _pop(stack: list[dict], kinds: tuple[str, ...]) -> None:
    """Close the frame this `done`/`fi` belongs to, if it is the top one."""
    if stack and stack[-1]["kind"] in kinds:
        stack.pop()


def _walk(text: str):
    """Yield (line, enclosing `if` conditions) per executed line.

    `for` loop variables are substituted from the loop's own items (nested one
    level per loop), so `"$HERE/$f"` reaches the caller as
    `"$HERE/bench.py"` and the rest of this module needs no variable syntax.
    """
    stack: list[dict] = []
    for line in _logical_lines(text):
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        match = _FOR_RE.match(body)
        if match:
            stack.append({"kind": "for", "var": match.group(1),
                          "items": shlex.split(match.group(2)), "env": {}})
            continue
        if _LOOP_RE.match(body):
            stack.append({"kind": "loop"})
            continue
        if body == "done":
            _pop(stack, ("for", "loop"))
            continue
        if body == "fi":
            _pop(stack, ("if",))
            continue
        if body in ("else", "then"):
            continue
        match = _IF_RE.match(body)
        if match:
            if match.group(1) == "if":
                stack.append({"kind": "if", "cond": match.group(2)})
            else:
                for frame in reversed(stack):
                    if frame["kind"] == "if":
                        frame["cond"] = match.group(2)
                        break
        assignments = _ASSIGN_RE.findall(body)
        if assignments:
            for frame in reversed(stack):
                if frame["kind"] == "for":
                    for name, src, op, pattern in assignments:
                        frame["env"][name] = (src, op, pattern)
                    break
        conditions = [frame["cond"] for frame in stack if frame["kind"] == "if"]
        for bind in _bindings(stack):
            yield _substitute(line, bind), conditions


def _gate(conditions: list[str]) -> frozenset[str]:
    """Which branch a reference sits in: always, guest-smoke, seed or verify.

    An `if` this module does not recognise is transparent: it neither adds nor
    removes a requirement (the inner `[ -f ... ]` guards on individual files
    are the common case).
    """
    gates = set()
    for cond in conditions:
        if "SEED_FILE" in cond:
            gates.add("seed")
        if "GUEST_SMOKE" in cond:
            gates.add("guest-smoke")
        if any(name in cond for name in _VERIFY_SURFACE):
            gates.add("verify")
    return frozenset(gates or {"always"})


def install_stack_reads(text: str) -> dict[str, frozenset[str]]:
    """Name -> the branches that read it out of install-stack.sh's own `$HERE`."""
    reads: dict[str, set[str]] = {}
    for line, conditions in _walk(text):
        if "$HERE/" not in line:
            continue
        if "$HERE/" not in _PROBE_RE.sub("", line):
            continue  # every reference on this line is an existence probe
        for name in _HERE_RE.findall(line):
            reads.setdefault(name, set()).update(_gate(conditions))
    return {name: frozenset(gates) for name, gates in reads.items()}


def image_dir_files(text: str) -> set[str]:
    """The names a builder installs into /usr/local/lib/odile-image/.

    Only a copy command's *destination* counts. A `say`/`echo` line that
    mentions the path announces something; it does not put a file there, and a
    builder whose only mention of a unit is a log line does not ship it. (The
    first version of this counted the path anywhere on a line, so a `say` line
    silenced the check — a false negative the reviewer probed.)
    """
    names: set[str] = set()
    for line, _conditions in _walk(text):
        if not _COPY_RE.match(line):
            continue
        match = _IMAGE_LIB_RE.search(line.split()[-1].strip("\"'"))
        if match:
            names.add(match.group(1))
    return names


def _runs_flag(flag: str, builder_text: str, installed: set[str],
               scripts: dict[str, str]) -> bool:
    """Whether this builder makes install-stack.sh run with `flag`.

    The builder's own command line is the first place to look; the second is a
    program it ships into the image — `odile-firstboot.py` is what runs
    `install-stack.sh --seed` on the sealed image's first boot. install-stack.sh
    itself is in both copy lists, so it is excluded: it is the callee, and its
    own `--seed` text says nothing about who calls it that way.
    """
    if flag in builder_text:
        return True
    return any(flag in text for name, text in scripts.items()
               if name in installed and name != "install-stack.sh")


def copy_list_gaps(scripts: dict[str, str]) -> list[str]:
    """Every file install-stack.sh reads that a builder that needs it omits."""
    reads = install_stack_reads(scripts["install-stack.sh"])
    verify_group = {name for name, gates in reads.items() if "verify" in gates}
    gaps: list[str] = []
    for builder in ("sealed-image.sh", "mkdisk.sh"):
        text = scripts.get(builder, "")
        installed = image_dir_files(text)
        active = {
            "guest-smoke": _runs_flag("--guest-smoke", text, installed, scripts),
            "seed": _runs_flag("--seed", text, installed, scripts),
            "verify": bool(installed & verify_group),
        }
        for name in sorted(reads):
            if not all(key == "always" or active[key] for key in reads[name]):
                continue
            if name not in installed:
                gates = ", ".join(sorted(reads[name]))
                gaps.append(f"{builder}: {IMAGE_LIB_DIR}/{name} ({gates})")
    return gaps


class CopyListTests(unittest.TestCase):
    """Both builders copy what install-stack.sh reads out of its own directory.

    install-stack.sh runs *inside* the image, from /usr/local/lib/odile-image/,
    and opens its units as `$HERE/<name>`. Each builder keeps a private list of
    deploy/image/ files to put there. The lists drifted: ODL-457's first-visit
    proxy pair reached sealed-image.sh and not mkdisk.sh, so on `main` at
    af4b65c the bench build died eight minutes into a debootstrap with

        sed: can't read /usr/local/lib/odile-image/odile-bench-proxy-firstvisit.socket

    The thing under test is a copy list, and a copy list is text, so these
    tests read the three scripts — no debootstrap, no root, no image. The names
    are derived from install-stack.sh's own sed/install/cmp lines and its `for`
    lists (`install_stack_reads`), so the suite adds no third copy of the list
    to drift out of step. What stays per-builder is the *need*: a list is only
    required of a builder that causes install-stack.sh to run that branch —
    `--guest-smoke` on its own command line, or a program it ships (the first
    boot) that runs install-stack.sh `--seed`.
    """

    def _scripts(self) -> dict[str, str]:
        # odile-firstboot.py is here because it is the program that runs
        # `install-stack.sh --seed` in the guest; that is how the seed units
        # become required of sealed-image.sh and of no other builder.
        return {
            name: (IMAGE / name).read_text(encoding="utf-8")
            for name in ("install-stack.sh", "sealed-image.sh", "mkdisk.sh",
                         "odile-firstboot.py")
        }

    def test_the_installer_names_the_units_it_reads_out_of_its_own_directory(self) -> None:
        # A pin on the derivation itself: if the reader stops seeing a `for`
        # list or a `sed` line, the two tests below go quiet instead of red.
        reads = install_stack_reads(self._scripts()["install-stack.sh"])
        self.assertEqual(reads["odile-bench-proxy-firstvisit.socket"],
                         frozenset({"guest-smoke"}))
        self.assertEqual(reads["odile-bench-proxy-manifest.service"],
                         frozenset({"guest-smoke"}))
        self.assertEqual(reads["odile-bench-proxy-verify.socket"],
                         frozenset({"guest-smoke"}),
                         "ODL-236's follow-up: the /verify stand-in pair")
        self.assertEqual(reads["webapp-brand.js"], frozenset({"always"}),
                         "the brand pair list is a `for` loop of name:mode items")
        self.assertEqual(reads["verify.html"], frozenset({"verify"}))
        for name in ("recovery_key.py", "repo_key.py", "tls_cert.py",
                     "first_visit.py", "backup.py"):
            self.assertEqual(reads[name], frozenset({"seed"}), name)
        self.assertNotIn("recovery-seed.py", reads,
                         "the recovery-file minter retires with the artifact")
        for name in ("tenant.service", "config.yaml", "bench-heartbeat.sh",
                     "bench.py", "smoke.sh", "odile-webapp-brand.conf"):
            self.assertEqual(reads.get(name), frozenset({"always"}), name)
        # The chroot call names install-stack.sh itself; the file is not read
        # from $HERE and is copied by both builders for another reason.
        self.assertNotIn("install-stack.sh", reads)

    def test_both_builders_copy_every_file_install_stack_reads(self) -> None:
        gaps = copy_list_gaps(self._scripts())
        self.assertEqual(gaps, [],
                         "install-stack.sh reads these and no builder copies them:\n"
                         + "\n".join(gaps))

    def test_a_builder_that_loses_one_unit_is_named_by_the_check(self) -> None:
        # The red-first plant: the exact drift that ODL-914 repaired by hand.
        scripts = self._scripts()
        dropped = "odile-bench-proxy-firstvisit.socket"
        line = ("         odile-bench-proxy-firstvisit.service "
                "odile-bench-proxy-firstvisit.socket \\\n")
        self.assertIn(line, scripts["mkdisk.sh"])
        scripts["mkdisk.sh"] = scripts["mkdisk.sh"].replace(
            line, "         odile-bench-proxy-firstvisit.service \\\n")
        self.assertIn(dropped, scripts["sealed-image.sh"],
                      "the plant must leave the other builder intact")
        self.assertEqual(
            copy_list_gaps(scripts),
            [f"mkdisk.sh: {IMAGE_LIB_DIR}/{dropped} (guest-smoke)"],
        )

    def test_a_builder_that_only_mentions_a_unit_has_not_copied_it(self) -> None:
        # A `say` line that prints the destination path is an announcement,
        # not a copy. The first version of image_dir_files() counted the path
        # anywhere on a line, so this shape silenced the check.
        scripts = self._scripts()
        unit = "odile-bench-proxy-verify.service"
        line = ("         odile-bench-proxy-verify.service "
                "odile-bench-proxy-verify.socket \\\n")
        self.assertIn(line, scripts["mkdisk.sh"])
        scripts["mkdisk.sh"] = scripts["mkdisk.sh"].replace(
            line, "         odile-bench-proxy-verify.socket \\\n")
        scripts["mkdisk.sh"] += (
            f'say note "would install {IMAGE_LIB_DIR}/{unit}"\n')
        self.assertEqual(
            copy_list_gaps(scripts),
            [f"mkdisk.sh: {IMAGE_LIB_DIR}/{unit} (guest-smoke)"],
        )

    def test_the_seed_units_are_required_only_of_the_builder_that_first_boots(self) -> None:
        scripts = self._scripts()
        bench = image_dir_files(scripts["mkdisk.sh"])
        sealed = image_dir_files(scripts["sealed-image.sh"])
        self.assertNotIn("odile-firstboot.py", bench)
        self.assertIn("odile-firstboot.py", sealed)
        for name in ("odile-first-visit.service", "odile-restore.service",
                     "first_visit.py", "first-visit.html", "backup.py"):
            self.assertNotIn(name, bench, "the bench image has no first boot")
            self.assertIn(name, sealed)
        self.assertEqual(copy_list_gaps(scripts), [])
        # ...and sealed-image.sh's own need is enforced, not just satisfied:
        # drop the unit its first boot starts and the check names it.
        scripts["sealed-image.sh"] = scripts["sealed-image.sh"].replace(
            "odile-firstboot.service odile-first-visit.service odile-restore.service \\\n",
            "odile-firstboot.service odile-restore.service \\\n")
        self.assertEqual(
            copy_list_gaps(scripts),
            [f"sealed-image.sh: {IMAGE_LIB_DIR}/odile-first-visit.service (seed)"],
        )
        # The rebuild's restore unit travels with the page it belongs to.
        scripts = self._scripts()
        scripts["sealed-image.sh"] = scripts["sealed-image.sh"].replace(
            " odile-restore.service \\\n", " \\\n")
        self.assertEqual(
            copy_list_gaps(scripts),
            [f"sealed-image.sh: {IMAGE_LIB_DIR}/odile-restore.service (seed)"],
        )


class PinTests(unittest.TestCase):
    """The committed pin is the release record; a stranger reads it, not a log."""

    def test_the_pin_exists_and_its_runs_agree(self) -> None:
        self.assertTrue(PIN.is_file(), f"{PIN} is missing; build the image and pin it")
        pin = json.loads(PIN.read_text())
        self.assertEqual(pin["card"], "ODL-456")
        self.assertEqual(pin["release"], "2026.11.1")
        for name in ("uki_signed", "uki_unsigned", "loose"):
            runs = pin["runs"][name]
            self.assertEqual(len(runs), 2, name)
            self.assertEqual(runs[0], runs[1], f"{name} measurements differ")
            self.assertRegex(runs[0], r"^[0-9a-f]{96}$")
        self.assertTrue(pin["signature"]["verified"])
        self.assertRegex(pin["signature"]["cert_sha256"], r"^[0-9a-f]{64}$")

    @unittest.skipUnless(HOOK.is_file(), SPIKE_MISSING)
    def test_the_pin_carries_the_hook_at_the_end_of_the_order(self) -> None:
        pin = json.loads(PIN.read_text())
        hooks = [line for line in pin["order"] if "bb-sealed-unlock" in line]
        self.assertEqual(len(hooks), 1, pin["order"])
        self.assertEqual(hooks[0], '/scripts/init-premount/bb-sealed-unlock "$@"')
        self.assertEqual(pin["order"][-1], hooks[0], "the hook must be the last init-premount script")
        self.assertTrue(any("bb-wait" in line for line in pin["order"][:-1]), pin["order"])
        self.assertEqual(pin["hook_sha256"], hashlib.sha256(HOOK.read_bytes()).hexdigest())
        self.assertGreaterEqual(len(pin["order"]), 4)

    def test_the_pin_has_the_seal_id_and_no_private_key(self) -> None:
        pin = json.loads(PIN.read_text())
        self.assertEqual(pin["seal_id"], pin["cmdline"].split("seal_id=")[1].split()[0])
        self.assertIn("root=/dev/mapper/root_crypt", pin["cmdline"])
        self.assertIn("bb.key=", pin["cmdline"])
        self.assertEqual(pin["boot_key_private_half"], "shredded")
        self.assertNotIn("PRIVATE KEY", PIN.read_text())
        self.assertEqual(pin["seal_key_id"], "key_sha256=" + expected_key(pin["cmdline"]).hex())


class RestoreUnitParityTests(unittest.TestCase):
    """The image's restore unit and the release installer's template agree.

    A production machine runs `odile-release-setup` after the page is up, and
    that runs the release installer, which rewrites the unit from its own
    template (ODL-332) — so a sandbox fix in one copy alone is undone at the
    next boot of the production path. The image's copy is what the bench
    (`PRODUCTION=0`, no release-setup) runs.
    """

    SANDBOX = ("ProtectSystem", "ProtectHome", "PrivateTmp", "NoNewPrivileges")

    def sandbox(self, text: str) -> dict[str, str]:
        found: dict[str, str] = {}
        for line in text.splitlines():
            if "=" not in line or line.startswith("#"):
                continue
            key, value = line.split("=", 1)
            if key.strip() in self.SANDBOX or key.strip() == "ReadWritePaths":
                found[key.strip()] = value.strip()
        return found

    def test_the_two_copies_carry_the_same_sandbox(self) -> None:
        installer = _load("odile_install_restore_parity",
                          ROOT / "installer" / "odile_install.py")
        rendered = installer.RESTORE_UNIT_TEMPLATE.format(
            source="/usr/local/lib/odile/first_visit.py",
            state="/etc/odile/first-visit.json",
            env_file="/home/tenant/.hermes/.env",
            recovery="/etc/odile/recovery.txt", home="/home/tenant",
            key_file="/etc/odile/repo-key",
            repo_file="/etc/odile/backup-repo.txt",
            backup="/usr/local/lib/odile/backup.py",
            key="/etc/odile/backup-ssh/id_ed25519",
            known_hosts="/etc/odile/backup-ssh/known_hosts",
            status="/var/lib/odile/backup.json", agent="odile-agent",
            timer="odile-backup-tenant.timer", etc="/etc/odile", var="/var/lib/odile",
        )
        image = (IMAGE / "odile-restore.service").read_text(encoding="utf-8")
        image = image.replace("__TENANT_HOME__", "/home/tenant").replace("__UNIT__", "odile-agent")
        self.assertEqual(self.sandbox(image), self.sandbox(rendered))
        # The measured defect, spelled out: /home must be writable and the
        # cache must be inside a writable path.
        self.assertEqual(self.sandbox(image)["ProtectHome"], "false")
        writable = self.sandbox(image)["ReadWritePaths"].split()
        for path in ("/home/tenant", "/home", "/etc/odile", "/var/lib/odile",
                     "/var/cache/odile"):
            self.assertIn(path, writable)


@unittest.skipUnless(SYSTEMD_RUN and RESTIC and os.path.isdir("/run/systemd/system"),
                     "needs a running systemd (PID 1) and restic on the gate host")
class RestoreUnitSandboxTests(unittest.TestCase):
    """The restore unit's own sandbox runs a real restic restore (ODL-938 §9.2).

    The measured failure (2026-11-28): `ProtectHome=read-only` kept /home
    read-only even with `ReadWritePaths=` naming it, so restic's restore of the
    path chain `--include /home/tenant` ended
    `lchown /home: read-only file system` after copying every file, and
    `RESTIC_CACHE_DIR=/var/cache/odile/restic` had no writable path. Every
    paste ended `failed` with the data already complete on disk.

    The [Service] directives are read from the unit `install-stack.sh` ships
    and passed to a transient unit unchanged, so a sandbox directive added to
    the unit is exercised the day it lands. The fixture trees are bind-mounted
    at the unit's own paths; the one added argv flag is `--systemctl <stub>`,
    so the test never stops the gate host's units.
    """

    PASSWORD = "bench-backup-0123"  # 17 chars; the owner's file wants 16 or more
    SEED_HASH = "scrypt$16384$8$1$" + "A" * 22 + "==$" + "B" * 43 + "="
    UNITS = {"stop": ["odile-backup-tenant.timer", "odile-agent"],
             "start": ["odile-agent", "odile-backup-tenant.timer"]}

    def setUp(self) -> None:
        # /root, not TMPDIR: the unit has PrivateTmp=true, which mounts
        # private tmpfs on both /tmp and /var/tmp, so a fixture there is a
        # path the unit's namespace does not share (systemd answers
        # 226/NAMESPACE on the repository it is told to write).
        self.tmp = tempfile.TemporaryDirectory(prefix="odl938-restore-", dir="/root")
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.root = root
        self.home = root / "home"                 # bound to /home
        self.etc = root / "etc"                   # bound to /etc/odile
        self.var = root / "var-lib"               # bound to /var/lib/odile
        self.cache = root / "var-cache" / "odile"  # bound to /var/cache/odile
        self.lib = root / "lib"                   # bound to /usr/local/lib/odile
        self.repo = root / "repo"
        self.bin = root / "bin"
        self.tenant_home = self.home / "tenant"
        (self.tenant_home / ".hermes").mkdir(parents=True)
        for path in (self.etc / "backup-ssh", self.var, self.cache, self.lib,
                     self.repo, self.bin):
            path.mkdir(parents=True, exist_ok=True)
        self.agents = self.tenant_home / ".hermes" / "AGENTS.md"
        self.agents.write_text("the snapshot's copy\n", encoding="utf-8")
        self.env = self.tenant_home / ".hermes" / ".env"
        self.env.write_text(
            "# Odile tenant .env\n"
            "HERMES_DASHBOARD_BASIC_AUTH_USERNAME=odile\n"
            "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=scrypt$16384$8$1$AAAA$BBBB\n"
            "HERMES_DASHBOARD_BASIC_AUTH_SECRET="
            + "c2VjcmV0LXBsYWNlaG9sZGVy\n",
            encoding="utf-8")
        (self.etc / "recovery.txt").write_text(
            "Odile recovery file\n"
            "Tenant:              odl-bench\n"
            "Backup password:     %s\n" % self.PASSWORD, encoding="utf-8")
        # v3.13's restore reads the key file: the page writes it after the code
        # derives and proves P. The fixture writes the same password there; the
        # legacy file stays beside it for the migration reader.
        repo_key = _load("repo_key_restore_fixture", ROOT / "scripts" / "repo_key.py")
        repo_key.write(self.etc / "repo-key", self.PASSWORD, pending=None)
        (self.etc / "backup-repo.txt").write_text(str(self.repo) + "\n", encoding="utf-8")
        (self.etc / "backup-ssh" / "id_ed25519").write_text("fixture\n", encoding="utf-8")
        (self.etc / "backup-ssh" / "known_hosts").write_text("", encoding="utf-8")
        self.state_path = self.etc / "first-visit.json"
        # The unit's ExecStart names these programs at their installed paths;
        # the bind above puts this checkout's bytes there. v3.13's page imports
        # the key modules beside itself, so they travel with it.
        for source, name in ((ROOT / "installer" / "first_visit.py", "first_visit.py"),
                             (ROOT / "scripts" / "backup.py", "backup.py"),
                             (ROOT / "scripts" / "repo_key.py", "repo_key.py"),
                             (ROOT / "scripts" / "recovery_key.py", "recovery_key.py"),
                             (ROOT / "scripts" / "tls_cert.py", "tls_cert.py")):
            copy = self.lib / name
            copy.write_bytes(source.read_bytes())
            copy.chmod(0o755)
        self.systemctl = self.bin / "systemctl"
        self.systemctl.write_text(
            '#!/usr/bin/python3\nimport json, sys\n'
            # The unit's own writable path, not the fixture's host path: under
            # ProtectSystem=strict the source directory is read-only.
            'open("/var/lib/odile/systemctl.log", "a").write('
            'json.dumps(sys.argv[1:]) + "\\n")\n', encoding="utf-8")
        self.systemctl.chmod(0o755)
        # BindPaths requires its target to exist; these are the image's own
        # directories, and a gate host without one gets an empty target — the
        # bind shadows it for the unit only.
        for target in ("/etc/odile", "/var/lib/odile", "/var/cache/odile",
                       "/usr/local/lib/odile"):
            os.makedirs(target, exist_ok=True)

    # -- fixture repository ---------------------------------------------------

    def transient(self, argv: list[str], *,
                  binds: list[tuple[pathlib.Path, str]] | None = None,
                  env: dict[str, str] | None = None,
                  timeout: int = 600) -> subprocess.CompletedProcess[str]:
        command = [SYSTEMD_RUN, "--wait", "--pipe", "--collect", "--quiet"]
        for source, target in binds or []:
            command += ["-p", "BindPaths=%s:%s" % (source, target)]
        for key, value in (env or {}).items():
            command += ["--setenv=%s=%s" % (key, value)]
        return subprocess.run(command + argv, capture_output=True, text=True,
                              timeout=timeout)

    def make_repository(self) -> str:
        """One snapshot of /home/tenant, so the paths are the unit's own."""
        home = [(self.home, "/home")]
        # A private cache: concurrent gates each build a fixture repository
        # in their own worktree, and restic's default cache is shared.
        env = {"RESTIC_PASSWORD": self.PASSWORD,
               "RESTIC_CACHE_DIR": str(self.cache / "creator")}
        init = self.transient([RESTIC, "-r", str(self.repo), "init"],
                              binds=home, env=env)
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        backup = self.transient([RESTIC, "-r", str(self.repo), "backup", "/home/tenant",
                                 "--host", "odl-bench", "--tag", "tenant"],
                                binds=home, env=env)
        self.assertEqual(backup.returncode, 0, backup.stdout + backup.stderr)
        listed = self.transient([RESTIC, "-r", str(self.repo), "snapshots", "--json"], env=env)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        return json.loads(listed.stdout)[0]["id"]

    def write_state(self, snapshot: str) -> dict:
        state = {
            "version": 1, "token_sha256": "ab" * 32,
            "created_at": "2026-11-28T01:22:01Z", "used_at": "2026-11-28T01:30:00Z",
            "signin_set_at": "2026-11-28T01:30:00Z", "first_login_at": None,
            "recovery_hash": None, "recovery_issued_at": None, "recovery_used_at": None,
            "restore": {
                "previous_instance": PREVIOUS_INSTANCE,
                "instance_id": "45445445-0000-4000-8000-000000000454",
                "slug": "odl-bench", "repo_url": str(self.repo),
                "snapshot": snapshot, "host_key_line": "",
                "readonly_key": "", "sign_in_hash": self.SEED_HASH, "status": "waiting",
            },
        }
        self.state_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        return state

    # -- the unit -------------------------------------------------------------

    def unit_text(self) -> str:
        """The unit as install-stack.sh renders it for this machine's paths."""
        text = (IMAGE / "odile-restore.service").read_text(encoding="utf-8")
        return text.replace("__TENANT_HOME__", "/home/tenant").replace("__UNIT__", "odile-agent")

    def directives(self, text: str) -> list[tuple[str, str]]:
        section = text.split("[Service]", 1)[1].split("\n[", 1)[0]
        found: list[tuple[str, str]] = []
        for line in section.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            found.append((key.strip(), value.strip()))
        return found

    def run_unit(self) -> subprocess.CompletedProcess[str]:
        properties: list[str] = []
        exec_line: str | None = None
        for key, value in self.directives(self.unit_text()):
            if key == "ExecStart":
                exec_line = value
                continue
            properties += ["-p", "%s=%s" % (key, value)]
        if exec_line is None:
            self.fail("the restore unit has no ExecStart=")
        argv = shlex.split(exec_line) + ["--systemctl", str(self.systemctl)]
        writable = [item for item in properties if item.startswith("ReadWritePaths=")]
        self.assertEqual(len(writable), 1, "the restore unit names no writable paths")
        # The fixture repository is the one tree the unit does not know: the
        # restore's own post-restore snapshot is written there.
        properties[properties.index(writable[0])] = writable[0] + " " + str(self.repo)
        properties += [
            "-p", "BindPaths=%s:/home" % self.home,
            "-p", "BindPaths=%s:/etc/odile" % self.etc,
            "-p", "BindPaths=%s:/var/lib/odile" % self.var,
            "-p", "BindPaths=%s:/var/cache/odile" % self.cache,
            "-p", "BindPaths=%s:/usr/local/lib/odile" % self.lib,
        ]
        return subprocess.run([SYSTEMD_RUN, "--wait", "--pipe", "--collect", "--quiet",
                               *properties, *argv],
                              capture_output=True, text=True, timeout=900)

    def calls(self) -> list[list[str]]:
        try:
            return [json.loads(line) for line in
                    (self.var / "systemctl.log").read_text(encoding="utf-8").splitlines()
                    if line]
        except OSError:
            return []

    def test_the_page_writes_the_restored_snapshot_under_the_units_own_sandbox(self) -> None:
        snapshot = self.make_repository()
        self.write_state("")
        # The local copy differs from the snapshot's: the restore must put the
        # snapshot's bytes back, not leave the half-restored home.
        self.agents.write_text("a local edit the restore replaces\n", encoding="utf-8")
        result = self.run_unit()
        failed = json.loads(self.state_path.read_text(encoding="utf-8"))["restore"]
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr + "\nrestore_error: %s"
                         % failed.get("restore_error"))
        self.assertEqual(self.agents.read_text(encoding="utf-8"), "the snapshot's copy\n")
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["restore"]["status"], "ok", state["restore"])
        self.assertEqual(state["restore"]["snapshot_id"], snapshot)
        self.assertTrue(state["restore"]["restored_at"])
        # The copy of the page's own reader: `paste_needed` is what the status
        # page refreshes on, and "ok" is what renders "Your data is back".
        first_visit = _load("odile_first_visit_sandbox", ROOT / "installer" / "first_visit.py")
        self.assertEqual(first_visit.restore_status(state), "ok")
        self.assertFalse(first_visit.paste_needed(state))
        self.assertIn("HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=" + self.SEED_HASH,
                      self.env.read_text(encoding="utf-8"))
        # The restic cache the measured run could not create.
        self.assertTrue((self.cache / "restic").is_dir(), "restic's cache was not writable")
        calls = self.calls()
        for verb, units in self.UNITS.items():
            for unit in units:
                self.assertIn([verb, unit], calls, calls)


class FirstVisitStateWriteTests(unittest.TestCase):
    """The state write `install-stack.sh` step 8 runs (ODL-938 §9.1).

    The installer itself is not sourced here — it is the image's script, with
    apt and systemd calls all through it — so the test runs the exact heredoc
    the script runs, with the argv it passes. Two things are pinned: an
    existing state without a block gains the seed's block (and a state that
    already has one is left byte-identical), and the block is the same dict
    `odile-firstboot.py` writes, so the two writers cannot drift.
    """

    TOKEN = "ab" * 32

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odl938-state-")
        self.addCleanup(self.tmp.cleanup)
        text = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        marker = ("# first-visit state: create it, or merge the seed's "
                  "rebuild block into it.\n")
        opening = "<<'PY'\n" + marker
        self.assertIn(opening, text)
        start = text.index(opening) + len(opening)
        end = text.index("\nPY\n", start)
        self.program = pathlib.Path(self.tmp.name) / "state-writer.py"
        self.program.write_text(text[start:end] + "\n", encoding="utf-8")

    def seed_document(self) -> dict:
        pair = fixture.fixture_pair("odl-bench")
        pair["previous_instance"] = PREVIOUS_INSTANCE
        pair["backup_snapshot"] = "4fe10fb2" + "a5" * 28
        return {"slug": "odl-bench", "instance_id": "45445445-0000-4000-8000-000000000454",
                "sign_in_hash": "scrypt$16384$8$1$c2FsdA==$ZGs=", "backup": pair}

    def run_writer(self, *, existing: dict | None = None,
                   seed: dict | None = None,
                   seeded: bool = False) -> tuple[str, dict, pathlib.Path]:
        root = pathlib.Path(self.tmp.name)
        state_path = root / "first-visit.json"
        if existing is None:
            state_path.unlink(missing_ok=True)
        else:
            state_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n",
                                  encoding="utf-8")
        seed_path = root / "seed.json"
        seed_path.write_text(json.dumps(seed or {}), encoding="utf-8")
        out = root / "out.json"
        out.unlink(missing_ok=True)
        done = subprocess.run(
            [sys.executable, str(self.program), str(state_path), self.TOKEN,
             "seeded" if seeded else "classic", str(seed_path), str(out)],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout.strip(), json.loads(out.read_text(encoding="utf-8")), state_path

    def test_a_new_state_carries_the_block_the_first_boot_writes(self) -> None:
        seed = self.seed_document()
        verb, state, _path = self.run_writer(seed=seed)
        self.assertEqual(verb, "write")
        self.assertEqual(state["restore"], firstboot.restore_block(seed))
        self.assertEqual(state["restore"]["snapshot"], seed["backup"]["backup_snapshot"])
        self.assertEqual(state["token_sha256"],
                         hashlib.sha256(self.TOKEN.encode()).hexdigest())
        self.assertIsNone(state["signin_set_at"])

    def test_a_seeded_run_stamps_the_sign_in_it_wrote(self) -> None:
        _verb, state, _path = self.run_writer(seeded=True)
        self.assertEqual(state["signin_set_at"], state["created_at"])
        self.assertNotIn("restore", state)

    def test_an_existing_state_without_a_block_gains_one(self) -> None:
        existing = {"version": 1, "token_sha256": "cd" * 32,
                    "created_at": "2026-11-27T23:13:25Z", "used_at": "2026-11-27T23:20:00Z",
                    "signin_set_at": "2026-11-27T23:20:00Z", "first_login_at": None,
                    "recovery_hash": None, "recovery_issued_at": None,
                    "recovery_used_at": None}
        seed = self.seed_document()
        verb, state, path = self.run_writer(existing=existing, seed=seed)
        self.assertEqual(verb, "write")
        self.assertEqual(state["restore"]["previous_instance"],
                         seed["backup"]["previous_instance"])
        self.assertEqual(state["created_at"], existing["created_at"])
        self.assertEqual(state["used_at"], existing["used_at"])
        self.assertEqual(state["signin_set_at"], existing["signin_set_at"])
        self.assertEqual(state["token_sha256"], existing["token_sha256"])
        # The shell installs the temp file over the state; nothing else moves.
        self.assertEqual(json.loads(path.read_text())["token_sha256"], "cd" * 32)

    def test_an_existing_block_wins_and_the_state_is_left_alone(self) -> None:
        block = {"previous_instance": "srv-old", "status": "ok",
                 "snapshot_id": "4fe10fb2" + "00" * 28}
        existing = {"version": 1, "token_sha256": "cd" * 32,
                    "created_at": "2026-11-27T23:13:25Z", "used_at": None,
                    "signin_set_at": None, "restore": block}
        verb, state, _path = self.run_writer(existing=existing, seed=self.seed_document())
        self.assertEqual(verb, "same")
        self.assertEqual(state, existing)

    def test_an_existing_state_on_a_first_install_is_left_alone(self) -> None:
        existing = {"version": 1, "token_sha256": "cd" * 32, "created_at": "x"}
        verb, state, _path = self.run_writer(existing=existing)
        self.assertEqual(verb, "same")
        self.assertEqual(state, existing)


class FirstbootUnitTests(unittest.TestCase):
    """The cmdline facts and the state formats the boot writes (ODL-456)."""

    IID = "45445445-0000-4000-8000-000000000454"
    TOKEN = "ab" * 32

    def test_cmdline_tokens_are_key_value_and_the_last_wins(self) -> None:
        text = "root=/dev/x bb.iid=one odile.token=aa odile.token=bb"
        tokens = firstboot.parse_cmdline(text)
        self.assertEqual(tokens["bb.iid"], "one")
        self.assertEqual(tokens["odile.token"], "bb")
        facts = firstboot.cmdline_facts("bb.iid=one odile.token=%s" % self.TOKEN)
        self.assertEqual(facts["instance_id"], "one")
        self.assertEqual(facts["token"], self.TOKEN)
        self.assertEqual(facts["seed_url"], firstboot.DEFAULT_SEED_URL)

    def test_a_custom_seed_url_is_read_from_the_cmdline(self) -> None:
        facts = firstboot.cmdline_facts(
            "bb.iid=one odile.seed_url=http://10.0.2.2:8081/seed")
        self.assertEqual(facts["seed_url"], "http://10.0.2.2:8081/seed")

    def test_the_first_visit_state_is_the_token_hash_and_nothing_else(self) -> None:
        state = json.loads(firstboot.first_visit_state(self.TOKEN))
        self.assertEqual(state["version"], 1)
        self.assertEqual(state["token_sha256"], hashlib.sha256(self.TOKEN.encode()).hexdigest())
        self.assertIsNone(state["used_at"])
        self.assertIsNone(state["recovery_hash"])
        self.assertNotIn(self.TOKEN, json.dumps(state))

    def test_a_rebuild_seed_puts_the_restore_block_in_the_state(self) -> None:
        """ODL-938 §9.1: the block `install-stack.sh` builds is in this write.

        The state is written before the installer runs, and both later writers
        (install-stack.sh step 8, the release installer's ensure_first_visit)
        leave an existing state exactly as it is — so a rebuild's page only
        learns it is one if the first boot writes the block itself. Without it
        `is_rebuild()` is false and recovery-seed.py mints a password that
        cannot open the old repository.
        """
        pair = fixture.fixture_pair("odl-bench")
        pair["previous_instance"] = PREVIOUS_INSTANCE
        pair["backup_snapshot"] = "4fe10fb2" + "a5" * 28
        seed = {"slug": "odl-bench", "instance_id": self.IID,
                "sign_in_hash": "scrypt$16384$8$1$c2FsdA==$ZGs=", "backup": pair}
        block = firstboot.restore_block(seed)
        self.assertEqual(block, {
            "previous_instance": pair["previous_instance"],
            "instance_id": self.IID,
            "slug": "odl-bench",
            "repo_url": pair["repo_url"],
            "snapshot": pair["backup_snapshot"],
            "host_key_line": pair["known_hosts"].splitlines()[0],
            "readonly_key": pair["readonly_ssh_private_key"],
            "sign_in_hash": seed["sign_in_hash"],
            "status": "waiting",
        })
        state = json.loads(firstboot.first_visit_state(self.TOKEN, restore=block))
        self.assertEqual(state["restore"], block)
        self.assertEqual(state["token_sha256"],
                         hashlib.sha256(self.TOKEN.encode()).hexdigest())
        # A first install carries no block, exactly as before.
        self.assertNotIn("restore", json.loads(firstboot.first_visit_state(self.TOKEN)))
        self.assertIsNone(firstboot.restore_block(
            {"slug": "odl-bench", "instance_id": self.IID}))
        self.assertIsNone(firstboot.restore_block(
            {"instance_id": self.IID, "backup": {"previous_instance": ""}}))

    def test_the_state_is_written_once_and_a_spent_page_stays_spent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "first-visit.json"
            self.assertTrue(firstboot.write_first_visit_state(str(path), self.TOKEN))
            before = path.read_bytes()
            self.assertFalse(firstboot.write_first_visit_state(str(path), "cd" * 32))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_the_seed_validator_refuses_a_credential_field(self) -> None:
        seed = {
            "slug": "odl-bench", "instance_id": self.IID, "near_api_key": "k",
            "model": "m", "support_public_key": "ssh-ed25519 x",
            "backup_repo_url": "sftp:x", "mail_relay": {
                "host": "h", "port": 587, "username": "u", "secret": "s"},
            "hermes_version": "v", "sign_in_hash": "scrypt$16384$8$1$c2FsdA==$ZGs=",
            "password": "hunter2",
        }
        with self.assertRaises(firstboot.Refusal) as caught:
            firstboot.validate_seed(seed, self.IID)
        self.assertIn("password", caught.exception.reason)

    def test_the_seed_validator_requires_this_instance(self) -> None:
        seed = {
            "slug": "odl-bench", "instance_id": "another", "near_api_key": "k",
            "model": "m", "support_public_key": "ssh-ed25519 x",
            "backup_repo_url": "sftp:x", "mail_relay": {
                "host": "h", "port": 587, "username": "u", "secret": "s"},
            "hermes_version": "v", "sign_in_hash": "scrypt$16384$8$1$c2FsdA==$ZGs=",
        }
        with self.assertRaises(firstboot.Refusal):
            firstboot.validate_seed(seed, self.IID)

    def test_the_seed_validator_takes_the_backup_block_and_has_no_seal_step(self) -> None:
        """ODL-937: the surviving block is `backup`; the guest's seal is gone."""
        seed = {
            "slug": "odl-bench", "instance_id": self.IID, "near_api_key": "k",
            "model": "m", "support_public_key": "ssh-ed25519 x",
            "backup_repo_url": "sftp:x", "mail_relay": {
                "host": "h", "port": 587, "username": "u", "secret": "s"},
            "hermes_version": "v", "sign_in_hash": "scrypt$16384$8$1$c2FsdA==$ZGs=",
            "backup": {"repo_url": "sftp:x", "previous_instance": "",
                       "backup_snapshot": "d4" * 32},
        }
        self.assertIs(firstboot.validate_seed(seed, self.IID), seed)
        # The retired unseal path is not in the image's program at all.
        for removed in ("validate_rebuild", "unseal_rebuild", "write_seeded_recovery"):
            self.assertFalse(hasattr(firstboot, removed), removed)
        self.assertNotIn("rebuild", firstboot.SEED_KEYS)

    def test_the_boot_record_reads_the_measured_key_and_the_pin_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pin = root / "tenant-image.pin"
            pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
            line = ("root=/dev/mapper/root_crypt bb.iid=%s bb.host=odl-bench bb.key=%s"
                    % (self.IID, base64.b64encode(BOOT_KEY_TEXT.encode()).decode()))
            record, fingerprint, reason, note = firstboot.boot_record_facts(
                line, boot_report_path=str(root / "absent-attest.json"),
                pin_path=str(pin), boot_key_path=str(root / "absent.pub"),
                boot_record_path=str(root / "absent.json"),
                host_key_path=str(root / "absent-host.pub"),
                first_visit_path=str(root / "absent.json"),
            )
        self.assertEqual(reason, "")
        self.assertEqual(record["release"], "2026.11.1")
        self.assertEqual(record["first_visit"], "pending")
        self.assertEqual(record["cmdline"], line)
        self.assertTrue(fingerprint.startswith("SHA256:"))

    def test_the_boot_record_prefers_the_pin_and_falls_back_to_the_boot_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pin = root / "pin.json"
            pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
            boot_record = root / "boot-record.json"
            boot_record.write_text(json.dumps({"release": "2026.10.1"}), encoding="utf-8")
            absent = str(root / "absent-attest.json")
            self.assertEqual(
                firstboot.pinned_release(boot_report_path=absent, pin_path=str(pin),
                                         boot_record_path=str(boot_record)),
                ("2026.11.1", ""))
            pin.unlink()
            self.assertEqual(
                firstboot.pinned_release(boot_report_path=absent, pin_path=str(pin),
                                         boot_record_path=str(boot_record)),
                ("2026.10.1", ""))

    def test_a_multi_line_or_unknown_key_is_not_a_public_key(self) -> None:
        self.assertIsNone(firstboot.public_key_line("ssh-ed25519 AAAA\nssh-ed25519 BBBB"))
        self.assertIsNone(firstboot.public_key_line("ssh-dss AAAA"))
        parsed = firstboot.public_key_line(BOOT_KEY_TEXT)
        self.assertEqual(parsed[0], BOOT_KEY_TEXT)
        self.assertRegex(parsed[1], r"^SHA256:[A-Za-z0-9+/]{43}$")

    def test_a_shared_disks_boot_key_is_refreshed_from_the_line(self) -> None:
        """One disk, a per-machine line: the measured key wins (t_556631d6).

        A recycled disk image is shared across machines, so its baked
        `/etc/odile/boot-key.pub` names the key of whichever machine the disk
        was built for. The line that boots carries this machine's own `bb.key`,
        and the file is only the verify surface's copy of the measured key —
        so the boot refreshes it from the line and posts the record instead of
        skipping the POST on a disagreement. A second boot finds the file
        already equal and writes nothing.
        """
        other = (
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIL7Tzl2nYSnGVbP/Vfp9wJwD7q2Wt2mJKT5p8g4oWn7Z "
            "odile-other"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pin = root / "pin.json"
            pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
            key_file = root / "boot-key.pub"
            key_file.write_text(other + "\n", encoding="utf-8")
            line = ("root=/dev/mapper/root_crypt bb.iid=%s bb.key=%s"
                    % (self.IID, base64.b64encode(BOOT_KEY_TEXT.encode()).decode()))

            def facts(**kwargs):
                return firstboot.boot_record_facts(
                    line, boot_report_path=str(root / "absent-attest.json"),
                    pin_path=str(pin), boot_key_path=str(key_file),
                    boot_record_path=str(root / "absent.json"),
                    host_key_path=str(root / "absent-host.pub"),
                    first_visit_path=str(root / "absent.json"), **kwargs)

            # A read-only probe (--check) must not touch the image's file.
            record, fingerprint, reason, note = facts(refresh=False)
            untouched = key_file.read_text(encoding="utf-8")
            record, fingerprint, reason, note = facts()
            stored = key_file.read_text(encoding="utf-8")
            second = facts()

        self.assertEqual(untouched, other + "\n")
        self.assertEqual(reason, "")
        self.assertEqual(record["release"], "2026.11.1")
        self.assertEqual(record["cmdline"], line)
        self.assertEqual(stored, BOOT_KEY_TEXT + "\n")
        self.assertEqual(fingerprint, firstboot.public_key_line(BOOT_KEY_TEXT)[1])
        self.assertIn("refreshed", note)
        self.assertEqual(second[2], "")
        self.assertEqual(second[3], "", "a converged file must not be rewritten or noted")
        self.assertEqual(second[1], fingerprint)

    def test_a_line_with_no_bb_key_is_refused_not_read_from_the_image(self) -> None:
        """No `bb.key=` means no measured key: the record is skipped.

        The image's own copy is the *build's* key, and on a shared disk that
        is another machine's. Nothing in this boot measures it, so it is never
        reported as this machine's boot key — the refusal stays for a missing
        line key even when the image carries one.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pin = root / "pin.json"
            pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
            key_file = root / "boot-key.pub"
            key_file.write_text(BOOT_KEY_TEXT + "\n", encoding="utf-8")
            record, fingerprint, reason, _ = firstboot.boot_record_facts(
                "root=/dev/mapper/root_crypt bb.iid=%s" % self.IID,
                pin_path=str(pin), boot_key_path=str(key_file),
                boot_record_path=str(root / "absent.json"),
                host_key_path=str(root / "absent-host.pub"),
                first_visit_path=str(root / "absent.json"),
            )
            stored = key_file.read_text(encoding="utf-8")
        self.assertIsNone(record)
        self.assertEqual(fingerprint, "")
        self.assertIn("no bb.key=", reason)
        self.assertEqual(stored, BOOT_KEY_TEXT + "\n")



class HostKeyTests(unittest.TestCase):
    """ODL-523: the image ships no host key; the boot makes one.

    The image build removes debootstrap's /etc/ssh/ssh_host_*_key and asserts
    none is left; this exercises the other half, the first boot's own
    `ssh-keygen -A`, against a real ssh-keygen and a private root, so the test
    host's /etc/ssh is never read or written.
    """

    def setUp(self) -> None:
        if not shutil.which("ssh-keygen"):
            raise unittest.SkipTest("ssh-keygen is missing")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def generate(self, root: pathlib.Path) -> tuple[str, str]:
        return firstboot.ensure_host_keys(str(root))

    def keys(self, root: pathlib.Path) -> list[pathlib.Path]:
        return [pathlib.Path(p) for p in firstboot.host_key_paths(str(root))]

    def fingerprint(self, root: pathlib.Path) -> str:
        result = subprocess.run(
            ["ssh-keygen", "-lf", str(root / "etc" / "ssh" / "ssh_host_ed25519_key.pub")],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.split()[1]

    def test_a_bare_root_gets_this_machines_own_keys(self) -> None:
        verb, detail = self.generate(self.root)
        self.assertEqual(verb, "create", detail)
        for key in self.keys(self.root):
            self.assertTrue(key.is_file(), key)
            self.assertEqual(key.stat().st_mode & 0o777, 0o600, key)
            self.assertTrue(key.with_name(key.name + ".pub").is_file(), key)
        self.assertIn("3 generated", detail)

    def test_a_second_run_writes_nothing_and_the_bytes_do_not_move(self) -> None:
        self.generate(self.root)
        before = {str(key): key.read_bytes() for key in self.keys(self.root)}
        verb, detail = self.generate(self.root)
        self.assertEqual(verb, "same", detail)
        self.assertEqual({str(key): key.read_bytes() for key in self.keys(self.root)}, before)

    def test_two_machines_do_not_share_a_host_key(self) -> None:
        other = self.root / "other"
        self.generate(self.root)
        self.generate(other)
        self.assertNotEqual(self.fingerprint(self.root), self.fingerprint(other))

    def test_a_missing_ssh_keygen_is_a_warning_not_a_failed_boot(self) -> None:
        verb, detail = firstboot.ensure_host_keys(str(self.root), "/nonexistent/ssh-keygen")
        self.assertEqual(verb, "warn", detail)
        self.assertIn("sshd-keygen.service", detail)

    def test_the_keys_exist_before_the_boot_record_is_read(self) -> None:
        """ODL-398's record carries the host key, so the keys come first.

        A merged first boot that reads the record before it runs ssh-keygen
        posts a `detail` with no `host_key` on the first boot — the one boot
        the record exists for.
        """
        order: list[str] = []
        seen: dict[str, bool] = {}
        real_ensure = firstboot.ensure_host_keys

        def ensure(root=firstboot.SSH_ROOT, keygen=firstboot.SSH_KEYGEN):
            order.append("host keys")
            return real_ensure(root, keygen)

        def record(cmdline, **kwargs):
            order.append("boot record")
            seen["key_present"] = pathlib.Path(kwargs["host_key_path"]).is_file()
            return None, "", "test", ""

        cmdline = self.root / "cmdline"
        cmdline.write_text("root=/dev/mapper/root_crypt ro\n", encoding="utf-8")
        argv = [
            "--cmdline", str(cmdline), "--state", str(self.root / "state.json"),
            "--seed-cache", str(self.root / "seed.json"),
            "--signing-key", str(self.root / "key.pub"),
            "--installer", str(self.root / "installer.sh"), "--first-visit-port", "0",
            "--log", str(self.root / "log"), "--release-dir", str(self.root / "release"),
            "--installer-copy", str(self.root / "install.sh"),
            "--etc-dir", str(self.root / "etc"), "--odile-lib", str(self.root / "lib"),
            "--manifest-unit", str(self.root / "unit"),
            "--ssh-root", str(self.root / "ssh-root"),
            "--ssh-keygen", shutil.which("ssh-keygen") or "ssh-keygen",
            "--pin", str(self.root / "pin.json"),
            "--boot-key", str(self.root / "boot-key.pub"),
            "--boot-record", str(self.root / "record.json"),
            "--host-key", str(self.root / "ssh-root/etc/ssh/ssh_host_ed25519_key.pub"),
            "--first-visit-state", str(self.root / "first-visit.json"),
        ]
        with mock.patch.object(firstboot, "ensure_host_keys", ensure), \
                mock.patch.object(firstboot, "boot_record_facts", record), \
                mock.patch.object(firstboot, "place_release", lambda **kwargs: None), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = firstboot.main(argv)
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(order, ["host keys", "boot record"], output.getvalue())
        self.assertTrue(seen["key_present"],
                        "the record was read before this machine's host key existed")


class FirstbootExchangeTests(unittest.TestCase):
    """The program against the real seed service: exchange, refusal, cache."""

    IID = "45445445-0000-4000-8000-000000000454"
    SLUG = "odl-bench"

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        os.chmod(self.dir, 0o700)
        self.seed = _load("odile_seed_test", ROOT / "seed" / "seed.py")
        # ODL-514: two keys. The release key signs the installer, manifest and
        # release and certifies the seed key; the seed key signs the body. The
        # test keeps them distinct so a direct check cannot pass by accident.
        self.rpriv, self.rpub = self._key(self.dir / "release")
        self.priv, self.pub = self._key(self.dir / "seed")
        self.server, self.token = self._service(self.dir / "seed.db", self.priv,
                                                self.rpriv, self.rpub)
        self.installer = self.dir / "installer.sh"
        # The installer records the state it saw, so a test can prove what the
        # page's ExecStartPre would have read at the moment install-stack.sh
        # restarted it — not just what the file holds after the whole boot.
        self.installer.write_text(
            '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$FAKE_INSTALLER_LOG"\n'
            '[ -z "$ODILE_FIRST_VISIT_STATE" ] || '
            'cp "$ODILE_FIRST_VISIT_STATE" "$FAKE_INSTALLER_LOG.state" || true\n'
            'exit "${FAKE_INSTALLER_RC:-0}"\n')
        self.installer.chmod(0o755)
        self.log = self.dir / "installer.log"
        self.cmdline = self.dir / "cmdline"
        self.state = self.dir / "firstboot.json"
        self.cache = self.dir / "etc" / "seed.json"
        # ODL-472: the image carries a release/ directory; the first boot
        # places its installer and signed manifest pair before it runs.
        self.release = release_fixture(self.dir / "release", self.rpriv)
        self.installer_copy = self.dir / "bin" / "odile-install.sh"
        self.unit_target = self.dir / "systemd" / "odile-manifest.service"
        # The measured boot record's inputs (ODL-398 follow-up): the pin the
        # image was built from, and the first-visit state the machine writes.
        self.pin = self.dir / "tenant-image.pin"
        self.pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
        self.boot_key_path = self.dir / "boot-key.pub"
        # ODL-523: the first boot runs `ssh-keygen -A` under --ssh-root, and
        # the boot record reads the key it wrote — the image's path, so the
        # record carries the key this machine generated, not a fixture.
        self.ssh_root = self.dir / "ssh-root"
        self.keygen = pathlib.Path(shutil.which("ssh-keygen") or "ssh-keygen")
        self.host_key_path = self.ssh_root / "etc" / "ssh" / "ssh_host_ed25519_key.pub"
        self.first_visit_state = self.dir / "etc" / "first-visit.json"
        # ODL-350: the gate host is not the image (the same rule as --ssh-root,
        # ODL-523). `bb.host` re-derives the machine's name into two files; the
        # image ships the build tenant's slug and the marker domain, so these
        # start as image bytes under this temp dir rather than at the machine's
        # own /etc.
        self.hostname = self.dir / "etc" / "hostname"
        self.hosts = self.dir / "etc" / "hosts"
        self.hostname.parent.mkdir(parents=True, exist_ok=True)
        self.hostname.write_text("odl-imagebuild\n", encoding="utf-8")
        self.hosts.write_text(
            "127.0.0.1 localhost odl-imagebuild tenant.odile.test\n"
            "10.0.2.15 odl-imagebuild tenant.odile.test\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    @staticmethod
    def _key(base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        priv = base.with_suffix(".pem")
        pub = base.with_suffix(".pub")
        priv.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)],
                       check=True, capture_output=True, timeout=60)
        os.chmod(priv, 0o600)
        subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                       check=True, capture_output=True, timeout=60)
        return priv, pub

    def _identity(self, seed_key: pathlib.Path, release_key: pathlib.Path) -> tuple[bytes, bytes]:
        """(seed public key, the release key's certificate over those bytes)."""
        public = subprocess.run(["openssl", "pkey", "-in", str(seed_key), "-pubout"],
                                check=True, capture_output=True, timeout=60).stdout
        source = self.dir / "identity.pub"
        source.write_bytes(public)
        certificate = self.dir / "identity.crt"
        subprocess.run(["openssl", "dgst", "-sign", str(release_key), "-out",
                        str(certificate), str(source)],
                       check=True, capture_output=True, timeout=60)
        return public, certificate.read_bytes()

    def _service(self, db: pathlib.Path, key: pathlib.Path,
                 release_key: pathlib.Path | None = None,
                 release_pub: pathlib.Path | None = None):
        config = self.dir / "seed-config.json"
        config.write_text(json.dumps({
            "near_api_key": "bench-near-key", "model": "bench-model",
            "support_public_key": "ssh-ed25519 bench", "backup_repo_url": "sftp:bench",
            "hermes_version": "v0.23.0",
            # ODL-469: a seed config without the relay's PEM is refused now.
            "mail_relay": {"host": "h", "port": 587, "username": "u", "secret": "s",
                           "tls_ca": ("-----BEGIN CERTIFICATE-----\n"
                                      "MIIBhTCCASugAwIBAgIUTESTCA00000000000000000000\n"
                                      "-----END CERTIFICATE-----\n")},
        }))
        os.chmod(config, 0o600)
        con = self.seed.connect(str(db))
        try:
            self.seed.ensure_schema(con)
            con.execute("INSERT INTO tenants (slug, email, state, created_at)"
                        " VALUES (?, ?, 'invited', '2026-11-10T00:00:00Z')",
                        (self.SLUG, "bench@odile.test"))
            # ODL-925: the seed carries the account's verifier as sign_in_hash,
            # and the first boot refuses a seed without one.
            con.execute(
                "INSERT INTO accounts (slug, email, password_hash, confirm_token_hash,"
                " confirm_expires_at, trial_started_at, trial_ends_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self.SLUG, "bench@odile.test",
                 "scrypt$16384$8$1$c2FsdA==$ZGs=", "0" * 64,
                 "2026-11-11T00:00:00Z", "2026-11-10T00:00:00Z",
                 "2026-11-24T00:00:00Z", "2026-11-10T00:00:00Z"))
            con.commit()
            # The first boot's record writes the tenant spine; the fixture HQ
            # database carries the same tables and one order at first_boot.
            from odilectl import state as state_module

            con.executescript(state_module.SCHEMA)
            con.execute(
                "UPDATE tenants SET state = 'provisioned', server_id = ? WHERE slug = ?",
                (self.IID, self.SLUG))
            con.execute(
                "INSERT INTO tenant_state (slug, state, server_id, initramfs_host_key,"
                " detail, created_at, updated_at)"
                " VALUES (?, 'first_boot', ?, ?, '{}', ?, ?)",
                (self.SLUG, self.IID, "SHA256:bench-initramfs",
                 "2026-11-10T00:00:00Z", "2026-11-10T00:00:00Z"))
            con.commit()
            binding = self.seed.bind(con, self.SLUG, self.IID)
        finally:
            con.close()

        class Quiet(self.seed.Handler):
            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = self.seed.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        server.daemon_threads = True
        server.config = json.loads(config.read_text())
        server.config_path = str(config)
        # ODL-924: the tenant's sub-account pair, read per exchange. The
        # fixture pair is the bench's own (inert) one, so the seed's `backup`
        # block and the first boot's path are proved without a Storage Box.
        server.backup_pairs_path = str(self.dir / "seed-backup-pairs.json")
        self.seed.set_backup_pair(server.backup_pairs_path, self.SLUG,
                                  fixture.fixture_pair(self.SLUG))
        server.signing_key = str(key)
        if release_key is not None:
            # The service carries the pair it would load from disk: the seed
            # public key and the release key's certificate over it.
            server.identity = self._identity(key, release_key)
        server.db_path = str(db)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, binding["token"]

    def port(self) -> int:
        return self.server.server_address[1]

    def write_cmdline(self, token: str | None = None, instance: str = IID,
                      url: str | None = None) -> None:
        line = ["root=/dev/mapper/root_crypt", "bb.iid=" + instance,
                "bb.host=" + self.SLUG,
                "bb.key=" + base64.b64encode(BOOT_KEY_TEXT.encode()).decode()]
        if token is not None:
            line.append("odile.token=" + token)
        line.append("odile.seed_url=" + (url or "http://127.0.0.1:%d/seed" % self.port()))
        self.cmdline.write_text(" ".join(line) + "\n")

    def run_boot(self, *, installer: pathlib.Path | None = None,
                 pubkey: pathlib.Path | None = None, first_visit_port: int = 0,
                 release: pathlib.Path | None = None,
                 first_visit_service: pathlib.Path | None = None,
                 page_answer: tuple[bool, str] | None = None) -> tuple[int, str]:
        argv = [
            "--cmdline", str(self.cmdline), "--state", str(self.state),
            "--seed-cache", str(self.cache), "--signing-key", str(pubkey or self.rpub),
            "--installer", str(installer or self.installer),
            "--first-visit-port", str(first_visit_port),
            "--log", str(self.dir / "installer-run.log"),
            "--release-dir", str(release or self.release),
            "--installer-copy", str(self.installer_copy),
            "--etc-dir", str(self.dir / "etc"),
            "--odile-lib", str(self.dir / "lib"),
            "--manifest-unit", str(self.unit_target),
            # ODL-523: the gate host is not the image: ssh-keygen writes under
            # this root, never the test host's /etc/ssh.
            "--ssh-root", str(self.ssh_root),
            "--ssh-keygen", str(self.keygen),
            "--boot-report", str(self.dir / "attest.json"),
            "--pin", str(self.pin),
            "--boot-key", str(self.boot_key_path),
            "--boot-record", str(self.dir / "boot-record.json"),
            "--host-key", str(self.host_key_path),
            "--first-visit-state", str(self.first_visit_state),
            # ODL-350: the first boot re-derives `bb.host` into these two
            # files. Left to their defaults they are the gate host's own
            # /etc/hostname and /etc/hosts — a bind mount on a CI runner
            # (EBUSY in write_atomic's replace) and a silent rename at HQ.
            "--hostname-path", str(self.hostname),
            "--hosts-path", str(self.hosts),
        ]
        if first_visit_service is not None:
            argv += ["--first-visit-service", str(first_visit_service)]
        # The argv the boot actually ran, so a test can assert which paths the
        # program was told to use instead of inferring them from what it wrote.
        self.last_argv = argv
        output = io.StringIO()
        env = {"FAKE_INSTALLER_LOG": str(self.log),
               "ODILE_FIRST_VISIT_STATE": str(self.first_visit_state)}
        # The gate host is not the image: no unit may be enabled on it.
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(firstboot, "SYSTEMD_DIR", str(self.dir / "no-systemd")), \
                (mock.patch.object(firstboot, "wait_first_visit",
                                   lambda port, seconds=120: page_answer)
                 if page_answer is not None else contextlib.nullcontext()), \
                contextlib.redirect_stdout(output):
            code = firstboot.main(argv)
        return code, output.getvalue()

    def ledger_used(self) -> str | None:
        con = self.seed.connect(str(self.dir / "seed.db"))
        try:
            row = con.execute("SELECT used_at FROM seed_tokens").fetchone()
            return row["used_at"]
        finally:
            con.close()

    def test_the_first_boot_exchanges_installs_and_records_the_state(self) -> None:
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        lines = console_lines(output)
        self.assertEqual(len(lines), 2, output)  # one hostkeys line, one firstboot line
        self.assertTrue(lines[0].startswith("odile-hostkeys: create "), output)
        self.assertTrue(lines[1].startswith("odile-firstboot: installed %s" % self.SLUG), output)
        self.assertIn("first-visit not checked", lines[1])

        cache = json.loads(self.cache.read_text())
        self.assertEqual(cache["slug"], self.SLUG)
        self.assertEqual(cache["instance_id"], self.IID)
        self.assertEqual(self.cache.stat().st_mode & 0o777, 0o600)
        # The release installer's cache contract: the exact signed bytes and a
        # base64 signature beside them, both 0600, verifying against the key
        # the image carries.
        sig_path = self.cache.with_suffix(".sig")
        self.assertTrue(sig_path.is_file())
        self.assertEqual(sig_path.stat().st_mode & 0o777, 0o600)
        signature = base64.b64decode(sig_path.read_text().strip(), validate=True)
        self.assertEqual(len(signature), 64)
        with tempfile.NamedTemporaryFile() as sig_file:
            sig_file.write(signature)
            sig_file.flush()
            verified = subprocess.run(
                ["openssl", "dgst", "-verify", str(self.pub), "-signature", sig_file.name],
                input=self.cache.read_bytes(), capture_output=True, timeout=30)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        # ODL-514: the body is signed by the seed key, not the release key. The
        # release key signs the certificate over the seed public key; a direct
        # check of the body against the release key must fail, so this test
        # cannot pass with the old one-key model.
        seed_public = subprocess.run(["openssl", "pkey", "-in", str(self.priv), "-pubout"],
                                     check=True, capture_output=True, timeout=60).stdout
        self.assertEqual(cache["signing_key"], seed_public.decode("ascii"))
        self.assertEqual(cache["signing_key_sha256"], hashlib.sha256(seed_public).hexdigest())
        certificate = base64.b64decode(cache["signing_key_cert"], validate=True)
        self.assertEqual(len(certificate), 64)
        with tempfile.TemporaryDirectory() as cert_tmp:
            cert_dir = pathlib.Path(cert_tmp)
            (cert_dir / "seed.pub").write_bytes(seed_public)
            (cert_dir / "cert.bin").write_bytes(certificate)
            cert_ok = subprocess.run(
                ["openssl", "dgst", "-verify", str(self.rpub), "-signature",
                 str(cert_dir / "cert.bin"), str(cert_dir / "seed.pub")],
                capture_output=True, timeout=30)
            self.assertEqual(cert_ok.returncode, 0, cert_ok.stderr)
        with tempfile.NamedTemporaryFile() as sig_file:
            sig_file.write(signature)
            sig_file.flush()
            not_release = subprocess.run(
                ["openssl", "dgst", "-verify", str(self.rpub), "-signature", sig_file.name],
                input=self.cache.read_bytes(), capture_output=True, timeout=30)
        self.assertNotEqual(not_release.returncode, 0, "the body must not verify against the release key")
        state = json.loads(self.state.read_text())
        self.assertTrue(state["ok"])
        self.assertEqual(state["seed_sha256"],
                         hashlib.sha256(self.cache.read_bytes()).hexdigest())
        first_visit = json.loads((self.dir / "etc" / "first-visit.json").read_text())
        self.assertEqual(first_visit["token_sha256"],
                         hashlib.sha256(self.token.encode()).hexdigest())
        self.assertNotIn(self.token, (self.dir / "etc" / "first-visit.json").read_text())
        calls = self.log.read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertIn("--seed " + str(self.cache), calls[0])
        self.assertIn("--first-visit-token " + self.token, calls[0])
        self.assertIsNotNone(self.ledger_used())

    def test_the_first_boot_reports_the_measured_key_and_the_pin(self) -> None:
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertIn("record 2026.11.1 pending key SHA256:", output)
        con = self.seed.connect(str(self.dir / "seed.db"))
        con.row_factory = self.seed.sqlite3.Row
        try:
            tenant = con.execute(
                "SELECT state, ssh_public_key, release FROM tenants WHERE slug = ?",
                (self.SLUG,)).fetchone()
            spine = con.execute(
                "SELECT state, release, initramfs_host_key, detail FROM tenant_state"
                " WHERE slug = ?", (self.SLUG,)).fetchone()
            events = con.execute(
                "SELECT kind, from_state, to_state FROM tenant_state_events"
                " WHERE slug = ? ORDER BY id", (self.SLUG,)).fetchall()
        finally:
            con.close()
        self.assertEqual(tenant["ssh_public_key"], BOOT_KEY_TEXT)
        self.assertEqual(tenant["release"], "2026.11.1")
        self.assertEqual(tenant["state"], "installed")
        self.assertEqual(spine["state"], "first_visit")
        self.assertEqual(spine["release"], "2026.11.1")
        self.assertIsNone(spine["initramfs_host_key"])
        detail = json.loads(spine["detail"])
        self.assertEqual(detail["boot_key"], BOOT_KEY_TEXT)
        self.assertEqual(detail["first_visit"], "pending")
        # ODL-523: the record carries the key THIS boot generated, read back
        # through ssh-keygen — not a fixture and not the image's (the image has
        # none). This is the ordering assertion at the behaviour level.
        listed = subprocess.run(["ssh-keygen", "-lf", str(self.host_key_path)],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(detail["host_key"], listed.stdout.split()[1])
        self.assertTrue(self.host_key_path.is_file(), self.host_key_path)
        log = (self.dir / "installer-run.log").read_text(encoding="utf-8")
        self.assertIn("ssh host keys", log)
        self.assertIn("create", log)
        self.assertEqual([(row["kind"], row["from_state"], row["to_state"])
                          for row in events],
                         [("first_visit", "first_boot", "first_visit")])

    def test_the_seed_carries_the_pair_and_the_previous_instance_marker(self) -> None:
        """ODL-924: the guest gets the repository URL, both keys, the host key.

        `previous_instance` is the seed's only rebuild marker (ODL-937); the
        retired sealed-rebuild-password block is not in the body at all.
        """
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        cache = json.loads(self.cache.read_text())
        pair = fixture.fixture_pair(self.SLUG)
        self.assertEqual(cache["backup_repo_url"], pair["repo_url"])
        self.assertEqual(cache["backup"]["repo_url"], pair["repo_url"])
        self.assertEqual(cache["backup"]["readonly_repo_url"], pair["readonly_repo_url"])
        self.assertEqual(cache["backup"]["subaccount_username"], pair["subaccount_username"])
        self.assertEqual(cache["backup"]["readonly_subaccount_id"],
                         pair["readonly_subaccount_id"])
        self.assertEqual(cache["backup"]["known_hosts"], pair["known_hosts"])
        self.assertTrue(cache["backup"]["ssh_private_key"].startswith("-----BEGIN"))
        self.assertTrue(cache["backup"]["readonly_ssh_private_key"].startswith("-----BEGIN"))
        self.assertEqual(cache["backup"]["previous_instance"], "")
        self.assertEqual(cache["backup"]["backup_snapshot"], "")
        self.assertNotIn("rebuild", cache)
        self.assertNotIn(":22/", cache["backup_repo_url"])

        # The row's own marker (written at a reopen) wins over the pair's.
        con = self.seed.connect(str(self.dir / "seed.db"))
        try:
            con.execute("UPDATE tenant_state SET detail = ? WHERE slug = ?",
                        (json.dumps({"previous_instance": "srv-old-0001"}), self.SLUG))
            con.commit()
            binding = self.seed.bind(con, self.SLUG, self.IID)
        finally:
            con.close()
        self.write_cmdline(binding["token"])
        if self.cache.is_file():
            self.cache.unlink()   # force a fresh exchange, not the first boot's cache
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        cache = json.loads(self.cache.read_text())
        self.assertEqual(cache["backup"]["previous_instance"], "srv-old-0001")

    def test_a_rebuild_seed_reaches_the_state_before_the_installer_runs(self) -> None:
        """ODL-938 §9.1: the first boot writes the block the page reads.

        The measured rebuild (2026-11-28, image from main c588bce) wrote a
        state with no `restore` key; install-stack.sh then printed `same` for
        it, GET /first-visit served the sign-in title and recovery-seed.py
        minted a fresh password (1028 B) that could not open the old
        repository. The copy the installer saw is asserted too: the page's
        ExecStartPre runs when install-stack restarts the unit, not after the
        whole boot.
        """
        pair = dict(fixture.fixture_pair(self.SLUG))
        pair["previous_instance"] = PREVIOUS_INSTANCE
        pair["backup_snapshot"] = "4fe10fb2" + "a5" * 28
        self.seed.set_backup_pair(self.server.backup_pairs_path, self.SLUG, pair)
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        seed = json.loads(self.cache.read_text())
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        seen_by_installer = json.loads(
            pathlib.Path(str(self.log) + ".state").read_text(encoding="utf-8"))
        for where, state in (("installer saw", seen_by_installer),
                             ("after the boot", json.loads(
                                 self.first_visit_state.read_text(encoding="utf-8")))):
            block = state.get("restore") or {}
            self.assertEqual(block.get("snapshot"), pair["backup_snapshot"], where)
            self.assertEqual(block.get("previous_instance"),
                             pair["previous_instance"], where)
            self.assertEqual(block.get("instance_id"), self.IID, where)
            self.assertEqual(block.get("slug"), self.SLUG, where)
            self.assertEqual(block.get("repo_url"), pair["repo_url"], where)
            self.assertEqual(block.get("readonly_key"),
                             pair["readonly_ssh_private_key"], where)
            self.assertEqual(block.get("host_key_line"),
                             pair["known_hosts"].splitlines()[0], where)
            self.assertEqual(block.get("sign_in_hash"), seed["sign_in_hash"], where)
            self.assertEqual(block.get("status"), "waiting", where)
            self.assertEqual(state["token_sha256"],
                             hashlib.sha256(self.token.encode()).hexdigest(), where)
            self.assertNotIn(self.token, json.dumps(state), where)

    def test_a_reboot_after_the_first_visit_reports_ready_and_keeps_one_line(self) -> None:
        self.write_cmdline(self.token)
        self.assertEqual(self.run_boot()[0], 0)
        state = json.loads(self.first_visit_state.read_text())
        state["signin_set_at"] = "2026-11-12T14:57:46Z"
        self.first_visit_state.write_text(json.dumps(state), encoding="utf-8")
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertEqual(firstboot_line(output), "odile-firstboot: same")
        con = self.seed.connect(str(self.dir / "seed.db"))
        con.row_factory = self.seed.sqlite3.Row
        try:
            spine = con.execute(
                "SELECT state, detail FROM tenant_state WHERE slug = ?",
                (self.SLUG,)).fetchone()
        finally:
            con.close()
        self.assertEqual(spine["state"], "ready")
        self.assertEqual(json.loads(spine["detail"])["first_visit"], "done")
        log = (self.dir / "installer-run.log").read_text()
        self.assertIn("record      2026.11.1 done key SHA256:", log)

    def test_a_missing_pin_skips_the_record_and_keeps_the_old_row(self) -> None:
        self.pin.unlink()
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertIn("record skipped (no pinned release", output)
        con = self.seed.connect(str(self.dir / "seed.db"))
        con.row_factory = self.seed.sqlite3.Row
        try:
            tenant = con.execute(
                "SELECT ssh_public_key, release FROM tenants WHERE slug = ?",
                (self.SLUG,)).fetchone()
            spine = con.execute(
                "SELECT state, initramfs_host_key FROM tenant_state WHERE slug = ?",
                (self.SLUG,)).fetchone()
        finally:
            con.close()
        self.assertIsNone(tenant["ssh_public_key"])
        self.assertIsNone(tenant["release"])
        self.assertEqual(spine["state"], "first_boot")
        self.assertEqual(spine["initramfs_host_key"], "SHA256:bench-initramfs")

    def test_a_key_file_that_disagrees_with_the_measured_line_posts_the_record(self) -> None:
        other = (
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIL7Tzl2nYSnGVbP/Vfp9wJwD7q2Wt2mJKT5p8g4oWn7Z "
            "odile-other"
        )
        self.boot_key_path.write_text(other + "\n", encoding="utf-8")
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertNotIn("record skipped", output)
        self.assertIn("record 2026.11.1 pending key SHA256:", output)
        self.assertIn("refreshed", output)
        self.assertEqual(self.boot_key_path.read_text(encoding="utf-8"),
                         BOOT_KEY_TEXT + "\n")
        con = self.seed.connect(str(self.dir / "seed.db"))
        con.row_factory = self.seed.sqlite3.Row
        try:
            spine = con.execute(
                "SELECT state, detail FROM tenant_state WHERE slug = ?",
                (self.SLUG,)).fetchone()
        finally:
            con.close()
        self.assertEqual(spine["state"], "first_visit")
        self.assertEqual(json.loads(spine["detail"])["boot_key"], BOOT_KEY_TEXT)


    def test_a_second_boot_is_same_and_calls_no_installer(self) -> None:
        self.write_cmdline(self.token)
        self.assertEqual(self.run_boot()[0], 0)
        first_boot_at = json.loads(self.state.read_text())["first_boot_at"]
        time.sleep(1.1)
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertEqual(firstboot_line(output), "odile-firstboot: same")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.assertEqual(json.loads(self.state.read_text())["first_boot_at"], first_boot_at)

    def test_a_page_that_does_not_answer_does_not_reinstall_on_the_next_boot(self) -> None:
        """The demo's 2026-12-09 boot: the page answered 410, the state kept
        ok:false, and the *next* boot re-ran install-stack.sh over the tenant
        config — which rewrote webapp.public_url to the image's bench name and
        refused every public Host (t_1b8fe0a4). The install is a fact of its
        own now, written before the page probe."""
        service = self.dir / "first_visit.py"
        service.write_text("", encoding="utf-8")
        self.write_cmdline(self.token)
        code, output = self.run_boot(first_visit_port=1, first_visit_service=service,
                                     page_answer=(False, "health no answer"))
        self.assertEqual(code, 0, output)
        self.assertEqual(firstboot_line(output),
                         "odile-firstboot: fail-closed: first-visit page did not answer "
                         "(health no answer)")
        state = json.loads(self.state.read_text())
        self.assertFalse(state["ok"])
        self.assertTrue(state["installed"], state)
        self.assertEqual(state["seed_sha256"],
                         hashlib.sha256(self.cache.read_bytes()).hexdigest())
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

        # The reboot: no second installer run, no second seed exchange.
        code, output = self.run_boot(first_visit_port=1, first_visit_service=service,
                                     page_answer=(True, "200"))
        self.assertEqual(code, 0, output)
        self.assertEqual(firstboot_line(output), "odile-firstboot: same")
        self.assertEqual(len(self.log.read_text().splitlines()), 1,
                         "the reboot ran install-stack.sh again")
        self.assertIsNotNone(self.ledger_used())
        self.assertEqual(self.ledger_used(), self.ledger_used())

    def test_the_installer_is_told_the_name_the_machine_serves(self) -> None:
        """`--public-url` travels with the seed, so the installer renders the
        tenant's own name instead of the image's bench one (t_1b8fe0a4)."""
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        call = self.log.read_text().splitlines()[0]
        # The fixture seed endpoint is http://127.0.0.1:<port>/seed, so the
        # derived name is this slug under that host — the same rule the
        # release setup and installer.public_url_for apply.
        self.assertIn("--public-url https://%s.127.0.0.1" % self.SLUG, call)

    def test_a_measured_public_name_wins_over_the_seed_host(self) -> None:
        self.write_cmdline(self.token)
        line = self.cmdline.read_text(encoding="utf-8").strip()
        self.cmdline.write_text(line + " odile.public_url=https://demo.odile.fyi\n",
                                encoding="utf-8")
        self.assertEqual(self.run_boot()[0], 0)
        call = self.log.read_text().splitlines()[0]
        self.assertIn("--public-url https://demo.odile.fyi", call)

    def test_check_reports_installed_only_after_an_install(self) -> None:
        argv = ["--cmdline", str(self.cmdline), "--state", str(self.state),
                "--seed-cache", str(self.cache), "--signing-key", str(self.rpub),
                "--installer", str(self.installer), "--log", str(self.dir / "log"),
                "--check"]
        with mock.patch.dict(os.environ, {"FAKE_INSTALLER_LOG": str(self.log)}):
            self.assertEqual(firstboot.main(argv), 1)
            self.write_cmdline(self.token)
            self.run_boot()
            self.assertEqual(firstboot.main(argv), 0)

    def test_a_missing_token_fails_closed_with_one_firstboot_line(self) -> None:
        self.write_cmdline(None)
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertEqual(firstboot_line(output),
                         "odile-firstboot: fail-closed: no setup token in the command line")
        self.assertFalse(self.cache.exists())

    # -- ODL-350: the gate host is not the image ------------------------------

    @staticmethod
    def option(argv: list[str], flag: str) -> str:
        if flag not in argv:
            raise AssertionError("%s is not in the boot argv: %r" % (flag, argv))
        return argv[argv.index(flag) + 1]

    def test_the_first_boot_names_the_host_inside_the_temp_dir(self) -> None:
        """`bb.host` re-derives the name into this dir, not the gate host's /etc.

        The program defaults both paths to `/etc`. On a runner `/etc/hostname`
        is a bind mount, so the rename behind `write_atomic` fails with EBUSY
        (run 45318362637); at HQ the same default silently renamed the box.
        """
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.option(self.last_argv, "--hostname-path"),
                         str(self.hostname))
        self.assertEqual(self.option(self.last_argv, "--hosts-path"),
                         str(self.hosts))
        self.assertEqual(self.hostname.read_text(encoding="utf-8"),
                         self.SLUG + "\n")
        hosts = self.hosts.read_text(encoding="utf-8")
        self.assertIn(" %s tenant.odile.test" % self.SLUG, hosts)
        self.assertNotIn("odl-imagebuild", hosts)

    def test_the_first_boot_writes_nothing_outside_its_temp_dir(self) -> None:
        """No path the exchange hands `write_atomic` leaves this temp dir.

        `write_atomic` is the writer behind the leak: it renamed the gate
        host's own `/etc/hostname` through `os.replace`, and on the runner the
        bind mount made that rename fail with EBUSY. Recording every path it is
        handed names exactly the writes the argv omission misplaced.
        """
        self.write_cmdline(self.token)
        writes: list[str] = []
        real = firstboot.write_atomic

        def record(path, data, mode):
            writes.append(str(path))
            return real(path, data, mode)

        with mock.patch.object(firstboot, "write_atomic", record):
            code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertIn(str(self.hostname), writes)
        self.assertIn(str(self.hosts), writes)
        outside = [path for path in writes
                   if not pathlib.Path(path).is_relative_to(self.dir)]
        self.assertEqual(outside, [], writes)

    def test_a_used_token_fails_closed_and_the_machine_is_not_half_installed(self) -> None:
        self.write_cmdline(self.token)
        self.assertEqual(self.run_boot()[0], 0)
        self.state.unlink()
        self.cache.unlink()
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertEqual(firstboot_line(output), "odile-firstboot: fail-closed: seed token used")
        self.assertFalse(self.cache.exists())
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_a_token_bound_to_another_instance_fails_closed(self) -> None:
        self.write_cmdline(self.token, instance="some-other-instance")
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertIn("bound to another instance", output)
        self.assertFalse(self.cache.exists())

    def test_a_certificate_from_another_key_fails_closed(self) -> None:
        other_priv, other_pub = self._key(self.dir / "k2")
        other_release = release_fixture(self.dir / "release-other", other_priv)
        self.write_cmdline(self.token)
        code, output = self.run_boot(pubkey=other_pub, release=other_release)
        self.assertEqual(code, 0)
        self.assertIn("seed signing key certificate was not signed by", output)
        self.assertIn(str(other_pub), output)
        self.assertFalse(self.cache.exists())
        # The service signs after it spends the token (seed.redeem's UPDATE is
        # the single-use gate), so the exchange consumed it even though this
        # guest could not verify the answer. What matters here: no cache, no
        # install, one line, and an operator rotates rather than retries.
        self.assertIsNotNone(self.ledger_used())

    @staticmethod
    def _signed(body: dict, key: pathlib.Path) -> tuple[bytes, bytes]:
        raw = (json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n").encode()
        signature = subprocess.run(
            ["openssl", "dgst", "-sign", str(key), "-out", "/dev/stdout"],
            input=raw, check=True, capture_output=True, timeout=60).stdout
        return raw, signature

    def test_a_legacy_seed_without_a_certificate_verifies_against_the_release_key(self) -> None:
        """An installed tenant's seed carries no certificate; it must still open."""
        body = {"slug": self.SLUG, "instance_id": self.IID}
        raw, signature = self._signed(body, self.rpriv)
        self.assertEqual(firstboot.verify_seed_body(raw, signature, str(self.rpub)), body)
        # The same body signed by another key is refused, one line.
        raw, signature = self._signed(body, self.priv)
        with self.assertRaises(firstboot.Refusal) as caught:
            firstboot.verify_seed_body(raw, signature, str(self.rpub))
        self.assertEqual(caught.exception.reason, "seed signature does not verify")

    def test_a_certificate_signed_by_the_retired_key_is_accepted(self) -> None:
        """The one-release key move: the prev pub beside the current one verifies."""
        prev_priv, prev_pub = self._key(self.dir / "prev")
        public, certificate = self._identity(self.priv, prev_priv)
        body = {
            "signing_key": public.decode("ascii"),
            "signing_key_sha256": hashlib.sha256(public).hexdigest(),
            "signing_key_cert": base64.b64encode(certificate).decode("ascii"),
        }
        raw, signature = self._signed(body, self.priv)
        current = self.dir / "odile-signing-key.pub"
        current.write_bytes(self.rpub.read_bytes())
        (self.dir / "odile-signing-key.prev.pub").write_bytes(prev_pub.read_bytes())
        self.assertEqual(firstboot.verify_seed_body(raw, signature, str(current)), body)
        # Without the retired half beside it, the same certificate is refused.
        (self.dir / "odile-signing-key.prev.pub").unlink()
        with self.assertRaises(firstboot.Refusal) as caught:
            firstboot.verify_seed_body(raw, signature, str(current))
        self.assertIn("certificate was not signed by", caught.exception.reason)

    def test_a_failed_installer_retries_from_the_cache(self) -> None:
        self.write_cmdline(self.token)
        with mock.patch.dict(os.environ, {"FAKE_INSTALLER_RC": "1"}):
            code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertIn("fail-closed: installer failed (rc 1)", output)
        self.assertTrue(self.cache.exists())
        # The token is spent; the retry must use the cache, not /seed (410).
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertTrue(firstboot_line(output).startswith(
            "odile-firstboot: installed %s" % self.SLUG), output)
        # ODL-523: the retried boot finds this machine's own keys and says so.
        self.assertTrue(console_lines(output)[0].startswith("odile-hostkeys: same "), output)
        self.assertEqual(len(self.log.read_text().splitlines()), 2)


    def test_the_first_boot_places_the_installer_and_the_signed_pair_before_it_installs(self) -> None:
        self.write_cmdline(self.token)
        code, output = self.run_boot()
        self.assertEqual(code, 0, output)
        self.assertIn("installed %s" % self.SLUG, output)
        placed = self.installer_copy.read_bytes()
        self.assertEqual(placed, (self.release / "odile_install.py").read_bytes())
        self.assertEqual(self.installer_copy.stat().st_mode & 0o777, 0o755)
        manifest = self.dir / "etc" / "manifest.json"
        self.assertEqual(manifest.read_bytes(), (self.release / "manifest.json").read_bytes())
        self.assertEqual((self.dir / "etc" / "manifest.json.sig").read_bytes(),
                         (self.release / "manifest.json.sig").read_bytes())
        self.assertEqual(hashlib.sha256(placed).hexdigest(),
                         json.loads(manifest.read_text())["installer_sha256"])
        self.assertTrue((self.dir / "lib" / "manifest.py").is_file())
        self.assertTrue((self.dir / "lib" / "odile-manifest.py").is_file())
        self.assertTrue(self.unit_target.is_file())
        # The placement log is the record a second boot is compared against.
        log = (self.dir / "installer-run.log").read_text()
        self.assertTrue(any(line.split()[0] == "install" and str(self.installer_copy) in line
                            for line in log.splitlines()), log)
        self.assertTrue(any(line.split()[0] == "install" and str(manifest) in line
                            for line in log.splitlines()), log)

    def test_the_second_boot_places_the_same_bytes_and_logs_same(self) -> None:
        self.write_cmdline(self.token)
        self.assertEqual(self.run_boot()[0], 0)
        first_log = (self.dir / "installer-run.log").read_text()
        code, output = self.run_boot()
        self.assertEqual(code, 0)
        self.assertEqual(firstboot_line(output), "odile-firstboot: same")
        second_log = (self.dir / "installer-run.log").read_text()[len(first_log):]
        self.assertTrue(any(line.split()[0] == "same" and str(self.installer_copy) in line
                            for line in second_log.splitlines()), second_log)
        self.assertTrue(any(line.split()[0] == "same" and str(self.dir / "etc" / "manifest.json") in line
                            for line in second_log.splitlines()), second_log)


class ReleasePlacementTests(unittest.TestCase):
    """ODL-472: the image's release becomes the machine's, idempotently."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.priv, self.pub = ed25519_key(self.dir / "k")
        self.release = release_fixture(self.dir / "release", self.priv)
        self.installer = self.dir / "bin" / "odile-install.sh"
        self.etc = self.dir / "etc"
        self.lib = self.dir / "lib" / "odile"
        self.unit = self.dir / "systemd" / "odile-manifest.service"
        self.log = self.dir / "firstboot.log"
        self.calls: list[list[str]] = []

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def systemctl(self, argv: list[str]) -> subprocess.CompletedProcess:
        self.calls.append(list(argv))
        if argv[:1] == ["is-active"]:
            return subprocess.CompletedProcess(argv, 0, "active\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    def kwargs(self, **overrides) -> dict:
        values = dict(
            release_dir=str(self.release),
            installer_target=str(self.installer),
            etc_dir=str(self.etc),
            lib_dir=str(self.lib),
            unit_target=str(self.unit),
            signing_key=str(self.pub),
            log_path=str(self.log),
        )
        values.update(overrides)
        return values

    def place(self, **overrides) -> list[str]:
        return firstboot.place_release(systemctl=self.systemctl, **self.kwargs(**overrides))

    def paths(self) -> list[pathlib.Path]:
        return [
            self.installer,
            self.etc / "manifest.json",
            self.etc / "manifest.json.sig",
            self.lib / "manifest.py",
            self.lib / "odile-manifest.py",
            self.unit,
        ]

    def test_the_release_installer_and_the_signed_pair_land_byte_identical(self) -> None:
        lines = self.place()
        self.assertEqual(self.installer.read_bytes(), (self.release / "odile_install.py").read_bytes())
        self.assertEqual(self.installer.stat().st_mode & 0o777, 0o755)
        manifest = self.etc / "manifest.json"
        self.assertEqual(manifest.read_bytes(), (self.release / "manifest.json").read_bytes())
        self.assertEqual((self.etc / "manifest.json.sig").read_bytes(),
                         (self.release / "manifest.json.sig").read_bytes())
        self.assertEqual(manifest.stat().st_mode & 0o777, 0o644)
        self.assertEqual((self.etc / "manifest.json.sig").stat().st_mode & 0o777, 0o644)
        # The relation CLAIMS 4.6 reads: the placed installer is the one the
        # placed manifest names.
        self.assertEqual(hashlib.sha256(self.installer.read_bytes()).hexdigest(),
                         json.loads(manifest.read_text())["installer_sha256"])
        self.assertEqual((self.lib / "manifest.py").read_bytes(), RELEASE_LISTENER)
        self.assertEqual((self.lib / "manifest.py").stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.lib / "odile-manifest.py").read_bytes(),
                         MANIFEST_CHECKER.read_bytes())
        self.assertEqual(self.unit.read_bytes(), (IMAGE / "odile-manifest.service").read_bytes())
        self.assertEqual(self.unit.stat().st_mode & 0o777, 0o644)
        self.assertTrue(any(line.startswith("install") and str(self.installer) in line
                            for line in lines), lines)
        # The listener is started through systemd, not left on disk.
        self.assertIn(["enable", "odile-manifest.service"], self.calls)
        self.assertIn(["start", "odile-manifest.service"], self.calls)
        self.assertIn(["daemon-reload"], self.calls)
        self.assertTrue((self.dir / "firstboot.log").is_file())

    def test_a_second_placement_is_same_and_rewrites_nothing(self) -> None:
        self.place()
        before = {path: path.stat().st_mtime_ns for path in self.paths()}
        self.calls.clear()
        lines = self.place()
        after = {path: path.stat().st_mtime_ns for path in self.paths()}
        self.assertEqual(before, after, "the second placement rewrote a file")
        verbs = [line.split()[0] for line in lines]
        self.assertTrue(set(verbs) <= {"same", "verify"}, lines)
        self.assertNotIn(["daemon-reload"], self.calls, "the unit was unchanged")
        self.assertIn(["start", "odile-manifest.service"], self.calls)

    def test_a_machine_with_its_own_pair_keeps_it(self) -> None:
        self.place()
        newer = b"#!/usr/bin/python3\nprint('newer')\n"
        other = release_fixture(self.dir / "other", self.priv, installer=newer)
        # `odile_update.py apply` writes the installer and the pair together
        # (update/odile_update.py apply_change, write_records).
        self.installer.write_bytes((other / "odile_install.py").read_bytes())
        os.chmod(self.installer, 0o755)
        (self.etc / "manifest.json").write_bytes((other / "manifest.json").read_bytes())
        (self.etc / "manifest.json.sig").write_bytes((other / "manifest.json.sig").read_bytes())
        lines = self.place()
        self.assertEqual((self.etc / "manifest.json").read_bytes(),
                         (other / "manifest.json").read_bytes(),
                         "the machine's own manifest was overwritten")
        self.assertEqual(self.installer.read_bytes(), newer,
                         "the installer the machine's own pair names was overwritten")
        # The relation CLAIMS 4.6 reads, on a machine that was updated: the
        # placed installer is the one the kept manifest names.
        self.assertEqual(hashlib.sha256(self.installer.read_bytes()).hexdigest(),
                         json.loads((other / "manifest.json").read_text())["installer_sha256"])
        self.assertTrue(any(line.startswith("keep") and "manifest.json" in line
                            for line in lines), lines)
        self.assertTrue(any(line.startswith("keep") and str(self.installer) in line
                            for line in lines), lines)
        # And it converges: a third placement rewrites neither file.
        before = {path: path.stat().st_mtime_ns for path in self.paths()}
        self.place()
        self.assertEqual(before, {path: path.stat().st_mtime_ns for path in self.paths()},
                         "the kept installer or pair was rewritten")

    def test_a_machine_pair_that_does_not_name_the_installer_fails_closed(self) -> None:
        self.place()
        other = release_fixture(self.dir / "other", self.priv,
                                installer=b"#!/usr/bin/python3\nprint('newer')\n")
        (self.etc / "manifest.json").write_bytes((other / "manifest.json").read_bytes())
        (self.etc / "manifest.json.sig").write_bytes((other / "manifest.json.sig").read_bytes())
        for state, want in (("mismatched", RELEASE_INSTALLER), ("missing", None)):
            with self.subTest(state=state):
                if state == "missing":
                    self.installer.unlink()
                with self.assertRaises(firstboot.Refusal) as caught:
                    self.place()
                self.assertIn("manifest does not name", caught.exception.reason)
                self.assertEqual((self.etc / "manifest.json").read_bytes(),
                                 (other / "manifest.json").read_bytes(),
                                 "the pair was overwritten before the refusal")
                if want is None:
                    self.assertFalse(self.installer.exists(),
                                     "an installer the pair does not name was placed")
                else:
                    self.assertEqual(self.installer.read_bytes(), want,
                                     "the refused boot rewrote the installer")

    def test_a_tampered_image_pair_fails_closed_before_anything_is_written(self) -> None:
        with open(self.release / "manifest.json", "ab") as handle:
            handle.write(b"tampered\n")
        with self.assertRaises(firstboot.Refusal) as caught:
            self.place()
        self.assertIn("manifest signature does not verify", caught.exception.reason)
        self.assertFalse(self.installer.exists(), "the installer was placed before the check")
        self.assertFalse((self.etc / "manifest.json").exists())
        self.assertEqual(self.calls, [], "a unit was touched for a pair that does not verify")

    def test_a_tampered_installed_pair_fails_closed(self) -> None:
        self.place()
        with open(self.etc / "manifest.json", "ab") as handle:
            handle.write(b"tampered\n")
        with self.assertRaises(firstboot.Refusal) as caught:
            self.place()
        self.assertIn("manifest signature does not verify", caught.exception.reason)

    def test_a_missing_release_artifact_is_named(self) -> None:
        (self.release / "odile_install.py").unlink()
        with self.assertRaises(firstboot.Refusal) as caught:
            self.place()
        self.assertIn("release installer", caught.exception.reason)

    def test_a_chroot_places_files_and_starts_no_unit(self) -> None:
        lines = firstboot.place_release(**self.kwargs())
        self.assertTrue(self.installer.is_file())
        self.assertTrue(self.unit.is_file())
        self.assertFalse(any("odile-manifest.service" in " ".join(line.split()) for line in lines
                             if line.startswith("start")), lines)


class ManifestCheckerTests(unittest.TestCase):
    """The gate the unit runs: verify the release pair, then serve its bytes."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.priv, self.pub = ed25519_key(self.dir / "k")
        self.release = release_fixture(self.dir / "release", self.priv)
        self.manifest = self.release / "manifest.json"
        self.signature = self.release / "manifest.json.sig"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_check(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(MANIFEST_CHECKER), "--check",
             "--manifest", str(self.manifest), "--signature", str(self.signature),
             "--pubkey", str(self.pub)],
            capture_output=True, text=True, timeout=60)

    def test_the_checker_accepts_the_signed_pair(self) -> None:
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("OK", result.stdout)
        self.assertIn(json.loads(self.manifest.read_text())["installer_sha256"][:12],
                      result.stdout)

    def test_the_checker_refuses_a_tampered_manifest(self) -> None:
        with open(self.manifest, "ab") as handle:
            handle.write(b"tampered\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("does not verify", result.stdout + result.stderr)

    def test_the_checker_refuses_a_signature_that_is_not_base64(self) -> None:
        self.signature.write_text("not base64 at all\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not base64", result.stdout + result.stderr)

    def test_the_checker_refuses_a_missing_pubkey(self) -> None:
        (self.dir / "k.pub").unlink()
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("signing key", result.stdout + result.stderr)

    def serve(self) -> tuple[subprocess.Popen, int]:
        process = subprocess.Popen(
            [sys.executable, str(MANIFEST_CHECKER), "serve",
             "--manifest", str(self.manifest), "--signature", str(self.signature),
             "--pubkey", str(self.pub), "--program", str(ROOT / "scripts" / "manifest.py"),
             "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert process.stdout is not None
        # The checker prints its verification line, then execs the listener
        # which prints the bound port.
        line = process.stdout.readline()
        if "listening" not in line:
            self.assertIn("OK", line, line)
            line = process.stdout.readline()
        self.assertIn("listening", line, line)
        port = int(line.rsplit(":", 1)[1].split()[0])
        return process, port

    def test_serve_serves_the_signed_bytes_with_no_store(self) -> None:
        process, port = self.serve()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            connection.request("GET", "/manifest")
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(body, self.manifest.read_bytes())
            connection.close()
        finally:
            process.terminate()
            process.wait(timeout=30)

    def test_serve_refuses_a_tampered_pair_and_never_listens(self) -> None:
        with open(self.manifest, "ab") as handle:
            handle.write(b"tampered\n")
        result = subprocess.run(
            [sys.executable, str(MANIFEST_CHECKER), "serve",
             "--manifest", str(self.manifest), "--signature", str(self.signature),
             "--pubkey", str(self.pub), "--program", str(ROOT / "scripts" / "manifest.py"),
             "--port", "0"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("listening", result.stdout)
        self.assertIn("does not verify", result.stdout + result.stderr)


class ManifestUnitTests(unittest.TestCase):
    """The unit the first boot installs: check first, then listen on loopback."""

    def test_the_unit_checks_the_pair_before_the_listener_starts(self) -> None:
        unit = (IMAGE / "odile-manifest.service").read_text(encoding="utf-8")
        self.assertIn("ExecStartPre=/usr/bin/python3 /usr/local/lib/odile/odile-manifest.py --check", unit)
        self.assertIn("--manifest /etc/odile/manifest.json", unit)
        self.assertIn("--signature /etc/odile/manifest.json.sig", unit)
        self.assertIn("--pubkey /etc/odile/odile-signing-key.pub", unit)
        self.assertIn("ExecStart=/usr/bin/python3 /usr/local/lib/odile/odile-manifest.py serve", unit)
        self.assertIn("--program /usr/local/lib/odile/manifest.py", unit)
        self.assertIn("--bind 127.0.0.1", unit)
        self.assertIn("--port 8012", unit)
        self.assertIn("DynamicUser=yes", unit)
        self.assertLess(unit.index("ExecStartPre="), unit.index("ExecStart="))

    def test_the_bench_proxy_placeholder_has_a_substitution(self) -> None:
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        for name in ("odile-bench-proxy-manifest.socket", "odile-bench-proxy-manifest.service"):
            text = (IMAGE / name).read_text(encoding="utf-8")
            for placeholder in sorted(set(re.findall(r"__[A-Z_]+__", text))):
                self.assertIn(f"s|{placeholder}|", installer,
                              f"{name}: {placeholder} has no substitution in install-stack.sh")

    def test_the_listener_program_is_the_release_copy_of_manifest_py(self) -> None:
        # The first boot installs the image's copy under the name the unit
        # runs; the image build copies scripts/manifest.py there (sealed-image).
        build = (IMAGE / "sealed-image.sh").read_text(encoding="utf-8")
        self.assertIn("scripts/manifest.py", build)
        self.assertIn("odile-manifest.py", build)
        self.assertIn("odile-manifest.service", build)


class ManifestBenchTests(unittest.TestCase):
    """The host's read of /manifest through the forwarded guest port."""

    @staticmethod
    def serve(body: bytes, cache: str | None = "no-store") -> http.server.ThreadingHTTPServer:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if cache:
                    self.send_header("Cache-Control", cache)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def test_the_served_bytes_are_the_signed_bytes(self) -> None:
        payload = b'{"schema": 1}\n'
        server = self.serve(payload)
        try:
            check = bench.manifest_served(server.server_address[1], payload, timeout=2)
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(check.ok, check.detail)
        self.assertIn("no-store", check.detail)

    def test_a_different_body_is_not_the_signed_pair(self) -> None:
        server = self.serve(b'{"schema": 2}\n')
        try:
            check = bench.manifest_served(server.server_address[1], b'{"schema": 1}\n', timeout=0.3)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(check.ok)
        self.assertIn("different", check.detail)

    def test_a_missing_no_store_header_fails(self) -> None:
        payload = b"{}\n"
        server = self.serve(payload, cache=None)
        try:
            check = bench.manifest_served(server.server_address[1], payload, timeout=0.3)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(check.ok)
        self.assertIn("cache-control", check.detail)

    def test_a_refused_manifest_is_a_pass_only_when_nothing_answers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
            port = server.server_address[1]
            server.server_close()  # a port nothing listens on
        check = bench.manifest_refused(port, attempts=1)
        self.assertTrue(check.ok, check.detail)

        payload = b"{}\n"
        server = self.serve(payload)
        try:
            check = bench.manifest_refused(server.server_address[1], attempts=1)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(check.ok)
        self.assertIn("200", check.detail)

    def test_the_uki_boot_forwards_the_manifest_port(self) -> None:
        captured: dict[str, list[str]] = {}

        def fake_popen(command, **kwargs):  # noqa: ANN001 - subprocess API
            captured["command"] = command
            return mock.MagicMock()

        with mock.patch.object(bench.subprocess, "Popen", side_effect=fake_popen):
            bench.boot_qemu_uki(
                pathlib.Path("/var/tmp/x.raw"), pathlib.Path("/var/tmp/x.efi"), pathlib.Path("/var/tmp/OVMF.fd"),
                pathlib.Path("/var/tmp/boot.log"), pathlib.Path("/var/tmp/bench.log"), 19132, 2048, 2,
                manifest_port=19134,
            )
        netdev = captured["command"][captured["command"].index("-netdev") + 1]
        self.assertIn("hostfwd=tcp:127.0.0.1:19134-:8012", netdev)


class FixtureRebuildTests(unittest.TestCase):
    """`firstboot-fixture.py prepare`: the bench's seed-service fixture.

    The QEMU boot in the card's evidence runs `prepare` against the real seed
    service; this holds the properties the guest depends on: the certificate the
    image walks, the tenant's pair entry, and a re-armed token that keeps the
    measured command line's value.
    """

    INSTANCE = "45445445-0000-4000-8000-000000000699"
    SLUG = "odl-bench"

    @staticmethod
    def certified_identity(directory: pathlib.Path, key: pathlib.Path) -> tuple[bytes, bytes]:
        """(seed public key PEM, a release key's certificate over it) for `redeem`.

        ODL-514: the seed service signs with its own key and carries the release
        key's certificate over that key. A direct `redeem` call has no service
        around it, so it passes the pair the service would have loaded.
        """
        public = subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout"],
                                check=True, capture_output=True, timeout=60).stdout
        public_file = directory / "seed.pub"
        public_file.write_bytes(public)
        release = directory / "release.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(release)],
                       check=True, capture_output=True, timeout=60)
        os.chmod(release, 0o600)
        certificate = directory / "seed-key.crt"
        subprocess.run(["openssl", "dgst", "-sign", str(release), "-out", str(certificate),
                        str(public_file)], check=True, capture_output=True, timeout=60)
        return public, certificate.read_bytes()

    def test_prepare_cuts_the_certificate_the_guest_walks(self) -> None:
        """The fixture's seed key is certified by the release key's public half (ODL-514)."""
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / "bench"
            seed_key = pathlib.Path(tmp) / "seed.pem"
            release_key = pathlib.Path(tmp) / "release.pem"
            for key in (seed_key, release_key):
                subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                               check=True, capture_output=True, timeout=60)
                os.chmod(key, 0o600)
            result = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(seed_key),
                                     release_key=str(release_key))
            certificate = pathlib.Path(result["certificate"])
            public = pathlib.Path(result["seed_pubkey"])
            self.assertEqual(len(certificate.read_bytes()), 64)
            self.assertEqual(stat.S_IMODE(certificate.stat().st_mode), 0o644)
            release_pub = subprocess.run(["openssl", "pkey", "-in", str(release_key), "-pubout"],
                                         check=True, capture_output=True, timeout=60).stdout
            self.assertEqual(pathlib.Path(result["release_pubkey"]).read_bytes(), release_pub)
            verified = subprocess.run(
                ["openssl", "dgst", "-verify", result["release_pubkey"],
                 "-signature", str(certificate), str(public)],
                capture_output=True, timeout=30)
            self.assertEqual(verified.returncode, 0, verified.stderr)

    def test_prepare_writes_the_pair_and_the_seed_carries_the_snapshot_key(self) -> None:
        """ODL-937: the pair is the rebuild path now; the seal block is gone."""
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        seed_module = _load("odile_seed_fixture_prepare", ROOT / "seed" / "seed.py")
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / "bench"
            key = pathlib.Path(tmp) / "k.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
            result = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key))
            pairs_file = pathlib.Path(result["backup_pairs"])
            self.assertEqual(stat.S_IMODE(pairs_file.stat().st_mode), 0o600)
            pairs = seed_module.load_backup_pairs(str(pairs_file))
            self.assertEqual(pairs[self.SLUG]["previous_instance"], "")
            con = seed_module.connect(str(directory / "seed.db"))
            try:
                config = json.loads((directory / "seed-config.json").read_text(encoding="utf-8"))
                served = seed_module.redeem(con, result["token"], self.INSTANCE, config,
                                            identity=self.certified_identity(directory, key),
                                            backup_pairs=pairs)
            finally:
                con.close()
            self.assertEqual(served["backup"]["previous_instance"], "")
            self.assertEqual(served["backup"]["backup_snapshot"], "")
            self.assertNotIn("rebuild", served)
            self.assertEqual(sorted(path.name for path in directory.glob("seed-*")),
                             ["seed-backup-pairs.json", "seed-config.json",
                              "seed-key.crt", "seed-key.pub"],
                             "the fixture writes the pair, never a third sealed file")

    def test_prepare_rearms_the_token_an_image_already_carries(self) -> None:
        """A bench rerun: the measured line cannot change, so the token must not."""
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        seed_module = _load("odile_seed_fixture_rearm", ROOT / "seed" / "seed.py")
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / "bench"
            key = pathlib.Path(tmp) / "k.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
            first = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key))
            second = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key),
                                     first["token"])
            self.assertEqual(second["token"], first["token"])
            con = seed_module.connect(str(directory / "seed.db"))
            try:
                rows = con.execute(
                    "SELECT token_hash, used_at FROM seed_tokens WHERE token_hash = ?",
                    (hashlib.sha256(first["token"].encode()).hexdigest(),)).fetchall()
            finally:
                con.close()
            self.assertEqual(len(rows), 1, "one row per token, never a duplicate")
            self.assertIsNone(rows[0]["used_at"], "re-armed means live again")

    def test_prepare_writes_the_account_the_seed_signs_in_with(self) -> None:
        """The fixture's seed carries `sign_in_hash`, or the first boot fail-closes.

        `seed.redeem` reads `accounts.password_hash` into the seed's
        `sign_in_hash`, and `odile-firstboot.validate_seed` refuses a seed
        without one in the installer's `scrypt$n$r$p$salt$dk` shape. The real
        flow writes that row at registration; `prepare` used to skip it, so a
        freshly prepared bench image failed closed on its first boot.
        """
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        seed_module = _load("odile_seed_fixture_signin", ROOT / "seed" / "seed.py")
        installer = _load("odile_install_fixture_signin",
                          ROOT / "installer" / "odile_install.py")
        waitlist = _load("odile_app_fixture_signin", ROOT / "app.py")
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / "bench"
            key = pathlib.Path(tmp) / "k.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
            result = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key))
            con = seed_module.connect(str(directory / "seed.db"))
            try:
                rows = con.execute(
                    "SELECT slug, email, password_hash, confirm_token_hash,"
                    " trial_started_at, trial_ends_at FROM accounts").fetchall()
                config = json.loads((directory / "seed-config.json").read_text(encoding="utf-8"))
                served = seed_module.redeem(con, result["token"], self.INSTANCE, config,
                                            identity=self.certified_identity(directory, key))
            finally:
                con.close()
            self.assertEqual(len(rows), 1, "the fixture writes one account, like registration")
            account = rows[0]
            self.assertEqual(account["slug"], self.SLUG)
            self.assertEqual(account["email"], fixture.FIXTURE_EMAIL)
            self.assertTrue(
                installer.SIGNIN_SCRYPT_RE.match(account["password_hash"]),
                "the account verifier is the installer's own scrypt shape: %r"
                % account["password_hash"])
            self.assertRegex(account["confirm_token_hash"], r"^[0-9a-f]{64}$")
            self.assertLess(account["trial_started_at"], account["trial_ends_at"])
            self.assertIn("sign_in_hash", served,
                          "the seed has no verifier, so odile-firstboot fail-closes")
            self.assertEqual(served["sign_in_hash"], account["password_hash"],
                             "the seed and the account agree byte for byte at signing time")
            self.assertRegex(served["sign_in_hash"], installer.SIGNIN_SCRYPT_RE.pattern)
            self.assertTrue(
                waitlist.verify_password(fixture.BENCH_SIGNIN, served["sign_in_hash"]),
                "the documented bench sign-in opens the seed's verifier")

    def test_a_reprepare_keeps_the_one_account_row(self) -> None:
        """Re-arming a bench token must not duplicate or rotate the account.

        `firstboot-fixture.py prepare --token-file` runs against the directory
        an image already baked, so the account row is there: an unconditional
        INSERT would hit `accounts.slug UNIQUE` and break every rerun.
        """
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is missing")
        seed_module = _load("odile_seed_fixture_account_rearm", ROOT / "seed" / "seed.py")
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / "bench"
            key = pathlib.Path(tmp) / "k.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
            first = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key))
            second = fixture.prepare(directory, self.INSTANCE, self.SLUG, str(key),
                                     first["token"])
            con = seed_module.connect(str(directory / "seed.db"))
            try:
                rows = con.execute(
                    "SELECT slug, password_hash FROM accounts").fetchall()
                config = json.loads((directory / "seed-config.json").read_text(encoding="utf-8"))
                served = seed_module.redeem(con, second["token"], self.INSTANCE, config,
                                            identity=self.certified_identity(directory, key))
            finally:
                con.close()
            self.assertEqual(len(rows), 1, "one account row per slug, never a duplicate")
            self.assertEqual(served["sign_in_hash"], rows[0]["password_hash"],
                             "the rerun keeps the verifier the first prepare wrote")

class FirstbootBenchTests(unittest.TestCase):
    """The harness that reads the unit's one line and the page's answer."""

    def test_the_installed_line_requires_the_page_status(self) -> None:
        self.assertEqual(
            bench.parse_guest_firstboot(
                "…\nodile-firstboot: installed odl-bench (instance x) · first-visit 200 · 3s\n"),
            ("installed", "installed odl-bench (instance x) · first-visit 200 · 3s"))
        self.assertEqual(bench.parse_guest_firstboot("noise\n"), None)

    def test_each_state_parses_and_the_last_line_wins(self) -> None:
        text = ("odile-firstboot: fail-closed: no setup token in the command line\n"
                "odile-firstboot: same\n")
        self.assertEqual(bench.parse_guest_firstboot(text), ("same", "same"))
        self.assertEqual(bench.parse_guest_firstboot("odile-firstboot: fail-closed: seed token used\n"),
                         ("fail-closed", "seed token used"))

    def test_wait_firstboot_matches_only_the_expected_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            serial = pathlib.Path(tmp) / "boot.log"
            serial.write_text("odile-firstboot: same\n")
            self.assertTrue(bench.wait_firstboot(serial, "same", 1)[0])
            self.assertFalse(bench.wait_firstboot(serial, "installed", 0.2)[0])
            self.assertFalse(bench.wait_firstboot(serial, "fail-closed", 0.2)[0])
            serial.write_text("odile-firstboot: installed odl-bench · first-visit 200 · 3s\n")
            self.assertTrue(bench.wait_firstboot(serial, "installed", 1)[0])
            serial.write_text("odile-firstboot: installed odl-bench · first-visit nope\n")
            ok, detail = bench.wait_firstboot(serial, "installed", 0.2)
            self.assertFalse(ok)
            self.assertIn("page", detail)

    def test_the_first_visit_page_check_reads_the_form(self) -> None:
        class Form(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                body = (b"<html><form method=\"post\" action=\"/first-visit\">"
                        b"<label>Set your sign-in</label></form></html>")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Form)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            check = bench.first_visit_page(server.server_address[1], timeout=2)
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(check.ok, check.detail)
        self.assertIn("200", check.detail)

    def test_the_page_check_fails_when_the_page_is_absent(self) -> None:
        class Gone(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gone)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            check = bench.first_visit_page(server.server_address[1], timeout=0.3)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(check.ok)

    def test_the_uki_boot_forwards_the_first_visit_port_only_when_asked(self) -> None:
        captured: dict[str, list[str]] = {}

        def fake_popen(command, **kwargs):  # noqa: ANN001 - subprocess API
            captured["command"] = command
            return mock.MagicMock()

        with mock.patch.object(bench.subprocess, "Popen", side_effect=fake_popen):
            bench.boot_qemu_uki(
                pathlib.Path("/var/tmp/x.raw"), pathlib.Path("/var/tmp/x.efi"), pathlib.Path("/var/tmp/OVMF.fd"),
                pathlib.Path("/var/tmp/boot.log"), pathlib.Path("/var/tmp/bench.log"), 19132, 2048, 2,
            )
        netdev = captured["command"][captured["command"].index("-netdev") + 1]
        self.assertIn("hostfwd=tcp:127.0.0.1:19132-:9130", netdev)
        self.assertNotIn(":8091", netdev)

        with mock.patch.object(bench.subprocess, "Popen", side_effect=fake_popen):
            bench.boot_qemu_uki(
                pathlib.Path("/var/tmp/x.raw"), pathlib.Path("/var/tmp/x.efi"), pathlib.Path("/var/tmp/OVMF.fd"),
                pathlib.Path("/var/tmp/boot.log"), pathlib.Path("/var/tmp/bench.log"), 19132, 2048, 2,
                first_visit_port=19133,
            )
        netdev = captured["command"][captured["command"].index("-netdev") + 1]
        self.assertIn("hostfwd=tcp:127.0.0.1:19133-:8091", netdev)


class FirstbootWaitFirstVisitTests(unittest.TestCase):
    """The boot's readiness probe: the bare `/first-visit`, and the form.

    ODL-925 made the first visit a login, so `wait_first_visit` asks the page
    without a setup token; nothing else in the tree calls it, so this class is
    the only pin on the path it requests. A regression that puts the token back
    in the query (`/first-visit?t=…`) fails the page 404 below and the exact-path
    assertion beside it.
    """

    def _serve(self, handler: type) -> http.server.ThreadingHTTPServer:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_the_probe_asks_the_bare_path_and_passes_on_the_form(self) -> None:
        asked: list[str] = []

        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                asked.append(self.path)
                if self.path == "/health":
                    body = b"ok"
                elif self.path == "/first-visit":
                    body = (b'<html><form method="post" action="/first-visit">'
                            b'<label for="password">Your sign-in</label></form></html>')
                else:
                    body = b""
                self.send_response(200 if body else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = self._serve(Page)
        ok, detail = firstboot.wait_first_visit(server.server_address[1], seconds=2)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "200")
        self.assertIn("/first-visit", asked)
        self.assertEqual([path for path in asked if "?" in path], [])
        self.assertEqual([path for path in asked if path not in ("/health", "/first-visit")], [])

    def test_the_probe_fails_when_the_page_is_absent(self) -> None:
        class Gone(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                body = b"ok" if self.path == "/health" else b""
                self.send_response(200 if body else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = self._serve(Gone)
        ok, detail = firstboot.wait_first_visit(server.server_address[1], seconds=0.3)
        self.assertFalse(ok)
        self.assertIn("status 404", detail)

    def test_the_probe_fails_when_the_service_is_not_healthy(self) -> None:
        class Sick(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format, *args):  # noqa: A002 - stdlib signature
                pass

        server = self._serve(Sick)
        ok, detail = firstboot.wait_first_visit(server.server_address[1], seconds=0.3)
        self.assertFalse(ok)
        self.assertIn("health status 503", detail)


class FirstbootScriptTests(unittest.TestCase):
    """The units and the installer's flags: the image's boot contract."""

    def test_the_firstboot_unit_runs_before_the_tenant_and_speaks_on_the_console(self) -> None:
        unit = (IMAGE / "odile-firstboot.service").read_text(encoding="utf-8")
        self.assertIn("Type=oneshot", unit)
        self.assertIn("RemainAfterExit=yes", unit)
        self.assertIn("Before=odile-agent.service", unit)
        self.assertIn("After=network-online.target", unit)
        self.assertIn("StandardOutput=journal+console", unit)
        self.assertIn("StandardError=journal+console", unit)
        self.assertIn("ExecStart=/usr/bin/python3 /usr/local/lib/odile-image/odile-firstboot.py", unit)
        self.assertIn("ConditionPathExists=/usr/local/lib/odile-image/odile-firstboot.py", unit)

    def test_every_first_visit_placeholder_has_a_substitution(self) -> None:
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        for name in ("odile-first-visit.service", "odile-restore.service",
                     "odile-bench-proxy-firstvisit.service",
                     "odile-bench-proxy-firstvisit.socket"):
            text = (IMAGE / name).read_text(encoding="utf-8")
            for placeholder in sorted(set(re.findall(r"__[A-Z_]+__", text))):
                self.assertIn(f"s|{placeholder}|", installer,
                              f"{name}: {placeholder} has no substitution in install-stack.sh")

    def test_the_manifest_listener_can_traverse_the_release_installers_etc(self) -> None:
        """Round 7: 503 "manifest unavailable" on the finished tenant.

        The release installer sets /etc/odile to 0750 root:odile-manifest; the
        listener runs as a DynamicUser and could not read the pair without the
        group, so /manifest answered 503 while the installer's own check had
        passed. The unit must join the group, and the image must create it
        before the unit starts.
        """
        unit = (IMAGE / "odile-manifest.service").read_text(encoding="utf-8")
        self.assertIn("DynamicUser=yes", unit)
        self.assertIn("SupplementaryGroups=odile-manifest", unit)
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn("getent group odile-manifest", installer)
        self.assertIn("groupadd --system odile-manifest", installer)
        release_installer = (ROOT / "installer" / "odile_install.py").read_text(encoding="utf-8")
        self.assertIn('MANIFEST_GROUP = "odile-manifest"', release_installer)
        self.assertIn("ensure_dir(layout.etc, 0o750, 0, group_id(MANIFEST_GROUP)", release_installer)

    def test_the_manifest_listener_dynamic_user_does_not_collide_with_its_group(self) -> None:
        """ODL-521: a DynamicUser named after the unit cannot join a group of
        that name.

        systemd allocates a transient user *and group* named after the unit.
        Main's meter removal renamed the group this unit joins to
        `odile-manifest`, and the allocation failed on a real boot —
        `Failed to update dynamic user credentials: User or group with
        specified name already exists` — and the first boot stopped before the
        sign-in evidence could be taken. The unit must name a user that is not
        the group it joins.
        """
        unit = (IMAGE / "odile-manifest.service").read_text(encoding="utf-8")
        self.assertIn("DynamicUser=yes", unit)
        group = re.search(r"^SupplementaryGroups=(\S+)$", unit, re.M)
        user = re.search(r"^User=(\S+)$", unit, re.M)
        self.assertIsNotNone(group, "the unit joins no group; /etc/odile is 0750 root:<group>")
        self.assertIsNotNone(user, "DynamicUser names its transient user after the unit")
        self.assertNotEqual(user.group(1), group.group(1),
                            "DynamicUser's transient group would collide with the joined group")

    def test_the_image_names_the_gateway_unit_as_the_release_does(self) -> None:
        """Round 6: two units for one gateway, and a report for the wrong user.

        The release installer writes `odile-agent.service` and runs the
        access report with the wrapper's default user (`odile`). The image used
        `odile-tenant.service` and the account `tenant`: the release's second
        gateway would lose the port, and the report failed on
        /home/odile/.hermes/.env. The image must converge on the release's unit
        name and pin the tenant account in a drop-in the rewrite cannot remove.
        """
        release = (ROOT / "installer" / "odile_install.py").read_text(encoding="utf-8")
        self.assertIn('unit_name="odile-agent"', release)
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn("SERVICE_NAME=odile-agent", installer)
        self.assertIn('"s|__UNIT__|$SERVICE_NAME|g"', installer)
        dropin = (IMAGE / "odile-access-report-user.conf").read_text(encoding="utf-8")
        self.assertIn("Environment=ODILE_ACCESS_USER=tenant", dropin)
        self.assertIn("/etc/systemd/system/odile-access-report.service.d/10-tenant-user.conf",
                      installer)
        image = (IMAGE / "sealed-image.sh").read_text(encoding="utf-8")
        self.assertIn("odile-access-report-user.conf", image)
        self.assertNotIn("SERVICE_NAME=odile-tenant", installer)

    def test_the_first_visit_unit_restarts_the_tenants_own_unit(self) -> None:
        unit = (IMAGE / "odile-first-visit.service").read_text(encoding="utf-8")
        self.assertIn("--state /etc/odile/first-visit.json", unit)
        self.assertIn("--env-file __TENANT_HOME__/.hermes/.env", unit)
        self.assertIn("--reload-command 'systemctl restart __UNIT__'", unit)
        self.assertIn("ReadWritePaths=__TENANT_HOME__ /etc/odile", unit)
        # ODL-1019: the page relays the gateway's session, so the image's own
        # unit names the Webapp's port too — the same __WEBAPP_PORT__ the
        # gateway's unit and config.yaml carry.
        self.assertIn("--webapp-port __WEBAPP_PORT__", unit)
        stack = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn('s|__WEBAPP_PORT__|$WEBAPP_PORT|g" \\\n'
                      "        -e \"s|__UNIT__|$SERVICE_NAME|g\" \\\n"
                      '        "$HERE/odile-first-visit.service"', stack)

    def test_install_stack_names_the_seed_and_token_flags(self) -> None:
        result = subprocess.run(
            ["bash", str(IMAGE / "install-stack.sh"), "--help"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--seed FILE", result.stdout)
        self.assertIn("--first-visit-token TOKEN", result.stdout)
        self.assertIn("--first-visit-port", result.stdout)

    def test_install_stack_refuses_a_token_without_a_seed(self) -> None:
        result = subprocess.run(
            ["bash", str(IMAGE / "install-stack.sh"), "--first-visit-token", "ab" * 32],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--first-visit-token needs --seed", result.stderr)

    def test_sealed_image_dry_run_names_the_first_boot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["bash", str(IMAGE / "sealed-image.sh"), "--dry-run",
                 "--out", str(pathlib.Path(tmp) / "out")],
                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("odile-firstboot.service", result.stdout)
        self.assertIn("odile.token", result.stdout)

    def test_the_production_image_ships_a_discarded_signin(self) -> None:
        """ODL-521: no public password in the published bytes.

        A production build (`sealed-image.sh --production` writes
        /etc/odile/production before install-stack runs) writes a hash of a
        password generated and discarded, with the marker that says so; the
        bench build keeps its documented fixture password, which the QEMU smoke
        signs in with. The first boot of a published image leaves the file
        alone: the placeholder is already unusable and the session secret must
        not move. The release installer's --first-visit write is what replaces
        the hash on every run until the page sets the owner's.
        """
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn("discarded_scrypt_hash", installer)
        self.assertIn("# odile-signin-placeholder: 1", installer)
        self.assertIn("first_visit_signin_set", installer)
        self.assertIn("/etc/odile/first-visit.json", installer)
        self.assertIn("[ -f /etc/odile/production ]", installer)
        self.assertIn("# bench-password-sha256: $password_sha", installer)
        self.assertIn("bench_password_verifies", installer)
        # The Hermes bootstrap leaves its own .env.example copy in place: a
        # published image must replace a file with no scrypt hash, not keep it.
        self.assertIn('[ ! -f "$env_file" ]', installer)
        self.assertIn("PASSWORD_HASH=scrypt[$]", installer)
        # The bench image's old .env header is gone with the usable hash.
        self.assertNotIn("Odile image bench — generated by deploy/image/install-stack.sh",
                         installer)
        # The first boot of a published image must not rewrite the file: the
        # production branch prints `same` for a hash that rejects the fixture.
        production = installer.index("if [ -f /etc/odile/production ]; then")
        bench = installer.index("elif [ -f \"$env_file\" ] && grep -qx")
        branch = installer[production:bench]
        self.assertIn("say same", branch)
        self.assertIn("write_env", branch)
        self.assertLess(branch.index("bench_password_verifies"),
                        branch.index("write_env"),
                        "the hash must be checked before the file is rewritten")

    def test_the_build_removes_every_host_key_and_fails_if_one_survives(self) -> None:
        """ODL-523: debootstrap's host keys must not reach a tenant.

        The build branch (no --seed) removes /etc/ssh/ssh_host_* and then
        asserts none is left, exiting 1 with the named error; the seed branch
        (the first boot) runs ssh-keygen -A for the machine's own. Debian's
        sshd-keygen.service cannot do it on a cloned disk (ConditionFirstBoot=yes
        and the image ships a machine-id), so the image also carries a drop-in
        that clears the condition.
        """
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        # The drop-in: the path, and the cleared condition (not `no`).
        self.assertIn("/etc/systemd/system/sshd-keygen.service.d/10-odile-hostkeys.conf",
                      installer)
        self.assertIn("[Unit]\nConditionFirstBoot=\n", installer)
        self.assertNotIn("ConditionFirstBoot=no", installer)
        # The build branch: remove, then assert, then the named error.
        branch = installer.index('if [ -n "$SEED_FILE" ]; then\n    if [ -f /etc/ssh/ssh_host_ed25519_key ]')
        section = installer[branch:]
        removal = section.index('rm -f "$key"')
        assertion = section.index('compgen -G "/etc/ssh/ssh_host_*_key"')
        named = section.index("install-stack: the image still carries an SSH host private key")
        self.assertLess(removal, assertion, "the removal must come before the assertion")
        self.assertLess(assertion, named, "the assertion must name the failure")
        self.assertIn("exit 1", section[assertion:named + 200])
        # The first boot's half, in the same block.
        self.assertIn("ssh-keygen -A", section[:removal])

    def test_the_first_visit_write_replaces_the_hash_until_the_page_sets_it(self) -> None:
        """The installer half of ODL-521, read where it runs.

        `ensure_env(first_visit=True)` must not take the converged early return
        before `signin_set_at` exists: an image hash that looks valid (a scrypt
        hash of the public fixture) is exactly the exploit. The unit-level
        behaviour is in tests/test_first_visit.py; this binds the shipped
        installer to it.
        """
        installer = (ROOT / "installer" / "odile_install.py").read_text(encoding="utf-8")
        self.assertIn("def first_visit_signin_set(", installer)
        self.assertIn("signin_set_at", installer)
        self.assertIn("first_visit and not signin_set", installer)
        self.assertIn("placeholder until first visit", installer)

    def test_the_first_boot_generates_the_machines_own_secret(self) -> None:
        """ODL-522: the image's session secret never signs a tenant's cookie.

        The build writes a random secret into the image, so every disk built
        from one image shared it. The first boot (`--seed` is in the argv) of a
        published image must replace it with a secret generated on this
        machine, and must leave the file alone once the .env already holds the
        seed's verifier or the owner's own visit recorded the sign-in, so a
        reboot keeps the secret byte for byte. Both halves live in
        install-stack.sh's production branch; the boot behaviour is measured in
        docs/runbooks/image.md §13.
        """
        installer = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn("fresh_secret", installer)
        self.assertIn("first_visit_signin_set", installer)
        production = installer.index("if [ -f /etc/odile/production ]; then")
        bench = installer.index("elif [ -f \"$env_file\" ] && grep -qx")
        branch = installer[production:bench]
        # The first boot is the run that carries --seed; the build has none.
        self.assertIn('[ -n "$SEED_FILE" ]', branch)
        self.assertIn("this machine's own secret", branch)
        # Keep once the sign-in exists: both keep-checks — the .env already
        # carries the seed's verifier, or the owner's own visit recorded the
        # hash — must come before the rewrite, or a reboot would rotate the
        # secret and invalidate every session cookie the owner holds. The stamp
        # is not trusted as the keep signal on its own: release 2026.11.23-5
        # stamped it before the verifier was written (ODL-947).
        opened = branch.index('    elif [ -n "$SEED_SIGNIN" ]; then')
        closed = branch.index("    elif first_visit_signin_set; then", opened)
        seeded = branch[opened:closed]
        self.assertIn('if env_holds_signin "$SEED_SIGNIN"; then', seeded)
        self.assertIn("first_visit_signin_set && first_visit_owner_visited", seeded)
        write = seeded.index("write_env")
        self.assertLess(seeded.index('if env_holds_signin "$SEED_SIGNIN"; then'), write,
                        "the first boot must keep the secret once the verifier is in the .env")
        self.assertLess(seeded.index("first_visit_signin_set && first_visit_owner_visited"),
                        write,
                        "the first boot must keep the secret once the owner has visited")
        # And the rewrite must be a fresh value, never the image's.
        self.assertIn("$(fresh_secret)", branch)
        self.assertIn("$(discarded_scrypt_hash)", branch)

    def test_every_shell_script_parses(self) -> None:
        # The seal script has no .sh suffix (it is installed as a program), so
        # it is named here: a syntax error in it is a first boot that never
        # re-keys.
        scripts = sorted(IMAGE.glob("*.sh")) + [IMAGE / "bb-sealed-provision"]
        for path in scripts:
            result = subprocess.run(["bash", "-n", str(path)],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, f"{path}: {result.stderr}")
        # And under the /bin/sh it declares, which on the image is dash.
        result = subprocess.run(["/bin/sh", "-n", str(IMAGE / "bb-sealed-provision")],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_pin_carries_a_well_formed_seed_channel_when_it_has_one(self) -> None:
        pin = json.loads(PIN.read_text())
        tokens = pin["cmdline"].split()
        token = [t for t in tokens if t.startswith("odile.token=")]
        if not token:
            self.skipTest("the pinned line predates ODL-456; rebuild to add the channel")
        self.assertRegex(token[0][len("odile.token="):], r"^[0-9a-f]{64}$")
        url = [t for t in tokens if t.startswith("odile.seed_url=")]
        self.assertEqual(len(url), 1, pin["cmdline"])
        self.assertRegex(url[0][len("odile.seed_url="):], r"^https?://")


class HookBootstrapHarnessTests(unittest.TestCase):
    """ODL-332: the first boot's bootstrap branch, driven by the hook itself.

    The hook is a shell script in an initramfs; reading its source proves
    nothing. This runs the spike's stub harness (fake mount/cryptsetup/
    snpreport, a fake /dev/sda2) and requires every assertion to pass,
    including the two the strict first run depends on: no blob yet, and a blob
    sealed to another host — both open with the bootstrap key and say so.
    """

    HARNESS = ROOT / "spike" / "sealed-unlock" / "initramfs" / "test-bb-sealed-unlock.sh"

    @unittest.skipUnless(HARNESS.is_file(), SPIKE_MISSING)
    def test_the_hook_opens_with_the_bootstrap_key_and_the_harness_passes(self) -> None:
        # An explicit TMPDIR keeps an inherited value (a worker profile's
        # pruned scratch, say) from reaching the harness at all.
        with tempfile.TemporaryDirectory(prefix="odl-hook-tmpdir-") as tmpdir:
            env = dict(os.environ, TMPDIR=tmpdir)
            result = subprocess.run(["sh", str(self.HARNESS)],
                                    capture_output=True, text=True, timeout=120,
                                    env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("harness: PASS", result.stdout)
        self.assertNotIn("\nnot ok ", "\n" + result.stdout)
        oks = [line for line in result.stdout.splitlines() if line.startswith("ok ")]
        self.assertGreaterEqual(len(oks), 52)
        self.assertIn("bootstrap_no_blob_state - state is opened-bootstrap", result.stdout)
        self.assertIn("bootstrap_unseal_state - state is opened-bootstrap", result.stdout)

    @unittest.skipUnless(HARNESS.is_file(), SPIKE_MISSING)
    def test_an_unusable_tmpdir_fails_closed_before_writing_any_stub(self) -> None:
        """A bad inherited TMPDIR must not turn the stub root into /bin.

        Measured 2026-12-01: `mktemp -d` failed, WORK was empty, STUBS became
        /bin, and the harness replaced the host's /usr/bin/mount and
        /usr/bin/umount and left stub modprobe/cryptsetup/snpreport there. The
        harness now refuses before its first write. Run it as `nobody` so the
        test proves that guard and would still leave the host's binaries alone
        if the guard ever regressed.
        """
        if os.geteuid() != 0 or not shutil.which("setpriv"):
            self.skipTest("needs root and setpriv to run the harness unprivileged")
        binaries = ("mount", "umount", "modprobe", "cryptsetup", "snpreport")
        before = {name: self.binary_fingerprint(name) for name in binaries}
        with tempfile.TemporaryDirectory(prefix="odl-hook-badtmp-", dir="/tmp") as tmpdir:
            os.chmod(tmpdir, 0o755)
            for name in ("test-bb-sealed-unlock.sh", "bb-sealed-unlock"):
                target = os.path.join(tmpdir, name)
                shutil.copy2(self.HARNESS.with_name(name), target)
                os.chmod(target, 0o755)
            missing = os.path.join(tmpdir, "missing")
            result = subprocess.run(
                ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups",
                 "--", "env", f"TMPDIR={missing}", "sh",
                 os.path.join(tmpdir, "test-bb-sealed-unlock.sh")],
                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 1, (result.stdout + result.stderr)[-2000:])
        self.assertIn("no temp dir", result.stderr)
        self.assertNotIn("ok prereqs", result.stdout,
                         "the harness started its run instead of failing closed")
        self.assertEqual(before, {name: self.binary_fingerprint(name) for name in binaries})

    @staticmethod
    def binary_fingerprint(name: str) -> tuple:
        path = pathlib.Path("/usr/bin") / name
        if not path.exists():
            return ("absent",)
        info = path.stat()
        return (info.st_size, stat.S_IMODE(info.st_mode),
                hashlib.sha256(path.read_bytes()).hexdigest())


class ProductionImageTests(unittest.TestCase):
    """ODL-332: the tenant image and its first-boot seal are wired together."""

    def dry_run(self, *extra: str) -> str:
        result = subprocess.run(
            ["bash", str(IMAGE / "sealed-image.sh"), "--dry-run", *extra],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_production_plan_names_the_bootstrap_key_and_the_seal_unit(self) -> None:
        output = self.dry_run("--production")
        self.assertIn("first-boot bootstrap key /odile/luks-bootstrap.key", output)
        self.assertIn("odile-seal-provision.service", output)
        self.assertIn("resolver: 1.1.1.1 9.9.9.9", output)
        self.assertNotIn("luks-bootstrap.key", self.dry_run(), "the bench must not write it")
        # ODL-454 follow-up: the bench rehearsal writes the same bootstrap key,
        # ships no blob, and runs the seal unit with the stand-in, so the first
        # boot's re-key is exercised without an AMD PSP.
        rehearsal = self.dry_run("--first-boot-seal")
        self.assertIn("bootstrap key /odile/luks-bootstrap.key and no blob", rehearsal)
        self.assertIn("bench stand-in as its snpreport", rehearsal)
        both = subprocess.run(
            ["bash", str(IMAGE / "sealed-image.sh"), "--dry-run", "--production",
             "--first-boot-seal"],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(both.returncode, 2, both.stdout + both.stderr)
        self.assertIn("mutually exclusive", both.stderr)

    def test_the_seal_unit_runs_before_the_first_boot_and_needs_servurys_binary(self) -> None:
        text = (IMAGE / "odile-seal-provision.service").read_text()
        self.assertIn("Before=odile-firstboot.service", text)
        self.assertIn("ConditionPathExists=/usr/local/lib/odile-image/snpreport", text)
        self.assertIn("ExecStart=/usr/local/lib/odile-image/bb-sealed-provision", text)
        self.assertIn("EXISTING_KEY_FILE=/run/bb/boot/odile/luks-bootstrap.key", text)
        # The first boot re-encrypts 7.3 GiB; the 90 s default would SIGTERM it
        # mid-re-key and the disk would never be re-keyed.
        self.assertIn("TimeoutStartSec=infinity", text)

    def test_the_image_carries_udev_because_the_rekey_needs_it(self) -> None:
        """Without systemd-udevd the online re-key blocks in libdevmapper's wait.

        debootstrap's minbase leaves udev out. The first boot's `cryptsetup
        reencrypt` then never gets its dm completion event (measured on the
        ODL-454 follow-up bench: the unit sat in finalize while the guest was
        idle), and /dev/ttyS0 never becomes a device unit, so the console has
        no getty and there is no drill shell. The package list is the fix, so
        the list is what this test reads.
        """
        text = (IMAGE / "sealed-image.sh").read_text()
        include = next(line for line in text.splitlines() if line.startswith("INCLUDE="))
        self.assertIn("udev", include.split("=", 1)[1].split(","))

    def test_the_provision_script_commits_only_after_the_rekey_is_proved(self) -> None:
        text = (IMAGE / "bb-sealed-provision").read_text()
        command = "cryptsetup --batch-mode reencrypt --progress-frequency 30"
        self.assertIn(command, text)
        self.assertIn('--key-file "$KEY" --key-slot "$NEW_SLOT" "$ROOT_PART"', text)
        block = text[text.index(command):text.index("the volume re-key did not complete")]
        self.assertNotIn("--keep-key", block, "the volume key must be regenerated, not kept")
        self.assertLess(text.index(command), text.index("COMMITTED=1"))
        self.assertLess(text.index("MK_BEFORE"), text.index("COMMITTED=1"))
        self.assertIn('shred -u "$BOOT_MNT$SEAL_DIR/luks-bootstrap.key"', text)
        # The shred lives in finalize(); every success path calls it after the
        # re-key is proved -- the end of a first run, and the `already
        # provisioned` path that finishes a run killed after the commit.
        committed = text.index("COMMITTED=1")
        self.assertLess(committed, text.index("\nfinalize\n", committed))
        self.assertLess(text.index("already provisioned"),
                        text.index("finalize", text.index("already provisioned")))
        self.assertIn('"bootstrap_removed":%s', text)

    def test_the_bootstrap_key_is_written_before_the_volume_key_is_shredded(self) -> None:
        text = (IMAGE / "sealed-image.sh").read_text()
        self.assertLess(
            text.index('install -m 0600 "$VOLKEY" "$BOOT_MNT/odile/luks-bootstrap.key"'),
            text.rindex('shred -u "$VOLKEY"'),
        )

    def test_the_initrd_build_pins_servurys_release_snpreport(self) -> None:
        text = (IMAGE / "sealed-initrd.sh").read_text()
        self.assertIn("1e2a6c0782bebf471a6973a2bf1f0eee5fac86005a5ee56c5b8939ef40cacc77", text)
        self.assertIn("--snpreport", text)
        self.assertIn("is not Servury's release binary", text)

    def test_the_production_image_runs_the_release_installer_after_the_page(self) -> None:
        unit = (IMAGE / "odile-release-setup.service").read_text()
        self.assertIn("After=odile-firstboot.service", unit)
        self.assertIn("ConditionPathExists=/etc/odile/production", unit)
        self.assertIn("ConditionPathExists=/usr/local/bin/odile-install.sh", unit)
        script = (IMAGE / "odile-release-setup.sh").read_text()
        self.assertIn("--first-visit --first-visit-token", script)
        # Round 5: the seed loader reads kit["setup_token"], which only --token
        # sets; without it the installer exits 1 after the boot check passes.
        self.assertIn('--token "$TOKEN"', script)
        self.assertIn("the recovery kit has no 64-hex setup token", script)
        # t_d95b8c13 + ODL-340 follow-up: the public name is an override whose
        # next source is the measured odile.public_url= token and whose last
        # is the slug's production name, so a moved machine keeps its name and
        # a second environment needs no drop-in; the seed endpoint rides
        # through so the installer's site and heartbeat come from the one
        # environment that issued the seed.
        self.assertIn('PUBLIC_URL=${ODILE_RELEASE_PUBLIC_URL:-${PUBLIC_TOKEN:-https://$HOST.odile.fyi}}', script)
        self.assertIn('odile.public_url=*) PUBLIC_TOKEN=', script)
        self.assertIn('odile.seed_url=*) SEED_URL=', script)
        self.assertIn('--seed-url "$SEED_URL"', script)
        self.assertIn('--public-url "$PUBLIC_URL"', script)
        self.assertNotIn("--i-have-copied-it", script,
                         "v3.13 retires the copied-it gate with the file")
        self.assertIn("--user tenant --port 9130", script)
        self.assertLess(script.index("--instance-id"), script.index("--slug"))
        image = (IMAGE / "sealed-image.sh").read_text()
        self.assertIn("odile-release-setup.service", image)
        self.assertIn("systemctl enable odile-release-setup.service", image)


class SerialConsoleTests(unittest.TestCase):
    """ODL-914: the tenant console ends at a login: prompt; the bench keeps its shell.

    The Servury panel's "interactive console" is a shell on the machine's
    serial port, so an autologin in a production image hands the panel holder
    a root-capable session with no user credential — against
    docs/MVP-V0.1.md §6.8 ("console only, can watch"). The bench image is the
    drill bench and keeps the automatic login; the production image must not
    install the drop-in, while still enabling the getty that asks for one.
    """

    def dry_run(self, script: str, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(IMAGE / script), "--dry-run", *extra],
            capture_output=True, text=True, timeout=120)

    def test_a_production_build_plans_a_login_prompt_and_no_autologin(self) -> None:
        result = self.dry_run("sealed-image.sh", "--production")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("serial console: ttyS0 login: prompt (production: no autologin)",
                      result.stdout)
        self.assertNotIn("autologin tenant", result.stdout,
                         "a production image must not plan the drill shell")

    def test_the_sealed_bench_image_keeps_the_drill_shell(self) -> None:
        result = self.dry_run("sealed-image.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("serial console: ttyS0 autologin tenant (bench drill shell)",
                      result.stdout)
        # The bench rehearsal of a first boot is still a bench image.
        rehearsal = self.dry_run("sealed-image.sh", "--first-boot-seal")
        self.assertEqual(rehearsal.returncode, 0, rehearsal.stderr)
        self.assertIn("serial console: ttyS0 autologin tenant (bench drill shell)",
                      rehearsal.stdout)

    def test_a_production_disk_writes_the_drop_in_only_behind_the_production_guard(self) -> None:
        """The autologin file is written in the non-production branch only."""
        text = (IMAGE / "sealed-image.sh").read_text(encoding="utf-8")
        guard = text.index('if [ "$PRODUCTION" != 1 ]; then')
        drop_in = text.index("serial-getty@ttyS0.service.d/autologin.conf")
        agetty = text.index("--autologin tenant")
        self.assertLess(guard, drop_in, "the drop-in write must sit inside the guard")
        self.assertLess(drop_in, agetty, "the agetty line follows its own file")
        bench_branch_end = text.index("mount --bind /proc", drop_in)
        self.assertLess(agetty, bench_branch_end)
        # ... and the getty itself is enabled for both images, so a production
        # console still ends at `login:` rather than nowhere.
        enable = text.index("for unit in systemd-networkd.service")
        self.assertIn("serial-getty@ttyS0.service", text[enable:enable + 400])

    def test_the_bench_disk_builder_keeps_its_autologin(self) -> None:
        result = self.dry_run("mkdisk.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("serial console: ttyS0 autologin tenant (bench drill shell)",
                      result.stdout)

    def test_the_bench_disk_builder_has_no_tenant_mode_to_leak_the_autologin_into(self) -> None:
        result = self.dry_run("mkdisk.sh", "--production")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("unknown argument: --production", result.stderr)


# ODL-357: a loop device is owned through a per-device flock, held from the
# attach to the detach. `losetup -f --show` picks a number but reserves
# nothing (the kernel hands the next caller a different number, yet any process
# may still `losetup -d <path>`), so two suites on one box could detach or
# reattach each other's devices. The lock file lives on the host, not in the
# checkout, because the suites share /dev. `ODILE_LOOP_LOCK_DIR` and
# `ODILE_LOOP_CLAIM_WAIT` let a test point the claim at its own directory or
# shorten the wait; the defaults are the ones the gate runs.
LOOP_LOCK_DIR = pathlib.Path(os.environ.get("ODILE_LOOP_LOCK_DIR", "/var/lock"))
LOOP_CLAIM_WAIT = float(os.environ.get("ODILE_LOOP_CLAIM_WAIT", "900"))


class FirstBootReKeyTests(unittest.TestCase):
    """ODL-454 follow-up: the first boot must replace the *volume* key.

    A keyslot dance (`luksAddKey` + `luksKillSlot`) leaves the LUKS master key
    alone, and the published image carries that master key inside its own
    keyslot -- so the image, plus the bootstrap key it publishes, opens the
    live disk. These tests run the real script against a real LUKS2 volume and
    assert what the holder of the image can do afterwards: the build key must
    not open the volume, the volume key must be different, and the guest's
    sealed key must open it with the filesystem intact.

    The fixture's build keyslot uses PBKDF2 so the gate does not spend a
    minute per test in Argon2id; the behaviour under test is the volume key,
    which no PBKDF touches.

    Every mapping carries this run's tag -- the pid plus four random bytes --
    because two `make check` runs share one /dev/mapper. A fixed name made the
    second gate red with exit 32 ("device or resource busy") on either the
    `luksOpen` or the `mount`; the tag, the `mapped()` context and the
    dead-owner sweep below are what make the class concurrent-safe.

    A mapping is not free to close while something it backs is mounted, so the
    class also tracks every mount point it creates: the SIGTERM/SIGINT handler
    unmounts before it closes, and the dead-owner sweep unmounts a killed
    run's mounts by their device source before closing its mapping. Without
    that, a run killed between `mount` and `umount` left both behind and no
    later run could recover the mapping (its opener count never fell).

    The loops get the same treatment (ODL-357). `losetup -f --show` allocates
    a device but leaves no owner: the ODL-353 merge gate failed with
    `Cannot use device /dev/loop4 which is in use (already mapped or mounted)`
    while a sibling suite's cryptsetup held the same device, and a SIGTERMed
    run left its loops attached because `addCleanup` never ran. Each claim now
    takes an exclusive flock on the device's lock file and keeps the fd for the
    life of the test; a sibling skips a claimed device instead of sharing it,
    and the class detaches what it owns on every path -- including the signal
    handler -- with a dead-owner sweep for a run that could not.
    """

    VOLUME = 64 << 20
    REKEY_VOLUME = 2 << 30
    BOOT = 32 << 20
    SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    CRYPT = "cryptsetup"
    RUN_TAG = ""
    _open: set[str] = set()
    _mounts: dict[str, str] = {}
    _loops: dict[str, tuple[int, str]] = {}
    _seq = 0
    _handlers: dict = {}

    @staticmethod
    def tool_env() -> dict:
        env = dict(os.environ)
        env["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin:" + env.get("PATH", "")
        return env

    @classmethod
    def setUpClass(cls) -> None:
        for tool in ("cryptsetup", "losetup", "mkfs.ext4", "dmsetup", "gcc", "mount", "umount"):
            if not shutil.which(tool):
                raise unittest.SkipTest(f"{tool} is missing")
        if os.geteuid() != 0:
            raise unittest.SkipTest("LUKS, loop devices and mount need root")
        cls.CRYPT = shutil.which("cryptsetup") or "cryptsetup"
        cls.RUN_TAG = f"{os.getpid()}-{os.urandom(4).hex()}"
        cls._open = set()
        cls._mounts = {}
        cls._loops = {}
        cls._seq = 0
        cls._install_signal_cleanup()
        # A killed older run must not make this one fail: close what its dead
        # pid left, and never touch a mapping or loop a live pid owns.
        cls.close_stale_mappers()
        cls.close_stale_loops()
        cls.tmp = tempfile.TemporaryDirectory(prefix=f"odile-rekey-{os.getpid()}-")
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.bin = cls.dir / "snpreport-standin"
        subprocess.run(
            ["gcc", "-O2", "-static", "-s", "-o", str(cls.bin), str(SOURCE)],
            check=True, timeout=120,
        )
        cls.cmdline = cls.dir / "cmdline"
        cls.cmdline.write_text("root=/dev/mapper/root_crypt ro seal_id=rekey-test bb.iid=1\n")
        cls.standin = cls.dir / "snpreport"
        cls.standin.write_text(
            "#!/bin/sh\nexec %s \"$@\" --cmdline-file %s\n" % (cls.bin, cls.cmdline))
        cls.standin.chmod(0o755)

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.close_all()
            cls.close_stale_mappers()
            cls.close_stale_loops()
        finally:
            cls._restore_signal_cleanup()
            cls.tmp.cleanup()

    # -- mapping bookkeeping ----------------------------------------------

    @classmethod
    def _install_signal_cleanup(cls) -> None:
        """Close the mappings before SIGINT/SIGTERM ends the process.

        unittest runs `addCleanup` for an exception but not for the
        KeyboardInterrupt a Ctrl-C raises, and SIGTERM runs nothing at all.
        Both left a mapping behind; this turns the signal into a clean close
        and then re-raises it with the default action, so the exit status is
        still the signal's.
        """
        if threading.current_thread() is not threading.main_thread():
            return
        cls._handlers = {sig: signal.getsignal(sig) for sig in cls.SIGNALS}
        for sig in cls.SIGNALS:
            signal.signal(sig, cls._signal_cleanup)

    @classmethod
    def _restore_signal_cleanup(cls) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        for sig, previous in cls._handlers.items():
            signal.signal(sig, previous)
        cls._handlers = {}

    @classmethod
    def _signal_cleanup(cls, signum: int, frame: object) -> None:
        try:
            cls.close_all()
        finally:
            signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)

    @classmethod
    def close_all(cls) -> None:
        """Unmount what this run mounted, close what it opened, detach its loops."""
        for point in sorted(cls._mounts, key=len, reverse=True):
            cls._umount(point)
        for name in sorted(cls._open):
            cls._close(name)
        for device in sorted(cls._loops, key=cls._loop_number):
            cls._release_loop(device)

    @classmethod
    def _umount(cls, point: str, retries: int = 20) -> bool:
        """Unmount `point`; True when it is no longer mounted.

        Safe in a signal handler: it never asserts. A plain unmount is tried
        first, then a lazy one, so the block device is released even when a
        file or a process still pins the mount -- otherwise `cryptsetup close`
        retries against a busy device and the run leaves both behind.
        """
        cls._mounts.pop(point, None)
        for _ in range(retries):
            if not os.path.ismount(point):
                return True
            try:
                result = subprocess.run(["umount", point], capture_output=True, text=True,
                                        timeout=60, env=cls.tool_env())
            except (OSError, subprocess.SubprocessError):
                return False
            if result.returncode == 0 or not os.path.ismount(point):
                return True
            time.sleep(0.1)
        try:
            subprocess.run(["umount", "-l", point], capture_output=True, text=True,
                           timeout=60, env=cls.tool_env())
        except (OSError, subprocess.SubprocessError):
            return False
        return not os.path.ismount(point)

    @staticmethod
    def _unescaped(field: str) -> str:
        """A mountinfo field with its octal escapes decoded."""
        for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
            field = field.replace(code, char)
        return field

    @classmethod
    def _sourced_mounts(cls, target: str) -> list[str]:
        """Every mount point whose device source resolves to `target`.

        `mount` records the path it was given, so a mapper opened as
        `/dev/mapper/<name>` can appear as that path or as its `/dev/dm-N`
        node, and a loop as `/dev/loopN`; both resolve to the same realpath.
        """
        points = []
        try:
            wanted = os.path.realpath(target)
        except OSError:
            wanted = target
        try:
            rows = pathlib.Path("/proc/self/mountinfo").read_text().splitlines()
        except OSError:
            return points
        for row in rows:
            fields = row.split(" ")
            try:
                separator = fields.index("-")
            except ValueError:
                continue
            if len(fields) < max(6, separator + 3):
                continue
            source = cls._unescaped(fields[separator + 2])
            try:
                same = source == target or os.path.realpath(source) == wanted
            except OSError:
                same = source == target
            if same:
                points.append(cls._unescaped(fields[4]))
        return points

    @classmethod
    def _mounts_for(cls, name: str) -> list[str]:
        """Every mount point sourced from the mapping `name`."""
        return sorted(set(cls._sourced_mounts(f"/dev/mapper/{name}"))
                      | set(cls._sourced_mounts(name)))

    @classmethod
    def _close(cls, name: str) -> bool:
        """Close one mapping; True when it is no longer active.

        A mapping can still be mounted when the signal path or a stale-run
        sweep reaches it -- a test killed between `mount` and `umount`. The
        mount keeps the device busy, so unmount it first, by source, which
        also catches a mount this run did not create; then ask the mapper
        until it answers "not active" rather than trusting one exit code (the
        same race sealed-image.sh retries).
        """
        cls._open.discard(name)
        for point in cls._mounts_for(name):
            cls._umount(point)
        for _ in range(20):
            status = subprocess.run([cls.CRYPT, "status", name], capture_output=True,
                                    text=True, timeout=60, env=cls.tool_env())
            if status.returncode != 0:
                return True
            subprocess.run([cls.CRYPT, "close", name], capture_output=True, text=True,
                           timeout=120, env=cls.tool_env())
            time.sleep(0.1)
        return subprocess.run([cls.CRYPT, "status", name], capture_output=True, text=True,
                              timeout=60, env=cls.tool_env()).returncode != 0

    @classmethod
    def _mappings(cls) -> list[tuple[str, int]]:
        """Every device-mapper name and its opener count, or [] without dm."""
        result = subprocess.run([shutil.which("dmsetup") or "dmsetup", "info", "-c",
                                 "--noheadings", "-o", "name,open"],
                                capture_output=True, text=True, timeout=60,
                                env=cls.tool_env())
        if result.returncode != 0:
            return []
        rows = []
        for line in result.stdout.splitlines():
            # `dmsetup info -c` separates the columns with ':'.
            name, _, openers = line.rpartition(":")
            if name and openers.strip().isdigit():
                rows.append((name, int(openers)))
        return rows

    @staticmethod
    def _owner_pid(name: str) -> int | None:
        """The pid a name was created by, when the name carries one."""
        parts = name.split("-")
        if name.startswith("odile-sealed-") and parts[-1].isdigit():
            return int(parts[-1])
        # odile-rekey-<purpose>-<pid>-<rand>-<n>; the purpose may carry dashes.
        if name.startswith("odile-rekey-") and len(parts) >= 5 and parts[-3].isdigit():
            return int(parts[-3])
        return None

    @staticmethod
    def _alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    @classmethod
    def close_stale_mappers(cls, dead: set[int] | None = None) -> None:
        """Close what a killed run left; never what a live run owns.

        `odile-sealed-<pid>` is the image build's mapper and
        `odile-rekey-<purpose>-<pid>-...` is this class's. A live pid is a
        concurrent gate, so its mapping is left alone. A dead pid's mapping is
        recovered even when it still has an opener -- a mount that outlived
        the process, which is exactly what SIGKILL leaves -- because `_close`
        unmounts every mountinfo entry sourced from that mapping first. The
        old sweep skipped `openers>0` and so never recovered one: the mount
        kept the count up and every later run inherited the mapping.

        `dead` names pids the caller has proven dead. A test that fabricates an
        orphan names it after its own pid and passes that pid here: a sibling
        suite declares only its own pid, which is alive to this one, so the two
        cannot sweep each other's fixture. Never key a synthetic name on
        `os.getppid()` -- two suites started by one parent share it, so both
        declare it dead and each sweep closes the other's fixture (ODL-357
        round 2: measured one red on a same-parent pair, both green apart).

        A name without a pid is the old fixed form (`odile-rekey`,
        `odile-rekey-check`): a run still on that code may hold it with zero
        openers for the instant between `luksOpen` and `mount`, so it is never
        swept. Those names cannot collide with the per-run names anyway.
        """
        declared = dead or set()
        for name, _openers in cls._mappings():
            if name in cls._open or not name.startswith(("odile-rekey-", "odile-sealed-")):
                continue
            owner = cls._owner_pid(name)
            if owner is None or (owner not in declared and cls._alive(owner)):
                continue
            cls._close(name)

    # -- loop ownership (ODL-357) ------------------------------------------

    @staticmethod
    def _loop_number(device: str) -> int:
        suffix = pathlib.Path(device).name.removeprefix("loop")
        return int(suffix) if suffix.isdigit() else 1 << 30

    @classmethod
    def _loop_devices(cls) -> list[str]:
        """Every loop device the kernel exposes, in numeric order."""
        found = []
        for entry in pathlib.Path("/sys/block").glob("loop*"):
            suffix = entry.name[len("loop"):]
            if suffix.isdigit() and pathlib.Path("/dev", entry.name).exists():
                found.append((int(suffix), f"/dev/{entry.name}"))
        return [device for _number, device in sorted(found)]

    @staticmethod
    def _loop_backing(device: str) -> str:
        """The file `device` is attached to, from sysfs; "" when unbound."""
        try:
            return pathlib.Path(
                f"/sys/block/{pathlib.Path(device).name}/loop/backing_file").read_text().strip()
        except OSError:
            return ""

    @classmethod
    def _loop_lock(cls, device: str) -> int | None:
        """The device's exclusive host lock, or None when a suite holds it.

        The lock is keyed by device, not by run: two suites share /dev, and a
        device is only claimed by a process that can prove it holds the token.
        The kernel releases the flock when the holder dies, so a corpse never
        blocks recovery -- only its still-attached device has to be swept.
        """
        path = LOOP_LOCK_DIR / f"odile-loop-{pathlib.Path(device).name}.lock"
        try:
            fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
        except OSError:
            return None
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return None
        return fd

    @staticmethod
    def _drop_loop_lock(fd: int) -> None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    @classmethod
    def _detach(cls, device: str, backing: str = "", retries: int = 50) -> bool:
        """Detach `device`, unmounting its mounts first; True when it is ours no more.

        A fresh loop device is held open by udev for a moment after it
        appears, so `losetup -d` can return 0 while sysfs still names the
        backing file; the retry is what makes "detached" a fact rather than a
        hope. The lock is the caller's, so a sibling cannot claim the device
        between the retries. When `backing` is given and sysfs names a
        different file, another allocator has already taken the number -- the
        device is not ours to detach, and taking it would be the cross-run
        detach this card removes.
        """
        expected = os.path.realpath(backing) if backing else ""
        for point in cls._sourced_mounts(device):
            cls._umount(point)
        for _ in range(retries):
            current = cls._loop_backing(device)
            if current == "":
                return True
            if expected:
                try:
                    now = os.path.realpath(current.removesuffix(" (deleted)"))
                except OSError:
                    now = current
                if now != expected:
                    return True
            subprocess.run(["losetup", "-d", device], capture_output=True,
                           text=True, timeout=60, env=cls.tool_env())
            if cls._loop_backing(device) == "":
                return True
            time.sleep(0.1)
        return cls._loop_backing(device) == ""

    @classmethod
    def _release_loop(cls, device: str) -> None:
        """Detach the loop this run claimed, then release its lock.

        Safe in a signal handler: best effort, no assertion. The lock is held
        until the device is detached, so a sibling cannot claim it mid-detach;
        the unmount comes first because a mounted loop is not free to detach.

        No entry means this run no longer owns the device, and the call is a
        no-op: `claim_loop` leaves an `addCleanup`, and a test that releases
        explicitly leaves that cleanup to run again. Detaching then -- with no
        lock and an empty backing, which skips `_detach`'s ownership test --
        would tear down whatever run had claimed the number since (ODL-357
        round 2: measured detaching a device another process had flocked and
        attached).
        """
        entry = cls._loops.get(device)
        if entry is None:
            return
        fd, backing = entry
        try:
            cls._detach(device, backing)
        finally:
            cls._loops.pop(device, None)
            cls._drop_loop_lock(fd)

    def live_pid(self) -> int:
        """A pid that stays alive for this test, standing in for a sibling run.

        A fabricated orphan has to name a pid that no other suite declares
        dead. `os.getppid()` is the wrong choice: two `unittest` processes
        started by one parent share it, so both suites declare it dead and each
        sweep closes the other's fixture (ODL-357 round 2, measured red on a
        same-parent pair). A spawned sleeper's pid is neither this run's nor
        the parent's, and it is alive, so every sweep skips it.
        """
        proc = subprocess.Popen(["/usr/bin/python3", "-c", "import time; time.sleep(300)"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self._stop_pid, proc)
        return proc.pid

    @staticmethod
    def _stop_pid(proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=60)

    def release_loop(self, device: str) -> None:
        """Give one claimed loop back; idempotent, for addCleanup and tests."""
        type(self)._release_loop(device)

    def claim_loop(self, backing: pathlib.Path) -> str:
        """Attach `backing` to a loop this class owns for the test's life.

        The per-device flock is the ownership token: a sibling suite skips a
        claimed device, and `losetup -d <path>` is only ever run by the owner.
        The signals are blocked across the attach and the bookkeeping, so a
        SIGTERM delivered in that window is handled after the device is in
        `_loops` and the handler detaches it rather than leaking it.
        """
        cls = type(self)
        deadline = time.monotonic() + LOOP_CLAIM_WAIT
        reason = "no loop device is present"
        while time.monotonic() < deadline:
            for device in cls._loop_devices():
                if device in cls._loops:
                    continue
                lock = cls._loop_lock(device)
                if lock is None:
                    continue  # a live suite owns this device
                if cls._loop_backing(device):
                    cls._drop_loop_lock(lock)  # bound, but nobody claims it
                    continue
                previous = signal.pthread_sigmask(signal.SIG_BLOCK, cls.SIGNALS)
                try:
                    result = subprocess.run(
                        ["losetup", device, str(backing)], capture_output=True,
                        text=True, timeout=60, env=self.env())
                    if result.returncode != 0:
                        reason = result.stderr.strip() or result.stdout.strip()
                        cls._drop_loop_lock(lock)
                        continue
                    attached = cls._loop_backing(device)
                    if os.path.realpath(attached) != os.path.realpath(str(backing)):
                        # The kernel reports the path it was given; a mismatch
                        # is this attach gone wrong, so put it back.
                        subprocess.run(["losetup", "-d", device], capture_output=True,
                                       text=True, timeout=60, env=self.env())
                        cls._drop_loop_lock(lock)
                        reason = f"{device} reported {attached!r} after the attach"
                        continue
                    cls._loops[device] = (lock, str(backing))
                    self.addCleanup(self.release_loop, device)
                    return device
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, previous)
            time.sleep(0.05)
        raise RuntimeError(f"no loop device after {LOOP_CLAIM_WAIT:.0f}s: {reason}")

    @staticmethod
    def _backing_pid(backing: str) -> int | None:
        """The pid in a temp-dir path: odile-rekey-<pid>-<rand>/...

        The class temp dir and a fixture's directory both carry the prefix,
        and the child driver nests one in the other, so the owner is the
        innermost (last) component, not the first.
        """
        found = re.findall(r"(?:^|/)odile-rekey-(\d+)-", backing)
        return int(found[-1]) if found else None

    @classmethod
    def close_stale_loops(cls, dead: set[int] | None = None) -> None:
        """Detach loops a killed run left attached; never a live run's.

        A run's temp dir is named `odile-rekey-<pid>-<rand>`, so a loop's
        backing path names its owner. The device's flock is taken before
        anything is touched: a sibling on this code holds it for the life of
        its fixture, so its loops are skipped even while this sweep runs. A
        loop whose path carries no pid is an old-code run's and is left alone,
        as the mapper sweep leaves the legacy fixed names.

        A fabricated orphan names this run's own pid and the sweep is told it
        is dead; its live counterpart names a spawned sleeper (see `live_pid`).
        Never `os.getppid()`: two suites started by one parent share it.
        """
        declared = dead or set()
        for device in cls._loop_devices():
            if device in cls._loops:
                continue
            backing = cls._loop_backing(device)
            if not backing or "/odile-rekey-" not in backing:
                continue
            owner = cls._backing_pid(backing)
            if owner is None or (owner not in declared and cls._alive(owner)):
                continue
            lock = cls._loop_lock(device)
            if lock is None:
                continue
            try:
                if cls._loop_backing(device) != backing:
                    continue
                cls._detach(device, backing)
            finally:
                cls._drop_loop_lock(lock)

    def mapper_name(self, purpose: str) -> str:
        """A name no other run, test or retry on this box can be holding."""
        type(self)._seq += 1
        return f"odile-rekey-{purpose}-{type(self).RUN_TAG}-{type(self)._seq}"

    def open_mapper(self, device: str, key: pathlib.Path, purpose: str) -> tuple[str, str]:
        """Open `device` under a per-run name and promise to close it.

        The cleanup is registered before the assertion: a `luksOpen` that
        fails halfway can still have created the mapping, and a test that
        only closes on its happy path is how the next run inherits a busy
        device.
        """
        name = self.mapper_name(purpose)
        result = self.crypt("--key-file", str(key), "luksOpen", device, name)
        type(self)._open.add(name)
        self.addCleanup(self.close_mapper, name)
        self.assertEqual(result.returncode, 0, result.stderr)
        return name, f"/dev/mapper/{name}"

    def close_mapper(self, name: str) -> None:
        type(self)._close(name)

    @contextlib.contextmanager
    def mapped(self, device: str, key: pathlib.Path, purpose: str):
        """`luksOpen` -> body -> `cryptsetup close`, on every path."""
        name, path = self.open_mapper(device, key, purpose)
        try:
            yield name, path
        finally:
            self.close_mapper(name)

    def mount(self, device: str, point: pathlib.Path, *options: str) -> None:
        """Mount `device` and remember the point for the signal path.

        Registered before the call: a SIGTERM delivered while `mount` is in
        flight runs this class's handler as soon as the subprocess returns,
        and by then the mount exists. A failed mount unregisters itself.
        """
        where = str(point)
        type(self)._mounts[where] = device
        result = subprocess.run(["mount", *options, str(device), where],
                                capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            type(self)._mounts.pop(where, None)
        self.assertEqual(result.returncode, 0, result.stderr)

    def umount(self, point: pathlib.Path, *, check: bool = True) -> None:
        """Unmount `point` and forget it; `check=False` for "may be absent"."""
        where = str(point)
        type(self)._mounts.pop(where, None)
        result = subprocess.run(["umount", where], capture_output=True, text=True, timeout=60)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)

    # -- fixture -----------------------------------------------------------

    def env(self) -> dict:
        return self.tool_env()

    def crypt(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["cryptsetup", *args], capture_output=True, text=True,
                              timeout=600, env=self.env())

    def fixture(self, volume: int = 0) -> dict:
        """A disk shaped like the published image's: a LUKS2 root whose only
        key is the build key, and a boot partition that carries that key as
        /odile/luks-bootstrap.key and no blob (the tenant's first-boot state).
        """
        volume = volume or self.VOLUME
        base = pathlib.Path(tempfile.mkdtemp(dir=self.dir))
        fx: dict = {"base": base, "root": base / "root.img", "boot": base / "boot.img",
                    "build": base / "build.key", "mnt": base / "boot.mnt",
                    "work": base / "work", "state": base / "seal.json",
                    "marker": base / "marker.sha"}
        with open(fx["root"], "wb") as handle:
            handle.truncate(volume)
        with open(fx["boot"], "wb") as handle:
            handle.truncate(self.BOOT)
        subprocess.run(["mkfs.ext4", "-q", "-F", str(fx["boot"])], check=True,
                       timeout=120, capture_output=True)
        fx["build"].write_bytes(os.urandom(64))
        fx["build"].chmod(0o600)
        made = self.crypt("--batch-mode", "--type", "luks2", "--pbkdf", "pbkdf2",
                          "--pbkdf-force-iterations", "1000",
                          "--key-file", str(fx["build"]), "luksFormat", str(fx["root"]))
        self.assertEqual(made.returncode, 0, made.stderr)

        root_loop = self.claim_loop(fx["root"])
        boot_loop = self.claim_loop(fx["boot"])
        fx["root_loop"] = root_loop
        fx["boot_loop"] = boot_loop

        rootmnt = base / "root.mnt"
        rootmnt.mkdir()
        with self.mapped(root_loop, fx["build"], "format") as (_name, device):
            subprocess.run(["mkfs.ext4", "-q", device], check=True,
                           timeout=120, capture_output=True)
            self.mount(device, rootmnt)
            try:
                (rootmnt / "marker.txt").write_text("the tenant's own filesystem\n")
                payload = os.urandom(1 << 20)
                (rootmnt / "blob").write_bytes(payload)
                (rootmnt / "tail.txt").write_text("the far end of the filesystem\n")
                fx["marker"].write_text(hashlib.sha256(payload).hexdigest() + "  blob\n")
                subprocess.run(["sync"], check=True)
            finally:
                self.umount(rootmnt)

        fx["mnt"].mkdir()
        self.mount(boot_loop, fx["mnt"])
        (fx["mnt"] / "odile").mkdir()
        shutil.copyfile(fx["build"], fx["mnt"] / "odile" / "luks-bootstrap.key")
        os.chmod(fx["mnt"] / "odile" / "luks-bootstrap.key", 0o600)
        self.umount(fx["mnt"])
        return fx

    # -- helpers -----------------------------------------------------------

    def provision_env(self, fx: dict) -> dict:
        env = self.env()
        env.update({
            "ROOT_PART": fx["root_loop"], "BOOT_PART": fx["boot_loop"],
            "BOOT_MNT": str(fx["mnt"]), "SEAL_DIR": "/odile",
            "WORKDIR": str(fx["work"]), "SNPREPORT": str(self.standin),
            "STATE": str(fx["state"]),
            "EXISTING_KEY_FILE": str(fx["mnt"] / "odile" / "luks-bootstrap.key"),
        })
        return env

    def run_provision(self, fx: dict, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", str(IMAGE / "bb-sealed-provision"), *args],
                              capture_output=True, text=True, timeout=900,
                              env=self.provision_env(fx))

    def header(self, fx: dict) -> str:
        return self.crypt("luksDump", fx["root_loop"]).stdout

    def interrupt_rekey(self, fx: dict) -> str:
        """SIGTERM the run's process group the moment the header shows the
        re-encryption requirement -- the state `systemctl stop` leaves.

        The check and the signal are milliseconds apart while the data pass
        lasts seconds (REKEY_VOLUME), so the signal lands inside the pass and
        cryptsetup tears down with the requirement still set. The assertions
        after the wait pin that state: a test that let the re-key finish would
        exercise nothing.
        """
        log = fx["base"] / "interrupt.log"
        with open(log, "wb") as handle:
            proc = subprocess.Popen(
                ["sh", str(IMAGE / "bb-sealed-provision")],
                stdout=handle, stderr=subprocess.STDOUT,
                env=self.provision_env(fx), start_new_session=True)
        try:
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                if "online-reencrypt" in self.header(fx):
                    break
                if proc.poll() is not None:
                    self.fail("the re-key finished before it could be interrupted:\n"
                              + log.read_text())
                time.sleep(0.02)
            else:
                self.fail("the re-encryption requirement never reached the header")
            # The requirement reaches the header before cryptsetup starts moving
            # data; a SIGTERM in that gap kills the process before its handler
            # prints "Reencryption interrupted." (measured in CI: two identical
            # jobs at one commit, and the check job's signal landed too early).
            # Settle inside the data pass, and fail clearly if it was over.
            time.sleep(1.0)
            self.assertIsNone(proc.poll(), "the re-key finished before it could be interrupted")
            os.killpg(proc.pid, signal.SIGTERM)
            self.assertNotEqual(proc.wait(timeout=300), 0, log.read_text())
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=60)
        output = log.read_text()
        self.assertIn("Reencryption interrupted.", output)
        self.assertIn("online-reencrypt", self.header(fx))
        return output

    def master_key(self, fx: dict, key: pathlib.Path) -> str:
        """SHA-256 of the 64-byte master key, read through `key`."""
        result = self.crypt("--batch-mode", "luksDump", "--dump-master-key",
                            "--key-file", str(key), fx["root_loop"])
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        start = next(i for i, line in enumerate(lines) if "MK dump:" in line)
        hexed = "".join(line.replace("MK dump:", "") for line in lines[start:])
        return hashlib.sha256(bytes.fromhex("".join(hexed.split()))).hexdigest()

    def opens(self, fx: dict, key: pathlib.Path) -> bool:
        return self.crypt("luksOpen", "--test-passphrase", "--key-file", str(key),
                          fx["root_loop"]).returncode == 0

    def mount_boot(self, fx: dict) -> None:
        """Mount the boot partition even if a killed run left it mounted."""
        self.umount(fx["mnt"], check=False)
        self.mount(fx["boot_loop"], fx["mnt"])

    def unseal(self, fx: dict, out: pathlib.Path) -> pathlib.Path:
        blob = fx["mnt"] / "odile" / "luks-vol.key.sealed"
        self.mount_boot(fx)
        try:
            shutil.copyfile(blob, fx["base"] / "blob.copy")
        finally:
            self.umount(fx["mnt"])
        result = subprocess.run([str(self.standin), "--unseal",
                                 str(fx["base"] / "blob.copy"), str(out)],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def boot_files(self, fx: dict) -> dict:
        files = {}
        self.mount_boot(fx)
        try:
            for name in ("luks-vol.key.sealed", "luks-vol.keyslot", "luks-bootstrap.key"):
                path = fx["mnt"] / "odile" / name
                files[name] = path.read_bytes() if path.exists() else None
        finally:
            self.umount(fx["mnt"])
        return files

    def keyslots(self, fx: dict) -> list[str]:
        result = self.crypt("luksDump", fx["root_loop"])
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line.split(":")[0].strip() for line in result.stdout.splitlines()
                if line.startswith("  ") and line.rstrip().endswith(": luks2")]

    # -- the gate's own collision -----------------------------------------

    def test_two_opens_of_one_volume_take_distinct_names_and_both_close(self) -> None:
        """The bug this card fixes: a fixed name made a concurrent gate red.

        Two `make check` runs on one box both used `odile-rekey-check` -- on
        their own loop devices -- so the second `luksOpen` failed with exit 32
        ("device or resource busy"). These two mappings are open at once, each
        on the loop device a concurrent run would own, and both read the
        tenant's filesystem.
        """
        left = self.fixture()
        right = self.fixture()
        with self.mapped(left["root_loop"], left["build"], "check") as (first, first_dev):
            with self.mapped(right["root_loop"], right["build"], "check") as (second, second_dev):
                self.assertNotEqual(first, second)
                self.assertNotEqual(left["root_loop"], right["root_loop"])
                for device, fx in ((first_dev, left), (second_dev, right)):
                    mnt = pathlib.Path(tempfile.mkdtemp(dir=fx["base"]))
                    self.mount(device, mnt, "-o", "ro")
                    try:
                        self.assertEqual((mnt / "marker.txt").read_text(),
                                         "the tenant's own filesystem\n")
                    finally:
                        self.umount(mnt)
        for name in (first, second):
            self.assertNotEqual(self.crypt("status", name).returncode, 0,
                                f"{name} survived its context")

    def test_a_failed_body_does_not_leave_the_mapping_open(self) -> None:
        fx = self.fixture()
        name = ""
        with self.assertRaises(RuntimeError):
            with self.mapped(fx["root_loop"], fx["build"], "check") as (name, _device):
                raise RuntimeError("the body failed")
        self.assertNotEqual(self.crypt("status", name).returncode, 0,
                            f"{name} survived a failed test")

    def test_a_claimed_loop_is_owned_until_its_fixture_releases_it(self) -> None:
        """ODL-357: the device this test attached is not free for a sibling.

        The ownership token is the per-device flock, not the number: a second
        open of the lock file must fail while the fixture holds it, and a
        second claim must land on a different device. The old fixture had no
        way to say "this attached device is mine", which is how another
        suite's `losetup -d <path>` could take it.
        """
        fx = self.fixture()
        owned = ((fx["root_loop"], fx["root"]), (fx["boot_loop"], fx["boot"]))
        for device, backing in owned:
            self.assertIn(device, type(self)._loops)
            self.assertEqual(os.path.realpath(type(self)._loop_backing(device)),
                             os.path.realpath(str(backing)))
        self.assertIsNone(type(self)._loop_lock(fx["root_loop"]),
                          "the device's host lock did not exclude a second claim")
        spare = fx["base"] / "spare.img"
        spare.write_bytes(b"\0" * (1 << 20))
        other = self.claim_loop(spare)
        self.assertNotIn(other, (fx["root_loop"], fx["boot_loop"]),
                         "a claim took a loop this test owns")
        self.release_loop(other)
        backing = type(self)._loop_backing(other)
        self.assertTrue(not backing or os.path.realpath(backing) != os.path.realpath(str(spare)),
                        f"{other} still carries the fixture's spare file")
        self.release_loop(other)  # idempotent; addCleanup calls it again

    def test_releasing_a_loop_detaches_it(self) -> None:
        """ODL-357: the owner detaches its device; nothing is left bound."""
        fx = self.fixture()
        device = fx["root_loop"]
        self.assertNotEqual(type(self)._loop_backing(device), "")
        self.release_loop(device)
        backing = type(self)._loop_backing(device)
        self.assertTrue(
            not backing or os.path.realpath(backing) != os.path.realpath(str(fx["root"])),
            f"{device} still carries its fixture's file")
        self.assertNotIn(device, type(self)._loops)

    def _abandoned_loop(self, image: pathlib.Path) -> str:
        """Attach `image` and leave it as a killed run does: bound, no owner.

        The device is chosen under its own host lock -- never `losetup -f`,
        whose number another suite can bind between the pick and the attach, the
        very race this card removes -- and the lock is dropped after the attach
        so the sweep sees the shape a SIGKILLed run leaves.
        """
        cls = type(self)
        for device in cls._loop_devices():
            lock = cls._loop_lock(device)
            if lock is None:
                continue
            result = None
            try:
                if cls._loop_backing(device):
                    continue
                result = subprocess.run(["losetup", device, str(image)],
                                        capture_output=True, text=True,
                                        timeout=60, env=self.env())
            finally:
                cls._drop_loop_lock(lock)
            if result is None or result.returncode != 0:
                continue
            if os.path.realpath(cls._loop_backing(device)) == os.path.realpath(str(image)):
                return device
            subprocess.run(["losetup", "-d", device], capture_output=True, text=True)
        self.fail(f"no loop device could be attached to {image}")

    def test_a_dead_runs_loop_is_swept_and_a_live_one_is_left_alone(self) -> None:
        """ODL-357: the SIGKILL shape -- a loop with no owner process.

        A run's temp dir is named `odile-rekey-<pid>-<rand>`, which is how the
        sweep tells a corpse from a concurrent fixture without trusting the
        device number. The live loop's path names a spawned sleeper -- alive,
        and no suite's parent -- and the dead one names this process, which the
        sweep is told is dead. A sibling suite declares only its own pid, so it
        sees both of these alive and leaves them alone. Keying them on
        `os.getppid()` was the round-2 bug: two suites started by one parent
        share it, so each declared the other's fixture dead.
        """
        base = pathlib.Path(tempfile.mkdtemp(dir=self.dir))
        live_dir = base / f"odile-rekey-{self.live_pid()}-{os.urandom(4).hex()}"
        dead_dir = base / f"odile-rekey-{os.getpid()}-{os.urandom(4).hex()}"
        live_dir.mkdir()
        dead_dir.mkdir()
        loops = []
        for directory in (live_dir, dead_dir):
            image = directory / "root.img"
            image.write_bytes(b"\0" * (1 << 20))
            loops.append(self._abandoned_loop(image))
        for attached in loops:
            self.addCleanup(subprocess.run, ["losetup", "-d", attached],
                            capture_output=True, text=True)
        type(self).close_stale_loops(dead={os.getpid()})
        self.assertEqual(type(self)._loop_backing(loops[0]), str(live_dir / "root.img"),
                         "the sweep detached a live pid's loop")
        self.assertEqual(type(self)._loop_backing(loops[1]), "",
                         "the sweep left a declared-dead pid's loop")

    def test_an_orphan_mapping_is_swept_and_a_live_run_is_left_alone(self) -> None:
        """A killed run's mapping is closed; a concurrent run's is not.

        `dmsetup create` makes the two mappings a run can leave: one named for
        a spawned sleeper (alive, and no suite's parent) and one the sweep is
        told is dead because it carries this run's own pid. Both pids are alive
        to a sibling suite, so it leaves them alone; the sweep here is the only
        thing that closes one. Never `os.getppid()`: suites that share a
        parent share it too, and each would sweep the other's fixture.
        """
        tag = os.urandom(4).hex()
        live = f"odile-rekey-check-{self.live_pid()}-{tag}-1"
        orphan = f"odile-rekey-check-{os.getpid()}-{tag}-2"
        for name in (live, orphan):
            made = subprocess.run(["dmsetup", "create", name, "--table", "0 1 zero"],
                                  capture_output=True, text=True, env=self.env())
            if made.returncode != 0:
                self.skipTest(f"dmsetup create is unavailable: {made.stderr.strip()}")
            self.addCleanup(subprocess.run, ["dmsetup", "remove", name],
                            capture_output=True, text=True, env=self.env())
        self.assertEqual(self.crypt("status", live).returncode, 0)
        self.assertEqual(self.crypt("status", orphan).returncode, 0)
        type(self).close_stale_mappers(dead={os.getpid()})
        self.assertEqual(self.crypt("status", live).returncode, 0,
                         "the sweep closed a live pid's mapping")
        self.assertNotEqual(self.crypt("status", orphan).returncode, 0,
                            "the sweep left a declared-dead pid's mapping")

    def test_a_mounted_orphans_mapping_is_unmounted_and_closed(self) -> None:
        """A SIGKILL leaves a mounted mapping; the sweep must recover it.

        The mount outlives the process but has no process behind it -- only
        the kernel holds the device -- so `openers` stays 1. The old sweep
        read that as "someone is using it" and skipped the orphan forever.
        This is the shape the verifier reproduced: killed while mounted. The
        name carries this run's own pid and the sweep is told it is dead; a
        sibling suite declares only its own pid (alive to this one), so it
        neither creates the same name nor sweeps ours -- the round-1 failure
        was `os.getppid()` here, which two suites started by one parent share.
        """
        fx = self.fixture()
        tag = os.urandom(4).hex()
        name = f"odile-rekey-check-{os.getpid()}-{tag}-1"
        opened = self.crypt("--key-file", str(fx["build"]), "luksOpen",
                            fx["root_loop"], name)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.addCleanup(subprocess.run, ["dmsetup", "remove", name], capture_output=True)
        mnt = pathlib.Path(tempfile.mkdtemp(dir=fx["base"]))
        self.addCleanup(subprocess.run, ["umount", str(mnt)], capture_output=True)
        subprocess.run(["mount", "-o", "ro", f"/dev/mapper/{name}", str(mnt)],
                       check=True, timeout=60)
        self.assertTrue(mnt.is_mount())
        self.assertEqual(self.crypt("status", name).returncode, 0,
                         "the fixture's mapping did not open")
        type(self).close_stale_mappers(dead={os.getpid()})
        self.assertNotEqual(self.crypt("status", name).returncode, 0,
                            "the sweep left a dead run's mounted mapping")
        self.assertFalse(mnt.is_mount(), "the sweep left the dead run's mount")

    def test_a_repeat_release_does_not_detach_the_next_owner(self) -> None:
        """ODL-357 round 2: a release with no claim is a no-op, not a detach.

        `claim_loop` registers `addCleanup(self.release_loop, device)`, and the
        tests that release a device explicitly leave that cleanup pending, so
        every run reaches an entry-less release. It used to call `_detach` with
        an empty backing -- which skips the ownership test -- after the first
        release had already dropped the flock, so the second call would
        `losetup -d` a device another suite had claimed in between. Here the
        next owner is this process: it takes the device's flock and attaches
        its own file, and the repeat release must leave that file attached.
        """
        fx = self.fixture()
        device = fx["root_loop"]
        self.release_loop(device)
        self.assertNotIn(device, type(self)._loops)
        sibling = fx["base"] / "sibling.img"
        sibling.write_bytes(b"\0" * (1 << 20))
        lock = type(self)._loop_lock(device)
        self.assertIsNotNone(lock, f"{device} was not free after its release")
        assert lock is not None  # narrowed for the type checker

        def detached() -> bool:
            backing = type(self)._loop_backing(device)
            return not backing or os.path.realpath(backing) != os.path.realpath(str(sibling))

        try:
            made = subprocess.run(["losetup", device, str(sibling)], capture_output=True,
                                  text=True, timeout=60, env=self.env())
            self.assertEqual(made.returncode, 0, made.stderr)
            self.release_loop(device)  # the pending addCleanup: no entry left
            self.assertFalse(detached(),
                             "a release with no claim detached the next owner's loop")
        finally:
            if not detached():
                subprocess.run(["losetup", "-d", device], capture_output=True,
                               text=True, timeout=60, env=self.env())
            type(self)._drop_loop_lock(lock)

    def test_two_suites_sharing_a_parent_do_not_sweep_each_other(self) -> None:
        """ODL-357 round 2: two runs started together share one parent.

        The round-1 orphan named itself after `os.getppid()` and declared that
        pid dead. Two suites started by the same shell share it, so each sweep
        closed the other's mapping -- measured: one of the pair red with
        `mount: special device ... does not exist`, the sweep landing between
        the sibling's `luksOpen` and its `mount`. Here both children are
        started by this test process, so they share a parent, and each runs the
        mounted-orphan case; both must pass. At `bf7a27e` the same pair was
        red, which is what the names keyed on the run's own pid fix.
        """
        env = self.env()
        env["TMPDIR"] = str(self.dir)
        command = ["/usr/bin/python3", "-m", "unittest", "-v",
                   "test_sealed_image.FirstBootReKeyTests."
                   "test_a_mounted_orphans_mapping_is_unmounted_and_closed"]
        runs = [subprocess.Popen(command, cwd=str(ROOT / "tests"), env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, start_new_session=True) for _ in (0, 1)]
        for proc in runs:
            self.addCleanup(self._kill_child, proc)
        outputs = [proc.communicate(timeout=900)[0] for proc in runs]
        for proc, output in zip(runs, outputs):
            self.assertEqual(proc.returncode, 0,
                             f"a same-parent pair was not green (pid {proc.pid}):\n{output}")
            self.assertIn("Ran 1 test", output)
            self.assertNotIn("OK (skipped", output,
                             f"the child skipped instead of running the case:\n{output}")

    def _child_driver(self) -> pathlib.Path:
        """The program the SIGTERM test starts: this class's own code, held open."""
        path = self.dir / "held-mapping.py"
        path.write_text(
            "import json, pathlib, sys, time\n"
            f"sys.path.insert(0, {str(ROOT / 'tests')!r})\n"
            "import test_sealed_image as suite\n"
            "T = suite.FirstBootReKeyTests\n"
            "T.setUpClass()\n"
            "case = T(methodName='test_two_opens_of_one_volume_take_distinct_names_and_both_close')\n"
            "fx = case.fixture()\n"
            "name, device = case.open_mapper(fx['root_loop'], fx['build'], 'probe')\n"
            "held = fx['base'] / 'held.mnt'\n"
            "held.mkdir()\n"
            "case.mount(device, held, '-o', 'ro')\n"
            "print(json.dumps({'name': name, 'device': device, 'mount': str(held),\n"
            "                  'base': str(fx['base']),\n"
            "                  'loops': [fx['root_loop'], fx['boot_loop']]}), flush=True)\n"
            "while True:\n"
            "    time.sleep(1)\n"
        )
        return path

    def _child_ready(self, proc: subprocess.Popen) -> dict:
        """The first JSON line the child prints, or a failure with its stderr."""
        deadline = time.monotonic() + 180
        stdout = proc.stdout
        assert stdout is not None
        while time.monotonic() < deadline:
            ready, _, _ = select.select([stdout], [], [], 0.2)
            if ready:
                line = stdout.readline()
                if line:
                    try:
                        return json.loads(line)
                    except json.JSONDecodeError:
                        continue
            if proc.poll() is not None:
                break
        stderr = proc.stderr.read() if proc.poll() is not None and proc.stderr else ""
        self.fail(f"the child never mounted a mapping (rc={proc.poll()}):\n{stderr}")

    def _kill_child(self, proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=60)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()

    def _detach_if_under(self, devices: list[str], root: str) -> None:
        """Detach a device only while it still carries a file under `root`.

        The child's temp tree is unique to the run. A loop number another
        allocator re-used between the kill and this cleanup must not be
        detached -- that cross-run detach is the very collision this card
        removes, so the guard is the same ownership test the sweep uses.
        """
        wanted = os.path.realpath(root) + os.sep
        for device in devices:
            backing = type(self)._loop_backing(device)
            try:
                mine = bool(backing) and os.path.realpath(backing).startswith(wanted)
            except OSError:
                mine = False
            if mine:
                subprocess.run(["losetup", "-d", device], capture_output=True,
                               text=True, timeout=60)

    def test_a_sigterm_held_across_a_mount_leaves_no_mapping(self) -> None:
        """DoD 2: a run interrupted with a mounted mapping leaves nothing.

        The old handler called `cryptsetup close` while the mount still held
        the device: twenty retries over ~2.5 s, then the process died and both
        the mapping and its mount outlived it. The next run's sweep skipped
        the mapping because `openers` stayed 1, so the leak was permanent.
        This holds the class's own fixture open in a child, sends SIGTERM, and
        asks the box: no mapping, no mount.
        """
        env = self.env()
        env["TMPDIR"] = str(self.dir)  # the child's temp dirs die with the class
        proc = subprocess.Popen(["/usr/bin/python3", "-u", str(self._child_driver())],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env, start_new_session=True)
        self.addCleanup(self._kill_child, proc)
        info = self._child_ready(proc)
        self.addCleanup(self._detach_if_under, info["loops"], info["base"])
        self.addCleanup(subprocess.run, ["dmsetup", "remove", info["name"]],
                        capture_output=True, text=True)
        self.addCleanup(subprocess.run, ["umount", info["mount"]],
                        capture_output=True, text=True)
        self.assertTrue(pathlib.Path(info["mount"]).is_mount(),
                        "the child never mounted the mapping")
        os.kill(proc.pid, signal.SIGTERM)
        self.assertEqual(proc.wait(timeout=180), -signal.SIGTERM,
                         "the SIGTERM handler did not end the process")
        self.assertNotEqual(self.crypt("status", info["name"]).returncode, 0,
                            f"{info['name']} outlived its run")
        self.assertFalse(pathlib.Path(info["mount"]).is_mount(),
                         "the mount outlived its run")
        self.assertEqual([name for name, _openers in self._mappings()
                          if name.startswith("odile-rekey-")
                          and f"-{proc.pid}-" in name], [])
        for device in info["loops"]:
            backing = type(self)._loop_backing(device)
            self.assertFalse(
                backing and os.path.realpath(backing).startswith(
                    os.path.realpath(info["base"]) + os.sep),
                f"{device} still carries the killed run's file: {backing!r}")

    # -- the behaviour -----------------------------------------------------

    def test_the_first_boot_replaces_the_build_volume_key(self) -> None:
        fx = self.fixture()
        before = self.master_key(fx, fx["build"])
        self.assertTrue(self.opens(fx, fx["build"]))
        result = self.run_provision(fx)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("re-keying", result.stdout)
        self.assertIn("re-keyed: volume key", result.stdout)
        self.assertIn("shredded the first-boot bootstrap key", result.stdout)
        # The definitive fact: the volume key is not the published image's.
        guest = self.unseal(fx, fx["base"] / "guest.key")
        self.assertNotEqual(before, self.master_key(fx, guest))
        # The image's own way in is gone, file and keyslot alike.
        self.assertFalse(self.opens(fx, fx["build"]))
        files = self.boot_files(fx)
        self.assertIsNone(files["luks-bootstrap.key"])
        self.assertIsNotNone(files["luks-vol.key.sealed"])
        self.assertEqual(len(self.keyslots(fx)), 1)
        # And the tenant's data came through the online re-encryption intact.
        self.assertTrue(self.opens(fx, guest))
        rootmnt = fx["base"] / "check.mnt"
        rootmnt.mkdir()
        with self.mapped(fx["root_loop"], guest, "check") as (_name, device):
            self.mount(device, rootmnt, "-o", "ro")
            try:
                self.assertEqual((rootmnt / "marker.txt").read_text(), "the tenant's own filesystem\n")
                self.assertEqual(hashlib.sha256((rootmnt / "blob").read_bytes()).hexdigest(),
                                 fx["marker"].read_text().split()[0])
            finally:
                self.umount(rootmnt)
        state = json.loads(fx["state"].read_text())
        self.assertTrue(state["sealed"])
        self.assertTrue(state["bootstrap_removed"])

    def test_an_interrupted_rekey_is_resumed_on_the_next_run(self) -> None:
        """A stop mid-re-key must be finished by the next run, not fatal.

        The header is left in `Requirements: online-reencrypt-*` with the
        volume key the pass generated already wrapped by the blob's keyslot, and
        the image's build key no longer opens it. The next run must unseal V,
        repair the metadata, resume, and then finalize: one keyslot, the
        bootstrap file shredded, seal.json written, the same volume key -- not a
        third one -- and the tenant's data intact.
        """
        fx = self.fixture(self.REKEY_VOLUME)
        before = self.master_key(fx, fx["build"])
        self.interrupt_rekey(fx)
        self.assertFalse(self.opens(fx, fx["build"]))
        guest = self.unseal(fx, fx["base"] / "guest.key")
        self.assertTrue(self.opens(fx, guest))
        self.assertNotEqual(before, self.master_key(fx, guest))
        files = self.boot_files(fx)
        self.assertIsNotNone(files["luks-vol.key.sealed"])
        self.assertIsNotNone(files["luks-bootstrap.key"])

        again = self.run_provision(fx)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("resuming the interrupted re-encryption", again.stdout)
        self.assertNotIn("re-keying ", again.stdout)
        self.assertIn("shredded the first-boot bootstrap key", again.stdout)
        self.assertEqual(self.master_key(fx, guest), self.master_key(
            fx, self.unseal(fx, fx["base"] / "guest2.key")))
        self.assertFalse(self.opens(fx, fx["build"]))
        self.assertEqual(len(self.keyslots(fx)), 1)
        self.assertIsNone(self.boot_files(fx)["luks-bootstrap.key"])
        state = json.loads(fx["state"].read_text())
        self.assertTrue(state["sealed"])
        self.assertTrue(state["bootstrap_removed"])
        # The data pass the interrupted run started is now whole: the filesystem
        # checks clean and the far end of the volume reads.
        rootmnt = fx["base"] / "resume.mnt"
        rootmnt.mkdir()
        with self.mapped(fx["root_loop"], guest, "resume") as (_name, device):
            if shutil.which("e2fsck"):
                fsck = subprocess.run(["e2fsck", "-fn", device],
                                      capture_output=True, text=True, timeout=300)
                self.assertEqual(fsck.returncode, 0, fsck.stdout + fsck.stderr)
            self.mount(device, rootmnt, "-o", "ro")
            try:
                self.assertEqual((rootmnt / "marker.txt").read_text(),
                                 "the tenant's own filesystem\n")
                self.assertEqual((rootmnt / "tail.txt").read_text(),
                                 "the far end of the filesystem\n")
                self.assertEqual(hashlib.sha256((rootmnt / "blob").read_bytes()).hexdigest(),
                                 fx["marker"].read_text().split()[0])
            finally:
                self.umount(rootmnt)

    def test_a_second_run_writes_nothing_and_a_rotate_keeps_the_guest_key(self) -> None:
        """The keyslot dance is the fallback: a new V, the same volume key."""
        fx = self.fixture()
        self.assertEqual(self.run_provision(fx).returncode, 0)
        keyslots = self.keyslots(fx)
        sealed = self.boot_files(fx)["luks-vol.key.sealed"]
        first = self.unseal(fx, fx["base"] / "guest.key")
        volume = self.master_key(fx, first)

        state_before = fx["state"].read_text()
        second = self.run_provision(fx)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("already provisioned", second.stdout)
        self.assertIn("state already final", second.stdout)
        self.assertNotIn("re-keyed", second.stdout)
        self.assertEqual(self.keyslots(fx), keyslots)
        self.assertEqual(self.boot_files(fx)["luks-vol.key.sealed"], sealed)
        self.assertEqual(self.master_key(fx, fx["base"] / "guest.key"), volume)
        # "writes nothing" is literal: the state file keeps its bytes.
        self.assertEqual(fx["state"].read_text(), state_before)

        rotated = self.run_provision(fx, "--rotate")
        self.assertEqual(rotated.returncode, 0, rotated.stdout + rotated.stderr)
        self.assertNotIn("re-keyed", rotated.stdout)
        self.assertIn("killed the previous keyslot", rotated.stdout)
        replacement = self.unseal(fx, fx["base"] / "guest2.key")
        self.assertNotEqual(first.read_bytes(), replacement.read_bytes())
        self.assertFalse(self.opens(fx, first))
        self.assertTrue(self.opens(fx, replacement))
        self.assertEqual(self.master_key(fx, replacement), volume)
        self.assertEqual(len(self.keyslots(fx)), 1)

    def test_a_run_killed_after_the_rekey_is_finalized_on_the_next_run(self) -> None:
        """The re-key commits, then the machine dies before the shred.

        That disk has the blob, the guest key and no build keyslot -- but the
        bootstrap file is still on the boot partition and /verify has no state.
        `already provisioned` must still finalize: shred the file and write
        seal.json. The bench found this exact shape when the first boot hung in
        the re-key's finalize (ODL-454 follow-up, 2026-11-13).
        """
        fx = self.fixture()
        self.assertEqual(self.run_provision(fx).returncode, 0)
        self.mount(fx["boot_loop"], fx["mnt"])
        try:
            shutil.copyfile(fx["build"], fx["mnt"] / "odile" / "luks-bootstrap.key")
            os.chmod(fx["mnt"] / "odile" / "luks-bootstrap.key", 0o600)
        finally:
            self.umount(fx["mnt"])
        fx["state"].unlink()

        again = self.run_provision(fx)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("already provisioned", again.stdout)
        self.assertIn("shredded the first-boot bootstrap key", again.stdout)
        self.assertIsNone(self.boot_files(fx)["luks-bootstrap.key"])
        state = json.loads(fx["state"].read_text())
        self.assertTrue(state["sealed"])
        self.assertTrue(state["bootstrap_removed"])
        self.assertEqual(len(self.keyslots(fx)), 1)


class ReleasesRouteTests(unittest.TestCase):
    """ODL-332: /releases/* is spliced before the site's catch-all, once."""

    LIVE = (
        "{\n\tadmin off\n}\n\n"
        "odile.fyi {\n"
        "\thandle {\n\t\treverse_proxy 127.0.0.1:8080\n\t}\n"
        "\t# BEGIN odile-seed\n\thandle @seed {\n\t}\n\t# END odile-seed\n"
        "}\n"
    )

    def setUp(self) -> None:
        self.module = _load("odile_deploy_releases", ROOT / "deploy" / "caddy" / "deploy_releases.py")
        self.fragment = (ROOT / "deploy" / "caddy" / "releases.caddy").read_text()

    def test_the_block_lands_inside_the_site_before_the_catch_all(self) -> None:
        spliced = self.module.splice(self.LIVE, self.fragment)
        self.assertLess(spliced.index("handle_path /releases/*"), spliced.index("# BEGIN odile-seed"))
        self.assertLess(spliced.index("odile.fyi {"), spliced.index("handle_path /releases/*"))
        self.assertEqual(spliced.count("handle_path /releases/*"), 1)

    def test_a_second_splice_is_the_same_file(self) -> None:
        once = self.module.splice(self.LIVE, self.fragment)
        self.assertEqual(self.module.splice(once, self.fragment), once)

    def test_an_unbalanced_marker_is_an_error_not_a_guess(self) -> None:
        broken = self.LIVE.replace("# END odile-seed", "")
        broken = broken.replace("# BEGIN odile-seed", "# BEGIN odile-releases\nhandle_path /x/* {\n}\n")
        with self.assertRaises(ValueError):
            self.module.splice(broken, self.fragment)


class ProductionStandInTests(unittest.TestCase):
    """ODL-332: the production image is not the bench image.

    The QEMU stand-ins (the smoke unit, its proxy sockets and the boot-report
    stand-in) are gated on the production marker; the machine's own pin is
    placed in the disk after `uki.sh` has measured the signed UKI.
    """

    def test_a_production_build_takes_no_guest_smoke(self) -> None:
        text = (IMAGE / "sealed-image.sh").read_text()
        self.assertIn('[ "$GUEST_SMOKE" = 1 ] && [ "$PRODUCTION" != 1 ]', text)

    def test_the_bench_attest_stand_in_is_skipped_in_production(self) -> None:
        text = (IMAGE / "install-stack.sh").read_text()
        self.assertIn('[ ! -f /etc/odile/production ]', text)
        guard = text.index('if [ "$unit" = odile-bench-attest.service ]')
        enable = text.index('systemctl enable "$unit"')
        self.assertLess(guard, enable)
        self.assertIn("Servury's own boot report", text)

    def test_place_pin_opens_the_disk_with_the_bootstrap_key(self) -> None:
        place = IMAGE / "place-pin.sh"
        self.assertTrue(place.is_file())
        self.assertTrue(os.access(place, os.X_OK))
        text = place.read_text()
        self.assertIn("/odile/luks-bootstrap.key", text)
        self.assertIn("/etc/odile/tenant-image.pin", text)
        self.assertIn("unshare -m", text)
        self.assertIn("--production", (IMAGE / "sealed-image.sh").read_text())

    def test_place_pin_refuses_a_missing_pin(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".raw") as disk:
            result = subprocess.run(
                ["bash", str(IMAGE / "place-pin.sh"), "--disk", disk.name,
                 "--pin", "/nonexistent.pin"],
                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no pin at /nonexistent.pin", result.stderr)


class RecoverySeedRetirementTests(unittest.TestCase):
    """v3.13: the recovery-file minter and its ExecStartPre are gone.

    The program had one job — write /etc/odile/recovery.txt before the page
    served — and the page now writes the key file from the code at the moment
    the code exists. A tree that still ships the writer, or a unit that still
    runs it, is the artifact left half-alive.
    """

    def test_the_minter_and_its_start_pre_are_gone(self) -> None:
        self.assertFalse((IMAGE / "recovery-seed.py").exists())
        unit = (IMAGE / "odile-first-visit.service").read_text(encoding="utf-8")
        self.assertNotIn("recovery-seed.py", unit)
        self.assertNotIn("recovery.txt", unit)
        self.assertNotIn("ExecStartPre=", unit)

    def test_both_build_paths_install_the_five_modules_the_page_imports(self) -> None:
        stack = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        image = (IMAGE / "sealed-image.sh").read_text(encoding="utf-8")
        for name in ("first_visit.py", "backup.py", "recovery_key.py",
                     "repo_key.py", "tls_cert.py"):
            self.assertIn(name, stack, name)
            self.assertIn(name, image, name)
        self.assertNotIn("recovery-seed.py", stack)
        self.assertNotIn("recovery-seed.py", image)


class BuildMirrorTests(unittest.TestCase):
    """t_84e94f4b: the disk is debootstrapped from the installer's snapshot.

    The first boot's release installer installs the pinned OS packages from
    `snapshot.debian.org/archive/debian/<OS_SNAPSHOT>` and refuses a different
    version rather than fall back. The disk must therefore carry exactly that
    set: built from `deb.debian.org`, which takes a point release every few
    weeks, the disk carried curl 8.14.1-2+deb13u7 and openssl 3.5.9-1+deb13u1
    against the pins +deb13u5 and 3.5.7-1~deb13u2, and the fresh boot ended
    `=== rc=1` at "the pinned OS packages are not in the snapshot" (measured
    2026-11-21, t_30da4de3; the same tree built from the snapshot converged).

    The default mirror is read out of `installer/odile_install.py`, not
    repeated in the script, so a bump of OS_SNAPSHOT moves the build with it.
    """

    SCRIPT = IMAGE / "sealed-image.sh"
    INSTALLER = ROOT / "installer" / "odile_install.py"

    @staticmethod
    def pinned(text: str) -> str:
        match = re.search(r'^OS_SNAPSHOT = "([0-9A-Za-z]+)"$', text, re.M)
        assert match is not None, "installer/odile_install.py has no OS_SNAPSHOT"
        return match.group(1)

    def dry_run(self, script: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            return subprocess.run(
                ["bash", str(script), "--dry-run", "--out", str(pathlib.Path(tmp) / "out"), *args],
                capture_output=True, text=True, timeout=60,
            )

    def test_the_default_mirror_is_the_pinned_snapshot(self) -> None:
        snapshot = self.pinned(self.INSTALLER.read_text(encoding="utf-8"))
        result = self.dry_run(self.SCRIPT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"https://snapshot.debian.org/archive/debian/{snapshot}", result.stdout)
        self.assertNotIn("deb.debian.org", result.stdout)

    def test_a_bump_of_the_pin_moves_the_build_mirror(self) -> None:
        """One date, not two: the mirror follows the installer's OS_SNAPSHOT."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = pathlib.Path(tmp)
            (tree / "deploy" / "image").mkdir(parents=True)
            (tree / "installer").mkdir()
            # The build derives the measured line's bb.release= from the
            # release it bakes, so the tree needs the document it would ship.
            (tree / "release").mkdir()
            shutil.copy2(ROOT / "release" / "release.json", tree / "release" / "release.json")
            script = tree / "deploy" / "image" / "sealed-image.sh"
            shutil.copy2(self.SCRIPT, script)
            text = self.INSTALLER.read_text(encoding="utf-8")
            moved = "20991231T235959Z"
            text, count = re.subn(r'^OS_SNAPSHOT = "[^"]+"$',
                                  f'OS_SNAPSHOT = "{moved}"', text, count=1, flags=re.M)
            self.assertEqual(count, 1)
            (tree / "installer" / "odile_install.py").write_text(text, encoding="utf-8")
            result = self.dry_run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"https://snapshot.debian.org/archive/debian/{moved}", result.stdout)
        self.assertNotIn(self.pinned(self.INSTALLER.read_text(encoding="utf-8")), result.stdout)

    def test_an_explicit_mirror_still_overrides(self) -> None:
        result = self.dry_run(self.SCRIPT, "--mirror", "http://mirror.example.invalid/debian")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("http://mirror.example.invalid/debian", result.stdout)
        self.assertIn("not the release installer's snapshot", result.stdout)

    def test_the_help_states_the_rule_and_prints_the_date(self) -> None:
        result = subprocess.run(["bash", str(self.SCRIPT), "--help"],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("snapshot.debian.org", result.stdout)
        self.assertIn(self.pinned(self.INSTALLER.read_text(encoding="utf-8")), result.stdout)
        self.assertIn("deb.debian.org", result.stdout)


class MeasuredLineReleaseTests(unittest.TestCase):
    """The line's `bb.release=` is generated from the release the disk bakes.

    ODL-974 measured a published image whose measured line named
    `2026.11.28-3` while the installer inside it was the `2026.11.28-1` cut:
    the boot record, the tenant row and `/verify` repeated the line. The build
    now reads the release id out of `release/release.json` — the signed
    document it copies into the image — so the line and the bytes cannot drift.
    """

    SCRIPT = IMAGE / "sealed-image.sh"
    RELEASE_JSON = ROOT / "release" / "release.json"

    def release_id(self) -> str:
        return json.loads(self.RELEASE_JSON.read_text(encoding="utf-8"))["release"]

    def dry_run(self, script: pathlib.Path | None = None, **env_extra: str):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env.update(env_extra)
            return subprocess.run(
                ["bash", str(script or self.SCRIPT), "--dry-run",
                 "--out", str(pathlib.Path(tmp) / "out")],
                capture_output=True, text=True, timeout=60, env=env,
            )

    def test_the_plan_names_the_baked_release_as_the_lines_release(self) -> None:
        release = self.release_id()
        result = self.dry_run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("release      %s (the measured line's bb.release, "
                      "from release/release.json)" % release, result.stdout)
        self.assertIn("release document", result.stdout)

    def test_an_override_that_disagrees_with_the_baked_release_is_refused(self) -> None:
        release = self.release_id()
        wrong = "2026.11.1" if release != "2026.11.1" else "2026.11.2"
        result = self.dry_run(ODILE_BB_RELEASE=wrong)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(wrong, result.stderr)
        self.assertIn(release, result.stderr)
        self.assertIn("must name the release the disk bakes", result.stderr)

    def test_an_override_that_agrees_is_accepted(self) -> None:
        result = self.dry_run(ODILE_BB_RELEASE=self.release_id())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(self.release_id(), result.stdout)

    def test_a_tree_without_the_release_document_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tree = pathlib.Path(tmp)
            (tree / "deploy" / "image").mkdir(parents=True)
            (tree / "installer").mkdir()
            shutil.copy2(ROOT / "installer" / "odile_install.py",
                         tree / "installer" / "odile_install.py")
            script = tree / "deploy" / "image" / "sealed-image.sh"
            shutil.copy2(self.SCRIPT, script)
            result = self.dry_run(script)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("release/release.json is missing", result.stderr)

    def test_the_image_carries_the_signed_release_document(self) -> None:
        text = self.SCRIPT.read_text(encoding="utf-8")
        # The copy list and the two proofs: the signature over the document,
        # and the document naming this installer's bytes.
        self.assertIn("release.json release.json.sig", text)
        self.assertIn('base64 -d "$RELEASE/release.json.sig"', text)
        self.assertIn('install -m 0644 "$RELEASE/release.json" '
                      '"$MNT/usr/local/lib/odile-image/release.json"', text)
        self.assertIn("release/release.json names installer", text)


class UkiPinTests(unittest.TestCase):
    """A production image cannot be built without its pin (ODL-947).

    The cold walk's first image was built with the runbook's commands and no
    `place-pin.sh`: its first boot printed `record skipped (no pinned release at
    /etc/odile/tenant-image.pin)`, the release half never ran, 443 stayed
    closed — and nothing failed. `uki.sh` writes the pin, so it owns placing it
    inside the disk it is given, and it refuses the production shapes that would
    leave the pin outside.
    """

    def image_dir(self, production: bool) -> pathlib.Path:
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="odile-uki-pin-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        boot = tmp / "boot"
        boot.mkdir()
        for name in ("vmlinuz", "initrd.img"):
            (boot / name).write_bytes(b"x")
        newline = chr(10)
        (boot / "cmdline").write_text(
            newline.join(["root=/dev/x seal_id=bench", ""]), encoding="utf-8")
        (boot / "uname").write_text("6.12.0-test" + newline, encoding="utf-8")
        if production:
            sealed = tmp / "sealed"
            sealed.mkdir()
            (sealed / "seal.txt").write_text(newline.join([
                "seal_id=bench",
                "production=yes",
                "bootstrap_key=/odile/luks-bootstrap.key",
                "",
            ]), encoding="utf-8")
        return tmp

    def run_uki(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(IMAGE / "uki.sh")] + list(argv),
                              capture_output=True, text=True, timeout=120)

    def test_a_production_image_without_a_pin_is_refused(self) -> None:
        tmp = self.image_dir(production=True)
        result = self.run_uki("--in", str(tmp), "--sign")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("a production image needs its pin: pass --pin FILE", result.stderr)
        self.assertIn("no Caddy, no /verify, no /first-visit", result.stderr)
        self.assertFalse((tmp / "odile-tenant.efi").exists(),
                         "the refusal must come before the first write")

    def test_a_production_image_refuses_to_leave_its_pin_outside(self) -> None:
        tmp = self.image_dir(production=True)
        result = self.run_uki("--in", str(tmp), "--sign",
                              "--pin", str(tmp / "pin.json"), "--no-place-pin")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--no-place-pin on a production image", result.stderr)
        self.assertFalse((tmp / "pin.json").exists())

    def test_a_production_image_with_a_pin_and_no_disk_is_refused(self) -> None:
        tmp = self.image_dir(production=True)
        result = self.run_uki("--in", str(tmp), "--sign", "--pin", str(tmp / "pin.json"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no " + str(tmp / "odile-tenant-sealed.raw") + " to carry it",
                      result.stderr)

    def test_a_production_dry_run_plans_the_placement(self) -> None:
        tmp = self.image_dir(production=True)
        result = self.run_uki("--in", str(tmp), "--dry-run", "--sign",
                             "--pin", str(tmp / "pin.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("place it inside " + str(tmp / "odile-tenant-sealed.raw"), result.stdout)
        self.assertIn("place-pin.sh", result.stdout)
        self.assertFalse((tmp / "pin.json").exists(), "a dry run writes nothing")

    def test_a_production_dry_run_without_a_pin_plans_the_refusal(self) -> None:
        tmp = self.image_dir(production=True)
        result = self.run_uki("--in", str(tmp), "--dry-run", "--sign")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("refuse: a production image needs --pin", result.stdout)

    def test_a_bench_image_leaves_the_pin_outside(self) -> None:
        """A bench disk has no bootstrap key; firstboot-bench places its pin."""
        tmp = self.image_dir(production=False)
        result = self.run_uki("--in", str(tmp), "--dry-run", "--sign",
                             "--pin", str(tmp / "pin.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("leave the pin outside the disk", result.stdout)


class LoopClaimHostGuardTests(unittest.TestCase):
    """`LoopClaimTests` skips exactly the host `sealed-image.sh` calls damaged."""

    # A container's mount table: cgroup v1 at /sys/fs/cgroup — the line set the
    # script's `grep -q '^cgroup2 /sys/fs/cgroup '` rejects (run 49083957026).
    CGROUP_V1 = """\
proc /proc proc rw,nosuid,nodev,noexec,relatime 0 0
cgroup /sys/fs/cgroup cgroup rw,nosuid,nodev,noexec,relatime 0 0
tmpfs /run tmpfs rw,nosuid,nodev 0 0
"""

    # This host's shape: cgroup2 at /sys/fs/cgroup, which the script accepts.
    CGROUP_V2 = """\
proc /proc proc rw,nosuid,nodev,noexec,relatime 0 0
cgroup2 /sys/fs/cgroup cgroup2 rw,nosuid,nodev,noexec,relatime,nsdelegate 0 0
tmpfs /run tmpfs rw,nosuid,nodev 0 0
"""

    def test_a_cgroup_v1_container_skips(self) -> None:
        reason = loop_claim_host_problem(self.CGROUP_V1)
        self.assertIsInstance(reason, str, "a cgroup-v1 host must skip, not run")
        assert isinstance(reason, str)
        self.assertIn("deploy/image/sealed-image.sh:427-430", reason)
        self.assertIn("not a cgroup2 mount", reason)

    def test_a_cgroup2_host_runs(self) -> None:
        self.assertIsNone(loop_claim_host_problem(self.CGROUP_V2))

    def test_the_class_consults_the_guard_before_it_touches_the_host(self) -> None:
        # A pin on the wiring, not only the predicate: without this the guard
        # could be deleted from `setUpClass` and every test above stay green.
        with mock.patch.object(sys.modules[__name__], "loop_claim_host_problem",
                               return_value="cgroup v1 at /sys/fs/cgroup"):
            with self.assertRaises(unittest.SkipTest) as caught:
                LoopClaimTests.setUpClass()
        self.assertIn("cgroup v1 at /sys/fs/cgroup", str(caught.exception))


class LoopClaimTests(unittest.TestCase):
    """The builder claims one loop device under the suite's own host lock.

    Measured 2026-12-09T04:27Z: `losetup -Pf --show` answered a free number,
    and a concurrent `make check` re-key test detached that device by path
    while the build was formatting `${LOOP}p3` — `Cannot format device
    /dev/loop0p3`, and the 9.5 GB build died 20 minutes in. The canary's
    answer, pinning `/dev/loop100`, then met a leaked loop and printed
    `cannot attach /dev/loop100` (04:47:15Z). The build therefore takes the
    same per-device flock the suite uses (`/var/lock/odile-loop-<name>.lock`),
    holds it from the attach to the detach, and sweeps a leaked loop whose
    backing file is gone. These tests run the real script and kill it at its
    `loop` line, so the claim and the cleanup after a SIGTERM are observed on
    real devices.
    """

    @classmethod
    def setUpClass(cls) -> None:
        # `sealed-image.sh` calls a host without this mount damaged and exits 3
        # at its host check, before the builder prints its `loop` line — the CI
        # container's exact shape (run 49083957026). Ask the script's own
        # predicate first, so the class skips there instead of failing in
        # `_wait_for_luks_open`.
        problem = loop_claim_host_problem(pathlib.Path("/proc/mounts").read_text())
        if problem is not None:
            raise unittest.SkipTest(problem)
        if os.geteuid() != 0:
            raise unittest.SkipTest("sealed-image.sh claims a loop as root")
        if not shutil.which("unshare"):
            raise unittest.SkipTest("the build re-execs through unshare")
        cls.devices = [f"/dev/{entry.name}" for entry in pathlib.Path("/dev").iterdir()
                       if re.fullmatch(r"loop[0-9]+", entry.name)]
        if len(cls.devices) < 2:
            raise unittest.SkipTest("fewer than two loop devices on this host")

    def setUp(self) -> None:
        self.base = pathlib.Path(tempfile.mkdtemp(prefix="odile-loop-claim-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.locks = self.base / "locks"
        self.locks.mkdir()
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                # SIGTERM, not SIGKILL: the builder's EXIT trap is what closes
                # its mapper and detaches its loop. Measured 2026-12-10
                # (t_a7a1bac5): a test that skipped after its first builder had
                # claimed a device left tearDown to SIGKILL that builder, no
                # trap ran, and the mapper the build had just made held the
                # loop; the same leak the MAPPER-before-luksOpen fix removes
                # from the builder was still reachable from the test's own
                # cleanup. The signal goes to the builder's whole session
                # (`_signal_group`): a SIGTERM to the script alone leaves its
                # mkfs/debootstrap children holding the loop.
                self._signal_group(child, signal.SIGTERM)
                # A stopped builder does not act on SIGTERM until it runs
                # again: `test_a_sigterm_while_luks_open_holds_its_mapping…`
                # freezes its build on purpose, and a SIGCONT here is a no-op
                # for every other call.
                child.send_signal(signal.SIGCONT)
                try:
                    child.wait(timeout=300)
                except subprocess.TimeoutExpired:
                    self._signal_group(child, signal.SIGKILL)
                    child.wait(timeout=120)
            for stream in (child.stdout, child.stderr):
                if stream is not None:
                    stream.close()

    @staticmethod
    def _signal_group(child: subprocess.Popen, sig: int) -> None:
        """Signal the builder's whole session, not just the script.

        `_spawn` starts the child in its own session, so the script (which
        re-execs itself through `unshare -m`) and every mkfs/udev/debootstrap
        process it started share the child's process group. Measured
        2026-12-11T12:15Z: a full gate run failed
        `.../right/odile-tenant-sealed.raw survived the builder's exit` because
        a SIGTERM to the script alone left a grandchild holding the device's
        partitions, so `losetup -d` could not release it inside the test's
        wait. The group is the process tree a unit's SIGTERM reaches.
        """
        try:
            os.killpg(child.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    @staticmethod
    def _backing(device: str) -> str:
        try:
            return pathlib.Path(
                f"/sys/block/{pathlib.Path(device).name}/loop/backing_file"
            ).read_text().strip()
        except OSError:
            return ""

    def _lock(self, device: str) -> int | None:
        path = self.locks / f"odile-loop-{pathlib.Path(device).name}.lock"
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(descriptor)
            return None
        return descriptor

    @staticmethod
    def _drop(descriptor: int) -> None:
        # Idempotent: a test may release a device it also registered a cleanup
        # for, and the cleanup runs again at teardown.
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(descriptor)
        except OSError:
            pass

    def _out(self, name: str) -> pathlib.Path:
        out = self.base / name
        boot = out / "boot"
        boot.mkdir(parents=True)
        (boot / "vmlinuz").write_bytes(b"kernel bytes\n")
        (boot / "initrd.img").write_bytes(b"initramfs bytes\n")
        snp = out / "bench-snpreport"
        snp.write_text("#!/bin/sh\nexit 0\n")
        snp.chmod(0o755)
        return out

    def _spawn(self, name: str, env_extra: dict | None = None,
               args: tuple = ()) -> tuple[subprocess.Popen, pathlib.Path]:
        out = self._out(name)
        env = dict(os.environ, ODILE_LOOP_LOCK_DIR=str(self.locks),
                   **(env_extra or {}))
        child = subprocess.Popen(
            ["bash", str(IMAGE / "sealed-image.sh"), "--out", str(out),
                 "--rootfs", str(self.base / f"rootfs-{name}"), *args],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                start_new_session=True)
        self.children.append(child)
        return child, out / "odile-tenant-sealed.raw"

    def _read_until(self, child: subprocess.Popen, pattern: str,
                    seconds: float = 300) -> tuple[str, list[str]]:
        """Read the child's lines until `pattern` matches; return (line, printed)."""
        printed: list[str] = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            ready, _, _ = select.select([child.stdout], [], [], 1.0)
            if not ready:
                if child.poll() is not None:
                    break
                continue
            line = child.stdout.readline()
            if not line:
                break
            printed.append(line)
            if re.match(pattern, line):
                return line, printed
        # SIGTERM lets the builder's EXIT trap release the device it may have
        # claimed before this line; SIGKILL here would leak the mapping and the
        # loop and poison the next run (see tearDown). The group is signalled
        # for the same reason as in tearDown.
        self._signal_group(child, signal.SIGTERM)
        try:
            out_err = child.communicate(timeout=300)[1]
        except subprocess.TimeoutExpired:
            self._signal_group(child, signal.SIGKILL)
            out_err = child.communicate(timeout=120)[1]
        self.fail("the builder never printed %r:\n%s\n%s"
                  % (pattern, "".join(printed), out_err))

    def _start(self, name: str,
               args: tuple = ()) -> tuple[subprocess.Popen, str, pathlib.Path]:
        child, raw = self._spawn(name, args=args)
        line, _printed = self._read_until(
            child, r"^(?:loop\s+/dev/loop\d+|wait\s+no free loop device)")
        if line.startswith("wait"):
            # A sibling suite or another seat's rekey run owns every device on
            # the host. The build claims only free ones and says so; that is the
            # host's state, not this tree's, so skip instead of failing on the
            # 300 s `_read_until` timeout (measured 2026-12-10, t_a7a1bac5: a
            # verifier rekey run held loop0/loop1 in the same window).
            self._stop(child)
            self.skipTest("every loop device is bound or held: " + line.strip())
        return child, re.match(r"^loop\s+(/dev/loop\d+)", line).group(1), raw

    def _stop(self, child: subprocess.Popen, signal_first: bool = True) -> None:
        """SIGTERM the build and require it to release its own mapping.

        Measured 2026-12-10 (t_a7a1bac5): the build assigned `MAPPER` only
        *after* `cryptsetup luksOpen`. A SIGTERM that lands while `luksOpen`
        runs is handled at the next command boundary — before that assignment —
        so the EXIT trap saw `MAPPER` empty, closed nothing, and the mapping
        `luksOpen` had just made held `${LOOP}p3` open: `losetup -d` answers 0
        (LO_FLAGS_AUTOCLEAR) and leaves the loop bound. The mapping is named
        after the build's own pid, so a survivor is a leak this test can name
        without knowing which device the build had.

        The signal goes to the builder's whole session (`_signal_group`): the
        script re-execs through `unshare -m` and its children share the group,
        and a SIGTERM to the script alone leaves a grandchild holding the
        device (measured 2026-12-11T12:15Z, this card's gate run).

        The assertion below is only a pin when the signal lands *inside* the
        `luksOpen` window: a `_stop` called at the build's `loop` line (the
        other three tests) signals before `luksOpen` has ever run, so there is
        no mapping to survive and the assertion passes whatever the assignment
        order is. Measured 2026-12-12 (t_c34241cb): with `MAPPER=…` moved back
        below the `luksOpen` line, this class was 3/3 OK against the reverted
        script. `test_a_sigterm_while_luks_open_holds_its_mapping_closes_it`
        is the caller that puts the signal in that window; it passes
        `signal_first=False` because it has already sent its own.
        """
        if signal_first:
            self._signal_group(child, signal.SIGTERM)
        try:
            _out, err = child.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            self._signal_group(child, signal.SIGKILL)
            _out, err = child.communicate(timeout=120)
        mapper = f"/dev/mapper/odile-sealed-{child.pid}"
        deadline = time.monotonic() + 60
        while os.path.lexists(mapper) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(os.path.lexists(mapper),
                         f"{mapper} survived the build's exit:\n{err}")

    @staticmethod
    def _unmap(mapper: str) -> None:
        """Close a mapping a red run left behind, so the host stays clean."""
        subprocess.run(["cryptsetup", "close", pathlib.Path(mapper).name],
                       capture_output=True, text=True)

    @staticmethod
    def _children(child: subprocess.Popen) -> list[tuple[str, list[str]]]:
        """The build's direct children as (pid, argv), straight from the kernel.

        The build sets `PATH=/usr/sbin:/usr/bin:/sbin:/bin` before it runs, so
        a wrapper script on `PATH` cannot intercept a call, and a marker line
        would mean running a copy of the script instead of the shipped bytes.
        The kernel's process table is the record: `children` names them and
        `cmdline` is the call each one is making. It is one small read per
        poll, so the wait below can run often enough to see a `cryptsetup
        status` that lives only a few milliseconds.
        """
        try:
            pids = pathlib.Path(
                f"/proc/{child.pid}/task/{child.pid}/children"
            ).read_text().split()
        except OSError:
            pids = []
        found: list[tuple[str, list[str]]] = []
        for pid in pids:
            try:
                raw = pathlib.Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                continue
            found.append((pid, [word.decode("utf-8", "replace")
                                for word in raw.split(b"\0") if word]))
        return found

    @staticmethod
    def _is_cryptsetup(argv: list[str]) -> bool:
        return bool(argv) and (argv[0] == "cryptsetup"
                              or argv[0].endswith("/cryptsetup"))

    @classmethod
    def _luks_open_children(cls, child: subprocess.Popen) -> list[str]:
        """Pids of the build's own `cryptsetup … luksOpen` children."""
        return [pid for pid, argv in cls._children(child)
                if cls._is_cryptsetup(argv) and "luksOpen" in argv[1:]]

    @staticmethod
    def _kill_luks(pid: str) -> None:
        """Kill a frozen `luksOpen`, so even a red run leaves no loop holder.

        A stopped `cryptsetup` holds `${LOOP}p3` open for ever, and `losetup -d`
        then answers 0 and leaves the device bound; SIGKILL is the one signal a
        stopped process acts on.
        """
        try:
            os.kill(int(pid), signal.SIGCONT)
            os.kill(int(pid), signal.SIGKILL)
        except (ProcessLookupError, ValueError):
            pass

    @staticmethod
    def _state(pid: int) -> str:
        try:
            stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
            return stat.rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return "gone"

    def _wait_for_cleanup_decision(self, child: subprocess.Popen,
                                   seconds: float = 300.0) -> str:
        """Return once the build's cleanup has probed for its mapper.

        `cryptsetup status <name>` is the first thing cleanup's mapper block
        runs, and the answer the old one-shot `break` trusted. Watching for
        that same command (rather than sleeping a guessed number of seconds) is
        what lets the SIGCONT below land *after* the decision: the caller can
        then make a mapping appear in the window the pre-fix script had already
        declared empty. The shipped fix also says `mapper-wait` on its own
        stdout when it starts that wait, and a piped line is the one signal no
        scheduler can miss, so that is checked first; a `sleep 1` or a `losetup`
        child of the shell is the same news for a build whose `status` probe the
        poll missed.

        A build that exits first is reported ("exit"), and that is what bounds
        the wait in practice: cleanup runs `udevadm settle` and `sync` before
        its mapper block, and on a loaded host those can take a while. The plain
        deadline is the backstop, and its failure carries a timeline of what the
        build was doing, so a red run explains itself instead of reading as a
        slow host.
        """
        deadline = time.monotonic() + seconds
        started = time.monotonic()
        samples: list[str] = []
        next_sample = started
        while time.monotonic() < deadline:
            for stream in (child.stdout, child.stderr):
                if stream is None:
                    continue
                ready, _, _ = select.select([stream], [], [], 0)
                if not ready:
                    continue
                line = stream.readline()
                if line.startswith("mapper-wait"):
                    # The fixed script says so itself, once, when it starts
                    # waiting for this build's own luksOpen. A piped line cannot
                    # be missed by a scheduler, so this is the guaranteed marker
                    # on the shipped side; the process table below is what the
                    # pre-fix script leaves to be seen.
                    return "announced"
            kids = self._children(child)
            for _pid, argv in kids:
                if self._is_cryptsetup(argv) and "status" in argv[1:]:
                    return "status"
                if argv[:2] == ["sleep", "1"]:
                    return "sleep"
                if argv and (argv[0] == "losetup"
                             or argv[0].endswith("/losetup")):
                    return "losetup"
            now = time.monotonic()
            if now >= next_sample:
                samples.append("%5.1fs state=%s children=%s" % (
                    now - started, self._state(child.pid),
                    [" ".join(argv) for _pid, argv in kids]))
                next_sample = now + 5.0
            if child.poll() is not None:
                return "exit"
            time.sleep(0.001)
        self.fail("cleanup never probed for its mapper in %.0fs:\n  %s"
                  % (seconds, "\n  ".join(samples)))

    def _sweep(self, mapper: str, device: str, raw: pathlib.Path) -> None:
        """Close what a red run left, then detach the loop; require both gone.

        A red pre-fix run leaves a live mapper holding `${LOOP}p3`: `losetup -d`
        answers 0 under LO_FLAGS_AUTOCLEAR and the device stays bound, so the
        close comes first and the detach retries. This is the test's own
        hygiene (the card's DoD 3), and it asserts rather than assumes.
        """
        name = pathlib.Path(mapper).name
        deadline = time.monotonic() + 120
        while os.path.lexists(mapper) and time.monotonic() < deadline:
            subprocess.run(["cryptsetup", "close", name],
                           capture_output=True, text=True)
            time.sleep(0.2)
        deadline = time.monotonic() + 120
        while not self._detached(device, raw, seconds=0.05) \
                and time.monotonic() < deadline:
            subprocess.run(["losetup", "-d", device],
                           capture_output=True, text=True)
            time.sleep(0.2)
        self.assertFalse(os.path.lexists(mapper),
                         f"the test left {mapper} behind")
        self.assertTrue(self._detached(device, raw, seconds=1.0),
                        f"the test left {device} bound")

    def _wait_for_luks_open(self, child: subprocess.Popen,
                            seconds: float = 300) -> None:
        """Return once the build's `cryptsetup luksOpen` child is running."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._luks_open_children(child):
                return
            if child.poll() is not None:
                _out, err = child.communicate()
                self.fail(f"the builder exited (rc={child.returncode}) before "
                          f"`luksOpen` ran:\n{err}")
            time.sleep(0.002)
        self.fail(f"the builder never ran `cryptsetup luksOpen` in {seconds}s")

    def _wait_for_mapper(self, child: subprocess.Popen, mapper: str,
                         seconds: float = 300) -> None:
        """Return once the build's own mapping exists, i.e. inside `luksOpen`.

        `luksOpen` creates the dm device and only then returns, so the moment
        the mapping exists is the last instant before the call ends: the
        mapping is there to be closed, and the `MAPPER=` assignment that a
        reverted script puts after the call has not run yet.
        """
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if os.path.lexists(mapper):
                return
            if child.poll() is not None:
                _out, err = child.communicate()
                self.fail(f"the builder exited (rc={child.returncode}) without "
                          f"mapping {mapper}:\n{err}")
            time.sleep(0.001)
        self.fail(f"{mapper} never appeared in {seconds}s")

    def _detached(self, device: str, raw: pathlib.Path, seconds: float = 60.0) -> bool:
        """True when `device` no longer carries this build's raw file.

        A concurrent suite may re-claim the device the moment the build detaches
        it, so "sysfs is empty" is not the property; "it is not our image" is.
        """
        expected = os.path.realpath(str(raw))
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            current = self._backing(device)
            if not current:
                return True
            try:
                now = os.path.realpath(current.removesuffix(" (deleted)"))
            except OSError:
                now = current
            if now != expected:
                return True
            time.sleep(0.1)
        current = self._backing(device)
        return not current or os.path.realpath(
            current.removesuffix(" (deleted)")) != expected

    def _leak(self, device: str) -> None:
        subprocess.run(["losetup", "-d", device], capture_output=True, text=True)

    def test_the_build_holds_the_suite_s_lock_and_releases_both_on_exit(self) -> None:
        child, device, raw = self._start("one")
        self.addCleanup(self._leak, device)
        self.assertIn(device, self.devices)
        self.assertTrue(self._backing(device))
        self.assertIsNone(self._lock(device),
                          "the build did not hold the device's host lock")
        # A sibling claim must skip it: the lock is the ownership token.
        other = next(name for name in self.devices if name != device)
        descriptor = self._lock(other)
        self.assertIsNotNone(descriptor)
        self._drop(descriptor)
        self._stop(child)
        self.assertTrue(self._detached(device, raw),
                        f"{device} survived the builder's exit")
        descriptor = self._lock(device)
        self.assertIsNotNone(descriptor, "the device's lock survived the build")
        self._drop(descriptor)

    def test_a_build_waits_for_the_device_a_sibling_holds(self) -> None:
        """Measured 2026-12-09T06:52Z: a full gate held every loop for minutes.

        The claim must not refuse the draw for a transient hold, and it must not
        steal a held device. It waits (the suite's own claim waits 900 s), then
        claims the one the sibling released.
        """
        free = [device for device in self.devices if not self._backing(device)]
        if not free:
            self.skipTest("every loop device is bound on this host")
        held: dict[str, int] = {}
        for device in free:
            descriptor = self._lock(device)
            if descriptor is not None:
                held[device] = descriptor
        for descriptor in held.values():
            self.addCleanup(self._drop, descriptor)
        if not held:
            self.skipTest("no loop device could be locked")
        child, raw = self._spawn("wait-one", {"ODILE_LOOP_CLAIM_WAIT": "90"})
        line, printed = self._read_until(
            child, r"^(wait\s+no free loop device|loop\s+/dev/loop\d+)",
            seconds=120)
        if line.startswith("wait"):
            # Release one device the builder can use; it must take exactly that
            # one and carry on to the build.
            released = next(device for device in held
                            if not self._backing(device))
            self.addCleanup(self._leak, released)
            self._drop(held.pop(released))
            line, _printed = self._read_until(
                child, r"^loop\s+(/dev/loop\d+)\s*$", seconds=120)
            self.assertEqual(
                re.match(r"^loop\s+(/dev/loop\d+)", line).group(1), released)
        else:
            released = re.match(r"^loop\s+(/dev/loop\d+)", line).group(1)
            self.addCleanup(self._leak, released)
        self.assertTrue(self._backing(released),
                        "the builder claimed the device but attached nothing")
        self._stop(child)
        self.assertTrue(self._detached(released, raw))

    def test_two_builders_take_two_devices_and_never_one(self) -> None:
        first, left, left_raw = self._start("left")
        self.addCleanup(self._leak, left)
        second, right, right_raw = self._start("right")
        self.addCleanup(self._leak, right)
        self.assertNotEqual(left, right,
                            "two builders attached the same loop device")
        self.assertIsNone(self._lock(left))
        self.assertIsNone(self._lock(right))
        for child in (first, second):
            self._stop(child)
        for device, raw in ((left, left_raw), (right, right_raw)):
            self.assertTrue(self._detached(device, raw),
                            f"{device} survived the builder's exit")
            descriptor = self._lock(device)
            self.assertIsNotNone(descriptor)
            self._drop(descriptor)

    def test_a_sigterm_while_luks_open_holds_its_mapping_closes_it(self) -> None:
        """The ordering pin: a SIGTERM in the `luksOpen` window leaves no mapping.

        The script names `MAPPER` *before* `cryptsetup luksOpen` (t_a7a1bac5)
        because a SIGTERM is handled where it arrives, not after the call
        returns: bash runs the EXIT trap at once and leaves the foreground
        `cryptsetup` to finish on its own (measured 2026-12-12, t_c34241cb: the
        trap's first line ran ~15 ms after the signal while `luksOpen` still
        had ~2 s to go). A script that assigned `MAPPER` after the call
        therefore never reaches the assignment: cleanup finds it empty, the
        mapping the orphaned `luksOpen` makes survives, and the dm device holds
        `${LOOP}p3` open for good — the loop cannot be detached and says
        "it releases with this process", which is false.

        The other three tests stop the build at its `loop` line, before
        `luksOpen` has run, so they pass on a reverted script: there is no
        mapping to survive. This test lands the signal inside the call, and it
        does so without racing the call: it SIGSTOPs the build as soon as the
        kernel shows its own `cryptsetup … luksOpen` child, waits for the
        mapping that child makes (`/dev/mapper/odile-sealed-<pid>`, named after
        the build's pid), and only then sends SIGTERM. Freezing the shell is
        what makes it deterministic — bash cannot reach the next command while
        it is stopped, so a reverted script's `MAPPER=` assignment is still
        ahead of it when the signal arrives, whether `luksOpen` has 2.4 s or
        7 ms left. (Chasing the mapping with a bare SIGTERM is not enough:
        measured, the mapping appears only ~7 ms before the call returns, and a
        loaded host schedules the test's poll past it.)

        Signalling *before* the mapping exists is a different pin — the one-shot
        `cryptsetup status` in that window missed a mapping the still-running
        `luksOpen` created afterwards, and
        `test_a_sigterm_before_the_mapping_exists_waits_for_its_luks_open`
        freezes the child there.
        """
        # 1G keeps `luksFormat` at seconds and still carries the three
        # partitions; nothing here reads the root filesystem.
        child, device, raw = self._start("mapped", args=("--size", "1G"))
        self.addCleanup(self._leak, device)
        mapper = f"/dev/mapper/odile-sealed-{child.pid}"
        self.addCleanup(self._unmap, mapper)
        self._wait_for_luks_open(child)
        child.send_signal(signal.SIGSTOP)
        # If the freeze landed after the mapping appeared, the poll missed the
        # call and the signal below would prove nothing; say that instead of
        # passing quietly.
        self.assertFalse(os.path.lexists(mapper),
                         "the freeze landed after `luksOpen` made the mapping; "
                         "the poll missed the window")
        self._wait_for_mapper(child, mapper)
        child.send_signal(signal.SIGTERM)
        child.send_signal(signal.SIGCONT)
        self._stop(child, signal_first=False)
        self.assertTrue(self._detached(device, raw),
                        f"{device} survived the builder's exit")

    def test_a_sigterm_before_the_mapping_exists_waits_for_its_luks_open(self) -> None:
        """A SIGTERM *before* the dm device exists must not leak it either.

        `luksOpen` creates its dm device at the end of the call, so for most of
        the call `${MAPPER}` names a device `cryptsetup status` has never heard
        of, while the build's own `cryptsetup` child is running and is about to
        create it. t_7c129987: cleanup's first `cryptsetup status` answered "no
        device", the old mapper block took its `break`, `losetup -d` answered 0
        under LO_FLAGS_AUTOCLEAR and left the loop bound, and the orphaned
        `luksOpen` created `/dev/mapper/odile-sealed-<pid>` after the build had
        exited — a mapper and a loop survived (1 of 3 trials; the review of
        t_c34241cb reproduced it).

        This test makes that window deterministic. It SIGSTOPs the build's own
        `luksOpen` child before the mapping exists (asserted, not assumed),
        sends the shell SIGTERM, waits for cleanup to reach its decision — the
        shipped fix announces `mapper-wait` when it starts waiting, and the
        pre-fix script's own `cryptsetup status` probe (or the `sleep 1` /
        `losetup` children that follow it) is seen in the process table — and
        only then SIGCONTs the child. The child therefore creates the mapping in
        the window the old script had already declared empty; a fixed cleanup
        waits for that mapping or for the child to exit and closes what appears.

        The SIGTERM goes to the shell, never to its process group: a stopped
        `cryptsetup` takes a pending SIGTERM on SIGCONT and would die before
        creating anything, which is the leak-free answer for the wrong reason.
        """
        # 1G keeps `luksFormat` at seconds and still carries the three
        # partitions; nothing here reads the root filesystem.
        child, device, raw = self._start("early", args=("--size", "1G"))
        mapper = f"/dev/mapper/odile-sealed-{child.pid}"
        self.addCleanup(self._sweep, mapper, device, raw)
        self._wait_for_luks_open(child)
        pids = self._luks_open_children(child)
        self.assertEqual(len(pids), 1,
                         f"the build ran one luksOpen; saw {pids}")
        self.addCleanup(self._kill_luks, pids[0])
        self.assertFalse(os.path.lexists(mapper),
                         "the mapper existed before the child was frozen; "
                         "`luksOpen` had already finished")
        os.kill(int(pids[0]), signal.SIGSTOP)
        self.assertFalse(os.path.lexists(mapper),
                         "the freeze landed after `luksOpen` made the mapping; "
                         "the poll missed the window")
        child.send_signal(signal.SIGTERM)
        decision = self._wait_for_cleanup_decision(child)
        self.assertIn(decision, ("announced", "status", "sleep", "losetup"),
                      "the build exited before cleanup probed for its mapper")
        print(f"\ncleanup probed for {mapper} ({decision}); releasing the frozen "
              f"luksOpen child {pids[0]}", flush=True)
        self.assertTrue(pathlib.Path(f"/proc/{pids[0]}").exists(),
                        f"the luksOpen child {pids[0]} was gone before SIGCONT "
                        f"({decision}): nothing was left to create the mapping")
        os.kill(int(pids[0]), signal.SIGCONT)
        # The pin is only a pin if the mapping really appears: a child that
        # never creates it (wrong key, a SIGTERM that reached it) would let the
        # assertions below pass for the wrong reason.
        self._wait_for_mapper(child, mapper)
        _out, err = child.communicate(timeout=300)
        self.assertFalse(os.path.lexists(mapper),
                         f"{mapper} survived the build's exit:\n{err}")
        self.assertTrue(self._detached(device, raw),
                        f"{device} survived the builder's exit")


if __name__ == "__main__":
    unittest.main()
