#!/usr/bin/python3
"""The registration → tenant → machine path (ODL-341).

Medium tests: the real `app.py` on a loopback socket and a throwaway database,
plus the root worker driven directly with a recorded provider. No machine is
ordered and no DNS is written; the live run is docs/evidence/a2-registration.md.

What is pinned here, in the card's own words:

* one POST makes one account row (unverified) and one confirmation email, and
  orders nothing; a second identical POST makes no second row;
* the trial is written once, at registration, and nothing later moves it;
* the confirmation POST spends the token once, sets `email_verified_at`, and
  only then queues one provision; a third click is harmless;
* the queue becomes a machine through the same `provision.run` the operator
  CLI calls, with the tenant row's one public key; the row records the machine
  id, the IPv4 and the key's label/first characters;
* a failed provision leaves no billed machine and a retryable reason;
* the seed the worker's token buys carries `sign_in_hash`, byte-equal to
  `accounts.password_hash`, and no forbidden/password key;
* the session cookie carries the row's epoch, and a bump refuses a second
  browser on its next request;
* one invitation code makes exactly one account and one trial: a missing,
  unknown, revoked, expired or already-redeemed code answers one sentence and
  writes no row, and the code's redemption is in the same transaction as the
  two inserts (ODL-967);
* the registration page carries one approved sentence, five fields (the
  invitation code first), one button, only first-party script and no
  third-party request;
* a host whose unit does not say `open` answers 302 to `/register` for GET and
  POST, writes no row and no mail, and both units pin their side of the gate
  (ODL-949);
* the privacy inventory names every `accounts.*` column.

    /usr/bin/python3 -m unittest tests.test_register -v
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import http.client
import importlib.util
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
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from service_harness import start_on_a_free_port  # noqa: E402
from test_web_pages import script_rule_problems  # noqa: E402

import app  # noqa: E402
import seed.seed as seed  # noqa: E402
from odilectl import keys, pool, provision  # noqa: E402
from odilectl import recycle as recycle_module  # noqa: E402
from odilectl.config import Config  # noqa: E402
from odilectl.errors import ProviderError  # noqa: E402
from odilectl.providers.base import Machine  # noqa: E402
from tests import box_fixture  # noqa: E402

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_register.py`
    import test_suite_isolation  # noqa: E402

INSTALLER = ROOT / "installer" / "odile_install.py"
SIGN_IN = "a long enough password"


def hetzner_paths(directory: Path) -> dict:
    """The BX11 pair's paths under a test's own directory (ODL-924).

    `provision.run` mints the tenant's sub-account pair before the order, so a
    test that runs the CLI without these four keys reads HQ's live token and
    writes to `/root/.odile/hetzner` — it minted real sub-accounts on box
    709870 (measured 2026-11-25: `odl-abc123`, `odl-e6e2bd`, `odl-c6e542` came
    from suite runs). `tests/box_fixture.py` supplies the API seam.
    """
    return {
        "hetzner_box_id": "709870",
        "hetzner_dir": str(directory / "hetzner"),
        "hetzner_keys": str(directory / "keys"),
        "seed_backup_pairs": str(directory / "seed-backup-pairs.json"),
    }


EMAIL_RE = re.compile(r"/confirm\?t=([0-9a-f]{64})")
SENTENCE = ("One password opens your machine and your account page. Your first "
            "sign-in shows you a recovery code \u2014 keep it somewhere off the machine.")
BOOT_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFh7hQkST5vRDolO3yqwCARRugZahMdc+WgR69JsoXG "
    "tenant@odile"
)

# ODL-947: the two guest answers the worker's second phase can get. `no_answer`
# is the real bench state right after the provider says "active"; `ready_answer`
# is the machine's own report once its /verify serves.
def no_answer(domain: str, slug: str):
    return None


def ready_answer(measurement: str):
    def probe(domain: str, slug: str):
        from odilectl.health import GuestAnswer

        return GuestAnswer(slug=slug, host="%s.%s" % (slug, domain),
                           measurement=measurement, release="2026.11.1",
                           verify_bytes=50000, checked_at="2026-11-24T08:49:07Z")
    return probe


# --------------------------------------------------------------------- helpers


def request(port: int, method: str, path: str, body: str | None = None,
            cookie: str | None = None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               "Connection": "close"}
    if cookie:
        headers["Cookie"] = cookie
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    data = response.read()
    result = (response.status, dict(response.getheaders()), data)
    connection.close()
    return result


def form(**fields) -> str:
    return urllib.parse.urlencode(fields)


def input_tag(text: str, name: str) -> str:
    """The one `<input name="…">` tag in a rendered page."""
    found = re.findall(r'<input\b[^>]*\bname="%s"[^>]*>' % re.escape(name), text)
    if len(found) != 1:
        raise AssertionError("%d input tags named %r" % (len(found), name))
    return found[0]


def described_by(text: str, name: str) -> list[str]:
    """The ids the control's `aria-describedby` names, in order, resolved.

    A screen reader hears a description only when the attribute names an
    element that exists, so every token is checked against an `id="…"` in the
    same page: an id that is merely present proves nothing (Brand gate round
    2, must 1).
    """
    tag = input_tag(text, name)
    match = re.search(r'aria-describedby="([^"]*)"', tag)
    if match is None:
        return []
    ids = match.group(1).split()
    for value in ids:
        if 'id="%s"' % value not in text:
            raise AssertionError("%r describes an absent #%s" % (name, value))
    return ids



#: The one sentence every bad code answers (ODL-967), so `/register` cannot be
#: asked which of unknown/revoked/expired/redeemed a code is.
INVITATION_SENTENCE = "That invitation code is not valid, or it has been used."

#: `register(code=MINT)` mints one for the post; `code=None` omits the field.
MINT = object()


def mint_code(db_path: Path, *, days: int = 14,
              generated: datetime | None = None) -> str:
    """One outstanding invitation code in `db_path`; returns its plaintext.

    The one helper every registration in this file posts with (ODL-967): the
    code is the door's own credential, so a test that posts without one is
    testing the refusal, not the flow. The row is written the way
    `POST /admin/codes` writes it — hash, prefix, the two instants, who minted
    it — and the plaintext is only ever returned to the caller.
    """
    start = generated or datetime.now(timezone.utc)
    connection = sqlite3.connect(db_path, timeout=10)
    try:
        # A six-character code stores a two-character prefix, so the unique
        # `code_prefix` space is 1,024 rows for the table's life; mint again on
        # a collision, exactly as `POST /admin/codes` does (ODL-1002's named
        # residual, not a test failure).
        for _attempt in range(20):
            plain, code_hash, prefix = app.new_invitation_code()
            try:
                connection.execute(
                    "INSERT INTO invitation_codes (code_hash, code_prefix, generated_at,"
                    " expires_at, days, created_by) VALUES (?, ?, ?, ?, ?, ?)",
                    (code_hash, prefix, app.iso_stamp(start),
                     app.iso_stamp(start + timedelta(days=days)), days,
                     "tests@example.com"))
                connection.commit()
                return plain
            except sqlite3.IntegrityError:
                connection.rollback()
                continue
        raise AssertionError("20 mint attempts all collided on code_prefix")
    finally:
        connection.close()


class FlowBase(unittest.TestCase):
    """One real service per class, one throwaway database and outbox."""

    #: The bench unit states `open` (ODL-949), and these classes exercise the
    #: door it opens; the closed-host classes below override this. The env var
    #: is removed first so an ambient value can never decide a test's side.
    REGISTER_ENV: dict = {"ODILE_REGISTER": "open"}

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-register-")
        cls.dir = Path(cls.tmp.name)
        cls.db = cls.dir / "waitlist.db"
        cls.outbox = cls.dir / "outbox"
        def environment(port: int) -> dict:
            env = dict(
                os.environ,
                ODILE_BIND="127.0.0.1",
                ODILE_PORT=str(port),
                ODILE_RATE_LIMIT="1000",
                ODILE_DB=str(cls.db),
                ODILE_OUTBOX=str(cls.outbox),
                ODILE_SESSION_KEY_FILE=str(cls.dir / "session.key"),
                ODILE_ATTEST=str(cls.dir / "attestation.json"),
                ODILE_ROADMAP=str(cls.dir / "roadmap.html"),
                ODILE_ACCOUNT_HOST="https://test.odile.fyi",
                ODILE_TENANT_DOMAIN="test.odile.fyi",
            )
            env.pop("ODILE_REGISTER", None)
            env.update(cls.REGISTER_ENV)
            return env

        cls.proc, cls.port = start_on_a_free_port(
            lambda port: [sys.executable, str(ROOT / "app.py")],
            env=environment, label="app.py", timeout=20.0,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=False)
        cls._counter = 0

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()

    def email(self) -> str:
        type(self)._counter += 1
        return "tester%d@example.com" % type(self)._counter

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def account(self, email: str) -> sqlite3.Row | None:
        connection = self.connect()
        try:
            return connection.execute("SELECT * FROM accounts WHERE email = ?",
                                      (email,)).fetchone()
        finally:
            connection.close()

    def tenant(self, slug: str) -> sqlite3.Row | None:
        connection = self.connect()
        try:
            return connection.execute("SELECT * FROM tenants WHERE slug = ?",
                                      (slug,)).fetchone()
        finally:
            connection.close()

    def make_ready_machine(self, email: str, *, verified: bool = True):
        """Make this registered account a ready owner of its machine.

        ODL-1113: a ready row is a machine owner only when the tenant row
        names the same server id and the tenant_state spine is live with the
        account role. Registration leaves both machine ids NULL; this fixture
        writes the healthy shape the provisioner and the spine record.
        """
        account = self.account(email)
        machine = hashlib.sha256(("server:" + email).encode()).hexdigest()[:12]
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE tenants SET server_id = ?, ipv4 = '203.0.113.41'"
                " WHERE slug = ?", (machine, account["slug"]))
            connection.execute(
                "UPDATE accounts SET provision_state = 'ready', server_id = ?,"
                " ipv4 = '203.0.113.41', email_verified_at = ? WHERE id = ?",
                (machine, account["trial_started_at"] if verified else None,
                 account["id"]))
            connection.execute(
                "INSERT OR REPLACE INTO tenant_state"
                " (slug, state, server_id, hostname, created_at, updated_at)"
                " VALUES (?, 'first_visit', ?, ?, ?, ?)",
                (account["slug"], machine, account["slug"],
                 account["trial_started_at"], account["trial_started_at"]))
            connection.commit()
        finally:
            connection.close()
        return self.account(email)

    def register(self, email: str, password: str = SIGN_IN, repeat: str | None = None,
                 consent: str = "yes", hp: str = "", code=MINT):
        fields = dict(
            email=email, password=password,
            password2=password if repeat is None else repeat,
            consent=consent, hp=hp)
        if code is MINT:
            code = self.mint()
        if code is not None:
            fields["code"] = code
        return request(self.port, "POST", "/register", form(**fields))

    def mint(self, **kwargs) -> str:
        """A fresh outstanding code in this service's store (ODL-967)."""
        return mint_code(self.db, **kwargs)

    def counts(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """(accounts (count, max id), tenants (count, max id)) — the no-write pin."""
        connection = self.connect()
        try:
            return tuple(
                tuple(connection.execute(
                    "SELECT count(*), max(id) FROM %s" % table).fetchone())
                for table in ("accounts", "tenants"))
        finally:
            connection.close()

    def code_row(self, plain: str):
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM invitation_codes WHERE code_hash = ?",
                (app.hash_invitation_code(plain),)).fetchone()
        finally:
            connection.close()

    def set_code(self, plain: str, **values) -> None:
        assignments = ", ".join("%s = ?" % name for name in values)
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE invitation_codes SET %s WHERE code_hash = ?" % assignments,
                tuple(values.values()) + (app.hash_invitation_code(plain),))
            connection.commit()
        finally:
            connection.close()

    def confirmation_token(self, account_id: int) -> str:
        path = self.outbox / "confirm" / ("%d.eml" % account_id)
        message = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
        body = message.get_body(preferencelist=("plain",)).get_content()
        match = EMAIL_RE.search(body)
        self.assertIsNotNone(match, body)
        return match.group(1)

    def confirmation_emails(self, account_id: int) -> list[Path]:
        directory = self.outbox / "confirm"
        if not directory.is_dir():
            return []
        return sorted(directory.glob("%d.eml" % account_id))

    def _assert_confirmed_repeat_answers(self, email: str, code: str,
                                         href: str, action: str):
        """A repeat registration of a confirmed address answers the designed
        already-confirmed state (ODL-1001 §10) and writes or queues nothing."""
        before_account = self.account(email)
        before_counts = self.counts()
        before_emails = self.confirmation_emails(before_account["id"])
        status, _headers, body = self.register(email, code=code)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn("<h1>This email is already confirmed.</h1>", text)
        self.assertIn(action, text)
        self.assertIn('href="%s"' % href, text)
        for gone in ("Check your email", "Confirmation email sent",
                     "Follow the link within 24 hours", "<form"):
            self.assertNotIn(gone, text)
        self.assertEqual(self.confirmation_emails(before_account["id"]),
                         before_emails)
        after_account = self.account(email)
        for column in ("email_verified_at", "provision_state",
                       "confirm_token_hash", "confirm_expires_at"):
            self.assertEqual(after_account[column], before_account[column], column)
        self.assertEqual(self.counts(), before_counts)
        code_row = self.code_row(code)
        self.assertIsNone(code_row["redeemed_at"])
        self.assertIsNone(code_row["redeemed_by_account_id"])


# ------------------------------------------------------------------ registration


class RegistrationTests(FlowBase):
    def test_one_post_makes_one_unverified_row_and_one_email_and_orders_nothing(self):
        email = self.email()
        status, _headers, body = self.register(email)
        self.assertEqual(status, 200, body[:400])
        self.assertIn(b"Check your email", body)
        # The confirmation is the sheet's Success row: the form is removed (the
        # render drops the block) and the state's message is a status region,
        # as `/claim`, `/forgot` and `/` carry it (BRAND.md §Component states,
        # ODL-1050).
        self.assertIn(b'<div role="status">', body)
        account = self.account(email)
        self.assertIsNotNone(account)
        self.assertIsNone(account["email_verified_at"])
        self.assertEqual(account["provision_state"], "unverified")
        self.assertIsNone(account["server_id"])
        self.assertIsNone(account["ipv4"])
        self.assertEqual(len(self.confirmation_emails(account["id"])), 1)
        tenant = self.tenant(account["slug"])
        self.assertIsNotNone(tenant)
        self.assertIsNone(tenant["server_id"])
        self.assertEqual(tenant["state"], "invited")
        self.assertEqual(tenant["email"], email)

    def test_a_second_identical_post_makes_no_second_row_and_moves_no_trial(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        first = self.account(email)
        second = self.register(email)[0]
        self.assertEqual(second, 200)
        again = self.account(email)
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["trial_started_at"], first["trial_started_at"])
        self.assertEqual(again["trial_ends_at"], first["trial_ends_at"])
        connection = self.connect()
        try:
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM accounts WHERE email = ?", (email,)).fetchone()[0], 1)
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM tenants WHERE email = ?", (email,)).fetchone()[0], 1)
        finally:
            connection.close()
        self.assertEqual(len(self.confirmation_emails(first["id"])), 1)
        # The resend mints a new link; the old one is dead, one message waits.
        token = self.confirmation_token(first["id"])
        self.assertNotEqual(token, hashlib.sha256(b"").hexdigest())

    def test_a_repeat_registration_of_a_confirmed_address_answers_sign_in(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm",
                                 form(token=token))[0], 303)
        self.assertIsNotNone(self.account(email)["email_verified_at"])
        self._assert_confirmed_repeat_answers(email, self.mint(),
                                              "/signin", "Sign in to your account")

    def test_a_repeat_registration_of_a_confirmed_ready_address_opens_the_machine(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm",
                                 form(token=token))[0], 303)
        self.make_ready_machine(email)
        self._assert_confirmed_repeat_answers(
            email, self.mint(),
            "https://%s.test.odile.fyi/login" % account["slug"],
            "Open your machine")

    def test_the_trial_is_fourteen_days_written_with_the_row(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        from datetime import datetime, timedelta, timezone
        start = datetime.strptime(account["trial_started_at"], "%Y-%m-%dT%H:%M:%SZ")
        end = datetime.strptime(account["trial_ends_at"], "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(end - start, timedelta(days=14))
        self.assertEqual(account["created_at"], account["trial_started_at"])

    def test_the_five_fields_own_their_errors(self):
        email = self.email()
        cases = [
            # ODL-967: the invitation code is a field with its own slot, and
            # its one sentence is the same for every bad state.
            ("code", dict(code="ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ")),
            ("email", dict(email="not an address")),
            ("password", dict(password="short")),
            ("password2", dict(repeat="something else entirely")),
            ("consent", dict(consent="")),
        ]
        for field, kwargs in cases:
            status, _headers, body = self.register(**{"email": email, **kwargs})
            self.assertEqual(status, 422, (field, body[:200]))
            text = body.decode("utf-8")
            self.assertIn('id="%s"' % field, text)
            # The code control answers to its help in every state, so the
            # instruction is its description and the error is appended
            # (Brand gate round 2, must 1).
            expected = {"code": ["code-help", "code-err"],
                        "password": ["password-hint", "password-err"]}
            self.assertEqual(described_by(text, field),
                             expected.get(field, ["%s-err" % field]))
            self.assertIn('id="%s-err"' % field, text)
            # Only the field named by the message carries the ARIA pair.
            others = [name for name in ("code", "email", "password", "password2",
                                        "consent") if name != field]
            for name in others:
                self.assertNotIn('aria-describedby="%s-err"' % name, text)
            # A field's message owns its own slot; the page-level slot stays
            # empty, so one submit never shows the same sentence twice.
            self.assertNotIn('id="register-err"', text)
        self.assertIsNone(self.account(email))

    def test_the_consent_tick_survives_a_rejected_form(self):
        """One mistyped password must not cost the reader their consent tick."""
        email = self.email()
        status, _headers, body = self.register(email, repeat="something else entirely")
        self.assertEqual(status, 422)
        text = body.decode("utf-8")
        self.assertRegex(text, r'name="consent"[^>]* checked')
        self.assertIn('value="%s"' % email, text)

    def test_the_page_carries_one_heading_five_fields_and_first_party_script_only(self):
        """ODL-1001 §8: one thing, one action — no lede, no money notice."""
        status, headers, body = request(self.port, "GET", "/register")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn("<h1>Register an account</h1>", text)
        self.assertNotIn(SENTENCE, text)
        self.assertNotIn("Nothing to pay", text)
        self.assertNotIn("The confirmation link works once", text)
        for name in ('name="code"', 'name="email"', 'name="password"',
                     'name="password2"', 'name="consent"'):
            self.assertIn(name, text)
        self.assertEqual(text.count("<button type=\"submit\">"), 1)
        self.assertEqual(script_rule_problems(text), [])
        self.assertNotIn("https://", text.replace("https://test.odile.fyi", ""))
        self.assertNotIn("Set-Cookie", headers)

    def test_the_honeypot_creates_nothing(self):
        email = self.email()
        status, _headers, _body = self.register(email, hp="bot")
        self.assertEqual(status, 200)
        self.assertIsNone(self.account(email))

    def test_a_database_error_still_answers_the_page(self):
        """A sqlite3 failure is a 500 screen, not a closed connection.

        Round 2 measured POST /register with the database swapped under the
        live instance: RemoteDisconnected, no body — the button appeared to do
        nothing. The retry loop's own 500 covered only exhaustion; the open and
        the reads now land in the same page-level slot.
        """
        email = self.email()
        plain = self.mint()
        moved = self.db.with_name(self.db.name + ".moved")
        if moved.exists():
            moved.unlink()
        os.replace(self.db, moved)
        self.db.mkdir()
        try:
            status, _headers, body = self.register(email, code=plain)
        finally:
            self.db.rmdir()
            os.replace(moved, self.db)
        self.assertEqual(status, 500, body[:300])
        text = body.decode("utf-8")
        self.assertIn('id="notice"', text)
        self.assertIn('role="alert"', text)
        self.assertIn("Something broke. Try again?", text)
        self.assertEqual(text.count('role="alert"'), 1)
        self.assertIn('value="%s"' % email, text)
        self.assertIn("Create account", text)
        # The service is healthy again: the same POST now makes the row.
        self.assertEqual(self.register(email)[0], 200)
        self.assertIsNotNone(self.account(email))


# ------------------------------------------------- the invitation gate (ODL-967)


class InvitationGateTests(FlowBase):
    """One code, one account, one trial — and no row without a code."""

    def assert_nothing_written(self, before, email) -> None:
        """The two tables are the same table: same counts, same maximum ids."""
        self.assertIsNone(self.account(email))
        self.assertEqual(self.counts(), before)

    def test_a_missing_code_is_refused_with_the_one_sentence_and_writes_nothing(self):
        email = self.email()
        before = self.counts()
        status, _headers, body = self.register(email, code=None)
        self.assertEqual(status, 422, body[:300])
        text = body.decode("utf-8")
        self.assertIn(INVITATION_SENTENCE, text)
        self.assertIn('id="code-err"', text)
        # The refusal appends the error to the help it already describes,
        # and the control never carries two `aria-describedby` attributes.
        self.assertEqual(described_by(text, "code"), ["code-help", "code-err"])
        self.assertEqual(input_tag(text, "code").count("aria-describedby="), 1)
        self.assertEqual(text.count('role="alert"'), 1)
        self.assertIn("Create account", text)
        self.assert_nothing_written(before, email)

    def test_an_unknown_code_is_refused_with_the_one_sentence_and_writes_nothing(self):
        email = self.email()
        before = self.counts()
        unknown = "ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ"
        status, _headers, body = self.register(email, code=unknown)
        self.assertEqual(status, 422, body[:300])
        text = body.decode("utf-8")
        self.assertIn(INVITATION_SENTENCE, text)
        self.assertIn('id="code-err"', text)
        # The typed code survives the refusal, so a reader fixes one character.
        self.assertIn('value="%s"' % unknown, text)
        self.assert_nothing_written(before, email)

    def test_a_revoked_code_is_refused_with_the_one_sentence_and_writes_nothing(self):
        plain = self.mint()
        self.set_code(plain, revoked_at=app.now_iso(), revoked_by="admin@example.com")
        email = self.email()
        before = self.counts()
        status, _headers, body = self.register(email, code=plain)
        self.assertEqual(status, 422, body[:300])
        self.assertIn(INVITATION_SENTENCE, body.decode("utf-8"))
        self.assert_nothing_written(before, email)

    def test_an_expired_code_is_refused_with_the_one_sentence_and_writes_nothing(self):
        # One day old with fourteen days to run is outstanding; fifteen is
        # expired. The row is written on the fixture clock, so the refusal is
        # the row's instant and not a test that sleeps.
        outstanding = self.mint(generated=datetime.now(timezone.utc) - timedelta(days=13))
        expired = self.mint(generated=datetime.now(timezone.utc) - timedelta(days=15))
        self.assertEqual(app.code_state(self.code_row(outstanding)), "outstanding")
        self.assertEqual(app.code_state(self.code_row(expired)), "expired")
        email = self.email()
        before = self.counts()
        status, _headers, body = self.register(email, code=expired)
        self.assertEqual(status, 422, body[:300])
        self.assertIn(INVITATION_SENTENCE, body.decode("utf-8"))
        self.assert_nothing_written(before, email)

    def test_a_redeemed_code_is_refused_the_second_time_and_creates_nothing(self):
        plain = self.mint()
        first = self.email()
        self.assertEqual(self.register(first, code=plain)[0], 200)
        second = self.email()
        before = self.counts()
        status, _headers, body = self.register(second, code=plain)
        self.assertEqual(status, 422, body[:300])
        text = body.decode("utf-8")
        self.assertIn(INVITATION_SENTENCE, text)
        self.assertEqual(text.count('role="alert"'), 1)
        self.assert_nothing_written(before, second)
        # The one account the code made is untouched, and the code keeps its
        # single redemption.
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.code_row(plain)["redeemed_by_account_id"],
                         self.account(first)["id"])

    def test_a_valid_code_registers_one_account_one_tenant_and_one_redemption(self):
        plain = self.mint()
        email = self.email()
        before = self.counts()
        status, _headers, body = self.register(email, code=plain)
        self.assertEqual(status, 200, body[:400])
        after = self.counts()
        self.assertEqual(after[0][0], before[0][0] + 1, "accounts")
        self.assertEqual(after[1][0], before[1][0] + 1, "tenants")
        account = self.account(email)
        self.assertIsNotNone(account)
        assert account is not None
        self.assertEqual(self.tenant(account["slug"])["email"], email)
        code = self.code_row(plain)
        self.assertEqual(code["redeemed_by_account_id"], account["id"])
        self.assertEqual(code["redeemed_at"], account["trial_started_at"])
        # The trial starts at the redemption and ends fourteen days later.
        start = datetime.strptime(account["trial_started_at"], "%Y-%m-%dT%H:%M:%SZ")
        end = datetime.strptime(account["trial_ends_at"], "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(end - start, timedelta(days=14))
        self.assertIn(email, code["detail"])

    def test_a_code_minted_before_the_six_character_change_still_redeems(self):
        """ODL-1002 keeps the eight-character prefix of a pre-change row.

        The lookup is the SHA-256 of the normalised code, so a 20-character
        code minted before `INVITATION_LENGTH` became six still redeems; its
        prefix is not rewritten and no migration runs.
        """
        plain = "ABCD-EFGH-JKLM-NPQR-STUV"
        normalised = app.normalise_invitation_code(plain)
        now = datetime.now(timezone.utc)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO invitation_codes (code_hash, code_prefix, generated_at,"
                " expires_at, days, created_by) VALUES (?, ?, ?, ?, ?, ?)",
                (app.hash_invitation_code(plain), normalised[:8],
                 app.iso_stamp(now), app.iso_stamp(now + timedelta(days=14)),
                 14, "pre-odl-1002@example.com"))
            connection.commit()
        finally:
            connection.close()
        email = self.email()
        status, _headers, body = self.register(email, code=plain)
        self.assertEqual(status, 200, body[:400])
        row = self.code_row(plain)
        self.assertEqual(row["code_prefix"], "ABCDEFGH")
        self.assertEqual(row["redeemed_by_account_id"], self.account(email)["id"])

    def test_the_events_row_for_the_invite_names_the_code_prefix(self):
        plain = self.mint()
        email = self.email()
        self.assertEqual(self.register(email, code=plain)[0], 200)
        account = self.account(email)
        connection = self.connect()
        try:
            rows = connection.execute(
                "SELECT e.kind, e.detail FROM events AS e"
                " JOIN tenants AS t ON t.id = e.tenant_id WHERE t.email = ?",
                (email,)).fetchall()
        finally:
            connection.close()
        self.assertEqual([row["kind"] for row in rows], ["invited"])
        detail = json.loads(rows[0]["detail"])
        prefix = self.code_row(plain)["code_prefix"]
        self.assertEqual(detail["code_prefix"], prefix)
        self.assertEqual(self.code_row(plain)["code_prefix"],
                         app.normalise_invitation_code(plain)[:2])

    def test_the_account_page_states_the_trial_end_from_the_row(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.account(email)
        status, headers, body = request(self.port, "POST", "/signin", form(
            email=email, password=SIGN_IN))
        self.assertEqual(status, 303, body[:300])
        cookie = headers["Set-Cookie"].split(";")[0]
        status, _headers, body = request(self.port, "GET", "/account", cookie=cookie)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        line = ("<dt>Trial ends</dt><dd>%s</dd>"
                % app.brand_date(account["trial_ends_at"]))
        self.assertIn(line, text)
        self.assertNotIn("Trial ends</dt><dd>{{", text)

    def test_the_code_field_leads_the_form_with_its_label_and_help(self):
        status, _headers, body = request(self.port, "GET", "/register")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertLess(text.index('name="code"'), text.index('name="email"'))
        self.assertIn('<label for="code">Invitation code</label>', text)
        # The help says where the code comes from and that it is spent once
        # (ODL-1050). It never names the code's length: the mint owns that
        # number, and a hint that types it drifts from `new_invitation_code`.
        hint = re.search(
            r'<p class="hint" id="code-help">(.*?)</p>', text).group(1)
        self.assertEqual(
            hint,
            "The code from your invitation email. "
            "It works once; case does not matter.")
        self.assertNotRegex(hint, r"\d")
        # The hint is the field's own, 8 px above it (`COMPONENTS-SPEC` §6.3
        # and `BRAND.md` §Component states, *Text input*): it sits between the
        # label and the control. Under the field it read as the next field's
        # — 0 px from the code field, 8 px from the Email label (ODL-1050).
        self.assertLess(text.index('id="code-help"'),
                        text.index('<input id="code"'))
        # The help is the control's own description in the ordinary form, not
        # a paragraph that merely sits under it: an id nothing references is
        # silent to a screen reader (Brand gate round 2, must 1).
        self.assertEqual(described_by(text, "code"), ["code-help"])
        self.assertNotIn("aria-invalid", input_tag(text, "code"))

    def test_a_literal_slot_in_the_code_field_is_not_read_back(self):
        """A pasted `{{CODE}}` is the reader's text, not a slot of the render."""
        email = self.email()
        status, _headers, body = self.register(email, code="{{CODE}}")
        self.assertEqual(status, 422, body[:300])
        self.assertIn('value="{{CODE}}"', body.decode("utf-8"))


# ------------------------------------------------- production's closed door (ODL-949)


class ClosedDoorBehaviour:
    """What a host whose unit does not say ``open`` must answer.

    Production has no invitation code until A7 and no worker that drains its
    ``accounts``, so the door is shut before the page renders or the form is
    parsed: one 302 to the waitlist, no row, no confirmation mail. The
    account doors stay served — a future account must still confirm and sign in.
    """

    def test_get_answers_302_to_the_waitlist_and_renders_no_form(self):
        status, headers, body = request(self.port, "GET", "/register")
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"), "/")
        self.assertEqual(body, b"")
        self.assertNotIn(b'name="email"', body)

    def test_post_answers_302_before_parsing_and_writes_no_row_and_no_mail(self):
        email = self.email()
        status, headers, body = self.register(email)
        self.assertEqual(status, 302, body[:300])
        self.assertEqual(headers.get("Location"), "/")
        self.assertEqual(body, b"")
        self.assertIsNone(self.account(email))
        connection = self.connect()
        try:
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM accounts").fetchone()[0], 0)
        finally:
            connection.close()
        confirm = self.outbox / "confirm"
        self.assertEqual(sorted(confirm.glob("*.eml")) if confirm.is_dir() else [], [])

    def test_a_refused_post_does_not_poison_the_next_request_on_its_connection(self):
        """The refused body is drained, not left to become the next request line.

        Measured live before the drain: POST /register answered 302, and the
        next GET on the same keep-alive connection was read as
        ``email=…`` and answered 501 (RFC 9112 §9.3).
        """
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        body = form(email=self.email(), password=SIGN_IN, password2=SIGN_IN,
                    consent="yes")
        connection.request("POST", "/register", body=body,
                           headers={"Content-Type": "application/x-www-form-urlencoded"})
        first = connection.getresponse()
        first.read()
        self.assertEqual(first.status, 302)
        connection.request("GET", "/signin")
        second = connection.getresponse()
        payload = second.read()
        connection.close()
        self.assertEqual(second.status, 200, payload[:300])
        self.assertIn(b"Sign in", payload)

    def test_the_account_doors_stay_served(self):
        for path in ("/signin", "/login", "/forgot"):
            status, _headers, _body = request(self.port, "GET", path)
            self.assertEqual(status, 200, path)


class ClosedRegisterTests(ClosedDoorBehaviour, FlowBase):
    """The production unit line: ``Environment=ODILE_REGISTER=closed``."""

    REGISTER_ENV = {"ODILE_REGISTER": "closed"}


class DefaultRegisterTests(ClosedDoorBehaviour, FlowBase):
    """No flag at all is the same door: closed is the default, not an opt-in."""

    REGISTER_ENV = {}


class UnitPinTests(unittest.TestCase):
    """Both units state their side of G12, so a silent edit cannot flip it."""

    def _lines(self, path):
        text = (ROOT / path).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines()
                if line.strip().startswith("Environment=ODILE_REGISTER=")]

    def test_the_production_unit_says_closed_and_only_closed(self):
        self.assertEqual(self._lines("odile.service"),
                         ["Environment=ODILE_REGISTER=closed"])

    def test_the_bench_unit_template_says_open_and_only_open(self):
        self.assertEqual(self._lines("deploy/bench/odile-bench.service.in"),
                         ["Environment=ODILE_REGISTER=open"])


class ConfirmTests(FlowBase):
    def test_confirm_spends_once_sets_verified_and_queues_one_provision(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        # The GET spends the token (Product Lead, 2026-12-04): one open
        # confirms the address and lands on the account's building state.
        status, headers, body = request(self.port, "GET", "/confirm?t=" + token)
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/account")
        self.assertTrue(headers.get("Set-Cookie", "").startswith("odile_account="))
        confirmed = self.account(email)
        self.assertIsNotNone(confirmed["email_verified_at"])
        self.assertEqual(confirmed["provision_state"], "queued")
        self.assertIsNotNone(confirmed["provision_queued_at"])
        self.assertIsNone(confirmed["server_id"])
        self.assertTrue(headers.get("Set-Cookie", "").startswith("odile_account="))

    def test_a_third_confirmation_is_harmless(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm", form(token=token))[0], 303)
        first = self.account(email)
        for _ in range(2):
            status, _headers, body = request(self.port, "POST", "/confirm",
                                             form(token=token))
            self.assertEqual(status, 200, body[:200])
            self.assertIn(b"This email is already confirmed.", body)
        again = self.account(email)
        self.assertEqual(again["provision_queued_at"], first["provision_queued_at"])
        self.assertEqual(again["provision_state"], "queued")

    def test_the_link_expires_after_a_day(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE accounts SET confirm_expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00Z", account["id"]))
            connection.commit()
        finally:
            connection.close()
        status, _headers, body = request(self.port, "POST", "/confirm", form(token=token))
        self.assertEqual(status, 410, body[:200])
        self.assertIsNone(self.account(email)["email_verified_at"])

    def test_an_unknown_token_is_not_valid(self):
        status, _headers, _body = request(self.port, "POST", "/confirm",
                                          form(token="f" * 64))
        self.assertEqual(status, 404)

    def test_an_unknown_link_shows_the_way_back_to_registration(self):
        """No button that cannot work: the dead link offers /register instead."""
        status, _headers, body = request(self.port, "GET", "/confirm?t=" + "f" * 64)
        self.assertEqual(status, 404)
        text = body.decode("utf-8")
        self.assertIn("That confirmation link is not valid.", text)
        self.assertNotIn("<form", text)
        self.assertNotIn("Confirm my email", text)
        # The sentence about the button goes with the button.
        self.assertNotIn("One click", text)
        self.assertIn('class="note next"', text)
        self.assertIn('href="/register"', text)
        self.assertIn("Register again", text)

    def test_an_expired_link_shows_the_way_back_to_registration(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE accounts SET confirm_expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00Z", account["id"]))
            connection.commit()
        finally:
            connection.close()
        status, _headers, body = request(self.port, "GET", "/confirm?t=" + token)
        self.assertEqual(status, 410)
        text = body.decode("utf-8")
        self.assertIn("That confirmation link has expired.", text)
        self.assertNotIn("<form", text)
        self.assertNotIn("Confirm my email", text)
        self.assertNotIn("One click", text)
        self.assertIn('class="note next"', text)
        self.assertIn('href="/register"', text)
        self.assertIn("Register again", text)
        # The POST of the same spent-by-time link says the same thing.
        status, _headers, body = request(self.port, "POST", "/confirm",
                                         form(token=token))
        self.assertEqual(status, 410)
        text = body.decode("utf-8")
        self.assertNotIn("<form", text)
        self.assertNotIn("One click", text)
        self.assertIn('href="/register"', text)

    def test_an_already_confirmed_link_points_at_sign_in(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm", form(token=token))[0], 303)
        status, _headers, body = request(self.port, "GET", "/confirm?t=" + token)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn("This email is already confirmed.", text)
        self.assertNotIn("<form", text)
        self.assertNotIn("Confirm my email", text)
        self.assertNotIn("One click", text)
        # The question would repeat the sentence above it; the link is the
        # whole sentence (Brand gate round 2, nit 1).
        self.assertNotIn("Already confirmed?", text)
        self.assertIn('class="note next"', text)
        self.assertIn('href="/signin"', text)
        self.assertIn("Sign in to your account", text)

    def test_an_already_confirmed_ready_machine_opens_the_machine(self):
        """The second open is a success, and a ready row offers the machine."""
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.make_ready_machine(email)
        status, _headers, body = request(self.port, "GET", "/confirm?t=" + token)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        self.assertIn("This email is already confirmed.", text)
        self.assertIn("Open your machine", text)
        self.assertIn('href="https://%s.test.odile.fyi/login"' % account["slug"],
                      text)
        self.assertNotIn("<form", text)

    def test_a_ready_address_whose_spine_is_destroyed_answers_used_no_link(self):
        """ODL-1113: a ready row that does not own its tenant gets `used`."""
        for name, sql in (
            ("destroyed", "UPDATE tenant_state SET state = 'destroyed'"
                          " WHERE slug = ?"),
            ("role demo", "UPDATE tenant_state SET role = 'demo' WHERE slug = ?"),
        ):
            with self.subTest(case=name):
                email = self.email()
                self.assertEqual(self.register(email)[0], 200)
                account = self.account(email)
                token = self.confirmation_token(account["id"])
                self.make_ready_machine(email)
                connection = self.connect()
                try:
                    connection.execute(sql, (account["slug"],))
                    connection.commit()
                finally:
                    connection.close()
                status, _headers, body = request(
                    self.port, "GET", "/confirm?t=" + token)
                self.assertEqual(status, 200, body[:300])
                text = body.decode("utf-8")
                self.assertIn("This email is already confirmed.", text)
                self.assertIn("Sign in to your account", text)
                self.assertIn('href="/signin"', text)
                self.assertNotIn("Open your machine", text)
                self.assertNotIn(account["slug"] + ".test.odile.fyi", text)

    def test_a_ready_repeat_registration_whose_spine_is_destroyed_answers_used(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm",
                                 form(token=token))[0], 303)
        self.make_ready_machine(email)
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE tenant_state SET state = 'destroyed' WHERE slug = ?",
                (account["slug"],))
            connection.commit()
        finally:
            connection.close()
        self._assert_confirmed_repeat_answers(
            email, self.mint(), "/signin", "Sign in to your account")
        # The used state carries no machine URL at all.
        status, _headers, body = self.register(email, code=self.mint())
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertNotIn(account["slug"] + ".test.odile.fyi", text)
        self.assertNotIn("Open your machine", text)

    def confirm_landing_after_repoint(self, email: str, slug: str):
        """A repointed account whose row is already ready lands after confirm."""
        account = self.account(email)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO admin_log (account_id, actor, action,"
                " previous_email, new_email, created_at, detail)"
                " VALUES (?, ?, ?, ?, ?, ?, '{}')",
                (account["id"], "admin@odile.fyi", app.REPOINT_ACTION,
                 "old@example.com", email, account["trial_started_at"]))
            connection.execute(
                "UPDATE accounts SET email_verified_at = NULL WHERE email = ?",
                (email,))
            connection.commit()
        finally:
            connection.close()
        token = self.confirmation_token(account["id"])
        return request(self.port, "GET", "/confirm?t=" + token)

    def test_a_confirm_landing_on_a_destroyed_spine_goes_to_account_not_machine(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.make_ready_machine(email, verified=False)
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE tenant_state SET state = 'destroyed' WHERE slug = ?",
                (account["slug"],))
            connection.commit()
        finally:
            connection.close()
        status, headers, _body = self.confirm_landing_after_repoint(
            email, account["slug"])
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/account")
        self.assertNotIn(account["slug"], headers.get("Location", ""))

    def test_a_confirm_landing_on_a_healthy_machine_still_goes_to_its_login(self):
        email = self.email()
        self.assertEqual(self.register(email)[0], 200)
        account = self.make_ready_machine(email, verified=False)
        status, headers, _body = self.confirm_landing_after_repoint(
            email, account["slug"])
        self.assertEqual(status, 303)
        self.assertEqual(
            headers.get("Location"),
            "https://%s.test.odile.fyi/login" % account["slug"])

    def test_the_way_back_is_a_full_size_target(self):
        """The way back is the whole content of its paragraph, so 44 px applies.

        BRAND.md §Accessibility tokens excepts only inline prose links; round 2
        measured these at 118×19 and 57×19. The rendered box is measured in
        the evidence probe; here the rule that produces it is pinned, so
        deleting the rule or the class fails this test.
        """
        status, _headers, body = request(self.port, "GET", "/confirm?t=" + "f" * 64)
        self.assertEqual(status, 404)
        text = body.decode("utf-8")
        self.assertIn('<p class="note next"><a href="/register">Register again</a></p>',
                      text)
        self.assertIn(
            ".note a{display:inline-flex;align-items:center;min-height:44px}", text)

    def test_a_machine_that_already_exists_is_not_queued_again(self):
        """A replayed confirmation on an existing machine lands `building`.

        ODL-947: the machine exists but its own report has not answered, so the
        row is not `ready` and no ready mail exists; the account queue's second
        phase moves it when the machine answers.
        """
        email = self.email()
        # A tenant the claim path already provisioned, with the address of the
        # registration: the account adopts it instead of ordering a second one.
        slug = "odl-%06x" % (abs(hash(email)) % 0xFFFFFF)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                " server_id, ipv4, created_at) VALUES (?, ?, ?, 'installed', 'alpha',"
                " 'srv-existing', '203.0.113.7', '2026-01-01T00:00:00Z')",
                (slug, email, BOOT_KEY))
            connection.commit()
        finally:
            connection.close()
        self.register(email)
        account = self.account(email)
        self.assertEqual(account["slug"], slug)
        token = self.confirmation_token(account["id"])
        self.assertEqual(request(self.port, "POST", "/confirm", form(token=token))[0], 303)
        confirmed = self.account(email)
        self.assertEqual(confirmed["provision_state"], "building")
        self.assertIsNone(confirmed["provision_queued_at"])
        self.assertEqual(confirmed["server_id"], "srv-existing")
        self.assertEqual(confirmed["ipv4"], "203.0.113.7")
        self.assertFalse((self.outbox / "ready" / ("%s.eml" % slug)).exists(),
                         "an adopted machine queued a ready mail before answering")


# --------------------------------------------------------------------- sessions


class SessionTests(FlowBase):
    def sign_in(self, email: str, password: str = SIGN_IN):
        return request(self.port, "POST", "/signin",
                       form(email=email, password=password))

    def confirmed(self):
        email = self.email()
        self.register(email)
        account = self.account(email)
        token = self.confirmation_token(account["id"])
        request(self.port, "POST", "/confirm", form(token=token))
        return email, self.account(email)

    def test_a_bumped_epoch_refuses_a_signed_in_second_browser(self):
        email, account = self.confirmed()
        first = self.sign_in(email)
        second = self.sign_in(email)
        self.assertEqual(first[0], 303)
        self.assertEqual(second[0], 303)
        cookie_one = first[1]["Set-Cookie"].split(";")[0]
        cookie_two = second[1]["Set-Cookie"].split(";")[0]
        self.assertEqual(request(self.port, "GET", "/account", cookie=cookie_one)[0], 200)
        self.assertEqual(request(self.port, "GET", "/account", cookie=cookie_two)[0], 200)
        connection = self.connect()
        try:
            connection.execute("UPDATE accounts SET session_epoch = session_epoch + 1"
                               " WHERE id = ?", (account["id"],))
            connection.commit()
        finally:
            connection.close()
        for cookie in (cookie_one, cookie_two):
            status, headers, _body = request(self.port, "GET", "/account", cookie=cookie)
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/login")

    def test_a_forged_cookie_is_refused(self):
        email, account = self.confirmed()
        cookie = "odile_account=v1.%d.1.%s" % (account["id"], "0" * 64)
        status, headers, _body = request(self.port, "GET", "/account", cookie=cookie)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")

    def test_the_sign_in_seam_way_back_is_a_full_size_target(self):
        """The same 44 px rule reaches the seam's standalone "Register" link.

        Nit 2 of the brand round: the link is the whole content of its
        paragraph, so the inline-prose exception does not apply (ODL-583 owns
        the finished page; this is the rule in passing).
        """
        status, _headers, body = request(self.port, "GET", "/signin")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn('<p class="note next"><a href="/register">Register</a></p>', text)
        self.assertIn(
            ".note a{display:inline-flex;align-items:center;min-height:44px}", text)

    def test_a_wrong_password_is_an_inline_error_with_a_way_forward(self):
        """ODL-1001 §13: the error is a form line, and the page still moves."""
        email, _account = self.confirmed()
        status, _headers, body = self.sign_in(email, "not the password at all")
        self.assertEqual(status, 401)
        text = body.decode("utf-8")
        self.assertIn("That email and password do not match.", text)
        self.assertIn('<p class="err form-err" id="notice" role="alert">', text)
        self.assertEqual(text.count('role="alert"'), 1)
        # The address is kept, and the line sits under the password and above
        # the button; the two quiet links are the next action.
        self.assertIn('value="%s"' % email, text)
        self.assertLess(text.index("do not match"), text.index(">Sign in<"))
        self.assertIn('aria-describedby="notice"', input_tag(text, "password"))
        self.assertIn('href="/forgot"', text)
        self.assertIn('href="/register"', text)

    def test_the_retry_action_accepts_an_empty_body(self):
        """The failed state's one action is a button, so the POST has no fields."""
        email, account = self.confirmed()
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE accounts SET provision_state = 'failed',"
                " provision_reason = 'create: HTTP 404: Plan not found.' WHERE id = ?",
                (account["id"],))
            connection.commit()
        finally:
            connection.close()
        cookie = self.sign_in(email)[1]["Set-Cookie"].split(";")[0]
        status, headers, body = request(self.port, "POST", "/account/retry",
                                        cookie=cookie)
        self.assertEqual(status, 303, body[:200])
        self.assertEqual(headers.get("Location"), "/account")
        again = self.account(email)
        self.assertEqual(again["provision_state"], "queued")
        self.assertIsNone(again["provision_reason"])

    #: Every POST that carries the cross-site guard, and the page whose form it
    #: refuses (ODL-978's nit-later card). `/login` and `/signin` are one form
    #: under two names; the four console routes are the console page's forms.
    CROSS_SITE_FORMS = (
        ("/login", "/login", "Go to sign in"),
        ("/signin", "/login", "Go to sign in"),
        ("/forgot", "/forgot", "Go to the reset page"),
        ("/account/retry", "/account", "Go to your account"),
        ("/account/resend", "/account", "Go to your account"),
        ("/account/email", "/account", "Go to your account"),
        ("/admin/repoint", "/admin", "Go to the console"),
        ("/admin/delete", "/admin", "Go to the console"),
        ("/admin/codes", "/admin", "Go to the console"),
        ("/admin/codes/revoke", "/admin", "Go to the console"),
    )

    def test_a_cross_site_post_is_refused_and_its_own_origin_is_not(self):
        import http.client
        email, _account = self.confirmed()
        good = {"Origin": "http://127.0.0.1:%d" % self.port,
                "Content-Type": "application/x-www-form-urlencoded",
                "Connection": "close"}
        for path, origin, expected in (
                ("/signin", "https://evil.example", 403),
                ("/signin", "http://127.0.0.1:%d" % self.port, 303),
                ("/account/retry", "https://evil.example", 403)):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
            headers = dict(good, Origin=origin)
            connection.request("POST", path, body=form(email=email, password=SIGN_IN),
                               headers=headers)
            response = connection.getresponse()
            body = response.read()
            answered = dict(response.getheaders())
            connection.close()
            self.assertEqual(response.status, expected, (path, origin))
            if expected == 403:
                # The refusal is the page's paper, not a bare text/plain line
                # (ODL-978's nit-later card): a title, one sentence, one way back.
                self.assertEqual(answered.get("Content-Type"),
                                 "text/html; charset=utf-8", (path, origin))
                self.assertIn(b"<h1>That form came from another site.</h1>",
                              body, (path, origin))
        # The guard changes nothing: a refused retry leaves the row `failed`.
        connection = self.connect()
        try:
            connection.execute(
                "UPDATE accounts SET provision_state = 'failed',"
                " provision_reason = 'create: HTTP 404: Plan not found.'"
                " WHERE email = ?", (email,))
            connection.commit()
        finally:
            connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        connection.request("POST", "/account/retry", body="",
                           headers=dict(good, Origin="https://evil.example"))
        response = connection.getresponse()
        response.read()
        connection.close()
        self.assertEqual(response.status, 403)
        connection = self.connect()
        try:
            states = [row["provision_state"] for row in connection.execute(
                "SELECT provision_state FROM accounts WHERE email = ?", (email,))]
        finally:
            connection.close()
        self.assertEqual(states, ["failed"],
                         "a cross-site retry re-queued the machine")

    def test_every_cross_site_form_gets_one_designed_refusal(self):
        """One designed answer for the whole guard, not one per handler.

        The guard is unchanged — a cross-site origin is refused 403 before a
        field is read, so nothing is written — but the body is now the account
        page's paper: a title, the sentence that names the refusal, and the
        link back to the page whose form was refused. This walks every route
        that carries the guard, so a handler added later with a fresh
        `text/plain` line fails here rather than shipping.
        """
        for path, back, label in self.CROSS_SITE_FORMS:
            with self.subTest(path=path):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
                connection.request(
                    "POST", path,
                    body=form(email="nobody@example.com", password=SIGN_IN),
                    headers={"Origin": "https://evil.example",
                             "Content-Type": "application/x-www-form-urlencoded",
                             "Connection": "close"})
                response = connection.getresponse()
                body = response.read()
                answered = dict(response.getheaders())
                connection.close()
                self.assertEqual(response.status, 403, (path, body[:200]))
                self.assertEqual(answered.get("Content-Type"),
                                 "text/html; charset=utf-8", path)
                text = body.decode("utf-8")
                self.assertIn("<title>That form came from another site \u2014 Odile</title>",
                              text, path)
                self.assertIn("<h1>That form came from another site.</h1>", text, path)
                self.assertIn('href="%s"' % back, text, path)
                self.assertIn(">%s</a>" % label, text, path)
                self.assertNotIn("forbidden: cross-site form", text, path)


class RateLimitTests(unittest.TestCase):
    """A burst on the public POSTs answers 429 (ADR-006 §7)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-register-rate-")
        directory = Path(cls.tmp.name)
        cls.db = directory / "waitlist.db"
        cls.proc, cls.port = start_on_a_free_port(
            lambda port: [sys.executable, str(ROOT / "app.py")],
            env=lambda port: dict(
                os.environ,
                ODILE_BIND="127.0.0.1", ODILE_PORT=str(port), ODILE_RATE_LIMIT="2",
                ODILE_DB=str(cls.db),
                ODILE_OUTBOX=str(directory / "outbox"),
                ODILE_SESSION_KEY_FILE=str(directory / "session.key"),
                ODILE_ATTEST=str(directory / "a.json"),
                ODILE_ROADMAP=str(directory / "r.html"),
                ODILE_ACCOUNT_HOST="https://test.odile.fyi",
                # The bench's door (ODL-949): this class exercises its limiter.
                ODILE_REGISTER="open",
            ),
            label="app.py", timeout=20.0,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()

    def test_a_registration_burst_answers_429(self):
        statuses = []
        bodies = []
        for index in range(4):
            status, _headers, body = request(self.port, "POST", "/register", form(
                code=mint_code(self.db),
                email="burst%d@example.com" % index, password=SIGN_IN,
                password2=SIGN_IN, consent="yes"))
            statuses.append(status)
            bodies.append(body.decode("utf-8"))
        self.assertEqual(statuses[:2], [200, 200], statuses)
        self.assertEqual(statuses[2:], [429, 429], statuses)
        # The rate limit names no field, so its sentence lands in the form's
        # own page-level slot — never a screen that answers 429 silently
        # (Brand gate round 1, must 1).
        for index, text in enumerate(bodies[2:], start=2):
            self.assertIn('id="notice"', text)
            self.assertIn('role="alert"', text)
            self.assertIn("Too many registrations from here.", text)
            self.assertEqual(text.count('role="alert"'), 1, index)
            self.assertIn('value="burst%d@example.com"' % index, text)
            self.assertIn("Create account", text)

    def test_a_confirmation_burst_answers_429(self):
        statuses = [request(self.port, "POST", "/confirm",
                            form(token="%064x" % index))[0] for index in range(4)]
        self.assertEqual(statuses[2:], [429, 429], statuses)


# ----------------------------------------------------------------------- worker


class FakeProvider:
    """The provider seam: no socket, no order, one recorded machine."""
    name = "fake"

    def __init__(self, *, fail_poll: bool = False, machines: list | None = None):
        self.fail_poll = fail_poll
        self.machines = list(machines or [])
        self.created = []
        self.specs = []
        self.terminated = []

    def create(self, spec):
        self.specs.append(spec)
        machine = Machine(server_id="srv-%d" % (len(self.created) + 1),
                          hostname=spec.hostname, state="pending", ipv4=None,
                          raw_status="deploying")
        self.created.append(machine)
        return machine

    def poll(self, server_id, *, timeout=900.0, interval=10.0):
        if self.fail_poll:
            raise ProviderError("the provider says the build failed")
        return Machine(server_id=server_id, hostname=self.created[0].hostname,
                       state="active", ipv4="203.0.113.41", raw_status="active")

    def power(self, server_id, action):
        return self.poll(server_id)

    def terminate(self, server_id):
        self.terminated.append(server_id)
        return True

    def list(self):
        return self.machines


class DrawingProvider(FakeProvider):
    """A provider that owns one released machine the worker may draw.

    `rename` is the draw's first write (ADR-009 §4): the machine takes the
    account's slug, and the settle's rename-back is the other half this fixture
    records. The machine is a Nano (plan 138) so the draw admits it.
    """

    def __init__(self, pool_server: str) -> None:
        super().__init__(machines=[
            Machine(server_id=pool_server, hostname="odl-old", state="active",
                    ipv4="203.0.113.9", plan_id=138, expires_at=1797000000)])
        self.renamed: list[tuple[str, str]] = []

    def rename(self, server_id, hostname):
        self.renamed.append((server_id, hostname))
        return Machine(server_id=server_id, hostname=hostname, state="active",
                       ipv4="203.0.113.9", plan_id=138, expires_at=1797000000)


class WorkerTests(unittest.TestCase):
    """The root half: the queue becomes a machine, once."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odile-worker-")
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "waitlist.db"
        connection = sqlite3.connect(self.db)
        app.migrate(connection)
        connection.close()
        self.slug = "odl-abc123"
        self.email = "worker@example.com"
        self.account_id = self.add_account()
        self.config_path = self.write_config()
        # The recycle lock is a host path (/var/lib/odile/recycle.lock) and the
        # worker's top-of-run reap reads it. A live recycle holding it makes
        # the reap defer by design, so point it at this test's own directory:
        # a fixture must not depend on host state (t_5320825b).
        patcher = mock.patch.object(pool, "LOCK_PATH", self.dir / "recycle.lock")
        patcher.start()
        self.addCleanup(patcher.stop)
        # ODL-924: the queue runs the same `provision.run`, which now mints
        # the BX11 sub-account pair. Without these seams the suite read HQ's
        # real token and minted live sub-accounts on box 709870 (measured
        # 2026-11-25: odl-abc123, odl-e6e2bd, odl-c6e542 came from test runs).
        box_fixture.patchers(self)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def add_account(self, *, verified: bool = True, state: str | None = None) -> int:
        stamp = "2026-11-22T10:00:00Z"
        verifier = app.hash_password(SIGN_IN)
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            if connection.execute("SELECT 1 FROM tenants WHERE slug = ?",
                                  (self.slug,)).fetchone() is None:
                connection.execute(
                    "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                    " created_at) VALUES (?, ?, ?, 'invited', 'alpha', ?)",
                    (self.slug, self.email, BOOT_KEY, stamp))
            connection.execute(
                "INSERT INTO accounts (slug, email, password_hash, confirm_token_hash,"
                " confirm_expires_at, email_verified_at, trial_started_at,"
                " trial_ends_at, provision_state, provision_queued_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.slug, self.email, verifier, hashlib.sha256(b"t").hexdigest(),
                 "2026-11-23T10:00:00Z", stamp if verified else None, stamp,
                 "2026-12-06T10:00:00Z", state or ("queued" if verified else "unverified"),
                 stamp if verified else None, stamp))
            connection.commit()
            return connection.execute(
                "SELECT id FROM accounts WHERE email = ?", (self.email,)).fetchone()[0]
        finally:
            connection.close()

    def write_config(self, **overrides) -> Path:
        path = self.dir / "config.yaml"
        values = {
            "provider": "servury",
            "state_db": str(self.db),
            "seed_db": str(self.db),
            "seed_keys": str(self.dir / "seed-keys.json"),
            "outbox": str(self.dir / "outbox"),
            "default_plan_id": "138",
            "default_days": "31",
            "near_account": str(self.dir / "near-account.json"),
            "near_workspace_id": "ws-test",
            **hetzner_paths(self.dir),
            **overrides,
        }
        path.write_text("\n".join("%s: %s" % item for item in values.items()) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)
        return path

    def load_config(self, path: Path | None = None):
        return Config.load(path or self.config_path)

    def issued(self):
        return keys.Issued(label="odile-" + self.slug, key_id="key-1",
                           key_prefix="sk-abc****", workspace_id="ws-test",
                           instance_id=None, spend_limit_nano=10_000_000_000,
                           raw_key="sk-abcdefghijklmnop")

    def test_the_queue_becomes_one_machine_and_records_id_ip_and_key(self):
        provider = FakeProvider()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="created"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertEqual(len(results), 1, results)
        self.assertTrue(results[0]["ok"], results)
        self.assertEqual(len(provider.created), 1)
        self.assertEqual(provider.specs[0].ssh_key.strip(), BOOT_KEY.strip())
        self.assertEqual(provider.specs[0].hostname, self.slug)
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?",
                                         (self.account_id,)).fetchone()
            tenant = connection.execute("SELECT * FROM tenants WHERE slug = ?",
                                        (self.slug,)).fetchone()
            raw = connection.execute("SELECT * FROM tenant_keys").fetchone()
        finally:
            connection.close()
        # ODL-947: the provider's active is not the product's ready. The order
        # finishes and its stamp is written; the row stays `building` until the
        # machine's own answer, and no ready email exists yet.
        self.assertEqual(account["provision_state"], "building")
        self.assertIsNotNone(account["provision_finished_at"])
        self.assertFalse((self.dir / "outbox" / "ready" /
                          ("%s.eml" % self.slug)).exists())
        self.assertEqual(account["server_id"], "srv-1")
        self.assertEqual(account["ipv4"], "203.0.113.41")
        self.assertEqual(account["key_label"], "odile-" + self.slug)
        self.assertEqual(account["key_prefix"], "sk-abc****")
        self.assertEqual(tenant["server_id"], "srv-1")
        self.assertEqual(tenant["ipv4"], "203.0.113.41")
        self.assertEqual(tenant["release"], provision.pinned_release())
        self.assertIsNotNone(raw)
        self.assertEqual(raw["key_prefix"], "sk-abc****")

    def test_ready_needs_the_machines_own_verify_and_queues_the_mail_once(self):
        """ODL-947: ordered is not ready; the machine's /verify is."""
        measured = "c0" * 48
        provider = FakeProvider()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="created"):
            provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        ready_path = self.dir / "outbox" / "ready" / ("%s.eml" % self.slug)
        self.assertFalse(ready_path.exists(), "a ready mail was queued at order time")
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?",
                                         (self.account_id,)).fetchone()
        finally:
            connection.close()
        self.assertEqual(account["provision_state"], "building")

        # The machine answers at its own name: exactly one mail, no press.
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=ready_answer(measured))
        self.assertEqual(len(results), 1, results)
        self.assertTrue(results[0]["ready"], results)
        self.assertTrue(ready_path.exists(), "the ready mail was not queued")
        message = email.message_from_bytes(ready_path.read_bytes(),
                                           policy=email.policy.default)
        body = message.get_body(("plain",)).get_content()
        # ODL-1017 (D1-A): the mail prints no measurement; the facts sidecar
        # below carries the machine's own value for the /verify page.
        self.assertNotIn("Measurement ", body)
        self.assertEqual(re.findall(r"\b[0-9a-f]{96}\b", body), [])
        self.assertIn("Your machine is ready: ", body)
        facts = json.loads(ready_path.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(facts["measurement"], measured)
        before = hashlib.sha256(ready_path.read_bytes()).hexdigest()

        # A later run with a different machine answer touches nothing: the row
        # is ready and the queued bytes are the row's mail.
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            again = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=ready_answer("d0" * 48))
        self.assertEqual(again, [])
        self.assertEqual(before, hashlib.sha256(ready_path.read_bytes()).hexdigest())

    def test_a_second_run_orders_nothing(self):
        provider = FakeProvider()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            provision.provision_queue(self.load_config(), apply=True,
                                      provider_factory=lambda _c: provider,
                                      guest_probe=no_answer)
            second = provision.provision_queue(self.load_config(), apply=True,
                                               provider_factory=lambda _c: provider,
                                               guest_probe=no_answer)
        self.assertEqual(second, [])
        self.assertEqual(len(provider.created), 1)

    def test_a_failed_provision_leaves_no_billed_machine(self):
        provider = FakeProvider(fail_poll=True)
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0]["ok"])
        self.assertIn("build failed", results[0]["reason"])
        self.assertEqual(provider.terminated, ["srv-1"])
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?",
                                         (self.account_id,)).fetchone()
            tenant = connection.execute("SELECT * FROM tenants WHERE slug = ?",
                                        (self.slug,)).fetchone()
        finally:
            connection.close()
        self.assertEqual(account["provision_state"], "failed")
        self.assertIn("build failed", account["provision_reason"])
        self.assertIsNone(account["server_id"])
        self.assertIsNone(tenant["server_id"])

    def test_a_recycle_refusal_fails_the_row_and_puts_the_pool_name_back(self):
        """Measured 2026-12-09: a `RecycleError` escaped and the row stayed `building`.

        `_provision_one` caught only `ProviderError/UsageError/StateError`; the
        draw's own refusal (04:22:04Z `line: no network facts`, 04:27:53Z and
        04:39:39Z `Cannot format device /dev/loop0p3`) propagated out of
        `provision_queue`, the unit exited 1, and the account sat at
        `building` with no server id until an operator reset it by hand. The
        same failure left the drawn machine named for the account, so every
        later run refused `2 machines are named …` (04:23:47Z, 04:40:05Z):
        settle must rename it back to the pool's own name.
        """
        pool_server = "srv-pool"
        connection = sqlite3.connect(self.db)
        try:
            pool.ensure(connection)
            connection.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
                " state) VALUES (?, ?, ?, ?, 'available')",
                (pool_server, "203.0.113.9", "odl-old", "2026-12-01T00:00:00Z"),
            )
            connection.commit()
        finally:
            connection.close()
        provider = DrawingProvider(pool_server)
        refusal = recycle_module.RecycleError(
            "build", "sealed-image.sh exited 1: Cannot format device /dev/loop0p3.")
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"), \
                mock.patch.object(recycle_module, "recycle", side_effect=refusal):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertEqual(len(results), 1, results)
        self.assertFalse(results[0]["ok"], results)
        self.assertIn("Cannot format device", results[0]["reason"])
        # A drawn machine is settled, never terminated.
        self.assertEqual(provider.terminated, [])
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?",
                                         (self.account_id,)).fetchone()
            drawn = connection.execute(
                "SELECT * FROM machine_pool WHERE server_id = ?",
                (pool_server,)).fetchone()
        finally:
            connection.close()
        self.assertEqual(account["provision_state"], "failed",
                         "the row was left building after the recycle refused")
        self.assertIn("build:", account["provision_reason"])
        self.assertEqual(drawn["state"], "available")
        self.assertEqual(drawn["failures"], 1)
        self.assertEqual(provider.renamed,
                         [(pool_server, self.slug), (pool_server, "odl-old")],
                         "the failed draw kept the account's name on the machine")

    def test_a_key_mint_refusal_after_the_draw_puts_the_pool_name_back(self):
        """The other failed-draw branch: the mint refuses before `_provision_drawn`.

        `pool.acquire` renames the machine to the account's slug as its first
        write (ADR-009 §4), then `_issue_key` raises `ProviderError` — a refused
        NEAR mint, or the no-`near_account`-with-a-live-record branch — before
        the recycle is ever called. The outer `except` in `provision.run` is the
        settle for exactly that window (`settle is the finally of everything
        between the draw and the bind — the key mint included`), and with no
        provider seam it released the lease but left the slug on the box: the
        measured `2 machines are named <slug>` refusal (2026-12-09T04:23:47Z,
        04:40:05Z) that defect 5 exists to remove.
        """
        pool_server = "srv-pool"
        connection = sqlite3.connect(self.db)
        try:
            pool.ensure(connection)
            connection.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
                " state) VALUES (?, ?, ?, ?, 'available')",
                (pool_server, "203.0.113.9", "odl-old", "2026-12-01T00:00:00Z"),
            )
            connection.commit()
        finally:
            connection.close()
        provider = DrawingProvider(pool_server)
        boom = ProviderError("near refused the mint")
        with mock.patch.object(provision.keys, "issue", side_effect=boom), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"), \
                mock.patch.object(recycle_module, "recycle") as recycle:
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertFalse(recycle.called,
                         "the recycle ran despite the mint failing before it")
        self.assertEqual(len(results), 1, results)
        self.assertFalse(results[0]["ok"], results)
        self.assertIn("was not minted", results[0]["reason"])
        # A drawn machine is settled, never terminated.
        self.assertEqual(provider.terminated, [])
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?",
                                         (self.account_id,)).fetchone()
            drawn = connection.execute(
                "SELECT * FROM machine_pool WHERE server_id = ?",
                (pool_server,)).fetchone()
        finally:
            connection.close()
        self.assertEqual(account["provision_state"], "failed",
                         "the row was left building after the mint refused")
        self.assertIn("was not minted", account["provision_reason"])
        self.assertEqual(drawn["state"], "available")
        self.assertEqual(drawn["failures"], 1)
        self.assertEqual(provider.renamed,
                         [(pool_server, self.slug), (pool_server, "odl-old")],
                         "the failed draw kept the account's name on the machine")

    def seed_expired_draw(self) -> None:
        """One expired lease still named for the account's slug (srv-stale)."""
        connection = sqlite3.connect(self.db)
        try:
            pool.ensure(connection)
            connection.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname,"
                " released_at, state, reserved_by, reserved_at, reserved_until,"
                " failures, detail) VALUES ('srv-stale', '203.0.113.9',"
                " 'odl-old', '2026-12-01T00:00:00Z', 'reserved', 'odl-dead',"
                " '2026-12-01T00:00:00Z', '2026-12-01T01:00:00Z', 0, ?)",
                (json.dumps({"previous_hostname": "odl-old"}),),
            )
            connection.commit()
        finally:
            connection.close()

    def test_the_worker_reap_puts_an_expired_draw_s_name_back(self):
        """The worker's top-of-run reap has a provider (t_1739c99d).

        `provision_queue` reaps before it draws. If that reap has no provider
        it releases the killed draw's lease but leaves the account's slug on
        the machine, and the very next draw renames a second machine to the
        same slug — the measured `2 machines are named <slug>` refusal. The
        tick builds the provider and the name goes back with the lease.
        """
        provider = DrawingProvider("srv-stale")
        # A Core is never drawn for a person, so the only rename this run can
        # make is the reaper's; the account then orders its own machine.
        provider.machines = [
            Machine(server_id="srv-stale", hostname="odl-dead", state="active",
                    ipv4="203.0.113.9", plan_id=108, expires_at=1797000000)
        ]
        self.seed_expired_draw()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertEqual(len(results), 1, results)
        self.assertTrue(results[0]["ok"], results)
        self.assertEqual(provider.renamed, [("srv-stale", "odl-old")],
                         "the worker's reap kept the account's slug on the machine")
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            stale = pool.row(connection, "srv-stale")
        finally:
            connection.close()
        self.assertEqual((stale["state"], stale["hostname"]),
                         ("available", "odl-old"))
        self.assertEqual(json.loads(stale["detail"])["previous_hostname"], "")

    def test_the_worker_reap_keeps_the_lock_path_in_the_test_s_temp_dir(self):
        """Regression guard (t_5320825b): no host recycle lock in the reap's path.

        A live recycle holds `/var/lib/odile/recycle.lock` while a full
        `make check` runs, and the worker's reap defers by design when that
        lock is held (`pool: reap deferred — recycle in flight`) — three full
        runs reded this class's reap case on 2026-12-31 for an unrelated diff.
        The fixture therefore points `pool.LOCK_PATH` at a temp file; the reap
        must see that temp path, and the expired draw's old name must still go
        back.
        """
        provider = DrawingProvider("srv-stale")
        provider.machines = [
            Machine(server_id="srv-stale", hostname="odl-dead", state="active",
                    ipv4="203.0.113.9", plan_id=108, expires_at=1797000000)
        ]
        self.seed_expired_draw()
        seen: list[Path] = []

        def factory(_config):
            seen.append(pool.LOCK_PATH)
            return provider

        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=factory,
                guest_probe=no_answer)
        self.assertTrue(seen, "the worker never built a provider")
        for path in seen:
            self.assertEqual(path, self.dir / "recycle.lock",
                             "the reap read the host recycle lock, not the temp one")
        self.assertEqual(len(results), 1, results)
        self.assertEqual(provider.renamed, [("srv-stale", "odl-old")],
                         "the worker's reap kept the account's slug on the machine")

    def test_a_retry_after_a_failure_orders_one_machine(self):
        failing = FakeProvider(fail_poll=True)
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            provision.provision_queue(self.load_config(), apply=True,
                                      provider_factory=lambda _c: failing,
                                      guest_probe=no_answer)
        connection = sqlite3.connect(self.db)
        try:
            connection.execute("UPDATE accounts SET provision_state = 'queued'"
                               " WHERE id = ?", (self.account_id,))
            connection.commit()
        finally:
            connection.close()
        provider = FakeProvider()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="created"):
            results = provision.provision_queue(
                self.load_config(), apply=True, provider_factory=lambda _c: provider,
                guest_probe=no_answer)
        self.assertTrue(results[0]["ok"], results)
        self.assertEqual(len(provider.created), 1)
        self.assertEqual(provider.terminated, [])

    def test_only_verified_and_queued_rows_are_picked(self):
        connection = sqlite3.connect(self.db)
        try:
            connection.execute(
                "INSERT INTO accounts (slug, email, password_hash, confirm_token_hash,"
                " confirm_expires_at, email_verified_at, trial_started_at,"
                " trial_ends_at, provision_state, created_at)"
                " VALUES ('odl-def456', 'unverified@example.com', 'scrypt$x', 'h2',"
                " '2026-11-23T00:00:00Z', NULL, '2026-11-22T00:00:00Z',"
                " '2026-12-06T00:00:00Z', 'queued', '2026-11-22T00:00:00Z')")
            connection.commit()
        finally:
            connection.close()
        provider = FakeProvider()
        with mock.patch.object(provision.keys, "issue", return_value=self.issued()), \
                mock.patch.object(provision, "_ensure_dns", return_value="same"):
            provision.provision_queue(self.load_config(), apply=True,
                                      provider_factory=lambda _c: provider,
                                      guest_probe=no_answer)
        self.assertEqual([m.hostname for m in provider.created], [self.slug])


# ------------------------------------------------------------------------- seed


class SeedTests(unittest.TestCase):
    """The seed the worker's token buys carries the account's verifier."""

    #: The relay's PEM. main's ODL-469 made `mail_relay.tls_ca` required in a
    #: seed config, so this fixture carries the shape main's own seed fixture
    #: carries (tests/test_seed.RELAY_CA); the branch was cut before that rule.
    RELAY_CA = (
        "-----BEGIN CERTIFICATE-----\n"
        "MIIBhTCCASugAwIBAgIUTESTRELAYCA0000000000000000\n"
        "-----END CERTIFICATE-----\n"
    )

    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("odile_install_341", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    CONFIG = {
        "near_api_key": "sk-shared-test",
        "model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
        "support_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITEST support@odile.fyi",
        "backup_repo_url": "sftp:odile-backup@backup.odile.fyi:/tenants/{slug}",
        "hermes_version": "2026.11.1",
        "mail_relay": {"host": "smtp.mail.odile.fyi", "port": 587,
                       "username": "{slug}@mail.odile.fyi", "secret": "relay-0001",
                       "tls_ca": RELAY_CA},
    }

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odile-seed-341-")
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "waitlist.db"
        connection = sqlite3.connect(self.db)
        app.migrate(connection)
        seed.ensure_schema(connection)
        self.slug = "odl-341aaa"
        self.instance = "srv-341"
        self.token = "ab" * 32
        stamp = "2026-11-22T10:00:00Z"
        connection.execute(
            "INSERT INTO tenants (slug, email, ssh_public_key, state, plan, server_id,"
            " created_at) VALUES (?, ?, ?, 'provisioned', 'alpha', ?, ?)",
            (self.slug, "seed@example.com", BOOT_KEY, self.instance, stamp))
        self.verifier = app.hash_password(SIGN_IN)
        self.account_id = connection.execute(
            "INSERT INTO accounts (slug, email, password_hash, confirm_token_hash,"
            " confirm_expires_at, email_verified_at, trial_started_at, trial_ends_at,"
            " provision_state, created_at) VALUES (?, ?, ?, 'h', '2026-11-23T10:00:00Z',"
            " ?, ?, ?, 'ready', ?)",
            (self.slug, "seed@example.com", self.verifier, stamp, stamp,
             "2026-12-06T10:00:00Z", stamp)).lastrowid
        tenant_id = connection.execute("SELECT id FROM tenants WHERE slug = ?",
                                       (self.slug,)).fetchone()[0]
        connection.execute(
            "INSERT INTO seed_tokens (tenant_id, token_hash, instance_id, created_at,"
            " expires_at) VALUES (?, ?, ?, ?, ?)",
            (tenant_id, seed.hash_token(self.token), self.instance, stamp,
             "2026-11-23T10:00:00Z"))
        connection.commit()
        connection.close()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def redeem(self, *, with_account: bool = True) -> dict:
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        if not with_account:
            connection.execute("DELETE FROM accounts")
            connection.commit()
        try:
            return seed.redeem(
                connection, self.token, self.instance, self.CONFIG,
                identity=(b"seed-public-key", b"certificate"),
                keys={}, keys_file=str(self.dir / "seed-keys.json"),
                now=seed.datetime(2026, 11, 22, 10, 30, tzinfo=seed.timezone.utc),
            )
        finally:
            connection.close()

    def test_the_seed_carries_the_account_verifier_byte_for_byte(self):
        body = self.redeem()
        self.assertEqual(body["sign_in_hash"], self.verifier)
        self.assertTrue(body["sign_in_hash"].startswith("scrypt$"))
        self.assertTrue(self.installer.verify_password(SIGN_IN, body["sign_in_hash"]))
        self.assertTrue(app.verify_password(SIGN_IN, body["sign_in_hash"]))
        self.assertFalse(app.verify_password(SIGN_IN + "x", body["sign_in_hash"]))
        forbidden = set(self.installer.SEED_FORBIDDEN)
        self.assertEqual(set(body) & forbidden, set())
        # The installer contract as it stands (ODL-925 will add the field to
        # SEED_KEYS): an unknown key is not a refusal, and no forbidden key
        # matches it — so a seed carrying only this addition still installs.
        self.installer.validate_seed(body, self.instance, self.slug)
        self.assertNotIn(SIGN_IN, json.dumps(body))
        # The stored row is the verifier, never the password.
        self.assertNotIn(SIGN_IN, self.verifier)

    def test_a_seed_without_an_account_omits_the_field(self):
        body = self.redeem(with_account=False)
        self.assertNotIn("sign_in_hash", body)
        self.assertEqual(set(body) & set(self.installer.SEED_FORBIDDEN), set())


# ---------------------------------------------------------------------- privacy


class PrivacyTests(unittest.TestCase):
    def test_every_account_column_is_named_in_the_privacy_inventory(self):
        text = (ROOT / "web" / "privacy.html").read_text(encoding="utf-8")
        connection = sqlite3.connect(":memory:")
        connection.executescript(app.SCHEMA)
        try:
            columns = {"accounts.%s" % row[1] for row in
                       connection.execute("PRAGMA table_info(accounts)")}
        finally:
            connection.close()
        self.assertTrue(columns)
        for column in sorted(columns):
            self.assertIn("<code>%s</code>" % column, text)


class PasswordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("odile_install_341b", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    def test_the_account_verifier_is_the_installers_format(self):
        encoded = app.hash_password(SIGN_IN)
        self.assertTrue(encoded.startswith("scrypt$16384$8$1$"))
        self.assertTrue(self.installer.verify_password(SIGN_IN, encoded))
        self.assertTrue(app.verify_password(
            SIGN_IN, self.installer.hash_password(SIGN_IN)))
        self.assertNotIn(SIGN_IN, encoded)


class SuiteLockDefaultTests(unittest.TestCase):
    """ODL-1126: importing this module installs the suite's temp lock default."""

    def test_the_suite_default_lock_path_is_not_the_host_recycle_lock(self) -> None:
        self.assertEqual(pool.LOCK_PATH, test_suite_isolation.ISOLATED_LOCK_PATH)
        self.assertNotEqual(pool.LOCK_PATH, test_suite_isolation.LIVE_LOCK_PATH)
        self.assertEqual(os.environ.get("RECYCLE_LOCK_PATH"),
                         str(test_suite_isolation.ISOLATED_LOCK_PATH))


if __name__ == "__main__":
    unittest.main()
