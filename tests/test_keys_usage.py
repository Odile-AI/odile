#!/usr/bin/python3
"""ODL-963 — one read of the provider's per-key credit, kept as a snapshot.

What is pinned here, in the card's own words:

* `odilectl keys usage --out PATH --json` makes exactly one key-list call and
  one org-balance call, maps each provider key to the tenant whose record holds
  its `key_prefix`, and prints `{ok, command: "keys", fetched_at, org, keys}`
  with no secret and no raw `sk-…`;
* the snapshot is written atomically at 0644, and a provider error exits
  nonzero, leaves the previous file in place and writes nothing;
* the unit pair runs the verb as root every five minutes inside a strict
  sandbox whose read-write paths are the snapshot directory and the credential
  directory the read needs (a 401 rotates the refresh token);
* `scripts/deploy.sh` installs, enables and starts the pair, and its dry run
  names both units;
* the page's default cache path is `/var/lib/odile/keys-usage.json`, overridable
  with `ODILE_KEYS_USAGE`, so a test can point it at a fixture.

Hermetic: a recorded transport stands in for the provider's management API; the
state store and the config are throwaway files under a temporary directory.

    /usr/bin/python3 -m unittest tests.test_keys_usage -v
"""

from __future__ import annotations

import io
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app  # noqa: E402
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_keys_usage.py`
    import test_suite_isolation  # noqa: E402

from odilectl import cli, keys, state  # noqa: E402

WORKSPACE = "220b244c-1f72-479e-afa5-6ad8ebe735c4"
ORG = "dedd2da9-44d3-46ba-b9ed-5ab34c5e3031"
NANO = 1_000_000_000
SPEND_LIMIT = 10 * NANO
ACCESS = "access-usage-1"
REFRESH = "refresh-usage-1"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) HeadlessChrome/145 Safari/537.36"


def iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def provider_key(key_id: str, label: str, prefix: str, *, spent: int = 0,
                 limit: int | None = SPEND_LIMIT) -> dict:
    """One key as `GET …/api-keys` lists it: `key: null`, masked prefix."""
    return {
        "id": key_id,
        "name": label,
        "key_prefix": prefix,
        "workspace_id": WORKSPACE,
        "created_at": "2026-11-20T09:00:00Z",
        "last_used_at": "2026-11-24T09:24:09Z",
        "is_active": True,
        "spend_limit": (
            {"amount": limit, "scale": 9, "currency": "USD"}
            if limit is not None else None
        ),
        "usage": {"amount": spent, "scale": 9, "currency": "USD"},
        "key": None,
    }


class UsageTransport:
    """A recorded management surface: the key list and the org balance."""

    def __init__(self, api_keys, *, remaining: int | None = 9 * NANO,
                 balance_limit: int | None = SPEND_LIMIT,
                 list_status: int = 200, balance_status: int = 200):
        self.api_keys = list(api_keys)
        self.remaining = remaining
        self.balance_limit = balance_limit
        self.list_status = list_status
        self.balance_status = balance_status
        self.calls: list[dict] = []

    def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        self.calls.append({"method": method, "path": parts.path,
                           "headers": dict(headers)})
        if parts.path.endswith("/api-keys"):
            if self.list_status != 200:
                return self.list_status, b'{"message":"the key list failed"}'
            return 200, json.dumps({
                "api_keys": self.api_keys, "total": len(self.api_keys),
                "limit": 100, "offset": 0,
            }).encode("utf-8")
        if parts.path.endswith("/usage/balance"):
            if self.balance_status != 200:
                return self.balance_status, b'{"message":"the balance failed"}'
            answer = {"organization_id": ORG, "total_spent": 1}
            if self.remaining is not None:
                answer["remaining"] = self.remaining
            if self.balance_limit is not None:
                answer["spend_limit"] = self.balance_limit
            return 200, json.dumps(answer).encode("utf-8")
        return 404, b'{"message":"no such route"}'

    def actions(self) -> list[str]:
        return ["%s %s" % (call["method"], call["path"]) for call in self.calls]


class UsageFixture(unittest.TestCase):
    """A throwaway config, credential and state store for one read."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="odile-keys-usage-")
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.credential = self.dir / "near-account.json"
        self.credential.write_text(json.dumps({
            "user_agent": USER_AGENT,
            "access_token": ACCESS,
            "refresh_token": REFRESH,
        }), encoding="utf-8")
        self.credential.chmod(0o600)
        self.db = self.dir / "waitlist.db"
        self.config = self.dir / "config.yaml"
        self.config.write_text(
            "provider: servury\n"
            f"state_db: {self.db}\n"
            f"near_account: {self.credential}\n"
            f"near_workspace_id: {WORKSPACE}\n"
            f"near_org_id: {ORG}\n"
            "near_spend_limit_usd: 10\n",
            encoding="utf-8",
        )
        self.config.chmod(0o600)
        self.out = self.dir / "keys-usage.json"

        store = state.StateStore.open(self.db)
        try:
            store.record_key(
                slug="odl-usagea", label="odile-odl-usagea",
                key_id="key-0001", key_prefix="sk-aaa****",
                workspace_id=WORKSPACE,
            )
        finally:
            store.close()

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            list(argv) + ["--config", str(self.config)],
            stdout=out, stderr=err,
        )
        return code, out.getvalue(), err.getvalue()

    def usage_argv(self, *extra: str) -> list[str]:
        return ["keys", "usage", "--out", str(self.out),
                "--db", str(self.db), *extra]


class UsageReadTests(UsageFixture):
    def test_one_list_and_one_balance_call_feed_one_snapshot(self):
        transport = UsageTransport([
            provider_key("key-0001", "odile-odl-usagea", "sk-aaa****",
                         spent=250_000_000),
            provider_key("key-0002", "odile-odl-unknown", "sk-bbb****"),
        ])
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli(self.usage_argv("--json"))

        self.assertEqual(code, 0, err)
        self.assertEqual(transport.actions(), [
            "GET /v1/workspaces/%s/api-keys" % WORKSPACE,
            "GET /v1/organizations/%s/usage/balance" % ORG,
        ], "the verb makes one list call and one balance call")
        for call in transport.calls:
            self.assertEqual(call["headers"].get("authorization"),
                             "Bearer " + ACCESS)

        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "keys")
        self.assertRegex(payload["fetched_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(payload["org"]["remaining_nano"], 9 * NANO)
        self.assertEqual(payload["org"]["spend_limit_nano"], SPEND_LIMIT)

        matched, unmatched = payload["keys"]
        self.assertEqual(matched["slug"], "odl-usagea")
        self.assertEqual(matched["label"], "odile-odl-usagea")
        self.assertEqual(matched["prefix"], "sk-aaa****")
        self.assertEqual(matched["key_id"], "key-0001")
        self.assertTrue(matched["is_active"])
        self.assertEqual(matched["last_used_at"], "2026-11-24T09:24:09Z")
        self.assertEqual(matched["spent_nano"], 250_000_000)
        self.assertEqual(matched["spend_limit_nano"], SPEND_LIMIT)
        # A provider key with no HQ record is still reported, with no tenant.
        self.assertIsNone(unmatched["slug"])
        self.assertEqual(unmatched["label"], "odile-odl-unknown")

        # The file is the same document, atomically replaced and world-readable.
        self.assertTrue(self.out.is_file())
        document = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(document["fetched_at"], payload["fetched_at"])
        self.assertEqual(document["org"], payload["org"])
        self.assertEqual(document["keys"], payload["keys"])
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o644)
        self.assertEqual(
            list(self.dir.glob(".keys-usage.*")), [],
            "the atomic write left a temporary file behind",
        )

        # No secret and no raw key anywhere in the report or the snapshot.
        written = out + self.out.read_text(encoding="utf-8")
        for secret in (ACCESS, REFRESH, USER_AGENT):
            self.assertNotIn(secret, written)
        self.assertNotRegex(written, r"sk-[0-9a-f]{12,}")
        self.assertNotIn('"key"', written)

    def test_the_human_report_names_the_read_and_the_file(self):
        transport = UsageTransport([
            provider_key("key-0001", "odile-odl-usagea", "sk-aaa****",
                         spent=250_000_000),
        ])
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli(self.usage_argv())

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("keys: usage", out)
        self.assertIn("fetched:", out)
        self.assertIn("odile-odl-usagea", out)
        self.assertIn("sk-aaa****", out)
        self.assertIn("wrote:", out)
        self.assertIn(str(self.out), out)
        self.assertNotRegex(out, r"sk-[0-9a-f]{12,}")

    def test_an_unfunded_org_remains_a_number_not_an_error(self):
        # The provider omits `remaining` while the org holds no credit; the
        # snapshot says 0, and only a missing or stale *file* is unknown.
        transport = UsageTransport(
            [provider_key("key-0001", "odile-odl-usagea", "sk-aaa****")],
            remaining=None, balance_limit=None,
        )
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli(self.usage_argv("--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["org"]["remaining_nano"], 0)
        self.assertIsNone(payload["org"]["spend_limit_nano"])


class ProviderErrorTests(UsageFixture):
    def test_a_list_error_writes_nothing_and_leaves_the_previous_file(self):
        self.out.write_text("previous\n", encoding="utf-8")
        transport = UsageTransport([], list_status=500)
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli(self.usage_argv("--json"))

        self.assertEqual(code, 4, err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertNotIn("fetched_at", payload)
        self.assertNotIn("keys", payload)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "previous\n")
        self.assertEqual(transport.actions(),
                         ["GET /v1/workspaces/%s/api-keys" % WORKSPACE],
                         "the balance is not read after the list failed")

    def test_a_balance_error_writes_nothing(self):
        transport = UsageTransport([], balance_status=503)
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli(self.usage_argv("--json"))

        self.assertEqual(code, 4, err)
        self.assertFalse(json.loads(out)["ok"])
        self.assertFalse(self.out.exists(), "a failed read wrote a snapshot")
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(list(self.dir.glob(".keys-usage.*")), [])

    def test_a_failed_write_is_a_provider_error_and_keeps_the_previous_file(self):
        transport = UsageTransport([
            provider_key("key-0001", "odile-odl-usagea", "sk-aaa****"),
        ])
        self.out.write_text("previous\n", encoding="utf-8")
        missing = self.dir / "missing" / "keys-usage.json"
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, out, err = self.run_cli([
                "keys", "usage", "--out", str(missing),
                "--db", str(self.db), "--json",
            ])

        self.assertEqual(code, 4, err)
        self.assertFalse(json.loads(out)["ok"])
        self.assertFalse(missing.exists())
        self.assertEqual(self.out.read_text(encoding="utf-8"), "previous\n")


class NoCredentialTests(UsageFixture):
    def test_a_host_with_no_near_account_refuses_before_any_call(self):
        self.config.write_text(
            "provider: servury\n"
            f"state_db: {self.db}\n"
            f"near_workspace_id: {WORKSPACE}\n"
            f"near_org_id: {ORG}\n",
            encoding="utf-8",
        )
        self.config.chmod(0o600)
        transport = UsageTransport([])
        with mock.patch.object(keys, "TRANSPORT", transport):
            code, _out, err = self.run_cli(self.usage_argv())
        self.assertEqual(code, 2, err)
        self.assertIn("near_account", err)
        self.assertEqual(transport.calls, [])
        self.assertFalse(self.out.exists())


class MoneyTests(unittest.TestCase):
    """The provider bills in nano-USD; the report prints every digit of it."""

    def test_nine_decimals_keep_the_providers_figure(self):
        self.assertEqual(keys.money(11_749_728), "$0.011749728")
        self.assertEqual(keys.money(2_112_900), "$0.0021129")
        # A whole-dollar cap stays a whole dollar: trailing zeros are trimmed.
        self.assertEqual(keys.money(10_000_000_000), "$10")
        self.assertEqual(keys.money(0), "$0")
        self.assertEqual(keys.money(None), "-")


class ConsolePathTests(unittest.TestCase):
    """The page's default cache path, and the one place it may be overridden."""

    def test_the_default_is_the_timer_snapshot(self):
        self.assertEqual(app.KEYS_USAGE_DEFAULT, "/var/lib/odile/keys-usage.json")

    def test_the_environment_points_the_page_at_a_fixture(self):
        with mock.patch.dict(os.environ, {"ODILE_KEYS_USAGE": "/tmp/fixture.json"}):
            self.assertEqual(app.keys_usage_path(), "/tmp/fixture.json")
        with mock.patch.dict(os.environ):
            os.environ.pop("ODILE_KEYS_USAGE", None)
            self.assertEqual(app.keys_usage_path(), app.KEYS_USAGE_DEFAULT)


class DeployUnitTests(unittest.TestCase):
    """The unit pair and the deploy that installs it."""

    SERVICE = ROOT / "deploy" / "keys-usage" / "odile-keys-usage.service"
    TIMER = ROOT / "deploy" / "keys-usage" / "odile-keys-usage.timer"
    DEPLOY = ROOT / "scripts" / "deploy.sh"

    def test_the_service_runs_the_verb_as_root_inside_the_sandbox(self):
        text = self.SERVICE.read_text(encoding="utf-8")
        self.assertIn("User=root", text)
        self.assertIn(
            "ExecStart=/usr/bin/python3 -m odilectl keys usage"
            " --out /var/lib/odile/keys-usage.json", text)
        self.assertIn("ProtectSystem=strict", text)
        self.assertIn("ProtectHome=read-only", text)
        # The snapshot directory and the credential directory: a 401 rotates
        # the refresh token and a rotated pair that is not persisted strands HQ.
        read_write = next(
            line for line in text.splitlines() if line.startswith("ReadWritePaths="))
        self.assertIn("/var/lib/odile", read_write)
        self.assertIn("/root/.odile", read_write)

    def test_the_timer_runs_every_five_minutes_and_survives_a_reboot(self):
        text = self.TIMER.read_text(encoding="utf-8")
        self.assertIn("OnCalendar=*:0/5", text)
        self.assertIn("Persistent=true", text)
        self.assertIn("Unit=odile-keys-usage.service", text)
        self.assertIn("[Install]", text)
        self.assertIn("WantedBy=timers.target", text)

    def test_the_deploy_installs_enables_and_names_the_pair(self):
        text = self.DEPLOY.read_text(encoding="utf-8")
        self.assertIn(
            "install -m 644 deploy/keys-usage/odile-keys-usage.service", text)
        self.assertIn(
            "install -m 644 deploy/keys-usage/odile-keys-usage.timer", text)
        self.assertIn("enable --now odile-keys-usage.timer", text)
        self.assertIn("start odile-keys-usage.service", text)
        # The dry run names both units, so the plan is readable before a write.
        dry = text.split("if [ \"$DRY\" -eq 1 ]; then", 1)[1].split(
            "dry run only", 1)[0]
        self.assertIn("odile-keys-usage.service", dry)
        self.assertIn("odile-keys-usage.timer", dry)


if __name__ == "__main__":
    unittest.main()
