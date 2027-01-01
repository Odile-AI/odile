#!/usr/bin/python3
"""ODL-218: the offboard path — export, grant check, DNS, machine, row, backup.

Hermetic: the provider is the same recorded-transport fixture `test_odilectl`
uses, Cloudflare is a recorded transport behind `offboard.DNS_TRANSPORT`, and
the tenant's `/verify` is a string behind `offboard.VERIFY_FETCH`. The clock is
fixed so the 30-day retention date is exact.

    /usr/bin/python3 -m unittest tests.test_offboard -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_offboard.py`
    import test_suite_isolation  # noqa: E402

from odilectl import cli, offboard, provision, purge, state  # noqa: E402
from odilectl.core import result  # noqa: E402
from odilectl.errors import ProviderError  # noqa: E402
from odilectl.health import HeartbeatStore  # noqa: E402
from odilectl.providers import servury  # noqa: E402

SLUG = "odl-7f3a2c"
SERVER_ID = "abc12345"
TEST_KEY = "test-reseller-key"
ZONE = "odile.fyi"
NOW = 1794538000.0  # 2026-11-13T03:06:40Z
RECORD = {
    "id": "rec-1",
    "name": f"{SLUG}.{ZONE}",
    "type": "A",
    "content": "203.0.113.120",
    "ttl": 60,
    "proxied": False,
}
VERIFY_NONE = (
    b"read from your machine\n\n  usable keys    PASS  0 usable user keys\n"
    b"  operator key   PASS  none (authorized_keys: 1 line(s), the measured throwaway)\n"
)
VERIFY_LIVE = (
    b"read from your machine\n\n"
    b"  operator key   FAIL  authorized_keys carries ssh-ed25519 AAAA... odile-support-grant\n"
)


def iso(epoch: float) -> str:
    """An epoch as the ISO UTC instant the rows record."""
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------- recorded fixtures


class RecordedTransport:
    """Replays recorded provider payloads in order; unrecorded calls raise."""

    def __init__(self, routes):
        self.routes = {key: list(value) for key, value in routes.items()}
        self.calls = []

    def __call__(self, method, url, headers, body):
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query)
        action = query.get("action", [None])[0]
        self.calls.append({"method": method, "action": action, "id": query.get("id", [None])[0]})
        queue = self.routes.get((method, action))
        if not queue:
            raise AssertionError(f"no recorded response for {method} action={action!r}")
        status, payload = queue.pop(0)
        return status, json.dumps(payload).encode("utf-8")


def machine_row(**overrides):
    row = {
        "id": SERVER_ID,
        "hostname": SLUG,
        "plan_id": 113,
        "plan": "Blackbox Plus",
        "os": "debian13",
        "ipv4_address": "203.0.113.120",
        "status": "active",
        "powered_on": True,
        "expiration_date": 1792000000,
        "expired": False,
    }
    row.update(overrides)
    return row


def servers_response(*rows):
    rows = rows or (machine_row(),)
    return {"success": True, "data": {"servers": list(rows), "total": len(rows)}}


def empty_servers():
    return {"success": True, "data": {"servers": [], "total": 0}}


class FakeDNS:
    """The zone-scoped Cloudflare calls the client makes, without the network."""

    def __init__(self, record=None):
        self.record = dict(record) if record else None
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append(method)
        if method == "GET":
            rows = [self.record] if self.record else []
            return 200, json.dumps({"success": True, "result": rows}).encode()
        if method == "DELETE":
            if self.record is None:
                return 404, json.dumps(
                    {"success": False, "errors": [{"message": "not found"}]}
                ).encode()
            self.record = None
            return 200, json.dumps({"success": True, "result": {"id": "rec-1"}}).encode()
        raise AssertionError(f"unexpected DNS {method} {url}")


class Seams(contextlib.AbstractContextManager):
    """Patch the module's three test seams and restore them on exit."""

    def __init__(self, *, dns=None, verify=None, now=NOW):
        self.dns = dns if dns is not None else FakeDNS()
        self.verify = verify if verify is not None else (lambda url: VERIFY_NONE)
        self.now = now

    def __enter__(self):
        self.saved = (offboard.DNS_TRANSPORT, offboard.VERIFY_FETCH, offboard.CLOCK, offboard.SLEEP)
        offboard.DNS_TRANSPORT = self.dns
        offboard.VERIFY_FETCH = self.verify
        offboard.CLOCK = lambda: self.now
        offboard.SLEEP = lambda _seconds: None
        return self

    def __exit__(self, *exc):
        offboard.DNS_TRANSPORT, offboard.VERIFY_FETCH, offboard.CLOCK, offboard.SLEEP = self.saved
        return False


# ------------------------------------------------------------------ the fixture


class OffboardTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="odile-offboard-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.db = self.directory / "state.db"
        self.bundle = self.make_bundle(self.directory / "odile-export.tar.gz")

    def make_config(self, **overrides) -> Path:
        path = self.directory / "config.yaml"
        values = {
            "provider": "servury",
            "reseller_key": TEST_KEY,
            "dns_token": "fixture-token",
            "dns_zone": ZONE,
            "dns_zone_id": "zone-1",
            "state_db": str(self.db),
            "default_plan_id": "113",
            "default_days": "31",
        }
        values.update(overrides)
        path.write_text(
            "".join(f"{key}: {value}\n" for key, value in values.items() if value is not None),
            encoding="utf-8",
        )
        path.chmod(0o600)
        return path

    def make_bundle(self, path: Path, *, drop: str | None = None) -> Path:
        """A bundle with the four members the card names, minus `drop`."""
        members = {
            "AGENTS.md": b"# the tenant's agent\n",
            ".hermes/memories/memories.md": b"remembered\n",
            ".hermes/skills/odile-help/SKILL.md": b"# help\n",
            ".hermes/state.db": b"SQLite format 3\x00",
            "workspace/memo.md": b"a memo\n",
        }
        with tarfile.open(path, "w:gz") as archive:
            for name, body in members.items():
                if drop and name.startswith(drop):
                    continue
                info = tarfile.TarInfo(name)
                info.size = len(body)
                info.mode = 0o644
                import io as _io

                archive.addfile(info, _io.BytesIO(body))
        return path

    def activate_row(self, slug: str = SLUG) -> None:
        """A tenant row at `invited`, which may move straight to destroyed."""
        with state.StateStore.open(self.db) as store:
            store.invite(slug)

    def seed_machine(self, slug: str = SLUG) -> None:
        """Put the provider's machine on the invited row, as provision writes it.

        The delete releases what the row names; without this the row has no
        machine columns and there is nothing to hand over (its own branch).
        """
        with state.StateStore.open(self.db) as store:
            store.connection.execute(
                "UPDATE tenant_state SET server_id = ?, hostname = ?, ipv4 = ?,"
                " expires_at = ? WHERE slug = ?",
                (SERVER_ID, slug, "203.0.113.120", int(NOW) + 365 * 86400, slug))
            store.connection.commit()

    def seed_heartbeat(self, slug: str = SLUG, *, facts: dict | None = None) -> None:
        """One signed heartbeat carrying exactly the facts given.

        `facts={}` is the measured `no_backup` state: the machine has reported
        since, but no heartbeat ever carried a backup. No row at all is the
        `no_heartbeat` state.
        """
        beats = HeartbeatStore.open(self.db)
        try:
            beats.connection.execute(
                "INSERT INTO heartbeats (slug, at, received_at, body, signature)"
                " VALUES (?, ?, ?, ?, ?)",
                (slug, int(NOW), "2026-11-13T03:06:40Z",
                 json.dumps({"facts": facts or {}}), "fixture-signature"),
            )
            beats.connection.commit()
        finally:
            beats.close()

    def seed_backup(self, slug: str = SLUG, *, repo: str | None = None) -> str:
        """One heartbeat carrying the guest's repository URL, as it sends it.

        The destroy reads the device's last heartbeat for the repository; a
        fixture with no heartbeat has no repository to purge, which is its own
        branch (the row records `no repository recorded`).
        """
        url = repo or "sftp:odile-backup@backup.odile.fyi:data/restic"
        self.seed_heartbeat(slug, facts={
            "backup": {"repo": url, "snapshot": "11" * 32},
            "last_backup_at": int(NOW) - 60,
        })
        return url

    def run_cli(self, argv, *, routes, dns=None, verify=None, factory=None, now=NOW, **config):
        transport = RecordedTransport(routes)
        provider = factory or (
            lambda _config: servury.ServuryProvider(TEST_KEY, transport=transport)
        )
        out, err = io.StringIO(), io.StringIO()
        with Seams(dns=dns, verify=verify, now=now):
            code = cli.main(
                [*argv, "--config", str(self.make_config(**config))],
                provider_factory=provider,
                stdout=out,
                stderr=err,
            )
        return code, out.getvalue(), err.getvalue(), transport

    def rows(self):
        with state.StateStore.open(self.db) as store:
            return {tenant.slug: tenant for tenant in store.tenants()}, store_events(store)

    def pool_rows(self):
        """The recycle pool's rows, as the next provision reads them."""
        with state.StateStore.open(self.db) as store:
            store.connection.executescript(offboard.POOL_SCHEMA)
            return [dict(row) for row in store.connection.execute(
                "SELECT * FROM machine_pool ORDER BY server_id")]


def store_events(store):
    return store.events()


def explode(_config):
    raise AssertionError("this path must not build a provider")


# ---------------------------------------------------------------------- the plan


class PlanTest(OffboardTest):
    def test_the_plan_lists_every_step_and_writes_nothing(self):
        self.activate_row()
        dns = FakeDNS(RECORD)
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--dry-run", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=dns,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(
            [action["action"] for action in payload["actions"]],
            [
                "export.verify",
                "support.check",
                "dns.delete",
                # ODL-242: the inference key is revoked before the row moves.
                "key.revoke",
                "state.destroy",
                # ODL-982: the machine is released, never terminated, and the
                # recycle pool records it before the backup's date.
                "machine.release",
                "pool.record",
                # ODL-1124: the empty old-keyed repository is deleted; the
                # action names the fact and the dry run deletes nothing.
                "backup.repository",
                "backup.retain",
            ],
        )
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        self.assertEqual(dns.calls, ["GET"])
        self.assertEqual(dns.record, RECORD, "the dry run deleted the record")
        tenants, events = self.rows()
        self.assertEqual(tenants[SLUG].state, "invited")
        self.assertEqual([event.kind for event in events], ["invited"])

    def test_the_plan_names_the_bundle_the_grant_and_the_retention(self):
        self.activate_row()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["export"]["sha256"], offboard.inspect_bundle(self.bundle).sha256)
        self.assertEqual(payload["grant"]["status"], "none")
        expected = datetime.fromtimestamp(
            int(NOW) + 30 * 86400, timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(payload["backup"]["keep_until"], expected)
        self.assertFalse(payload["backup"]["due"])

    def test_the_dns_name_follows_tenant_domain_on_the_bench(self):
        """The same rule as `odilectl dns`: the name, not the zone, moves."""
        self.activate_row()
        dns = FakeDNS(RECORD)
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=dns,
            tenant_domain="test.odile.fyi",
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["dns"]["name"], f"{SLUG}.test.odile.fyi")
        self.assertEqual(payload["dns"]["zone"], ZONE)
        self.assertEqual(payload["actions"][2]["name"], f"{SLUG}.test.odile.fyi")
        self.assertEqual(
            payload["grant"]["source"], f"https://{SLUG}.test.odile.fyi/verify"
        )

    def test_a_plan_without_a_bundle_says_so_and_still_lists_the_steps(self):
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["actions"][0]["action"], "export.verify")
        self.assertIn("no bundle given", payload["actions"][0]["result"])
        self.assertTrue(any("--export" in note for note in payload["notes"]))


# --------------------------------------------------------------------- the apply


class ApplyTest(OffboardTest):
    def test_apply_verifies_the_bundle_deletes_dns_releases_and_marks_the_row(self):
        self.activate_row()
        self.seed_machine()
        dns = FakeDNS(RECORD)
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=dns,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["released"]["server_id"], SERVER_ID)
        self.assertFalse(payload["already_released"])
        self.assertEqual(payload["pool"]["state"], "available")
        self.assertEqual(payload["dns"]["action"], "deleted")
        self.assertIsNone(dns.record, "the A record survived the destroy")
        # The provider was read once, for the machine's facts; it was never
        # asked to terminate the prepaid box.
        self.assertEqual(
            [(call["method"], call["action"]) for call in transport.calls],
            [("GET", "servers")],
        )
        tenants, events = self.rows()
        tenant = tenants[SLUG]
        self.assertEqual(tenant.state, "destroyed")
        self.assertIsNone(tenant.server_id, "the destroyed row still holds the machine id")
        detail = tenant.detail
        self.assertEqual(detail["export"]["sha256"], offboard.inspect_bundle(self.bundle).sha256)
        self.assertEqual(detail["grant"]["status"], "none")
        self.assertEqual(detail["dns"]["action"], "deleted")
        self.assertEqual(detail["machine"]["server_id"], SERVER_ID)
        self.assertEqual(detail["backup"]["days"], 30)
        self.assertEqual(detail["backup"]["choice"], "keep30")
        self.assertEqual(detail["backup"]["purge_after"], iso(NOW + 30 * 86400))
        self.assertEqual(detail["released"]["server_id"], SERVER_ID)
        self.assertEqual([event.kind for event in events], ["invited", "destroyed"])
        destroyed_event = events[-1]
        self.assertEqual(destroyed_event.detail["export"]["entries"], 5)
        # One pool row, in the state the next provision reads.
        pooled = self.pool_rows()
        self.assertEqual(len(pooled), 1)
        self.assertEqual(pooled[0]["server_id"], SERVER_ID)
        self.assertEqual(pooled[0]["ipv4"], "203.0.113.120")
        self.assertEqual(pooled[0]["state"], "available")
        self.assertEqual(pooled[0]["released_at"], iso(NOW))

    def test_a_second_apply_converges_and_keeps_one_pool_row(self):
        self.activate_row()
        self.seed_machine()
        first = {("GET", "servers"): [(200, servers_response())]}
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={key: list(value) for key, value in first.items()},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        second = {("GET", "servers"): [(200, empty_servers())]}
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes=second,
            dns=FakeDNS(),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["already_released"])
        self.assertIsNone(payload["released"])
        self.assertEqual(payload["pool"]["server_id"], SERVER_ID)
        self.assertEqual(payload["pool"]["state"], "available")
        self.assertEqual(payload["dns"]["action"], "absent")
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        tenants, events = self.rows()
        self.assertEqual(tenants[SLUG].state, "destroyed")
        self.assertEqual([event.kind for event in events], ["invited", "destroyed"])
        self.assertEqual(len(self.pool_rows()), 1,
                         "the second delete wrote a second pool row")

    def test_an_already_released_row_writes_the_pool_row_it_lost(self):
        """ADR-009 §6: a release whose pool write was lost is repaired, not reported."""
        self.activate_row()
        self.seed_machine()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        with state.StateStore.open(self.db) as store:
            store.connection.execute("DELETE FROM machine_pool")
            store.connection.commit()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--apply"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("(written now)", out)
        pooled = self.pool_rows()
        self.assertEqual(len(pooled), 1)
        self.assertEqual(pooled[0]["server_id"], SERVER_ID)
        self.assertEqual(pooled[0]["state"], "available")

    def test_a_second_apply_names_the_pool_row_it_kept(self):
        """The rerun reports the row the first run wrote, not a write it made."""
        self.activate_row()
        self.seed_machine()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(),
        )
        self.assertEqual(code, 0, err)
        self.assertIn(
            f"pool:       machine_pool {SERVER_ID} available since", out)
        self.assertIn("nothing to write", out)
        self.assertNotIn("already in machine_pool", out)

    def test_a_second_run_of_a_machine_less_destroy_names_no_pool_row(self):
        """A row that never had a machine has no pool entry to claim on a rerun."""
        self.activate_row()
        code, _out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(self.pool_rows(), [])
        self.assertIn("pool:       no machine was released; nothing to pool", out)
        self.assertNotIn("already in machine_pool", out)
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["already_released"])
        self.assertIsNone(payload["pool"], "the rerun claimed a pool row it never wrote")

    def test_a_second_run_keeps_the_recorded_deletion_date(self):
        """The 30 days run from the destroy, not from the last look."""
        self.activate_row()
        self.seed_machine()
        first = {("GET", "servers"): [(200, servers_response())]}
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={key: list(value) for key, value in first.items()},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        recorded = json.loads(out)["backup"]["keep_until"]
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(),
            now=NOW + 86400,
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["backup"]["keep_until"], recorded)

    def test_the_machine_is_still_listed_at_the_provider_after_the_row_is_gone(self):
        """The provider read-back the card asks for: no terminate was called."""
        self.activate_row()
        self.seed_machine()
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        methods = [call["method"] for call in transport.calls]
        self.assertNotIn("POST", methods, "the destroy asked the provider to change the machine")
        self.assertEqual(self.pool_rows()[0]["server_id"], SERVER_ID)
        self.assertEqual(self.rows()[0][SLUG].state, "destroyed")

    def test_a_destroy_with_no_machine_records_nothing_in_the_pool(self):
        self.activate_row()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertIsNone(payload["released"])
        self.assertIsNone(payload["pool"])
        self.assertEqual(self.pool_rows(), [])


# -------------------------------------------------------------------- refusals


class RefusalTest(OffboardTest):
    def test_apply_without_a_bundle_is_a_usage_error_before_any_call(self):
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--apply"], routes={}, factory=explode
        )
        self.assertEqual(code, 2)
        self.assertIn("--export", err)
        self.assertIn("--skip-export", err)

    def test_an_incomplete_bundle_is_refused_and_names_the_member(self):
        partial = self.make_bundle(self.directory / "partial.tar.gz", drop=".hermes/state.db")
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(partial), "--apply"],
            routes={},
            factory=explode,
        )
        self.assertEqual(code, 2)
        self.assertIn(".hermes/state.db", err)

    def test_a_live_grant_refuses_the_apply(self):
        self.activate_row()
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
            verify=lambda url: VERIFY_LIVE,
        )
        self.assertEqual(code, 2, err)
        payload = json.loads(out)
        self.assertIn("live support grant", payload["error"])
        self.assertIn("odile-support revoke", payload["error"])
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        tenants, _ = self.rows()
        self.assertEqual(tenants[SLUG].state, "invited")

    def test_force_destroys_under_a_live_grant(self):
        self.activate_row()
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--force", "--json"],
            routes={
                ("GET", "servers"): [(200, servers_response()), (200, empty_servers())],
                ("POST", "terminate"): [(200, {"success": True, "data": {"message": "Server terminated."}})],
            },
            dns=FakeDNS(RECORD),
            verify=lambda url: VERIFY_LIVE,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["grant"]["status"], "live")
        tenants, _ = self.rows()
        self.assertEqual(tenants[SLUG].state, "destroyed")

    def test_a_tenant_that_does_not_answer_verify_is_unknown_not_a_refusal(self):
        self.activate_row()

        def broken(url):
            raise OSError("no route to host")

        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={
                ("GET", "servers"): [(200, servers_response()), (200, empty_servers())],
                ("POST", "terminate"): [(200, {"success": True, "data": {"message": "Server terminated."}})],
            },
            dns=FakeDNS(RECORD),
            verify=broken,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["grant"]["status"], "unknown")
        self.assertIn("no route to host", payload["grant"]["error"])


# ------------------------------------------------------------- absent machine, row


class AbsentTest(OffboardTest):
    def test_an_absent_machine_still_deletes_the_dns_record(self):
        dns = FakeDNS(RECORD)
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--apply", "--json"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=dns,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertIsNone(payload["released"])
        self.assertEqual(payload["dns"]["action"], "deleted")
        self.assertIsNone(dns.record)
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        tenants, events = self.rows()
        self.assertEqual(tenants, {})
        self.assertEqual(events, ())
        self.assertEqual(self.pool_rows(), [])

    def test_a_hostname_that_is_not_a_slug_has_no_record_and_still_dies(self):
        """A machine named outside the tenant grammar has no record; no crash."""
        code, out, err, transport = self.run_cli(
            ["destroy", "scratch-box", "--skip-export", "--apply", "--json"],
            routes={
                ("GET", "servers"): [
                    (200, {"success": True, "data": {"servers": [machine_row(hostname="scratch-box")], "total": 1}}),
                ],
            },
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["dns"]["action"], "not a tenant slug")
        self.assertIsNone(payload["dns"]["name"])
        self.assertEqual(
            payload["grant"]["source"], "https://scratch-box.odile.fyi/verify"
        )
        self.assertEqual([call["method"] for call in transport.calls], ["GET"])
        self.assertEqual(self.pool_rows(), [])

    def test_skip_export_destroys_a_machine_that_never_held_data(self):
        code, out, err, _ = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertNotIn("export", payload)
        # No tenant row: there is nothing to release and nothing to pool, and
        # the provider was not asked to terminate the machine either.
        self.assertIsNone(payload["released"])
        self.assertIsNone(payload["pool"])


# ------------------------------------------------------------------- the export


class ExportTest(OffboardTest):
    def a_home(self) -> Path:
        """A small home with the members the program exports."""
        home = self.directory / "home"
        (home / ".hermes" / "memories").mkdir(parents=True)
        (home / ".hermes" / "skills" / "odile-help").mkdir(parents=True)
        (home / "AGENTS.md").write_text("# the tenant's agent\n", encoding="utf-8")
        (home / ".hermes" / "memories" / "memories.md").write_text("remembered\n", encoding="utf-8")
        (home / ".hermes" / "skills" / "odile-help" / "SKILL.md").write_text("# help\n", encoding="utf-8")
        return home

    def run_export_program(self, home: Path, *, path_prefix: Path | None = None):
        """Run EXPORT_PROGRAM itself against a fixture home, as the guest does."""
        program = self.directory / "odile-export"
        program.write_text(offboard.EXPORT_PROGRAM, encoding="utf-8")
        program.chmod(0o755)
        env = dict(os.environ)
        env["HOME"] = str(home)
        if path_prefix is not None:
            env["PATH"] = f"{path_prefix}:{env.get('PATH', '/usr/bin:/bin')}"
        return subprocess.run(
            ["/bin/sh", str(program), "odl-test"],
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )

    def test_the_script_is_the_guest_program_byte_for_byte(self):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            ["export", SLUG, "--script", "--config", str(self.make_config())],
            provider_factory=explode,
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.getvalue(), offboard.EXPORT_PROGRAM)
        for member in ("AGENTS.md", ".hermes", "workspace", "state.db", "sha256"):
            self.assertIn(member, offboard.EXPORT_PROGRAM)

    def test_the_script_is_in_the_json_too(self):
        out = io.StringIO()
        with Seams():
            code = cli.main(
                ["export", SLUG, "--script", "--json", "--config", str(self.make_config())],
                provider_factory=explode,
                stdout=out,
                stderr=io.StringIO(),
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["script"], offboard.EXPORT_PROGRAM)
        self.assertFalse(payload["dry_run"] is True and payload["command"] != "export")

    def test_verify_prints_the_listing_and_the_hash(self):
        code, out, err, _ = self.run_cli(
            ["export", SLUG, "--verify", str(self.bundle)], routes={}, factory=explode
        )
        self.assertEqual(code, 0, err)
        digest = offboard.inspect_bundle(self.bundle).sha256
        self.assertIn(digest, out)
        self.assertIn("AGENTS.md", out)
        self.assertIn("verdict:   complete", out)
        self.assertIn("listing:", out)

    def test_verify_refuses_an_incomplete_bundle(self):
        partial = self.make_bundle(self.directory / "partial2.tar.gz", drop=".hermes/skills")
        code, out, err, _ = self.run_cli(
            ["export", SLUG, "--verify", str(partial)], routes={}, factory=explode
        )
        self.assertEqual(code, 2)
        self.assertIn(".hermes/skills", err)

    def test_export_apply_without_verify_is_a_usage_error(self):
        code, out, err, _ = self.run_cli(
            ["export", SLUG, "--apply"], routes={}, factory=explode
        )
        self.assertEqual(code, 2)
        self.assertIn("--verify", err)

    def test_a_file_that_is_not_a_tar_is_a_usage_error(self):
        junk = self.directory / "not-a.tar.gz"
        junk.write_text("hello\n", encoding="utf-8")
        code, out, err, _ = self.run_cli(
            ["export", SLUG, "--verify", str(junk)], routes={}, factory=explode
        )
        self.assertEqual(code, 2)
        self.assertIn("not a gzipped tar", err)

    def test_a_tar_that_exits_non_zero_does_not_print_wrote(self):
        """`tar | tar` reports the extractor, so a tar read error still printed
        'wrote'. The program stages the archive as a file and checks its status."""
        home = self.a_home()
        stub = self.directory / "stub"
        stub.mkdir()
        tar = stub / "tar"
        tar.write_text(
            "#!/bin/sh\n"
            "# A tar that fails to read the home (exit 2) but still creates the\n"
            "# final archive, the way GNU tar reports a file that changed.\n"
            "archive=\"\"\n"
            "previous=\"\"\n"
            "create=0\n"
            "for arg in \"$@\"; do\n"
            "  if [ \"$arg\" = \"-cf\" ]; then exit 2; fi\n"
            "  if [ \"$arg\" = \"--create\" ]; then create=1; fi\n"
            "  if [ \"$previous\" = \"--file\" ]; then archive=\"$arg\"; fi\n"
            "  previous=\"$arg\"\n"
            "done\n"
            "if [ \"$create\" = \"1\" ] && [ -n \"$archive\" ]; then : > \"$archive\"; fi\n"
            "exit 0\n",
            encoding="utf-8",
        )
        tar.chmod(0o755)
        result = self.run_export_program(home, path_prefix=stub)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("wrote ", result.stdout)

    def test_the_bundle_carries_a_consistent_kanban_db(self):
        """The task board is copied through SQLite's backup API, not raw beside
        its WAL: the bundled file opens alone and carries the uncheckpointed row."""
        home = self.a_home()
        kanban = home / ".hermes" / "kanban.db"
        writer = sqlite3.connect(kanban)
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE task (id INTEGER PRIMARY KEY, title TEXT)")
        writer.execute("INSERT INTO task (title) VALUES ('only in the WAL at copy time')")
        writer.commit()
        self.assertTrue(
            Path(str(kanban) + "-wal").exists(), "the fixture's row must still be in the WAL"
        )

        result = self.run_export_program(home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        wrote = next(
            line.split(" ", 1)[1].strip()
            for line in result.stdout.splitlines()
            if line.startswith("wrote ")
        )
        with tarfile.open(wrote, "r:gz") as archive:
            names = [name.removeprefix("./") for name in archive.getnames()]
            self.assertNotIn(".hermes/kanban.db-wal", names)
            self.assertNotIn(".hermes/kanban.db-shm", names)
            member = archive.extractfile("./.hermes/kanban.db")
            assert member is not None
            extracted = self.directory / "kanban-copy.db"
            extracted.write_bytes(member.read())
        copy = sqlite3.connect(extracted)
        try:
            count = copy.execute("SELECT count(*) FROM task").fetchone()[0]
        finally:
            copy.close()
        self.assertEqual(count, 1)


# ------------------------------------------------- the backup choice (ODL-964)


class FakeExit:
    """ODL-935's exit, recorded, with the row write the real one makes.

    `odilectl purge --due` is the only caller of `purge.tenant_exit` since
    ODL-982 retired the destroy's backup choices; the exit's own behaviour (the
    key-only prune, the two sub-account DELETEs) is `tests/test_purge`'s
    subject. Here it proves the wiring both ways: `PoolApplyTest` patches it to
    show a destroy never enters it, and `DuePurgeTest` uses it for what the due
    selection passes in and what the row records after.
    """

    def __init__(self, *, reason: str | None = None):
        self.reason = reason
        self.calls: list[dict] = []

    def __call__(self, ctx, *, slug, tenant, backup, repo, db, password_file=None,
                 never_created=False):
        self.calls.append({
            "slug": slug,
            "state": tenant.state,
            "repo": repo,
            "never_created": never_created,
            "backup": dict(backup),
            "password_file": password_file,
        })
        if self.reason:
            raise ProviderError(self.reason)
        if backup.get("subaccount_deleted_at"):
            return result("purge", ctx, ["  purge: already deleted"],
                          already_deleted=True,
                          subaccount_deleted_at=backup["subaccount_deleted_at"])
        at = "2026-11-13T03:06:40Z"
        with state.StateStore.open(db) as writer:
            current = writer.get(slug)
            merged = dict((current.detail or {}).get("backup") or {})
            merged.update({
                "subaccount_deleted_at": at,
                "subaccounts": {
                    "read_only": {"id": 392556, "name": f"odile-{slug}-ro",
                                  "result": "deleted"},
                    "read_write": {"id": 392550, "name": f"odile-{slug}-rw",
                                   "result": "deleted"},
                },
            })
            writer.note(slug, detail={"backup": merged})
        return result("purge", ctx, ["  subaccount: both halves deleted"],
                      subaccount_deleted_at=at)


class ChoicePlanTest(OffboardTest):
    """The plan names the one choice before the first write."""

    def test_keep30_is_the_only_choice_and_names_its_purge_date(self):
        self.activate_row()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual([a["action"] for a in payload["actions"]],
                         ["export.verify", "support.check", "dns.delete",
                          "key.revoke", "state.destroy", "machine.release",
                          "pool.record", "backup.repository", "backup.retain"])
        backup = payload["actions"][-1]
        self.assertEqual(backup["choice"], "keep30")
        self.assertEqual(backup["purge_after"], iso(NOW + 30 * 86400))
        self.assertEqual(payload["backup_choice"], "keep30")
        self.assertEqual(payload["purge_after"], iso(NOW + 30 * 86400))

    def test_keep7_and_purge_are_gone_from_the_destroy_choices(self):
        self.activate_row()
        for retired in ("keep7", "purge"):
            code, out, err, _transport = self.run_cli(
                ["destroy", SLUG, "--skip-export", "--backup-choice", retired, "--json"],
                routes={},
                factory=explode,
            )
            self.assertEqual(code, 2, retired)
            self.assertIn("--backup-choice", out + err, retired)

    def test_copy_is_backup_says_the_backup_is_the_copy_when_one_is_recorded(self):
        self.activate_row()
        self.seed_backup()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        export = json.loads(out)["actions"][0]
        self.assertEqual(
            export["result"],
            "skipped (--skip-export; the A3 backup is the copy of the tenant's data)",
        )

    def test_copy_is_backup_with_no_backup_says_the_data_is_not_copied_anywhere(self):
        """ODL-1035: the measured state — a beat, never a backup."""
        self.activate_row()
        self.seed_heartbeat()  # a live machine whose facts carry no backup
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["backup"]["status"], "no_backup")
        self.assertEqual(
            payload["actions"][0]["result"],
            "skipped (--skip-export; no backup was recorded — the machine's data "
            "is not copied anywhere)",
        )
        retain = payload["actions"][-1]
        self.assertEqual(retain["then"], "nothing recorded to keep")
        self.assertNotIn("deletes it after", retain["then"])
        # The plan's notes follow the same measurement: no repository to leave
        # alone, no timer sentence promising to delete one.
        self.assertTrue(any("no backup was recorded" in note for note in payload["notes"]))
        self.assertFalse(any("encrypted backup is left alone" in note
                             for note in payload["notes"]))

    def test_copy_is_backup_with_no_heartbeat_says_the_data_is_not_copied_anywhere(self):
        """No heartbeat at all: no backup was ever recorded, so the same line."""
        self.activate_row()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["backup"]["status"], "no_heartbeat")
        self.assertEqual(
            payload["actions"][0]["result"],
            "skipped (--skip-export; no backup was recorded — the machine's data "
            "is not copied anywhere)",
        )
        self.assertEqual(payload["actions"][-1]["then"], "nothing recorded to keep")

    def test_skip_export_without_copy_is_backup_keeps_the_never_held_data_line(self):
        """The flag still means what it always meant on the other branch."""
        self.activate_row()
        self.seed_heartbeat()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["actions"][0]["result"], "skipped (--skip-export)")
        self.assertEqual(payload["actions"][-1]["then"], "nothing recorded to keep")

    def test_a_dry_run_writes_nothing(self):
        self.activate_row()
        dns = FakeDNS(RECORD)
        before_rows, before_events = self.rows()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--dry-run", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=dns,
        )
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["dry_run"])
        after_rows, after_events = self.rows()
        self.assertEqual(after_rows, before_rows)
        self.assertEqual(after_events, before_events)
        self.assertEqual(dns.calls, ["GET"])
        self.assertEqual(dns.record, RECORD)
        self.assertEqual(self.pool_rows(), [])


class TextPlanTest(OffboardTest):
    """The human plan's `bundle:` and `backup:` lines name the measured state."""

    def run_text(self, *extra, seed=None):
        self.activate_row()
        self.seed_machine()
        if seed is not None:
            seed()
        return self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", *extra, "--apply"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )

    def test_a_recorded_backup_keeps_todays_text_lines(self):
        code, out, err, _transport = self.run_text(seed=self.seed_backup)
        self.assertEqual(code, 0, err)
        self.assertIn("bundle:     skipped (--skip-export)", out)
        self.assertIn("backup:     kept until", out)
        self.assertNotIn("no backup was recorded", out)

    def test_no_backup_prints_no_copy_and_no_deletion_date(self):
        code, out, err, _transport = self.run_text(seed=self.seed_heartbeat)
        self.assertEqual(code, 0, err)
        self.assertIn(
            "bundle:     skipped (--skip-export; no backup was recorded)", out)
        self.assertIn("backup:     none recorded — nothing to keep", out)
        self.assertNotIn("kept until", out)
        self.assertNotIn("deletes it after", out)
        self.assertNotIn(iso(NOW + offboard.RETENTION_DAYS * 86400), out)

    def test_no_heartbeat_prints_no_copy_and_no_deletion_date(self):
        code, out, err, _transport = self.run_text()
        self.assertEqual(code, 0, err)
        self.assertIn(
            "bundle:     skipped (--skip-export; no backup was recorded)", out)
        self.assertIn("backup:     none recorded — nothing to keep", out)
        self.assertNotIn("kept until", out)
        self.assertNotIn(iso(NOW + offboard.RETENTION_DAYS * 86400), out)


class PoolApplyTest(OffboardTest):
    """One delete: the machine is released, the pool records it, the backup stays."""

    def destroy_with_backup(self, *extra, routes=None, now=None):
        self.activate_row()
        self.seed_machine()
        self.seed_backup()
        return self.run_cli(
            ["destroy", SLUG, "--skip-export", *extra, "--apply", "--json"],
            routes=routes or {("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
            now=now or NOW,
        )

    def test_keep30_writes_purge_after_and_touches_no_pair(self):
        code, out, err, _transport = self.destroy_with_backup(
            "--backup-choice", "keep30")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["backup_choice"], "keep30")
        self.assertEqual(payload["purge_after"], iso(NOW + 30 * 86400))
        tenant = self.rows()[0][SLUG]
        self.assertEqual(tenant.state, "destroyed")
        backup = tenant.detail["backup"]
        self.assertEqual(backup["choice"], "keep30")
        self.assertEqual(backup["status"], "reported")
        self.assertEqual(backup["last_backup_at"], int(NOW) - 60)
        self.assertEqual(backup["purge_after"], iso(NOW + 30 * 86400))
        self.assertNotIn("subaccount_deleted_at", backup)
        self.assertEqual(backup["keep_until"], iso(NOW + offboard.RETENTION_DAYS * 86400))

    def test_a_no_backup_destroy_records_the_status_and_no_backup_date(self):
        """The console's notice branches on the row, so the row must carry it."""
        self.activate_row()
        self.seed_machine()
        self.seed_heartbeat()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        backup = self.rows()[0][SLUG].detail["backup"]
        self.assertEqual(backup["status"], "no_backup")
        self.assertIsNone(backup["last_backup_at"])

    def test_a_no_heartbeat_destroy_records_the_status_and_no_backup_date(self):
        self.activate_row()
        self.seed_machine()
        code, out, err, _transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--copy-is-backup", "--apply", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        backup = self.rows()[0][SLUG].detail["backup"]
        self.assertEqual(backup["status"], "no_heartbeat")
        self.assertIsNone(backup["last_backup_at"])

    def test_the_destroy_runs_no_backup_exit_of_its_own(self):
        """`purge` is the timer's verb now: a destroy never enters it."""
        fake = FakeExit()
        with mock.patch.object(purge, "tenant_exit", fake):
            code, out, err, _transport = self.destroy_with_backup()
        self.assertEqual(code, 0, err)
        self.assertEqual(fake.calls, [], "the destroy ran the BX11 exit")

    def test_the_pool_row_comes_from_the_release_and_is_idempotent(self):
        code, out, err, _transport = self.destroy_with_backup()
        self.assertEqual(code, 0, err)
        pooled = self.pool_rows()
        self.assertEqual(len(pooled), 1)
        self.assertEqual(pooled[0]["server_id"], SERVER_ID)
        self.assertEqual(pooled[0]["hostname"], SLUG)
        self.assertEqual(pooled[0]["state"], "available")
        self.assertEqual(json.loads(pooled[0]["detail"])["reason"], "offboard")

    def test_a_second_destroy_changes_nothing_and_keeps_one_pool_row(self):
        code, out, err, _transport = self.destroy_with_backup()
        self.assertEqual(code, 0, err)
        first = self.rows()[0][SLUG]
        pooled = self.pool_rows()
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--skip-export", "--apply", "--json"],
            routes={("GET", "servers"): [(200, empty_servers())]},
            dns=FakeDNS(),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["already_released"])
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])
        second = self.rows()[0][SLUG]
        self.assertEqual(second.updated_at, first.updated_at,
                         "the second delete moved the destroyed row")
        self.assertEqual(second.detail, first.detail)
        self.assertEqual(self.pool_rows(), pooled)


# ------------------------------------------- ODL-1124: the empty repository


FAKE_SFTP = (
    "#!/usr/bin/python3\n"
    "import glob, json, os, sys\n"
    "from pathlib import Path\n"
    "root = Path(os.environ['FAKE_SFTP_ROOT'])\n"
    "commands = sys.stdin.read().splitlines()\n"
    "with Path(os.environ['FAKE_SFTP_LOG']).open('a', encoding='utf-8') as handle:\n"
    "    handle.write(json.dumps(commands) + '\\n')\n"
    "for raw in commands:\n"
    "    line = raw.strip()\n"
    "    if not line:\n"
    "        continue\n"
    "    if line.startswith('-'):\n"
    "        line = line[1:]\n"
    "    verb, _, rest = line.partition(' ')\n"
    "    rest = rest.strip()\n"
    "    if verb == 'ls':\n"
    "        target = rest.split()[-1]\n"
    "        path = root / target.lstrip('/')\n"
    "        if path.is_dir():\n"
    "            for child in sorted(path.iterdir()):\n"
    "                print('%s/%s' % (target.rstrip('/'), child.name))\n"
    "        else:\n"
    "            print(\"Can't ls: %r not found\" % ('/' + target))\n"
    "    elif verb == 'rm':\n"
    "        for name in glob.glob(str(root / rest.lstrip('/'))):\n"
    "            path = Path(name)\n"
    "            if path.is_file():\n"
    "                path.unlink()\n"
    "    elif verb == 'rmdir':\n"
    "        try:\n"
    "            (root / rest.lstrip('/')).rmdir()\n"
    "        except OSError:\n"
    "            pass\n"
    "sys.exit(0)\n"
)

REPO_HOST = "u728180-sub51.your-storagebox.de"
REPO_URL = "sftp:u728180-sub51@%s:data/restic" % REPO_HOST


class RepositoryFixture(OffboardTest):
    """ODL-1124: destroy inspects the repository and deletes it only if empty."""

    def setUp(self) -> None:
        super().setUp()
        self.store = self.directory / "hetzner"
        self.store.mkdir(mode=0o700)
        pair = provision.BackupPair(
            slug=SLUG, box_id=709870, box_server="u728180.your-storagebox.de",
            subaccount_id=452122, subaccount_username="u728180-sub51",
            subaccount_server=REPO_HOST,
            subaccount_home="tenants/%s" % SLUG,
            readonly_subaccount_id=452125,
            readonly_subaccount_username="u728180-sub2",
            readonly_subaccount_server="u728180-sub2.your-storagebox.de",
            readonly_subaccount_home="tenants/%s/data" % SLUG,
            repo_url=REPO_URL,
            readonly_repo_url="sftp:u728180-sub2@u728180-sub2.your-storagebox.de:restic",
            known_hosts="%s ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureHostKey" % REPO_HOST,
            rw_private_key="[REDACTED PRIVATE KEY]\n",
            ro_private_key="[REDACTED PRIVATE KEY]\n",
            previous_instance="", provisioned_at="2026-11-25T00:00:00Z",
        )
        env_path = self.store / ("odile-%s.env" % SLUG)
        env_path.write_bytes(pair.to_env())
        env_path.chmod(0o600)
        self.bin = self.directory / "bin"
        self.bin.mkdir()
        sftp = self.bin / "sftp"
        sftp.write_text(FAKE_SFTP, encoding="utf-8")
        sftp.chmod(0o755)
        self.log = self.directory / "sftp.jsonl"
        self.sftp_root = self.directory / "box"
        self.sftp_root.mkdir()
        patcher = mock.patch.dict(os.environ, {
            "PATH": "%s:%s" % (self.bin, os.environ.get("PATH", "")),
            "FAKE_SFTP_ROOT": str(self.sftp_root),
            "FAKE_SFTP_LOG": str(self.log),
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_repo(self, *, snapshots: int = 0) -> Path:
        repo = self.sftp_root / "data" / "restic"
        for name in ("keys", "snapshots", "index", "locks"):
            (repo / name).mkdir(parents=True, exist_ok=True)
        # restic lays out all 256 data/<2 hex>/ directories at init.
        for index in range(256):
            (repo / "data" / ("%02x" % index)).mkdir(parents=True, exist_ok=True)
        (repo / "config").write_text("{}\n", encoding="utf-8")
        (repo / "keys" / ("a" * 64)).write_text("key\n", encoding="utf-8")
        (repo / "data" / "ab" / ("b" * 64)).write_text("pack\n", encoding="utf-8")
        for index in range(snapshots):
            (repo / "snapshots" / ("%064x" % (index + 1))).write_text(
                "{}\n", encoding="utf-8")
        return repo

    def destroy_cli(self, *extra, apply: bool = True, routes=None, dns=None):
        self.activate_row()
        self.seed_machine()
        self.seed_backup(repo=REPO_URL)
        argv = ["destroy", SLUG, "--skip-export", "--json", *extra]
        if apply:
            argv.append("--apply")
        return self.run_cli(
            argv,
            routes=routes or {("GET", "servers"): [(200, servers_response())]},
            dns=dns if dns is not None else FakeDNS(RECORD),
            hetzner_dir=str(self.store),
        )

    def commands(self) -> list[str]:
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [command for line in lines for command in json.loads(line)]

    def test_an_empty_repository_is_deleted_and_recorded(self):
        repo = self.make_repo(snapshots=0)
        code, out, err, _transport = self.destroy_cli()
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["repository"]["state"], "empty_deleted")
        self.assertEqual(payload["repository"]["snapshots"], 0)
        self.assertFalse(repo.exists(), "the old-keyed empty repository survived")
        tenant = self.rows()[0][SLUG]
        self.assertEqual(tenant.detail["backup"]["repository"]["state"], "empty_deleted")
        self.assertEqual(tenant.detail["backup"]["repository"]["snapshots"], 0)
        # The dead id is still in detail.released.server_id: the marker ODL-1124
        # reads and the empty_deleted record above tell provision it is fresh.
        self.assertIsNone(tenant.server_id)
        self.assertEqual(tenant.detail["released"]["server_id"], SERVER_ID)
        self.assertTrue(any(command.startswith("-rm ") for command in self.commands()))

    def test_a_repository_with_a_snapshot_is_kept_for_the_rebuild(self):
        repo = self.make_repo(snapshots=1)
        code, out, err, _transport = self.destroy_cli()
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["repository"]["state"], "kept")
        self.assertEqual(payload["repository"]["snapshots"], 1)
        self.assertTrue((repo / "snapshots" / ("%064x" % 1)).is_file())
        tenant = self.rows()[0][SLUG]
        self.assertEqual(tenant.detail["backup"]["repository"]["state"], "kept")
        self.assertEqual(tenant.detail["backup"]["repository"]["snapshots"], 1)
        self.assertEqual(tenant.detail["released"]["server_id"], SERVER_ID)
        self.assertFalse(any(command.startswith("-rm") for command in self.commands()),
                         "a repository with a snapshot was modified")

    def test_the_dry_run_names_the_delete_and_deletes_nothing(self):
        repo = self.make_repo(snapshots=0)
        code, out, err, _transport = self.destroy_cli(apply=False, dns=FakeDNS(RECORD))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["repository"]["state"], "empty")
        self.assertTrue(payload["repository"]["will_delete"])
        action = [a for a in payload["actions"] if a["action"] == "backup.repository"][0]
        self.assertEqual(action["state"], "empty")
        self.assertTrue(action["will_delete"])
        self.assertTrue(repo.is_dir(), "the dry run deleted the repository")
        self.assertFalse(any(command.startswith("-rm") for command in self.commands()),
                         "the dry run issued a delete command")
        self.assertEqual(self.rows()[0][SLUG].state, "invited")


# --------------------------------------------------- the due purge (ODL-964)


class DuePurgeTest(OffboardTest):
    """`purge --due`: the selection, the exit per row, and the retry."""

    def destroyed_row(self, slug: str, *, state_name="destroyed", purge_after=None,
                      deleted_at=None, repo=None, email=None):
        """One machine record in the shape `destroy` leaves behind."""
        backup = {
            "repo": repo if repo is not None else "sftp:odile-backup@backup.odile.fyi:data/restic",
            "snapshot": None,
            "keep_until": "2026-12-13T03:06:40Z",
            "days": 30,
            "choice": "keep30",
        }
        if purge_after is not None:
            backup["purge_after"] = purge_after
        if deleted_at is not None:
            backup["subaccount_deleted_at"] = deleted_at
        stamp = "2026-11-13T00:00:00Z"
        with state.StateStore.open(self.db) as store:
            store.connection.execute(
                "INSERT INTO tenant_state (slug, state, detail, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (slug, state_name, json.dumps({"backup": backup}), stamp, stamp),
            )
            store.connection.commit()
        return backup

    def purge_cli(self, fake, *extra_args, apply=True):
        argv = ["purge", "--due", "--config", str(self.make_config())]
        argv += list(extra_args)
        if apply:
            argv.append("--apply")
        argv.append("--json")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(purge, "tenant_exit", fake):
            code = cli.main(argv, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_due_selection_skips_the_future_the_deleted_and_the_live(self):
        self.destroyed_row("odl-due01", purge_after="2026-11-01T00:00:00Z")
        self.destroyed_row("odl-later", purge_after="2099-01-01T00:00:00Z")
        self.destroyed_row("odl-gone0", purge_after="2026-11-01T00:00:00Z",
                           deleted_at="2026-11-02T00:00:00Z")
        self.destroyed_row("odl-live0", state_name="ready",
                           purge_after="2026-11-01T00:00:00Z")
        self.destroyed_row("odl-old00")  # no purge_after: written before this card
        fake = FakeExit()
        code, out, err = self.purge_cli(fake, "--dry-run", apply=False)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["due"], ["odl-due01"])
        self.assertEqual([c["slug"] for c in fake.calls], [],
                         "a dry run called the exit")
        self.assertEqual(payload["skipped"],
                         [{"slug": "odl-gone0", "reason": "already deleted"}])
        self.assertEqual(payload["not_yet"], 1)

    def test_a_due_row_is_purged_and_a_second_run_is_a_quiet_no_op(self):
        self.destroyed_row("odl-due01", purge_after="2026-11-01T00:00:00Z")
        fake = FakeExit()
        code, out, err = self.purge_cli(fake)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["purged"], ["odl-due01"])
        self.assertEqual(len(fake.calls), 1)
        row = self.rows()[0]["odl-due01"]
        self.assertEqual(row.detail["backup"]["subaccount_deleted_at"],
                         "2026-11-13T03:06:40Z")
        second = FakeExit()
        code, out, err = self.purge_cli(second)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["due"], [])
        self.assertEqual(payload["purged"], [])
        self.assertEqual(second.calls, [], "the second run called the exit again")
        self.assertEqual(self.rows()[0]["odl-due01"].detail["backup"]["subaccount_deleted_at"],
                         "2026-11-13T03:06:40Z")

    def test_a_failure_is_recorded_on_the_row_and_retried_by_the_next_run(self):
        self.destroyed_row("odl-due01", purge_after="2026-11-01T00:00:00Z")
        broken = FakeExit(reason="the box answered 503")
        code, out, err = self.purge_cli(broken)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["failed"], [{"slug": "odl-due01",
                                              "reason": "the box answered 503"}])
        backup = self.rows()[0]["odl-due01"].detail["backup"]
        self.assertEqual(backup["purge_failed"]["reason"], "the box answered 503")
        self.assertNotIn("subaccount_deleted_at", backup)
        # The next run retries it, and the success clears the failure line.
        worked = FakeExit()
        code, out, err = self.purge_cli(worked)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(worked.calls), 1)
        backup = self.rows()[0]["odl-due01"].detail["backup"]
        self.assertEqual(backup["subaccount_deleted_at"], "2026-11-13T03:06:40Z")
        self.assertNotIn("purge_failed", backup)

    def test_a_row_with_no_repository_and_no_store_records_a_terminal_marker(self):
        # ODL-1037: a null-repo row with no store of record is finished, not
        # retried. `purge_skipped` is the terminal marker; no purge_failed.
        self.destroyed_row("odl-norepo", purge_after="2026-11-01T00:00:00Z", repo="")
        fake = FakeExit()
        code, out, err = self.purge_cli(fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(fake.calls, [])
        backup = self.rows()[0]["odl-norepo"].detail["backup"]
        self.assertNotIn("purge_failed", backup)
        self.assertEqual(backup["purge_skipped"]["reason"].split(";")[0],
                         "odl-norepo's backup store of record is missing: "
                         "/root/.odile/hetzner/odile-odl-norepo.env")
        self.assertEqual(backup["purge_after"], "2026-11-01T00:00:00Z")
        database = self.db.read_bytes()
        second = FakeExit()
        code, out, err = self.purge_cli(second)
        self.assertEqual(code, 0, err)
        self.assertEqual(second.calls, [], "the terminal row was retried")
        self.assertEqual(json.loads(out)["skipped"],
                         [{"slug": "odl-norepo", "reason": "terminal: no store of record"}])
        self.assertEqual(self.db.read_bytes(), database)


class OperatorTenantTest(OffboardTest):
    """ODL-1112: `destroy` refuses an operator-owned tenant without the flag."""

    def make_demo(self, *, role: str = "demo") -> None:
        self.activate_row()
        self.seed_machine()
        with state.StateStore.open(self.db) as store:
            store.connection.execute(
                "UPDATE tenant_state SET role = ? WHERE slug = ?", (role, SLUG))
            store.connection.commit()

    def test_a_demo_tenant_is_refused_in_dry_run_and_apply_with_zero_calls(self):
        self.make_demo()
        dns = FakeDNS(RECORD)
        for flags in (
            ["--dry-run"],
            ["--skip-export", "--apply"],
        ):
            with self.subTest(flags=flags):
                code, out, err, transport = self.run_cli(
                    ["destroy", SLUG, "--export", str(self.bundle), *flags],
                    routes={("GET", "servers"): [(200, servers_response())]},
                    dns=dns,
                )
                self.assertEqual(code, 4, out + err)
                self.assertIn("demo", err)
                self.assertIn("--operator-tenant", err)
                self.assertEqual(transport.calls, [], "the provider was called")
                self.assertEqual(dns.calls, [], "DNS was touched")
                tenants, events = self.rows()
                self.assertEqual(tenants[SLUG].state, "invited")
                self.assertEqual(tenants[SLUG].role, "demo")
                self.assertEqual([event.kind for event in events], ["invited"])
                self.assertEqual(self.pool_rows(), [])

    def test_the_flag_lets_the_operator_destroy_its_own_tenant(self):
        self.make_demo()
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--operator-tenant",
             "--dry-run", "--json"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["dry_run"])
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])

    def test_an_account_role_tenant_still_destroys_without_the_flag(self):
        """Only `role != 'account'` is refused; the ordinary path is unchanged."""
        self.activate_row()
        self.seed_machine()
        code, out, err, transport = self.run_cli(
            ["destroy", SLUG, "--export", str(self.bundle), "--dry-run"],
            routes={("GET", "servers"): [(200, servers_response())]},
            dns=FakeDNS(RECORD),
        )
        self.assertEqual(code, 0, err)
        self.assertEqual([call["action"] for call in transport.calls], ["servers"])


if __name__ == "__main__":
    unittest.main()
