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


if __name__ == "__main__":
    unittest.main(verbosity=2)
