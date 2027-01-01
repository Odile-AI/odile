"""The release a build bakes has one source, and the pin cannot drift from it.

A tenant's measured line carries `bb.release=` and the disk the same build
produces installs `release/release.json`'s release (ODL-974 follow-up,
`deploy/image/sealed-image.sh` derives the line's token from the same
document). `odilectl/recycle.build_pair` therefore refuses a build whose
`release` argument is not the root's — and the pin's `provision_release` *is*
that argument (ODL-398). Two writers can move the two numbers: a release cut
(`tools/recut_release.py`) and an attestation refresh (`odile-verify
--print-pin`, which merges the existing document). Until 2026-12-09 only the
first moved `release.json` and neither moved the pin, so the pin stayed at
2026.11.1 across two dozen cuts and every drawn machine refused to build.

These tests pin the rule from both ends:

* the repository tree must not drift — `make check` reds the moment a cut
  leaves the pin behind, which is the state that stopped the pool;
* the cut writes the pin from the document, preserving every other byte (the
  `releases` map is additive: a tenant on an older Servury image still
  verifies);
* `build_pair` accepts the current tree with the shell steps fixtured, and
  refuses one that bakes another release, naming both numbers;
* both dry runs — `odilectl provision` and the account worker — name the
  release a drawn machine would build before anything is written.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for entry in (str(ROOT), str(ROOT / "tools"), str(ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import recut_release  # noqa: E402  (tools/recut_release.py)
import recovery_kit  # noqa: E402  (scripts/recovery_kit.py)
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_release_pin.py`
    import test_suite_isolation  # noqa: E402

from odilectl import cli, provision, recycle  # noqa: E402
from odilectl.config import Config  # noqa: E402
from odilectl.state import RELEASE_ID_RE  # noqa: E402

RELEASE_DOCUMENT = ROOT / "release" / "release.json"
PIN = ROOT / "odile-verify.pin"
SLUG = "odl-69f886"
KEY_TEXT = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFh7hQkST5vRDolO3yqwCARRugZahMdc+WgR69JsoXG "
    "odile-fixture@example.com"
)

Baked = json.loads(RELEASE_DOCUMENT.read_text(encoding="utf-8"))["release"]
PinDocument = json.loads(PIN.read_text(encoding="utf-8"))
Pinned = PinDocument["provision_release"]
# The id does not move on a re-cut (2026.12.07-2 was cut three times on 7-9
# December with a different installer and manifest each time), so the pin names
# the document's bytes too: the release id alone cannot say which build it is.
BakedSha = hashlib.sha256(RELEASE_DOCUMENT.read_bytes()).hexdigest()
PinnedSha = PinDocument.get("provision_release_sha256")


def write_tree(directory: Path, *, release: str | None = None,
               provision: str | None = None) -> Path:
    """A tree with a release document and a pin, as a cut leaves them.

    Nothing else is copied: every reader here opens exactly these two files, so
    the tree names the two numbers and no build script has to exist.
    """
    (directory / "release").mkdir(parents=True, exist_ok=True)
    document = json.loads(RELEASE_DOCUMENT.read_text(encoding="utf-8"))
    if release is not None:
        document["release"] = release
    (directory / "release" / "release.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    pin = json.loads(PIN.read_text(encoding="utf-8"))
    if provision is not None:
        pin["provision_release"] = provision
    pin["provision_release_sha256"] = hashlib.sha256(
        (directory / "release" / "release.json").read_bytes()
    ).hexdigest()
    (directory / "odile-verify.pin").write_text(
        json.dumps(pin, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return directory


class TempTreeMixin(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.directory = Path(tempfile.mkdtemp(prefix="odile-release-pin-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)

    def tree(self, *, release: str | None = None, provision: str | None = None) -> Path:
        path = self.directory / "tree"
        path.mkdir(exist_ok=True)
        return write_tree(path, release=release, provision=provision)


class TheRepositoryTree(unittest.TestCase):
    """`make check` runs every one of these: a silent drift is a red suite."""

    def test_the_pin_names_the_release_the_build_bakes(self) -> None:
        self.assertEqual(
            recut_release.pin_drift(ROOT), None,
            "the pin's provision_release and release/release.json disagree; "
            "the release cut writes the pin, so run tools/recut_release.py",
        )
        self.assertEqual(Pinned, Baked)

    def test_the_pin_names_the_documents_bytes_not_just_its_id(self) -> None:
        self.assertEqual(PinnedSha, BakedSha,
                         "the pin's provision_release_sha256 is not this tree's "
                         "release document; run tools/recut_release.py")

    def test_the_release_id_is_one_release_id(self) -> None:
        # Both sides are the same namespace: an Odile release id. The pin's
        # `releases` map keys are Servury image ids and stay where they are.
        self.assertRegex(Baked, r"\A[0-9]{4}\.[0-9]{2}\.[0-9]+-[0-9]+\Z")

    def test_the_attestation_entries_stay_additive(self) -> None:
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        for release in ("2026.11.1", "2026.11.2"):
            self.assertIn(release, pin["releases"],
                          "a tenant still on this image must keep verifying")


class TheReleaseCut(TempTreeMixin):
    def test_a_tree_whose_release_document_is_newer_than_the_pin_is_caught(self) -> None:
        # The exact state the card measured: the document moved, the pin did not.
        tree = self.tree(release="2026.12.08-1", provision="2026.11.1")
        drift = recut_release.pin_drift(tree)
        self.assertIsNotNone(drift)
        self.assertIn("2026.12.08-1", drift)
        self.assertIn("2026.11.1", drift)
        self.assertIn("recut_release.py", drift)

    def test_a_pin_without_the_field_is_caught(self) -> None:
        tree = self.tree()
        pin = json.loads((tree / "odile-verify.pin").read_text(encoding="utf-8"))
        del pin["provision_release"]
        (tree / "odile-verify.pin").write_text(json.dumps(pin, indent=2), encoding="utf-8")
        drift = recut_release.pin_drift(tree)
        self.assertIsNotNone(drift)
        self.assertIn("provision_release", drift)

    def test_a_pin_without_the_documents_hash_is_caught(self) -> None:
        tree = self.tree()
        pin = json.loads((tree / "odile-verify.pin").read_text(encoding="utf-8"))
        del pin["provision_release_sha256"]
        (tree / "odile-verify.pin").write_text(json.dumps(pin, indent=2), encoding="utf-8")
        drift = recut_release.pin_drift(tree)
        self.assertIsNotNone(drift)
        self.assertIn("provision_release_sha256", drift)

    def test_the_cut_writes_the_pin_from_the_release_document(self) -> None:
        tree = self.tree(release="2026.12.08-1", provision="2026.11.1")
        before = (tree / "odile-verify.pin").read_bytes()
        written = recut_release.write_provision_release(tree)
        after = (tree / "odile-verify.pin").read_bytes()

        self.assertEqual(written, "2026.12.08-1")
        self.assertIsNone(recut_release.pin_drift(tree))
        document = json.loads(after)
        self.assertEqual(document["provision_release"], "2026.12.08-1")
        # Everything except that one value is byte-identical: the demo record
        # and the additive `releases` map a tenant verifies against.
        self.assertEqual(
            after[after.index(b'"releases"'):], before[before.index(b'"releases"'):]
        )
        kept = {key: value for key, value in document.items()
                if key != "provision_release"}
        self.assertEqual(kept, {key: value for key, value in json.loads(before).items()
                                if key != "provision_release"})

    def test_the_cut_writes_the_documents_hash_beside_the_id(self) -> None:
        tree = self.tree(release="2026.12.08-1", provision="2026.11.1")
        recut_release.write_provision_release(tree)
        pin = json.loads((tree / "odile-verify.pin").read_text(encoding="utf-8"))
        self.assertEqual(pin["provision_release"], "2026.12.08-1")
        self.assertEqual(
            pin["provision_release_sha256"],
            hashlib.sha256((tree / "release" / "release.json").read_bytes()).hexdigest(),
        )
        self.assertIsNone(recut_release.pin_drift(tree))

    def test_a_recut_under_the_same_release_id_is_caught(self) -> None:
        """The id does not move on a re-cut; the bytes do (measured 7-9 December).

        `release/release.json` said 2026.12.07-2 before and after the 19:53Z
        installer re-cut and after the 03:25Z manifest merge, with a different
        installer and manifest each time. An equality on the id alone would pass
        while the build baked other bytes, so the pin carries the document's
        hash and a re-cut without the cut's write is a drift.
        """
        tree = self.tree()
        self.assertIsNone(recut_release.pin_drift(tree))
        document = json.loads((tree / "release" / "release.json").read_text(encoding="utf-8"))
        document["manifest"]["sha256"] = "c8" * 32
        (tree / "release" / "release.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        drift = recut_release.pin_drift(tree)
        self.assertIsNotNone(drift)
        self.assertIn("provision_release_sha256", drift)
        self.assertIn(hashlib.sha256((tree / "release" / "release.json").read_bytes())
                      .hexdigest(), drift)
        # The cut's write repairs it: same id, the new bytes named.
        recut_release.write_provision_release(tree)
        self.assertIsNone(recut_release.pin_drift(tree))

    def test_the_writer_is_idempotent(self) -> None:
        tree = self.tree(release="2026.12.08-1", provision="2026.11.1")
        recut_release.write_provision_release(tree)
        first = (tree / "odile-verify.pin").read_bytes()
        recut_release.write_provision_release(tree)
        self.assertEqual((tree / "odile-verify.pin").read_bytes(), first)


class TheCutOwnsTheDocumentsAuthoredFields(unittest.TestCase):
    """The cut writes the document's two authored fields, never a hand edit.

    Every other field is derived from the tree; `generated_at` and `notes` are
    written by a person and signed. The twelfth cut of `2026.12.09-1`
    (t_5e28a4a5) had to move both — the stamp past the release it supersedes so
    a machine still running the pre-fix updater accepts it, and the notes that
    state the ordering rule — and "no release byte may be edited by hand" means
    the tool takes them as arguments and re-derives the chain around them.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tree = Path(self.tmp.name) / "tree"
        for directory in ("installer", "scripts", "release"):
            (self.tree / directory).mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts" / "manifest.py", self.tree / "scripts" / "manifest.py")
        installer = self.tree / "installer" / "odile_install.py"
        installer.write_text(
            "#!/usr/bin/python3\n"
            "import json\n"
            "print(json.dumps({'audit_sha256': '6d' * 32, 'backup_sha256': '4a' * 32}))\n",
            encoding="utf-8")
        (self.tree / "release" / "manifest.json").write_text(
            json.dumps({"schema": 1, "installer_sha256": "0" * 64}, indent=2) + "\n",
            encoding="utf-8")
        self.document = {
            "schema": 1, "product": "odile", "release": "2026.12.09-1",
            "generated_at": "2026-12-09T03:07:00Z",
            "boot": {"kernel": "6.12.115+deb13.1-amd64"},
            "manifest": {"url": "manifest.json", "sha256": "0" * 64,
                         "signature_url": "manifest.json.sig"},
            "artifacts": {"installer": {"url": "odile_install.py", "sha256": "0" * 64,
                                        "size": 0}},
            "notes": "the eleventh cut",
        }
        (self.tree / "release" / "release.json").write_text(
            json.dumps(self.document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (self.tree / "odile-verify.pin").write_text(
            json.dumps({"schema": 2, "provision_release": "2026.12.09-1",
                        "provision_release_sha256": "0" * 64, "measurement": "m"},
                       indent=2) + "\n", encoding="utf-8")
        self.key = Path(self.tmp.name) / "release-key.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.key)],
                       check=True, capture_output=True)
        os.chmod(self.key, 0o600)
        subprocess.run(["openssl", "pkey", "-in", str(self.key), "-pubout", "-out",
                        str(self.tree / "installer" / "odile-signing-key.pub")],
                       check=True, capture_output=True)

    def cut(self, **options) -> int:
        with mock.patch.object(recut_release, "ROOT", self.tree), \
                contextlib.redirect_stdout(io.StringIO()):
            return recut_release.cut(self.key, **options)

    def document_now(self) -> dict:
        return json.loads((self.tree / "release" / "release.json").read_text(encoding="utf-8"))

    def test_the_cut_writes_the_stamp_and_the_notes_it_is_given(self) -> None:
        code = self.cut(generated_at="2026-12-13T15:30:00Z", notes="a release id orders releases")

        self.assertEqual(code, 0)
        document = self.document_now()
        self.assertEqual(document["generated_at"], "2026-12-13T15:30:00Z")
        self.assertEqual(document["notes"], "a release id orders releases")
        # Every other field is the document's own: the cut derives hashes, it
        # does not re-author the document.
        for field in ("schema", "product", "release", "boot"):
            self.assertEqual(document[field], self.document[field], field)
        self.assertEqual(document["artifacts"]["installer"]["sha256"],
                         hashlib.sha256((self.tree / "release" / "odile_install.py")
                                        .read_bytes()).hexdigest())
        self.assertEqual(document["artifacts"]["installer"]["size"],
                         (self.tree / "release" / "odile_install.py").stat().st_size)
        self.assertEqual(document["manifest"]["sha256"],
                         hashlib.sha256((self.tree / "release" / "manifest.json")
                                        .read_bytes()).hexdigest())

    def test_the_chain_is_one_chain_after_the_cut(self) -> None:
        self.cut(generated_at="2026-12-13T15:30:00Z", notes="the rule")

        document = self.document_now()
        pin = json.loads((self.tree / "odile-verify.pin").read_text(encoding="utf-8"))
        self.assertEqual(pin["provision_release"], document["release"])
        self.assertEqual(pin["provision_release_sha256"],
                         hashlib.sha256((self.tree / "release" / "release.json")
                                        .read_bytes()).hexdigest())
        self.assertIsNone(recut_release.pin_drift(self.tree))
        # Four signed files, four signatures that verify against the tree's key:
        # a cut that moved a byte and not its signature is the failure the tool
        # exists to prevent.
        with mock.patch.object(recut_release, "ROOT", self.tree):
            for name in ("installer/odile_install.py", "release/odile_install.py",
                         "release/manifest.json", "release/release.json"):
                self.assertTrue(
                    recut_release.verify(self.tree / name).startswith("signature: OK"),
                    f"{name} carries no signature over its own bytes")

    def test_without_the_arguments_the_documents_own_fields_stay(self) -> None:
        self.cut()

        document = self.document_now()
        self.assertEqual(document["generated_at"], "2026-12-09T03:07:00Z")
        self.assertEqual(document["notes"], "the eleventh cut")

    def test_a_malformed_stamp_is_refused_before_the_first_write(self) -> None:
        before = (self.tree / "release" / "release.json").read_bytes()
        with self.assertRaises(ValueError) as caught:
            self.cut(generated_at="2026-12-13 15:30")
        self.assertIn("ISO-8601", str(caught.exception))
        self.assertEqual((self.tree / "release" / "release.json").read_bytes(), before)

    def test_notes_with_a_newline_are_refused(self) -> None:
        """The document's notes are one line, like `release --notes` takes."""
        with self.assertRaises(ValueError) as caught:
            self.cut(notes="one line\nand a second")
        self.assertIn("one line", str(caught.exception))


def recording_run(calls, out_dir: Path):
    def run(argv, env=None):
        calls.append([str(item) for item in argv])
        name = Path(str(argv[0])).name
        target = Path(str(argv[argv.index("--out") + 1])) if "--out" in argv else out_dir
        if name == "sealed-image.sh":
            (target / "odile-tenant-sealed.raw").write_bytes(b"disk bytes")
        elif name == "uki.sh":
            (target / "odile-tenant.efi").write_bytes(b"uki bytes")
        return mock.Mock(returncode=0, stdout="", stderr="")
    return run


class BuildFixture(unittest.TestCase):
    """A chroot, a scratch output and a recording RUN: no image is built."""

    def setUp(self) -> None:
        super().setUp()
        self.directory = Path(tempfile.mkdtemp(prefix="odile-release-build-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.chroot = self.directory / "chroot"
        (self.chroot / "usr/local/lib/bb").mkdir(parents=True)
        self.snp = self.chroot / "usr/local/lib/bb/snpreport"
        self.snp.write_bytes(b"servury release snpreport\n")
        self.source = self.directory / "source"
        self.source.mkdir()
        self.out = self.directory / "out"
        self.out.mkdir()
        self.calls: list[list[str]] = []

    def build(self, *, root: Path, release: str, release_sha256: str | None = None,
              pin: Path | None = None):
        values = {"pool_recycle_root": str(root), "reseller_key": "k"}
        if pin is not None:
            values["release_pin"] = str(pin)
        config = Config(Path("/nonexistent/config.yaml"), values)
        line = self.out / "line.txt"
        line.write_text(recycle.compose_line(
            {"interface": "ens18", "ipv4": "203.0.113.87/24",
             "gateway4": "203.0.113.1", "ipv6": "2001:db8::1/64",
             "gateway6": "2001:db8::1", "nameservers": ["1.1.1.1"],
             "suggested_cmdline": (
                 "console=ttyS0,115200"
                 " ip=203.0.113.87::203.0.113.1:255.255.255.0:odl-old:ens18:off"
             )},
            slug=SLUG, server_id="deadbeef",
            public_key=KEY_TEXT, release=release, token="ab" * 32,
            seed_url="https://odile.fyi/seed",
            public_url=f"https://{SLUG}.odile.fyi",
        ), encoding="utf-8")
        with mock.patch.dict(os.environ, {
            "ODILE_BLACKBOX_CHROOT": str(self.chroot),
            "ODILE_BLACKBOX_SOURCE": str(self.source),
        }), mock.patch.object(recycle, "SNPRREPORT_SHA256",
                              hashlib.sha256(self.snp.read_bytes()).hexdigest()), \
                mock.patch.object(recycle, "RUN", recording_run(self.calls, self.out)):
            return recycle.build_pair(config, line=line, release=release,
                                      release_sha256=release_sha256, out=self.out)


# Every program that reads a release id compiles its own copy of the grammar:
# the guest's heartbeat (one source, embedded byte-for-byte in the installer and
# in the shipped copy the release carries), the recovery kit a tenant pastes into
# a fresh disk, the first boot the image runs, and the control plane. One rule
# with several copies, so the copies are compared against
# `odilectl.state.RELEASE_ID_RE` over a corpus — accepts and rejects, both
# directions — rather than one example each. The first four values are real:
# 2026.11.1 is a Servury image id the pin still carries for older machines;
# 2026.12.07-2 is the release this tree bakes (ODL-974 follow-up) and the shape
# the heartbeat and the installer used to drop.
RELEASE_CORPUS = (
    "2026.11.1", "2026.11.2", "2026.12.07-2", "2026.12.04-1", "2026.11.28-3",
    "2026.1.1", "2026.11", "2026.11.1.1", "26.11.1", "2026.13.1",
    "2026.11.1-", "2026.11.1-0", "2026.12.07-2-1", "2026.12.07- 2",
    "latest", "", " 2026.11.1", "2026.11.1 ", "2026.11.1\n",
)


def load_program(path: Path, name: str):
    """Load a script as a module; these programs are scripts, not packages."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves annotations through sys.modules; register first.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def embedded_heartbeat_grammar(path: Path, name: str):
    """The grammar the installer's own bytes carry, not its checkout's copy.

    The installer writes `scripts/heartbeat.py` from `HEARTBEAT_SOURCE` and
    pins its SHA-256, so the grammar a tenant gets is the one inside those
    bytes. Executing the embedded source reads exactly what ships.
    """
    module = load_program(path, name)
    # The tenant installs these bytes as /usr/local/lib/odile/heartbeat.py; the
    # source reads `__file__` to put its own directory and the one above it on
    # sys.path.  These are the paths it would see there.
    namespace = {"__name__": name + "_embedded", "__file__": str(path.parent / "heartbeat.py")}
    exec(compile(module.HEARTBEAT_SOURCE, "<embedded scripts/heartbeat.py>", "exec"),
         namespace)
    return namespace["RELEASE_ID_RE"]


class TheReleaseIdGrammar(unittest.TestCase):
    """One release-id rule; every program that reads an id must agree with it.

    A copy that knows only the Servury image shape (`^\\d{4}\\.\\d{2}(\\.\\d+)?$`)
    drops `2026.12.07-2` — the release a recycled tenant's disk installed — as
    if it were junk: the guest posts no release, or the receiver refuses the
    beat. The comparison is by behaviour over the whole corpus, never by
    matching the pattern's text.
    """

    def copies(self) -> dict:
        return {
            "scripts/heartbeat.py": load_program(
                ROOT / "scripts" / "heartbeat.py", "odile_heartbeat_release_ids",
            ).RELEASE_ID_RE,
            "installer/odile_install.py (embedded heartbeat)": embedded_heartbeat_grammar(
                ROOT / "installer" / "odile_install.py", "odile_installer_release_ids",
            ),
            "release/odile_install.py (embedded heartbeat)": embedded_heartbeat_grammar(
                ROOT / "release" / "odile_install.py", "odile_shipped_release_ids",
            ),
            "deploy/image/odile-firstboot.py": load_program(
                ROOT / "deploy" / "image" / "odile-firstboot.py", "odile_firstboot_release_ids",
            ).RELEASE_ID_RE,
            "scripts/recovery_kit.py": recovery_kit.RELEASE_RE,
            # The updater orders the fleet by this grammar (t_5e28a4a5), so its
            # copy is in the same comparison: a release id it can read but the
            # control plane cannot (or the reverse) is a rule split in two.
            "update/odile_update.py": load_program(
                ROOT / "update" / "odile_update.py", "odile_update_release_ids",
            ).RELEASE_ID_RE,
        }

    def test_every_copy_accepts_exactly_what_the_control_plane_accepts(self) -> None:
        for where, grammar in self.copies().items():
            for value in RELEASE_CORPUS:
                with self.subTest(copy=where, release=value):
                    self.assertEqual(
                        bool(grammar.match(value)),
                        bool(RELEASE_ID_RE.match(value)),
                        f"{value!r} is a release id to {where} and not to "
                        "odilectl.state — the copies are one rule",
                    )


class TheRecoveryKitRelease(unittest.TestCase):
    """The kit prints the release the machine boots: Odile's id, not Servury's.

    The row it renders comes from the pin's `provision_release` (ODL-398), which
    this card's fix makes the build's own release (`2026.12.07-2`). Its grammar
    is compared with every other copy in `TheReleaseIdGrammar`; what only the
    kit can show is the rendered row.
    """

    def test_the_kit_renders_the_release_the_tree_bakes(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = recovery_kit.main([
                "render", "--slug", SLUG, "--ipv4", "203.0.113.120",
                "--instance-id", "srv-fixture0001", "--measurement", "ab" * 48,
                "--release", Baked, "--vcpus", "4",
                "--written-at", "2026-12-09T03:00:00Z",
            ])
        self.assertEqual(code, 0, out.getvalue()[-500:])
        self.assertIn(f"Release:                {Baked}", out.getvalue())


class TheBuild(BuildFixture):
    def test_build_pair_accepts_the_current_tree_without_building(self) -> None:
        pair = self.build(root=ROOT, release=Pinned, release_sha256=PinnedSha)
        self.assertEqual(pair.root, ROOT)
        self.assertEqual(pair.disk_sha, hashlib.sha256(b"disk bytes").hexdigest())
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(str(self.calls[0][0]).startswith(str(ROOT)))
        image = self.calls[1]
        self.assertEqual(image[image.index("--cmdline-file") + 1],
                         str(self.out / "line.txt"))
        line = (self.out / "line.txt").read_text(encoding="utf-8")
        self.assertIn(f"bb.release={Baked}", line)

    def test_a_tree_that_bakes_another_release_is_refused_by_name(self) -> None:
        tree = self.directory / "tree"
        shutil.copytree(ROOT / "release", tree / "release")
        document = json.loads((tree / "release" / "release.json").read_text(encoding="utf-8"))
        document["release"] = "2026.12.08-1"
        (tree / "release" / "release.json").write_text(
            json.dumps(document), encoding="utf-8")
        with self.assertRaises(recycle.RecycleError) as caught:
            self.build(root=tree, release=Pinned)
        self.assertEqual(caught.exception.step, "build")
        self.assertIn("2026.12.08-1", caught.exception.reason)
        self.assertIn(Pinned, caught.exception.reason)
        self.assertEqual(self.calls, [], "a mismatched release must not start a build")

    def test_a_pin_for_another_release_is_not_applied_to_this_build(self) -> None:
        """A reviewed head built beside the running package names another id.

        The pin the recycle falls back to is the package's; when it names a
        different release its hash describes another tree, so only the id
        equality speaks (and the caller passed the pin's own id).
        """
        config = Config(Path("/nonexistent/config.yaml"), {"release_pin": str(PIN)})
        self.assertEqual(recycle.pinned_document_sha256(config, Baked), PinnedSha)
        self.assertIsNone(recycle.pinned_document_sha256(config, "2026.12.04-3"))

    def test_a_recut_under_the_same_id_is_refused_by_name(self) -> None:
        """Same release id, different bytes: the pin names the bytes it saw."""
        tree = self.directory / "recut"
        (tree / "release").mkdir(parents=True)
        document = json.loads(RELEASE_DOCUMENT.read_text(encoding="utf-8"))
        document["manifest"]["sha256"] = "c8" * 32
        (tree / "release" / "release.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        with self.assertRaises(recycle.RecycleError) as caught:
            self.build(root=tree, release=Baked, release_sha256=PinnedSha)
        self.assertEqual(caught.exception.step, "build")
        self.assertIn(PinnedSha, caught.exception.reason)
        self.assertIn(hashlib.sha256(
            (tree / "release" / "release.json").read_bytes()).hexdigest(),
            caught.exception.reason)
        self.assertEqual(self.calls, [], "a changed document must not start a build")


class TheDryRun(TempTreeMixin):
    def setUp(self) -> None:
        super().setUp()
        self.key = self.directory / "odile.pub"
        self.key.write_text(KEY_TEXT + "\n", encoding="utf-8")
        self.state = self.directory / "waitlist.db"

    def dry_run(self, *, root: Path, pin: Path = PIN, state: Path | None = None):
        config = self.directory / "config.yaml"
        config.write_text(
            "".join(f"{key}: {value}\n" for key, value in {
                "provider": "servury",
                "reseller_key": "fixture-key",
                "default_plan_id": "113",
                "default_days": "31",
                "state_db": str(state or self.state),
                "pool_recycle_root": str(root),
                "hetzner_box_id": "709870",
                "hetzner_dir": str(self.directory / "hetzner"),
                "hetzner_keys": str(self.directory / "keys"),
                "seed_backup_pairs": str(self.directory / "seed-backup-pairs.json"),
            }.items()),
            encoding="utf-8",
        )
        config.chmod(0o600)
        out, err = io.StringIO(), io.StringIO()

        def explode(_config):
            raise AssertionError("a dry run must not build a provider")

        code = cli.main(
            ["provision", SLUG, "--key", str(self.key), "--pin", str(pin),
             "--dry-run", "--json", "--config", str(config)],
            provider_factory=explode, stdout=out, stderr=err,
        )
        return code, out.getvalue(), err.getvalue()

    def test_the_dry_run_names_the_release_the_build_would_bake(self) -> None:
        code, out, err = self.dry_run(root=ROOT)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["release"], Pinned)
        self.assertEqual(payload["build_release"], Baked)
        self.assertTrue(payload["release_matches_build"])
        self.assertTrue(payload["release_bytes_match"])
        notes = " ".join(payload["notes"])
        self.assertIn(Baked, notes)
        self.assertIn("bb.release=", notes)
        self.assertIn(PinnedSha, notes)

    def test_the_dry_run_names_a_document_that_moved_under_the_same_id(self) -> None:
        """The 7-9 December re-cuts: same id, different bytes."""
        tree = self.tree()
        document = json.loads((tree / "release" / "release.json").read_text(encoding="utf-8"))
        document["manifest"]["sha256"] = "c8" * 32
        (tree / "release" / "release.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        code, out, err = self.dry_run(root=tree)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["release_matches_build"], payload["build_release"])
        self.assertFalse(payload["release_bytes_match"])
        notes = " ".join(payload["notes"])
        self.assertIn(PinnedSha, notes)
        self.assertIn("refuse", notes.lower())

    def test_the_dry_run_names_the_drift_before_any_write(self) -> None:
        tree = self.tree(release="2026.12.08-1")
        code, out, err = self.dry_run(root=tree)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["build_release"], "2026.12.08-1")
        self.assertFalse(payload["release_matches_build"])
        notes = " ".join(payload["notes"])
        self.assertIn("2026.12.08-1", notes)
        self.assertIn(Pinned, notes)
        self.assertIn("refuse", notes.lower())

    def test_the_dry_run_names_a_build_root_that_cannot_build(self) -> None:
        empty = self.directory / "empty-root"
        empty.mkdir()
        code, out, err = self.dry_run(root=empty)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertIsNone(payload["build_release"])
        notes = " ".join(payload["notes"])
        self.assertIn("release.json", notes)


class TheWorkerDryRun(TempTreeMixin):
    def test_the_worker_dry_run_names_the_release_it_would_build(self) -> None:
        config = Config(Path("/nonexistent/config.yaml"), {
            "state_db": str(self.directory / "waitlist.db"),
            "pool_recycle_root": str(ROOT),
            "release_pin": str(PIN),
        })
        row = {"slug": SLUG, "email": "tester@example.com"}
        lines: list[str] = []
        with mock.patch.object(provision, "_queue_rows", lambda *_a, **_k: [row]), \
                mock.patch.object(provision, "_pending_guest_rows", lambda *_a, **_k: []):
            provision.provision_queue(config, apply=False, out=lines.append)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(SLUG, lines[0])
        self.assertIn(Pinned, lines[0])
        self.assertIn(Baked, lines[0])


if __name__ == "__main__":
    unittest.main()
