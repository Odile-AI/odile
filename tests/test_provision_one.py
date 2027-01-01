#!/usr/bin/python3
"""The one-machine provisioner ships a Nano default, never a Plus or a Core.

`scripts/provision_one.py` is the command `docs/runbooks/provision.md` §3 runs
with no `--plan` / `--days` flags, and its argparse defaults are the same pair
`odilectl provision` orders from the config in `docs/runbooks/incidents.md` §5.1
(since ODL-982 that step runs the CLI, not this script). The tier is a Blackbox
Nano (plan 138, the Canada 1 vCPU / 2 GB / 25 GB tier;
`docs/evidence/nano-baseline.md`), and the term is 31 days: Savio's 2026-12-02
direction makes a user instance a monthly order
(`docs/ops/SERVURY-TERM-POLICY.md`, ODL-984). The tier matters because Servury
cannot downgrade a machine: a rebuild placed on a larger plan cannot come back to
a Nano without another rebuild.

Hermetic: the parser, the price arithmetic and `provision()` against a fake
provider. No socket, no database.

    /usr/bin/python3 -m unittest tests.test_provision_one -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "provision_one.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import shutil  # noqa: E402
import sqlite3  # noqa: E402

import app  # noqa: E402
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_provision_one.py`
    import test_suite_isolation  # noqa: E402

from odilectl import claim, offboard, pool, provision, state  # noqa: E402
from odilectl.config import Config  # noqa: E402
from odilectl.core import Context  # noqa: E402
from odilectl.providers.base import CreateSpec, Machine  # noqa: E402
from tests import box_fixture  # noqa: E402
from tests.test_odilectl import (  # noqa: E402
    KEY_TEXT,
    SLUG,
    TEST_KEY,
    RecordedTransport,
    TempConfigMixin,
    machine_row,
    run_cli,
    servers_response,
)

# `?action=account`'s limits.term_discounts, read 2026-11-30 (a superset of the
# 2026-11-24 read in docs/ops/evidence/2026-11-24-servury-nano/README.md §2).
TERM_DISCOUNTS = [
    {"from_days": 90, "percent": 5},
    {"from_days": 180, "percent": 10},
    {"from_days": 365, "percent": 15},
]
BOOT_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFh7hQkST5vRDolO3yqwCARRugZahMdc+WgR69JsoXG t@e"
)
# The same account's limits block, 2026-11-24: the other half of the schedule.
SHORT_TERM_FEE = {"under_days": 31, "percent": 15, "applies_to": ["create", "renew"]}


def load_provision_one():
    spec = importlib.util.spec_from_file_location("provision_one_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


provision_one = load_provision_one()


class DefaultTests(unittest.TestCase):
    """The shipped default: plan 138, 31 days (the monthly policy, ODL-984)."""

    def test_the_module_pins_the_nano_at_the_monthly_term(self) -> None:
        self.assertEqual(provision_one.DEFAULT_PLAN, 138)
        self.assertEqual(provision_one.DEFAULT_DAYS, 31)

    def test_no_flags_is_a_nano_for_a_month(self) -> None:
        args = provision_one.parse_args([])
        self.assertEqual((args.plan, args.days), (138, 31))

    def test_explicit_flags_still_win(self) -> None:
        args = provision_one.parse_args(["--plan", "113", "--days", "31"])
        self.assertEqual((args.plan, args.days), (113, 31))

    def test_the_help_names_the_defaults_the_parser_uses(self) -> None:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            with self.assertRaises(SystemExit) as raised:
                provision_one.parse_args(["--help"])
        self.assertEqual(raised.exception.code, 0)
        help_text = printed.getvalue()
        self.assertIn("default 138", help_text)
        self.assertIn("default 31", help_text)
        self.assertNotIn("default 113", help_text)

    def test_the_help_is_built_from_the_constant_not_a_second_literal(self) -> None:
        """Move `DEFAULT_DAYS` and the help moves with it; a copy would not."""
        with mock.patch.object(provision_one, "DEFAULT_DAYS", 41):
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                with self.assertRaises(SystemExit):
                    provision_one.parse_args(["--help"])
        self.assertIn("default 41", printed.getvalue())
        self.assertNotIn("default 31", printed.getvalue())

    def test_the_term_is_within_the_provider_limits(self) -> None:
        """The account's limits are min 7 / max 365 days; the default sits inside."""
        self.assertGreaterEqual(provision_one.DEFAULT_DAYS, 7)
        self.assertLessEqual(provision_one.DEFAULT_DAYS, 365)


class PriceTests(unittest.TestCase):
    """The vendor's arithmetic, including its term schedule.

    `retail/31*days`, then the term's own adjustment — the highest discount step
    the term reaches (5% at 90 days, 10% at 180, 15% at 365 — one step, not a
    stack), or the account's short-term fee under its threshold — then the
    account's partner discount; every step rounded to the cent. The vendor's own
    402 for plan 138 at 365 days was $47.44
    (`docs/ops/evidence/2026-11-24-servury-nano/README.md` §3), which the old
    linear quote missed by $8.37.
    """

    def test_a_year_takes_the_term_step_before_the_partner_discount(self) -> None:
        self.assertEqual(
            provision_one.price_for(4.99, 365, 5, TERM_DISCOUNTS), Decimal("47.44")
        )

    def test_the_highest_step_reached_applies_once_not_a_stack(self) -> None:
        # The account's list can arrive in any order; 89 days reaches nothing,
        # 90 takes 5%, 180 takes 10%, 364 still 10%, 365 takes 15%.
        shuffled = [TERM_DISCOUNTS[2], TERM_DISCOUNTS[0], TERM_DISCOUNTS[1]]
        self.assertEqual(
            provision_one.price_for(4.99, 89, 5, shuffled), Decimal("13.61")
        )
        self.assertEqual(
            provision_one.price_for(4.99, 90, 5, shuffled), Decimal("13.08")
        )
        self.assertEqual(
            provision_one.price_for(4.99, 180, 5, shuffled), Decimal("24.77")
        )
        self.assertEqual(
            provision_one.price_for(4.99, 364, 5, shuffled), Decimal("50.09")
        )
        self.assertEqual(
            provision_one.price_for(4.99, 365, 5, shuffled), Decimal("47.44")
        )

    def test_a_month_term_reaches_no_step(self) -> None:
        # This is the card's regression pair: 31 days is above the short-term
        # fee and below the first term step, so the price must not move.
        self.assertEqual(
            provision_one.price_for(19.99, 31, 5, TERM_DISCOUNTS), Decimal("18.99")
        )
        self.assertEqual(
            provision_one.price_for(9.99, 31, 5, TERM_DISCOUNTS), Decimal("9.49")
        )

    def test_a_week_term_reaches_no_step(self) -> None:
        # With no fee block from the account, a 7-day term is the same linear
        # quote it always was: this is the card's "keep the 7-day case green".
        self.assertEqual(
            provision_one.price_for(19.99, 7, 5, TERM_DISCOUNTS), Decimal("4.28")
        )

    def test_a_short_term_pays_the_accounts_fee_instead(self) -> None:
        # When the account advertises the fee (it does, measured 2026-11-24),
        # a term under 31 days adds 15% before the partner discount. This is
        # `tools/servury_renew.py`'s measured model, to the cent.
        self.assertEqual(
            provision_one.price_for(19.99, 7, 5, TERM_DISCOUNTS, SHORT_TERM_FEE),
            Decimal("4.93"),
        )
        self.assertEqual(
            provision_one.price_for(9.99, 30, 5, TERM_DISCOUNTS, SHORT_TERM_FEE),
            Decimal("10.56"),
        )
        self.assertEqual(
            provision_one.price_for(9.99, 31, 5, TERM_DISCOUNTS, SHORT_TERM_FEE),
            Decimal("9.49"),
        )

    def test_no_term_list_keeps_the_partner_only_price(self) -> None:
        self.assertEqual(provision_one.price_for(4.99, 365, 5), Decimal("55.81"))


class BalanceGateTests(unittest.TestCase):
    """`provision()` against a fake provider: what it prints and what it admits.

    No socket, no database: the fake answers account, plans and servers, and the
    dry run never reaches the database. The gate is the DoD's second half — a
    balance of exactly the vendor's $47.44 must not refuse the order.
    """

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.key = base / "boot.pub"
        self.key.write_text(BOOT_KEY + "\n", encoding="utf-8")
        self.pin = base / "release.pin"
        self.pin.write_text(
            json.dumps({"provision_release": "2026.11.1"}), encoding="utf-8"
        )
        self.secret = base / "reseller.key"
        self.secret.write_text("test-reseller-key", encoding="utf-8")

    def run_provision(
        self, balance: float, *, days: int = 365, plan_id: int = 138,
        plan_name: str = "Blackbox Nano", retail: float = 4.99,
    ) -> dict:
        plan = {
            "id": plan_id,
            "plan_name": plan_name,
            "location": "Canada",
            "in_stock": True,
            "queue_length": 0,
            "retail_price": retail,
        }
        account = {
            "balance": balance,
            "discount_percent": 5,
            "limits": {
                "term_discounts": TERM_DISCOUNTS,
                "short_term_fee": SHORT_TERM_FEE,
            },
        }
        answers = {
            "account": account,
            "plans": {"plans": [plan]},
            "servers": {"servers": []},
        }

        class FakeServury:
            def __init__(self, api_key, *args, **kwargs):
                pass

            def get(self, action, **kwargs):
                return answers[action]

        args = types.SimpleNamespace(
            slug="odl-9f8e7d",
            # A placeholder domain the leak scan accepts (example.invalid).
            email="fixture@example.invalid",
            key=str(self.key),
            pin=str(self.pin),
            secret_file=str(self.secret),
            plan=plan_id,
            days=days,
            apply=False,
            preorder=False,
            db=str(Path(self.key).parent / "never-written.db"),
        )
        with mock.patch.object(provision_one, "Servury", FakeServury):
            with contextlib.redirect_stdout(io.StringIO()):
                return provision_one.provision(args, provision_one.Log(echo=False))

    def test_the_dry_run_prints_the_vendors_year_price(self) -> None:
        summary = self.run_provision(100.0)
        plan_step = next(s for s in summary["steps"] if s["step"] == "plan")
        self.assertIn("price=47.44 USD for 365 days", plan_step["detail"])
        self.assertEqual(summary["price"], "47.44")
        self.assertEqual(summary["balance_after"], "52.56")

    def test_a_balance_of_the_vendors_price_is_admitted(self) -> None:
        summary = self.run_provision(47.44)
        self.assertEqual(summary["price"], "47.44")
        self.assertEqual(summary["balance_after"], "0.00")

    def test_a_short_term_order_quotes_the_fee_the_account_charges(self) -> None:
        # The 7-day path goes through the same caller: provision() must hand the
        # account's fee block to price_for, or a short order is under-quoted.
        summary = self.run_provision(
            100.0, days=7, plan_id=113, plan_name="Blackbox Plus", retail=19.99
        )
        plan_step = next(s for s in summary["steps"] if s["step"] == "plan")
        self.assertIn("price=4.93 USD for 7 days", plan_step["detail"])

    def test_a_cent_short_is_refused_at_the_vendors_price(self) -> None:
        with self.assertRaises(provision_one.Failure) as raised:
            self.run_provision(47.43)
        self.assertEqual(raised.exception.code, 3)
        self.assertIn("47.43 USD is below the 47.44 USD order", str(raised.exception))


class TransferOwnershipTests(TempConfigMixin):
    """ODL-1112: a machine transfer retires or refuses the prior tenant.

    The prior tenant A holds the machine `S`; tenant T records `S`. A destroyed
    prior row (the zombie marker) is released in the record transaction; a live
    or operator-owned prior row refuses after the one provider list with zero
    writes; a prior `tenants` row alone has its machine columns cleared.
    """

    T = "odl-2b2b2b"
    S = "srv-prior001"

    def setUp(self) -> None:
        super().setUp()
        box_fixture.patchers(self)
        self.config_path = self.make_config()
        self.db = Path(self.config_path).parent / "waitlist.db"
        con = sqlite3.connect(self.db, timeout=5.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        app.migrate(con)
        claim.ensure_schema(con)
        pool.ensure(con)
        con.commit()
        con.close()

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db, timeout=5.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def seed_prior(self, *, state_name: str = "ready", role: str = "account",
                   web_row: bool = True, web_only: bool = False) -> None:
        con = self.connect()
        try:
            if not web_only:
                con.execute(
                    "INSERT INTO tenant_state (slug, state, role, server_id,"
                    " hostname, ipv4, detail, created_at, updated_at)"
                    " VALUES ('odl-prior1', ?, ?, ?, 'odl-prior1', '203.0.113.7',"
                    " '{}', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
                    (state_name, role, self.S),
                )
            if web_row:
                con.execute(
                    "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                    " server_id, ipv4, release, created_at)"
                    " VALUES ('odl-prior1', 'prior@example.com', ?, 'active',"
                    " 'alpha', ?, '203.0.113.7', '2026.11.1',"
                    " '2026-12-01T00:00:00Z')",
                    (app.throwaway_boot_key(), self.S),
                )
            con.commit()
        finally:
            con.close()

    def seed_tenant_t(self) -> None:
        con = self.connect()
        try:
            con.execute(
                "INSERT INTO tenant_state (slug, state, role, detail, created_at,"
                " updated_at) VALUES (?, 'invited', 'account', '{}', ?, ?)",
                (self.T, "2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z"),
            )
            con.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                " release, created_at) VALUES (?, 't@example.com', ?, 'invited',"
                " 'alpha', '2026.11.1', '2026-12-01T00:00:00Z')",
                (self.T, app.throwaway_boot_key()),
            )
            con.commit()
        finally:
            con.close()

    def snapshot(self):
        con = self.connect()
        try:
            return {
                "tenant_state": [dict(r) for r in con.execute(
                    "SELECT * FROM tenant_state ORDER BY slug")],
                "tenants": [dict(r) for r in con.execute(
                    "SELECT * FROM tenants ORDER BY slug")],
                "events": [dict(r) for r in con.execute(
                    "SELECT * FROM tenant_state_events ORDER BY id")],
            }
        finally:
            con.close()

    def spec_and_machine(self):
        config = Config.load(self.config_path)
        ctx = Context(config=config)
        spec = CreateSpec(hostname=self.T, plan_id=113, ssh_key=KEY_TEXT, days=31)
        machine = Machine(
            server_id=self.S, hostname=self.T, state="active",
            ipv4="203.0.113.7", plan_id=113, expires_at=1_792_000_000,
            raw_status="active",
        )
        return ctx, spec, machine

    def test_a_destroyed_prior_tenant_holding_the_machine_is_released_in_one_commit(self):
        self.seed_prior(state_name="ready")
        con = self.connect()
        try:
            con.execute("UPDATE tenant_state SET state = 'destroyed' WHERE slug = 'odl-prior1'")
            con.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
                " state, reserved_by, reserved_at, reserved_until, failures, detail)"
                " VALUES (?, '203.0.113.7', 'odl-prior1', '2026-12-01T00:00:00Z',"
                " 'available', NULL, NULL, NULL, 0, '{}')", (self.S,))
            con.commit()
        finally:
            con.close()
        self.seed_tenant_t()
        ctx, spec, machine = self.spec_and_machine()

        opened = sqlite3.connect(self.db, timeout=5.0)
        opened.row_factory = sqlite3.Row
        opened.execute("PRAGMA foreign_keys = ON")
        store = state.StateStore(opened)
        statements: list[str] = []
        opened.set_trace_callback(statements.append)
        with mock.patch.object(provision.StateStore, "open", return_value=store):
            record = provision._record_machine(ctx, spec, machine, "2026.11.1")
        commits = [line for line in statements if line.strip().upper() == "COMMIT"]

        self.assertEqual(len(commits), 1, statements)
        self.assertEqual(record["tenant_state"], "first_boot")
        con = self.connect()
        try:
            prior = con.execute(
                "SELECT * FROM tenant_state WHERE slug = 'odl-prior1'").fetchone()
            self.assertEqual(prior["state"], "destroyed")
            for name in state.MACHINE_FIELDS:
                self.assertIsNone(prior[name], name)
            detail = json.loads(prior["detail"])
            self.assertEqual(detail["released"]["server_id"], self.S)
            prior_web = con.execute(
                "SELECT server_id, ipv4 FROM tenants WHERE slug = 'odl-prior1'").fetchone()
            self.assertIsNone(prior_web["server_id"])
            self.assertIsNone(prior_web["ipv4"])
            pool_row = con.execute(
                "SELECT 1 FROM machine_pool WHERE server_id = ?", (self.S,)).fetchone()
            self.assertIsNone(pool_row)
            t_row = con.execute(
                "SELECT server_id, state, release FROM tenant_state WHERE slug = ?",
                (self.T,)).fetchone()
            self.assertEqual(t_row["server_id"], self.S)
            self.assertEqual(t_row["state"], "first_boot")
            self.assertEqual(t_row["release"], "2026.11.1")
            t_web = con.execute(
                "SELECT server_id FROM tenants WHERE slug = ?", (self.T,)).fetchone()
            self.assertEqual(t_web["server_id"], self.S)
        finally:
            con.close()

    def _refusal(self, *, role: str) -> tuple[int, str, list[dict], dict]:
        self.seed_prior(state_name="ready", role=role)
        self.seed_tenant_t()
        transport = RecordedTransport({
            ("GET", "servers"): [(200, servers_response(
                machine_row(id=self.S, hostname=self.T)))],
        })
        before = self.snapshot()
        from odilectl.providers.servury import ServuryProvider

        code, out, err = run_cli(
            ["provision", self.T, "--key", str(self.key_file()),
             "--pin", str(self.pin_file()), "--interval", "0", "--apply", "--json"],
            self.config_path,
            provider_factory=lambda _config: ServuryProvider(TEST_KEY, transport=transport),
        )
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        self.assertEqual(self.snapshot(), before, "a refusal wrote to the database")
        return code, out, err, before

    def test_a_live_prior_tenant_refuses_after_the_list_with_zero_writes(self):
        code, out, err, _before = self._refusal(role="account")
        self.assertEqual(code, 4, out + err)
        messages = out + err
        self.assertIn("odl-prior1", messages)
        self.assertIn("ready", messages)
        self.assertIn("odilectl destroy", messages)
        self.assertIn("odilectl release", messages)

    def test_an_operator_owned_prior_tenant_refuses_with_zero_writes(self):
        code, out, err, _before = self._refusal(role="demo")
        self.assertEqual(code, 4, out + err)
        messages = out + err
        self.assertIn("operator-owned", messages)
        self.assertIn("demo", messages)

    def test_a_demo_tenant_provisions_its_own_machine_without_a_refusal(self):
        """`odilectl provision <demo slug>` stays allowed for the demo's own box."""
        con = self.connect()
        try:
            con.execute(
                "INSERT INTO tenant_state (slug, state, role, server_id, hostname,"
                " ipv4, release, detail, created_at, updated_at)"
                " VALUES (?, 'ready', 'demo', ?, ?, '203.0.113.7', '2026.11.1',"
                " '{}', ?, ?)",
                (self.T, self.S, self.T, "2026-12-01T00:00:00Z",
                 "2026-12-01T00:00:00Z"),
            )
            con.execute(
                "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                " server_id, ipv4, release, created_at)"
                " VALUES (?, 'demo@example.com', ?, 'active', 'alpha', ?,"
                " '203.0.113.7', '2026.11.1', '2026-12-01T00:00:00Z')",
                (self.T, app.throwaway_boot_key(), self.S),
            )
            con.commit()
        finally:
            con.close()
        from odilectl.providers.servury import ServuryProvider

        transport = RecordedTransport({
            ("GET", "servers"): [(200, servers_response(
                machine_row(id=self.S, hostname=self.T)))],
        })
        code, out, err = run_cli(
            ["provision", self.T, "--key", str(self.key_file()),
             "--pin", str(self.pin_file()), "--interval", "0", "--apply", "--json"],
            self.config_path,
            provider_factory=lambda _config: ServuryProvider(TEST_KEY, transport=transport),
        )
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        self.assertEqual(payload["machine"]["server_id"], self.S)
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        con = self.connect()
        try:
            row = con.execute(
                "SELECT role, server_id FROM tenant_state WHERE slug = ?",
                (self.T,)).fetchone()
            self.assertEqual((row["role"], row["server_id"]), ("demo", self.S))
        finally:
            con.close()

    def test_a_prior_tenants_row_alone_has_its_machine_columns_cleared(self):
        self.seed_prior(web_only=True)
        self.seed_tenant_t()
        ctx, spec, machine = self.spec_and_machine()
        record = provision._record_machine(ctx, spec, machine, "2026.11.1")
        self.assertEqual(record["recorded"], True)
        con = self.connect()
        try:
            prior_web = con.execute(
                "SELECT server_id, ipv4 FROM tenants WHERE slug = 'odl-prior1'").fetchone()
            self.assertIsNone(prior_web["server_id"])
            self.assertIsNone(prior_web["ipv4"])
            t_row = con.execute(
                "SELECT server_id FROM tenant_state WHERE slug = ?", (self.T,)).fetchone()
            self.assertEqual(t_row["server_id"], self.S)
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
