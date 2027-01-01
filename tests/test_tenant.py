#!/usr/bin/python3
"""Tests for `odilectl tenant adopt` (ODL-1112).

Hermetic: a scratch SQLite file carrying the web schema (`app.migrate`) and the
state spine (`claim.ensure_schema`), a flat config file at mode 0600, and the
CLI driven through `cli.main`. No provider, no DNS, no network.

    /usr/bin/python3 -m unittest tests.test_tenant -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app  # noqa: E402
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_tenant.py`
    import test_suite_isolation  # noqa: E402

from odilectl import claim, cli  # noqa: E402

SLUG = "odl-7f3a2c"
OTHER = "odl-348b2c"
SERVER_ID = "srv-abc12345"
OTHER_SERVER = "srv-def67890"
OLD_EMAIL = "old-owner@example.com"
OWNER = "ops@odile.fyi"
ADMIN = "admin@odile.fyi"
START = "2026-12-01T00:00:00Z"


def explode(_config):
    raise AssertionError("tenant adopt must not build a provider")


class TenantAdoptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-tenant-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.db = self.directory / "waitlist.db"
        self.config = self.directory / "config.yaml"
        self.config.write_text(f"state_db: {self.db}\n", encoding="utf-8")
        self.config.chmod(0o600)
        self._handle = sqlite3.connect(self.db, timeout=10)
        self._handle.row_factory = sqlite3.Row
        self._handle.execute("PRAGMA foreign_keys = ON")
        app.migrate(self._handle)
        claim.ensure_schema(self._handle)
        self._handle.commit()

    def tearDown(self) -> None:
        self._handle.close()

    # ------------------------------------------------------------- fixtures

    def seed_tenant(self, *, slug: str = SLUG, state: str = "first_visit",
                    role: str = "account", email: str = OLD_EMAIL,
                    server_id: str | None = SERVER_ID,
                    tenants_server_id: str | None = SERVER_ID,
                    tenants_state: str = "active") -> None:
        self._handle.execute(
            "INSERT INTO tenant_state (slug, state, role, server_id, hostname,"
            " ipv4, plan_id, detail, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, '203.0.113.10', 113, '{}', ?, ?)",
            (slug, state, role, server_id, slug, START, START),
        )
        self._handle.execute(
            "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
            " server_id, ipv4, release, created_at)"
            " VALUES (?, ?, ?, ?, 'alpha', ?, '203.0.113.10', '2026.11.1', ?)",
            (slug, email, app.throwaway_boot_key(), tenants_state,
             tenants_server_id, START),
        )
        self._handle.commit()

    def seed_account(self, *, slug: str = SLUG, email: str = OLD_EMAIL,
                     server_id: str | None = SERVER_ID) -> int:
        cursor = self._handle.execute(
            "INSERT INTO accounts (slug, email, password_hash, confirm_token_hash,"
            " confirm_expires_at, email_verified_at, trial_started_at,"
            " trial_ends_at, provision_state, server_id, ipv4, created_at)"
            " VALUES (?, ?, 'scrypt$fixture', ?, '2026-12-02T00:00:00Z', ?, ?,"
            " '2026-12-15T00:00:00Z', 'ready', ?, '203.0.113.10', ?)",
            (slug, email, f"confirm-{slug}", START, START, server_id, START),
        )
        self._handle.commit()
        return int(cursor.lastrowid)

    def seed_redeemed_code(self, account_id: int) -> None:
        self._handle.execute(
            "INSERT INTO invitation_codes (code_hash, code_prefix, generated_at,"
            " expires_at, days, created_by, redeemed_by_account_id, redeemed_at,"
            " detail) VALUES ('hash-fixture', 'AB', ?, '2027-01-01T00:00:00Z',"
            " 14, ?, ?, ?, '{}')",
            (START, ADMIN, account_id, START),
        )
        self._handle.commit()

    def run_cli(self, argv, *, env: dict | None = None,
                provider_factory=explode):
        out, err = io.StringIO(), io.StringIO()
        values = {"ODILE_ADMIN_EMAIL": ADMIN,
                  "ODILE_ADMIN_EMAIL_FILE": str(self.directory / "absent-admin")}
        values.update(env or {})
        with mock.patch.dict(os.environ, values, clear=False):
            code = cli.main(
                [*argv, "--config", str(self.config)],
                provider_factory=provider_factory, stdout=out, stderr=err,
            )
        return code, out.getvalue(), err.getvalue()

    def adopt(self, *extra: str, env: dict | None = None):
        return self.run_cli(
            ["tenant", "adopt", SLUG, "--role", "demo", "--owner", OWNER,
             "--reason", "public demo", *extra],
            env=env,
        )

    def rows(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self._handle.execute(sql, params).fetchall()

    def tenant_row(self, slug: str = SLUG) -> sqlite3.Row:
        return self._handle.execute(
            "SELECT * FROM tenant_state WHERE slug = ?", (slug,)).fetchone()

    def web_row(self, slug: str = SLUG) -> sqlite3.Row:
        return self._handle.execute(
            "SELECT * FROM tenants WHERE slug = ?", (slug,)).fetchone()

    def account_row(self, slug: str = SLUG):
        return self._handle.execute(
            "SELECT * FROM accounts WHERE slug = ?", (slug,)).fetchone()

    def log_rows(self) -> list[sqlite3.Row]:
        return self._handle.execute(
            "SELECT * FROM admin_log ORDER BY id").fetchall()

    def events(self) -> list[sqlite3.Row]:
        return self._handle.execute(
            "SELECT * FROM tenant_state_events ORDER BY id").fetchall()

    # --------------------------------------------------------------- tests

    def test_the_dry_run_names_the_slug_role_owner_retired_account_and_machine(self):
        self.seed_tenant()
        account_id = self.seed_account()
        before_tenant = dict(self.tenant_row())
        before_web = dict(self.web_row())

        code, out, err = self.adopt("--dry-run", "--json")

        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["slug"], SLUG)
        self.assertEqual(payload["role"], "demo")
        self.assertEqual(payload["owner"], OWNER)
        self.assertEqual(payload["retired_account"], OLD_EMAIL)
        self.assertEqual(payload["machine"], SERVER_ID)
        action = payload["actions"][0]
        self.assertEqual(action["action"], "tenant.adopt")
        self.assertEqual(action["retired_account"], OLD_EMAIL)
        self.assertEqual(self.log_rows(), [])
        self.assertIsNotNone(self.account_row())
        self.assertEqual(dict(self.tenant_row()), before_tenant)
        self.assertEqual(dict(self.web_row()), before_web)

    def test_apply_retires_the_account_logs_one_line_and_marks_the_tenant_demo(self):
        self.seed_tenant()
        account_id = self.seed_account()
        self.seed_redeemed_code(account_id)
        events_before = len(self.events())

        code, out, err = self.adopt("--apply", "--json")

        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["result"], "adopted")
        self.assertEqual(payload["retired_account"], OLD_EMAIL)
        self.assertEqual(payload["machine"], SERVER_ID)
        self.assertIsNone(self.account_row(), "the prior account survived")
        tenant = self.tenant_row()
        self.assertEqual(tenant["role"], "demo")
        self.assertEqual(tenant["state"], "first_visit",
                         "adopt moved the demo's spine")
        self.assertEqual(tenant["server_id"], SERVER_ID)
        self.assertEqual(len(self.events()), events_before,
                         "adopt wrote a tenant_state_events row")
        self.assertEqual(self.web_row()["email"], OWNER)
        lines = self.log_rows()
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(line["action"], "adopt")
        self.assertEqual(line["actor"], ADMIN)
        self.assertIsNone(line["account_id"],
                         "the log line did not outlive its account")
        self.assertEqual(line["previous_email"], OLD_EMAIL)
        detail = json.loads(line["detail"])
        self.assertEqual(detail, {
            "slug": SLUG, "role": "demo", "owner": OWNER,
            "reason": "public demo", "machine": SERVER_ID,
        })
        code_row = self._handle.execute(
            "SELECT redeemed_by_account_id FROM invitation_codes").fetchone()
        self.assertIsNone(code_row["redeemed_by_account_id"],
                          "invitation_codes did not go NULL in the transaction")

    def test_a_second_apply_prints_same_and_writes_nothing(self):
        self.seed_tenant()
        self.seed_account()
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 0, err)
        tenant_before = dict(self.tenant_row())
        web_before = dict(self.web_row())
        logs_before = len(self.log_rows())

        code, out, err = self.adopt("--apply", "--json")

        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["result"], "same")
        self.assertEqual(payload["retired_account"], None)
        self.assertEqual(dict(self.tenant_row()), tenant_before)
        self.assertEqual(dict(self.web_row()), web_before)
        self.assertEqual(len(self.log_rows()), logs_before)

        code, out, err = self.adopt("--apply")
        self.assertEqual(code, 0, err)
        self.assertIn("same", out.lower())

    def test_a_pending_email_change_is_a_named_refusal_before_any_write(self):
        self.seed_tenant()
        account_id = self.seed_account()
        self._handle.execute(
            "INSERT INTO email_changes (account_id, new_email, old_token_hash,"
            " new_token_hash, expires_at, created_at)"
            " VALUES (?, 'new@example.com', 'old-hash', 'new-hash',"
            " '2026-12-10T00:00:00Z', ?)",
            (account_id, START),
        )
        self._handle.commit()
        before_tenant = dict(self.tenant_row())
        before_web = dict(self.web_row())

        code, out, err = self.adopt("--apply", "--json")

        self.assertEqual(code, 4, out + err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("email_changes", payload["error"])
        self.assertIsNotNone(self.account_row())
        self.assertEqual(self.log_rows(), [])
        self.assertEqual(dict(self.tenant_row()), before_tenant)
        self.assertEqual(dict(self.web_row()), before_web)

    def test_an_absent_tenant_row_refuses_with_exit_four(self):
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 4)
        self.assertIn("no tenant row", json.loads(out)["error"])
        self.assertEqual(self.log_rows(), [])

    def test_a_destroyed_tenant_refuses_with_exit_four(self):
        self.seed_tenant(state="destroyed")
        before = dict(self.tenant_row())
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 4)
        self.assertIn("destroyed", json.loads(out)["error"])
        self.assertEqual(dict(self.tenant_row()), before)

    def test_an_account_naming_another_machine_is_refused(self):
        self.seed_tenant()
        self.seed_account(server_id=OTHER_SERVER)
        before = dict(self.tenant_row())
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 4)
        self.assertIn("not this tenant's owner", json.loads(out)["error"])
        self.assertIsNotNone(self.account_row())
        self.assertEqual(dict(self.tenant_row()), before)

    def test_role_other_than_demo_is_refused(self):
        self.seed_tenant()
        code, out, err = self.run_cli([
            "tenant", "adopt", SLUG, "--role", "account", "--owner", OWNER,
            "--reason", "x", "--apply", "--json"])
        self.assertEqual(code, 4)
        self.assertIn("demo", json.loads(out)["error"])

    def test_owner_outside_odile_fyi_and_owner_in_use_are_refused(self):
        self.seed_tenant()
        self.seed_tenant(slug=OTHER, email="other@example.com",
                         server_id=OTHER_SERVER, tenants_server_id=OTHER_SERVER)
        code, out, err = self.run_cli([
            "tenant", "adopt", SLUG, "--role", "demo", "--owner",
            "someone@example.com", "--reason", "x", "--apply", "--json"])
        self.assertEqual(code, 4)
        self.assertIn("@odile.fyi", json.loads(out)["error"])

        self._handle.execute(
            "UPDATE tenants SET email = ? WHERE slug = ?", (OWNER, OTHER))
        self._handle.commit()
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 4)
        self.assertIn("already names tenant", json.loads(out)["error"])

        self._handle.execute(
            "UPDATE tenants SET email = 'other2@example.com' WHERE slug = ?",
            (OTHER,))
        self._handle.commit()
        self.seed_account(slug=OTHER, email=OWNER, server_id=OTHER_SERVER)
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 4)
        self.assertIn("already names", json.loads(out)["error"])

    def test_no_actor_and_no_configured_admin_refuses_when_an_account_exists(self):
        self.seed_tenant()
        self.seed_account()
        code, out, err = self.adopt(
            "--apply", "--json",
            env={"ODILE_ADMIN_EMAIL": "",
                 "ODILE_ADMIN_EMAIL_FILE": str(self.directory / "no-admin")})
        self.assertEqual(code, 4)
        self.assertIn("admin", json.loads(out)["error"])
        self.assertIsNotNone(self.account_row())

    def test_explicit_actor_names_the_log_line(self):
        self.seed_tenant()
        self.seed_account()
        code, out, err = self.adopt(
            "--apply", "--actor", "operator@odile.fyi",
            env={"ODILE_ADMIN_EMAIL": "",
                 "ODILE_ADMIN_EMAIL_FILE": str(self.directory / "no-admin")})
        self.assertEqual(code, 0, err)
        self.assertEqual(self.log_rows()[0]["actor"], "operator@odile.fyi")

    def test_with_no_account_row_no_log_line_is_written(self):
        self.seed_tenant()
        code, out, err = self.adopt("--apply", "--json")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertIsNone(payload["retired_account"])
        self.assertEqual(self.log_rows(), [])
        self.assertEqual(self.tenant_row()["role"], "demo")
        self.assertEqual(self.web_row()["email"], OWNER)


if __name__ == "__main__":
    unittest.main()
