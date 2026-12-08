#!/usr/bin/python3
"""The machine's key file, and the proof that no recovery file is in the flow.

v3.12 made the repository password a function of the one recovery code; v3.13
(``docs/architecture/ADR-backup.md``) removes the file that carried it.  The
machine still needs the key every night, so it lives in
``/etc/odile/repo-key`` — one root-only file, written at the three key moments
and read by the backup unit.  This test pins three things:

1. the key file's own contract (0600, atomic, current/pending, refused shapes);
2. the precedence against a legacy ``/etc/odile/recovery.txt``, which is read
   only on a machine that has not migrated;
3. the no-file flow: a rebuilt machine derives the key from the code and needs
   no recovery file anywhere — and the ADR that decides it names every writer
   the tree still has, and the two page tests the builder must land.

    /usr/bin/python3 -m unittest tests.test_repo_key -v
"""

from __future__ import annotations

import importlib.util
import json
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import recovery_key  # noqa: E402
import repo_key  # noqa: E402

ADR = ROOT / "docs" / "architecture" / "ADR-backup.md"
CODE = "K7QM-3XPA-9RWD-2FHN-5TCB"
DERIVED = "7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA"
INSTALL_PASSWORD = "A" * 32


class TheKeyFile(unittest.TestCase):
    """One root-only file, two keys at most, no grammar."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="odile-repo-key-")
        self.path = Path(self.directory.name) / "repo-key"

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_a_written_key_reads_back_with_the_restic_reader(self) -> None:
        repo_key.write(self.path, DERIVED)
        self.assertEqual(repo_key.current_key(self.path), DERIVED)

    def test_the_file_is_0600_root_only(self) -> None:
        repo_key.write(self.path, DERIVED)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_the_write_leaves_no_temp_file_behind(self) -> None:
        repo_key.write(self.path, DERIVED)
        names = sorted(item.name for item in Path(self.directory.name).iterdir())
        self.assertEqual(names, ["repo-key"])

    def test_the_install_password_is_a_valid_current_key(self) -> None:
        """The first key on a fresh machine is the 32-character install one."""
        repo_key.write(self.path, INSTALL_PASSWORD)
        self.assertEqual(repo_key.current_key(self.path), INSTALL_PASSWORD)

    def test_pending_is_written_but_never_read_as_current(self) -> None:
        """The rekey's retry slot: a nightly run must never pick it up."""
        repo_key.write(self.path, INSTALL_PASSWORD, pending=DERIVED)
        self.assertEqual(repo_key.current_key(self.path), INSTALL_PASSWORD)
        self.assertEqual(repo_key.read(self.path).pending, DERIVED)

    def test_promote_makes_the_pending_key_current_and_clears_it(self) -> None:
        repo_key.write(self.path, INSTALL_PASSWORD, pending=DERIVED)
        self.assertEqual(repo_key.promote(self.path), DERIVED)
        keys = repo_key.read(self.path)
        self.assertEqual((keys.current, keys.pending), (DERIVED, None))

    def test_promote_without_a_pending_key_is_a_no_op(self) -> None:
        repo_key.write(self.path, DERIVED)
        self.assertEqual(repo_key.promote(self.path), DERIVED)
        self.assertEqual(repo_key.current_key(self.path), DERIVED)

    def test_a_short_key_is_refused_at_write(self) -> None:
        with self.assertRaises(repo_key.KeyFileError):
            repo_key.write(self.path, "short")

    def test_a_key_with_whitespace_is_refused_at_write(self) -> None:
        with self.assertRaises(repo_key.KeyFileError):
            repo_key.write(self.path, "A" * 20 + " " + "B" * 20)

    def test_a_plain_recovery_file_at_the_key_path_is_refused(self) -> None:
        """The file is not a recovery file: its grammar must not parse here."""
        self.path.write_text(
            "Odile recovery file\nBackup password: %s\n" % DERIVED,
            encoding="utf-8")
        with self.assertRaises(repo_key.KeyFileError):
            repo_key.read(self.path)

    def test_a_wrong_version_is_refused(self) -> None:
        self.path.write_text(json.dumps({"version": 2, "current": DERIVED}),
                             encoding="utf-8")
        with self.assertRaises(repo_key.KeyFileError):
            repo_key.read(self.path)


class ThePrecedence(unittest.TestCase):
    """The key file wins; the legacy file is read only before a migration."""

    def test_the_key_file_wins_when_both_carry_a_key(self) -> None:
        self.assertEqual(repo_key.choose(DERIVED, INSTALL_PASSWORD),
                         (DERIVED, "key-file"))

    def test_a_legacy_file_is_read_when_the_key_file_has_none(self) -> None:
        self.assertEqual(repo_key.choose(None, INSTALL_PASSWORD),
                         (INSTALL_PASSWORD, "recovery-file"))

    def test_no_key_anywhere_names_both_places(self) -> None:
        with self.assertRaises(repo_key.KeyMissing) as caught:
            repo_key.choose(None, None)
        message = str(caught.exception)
        self.assertIn("/etc/odile/repo-key", message)
        self.assertIn("recovery file", message)


def section(text: str, start: str, stop: str) -> str:
    begin = text.index(start)
    return text[begin:text.index(stop, begin)]


class NoFileInTheFlow(unittest.TestCase):
    """The rebuilt machine, and the ADR that says the file retires."""

    def test_a_rebuilt_machine_needs_only_the_code(self) -> None:
        """Code → P → key file → restic, with no recovery file anywhere."""
        with tempfile.TemporaryDirectory(prefix="odile-no-file-") as directory:
            key_file = Path(directory) / "repo-key"
            recovery_file = Path(directory) / "recovery.txt"
            self.assertFalse(recovery_file.exists())
            password = recovery_key.derive_repo_password(CODE)
            repo_key.write(key_file, password)
            chosen, source = repo_key.choose(repo_key.current_key(key_file), None)
            self.assertEqual(chosen, DERIVED)
            self.assertEqual(source, "key-file")
            self.assertFalse(recovery_file.exists())

    def test_the_key_file_is_not_a_recovery_file(self) -> None:
        """No tenant, repository, host key, certificate, key block or prose."""
        with tempfile.TemporaryDirectory(prefix="odile-no-file-") as directory:
            path = Path(directory) / "repo-key"
            repo_key.write(path, DERIVED)
            text = path.read_text(encoding="utf-8")
        for marker in ("Odile recovery file", "Backup password:", "Tenant:",
                       "Repository:", "Host key", "Read-only key",
                       "Certificate", "restic", "keep it", "Lose it"):
            self.assertNotIn(marker, text)
        self.assertEqual(json.loads(text)["current"], DERIVED)

    def test_the_adr_retires_the_file_and_names_every_renderer(self) -> None:
        """A renderer the ADR does not name is a writer the cut would miss."""
        adr = ADR.read_text(encoding="utf-8")
        self.assertRegex(adr, r"(?m)^\| 8 December 2026 \| v3\.13 \|")
        retirement = section(adr, "**Retiring the recovery file.**",
                             "**Tests.**")
        found = []
        for path in sorted(list((ROOT / "installer").glob("*.py"))
                           + list((ROOT / "deploy" / "image").glob("*.py"))):
            if "Odile recovery file" in path.read_text(encoding="utf-8"):
                found.append(path.relative_to(ROOT).as_posix())
        # The builder deletes these three; until then, each is named as retiring.
        # A fourth renderer anywhere in the two build trees fails here.
        self.assertLessEqual(set(found), {"deploy/image/recovery-seed.py",
                                          "installer/first_visit.py",
                                          "installer/odile_install.py"})
        for name in found:
            self.assertIn(name, retirement)
        for symbol in ("render_recovery", "compose_recovery", "_download_file",
                       "_recover_file"):
            self.assertIn(symbol, retirement)

    def test_the_adr_names_the_two_page_tests_the_builder_must_land(self) -> None:
        adr = ADR.read_text(encoding="utf-8")
        spec = section(adr, "**Tests.**", "**Migration.**")
        self.assertIn("test_the_first_visit_serves_no_download", spec)
        self.assertIn("test_the_rebuilt_machine_restores_with_the_code_and_no_paste",
                      spec)
        self.assertRegex(adr, r"(?m)^\| 8 December 2026 \| v3\.13 \|")


if __name__ == "__main__":
    unittest.main()
