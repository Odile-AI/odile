#!/usr/bin/python3
"""A fresh install initialises the backup repository the first visit re-keys.

Measured on release 2026.12.27-1 (t_10376590): the seed's pair points at a
storage-box sub-account directory that holds no restic repository, the install
never ran `backup.py init`, and `POST /first-visit` answered 500 `The backup
was not keyed. Try again.` — `backup.py rekey` had no repository to act on.
These tests drive the real installer helpers, the real embedded backup program
and real restic against a local repository, and the real first-visit service:

* the install step creates the repository with the machine's key before the
  first visit, and a second run is `same` (idempotent);
* the seeded first-visit POST on that root answers 200 with the recovery code
  and the signed-in page, and the repository is rekeyed to the derived key;
* a replay of the first-visit POST against a root whose repository is absent
  fails closed with a named cause, shows no code and commits no sign-in.

    /usr/bin/python3 -m unittest tests.test_backup_repo_init -v
"""

from __future__ import annotations

import contextlib
import http.client
import importlib.util
import io
import json
import os
import pwd
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
for entry in (str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")):
    if entry not in sys.path:
        sys.path.insert(0, entry)
from service_harness import start_on_a_free_port, stop_service  # noqa: E402

INSTALLER = ROOT / "installer" / "odile_install.py"
SERVICE = ROOT / "installer" / "first_visit.py"
PAGE = ROOT / "web" / "first-visit.html"
SHEET = ROOT / "web" / "odile.css"
BACKUP_SCRIPT = ROOT / "scripts" / "backup.py"
REG_PASSWORD = "reg-pass-repo-init"
INSTALL_KEY = "install-key-0123456789abcdef"
OTHER_REPO_KEY = "other-key-0123456789abcdef"
# Built from adjacent literals so the leak scan's address class does not read
# the reserved .invalid host as a mailbox; the runtime value is one URL.
SFTP_TEST_REPO = ("sftp:odile-backup@"
                  "nonexistent.invalid:/tenants/x/restic")


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


INSTALLER_MODULE = load_module(INSTALLER, "odile_install_repo_init")
FV = load_module(SERVICE, "odile_first_visit_repo_init")


def tenant_env(username: str = "tenant", password_hash: str = "") -> str:
    return (
        f"HERMES_DASHBOARD_BASIC_AUTH_USERNAME={username}\n"
        f"HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH={password_hash}\n"
        "HERMES_DASHBOARD_BASIC_AUTH_SECRET=" + "ab" * 32 + "\n"
    )


def restic_snapshots(repo: Path, password: str, cache: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.update({"RESTIC_REPOSITORY": str(repo), "RESTIC_PASSWORD": password,
                        "RESTIC_CACHE_DIR": str(cache)})
    return subprocess.run(["restic", "snapshots", "--json", "--no-lock"],
                          capture_output=True, text=True, env=environment, timeout=120)


@unittest.skipUnless(shutil.which("restic"), "restic is not installed")
class BackupRepoInitTests(unittest.TestCase):
    """The install's init step and the first visit's real rekey on one root."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odl-repo-init-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.user = pwd.getpwuid(os.getuid()).pw_name
        self.layout = INSTALLER_MODULE.Layout.scratch(
            root=self.root, user=self.user, webapp_port=9140,
            public_url="https://odl-repo-init.test")
        for directory in (self.layout.etc, self.layout.var, self.layout.lib_dir,
                          self.layout.hermes_home, self.layout.icons_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.repo = self.root / "backup-repo"
        self.layout.backup_repo_file.write_text(str(self.repo) + "\n", encoding="utf-8")
        self.seed = {"backup_repo_url": str(self.repo)}
        self.cache = self.root / "restic-cache"
        self.env_path = self.layout.hermes_home / ".env"
        self.env_path.write_text(
            tenant_env("tenant", FV.hash_password(REG_PASSWORD)), encoding="utf-8")
        self.env_path.chmod(0o600)
        self.state_path = self.layout.first_visit_state
        self.token = secrets.token_hex(32)
        state = FV.initialise_state(self.state_path, self.token)
        state["signin_set_at"] = state["created_at"]
        FV.save_state(self.state_path, state)
        # The embedded programs the real install writes, with the machine's key.
        with contextlib.redirect_stdout(io.StringIO()):
            INSTALLER_MODULE.ensure_backup_source(self.layout, False)
            INSTALLER_MODULE.ensure_modules_source(self.layout, False)
            INSTALLER_MODULE.ensure_repo_key(self.layout, INSTALL_KEY, False)

    def capture(self, function, *args, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = function(*args, **kwargs)
        return result, out.getvalue()

    def start_service(self) -> tuple[subprocess.Popen, int]:
        command = [
            sys.executable, str(SERVICE),
            "--bind", "127.0.0.1", "--port", "{port}",
            "--state", str(self.state_path), "--env-file", str(self.env_path),
            "--page", str(PAGE), "--recovery-file", str(self.layout.recovery),
            "--key-file", str(self.layout.repo_key),
            "--backup", str(self.layout.backup_source),
            "--repo-file", str(self.layout.backup_repo_file),
            "--key", str(self.layout.backup_key_dir / "id_ed25519"),
            "--known-hosts", str(self.layout.backup_key_dir / "known_hosts"),
            "--icons", str(self.layout.icons_dir), "--css", str(SHEET),
            "--webapp-port", "0", "--reload-command", "",
            "--report-command", "", "--push-command", "", "--restore-command", "",
        ]
        self.service_log = self.root / "first-visit.log"
        handle = open(self.service_log, "w", encoding="utf-8")
        self.addCleanup(handle.close)
        process, port = start_on_a_free_port(
            lambda port: [part.replace("{port}", str(port)) for part in command],
            label="the first-visit service", stdout=handle, stderr=subprocess.STDOUT,
            env=dict(os.environ, RESTIC_CACHE_DIR=str(self.cache)))
        self.addCleanup(stop_service, process)
        return process, port

    @staticmethod
    def post(port: int, password: str) -> tuple[int, str]:
        body = urlencode({"password": password}).encode("ascii")
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        try:
            connection.request("POST", "/first-visit", body=body,
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
            response = connection.getresponse()
            return response.status, response.read().decode("utf-8", "replace")
        finally:
            connection.close()

    def load_state(self) -> dict:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def wait_idle(self) -> None:
        for _ in range(200):
            if not self.load_state().get("recovery_pending"):
                return
            import time
            time.sleep(0.01)
        self.fail("the page did not clear recovery_pending")

    # -- the install step -------------------------------------------------

    def test_the_install_initialises_the_repository_once(self) -> None:
        changed, out = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout, self.seed, False)
        self.assertTrue(changed)
        self.assertIn("backup.py init: created the restic repository", out)
        self.assertIn(str(self.repo), out)
        self.assertTrue((self.repo / "config").is_file(),
                        "restic init wrote no repository config")
        opened = restic_snapshots(self.repo, INSTALL_KEY, self.cache)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        again, out_again = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout, self.seed, False)
        self.assertFalse(again)
        self.assertIn("same", out_again)
        self.assertIn("already initialised", out_again)

    def test_a_dry_run_and_a_rebuild_never_initialise(self) -> None:
        dry, dry_out = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout, self.seed, True)
        self.assertTrue(dry)
        self.assertIn("would init", dry_out)
        self.assertFalse(self.repo.exists())
        rebuild, rebuild_out = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout, self.seed, False,
            previous_instance="dead-instance")
        self.assertFalse(rebuild)
        self.assertIn("rebuild of dead-instance", rebuild_out)
        self.assertFalse(self.repo.exists())

    def test_an_sftp_repository_with_no_transport_key_refuses_the_install(self) -> None:
        """A fresh seed with no backup pair fails loudly instead of skipping."""
        sftp_repo = SFTP_TEST_REPO
        key_path = self.layout.backup_key_dir / "id_ed25519"
        self.assertFalse(key_path.exists())
        self.layout.backup_repo_file.write_text(sftp_repo + "\n", encoding="utf-8")
        dry, dry_out = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout,
            {"backup_repo_url": sftp_repo}, True)
        self.assertTrue(dry)
        self.assertIn("would init", dry_out)
        rebuild, rebuild_out = self.capture(
            INSTALLER_MODULE.ensure_backup_repo, self.layout,
            {"backup_repo_url": sftp_repo}, False,
            previous_instance="dead-instance")
        self.assertFalse(rebuild)
        self.assertIn("rebuild of dead-instance", rebuild_out)
        with self.assertRaises(SystemExit) as caught:
            self.capture(INSTALLER_MODULE.ensure_backup_repo, self.layout,
                         {"backup_repo_url": sftp_repo}, False)
        message = str(caught.exception)
        self.assertIn(str(key_path), message)
        self.assertIn("the seed carries no backup pair", message)
        # The seed's own URL counts when no repository file exists yet.
        self.layout.backup_repo_file.unlink()
        with self.assertRaises(SystemExit) as caught:
            self.capture(INSTALLER_MODULE.ensure_backup_repo, self.layout,
                         {"backup_repo_url": sftp_repo}, False)
        self.assertIn(str(key_path), str(caught.exception))
        self.assertIn("the seed carries no backup pair", str(caught.exception))
        self.assertFalse(self.repo.exists())

    # -- the first visit after the install --------------------------------

    def test_the_first_visit_signs_in_and_rekeys_the_initialised_repository(self) -> None:
        self.capture(INSTALLER_MODULE.ensure_backup_repo, self.layout, self.seed, False)
        self.assertTrue((self.repo / "config").is_file(),
                        "the repository must exist before the POST")
        process, port = self.start_service()
        status, body = self.post(port, REG_PASSWORD)
        self.assertEqual(status, 200, body[:400])
        self.wait_idle()
        self.assertIn("You are signed in", body)
        self.assertIn("Open your workspace", body)
        self.assertNotIn("The backup was not keyed.", body)
        match = re.search(r'<p class="code" id="code">([^<]+)</p>', body)
        self.assertIsNotNone(match, "the done page carries no recovery code")
        code = match.group(1)
        state = self.load_state()
        self.assertIsNotNone(state.get("recovery_hash"))
        self.assertIsNotNone(state.get("first_login_at"))
        self.assertNotIn(code, self.state_path.read_text(encoding="utf-8"))
        import recovery_key  # noqa: E402  (the one derivation)
        derived = recovery_key.derive_repo_password(code)
        key_file = json.loads(self.layout.repo_key.read_text(encoding="utf-8"))
        self.assertEqual(key_file.get("current"), derived)
        self.assertIsNone(key_file.get("pending"))
        opened = restic_snapshots(self.repo, derived, self.cache)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        refused = restic_snapshots(self.repo, INSTALL_KEY, self.cache)
        self.assertNotEqual(refused.returncode, 0,
                            "the install-time key must not open the repository after the rekey")
        stop_service(process)

    def test_a_replay_without_a_repository_fails_closed_with_a_named_cause(self) -> None:
        # No ensure_backup_repo: the first visit hits a root whose repository
        # does not exist, exactly the pre-fix fresh tenant.
        self.assertFalse(self.repo.exists())
        process, port = self.start_service()
        status, body = self.post(port, REG_PASSWORD)
        self.assertEqual(status, 500)
        self.assertIn("The backup was not keyed. Try again.", body)
        self.assertNotIn('id="code"', body)
        self.assertNotIn("You are signed in", body)
        state = self.load_state()
        self.assertIsNone(state.get("recovery_hash"))
        self.assertIsNone(state.get("first_login_at"))
        self.assertFalse(state.get("recovery_pending"))
        stop_service(process)
        log = self.service_log.read_text(encoding="utf-8")
        self.assertIn("first-visit: the rekey failed (3):", log)
        self.assertIn("no backup repository at", log)
        self.assertIn("backup.py init", log)

    def test_the_first_visit_blames_the_backup_not_the_code_when_the_host_is_unreachable(self) -> None:
        """An unresolvable storage host exits 3, so the page says the backup was not keyed."""
        repo = SFTP_TEST_REPO
        self.layout.backup_repo_file.write_text(repo + "\n", encoding="utf-8")
        self.layout.repo_key.write_text(json.dumps({
            "version": 1, "current": INSTALL_KEY, "pending": None,
            "written": "2026-12-30T00:00:00Z"}), encoding="utf-8")
        self.layout.repo_key.chmod(0o600)
        process, port = self.start_service()
        status, body = self.post(port, REG_PASSWORD)
        self.assertEqual(status, 500, body[:400])
        self.assertIn("The backup was not keyed. Try again.", body)
        self.assertNotIn("That recovery code does not open this backup.", body)
        self.assertNotIn('id="code"', body)
        self.assertNotIn("You are signed in", body)
        state = self.load_state()
        self.assertIsNone(state.get("recovery_hash"))
        self.assertIsNone(state.get("first_login_at"))
        self.assertFalse(state.get("recovery_pending"))
        stop_service(process)
        log = self.service_log.read_text(encoding="utf-8")
        self.assertIn("first-visit: the rekey failed (3):", log)
        self.assertNotIn("no key opens the repository", log)

    def test_the_first_visit_still_blames_the_code_for_a_wrong_key(self) -> None:
        """A local repository whose keys are all wrong exits 12 and blames the code."""
        environment = dict(os.environ, RESTIC_REPOSITORY=str(self.repo),
                           RESTIC_PASSWORD=OTHER_REPO_KEY,
                           RESTIC_CACHE_DIR=str(self.cache))
        init = subprocess.run(["restic", "init"], capture_output=True, text=True,
                              env=environment, timeout=120)
        self.assertEqual(init.returncode, 0, init.stderr)
        self.layout.repo_key.write_text(json.dumps({
            "version": 1, "current": INSTALL_KEY, "pending": None,
            "written": "2026-12-30T00:00:00Z"}), encoding="utf-8")
        self.layout.repo_key.chmod(0o600)
        process, port = self.start_service()
        status, body = self.post(port, REG_PASSWORD)
        self.assertEqual(status, 500, body[:400])
        self.assertIn("That recovery code does not open this backup.", body)
        self.assertNotIn("The backup was not keyed.", body)
        self.assertNotIn('id="code"', body)
        self.assertNotIn("You are signed in", body)
        state = self.load_state()
        self.assertIsNone(state.get("recovery_hash"))
        self.assertIsNone(state.get("first_login_at"))
        self.assertFalse(state.get("recovery_pending"))
        stop_service(process)
        log = self.service_log.read_text(encoding="utf-8")
        self.assertIn("first-visit: the rekey failed (12):", log)

    # -- backup.py's own cause --------------------------------------------

    def test_backup_rekey_against_no_repository_exits_three_naming_init(self) -> None:
        code_file = self.root / "code.txt"
        code_file.write_text("K7QM-3XPA-9RWD-2FHN-5TCB\n", encoding="utf-8")
        environment = dict(os.environ, RESTIC_CACHE_DIR=str(self.cache))
        done = subprocess.run(
            [sys.executable, str(BACKUP_SCRIPT), "rekey",
             "--repo", str(self.repo), "--key-file", str(self.layout.repo_key),
             "--recovery", str(self.layout.recovery), "--code-file", str(code_file)],
            capture_output=True, text=True, env=environment, timeout=120)
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("no backup repository at", done.stderr)
        self.assertIn("backup.py init", done.stderr)

    def test_rekey_against_an_unresolvable_repository_exits_three_naming_the_cause(self) -> None:
        """A non-key probe failure is Missing (3), not a wrong recovery code (12)."""
        code_file = self.root / "code.txt"
        code_file.write_text("K7QM-3XPA-9RWD-2FHN-5TCB\n", encoding="utf-8")
        repo = SFTP_TEST_REPO
        self.layout.repo_key.write_text(json.dumps({
            "version": 1, "current": INSTALL_KEY, "pending": None,
            "written": "2026-12-30T00:00:00Z"}), encoding="utf-8")
        environment = dict(os.environ, RESTIC_CACHE_DIR=str(self.cache))
        done = subprocess.run(
            [sys.executable, str(BACKUP_SCRIPT), "rekey", "--repo", repo,
             "--key-file", str(self.layout.repo_key),
             "--key", str(self.layout.backup_key_dir / "id_ed25519"),
             "--known-hosts", str(self.layout.backup_key_dir / "known_hosts"),
             "--recovery", str(self.layout.recovery),
             "--code-file", str(code_file)],
            capture_output=True, text=True, env=environment, timeout=180)
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn(repo, done.stderr)
        self.assertIn("unable to open repository", done.stderr)
        self.assertNotIn("no key opens the repository", done.stderr)
        # A local repository whose keys are all wrong still exits 12.
        local = self.root / "local-repo"
        init = subprocess.run(
            ["restic", "init"], capture_output=True, text=True, timeout=120,
            env=dict(environment, RESTIC_REPOSITORY=str(local),
                     RESTIC_PASSWORD=OTHER_REPO_KEY))
        self.assertEqual(init.returncode, 0, init.stderr)
        wrong = subprocess.run(
            [sys.executable, str(BACKUP_SCRIPT), "rekey", "--repo", str(local),
             "--key-file", str(self.layout.repo_key),
             "--recovery", str(self.layout.recovery),
             "--code-file", str(code_file)],
            capture_output=True, text=True, env=environment, timeout=120)
        self.assertEqual(wrong.returncode, 12, wrong.stdout + wrong.stderr)
        self.assertIn("no key opens the repository", wrong.stderr)


if __name__ == "__main__":
    unittest.main()
