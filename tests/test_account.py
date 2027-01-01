#!/usr/bin/python3
"""The account page (ODL-583): four states, two actions, one column.

Medium tests: the real `app.py` on a loopback socket, a throwaway database and
outbox, and the rows the page reads. No machine is ordered and no mail is sent;
the live renders are docs/evidence/a2-account-page.md.

What is pinned here, in the card's own words:

* a signed-out request to /account redirects to /login;
* a signed-in request for another account's machine is 404;
* the four states render from the account's and the tenant's rows, with the
  trial line under each state in the brand's date form;
* every state carries "Your Odile password opens your machine too.";
* the ready state carries the machine's address, the report link and
  "Open your machine", plus the one resend action;
* the resend queues a tokenless ready email, keeps the machine's URL, and a
  second press leaves the same bytes and the same state — measured on the
  installed, kit-bearing outbox, where the recovery kit makes the message
  multipart and an unpinned boundary would move on every serialization;
* the failed state carries the true retry sentence, one same-origin form that
  reaches `POST /account/retry`, and no machine id; the POST re-queues a failed
  row once and changes nothing from a non-failed state;
* a failed provision renders the provider's reason, HTML-escaped, and keeps a
  402, a 409 and a genuine build failure as three pages with their own heading
  and their own one next action;
* no state carries inline script, an `on*` handler or a third-party request.

    /usr/bin/python3 -m unittest tests.test_account -v
"""

from __future__ import annotations

import email
import hashlib
import html
import http.client
import json
import os
import re
import select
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
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from service_harness import start_on_a_free_port  # noqa: E402
from test_web_pages import script_rule_problems  # noqa: E402

import app  # noqa: E402
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_account.py`
    import test_suite_isolation  # noqa: E402

from odilectl import claim  # noqa: E402

SIGN_IN = "a long enough password"
WRONG_SIGN_IN = "a different long password"
TRIAL_START = "2026-11-20T09:00:00Z"
TRIAL_END = "2026-12-04T09:00:00Z"
BRAND_TRIAL = "4 December 2026"
D17 = "Your Odile password opens your machine too."
WAIT = "You can close this page. We email you when the machine is ready."
#: ODL-978: the failed state's one true sentence. The old copy promised a
#: retry no code performed; the form below it is now the retry.
FAILED_LEDE = "The build failed. Try again."
#: ODL-1011: the three failures the page keeps distinct. `provision_reason`
#: carries the provider's sentence; 402 is the provider account's balance, 409
#: is the plan's stock, and anything else is the build. Each case names its own
#: reason and its own one next action, so no two pages can be read as the same.
FAILURE_CASES = {
    "payment": (
        "create: HTTP 402: Payment failed: Insufficient account balance:"
        " this costs $4.74 and the balance is $0.26.",
        "The order could not be paid \u2014 Odile",
        "The order could not be paid.",
        "Trying again needs credit on our account.",
    ),
    "soldout": (
        "create: HTTP 409: Plan is sold out right now (3 order(s) waiting).",
        "The plan is sold out right now \u2014 Odile",
        "The plan is sold out right now.",
        "Try again later.",
    ),
    "build": (
        "create: HTTP 500: the machine did not boot.",
        "The machine could not be built \u2014 Odile",
        "The machine could not be built.",
        FAILED_LEDE,
    ),
}
#: The value a provisioner writes after ODL-947: the machine's own boot-report
#: measurement, distinct from the release pin on purpose (the two differ).
MACHINE_MEASUREMENT = "c0" * 48
MEASUREMENT_RE = re.compile(r"\b[0-9a-f]{96}\b")


# ODL-982: the account page's delete runs the same `odilectl destroy` the
# console runs. This fixture records the argv and answers the destroy's JSON,
# so the HTTP-level behaviour is measured without a provider or a root
# credential; the offboard itself is tests/test_offboard.py's.
FAKE_DESTROY = '''#!/usr/bin/python3
"""The account page's destroy, recorded: arguments to a log, one JSON answer."""
import json
import os
import sys

with open(os.environ["ODILE_DESTROY_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"argv": sys.argv[1:]}) + "\\n")
mode = ""
mode_file = os.environ.get("ODILE_DESTROY_MODE") or ""
if mode_file:
    with open(mode_file, encoding="utf-8") as handle:
        mode = handle.read().strip()
if mode == "fail":
    print(json.dumps({"ok": False, "command": "destroy", "dry_run": False,
                      "error": "destroy: dns.delete failed for odl-test: "
                               "the account is suspended (HTTP 409)"}))
    sys.exit(4)
print(json.dumps({"ok": True, "command": "destroy", "dry_run": False,
                  "slug": sys.argv[1] if len(sys.argv) > 1 else "",
                  "backup_choice": "keep30", "backup": {}}))
'''


def css_media_block(document: str, opener: str) -> str:
    """The body of the first at-rule whose prelude is `opener`."""
    start = document.index(opener)
    opening = document.index("{", start)
    depth, index = 1, opening + 1
    while index < len(document) and depth:
        if document[index] == "{":
            depth += 1
        elif document[index] == "}":
            depth -= 1
        index += 1
    return document[opening + 1:index - 1]


def request(port: int, method: str, path: str, body: str | None = None,
            cookie: str | None = None, origin: str | None = None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               "Connection": "close"}
    if cookie:
        headers["Cookie"] = cookie
    if origin:
        headers["Origin"] = origin
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    data = response.read()
    result = (response.status, dict(response.getheaders()), data)
    connection.close()
    return result


def form(**fields) -> str:
    return urllib.parse.urlencode(fields)


class AccountBase(unittest.TestCase):
    """One real service per class, a throwaway database, outbox and key."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="odile-account-")
        cls.dir = Path(cls.tmp.name)
        cls.db = cls.dir / "waitlist.db"
        cls.outbox = cls.dir / "outbox"
        cls.destroy_log = cls.dir / "destroy-calls.jsonl"
        cls.destroy_mode_file = cls.dir / "destroy-mode"
        cls.destroy_mode_file.write_text("ok", encoding="utf-8")
        cls.destroy_cmd = cls.dir / "fake-destroy.py"
        cls.destroy_cmd.write_text(FAKE_DESTROY, encoding="utf-8")
        cls.destroy_cmd.chmod(0o755)
        def environment(port: int) -> dict:
            return dict(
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
                ODILE_DESTROY_CMD=" ".join(
                    shlex.quote(part) for part in (sys.executable, str(cls.destroy_cmd))),
                ODILE_DESTROY_LOG=str(cls.destroy_log),
                ODILE_DESTROY_MODE=str(cls.destroy_mode_file),
            )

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

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def ensure_tenant_state_role(connection: sqlite3.Connection) -> None:
        """Add the spine's `role` column when this throwaway DB lacks it."""
        columns = {row[1] for row in connection.execute(
            "PRAGMA table_info(tenant_state)")}
        if "role" not in columns:
            connection.execute(
                "ALTER TABLE tenant_state ADD COLUMN role TEXT NOT NULL"
                " DEFAULT 'account'")

    def email(self) -> str:
        type(self)._counter += 1
        return "account%d@example.com" % type(self)._counter

    @staticmethod
    def slug_for(email: str) -> str:
        return "odl-" + hashlib.sha256(email.encode()).hexdigest()[:6]

    def seed_account(self, email: str, state: str, *, verified: bool = True,
                     ipv4: str = "203.0.113.41", tenant_ipv4: str | None = None,
                     server_id: str | None = None, reason: str = "",
                     trial_end: str = TRIAL_END) -> sqlite3.Row:
        """One account and its tenant row, in exactly the state the page reads."""
        slug = self.slug_for(email)
        machine = server_id or hashlib.sha256(
            ("server:" + email).encode()).hexdigest()[:8]
        # `confirm` is the page's name for an unverified account; the schema's
        # state for it is `unverified`.
        db_state = "unverified" if state == "confirm" else state
        stamp = TRIAL_START
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                " ipv4, server_id, release, created_at)"
                " VALUES (?, ?, ?, 'invited', 'alpha', ?, ?, '2026.11.1', ?)",
                (slug, email, app.throwaway_boot_key(), tenant_ipv4, machine, stamp),
            )
            connection.execute(
                "INSERT INTO accounts (slug, email, password_hash,"
                " confirm_token_hash, confirm_expires_at, email_verified_at,"
                " trial_started_at, trial_ends_at, provision_state,"
                " provision_reason, server_id, ipv4, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (slug, email, app.hash_password(SIGN_IN),
                 hashlib.sha256(("confirm:" + email).encode()).hexdigest(),
                 "2026-11-21T09:00:00Z",
                 stamp if verified else None, stamp, trial_end, db_state,
                 reason or None, machine if state == "ready" else None,
                 ipv4 if state == "ready" else None, stamp),
            )
            if state == "ready":
                # ODL-1112: a ready account is the owner of its machine only
                # while the live spine row carries the account role.
                self.ensure_tenant_state_role(connection)
                connection.execute(
                    "INSERT OR REPLACE INTO tenant_state"
                    " (slug, state, server_id, hostname, role, detail,"
                    " created_at, updated_at)"
                    " VALUES (?, 'ready', ?, ?, 'account', '{}', ?, ?)",
                    (slug, machine, slug, stamp, stamp),
                )
            connection.commit()
            return connection.execute(
                "SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
        finally:
            connection.close()

    def tenant(self, slug: str) -> sqlite3.Row:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM tenants WHERE slug = ?", (slug,)).fetchone()
        finally:
            connection.close()

    def account(self, account_id: int) -> sqlite3.Row:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM accounts WHERE id = ?", (int(account_id),)).fetchone()
        finally:
            connection.close()

    def sign_in(self, email: str) -> str:
        status, headers, body = request(
            self.port, "POST", "/signin",
            form(email=email, password=SIGN_IN))
        self.assertEqual(status, 303, body[:300])
        return headers["Set-Cookie"].split(";")[0]

    def page(self, cookie: str, path: str = "/account"):
        status, headers, body = request(self.port, "GET", path, cookie=cookie)
        self.assertEqual(status, 200, body[:300])
        return headers, body.decode("utf-8")

    def resend(self, cookie: str, *, origin: str | None = None):
        return request(self.port, "POST", "/account/resend", body="",
                       cookie=cookie, origin=origin)

    def retry(self, cookie: str, *, origin: str | None = None):
        return request(self.port, "POST", "/account/retry", body="",
                       cookie=cookie, origin=origin)

    def delete_account(self, cookie: str | None, *, email: str,
                       password: str = SIGN_IN, origin: str | None = None):
        return request(
            self.port, "POST", "/account/delete",
            form(delete_email=email, delete_password=password),
            cookie=cookie, origin=origin)

    def destroy_calls(self) -> list[dict]:
        """The argv the account page built for each destroy, oldest first."""
        if not self.destroy_log.exists():
            return []
        return [json.loads(line) for line in
                self.destroy_log.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def log_rows(self) -> list[sqlite3.Row]:
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM admin_log ORDER BY id").fetchall()
        finally:
            connection.close()

    def queued_ready(self, slug: str) -> Path:
        return self.outbox / "ready" / ("%s.eml" % slug)

    def queued_confirm(self, account_id: int) -> Path:
        return self.outbox / "confirm" / ("%d.eml" % int(account_id))

    def seed_provisioned_ready(self, row: sqlite3.Row, *,
                               at: int = 1795379886,
                               measurement: str | None = None) -> tuple[str, str]:
        """Write the outbox the provisioner writes: kit, facts, then the `.eml`.

        This is the installed shape the verifier reproduced: the ready email
        carries the recovery kit as an attachment, and neither the mail nor the
        kit prints the setup token (ODL-925: the first visit is a tokenless
        login with the password chosen at registration; the token is the
        machine-side seed badge and the rebuild-seal key). It is also the shape
        that made every serialization pick a fresh random MIME boundary.

        `measurement` defaults to the machine's own value, which is what the
        provisioner writes after ODL-947; pass `app.pinned_measurement()` to
        seed the pre-card shape whose mail printed the release pin.

        Returns the token and the kit text, so a test can assert where each one
        went — and that neither prints it.
        """
        slug = row["slug"]
        host = "%s.test.odile.fyi" % slug
        url = "https://" + host
        token = "ab" * 32
        first_visit_url = url + "/first-visit"
        if measurement is None:
            measurement = MACHINE_MEASUREMENT
        kit_text = claim.render_recovery_kit(
            slug=slug,
            ipv4="203.0.113.42",
            instance_id=row["server_id"],
            token=token,
            measurement=measurement,
            first_visit_url=first_visit_url,
            expires_at="2026-11-21T09:00:00Z",
            release="2026.11.1",
            vcpus=2,
            backup_repo_url=None,
            written_at="2026-11-20T09:00:00Z",
        )
        claim.ReadyOutbox(self.outbox).queue(
            slug=slug,
            recipient=row["email"],
            subject=claim.READY_SUBJECT,
            body=claim.ready_body(url=url),
            kit_text=kit_text,
            facts={
                "kind": "ready",
                "slug": slug,
                "to": row["email"],
                "subject": claim.READY_SUBJECT,
                "host": host,
                "url": url,
                "server_id": row["server_id"],
                "ipv4": "203.0.113.42",
                "measurement": measurement,
                "guide_url": claim.READY_GUIDE_URL,
                "release": "2026.11.1",
                "instance_id": row["server_id"],
                "token_expires": "2026-11-21T09:00:00Z",
                "kit_filename": "odile-%s-recovery-kit.txt" % slug,
            },
            at=at,
        )
        return token, kit_text

    def confirm_token(self, raw: bytes) -> str:
        message = email.message_from_bytes(raw, policy=email_policy.default)
        part = message.get_body(("plain",))
        self.assertIsNotNone(part, "the confirmation mail has no plain part")
        assert part is not None
        body = part.get_content()
        match = re.search(r"/confirm\?t=([0-9a-f]{64})", body)
        self.assertIsNotNone(match, "the confirmation mail carries no token link")
        assert match is not None
        return match.group(1)


class RedirectAndOwnershipTests(AccountBase):
    def test_a_signed_out_request_to_account_redirects_to_login(self):
        status, headers, body = request(self.port, "GET", "/account")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")
        status, _headers, body = request(self.port, "GET", "/login")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn('action="/login"', text)
        self.assertIn("Sign in", text)

    def test_a_signed_in_request_for_another_accounts_machine_is_404(self):
        mine = self.email()
        other = self.email()
        self.seed_account(mine, "ready")
        self.seed_account(other, "ready")
        cookie = self.sign_in(mine)
        status, _headers, body = request(
            self.port, "GET", "/account/%s" % self.slug_for(other), cookie=cookie)
        self.assertEqual(status, 404, body[:200])
        status, _headers, body = request(
            self.port, "GET", "/account/%s" % self.slug_for(mine), cookie=cookie)
        self.assertEqual(status, 200, body[:200])
        text = body.decode("utf-8")
        self.assertIn("%s.test.odile.fyi" % self.slug_for(mine), text)
        self.assertNotIn("%s.test.odile.fyi" % self.slug_for(other), text)

    def test_the_signed_in_404_is_a_branded_page_with_one_way_back(self):
        mine = self.email()
        other = self.email()
        self.seed_account(mine, "ready")
        self.seed_account(other, "ready")
        cookie = self.sign_in(mine)
        for path in ("/account/%s" % self.slug_for(other), "/account/"):
            with self.subTest(path=path):
                status, headers, body = request(
                    self.port, "GET", path, cookie=cookie)
                self.assertEqual(status, 404, body[:200])
                self.assertTrue(headers.get("Content-Type", "").startswith("text/html"),
                                headers.get("Content-Type"))
                text = body.decode("utf-8")
                self.assertIn("<h1>That page is not here.</h1>", text)
                self.assertIn('href="/account"', text)
                self.assertNotEqual(text, "not found\n")
                # The page is the person's; it names neither machine.
                self.assertNotIn(self.slug_for(other), text)
                self.assertNotIn(self.slug_for(mine), text)

    def test_the_login_post_signs_in_and_signin_stays_a_working_seam(self):
        email = self.email()
        self.seed_account(email, "building")
        status, headers, _body = request(
            self.port, "POST", "/login", form(email=email, password=SIGN_IN))
        self.assertEqual(status, 303)
        cookie = headers["Set-Cookie"].split(";")[0]
        self.page(cookie)
        status, _headers, body = request(self.port, "GET", "/signin")
        self.assertEqual(status, 200)
        self.assertIn('action="/signin"', body.decode("utf-8"))


class FourStateTests(AccountBase):
    STATE_HEADINGS = {
        "confirm": "Check your email.",
        "building": "Building.",
        "ready": "Your machine is ready.",
        "failed": "The machine could not be built.",
    }

    def state_account(self, state: str):
        email = self.email()
        row = self.seed_account(
            email, state,
            verified=(state != "confirm"),
            tenant_ipv4="203.0.113.42" if state == "ready" else None,
            reason="create: HTTP 404: Plan not found." if state == "failed" else "")
        return email, row, self.sign_in(email)

    def test_each_of_the_four_states_renders_its_copy_and_the_two_lines(self):
        """ODL-1001 §4-§7: the h1 is the state, and the trial is on the record.

        confirm, building and ready carry the one `--card` record, so the
        trial is the record's `Trial ends` row. failed has no machine record
        and keeps the sentence in a note. `Your Odile password opens your
        machine too.` is the ready state's line (the comp puts it there).
        """
        for state in ("confirm", "building", "ready", "failed"):
            with self.subTest(state=state):
                _email, row, cookie = self.state_account(state)
                _headers, text = self.page(cookie)
                self.assertIn("<h1>%s</h1>" % self.STATE_HEADINGS[state], text)
                if state == "failed":
                    self.assertIn("Your trial ends on %s." % BRAND_TRIAL, text)
                else:
                    self.assertIn("<dt>Trial ends</dt><dd>%s</dd>" % BRAND_TRIAL,
                                  text)
                    self.assertIn('class="record"', text)
                if state == "ready":
                    self.assertIn(D17, text)
                else:
                    self.assertNotIn("Your Odile password opens your machine too.",
                                     text)
                self.assertEqual(script_rule_problems(text), [])
                self.assertIsNone(
                    re.search(r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', text),
                    "a third-party asset request")
                self.assertEqual(text.count("<main"), 1)
                self.assertIn("main{max-width:720px", text)
                self.assertIn("main.account{max-width:760px}", text)
                self.assertIn(
                    "grid-template-columns:minmax(0,1fr) 260px", text)
                self.assertNotIn("countdown", text.lower())

    def test_the_building_state_carries_the_wait_copy_and_one_secondary_action(self):
        _email, row, cookie = self.state_account("building")
        _headers, text = self.page(cookie)
        self.assertIn("Your machine is being built. Its first boot prepares "
                      "the encrypted disk, which is the slow part.", text)
        self.assertIn(WAIT, text)
        # The record names the machine; there is no sentence beside it.
        self.assertIn('<dd class="machine">%s.test.odile.fyi</dd>' % row["slug"],
                      text)
        self.assertNotIn("We have your email. The machine is being set up.", text)
        self.assertEqual(text.count('action="/account/resend"'), 1)
        self.assertIn('<button class="secondary" type="submit">Send the email '
                      'again</button>', text)
        self.assertNotIn("Open your machine", text)

    def test_the_ready_state_carries_the_address_report_and_open_action(self):
        email, row, cookie = self.state_account("ready")
        _headers, text = self.page(cookie)
        host = "%s.test.odile.fyi" % row["slug"]
        self.assertIn(host, text)
        self.assertIn("https://%s/verify" % host, text)
        self.assertIn("https://%s/login" % host, text)
        self.assertIn('<a class="button" href="https://%s/login">Open your '
                      'machine</a>' % host, text)
        self.assertIn("Check the report before you sign in; it says PASS or FAIL.",
                      text)
        # The record's report row is the only report link on the page.
        self.assertIn("Check the report</a>", text)
        self.assertEqual(text.count('action="/account/resend"'), 1)
        self.assertIn('<dt>Trial ends</dt><dd>%s</dd>' % BRAND_TRIAL, text)
        self.assertIn("Your machine keeps running until you delete your account.",
                      text)
        # The comp's record names the machine, not its IPv4.
        self.assertNotIn("203.0.113.42", text)
        self.assertNotIn("203.0.113.41", text)
        self.assertIn("Send the email again", text)
        self.assertNotIn("Send the ready email again", text)

    def test_the_failed_state_shows_the_true_retry_copy_and_no_machine_id(self):
        email, row, cookie = self.state_account("failed")
        _headers, text = self.page(cookie)
        # ODL-978: the sentence is true and the one action is the retry the
        # endpoint performs — no automatic retry is claimed.
        self.assertIn(FAILED_LEDE, text)
        self.assertNotIn("We are retrying. You do not need to do anything.", text)
        self.assertNotIn("We are retrying", text)
        # Exactly one form reaches the endpoint, same-origin and fieldless.
        self.assertEqual(text.count('action="/account/retry"'), 1)
        self.assertIn('<form method="post" action="/account/retry">', text)
        # The state's one action is the screen's one filled control; the comp
        # draws it as a plain form button (ODL-1001 §6).
        self.assertIn('<button type="submit">Try again</button>', text)
        self.assertNotIn('class="primary"', text)
        self.assertNotIn('class="secondary" type="submit">Try again', text)
        self.assertIn("help@odile.fyi", text)
        self.assertNotIn("Your machine is", text)
        self.assertNotIn(row["slug"], text)
        self.assertNotIn(self.tenant(row["slug"])["server_id"], text)
        self.assertNotIn("203.0.113.", text)
        self.assertNotIn('class="record"', text)
        self.assertIn("Your trial ends on %s." % BRAND_TRIAL, text)
        self.assertEqual(script_rule_problems(text), [])
        self.assertIsNone(
            re.search(r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', text),
            "a third-party asset request")

    def failure_page(self, reason: str) -> str:
        """One failed account carrying `reason`, and its rendered page."""
        email = self.email()
        self.seed_account(email, "failed", reason=reason)
        _headers, text = self.page(self.sign_in(email))
        return text

    def test_each_failure_names_its_own_reason_and_its_one_next_action(self):
        """ODL-1011: a 402, a 409 and a build failure are three pages.

        The provider's sentence is rendered verbatim (escaped), each page
        carries only its own reason, and each names the one action that is
        true for it — the same `Try again` only after credit, later for a
        sold-out plan, now for a build that failed.
        """
        pages = {}
        for case, (reason, title, heading, lede) in FAILURE_CASES.items():
            with self.subTest(case=case):
                text = self.failure_page(reason)
                pages[case] = text
                self.assertIn(html.escape(reason), text)
                self.assertIn("<title>%s</title>" % title, text)
                self.assertIn("<h1>%s</h1>" % heading, text)
                self.assertIn(lede, text)
                # One action, one same-origin form, and it is the retry.
                self.assertEqual(text.count('action="/account/retry"'), 1)
                self.assertIn('<form method="post" action="/account/retry">', text)
                self.assertIn('<button type="submit">Try again</button>', text)
                self.assertIn("Your trial ends on %s." % BRAND_TRIAL, text)
                self.assertEqual(script_rule_problems(text), [])
                self.assertIsNone(
                    re.search(r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://',
                              text),
                    "a third-party asset request")
        # Each rendered page carries its own reason and not the other two.
        for case, text in pages.items():
            for other, (reason, _title, _heading, _lede) in FAILURE_CASES.items():
                if other == case:
                    continue
                with self.subTest(case=case, other=other):
                    self.assertNotIn(reason, text)
        # A failed order is not a failed build: the 402 and 409 pages never
        # claim the machine could not be built, and they name no second action
        # (the build's fallback support note is the build's).
        for case in ("payment", "soldout"):
            with self.subTest(case=case):
                self.assertNotIn("The build failed.", pages[case])
                self.assertNotIn("The machine could not be built.", pages[case])
                self.assertNotIn("If it fails twice", pages[case])
                self.assertNotIn("mailto:help@odile.fyi", pages[case])
        self.assertIn("The build failed. Try again.", pages["build"])
        self.assertIn("If it fails twice", pages["build"])

    def test_the_provider_reason_is_html_escaped(self):
        reason = 'create: HTTP 418: the plan said "<b>sold out</b>" & "wait".'
        text = self.failure_page(reason)
        self.assertIn(html.escape(reason), text)
        self.assertNotIn("<b>sold out</b>", text)

    def test_a_reason_without_a_code_still_names_its_case(self):
        """A hand-written reason carries the phrase, not the provider's code."""
        reasons = {
            "payment": "Insufficient account balance: the balance is $0.26.",
            "soldout": "Plan is sold out right now (3 order(s) waiting).",
            "build": "the machine did not boot",
        }
        for case, reason in reasons.items():
            with self.subTest(case=case):
                text = self.failure_page(reason)
                self.assertIn("<h1>%s</h1>" % FAILURE_CASES[case][2], text)
                self.assertIn(FAILURE_CASES[case][3], text)

    def test_a_reason_with_only_the_provider_code_still_names_its_case(self):
        """The code alone is enough: the provider's phrase may be re-cut."""
        reasons = {
            "payment": "create: HTTP 402: declined.",
            "soldout": "create: HTTP 409: try later.",
        }
        for case, reason in reasons.items():
            with self.subTest(case=case):
                text = self.failure_page(reason)
                self.assertIn("<h1>%s</h1>" % FAILURE_CASES[case][2], text)

    def test_the_reason_line_appears_only_when_the_row_has_one(self):
        email = self.email()
        self.seed_account(email, "failed")
        _headers, text = self.page(self.sign_in(email))
        self.assertIn("<h1>The machine could not be built.</h1>", text)
        self.assertIn(FAILED_LEDE, text)
        self.assertNotIn("This is the reason we recorded", text)

    def test_the_failed_states_one_action_is_full_width_on_a_phone(self):
        """BRAND.md §Component states: the filled action is full width at ≤560.

        The button's `width:100%` resolves against its form, and the form is
        the flex item inside `.actions`; without a width of its own the form
        shrinks to the label (141 px), not the column. ODL-1011 round 2.
        """
        document = (ROOT / "web" / "account.html").read_text(encoding="utf-8")
        self.assertIn(".actions{display:flex", document,
                      "the action row stopped being a flex row; re-measure")
        self.assertIn(".actions form{width:100%}",
                      css_media_block(document, "@media (max-width:560px)"),
                      "the phone fill shrinks to the form's min-content again")

    def test_the_confirm_state_offers_one_press_to_send_the_email_again(self):
        _email, _row, cookie = self.state_account("confirm")
        _headers, text = self.page(cookie)
        self.assertIn('action="/account/resend"', text)
        # One label line: the sheet's button text row says "one line".
        self.assertIn("Send the email again", text)
        self.assertNotIn("Send the confirmation email again", text)
        self.assertNotIn("Send the ready email again", text)
        self.assertNotIn("Open your machine", text)
        self.assertIn("You can close this page.", text)

    def test_the_trial_line_matches_each_accounts_own_row(self):
        first = self.email()
        second = self.email()
        self.seed_account(first, "building", trial_end="2026-12-04T09:00:00Z")
        self.seed_account(second, "building", trial_end="2026-12-19T09:00:00Z")
        _headers, text = self.page(self.sign_in(first))
        self.assertIn("<dt>Trial ends</dt><dd>4 December 2026</dd>", text)
        self.assertNotIn("19 December 2026", text)
        _headers, text = self.page(self.sign_in(second))
        self.assertIn("<dt>Trial ends</dt><dd>19 December 2026</dd>", text)


class RetryTests(AccountBase):
    """ODL-978: the failed state's one action, proven on the row it rewrites."""

    def test_the_retry_requeues_a_failed_row_once(self):
        email = self.email()
        row = self.seed_account(
            email, "failed", reason="create: HTTP 404: Plan not found.")
        # A row that was queued on the way to failing keeps its old instant;
        # the retry writes one new one.
        with self.connect() as connection:
            connection.execute(
                "UPDATE accounts SET provision_queued_at = ? WHERE id = ?",
                ("2026-11-20T09:00:00Z", row["id"]))
            connection.commit()
        cookie = self.sign_in(email)
        before = dict(self.account(row["id"]))
        self.assertEqual(before["provision_state"], "failed")
        self.assertEqual(before["provision_reason"],
                         "create: HTTP 404: Plan not found.")

        status, headers, body = self.retry(cookie)
        self.assertEqual(status, 303, body[:200])
        self.assertEqual(headers.get("Location"), "/account")

        after = dict(self.account(row["id"]))
        self.assertEqual(after["provision_state"], "queued")
        self.assertIsNone(after["provision_reason"])
        self.assertIsNone(after["provision_finished_at"])
        self.assertGreater(after["provision_queued_at"],
                           before["provision_queued_at"])
        # The queue move is the whole change.
        self.assertEqual(
            {key for key in before if before[key] != after[key]},
            {"provision_state", "provision_queued_at", "provision_reason"})

        # The person lands on the Building state, and the retry is gone.
        _headers, text = self.page(cookie)
        self.assertIn("<h1>Building.</h1>", text)
        self.assertNotIn('action="/account/retry"', text)

        # A second press from the now-queued state changes nothing.
        status, headers, _body = self.retry(cookie)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/account")
        self.assertEqual(after, dict(self.account(row["id"])))

    def test_the_retry_changes_nothing_from_a_non_failed_state(self):
        for state in ("queued", "building", "ready"):
            with self.subTest(state=state):
                email = self.email()
                row = self.seed_account(
                    email, state,
                    tenant_ipv4="203.0.113.42" if state == "ready" else None)
                cookie = self.sign_in(email)
                before = dict(self.account(row["id"]))
                status, headers, _body = self.retry(cookie)
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/account")
                self.assertEqual(before, dict(self.account(row["id"])))


class ResendTests(AccountBase):
    def test_a_press_repairs_the_facts_release_after_a_recycle(self):
        """ODL-947: the ready mail's facts name the release the row now holds.

        The sidecar is written once at provisioning. A recycle or re-install can
        move `tenants.release` afterwards, and a press rebuilds the mail from the
        sidecar — so the sidecar must follow the row, while the message bytes
        (which do not print the release) stay identical.
        """
        address = self.email()
        row = self.seed_account(address, "ready", tenant_ipv4="203.0.113.42")
        cookie = self.sign_in(address)
        slug = row["slug"]
        self.seed_provisioned_ready(row)
        facts_path = self.outbox / "ready" / ("%s.json" % slug)
        message_path = self.queued_ready(slug)
        self.assertEqual(json.loads(facts_path.read_text(encoding="utf-8"))["release"],
                         "2026.11.1")
        # The first press is the tokenless re-cut; that mail is the baseline.
        status, _headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303)
        before_message = hashlib.sha256(message_path.read_bytes()).hexdigest()

        connection = self.connect()
        try:
            connection.execute("UPDATE tenants SET release = ? WHERE slug = ?",
                               ("2026.11.23-5", slug))
            connection.commit()
        finally:
            connection.close()

        status, _headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303)
        after_facts = json.loads(facts_path.read_text(encoding="utf-8"))
        self.assertEqual(after_facts["release"], "2026.11.23-5")
        self.assertEqual(before_message,
                         hashlib.sha256(message_path.read_bytes()).hexdigest(),
                         "the press changed the mail's bytes")

        # A second press is the same sidecar and the same mail.
        settled = facts_path.read_bytes()
        status, _headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303)
        self.assertEqual(settled, facts_path.read_bytes())
        self.assertEqual(before_message,
                         hashlib.sha256(message_path.read_bytes()).hexdigest())

    def test_a_press_recuts_a_pre_card_sidecar_that_holds_the_release_pin(self):
        """ODL-947 review round 2: the one pre-card ready tenant's sidecar.

        `odl-12bceb.json` was written by the old press, so its measurement is
        the release pin (`app.pinned_measurement()`) while the machine's own
        `/attestation` prints a different value. `queue_ready` — the function
        `/account/resend` calls for a ready row — must re-cut the sidecar and
        the mail from the machine's own number; and once re-cut, a second press
        must leave the same bytes. The app runs as a subprocess in this suite,
        so the press is driven here directly, as the resend test above does.
        """
        row = self.seed_account(self.email(), "ready", tenant_ipv4="203.0.113.42")
        slug = row["slug"]
        pin = app.pinned_measurement()
        self.seed_provisioned_ready(row, measurement=pin)
        facts_path = self.outbox / "ready" / ("%s.json" % slug)
        message_path = self.queued_ready(slug)
        self.assertEqual(json.loads(facts_path.read_text(encoding="utf-8"))["measurement"],
                         pin, "the fixture is not the pre-card shape")
        seeded = message_path.read_bytes()
        seeded_part = email.message_from_bytes(
            seeded, policy=email_policy.default).get_body(("plain",))
        self.assertIsNotNone(seeded_part)
        assert seeded_part is not None
        self.assertEqual(MEASUREMENT_RE.findall(seeded_part.get_content()), [],
                         "the seeded pre-card mail prints the release pin")

        original_outbox = app.OUTBOX
        app.OUTBOX = str(self.outbox)
        try:
            tenant = self.tenant(slug)
            # A machine that cannot be read yet: the press fails rather than
            # reprinting the release pin as if it were this machine's number.
            with mock.patch.object(claim, "machine_measurement", return_value=None):
                with self.assertRaises(RuntimeError):
                    app.queue_ready(row, tenant)
            self.assertEqual(seeded, message_path.read_bytes(),
                             "the press rewrote the pre-card mail without the machine")
            self.assertEqual(
                json.loads(facts_path.read_text(encoding="utf-8"))["measurement"], pin)

            # The machine answers at its own name: the press writes its value.
            with mock.patch.object(claim, "machine_measurement",
                                   return_value=MACHINE_MEASUREMENT):
                app.queue_ready(row, tenant)
            facts = json.loads(facts_path.read_text(encoding="utf-8"))
            self.assertEqual(facts["measurement"], MACHINE_MEASUREMENT,
                             "the press kept the release pin in the sidecar")
            message = email.message_from_bytes(message_path.read_bytes(),
                                              policy=email_policy.default)
            body = message.get_body(("plain",))
            self.assertIsNotNone(body)
            assert body is not None
            text = body.get_content()
            # ODL-1017: the mail prints no number; the sidecar above carries
            # the machine's own value, which the /verify page prints.
            self.assertEqual(MEASUREMENT_RE.findall(text), [],
                             "the re-cut ready mail prints a 96-hex number")
            self.assertNotIn(pin, text, "the ready mail prints the release pin")
            settled_mail = message_path.read_bytes()
            settled_facts = facts_path.read_bytes()

            # Re-cut once, then settled: a second press is the same bytes.
            with mock.patch.object(claim, "machine_measurement",
                                   return_value=MACHINE_MEASUREMENT):
                app.queue_ready(row, tenant)
            self.assertEqual(settled_mail, message_path.read_bytes(),
                             "a second press changed the re-cut mail's bytes")
            self.assertEqual(settled_facts, facts_path.read_bytes(),
                             "a second press changed the re-cut facts")
        finally:
            app.OUTBOX = original_outbox

    def test_the_resend_queues_a_tokenless_ready_email_and_repeats_byte_for_byte(self):
        address = self.email()
        row = self.seed_account(address, "ready", tenant_ipv4="203.0.113.42")
        cookie = self.sign_in(address)
        slug = row["slug"]
        before_account = self.connect().execute(
            "SELECT slug, ipv4, provision_state, trial_ends_at FROM accounts WHERE id = ?",
            (row["id"],)).fetchone()
        before_tenant = self.tenant(slug)
        path = self.queued_ready(slug)

        # The installed shape: the provisioner's kit, facts and .eml are on
        # disk before the first press, so the message is multipart from the
        # start. An empty outbox would hide the boundary bug (round 1).
        token, kit_text = self.seed_provisioned_ready(row)
        seeded = path.read_bytes()
        seeded_part = email.message_from_bytes(
            seeded, policy=email_policy.default).get_body(("plain",))
        self.assertIsNotNone(seeded_part, "the provisioner's mail has no plain part")
        assert seeded_part is not None
        # ODL-925: the provisioner's own ready mail is tokenless too.
        seeded_body = seeded_part.get_content()
        self.assertIn("/first-visit", seeded_body)
        self.assertNotIn("first-visit?t=", seeded_body)
        self.assertIsNone(re.search(r"\b[0-9a-f]{64}\b", seeded_body),
                          "the provisioner's own mail carries a setup token")

        status, headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303, _body[:200])
        self.assertEqual(headers.get("Location"), "/account")
        first = path.read_bytes()
        self.assertNotEqual(first, seeded,
                            "the first press is the tokenless re-cut, not the "
                            "provisioner's own .eml")

        message = email.message_from_bytes(first, policy=email_policy.default)
        self.assertEqual(message["Subject"], claim.READY_SUBJECT)
        part = message.get_body(("plain",))
        self.assertIsNotNone(part, "the ready mail has no plain part")
        assert part is not None
        body = part.get_content()
        self.assertIn("Your machine is ready: https://%s.test.odile.fyi" % slug, body)
        self.assertNotIn("https://%s.test.odile.fyi/verify" % slug, body,
                         "the ready email still carries the report link")
        self.assertNotIn("first-visit?t=", body,
                         "the ready email's own link carries a setup token")
        self.assertIsNone(re.search(r"\b[0-9a-f]{64}\b", body),
                          "the resend minted a setup token in the body")

        # The kit rides along byte-for-byte and names the tokenless page; the
        # setup token is the seed badge and the rebuild-seal key (ODL-925).
        attachments = list(message.iter_attachments())
        self.assertEqual(len(attachments), 1, "the kit is not attached")
        attachment = attachments[0]
        self.assertEqual(attachment.get_filename(),
                         "odile-%s-recovery-kit.txt" % slug)
        self.assertEqual(attachment.get_payload(decode=True),
                         kit_text.encode("utf-8"))
        self.assertIn("https://%s.test.odile.fyi/first-visit" % slug, kit_text)
        self.assertNotIn(token, kit_text,
                         "the kit prints the setup token")

        # Two independent serializations of the same facts agree. The old
        # assertion here hashed the same file read twice, so it could not fail.
        original_outbox = app.OUTBOX
        app.OUTBOX = str(self.outbox)
        try:
            rebuilt = Path(app.queue_ready(row, self.tenant(slug))).read_bytes()
        finally:
            app.OUTBOX = original_outbox
        self.assertEqual(hashlib.sha256(first).hexdigest(),
                         hashlib.sha256(rebuilt).hexdigest(),
                         "a rebuild from the facts sidecar is a different mail")

        # Three presses, one sha256, with the kit attached.
        digests = [hashlib.sha256(first).hexdigest()]
        for _press in (2, 3):
            status, headers, _body = self.resend(
                cookie, origin="http://127.0.0.1:%d" % self.port)
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/account")
            digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(len(set(digests)), 1,
                         "the presses wrote different bytes: %s" % digests)

        # A press after the mailer removed the .eml restores the same bytes.
        path.unlink()
        status, _headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303)
        self.assertEqual(digests[0],
                         hashlib.sha256(path.read_bytes()).hexdigest(),
                         "the restored mail is not the queued mail")

        _headers, text = self.page(cookie)
        self.assertIn("Your machine is ready.", text)
        self.assertIn(D17, text)

        after_account = self.connect().execute(
            "SELECT slug, ipv4, provision_state, trial_ends_at FROM accounts WHERE id = ?",
            (row["id"],)).fetchone()
        self.assertEqual(dict(before_account), dict(after_account))
        self.assertEqual(dict(before_tenant), dict(self.tenant(slug)))

    def test_the_resend_does_nothing_in_building_or_failed(self):
        for state in ("building", "failed"):
            with self.subTest(state=state):
                email = self.email()
                row = self.seed_account(
                    email, state,
                    reason="create: HTTP 404: Plan not found." if state == "failed" else "")
                cookie = self.sign_in(email)
                status, headers, _body = self.resend(
                    cookie, origin="http://127.0.0.1:%d" % self.port)
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/account")
                self.assertFalse(self.queued_ready(row["slug"]).exists())
                self.assertFalse(self.queued_confirm(row["id"]).exists())

    def test_the_confirm_resend_sends_a_fresh_token_and_spends_the_old_link(self):
        email = self.email()
        row = self.seed_account(email, "confirm", verified=False)
        cookie = self.sign_in(email)
        status, headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303, _body[:200])
        self.assertEqual(headers.get("Location"), "/account")
        path = self.queued_confirm(row["id"])
        self.assertTrue(path.is_file())
        first = self.confirm_token(path.read_bytes())
        with self.connect() as connection:
            fresh = connection.execute(
                "SELECT email_verified_at, confirm_token_hash, confirm_expires_at"
                " FROM accounts WHERE id = ?", (row["id"],)).fetchone()
        self.assertIsNone(fresh["email_verified_at"], "the press verified the address")
        self.assertEqual(fresh["confirm_token_hash"], app.hash_token(first))
        self.assertGreater(fresh["confirm_expires_at"], "2026-11-21T09:00:00Z")
        # A second press mints a new token; the first link stops working. (The
        # GET spends — ODL-1002 — so liveness is proved by the 303 below, not
        # by a button page.)
        status, _headers, _body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303)
        second = self.confirm_token(path.read_bytes())
        self.assertNotEqual(first, second)
        status, _headers, _body = request(self.port, "GET", "/confirm?t=" + first)
        self.assertEqual(status, 404, "the replaced confirmation link still works")
        status, _headers, _body = request(self.port, "GET", "/confirm?t=" + second)
        self.assertEqual(status, 303, "the fresh confirmation link did not confirm")
        self.assertIsNotNone(self.account(row["id"])["email_verified_at"])

    def test_a_cross_site_resend_is_refused(self):
        email = self.email()
        self.seed_account(email, "ready")
        cookie = self.sign_in(email)
        status, _headers, body = self.resend(cookie, origin="https://evil.example")
        self.assertEqual(status, 403, body[:200])

    def test_a_signed_out_resend_redirects_to_login(self):
        status, headers, _body = request(self.port, "POST", "/account/resend",
                                         body="")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")


class DeleteTests(AccountBase):
    """ODL-982: the account holder's own delete, in the page's own paper.

    Savio's 2026-12-01 answer: a redeemed account runs until the holder
    deletes it. The route is the console's one offboard path behind the
    password and the address typed exactly; the session ends with the row, and
    a second press is harmless.
    """

    def ready_account(self) -> tuple[str, str, str]:
        address = self.email()
        self.seed_account(address, "ready")
        return address, self.slug_for(address), self.sign_in(address)

    def test_the_page_carries_the_control_and_the_retention_row(self):
        address, _slug, cookie = self.ready_account()
        _headers, page = self.page(cookie)
        self.assertIn('action="/account/delete"', page)
        self.assertIn('id="delete_email" name="delete_email"', page)
        self.assertIn('id="delete_password" name="delete_password"', page)
        self.assertIn(
            "When your account is deleted, the encrypted backup, if there is "
            "one, is kept 30 days, then deleted. Odile can delete it, not read it.",
            page)
        self.assertIn("goes back to the recycle pool instead of being destroyed",
                      page)
        # Savio's answer, in the page's own words: the trial's date is on the
        # row, and the machine outlives it until the holder deletes it.
        self.assertIn("Your machine keeps running until you delete your account.",
                      page)
        self.assertEqual(page.count('action="/account/delete"'), 1)
        self.assertEqual(script_rule_problems(page), [])
        self.assertNotIn("http://", page)
        self.assertIsNone(
            re.search(r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', page),
            "a third-party asset request")

    def test_the_delete_removes_the_row_logs_one_line_and_clears_the_session(self):
        address, slug, cookie = self.ready_account()
        before = len(self.log_rows())
        before_calls = len(self.destroy_calls())
        status, headers, body = self.delete_account(cookie, email=address)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn("Your account is deleted.", page)
        self.assertIn(
            "When your account is deleted, the encrypted backup, if there is "
            "one, is kept 30 days, then deleted. Odile can delete it, not read it.",
            page)
        # The session ends with the row.
        self.assertIn(app.SESSION_COOKIE + "=;", headers.get("Set-Cookie", ""))
        self.assertIn("Max-Age=0", headers.get("Set-Cookie", ""))
        connection = self.connect()
        try:
            self.assertIsNone(connection.execute(
                "SELECT * FROM accounts WHERE email = ?", (address,)).fetchone())
        finally:
            connection.close()
        calls = self.destroy_calls()
        self.assertEqual(len(calls), before_calls + 1)
        argv = calls[-1]["argv"]
        self.assertEqual(argv[0], slug)
        for flag in ("--skip-export", "--copy-is-backup", "--apply", "--json"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--backup-choice") + 1], "keep30")
        lines = self.log_rows()
        self.assertEqual(len(lines), before + 1)
        line = lines[-1]
        self.assertEqual(line["action"], "delete")
        self.assertEqual(line["actor"], address)
        self.assertEqual(line["previous_email"], address)
        self.assertIsNone(line["account_id"])
        detail = json.loads(line["detail"])
        self.assertEqual(detail["email"], address)
        self.assertEqual(detail["backup_choice"], "keep30")
        self.assertEqual(detail["slug"], slug)
        self.assertEqual(detail["surface"], "account page")

    def test_a_wrong_password_changes_nothing(self):
        address, _slug, cookie = self.ready_account()
        before = len(self.destroy_calls())
        status, _headers, body = self.delete_account(
            cookie, email=address, password=WRONG_SIGN_IN)
        self.assertEqual(status, 422, body[:400])
        page = body.decode("utf-8")
        self.assertIn("That password does not match.", page)
        self.assertIn('aria-describedby="delete_password-err"', page)
        connection = self.connect()
        try:
            self.assertIsNotNone(connection.execute(
                "SELECT 1 FROM accounts WHERE email = ?", (address,)).fetchone())
        finally:
            connection.close()
        self.assertEqual(len(self.destroy_calls()), before)

    def test_a_mistyped_address_changes_nothing(self):
        address, _slug, cookie = self.ready_account()
        before = len(self.destroy_calls())
        status, _headers, body = self.delete_account(
            cookie, email=address.upper())
        self.assertEqual(status, 422, body[:400])
        page = body.decode("utf-8")
        self.assertIn("Type the account&#x27;s email exactly.", page)
        self.assertIn('aria-describedby="delete_email-err"', page)
        connection = self.connect()
        try:
            self.assertIsNotNone(connection.execute(
                "SELECT 1 FROM accounts WHERE email = ?", (address,)).fetchone())
        finally:
            connection.close()
        self.assertEqual(len(self.destroy_calls()), before)

    def test_a_cross_site_post_is_refused(self):
        address, _slug, cookie = self.ready_account()
        beforehand = len(self.destroy_calls())
        status, _headers, body = self.delete_account(
            cookie, email=address, origin="https://evil.example")
        self.assertEqual(status, 403)
        self.assertIn("That form came from another site.", body.decode("utf-8"))
        connection = self.connect()
        try:
            self.assertIsNotNone(connection.execute(
                "SELECT 1 FROM accounts WHERE email = ?", (address,)).fetchone())
        finally:
            connection.close()
        self.assertEqual(len(self.destroy_calls()), beforehand)

    def test_a_signed_out_post_goes_to_login_and_writes_nothing(self):
        address = self.email()
        self.seed_account(address, "ready")
        beforehand = len(self.destroy_calls())
        status, headers, _body = self.delete_account(None, email=address)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")
        self.assertEqual(len(self.destroy_calls()), beforehand)

    def test_a_second_delete_is_harmless(self):
        address, _slug, cookie = self.ready_account()
        status, headers, _body = self.delete_account(cookie, email=address)
        self.assertEqual(status, 200)
        cleared = headers["Set-Cookie"].split(";")[0]
        before = len(self.log_rows())
        calls = len(self.destroy_calls())
        # The browser still sends the old cookie: the row is gone, so the
        # route has no session and redirects; nothing is called or written.
        status, headers, _body = self.delete_account(cleared, email=address)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")
        self.assertEqual(len(self.log_rows()), before)
        self.assertEqual(len(self.destroy_calls()), calls)

    def test_the_answer_is_the_account_pages_own_paper(self):
        """Brand round 1, Musts 1-2: not the sign-in seam.

        The deleted answer is served from `web/account.html` so it carries the
        sheet's `::selection` pair, the embedded Cormorant face, the sheet's
        focus ring and the three icon links. The way back is a `way` note so
        it stays a 44 px target, and none of the sign-in furniture survives.
        """
        address, _slug, cookie = self.ready_account()
        status, _headers, body = self.delete_account(cookie, email=address)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn("::selection{background:#1c1813;color:#eadfc4}", page)
        self.assertIn('@font-face{font-family:"Cormorant Garamond"', page)
        self.assertIn('<link rel="icon" href="/favicon.ico"', page)
        self.assertIn('<link rel="icon" type="image/png"', page)
        self.assertIn('<link rel="apple-touch-icon"', page)
        self.assertIn("Lucas Cranach the Elder", page)
        self.assertIn('p.way a{display:inline-flex;align-items:center;min-height:44px}', page)
        self.assertIn('<p class="note way"><a href="/register">Register again</a></p>', page)
        self.assertIn("a:focus-visible{outline:2px solid var(--ink);outline-offset:3px}", page)
        # The signed-in page's trial line, the three forms and the delete
        # section are gone; no unsubstituted slot and no `{{` reach the page.
        self.assertNotIn("Your trial ends on", page)
        self.assertNotIn("<form", page)
        self.assertNotIn("Delete your account", page)
        self.assertNotIn("{{", page)
        self.assertEqual(script_rule_problems(page), [])
        self.assertNotIn("http://", page)
        self.assertIsNone(
            re.search(r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', page),
            "a third-party asset request")


class DeleteOwnershipTests(AccountBase):
    """ODL-1112 dod bullet 5: the account delete only destroys an owned machine.

    A person whose machine is no longer theirs can still close the account:
    the account row goes and the admin log line is appended as today, while
    no destroy runs and the tenant rows stay untouched.
    """

    def ready_account(self) -> tuple[str, str, str]:
        address = self.email()
        self.seed_account(address, "ready")
        return address, self.slug_for(address), self.sign_in(address)

    def tenant_state_row(self, slug: str):
        connection = self.connect()
        try:
            return connection.execute(
                "SELECT * FROM tenant_state WHERE slug = ?", (slug,)).fetchone()
        finally:
            connection.close()

    def update(self, sql: str, params: tuple) -> None:
        connection = self.connect()
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def snapshot(row):
        return dict(row) if row is not None else None

    def account_id_for(self, address: str) -> int:
        connection = self.connect()
        try:
            row = connection.execute(
                "SELECT id FROM accounts WHERE email = ?", (address,)).fetchone()
            assert row is not None
            return int(row["id"])
        finally:
            connection.close()

    def assert_closes_without_destroy(self, cookie: str, address: str,
                                      slug: str):
        account_id = self.account_id_for(address)
        before_calls = len(self.destroy_calls())
        before_lines = len(self.log_rows())
        spine_before = self.snapshot(self.tenant_state_row(slug))
        tenant_before = self.snapshot(self.tenant(slug))
        status, headers, body = self.delete_account(cookie, email=address)
        self.assertEqual(status, 200, body[:400])
        page = body.decode("utf-8")
        self.assertIn("Your account is deleted.", page)
        # ODL-1113: no destroy ran, so the confirmation never claims the
        # machine went back to the recycle pool.
        self.assertIn("No machine was linked to this account.", page)
        self.assertNotIn("back in the recycle pool", page)
        self.assertNotIn("Your machine keeps running", page)
        self.assertIn(app.SESSION_COOKIE + "=;", headers.get("Set-Cookie", ""))
        self.assertIsNone(self.account(account_id), "the account row survived")
        self.assertEqual(len(self.destroy_calls()), before_calls,
                         "a non-owner account delete ran the destroy")
        lines = self.log_rows()
        self.assertEqual(len(lines), before_lines + 1,
                         "a non-owner account delete wrote no log line")
        line = lines[-1]
        self.assertEqual(line["action"], "delete")
        self.assertEqual(line["actor"], address)
        self.assertEqual(line["previous_email"], address)
        self.assertIsNone(line["account_id"])
        self.assertEqual(json.loads(line["detail"]),
                         {"email": address, "backup_choice": "keep30",
                          "slug": slug, "surface": "account page"})
        self.assertEqual(self.snapshot(self.tenant_state_row(slug)), spine_before,
                         "a non-owner account delete moved tenant_state")
        self.assertEqual(self.snapshot(self.tenant(slug)), tenant_before,
                         "a non-owner account delete moved tenants")

    def test_a_demo_role_tenant_is_not_destroyed_and_the_account_still_closes(self):
        address, slug, cookie = self.ready_account()
        self.update("UPDATE tenant_state SET role = 'demo' WHERE slug = ?",
                    (slug,))
        self.assert_closes_without_destroy(cookie, address, slug)

    def test_a_tenants_row_naming_another_machine_is_not_destroyed(self):
        address, slug, cookie = self.ready_account()
        self.update("UPDATE tenants SET server_id = ? WHERE slug = ?",
                    ("another-machine-" + slug, slug))
        self.assert_closes_without_destroy(cookie, address, slug)

    def test_a_destroyed_spine_row_is_not_destroyed_again(self):
        address, slug, cookie = self.ready_account()
        self.update("UPDATE tenant_state SET state = 'destroyed' WHERE slug = ?",
                    (slug,))
        self.assert_closes_without_destroy(cookie, address, slug)

    def test_an_unlinked_account_without_a_tenants_row_closes_without_destroy(self):
        address, slug, cookie = self.ready_account()
        self.update("DELETE FROM tenants WHERE slug = ?", (slug,))
        self.assert_closes_without_destroy(cookie, address, slug)

    def test_an_unlinked_account_without_a_spine_row_closes_without_destroy(self):
        address, slug, cookie = self.ready_account()
        self.update("DELETE FROM tenant_state WHERE slug = ?", (slug,))
        self.assert_closes_without_destroy(cookie, address, slug)

    def test_an_owner_account_runs_the_destroy_once(self):
        address, slug, cookie = self.ready_account()
        account_id = self.account_id_for(address)
        before_calls = len(self.destroy_calls())
        status, _headers, body = self.delete_account(cookie, email=address)
        self.assertEqual(status, 200, body[:400])
        self.assertIn("The machine is back in the recycle pool and its address is gone.",
                      body.decode("utf-8"))
        calls = self.destroy_calls()
        self.assertEqual(len(calls), before_calls + 1)
        self.assertEqual(calls[-1]["argv"][0], slug)
        self.assertIsNone(self.account(account_id))


class UnlinkedOwnershipTests(AccountBase):
    """ODL-1113: /account links a machine only while the account owns it.

    The shared `account_owns_machine` predicate decides: the account is ready
    with its own server id, the tenant row names the same machine and has not
    churned, and the tenant_state spine is live with the account role. When it
    is false the page renders ODL-1111's `unlinked` state and prints no
    machine URL, report link or machine reset link.
    """

    UNLINKED_H1 = "<h1>No machine is linked to this account.</h1>"
    UNLINKED_LEDE = ("Your account is still open, and you can change its email"
                     " or delete it.")

    def ready(self):
        address = self.email()
        row = self.seed_account(address, "ready")
        return address, row, self.sign_in(address)

    def update(self, sql: str, params: tuple = ()) -> None:
        connection = self.connect()
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def assert_unlinked(self, cookie: str, slug: str) -> str:
        status, _headers, body = request(self.port, "GET", "/account", cookie=cookie)
        self.assertEqual(status, 200, body[:300])
        text = body.decode("utf-8")
        page = re.sub(r"\s+", " ", text)
        self.assertIn(self.UNLINKED_H1, text)
        self.assertIn(self.UNLINKED_LEDE, page)
        self.assertNotIn("https://%s." % slug, text)
        self.assertNotIn("Open your machine", text)
        self.assertNotIn("Check the report", text)
        self.assertNotIn("Reset the sign-in", text)
        self.assertNotIn("Your machine is ready", text)
        self.assertNotIn(D17, page)
        self.assertNotIn("first-visit/reset", text)
        # ODL-1111 §2: the shared settings block renders under unlinked, with
        # the machine clauses suppressed and one delete note in their place.
        self.assertIn('<h2 id="account-password">Reset your password</h2>', text)
        self.assertIn('href="/forgot"', text)
        self.assertIn("This changes the email on your account.", page)
        self.assertNotIn("Your machine, its sign-in and your backup are unchanged.",
                         page)
        self.assertIn("Deleting the account cannot be undone.", page)
        self.assertNotIn("Your machine keeps running until you delete your account.",
                         page)
        self.assertNotIn("recycle pool", page)
        self.assertIn(app.BACKUP_RETENTION_SENTENCE, page)
        self.assertNotIn("{{", text)
        return text

    def test_the_healthy_ready_account_still_links_its_own_machine(self):
        _address, row, cookie = self.ready()
        slug = row["slug"]
        _headers, text = self.page(cookie)
        self.assertIn("<h1>Your machine is ready.</h1>", text)
        self.assertIn("https://%s.test.odile.fyi/login" % slug, text)
        self.assertIn("Check the report", text)
        self.assertIn("Reset the sign-in", text)
        page = re.sub(r"\s+", " ", text)
        self.assertIn(D17, page)
        self.assertIn("Your machine, its sign-in and your backup are unchanged.",
                      page)
        self.assertIn("Your machine keeps running until you delete your account.",
                      page)
        self.assertNotIn(self.UNLINKED_H1, text)

    def test_each_predicate_failure_renders_unlinked_and_no_link(self):
        cases = (
            ("spine destroyed",
             "UPDATE tenant_state SET state = 'destroyed' WHERE slug = ?"),
            ("tenants server_id NULL",
             "UPDATE tenants SET server_id = NULL WHERE slug = ?"),
            ("tenants another machine",
             "UPDATE tenants SET server_id = 'other-' || slug WHERE slug = ?"),
            ("role demo",
             "UPDATE tenant_state SET role = 'demo' WHERE slug = ?"),
        )
        for name, sql in cases:
            with self.subTest(case=name):
                _address, row, cookie = self.ready()
                self.update(sql, (row["slug"],))
                self.assert_unlinked(cookie, row["slug"])

    def test_the_unlinked_resend_queues_nothing_and_returns_to_account(self):
        _address, row, cookie = self.ready()
        slug = row["slug"]
        self.seed_provisioned_ready(row)
        path = self.queued_ready(slug)
        self.update("UPDATE tenant_state SET state = 'destroyed' WHERE slug = ?",
                    (slug,))
        # A healthy press would restore the ready mail from the facts sidecar;
        # queue nothing means the removed .eml stays absent and no other
        # outbox file moves.
        path.unlink()
        before = sorted(str(p) for p in self.outbox.rglob("*") if p.is_file())
        status, headers, body = self.resend(
            cookie, origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/account")
        self.assertFalse(path.exists(), "the unlinked resend queued the ready email")
        after = sorted(str(p) for p in self.outbox.rglob("*") if p.is_file())
        self.assertEqual(after, before, "the unlinked resend touched the outbox")


class BrandSheetTests(AccountBase):
    """The pairs BRAND.md measures in every brand review, on the served page."""

    def test_the_served_page_carries_the_sheet_selection_pair_and_control_states(self):
        email = self.email()
        self.seed_account(email, "building")
        _headers, text = self.page(self.sign_in(email))
        # ODL-1049: the token block is the one sheet's; the page links it and
        # keeps no `:root` of its own.
        sheet = re.sub(r"\s+", " ", (ROOT / "web" / "odile.css").read_text(
            encoding="utf-8"))
        self.assertIn("<link rel='stylesheet' href='/odile.css'>", text)
        self.assertNotIn(":root{", text)
        self.assertIn("::selection{background:#1c1813;color:#eadfc4}", text)
        # The ink-filled primary needs the inverted pair: the page pair paints
        # nothing on it (the label's own background is --ink). The secondary
        # control paints paper, not ink, so it keeps the page pair — the split
        # web/admin.html carries, measured at 880 px selected (Brand gate
        # round 2, must: the old rule gave the secondary the inverted pair and
        # painted 0 of 5,852 px).
        compact = re.sub(r"\s+", "", (ROOT / "web" / "odile.css").read_text(
            encoding="utf-8"))
        self.assertIn("button::selection,.button::selection,.primary::selection,"
                      ".download::selection{background:var(--paper);"
                      "color:var(--ink)}", compact)
        self.assertIn("button.secondary::selection{background:var(--ink);"
                      "color:var(--paper)}", text)
        self.assertIn("button:not(:disabled):not(.quiet):not(.secondary):hover,"
                      ".button:hover,.primary:hover,.download:hover,"
                      "button:not(:disabled):not(.quiet):not(.secondary):active,"
                      ".button:active{background:var(--ink-hover);"
                      "border-color:var(--ink-hover);color:var(--paper)}",
                      compact)
        # t_fd8b4275: the filled hover/active rule skips the quiet and
        # secondary roles, so a `<button class="quiet">` or
        # `<button class="secondary">` takes its own hover row from the sheet
        # (BRAND.md §Component states) instead of the --ink-hover fill.
        self.assertNotIn("button:not(:disabled):hover,.button:hover", compact)
        self.assertIn("button:not(:disabled):not(.quiet):not(.secondary):hover",
                      compact)
        self.assertIn("button:not(:disabled):not(.quiet):not(.secondary):active",
                      compact)
        self.assertIn(".secondary:hover{background:rgba(28,24,19,.05);"
                      "border-color:var(--ink); color:var(--ink)}", sheet)
        # The password note is the ready state's own line, at the sheet's
        # 16 px note size (ODL-1001 §12).
        self.assertIn(".trial{font-size:16px;line-height:1.6;color:var(--soft);",
                      text)

    def test_prose_wraps_a_legal_long_email_instead_of_widening_the_page(self):
        """A 64-character local part is legal; unbreakable prose widened the
        page by +1253 px at a 390 viewport (ODL-1002 brand round 1). The `p`
        rule carries the same `overflow-wrap` as `h1` and `.record dd`."""
        email = self.email()
        self.seed_account(email, "confirm")
        _headers, account = self.page(self.sign_in(email))
        register = (ROOT / "web" / "register.html").read_text(encoding="utf-8")
        for name, page in (("account", account), ("register", register)):
            self.assertIn(
                "p{margin:0 0 16px;max-width:66ch;overflow-wrap:anywhere}",
                page, name)


class SignOutTests(AccountBase):
    """ODL-1010, from ODL-1009's memo: one POST ends this browser's session.

    Option A only: the route clears `odile_account` at `Path=/` and answers
    303 to /login?signed-out=1. It reads no row and writes no row, so a second
    press changes nothing and a copied cookie is A's named residual — both
    pinned here. The control is the account header's one form, inside the
    page's `<!--signed-in-->` marker, so it renders on all six signed-in
    states and nowhere else.
    """

    CONTROL = ('<form method="post" action="/account/signout">'
               '<button class="secondary" type="submit">Sign out</button></form>')
    NOTE = "You are signed out of this browser."

    def state_account(self, state: str):
        """One account in the state the page reads, and its signed-in cookie."""
        email = self.email()
        if state == "repoint":
            # The page's `repoint` is an unverified row the admin log says was
            # moved here; the schema's state for it is still `unverified`.
            row = self.seed_account(email, "confirm", verified=False)
            with self.connect() as connection:
                connection.execute(
                    "INSERT INTO admin_log (account_id, actor, action,"
                    " previous_email, new_email, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (int(row["id"]), "admin@example.com", app.REPOINT_ACTION,
                     "old@example.com", email, TRIAL_START))
                connection.commit()
        else:
            row = self.seed_account(
                email, state, verified=(state != "confirm"),
                reason="create: HTTP 404: Plan not found."
                if state == "failed" else "")
        return row, self.sign_in(email)

    def test_the_header_carries_one_post_control_on_every_signed_in_state(self):
        for state in ("confirm", "repoint", "building", "ready", "failed"):
            with self.subTest(state=state):
                _row, cookie = self.state_account(state)
                _headers, text = self.page(cookie)
                self.assertEqual(text.count('action="/account/signout"'), 1)
                self.assertIn(self.CONTROL, text)
                self.assertIsNone(
                    re.search(r"<a\b[^>]*>\s*Sign out\s*</a>", text),
                    "the control is a link, not a form button")
        # The signed-in 404 is a signed-in state: the header carries it too.
        mine, cookie = self.state_account("ready")
        other = self.email()
        self.seed_account(other, "ready")
        status, _headers, body = request(
            self.port, "GET", "/account/%s" % self.slug_for(other), cookie=cookie)
        self.assertEqual(status, 404, body[:200])
        text = body.decode("utf-8")
        self.assertEqual(text.count('action="/account/signout"'), 1)
        self.assertIn(self.CONTROL, text)
        # The sign-in seam and its 413 answers carry no control.
        for path in ("/login", "/signin"):
            _status, _headers, body = request(self.port, "GET", path)
            text = body.decode("utf-8")
            self.assertNotIn('action="/account/signout"', text, path)
            _status, _headers, body = request(
                self.port, "POST", path, body="x" * (app.MAX_BODY + 1))
            self.assertEqual(_status, 413, path)
            self.assertNotIn('action="/account/signout"',
                             body.decode("utf-8"), "%s 413" % path)
        # The deleted answer, the three mailed-link answers and the refusal.
        for text in (app.render_deleted(),
                     app.render_change(state="pending"),
                     app.render_change(state="changed"),
                     app.render_change(state="closed"),
                     app.render_refusal(back="/account",
                                        label="Go to your account")):
            self.assertNotIn('action="/account/signout"', text)

    def test_the_signed_out_browser_lands_on_the_sign_in_page_with_the_note(self):
        row, cookie = self.state_account("ready")
        status, headers, body = request(
            self.port, "POST", "/account/signout", body="", cookie=cookie)
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/login?signed-out=1")
        cleared = headers.get("Set-Cookie", "")
        self.assertIn(app.SESSION_COOKIE + "=;", cleared)
        self.assertIn("Path=/", cleared)
        self.assertIn("Max-Age=0", cleared)
        self.assertIn("HttpOnly", cleared)
        self.assertIn("SameSite=Lax", cleared)
        # The browser now holds no cookie: following the redirect lands on the
        # sign-in page with the one sentence.
        status, _headers, body = request(
            self.port, "GET", "/login?signed-out=1")
        self.assertEqual(status, 200, body[:200])
        self.assertIn(self.NOTE, body.decode("utf-8"))
        # The Back-button fact: /account without the cookie is a 303 to /login.
        status, headers, body = request(self.port, "GET", "/account")
        self.assertEqual(status, 303, body[:200])
        self.assertEqual(headers.get("Location"), "/login")

    def test_the_answer_clears_the_cookie_at_the_path_that_set_it(self):
        def path_of(header: str) -> str:
            for part in header.split(";"):
                name, _, value = part.strip().partition("=")
                if name.lower() == "path":
                    return value
            return ""

        set_cookie = app.cookie_header(1, 1, secure=True)
        clear = app._clear_cookie()
        self.assertEqual(path_of(set_cookie), "/")
        self.assertEqual(path_of(clear), "/")
        self.assertEqual(path_of(clear), path_of(set_cookie))
        self.assertNotIn("Path=/account", set_cookie)
        self.assertNotIn("Path=/account", clear)

    def test_a_second_press_from_a_signed_out_browser_changes_nothing(self):
        row, cookie = self.state_account("ready")
        before = dict(self.account(row["id"]))
        before_log = len(self.log_rows())
        first = request(self.port, "POST", "/account/signout", body="",
                        cookie=cookie)
        self.assertEqual(first[0], 303)
        # A signed-out browser sends no cookie; the same 303 and Location.
        status, headers, body = request(
            self.port, "POST", "/account/signout", body="")
        self.assertEqual(status, 303, body[:200])
        self.assertEqual(headers.get("Location"), "/login?signed-out=1")
        self.assertIn(app.SESSION_COOKIE + "=;", headers.get("Set-Cookie", ""))
        after = dict(self.account(row["id"]))
        self.assertEqual(after, before, "the sign-out wrote the account row")
        self.assertEqual(after["session_epoch"], before["session_epoch"])
        self.assertEqual(len(self.log_rows()), before_log,
                         "the sign-out wrote an admin-log row")

    def test_a_cross_site_press_is_refused_and_ends_nothing(self):
        _row, cookie = self.state_account("ready")
        status, _headers, body = request(
            self.port, "POST", "/account/signout", body="", cookie=cookie,
            origin="https://evil.example")
        self.assertEqual(status, 403, body[:300])
        text = body.decode("utf-8")
        self.assertIn("That form came from another site.", text)
        self.assertIn("Nothing was changed.", text)
        self.assertNotIn(app.SESSION_COOKIE + "=;", _headers.get("Set-Cookie", ""))
        # The browser stays signed in.
        status, _headers, body = request(self.port, "GET", "/account",
                                        cookie=cookie)
        self.assertEqual(status, 200, body[:200])

    def test_a_get_cannot_sign_out(self):
        _row, cookie = self.state_account("ready")
        status, _headers, body = request(self.port, "GET", "/account/signout",
                                        cookie=cookie)
        self.assertEqual(status, 405, body[:300])
        self.assertEqual(body, b"method not allowed: POST to sign out\n")
        status, _headers, body = request(self.port, "HEAD", "/account/signout",
                                        cookie=cookie)
        self.assertEqual(status, 405)
        self.assertEqual(body, b"")
        # A link, a prefetch or a crawler ends nothing.
        status, _headers, body = request(self.port, "GET", "/account",
                                        cookie=cookie)
        self.assertEqual(status, 200, body[:200])

    def test_a_copied_cookie_still_opens_the_account_page(self):
        """Option A's named residual: the server never learns of the sign-out."""
        row, cookie = self.state_account("ready")
        before = dict(self.account(row["id"]))
        status, _headers, _body = request(
            self.port, "POST", "/account/signout", body="", cookie=cookie)
        self.assertEqual(status, 303)
        # The saved value, replayed in a second jar, still opens the page.
        status, _headers, body = request(self.port, "GET", "/account",
                                        cookie=cookie)
        self.assertEqual(status, 200, body[:200])
        self.assertIn("Your machine is ready.",
                      body.decode("utf-8"))
        after = dict(self.account(row["id"]))
        self.assertEqual(after["session_epoch"], before["session_epoch"],
                         "this route bumped session_epoch; option A only")

    def test_a_plain_sign_in_page_does_not_say_signed_out(self):
        note = '<p class="note" role="status">%s</p>' % self.NOTE
        for path in ("/login", "/signin"):
            _status, _headers, body = request(self.port, "GET", path)
            self.assertNotIn(self.NOTE, body.decode("utf-8"), path)
        status, _headers, body = request(
            self.port, "GET", "/login?signed-out=1")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn(note, text)
        self.assertLess(text.index("<h1>Open your account.</h1>"),
                        text.index(note))
        self.assertLess(text.index(note), text.index('<p class="lede">'))
        self.assertIn('action="/login"', text)
        _status, _headers, body = request(
            self.port, "GET", "/signin?signed-out=1")
        text = body.decode("utf-8")
        self.assertIn(note, text)
        self.assertIn('action="/signin"', text)
        # A signed-in browser that types the URL itself has not signed out
        # (ODL-1009 round-2 nit-later): the sentence stays true where it lands.
        signed_in_email = self.email()
        self.seed_account(signed_in_email, "ready")
        signed_in = self.sign_in(signed_in_email)
        status, _headers, body = request(
            self.port, "GET", "/login?signed-out=1", cookie=signed_in)
        self.assertEqual(status, 200)
        self.assertNotIn(self.NOTE, body.decode("utf-8"),
                         "a signed-in browser was told its session ended")
        # A failed sign-in stays silent.
        email = self.email()
        self.seed_account(email, "ready")
        status, _headers, body = request(
            self.port, "POST", "/signin",
            form(email=email, password=WRONG_SIGN_IN))
        self.assertEqual(status, 401, body[:200])
        self.assertNotIn(self.NOTE, body.decode("utf-8"))


class NonAsciiCookieTests(AccountBase):
    """ODL-1015: a non-ASCII session cookie is a sign-out, not a dropped line.

    The first-hour walk (`docs/evidence/h1-first-hour-verify.md` §8) caught two
    roads out of `read_session` for one malformed cookie: `body.encode("ascii")`
    raised `UnicodeEncodeError: 'ascii' codec can't encode character '\\xe9' in
    position 3`, and a non-ASCII mac made `hmac.compare_digest` raise
    `TypeError: comparing strings with non-ASCII characters is not supported`.
    Each escaped the handler as a dropped connection and a printed traceback,
    while the docstring already promised None for a forged cookie. Every cookie
    `session_value()` mints is ASCII, so a non-ASCII value can only be
    malformed, and its answer is the one any unsigned request gets.
    """

    #: The walk's shape: four dot-separated parts, `é` where the account id
    #: belongs, so the signed body is `v1.é.0` — the traceback's position 3.
    BODY_MALFORMED = "v1.\u00e9.0.deadbeef"
    #: The other road: an ASCII body with a non-ASCII mac.
    MAC_MALFORMED = "v1.1.0.\u00e9"

    def service_output(self) -> str:
        """What the service wrote to its combined stdout/stderr since last read.

        The traceback is printed by `socketserver` after the connection is
        closed, so give the writer a moment before draining the pipe.
        """
        time.sleep(0.3)
        assert self.proc.stdout is not None
        fd = self.proc.stdout.fileno()
        chunks = []
        while select.select([fd], [], [], 0.2)[0]:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8", "replace")

    def test_a_non_ascii_cookie_answers_the_same_303_and_writes_no_traceback(self):
        status, headers, body = request(
            self.port, "GET", "/account",
            cookie="%s=%s" % (app.SESSION_COOKIE, self.BODY_MALFORMED))
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/login")
        output = self.service_output()
        self.assertNotIn("UnicodeEncodeError", output)
        self.assertNotIn("Traceback", output)

    def test_a_non_ascii_mac_is_the_same_sign_out(self):
        status, headers, body = request(
            self.port, "GET", "/account",
            cookie="%s=%s" % (app.SESSION_COOKIE, self.MAC_MALFORMED))
        self.assertEqual(status, 303, body[:300])
        self.assertEqual(headers.get("Location"), "/login")
        output = self.service_output()
        self.assertNotIn("TypeError", output)
        self.assertNotIn("Traceback", output)

    def test_read_session_returns_none_for_a_non_ascii_cookie(self):
        for value in (self.BODY_MALFORMED, self.MAC_MALFORMED, "\u00e9"):
            with self.subTest(value=value):
                self.assertIsNone(app.read_session(value))


class CertificatePinTests(AccountBase):
    """v3.13: the certificate pin is a row on the account page, from `facts.tls`."""

    DIGEST = "sha256:" + "a" * 64
    AT = 1796745600

    def ready(self):
        email = self.email()
        row = self.seed_account(email, "ready", tenant_ipv4="203.0.113.44")
        return row, self.sign_in(email)

    def record(self, slug: str, **overrides) -> None:
        from odilectl import health
        # The receiver's own schema is the table's definition; opening the
        # store creates it in a database that predates v3.13.
        health.HeartbeatStore.open(self.db).close()
        values = dict(host="%s.test.odile.fyi" % slug, sha256=self.DIGEST,
                      at=self.AT, received_at="2026-12-08T12:00:00Z")
        values.update(overrides)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT OR REPLACE INTO heartbeat_tls"
                " (slug, host, sha256, at, received_at) VALUES (?, ?, ?, ?, ?)",
                (slug, values["host"], values["sha256"], values["at"],
                 values["received_at"]))
            connection.commit()
        finally:
            connection.close()

    def test_the_ready_page_shows_the_reported_digest_and_its_time(self) -> None:
        row, cookie = self.ready()
        self.record(row["slug"])
        _headers, text = self.page(cookie)
        self.assertIn('<dt>Certificate</dt>', text)
        self.assertIn(self.DIGEST, text)
        self.assertIn('<span class="fingerprint">%s</span>' % self.DIGEST, text)
        self.assertIn("The machine reports it at", text)
        self.assertIn("and a renewal changes it.", text)

    def test_a_machine_that_never_reported_says_so(self) -> None:
        _row, cookie = self.ready()
        _headers, text = self.page(cookie)
        self.assertIn("The machine has not reported it yet.", text)
        self.assertNotIn(self.DIGEST, text)

    def test_a_row_naming_another_host_is_not_this_machines_certificate(self) -> None:
        row, cookie = self.ready()
        self.record(row["slug"], host="odl-other.test.odile.fyi")
        _headers, text = self.page(cookie)
        self.assertIn("The machine has not reported it yet.", text)
        self.assertNotIn(self.DIGEST, text)

    def test_the_change_answer_fills_the_tls_slot_and_shows_no_pin(self) -> None:
        # web/account.html is shared with render_change: an unfilled `{{TLS}}`
        # raises there, so the change page must be exercised, not only the row.
        for state in ("pending", "changed", "closed"):
            with self.subTest(state=state):
                text = app.render_change(state=state)
                self.assertNotIn("{{", text)
                self.assertNotIn(self.DIGEST, text)
                self.assertNotIn("Certificate", text)


if __name__ == "__main__":
    unittest.main()
