#!/usr/bin/python3
"""The release cutter writes the whole bundle, signed pair included.

`update/odile_update.py release` used to write the seven names the release
schema defines and leave `odile_install.py.sig` and `odile-signing-key.pub` to
two hand-run `install` commands (docs/runbooks/update.md §5). A cut that skipped
them produced a bundle a stranger could download but not verify. These tests
hold the cutter to the bundle:

* a cut into an empty directory writes exactly the nine names a full bundle
  carries, the committed signature and key byte for byte, and the signature
  verifies the installer that travels beside it;
* the cut refuses (non-zero, no bundle) when the signature does not verify the
  installer bytes.

Hermetic: a scratch machine under a temp dir, a generated Ed25519 key for the
release documents, and the repository's committed installer pair. No network,
no tenant, no sleeps.

    /usr/bin/python3 -m unittest discover -s tests -p 'test_update_release.py' -v
"""

from __future__ import annotations

import base64
import contextlib
import functools
import http.server
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "update" / "odile_update.py"
INSTALLER = ROOT / "installer" / "odile_install.py"
INSTALLER_SIG = ROOT / "installer" / "odile_install.py.sig"
PUBLISHED_KEY = ROOT / "installer" / "odile-signing-key.pub"

# The names a full cut writes: the three artifacts and the two documents with
# their signatures (seven), the optional Webapp bundle (eight), and the signed
# pair that makes the download verifiable on its own (§3, nine).
BUNDLE_FILES = {
    "release.json", "release.json.sig",
    "manifest.json", "manifest.json.sig",
    "odile_install.py", "odile_install.py.sig",
    "skills.tar.gz", "webapp.tar.gz",
    "odile-signing-key.pub",
}

try:  # `unittest discover -s tests` imports test modules top-level.
    from test_flow import CORE_RELEASE_FILES
except ImportError:  # `-m unittest tests.test_update_release` imports a package.
    from tests.test_flow import CORE_RELEASE_FILES


def load_update():
    """The cutter as the command line loads it: a script, not a package."""
    spec = importlib.util.spec_from_file_location("odile_update_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve the module here
    spec.loader.exec_module(module)
    return module


class ReleaseCut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.update = load_update()
        self.root = self.update._self_test_root(self.base)
        # The exported installer must be the committed one: the repository's
        # signature is made over those bytes, which is the pair under test.
        shutil.copyfile(INSTALLER, self.root / "bootstrap" / "odile_install.py")
        # ...and the root must carry the bytes that installer writes. The
        # committed installer embeds `scripts/backup.py`, so its pin is that
        # file's sha256; a root with other bytes is the drifted state the cut
        # now refuses (see the contradiction test below).
        shutil.copyfile(ROOT / "scripts" / "backup.py",
                        self.root / "usr/local/lib/odile/backup.py")
        self.layout = self.update.resolve_layout(self.root, "tester")
        self.manifest = self.update._self_test_manifest(
            self.layout, generated_at="2026-11-10T00:00:00Z")
        self.manifest_path = self.base / "manifest.json"
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.key = self.base / "release-key.pem"
        subprocess.run([self.update.openssl(), "genpkey", "-algorithm", "ED25519",
                        "-out", str(self.key)], check=True, capture_output=True)
        os.chmod(self.key, 0o600)
        self.out = self.base / "bundle"

    def tearDown(self):
        self.tmp.cleanup()

    def cut(self, **overrides):
        options = dict(release_id="2026.11.10-1", boot_kernel=os.uname().release,
                       out_dir=self.out, generated_at="2026-11-10T00:10:00Z",
                       key=self.key, with_webapp=True)
        options.update(overrides)
        manifest_path = options.pop("manifest_path", self.manifest_path)
        return self.update.build_release(self.layout, manifest_path, **options)

    def test_a_full_cut_writes_the_nine_file_bundle(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            document = self.cut()

        names = {path.name for path in self.out.iterdir()}
        self.assertEqual(names, BUNDLE_FILES)
        self.assertEqual(len(names), 9)
        # tests/test_flow.py serves CORE_RELEASE_FILES from release/; the cut
        # must produce every one of them without a manual install afterwards.
        self.assertLessEqual(set(CORE_RELEASE_FILES), names)
        self.assertNotIn("odile-signing-key.pub", CORE_RELEASE_FILES,
                         "the key is a copy beside the core names, not a schema artifact")

        # The two copies are the committed pair, byte for byte.
        self.assertEqual((self.out / "odile_install.py.sig").read_bytes(),
                         INSTALLER_SIG.read_bytes())
        self.assertEqual((self.out / "odile-signing-key.pub").read_bytes(),
                         PUBLISHED_KEY.read_bytes())

        # The signature that travels verifies the installer that travels, and
        # the installer is the one release.json names.
        signature = self.update.signature_bytes(
            (self.out / "odile_install.py.sig").read_bytes(), "odile_install.py.sig")
        self.assertTrue(self.update.verify_bytes(
            (self.out / "odile_install.py").read_bytes(), signature,
            self.out / "odile-signing-key.pub"))
        self.assertEqual(document["artifacts"]["installer"]["sha256"],
                         self.update.sha256_file(self.out / "odile_install.py"))

        # One line for each copy: a silent copy is a bundle nobody can audit.
        copy_lines = [line for line in output.getvalue().splitlines()
                      if line.startswith("copy")]
        self.assertEqual(len(copy_lines), 2, copy_lines)
        self.assertTrue(any("odile_install.py.sig" in line for line in copy_lines))
        self.assertTrue(any("odile-signing-key.pub" in line for line in copy_lines))

    def test_a_signature_that_does_not_verify_refuses_the_cut(self):
        # A real 64-byte signature with one byte moved: base64-valid, wrong.
        raw = bytearray(base64.b64decode(INSTALLER_SIG.read_text(encoding="ascii")))
        raw[0] ^= 0x01
        bad = self.base / "bad.sig"
        bad.write_bytes(self.update.signature_file_bytes(bytes(raw)))
        real = self.update.installer_pair_paths
        self.update.installer_pair_paths = lambda layout: (bad, PUBLISHED_KEY)
        try:
            with self.assertRaises(self.update.UpdateError) as caught:
                self.cut()
        finally:
            self.update.installer_pair_paths = real
        self.assertEqual(caught.exception.code, self.update.EXIT_BAD_SIGNATURE)
        self.assertFalse(self.out.exists(), "a refused cut created the bundle directory")

    def test_a_backup_pin_that_is_not_this_roots_program_refuses_the_cut(self):
        """The manifest row and the root's backup.py must be the same bytes."""
        data = dict(self.manifest)
        data["backup_sha256"] = "0" * 64
        wrong = self.base / "backup-wrong.json"
        wrong.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        with self.assertRaises(self.update.UpdateError) as caught:
            self.cut(manifest_path=wrong)
        self.assertEqual(caught.exception.code, self.update.EXIT_BAD_INPUT)
        self.assertIn("backup_sha256", str(caught.exception))
        self.assertFalse(self.out.exists())

    def test_a_row_the_shipped_installer_contradicts_refuses_the_cut(self):
        """A candidate root can carry the old program under a new installer.

        An installer-only update replaces `/usr/local/bin/odile-install.sh` and
        never runs it, so the root keeps the backup program the *old* installer
        wrote while the installer beside it pins the new one. `manifest.py
        build` records the installed file, so the row is the old program; a
        full cut from that root would ship an installer that writes bytes the
        manifest does not name. The cutter refuses and names both.
        """
        program = self.root / "usr/local/lib/odile/backup.py"
        program.write_bytes(program.read_bytes() + b"# drifted\n")
        manifest = self.update._self_test_manifest(
            self.layout, generated_at="2026-11-10T00:00:00Z")
        self.assertEqual(manifest["backup_sha256"], self.update.sha256_file(program),
                         "the fixture is not the state this test claims")
        drifted = self.base / "manifest-drifted-program.json"
        drifted.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
        pin = self.update.installer_backup_pin(INSTALLER)
        self.assertIsNotNone(pin, "the committed installer no longer answers --manifest")
        self.assertNotEqual(manifest["backup_sha256"], pin)

        with self.assertRaises(self.update.UpdateError) as caught:
            self.cut(manifest_path=drifted)
        self.assertEqual(caught.exception.code, self.update.EXIT_BAD_INPUT)
        message = str(caught.exception)
        self.assertIn("backup_sha256", message)
        self.assertIn(manifest["backup_sha256"][:12], message)
        self.assertIn(pin[:12], message)
        self.assertFalse(self.out.exists(), "a refused cut created the bundle directory")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    """A static release server with no access log in the test output."""

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        pass


class Ordering(unittest.TestCase):
    """The updater's order rule, pinned to the pair measured on 2026-12-13.

    `main`'s signed record went backwards in time at the v3.13 merge. The
    release the demo tenant had installed — `2026.12.07-2`, generated
    `2026-12-11T03:00:00Z` — is *by id* older than the v3.13 release,
    `2026.12.09-1`, generated `2026-12-09T03:07:00Z`, whose signed notes say it
    supersedes it. A stamp-only comparison refuses the later release as a
    downgrade (`exit 5`) and any tenant on `2026.12.07-2` hit that refusal.

    The rule the updater applies now: **a release id orders releases; the
    order's day and series are numbers, not text.** A stamp orders cuts of one
    id, because a re-cut keeps the id (`2026.12.07-2` was cut three times on
    7-9 December with different bytes). A record whose id does not parse falls
    back to the stamp alone, which is the rule a machine installed before the
    id grammar existed needs.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.update = load_update()
        self.etc = Path(self.tmp.name) / "etc"
        self.etc.mkdir()
        self.layout = SimpleNamespace(etc=self.etc)

    def installed(self, release: str, generated_at: str) -> None:
        (self.etc / "release.json").write_text(
            json.dumps({"release": release, "generated_at": generated_at}),
            encoding="utf-8")

    def refusal(self, release: str, generated_at: str, allow: bool = False) -> str | None:
        try:
            self.update.check_ordering(release, generated_at, self.layout, allow)
        except self.update.UpdateError as exc:
            self.assertEqual(exc.code, self.update.EXIT_REFUSED, str(exc))
            return str(exc)
        return None

    def test_the_measured_pair_is_not_a_downgrade(self):
        """2026.12.09-1 at 03:07Z over an installed 2026.12.07-2 at 03:00Z (later)."""
        self.installed("2026.12.07-2", "2026-12-11T03:00:00Z")
        self.assertIsNone(self.refusal("2026.12.09-1", "2026-12-09T03:07:00Z"))

    def test_a_genuinely_older_release_is_still_refused(self):
        self.installed("2026.12.09-1", "2026-12-13T12:00:00Z")
        sentence = self.refusal("2026.11.28-3", "2026-11-28T16:05:00Z")
        self.assertTrue(sentence, "a genuinely older release was accepted")
        assert sentence is not None  # narrowed for the assertions below
        for fragment in ("2026.11.28-3", "2026.12.09-1", "--allow-downgrade"):
            self.assertIn(fragment, sentence)

    def test_an_older_id_is_a_downgrade_even_with_a_newer_stamp(self):
        """The id is the release's name: the stamp cannot buy it a later place."""
        self.installed("2026.12.09-1", "2026-12-09T03:07:00Z")
        self.assertIsNotNone(self.refusal("2026.12.07-2", "2026-12-11T03:00:00Z"))

    def test_an_earlier_cut_of_the_same_id_needs_the_flag(self):
        """A re-cut keeps the id, so the stamp orders the two cuts of it."""
        self.installed("2026.12.09-1", "2026-12-13T12:00:00Z")
        self.assertIsNotNone(self.refusal("2026.12.09-1", "2026-12-09T03:07:00Z"))
        self.assertIsNone(self.refusal("2026.12.09-1", "2026-12-09T03:07:00Z", allow=True))

    def test_the_same_id_and_stamp_is_current(self):
        self.installed("2026.12.09-1", "2026-12-09T03:07:00Z")
        self.assertIsNone(self.refusal("2026.12.09-1", "2026-12-09T03:07:00Z"))

    def test_the_day_and_series_compare_as_numbers(self):
        """Text order says '2026.12.10-1' < '2026.12.9-1' and '…-10' < '…-2'."""
        self.installed("2026.12.9-1", "2026-12-12T12:00:00Z")
        self.assertIsNone(self.refusal("2026.12.10-1", "2026-12-09T03:07:00Z"))
        self.installed("2026.12.07-2", "2026-12-12T12:00:00Z")
        self.assertIsNone(self.refusal("2026.12.07-10", "2026-12-09T03:07:00Z"))

    def test_a_record_without_a_parseable_id_falls_back_to_the_stamp(self):
        self.installed("prototype-1", "2026-12-11T03:00:00Z")
        self.assertIsNotNone(self.refusal("2026.12.09-1", "2026-12-09T03:07:00Z"))

    def test_a_machine_with_no_record_is_not_refused(self):
        self.assertIsNone(self.refusal("2026.11.28-3", "2026-11-28T16:05:00Z"))


@unittest.skipUnless(os.geteuid() == 0, "the guest commands write outside a temp dir only as root")
class GuestFixture(unittest.TestCase):
    """A scratch root, a fixture release server and the guest's own CLI."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.update = load_update()
        self.root = self.update._self_test_root(self.base)
        shutil.copyfile(INSTALLER, self.root / "bootstrap" / "odile_install.py")
        # A root the committed installer could have produced: the program bytes
        # the installer pins, so the cut's cross-check has nothing to refuse.
        shutil.copyfile(ROOT / "scripts" / "backup.py",
                        self.root / "usr/local/lib/odile/backup.py")
        self.layout = self.update.resolve_layout(self.root, "tester")
        self.manifest = self.update._self_test_manifest(
            self.layout, generated_at="2026-11-10T00:00:00Z")
        self.key = self.base / "release-key.pem"
        subprocess.run([self.update.openssl(), "genpkey", "-algorithm", "ED25519",
                        "-out", str(self.key)], check=True, capture_output=True)
        os.chmod(self.key, 0o600)
        self.pub = self.base / "release-key.pub"
        subprocess.run([self.update.openssl(), "pkey", "-in", str(self.key), "-pubout",
                        "-out", str(self.pub)], check=True, capture_output=True)
        self.servers: list[http.server.ThreadingHTTPServer] = []

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()
        self.tmp.cleanup()

    def publish(self, manifest: dict, name: str, *, release_id: str = "2026.11.10-1",
                generated_at: str = "2026-11-10T00:10:00Z") -> str:
        out = self.base / name
        path = self.base / f"{name}.json"
        path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.update.build_release(self.layout, path, release_id=release_id,
                                      boot_kernel=os.uname().release, out_dir=out,
                                      generated_at=generated_at, key=self.key)
        handler = functools.partial(QuietHandler, directory=str(out))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/release.json"

    def check(self, url: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "check", "--root", str(self.root),
             "--user", "tester", "--release-url", url, "--pubkey", str(self.pub)],
            capture_output=True, text=True)

    def installed(self, release: str, generated_at: str) -> None:
        """What the machine's `/etc/odile/release.json` records: the last applied cut."""
        (self.root / "etc/odile/release.json").write_text(
            json.dumps({"schema": 1, "product": "odile", "release": release,
                        "generated_at": generated_at, "boot": {"kernel": os.uname().release},
                        "manifest": {"url": "manifest.json", "sha256": "0" * 64}}),
            encoding="utf-8")


class GuestCheckTests(GuestFixture):
    """The guest's `check` names the backup program, or says the release does not.

    The manifest is the carrier: `release.json` names the manifest by sha256 and
    the guest verifies that signature, so the new row travels inside the signed
    manifest. A manifest built before the row existed still verifies — the field
    is optional — and `check` prints a warning instead of refusing, so the
    published release keeps working until the next cut carries the row.
    """

    def test_check_names_the_backup_program(self):
        result = self.check(self.publish(self.manifest, "with-backup"))
        self.assertEqual(result.returncode, 0, result.stderr)
        prefix = self.manifest["backup_sha256"][:12]
        self.assertIn(f"backup {prefix}", result.stdout)
        self.assertNotIn("warn", result.stdout + result.stderr)

    def test_a_manifest_without_the_row_is_warned_about_not_refused(self):
        older = dict(self.manifest)
        older.pop("backup_sha256")
        result = self.check(self.publish(older, "without-backup"))
        self.assertEqual(result.returncode, 0, result.stderr)
        output = result.stdout + result.stderr
        self.assertIn("warn", output)
        self.assertIn("backup_sha256", output)

    def test_apply_dry_run_warns_about_the_same_row(self):
        """`apply` shares `load_release`, so the warning is not `check`-only."""
        older = dict(self.manifest)
        older.pop("backup_sha256")
        url = self.publish(older, "without-backup-dry")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "apply", "--dry-run", "--root", str(self.root),
             "--user", "tester", "--release-url", url, "--pubkey", str(self.pub)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("backup_sha256", result.stderr)
        self.assertIn("dry run      nothing written", result.stdout)

    def test_a_malformed_row_is_refused(self):
        bad = dict(self.manifest)
        bad["backup_sha256"] = "not-a-sha256"
        with self.assertRaises(self.update.UpdateError) as caught:
            self.update.validate_manifest(bad)
        self.assertEqual(caught.exception.code, self.update.EXIT_INCONSISTENT)
        self.assertIn("backup_sha256", str(caught.exception))

    def test_check_reports_a_machine_whose_program_drifted(self):
        """The row is a release fact; the machine's file is a machine fact.

        `check` used to print the release's value while a machine carrying
        other bytes still passed, because `verify_installed` has no row for the
        program: `apply` never rewrites it, so it can never converge by
        refusing. The drift is reported, with both values named, and the plan
        is still printed (exit 0).
        """
        url = self.publish(self.manifest, "drift")
        program = self.root / "usr/local/lib/odile/backup.py"
        program.write_bytes(program.read_bytes() + b"# one line more\n")
        drifted = self.update.sha256_file(program)
        self.assertNotEqual(drifted, self.manifest["backup_sha256"])

        result = self.check(url)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = result.stdout + result.stderr
        self.assertIn(f"backup {drifted[:12]}", output)
        self.assertIn(self.manifest["backup_sha256"][:12], output)
        self.assertIn("drifted", output)

        # `apply` prints the plan through the same routine, so its dry run says
        # the same thing and writes nothing.
        dry = subprocess.run(
            [sys.executable, str(SCRIPT), "apply", "--dry-run", "--root", str(self.root),
             "--user", "tester", "--release-url", url, "--pubkey", str(self.pub)],
            capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("drifted", dry.stderr)
        self.assertIn("dry run      nothing written", dry.stdout)


@unittest.skipUnless(os.geteuid() == 0, "the guest commands write outside a temp dir only as root")
class OrderingCheckTests(GuestFixture):
    """The card's acceptance through the guest's own CLI, on a fixture root.

    The machine records the release the demo tenant had (`2026.12.07-2`,
    generated `2026-12-11T03:00:00Z`). The release that carries v3.13 is
    `2026.12.09-1`, generated two days earlier. `check` must print the plan and
    exit 0 without `--allow-downgrade`; a genuinely older release must still be
    refused with exit 5. `check` takes no downgrade flag at all, so the
    acceptance sentence is exactly this test.
    """

    def test_the_v313_release_plans_over_an_installed_2026_12_07_2(self):
        self.installed("2026.12.07-2", "2026-12-11T03:00:00Z")
        url = self.publish(self.manifest, "v313", release_id="2026.12.09-1",
                           generated_at="2026-12-09T03:07:00Z")
        result = self.check(url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("release      2026.12.09-1 (generated 2026-12-09T03:07:00Z)",
                      result.stdout)
        self.assertIn("available    2026.12.07-2 → 2026.12.09-1", result.stdout)

    def test_a_genuinely_older_release_is_refused_with_exit_5(self):
        self.installed("2026.12.09-1", "2026-12-13T12:00:00Z")
        url = self.publish(self.manifest, "older", release_id="2026.11.28-3",
                           generated_at="2026-11-28T16:05:00Z")
        result = self.check(url)
        self.assertEqual(result.returncode, self.update.EXIT_REFUSED,
                         result.stdout + result.stderr)
        self.assertIn("error: release 2026.11.28-3", result.stderr)
        self.assertIn("--allow-downgrade", result.stderr)
        self.assertEqual(result.stdout, "", "a refused check printed a plan")


if __name__ == "__main__":
    unittest.main()
