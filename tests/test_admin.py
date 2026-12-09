#!/usr/bin/python3
"""The console's first action: re-point an account's address (ODL-582).

Medium tests: the real `app.py` on a loopback socket, a throwaway database,
outbox, session key and admin-email file. No machine is ordered, nothing is
delivered and no live store is touched; the transcripts and renders in
docs/evidence/a6-repoint.md are the run record.

What is pinned here, in the card's own words:

* only the admin account reaches the page and the action; a signed-in
  non-admin gets 403 and the database does not move;
* the action rewrites the account's email, leaves `email_verified_at` null
  until the new email confirms, writes the actor, the previous email and
  the time to the admin log, and leaves `accounts.password_hash` and
  `accounts.recovery_hash` untouched;
* the account page says "confirm your new email" until the confirmation is
  spent, and the confirmation does not queue a second provision;
* `/forgot` still works for the account under the old email, because it
  needs the email as the name and the code as the credential;
* a notice is queued to the old email and the confirmation to the new one;
  losing the old-email message (a bounce) does not block the change;
* no `accounts` column becomes a value the guest's own gate accepts;
* ODL-965: every action the console can take leaves exactly one line in the
  append-only log, with a non-empty actor and an ISO-8601 time, and the table
  is the rebuilt shape (nullable `account_id` with `ON DELETE SET NULL`, the
  two address columns nullable, `detail` JSON) whose rebuild keeps every row
  and id; a line survives its account, and the console shows the last fifty
  read-only with no control that could edit or remove one.

    /usr/bin/python3 -m unittest tests.test_admin -v
"""

from __future__ import annotations

import base64
import email
import hashlib
import html
from html.parser import HTMLParser
import http.client
import json
import os
import re
import shlex
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from email import policy as email_policy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402

SIGN_IN = "a long enough password"
NEW_SIGN_IN = "a different long password"
ADMIN = "admin@example.com"
TRIAL_START = "2026-11-20T09:00:00Z"
TRIAL_END = "2026-12-04T09:00:00Z"
RECOVERY_CODE = "M3XK9PVT2QWR7HCL5BSD"

CONFIRM_HEAD = "Confirm your new email."
CONFIRM_LINE = "Your account stays as it is until you open it"
CHANGED = "The email is changed."
FORBIDDEN_HEAD = "Not here."


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# The console runs `odilectl destroy` as root through one sudoers rule
# (ODL-964). These tests replace that argv whole: the fixture records the
# arguments the console built and answers the destroy's JSON, so the HTTP-level
# behaviour is measured without a provider, a machine or a root credential.
FAKE_DESTROY = '''#!/usr/bin/python3
"""The console's destroy, recorded: arguments to a log, one JSON answer."""
import json
import os
import sys
from pathlib import Path

log = Path(os.environ["ODILE_DESTROY_LOG"])
with log.open("a", encoding="utf-8") as handle:
    handle.write(json.dumps({"argv": sys.argv[1:]}) + "\\n")
mode_file = os.environ.get("ODILE_DESTROY_MODE") or ""
mode = Path(mode_file).read_text(encoding="utf-8").strip() if mode_file else "ok"
if mode == "fail":
    print(json.dumps({
        "ok": False,
        "command": "destroy",
        "dry_run": False,
        "error": ("destroy: dns.delete failed for odl-test: "
                  "the account is suspended (HTTP 409)"),
    }))
    sys.exit(4)
choice = "keep30"
if "--backup-choice" in sys.argv:
    choice = sys.argv[sys.argv.index("--backup-choice") + 1]
print(json.dumps({
    "ok": True,
    "command": "destroy",
    "dry_run": False,
    "slug": sys.argv[1] if len(sys.argv) > 1 else "",
    "backup_choice": choice,
    "backup": {},
}))
'''


def request(port: int, method: str, path: str, body: str | None = None,
            *, cookie: str | None = None, origin: str | None = None,
            headers: dict | None = None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    sent = {"Content-Type": "application/x-www-form-urlencoded",
            "Connection": "close"}
    if cookie:
        sent["Cookie"] = cookie
    if origin:
        sent["Origin"] = origin
    for name, value in (headers or {}).items():
        sent[name] = value
    payload = body.encode("utf-8") if body is not None else None
    connection.request(method, path, body=payload, headers=sent)
    response = connection.getresponse()
    data = response.read()
    result = (response.status, dict(response.getheaders()), data)
    connection.close()
    return result


def form(**fields) -> str:
    return urllib.parse.urlencode(fields)


def wait_health(port: int, proc: subprocess.Popen, seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("app.py exited: %s" % proc.stdout.read().decode())
        try:
            status, _headers, _body = request(port, "GET", "/health")
        except OSError:
            time.sleep(0.1)
            continue
        if status == 200:
            return
        time.sleep(0.1)
    raise RuntimeError("app.py did not answer /health")


class AdminBase(unittest.TestCase):
    """One real service per class, a throwaway database, outbox and admin file."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-admin-")
        cls.dir = Path(cls.tmp.name)
        cls.db = cls.dir / "waitlist.db"
        cls.outbox = cls.dir / "outbox"
        cls.admin_file = cls.dir / "admin-email"
        cls.usage_file = cls.dir / "keys-usage.json"
        cls.destroy_log = cls.dir / "destroy-calls.jsonl"
        cls.destroy_mode_file = cls.dir / "destroy-mode"
        cls.destroy_mode_file.write_text("ok", encoding="utf-8")
        cls.destroy_cmd = cls.dir / "fake-destroy.py"
        cls.destroy_cmd.write_text(FAKE_DESTROY, encoding="utf-8")
        cls.destroy_cmd.chmod(0o755)
        cls.port = free_port()
        env = dict(
            os.environ,
            ODILE_BIND="127.0.0.1",
            ODILE_PORT=str(cls.port),
            ODILE_RATE_LIMIT="1000",
            ODILE_DB=str(cls.db),
            ODILE_OUTBOX=str(cls.outbox),
            ODILE_SESSION_KEY_FILE=str(cls.dir / "session.key"),
            ODILE_ATTEST=str(cls.dir / "attestation.json"),
            ODILE_ROADMAP=str(cls.dir / "roadmap.html"),
            ODILE_ACCOUNT_HOST="https://test.odile.fyi",
            ODILE_TENANT_DOMAIN="test.odile.fyi",
            # The three settings this card adds: the admin is a configured
            # address, never a column, and the log is the schema's own table.
            ODILE_ADMIN_EMAIL=ADMIN,
            # ODL-963: the provider's credit snapshot. The service reads this
            # path; a test writes a fixture there.
            ODILE_KEYS_USAGE=str(cls.dir / "keys-usage.json"),
            # ODL-964: the one root verb, replaced by the recorded fixture.
            ODILE_DESTROY_CMD=" ".join(
                shlex.quote(part) for part in (sys.executable, str(cls.destroy_cmd))),
            ODILE_DESTROY_LOG=str(cls.destroy_log),
            ODILE_DESTROY_MODE=str(cls.destroy_mode_file),
        )
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")], env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        wait_health(cls.port, cls.proc)
        cls._counter = 0
        cls.seed_admin_static()
        cls.admin_cookie = cls.sign_in_static(ADMIN)

    @classmethod
    def seed_admin_static(cls) -> None:
        """The admin's own row, seeded before the class's first sign-in."""
        slug = cls.slug_for(ADMIN)
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                "INSERT OR IGNORE INTO tenants (slug, email, ssh_public_key,"
                " state, plan, ipv4, server_id, release, created_at)"
                " VALUES (?, ?, ?, 'invited', 'alpha', '203.0.113.41', ?,"
                " '2026.11.1', ?)",
                (slug, ADMIN, app.throwaway_boot_key(),
                 hashlib.sha256(("server:" + ADMIN).encode()).hexdigest()[:12],
                 TRIAL_START),
            )
            connection.execute(
                "INSERT OR IGNORE INTO accounts (slug, email, password_hash,"
                " recovery_hash, confirm_token_hash, confirm_expires_at,"
                " email_verified_at, trial_started_at, trial_ends_at,"
                " provision_state, server_id, ipv4, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, '203.0.113.41', ?)",
                (slug, ADMIN, app.hash_password(SIGN_IN),
                 app.hash_password(RECOVERY_CODE),
                 hashlib.sha256(("confirm:" + ADMIN).encode()).hexdigest(),
                 "2026-11-21T09:00:00Z", TRIAL_START, TRIAL_START, TRIAL_END,
                 hashlib.sha256(("server:" + ADMIN).encode()).hexdigest()[:12],
                 TRIAL_START),
            )
            connection.commit()
        finally:
            connection.close()

    @classmethod
    def sign_in_static(cls, email_address: str) -> str:
        status, headers, body = request(
            cls.port, "POST", "/signin",
            form(email=email_address, password=SIGN_IN))
        assert status == 303, (status, body[:300])
        return headers["Set-Cookie"].split(";")[0]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def email(self) -> str:
        type(self)._counter += 1
        return "admin-target%d@example.com" % type(self)._counter

    @staticmethod
    def slug_for(email_address: str) -> str:
        return "odl-" + hashlib.sha256(email_address.encode()).hexdigest()[:6]

    def seed_account(self, email_address: str, *, verified: bool = True,
                     recovery: str | None = RECOVERY_CODE,
                     password: str = SIGN_IN, machine: bool = True,
                     provision_state: str = "ready",
                     key_label: str | None = None,
                     key_prefix: str | None = None,
                     tenant_state: str | None = "invited",
                     tenant_machine: bool | str | None = None,
                     tenant_expires_at: str | None = None) -> sqlite3.Row:
        """One account row and its tenant row, in the state the console reads.

        ODL-1005: `tenant_state` is the tenant record's own state — the boot
        record's word, not the order queue's — and `None` seeds no tenant row
        at all, the account whose machine was never registered.
        `tenant_machine` is the id the tenant row holds: `None` follows
        `machine` (the row names the account's own machine), a string seeds a
        *different* id, and `False` seeds a tenant row that names no machine.
        `tenant_expires_at` is the tenant's expiry instant; the Machine cell
        prints its first ten characters, and a null instant prints no date.
        """
        slug = self.slug_for(email_address)
        recovery_hash = app.hash_password(recovery) if recovery else None
        server_id = hashlib.sha256(("server:" + email_address).encode()).hexdigest()[:12]
        if tenant_machine is None:
            tenant_machine = machine
        if tenant_machine is True:
            tenant_server_id: str | None = server_id
        elif tenant_machine is False:
            tenant_server_id = None
        else:
            tenant_server_id = str(tenant_machine)
        connection = self.connect()
        try:
            if tenant_state is not None:
                connection.execute(
                    "INSERT OR IGNORE INTO tenants (slug, email, ssh_public_key, state,"
                    " plan, ipv4, server_id, release, expires_at, created_at)"
                    " VALUES (?, ?, ?, ?, 'alpha', ?, ?, '2026.11.1', ?, ?)",
                    (slug, email_address, app.throwaway_boot_key(), tenant_state,
                     "203.0.113.41" if machine else None,
                     tenant_server_id, tenant_expires_at, TRIAL_START),
                )
            connection.execute(
                "INSERT OR IGNORE INTO accounts (slug, email, password_hash,"
                " recovery_hash, confirm_token_hash, confirm_expires_at,"
                " email_verified_at, trial_started_at, trial_ends_at,"
                " provision_state, provision_queued_at, server_id, ipv4,"
                " key_label, key_prefix, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (slug, email_address, app.hash_password(password), recovery_hash,
                 hashlib.sha256(("confirm:" + email_address).encode()).hexdigest(),
                 "2026-11-21T09:00:00Z", TRIAL_START if verified else None,
                 TRIAL_START, TRIAL_END, provision_state,
                 TRIAL_START if provision_state == "queued" else None,
                 server_id if machine else None,
                 "203.0.113.41" if machine else None,
                 key_label, key_prefix, TRIAL_START),
            )
            connection.commit()
            return connection.execute(
                "SELECT * FROM accounts WHERE email = ?", (email_address,)).fetchone()
        finally:
            connection.close()

    def account(self, email_address: str) -> sqlite3.Row | None:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM accounts WHERE email = ?", (email_address,)).fetchone()
        finally:
            connection.close()

    def account_by_id(self, account_id: int) -> sqlite3.Row:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM accounts WHERE id = ?", (int(account_id),)).fetchone()
        finally:
            connection.close()

    def tenant(self, slug: str) -> sqlite3.Row:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM tenants WHERE slug = ?", (slug,)).fetchone()
        finally:
            connection.close()

    def log_rows(self, account_id: int | None = None) -> list[sqlite3.Row]:
        connection = self.connect()
        try:
            if account_id is None:
                return connection.execute(
                    "SELECT * FROM admin_log ORDER BY id").fetchall()
            return connection.execute(
                "SELECT * FROM admin_log WHERE account_id = ? ORDER BY id",
                (int(account_id),)).fetchall()
        finally:
            connection.close()

    def sign_in(self, email_address: str, password: str = SIGN_IN) -> str:
        status, headers, body = request(
            self.port, "POST", "/signin",
            form(email=email_address, password=password))
        self.assertEqual(status, 303, body[:300])
        return headers["Set-Cookie"].split(";")[0]

    def repoint(self, current: str, new: str, *, cookie: str | None = None,
                origin: str | None = None):
        return request(
            self.port, "POST", "/admin/repoint",
            form(current_email=current, new_email=new),
            cookie=self.admin_cookie if cookie is None else cookie,
            origin=origin)

    def delete(self, email_address: str, choice: str = "keep30", *,
               cookie: str | None = None, origin: str | None = None,
               body: str | None = None):
        payload = form(email=email_address, backup_choice=choice) \
            if body is None else body
        return request(
            self.port, "POST", "/admin/delete", payload,
            cookie=self.admin_cookie if cookie is None else cookie,
            origin=origin)

    def destroy_calls(self) -> list[dict]:
        """The argv the console built for each destroy, oldest first."""
        if not self.destroy_log.exists():
            return []
        return [json.loads(line) for line in
                self.destroy_log.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def destroy_fails(self, yes: bool = True) -> None:
        self.destroy_mode_file.write_text("fail" if yes else "ok", encoding="utf-8")

    def mark_destroyed(self, email_address: str, *, choice: str = "keep30",
                       purge_after: str | None = None,
                       status: str = "reported",
                       last_backup_at: int | None = None) -> None:
        """The machine record the destroy leaves: `destroyed`, with its backup.

        Written before the POST, exactly as `odilectl destroy` writes it by
        the time it returns — the console reads the row the destroy recorded.
        ODL-1035: the row now carries the survey's `status` and
        `last_backup_at`, which is how the notice tells the two states apart.
        """
        slug = self.slug_for(email_address)
        backup = {"repo": "sftp:odile-backup@backup.odile.fyi:data/restic",
                  "keep_until": "2026-12-20T00:00:00Z", "days": 30,
                  "choice": choice, "status": status,
                  "last_backup_at": last_backup_at}
        if purge_after is not None:
            backup["purge_after"] = purge_after
        connection = self.connect()
        try:
            connection.execute(
                "INSERT OR REPLACE INTO tenant_state"
                " (slug, state, detail, created_at, updated_at)"
                " VALUES (?, 'destroyed', ?, ?, ?)",
                (slug, json.dumps({"backup": backup}), TRIAL_START, TRIAL_START))
            connection.commit()
        finally:
            connection.close()

    def queued_confirm(self, account_id: int) -> Path:
        return self.outbox / "confirm" / ("%d.eml" % int(account_id))

    def queued_notices(self, account_id: int) -> list[Path]:
        return sorted((self.outbox / "repoint").glob("%d-*.eml" % int(account_id)))

    def write_usage(self, entries, *, fetched_at: str | None = None,
                    remaining: int | None = 9_750_000_000,
                    limit: int | None = 10_000_000_000) -> dict:
        """One provider snapshot at the path the service reads (ODL-963)."""
        document = {
            "fetched_at": fetched_at or time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "org": {"remaining_nano": remaining, "spend_limit_nano": limit},
            "keys": list(entries),
        }
        self.usage_file.write_text(json.dumps(document), encoding="utf-8")
        return document

    @staticmethod
    def usage_stamp(document: dict) -> str:
        return document["fetched_at"][11:16] + "Z"

    @staticmethod
    def key_entry(slug: str, *, spent: int = 250_000_000,
                  limit: int = 10_000_000_000, prefix: str = "sk-f4d****") -> dict:
        return {
            "slug": slug,
            "label": "odile-" + slug,
            "prefix": prefix,
            "key_id": "key-0001",
            "is_active": True,
            "last_used_at": "2026-11-24T09:24:09Z",
            "spent_nano": spent,
            "spend_limit_nano": limit,
        }

    @staticmethod
    def message(path: Path) -> email.message.Message:
        with open(path, "rb") as handle:
            return email.message_from_bytes(handle.read(), policy=email_policy.default)

    def confirm_token(self, path: Path) -> str:
        message = self.message(path)
        part = message.get_body(("plain",))
        self.assertIsNotNone(part, "the confirmation mail has no plain part")
        assert part is not None
        match = re.search(r"/confirm\?t=([0-9a-f]{64})", part.get_content())
        self.assertIsNotNone(match, "the confirmation mail carries no token link")
        assert match is not None
        return match.group(1)


# ---------------------------------------------------------------------------
# the admin gate


class AdminGateTests(AdminBase):
    def test_a_signed_out_request_goes_to_login(self):
        status, headers, _body = request(self.port, "GET", "/admin")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")

    def test_a_non_admin_gets_403_on_the_page_and_the_action(self):
        target = self.email()
        before = self.seed_account(target)
        cookie = self.sign_in(target)
        status, _headers, body = request(self.port, "GET", "/admin", cookie=cookie)
        self.assertEqual(status, 403, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>%s</h1>" % FORBIDDEN_HEAD, text)
        self.assertNotIn('action="/admin/repoint"', text)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new, cookie=cookie)
        self.assertEqual(status, 403, body[:300])
        self.assertIn(FORBIDDEN_HEAD, body.decode("utf-8"))
        after = self.account(target)
        self.assertEqual(after["email"], target)
        self.assertEqual(before["password_hash"], after["password_hash"])
        self.assertEqual(self.log_rows(int(before["id"])), [])

    def test_a_non_admin_gets_403_on_both_code_routes_and_nothing_moves(self):
        """ODL-966: the mint and the revoke are the console's actions too."""
        target = self.email()
        self.seed_account(target)
        cookie = self.sign_in(target)

        def counts() -> tuple[int, int]:
            connection = self.connect()
            try:
                return (
                    connection.execute(
                        "SELECT count(*) FROM invitation_codes").fetchone()[0],
                    connection.execute(
                        "SELECT count(*) FROM admin_log").fetchone()[0],
                )
            finally:
                connection.close()

        before = counts()
        status, _headers, body = request(
            self.port, "POST", "/admin/codes", form(days="14"), cookie=cookie)
        self.assertEqual(status, 403, body[:300])
        self.assertIn(FORBIDDEN_HEAD, body.decode("utf-8"))
        status, _headers, body = request(
            self.port, "POST", "/admin/codes/revoke", form(prefix="ABCDEFGH"),
            cookie=cookie)
        self.assertEqual(status, 403, body[:300])
        self.assertIn(FORBIDDEN_HEAD, body.decode("utf-8"))
        self.assertEqual(counts(), before,
                         "a non-admin's POST wrote a code or a log line")

    def test_a_cross_site_post_is_refused_even_for_the_admin(self):
        target = self.email()
        self.seed_account(target)
        status, _headers, body = self.repoint(
            target, "new-%s" % target,
            origin="https://evil.example")
        self.assertEqual(status, 403, body[:300])
        self.assertEqual(self.account(target)["email"], target)

    def test_the_admin_page_lists_the_account_and_the_action(self):
        target = self.email()
        self.seed_account(target)
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>The console.</h1>", text)
        self.assertIn(target, text)
        self.assertIn('action="/admin/repoint"', text)
        self.assertIn("Re-point an account's email", text)
        self.assertNotIn("<script", text.lower())
        self.assertIsNone(re.search(
            r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', text))

    def test_the_admin_file_is_the_fallback_when_the_env_is_absent(self):
        # The service reads the env first; the file is the host's path when no
        # service unit change is wanted. Unit-level here: the same normalisation
        # the running service used for its env value.
        self.admin_file.write_text(ADMIN + "\n", encoding="utf-8")
        previous = os.environ.pop("ODILE_ADMIN_EMAIL", None)
        previous_file = os.environ.get("ODILE_ADMIN_EMAIL_FILE")
        os.environ["ODILE_ADMIN_EMAIL_FILE"] = str(self.admin_file)
        try:
            self.assertEqual(app.admin_email(), ADMIN)
        finally:
            if previous is None:
                os.environ.pop("ODILE_ADMIN_EMAIL", None)
            else:
                os.environ["ODILE_ADMIN_EMAIL"] = previous
            if previous_file is None:
                os.environ.pop("ODILE_ADMIN_EMAIL_FILE", None)
            else:
                os.environ["ODILE_ADMIN_EMAIL_FILE"] = previous_file


class SigninLandingTests(AdminBase):
    """ODL-999: the admin's sign-in lands on the console, everyone else's does not.

    Savio asked on 2026-12-04T03:22Z why signing in did not reach `/admin`.
    The bench answered 303 `location: /account` for the admin, `/account` then
    rendered an unverified dead end, and `/admin` with the same cookie was 200
    — so the landing and the gate disagreed. This test pins the pair together:
    the account the sign-in sends to `/admin` is exactly the account the gate
    admits, and no other account is sent there or admitted.
    """

    def test_the_admin_lands_on_the_console_and_every_other_account_on_the_account_page(self):
        non_admin = self.email()
        self.seed_account(non_admin)

        status, headers, body = request(
            self.port, "POST", "/signin", form(email=ADMIN, password=SIGN_IN))
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/admin",
                         "the admin's sign-in did not land on the console")
        admin_cookie = headers["Set-Cookie"].split(";")[0]
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=admin_cookie)
        self.assertEqual(status, 200, body[:300])
        self.assertIn("<h1>The console.</h1>", body.decode("utf-8"))
        status, _headers, body = request(
            self.port, "GET", "/account", cookie=admin_cookie)
        self.assertEqual(status, 200, body[:300])

        status, headers, body = request(
            self.port, "POST", "/signin", form(email=non_admin, password=SIGN_IN))
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/account",
                         "a non-admin's sign-in left /account")
        other_cookie = headers["Set-Cookie"].split(";")[0]
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=other_cookie)
        self.assertEqual(status, 403, body[:300])

        # The bench's row is unverified and the console still admits it. The
        # landing must not grow a verification check the gate does not have.
        admin_row = self.account(ADMIN)
        self.assertIsNotNone(admin_row)
        assert admin_row is not None
        original_verified = admin_row["email_verified_at"]
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE accounts SET email_verified_at = NULL WHERE id = ?",
                (int(admin_row["id"]),))
            connection.commit()
        finally:
            connection.close()

        def restore_verified() -> None:
            connection = self.connect()
            try:
                connection.execute(
                    "UPDATE accounts SET email_verified_at = ? WHERE id = ?",
                    (original_verified, int(admin_row["id"])))
                connection.commit()
            finally:
                connection.close()

        self.addCleanup(restore_verified)
        unverified_row = self.account(ADMIN)
        self.assertIsNotNone(unverified_row)
        assert unverified_row is not None
        self.assertIsNone(unverified_row["email_verified_at"])
        status, headers, body = request(
            self.port, "POST", "/signin", form(email=ADMIN, password=SIGN_IN))
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/admin",
                         "the unverified admin's sign-in left the console")
        unverified_cookie = headers["Set-Cookie"].split(";")[0]
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=unverified_cookie)
        self.assertEqual(status, 200, body[:300])

        # No configured admin means nobody is the admin: every sign-in stays
        # on /account. Unit-level at the seam, like the file fallback above.
        previous = os.environ.pop("ODILE_ADMIN_EMAIL", None)
        previous_file = os.environ.get("ODILE_ADMIN_EMAIL_FILE")
        os.environ["ODILE_ADMIN_EMAIL_FILE"] = str(self.dir / "no-admin-email")
        try:
            self.assertIsNone(app.admin_email())
            self.assertFalse(
                app.is_admin_email(ADMIN),
                "with no configured admin the admin address still passed the "
                "predicate")
        finally:
            if previous is None:
                os.environ.pop("ODILE_ADMIN_EMAIL", None)
            else:
                os.environ["ODILE_ADMIN_EMAIL"] = previous
            if previous_file is None:
                os.environ.pop("ODILE_ADMIN_EMAIL_FILE", None)
            else:
                os.environ["ODILE_ADMIN_EMAIL_FILE"] = previous_file


# ---------------------------------------------------------------------------
# ODL-963: the accounts table's key, credit and console columns


class ConsoleCreditTests(AdminBase):
    """The console's per-account key record and the provider's credit read.

    A live snapshot names the label, the first six characters, the console
    that holds the key and the credit the key has used, with the read's time.
    A missing snapshot is `unknown — nothing read yet`; a stale one is
    `unknown — last read HH:MMZ`; neither is ever a zero. The page is still
    admin-only: the refusal carries none of the new columns.
    """

    def setUp(self) -> None:
        self.usage_file.unlink(missing_ok=True)

    def console(self, cookie: str | None = None):
        status, headers, body = request(
            self.port, "GET", "/admin",
            cookie=self.admin_cookie if cookie is None else cookie)
        return status, headers, body.decode("utf-8")

    @staticmethod
    def visible(markup: str) -> str:
        """The page's text without its tags: what the reader sees, not source.

        The credit's two phrases sit in their own nowrap spans, so a phrase
        assertion belongs on the rendered text; the markup assertions (`href`,
        `rel`, `aria-label`) stay on the source below.
        """
        return re.sub(r"<[^>]+>", "", markup)

    def test_the_console_shows_the_label_prefix_link_and_fresh_credit(self):
        target = self.email()
        row = self.seed_account(
            target, key_label="odile-odl-fresh", key_prefix="sk-f4d****")
        document = self.write_usage([self.key_entry(row["slug"])])

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn(target, text)
        # The key's label and first six characters come from `accounts`.
        self.assertIn("odile-odl-fresh", text)
        self.assertIn("sk-f4d", text)
        # The link is the console that holds the key, in a new tab, with no
        # token and no key; its accessible name is the row's own account, so a
        # page of rows does not read as six links called "Open".
        self.assertIn('href="https://cloud.near.ai"', text)
        self.assertIn('target="_blank"', text)
        self.assertIn('rel="noopener"', text)
        self.assertIn('aria-label="Open the console for %s"' % target, text)
        self.assertNotRegex(text, r"cloud\.near\.ai[^\"']*[?&]")
        # The credit is the provider's own number, with the time of the read.
        self.assertIn(
            "spent $0.25 of $10 at %s" % self.usage_stamp(document),
            self.visible(text))
        # The org's remaining balance appears once, above the table.
        self.assertEqual(text.count("$9.75"), 1)
        self.assertIn(app.KEYS_USAGE_SOURCE, text)
        self.assertNotIn("<script", text.lower())

    def test_a_sub_cent_figure_keeps_every_nano_digit(self):
        # The provider bills in nano-USD (`scale: 9`) and its own console
        # prints `$0.011749728 / $10` for this key; eight decimals would say
        # `$0.01174973`, a rounded figure the operator cannot reconcile.
        target = self.email()
        row = self.seed_account(
            target, key_label="odile-odl-nano", key_prefix="sk-f4d****")
        document = self.write_usage(
            [self.key_entry(row["slug"], spent=11_749_728)])

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("spent $0.011749728 of $10 at %s"
                      % self.usage_stamp(document), self.visible(text))

    def test_a_key_the_last_read_does_not_name_is_unknown_not_zero(self):
        # A key minted after the last read is absent from a fresh snapshot:
        # the page says unknown with the read's time, never $0.
        target = self.email()
        self.seed_account(
            target, key_label="odile-odl-new", key_prefix="sk-new****")
        document = self.write_usage(
            [self.key_entry("odl-someone-else", prefix="sk-old****")])

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("unknown — last read %s" % self.usage_stamp(document),
                      self.visible(text))
        self.assertNotIn("spent $0", self.visible(text))

    def test_a_missing_cache_is_unknown_and_never_zero(self):
        target = self.email()
        self.seed_account(
            target, key_label="odile-odl-missing", key_prefix="sk-f4d****")

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        # No read has happened, so there is no time to name: "never" would be
        # a claim about the future. The note says the same in words.
        self.assertIn("unknown — nothing read yet", self.visible(text))
        self.assertIn(
            "The organization's remaining balance is unknown — "
            "nothing has been read yet.", self.visible(text))
        self.assertIn("odile-odl-missing", text)
        self.assertIn("sk-f4d", text)
        self.assertIn('href="https://cloud.near.ai"', text)
        self.assertNotIn("spent $0", self.visible(text))
        self.assertNotIn("$0 of $10", self.visible(text))

    def test_a_twenty_minute_old_cache_is_unknown_and_never_zero(self):
        target = self.email()
        row = self.seed_account(
            target, key_label="odile-odl-stale", key_prefix="sk-f4d****")
        fetched_at = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 20 * 60))
        document = self.write_usage([self.key_entry(row["slug"])],
                                    fetched_at=fetched_at)

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("unknown — last read %s" % self.usage_stamp(document),
                      self.visible(text))
        self.assertIn("odile-odl-stale", text)
        self.assertNotIn("spent $0", self.visible(text))
        self.assertNotIn("$9.75", text)

    def test_an_account_with_no_key_shows_a_dash_not_a_zero(self):
        target = self.email()
        row = self.seed_account(target, key_label=None, key_prefix=None)
        self.write_usage([self.key_entry("odl-someone-else")])

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("<td>—</td>", text)
        # The machine is still named; only the key/code cells are the dash.
        self.assertIn(">%s<" % row["slug"], text)
        # The key-less row's credit is a dash, never a fabricated $0. A live
        # key from another test may legitimately show `spent $0.25`.
        self.assertNotRegex(text, r"spent \$0(?:\.0+)? of")

    def test_a_non_admin_gets_403_and_sees_none_of_the_new_columns(self):
        target = self.email()
        row = self.seed_account(
            target, key_label="odile-odl-refused", key_prefix="sk-f4d****")
        self.write_usage([self.key_entry(row["slug"])])
        cookie = self.sign_in(target)

        status, _headers, text = self.console(cookie)
        self.assertEqual(status, 403, text[:300])
        self.assertIn("<h1>%s</h1>" % FORBIDDEN_HEAD, text)
        self.assertNotIn("cloud.near.ai", text)
        self.assertNotIn(app.KEYS_USAGE_SOURCE, text)
        self.assertNotIn("odile-odl-refused", text)
        self.assertNotIn("sk-f4d", text)


# ---------------------------------------------------------------------------
# the machine cell (ODL-1005)

BOUND_ACTIVE_AT = "2027-11-27T03:54:12Z"
MACHINE_DEFINITION = (
    "Machine state is the HQ record, not a live read from Servury. Active "
    "means the machine's first visit was recorded and the tenant record names "
    "it; not bound means the account says ready but the tenant record does not "
    "name its machine."
)


def visible(markup: str) -> str:
    """The page's text without its tags: what the reader sees."""
    return re.sub(r"<[^>]+>", "", markup)


def machine_lines(markup: str) -> list[str]:
    """The Machine cell's first line, in row order, as the reader sees it.

    The line carries nowrap spans around the id and the date (BRAND.md's
    numbers bullet), so the boundary below is the slug span that starts the
    cell's second line, and the captured markup is read as text.
    """
    return [visible(line) for line in re.findall(
        r'<span class="machine-line">(.*?)</span>'
        r'<span class="machine-slug">', markup, re.S)]


class MachineCellTests(unittest.TestCase):
    """The Machine cell's first line, one fixture per branch the card names.

    Each row is rendered through the real `render_admin`, so the assertion is
    the text a browser gets: the order queue's word while a machine is being
    ordered or built, the tenant record's word once one is bound, and "not
    bound" when the two records disagree. The slug is the second line of every
    row, without exception.
    """

    @staticmethod
    def row(**fields) -> dict:
        base = {
            "id": 1, "email": "tester@example.com", "slug": "odl-tester",
            "email_verified_at": TRIAL_START, "provision_state": "ready",
            "key_label": None, "key_prefix": None, "server_id": "srv-1",
            "tenant_state": None, "tenant_expires_at": None,
            "tenant_server_id": None,
        }
        base.update(fields)
        return base

    def render(self, rows) -> tuple[str, list[tuple[str, str]]]:
        text = app.render_admin(allowed=True, actor=ADMIN, accounts=rows)
        cells = [(visible(line), slug) for line, slug in re.findall(
            r'<span class="machine-line">(.*?)</span>'
            r'<span class="machine-slug">(.*?)</span>', text, re.S)]
        return text, cells

    def test_every_first_line_branch_in_the_cards_order(self):
        bound = {"tenant_server_id": "srv-1"}
        rows = [
            self.row(provision_state="unverified", email_verified_at=None,
                     server_id=None),
            self.row(provision_state="queued", server_id=None),
            self.row(provision_state="building"),
            self.row(provision_state="building", server_id=None),
            self.row(provision_state="failed"),
            self.row(provision_state="failed", server_id=None),
            self.row(tenant_state="active", tenant_expires_at=BOUND_ACTIVE_AT,
                     **bound),
            self.row(tenant_state="active", **bound),
            self.row(tenant_state="installed",
                     tenant_expires_at="2026-12-13T00:00:00Z", **bound),
            self.row(tenant_state="active", tenant_expires_at=BOUND_ACTIVE_AT,
                     tenant_server_id=None),
            self.row(tenant_state="active", tenant_expires_at=BOUND_ACTIVE_AT,
                     tenant_server_id="srv-other"),
            self.row(tenant_state="active", tenant_expires_at=BOUND_ACTIVE_AT,
                     server_id=None),
        ]
        _text, cells = self.render(rows)
        self.assertEqual([line for line, _slug in cells], [
            "\u2014 \u00b7 waiting for confirmation",
            "\u2014 \u00b7 queued",
            "srv-1 \u00b7 building",
            "\u2014 \u00b7 building",
            "srv-1 \u00b7 build failed",
            "\u2014 \u00b7 order failed",
            "srv-1 \u00b7 active to 2027-11-27",
            "srv-1 \u00b7 active",
            "srv-1 \u00b7 installed to 2026-12-13",
            "srv-1 \u00b7 not bound",
            "srv-1 \u00b7 not bound",
            "\u2014 \u00b7 not bound",
        ])
        # The slug is the cell's second line on every row, including the
        # failed ones: it is the identifier an operator traces them by.
        self.assertEqual({slug for _line, slug in cells}, {"odl-tester"})

    def test_the_id_and_the_date_are_unbreakable_tokens(self):
        """BRAND.md's numbers bullet: wrap the line, not the token.

        The cell's first line is inline text that wraps at its spaces; the
        provider id and the tenant's date each sit in a nowrap span, because
        a hyphen inside the date is a break opportunity even at
        `overflow-wrap:normal` (Brand gate round 2).
        """
        text, _cells = self.render([
            self.row(tenant_state="active",
                     tenant_expires_at=BOUND_ACTIVE_AT,
                     tenant_server_id="srv-1")])
        self.assertIn(
            '<span class="machine-line"><span class="machine-id">srv-1</span>'
            " \u00b7 active to "
            '<span class="machine-when">2027-11-27</span></span>', text)
        # The dash for a missing machine is one character: no span around it,
        # and a line with no date carries no `machine-when`.
        text, _cells = self.render([
            self.row(provision_state="queued", server_id=None)])
        self.assertIn(
            '<span class="machine-line">\u2014 \u00b7 queued</span>', text)
        self.assertNotIn('<span class="machine-when">', text)

    def test_the_summary_counts_and_agrees_with_its_nouns(self):
        one_live = self.row(tenant_state="active",
                            tenant_expires_at=BOUND_ACTIVE_AT,
                            tenant_server_id="srv-1")
        text, _cells = self.render([one_live])
        self.assertIn("1 account \u00b7 1 confirmed \u00b7 1 live machine.",
                      visible(text))
        self.assertIn(MACHINE_DEFINITION, visible(text))

        second = self.row(id=2, email="two@example.com", slug="odl-two",
                          tenant_state="active",
                          tenant_expires_at=BOUND_ACTIVE_AT,
                          tenant_server_id="srv-2", server_id="srv-2")
        text, _cells = self.render([one_live, second])
        self.assertIn("2 accounts \u00b7 2 confirmed \u00b7 2 live machines.",
                      visible(text))

        unconfirmed = self.row(provision_state="unverified",
                               email_verified_at=None, server_id=None)
        text, _cells = self.render([unconfirmed])
        self.assertIn("1 account \u00b7 0 confirmed \u00b7 0 live machines.",
                      visible(text))

    def test_the_live_count_equals_the_active_rows_on_the_page(self):
        rows = [
            self.row(id=1, tenant_state="active",
                     tenant_expires_at=BOUND_ACTIVE_AT, tenant_server_id="srv-1"),
            self.row(id=2, email="two@example.com", slug="odl-two",
                     server_id="srv-2", tenant_state="active",
                     tenant_server_id="srv-2"),
            self.row(id=3, email="three@example.com", slug="odl-three",
                     server_id="srv-3", tenant_state="installed",
                     tenant_expires_at=BOUND_ACTIVE_AT,
                     tenant_server_id="srv-3"),
            self.row(id=4, email="four@example.com", slug="odl-four",
                     server_id="srv-4", tenant_state="active",
                     tenant_server_id="srv-9"),
        ]
        text, _cells = self.render(rows)
        match = re.search(r"(\d+) live machines?", visible(text))
        self.assertIsNotNone(match, "the page carries no live count")
        assert match is not None
        counted = sum(
            1 for line in machine_lines(text)
            if re.fullmatch(r"\S+ \u00b7 active(?: to \d{4}-\d{2}-\d{2})?", line))
        self.assertEqual(int(match.group(1)), counted)
        self.assertEqual(counted, 2)


class MachineStateTests(AdminBase):
    """The console's Machine cell and summary against the store (ODL-1005).

    The page is read over HTTP, so the assertions are the bytes a browser
    gets: the summary counts are compared to `count(*)` on the same database,
    the live number to the rows whose first line says `active`, and the page
    to the definition sentence. A non-admin still sees none of it.
    """

    def console(self, cookie: str | None = None):
        status, headers, body = request(
            self.port, "GET", "/admin",
            cookie=self.admin_cookie if cookie is None else cookie)
        return status, headers, body.decode("utf-8")

    def store_counts(self) -> tuple[int, int, int]:
        """(accounts, confirmed, live) from the store the page read."""
        connection = self.connect()
        try:
            total = connection.execute(
                "SELECT count(*) FROM accounts").fetchone()[0]
            confirmed = connection.execute(
                "SELECT count(*) FROM accounts"
                " WHERE email_verified_at IS NOT NULL").fetchone()[0]
            live = connection.execute(
                "SELECT count(*) FROM accounts AS a JOIN tenants AS t"
                " ON t.slug = a.slug"
                " WHERE a.provision_state = 'ready'"
                " AND t.state = 'active'"
                " AND t.server_id IS NOT NULL"
                " AND t.server_id = a.server_id").fetchone()[0]
            return total, confirmed, live
        finally:
            connection.close()

    def test_the_summary_and_the_live_rows_are_the_store(self):
        expired = self.email()
        expired_row = self.seed_account(
            expired, tenant_state="active",
            tenant_expires_at=BOUND_ACTIVE_AT)
        undated = self.email()
        undated_row = self.seed_account(undated, tenant_state="active")
        self.seed_account(self.email(), tenant_state="provisioned",
                          tenant_machine=False)
        self.seed_account(self.email(), tenant_state=None)
        self.seed_account(self.email(), machine=False, provision_state="failed")
        self.seed_account(self.email(), machine=False, verified=False,
                          provision_state="unverified")

        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        total, confirmed, live = self.store_counts()
        self.assertGreaterEqual(live, 2, "the fixture seeded no live machine")
        self.assertIn(
            "%d accounts \u00b7 %d confirmed \u00b7 %d live machines."
            % (total, confirmed, live), visible(text))
        self.assertIn(MACHINE_DEFINITION, visible(text))

        lines = machine_lines(text)
        self.assertIn("%s \u00b7 active to 2027-11-27"
                      % expired_row["server_id"], lines)
        self.assertIn("%s \u00b7 active" % undated_row["server_id"], lines)
        counted = sum(
            1 for line in lines
            if re.fullmatch(r"\S+ \u00b7 active(?: to \d{4}-\d{2}-\d{2})?", line))
        self.assertEqual(counted, live)

    def test_a_tenant_that_names_no_machine_is_not_bound(self):
        target = self.email()
        row = self.seed_account(target, tenant_state="provisioned",
                                tenant_machine=False)
        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("%s \u00b7 not bound" % row["server_id"],
                      machine_lines(text))
        self.assertIn(">%s<" % row["slug"], text)

    def test_an_account_with_no_tenant_row_still_appears(self):
        target = self.email()
        row = self.seed_account(target, tenant_state=None)
        status, _headers, text = self.console()
        self.assertEqual(status, 200, text[:300])
        self.assertIn("%s \u00b7 not bound" % row["server_id"],
                      machine_lines(text))
        self.assertIn(">%s<" % row["slug"], text)

    def test_a_non_admin_sees_none_of_the_new_words(self):
        self.seed_account(self.email(), tenant_state="active",
                          tenant_expires_at=BOUND_ACTIVE_AT)
        target = self.email()
        self.seed_account(target, tenant_state="provisioned",
                          tenant_machine=False)
        cookie = self.sign_in(target)
        status, _headers, text = self.console(cookie)
        self.assertEqual(status, 403, text[:300])
        self.assertIn("<h1>%s</h1>" % FORBIDDEN_HEAD, text)
        for word in ("waiting for confirmation", "order failed", "not bound",
                     "live machine", "accounts \u00b7"):
            self.assertNotIn(word, text)


# ---------------------------------------------------------------------------
# the action and its row


class RepointTests(AdminBase):
    def test_the_action_rewrites_the_address_and_leaves_the_two_hashes(self):
        target = self.email()
        before = self.seed_account(target)
        tenant_before = self.tenant(before["slug"])
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:400])
        text = body.decode("utf-8")
        self.assertIn(CHANGED, text)
        self.assertIn(new, text)
        self.assertIn(target, text)

        after = self.account(new)
        self.assertIsNotNone(after, "the account was not rewritten")
        self.assertIsNone(after["email_verified_at"], "the address was verified early")
        self.assertEqual(after["password_hash"], before["password_hash"])
        self.assertEqual(after["recovery_hash"], before["recovery_hash"])
        self.assertEqual(after["session_epoch"], before["session_epoch"])
        self.assertEqual(after["provision_state"], before["provision_state"])
        self.assertEqual(after["trial_started_at"], before["trial_started_at"])
        self.assertEqual(after["trial_ends_at"], before["trial_ends_at"])
        self.assertIsNone(self.account(target), "the old address still names the account")

        tenant_after = self.tenant(before["slug"])
        # The machine's record follows the person it belongs to; the machine's
        # own facts do not move.
        self.assertEqual(tenant_after["email"], new)
        for column in ("slug", "ssh_public_key", "state", "server_id", "ipv4",
                       "plan", "release", "claimed_at", "installed_at",
                       "last_heartbeat", "created_at"):
            self.assertEqual(tenant_after[column], tenant_before[column], column)

        rows = self.log_rows(int(before["id"]))
        self.assertEqual(len(rows), 1)
        line = dict(rows[0])
        self.assertEqual(line["account_id"], int(before["id"]))
        self.assertEqual(line["actor"], ADMIN)
        self.assertEqual(line["action"], "repoint")
        self.assertEqual(line["previous_email"], target)
        self.assertEqual(line["new_email"], new)
        self.assertRegex(line["created_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        # No secret rides in the log.
        dumped = json.dumps(line)
        self.assertNotIn(before["password_hash"], dumped)
        self.assertNotIn(before["recovery_hash"], dumped)

    def test_a_literal_slot_in_an_address_is_data_not_a_template(self):
        target = self.email()
        self.seed_account(target)
        weird = "{{new_email}}@example.com"
        status, _headers, body = self.repoint(target, weird)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn(weird, text, "the typed address was read back as a slot")
        self.assertEqual(self.account(weird)["email"], weird)

    def test_the_admin_log_is_append_only(self):
        target = self.email()
        before = self.seed_account(target)
        status, _headers, body = self.repoint(target, "new-%s" % target)
        self.assertEqual(status, 200, body[:300])
        connection = self.connect()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE admin_log SET actor = 'someone'")
            connection.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM admin_log")
            connection.rollback()
        finally:
            connection.close()
        self.assertEqual(len(self.log_rows(int(before["id"]))), 1)

    def test_bad_addresses_are_refused_and_change_nothing(self):
        target = self.email()
        before = self.seed_account(target)
        other = self.email()
        self.seed_account(other)

        status, _headers, body = self.repoint("nobody@example.com", "x@example.com")
        self.assertEqual(status, 404, body[:300])

        status, _headers, body = self.repoint(target, "not an address")
        self.assertEqual(status, 422, body[:300])
        self.assertIn("That doesn't look like an email address.",
                      html.unescape(body.decode("utf-8")))

        status, _headers, body = self.repoint(target, target)
        self.assertEqual(status, 422, body[:300])
        self.assertIn("That is already the account's email.",
                      html.unescape(body.decode("utf-8")))

        status, _headers, body = self.repoint(target, other)
        self.assertEqual(status, 422, body[:300])
        self.assertIn("That email already has an account.",
                      html.unescape(body.decode("utf-8")))

        after = self.account(target)
        self.assertEqual(after["email"], target)
        self.assertEqual(after["password_hash"], before["password_hash"])
        self.assertEqual(self.log_rows(int(before["id"])), [])


# ---------------------------------------------------------------------------
# confirmation before use, and the two notices


class DeleteTests(AdminBase):
    """ODL-964, ODL-982: one action, the thirty-day backup, harmless the second time.

    The provider itself is the fixture (`ODILE_DESTROY_CMD`): these tests pin
    what the console requires before it calls anything, the exact argv it
    builds, what it writes after the destroy returns, and what a second POST
    does. The destroy's own end-to-end is `tests/test_offboard.py` and the
    bench transcript in `docs/evidence/a6-delete.md`.
    """

    def test_the_form_has_no_choice_and_names_the_thirty_day_row(self):
        """ODL-982: the two radios are gone; the delete always keeps 30 days."""
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn('action="/admin/delete"', page)
        self.assertNotIn('name="backup_choice"', page)
        self.assertNotIn('type="radio"', page)
        self.assertNotIn("kept seven more days", page)
        self.assertNotIn("seven days after the run", page)
        # ODL-1036: the console page shares the account page's one constant,
        # so the console's delete note carries the qualified row too.
        self.assertIn(
            "When your account is deleted, the encrypted backup, if there is "
            "one, is kept 30 days, then deleted. Odile can delete it, not read it.",
            page)
        self.assertIn("releases the machine to the recycle pool", page)
        self.assertIn("it is not terminated", page)
        self.assertIn("The machine's record stays.", page)
        self.assertIn("its NEAR AI key", page)
        self.assertIn("The account's email, typed exactly", page)
        self.assertIn("noindex", page)
        self.assertNotIn("<script", page.lower())

    def test_the_delete_submit_is_a_secondary_control(self):
        """BRAND: destructive actions are never the filled button, and one
        filled button per screen. Re-point keeps the fill; delete and the
        mint (ODL-966, merged here) are both the sheet's secondary control."""
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn(
            '<button type="submit" class="secondary">Delete the account</button>', page)
        self.assertIn(
            '<button type="submit" class="secondary">Mint a code</button>', page)
        self.assertIn('<button type="submit">Re-point the email</button>', page)
        self.assertEqual(page.count('class="secondary"'), 3,
                         "a console action has the wrong weight")
        # The third is the header's sign-out control (ODL-1010): the memo's one
        # form, `<button class="secondary">Sign out</button>`, on every
        # signed-in console page including this one.
        sheet = re.search(r"<style>(.*?)</style>", page, re.S)
        assert sheet is not None
        self.assertIn(
            "button.secondary{background:transparent;border-color:var(--edge);"
            "color:var(--ink)}", sheet.group(1))
        self.assertEqual(sheet.group(1).count("button.secondary{"), 1,
                         "the merged page carries two secondary rules")
        self.assertNotRegex(
            sheet.group(1), r"button\.secondary\{[^}]*background:var\(--ink\)")

    def test_the_action_runs_the_destroy_for_the_slug_and_removes_the_row(self):
        target = self.email()
        account = self.seed_account(target)
        self.mark_destroyed(target, purge_after="2026-12-05T09:00:00Z")
        before = len(self.log_rows())
        calls_before = len(self.destroy_calls())
        status, _headers, body = self.delete(target)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn("Deleted.", page)
        self.assertIn("09:00:00 UTC on 5 December 2026", page)
        self.assertNotIn("2026-12-05T09:00:00Z", page,
                         "the notice printed a raw ISO instant")
        calls = self.destroy_calls()
        self.assertEqual(len(calls), calls_before + 1)
        argv = calls[-1]["argv"]
        self.assertEqual(argv[0], account["slug"])
        for flag in ("--skip-export", "--copy-is-backup", "--apply", "--json"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--backup-choice") + 1], "keep30")
        self.assertIsNone(self.account(target), "the account row survived")
        self.assertEqual(self.tenant(account["slug"])["state"], "invited",
                         "the console moved the tenants row")
        lines = self.log_rows()
        self.assertEqual(len(lines), before + 1)
        line = lines[-1]
        self.assertEqual(line["action"], "delete")
        self.assertEqual(line["actor"], ADMIN)
        self.assertEqual(line["previous_email"], target)
        self.assertIsNone(line["account_id"])
        detail = json.loads(line["detail"])
        self.assertEqual(detail["email"], target)
        self.assertEqual(detail["backup_choice"], "keep30")
        self.assertEqual(detail["slug"], account["slug"])
        connection = self.connect()
        try:
            state_row = connection.execute(
                "SELECT state FROM tenant_state WHERE slug = ?",
                (account["slug"],)).fetchone()
        finally:
            connection.close()
        self.assertEqual(state_row["state"], "destroyed",
                         "the machine record did not stay destroyed")

    def test_a_no_backup_account_answers_nothing_is_kept(self):
        """ODL-1035: the measured state's notice names no copy and no date."""
        target = self.email()
        self.seed_account(target)
        self.mark_destroyed(target, status="no_backup", last_backup_at=None,
                            purge_after="2026-12-05T09:00:00Z")
        status, _headers, body = self.delete(target)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn(
            "Deleted. The machine is back in the recycle pool, its DNS name and "
            "NEAR AI key are gone. No backup was recorded for this machine, so "
            "nothing is kept and there is nothing to restore.", page)
        self.assertNotIn("09:00:00 UTC on 5 December 2026", page)
        self.assertNotIn("encrypted backup is deleted", page)

    def test_a_no_heartbeat_account_answers_nothing_is_kept(self):
        target = self.email()
        self.seed_account(target)
        self.mark_destroyed(target, status="no_heartbeat", last_backup_at=None,
                            purge_after="2026-12-05T09:00:00Z")
        status, _headers, body = self.delete(target)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn("No backup was recorded for this machine", page)
        self.assertNotIn("encrypted backup is deleted", page)

    def test_the_one_choice_is_keep30_whatever_the_body_says(self):
        target = self.email()
        account = self.seed_account(target)
        self.mark_destroyed(target)
        status, _headers, body = self.delete(
            target, "purge")  # a stale form's value is ignored
        self.assertEqual(status, 200, body[:400])
        self.assertIn("back in the recycle pool", body.decode("utf-8"))
        argv = self.destroy_calls()[-1]["argv"]
        self.assertEqual(argv[0], account["slug"])
        self.assertEqual(argv[argv.index("--backup-choice") + 1], "keep30")
        self.assertEqual(json.loads(self.log_rows()[-1]["detail"])["backup_choice"],
                         "keep30")

    def test_a_mistyped_address_changes_nothing(self):
        target = self.email()
        self.seed_account(target)
        before_lines = len(self.log_rows())
        before_calls = len(self.destroy_calls())
        status, _headers, body = self.delete(target.upper())
        self.assertEqual(status, 404, body[:400])
        page = body.decode("utf-8")
        self.assertIn("No account has that email.", page)
        self.assertIn('aria-invalid="true"', page)
        self.assertIn(target.upper(), page, "the typed value was not kept")
        status, _headers, body = self.delete("not an address")
        self.assertEqual(status, 422)
        self.assertIn("doesn&#x27;t look like an email address", body.decode("utf-8"))
        self.assertIsNotNone(self.account(target))
        self.assertEqual(len(self.log_rows()), before_lines)
        self.assertEqual(len(self.destroy_calls()), before_calls,
                         "a mistyped address called the destroy")

    def test_a_body_with_no_choice_still_keeps_thirty_days(self):
        """No choice field is required now: the delete has one behaviour."""
        target = self.email()
        account = self.seed_account(target)
        self.mark_destroyed(target)
        status, _headers, body = self.delete(target, body=form(email=target))
        self.assertEqual(status, 200, body[:400])
        argv = self.destroy_calls()[-1]["argv"]
        self.assertEqual(argv[0], account["slug"])
        self.assertEqual(argv[argv.index("--backup-choice") + 1], "keep30")

    def _assert_one_alert_on_the_delete_form(self, page: str, expected_id: str):
        """One mistake is one alert, and it is on the form that made it."""
        self.assertEqual(page.count('role="alert"'), 1,
                         "a delete error was announced twice")
        self.assertNotIn('id="admin-err"', page,
                         "a delete error rendered above the re-point form")
        self.assertIn('id="%s"' % expected_id, page)
        # The line sits inside the delete form, not nowhere near it.
        form_at = page.index('action="/admin/delete"')
        line_at = page.index('id="%s"' % expected_id)
        self.assertGreater(line_at, form_at)

    def test_the_shape_error_is_one_alert_on_the_delete_form(self):
        target = self.email()
        self.seed_account(target)
        status, _headers, body = self.delete("not an address")
        self.assertEqual(status, 422)
        self._assert_one_alert_on_the_delete_form(
            body.decode("utf-8"), "delete_email-err")

    def test_the_retention_row_is_the_only_choice_copy_left(self):
        """A stale `backup_choice` field is not an error and paints nothing."""
        target = self.email()
        self.seed_account(target)
        self.mark_destroyed(target)
        status, _headers, body = self.delete(target)
        page = body.decode("utf-8")
        self.assertEqual(page.count("backup_choice-err"), 0)
        self.assertNotIn("What happens to the backup", page)

    def test_the_destroy_failure_is_one_alert_above_the_delete_action(self):
        target = self.email()
        self.seed_account(target)
        self.destroy_fails(True)
        try:
            status, _headers, body = self.delete(target)
        finally:
            self.destroy_fails(False)
        self.assertEqual(status, 502)
        page = body.decode("utf-8")
        self._assert_one_alert_on_the_delete_form(page, "delete-err")
        # Directly above the action: after the address field, before the button.
        self.assertGreater(page.index('id="delete-err"'),
                           page.index('id="delete_email"'))
        self.assertLess(page.index('id="delete-err"'),
                        page.index(">Delete the account</button>"))

    def test_the_error_line_breaks_an_unbroken_token(self):
        """BRAND §Product test: no horizontal overflow in the long-error state.

        The failed destroy's reason is unmoderated provider text, so the line
        breaks at any character (Brand gate round 4)."""
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        sheet = re.search(r"<style>(.*?)</style>", body.decode("utf-8"), re.S)
        assert sheet is not None
        rule = re.search(r"\.err\{([^}]*)\}", sheet.group(1))
        assert rule is not None, "the error line has no rule"
        self.assertIn("overflow-wrap:anywhere", rule.group(1))

    def test_a_failed_destroy_leaves_the_row_and_shows_the_step(self):
        target = self.email()
        account = self.seed_account(target)
        before_lines = len(self.log_rows())
        before_calls = len(self.destroy_calls())
        self.destroy_fails(True)
        try:
            status, _headers, body = self.delete(target)
        finally:
            self.destroy_fails(False)
        self.assertEqual(status, 502, body[:400])
        page = body.decode("utf-8")
        self.assertIn("dns.delete", page)
        self.assertIn("the account is suspended", page)
        self.assertIsNotNone(self.account(target), "a failed destroy removed the row")
        self.assertEqual(len(self.destroy_calls()), before_calls + 1)
        self.assertEqual(len(self.log_rows()), before_lines)

    def test_a_second_delete_answers_already_deleted_and_writes_nothing(self):
        target = self.email()
        account = self.seed_account(target)
        slug = account["slug"]
        self.mark_destroyed(target)
        status, _headers, body = self.delete(target)
        self.assertEqual(status, 200, body[:400])
        lines = self.log_rows()
        calls = self.destroy_calls()

        def machine_record():
            connection = self.connect()
            try:
                row = connection.execute(
                    "SELECT state, detail, updated_at FROM tenant_state"
                    " WHERE slug = ?", (slug,)).fetchone()
                return (row["state"], row["detail"], row["updated_at"])
            finally:
                connection.close()

        before = machine_record()
        status, _headers, body = self.delete(target)
        self.assertEqual(status, 200, body[:400])
        self.assertIn("Already deleted.", body.decode("utf-8"))
        self.assertEqual(len(self.log_rows()), len(lines), "a second log line")
        self.assertEqual(len(self.destroy_calls()), len(calls),
                         "the second delete called the destroy")
        self.assertEqual(machine_record(), before,
                         "the second delete moved the destroyed row")

    def test_the_action_is_the_admin_only_and_same_origin(self):
        target = self.email()
        self.seed_account(target)
        status, headers, _body = request(self.port, "POST", "/admin/delete",
                                         form(email=target, backup_choice="keep7"))
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")
        other = "non-admin@example.com"
        self.seed_account(other)
        cookie = self.sign_in(other)
        status, _headers, body = self.delete(target, "keep7", cookie=cookie)
        self.assertEqual(status, 403)
        self.assertNotIn("Delete an account", body.decode("utf-8"))
        status, _headers, _body = self.delete(
            target, "keep7", origin="https://evil.example")
        self.assertEqual(status, 403)
        self.assertIsNotNone(self.account(target))


class ConfirmationTests(AdminBase):
    def test_the_page_says_confirm_your_new_address_until_the_link_is_spent(self):
        target = self.email()
        before = self.seed_account(target)
        cookie = self.sign_in(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])

        # The browser that was signed in before the change keeps its session
        # (the epoch did not move), and the page carries the new copy.
        status, _headers, body = request(
            self.port, "GET", "/account", cookie=cookie)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>%s</h1>" % CONFIRM_HEAD, text)
        self.assertIn(CONFIRM_LINE, text)
        self.assertIn(new, text)
        self.assertNotIn("<h1>Your machine is ready.</h1>", text)
        after = self.account(new)
        self.assertIsNone(after["email_verified_at"])
        self.assertEqual(after["provision_state"], before["provision_state"])
        self.assertEqual(after["provision_queued_at"], before["provision_queued_at"])

    def test_both_addresses_get_a_queued_message_and_the_new_one_confirms(self):
        target = self.email()
        before = self.seed_account(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])

        confirmation = self.queued_confirm(int(before["id"]))
        self.assertTrue(confirmation.is_file(), "no confirmation to the new address")
        message = self.message(confirmation)
        self.assertIn(new, message["To"])
        self.assertIn("Confirm your new email", message["Subject"])
        token = self.confirm_token(confirmation)

        notices = self.queued_notices(int(before["id"]))
        self.assertEqual(len(notices), 1, "no notice to the old email")
        notice = self.message(notices[0])
        self.assertIn(target, notice["To"])
        self.assertEqual(notice["Subject"], "Your Odile account's email changed")
        body_text = notice.get_body(("plain",)).get_content()
        self.assertIn("The email on your Odile account was changed", body_text)
        self.assertNotIn(new, body_text, "an email body carries an email address")
        self.assertNotIn(target, body_text, "an email body carries an email address")

        # ODL-1002: the GET spends the token and lands on the reported state;
        # only a second open renders the already-confirmed answer.
        status, headers, page = request(
            self.port, "GET", "/confirm?t=%s" % token)
        self.assertEqual(status, 303, page[:300])
        # A ready machine is where the spent link lands (ODL-1002): the
        # account is already signed in, and the machine is what is next.
        self.assertEqual(headers.get("Location"),
                         "https://%s.test.odile.fyi/login" % before["slug"])

        confirmed = self.account(new)
        self.assertIsNotNone(confirmed["email_verified_at"])
        self.assertEqual(confirmed["provision_state"], before["provision_state"],
                         "the confirmation queued a second provision")
        self.assertEqual(confirmed["provision_queued_at"], before["provision_queued_at"])

        # The second click is harmless and queues nothing.
        status, _headers, _body = request(
            self.port, "POST", "/confirm", form(token=token))
        self.assertEqual(status, 200)

        # The page is back to the machine's state, under the new email.
        cookie = self.sign_in(new)
        status, _headers, body = request(
            self.port, "GET", "/account", cookie=cookie)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>Your machine is ready.</h1>", text)
        self.assertNotIn(CONFIRM_HEAD, text)
        # The ready state names the machine, not the address; the row is the
        # thing that carries the new name.
        self.assertNotIn(target, text)
        self.assertEqual(self.account(new)["email"], new)

    def test_a_repointed_unverified_account_still_queues_its_first_machine(self):
        target = self.email()
        before = self.seed_account(target, verified=False, machine=False,
                                   provision_state="unverified")
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])
        token = self.confirm_token(self.queued_confirm(int(before["id"])))
        status, _headers, _body = request(
            self.port, "POST", "/confirm", form(token=token))
        self.assertEqual(status, 303)
        after = self.account(new)
        self.assertIsNotNone(after["email_verified_at"])
        self.assertEqual(after["provision_state"], "queued",
                         "the first machine was never queued")
        self.assertIsNotNone(after["provision_queued_at"])

    def test_a_bounce_on_the_old_address_does_not_block_the_change(self):
        target = self.email()
        before = self.seed_account(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])
        notices = self.queued_notices(int(before["id"]))
        self.assertEqual(len(notices), 1)

        # The mailer tries the old address and it bounces: the message leaves
        # the queue and nothing else moves.
        notices[0].unlink()
        after = self.account(new)
        self.assertIsNone(after["email_verified_at"])
        self.assertEqual(after["password_hash"], before["password_hash"])
        self.assertEqual(after["recovery_hash"], before["recovery_hash"])
        self.assertEqual(len(self.log_rows(int(before["id"]))), 1)
        # The account is still reachable through the address it was re-pointed
        # to, and the confirmation is still queued for it.
        self.assertTrue(self.queued_confirm(int(before["id"])).is_file())
        status, _headers, body = request(
            self.port, "GET", "/account", cookie=self.sign_in(new))
        self.assertEqual(status, 200, body[:300])


# ---------------------------------------------------------------------------
# the old address is still the account's name to /forgot


class ForgotByOldAddressTests(AdminBase):
    def test_forgot_takes_the_old_address_as_the_name(self):
        target = self.email()
        before = self.seed_account(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])

        status, headers, body = request(
            self.port, "POST", "/forgot",
            form(email=target, code=RECOVERY_CODE, password=NEW_SIGN_IN,
                 password2=NEW_SIGN_IN),
            headers={"X-Forwarded-For": "198.51.100.201"})
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/forgot/done")
        after = self.account(new)
        self.assertTrue(app.verify_password(NEW_SIGN_IN, after["password_hash"]))
        self.assertEqual(int(after["session_epoch"]), int(before["session_epoch"]) + 1)
        self.assertEqual(after["recovery_hash"], before["recovery_hash"])
        # The credential is still the code: the old address with a wrong code
        # answers the one mismatch string and changes nothing.
        status, _headers, body = request(
            self.port, "POST", "/forgot",
            form(email=target, code="WRONGWRONGWRONGWRONG",
                 password=NEW_SIGN_IN, password2=NEW_SIGN_IN),
            headers={"X-Forwarded-For": "198.51.100.202"})
        self.assertEqual(status, 401, body[:300])
        self.assertIn("That email and recovery code do not match.", body.decode("utf-8"))

    def test_forgot_takes_the_new_address_after_the_change(self):
        target = self.email()
        self.seed_account(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:300])
        status, _headers, body = request(
            self.port, "POST", "/forgot",
            form(email=new, code=RECOVERY_CODE, password=NEW_SIGN_IN,
                 password2=NEW_SIGN_IN),
            headers={"X-Forwarded-For": "198.51.100.203"})
        self.assertEqual(status, 303, body[:300])
        self.assertTrue(app.verify_password(NEW_SIGN_IN,
                                            self.account(new)["password_hash"]))


# ---------------------------------------------------------------------------
# the guard rail and the migration


HERMES_PROGRAM = r'''
import sys, types
sys.path.insert(0, sys.argv[1])
class _Any(types.ModuleType):
    def __getattr__(self, name):
        return type(name, (), {})
sys.modules.setdefault("httpx", _Any("httpx"))
from plugins.dashboard_auth.basic import _verify_password
print("yes" if _verify_password(sys.argv[2], sys.argv[3]) else "no")
'''


def hermes_agent_root() -> Path | None:
    candidates = [os.environ.get("ODILE_HERMES_AGENT_DIR", "")]
    candidates += ["/root/.hermes/hermes-agent", "/home/odile/.hermes/hermes-agent"]
    for raw in candidates:
        if not raw:
            continue
        root = Path(raw)
        if (root / "plugins" / "dashboard_auth" / "basic" / "__init__.py").is_file():
            return root
    return None


class GuardRailTests(AdminBase):
    def test_no_accounts_column_opens_the_guest_gate(self):
        target = self.email()
        before = self.seed_account(target)
        status, _headers, body = self.repoint(target, "new-%s" % target)
        self.assertEqual(status, 200, body[:300])
        row = self.account_by_id(int(before["id"]))
        cells = {column: row[column] for column in row.keys()
                 if row[column] is not None}
        # The schema did not grow a bearer: the action adds a table, not a
        # column, and the only password-shaped value is still a scrypt string.
        self.assertTrue(app.is_scrypt_verifier(row["password_hash"]))
        self.assertTrue(app.is_scrypt_verifier(row["recovery_hash"]))
        root = hermes_agent_root()
        if root is None:
            self.skipTest("the Hermes checkout is not on this machine")
        control = subprocess.run(
            [sys.executable, "-c", HERMES_PROGRAM, str(root), SIGN_IN,
             row["password_hash"]],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(control.returncode, 0, control.stderr[-300:])
        self.assertEqual(control.stdout.strip(), "yes")
        for column, value in cells.items():
            done = subprocess.run(
                [sys.executable, "-c", HERMES_PROGRAM, str(root), str(value),
                 row["password_hash"]],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(done.stdout.strip(), "no",
                             "accounts.%s is the guest gate's password" % column)


class ConsoleSheetTests(unittest.TestCase):
    """The console's own sheet paints every state the page can render.

    Brand gate round 1 read the rendering, not the file: the heading, label
    and error rules were scoped to `.account` (the account page's block, which
    is not on this page), `--line-soft` was used in two hairline declarations
    and defined nowhere, and the submit button matched no rule at all, so it
    fell back to the browser's native control. A test that greps the source
    for class names stayed green through every one of those, so these read the
    page's rules against the page's own states: each `var(--…)` resolves in
    `:root`, and each class a rule scopes appears on some state the page can
    render. The reserved classes are rendered by the states no fixture holds
    open (`err`, `ok`), which is why the union is the four render_admin calls
    and not one served page.
    """

    def states(self) -> list[str]:
        # The row is a bound, live machine, so the Machine cell's nowrap id
        # and date spans (BRAND.md's numbers bullet) are on a rendered state,
        # not only in the sheet.
        row = {"id": 1, "email": "tester@example.com", "slug": "odl-tester",
               "email_verified_at": None, "key_label": "odile-odl-tester",
               "key_prefix": "sk-test****", "provision_state": "ready",
               "server_id": "13474647", "tenant_state": "active",
               "tenant_expires_at": TRIAL_START,
               "tenant_server_id": "13474647"}
        log_row = {"account_email": "tester@example.com",
                   "created_at": TRIAL_START, "actor": ADMIN,
                   "action": "repoint", "previous_email": None,
                   "new_email": None, "detail": "{}"}
        # A fresh read, so the credit cell's two nowrap phrases (figure and
        # when) are on a rendered state, not only in the sheet.
        usage = {
            "fresh": True, "fetched_at": TRIAL_START, "last_read": "09:00Z",
            "org": {"remaining_nano": 9_000_000_000,
                    "spend_limit_nano": 10_000_000_000},
            "keys": {"sk-test****": {"prefix": "sk-test****",
                                     "spent_nano": 250_000_000,
                                     "spend_limit_nano": 10_000_000_000}},
        }
        # ODL-966: an outstanding code puts the row's prefix, its two operator
        # times and its Revoke control on a rendered state, and the mint's own
        # state is the only place the one-time code block exists.
        code_row = {"id": 1, "code_prefix": "ABCDEFGH",
                    "generated_at": TRIAL_START, "expires_at": TRIAL_END,
                    "days": 14, "revoked_at": None, "revoked_by": None,
                    "redeemed_at": None, "redeemed_by_account_id": None,
                    "detail": "{}", "account_email": None}
        return [
            app.render_admin(allowed=True, actor=ADMIN, accounts=[row],
                             codes=[code_row], log=[log_row], usage=usage),
            app.render_admin(allowed=True, actor=ADMIN, accounts=[row],
                             codes=[code_row], log=[log_row], error="A message.",
                             field="new_email", usage=usage),
            app.render_admin(allowed=True, actor=ADMIN, accounts=[row],
                             codes=[code_row], log=[log_row], notice="A notice."),
            app.render_admin(allowed=True, actor=ADMIN, accounts=[row],
                             codes=[code_row], log=[log_row],
                             issued_body=app.invitation_message("ABCDEF")),
            app.render_admin(allowed=False),
        ]

    def sheet(self) -> str:
        found = re.search(r"<style>(.*?)</style>", self.states()[0], re.S)
        assert found is not None, "the console page carries no <style>"
        # A comment is not a rule: `BRAND.md` in a comment is not a class.
        return re.sub(r"/\*.*?\*/", "", found.group(1), flags=re.S)

    def test_every_custom_property_the_sheet_uses_is_defined(self):
        css = self.sheet()
        used = set(re.findall(r"var\((--[A-Za-z0-9-]+)\)", css))
        defined = set(re.findall(r"(--[A-Za-z0-9-]+)\s*:", css))
        self.assertGreater(len(defined), 5, "the sheet defines no tokens")
        self.assertEqual(
            sorted(used - defined), [],
            "used but undefined in :root: %s" % sorted(used - defined))

    def test_the_accounts_table_has_room_for_a_ten_character_slug(self):
        """The fixed layout must hold the longest machine value it prints.

        Brand gate round 2 measured a 10-character slug (`odl-dea353`, 90.19
        px) painting 8.1 px onto `confirmed` at 960 px, because the MACHINE
        column was 9 %. The fixed layout now gives it 12 % and starts only at
        the 980 px breakpoint, where the auto layout it replaces is wide
        enough for the header's own words and the credit's two phrases. The
        action block is capped to the prose measure (66ch) so the field's
        underline ends inside the page column (Brand gate round 2, must 1).
        """
        sheet = self.sheet()
        widths = [float(value) for value in re.findall(
            r"table\.accounts th:nth-child\(\d\)\{width:([\d.]+)%\}", sheet)]
        self.assertEqual(len(widths), 6,
                         "every accounts column needs its width")
        self.assertAlmostEqual(sum(widths), 100.0)
        self.assertGreaterEqual(
            widths[1], 12.0,
            "MACHINE is narrower than the 10-character slug it must hold")
        self.assertRegex(
            sheet,
            r"@media \(max-width:980px\)\{table\.accounts\{table-layout:auto\}")
        # The page's own action block is the unbounded `form{...}` rule; the
        # header's sign-out form carries its own `.top form{...}` override
        # (ODL-1010), so match the global rule at a line start.
        action = re.search(r"\nform\{([^}]*)\}", sheet)
        self.assertIsNotNone(action, "the console has no form rule")
        assert action is not None
        self.assertIn("max-width:66ch", action.group(1),
                      "the action block is not capped to the prose measure")

    def test_the_accounts_table_is_still_six_columns(self):
        """ODL-1005 puts the machine's state in the Machine cell, not a column.

        The rejected option B was a seventh `Status` column between Machine
        and Email confirmed; this is the assertion that would have caught
        it: the accounts table's headers are the six the sheet's widths were
        measured for, and one row still has exactly six cells.
        """
        page = self.states()[0]
        table = re.search(r'<table class="accounts">(.*?)</table>', page, re.S)
        self.assertIsNotNone(table, "the console has no accounts table")
        assert table is not None
        headers = re.findall(r'<th scope="col">(.*?)</th>', table.group(1))
        self.assertEqual(
            headers,
            ["Email", "Machine", "Email confirmed", "Key", "Credit",
             "Console"])
        self.assertNotIn("Status", headers)
        body = re.search(r"<tbody>(.*?)</tbody>", table.group(1), re.S)
        self.assertIsNotNone(body, "the accounts table has no body")
        assert body is not None
        self.assertEqual(body.group(1).count("<td>"), 6,
                         "a seventh cell reached the accounts row")

    def test_the_console_names_the_mailbox_an_email(self):
        """The console's column, forms and labels say "email", not "address".

        ODL-1006: the account's identifier is its email on every product
        surface. The console's table is a product surface; the machine's key
        and credit are not. The retired words are absent from the sheet's
        user-facing cells, both stacked `::before` labels moved with the
        header, and the re-point and delete forms moved with the column.
        The code identifiers and the six measured column widths do not move.
        """
        text = (ROOT / "web" / "admin.html").read_text(encoding="utf-8")
        self.assertNotIn("Address confirmed", text)
        self.assertNotIn(">Address<", text)
        self.assertIn(">Email<", text)
        self.assertIn(">Email confirmed<", text)
        self.assertEqual(text.count('content:"Email confirmed · "'), 2,
                         "both stacked labels must say email")
        for needle in (
            "re-point an email",
            "Re-point an account's email",
            "The account's current email",
            "The new email",
            "Re-point the email",
            "The confirmation goes to the new email and a notice to the "
            "old one. The old email still works as the account's name until "
            "the new one is confirmed.",
            "The account's email, typed exactly",
        ):
            self.assertIn(needle, text)
        # The data and the layout are not copy: the column ids stay, and so
        # does every one of the six widths the sheet measured.
        for name in ("current_email", "new_email", "delete_email"):
            self.assertIn(name, text)
        for column in range(1, 7):
            self.assertIn("th:nth-child(%d){width:" % column, text)

    def test_every_class_the_sheet_scopes_is_on_a_rendered_state(self):
        css = self.sheet()
        present = set()
        for value in re.findall(r'class="([^"]*)"',
                                "".join(self.states())):
            present.update(value.split())
        scoped = set()
        for prelude in re.findall(r"[^{}]+(?=\{)", css):
            if prelude.lstrip().startswith("@"):
                continue
            scoped.update(re.findall(r"\.([A-Za-z][A-Za-z0-9_-]*)", prelude))
        self.assertTrue(scoped, "the sheet scopes no class")
        self.assertEqual(
            sorted(scoped - present), [],
            "styled but never rendered: %s" % sorted(scoped - present))


class CodesSheetTests(unittest.TestCase):
    """The codes section's brand-round-2 Musts, pinned in the page's own rules.

    The gate measured a filled Revoke (81.59 × 44, six of them), that label
    split "REVO / KE" inside a 51.59 px content box, a refused revoke
    rendering inside the re-point form 383 px above the code it named, and a
    second filled button beside "Re-point the email". These read the sheet
    the page renders, like `ConsoleSheetTests` above, and the new answer slot
    is read from a state that carries both a codes error and a codes notice.
    """

    def page(self) -> str:
        row = {"id": 1, "code_prefix": "ABCDEFGH",
               "generated_at": TRIAL_START, "expires_at": TRIAL_END,
               "days": 14, "revoked_at": None, "revoked_by": None,
               "redeemed_at": None, "redeemed_by_account_id": None,
               "detail": "{}", "account_email": None}
        return app.render_admin(allowed=True, actor=ADMIN, codes=[row],
                                codes_error="A refusal.",
                                codes_notice="A notice.")

    def sheet(self) -> str:
        found = re.search(r"<style>(.*?)</style>", self.page(), re.S)
        assert found is not None, "the console page carries no <style>"
        return re.sub(r"/\*.*?\*/", "", found.group(1), flags=re.S)

    def test_the_revoke_column_has_room_for_its_label(self):
        width = re.findall(
            r"table\.codes th:nth-child\((\d)\)\{width:([\d.]+)%\}", self.sheet())
        self.assertEqual([int(number) for number, _ in width], [1, 2, 3, 4, 5, 6],
                         "every codes column needs its width")
        percentages = [float(value) for _number, value in width]
        self.assertAlmostEqual(sum(percentages), 100.0)
        self.assertGreaterEqual(
            percentages[5], 11.0,
            "REVOKE is narrower than the quiet label (60.55 px) it must hold")

    def test_the_row_control_is_the_quiet_role_and_never_breaks_its_label(self):
        rule = re.search(r"table\.codes button\{([^}]*)\}", self.sheet())
        self.assertIsNotNone(rule, "the row control matches no rule")
        assert rule is not None
        body = rule.group(1)
        self.assertIn("background:transparent", body,
                      "Revoke is still the filled primary")
        self.assertIn("border:0", body, "Revoke still paints a box")
        self.assertIn("text-decoration:underline", body, "Revoke is not underlined")
        self.assertIn("white-space:nowrap", body,
                      "the label can still break inside the control")
        self.assertIn("min-height:44px", body, "the control lost its 44 px target")

    def test_the_state_cell_never_breaks_inside_its_word(self):
        self.assertIn("table.codes td:nth-child(4){white-space:nowrap}",
                      self.sheet(), "the state word can wrap mid-token")

    def test_the_mint_is_secondary_so_one_filled_action_remains(self):
        page = self.page()
        self.assertIn('<button type="submit" class="secondary">Mint a code</button>',
                      page)
        rule = re.search(r"button\.secondary\{([^}]*)\}", self.sheet())
        self.assertIsNotNone(rule, "the secondary role has no rule")
        assert rule is not None
        self.assertIn("background:transparent", rule.group(1))
        self.assertIn("border-color:var(--edge)", rule.group(1))

    def test_the_one_time_answer_is_the_invitation_in_one_copyable_block(self):
        rule = re.search(r"\.issued \.invitation\{([^}]*)\}", self.sheet())
        self.assertIsNotNone(rule, "the invitation block matches no rule")
        assert rule is not None
        self.assertIn("font:400 17px/1.55", rule.group(1))
        self.assertIn("white-space:pre-wrap", rule.group(1))
        self.assertIn("user-select:all", rule.group(1))
        page = app.render_admin(allowed=True, actor=ADMIN,
                                issued_body=app.invitation_message("ABCDEF"))
        self.assertIn('<pre class="invitation">', page)
        self.assertEqual(page.count("ABCDEF"), 1,
                         "the code is painted more than once")

    def test_a_codes_answer_renders_in_the_codes_section(self):
        page = self.page()
        codes = re.search(r'<section aria-labelledby="invitations">(.*?)</section>',
                          page, re.S)
        repoint = re.search(r'<section aria-labelledby="repoint">(.*?)</section>',
                            page, re.S)
        self.assertIsNotNone(codes)
        self.assertIsNotNone(repoint)
        assert codes is not None and repoint is not None
        self.assertIn("A refusal.", codes.group(1))
        self.assertIn("A notice.", codes.group(1))
        self.assertNotIn("A refusal.", repoint.group(1))
        self.assertNotIn('id="admin-err"', page)


class AddressSlotWrapTests(unittest.TestCase):
    """Every address the console prints sits in a slot that wraps.

    Brand gate round 2 fed the page a legal address: `EMAIL_RE` allows a
    64-character local part, and the admin's own address is the "Signed in
    as" line. With one, the page widened at 320, 390 and 720 (`scrollWidth`
    916 against a 390 viewport) because `.lede strong` and the success
    notice `.ok` were the only address slots the sheet left without
    `overflow-wrap`; `BRAND.md` §Spacing *Overflow* says the page never
    widens in any state. The rule is inherited, so a wrapping ancestor is
    enough. This walks every state the page can render, finds each run of
    text that is an address, and requires one.
    """

    ADDRESS = re.compile(r"[^\s<>@]+@[^\s<>@]+\.[A-Za-z]{2,}")
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "source", "track", "wbr"}
    OPAQUE = {"style", "script", "title", "head"}

    class Tree(HTMLParser):
        """Each text run with the classes on it and on its ancestors."""

        def __init__(self, address, void, opaque):
            super().__init__(convert_charrefs=True)
            self.address, self.void, self.opaque = address, void, opaque
            self.stack: list[tuple[str, list[str]]] = []
            self.hits: list[list[tuple[str, list[str]]]] = []

        def handle_starttag(self, tag, attrs):
            if tag in self.void:
                return
            classes = (dict(attrs).get("class") or "").split()
            self.stack.append((tag, classes))

        def handle_startendtag(self, tag, attrs):
            return

        def handle_endtag(self, tag):
            for index in range(len(self.stack) - 1, -1, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    return

        def handle_data(self, data):
            if not self.address.search(data):
                return
            if any(tag in self.opaque for tag, _ in self.stack):
                return
            self.hits.append(list(self.stack))

    def states(self) -> list[str]:
        long_local = "a" * 64
        row = {"email": "%s@example.test" % long_local,
               "slug": "odl-tester",
               "email_verified_at": None}
        log_row = {"account_email": "%s@example.test" % long_local,
                   "created_at": TRIAL_START, "actor": ADMIN,
                   "action": "repoint", "previous_email": None,
                   "new_email": None, "detail": "{}"}
        return [
            app.render_admin(allowed=True, actor="%s@example.test" % long_local,
                             accounts=[row], log=[log_row]),
            app.render_admin(allowed=True, actor="admin@example.com",
                             accounts=[row], log=[log_row],
                             notice="The email is changed. The confirmation"
                                    " goes to %s@example.test." % ("b" * 68)),
            app.render_admin(allowed=True, actor="admin@example.com",
                             accounts=[row], log=[log_row], error="A message.",
                             field="new_email"),
            app.render_admin(allowed=False),
        ]

    def sheet(self) -> str:
        found = re.search(r"<style>(.*?)</style>", self.states()[0], re.S)
        assert found is not None, "the console page carries no <style>"
        return re.sub(r"/\*.*?\*/", "", found.group(1), flags=re.S)

    def wrapping_classes(self) -> set[str]:
        classes = set()
        for prelude, body in re.findall(r"([^{}]+)\{([^{}]*)\}", self.sheet()):
            if "overflow-wrap" not in body:
                continue
            for selector in prelude.split(","):
                classes.update(
                    re.findall(r"\.([A-Za-z][A-Za-z0-9_-]*)", selector))
        return classes

    def test_every_address_the_page_prints_wraps_inside_its_slot(self):
        wrapping = self.wrapping_classes()
        self.assertTrue(wrapping, "no rule in the sheet wraps text")
        bare = []
        seen = 0
        for state in self.states():
            tree = self.Tree(self.ADDRESS, self.VOID, self.OPAQUE)
            tree.feed(state)
            for ancestors in tree.hits:
                seen += 1
                classes = {name for _tag, names in ancestors for name in names}
                if classes & wrapping:
                    continue
                bare.append(" > ".join(
                    "%s%s" % (tag, "." + ".".join(names) if names else "")
                    for tag, names in ancestors))
        self.assertGreater(seen, 3, "the states print no address to check")
        self.assertEqual(
            bare, [], "address printed in a slot with no wrapping rule: %s"
                      % bare)


class RereadFailureTests(unittest.TestCase):
    """The re-read after the commit: the change stands, the page is the console.

    Brand gate round 1, should 4: this branch answered `text/plain` with no
    paper, title or way back — the only branch of the action that was not the
    console. The branch sits between the commit and the two queued messages,
    so a real socket cannot reach it without a corrupt row; this drives the
    handler itself with a connection whose post-commit re-read returns
    nothing, then reads the transition the action did make.
    """

    def test_the_reread_failure_answers_the_console_and_the_change_stands(self):
        old, new = "old@example.com", "new@example.com"
        sent = []

        class NullReread:
            def __init__(self, con):
                self.con = con

            def execute(self, sql, params=()):
                if sql.startswith("SELECT * FROM accounts WHERE id = ?"):
                    # The re-read finds nothing; every other statement is real.
                    return self
                return self.con.execute(sql, params)

            def fetchone(self):
                return None

            def commit(self):
                return self.con.commit()

            def rollback(self):
                return self.con.rollback()

            def close(self):
                return self.con.close()

        with tempfile.TemporaryDirectory(prefix="odile-reread-") as tmp:
            saved = app.DB_PATH
            app.DB_PATH = str(Path(tmp) / "waitlist.db")
            real_db = app.db
            try:
                app.init_db()
                con = sqlite3.connect(app.DB_PATH)
                try:
                    con.execute(
                        "INSERT INTO accounts (slug, email, password_hash,"
                        " recovery_hash, confirm_token_hash,"
                        " confirm_expires_at, email_verified_at,"
                        " trial_started_at, trial_ends_at, provision_state,"
                        " server_id, ipv4, created_at) VALUES ('odl-old', ?,"
                        " ?, ?, 'token-hash', ?, ?, ?, ?, 'ready', 'server',"
                        " '203.0.113.7', ?)",
                        (old, app.hash_password("a long enough password"),
                         app.hash_password(RECOVERY_CODE), TRIAL_END,
                         TRIAL_START, TRIAL_START, TRIAL_END, TRIAL_START))
                    con.commit()
                finally:
                    con.close()
                app.db = lambda: NullReread(real_db())
                handler = app.Handler.__new__(app.Handler)
                setattr(handler, "_same_origin", lambda: True)
                setattr(handler, "_admin_account",
                        lambda: ({"email": ADMIN}, "allowed"))
                setattr(handler, "_admin_rows", lambda: [])

                def capture(status, body="",
                            content_type="text/html; charset=utf-8", **_kw):
                    sent.append((status, body, content_type))
                setattr(handler, "_send", capture)
                handler._admin_repoint({"current_email": [old],
                                        "new_email": [new]})
                check = sqlite3.connect(app.DB_PATH)
                check.row_factory = sqlite3.Row
                try:
                    row = check.execute(
                        "SELECT * FROM accounts WHERE email = ?", (new,)
                    ).fetchone()
                    log = check.execute(
                        "SELECT * FROM admin_log ORDER BY id").fetchall()
                finally:
                    check.close()
            finally:
                app.db = real_db
                app.DB_PATH = saved

        self.assertEqual(len(sent), 1)
        status, body, content_type = sent[0]
        self.assertEqual(status, 500)
        self.assertTrue(content_type.startswith("text/html"),
                        "the re-read failure is not a page: %r" % content_type)
        self.assertIn("The email is changed", body)
        self.assertIn("Reload the console.", body)
        self.assertIn('href="/account"', body, "the page has no way back")
        self.assertIn("The console", body)
        # The sentence is true: the commit landed before the re-read failed.
        self.assertIsNotNone(row, "the address did not change")
        self.assertIsNone(row["email_verified_at"])
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["actor"], ADMIN)
        self.assertEqual(log[0]["action"], "repoint")
        self.assertEqual(log[0]["previous_email"], old)
        self.assertEqual(log[0]["new_email"], new)


class MigrationTests(unittest.TestCase):
    def test_the_admin_log_is_created_once_and_stays_append_only(self):
        con = sqlite3.connect(":memory:")
        try:
            first = app.migrate(con)
            self.assertTrue(first["tables"]["admin_log"]["created"])
            self.assertIn("admin_log", app.SCHEMA_TABLES)
            again = app.migrate(con)
            self.assertFalse(again["tables"]["admin_log"]["created"])
            self.assertEqual(again["added"], [])
            con.execute(
                "INSERT INTO admin_log (account_id, actor, action, previous_email,"
                " new_email, created_at) VALUES (1, ?, 'repoint', ?, ?, ?)",
                (ADMIN, "old@example.com", "new@example.com", TRIAL_START))
            con.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE admin_log SET actor = 'someone'")
            con.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM admin_log")
            con.rollback()
        finally:
            con.close()


# ---------------------------------------------------------------------------
# ODL-965: the log's shape, its one writer, and the console's view


# The table as ODL-582 created it. A live database carries exactly this, so the
# rebuild test starts from it and not from the card's own new DDL.
OLD_ADMIN_LOG = """
CREATE TABLE admin_log (
    id             INTEGER PRIMARY KEY,
    account_id     INTEGER NOT NULL REFERENCES accounts(id),
    actor          TEXT    NOT NULL,
    action         TEXT    NOT NULL,
    previous_email TEXT    NOT NULL,
    new_email      TEXT    NOT NULL,
    created_at     TEXT    NOT NULL
);
CREATE INDEX admin_log_account ON admin_log(account_id, id);
CREATE TRIGGER admin_log_no_update
BEFORE UPDATE ON admin_log
BEGIN
    SELECT RAISE(ABORT, 'the admin log is append-only');
END;
CREATE TRIGGER admin_log_no_delete
BEFORE DELETE ON admin_log
BEGIN
    SELECT RAISE(ABORT, 'the admin log is append-only');
END;
"""

ISO = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
LOG_KEYS = ("id", "account_id", "actor", "action", "previous_email",
            "new_email", "created_at")
LOG_SECTION = re.compile(r'<section aria-labelledby="log">(.*?)</section>', re.S)


def old_shape_database(rows: int = 3) -> sqlite3.Connection:
    """An in-memory v4 database carrying the pre-ODL-965 `admin_log` and rows."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(OLD_ADMIN_LOG)
    # The other stores, as a live database has them. Every `CREATE ... IF NOT
    # EXISTS` is a no-op on the table above, so this fixture keeps the old one.
    con.executescript(app.SCHEMA)
    for index in range(1, rows + 1):
        con.execute(
            "INSERT INTO accounts (id, slug, email, password_hash,"
            " confirm_token_hash, confirm_expires_at, trial_started_at,"
            " trial_ends_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (index, "odl-old%d" % index, "old%d@example.com" % index,
             "scrypt$1$1$1$salt$key", "token%d" % index,
             "2026-11-21T09:00:00Z", TRIAL_START, TRIAL_END, TRIAL_START))
        con.execute(
            "INSERT INTO admin_log (id, account_id, actor, action,"
            " previous_email, new_email, created_at)"
            " VALUES (?, ?, ?, 'repoint', ?, ?, ?)",
            (index, index, ADMIN, "old%d@example.com" % index,
             "new%d@example.com" % index, TRIAL_START))
    con.commit()
    return con


def log_values(con: sqlite3.Connection) -> list[tuple]:
    return [tuple(row) for row in con.execute(
        "SELECT %s FROM admin_log ORDER BY id" % ", ".join(LOG_KEYS))]


def log_section(page: str) -> str:
    found = LOG_SECTION.search(page)
    if found is None:
        raise AssertionError("the console has no Log section")
    return found.group(1)


class LogSchemaTests(unittest.TestCase):
    """The rebuild keeps the record and leaves the fence standing."""

    def test_the_rebuilt_table_has_the_widened_shape(self):
        con = old_shape_database()
        try:
            app.migrate(con)
            columns = {row[1]: row for row in
                       con.execute("PRAGMA table_info(admin_log)")}
            self.assertEqual(list(columns), list(LOG_KEYS) + ["detail"])
            for name in ("account_id", "previous_email", "new_email"):
                self.assertEqual(columns[name][3], 0, "%s is still NOT NULL" % name)
            self.assertEqual(columns["actor"][3], 1)
            self.assertEqual(columns["action"][3], 1)
            self.assertEqual(columns["created_at"][3], 1)
            self.assertEqual(columns["detail"][3], 1, "detail must be NOT NULL")
            self.assertEqual(columns["detail"][4], "'{}'")
            keys = list(con.execute("PRAGMA foreign_key_list(admin_log)"))
            self.assertEqual(len(keys), 1)
            self.assertEqual((keys[0][2], keys[0][3]), ("accounts", "account_id"))
            self.assertEqual(keys[0][6], "SET NULL")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO admin_log (actor, action, created_at, detail)"
                    " VALUES (?, 'delete', ?, 'not json')", (ADMIN, TRIAL_START))
            con.rollback()
        finally:
            con.close()

    def test_the_rebuild_keeps_every_row_and_id(self):
        con = old_shape_database()
        try:
            before = log_values(con)
            status = app.migrate(con)
            self.assertEqual(log_values(con), before)
            self.assertEqual([row[0] for row in before], [1, 2, 3])
            self.assertEqual(status["tables"]["admin_log"]["rows"], 3)
            self.assertIn("admin_log.rebuilt", status["added"])
        finally:
            con.close()

    def test_a_second_migrate_is_a_no_op(self):
        con = old_shape_database()
        try:
            app.migrate(con)
            before = log_values(con)
            again = app.migrate(con)
            self.assertEqual(again["added"], [])
            self.assertEqual(log_values(con), before)
        finally:
            con.close()

    def test_both_append_only_triggers_survive_the_rebuild(self):
        con = old_shape_database()
        try:
            app.migrate(con)
            with self.assertRaises(sqlite3.IntegrityError) as caught:
                con.execute("UPDATE admin_log SET actor = 'someone'")
            con.rollback()
            self.assertEqual(str(caught.exception), "the admin log is append-only")
            with self.assertRaises(sqlite3.IntegrityError) as caught:
                con.execute("DELETE FROM admin_log")
            con.rollback()
            self.assertEqual(str(caught.exception), "the admin log is append-only")
            self.assertEqual(len(log_values(con)), 3)
        finally:
            con.close()


class LogWriterTests(unittest.TestCase):
    """`log_admin` is the one writer, and it refuses an anonymous line."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        app.migrate(self.con)
        self.con.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.con.close()

    def test_log_admin_is_the_only_insert_in_app(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("INSERT INTO admin_log"), 1)

    def test_it_writes_one_line_with_an_iso_time(self):
        line_id = app.log_admin(self.con, ADMIN, "delete",
                                detail={"email": "gone@example.com"})
        self.con.commit()
        row = self.con.execute(
            "SELECT * FROM admin_log WHERE id = ?", (line_id,)).fetchone()
        self.assertEqual(row["actor"], ADMIN)
        self.assertEqual(row["action"], "delete")
        self.assertIsNone(row["account_id"])
        self.assertEqual(row["detail"], '{"email":"gone@example.com"}')
        self.assertRegex(row["created_at"], ISO)
        self.assertEqual(
            self.con.execute("SELECT count(*) FROM admin_log").fetchone()[0], 1)

    def test_it_refuses_a_line_with_no_actor(self):
        for actor in ("", "   ", None):
            with self.assertRaises(ValueError):
                app.log_admin(self.con, actor, "delete")
        self.assertEqual(
            self.con.execute("SELECT count(*) FROM admin_log").fetchone()[0], 0)


class LogRouteTests(AdminBase):
    """Every POST route under /admin leaves exactly one line on success.

    The routes come from the module's own dispatcher table, not from a list
    here, so an action added to the console is enumerated on the day it lands;
    a route with no success payload fails the walk until the card that adds the
    action adds one, and the count (exactly one new line) proves the route
    writes through `log_admin`.
    """

    def test_the_dispatch_table_is_the_admin_surface(self):
        routes = dict(app.ADMIN_POST_ROUTES)
        self.assertTrue(routes, "the console has no dispatcher table")
        for route, handler in routes.items():
            self.assertTrue(route.startswith("/admin/"), route)
            self.assertTrue(callable(getattr(app.Handler, handler, None)),
                            "%s names no handler" % route)

    def test_no_admin_route_bypasses_the_table(self):
        # The route walk can only enumerate what the table names, so an
        # `/admin/...` literal anywhere else in the module is a route the walk
        # would miss — and therefore a console action that could ship unlogged.
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        literal = set(re.findall(r'"(/admin/[^"]*)"', source))
        self.assertEqual(
            sorted(literal), sorted(app.ADMIN_POST_ROUTES),
            "an /admin route outside ADMIN_POST_ROUTES cannot be walked")

    def test_every_admin_post_route_writes_exactly_one_line(self):
        """Each action's success payload, and whether its line names an account.

        A code's mint and revoke act on the code, not on an account, so their
        lines carry `account_id` NULL with the prefix in `detail` (ODL-966);
        the re-point moves an account's address and names it. The delete acts
        on an account whose row is removed in the same transaction, so its
        line also carries `account_id` NULL and keeps the address in
        `previous_email` (ODL-964). The pair is written out per route here, so
        a new action fails the walk until its payload and its account
        expectation are added beside it.
        """
        def payload(route: str, target: str) -> tuple[str, bool]:
            if route == "/admin/repoint":
                return form(current_email=target,
                            new_email="new-%s" % target), True
            if route == "/admin/delete":
                return form(email=target, backup_choice="keep7"), False
            if route == "/admin/codes":
                return form(days="14"), False
            if route == "/admin/codes/revoke":
                status, _headers, body = request(
                    self.port, "POST", "/admin/codes", form(days="14"),
                    cookie=self.admin_cookie)
                self.assertEqual(status, 200, body[:400])
                message = re.search(
                    r'<pre class="invitation">(.*?)</pre>',
                    body.decode("utf-8"), re.S)
                self.assertIsNotNone(message, "the mint answer is not an invitation")
                assert message is not None
                code = re.search(
                    r"^Your invitation code: ([A-Z0-9]+)$",
                    html.unescape(message.group(1)), re.M)
                self.assertIsNotNone(code, "the invitation carries no code line")
                assert code is not None
                prefix = app.normalise_invitation_code(code.group(1))[:2]
                return form(prefix=prefix), False
            self.fail("add this console action's success payload here,"
                      " or it ships unlogged")

        for route, _handler in sorted(app.ADMIN_POST_ROUTES.items()):
            with self.subTest(route=route):
                target = self.email()
                account = self.seed_account(target)
                if route == "/admin/delete":
                    # The destroy's own write, before the console's: the row it
                    # leaves is what the second POST finds.
                    self.mark_destroyed(target)
                body_text, names_account = payload(route, target)
                before = len(self.log_rows())
                status, _headers, body = request(
                    self.port, "POST", route, body_text,
                    cookie=self.admin_cookie)
                self.assertEqual(status, 200, body[:400])
                lines = self.log_rows()
                self.assertEqual(len(lines), before + 1,
                                 "%s wrote %d lines" % (route, len(lines) - before))
                line = lines[-1]
                self.assertEqual(line["actor"], ADMIN)
                self.assertTrue(line["action"].strip())
                self.assertEqual(line["account_id"],
                                 int(account["id"]) if names_account else None)
                self.assertRegex(line["created_at"], ISO)
                if route == "/admin/delete":
                    # The line outlives its account: `account_id` is NULL by
                    # the foreign key, and the address survives in the line.
                    self.assertIsNone(line["account_id"])
                    self.assertEqual(line["previous_email"], target)
                    self.assertEqual(line["action"], "delete")
                    self.assertIsNone(self.account(target))


class LogViewTests(AdminBase):
    """The console's Log section: the record, read-only."""

    def test_a_line_survives_its_account_with_the_address_in_detail(self):
        target = self.email()
        before = self.seed_account(target)
        new = "new-%s" % target
        status, _headers, body = self.repoint(target, new)
        self.assertEqual(status, 200, body[:400])
        connection = self.connect()  # connect() turns foreign keys on
        try:
            self.assertEqual(
                connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            connection.execute("DELETE FROM accounts WHERE id = ?",
                               (int(before["id"]),))
            connection.commit()
            line = connection.execute(
                "SELECT * FROM admin_log WHERE account_id IS NULL"
                " ORDER BY id DESC LIMIT 1").fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(line, "the log line did not outlive its account")
        self.assertEqual(line["actor"], ADMIN)
        self.assertEqual(line["action"], "repoint")
        self.assertEqual(line["previous_email"], target)
        self.assertEqual(line["new_email"], new)
        self.assertEqual(json.loads(line["detail"]), {"email": new})
        self.assertRegex(line["created_at"], ISO)
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        section = log_section(body.decode("utf-8"))
        self.assertIn(new, section, "the console does not show the detail's address")
        self.assertIn(ADMIN, section)
        self.assertIn("repoint", section)

    def test_the_log_section_is_read_only(self):
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertNotIn("<script", text.lower())
        section = log_section(text).lower()
        for tag in ("<form", "<button", "<input", "<select", "<textarea",
                    "<a ", "method=", "action=", "onclick", "onchange"):
            self.assertNotIn(tag, section, "the log view carries %s" % tag)

    def test_the_time_is_the_sheets_time_first_composite(self):
        """BRAND.md §Voice: the sheet's only date-and-time composite leads
        with the time (`03:10 UTC on 15 December 2026`); the date-first comma
        form was this card's own and no other surface carries it."""
        self.assertEqual(app.admin_log_time("2026-11-27T20:48:48Z"),
                         "20:48:48 UTC on 27 November 2026")
        self.assertEqual(app.admin_log_time("2026-12-05T03:10:00Z"),
                         "03:10:00 UTC on 5 December 2026")

    def test_the_time_column_is_sized_by_the_time_not_the_addresses(self):
        """A legal address must not squeeze the timestamp mid-token.

        Brand gate: with the auto layout two 254-character addresses claimed
        the row, the Time column fell to 72 px and `overflow-wrap:anywhere`
        broke `20:48:48` inside the token. The table is fixed with a declared
        width for each column, and only the address cells break inside a
        token (BRAND.md §Typography, the numbers bullet).
        """
        page = app.render_admin(allowed=True)
        found = re.search(r"<style>(.*?)</style>", page, re.S)
        assert found is not None, "the console page carries no <style>"
        sheet = re.sub(r"/\*.*?\*/", "", found.group(1), flags=re.S)
        self.assertRegex(sheet, r"table\.log\{[^}]*table-layout:fixed")
        widths = [float(value) for value in re.findall(
            r"table\.log th:nth-child\(\d\)\{width:([\d.]+)%\}", sheet)]
        self.assertEqual(len(widths), 4, "every log column needs its width")
        self.assertAlmostEqual(sum(widths), 100.0)
        self.assertGreaterEqual(widths[0], 20.0,
                                "the Time column is too narrow for the time")
        self.assertRegex(sheet,
                         r"table\.log td:first-child\{overflow-wrap:normal\}")
        self.assertRegex(sheet, r"table\.log td\{[^}]*overflow-wrap:anywhere")


class LogLimitTests(AdminBase):
    """Fifty lines, newest first, and nothing older."""

    def test_the_console_shows_the_last_fifty_newest_first(self):
        connection = self.connect()
        try:
            for index in range(1, 52):
                connection.execute(
                    "INSERT INTO admin_log (account_id, actor, action, detail,"
                    " created_at) VALUES (NULL, ?, 'repoint', ?, ?)",
                    ("actor%02d@example.com" % index,
                     json.dumps({"email": "gone%02d@example.com" % index}),
                     "2026-11-27T18:%02d:00Z" % index))
            connection.commit()
        finally:
            connection.close()
        status, _headers, body = request(
            self.port, "GET", "/admin", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        section = log_section(body.decode("utf-8"))
        self.assertEqual(len(re.findall(r"<tr><td>", section)), 50)
        self.assertIn("actor51@example.com", section)
        self.assertNotIn("actor01@example.com", section)
        self.assertLess(section.index("actor51@example.com"),
                        section.index("actor02@example.com"))
        self.assertIn("18:51:00 UTC on 27 November 2026", section)
        self.assertIn("gone51@example.com", section)
        self.assertNotIn("gone01@example.com", section)


class SignOutTests(AdminBase):
    """ODL-1010: the console header carries the same control and the same route.

    The console renders for a signed-in account only, and its 403 "Not here."
    page is the measured dead end: the header carries the form on both, so a
    signed-in non-admin can end the session instead of clearing cookies by hand.
    """

    CONTROL = ('<form method="post" action="/account/signout">'
               '<button class="secondary" type="submit">Sign out</button></form>')

    def test_the_console_header_carries_the_sign_out_on_the_allowed_and_forbidden_pages(self):
        target = self.email()
        self.seed_account(target)
        cookie = self.sign_in(target)
        for path, expected in (("/admin", 200),):
            status, _headers, body = request(self.port, "GET", path,
                                             cookie=self.admin_cookie)
            self.assertEqual(status, expected, body[:300])
            text = body.decode("utf-8")
            self.assertEqual(text.count('action="/account/signout"'), 1, path)
            self.assertIn(self.CONTROL, text, path)
        # The signed-in non-admin's 403 is the dead end this control fixes.
        status, _headers, body = request(self.port, "GET", "/admin",
                                        cookie=cookie)
        self.assertEqual(status, 403, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>%s</h1>" % FORBIDDEN_HEAD, text)
        self.assertEqual(text.count('action="/account/signout"'), 1)
        self.assertIn(self.CONTROL, text)
        self.assertIsNone(re.search(r"<a\b[^>]*>\s*Sign out\s*</a>", text))

    def test_the_console_press_lands_on_the_sign_in_page_and_clears_the_cookie(self):
        status, headers, body = request(
            self.port, "POST", "/account/signout", body="",
            cookie=self.admin_cookie)
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/login?signed-out=1")
        cleared = headers.get("Set-Cookie", "")
        self.assertIn(app.SESSION_COOKIE + "=;", cleared)
        self.assertIn("Max-Age=0", cleared)
        self.assertIn("Path=/", cleared)
        # The browser now holds no cookie, so the console is a 303 to /login.
        status, headers, body = request(self.port, "GET", "/admin")
        self.assertEqual(status, 303, body[:200])
        self.assertEqual(headers.get("Location"), "/login")

    def test_a_cross_site_press_on_the_console_surface_answers_the_account_refusal(self):
        status, _headers, body = request(
            self.port, "POST", "/account/signout", body="",
            cookie=self.admin_cookie, origin="https://evil.example")
        self.assertEqual(status, 403, body[:300])
        text = body.decode("utf-8")
        self.assertIn("That form came from another site.", text)
        self.assertIn("Nothing was changed.", text)
        self.assertIn('href="/account">Go to your account</a>', text)
        # One route names one surface; the console is still reachable.
        status, _headers, body = request(self.port, "GET", "/admin",
                                        cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:200])


if __name__ == "__main__":
    unittest.main()
