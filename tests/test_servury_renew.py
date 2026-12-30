"""The renewal tool buys the right term for the box's class and refuses to guess.

The failure this pins is a silent one: the panel's auto-renew charges list price
($9.03 for 7 days on HQ, measured 19 November), so a box left on it pays 5% more
every term. The tool must renew only inside its class window, only when the
balance covers it, never above the per-charge cap, and never on a box whose
auto-renew is still on (that would stack days and pull cash forward).

The terms are the policy (Savio, 2026-12-02): a user instance is bought 31 days
inside a 7-day window; HQ buys 7 days inside a 5-day window. The class is the
key label — `dev` is a user instance, `host` is HQ — because no config key names
one. Run-off is a role: only a box named in `deploy/servury/run-off.txt` is
retired, so the public demo and a tenant machine on a Core keep their days.

The price it guards is the vendor's, measured 2026-11-24: a term under 31 days
carries a 15% short-term fee, terms of 90/180/365 days take 5/10/15% off, and
the account's partner discount applies last. The old linear quote under-read a
7-day renewal by 15%, so the balance and cap checks admitted a charge they were
meant to refuse.
"""

from __future__ import annotations

import contextlib
import datetime
import io
import json
import pathlib
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import servury_renew as renew  # noqa: E402

# The provider's plans on the two accounts and their monthly rates, measured
# 2026-12-02. The test fakes the API with these so a price is never invented.
RATES = {138: 4.99, 108: 9.99, 113: 19.99, 114: 39.99}
PLAN_NAMES = {138: "Blackbox Nano", 108: "Blackbox Core",
              113: "Blackbox Plus", 114: "Blackbox Max"}
# The demo's tenancy id and the provider's spelling of it (the hyphen dropped),
# read from their one owner: the leak scan forbids the live slug everywhere but
# `status/status.py`, so this fixture must not name it either.
DEMO_SLUG = next(iter(renew.DEMO_SLUGS))
DEMO_HOSTNAME = DEMO_SLUG.replace("-", "")


class PriceTests(unittest.TestCase):
    """The vendor's order of operations, as measured on 2026-11-24.

    `retail = rate/31 * days` rounded to the cent; a 15% fee under 31 days, or
    the highest term discount reached (5% at 90 days, 10% at 180, 15% at 365);
    then the partner discount, rounded again. Rounding happens at every step.
    """

    def test_a_short_term_carries_the_fee_before_the_partner_discount(self) -> None:
        # The dev box's real 7-day renewal charged $2.47 (invoice 4330d310);
        # the linear model quoted $2.15.
        self.assertEqual(renew.term_price(9.99, 7, 5), Decimal("2.47"))

    def test_a_month_term_has_neither_fee_nor_discount(self) -> None:
        self.assertEqual(renew.term_price(9.99, 31, 5), Decimal("9.49"))

    def test_the_two_month_prices_the_policy_names(self) -> None:
        # The terms the classes buy: a Nano month is under the $10 cap, a Core
        # month is too, and a Plus month is not — that one must alert.
        self.assertEqual(renew.term_price(4.99, 31, 5), Decimal("4.74"))
        self.assertEqual(renew.term_price(9.99, 31, 5), Decimal("9.49"))
        self.assertEqual(renew.term_price(19.99, 31, 5), Decimal("18.99"))

    def test_a_year_term_takes_the_discount_before_the_partner_discount(self) -> None:
        # Both are the API's own quotes on 2026-11-24, refused on balance so
        # nothing was charged: the dev box's 365-day and HQ's.
        self.assertEqual(renew.term_price(9.99, 365, 5), Decimal("94.98"))
        self.assertEqual(renew.term_price(39.99, 365, 5), Decimal("380.21"))

    def test_the_short_term_fee_runs_to_thirty_days_and_stops_at_thirty_one(self) -> None:
        # The boundary is a cliff, not a taper: 30 days still pays the 15% fee,
        # 31 does not. Without the 30-day side a fee test one day short of the
        # vendor's threshold would stay green.
        self.assertEqual(renew.term_price(9.99, 30, 5), Decimal("10.56"))
        self.assertEqual(renew.term_price(9.99, 31, 5), Decimal("9.49"))

    def test_the_highest_term_discount_reached_applies(self) -> None:
        # One discount, not a stack: nothing at 89 days, 5% from 90, 10% from
        # 180, 15% from 365.
        self.assertEqual(renew.term_price(9.99, 89, 5), Decimal("27.25"))
        self.assertEqual(renew.term_price(9.99, 90, 5), Decimal("26.17"))
        self.assertEqual(renew.term_price(9.99, 179, 5), Decimal("52.06"))
        self.assertEqual(renew.term_price(9.99, 180, 5), Decimal("49.60"))
        self.assertEqual(renew.term_price(9.99, 364, 5), Decimal("100.29"))
        self.assertEqual(renew.term_price(9.99, 365, 5), Decimal("94.98"))

    def test_no_partner_discount_leaves_the_vendor_price(self) -> None:
        self.assertEqual(renew.term_price(9.99, 7, 0), Decimal("2.60"))
        self.assertEqual(renew.term_price(39.99, 7, 0), Decimal("10.38"))
        self.assertEqual(renew.term_price(9.99, 31, 0), Decimal("9.99"))

    def test_days_left_is_signed_and_exact(self) -> None:
        at = renew.now()
        self.assertAlmostEqual(renew.days_left(at.timestamp() + 3 * renew.DAY, at), 3.0, places=3)
        self.assertAlmostEqual(renew.days_left(at.timestamp() - renew.DAY, at), -1.0, places=3)


class RunTests(unittest.TestCase):
    """main() against a fake API, with every file it writes kept in a temp dir."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        base = pathlib.Path(self.dir.name)
        self.dev_key = base / "key"
        self.dev_key.write_text("k" * 64 + "\n", encoding="utf-8")
        self.host_key = base / "host-key"
        self.host_key.write_text("h" * 64 + "\n", encoding="utf-8")
        self.audit, self.status, self.lock = base / "renew.log", base / "renew.json", base / "renew.lock"
        for name, value in (("AUDIT", self.audit), ("STATUS", self.status), ("LOCK", self.lock)):
            patcher = mock.patch.object(renew, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # The tenant DB the tool reads: only the columns it maps, shaped as app.py
        # writes them (accounts.server_id and accounts.trial_ends_at beside the
        # provision state and slug that tenant_state can override).
        self.trial_db = base / "trial.db"
        with sqlite3.connect(self.trial_db) as db:
            db.execute("CREATE TABLE accounts (server_id TEXT, trial_ends_at TEXT NOT NULL,"
                       " provision_state TEXT NOT NULL DEFAULT 'ready', slug TEXT)")
        # No default source: a test opts in to the account DB with trial_flag, or
        # patches TRIAL_DBS, so the host's real databases never leak in.
        patcher = mock.patch.object(renew, "TRIAL_DBS", ())
        patcher.start()
        self.addCleanup(patcher.stop)
        # The active-use list: by default the machines this fixture builds are
        # named, so the tests that predate the gate still reach price and
        # renewal; a test exercising the gate writes its own text.
        self.in_use = base / "in-use.txt"
        self.in_use.write_text("# no pinned ids\n", encoding="utf-8")
        # The run-off list: empty unless a test writes one, so no test depends on
        # the committed file's contents.
        self.run_off = base / "run-off.txt"
        self.run_off.write_text("# no pinned ids\n", encoding="utf-8")

    def key_file(self, label: str) -> pathlib.Path:
        return self.host_key if label == "host" else self.dev_key

    def add_account(self, server_id: str, trial_ends_at: str, *, state: str = "ready",
                    slug: str = "odl-x") -> None:
        with sqlite3.connect(self.trial_db) as db:
            db.execute("INSERT INTO accounts (server_id, trial_ends_at, provision_state, slug)"
                       " VALUES (?, ?, ?, ?)", (server_id, trial_ends_at, state, slug))

    def destroy_account(self, slug: str) -> None:
        with sqlite3.connect(self.trial_db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS tenant_state (slug TEXT PRIMARY KEY, state TEXT)")
            db.execute("INSERT OR REPLACE INTO tenant_state (slug, state)"
                       " VALUES (?, 'destroyed')", (slug,))

    def stamp(self, at: datetime.datetime, days: float) -> str:
        return (at + datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def run_tool(self, server, *, label="dev", plan_id=138, balance=10.0, auto_renew=False,
                 days_left=3, apply=True, extra: list[str] | None = None,
                 at: datetime.datetime | None = None, trial_flag: bool = False,
                 others: list[dict] | None = None, run_off_text: str | None = None,
                 run_off_file: pathlib.Path | None = None,
                 in_use_text: str | None = None,
                 in_use_file: pathlib.Path | None = None,
                 hostname: str | None = None) -> tuple[int, str, list[tuple]]:
        calls: list[tuple] = []
        at = at or renew.now()
        expires = int(at.timestamp() + days_left * renew.DAY)
        if run_off_text is not None:
            self.run_off.write_text(run_off_text, encoding="utf-8")
        machines = [{"id": server, "plan_id": plan_id,
                     "hostname": hostname or (server if not server.startswith("a") else "h")},
                    *(others or [])]
        if in_use_text is not None:
            self.in_use.write_text(in_use_text, encoding="utf-8")
        elif in_use_file is None:
            self.in_use.write_text(
                "# in active use\n" + "".join(f"{m['id']}\n" for m in machines),
                encoding="utf-8")

        def plan_of(server_id: str) -> int:
            for machine in machines:
                if machine["id"] == server_id:
                    return int(machine["plan_id"])
            raise AssertionError(server_id)

        def brief(server_id: str) -> dict:
            machine = next(m for m in machines if m["id"] == server_id)
            plan = int(machine["plan_id"])
            return {"id": server_id, "hostname": machine.get("hostname") or "h",
                    "expiration_date": expires, "plan_id": plan,
                    "plan": PLAN_NAMES.get(plan, f"plan {plan}")}

        def fake_call(action, key, *, params=None, server_id=None, timeout=40.0):
            calls.append((action, server_id, params))
            if action == "account":
                return {"balance": balance, "discount_percent": 5}
            if action == "servers":
                return {"servers": [brief(m["id"]) for m in machines]}
            if action == "server":
                assert server_id is not None
                rate = RATES[plan_of(server_id)]
                return {"server": {**brief(server_id), "rate_monthly": rate,
                                   "auto_renew": auto_renew}}
            if action == "renew":
                assert server_id is not None and params is not None
                days = params["days"]
                charged = renew.term_price(RATES[plan_of(server_id)], days, 5)
                return {"amount_charged": str(charged),
                        "new_expiration": expires + days * renew.DAY}
            raise AssertionError(action)

        argv = ["--key-file", f"{label}={self.key_file(label)}"] \
            + (["--trial-db", str(self.trial_db)] if trial_flag else []) \
            + ["--run-off-file", str(run_off_file or self.run_off)] \
            + ["--in-use-file", str(in_use_file or self.in_use)] \
            + (["--apply"] if apply else []) + (extra or [])
        out = io.StringIO()
        with mock.patch.object(renew, "call", fake_call), \
                mock.patch.object(renew, "now", lambda: at), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = renew.main(argv)
        return code, out.getvalue(), calls

    def action(self) -> dict:
        return json.loads(self.status.read_text(encoding="utf-8"))["actions"][0]

    # The class decides the term. A user instance buys a 31-day month; HQ buys
    # 7 days because a Max month is $37.99, over the $10 cap.

    def test_a_user_instance_is_renewed_for_thirty_one_days_at_4_74(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", plan_id=138)
        self.assertEqual(code, 0)
        self.assertIn("renewed a1b2c3d4 31d $4.74", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    def test_a_live_account_on_a_core_is_renewed_thirty_one_days_at_9_49(self) -> None:
        # The old plan rule retired every Core; this one is a live tenant's
        # machine, so it buys a month like any other user instance.
        at = renew.now()
        self.add_account("0badc0de", self.stamp(at, 30), slug="odl-core01")
        code, out, calls = self.run_tool("0badc0de", plan_id=108, at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertIn("renewed 0badc0de 31d $9.49", out)
        self.assertIn(("renew", "0badc0de", {"days": 31}), calls)
        self.assertEqual(self.action()["class"], "user")

    def test_hq_is_renewed_for_seven_days(self) -> None:
        code, out, calls = self.run_tool("aa11bb22", label="host", plan_id=114, days_left=2)
        self.assertEqual(code, 0)
        self.assertIn("renewed aa11bb22 7d $9.86", out)
        self.assertIn(("renew", "aa11bb22", {"days": 7}), calls)
        status = json.loads(self.status.read_text(encoding="utf-8"))
        self.assertEqual(status["accounts"][0]["class"], "hq")
        self.assertEqual(status["accounts"][0]["term"], 7)
        self.assertEqual(status["accounts"][0]["window"], 5)

    def test_the_plan_reports_each_box_class_term_and_price(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", apply=False)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        status = json.loads(self.status.read_text(encoding="utf-8"))
        self.assertEqual(status["accounts"][0]["class"], "user")
        self.assertEqual(status["accounts"][0]["term"], 31)
        self.assertEqual(status["accounts"][0]["window"], 7)
        row = status["actions"][0]
        self.assertEqual((row["class"], row["term"], row["price"]), ("user", 31, 4.74))
        self.assertIn("a1b2c3d4 user instance 31d $4.74 — dry run", out)

    def test_a_user_instance_six_days_out_is_inside_the_seven_day_window(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", days_left=6)
        self.assertEqual(code, 0)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    def test_a_user_instance_outside_the_window_is_priced_but_left_alone(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", days_left=8, apply=False)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        row = self.action()
        self.assertEqual((row["class"], row["term"], row["price"]), ("user", 31, 4.74))
        self.assertEqual(row["skipped"], "outside window")

    def test_hq_six_days_out_is_outside_its_five_day_window(self) -> None:
        # HQ's term is 7 days: a 7-day window would renew it on every daily run,
        # so its window is 5 and a box with six days left waits.
        code, out, calls = self.run_tool("aa11bb22", label="host", plan_id=114, days_left=6)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        row = self.action()
        self.assertEqual((row["class"], row["term"], row["window"]), ("hq", 7, 5))
        self.assertEqual(row["skipped"], "outside window")

    def test_a_larger_tier_over_the_cap_alerts_with_the_server_and_amount(self) -> None:
        # A Plus month is $18.99: over the $10 cap, so it is an alert naming the
        # box and the amount, never a silent skip.
        code, out, calls = self.run_tool("a1b2c3d4", plan_id=113)
        self.assertEqual(code, 3)
        self.assertIn("ALERT a1b2c3d4: $18.99 for 31d exceeds --max-charge $10.00", out)
        self.assertNotIn("renew", [c[0] for c in calls])
        self.assertEqual(self.action()["skipped"], "$18.99 above the $10.00 cap")

    def test_days_override_replaces_every_class_term(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--days", "7"])
        self.assertEqual(code, 0)
        self.assertIn(("renew", "a1b2c3d4", {"days": 7}), calls)

    def test_an_unknown_key_label_is_a_user_instance_and_is_named(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", label="experiment")
        self.assertEqual(code, 0)
        self.assertIn("experiment: no class for this key label", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    # The account row is the entitlement. A row that exists and is not destroyed
    # keeps renewing, however long past `trial_ends_at`; a server the table does
    # not name, or one whose row is destroyed, is skipped and recorded. The demo
    # is the one machine with no row, and it renews anyway.

    def test_the_demo_is_renewed_with_no_account_row(self) -> None:
        at = renew.now()
        self.add_account("998405b2", self.stamp(at, 30))  # the table names another machine
        code, out, calls = self.run_tool("deadbeef", hostname=DEMO_HOSTNAME, plan_id=108,
                                         at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertIn(("renew", "deadbeef", {"days": 31}), calls)
        self.assertNotIn("NO_ACCOUNT", self.audit.read_text(encoding="utf-8"))
        row = self.action()
        self.assertTrue(row["demo"])
        self.assertEqual((row["class"], row["term"], row["price"]), ("user", 31, 9.49))

    def test_the_demo_matches_its_tenancy_id_despite_the_hyphen(self) -> None:
        at = renew.now()
        self.add_account("998405b2", self.stamp(at, 30))
        code, out, calls = self.run_tool("deadbeef", hostname=DEMO_SLUG, plan_id=108,
                                         at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertIn(("renew", "deadbeef", {"days": 31}), calls)
        self.assertTrue(self.action()["demo"])

    def test_an_account_eight_days_past_its_trial_still_renews(self) -> None:
        at = renew.now()
        self.add_account("a1b2c3d4", self.stamp(at, -8))
        code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)
        self.assertIn("renewed a1b2c3d4 31d $4.74", out)
        self.assertNotIn("TRIAL_ENDED", self.audit.read_text(encoding="utf-8"))
        self.assertNotIn("skipped", self.action())

    def test_a_server_with_no_account_row_is_skipped_and_recorded(self) -> None:
        at = renew.now()
        self.add_account("998405b2", self.stamp(at, 30))  # the table names another machine
        code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        row = self.action()
        self.assertEqual(row["skipped"], "no_account")
        self.assertEqual((row["class"], row["term"], row["price"]), ("user", 31, 4.74))
        self.assertIn("NO_ACCOUNT key=dev server=a1b2c3d4",
                      self.audit.read_text(encoding="utf-8"))

    def test_a_destroyed_account_is_skipped(self) -> None:
        at = renew.now()
        self.add_account("a1b2c3d4", self.stamp(at, 30), slug="odl-ab")
        self.destroy_account("odl-ab")
        code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=True)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        self.assertEqual(self.action()["skipped"], "destroyed")
        self.assertIn("ACCOUNT_DESTROYED key=dev server=a1b2c3d4",
                      self.audit.read_text(encoding="utf-8"))

    def test_the_served_databases_are_the_default_source(self) -> None:
        at = renew.now()
        self.add_account("998405b2", self.stamp(at, 30))  # another machine, so the table exists
        with mock.patch.object(renew, "TRIAL_DBS", (self.trial_db,)):
            code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=False)
        self.assertEqual(code, 0)
        self.assertEqual(self.action()["skipped"], "no_account")
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_a_database_without_an_accounts_table_is_a_note_not_an_alert(self) -> None:
        empty = pathlib.Path(self.dir.name) / "no-accounts.db"
        with sqlite3.connect(empty):
            pass
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--trial-db", str(empty)])
        self.assertEqual(code, 0)
        self.assertIn("no such table: accounts", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    def test_a_missing_database_is_a_note(self) -> None:
        absent = pathlib.Path(self.dir.name) / "absent.db"
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--trial-db", str(absent)])
        self.assertEqual(code, 0)
        self.assertIn(f"trial db {absent}: absent", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    def test_an_unreadable_trial_stamp_is_renewable_and_recorded_raw(self) -> None:
        self.add_account("a1b2c3d4", "6 December 2026")
        code, out, calls = self.run_tool("a1b2c3d4", trial_flag=True)
        self.assertEqual(code, 0)
        self.assertNotIn("unreadable", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)
        self.assertEqual(self.action()["trial_ends_at"], "6 December 2026")

    # auto-renew, the cap and the balance.

    def test_auto_renew_is_skipped_and_named(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", auto_renew=True, days_left=1)
        self.assertEqual(code, 0)
        self.assertIn("auto-renews in", out)
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_a_short_balance_alerts_instead_of_charging(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", balance=2.0)
        self.assertEqual(code, 3)
        self.assertIn("ALERT dev: balance $2.0 < $4.74", out)
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_the_balance_check_sees_the_price(self) -> None:
        # $4.73 is one cent short of the real $4.74 month.
        code, out, calls = self.run_tool("a1b2c3d4", balance=4.73)
        self.assertEqual(code, 3)
        self.assertIn("balance $4.73 < $4.74", out)
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_a_charge_over_an_explicit_cap_alerts_instead_of_charging(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--max-charge", "4.00"])
        self.assertEqual(code, 3)
        self.assertIn("$4.74 for 31d exceeds --max-charge $4.00", out)
        self.assertNotIn("renew", [c[0] for c in calls])

    # The dry run and its status document.

    def test_a_dry_run_charges_nothing_and_prices_the_plan(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", apply=False)
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        self.assertIn("a1b2c3d4 user instance 31d $4.74 — dry run", out)
        self.assertEqual(self.action()["skipped"], "dry run")

    def test_the_named_dry_run_flag_is_accepted_and_charges_nothing(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", apply=False, extra=["--dry-run"])
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_apply_and_dry_run_together_are_a_usage_error(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--dry-run"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_a_bad_days_override_is_a_usage_error(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", extra=["--days", "6"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_the_status_file_records_the_run(self) -> None:
        self.run_tool("a1b2c3d4")
        status = json.loads(self.status.read_text(encoding="utf-8"))
        self.assertTrue(status["applied"])
        self.assertEqual(status["accounts"][0]["label"], "dev")
        self.assertEqual(status["actions"][0]["server"], "a1b2c3d4")
        self.assertEqual(status["actions"][0]["class"], "user")

    # Active use. A renewal prompt belongs only to a box named in the in-use
    # list; a box not named is skipped `not_in_use` before price, account row,
    # demo role, balance, cap or renewal.

    def test_a_named_box_in_the_window_still_reaches_the_balance_alert(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", balance=2.0,
                                         in_use_text="a1b2c3d4\n")
        self.assertEqual(code, 3)
        self.assertIn("ALERT dev: balance $2.0 < $4.74", out)
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_a_named_box_with_enough_balance_is_renewed(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", balance=10.0,
                                         in_use_text="# in active use\na1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)
        self.assertIn("renewed a1b2c3d4 31d $4.74", out)

    def test_an_unnamed_box_in_the_window_writes_no_alert_and_no_renew_call(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", balance=0.0,
                                         in_use_text="# nobody in active use\n")
        self.assertEqual(code, 0)
        self.assertNotIn("ALERT", out)
        self.assertNotIn("renew", [c[0] for c in calls])
        # Not even the per-server detail call: an unused box is not priced.
        self.assertNotIn("server", [c[0] for c in calls])
        row = self.action()
        self.assertEqual(row["class"], "not_in_use")
        self.assertEqual(row["skipped"], "not_in_use")
        self.assertIsNone(row["term"])
        self.assertIsNone(row["price"])
        self.assertFalse(row["applied"])
        status = json.loads(self.status.read_text(encoding="utf-8"))
        self.assertEqual(status["alerts"], [])
        self.assertIn("NOT_IN_USE key=dev server=a1b2c3d4",
                      self.audit.read_text(encoding="utf-8"))

    def test_the_in_use_gate_runs_before_the_demo_exception(self) -> None:
        at = renew.now()
        self.add_account("998405b2", self.stamp(at, 30))
        code, out, calls = self.run_tool("deadbeef", hostname=DEMO_HOSTNAME, plan_id=108,
                                         balance=0.0, at=at, trial_flag=True,
                                         in_use_text="# nobody in active use\n")
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        self.assertEqual(self.action()["skipped"], "not_in_use")
        self.assertEqual(json.loads(self.status.read_text(encoding="utf-8"))["alerts"], [])

    def test_the_in_use_gate_runs_before_the_account_row(self) -> None:
        at = renew.now()
        self.add_account("a1b2c3d4", self.stamp(at, 30))  # a live row that would renew
        code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=True,
                                         in_use_text="# nobody in active use\n")
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        row = self.action()
        self.assertEqual(row["skipped"], "not_in_use")
        self.assertNotIn("trial_ends_at", row)
        log = self.audit.read_text(encoding="utf-8")
        self.assertIn("NOT_IN_USE", log)
        self.assertNotIn("NO_ACCOUNT", log)

    def test_a_malformed_in_use_line_is_named_not_obeyed(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", in_use_text="a1b2c3d4-extra\n")
        self.assertEqual(code, 0)
        self.assertIn("not an 8-character server id", out)
        self.assertNotIn("renew", [c[0] for c in calls])
        self.assertEqual(self.action()["skipped"], "not_in_use")

    # Run-off. A box retired by name buys no days: no term, no price, no balance
    # check, no cap alert, no renewal. It is not a plan rule — a live Core is
    # renewed — and run-off beats an account decision.

    def test_a_listed_server_is_run_off_with_no_term_and_never_priced(self) -> None:
        at = renew.now()
        code, out, calls = self.run_tool(
            "a1b2c3d4", plan_id=108, at=at, run_off_text="# retired by policy\n\na1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertIn("retired a1b2c3d4 — run-off, no term", out)
        self.assertNotIn("renew", [c[0] for c in calls])
        # Not even the per-server detail call: a run-off box is not priced.
        self.assertNotIn("server", [c[0] for c in calls])
        row = self.action()
        self.assertEqual((row["class"], row["term"], row["price"]), ("run_off", None, None))
        self.assertEqual(row["skipped"], "run_off")
        self.assertFalse(row["applied"])
        self.assertEqual(json.loads(self.status.read_text(encoding="utf-8"))["alerts"], [])
        expires = (at + datetime.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertIn(f"RUN_OFF key=dev server=a1b2c3d4 expires={expires}",
                      self.audit.read_text(encoding="utf-8"))

    def test_a_listed_server_is_reported_run_off_outside_the_window_too(self) -> None:
        code, out, calls = self.run_tool(
            "a1b2c3d4", days_left=20, apply=False, run_off_text="a1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertEqual(self.action()["class"], "run_off")
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_run_off_raises_no_balance_or_cap_alert(self) -> None:
        code, out, calls = self.run_tool(
            "a1b2c3d4", balance=0.0, extra=["--max-charge", "0.01"],
            run_off_text="a1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.status.read_text(encoding="utf-8"))["alerts"], [])
        self.assertNotIn("renew", [c[0] for c in calls])

    def test_a_control_server_is_renewed_beside_a_run_off_box(self) -> None:
        code, out, calls = self.run_tool(
            "a1b2c3d4", others=[{"id": "c0ffee11", "plan_id": 138}],
            run_off_text="a1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertIn("retired a1b2c3d4 — run-off", out)
        self.assertIn("renewed c0ffee11 31d $4.74", out)
        self.assertEqual([c[1] for c in calls if c[0] == "renew"], ["c0ffee11"])

    def test_run_off_beats_an_account_that_would_otherwise_renew(self) -> None:
        at = renew.now()
        self.add_account("a1b2c3d4", self.stamp(at, 30))  # a live row that would renew
        code, out, calls = self.run_tool("a1b2c3d4", at=at, trial_flag=True,
                                         run_off_text="a1b2c3d4\n")
        self.assertEqual(code, 0)
        self.assertNotIn("renew", [c[0] for c in calls])
        row = self.action()
        self.assertEqual(row["class"], "run_off")
        self.assertIsNone(row["term"])
        self.assertIsNone(row["price"])
        self.assertNotIn("trial_ends_at", row)
        log = self.audit.read_text(encoding="utf-8")
        self.assertIn("RUN_OFF", log)
        self.assertNotIn("NO_ACCOUNT", log)

    def test_a_missing_run_off_list_is_an_empty_list(self) -> None:
        absent = pathlib.Path(self.dir.name) / "absent-run-off.txt"
        code, out, calls = self.run_tool("a1b2c3d4", run_off_file=absent)
        self.assertEqual(code, 0)
        self.assertIn(f"run-off list {absent}: absent", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)

    def test_a_malformed_run_off_line_is_named_not_obeyed(self) -> None:
        code, out, calls = self.run_tool("a1b2c3d4", run_off_text="a1b2c3d4-extra\n")
        self.assertEqual(code, 0)
        self.assertIn("not an 8-character server id", out)
        self.assertIn(("renew", "a1b2c3d4", {"days": 31}), calls)


class RunOffFileTests(unittest.TestCase):
    """The committed list is the data the daily job reads: pin what it says."""

    def test_the_committed_list_names_only_the_box_meant_to_die(self) -> None:
        ids, notes = renew.read_run_off(ROOT / "deploy" / "servury" / "run-off.txt")
        self.assertEqual(notes, [])
        self.assertEqual(ids, {"998405b2"})

    def test_the_committed_comment_states_the_role_rule(self) -> None:
        # The file is the policy carrier a human edits; its comment must say what
        # the list now means, not what the plan-based rule meant.
        text = (ROOT / "deploy" / "servury" / "run-off.txt").read_text(encoding="utf-8")
        self.assertIn("a role and not a plan id", text)
        self.assertIn("only a box named here is retired", text)


class InUseFileTests(unittest.TestCase):
    """The committed active-use list is the data the daily job reads: pin it."""

    def test_the_committed_list_names_the_demo_and_the_bench_first_hour_machine(self) -> None:
        # 13474647 is the public demo (ODL-1078); e444ed7d is the bench's
        # first-hour machine (ODL-1117 — the 365-day Blackbox Nano paid to
        # 2027-12-29T08:03:23Z). The destroyed bench Core left on 2026-12-29
        # and is named in the comment only, never as a live id.
        ids, notes = renew.read_in_use(ROOT / "deploy" / "servury" / "in-use.txt")
        self.assertEqual(notes, [])
        self.assertEqual(ids, {"13474647", "e444ed7d"})

    def test_the_committed_comment_names_the_bench_machines_role_and_term(self) -> None:
        # The list is the policy carrier: the comment says what each box is and
        # how long the bench machine is paid for, so a reader can tell why it is
        # in active use.
        text = (ROOT / "deploy" / "servury" / "in-use.txt").read_text(encoding="utf-8")
        comments = "\n".join(line for line in text.splitlines() if line.lstrip().startswith("#"))
        self.assertIn("e444ed7d", comments)
        self.assertIn("bench's first-hour machine", comments)
        self.assertIn("Blackbox Nano", comments)
        self.assertIn("plan 138", comments)
        self.assertIn("2027-12-29T08:03:23Z", comments)

    def test_the_committed_comment_states_the_rule_and_who_maintains_it(self) -> None:
        # The file is the policy carrier a human edits; its comment must state
        # the active-use rule and name the Chief of Staff as its maintainer.
        text = (ROOT / "deploy" / "servury" / "in-use.txt").read_text(encoding="utf-8")
        flat = " ".join(line.lstrip("#").strip() for line in text.splitlines())
        self.assertIn("a renewal prompt belongs only to a box in active use", flat)
        self.assertIn("The Chief of Staff maintains this list", flat)


class DemoSlugTests(unittest.TestCase):
    """The demo the page hides and the demo the renewer keeps are one fact."""

    def test_the_demo_slugs_match_the_status_page(self) -> None:
        from status.status import DEMO_SLUGS as PAGE_DEMO_SLUGS  # noqa: E402

        self.assertEqual(set(renew.DEMO_SLUGS), set(PAGE_DEMO_SLUGS))

    def test_the_provider_hostname_normalises_to_the_demo_slug(self) -> None:
        self.assertIn(renew.slug_key(DEMO_HOSTNAME), renew.DEMO_KEYS)
        self.assertIn(renew.slug_key(DEMO_SLUG), renew.DEMO_KEYS)


if __name__ == "__main__":
    unittest.main()
