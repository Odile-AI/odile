#!/usr/bin/python3
"""Tests for ODL-220: a claim becomes a machine and a ready email.

Hermetic: a fixture provider (the same interface ODL-211 defines), a recorded
Cloudflare transport (the seam ODL-213 already tests through), and a throwaway
SQLite file. No socket except the loopback HTTP server the web-claim test
starts, no live database, no provider or DNS credential.

The tests are organised around the card's three lines:

* a claim creates exactly one VM record and one queued ready email;
* a failed provision leaves no billed resource and a clear state;
* retrying the claim does not create a second VM.

The evidence transcript is:

    /usr/bin/python3 tests/test_claim.py --transcript

The suite is:

    /usr/bin/python3 -m unittest tests.test_claim -v
"""

from __future__ import annotations

import email
from email import policy as email_policy
import http.client
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from dataclasses import replace
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from service_harness import start_on_a_free_port  # noqa: E402
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app  # noqa: E402
try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_claim.py`
    import test_suite_isolation  # noqa: E402

from odilectl import claim, dns, provision, pool, recycle  # noqa: E402
from odilectl import cli as odilectl_cli  # noqa: E402
from odilectl.config import Config  # noqa: E402
from odilectl.errors import ConfigError, ProviderError, UsageError  # noqa: E402
from odilectl.providers.base import Machine, Provider  # noqa: E402
from tests import box_fixture  # noqa: E402

# A real ed25519 public key; the private half was generated for the ODL-211
# fixture and thrown away. A public key is not a secret.
KEY_TEXT = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFh7hQkST5vRDolO3yqwCARRugZahMdc+WgR69JsoXG "
    "odile-fixture@example.com"
)
KEY_TEXT_2 = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIL7Tzl2nYSnGVbP/Vfp9wJwD7q2Wt2mJKT5p8g4oWn7Z "
    "second-fixture@example.com"
)
PRIVATE_KEY = """-----BEGIN OPENSSH PRIVATE KEY-----
[REDACTED PRIVATE KEY]
-----END OPENSSH PRIVATE KEY-----
"""
MALFORMED_KEY = "ssh-ed25519 not-base64 odile-fixture@example.com"

SLUG = "odl-7f3a2c"
IPV4 = "203.0.113.120"
ZONE = "odile.fyi"
ZONE_ID = "fixture-zone-id"
# The account site the invitation email names; the kit prints `<host>/forgot`
# when the operator records it in the config.
ACCOUNT_HOST = "https://test.odile.fyi"
NOW = int(datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc).timestamp())
MACHINE_EXPIRES = int(datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc).timestamp())
RELEASE = "2026.11.1"
# The re-ordered machine's pin (ODL-947): a rebuild under a newer release, so
# the web row written `COALESCE` at the first order has to be moved, not kept.
NEXT_RELEASE = "2026.12.0"
# What the provider claims its machine booted. ODL-398's rule: an observation,
# never an instruction — the pin's `provision_release` is the only source.
PROVIDER_RELEASE = "2026.09.9"
MEASUREMENT = "ab" * 48
# The seed service's config, cut to the keys `build_seed` reads: the pair
# itself never comes from here (it is the file the claim wrote).
SEED_CONFIG = {
    "mail_relay": {"host": "smtp.example.invalid", "port": 587,
                   "username": "tenant@example.invalid", "secret": "relay-fixture",
                   "tls_ca": "-----BEGIN CERTIFICATE-----\nfixture\n-----END CERTIFICATE-----\n"},
    "model": "near/llama-fixture",
    "support_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAISupportKeyFixture",
    "backup_repo_url": "sftp:fallback@example.invalid:/tenants/{slug}/restic",
    "hermes_version": "0.23.0",
    "near_api_key": "sk-fixture" + "-not-a-real-key",
}
SEED_IDENTITY = (b"fixture-seed-signing-key", b"fixture-seed-certificate")


def ready_answer(measurement: str = MEASUREMENT):
    """The machine answered at its own name: the probe the workers inject.

    ODL-947: `ready` is the machine's own `/attestation` + `/verify` answer,
    not the provider's `active`. Tests use this stand-in; the network shape is
    pinned in tests/test_ready_path.py.
    """
    def probe(domain: str, slug: str):
        from odilectl.health import GuestAnswer

        return GuestAnswer(slug=slug, host="%s.%s" % (slug, domain),
                           measurement=measurement, release=RELEASE,
                           verify_bytes=50000, checked_at="2026-11-24T08:49:07Z")
    return probe


def waiting_answer(domain: str, slug: str):
    """The guest half is not up yet: the provider says active, the page does not."""
    return None



def at(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, timezone.utc)


def draw_sequence(*slugs: str):
    """A stand-in for ``dns.secrets``: each ``new_slug`` call draws one slug.

    ``new_slug`` asks ``secrets.choice`` for an adjective and a noun and
    ``secrets.randbelow`` for the two-digit suffix, in that order per draw. The
    real function still runs, including its ``taken`` predicate, so a caller
    that omits the predicate returns the first (unwanted) slug.
    """
    fake = mock.Mock()
    fake.choice.side_effect = [
        word for slug in slugs for word in slug.rsplit("-", 1)[0].split("-")
    ]
    fake.randbelow.side_effect = [int(slug.rsplit("-", 1)[1]) for slug in slugs]
    return fake


def seed_retired_slug(con: sqlite3.Connection, retired: str, kept: str) -> None:
    """One reslugged tenant: its ``tenant_state.detail`` records ``retired``."""
    detail = {
        "previous_slug": retired,
        "previous_slugs": [retired],
        "reslug": {
            "at": "2026-12-31T10:00:00Z",
            "from": retired,
            "to": kept,
            "reason": "ACME certificate limit",
            "previous_slug": retired,
            "old_pair": None,
        },
    }
    con.execute(
        "INSERT INTO tenant_state (slug, state, detail, created_at, updated_at)"
        " VALUES (?, 'destroyed', ?, ?, ?)",
        (kept, json.dumps(detail), "2026-12-31T10:00:00Z", "2026-12-31T10:00:00Z"),
    )
    con.commit()


# --------------------------------------------------------------------- fixtures


class FixtureProvider(Provider):
    """The ODL-211 interface, in memory: one create, one poll, one list."""

    name = "fixture"

    def __init__(self, *, fail_poll: bool = False, fail_create: bool = False,
                 ipv4: str = IPV4, expires_at: int = MACHINE_EXPIRES,
                 measured_release: str | None = PROVIDER_RELEASE) -> None:
        self.machines: dict[str, Machine] = {}
        self.calls: list[tuple] = []
        self.created = 0
        self.fail_poll = fail_poll
        self.fail_create = fail_create
        self.ipv4 = ipv4
        self.expires_at = expires_at
        self.measured_release = measured_release

    def create(self, spec) -> Machine:
        self.calls.append(("create", spec.hostname, spec.ssh_key))
        if self.fail_create:
            raise ProviderError("fixture: no stock")
        self.created += 1
        server_id = f"srv-fixture{self.created:04d}"
        detail = (
            {"measured_release": self.measured_release}
            if self.measured_release is not None else {}
        )
        machine = Machine(
            server_id=server_id,
            hostname=spec.hostname,
            state="pending",
            plan_id=spec.plan_id,
            expires_at=self.expires_at,
            raw_status="deploying",
            detail=detail,
        )
        self.machines[server_id] = machine
        return machine

    def poll(self, server_id: str, *, timeout: float = 900.0,
             interval: float = 10.0) -> Machine:
        self.calls.append(("poll", server_id))
        machine = self.machines[server_id]
        if self.fail_poll:
            self.machines[server_id] = replace(
                machine, state="failed", raw_status="failed"
            )
            raise ProviderError("fixture: the build failed")
        machine = replace(
            machine, state="active", ipv4=self.ipv4, raw_status="active"
        )
        self.machines[server_id] = machine
        return machine

    def power(self, server_id: str, action: str) -> Machine:
        raise NotImplementedError("the claim pipeline never powers a machine")

    def terminate(self, server_id: str) -> bool:
        self.calls.append(("terminate", server_id))
        machine = self.machines.get(server_id)
        if machine is None:
            return False
        self.machines[server_id] = replace(
            machine, state="terminated", ipv4=None, raw_status="terminated"
        )
        return True

    def list(self) -> list[Machine]:
        return list(self.machines.values())

    def rename(self, server_id: str, hostname: str) -> Machine:
        self.calls.append(("rename", server_id, hostname))
        machine = replace(self.machines[server_id], hostname=hostname)
        self.machines[server_id] = machine
        return machine

    def live(self) -> list[Machine]:
        return [m for m in self.machines.values() if m.state not in ("terminated", "failed")]


class CloudflareFixture:
    """A tiny stateful Cloudflare: enough of the API for A records, no socket."""

    def __init__(self) -> None:
        self.records: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_create = False
        self._next = 0

    def _ok(self, result):
        return 200, json.dumps({"success": True, "result": result, "errors": []}).encode()

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None):
        parts = urllib.parse.urlsplit(url)
        path = parts.path.replace("/client/v4", "")
        query = urllib.parse.parse_qs(parts.query)
        self.calls.append((method, path))
        if method == "GET" and path == "/zones":
            return self._ok([{"id": ZONE_ID, "name": ZONE}])
        if method == "GET" and path == f"/zones/{ZONE_ID}/dns_records":
            name = query.get("name", [""])[0]
            rows = [
                row for row in self.records.values()
                if row["type"] == "A" and row["name"].lower() == name.lower()
            ]
            return self._ok(rows)
        if method == "POST" and path == f"/zones/{ZONE_ID}/dns_records":
            assert body is not None
            if self.fail_create:
                return 400, json.dumps({
                    "success": False, "result": None,
                    "errors": [{"message": "fixture: DNS write refused"}],
                }).encode()
            self._next += 1
            row = json.loads(body)
            row["id"] = f"rec-{self._next}"
            self.records[row["id"]] = row
            return self._ok(row)
        if method == "PATCH" and path.startswith(f"/zones/{ZONE_ID}/dns_records/"):
            assert body is not None
            record_id = path.rsplit("/", 1)[1]
            row = json.loads(body)
            row["id"] = record_id
            self.records[record_id] = row
            return self._ok(row)
        if method == "DELETE" and path.startswith(f"/zones/{ZONE_ID}/dns_records/"):
            record_id = path.rsplit("/", 1)[1]
            self.records.pop(record_id, None)
            return self._ok({"id": record_id})
        return 404, json.dumps({
            "success": False, "result": None,
            "errors": [{"message": f"no fixture route for {method} {path}"}],
        }).encode()


# --------------------------------------------------------------------- base


class ClaimBase(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-claim-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.db_path = self.directory / "waitlist.db"
        self.outbox_path = self.directory / "outbox"
        self.config_path = self.directory / "config.yaml"
        # The release pin is a fixture file, not the repo's: a test that a
        # provider's measured_release is ignored must control both sources.
        self.pin_path = self.directory / "odile-verify.pin"
        self.write_pin()
        # ODL-924's pair: every claim provision now mints the BX11 sub-account
        # pair before the order, so the box API, `ssh-keygen`, the host-key
        # scan and the key install are the same four seams tests/test_seed.py
        # uses. This test's own store-of-record directory backs its own fake
        # box, so no other test's tenants are visible.
        self.hetzner_store = self.directory / "hetzner"
        self.hetzner_keys = self.directory / "keys"
        self.seed_pairs = self.directory / "seed-backup-pairs.json"
        self.hetzner_token = self.directory / "hetzner-api-token"
        self.hetzner_token.write_text("fixture-box-token\n", encoding="utf-8")
        self.hetzner_token.chmod(0o600)
        self.write_config()
        self.config = Config.load(self.config_path)
        self.lock = self.directory / "recycle.lock"
        patcher = mock.patch.object(claim.pool_module, "LOCK_PATH", self.lock)
        patcher.start()
        self.addCleanup(patcher.stop)
        box_fixture.patchers(self)
        self.con = claim.open_db(self.db_path)
        self.addCleanup(self.con.close)
        self.cloud = CloudflareFixture()
        self.dns_client = dns.CloudflareDNS(
            "fixture-dns-token", ZONE, zone_id=ZONE_ID, transport=self.cloud
        )
        # The claim worker's default probe is the machine's own answer. A test
        # of the waiting state passes `guest_probe=waiting_answer`; patching
        # the default keeps every existing order test on the ready path.
        patcher = mock.patch.object(claim, "_default_guest_probe", ready_answer())
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_pin(self, release: str | None = RELEASE) -> None:
        """A fixture pin; `release=None` leaves `provision_release` out."""
        document: dict = {"schema": 2, "measurement": MEASUREMENT, "releases": {}}
        if release is not None:
            document["provision_release"] = release
            document["releases"][release] = {}
        self.pin_path.write_text(json.dumps(document), encoding="utf-8")

    def write_config(self, **overrides) -> None:
        values = {
            "provider": "servury",
            "reseller_key": "fixture-reseller-key",
            "dns_token": "fixture-dns-token",
            "dns_zone": ZONE,
            "dns_zone_id": ZONE_ID,
            "default_plan_id": "113",
            "default_days": "31",
            "default_plan_name": "Blackbox Plus",
            "state_db": str(self.db_path),
            "outbox": str(self.outbox_path),
            "alert_email": "ops@example.com",
            "backup_repo": "sftp://backup@example.invalid/odile/{slug}",
            "release_pin": str(self.pin_path),
            # ODL-398: only the pin is a source. A stale `release:` key left
            # in the file must not win over the pin's provision_release.
            "release": PROVIDER_RELEASE,
            "expected_measurement": MEASUREMENT,
            # ODL-924: the BX11 pair's four paths. The claim path mints and
            # records the pair before the order, exactly as `provision` does.
            "hetzner_box_id": "709870",
            "hetzner_token": str(self.hetzner_token),
            "hetzner_dir": str(self.hetzner_store),
            "hetzner_keys": str(self.hetzner_keys),
            "seed_backup_pairs": str(self.seed_pairs),
        }
        values.update(overrides)
        self.config_path.write_text(
            "".join(f"{key}: {value}\n" for key, value in values.items() if value is not None),
            encoding="utf-8",
        )
        self.config_path.chmod(0o600)

    def paid_claim(self) -> claim.IssuedClaim:
        issued = self.issue()
        self.accept(issued)
        return issued

    def issue(self, *, plan: str | None = "Blackbox Plus", now: int = NOW) -> claim.IssuedClaim:
        return claim.issue_claim(
            self.con, "ada@example.com", plan=plan, slug=SLUG, now=at(now)
        )

    def accept(self, issued: claim.IssuedClaim, *, key: str = KEY_TEXT,
               now: int = NOW) -> claim.ClaimResult:
        return claim.accept(self.con, issued.token, key, now=at(now))

    def provision(self, provider: FixtureProvider, *, now: int = NOW,
                  slug: str = SLUG, guest_probe=None) -> claim.ProvisionResult:
        return claim.provision_tenant(
            self.con,
            slug,
            provider=provider,
            config=self.config,
            dns_client=self.dns_client,
            outbox=claim.ReadyOutbox(self.outbox_path),
            now=now,
            interval=0.0,
            guest_probe=guest_probe,
        )

    def ready_files(self) -> list[Path]:
        directory = self.outbox_path / "ready"
        return sorted(directory.iterdir()) if directory.exists() else []

    def alerts(self) -> list[dict]:
        path = self.outbox_path / "alerts.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def events(self) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM events ORDER BY id").fetchall()

    def tenant(self) -> sqlite3.Row:
        return self.con.execute("SELECT * FROM tenants WHERE slug = ?", (SLUG,)).fetchone()

    def spine_release(self) -> str | None:
        return self.con.execute(
            "SELECT release FROM tenant_state WHERE slug = ?", (SLUG,)
        ).fetchone()["release"]

    def state(self) -> str:
        return self.con.execute(
            "SELECT state FROM tenant_state WHERE slug = ?", (SLUG,)
        ).fetchone()["state"]


# --------------------------------------------------------------------- schema


class SchemaTests(ClaimBase):
    def test_open_db_creates_the_additive_tables_and_is_idempotent(self) -> None:
        tables = {
            row[0] for row in self.con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertLessEqual(
            {"waitlist", "tenants", "claims", "events", "grants",
             "seed_tokens", "tenant_state", "tenant_state_events"},
            tables,
        )
        claim.open_db(self.db_path).close()
        again = {
            row[0] for row in self.con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertEqual(tables, again)

    def test_the_service_boot_creates_the_same_tables(self) -> None:
        path = self.directory / "boot.db"
        original = app.DB_PATH
        app.DB_PATH = str(path)
        try:
            app.init_db()
        finally:
            app.DB_PATH = original
        con = sqlite3.connect(path)
        try:
            tables = {
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            con.close()
        self.assertLessEqual({"tenants", "claims", "seed_tokens", "tenant_state"}, tables)

    def test_claim_status_reads_a_tenant_row_that_predates_the_release_column(self) -> None:
        """`claim status` is read-only; it must not require the v3 migration."""
        issued = self.issue()
        self.accept(issued)
        self.con.execute("ALTER TABLE tenants DROP COLUMN release")
        self.con.commit()
        status = claim.tenant_status(
            self.con, SLUG, outbox=claim.ReadyOutbox(self.outbox_path)
        )
        self.assertIsNone(status["release"])

    def test_no_private_key_or_password_column(self) -> None:
        banned = re.compile(r"pass(word|phrase)?|private|secret", re.I)
        columns = [row[1] for row in self.con.execute("PRAGMA table_info(tenants)")]
        for column in columns:
            self.assertIsNone(banned.search(column), f"tenants.{column} stores a secret")
        self.assertIn("ssh_public_key", columns)
        self.assertIn("setup_token_hash", columns)


# --------------------------------------------------------------------- invite


class InviteTests(ClaimBase):
    def test_an_invite_creates_one_tenant_and_one_claim_token(self) -> None:
        issued = self.issue()
        tenant = self.tenant()
        self.assertEqual(tenant["state"], "invited")
        self.assertEqual(tenant["email"], "ada@example.com")
        self.assertEqual(tenant["plan"], "Blackbox Plus")
        self.assertEqual(len(self.con.execute("SELECT * FROM claims").fetchall()), 1)
        stored = self.con.execute("SELECT token_hash FROM claims").fetchone()[0]
        self.assertEqual(stored, claim.hash_token(issued.token))
        self.assertNotIn(issued.token, stored)
        self.assertEqual(
            self.con.execute("SELECT state FROM tenant_state").fetchone()[0], "invited"
        )
        self.assertEqual([row["kind"] for row in self.events()], ["invited"])

    def test_a_reinvite_reuses_the_tenant_and_revokes_the_old_token(self) -> None:
        first = self.issue()
        second = claim.issue_claim(
            self.con, "Ada@Example.com", plan="Blackbox Plus", now=at(NOW + 60)
        )
        self.assertTrue(second.reissued)
        self.assertEqual(second.slug, first.slug)
        self.assertEqual(self.con.execute("SELECT count(*) FROM tenants").fetchone()[0], 1)
        self.assertIsNotNone(
            self.con.execute(
                "SELECT used_at FROM claims WHERE token_hash = ?",
                (claim.hash_token(first.token),),
            ).fetchone()[0]
        )
        self.assertIsNone(
            self.con.execute(
                "SELECT used_at FROM claims WHERE token_hash = ?",
                (claim.hash_token(second.token),),
            ).fetchone()[0]
        )
        self.accept(second, now=NOW + 120)
        with self.assertRaises(claim.ClaimRefused) as refused:
            self.accept(first, now=NOW + 180)
        self.assertEqual(refused.exception.status, 409)

    def test_a_bad_email_is_refused(self) -> None:
        with self.assertRaises(claim.ClaimRefused) as refused:
            claim.issue_claim(self.con, "not-an-address", now=at(NOW))
        self.assertEqual((refused.exception.status, refused.exception.reason),
                         (422, "bad_email"))
        self.assertEqual(self.con.execute("SELECT count(*) FROM tenants").fetchone()[0], 0)

    def test_an_invite_refuses_a_settled_tenant(self) -> None:
        self.issue()
        self.con.execute("UPDATE tenants SET state = 'active' WHERE slug = ?", (SLUG,))
        self.con.commit()
        with self.assertRaises(claim.ClaimRefused) as refused:
            self.issue()
        self.assertEqual(refused.exception.reason, "already_settled")


class RetiredSlugDrawTests(ClaimBase):
    """ODL-1128 follow-up: an invite draw never reuses a reslug-retired slug.

    `StateStore.reslug` moves every row off the old hostname and records it in
    `tenant_state.detail.previous_slugs`; `state.slug_taken` is what refuses
    it. A draw that forgets the predicate inserts a fresh tenant under the old
    hostname, which carries the exhausted CA certificate history.
    """

    RETIRED = "easy-salmon-54"
    KEPT = "brave-otter-77"
    FRESH = "safe-cabin-02"

    def test_a_drawn_invite_skips_a_reslug_retired_slug(self) -> None:
        seed_retired_slug(self.con, self.RETIRED, self.KEPT)
        with mock.patch.object(dns, "secrets", draw_sequence(self.RETIRED, self.FRESH)):
            issued = claim.issue_claim(
                self.con, "ada@example.com", plan="Blackbox Plus", now=at(NOW)
            )
        self.assertEqual(issued.slug, self.FRESH)
        tenants = self.con.execute(
            "SELECT slug FROM tenants WHERE email = ?", ("ada@example.com",)
        ).fetchall()
        self.assertEqual([row[0] for row in tenants], [self.FRESH])
        state_row = self.con.execute(
            "SELECT state FROM tenant_state WHERE slug = ?", (self.FRESH,)
        ).fetchone()
        self.assertIsNotNone(state_row)
        self.assertEqual(state_row[0], "invited")
        # Nothing was written under the retired hostname, in any slug-keyed
        # table or in the tenant-keyed ledgers.
        for table in ("tenants", "tenant_state", "tenant_state_events"):
            self.assertEqual(
                self.con.execute(
                    f"SELECT count(*) FROM {table} WHERE slug = ?", (self.RETIRED,)
                ).fetchone()[0],
                0,
                table,
            )
        for joined in ("claims", "events"):
            self.assertEqual(
                self.con.execute(
                    f"SELECT count(*) FROM {joined} AS x"
                    " JOIN tenants AS t ON t.id = x.tenant_id WHERE t.slug = ?",
                    (self.RETIRED,),
                ).fetchone()[0],
                0,
                joined,
            )


# --------------------------------------------------------------------- accept


class AcceptTests(ClaimBase):
    def test_a_valid_key_claims_the_tenant_and_spends_the_token(self) -> None:
        issued = self.issue()
        result = self.accept(issued)
        tenant = self.tenant()
        self.assertFalse(result.replay)
        self.assertEqual(tenant["state"], "claimed")
        self.assertEqual(tenant["ssh_public_key"], KEY_TEXT)
        self.assertEqual(tenant["claimed_at"], "2026-11-09T12:00:00Z")
        self.assertIsNotNone(
            self.con.execute("SELECT used_at FROM claims").fetchone()[0]
        )
        self.assertEqual(
            self.con.execute("SELECT state FROM tenant_state").fetchone()[0], "claimed"
        )
        kinds = [row["kind"] for row in self.events()]
        self.assertEqual(kinds, ["invited", "claimed"])
        self.assertEqual(
            json.loads(self.events()[-1]["detail"])["key_fingerprint"],
            result.key_fingerprint,
        )
        self.assertTrue(result.key_fingerprint.startswith("SHA256:"))

    def test_the_fingerprint_matches_ssh_keygen(self) -> None:
        if shutil.which("ssh-keygen") is None:
            self.skipTest("ssh-keygen is not installed")
        path = self.directory / "key.pub"
        path.write_text(KEY_TEXT + "\n", encoding="utf-8")
        out = subprocess.run(
            ["ssh-keygen", "-lf", str(path)], capture_output=True, text=True, check=True
        ).stdout
        self.assertIn(claim.ssh_fingerprint(KEY_TEXT), out)

    def test_a_private_key_is_refused_before_the_token_is_spent(self) -> None:
        # The fixture is the redaction marker between real OpenSSH markers: no
        # key body in the tree, and `ssh-keygen -lf` still rejects the block.
        self.assertIn("[REDACTED PRIVATE KEY]", PRIVATE_KEY)
        issued = self.issue()
        with self.assertRaises(claim.ClaimRefused) as refused:
            self.accept(issued, key=PRIVATE_KEY)
        self.assertEqual((refused.exception.status, refused.exception.reason),
                         (422, "bad_key"))
        self.assertIsNone(self.con.execute("SELECT used_at FROM claims").fetchone()[0])
        self.assertEqual(self.tenant()["state"], "invited")

    def test_a_malformed_key_is_refused(self) -> None:
        issued = self.issue()
        with self.assertRaises(claim.ClaimRefused) as refused:
            self.accept(issued, key=MALFORMED_KEY)
        self.assertEqual(refused.exception.status, 422)
        self.assertIsNone(self.con.execute("SELECT used_at FROM claims").fetchone()[0])

    def test_an_unknown_token_is_refused(self) -> None:
        with self.assertRaises(claim.ClaimRefused) as refused:
            claim.accept(self.con, "0" * 48, KEY_TEXT, now=at(NOW))
        self.assertEqual((refused.exception.status, refused.exception.reason),
                         (404, "unknown_claim"))

    def test_an_expired_token_is_refused(self) -> None:
        issued = self.issue()
        with self.assertRaises(claim.ClaimRefused) as refused:
            claim.accept(self.con, issued.token, KEY_TEXT,
                         now=at(NOW + 8 * 24 * 3600))
        self.assertEqual((refused.exception.status, refused.exception.reason),
                         (410, "expired"))
        self.assertIsNone(self.con.execute("SELECT used_at FROM claims").fetchone()[0])

    def test_the_same_key_replays_and_a_different_key_is_refused(self) -> None:
        issued = self.issue()
        first = self.accept(issued)
        second = self.accept(issued, now=NOW + 60)
        self.assertTrue(second.replay)
        self.assertEqual(second.slug, first.slug)
        self.assertEqual(len([r for r in self.events() if r["kind"] == "claimed"]), 1)
        with self.assertRaises(claim.ClaimRefused) as refused:
            self.accept(issued, key=KEY_TEXT_2, now=NOW + 120)
        self.assertEqual((refused.exception.status, refused.exception.reason),
                         (409, "already_used"))
        self.assertEqual(self.tenant()["ssh_public_key"], KEY_TEXT)


# --------------------------------------------------------------------- provision


class ProvisionTests(ClaimBase):
    def test_one_claim_creates_one_machine_and_one_queued_email(self) -> None:
        issued = self.paid_claim()
        provider = FixtureProvider()
        result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.created)
        self.assertEqual([call for call in provider.calls if call[0] == "create"], [
            ("create", SLUG, KEY_TEXT)
        ])
        self.assertEqual(len(provider.machines), 1)
        machine = provider.machines["srv-fixture0001"]
        self.assertEqual(machine.state, "active")
        self.assertEqual(len(provider.live()), 1)

        tenant = self.tenant()
        self.assertEqual(tenant["state"], "provisioned")
        self.assertEqual(tenant["server_id"], "srv-fixture0001")
        self.assertEqual(tenant["ipv4"], IPV4)
        self.assertEqual(tenant["expires_at"], "2026-12-11T12:00:00Z")

        # DNS: the A record exists, DNS-only, with the provisioning TTL.
        self.assertEqual(len(self.cloud.records), 1)
        record = next(iter(self.cloud.records.values()))
        self.assertEqual(record["name"], f"{SLUG}.{ZONE}")
        self.assertEqual(record["content"], IPV4)
        self.assertEqual(record["ttl"], dns.PROVISION_TTL)
        self.assertFalse(record["proxied"])

        # One live setup token, bound to the machine, only its hash at rest.
        tokens = self.con.execute("SELECT * FROM seed_tokens").fetchall()
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0]["instance_id"], "srv-fixture0001")
        self.assertIsNone(tokens[0]["used_at"])
        self.assertEqual(tenant["setup_token_hash"], tokens[0]["token_hash"])

        # One queued ready email with the kit attached.
        files = self.ready_files()
        self.assertEqual(len([p for p in files if p.suffix == ".eml"]), 1)
        self.assertIsNotNone(result.email_path)
        queued = email.message_from_bytes(
            Path(result.email_path).read_bytes(), policy=email_policy.default
        )
        self.assertEqual(queued["To"], "ada@example.com")
        self.assertEqual(queued["Subject"], claim.READY_SUBJECT)
        self.assertEqual(queued["From"], claim.READY_SENDER)
        body = queued.get_body(preferencelist=("plain",)).get_content()
        # ODL-1017 (D1-A): the mail is the address, the one sign-in line and
        # the guide — no report link, measurement, PASS or reset line.
        self.assertIn(f"Your machine is ready: https://{SLUG}.{ZONE}", body)
        self.assertNotIn(f"https://{SLUG}.{ZONE}/verify", body)
        self.assertNotIn("Measurement ", body)
        self.assertIn(f"The first-visit guide is at {claim.READY_GUIDE_URL}", body)
        self.assertEqual(
            len(
                [
                    line
                    for line in body.splitlines()
                    if line.startswith("Sign in:")
                ]
            ),
            1,
        )
        self.assertEqual(
            [line for line in body.splitlines() if line.startswith("Open ")], []
        )
        for old in ("IPv4", "Host ", "Release ", "Setup token", "ssh",
                    "passphrase", "encrypt", "unlock", "installer", "scp", "shred"):
            self.assertNotIn(old, body)
        kit_text = Path(result.kit_path).read_text(encoding="utf-8")
        # B-once (ODL-925): the email names the tokenless page and the password
        # chosen at registration; no first-visit link carries the setup token.
        self.assertIn(
            f"Sign in: https://{SLUG}.{ZONE}/first-visit — the password you chose "
            "when you registered.", body)
        # The PASS sentence and D-10's "That password opens" line left with
        # ODL-1017; the mail no longer explains the report.
        self.assertEqual(body.count("PASS"), 0)
        self.assertNotIn("Check the report", body)
        self.assertEqual(body.count("first-visit?t="), 0)
        self.assertEqual(body.count("?t="), 0)
        self.assertNotIn("Set your sign-in", body)
        self.assertEqual(tokens[0]["token_hash"], tenant["setup_token_hash"])
        attachments = list(queued.iter_attachments())
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments[0].get_filename(),
                         f"odile-{SLUG}-recovery-kit.txt")
        attached = attachments[0].get_payload(decode=True).decode("utf-8")
        self.assertEqual(kit_text, attached)
        # The attached kit names the same tokenless page and never prints the
        # setup token: its two jobs are the seed exchange and the rebuild seal.
        self.assertIn(f"Open https://{SLUG}.{ZONE}/first-visit.",
                      " ".join(kit_text.split()))
        self.assertNotIn("?t=", kit_text)
        self.assertNotIn("Set your sign-in", kit_text)
        self.assertNotIn("Setup token:", kit_text)
        self.assertNotIn("Token expires", kit_text)
        for old in ("ssh", "scp", "ssh-keygen", "passphrase", "installer",
                    "shred", "~/.ssh"):
            self.assertNotIn(old, kit_text.lower())
        # The kit reads check -> sign in (the decided order) and the masthead
        # is sentence case.
        self.assertLess(kit_text.index("Before you sign in"),
                        kit_text.index("\nThe first sign-in\n"))
        self.assertTrue(kit_text.startswith(f"Odile recovery kit — {SLUG}\n"))
        self.assertNotIn("ODILE RECOVERY KIT", kit_text)
        self.assertRegex(kit_text, rf"(?m)^Measurement:\s+{MEASUREMENT}$")
        self.assertRegex(kit_text, r"(?m)^Machine ID:\s+srv-fixture0001$")
        self.assertIn(f"Machine:                {SLUG}", kit_text)
        self.assertIn(f"IP address:             {IPV4}", kit_text)
        self.assertEqual(os.stat(result.kit_path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(result.email_path).st_mode & 0o777, 0o600)

        # The state spine says the machine now waits for its first boot.
        self.assertEqual(
            self.con.execute("SELECT state FROM tenant_state").fetchone()[0],
            "first_boot",
        )
        steps = [json.loads(row["detail"]).get("step") for row in self.events()]
        self.assertEqual(steps, [None, None, "vm", "ready"])

    def test_the_claim_records_the_pin_release_not_the_providers(self) -> None:
        """ODL-398: the pin's provision_release is recorded with the tenant.

        The provider's `measured_release` is visible in the order's detail and
        must never become the tenant's release: only the pin (and later the
        guest's heartbeat) is a source.
        """
        self.paid_claim()
        provider = FixtureProvider()  # reports measured_release 2026.09.9
        result = self.provision(provider)
        self.assertTrue(result.ok, result.reason)

        self.assertEqual(result.machine["detail"]["measured_release"], PROVIDER_RELEASE)
        # The web row ODL-232 reads for the ready email's pinned release id.
        self.assertEqual(self.tenant()["release"], RELEASE)
        # The state row `odilectl status` reads for the intended release.
        state = self.con.execute(
            "SELECT release FROM tenant_state WHERE slug = ?", (SLUG,)
        ).fetchone()
        self.assertEqual(state["release"], RELEASE)
        self.assertNotEqual(self.tenant()["release"], PROVIDER_RELEASE)

        kit_text = Path(result.kit_path).read_text(encoding="utf-8")
        self.assertRegex(kit_text, rf"(?m)^Release:\s+{re.escape(RELEASE)}$")
        facts = json.loads(
            Path(result.email_path).with_suffix(".json").read_text(encoding="utf-8")
        )
        self.assertEqual(facts["release"], RELEASE)

        # A second run with a different provider report is the same success
        # and never rewrites the release the machine was ordered under.
        again = FixtureProvider(measured_release="2026.12.0")
        replay = self.provision(again, now=NOW + 60)
        self.assertTrue(replay.skipped)
        self.assertEqual(self.tenant()["release"], RELEASE)
        self.assertEqual(
            self.con.execute(
                "SELECT release FROM tenant_state WHERE slug = ?", (SLUG,)
            ).fetchone()["release"],
            RELEASE,
        )

    def test_a_rebuild_orders_the_new_release_on_both_rows(self) -> None:
        """ODL-947: a rebuilt machine's pin moves the web row too.

        The shape is a rebuild: the first machine is destroyed, the spine row
        is reopened (its machine columns and detail go, so no boot record
        survives), and the worker orders the replacement under a newer pin. The
        web row's release was written `COALESCE` at the first order and nothing
        after it touches the column, so the state advance is the write that has
        to bring the two rows together. Until this card it did not: the gate
        skipped a spine row that already had a release, which `store.provision`
        had just set to the new pin, and the account page, the ready mail and
        the daily brief kept reading the dead machine's release.
        """
        from odilectl.state import StateStore

        self.paid_claim()
        first = self.provision(FixtureProvider())
        self.assertTrue(first.ok, first.reason)
        self.assertEqual(self.tenant()["release"], RELEASE)
        self.assertEqual(self.spine_release(), RELEASE)

        store = StateStore(self.con)
        store.destroy(SLUG, reason="the fixture machine died")
        store.reopen(SLUG, reason="replacement machine")
        self.assertEqual(self.state(), "claimed")
        # The operator marks the dead machine on the web row: it is no longer a
        # ready tenant, so the worker orders rather than skips.
        self.con.execute("UPDATE tenants SET state = 'churned' WHERE slug = ?", (SLUG,))
        self.con.commit()
        self.write_pin(release=NEXT_RELEASE)

        second = self.provision(FixtureProvider(ipv4="203.0.113.121"), now=NOW + 600)
        self.assertTrue(second.ok, second.reason)
        self.assertFalse(second.skipped)

        self.assertEqual(self.tenant()["release"], NEXT_RELEASE)
        self.assertEqual(self.spine_release(), NEXT_RELEASE)
        assert second.email_path is not None
        facts = json.loads(
            Path(second.email_path).with_suffix(".json").read_text(encoding="utf-8")
        )
        self.assertEqual(facts["release"], NEXT_RELEASE)

    def test_a_repeat_provision_agrees_the_rows_on_the_spine(self) -> None:
        """ODL-947: the skip path never replays the web row's stale release.

        A rebuild can leave the web row on the dead machine's release (the
        `COALESCE` order write) while the spine names the new order. A re-run
        of provision skips — the machine is ordered and the ready mail queued —
        and the skip path re-advances the state. The spine's release is the
        newer record, so it is the value the web row converges to; passing the
        web row's value as the order's release would walk the spine backwards.
        """
        self.paid_claim()
        first = self.provision(FixtureProvider())
        self.assertTrue(first.ok, first.reason)
        # The shape to repair: the spine has the new order, the web row the
        # dead machine's release.
        self.con.execute("UPDATE tenants SET release = ? WHERE slug = ?", (RELEASE, SLUG))
        self.con.execute(
            "UPDATE tenant_state SET release = ? WHERE slug = ?", (NEXT_RELEASE, SLUG)
        )
        self.con.commit()

        replay = self.provision(FixtureProvider(), now=NOW + 60)
        self.assertTrue(replay.skipped)

        self.assertEqual(self.spine_release(), NEXT_RELEASE)
        self.assertEqual(self.tenant()["release"], NEXT_RELEASE)
        # A second skip is the convergence check: nothing moves.
        third = self.provision(FixtureProvider(), now=NOW + 120)
        self.assertTrue(third.skipped)
        self.assertEqual(self.spine_release(), NEXT_RELEASE)
        self.assertEqual(self.tenant()["release"], NEXT_RELEASE)

    def test_a_pin_without_provision_release_orders_nothing(self) -> None:
        """An unpinned boot release fails closed before the provider is called."""
        self.paid_claim()
        self.write_pin(release=None)
        provider = FixtureProvider()
        with self.assertRaises(UsageError) as refused:
            self.provision(provider)
        self.assertIn("provision_release", str(refused.exception))
        self.assertIn("unpinned", str(refused.exception))
        self.assertEqual(provider.calls, [])
        self.assertEqual(provider.created, 0)
        self.assertEqual(self.tenant()["state"], "claimed")
        self.assertIsNone(self.tenant()["release"])
        self.assertEqual(
            self.con.execute(
                "SELECT count(*) FROM tenant_state WHERE server_id IS NOT NULL"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(self.ready_files(), [])
        self.assertEqual(self.cloud.records, {})

    def test_a_pin_release_that_is_not_an_id_orders_nothing(self) -> None:
        self.paid_claim()
        self.write_pin(release="latest")
        provider = FixtureProvider()
        with self.assertRaises(UsageError) as refused:
            self.provision(provider)
        self.assertIn("not a release id", str(refused.exception))
        self.assertEqual(provider.calls, [])
        self.assertIsNone(self.tenant()["release"])

    def test_odilectl_status_reports_the_claim_recorded_release(self) -> None:
        """The operator's `odilectl status` reads the same pin the worker wrote."""
        self.paid_claim()
        provider = FixtureProvider()
        result = self.provision(provider)
        self.assertTrue(result.ok, result.reason)

        out, err = io.StringIO(), io.StringIO()
        code = odilectl_cli.main(
            [
                "--config", str(self.config_path),
                "status", SLUG,
                "--db", str(self.db_path),
                "--json",
            ],
            provider_factory=lambda _config: provider,
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 0, err.getvalue())
        payload = json.loads(out.getvalue())
        release = payload["machines"][0]["release"]
        self.assertEqual(release["intended"], RELEASE)
        # No heartbeat has arrived yet, so the guest's side is silent: unknown,
        # not drift. A real heartbeat is ODL-398's other half.
        self.assertEqual(release["status"], "unknown")

    def test_an_invalid_measurement_spends_nothing(self) -> None:
        self.paid_claim()
        self.write_config(expected_measurement="not-hex")
        self.config = Config.load(self.config_path)
        provider = FixtureProvider()
        with self.assertRaises(ConfigError):
            self.provision(provider)
        self.assertEqual(provider.calls, [])
        self.assertEqual(provider.created, 0)
        self.assertEqual(self.tenant()["state"], "claimed")

    def test_the_order_waits_for_the_machines_answer_before_the_one_mail(self) -> None:
        """ODL-947: the claim path defines ready the same way the register path does."""
        self.paid_claim()
        provider = FixtureProvider()
        ordered = self.provision(provider, guest_probe=waiting_answer)
        self.assertTrue(ordered.ok, ordered.reason)
        self.assertTrue(ordered.pending, ordered.reason)
        self.assertEqual(self.tenant()["state"], "provisioned")
        self.assertEqual(self.tenant()["server_id"], "srv-fixture0001")
        self.assertEqual([p for p in self.ready_files() if p.suffix == ".eml"], [])
        token_hash = self.tenant()["setup_token_hash"]
        self.assertIsNotNone(token_hash, "the order staged no setup token")
        steps = [json.loads(row["detail"]).get("step") for row in self.events()
                 if row["detail"]]
        self.assertIn("vm", steps)
        self.assertNotIn("ready", steps)

        measured = "cd" * 48
        answered = self.provision(FixtureProvider(), now=NOW + 120,
                                  guest_probe=ready_answer(measured))
        self.assertTrue(answered.ok, answered.reason)
        self.assertEqual(len(FixtureProvider().live()), 0)
        # The machine was adopted, not ordered again; the token the machine is
        # already using was not rotated by the second phase.
        self.assertEqual(self.tenant()["setup_token_hash"], token_hash)
        mails = [p for p in self.ready_files() if p.suffix == ".eml"]
        self.assertEqual(len(mails), 1, "the machine answered and no single mail exists")
        message = email.message_from_bytes(mails[0].read_bytes(),
                                           policy=email_policy.default)
        part = message.get_body(preferencelist=("plain",))
        self.assertIsNotNone(part)
        assert part is not None
        body = part.get_content()
        # ODL-1017: the mail prints no number; the facts sidecar carries the
        # machine's own value (asserted below) for the /verify page.
        self.assertNotIn(measured, body)
        self.assertNotIn(MEASUREMENT, body)
        self.assertIn("Your machine is ready: ", body)
        facts = json.loads(mails[0].with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(facts["measurement"], measured)
        # The body prints no number; the attached kit still carries the
        # machine's own value (ODL-1017's DoD: absent from the body, present in
        # the kit).
        if answered.kit_path:
            kit = Path(answered.kit_path).read_text(encoding="utf-8")
            self.assertRegex(kit, r"(?m)^Measurement:\s+%s$" % measured)

        # Ready is the event, so a third run neither orders nor mails again.
        again = self.provision(FixtureProvider(), now=NOW + 600,
                               guest_probe=ready_answer("ef" * 48))
        self.assertTrue(again.skipped, again.reason)
        self.assertEqual(len([p for p in self.ready_files() if p.suffix == ".eml"]), 1)

    def test_a_second_run_does_not_create_a_second_machine_or_email(self) -> None:
        self.paid_claim()
        first = FixtureProvider()
        self.provision(first)
        second = FixtureProvider()
        result = self.provision(second)
        self.assertTrue(result.ok)
        self.assertTrue(result.skipped)
        self.assertEqual([call for call in second.calls if call[0] == "create"], [])
        self.assertEqual(len(self.ready_files()), 3)
        self.assertEqual(len([p for p in self.ready_files() if p.suffix == ".eml"]), 1)

    def test_a_sent_email_does_not_make_the_worker_provision_again(self) -> None:
        self.paid_claim()
        provider = FixtureProvider()
        first = self.provision(provider)
        token_hash = self.tenant()["setup_token_hash"]
        # The mailer sends the message and removes the queue item; the ready
        # event is the durable marker, so the worker must not re-provision or
        # rotate the token the user already received.
        for path in self.ready_files():
            path.unlink()
        again = FixtureProvider()
        result = self.provision(again, now=NOW + 600)
        self.assertTrue(result.ok)
        self.assertTrue(result.skipped)
        self.assertEqual(again.created, 0)
        self.assertEqual(self.tenant()["setup_token_hash"], token_hash)
        self.assertEqual(claim.eligible(
            self.con, claim.ReadyOutbox(self.outbox_path)), [])
        self.assertEqual(first.server_id, result.server_id)

    def test_the_queue_scan_skips_a_ready_tenant(self) -> None:
        self.paid_claim()
        provider = FixtureProvider()
        claim.run_pending(
            self.con, provider_factory=lambda _config: provider, config=self.config,
            dns_client=self.dns_client, outbox=claim.ReadyOutbox(self.outbox_path),
            now=NOW, interval=0.0,
        )
        self.assertEqual(provider.created, 1)
        again = FixtureProvider()
        results = claim.run_pending(
            self.con, provider_factory=lambda _config: again, config=self.config,
            dns_client=self.dns_client, outbox=claim.ReadyOutbox(self.outbox_path),
            now=NOW + 60, interval=0.0,
        )
        self.assertEqual(results, [])
        self.assertEqual(again.created, 0)
        self.assertEqual(len(claim.eligible(
            self.con, claim.ReadyOutbox(self.outbox_path))), 0)

    def test_an_unpaid_claim_does_not_provision_until_the_flag_is_set(self) -> None:
        issued = self.issue(plan=None)
        self.accept(issued)
        provider = FixtureProvider()
        results = claim.run_pending(
            self.con, provider_factory=lambda _config: provider, config=self.config,
            dns_client=self.dns_client, outbox=claim.ReadyOutbox(self.outbox_path),
            now=NOW, interval=0.0,
        )
        self.assertEqual(results, [])
        self.assertEqual(provider.calls, [])
        self.assertEqual(self.tenant()["state"], "claimed")
        self.assertEqual(self.ready_files(), [])

        tenant = claim.mark_paid(self.con, SLUG, "Blackbox Plus", now=at(NOW + 60))
        self.assertEqual(tenant["plan"], "Blackbox Plus")
        result = self.provision(FixtureProvider(), now=NOW + 120)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(self.tenant()["state"], "provisioned")
        self.assertEqual(len([p for p in self.ready_files() if p.suffix == ".eml"]), 1)

    def test_an_adopted_machine_is_not_created_again(self) -> None:
        self.paid_claim()
        provider = FixtureProvider()
        self.provision(provider)
        # Lose the email and the tenant's pointer: the worker must adopt the
        # machine the provider still lists rather than order a second one.
        for path in self.ready_files():
            path.unlink()
        self.con.execute(
            "UPDATE tenants SET state = 'claimed', server_id = NULL, ipv4 = NULL,"
            " expires_at = NULL, setup_token_hash = NULL WHERE slug = ?", (SLUG,)
        )
        self.con.commit()
        resumed = self.provision(provider)
        self.assertFalse(resumed.created)
        self.assertTrue(resumed.ok, resumed.reason)
        self.assertEqual(resumed.server_id, "srv-fixture0001")
        self.assertEqual(len(provider.machines), 1)
        # The re-adoption keeps the release the machine was first ordered under.
        self.assertEqual(self.tenant()["release"], RELEASE)

    def test_the_kit_prints_the_account_site_the_config_names(self) -> None:
        """`account_host` in the operator's config reaches the attached kit."""
        self.write_config(account_host=ACCOUNT_HOST)
        self.config = Config.load(self.config_path)
        self.paid_claim()
        result = self.provision(FixtureProvider())
        self.assertTrue(result.ok, result.reason)
        self.assertIsNotNone(result.kit_path)
        kit_text = Path(result.kit_path).read_text(encoding="utf-8")
        self.assertIn(f"{ACCOUNT_HOST}/forgot", kit_text)
        self.assertNotIn("the site in your invitation email", kit_text)

    def test_the_kit_keeps_the_invitation_sentence_without_the_config_key(self) -> None:
        """Unset in the config: the kit reads exactly as it did before the slot."""
        self.paid_claim()
        result = self.provision(FixtureProvider())
        self.assertTrue(result.ok, result.reason)
        kit_text = Path(result.kit_path).read_text(encoding="utf-8")
        self.assertIn(
            "It resets at your account\nsite — the site in your invitation email. "
            "Open that site and add /forgot.", kit_text)
        self.assertNotIn("{{", kit_text)


# ----------------------------------------------------------------- the pair


class PairProvisionTests(ClaimBase):
    """ODL-924 on the claim path: the claim mints and records the BX11 pair.

    A tenant whose machine is ordered by a claim used to get a seed with no
    `backup` block: `provision_tenant` ordered the machine and bound the token
    without ever calling the recorder `odilectl provision` runs. These tests
    hold the claim path to the same contract, offline: the fake box from
    `tests/box_fixture.py` is the provider's API, and the seed the guest
    receives is built by the service's own `load_backup_pairs` + `redeem` from
    the file the claim wrote — not by the test's own dictionary.
    """

    def pair(self) -> tuple[dict, dict]:
        box = box_fixture.box_for(self.hetzner_store)
        found = [account for account in box.accounts
                 if re.fullmatch(r"odile-%s-(rw|ro)" % re.escape(SLUG),
                                 account["name"])]
        self.assertEqual([account["name"] for account in found],
                         ["odile-%s-rw" % SLUG, "odile-%s-ro" % SLUG])
        return found[0], found[1]

    def token_of(self, provider: FixtureProvider) -> tuple[claim.ProvisionResult, str]:
        """Provision through the claim path, catching the one token it mints."""
        tokens: list[str] = []
        real_rotate = claim._SEED.rotate

        def recording_rotate(*args, **kwargs):
            issued = real_rotate(*args, **kwargs)
            tokens.append(issued["token"])
            return issued

        with mock.patch.object(claim._SEED, "rotate", recording_rotate):
            result = self.provision(provider)
        self.assertEqual(len(tokens), 1, "the claim bound no setup token")
        return result, tokens[0]

    def test_a_claimed_tenant_seed_carries_the_pair_and_no_previous_instance(self) -> None:
        self.paid_claim()
        provider = FixtureProvider()
        result, token = self.token_of(provider)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(provider.created, 1)

        rw, ro = self.pair()
        self.assertEqual(rw["home_directory"], "tenants/%s" % SLUG)
        self.assertEqual(ro["home_directory"], "tenants/%s/data" % SLUG)
        self.assertFalse(rw["access_settings"]["readonly"])
        self.assertTrue(ro["access_settings"]["readonly"])

        # The store of record is 0600 and carries both private halves; the
        # password the create used is nowhere in it.
        store = self.hetzner_store / ("odile-%s.env" % SLUG)
        self.assertEqual(os.stat(store).st_mode & 0o777, 0o600)
        store_text = store.read_text(encoding="utf-8")
        for password in box_fixture.box_for(self.hetzner_store).passwords:
            self.assertNotIn(password, store_text)

        # The seed handoff: 0600, the no-port colon URL, both keys, both hosts.
        self.assertEqual(os.stat(self.seed_pairs).st_mode & 0o777, 0o600)
        entry = claim._SEED.load_backup_pairs(str(self.seed_pairs))[SLUG]
        self.assertEqual(entry["subaccount_id"], rw["id"])
        self.assertEqual(entry["readonly_subaccount_id"], ro["id"])
        self.assertEqual(entry["repo_url"],
                         "sftp:%s@%s:data/restic" % (rw["username"], rw["server"]))
        self.assertNotIn(":22/", entry["repo_url"])
        self.assertIn("PRIVATE KEY", entry["ssh_private_key"])
        self.assertIn("PRIVATE KEY", entry["readonly_ssh_private_key"])
        self.assertEqual([line.split(" ")[0] for line in entry["known_hosts"].splitlines()],
                         [rw["server"], ro["server"]])
        self.assertEqual(entry["previous_instance"], "")

        # The seed itself: the service's own read of that file and its own
        # exchange, so the assertion is about the bytes a guest receives.
        seed = claim._SEED.redeem(
            self.con, token, result.server_id, dict(SEED_CONFIG),
            backup_pairs_file=str(self.seed_pairs),
            identity=SEED_IDENTITY, keys={}, now=at(NOW + 60),
        )
        self.assertEqual(seed["backup_repo_url"], entry["repo_url"])
        self.assertEqual(seed["backup"]["repo_url"], entry["repo_url"])
        self.assertEqual(seed["backup"]["repo_url"],
                         "sftp:%s@%s:data/restic" % (rw["username"], rw["server"]))
        self.assertEqual(seed["backup"]["ssh_private_key"], entry["ssh_private_key"])
        self.assertEqual(seed["backup"]["readonly_ssh_private_key"],
                         entry["readonly_ssh_private_key"])
        self.assertIn(rw["server"] + " ", seed["backup"]["known_hosts"])
        self.assertIn(ro["server"] + " ", seed["backup"]["known_hosts"])
        self.assertEqual(seed["backup"]["subaccount_id"], rw["id"])
        self.assertEqual(seed["backup"]["readonly_subaccount_id"], ro["id"])
        self.assertEqual(seed["backup"]["subaccount_username"], rw["username"])
        self.assertEqual(seed["backup"]["readonly_subaccount_username"], ro["username"])
        self.assertEqual(seed["backup"]["previous_instance"], "")
        self.assertEqual(os.stat(self.seed_pairs).st_mode & 0o777, 0o600)

        # The row's cache is written by the claim's own spine write, not a
        # second one: the pair's ids survive beside the order's detail.
        detail = json.loads(self.con.execute(
            "SELECT detail FROM tenant_state WHERE slug = ?", (SLUG,)
        ).fetchone()["detail"])
        self.assertEqual(detail["source"], "claim")
        self.assertEqual(detail["backup_box_id"], 709870)
        self.assertEqual(detail["backup_subaccount_id"], rw["id"])
        self.assertEqual(detail["backup_subaccount_username"], rw["username"])
        self.assertEqual(detail["backup_readonly_subaccount_id"], ro["id"])
        self.assertEqual(detail["backup_readonly_subaccount_username"], ro["username"])
        self.assertEqual(detail["backup_repository"], entry["repo_url"])
        self.assertEqual(detail["previous_instance"], "")

    def test_a_retried_claim_reuses_the_pair_and_posts_nothing(self) -> None:
        """A pair minted for an order that failed is the retry's pair, not a new one."""
        self.paid_claim()
        broken = FixtureProvider(fail_poll=True)
        first = self.provision(broken)
        self.assertFalse(first.ok)
        self.assertEqual(self.tenant()["state"], "claimed")
        entry_before = claim._SEED.load_backup_pairs(str(self.seed_pairs))[SLUG]

        box = box_fixture.box_for(self.hetzner_store)
        before = len(box.mutating())
        healthy = FixtureProvider()
        retry = self.provision(healthy, now=NOW + 120)
        self.assertTrue(retry.ok, retry.reason)
        self.assertEqual(box.mutating()[before:], [],
                         "a retry re-creates the pair instead of reading it back")
        entry_after = claim._SEED.load_backup_pairs(str(self.seed_pairs))[SLUG]
        self.assertEqual(entry_after, entry_before)
        self.assertEqual(entry_after["previous_instance"], "")
        self.assertEqual(len(box.passwords), 4, "a retry reset a password again")

    def test_a_claim_for_the_51st_pair_is_refused_before_the_paid_call(self) -> None:
        box = box_fixture.box_for(self.hetzner_store)
        for index in range(50):
            box.add_pair("odl-fill%02d" % index)
        before = len(box.calls)

        self.paid_claim()
        provider = FixtureProvider()
        result = self.provision(provider)

        self.assertFalse(result.ok)
        self.assertIn(SLUG, result.reason, "the refusal must name the tenant")
        self.assertIn("51st", result.reason)
        # Before the paid call: the provider was never asked to create.
        self.assertEqual(provider.calls, [])
        self.assertEqual(provider.created, 0)
        self.assertEqual(provider.machines, {})
        # And the box saw no write after the pair count read.
        self.assertEqual([call for call in box.calls[before:] if call[0] == "POST"], [])
        self.assertFalse((self.hetzner_store / ("odile-%s.env" % SLUG)).exists())
        self.assertFalse(self.seed_pairs.exists())

        # The claim stays usable and the refusal is where a human reads it.
        self.assertEqual(self.tenant()["state"], "claimed")
        self.assertIsNone(self.tenant()["server_id"])
        alerts = self.alerts()
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "provision_failed")
        self.assertIn("51st", alerts[0]["body"])
        self.assertEqual(json.loads(self.events()[-1]["detail"])["step"],
                         "provision_failed")


# ------------------------------------------------------------- the deployed unit


class ClaimWorkerUnitTests(unittest.TestCase):
    """The unit that runs a claim may write everything the claim path writes.

    Round 2 of ODL-924's review: `provision_tenant` now mints the BX11 pair
    before the paid order, which writes the store of record
    (`/root/.odile/hetzner/odile-<slug>.env`) and the pair's keys
    (`/root/.odile/keys/<slug>/`) beside the queue under `/var/lib/odile`. The
    unit keeps its sandbox (`ProtectSystem=strict`, `ProtectHome=read-only`), so
    a path missing from `ReadWritePaths=` is `EROFS` at the first key write and
    every claim dies before the order — green in-process tests never see the
    unit's namespace. The other half is start-up: a `ReadWritePaths=` path that
    does not exist is `226/NAMESPACE`, so `scripts/deploy.sh` has to create the
    two directories before it starts the unit.

    The paths come from `provision._backup_settings`' own defaults, not a
    literal list, so a future move of the store or the keys moves the assertion
    with it.
    """

    UNIT = ROOT / "deploy" / "claim-worker" / "odile-claim.service"
    DEPLOY = ROOT / "scripts" / "deploy.sh"

    def settings(self) -> provision.BackupSettings:
        # The values, not the file: `_backup_settings` reads only `values`, and
        # an empty mapping leaves the module's defaults in place.
        config = Config(self.UNIT, {})
        return provision._backup_settings(provision.Context(config=config))

    def directives(self, text: str, name: str) -> list[str]:
        """The whitespace-separated values of every `name=` line, comments out."""
        values: list[str] = []
        for line in text.splitlines():
            if line.lstrip().startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if separator and key.strip() == name:
                values.extend(value.split())
        return values

    def test_the_unit_can_write_the_store_the_keys_and_the_queue(self) -> None:
        settings = self.settings()
        text = self.UNIT.read_text(encoding="utf-8")
        # `-` marks a path systemd may skip if missing; it is still writable.
        writable = [Path(value.lstrip("-")) for value in
                    self.directives(text, "ReadWritePaths")]
        for label, path in (("store of record", settings.store),
                            ("pair keys", settings.keys),
                            ("seed handoff", settings.pairs)):
            covered = any(path == root or path.is_relative_to(root)
                          for root in writable)
            self.assertTrue(
                covered,
                "%s at %s is outside the unit's ReadWritePaths=%s; under "
                "ProtectSystem=strict + ProtectHome=read-only the claim fails "
                "with EROFS at the first pair write, before the paid order"
                % (label, path, " ".join(str(root) for root in writable)))
        # The sandbox is the reason the line exists; keep both halves honest.
        self.assertIn("ProtectSystem=strict", text)
        self.assertIn("ProtectHome=read-only", text)

    def test_the_unit_comment_names_the_two_trees_outside_var_lib_odile(self) -> None:
        text = self.UNIT.read_text(encoding="utf-8")
        header = text.split("[Unit]", 1)[0]
        self.assertIn("/var/lib/odile", header)
        self.assertIn(str(provision.HETZNER_STORE_DIR), header)
        self.assertIn(str(provision.HETZNER_KEYS_DIR), header)
        self.assertNotIn("Everything it writes is under /var/lib/odile", header)

    def test_deploy_creates_both_directories_before_starting_the_unit(self) -> None:
        settings = self.settings()
        lines = self.DEPLOY.read_text(encoding="utf-8").splitlines()
        start = next((index for index, line in enumerate(lines)
                      if line.strip().startswith("systemctl start odile-claim.service")),
                     None)
        self.assertIsNotNone(start, "deploy.sh no longer starts odile-claim.service")
        made = [line for line in lines[:start]
                if line.strip().startswith("install -d")
                and str(settings.store) in line and str(settings.keys) in line]
        self.assertTrue(
            made,
            "deploy.sh never creates %s and %s before starting the worker; a "
            "missing ReadWritePaths= path is a 226/NAMESPACE start failure"
            % (settings.store, settings.keys))
        for expected in ("-o root", "-g root", "-m 0700"):
            self.assertIn(expected, made[0],
                          "the pair directories must be root-only: %r" % made[0])

    def test_the_recycle_sandbox_names_existing_paths_and_the_disk_scratch(self) -> None:
        """ADR-009 §6: PrivateTmp keeps its chroot and its 9.5 GB scratch."""
        text = self.UNIT.read_text(encoding="utf-8")
        self.assertIn("PrivateTmp=yes", text)
        self.assertIn("TimeoutStartSec=5400", text)
        self.assertEqual(self.directives(text, "BindPaths"),
                         ["/var/tmp/bb", "/var/lib/odile/recycle:/var/tmp/odile-build"])
        environment = self.directives(text, "Environment")
        for value in ("TMPDIR=/var/tmp/odile-build",
                      "ODILE_BLACKBOX_CHROOT=/var/tmp/bb/chroot",
                      "ODILE_BLACKBOX_SOURCE=/var/tmp/bb/src/blackbox-images",
                      "ODILE_SEALED_ROOTFS=/var/tmp/odile-build/sealed-rootfs"):
            self.assertIn(value, environment)
        writable = [value.lstrip("-") for value in
                    self.directives(text, "ReadWritePaths")]
        self.assertIn("/root/.odile", writable,
                      "the fence and its sidecars live directly in /root/.odile")
        for path in ("/var/tmp/bb", "/var/tmp/odile-build", "/srv/odile-releases"):
            self.assertIn(path, writable)
        for value in writable:
            self.assertNotIn(".resting", value)
            self.assertNotIn(".trimmed", value)

    def test_the_unit_can_write_the_cryptsetup_lock_directory(self) -> None:
        """Measured 2026-12-09T04:27:53Z: the draw's `luksFormat` was refused.

        The claim worker's recycle builds the tenant disk under
        `ProtectSystem=strict`, so `/run` is read-only and cryptsetup 2.x cannot
        take its per-device lock at `/run/cryptsetup/<lock>`. A sandbox probe
        failed with `Cannot format device /dev/loop0p3.` and passed with only
        that path writable. `/run` is tmpfs, so the unit creates the directory
        itself (`RuntimeDirectory=`), or a boot with an empty `/run` would hit
        a 226/NAMESPACE start failure from the `ReadWritePaths=` path.
        """
        text = self.UNIT.read_text(encoding="utf-8")
        writable = [value.lstrip("-") for value in
                    self.directives(text, "ReadWritePaths")]
        self.assertIn("/run/cryptsetup", writable)
        # The loop claim's flock lives in /run/lock (/var/lock is a symlink).
        self.assertIn("/run/lock", writable)
        self.assertEqual(self.directives(text, "RuntimeDirectory"), ["cryptsetup"])
        self.assertEqual(self.directives(text, "RuntimeDirectoryPreserve"), ["yes"])

    def test_deploy_creates_the_recycle_scratch_before_starting_the_unit(self) -> None:
        lines = self.DEPLOY.read_text(encoding="utf-8").splitlines()
        start = next(index for index, line in enumerate(lines)
                     if line.strip().startswith("systemctl start odile-claim.service"))
        made = [line for line in lines[:start]
                if line.strip().startswith("install -d")
                and "/var/lib/odile/recycle" in line]
        self.assertTrue(made,
                        "deploy.sh never creates /var/lib/odile/recycle; the "
                        "unit's BindPaths source must exist at start")
        for expected in ("-o root", "-g root", "-m 0700"):
            self.assertIn(expected, made[0])


# --------------------------------------------------------------------- failure


class PooledDrawTests(ClaimBase):
    """ADR-009: a confirmed account draws a released machine before it orders."""

    def seed_pool_machine(self, provider: FixtureProvider,
                          server_id: str = "srv-pool0001",
                          expires_at: int = MACHINE_EXPIRES) -> None:
        """One paid machine in the pool and at the provider, with its old name."""
        provider.machines[server_id] = Machine(
            server_id=server_id, hostname="odl-old", state="active",
            ipv4="203.0.113.120", plan_id=138, expires_at=expires_at,
            raw_status="active",
        )
        pool.record_pool(
            self.con, "odl-old",
            {"server_id": server_id, "ipv4": "203.0.113.120",
             "hostname": "odl-old"},
            reason="offboard", at="2026-12-01T19:02:21Z",
        )

    def test_a_pooled_machine_is_recycled_and_never_created(self):
        self.paid_claim()
        provider = FixtureProvider()
        self.seed_pool_machine(provider)
        with mock.patch.object(recycle, "recycle") as recycler:
            result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.pooled)
        self.assertFalse(result.created)
        self.assertEqual(result.server_id, "srv-pool0001")
        self.assertEqual([call for call in provider.calls if call[0] == "create"], [])
        self.assertEqual([call for call in provider.calls if call[0] == "rename"],
                         [("rename", "srv-pool0001", SLUG)])
        self.assertEqual(recycler.call_count, 1)
        self.assertEqual(recycler.call_args.kwargs["lease"].server_id,
                         "srv-pool0001")
        self.assertIsNone(pool.row(self.con, "srv-pool0001"),
                          "the tenant's row was written but the pool row stayed")
        self.assertEqual(self.tenant()["server_id"], "srv-pool0001")
        vm = [json.loads(row["detail"]) for row in self.events()
              if row["detail"] and json.loads(row["detail"]).get("step") == "vm"][-1]
        self.assertTrue(vm["pooled"])
        self.assertEqual(vm["pooled_released_at"], "2026-12-01T19:02:21Z")

    def test_a_failed_recycle_returns_the_machine_and_never_terminates_it(self):
        self.paid_claim()
        provider = FixtureProvider()
        self.seed_pool_machine(provider)
        with mock.patch.object(
            recycle, "recycle",
            side_effect=recycle.RecycleError("build", "the pair did not build"),
        ):
            result = self.provision(provider)

        self.assertFalse(result.ok)
        self.assertFalse(result.terminated)
        self.assertTrue(result.pooled)
        row = pool.row(self.con, "srv-pool0001")
        self.assertEqual(row["state"], "available")
        self.assertEqual(row["failures"], 1)
        self.assertIn("the pair did not build", json.loads(row["detail"])["last_failure"]["reason"])
        self.assertEqual(self.tenant()["server_id"], None,
                         "a failed recycle named a machine on the tenant row")
        self.assertEqual(len(provider.live()), 1,
                         "a drawn machine was terminated on a failed recycle")
        self.assertEqual([call for call in provider.calls if call[0] == "terminate"], [])

        # The account is retryable: the same machine is drawn again, not a new one.
        with mock.patch.object(recycle, "recycle"):
            retry = self.provision(provider, now=NOW + 120)
        self.assertTrue(retry.ok, retry.reason)
        self.assertEqual(retry.server_id, "srv-pool0001")
        self.assertEqual([call for call in provider.calls if call[0] == "create"], [])

    def test_a_row_naming_a_live_machine_wins_over_the_draw(self):
        """ADR-009 §4.9, claim: the row's machine beats an available pool row.

        The §2 window — `provisioned`, `server_id` set, facts never staged
        (the kill between the row commit and `outbox.stage`) — with the row's
        machine live under the slug and one `available` pool row. Before §4.9
        the run drew and recycled the pooled box, repointed the row to it, and
        left the row's own machine `active` under the slug with no row naming
        it: a paid orphan. The gate returns None, and `_find_machine` adopts
        the row's machine from the same one list.
        """
        self.paid_claim()
        provider = FixtureProvider()
        self.con.execute(
            "UPDATE tenants SET server_id = ?, ipv4 = ?, state = 'provisioned'"
            " WHERE slug = ?",
            ("srv-live0001", "203.0.113.9", SLUG),
        )
        self.con.commit()
        provider.machines["srv-live0001"] = Machine(
            server_id="srv-live0001", hostname=SLUG, state="active",
            ipv4="203.0.113.9", plan_id=113, expires_at=MACHINE_EXPIRES,
            raw_status="active",
        )
        self.seed_pool_machine(provider)

        with mock.patch.object(recycle, "recycle") as recycler:
            result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertEqual(recycler.call_count, 0)
        self.assertEqual(
            [call for call in provider.calls if call[0] == "rename"], [],
            "the draw renamed a machine beside the row's own",
        )
        row = pool.row(self.con, "srv-pool0001")
        self.assertEqual(row["state"], "available", "the pool row was drawn")
        self.assertEqual(row["failures"], 0)
        self.assertIsNone(row["reserved_by"])
        self.assertEqual(result.server_id, "srv-live0001")
        self.assertEqual(self.tenant()["server_id"], "srv-live0001")
        self.assertEqual(
            [machine.server_id for machine in provider.live()
             if machine.hostname == SLUG],
            ["srv-live0001"],
            "a live machine was left under the slug with no row naming it",
        )

    def test_the_reaper_puts_an_expired_draw_s_name_back(self):
        """claim's reap has the provider: an expired draw goes back to its name.

        A worker killed after `pool.acquire` renamed a pooled machine to the
        account's slug leaves the row `reserved`; once the lease expires,
        claim's top-of-run reap is what returns it to `available`. With the
        provider seam it also puts the pool's own name back, so the retry
        cannot produce `2 machines are named <slug>` (t_1739c99d).
        """
        self.paid_claim()
        provider = FixtureProvider()
        # Plan 108 is a Core: never drawn for a person, so the rename back is
        # the only pool rename this run can make and the assertion is exact.
        provider.machines["srv-stale"] = Machine(
            server_id="srv-stale", hostname="odl-dead", state="active",
            ipv4="203.0.113.121", plan_id=108, expires_at=MACHINE_EXPIRES,
            raw_status="active",
        )
        pool.ensure(self.con)
        self.con.execute(
            "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
            " state, reserved_by, reserved_at, reserved_until, failures, detail)"
            " VALUES ('srv-stale', '203.0.113.121', 'odl-old2',"
            " '2026-12-01T00:00:00Z', 'reserved', 'odl-dead',"
            " '2026-11-09T09:00:00Z', '2026-11-09T10:00:00Z', 0, ?)",
            (json.dumps({"previous_hostname": "odl-old2"}),),
        )
        self.con.commit()

        with mock.patch.object(recycle, "recycle") as recycler:
            result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertIn(("rename", "srv-stale", "odl-old2"), provider.calls)
        self.assertEqual(provider.machines["srv-stale"].hostname, "odl-old2")
        stale = pool.row(self.con, "srv-stale")
        self.assertEqual((stale["state"], stale["hostname"]),
                         ("available", "odl-old2"))
        self.assertEqual(json.loads(stale["detail"])["previous_hostname"], "")
        self.assertEqual(json.loads(stale["detail"])["last_failure"]["step"],
                         "lease expired")

    def test_a_drawn_machine_keeps_the_paid_term_the_provider_reports(self):
        """ADR-009 §4.4: the draw never restarts a paid term.

        The first tester's machine was paid for 365 days; it is plan 138 and
        drawable, and a drawn machine keeps the `expires_at` the provider
        reports (SERVURY-TERM-POLICY rule 4).
        """
        self.paid_claim()
        paid_until = int(datetime(2027, 11, 24, 12, 0,
                                  tzinfo=timezone.utc).timestamp())
        provider = FixtureProvider(expires_at=paid_until)
        self.seed_pool_machine(provider, expires_at=paid_until)
        with mock.patch.object(recycle, "recycle") as recycler:
            result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.pooled)
        self.assertEqual(recycler.call_args.kwargs["lease"].expires_at,
                         paid_until, "the lease did not carry the paid expiry")
        self.assertEqual(self.tenant()["expires_at"], claim.iso_epoch(paid_until),
                         "the tenant row did not keep the provider's paid term")
        self.assertEqual(result.expires_at, claim.iso_epoch(paid_until))


class FailureTests(ClaimBase):
    def test_a_failed_build_terminates_the_machine_and_records_a_clear_state(self) -> None:
        issued = self.paid_claim()
        provider = FixtureProvider(fail_poll=True)
        result = self.provision(provider)

        self.assertFalse(result.ok)
        self.assertEqual(
            [call[0] for call in provider.calls],
            ["create", "poll", "terminate"],
        )
        self.assertEqual(provider.live(), [], "a failed provision left a billed machine")
        self.assertTrue(result.terminated)

        tenant = self.tenant()
        self.assertEqual(tenant["state"], "claimed")
        self.assertIsNone(tenant["server_id"])
        self.assertIsNone(tenant["ipv4"])
        self.assertIsNone(tenant["setup_token_hash"])
        self.assertEqual(self.ready_files(), [])
        self.assertEqual(self.cloud.records, {})

        last = json.loads(self.events()[-1]["detail"])
        self.assertEqual(last["step"], "provision_failed")
        self.assertEqual(last["server_id"], "srv-fixture0001")
        self.assertTrue(last["terminated"])

        alerts = self.alerts()
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "provision_failed")
        self.assertEqual(alerts[0]["slug"], SLUG)
        self.assertIn("build failed", alerts[0]["body"])
        self.assertTrue(Path(result.alert_path).is_file())

        status = claim.tenant_status(
            self.con, SLUG, outbox=claim.ReadyOutbox(self.outbox_path)
        )
        self.assertEqual(status["provision"], "failed")
        self.assertEqual(status["tenant_state"], "claimed")
        self.assertIsNone(status["ready_email"])

        # The claim stays usable: the same token replays, and the next run
        # creates exactly one new machine (the terminated one is not a resource).
        replay = self.accept(issued, now=NOW + 60)
        self.assertTrue(replay.replay)
        healthy = FixtureProvider()
        retry = self.provision(healthy, now=NOW + 120)
        self.assertTrue(retry.ok, retry.reason)
        self.assertEqual([c for c in healthy.calls if c[0] == "create"],
                         [("create", SLUG, KEY_TEXT)])
        self.assertEqual(len(healthy.live()), 1)
        self.assertEqual(len([p for p in self.ready_files() if p.suffix == ".eml"]), 1)

    def test_a_create_that_never_returns_leaves_no_machine(self) -> None:
        self.paid_claim()
        provider = FixtureProvider(fail_create=True)
        result = self.provision(provider)
        self.assertFalse(result.ok)
        self.assertFalse(result.terminated)
        self.assertEqual(provider.machines, {})
        self.assertEqual(self.tenant()["state"], "claimed")
        self.assertEqual(len(self.alerts()), 1)

    def test_a_kit_failure_after_the_order_keeps_the_machine_and_waits(self) -> None:
        """ODL-947: the mail is a second phase; its failure is not a failed order.

        The kit is rendered when the machine answers (it prints the machine's own
        measurement), so a kit failure now happens after the order is recorded.
        The machine is kept, the row stays `provisioned` with no ready event, and
        the next run retries the same facts — terminating a healthy machine
        because one queue file could not be written would bill a re-order.
        """
        self.paid_claim()
        provider = FixtureProvider()
        with mock.patch.object(
            claim, "render_recovery_kit", side_effect=claim.ClaimError("kit failed")
        ):
            result = self.provision(provider)
        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.pending, result.reason)
        self.assertIn("kit failed", result.reason)
        self.assertEqual(len(provider.live()), 1)
        self.assertEqual(self.tenant()["state"], "provisioned")
        self.assertEqual(self.tenant()["server_id"], "srv-fixture0001")
        self.assertEqual([p for p in self.ready_files() if p.suffix == ".eml"], [])
        self.assertEqual([row for row in self.events()
                          if row["detail"] and json.loads(row["detail"]).get("step") == "ready"],
                         [])

        # The next run, with the kit working, writes exactly one mail from the
        # facts the order staged — and does not order a second machine.
        retry = self.provision(FixtureProvider(), now=NOW + 120)
        self.assertTrue(retry.ok, retry.reason)
        self.assertEqual(len(provider.live()), 1)
        self.assertEqual(len([p for p in self.ready_files() if p.suffix == ".eml"]), 1)

    def test_a_hostname_adopted_machine_survives_a_failure(self) -> None:
        """ADR-009 §4.7: only a machine this run created is ever terminated."""
        self.paid_claim()
        provider = FixtureProvider()
        provider.machines["srv-adopted"] = Machine(
            server_id="srv-adopted", hostname=SLUG, state="active", ipv4=IPV4,
            plan_id=138, expires_at=MACHINE_EXPIRES, raw_status="active",
        )
        self.cloud.fail_create = True  # the DNS write fails after the adoption
        result = self.provision(provider)

        self.assertFalse(result.ok)
        self.assertFalse(result.terminated)
        self.assertNotIn(("terminate", "srv-adopted"), provider.calls)
        self.assertEqual(provider.machines["srv-adopted"].state, "active",
                         "a hostname-adopted machine was terminated")

    def test_a_dns_failure_after_the_machine_exists_rolls_both_back(self) -> None:
        self.paid_claim()
        self.cloud.fail_create = True
        provider = FixtureProvider()
        result = self.provision(provider)
        self.assertFalse(result.ok)
        self.assertTrue(result.terminated)
        self.assertEqual(provider.live(), [])
        self.assertEqual(self.cloud.records, {})
        self.assertEqual(self.tenant()["state"], "claimed")
        self.assertEqual(self.ready_files(), [])


# --------------------------------------------------------------------- the web claim


def start_app(db_path: Path, attest: Path) -> tuple[subprocess.Popen, int]:
    return start_on_a_free_port(
        lambda port: [sys.executable, str(ROOT / "app.py")],
        env=lambda port: dict(
            os.environ,
            ODILE_DB=str(db_path),
            ODILE_ATTEST=str(attest),
            ODILE_BIND="127.0.0.1",
            ODILE_PORT=str(port),
            ODILE_RATE_LIMIT="1000",
        ),
        label="app.py", timeout=10.0, text=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def stop_app(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()


def post_claim(port: int, fields: dict) -> tuple[int, str]:
    body = urllib.parse.urlencode(fields)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(
        "POST", "/claim", body=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    response = conn.getresponse()
    text = response.read().decode("utf-8")
    conn.close()
    return response.status, text


class WebClaimTests(ClaimBase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        directory = Path(cls.tmp.name)
        cls.db_path = directory / "waitlist.db"
        cls.attest = directory / "attestation.json"
        config_path = directory / "config.yaml"
        config_path.write_text(
            "provider: servury\nreseller_key: fixture\n"
            "dns_token: fixture\ndns_zone: odile.fyi\n"
            f"state_db: {cls.db_path}\n"
            f"outbox: {directory / 'outbox'}\n"
            "default_plan_id: 113\n"
            f"expected_measurement: {MEASUREMENT}\n",
            encoding="utf-8",
        )
        config_path.chmod(0o600)
        con = claim.open_db(cls.db_path)
        try:
            # The web server accepts with the real clock; issue the token from
            # the same clock so this suite does not expire on a later date.
            cls.issued = claim.issue_claim(
                con, "ada@example.com", plan="Blackbox Plus",
                slug=SLUG, now=datetime.now(timezone.utc),
            )
        finally:
            con.close()
        cls.proc, cls.port = start_app(cls.db_path, cls.attest)

    def setUp(self) -> None:
        # The server and its database are class-level; a per-test database
        # would make every assertion read a file the server never touched.
        self.db_path = type(self).db_path
        self.outbox_path = self.db_path.parent / "outbox"

    @classmethod
    def tearDownClass(cls) -> None:
        stop_app(cls.proc)
        cls.tmp.cleanup()

    def tenant(self) -> sqlite3.Row:
        con = claim.connect(self.db_path)
        try:
            return con.execute("SELECT * FROM tenants WHERE slug = ?", (SLUG,)).fetchone()
        finally:
            con.close()

    def events(self) -> list[sqlite3.Row]:
        con = claim.connect(self.db_path)
        try:
            return con.execute(
                "SELECT * FROM events WHERE tenant_id IS NOT NULL ORDER BY id"
            ).fetchall()
        finally:
            con.close()

    def test_the_page_records_the_claim_and_answers_with_the_promise(self) -> None:
        status, text = post_claim(self.port, {"token": self.issued.token, "key": KEY_TEXT})
        self.assertEqual(status, 200, text)
        self.assertIn("We will email you when the machine is ready.", text)
        tenant = self.tenant()
        self.assertEqual(tenant["state"], "claimed")
        self.assertEqual(tenant["ssh_public_key"], KEY_TEXT)
        claimed = [row for row in self.events() if row["kind"] == "claimed"]
        self.assertEqual(len(claimed), 1)

    def test_a_replay_is_the_same_success_and_a_new_key_is_refused(self) -> None:
        status, text = post_claim(self.port, {"token": self.issued.token, "key": KEY_TEXT})
        self.assertEqual(status, 200, text)
        status, text = post_claim(self.port, {"token": self.issued.token, "key": KEY_TEXT_2})
        self.assertEqual(status, 409, text)
        self.assertIn("already been used", text)
        self.assertEqual(len([row for row in self.events() if row["kind"] == "claimed"]), 1)

    def test_an_unknown_token_is_a_404_and_a_bad_key_is_a_422(self) -> None:
        status, text = post_claim(self.port, {"token": "f" * 48, "key": KEY_TEXT})
        self.assertEqual(status, 404, text)
        status, text = post_claim(self.port, {"token": "f" * 48, "key": PRIVATE_KEY})
        self.assertEqual(status, 422, text)
        status, text = post_claim(self.port, {"token": "f" * 48, "key": MALFORMED_KEY})
        self.assertEqual(status, 422, text)

    def test_get_claim_names_the_method(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/claim")
        response = conn.getresponse()
        text = response.read().decode("utf-8")
        conn.close()
        self.assertEqual(response.status, 405)
        self.assertIn("POST a claim", text)

    def test_an_oversized_claim_body_is_refused(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(
            "POST", "/claim", body=b"x" * 9000,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response = conn.getresponse()
        text = response.read().decode("utf-8")
        conn.close()
        self.assertEqual(response.status, 413)
        self.assertIn("too large", text)

    def test_the_waitlist_still_works(self) -> None:
        # The claim route is POST-only for /claim; the waitlist keeps its own
        # route, so use it explicitly.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(
            "POST", "/waitlist", body=urllib.parse.urlencode({"email": "someone@example.com"}),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response = conn.getresponse()
        response.read()
        conn.close()
        self.assertEqual(response.status, 303)
        con = claim.connect(self.db_path)
        try:
            self.assertEqual(
                con.execute("SELECT count(*) FROM waitlist").fetchone()[0], 1
            )
        finally:
            con.close()


# --------------------------------------------------------------------- CLI


class CliTests(ClaimBase):
    def run_cli(self, args: list[str], provider: FixtureProvider | None = None,
                cloud: CloudflareFixture | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = claim.main(
            ["--config", str(self.config_path)] + args,
            provider_factory=(lambda _config: provider) if provider else None,
            dns_transport=cloud,
            stdout=out,
            stderr=err,
        )
        return code, out.getvalue(), err.getvalue()

    def test_the_cli_invite_accept_and_status_round_trip(self) -> None:
        code, out, err = self.run_cli([
            "invite", "ada@example.com", "--plan", "Blackbox Plus",
            "--slug", SLUG, "--apply", "--json",
        ])
        self.assertEqual(code, 0, err)
        token = json.loads(out)["claim_token"]
        key_file = self.directory / "key.pub"
        key_file.write_text(KEY_TEXT + "\n", encoding="utf-8")
        provider = FixtureProvider()
        code, out, err = self.run_cli(
            ["accept", token, "--key", str(key_file), "--interval", "0",
             "--apply", "--json"],
            provider=provider,
            cloud=self.cloud,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["provision"]["server_id"], "srv-fixture0001")
        code, out, err = self.run_cli(["status", SLUG, "--json"])
        self.assertEqual(code, 0, err)
        status = json.loads(out)
        self.assertEqual(status["provision"], "ready")
        self.assertEqual(status["tenant_state"], "provisioned")
        # A second run has nothing to do and creates nothing.
        again = FixtureProvider()
        code, out, err = self.run_cli(["run", "--apply", "--json"], provider=again,
                                      cloud=self.cloud)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["count"], 0)
        self.assertEqual(again.created, 0)

    def test_a_dry_run_writes_nothing(self) -> None:
        code, out, err = self.run_cli([
            "invite", "ada@example.com", "--plan", "Blackbox Plus", "--slug", SLUG,
            "--json",
        ])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["dry_run"])
        self.assertEqual(self.con.execute("SELECT count(*) FROM tenants").fetchone()[0], 0)

    def test_the_cli_invite_apply_draws_around_a_retired_slug(self) -> None:
        seed_retired_slug(self.con, "easy-salmon-54", "brave-otter-77")
        with mock.patch.object(
                dns, "secrets", draw_sequence("easy-salmon-54", "safe-cabin-02")):
            code, out, err = self.run_cli([
                "invite", "ada@example.com", "--plan", "Blackbox Plus",
                "--apply", "--json",
            ])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["slug"], "safe-cabin-02")
        slugs = [row[0] for row in self.con.execute(
            "SELECT slug FROM tenants ORDER BY slug")]
        self.assertEqual(slugs, ["safe-cabin-02"])
        self.assertEqual(
            self.con.execute(
                "SELECT count(*) FROM tenant_state WHERE slug = 'easy-salmon-54'"
            ).fetchone()[0],
            0,
        )

    def test_mark_paid_without_a_plan_records_the_nano(self) -> None:
        """The unflagged label is the tier the config orders — a Nano, not a Plus."""
        self.issue(plan=None)
        code, out, err = self.run_cli(["mark-paid", SLUG, "--apply", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["plan"], "Blackbox Nano")
        row = self.con.execute(
            "SELECT plan FROM tenants WHERE slug = ?", (SLUG,)).fetchone()
        self.assertEqual(row[0], "Blackbox Nano")

    def test_the_cli_exits_one_when_the_provision_fails(self) -> None:
        self.paid_claim()
        provider = FixtureProvider(fail_poll=True)
        code, out, err = self.run_cli(["run", "--interval", "0", "--apply", "--json"],
                                      provider=provider, cloud=self.cloud)
        self.assertEqual(code, 1, err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["results"][0]["ok"])
        self.assertEqual(provider.live(), [])


# --------------------------------------------------------------------- evidence


def transcript() -> None:
    """Print the card's end-to-end evidence; safe to rerun on a fresh box."""
    directory = Path(tempfile.mkdtemp(prefix="odile-claim-transcript-"))
    # ODL-924: the claim path mints the BX11 pair before the order, so the
    # transcript patches the same four seams the suite does; without them a
    # "safe to rerun" transcript would dial the real box API.
    seams = box_fixture.start_patchers()
    try:
        db_path = directory / "waitlist.db"
        outbox = directory / "outbox"
        config_path = directory / "config.yaml"
        pin_path = directory / "odile-verify.pin"
        hetzner_store = directory / "hetzner"
        hetzner_keys = directory / "keys"
        seed_pairs = directory / "seed-backup-pairs.json"
        hetzner_token = directory / "hetzner-api-token"
        hetzner_token.write_text("fixture-box-token\n", encoding="utf-8")
        hetzner_token.chmod(0o600)
        pin_path.write_text(json.dumps({
            "schema": 2,
            "provision_release": RELEASE,
            "measurement": MEASUREMENT,
            "releases": {RELEASE: {}},
        }), encoding="utf-8")
        config_path.write_text(
            "\n".join([
                "provider: servury",
                "reseller_key: fixture-reseller-key",
                "dns_token: fixture-dns-token",
                "dns_zone: odile.fyi",
                "dns_zone_id: fixture-zone-id",
                "default_plan_id: 113",
                "default_days: 31",
                f"state_db: {db_path}",
                f"outbox: {outbox}",
                "alert_email: ops@example.com",
                "backup_repo: sftp://backup@example.invalid/odile/{slug}",
                # The pin is the source; a stale `release:` must not win.
                f"release_pin: {pin_path}",
                f"release: {PROVIDER_RELEASE}",
                # ODL-924's pair paths, under this transcript's directory.
                "hetzner_box_id: 709870",
                f"hetzner_token: {hetzner_token}",
                f"hetzner_dir: {hetzner_store}",
                f"hetzner_keys: {hetzner_keys}",
                f"seed_backup_pairs: {seed_pairs}",
            ]) + "\n",
            encoding="utf-8",
        )
        config_path.chmod(0o600)
        config = Config.load(config_path)
        con = claim.open_db(db_path)
        cloud = CloudflareFixture()
        dns_client = dns.CloudflareDNS(
            "fixture-dns-token", ZONE, zone_id=ZONE_ID, transport=cloud
        )

        print("== invite ==")
        issued = claim.issue_claim(
            con, "ada@example.com", plan="Blackbox Plus", slug=SLUG, now=at(NOW)
        )
        print(f"tenant {issued.slug} · claim token {issued.token[:8]}… · "
              f"expires {issued.expires_at}")

        print("== accept (the web handler calls the same function) ==")
        accepted = claim.accept(con, issued.token, KEY_TEXT, now=at(NOW))
        print(f"{accepted.slug}: state={accepted.state} "
              f"key={accepted.key_fingerprint} paid={accepted.paid}")

        print("== provision (fixture provider + recorded Cloudflare) ==")
        provider = FixtureProvider()
        minted: dict[str, str] = {}
        original_rotate = claim._SEED.rotate

        def recording_rotate(*args, **kwargs):
            issued_token = original_rotate(*args, **kwargs)
            minted["token"] = issued_token["token"]
            return issued_token

        claim._SEED.rotate = recording_rotate
        try:
            result = claim.provision_tenant(
                con, SLUG, provider=provider, config=config, dns_client=dns_client,
                outbox=claim.ReadyOutbox(outbox), now=NOW, interval=0.0,
                # ODL-947: the mail is queued when the machine answers at its
                # own name; a transcript must not depend on public DNS.
                guest_probe=ready_answer(),
            )
        finally:
            claim._SEED.rotate = original_rotate
        print("fixture calls:", provider.calls)
        print("machine:", json.dumps(result.machine, sort_keys=True))
        print("pin:", json.dumps(json.loads(pin_path.read_text(encoding="utf-8")),
                                 sort_keys=True))
        print("tenants row:", json.dumps(dict(con.execute(
            "SELECT slug, state, server_id, ipv4, plan, release, expires_at,"
            " setup_token_hash FROM tenants WHERE slug = ?", (SLUG,)).fetchone()),
            sort_keys=True))
        print("tenant_state row:", json.dumps(dict(con.execute(
            "SELECT state, server_id, release FROM tenant_state WHERE slug = ?",
            (SLUG,)).fetchone()), sort_keys=True))
        print("claim status:", json.dumps(claim.tenant_status(
            con, SLUG, outbox=claim.ReadyOutbox(outbox)), sort_keys=True))
        print("dns:", json.dumps(
            next(iter(cloud.records.values())), sort_keys=True
        ))
        kit = Path(result.kit_path)
        kit_text = kit.read_text(encoding="utf-8")
        kit_visit = [line for line in kit_text.splitlines()
                     if line.startswith("Open ") and "/first-visit." in line][0]
        stored = con.execute(
            "SELECT token_hash, instance_id, expires_at FROM seed_tokens"
        ).fetchone()
        print("kit's first-visit line:", kit_visit)
        print("setup token: stored hash:", stored["token_hash"],
              "instance:", stored["instance_id"], "expires:", stored["expires_at"])
        message = email.message_from_bytes(
            Path(result.email_path).read_bytes(), policy=email_policy.default
        )
        print("queued email:", result.email_path)
        print("  To:", message["To"])
        print("  Subject:", message["Subject"])
        print("  body:")
        body = message.get_body(preferencelist=("plain",)).get_content()
        for line in body.splitlines():
            print("   |", line)
        print("setup token printed in the mail or the kit:",
              "?t=" in body or "?t=" in kit_text)
        print("  attachment:", [a.get_filename() for a in message.iter_attachments()])
        print(f"kit: {kit} ({len(kit_text.splitlines())} lines, "
              f"mode {oct(kit.stat().st_mode & 0o777)})")
        print("files queued:", sorted(p.name for p in (outbox / 'ready').iterdir()))

        print("== the tenant's BX11 pair: the store of record and the seed ==")
        box = box_fixture.box_for(hetzner_store)
        box_pair = [account for account in box.accounts
                    if re.fullmatch(r"odile-%s-(rw|ro)" % re.escape(SLUG),
                                    account["name"])]
        print("box pair:", [(account["name"], account["home_directory"],
                            account["access_settings"]["readonly"])
                           for account in box_pair])
        store = hetzner_store / ("odile-%s.env" % SLUG)
        print("store of record:", store, "mode", oct(store.stat().st_mode & 0o777))
        entry = claim._SEED.load_backup_pairs(str(seed_pairs))[SLUG]
        shown = dict(entry)
        for key in ("ssh_private_key", "readonly_ssh_private_key"):
            shown[key] = "%s … %d bytes" % (entry[key].splitlines()[0],
                                            len(entry[key].encode()))
        shown["known_hosts"] = " | ".join(line.split(" ")[0]
                                          for line in entry["known_hosts"].splitlines())
        print("seed handoff:", json.dumps(shown, sort_keys=True))
        exchanged = claim._SEED.redeem(
            con, minted["token"], result.server_id, dict(SEED_CONFIG),
            backup_pairs_file=str(seed_pairs), identity=SEED_IDENTITY,
            keys={}, now=datetime.fromtimestamp(NOW + 60, timezone.utc),
        )
        block = dict(exchanged["backup"])
        for key in ("ssh_private_key", "readonly_ssh_private_key"):
            block[key] = "%s … %d bytes" % (block[key].splitlines()[0],
                                            len(block[key].encode()))
        block["known_hosts"] = " | ".join(line.split(" ")[0] for line in
                                          block["known_hosts"].splitlines())
        print("seed backup block:", json.dumps(block, sort_keys=True))
        print("seed top-level backup_repo_url:", exchanged["backup_repo_url"])
        print("row detail:", json.dumps(json.loads(con.execute(
            "SELECT detail FROM tenant_state WHERE slug = ?", (SLUG,)
        ).fetchone()["detail"]), sort_keys=True))

        print("== retry ==")
        again = FixtureProvider()
        retry = claim.provision_tenant(
            con, SLUG, provider=again, config=config, dns_client=dns_client,
            outbox=claim.ReadyOutbox(outbox), now=NOW + 60, interval=0.0,
        )
        print(f"created={retry.created} skipped={retry.skipped} "
              f"create calls={again.created} emails="
              f"{len([p for p in (outbox / 'ready').iterdir() if p.suffix == '.eml'])}")

        print("== odilectl status on the claim-provisioned tenant ==")
        status_out, status_err = io.StringIO(), io.StringIO()
        code = odilectl_cli.main(
            ["--config", str(config_path), "status", SLUG, "--db", str(db_path)],
            provider_factory=lambda _config: provider,
            stdout=status_out,
            stderr=status_err,
        )
        print(status_out.getvalue().rstrip())
        if status_err.getvalue().strip():
            print("stderr:", status_err.getvalue().strip())
        print("exit:", code)

        print("== the pin has no provision_release: nothing is ordered ==")
        unpinned_db = directory / "unpinned.db"
        bare_pin = directory / "odile-verify.bare.pin"
        bare_pin.write_text(json.dumps({"schema": 2, "releases": {}}), encoding="utf-8")
        unpinned_config_path = directory / "unpinned-config.yaml"
        unpinned_config_path.write_text("\n".join([
            "provider: servury",
            "reseller_key: fixture-reseller-key",
            "default_plan_id: 113",
            f"state_db: {unpinned_db}",
            f"outbox: {directory / 'unpinned-outbox'}",
            f"release_pin: {bare_pin}",
            f"expected_measurement: {MEASUREMENT}",
        ]) + "\n", encoding="utf-8")
        unpinned_config_path.chmod(0o600)
        unpinned_con = claim.open_db(unpinned_db)
        try:
            unpinned = claim.issue_claim(
                unpinned_con, "bare@example.com", plan="Blackbox Plus",
                slug="odl-b0b0b0", now=at(NOW),
            )
            claim.accept(unpinned_con, unpinned.token, KEY_TEXT, now=at(NOW))
            empty = FixtureProvider()
            try:
                claim.provision_tenant(
                    unpinned_con, unpinned.slug, provider=empty,
                    config=Config.load(unpinned_config_path),
                    outbox=claim.ReadyOutbox(directory / "unpinned-outbox"),
                    now=NOW, interval=0.0,
                )
                print("refused: NO — provision_tenant returned")
            except UsageError as error:
                print("refusal:", error)
            print("provider calls:", empty.calls)
            print("tenant:", json.dumps(dict(unpinned_con.execute(
                "SELECT state, server_id, ipv4, release FROM tenants WHERE slug = ?",
                (unpinned.slug,)).fetchone()), sort_keys=True))
            print("tenant_state rows with a server:",
                  unpinned_con.execute(
                      "SELECT count(*) FROM tenant_state WHERE server_id IS NOT NULL"
                  ).fetchone()[0])
        finally:
            unpinned_con.close()

        print("== failed provision ==")
        db2 = directory / "fail.db"
        con2 = claim.open_db(db2)
        issued2 = claim.issue_claim(
            con2, "fail@example.com", plan="Blackbox Plus", slug="odl-a1b2c3",
            now=at(NOW),
        )
        claim.accept(con2, issued2.token, KEY_TEXT, now=at(NOW))
        failing = FixtureProvider(fail_poll=True)
        failed = claim.provision_tenant(
            con2, issued2.slug, provider=failing, config=config, dns_client=dns_client,
            outbox=claim.ReadyOutbox(directory / "fail-outbox"), now=NOW, interval=0.0,
        )
        print("fixture calls:", failing.calls)
        print("machine states:", [m.state for m in failing.machines.values()])
        print("tenant:", json.dumps(dict(con2.execute(
            "SELECT state, server_id, ipv4 FROM tenants WHERE slug = ?",
            (issued2.slug,)).fetchone()), sort_keys=True))
        print("alert:", failed.alert_path)
        print("status:", json.dumps(claim.tenant_status(
            con2, issued2.slug, outbox=claim.ReadyOutbox(directory / "fail-outbox")
        ), sort_keys=True))
        failing.fail_poll = False
        retried = claim.provision_tenant(
            con2, issued2.slug, provider=failing, config=config, dns_client=dns_client,
            outbox=claim.ReadyOutbox(directory / "fail-outbox"), now=NOW + 120,
            interval=0.0,
        )
        print("retry after failure:", retried.ok, retried.server_id,
              "live machines:", len(failing.live()), "/", len(failing.machines),
              "states:", [m.state for m in failing.machines.values()])

        print("== web claim ==")
        web_db = directory / "web.db"
        con3 = claim.open_db(web_db)
        web_now = datetime.now(timezone.utc)
        web_issue = claim.issue_claim(
            con3, "web@example.com", plan="Blackbox Plus", slug="odl-0a1b2c",
            now=web_now,
        )
        con3.close()
        proc, port = start_app(web_db, directory / "attest.json")
        try:
            status, text = post_claim(port, {"token": web_issue.token, "key": KEY_TEXT})
            print("POST /claim ->", status, text.strip())
            status2, text2 = post_claim(port, {"token": web_issue.token, "key": KEY_TEXT})
            print("POST /claim again ->", status2, text2.strip())
        finally:
            stop_app(proc)
        web_con = claim.open_db(web_db)
        web_provider = FixtureProvider()
        web_result = claim.provision_tenant(
            web_con, "odl-0a1b2c", provider=web_provider, config=config,
            dns_client=dns_client, outbox=claim.ReadyOutbox(outbox),
            now=int(web_now.timestamp()) + 300, interval=0.0,
        )
        print("worker after the web claim:",
              web_result.ok, web_result.server_id, web_result.email_path)
        web_con.close()

        print("== the 51st pair is refused before the paid call ==")
        index = 0
        while len([account for account in box.accounts
                   if account["name"].endswith("-rw")]) < 50:
            box.add_pair("odl-fill%03d" % index)
            index += 1
        boxes = len([account for account in box.accounts
                     if account["name"].endswith("-rw")])
        fifty_db = directory / "fifty.db"
        fifty_con = claim.open_db(fifty_db)
        try:
            issued_fifty = claim.issue_claim(
                fifty_con, "fifty@example.com", plan="Blackbox Plus",
                slug="odl-5b5b5b", now=at(NOW),
            )
            claim.accept(fifty_con, issued_fifty.token, KEY_TEXT, now=at(NOW))
            before = len(box.calls)
            provider_fifty = FixtureProvider()
            result_fifty = claim.provision_tenant(
                fifty_con, "odl-5b5b5b", provider=provider_fifty, config=config,
                dns_client=dns_client,
                outbox=claim.ReadyOutbox(directory / "fifty-outbox"),
                now=NOW, interval=0.0,
            )
            print("pairs now on the box:", boxes)
            print("ok:", result_fifty.ok, "· reason:", result_fifty.reason)
            print("provider calls:", provider_fifty.calls,
                  "· box POSTs after the count:",
                  len([call for call in box.calls[before:] if call[0] == "POST"]))
            print("tenant:", json.dumps(dict(fifty_con.execute(
                "SELECT state, server_id FROM tenants WHERE slug = ?",
                ("odl-5b5b5b",)).fetchone()), sort_keys=True))
        finally:
            fifty_con.close()
        con.close()
        con2.close()
    finally:
        for patcher in seams:
            patcher.stop()
        shutil.rmtree(directory, ignore_errors=True)


class TransferOwnershipTests(ClaimBase):
    """ODL-1112: a claim record retires or refuses the machine's prior tenant."""

    PRIOR = "odl-prior1"
    S = "srv-prior001"

    def seed_prior(self, *, state_name: str = "destroyed", role: str = "account") -> None:
        self.con.execute(
            "INSERT INTO tenant_state (slug, state, role, server_id, hostname,"
            " ipv4, detail, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, '203.0.113.9', '{}',"
            " '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
            (self.PRIOR, state_name, role, self.S, self.PRIOR),
        )
        self.con.execute(
            "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
            " server_id, ipv4, release, created_at)"
            " VALUES (?, 'prior@example.com', ?, 'active', 'alpha', ?,"
            " '203.0.113.9', '2026.11.1', '2026-12-01T00:00:00Z')",
            (self.PRIOR, KEY_TEXT, self.S),
        )
        self.con.commit()

    def adopted_provider(self) -> FixtureProvider:
        provider = FixtureProvider()
        provider.machines[self.S] = Machine(
            server_id=self.S, hostname=SLUG, state="active",
            ipv4="203.0.113.9", plan_id=113, expires_at=MACHINE_EXPIRES,
            raw_status="active",
        )
        return provider

    def snapshot(self):
        return {
            "tenant_state": [dict(r) for r in self.con.execute(
                "SELECT * FROM tenant_state ORDER BY slug")],
            "tenants": [dict(r) for r in self.con.execute(
                "SELECT * FROM tenants ORDER BY slug")],
            "events": [dict(r) for r in self.con.execute(
                "SELECT * FROM events ORDER BY id")],
            "alerts": self.alerts(),
        }

    def test_a_destroyed_zombie_is_released_when_the_machine_is_recorded(self):
        self.paid_claim()
        self.seed_prior(state_name="destroyed")
        pool.record_pool(
            self.con, self.PRIOR,
            {"server_id": self.S, "ipv4": "203.0.113.9", "hostname": self.PRIOR},
            reason="offboard", at="2026-12-01T00:00:00Z",
        )
        provider = self.adopted_provider()

        result = self.provision(provider)

        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.server_id, self.S)
        prior = self.con.execute(
            "SELECT * FROM tenant_state WHERE slug = ?", (self.PRIOR,)).fetchone()
        self.assertEqual(prior["state"], "destroyed")
        self.assertIsNone(prior["server_id"])
        self.assertEqual(
            json.loads(prior["detail"])["released"]["server_id"], self.S)
        prior_web = self.con.execute(
            "SELECT server_id, ipv4 FROM tenants WHERE slug = ?",
            (self.PRIOR,)).fetchone()
        self.assertIsNone(prior_web["server_id"])
        self.assertIsNone(prior_web["ipv4"])
        self.assertIsNone(pool.row(self.con, self.S))
        self.assertEqual(self.tenant()["server_id"], self.S)
        spine = self.con.execute(
            "SELECT server_id FROM tenant_state WHERE slug = ?", (SLUG,)).fetchone()
        self.assertEqual(spine["server_id"], self.S)

    def test_a_live_prior_tenant_refuses_with_zero_writes(self):
        self.paid_claim()
        self.seed_prior(state_name="ready")
        provider = self.adopted_provider()
        before = self.snapshot()

        with self.assertRaises(claim.TransferConflict) as raised:
            self.provision(provider)

        text = str(raised.exception)
        self.assertIn(self.PRIOR, text)
        self.assertIn("ready", text)
        self.assertIn("odilectl destroy", text)
        self.assertIn("odilectl release", text)
        self.assertEqual(provider.calls, [], "the provider was called")
        self.assertEqual(self.snapshot(), before, "a refusal wrote to the database")

    def test_an_operator_owned_prior_tenant_refuses_with_zero_writes(self):
        self.paid_claim()
        self.seed_prior(state_name="ready", role="demo")
        provider = self.adopted_provider()
        before = self.snapshot()

        with self.assertRaises(claim.TransferConflict) as raised:
            self.provision(provider)

        text = str(raised.exception)
        self.assertIn("operator-owned", text)
        self.assertIn("demo", text)
        self.assertEqual(provider.calls, [])
        self.assertEqual(self.snapshot(), before)


class NanoDefaultTests(unittest.TestCase):
    """The config's provisioning defaults describe a Nano, never a Core.

    Plan 138 is the Canada Blackbox Nano (1 vCPU / 2 GB / 25 GB). The
    provisioning default term is 31 days (Savio, 2026-12-02,
    `docs/ops/SERVURY-TERM-POLICY.md`); this class builds a 365-day config on
    purpose, to prove the order reads the term from the config rather than
    defaulting. The 31-day fallback used when `default_days` is absent is
    Nano's own minimum term, not a Core default.
    """

    def config(self, **values):
        directory = tempfile.mkdtemp(prefix="odile-nano-")
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        base = {"default_plan_id": "138", "default_days": "365", "default_vcpus": "1"}
        base.update(values)
        path = Path(directory) / "config.yaml"
        path.write_text(
            "".join(f"{key}: {value}\n" for key, value in base.items() if value is not None),
            encoding="utf-8")
        path.chmod(0o600)
        return Config(path, {key: value for key, value in base.items() if value is not None})

    def test_the_shipped_defaults_reach_the_order_and_the_kit(self):
        config = self.config()
        self.assertEqual(
            (claim._plan_id(config), claim._days(config), claim._vcpus(config)),
            (138, 365, 1))

    def test_a_missing_plan_is_refused_rather_than_defaulted_to_a_core(self):
        config = self.config(default_plan_id=None)
        with self.assertRaises(ConfigError):
            claim._plan_id(config)

    def test_a_missing_term_is_the_nano_minimum_not_a_core_default(self):
        config = self.config(default_days=None)
        self.assertEqual(claim._days(config), 31)

    def test_the_unflagged_mark_paid_records_a_nano(self):
        """`tenants.plan` is the tier a human later reads; an unflagged write is a Nano.

        The machine an unflagged `claim mark-paid` precedes is the config's
        order — plan 138 — so the label the CLI writes must name the same tier.
        """
        self.assertEqual(claim.DEFAULT_PLAN_NAME, "Blackbox Nano")
        args = claim.build_parser().parse_args(
            ["--config", "/etc/odile/config.yaml", "mark-paid", "odl-7f3a2c"])
        self.assertEqual(args.plan, "Blackbox Nano")


if __name__ == "__main__":
    if sys.argv[1:] == ["--transcript"]:
        transcript()
    else:
        unittest.main(verbosity=2)
