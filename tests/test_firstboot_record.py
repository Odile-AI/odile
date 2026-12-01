"""The boot record goes to the HQ that issued the seed — measured, not assumed.

ODL-340's bench tenant reported `hq refused (400, bad_record)` and the evidence
read that as "the guest posts to production". The guest's reporter (`post_record`
in `deploy/image/odile-firstboot.py`) posts to the one endpoint its measured
command line names, so this test pins the contract the card's second DoD asks
for: a bench seed (`https://test.odile.fyi/seed`) sends the record to the bench,
a production seed (`https://odile.fyi/seed`, or none at all) sends it to
production, and both use the same route the token was exchanged at.

The bench's refusal was its own state spine: the record is written only once the
row has reached `first_boot` (odilectl/bootrecord.py), and the bench harness
moved the row there *after* the boot. That is a bench-procedure fact, recorded
in the card's evidence; the URL is correct here.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRSTBOOT = ROOT / "deploy" / "image" / "odile-firstboot.py"
TOKEN = "a" * 64

from tests.test_bootrecord import KEY_TEXT  # noqa: E402  (one valid measured key)


def load_firstboot_module():
    spec = importlib.util.spec_from_file_location("firstboot_under_test_record", FIRSTBOOT)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load %s" % FIRSTBOOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measured_line(seed_url: str = "") -> str:
    line = (
        "root=/dev/mapper/root_crypt ro console=tty0 bb.release=2026.11.2"
        " bb.host=odl-test bb.iid=0badc0de"
        " odile.token=" + TOKEN
    )
    return line + (" odile.seed_url=" + seed_url if seed_url else "")


class ReporterEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.firstboot = load_firstboot_module()

    def test_a_bench_seed_is_where_the_record_goes(self) -> None:
        facts = self.firstboot.cmdline_facts(measured_line("https://test.odile.fyi/seed"))
        self.assertEqual(facts["seed_url"], "https://test.odile.fyi/seed")

    def test_a_production_seed_is_unchanged(self) -> None:
        facts = self.firstboot.cmdline_facts(measured_line("https://odile.fyi/seed"))
        self.assertEqual(facts["seed_url"], "https://odile.fyi/seed")

    def test_a_boot_with_no_seed_token_keeps_the_production_default(self) -> None:
        facts = self.firstboot.cmdline_facts(measured_line())
        self.assertEqual(facts["seed_url"], self.firstboot.DEFAULT_SEED_URL)

    def test_the_record_is_posted_to_the_endpoint_it_was_given(self) -> None:
        """One route for both halves: the token's URL is the record's URL."""
        seen: list[tuple[str, dict]] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 (http.server's name)
                length = int(self.headers.get("Content-Length") or 0)
                seen.append((self.path, json.loads(self.rfile.read(length) or b"{}")))
                body = json.dumps({"ok": True, "state": "recorded"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002 (http.server)
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = "http://127.0.0.1:%d/seed" % server.server_address[1]
            line = self.firstboot.report_record(
                {"release": "2026.11.2", "first_visit": "pending", "cmdline": measured_line(url)},
                "SHA256:test", "", token=TOKEN, instance_id="168020b4",
                seed_url=url, log_path=os.devnull, console=True)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.assertIn("recorded", line)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], "/seed")
        self.assertEqual(seen[0][1]["instance_id"], "168020b4")
        self.assertEqual(seen[0][1]["record"]["cmdline"], measured_line(url))


class ReleaseSourceTests(unittest.TestCase):
    """ODL-947: the record names the release this boot measured, not the pin."""

    def setUp(self) -> None:
        self.firstboot = load_firstboot_module()
        self.directory = tempfile.mkdtemp(prefix="odile-firstboot-release-")
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.boot_key = Path(self.directory) / "boot-key.pub"
        self.boot_key.write_text(KEY_TEXT + "\n", encoding="utf-8")
        self.host_key = Path(self.directory) / "host-key.pub"
        self.host_key.write_text(KEY_TEXT + "\n", encoding="utf-8")
        self.first_visit = Path(self.directory) / "first-visit.json"
        self.first_visit.write_text("{}", encoding="utf-8")
        self.pin = Path(self.directory) / "tenant-image.pin"
        self.pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
        self.boot_record = Path(self.directory) / "boot-record.json"
        self.boot_record.write_text(json.dumps({"release": "2026.10.1"}),
                                    encoding="utf-8")
        self.boot_report = Path(self.directory) / "attest.json"
        encoded = base64.b64encode(KEY_TEXT.encode()).decode()
        self.cmdline = (
            "root=/dev/mapper/root_crypt ro console=tty0 bb.host=odl-test"
            " bb.iid=0badc0de bb.key=" + encoded
        )

    def facts(self, *, boot_report: bool = True):
        if boot_report:
            self.boot_report.write_text(json.dumps({"release": "2026.11.23-5"}),
                                        encoding="utf-8")
        return self.firstboot.boot_record_facts(
            self.cmdline, boot_report_path=str(self.boot_report),
            pin_path=str(self.pin), boot_key_path=str(self.boot_key),
            boot_record_path=str(self.boot_record),
            host_key_path=str(self.host_key),
            first_visit_path=str(self.first_visit))

    def test_the_boot_reports_release_wins_over_an_older_pin(self) -> None:
        record, _key, reason, _note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.23-5")

    def test_without_a_boot_report_the_pin_is_the_source(self) -> None:
        record, _key, reason, _note = self.facts(boot_report=False)
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.1")

    def test_without_a_boot_report_or_pin_the_boot_record_is_the_source(self) -> None:
        self.pin.unlink()
        record, _key, reason, _note = self.facts(boot_report=False)
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.10.1")

    def test_a_malformed_boot_report_is_named_not_silently_replaced(self) -> None:
        self.boot_report.write_text(json.dumps({"release": "latest"}), encoding="utf-8")
        record, _key, reason, _note = self.facts(boot_report=False)
        self.assertIsNone(record)
        self.assertIn("boot report", reason)


class InstalledReleaseTests(unittest.TestCase):
    """The record names the release the machine installed (ODL-974 follow-up).

    The measured line's `bb.release=` is a claim; the image carries a signed
    release document that names the release id *and* the installer's SHA-256.
    The record's `release` is the document's id when the document names the
    installer this machine carries, and the line's claim is kept beside it.
    """

    INSTALLER = b"#!/usr/bin/python3\n# the release installer under test\n"

    def setUp(self) -> None:
        self.firstboot = load_firstboot_module()
        self.directory = Path(tempfile.mkdtemp(prefix="odile-firstboot-installed-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.boot_key = Path(self.directory) / "boot-key.pub"
        self.boot_key.write_text(KEY_TEXT + "\n", encoding="utf-8")
        self.host_key = Path(self.directory) / "host-key.pub"
        self.host_key.write_text(KEY_TEXT + "\n", encoding="utf-8")
        self.first_visit = Path(self.directory) / "first-visit.json"
        self.first_visit.write_text("{}", encoding="utf-8")
        self.pin = Path(self.directory) / "tenant-image.pin"
        self.pin.write_text(json.dumps({"release": "2026.11.1"}), encoding="utf-8")
        self.boot_record = Path(self.directory) / "boot-record.json"
        self.boot_record.write_text(json.dumps({"release": "2026.10.1"}),
                                    encoding="utf-8")
        self.boot_report = Path(self.directory) / "attest.json"
        # The line claims an older cut than the image in this fixture carries.
        self.boot_report.write_text(json.dumps({"release": "2026.11.28-1"}),
                                    encoding="utf-8")
        self.release_dir = Path(self.directory) / "odile-image"
        self.release_dir.mkdir()
        self.etc_dir = Path(self.directory) / "etc"
        self.etc_dir.mkdir()
        (self.release_dir / "odile_install.py").write_bytes(self.INSTALLER)
        self.installer_sha = hashlib.sha256(self.INSTALLER).hexdigest()
        self.key_private, self.key_public = self.make_key()
        encoded = base64.b64encode(KEY_TEXT.encode()).decode()
        self.cmdline = (
            "root=/dev/mapper/root_crypt ro console=tty0 bb.host=odl-test"
            " bb.iid=0badc0de bb.release=2026.11.28-1 bb.key=" + encoded
        )
        self.write_document("2026.11.28-3", self.installer_sha)

    def make_key(self) -> tuple[Path, Path]:
        private = Path(self.directory) / "release-key.pem"
        public = Path(self.directory) / "release-key.pub"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519",
                        "-out", str(private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout",
                        "-out", str(public)], check=True, capture_output=True)
        return private, public

    def write_document(self, release: str, installer_sha: str, *,
                       directory: Path | None = None,
                       private: Path | None = None) -> Path:
        path = (directory or self.release_dir) / "release.json"
        document = {
            "schema": 1,
            "product": "odile",
            "release": release,
            "artifacts": {"installer": {"sha256": installer_sha,
                                        "size": len(self.INSTALLER),
                                        "url": "odile_install.py"}},
        }
        body = json.dumps(document, sort_keys=True).encode()
        path.write_bytes(body)
        signed = subprocess.run(
            ["openssl", "dgst", "-sign", str(private or self.key_private), "-out", "-"],
            input=body, capture_output=True, check=True).stdout
        # The `.sig` on disk is base64 wrapped at 76 columns (a 64-byte Ed25519
        # signature is 88 characters, so it is two lines), which is the shape
        # that broke `validate=True` on the first boot of the rebuilt pair.
        encoded = base64.b64encode(signed).decode()
        wrapped = "\n".join(encoded[i:i + 76] for i in range(0, len(encoded), 76))
        Path(str(path) + ".sig").write_text(wrapped + "\n", encoding="utf-8")
        return path

    def facts(self):
        return self.firstboot.boot_record_facts(
            self.cmdline, boot_report_path=str(self.boot_report),
            pin_path=str(self.pin), boot_key_path=str(self.boot_key),
            boot_record_path=str(self.boot_record),
            host_key_path=str(self.host_key),
            first_visit_path=str(self.first_visit),
            release_dir=str(self.release_dir), etc_dir=str(self.etc_dir),
            signing_key=str(self.key_public))

    def test_the_document_names_the_installed_release_and_the_line_is_kept(self) -> None:
        record, _key, reason, note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.28-3")
        self.assertEqual(record["reported_release"], "2026.11.28-1")
        self.assertEqual(record["installer_sha256"], self.installer_sha)
        self.assertTrue(record["release_source"].startswith("image release document"))
        self.assertIn("image installer", record["release_source"])
        self.assertIn("release mismatch", note)
        self.assertIn("2026.11.28-1", note)
        self.assertIn("2026.11.28-3", note)

    def test_the_repositorys_own_release_document_is_believed(self) -> None:
        """The real artefact, in its real on-disk shape.

        `release/release.json.sig` is base64 wrapped at 76 columns, so the
        signature spans two lines. The first boot of this card's rebuilt pair
        read it with `base64.b64decode(..., validate=True)` over the
        strip()-ed text, raised on the interior newline, and recorded the
        measured line's claim instead — this test fails on that code and passes
        on the one that joins the whitespace first.
        """
        repo = Path(__file__).resolve().parent.parent
        sig = (repo / "release" / "release.json.sig").read_text(encoding="utf-8")
        self.assertGreater(sig.count("\n"), 0, "the shipped .sig is not wrapped any more")
        expected = json.loads((repo / "release" / "release.json").read_bytes())
        document = self.firstboot.release_document(
            str(repo / "release" / "release.json"),
            signing_key=str(repo / "installer" / "odile-signing-key.pub"))
        self.assertIsNotNone(document)
        self.assertEqual(document["release"], expected["release"])
        self.assertEqual(document["artifacts"]["installer"]["sha256"],
                         expected["artifacts"]["installer"]["sha256"])

    def test_the_line_is_kept_when_the_document_names_other_bytes(self) -> None:
        self.write_document("2026.11.29-9", "f" * 64)
        record, _key, reason, note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.28-1")
        self.assertEqual(record["reported_release"], "2026.11.28-1")
        self.assertEqual(record["release_source"], "measured line")
        self.assertNotIn("installer_sha256", record)
        self.assertNotIn("release mismatch", note)

    def test_a_tampered_signature_is_not_believed(self) -> None:
        sig = Path(str(self.release_dir / "release.json") + ".sig")
        sig.write_text(base64.b64encode(b"\x00" * 64).decode() + "\n", encoding="utf-8")
        record, _key, reason, _note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.28-1")
        self.assertEqual(record["release_source"], "measured line")

    def test_the_boot_records_installer_names_the_release_after_an_update(self) -> None:
        # The image's copy is gone (an update replaced the installer); the
        # installer's own boot record names the bytes it installed.
        (self.release_dir / "odile_install.py").unlink()
        self.boot_record.write_text(json.dumps({
            "release": "2026.11.28-1", "installer_sha256": self.installer_sha,
        }), encoding="utf-8")
        record, _key, reason, _note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.28-3")
        self.assertIn("boot record", record["release_source"])

    def test_the_installed_document_wins_over_the_images(self) -> None:
        # odile_update writes the machine's own release.json; it names the
        # installer the machine runs, so it is the installed fact.
        self.write_document("2026.11.29-1", self.installer_sha, directory=self.etc_dir)
        record, _key, reason, _note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.29-1")
        self.assertTrue(record["release_source"].startswith("installed release document"))

    def test_an_image_with_no_document_keeps_the_line_and_says_so(self) -> None:
        (self.release_dir / "release.json").unlink()
        (self.release_dir / "release.json.sig").unlink()
        record, _key, reason, note = self.facts()
        self.assertEqual(reason, "")
        assert record is not None
        self.assertEqual(record["release"], "2026.11.28-1")
        self.assertEqual(record["release_source"], "measured line")
        self.assertNotIn("installer_sha256", record)
        self.assertNotIn("release mismatch", note)


if __name__ == "__main__":
    unittest.main()
