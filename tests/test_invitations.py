#!/usr/bin/python3
"""Invitation codes: minted once, listed, revoked, dead after fourteen days.

ODL-966. Medium tests for the routes (the real `app.py` on a loopback socket,
a throwaway database, outbox and admin-email file) and small ones for the
format, the normalisation and the four states. No machine is ordered, nothing
is delivered and no live store is touched.

What is pinned here, in the card's own words:

* a mint shows the plaintext once, inside the whole invitation the email
  carries (ODL-1013), with ``This is the only time the code is shown.``, and
  stores only its SHA-256 and its two-character prefix;
* the console's answer is `templates/emails/invite.txt` with the code filled,
  byte for byte, and the code from that message redeems at `/register` first
  try;
* the alphabet drops `0/O/1/I`, the code is shown as one block, and
  normalisation strips spaces and hyphens and uppercases before hashing;
* ``days`` is 1-30 with 14 as the default, ``expires_at`` is
  ``generated_at + days``, and a value outside the range is a field error that
  mints nothing;
* one ``admin_log`` line per mint and per revoke, none for a second revoke,
  and no mail is queued;
* ``code_state()`` decides outstanding/redeemed/expired/revoked from the row
  and the clock alone — a fixture clock drives all four, including the
  fourteen-day boundary;
* a redeemed or expired code refuses the revoke with one sentence and changes
  nothing;
* the console lists every code's prefix, minted, expires, state and redeemer,
  with a Revoke control only on an outstanding row;
* registration spends a code once, in the same transaction as the account it
  creates: missing, unknown, revoked, expired and redeemed all answer one
  sentence and write nothing, and the conditional UPDATE reports one row and
  then zero (ODL-967);
* the plaintext never survives the mint in the database, the log or a later
  page.

    /usr/bin/python3 -m unittest tests.test_invitations -v
"""

from __future__ import annotations

import hashlib
import html
import http.client
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402

SIGN_IN = "a long enough password"
ADMIN = "admin@example.com"
TRIAL_START = "2026-11-20T09:00:00Z"
TRIAL_END = "2026-12-04T09:00:00Z"
SHOWN_ONCE = "This is the only time the code is shown."
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
CODE_TEXT = re.compile(r'<pre class="invitation">(.*?)</pre>', re.S)
CODE_LINE = re.compile(r"^Your invitation code: ([A-Z0-9]{6})$", re.M)

COLUMNS = (
    "id", "code_hash", "code_prefix", "generated_at", "expires_at", "days",
    "created_by", "revoked_at", "revoked_by", "redeemed_by_account_id",
    "redeemed_at", "detail",
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(port: int, method: str, path: str, body: str | None = None,
            *, cookie: str | None = None, origin: str | None = None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    sent = {"Content-Type": "application/x-www-form-urlencoded",
            "Connection": "close"}
    if cookie:
        sent["Cookie"] = cookie
    if origin:
        sent["Origin"] = origin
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


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(stamp_text: str) -> datetime:
    return datetime.strptime(stamp_text, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# the format, the normalisation and the four states (small tests)


class CodeFormatTests(unittest.TestCase):
    """What a minted code is, and what the store keeps of it."""

    def test_the_alphabet_drops_the_four_characters_people_confuse(self):
        alphabet = app.INVITATION_ALPHABET
        self.assertEqual(len(set(alphabet)), len(alphabet), "a repeated letter")
        self.assertEqual(len(alphabet), 32, "32 characters, not %d" % len(alphabet))
        for confused in "0O1I":
            self.assertNotIn(confused, alphabet)
        self.assertTrue(alphabet.isupper() or alphabet.replace("2", "").isupper())

    def test_a_code_is_one_block_of_six(self):
        pattern = re.compile(r"^[A-Z2-9]{6}$")
        for _ in range(200):
            shown, digest, prefix = app.new_invitation_code()
            self.assertRegex(shown, pattern)
            normalised = shown.replace("-", "")
            self.assertEqual(len(normalised), app.INVITATION_LENGTH)
            self.assertNotRegex(normalised, r"[0O1I]")
            self.assertEqual(digest, hashlib.sha256(normalised.encode()).hexdigest())
            self.assertEqual(prefix, normalised[:2])

    def test_the_prefix_is_two_characters_and_the_hash_is_the_normalised_code(self):
        shown, digest, prefix = app.new_invitation_code()
        normalised = app.normalise_invitation_code(shown)
        self.assertEqual(len(prefix), 2)
        self.assertEqual(prefix, normalised[:2])
        self.assertEqual(digest, app.hash_invitation_code(normalised))

    def test_normalisation_strips_spaces_and_hyphens_and_uppercases(self):
        text = "  abcd -efgh jklm-npqr stuv "
        self.assertEqual(app.normalise_invitation_code(text), "ABCDEFGHJKLMNPQRSTUV")
        self.assertEqual(
            app.hash_invitation_code(text),
            app.hash_invitation_code("ABCD-EFGH-JKLM-NPQR-STUV"))
        self.assertEqual(
            app.hash_invitation_code("abcd efgh jklm npqr stuv"),
            app.hash_invitation_code("ABCDEFGHJKLMNPQRSTUV"))

    def test_two_mints_differ(self):
        self.assertEqual(len({app.new_invitation_code()[0] for _ in range(500)}), 500)

    def test_the_days_field_is_blank_default_or_one_to_thirty(self):
        self.assertEqual(app.invitation_days(""), app.INVITATION_DAYS)
        self.assertEqual(app.invitation_days("   "), app.INVITATION_DAYS)
        self.assertEqual(app.invitation_days(" 1 "), 1)
        self.assertEqual(app.invitation_days("30"), 30)
        for bad in ("0", "31", "-1", "abc", "14.5", "1e2"):
            self.assertIsNone(app.invitation_days(bad), bad)


class CodeStateTests(unittest.TestCase):
    """The one place the four states are decided, driven by a fixture clock."""

    NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)

    def row(self, *, minted_days_ago: int = 0, days: int = 14,
            revoked: bool = False, redeemed: bool = False) -> dict:
        generated = self.NOW - timedelta(days=minted_days_ago)
        return {
            "generated_at": stamp(generated),
            "expires_at": stamp(generated + timedelta(days=days)),
            "days": days,
            "revoked_at": stamp(generated) if revoked else None,
            "redeemed_at": stamp(generated) if redeemed else None,
        }

    def test_fifteen_days_old_with_fourteen_days_reads_expired(self):
        self.assertEqual(app.code_state(self.row(minted_days_ago=15), self.NOW),
                         "expired")

    def test_thirteen_days_old_with_fourteen_days_reads_outstanding(self):
        self.assertEqual(app.code_state(self.row(minted_days_ago=13), self.NOW),
                         "outstanding")

    def test_the_boundary_is_the_expiry_instant_itself(self):
        row = self.row(minted_days_ago=14)
        self.assertEqual(app.code_state(row, self.NOW), "expired")
        self.assertEqual(
            app.code_state(row, self.NOW - timedelta(seconds=1)), "outstanding")

    def test_a_redeemed_row_reads_redeemed(self):
        self.assertEqual(app.code_state(self.row(redeemed=True), self.NOW), "redeemed")

    def test_a_revoked_row_reads_revoked(self):
        self.assertEqual(app.code_state(self.row(revoked=True), self.NOW), "revoked")

    def test_the_state_is_read_from_a_sqlite_row_too(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        try:
            connection.execute(
                "CREATE TABLE invitation_codes (expires_at TEXT, revoked_at TEXT,"
                " redeemed_at TEXT)")
            connection.execute(
                "INSERT INTO invitation_codes VALUES (?, NULL, NULL)",
                (stamp(self.NOW - timedelta(days=1)),))
            row = connection.execute("SELECT * FROM invitation_codes").fetchone()
        finally:
            connection.close()
        self.assertEqual(app.code_state(row, self.NOW), "expired")
        self.assertEqual(app.code_state(row, self.NOW - timedelta(days=2)),
                         "outstanding")


class SchemaTests(unittest.TestCase):
    """The table exists with the card's columns, and migrate is idempotent."""

    def fresh(self) -> sqlite3.Connection:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.executescript(app.SCHEMA)
        return connection

    def test_the_table_has_exactly_the_columns_the_card_names(self):
        connection = self.fresh()
        try:
            columns = tuple(row[1] for row in connection.execute(
                "PRAGMA table_info(invitation_codes)"))
        finally:
            connection.close()
        self.assertEqual(columns, COLUMNS)

    def test_the_hash_and_the_prefix_are_unique(self):
        connection = self.fresh()
        try:
            sql = ("INSERT INTO invitation_codes (code_hash, code_prefix,"
                   " generated_at, expires_at, days, created_by, detail)"
                   " VALUES (?, ?, '2026-12-01T00:00:00Z',"
                   " '2026-12-15T00:00:00Z', 14, ?, '{}')")
            connection.execute(sql, ("a" * 64, "ABCDEFGH", ADMIN))
            for hash_value, prefix in (("a" * 64, "IJKLMNPQ"),
                                        ("b" * 64, "ABCDEFGH")):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(sql, (hash_value, prefix, ADMIN))
        finally:
            connection.close()

    def test_a_days_value_outside_the_range_cannot_be_stored(self):
        connection = self.fresh()
        try:
            for days in (0, 31):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO invitation_codes (code_hash, code_prefix,"
                        " generated_at, expires_at, days, created_by, detail)"
                        " VALUES (?, ?, '2026-12-01T00:00:00Z',"
                        " '2026-12-15T00:00:00Z', ?, ?, '{}')",
                        ("c" * 64, "QRSTUVWX", days, ADMIN))
        finally:
            connection.close()

    def test_migrate_adds_the_table_once_and_changes_no_existing_row(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(app.SCHEMA)
            connection.execute("DROP TABLE invitation_codes")
            connection.execute(
                "INSERT INTO waitlist (email, created_at, token, source)"
                " VALUES ('early@example.com', ?, 'tok-1', 'web')", (TRIAL_START,))
            connection.commit()
            first = app.migrate(connection)
            self.assertTrue(first["tables"]["invitation_codes"]["created"])
            row = connection.execute("SELECT * FROM waitlist").fetchone()
            self.assertEqual((row["email"], row["token"]), ("early@example.com", "tok-1"))
            second = app.migrate(connection)
            self.assertFalse(second["tables"]["invitation_codes"]["created"])
            rows = connection.execute("SELECT id, email, token FROM waitlist").fetchall()
            self.assertEqual([tuple(item) for item in rows],
                             [(1, "early@example.com", "tok-1")])
            self.assertEqual(
                connection.execute(
                    "SELECT count(*) FROM invitation_codes").fetchone()[0], 0)
        finally:
            connection.close()


# ---------------------------------------------------------------------------
# the routes (medium tests)


class InvitationBase(unittest.TestCase):
    """One real service per class, a throwaway database, outbox and admin file."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-invitations-")
        cls.dir = Path(cls.tmp.name)
        cls.db = cls.dir / "waitlist.db"
        cls.outbox = cls.dir / "outbox"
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
            ODILE_ADMIN_EMAIL=ADMIN,
            ODILE_KEYS_USAGE=str(cls.dir / "keys-usage.json"),
            # The bench's door (ODL-949): the redemption cases post to
            # `/register`, and a closed door answers 302 before the form is
            # parsed (ODL-967).
            ODILE_REGISTER="open",
        )
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")], env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        wait_health(cls.port, cls.proc)
        cls._counter = 0
        cls.seed_account(ADMIN)
        cls.admin_cookie = cls.sign_in(ADMIN)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()

    @classmethod
    def connect(cls) -> sqlite3.Connection:
        connection = sqlite3.connect(cls.db, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def slug_for(email_address: str) -> str:
        return "odl-" + hashlib.sha256(email_address.encode()).hexdigest()[:6]

    @classmethod
    def seed_account(cls, email_address: str) -> int:
        """One account row and its tenant row; returns the account's id."""
        slug = cls.slug_for(email_address)
        connection = cls.connect()
        try:
            connection.execute(
                "INSERT OR IGNORE INTO tenants (slug, email, ssh_public_key,"
                " state, plan, ipv4, server_id, release, created_at)"
                " VALUES (?, ?, ?, 'invited', 'alpha', '203.0.113.41', ?,"
                " '2026.11.1', ?)",
                (slug, email_address, app.throwaway_boot_key(),
                 hashlib.sha256(("server:" + email_address).encode()).hexdigest()[:12],
                 TRIAL_START))
            connection.execute(
                "INSERT OR IGNORE INTO accounts (slug, email, password_hash,"
                " recovery_hash, confirm_token_hash, confirm_expires_at,"
                " email_verified_at, trial_started_at, trial_ends_at,"
                " provision_state, created_at)"
                " VALUES (?, ?, ?, NULL, ?, '2026-11-21T09:00:00Z', ?, ?, ?,"
                " 'ready', ?)",
                (slug, email_address, app.hash_password(SIGN_IN),
                 hashlib.sha256(("confirm:" + email_address).encode()).hexdigest(),
                 TRIAL_START, TRIAL_START, TRIAL_END, TRIAL_START))
            connection.commit()
            return int(connection.execute(
                "SELECT id FROM accounts WHERE email = ?",
                (email_address,)).fetchone()["id"])
        finally:
            connection.close()

    @classmethod
    def sign_in(cls, email_address: str) -> str:
        status, headers, body = request(
            cls.port, "POST", "/signin",
            form(email=email_address, password=SIGN_IN))
        assert status == 303, (status, body[:300])
        return headers["Set-Cookie"].split(";")[0]

    def email(self) -> str:
        type(self)._counter += 1
        return "code-target%d@example.com" % type(self)._counter

    def mint(self, days: str | None = None, *, cookie: str | None = None,
             origin: str | None = None):
        payload = {} if days is None else {"days": days}
        return request(self.port, "POST", "/admin/codes", form(**payload),
                       cookie=self.admin_cookie if cookie is None else cookie,
                       origin=origin)

    def revoke(self, prefix: str, *, cookie: str | None = None,
               origin: str | None = None):
        return request(self.port, "POST", "/admin/codes/revoke",
                       form(prefix=prefix),
                       cookie=self.admin_cookie if cookie is None else cookie,
                       origin=origin)

    def console(self) -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations", cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def codes(self) -> list[sqlite3.Row]:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM invitation_codes ORDER BY id").fetchall()
        finally:
            connection.close()

    def log_rows(self) -> list[sqlite3.Row]:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM admin_log ORDER BY id").fetchall()
        finally:
            connection.close()

    def code_by_prefix(self, prefix: str) -> sqlite3.Row | None:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM invitation_codes WHERE code_prefix = ?",
                (prefix,)).fetchone()
        finally:
            connection.close()

    def update_code(self, prefix: str, **values) -> None:
        assignments = ", ".join("%s = ?" % name for name in values)
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE invitation_codes SET %s WHERE code_prefix = ?" % assignments,
                tuple(values.values()) + (prefix,))
            connection.commit()
        finally:
            connection.close()

    def page_bytes(self) -> bytes:
        """The database as a stranger greps it: the file and its WAL."""
        blob = self.db.read_bytes()
        for suffix in ("-wal", "-shm"):
            extra = Path(str(self.db) + suffix)
            if extra.exists():
                blob += extra.read_bytes()
        return blob

    def named_code(self, body: bytes) -> str:
        """The one plaintext a mint response shows, in the invitation it renders.

        The answer is the whole email with the code filled (ODL-1013), so the
        code is read from its one line inside the copyable block, and the
        block itself must be the only one on the page.
        """
        found = CODE_TEXT.findall(body.decode("utf-8"))
        self.assertEqual(len(found), 1,
                         "the response does not render exactly one invitation")
        message = html.unescape(found[0])
        codes = CODE_LINE.findall(message)
        self.assertEqual(len(codes), 1,
                         "the invitation carries no single code line: %r" % codes)
        return codes[0]


class MintTests(InvitationBase):
    def test_a_mint_shows_the_code_once_and_stores_only_its_hash_and_prefix(self):
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200, body[:400])
        text = body.decode("utf-8")
        shown = self.named_code(body)
        self.assertIn(SHOWN_ONCE, text)
        self.assertEqual(text.count(shown), 1, "the plaintext is shown more than once")
        normalised = app.normalise_invitation_code(shown)
        self.assertNotRegex(normalised, r"[0O1I]")
        row = self.code_by_prefix(normalised[:2])
        self.assertIsNotNone(row, "the mint wrote no row")
        assert row is not None
        self.assertEqual(row["code_hash"],
                         hashlib.sha256(normalised.encode()).hexdigest())
        self.assertEqual(row["code_prefix"], normalised[:2])
        self.assertEqual(row["created_by"], ADMIN)
        self.assertEqual(row["days"], 14)
        self.assertRegex(row["generated_at"], ISO)
        self.assertRegex(row["expires_at"], ISO)
        self.assertEqual(json.loads(row["detail"]), {},
                         "the mint put more than the schema's empty JSON in detail")
        self.assertEqual(shown, normalised, "a six-character code is one block")
        self.assertNotIn("-", shown)
        self.assertNotIn(row["code_hash"], text)

    def test_the_mint_answer_is_the_invitation_template_with_the_code_filled(self):
        """ODL-1013: one template, so the pasted message is the delivered one."""
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200, body[:400])
        text = body.decode("utf-8")
        found = CODE_TEXT.findall(text)
        self.assertEqual(len(found), 1,
                         "the mint answer is not one copyable invitation")
        block = html.unescape(found[0])
        code = self.named_code(body)
        template = (ROOT / "templates" / "emails" / "invite.txt").read_text(
            encoding="utf-8")
        self.assertEqual(block, template.replace("{{CODE}}", code),
                         "the console's block is not the email's own body")
        self.assertEqual(text.count(code), 1,
                         "the code is painted more than once on the page")
        self.assertIn("Register here: https://test.odile.fyi/register", block)
        self.assertIn("Use the email address this invitation reached.", block)
        self.assertTrue(block.endswith("no price\n"),
                        "the alpha footer is not the message's last line")

    def test_the_three_named_lengths_set_expiry_from_the_mint(self):
        for days in (14, 1, 30):
            with self.subTest(days=days):
                status, _headers, body = self.mint(str(days))
                self.assertEqual(status, 200, body[:300])
                prefix = app.normalise_invitation_code(self.named_code(body))[:2]
                row = self.code_by_prefix(prefix)
                assert row is not None
                self.assertEqual(row["days"], days)
                self.assertEqual(parse(row["expires_at"]) - parse(row["generated_at"]),
                                 timedelta(days=days))

    def test_a_blank_days_field_is_the_fourteen_day_default(self):
        status, _headers, _body = request(
            self.port, "POST", "/admin/codes", form(days=""),
            cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(self.codes()[-1]["days"], 14)

    def test_a_body_with_no_field_mints_the_default(self):
        status, _headers, _body = request(
            self.port, "POST", "/admin/codes", "",
            cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(self.codes()[-1]["days"], 14)

    def test_a_days_value_outside_the_range_mints_nothing(self):
        for bad in ("0", "31", "-3", "abc", "2.5"):
            with self.subTest(days=bad):
                before = self.codes()
                lines = self.log_rows()
                status, _headers, body = self.mint(bad)
                self.assertEqual(status, 422, body[:400])
                text = body.decode("utf-8")
                self.assertIn("between 1 and 30", text)
                self.assertNotIn('<pre class="invitation">', text)
                self.assertEqual(len(self.codes()), len(before))
                self.assertEqual(len(self.log_rows()), len(lines))
                # The typed value comes back in its own field, and the message
                # is that field's: the input carries the ARIA pair and the
                # page-level error stays empty.
                self.assertIn('value="%s"' % bad, text)
                self.assertIn('id="days-err"', text)
                self.assertIn('aria-describedby="days-err"', text)
                self.assertIn('aria-invalid="true"', text)
                self.assertNotIn('id="admin-err"', text)

    def test_a_mint_writes_one_log_line_and_queues_no_mail(self):
        lines = self.log_rows()
        status, _headers, body = self.mint("7")
        self.assertEqual(status, 200)
        prefix = app.normalise_invitation_code(self.named_code(body))[:2]
        after = self.log_rows()
        self.assertEqual(len(after), len(lines) + 1)
        line = after[-1]
        self.assertEqual(line["actor"], ADMIN)
        self.assertIn("mint", line["action"])
        self.assertIsNone(line["account_id"])
        self.assertRegex(line["created_at"], ISO)
        detail = json.loads(line["detail"])
        self.assertEqual(detail.get("prefix"), prefix)
        self.assertFalse(list(self.outbox.rglob("*")) if self.outbox.exists() else [],
                         "a mint queued mail")

    def test_a_cross_site_mint_is_refused_and_mints_nothing(self):
        before = self.codes()
        status, _headers, _body = self.mint("14", origin="https://evil.example")
        self.assertEqual(status, 403)
        self.assertEqual(len(self.codes()), len(before))

    def test_a_signed_out_mint_goes_to_login(self):
        status, headers, _body = request(
            self.port, "POST", "/admin/codes", form(days="14"))
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")


class RevokeTests(InvitationBase):
    def outstanding(self) -> dict:
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200)
        shown = self.named_code(body)
        prefix = app.normalise_invitation_code(shown)[:2]
        return {"prefix": prefix, "shown": shown}

    def test_a_revoke_sets_the_two_columns_and_writes_one_line(self):
        code = self.outstanding()
        lines = self.log_rows()
        status, _headers, body = self.revoke(code["prefix"])
        self.assertEqual(status, 200, body[:400])
        text = body.decode("utf-8")
        self.assertIn("is revoked", text)
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        self.assertRegex(row["revoked_at"], ISO)
        self.assertEqual(row["revoked_by"], ADMIN)
        after = self.log_rows()
        self.assertEqual(len(after), len(lines) + 1)
        self.assertEqual(after[-1]["actor"], ADMIN)
        self.assertIn("revoke", after[-1]["action"])
        self.assertIsNone(after[-1]["account_id"])
        self.assertEqual(json.loads(after[-1]["detail"]).get("prefix"), code["prefix"])

    def test_a_second_revoke_answers_the_same_success_and_writes_no_line(self):
        code = self.outstanding()
        status, _headers, first = self.revoke(code["prefix"])
        self.assertEqual(status, 200)
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        revoked_at = row["revoked_at"]
        lines = self.log_rows()
        status, _headers, second = self.revoke(code["prefix"])
        self.assertEqual(status, 200)
        self.assertEqual(second.decode("utf-8"), first.decode("utf-8"),
                         "the second revoke does not answer the same page")
        after = self.code_by_prefix(code["prefix"])
        assert after is not None
        self.assertEqual(after["revoked_at"], revoked_at)
        self.assertEqual(len(self.log_rows()), len(lines))

    def test_a_redeemed_code_refuses_the_revoke_and_changes_nothing(self):
        code = self.outstanding()
        account_id = self.seed_account(self.email())
        self.update_code(code["prefix"],
                         redeemed_by_account_id=account_id,
                         redeemed_at="2026-12-02T10:00:00Z")
        lines = self.log_rows()
        status, _headers, body = self.revoke(code["prefix"])
        self.assertEqual(status, 422, body[:400])
        self.assertIn("was redeemed", body.decode("utf-8"))
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        self.assertIsNone(row["revoked_at"])
        self.assertIsNone(row["revoked_by"])
        self.assertEqual(len(self.log_rows()), len(lines))

    def test_an_expired_code_refuses_the_revoke_and_changes_nothing(self):
        code = self.outstanding()
        self.update_code(code["prefix"], generated_at="2026-10-18T09:00:00Z",
                         expires_at="2026-11-01T09:00:00Z")
        lines = self.log_rows()
        status, _headers, body = self.revoke(code["prefix"])
        self.assertEqual(status, 422, body[:400])
        self.assertIn("expired", body.decode("utf-8"))
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        self.assertIsNone(row["revoked_at"])
        self.assertEqual(len(self.log_rows()), len(lines))

    def test_an_unknown_prefix_is_a_refusal(self):
        status, _headers, body = self.revoke("ZZZZZZZZ")
        self.assertEqual(status, 422, body[:400])
        self.assertIn("No invitation code", body.decode("utf-8"))

    def test_the_revoke_input_is_normalised_before_it_is_read(self):
        code = self.outstanding()
        spaced = (" %s-%s " % (code["prefix"][:4].lower(),
                               code["prefix"][4:].lower()))
        status, _headers, body = self.revoke(spaced)
        self.assertEqual(status, 200, body[:400])
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        self.assertEqual(row["revoked_by"], ADMIN)

    def test_a_cross_site_revoke_is_refused_and_changes_nothing(self):
        code = self.outstanding()
        status, _headers, _body = self.revoke(
            code["prefix"], origin="https://evil.example")
        self.assertEqual(status, 403)
        row = self.code_by_prefix(code["prefix"])
        assert row is not None
        self.assertIsNone(row["revoked_at"])

    def codes_section(self, page: str) -> str:
        """The Invitations view's own part of the page: everything below the mint.

        The redesign gave the codes their own URL (ODL-1034), so the section is
        the whole `<h1>Invitations.</h1>` page — what the old `#invitations`
        section proved is now that the answer is on this view and nowhere else.
        """
        self.assertIn("<h1>Invitations.</h1>", page)
        return page

    def test_a_refused_revoke_answers_inside_the_codes_section(self):
        """The sentence sits beside the code it names, not in the re-point form.

        Brand gate round 2, must 3: a refused revoke rendered its sentence in
        `#admin-err`, which is inside `<form action="/admin/repoint">`, 383 px
        above the codes table and directly above "The account's current
        address". The codes section's own slot is `codes-err`.
        """
        code = self.outstanding()
        account_id = self.seed_account(self.email())
        self.update_code(code["prefix"], redeemed_by_account_id=account_id,
                         redeemed_at="2026-12-02T10:00:00Z")
        status, _headers, body = self.revoke(code["prefix"])
        self.assertEqual(status, 422, body[:400])
        page = body.decode("utf-8")
        sentence = app.INVITATION_REDEEMED % code["prefix"]
        self.assertIn(sentence, self.codes_section(page))
        self.assertIn('<p class="err" id="codes-err" role="alert">%s</p>'
                      % sentence, page)
        # The mint's own field error slot stays empty: one press, one alert.
        self.assertNotIn('id="days-err"', page)
        self.assertNotIn('id="admin-err"', page)
        accounts = request(self.port, "GET", "/admin", cookie=self.admin_cookie)[2]
        self.assertNotIn(sentence, accounts.decode("utf-8"))

    def test_a_revoke_notice_answers_inside_the_codes_section(self):
        code = self.outstanding()
        status, _headers, body = self.revoke(code["prefix"])
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        sentence = app.INVITATION_REVOKED % code["prefix"]
        self.assertIn(sentence, self.codes_section(page))
        self.assertNotIn('id="days-err"', page)


class ConsoleListTests(InvitationBase):
    """The codes section: every row, its state, its redeemer, its control."""

    def rows(self, page: str) -> list[str]:
        found = re.search(r'<table class="data">.*?<tbody>(.*?)</tbody>',
                          page, re.S)
        self.assertIsNotNone(found, "the console has no codes table")
        assert found is not None
        return re.findall(r"<tr>(.*?)</tr>", found.group(1), re.S)

    def test_the_section_lists_prefix_minted_expires_state_and_redeemer(self):
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200)
        shown = self.named_code(body)
        prefix = app.normalise_invitation_code(shown)[:2]
        page = self.console()
        row = next(item for item in self.rows(page)
                   if '<span class="mono">%s</span>' % prefix in item)
        self.assertIn(prefix, row)
        self.assertIn("UTC on", row)
        self.assertIn("outstanding", row)
        # The row's control is the quiet link to the confirm panel; the POST
        # form itself lives in that panel, never in the row (spec §4.6).
        self.assertIn('href="/admin/invitations?confirm=%s"' % prefix, row)
        self.assertIn("Revoke", row)

    def test_every_state_renders_and_only_an_outstanding_row_carries_revoke(self):
        outstanding = self.named_code(self.mint("14")[2])
        revoked = self.named_code(self.mint("14")[2])
        redeemed = self.named_code(self.mint("14")[2])
        expired = self.named_code(self.mint("14")[2])
        prefixes = {name: app.normalise_invitation_code(value)[:2]
                    for name, value in (("outstanding", outstanding),
                                        ("revoked", revoked),
                                        ("redeemed", redeemed),
                                        ("expired", expired))}
        self.assertEqual(self.revoke(prefixes["revoked"])[0], 200)
        self.update_code(prefixes["redeemed"],
                         redeemed_by_account_id=self.seed_account(
                             "redeemer@example.com"),
                         redeemed_at="2026-12-02T10:00:00Z")
        self.update_code(prefixes["expired"], generated_at="2026-10-18T09:00:00Z",
                         expires_at="2026-11-01T09:00:00Z")
        page = self.console()
        rows = self.rows(page)
        for state, prefix in prefixes.items():
            with self.subTest(state=state):
                row = next(item for item in rows
                           if '<span class="mono">%s</span>' % prefix in item)
                self.assertIn(state, row)
                has_control = ('?confirm=%s' % prefix) in row
                self.assertEqual(has_control, state == "outstanding",
                                 "%s row carries the wrong control" % state)
        redeemed_row = next(item for item in rows
                            if '<span class="mono">%s</span>'
                            % prefixes["redeemed"] in item)
        self.assertIn("redeemer@example.com", redeemed_row)
        outstanding_row = next(item for item in rows
                               if '<span class="mono">%s</span>'
                               % prefixes["outstanding"] in item)
        self.assertNotIn("@", outstanding_row)

    def test_the_page_has_no_script_and_no_third_party_request(self):
        page = self.console()
        self.assertNotIn("<script", page.lower())
        self.assertIsNone(re.search(
            r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', page))
        # The form posts to the path, with no fragment: the one-time answer is
        # on the first screen, and a fragment would scroll past the invalid
        # field and beat its `autofocus` (Brand gate round 3, finding 6).
        self.assertIn('action="/admin/codes"', page)
        self.assertNotIn("#invitations", page)


class RedemptionTests(InvitationBase):
    """Registration spends a code once, in the same transaction (ODL-967)."""

    SENTENCE = "That invitation code is not valid, or it has been used."

    def register(self, email_address: str, code: str | None):
        payload = dict(email=email_address, password=SIGN_IN,
                       password2=SIGN_IN, consent="yes")
        if code is not None:
            payload["code"] = code
        return request(self.port, "POST", "/register", form(**payload))

    def counts(self) -> tuple[tuple[int, int], tuple[int, int]]:
        connection = self.connect()
        try:
            return tuple(
                tuple(connection.execute(
                    "SELECT count(*), max(id) FROM %s" % table).fetchone())
                for table in ("accounts", "tenants"))
        finally:
            connection.close()

    def refused(self, email_address: str, code: str | None) -> None:
        """One bad code: 422, the one sentence, and the two tables unmoved."""
        before = self.counts()
        status, _headers, body = self.register(email_address, code)
        self.assertEqual(status, 422, body[:300])
        text = body.decode("utf-8")
        self.assertIn(self.SENTENCE, text)
        self.assertIn('id="code-err"', text)
        self.assertEqual(text.count('role="alert"'), 1)
        self.assertEqual(self.counts(), before, "a refused code wrote a row")

    def test_a_missing_code_is_refused(self):
        self.refused(self.email(), None)

    def test_an_unknown_code_is_refused(self):
        self.refused(self.email(), "ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ")

    def test_a_revoked_code_is_refused(self):
        status, _headers, body = self.mint("14")
        prefix = app.normalise_invitation_code(self.named_code(body))[:2]
        self.revoke(prefix)
        self.refused(self.email(), self.named_code(body))

    def test_an_expired_code_is_refused(self):
        status, _headers, body = self.mint("14")
        plain = app.normalise_invitation_code(self.named_code(body))
        self.update_code(plain[:2], generated_at="2026-01-01T00:00:00Z",
                         expires_at="2026-01-02T00:00:00Z")
        self.refused(self.email(), plain)

    def test_the_code_the_invitation_carries_registers_first_try(self):
        """The tester holds only the email: its code line is the door's credential."""
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200, body[:400])
        template = (ROOT / "templates" / "emails" / "invite.txt").read_text(
            encoding="utf-8")
        email_body = template.replace("{{CODE}}", self.named_code(body))
        found = CODE_LINE.findall(email_body)
        self.assertEqual(len(found), 1,
                         "the invitation carries no single code line")
        typed = found[0]
        address = self.email()
        status, _headers, registered = self.register(address, typed)
        self.assertEqual(status, 200, registered[:400])
        connection = self.connect()
        try:
            account = connection.execute(
                "SELECT * FROM accounts WHERE email = ?", (address,)).fetchone()
            code = connection.execute(
                "SELECT * FROM invitation_codes WHERE code_prefix = ?",
                (typed[:2],)).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(account, "the email's code made no account")
        self.assertIsNotNone(code)
        assert account is not None and code is not None
        self.assertEqual(code["redeemed_by_account_id"], account["id"])

    def test_a_redeemed_code_is_refused_the_second_time(self):
        status, _headers, body = self.mint("14")
        plain = self.named_code(body)
        first = self.email()
        self.assertEqual(self.register(first, plain)[0], 200, body[:300])
        self.refused(self.email(), plain)
        # The single redemption stands: one account, one code row.
        connection = self.connect()
        try:
            row = connection.execute(
                "SELECT c.redeemed_by_account_id, a.email AS email"
                " FROM invitation_codes AS c"
                " JOIN accounts AS a ON a.id = c.redeemed_by_account_id"
                " WHERE c.code_prefix = ?",
                (app.normalise_invitation_code(plain)[:2],)).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["email"], first)

    def test_the_conditional_update_reports_one_row_and_then_zero(self):
        """`rowcount` is the one-code-one-account rule, so it is pinned here.

        Two writers with one code: the first UPDATE reports the one row it
        moved, the second reports none because the WHERE clause no longer
        matches. The loser's rollback (tenant, account, event) is the route's,
        and the route's own second POST is the test above.
        """
        status, _headers, body = self.mint("14")
        self.assertEqual(status, 200, body[:300])
        prefix = app.normalise_invitation_code(self.named_code(body))[:2]
        row = self.code_by_prefix(prefix)
        account_id = self.seed_account(self.email())
        stamp = app.iso_stamp(datetime.now(timezone.utc))
        connection = self.connect()
        try:
            self.assertTrue(app.consume_invitation_code(
                connection, row["id"], account_id, stamp, "redeemer@example.com"))
            self.assertFalse(app.consume_invitation_code(
                connection, row["id"], account_id, stamp, "redeemer@example.com"))
            connection.commit()
        finally:
            connection.close()
        fresh = self.code_by_prefix(prefix)
        self.assertEqual(fresh["redeemed_by_account_id"], account_id)
        self.assertEqual(fresh["redeemed_at"], stamp)
        self.assertIn("redeemer@example.com", fresh["detail"])

    def test_the_conditional_update_refuses_a_revoked_or_expired_row(self):
        """The WHERE clause, not the caller's earlier read, is the gate."""
        stamp = app.iso_stamp(datetime.now(timezone.utc))
        account_id = self.seed_account("conditional@example.com")
        cases = {}
        status, _headers, body = self.mint("14")
        revoked = app.normalise_invitation_code(self.named_code(body))[:2]
        self.revoke(revoked)
        cases["revoked"] = self.code_by_prefix(revoked)["id"]
        status, _headers, body = self.mint("14")
        expired = app.normalise_invitation_code(self.named_code(body))[:2]
        self.update_code(expired, generated_at="2026-01-01T00:00:00Z",
                         expires_at="2026-01-02T00:00:00Z")
        cases["expired"] = self.code_by_prefix(expired)["id"]
        connection = self.connect()
        try:
            for state, code_id in cases.items():
                with self.subTest(state=state):
                    self.assertFalse(app.consume_invitation_code(
                        connection, code_id, account_id, stamp,
                        "redeemer@example.com"))
            connection.commit()
        finally:
            connection.close()
        for prefix in (revoked, expired):
            row = self.code_by_prefix(prefix)
            self.assertIsNone(row["redeemed_by_account_id"])
            self.assertIsNone(row["redeemed_at"])


class PlaintextTests(InvitationBase):
    """The plaintext exists in one response and nowhere afterwards."""

    def test_no_plaintext_survives_the_mint_in_the_store_the_log_or_a_page(self):
        status, _headers, body = self.mint("5")
        self.assertEqual(status, 200)
        shown = self.named_code(body)
        normalised = app.normalise_invitation_code(shown)
        prefix = normalised[:2]
        blob = self.page_bytes()
        self.assertIn(prefix.encode(), blob, "the prefix is not in the store")
        self.assertNotIn(shown.encode(), blob)
        self.assertNotIn(normalised.encode(), blob)
        self.assertEqual(body.count(normalised.encode()), 1,
                         "the one block is shown once")
        page = self.console().encode("utf-8")
        self.assertIn(prefix.encode(), page)
        self.assertNotIn(shown.encode(), page)
        self.assertNotIn(normalised.encode(), page)
        connection = self.connect()
        try:
            dump = "\n".join(
                str(tuple(row)) for table in ("admin_log", "invitation_codes")
                for row in connection.execute("SELECT * FROM %s" % table))
        finally:
            connection.close()
        self.assertNotIn(normalised, dump)
        self.assertIn(prefix, dump)
        queue = sorted(str(path) for path in self.outbox.rglob("*")) \
            if self.outbox.exists() else []
        self.assertEqual(queue, [], "a mint wrote mail")


if __name__ == "__main__":
    unittest.main()
