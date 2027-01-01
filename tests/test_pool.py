"""Tests for the recycle pool: the migration, the atomic draw and the reaper.

ADR-009 §4. Every test drives a real SQLite file, because the properties the
card names — a conditional `UPDATE`'s `rowcount`, a table CHECK and two
connections racing one row — only exist in the database.

The last class is not about a database: it walks `odilectl/` and fails if a
new `pool.settle(...)` or `pool.reap(...)` drops `provider=`, the keyword that
puts a drawn machine's own name back.
"""

from __future__ import annotations

import ast
import contextlib
import fcntl
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from odilectl import pool
from odilectl.providers.base import Machine, Provider

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_pool.py`
    import test_suite_isolation  # noqa: E402

OLD_SCHEMA = """\
CREATE TABLE IF NOT EXISTS machine_pool (
    server_id   TEXT    PRIMARY KEY,
    ipv4        TEXT,
    hostname    TEXT,
    released_at TEXT    NOT NULL,
    state       TEXT    NOT NULL DEFAULT 'available'
                CHECK (state IN ('available', 'wiping', 'ready')),
    detail      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail))
);
"""

NOW = "2026-12-07T12:00:00Z"
SOON = "2026-12-07T14:00:00Z"

#: `settle` and `reap` are the two calls whose provider puts a drawn machine's
#: own name back; without it the box stays named for the account that never got
#: it (`2 machines are named <slug>`, measured 2026-12-09).
POOL_RENAME_METHODS = frozenset({"settle", "reap"})
POOL_MODULES = frozenset({"pool", "pool_module"})
ODILECTL = Path(__file__).resolve().parent.parent / "odilectl"


def pool_rename_calls_in(directory: Path) -> list[tuple[str, bool]]:
    """Every `pool.settle`/`pool.reap` call under `directory`, with its verdict.

    Each item is `("odilectl/provision.py:1983", passes)`, named from the
    directory's parent so a reader can open the path the failure prints. A call
    passes when its keyword list carries `provider`; `settle` and `reap` take
    the provider keyword-only, so keyword is the only way it can arrive.
    `ast.walk` sees a call inside a `try` or an `except` like any other — the
    site t_f2802c3a's round 1 missed lived in one. Only `pool.` and
    `pool_module.` are the pool's: `dns.py`'s `client.settle` is a different
    object with a different meaning.
    """
    calls: list[tuple[str, bool]] = []
    for file in sorted(directory.rglob("*.py")):
        source = file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file))
        relative = file.relative_to(directory.parent)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if not isinstance(function, ast.Attribute):
                continue
            if function.attr not in POOL_RENAME_METHODS:
                continue
            if not (isinstance(function.value, ast.Name)
                    and function.value.id in POOL_MODULES):
                continue
            passes = any(keyword.arg == "provider" for keyword in node.keywords)
            calls.append((f"{relative}:{node.lineno}", passes))
    return calls


def machine(server_id: str, *, plan: int = 138, state: str = "active",
            hostname: str = "odl-old") -> Machine:
    return Machine(server_id=server_id, hostname=hostname, state=state,
                   ipv4="203.0.113.10", plan_id=plan, expires_at=1797000000)


class RenamingProvider(Provider):
    """The one call the draw makes: rename, recorded."""

    name = "fixture"

    def __init__(self, *, fail: bool = False) -> None:
        self.renamed: list[tuple[str, str]] = []
        self.fail = fail
        # The machine's current name at the provider, so a test can count the
        # boxes a slug would collide with instead of trusting a call list.
        self.named: dict[str, str] = {}

    def create(self, spec):  # pragma: no cover - the pool never creates
        raise AssertionError("the pool must not create a machine")

    def poll(self, server_id, *, timeout=900.0, interval=10.0):  # pragma: no cover
        raise AssertionError("the pool must not poll a machine")

    def power(self, server_id, action):  # pragma: no cover
        raise AssertionError("the pool must not power a machine")

    def terminate(self, server_id):  # pragma: no cover
        raise AssertionError("the pool must not terminate a machine")

    def list(self):  # pragma: no cover
        raise AssertionError("the caller owns the list")

    def rename(self, server_id: str, hostname: str) -> Machine:
        self.renamed.append((server_id, hostname))
        if self.fail:
            raise RuntimeError("provider refused the rename")
        self.named[server_id] = hostname
        return machine(server_id, hostname=hostname)


class PoolBase(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="odile-pool-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.directory,
                                                             ignore_errors=True))
        self.db = self.directory / "waitlist.db"
        self.connection = sqlite3.connect(str(self.db))
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)
        self.lock = self.directory / "recycle.lock"
        patcher = mock.patch.object(pool, "LOCK_PATH", self.lock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tenants(self) -> None:
        self.connection.execute(
            "CREATE TABLE tenants (slug TEXT PRIMARY KEY, server_id TEXT)"
        )
        self.connection.commit()

    def insert(self, server_id: str, released: str, *, state: str = "available",
               failures: int = 0, reserved_by: str | None = None,
               reserved_until: str | None = None, hostname: str = "odl-old") -> None:
        pool.ensure(self.connection)
        self.connection.execute(
            "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
            " state, reserved_by, reserved_at, reserved_until, failures, detail)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '{}')",
            (server_id, "203.0.113.10", hostname, released, state, reserved_by,
             NOW if reserved_by else None, reserved_until, failures),
        )
        self.connection.commit()


class MigrationTests(PoolBase):
    def old_table(self, rows: list[tuple[str, str, str]]) -> None:
        self.connection.executescript(OLD_SCHEMA)
        for server_id, released, state in rows:
            self.connection.execute(
                "INSERT INTO machine_pool (server_id, ipv4, hostname, released_at,"
                " state, detail) VALUES (?, ?, ?, ?, ?, ?)",
                (server_id, "203.0.113.10", "odl-old", released, state,
                 json.dumps({"reason": "offboard", "slug": "odl-old"})),
            )
        self.connection.commit()

    def test_the_migration_is_idempotent_and_copies_every_legacy_state(self) -> None:
        # The bench's two rows were `available`; a legacy `wiping` row has NULL
        # holder columns and would violate the new CHECK if copied as `wiping`.
        self.old_table([
            ("srv-a", "2026-12-01T19:02:21Z", "available"),
            ("srv-b", "2026-12-01T19:02:47Z", "available"),
            ("srv-c", "2026-12-01T19:02:59Z", "wiping"),
            ("srv-d", "2026-12-01T19:03:01Z", "ready"),
        ])
        self.assertEqual(pool.ensure(self.connection), "migrated")
        self.assertEqual(pool.ensure(self.connection), "same")
        rows = pool.rows(self.connection)
        self.assertEqual([row["server_id"] for row in rows],
                         ["srv-a", "srv-b", "srv-c", "srv-d"])
        self.assertEqual({row["state"] for row in rows}, {"available"})
        self.assertEqual({row["failures"] for row in rows}, {0})
        self.assertEqual([row["released_at"] for row in rows],
                         ["2026-12-01T19:02:21Z", "2026-12-01T19:02:47Z",
                          "2026-12-01T19:02:59Z", "2026-12-01T19:03:01Z"])
        # The detail survives the rebuild.
        self.assertEqual(json.loads(rows[0]["detail"])["reason"], "offboard")

    def test_a_read_before_the_migration_sees_the_old_rows(self) -> None:
        """`offboard`/`reconcile` on an upgraded host read before `ensure`."""
        self.old_table([("srv-a", "2026-12-01T19:02:21Z", "available")])
        self.assertEqual([item["server_id"] for item in pool.rows(self.connection)],
                         ["srv-a"])
        legacy = pool.row(self.connection, "srv-a")
        self.assertEqual((legacy or {}).get("state"), "available")

    def test_ensure_creates_then_is_a_no_op(self) -> None:
        self.assertEqual(pool.ensure(self.connection), "created")
        self.assertEqual(pool.ensure(self.connection), "same")
        self.assertTrue(self.lock.parent.is_dir())

    def test_the_new_check_accepts_a_reservation_and_refuses_one_without_a_deadline(self) -> None:
        pool.ensure(self.connection)
        self.connection.execute(
            "INSERT INTO machine_pool (server_id, released_at, state,"
            " reserved_by, reserved_at, reserved_until)"
            " VALUES ('srv-a', ?, 'reserved', 'odl-new', ?, ?)",
            (NOW, NOW, SOON),
        )
        self.connection.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO machine_pool (server_id, released_at, state,"
                " reserved_by) VALUES ('srv-b', ?, 'reserved', 'odl-new')",
                (NOW,),
            )
        self.connection.rollback()


class DrawTests(PoolBase):
    def test_one_available_row_two_connections_exactly_one_wins(self) -> None:
        self.insert("srv-a", "2026-12-01T19:02:21Z")
        second = sqlite3.connect(str(self.db))
        second.row_factory = sqlite3.Row
        self.addCleanup(second.close)
        first = pool.acquire(self.connection, [machine("srv-a")], slug="odl-one",
                             now=NOW)
        loser = pool.acquire(second, [machine("srv-a")], slug="odl-two", now=NOW)
        self.assertIsNotNone(first)
        self.assertEqual(first.server_id, "srv-a")
        self.assertIsNone(loser, "two runs claimed one machine")
        row = pool.row(self.connection, "srv-a")
        self.assertEqual(row["state"], "reserved")
        self.assertEqual(row["reserved_by"], "odl-one")
        self.assertEqual(row["reserved_until"], SOON)

    def test_the_order_is_fcfs_and_a_failed_machine_sorts_last(self) -> None:
        # Inserted out of order: the draw must read released_at, then id.
        self.insert("srv-c", "2026-12-02T00:00:00Z")
        self.insert("srv-b", "2026-12-01T00:00:00Z", failures=1)
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        machines = [machine(name) for name in ("srv-a", "srv-b", "srv-c")]
        lease = pool.acquire(self.connection, machines, slug="odl-new", now=NOW)
        self.assertEqual(lease.server_id, "srv-a")
        lease = pool.acquire(self.connection, machines, slug="odl-two", now=NOW)
        self.assertEqual(lease.server_id, "srv-c")
        # Only the failed machine is left, and it is still drawable.
        lease = pool.acquire(self.connection, machines, slug="odl-three", now=NOW)
        self.assertEqual(lease.server_id, "srv-b")

    def test_a_core_is_never_drawn_for_a_person(self) -> None:
        self.insert("srv-core", "2026-12-01T00:00:00Z")
        self.insert("srv-nano", "2026-12-01T01:00:00Z")
        machines = [machine("srv-core", plan=108), machine("srv-nano", plan=138)]
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            lease = pool.acquire(self.connection, machines, slug="odl-new", now=NOW)
        self.assertEqual(lease.server_id, "srv-nano")
        self.assertIn("pool: skip srv-core plan 108 (Blackbox Core) — never drawn "
                      "for a person", captured.getvalue())

    def test_a_machine_the_account_lost_or_a_tenant_names_is_skipped(self) -> None:
        self.tenants()
        self.insert("srv-gone", "2026-12-01T00:00:00Z")
        self.insert("srv-held", "2026-12-01T01:00:00Z")
        self.insert("srv-free", "2026-12-01T02:00:00Z")
        self.connection.execute(
            "INSERT INTO tenants (slug, server_id) VALUES ('odl-held', 'srv-held')"
        )
        self.connection.commit()
        machines = [machine("srv-held"), machine("srv-free")]
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            lease = pool.acquire(self.connection, machines, slug="odl-new", now=NOW)
        self.assertEqual(lease.server_id, "srv-free")
        output = captured.getvalue()
        self.assertIn("pool: skip srv-gone not on the provider account", output)
        self.assertIn("pool: skip srv-held named by tenant odl-held", output)

    def test_all_candidates_failing_returns_none(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        lease = pool.acquire(self.connection, [machine("srv-a", state="pending")],
                             slug="odl-new", now=NOW)
        self.assertIsNone(lease)
        self.assertEqual(pool.row(self.connection, "srv-a")["state"], "available")

    def test_a_rename_failure_releases_with_one_failure_and_tries_the_next(self) -> None:
        self.tenants()
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        self.insert("srv-b", "2026-12-01T01:00:00Z")
        provider = RenamingProvider(fail=True)
        # First candidate fails; the provider cannot rename, so every candidate
        # fails and the draw returns None with both back in the pool.
        lease = pool.acquire(self.connection,
                             [machine("srv-a"), machine("srv-b")],
                             slug="odl-new", now=NOW, provider=provider)
        self.assertIsNone(lease)
        for server_id in ("srv-a", "srv-b"):
            row = pool.row(self.connection, server_id)
            self.assertEqual(row["state"], "available")
            self.assertEqual(row["failures"], 1)
            self.assertEqual(json.loads(row["detail"])["last_failure"]["step"],
                             "rename failed")

    def test_a_draw_renames_through_the_provider(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                             now=NOW, provider=provider)
        self.assertEqual(provider.renamed, [("srv-a", "odl-new")])
        self.assertEqual(lease.machine.hostname, "odl-new")

    def test_a_resume_renews_the_same_lease_without_a_second_claim(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON)
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                             now=NOW)
        self.assertEqual(lease.server_id, "srv-a")
        self.assertEqual(lease.reserved_until, SOON)

    def test_the_dry_run_peek_writes_nothing(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        before = pool.rows(self.connection)
        lease = pool.peek(self.connection, None, slug="odl-new")
        self.assertEqual(lease.server_id, "srv-a")
        self.assertEqual(pool.rows(self.connection), before)

    def test_a_dry_run_pool_is_none_with_a_reason(self) -> None:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            lease = pool.peek(self.connection, None, slug="odl-new")
        self.assertIsNone(lease)
        self.assertIn("pool.draw: none (no machine_pool table yet)",
                      captured.getvalue())


class LeaseTests(PoolBase):
    def test_record_pool_keeps_a_reserved_row_and_names_the_holder(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-owner", reserved_until=SOON)
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            kept = pool.record_pool(
                self.connection, "odl-release",
                {"server_id": "srv-a", "ipv4": "203.0.113.10",
                 "hostname": "odl-old"},
                reason="offboard", at=NOW,
            )
        self.assertEqual(kept["state"], "reserved")
        self.assertIn("pool: srv-a kept reserved by odl-owner; release by "
                      "odl-release ignored", captured.getvalue())
        self.assertEqual(pool.row(self.connection, "srv-a")["reserved_by"],
                         "odl-owner")

    def test_settle_drops_a_bound_row_and_releases_an_unbound_one(self) -> None:
        self.tenants()
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON)
        self.insert("srv-b", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON)
        self.connection.execute(
            "INSERT INTO tenants (slug, server_id) VALUES ('odl-new', 'srv-a')"
        )
        self.connection.commit()
        self.connection.execute(
            "UPDATE machine_pool SET hostname = 'odl-new' WHERE server_id = 'srv-a'"
        )
        self.connection.commit()
        lease = pool.Lease(server_id="srv-a", slug="odl-new")
        self.assertIsNone(pool.settle(self.connection, lease, reason="done"))
        self.assertIsNone(pool.row(self.connection, "srv-a"))
        other = pool.Lease(server_id="srv-b", slug="odl-new")
        pool.settle(self.connection, other, reason="recycle failed: build")
        row = pool.row(self.connection, "srv-b")
        self.assertEqual(row["state"], "available")
        self.assertEqual(row["failures"], 1)
        # settle is idempotent: a released row is left alone, not counted twice.
        pool.settle(self.connection, other, reason="again")
        self.assertEqual(pool.row(self.connection, "srv-b")["failures"], 1)

    def test_bind_deletes_the_pool_row(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON)
        self.assertTrue(pool.bind(self.connection, "srv-a"))
        self.assertIsNone(pool.row(self.connection, "srv-a"))

    def test_settle_renames_a_failed_draw_back_to_the_pool_s_own_name(self) -> None:
        """Measured 2026-12-09: a failed draw left a pool machine named `odl-69f886`.

        The draw renames the machine to the account's slug; when the recycle
        refuses, settle returns it to `available` but the machine kept the
        slug, and every later run refused with `2 machines are named
        odl-69f886` (04:23:47Z and 04:40:05Z). Settle must put the name back,
        and only a settle that could rename may drop the remembered name.
        """
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                            now=NOW, provider=provider)
        self.assertEqual(provider.renamed, [("srv-a", "odl-new")])
        self.assertEqual(pool.row(self.connection, "srv-a")["state"], "reserved")

        pool.settle(self.connection, lease, reason="recycle failed: build",
                    now=NOW, provider=provider)
        self.assertEqual(provider.renamed,
                         [("srv-a", "odl-new"), ("srv-a", "odl-old")])
        row = pool.row(self.connection, "srv-a")
        self.assertEqual((row["state"], row["hostname"]), ("available", "odl-old"))
        self.assertEqual(json.loads(row["detail"])["previous_hostname"], "",
                         "the restored name was left pending")
        # Idempotent: a second settle renames nothing and counts nothing twice.
        pool.settle(self.connection, lease, reason="again", now=NOW,
                    provider=provider)
        self.assertEqual(len(provider.renamed), 2)
        self.assertEqual(pool.row(self.connection, "srv-a")["failures"], 1)

    def test_settle_restores_the_recorded_name_after_the_recycle_already_released(self) -> None:
        # The recycle's own failure path calls `release` first, so settle sees
        # `available`; it must still rename back (the row keeps the draw's name
        # in `detail` until a settle with a provider has put the name back).
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                            now=NOW, provider=provider)
        pool.release(self.connection, lease, reason="build: refused", failed=True,
                     out=lambda line: None)
        self.assertEqual(pool.row(self.connection, "srv-a")["state"], "available")
        pool.settle(self.connection, lease, reason="build: refused", now=NOW,
                    provider=provider)
        self.assertEqual(provider.renamed[-1], ("srv-a", "odl-old"))

    def test_a_resumed_lease_settles_back_to_the_pool_row_s_own_hostname(self) -> None:
        # A row reserved before a crash has no remembered name; the pool's own
        # `hostname` column is the name it was released under.
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON, hostname="odl-old")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                            now=NOW, provider=provider)
        self.assertEqual(lease.server_id, "srv-a")
        pool.settle(self.connection, lease, reason="crashed", now=NOW,
                    provider=provider)
        self.assertEqual(provider.renamed, [("srv-a", "odl-old")])

    def test_a_refused_rename_back_keeps_the_name_pending_for_the_next_settle(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                            now=NOW, provider=provider)
        refusing = RenamingProvider(fail=True)
        out: list[str] = []
        pool.settle(self.connection, lease, reason="build: refused", now=NOW,
                    provider=refusing, out=out.append)
        row = pool.row(self.connection, "srv-a")
        self.assertEqual(json.loads(row["detail"])["previous_hostname"], "odl-old")
        self.assertTrue(any("odl-old" in line for line in out), out)
        working = RenamingProvider()
        pool.settle(self.connection, lease, reason="retry", now=NOW,
                    provider=working)
        self.assertEqual(working.renamed, [("srv-a", "odl-old")])
        self.assertEqual(
            json.loads(pool.row(self.connection, "srv-a")["detail"])["previous_hostname"],
            "")

    def test_settle_without_a_provider_leaves_the_name_alone(self) -> None:
        # Every existing caller passes no provider; the row must not gain a
        # half-applied rename it can never finish.
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        lease = pool.Lease(server_id="srv-a", slug="odl-new")
        pool.settle(self.connection, lease, reason="build: refused", now=NOW)
        row = pool.row(self.connection, "srv-a")
        self.assertEqual(row["state"], "available")
        self.assertEqual(json.loads(row["detail"]).get("previous_hostname"),
                         "odl-old")


class ReaperTests(PoolBase):
    def test_an_expired_unbound_lease_returns_available_with_one_failure(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-dead", reserved_until="2026-12-07T10:00:00Z")
        actions = pool.reap(self.connection, now=NOW)
        self.assertEqual([item["action"] for item in actions], ["available"])
        row = pool.row(self.connection, "srv-a")
        self.assertEqual(row["state"], "available")
        self.assertEqual(row["failures"], 1)
        self.assertEqual(json.loads(row["detail"])["last_failure"]["step"],
                         "lease expired")

    def test_reap_renames_an_expired_draw_back_to_the_pool_s_own_name(self) -> None:
        """A worker killed mid-draw leaves `reserved`; reap must put the name back.

        `pool.acquire` renames the machine to the account's slug as its first
        write (ADR-009 §4). When the worker dies before settle, the reaper is
        the only caller between the draw and the next order, and every later
        order refuses `2 machines are named <slug>` (measured 2026-12-09T04:23:47Z
        and 04:40:05Z). Reap renames once, clears the pending name, and says so
        the way settle does.
        """
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        provider = RenamingProvider()
        pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                     now=NOW, provider=provider)
        self.assertEqual(provider.renamed, [("srv-a", "odl-new")])
        # The worker is killed: nothing renews the lease, and it expires.
        self.connection.execute(
            "UPDATE machine_pool SET reserved_until = ? WHERE server_id = ?",
            ("2026-12-07T10:00:00Z", "srv-a"),
        )
        self.connection.commit()
        out: list[str] = []
        actions = pool.reap(self.connection, now=NOW, apply=True,
                            provider=provider, out=out.append)
        self.assertEqual([item["action"] for item in actions], ["available"])
        row = pool.row(self.connection, "srv-a")
        self.assertEqual((row["state"], row["failures"]), ("available", 1))
        self.assertEqual(row["hostname"], "odl-old")
        self.assertEqual(json.loads(row["detail"])["previous_hostname"], "",
                         "the restored name was left pending")
        self.assertEqual(provider.renamed,
                         [("srv-a", "odl-new"), ("srv-a", "odl-old")])
        self.assertTrue(any("renamed back to odl-old" in line for line in out), out)

    def test_reap_without_a_provider_keeps_the_name_pending_in_detail(self) -> None:
        """The worker's top-of-run reap has no provider: it must not forget.

        `provision_queue` reaps before it builds a provider. The pool row has
        to carry the name it must put back — `detail.previous_hostname` — so a
        later settle (or the next draw's failure) finishes the rename.
        """
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                             now=NOW)
        self.connection.execute(
            "UPDATE machine_pool SET reserved_until = ? WHERE server_id = ?",
            ("2026-12-07T10:00:00Z", "srv-a"),
        )
        self.connection.commit()
        pool.reap(self.connection, now=NOW, apply=True)
        row = pool.row(self.connection, "srv-a")
        self.assertEqual((row["state"], row["failures"]), ("available", 1))
        self.assertEqual(json.loads(row["detail"])["previous_hostname"], "odl-old")
        # The pending name is not forgotten: a later settle with a provider
        # puts it back even though the row is already `available`.
        provider = RenamingProvider()
        pool.settle(self.connection, lease, reason="retry", now=NOW,
                    provider=provider)
        self.assertEqual(provider.renamed, [("srv-a", "odl-old")])
        self.assertEqual(
            json.loads(pool.row(self.connection, "srv-a")["detail"])["previous_hostname"],
            "")

    def test_a_refused_rename_at_reap_keeps_the_name_pending_for_the_next_settle(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", hostname="odl-old")
        provider = RenamingProvider()
        lease = pool.acquire(self.connection, [machine("srv-a")], slug="odl-new",
                             now=NOW, provider=provider)
        self.connection.execute(
            "UPDATE machine_pool SET reserved_until = ? WHERE server_id = ?",
            ("2026-12-07T10:00:00Z", "srv-a"),
        )
        self.connection.commit()
        refusing = RenamingProvider(fail=True)
        out: list[str] = []
        pool.reap(self.connection, now=NOW, apply=True, provider=refusing,
                  out=out.append)
        row = pool.row(self.connection, "srv-a")
        self.assertEqual((row["state"], row["failures"]), ("available", 1))
        self.assertEqual(json.loads(row["detail"])["previous_hostname"], "odl-old")
        self.assertTrue(any("still named for the account" in line for line in out), out)
        working = RenamingProvider()
        pool.settle(self.connection, lease, reason="retry", now=NOW,
                    provider=working)
        self.assertEqual(working.renamed, [("srv-a", "odl-old")])
        self.assertEqual(
            json.loads(pool.row(self.connection, "srv-a")["detail"])["previous_hostname"],
            "")

    def test_a_reaped_name_never_collides_with_the_next_draw(self) -> None:
        """The measured refusal: two draws of one slug, one queue.

        A killed draw leaves `srv-a` named for the account; its pool row is
        still `reserved`. The retry's reap returns it to `available` with
        `failures + 1`, so the FCFS order picks `srv-b` first and renames that
        one to the same slug. If reap forgets `srv-a`'s own name, two machines
        are now named for the account and the next order refuses to guess.
        """
        slug = "odl-dead"
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by=slug, reserved_until="2026-12-07T10:00:00Z",
                    hostname="odl-old-a")
        self.insert("srv-b", "2026-12-01T01:00:00Z", hostname="odl-old-b")
        self.connection.execute(
            "UPDATE machine_pool SET detail = ? WHERE server_id = 'srv-a'",
            (json.dumps({"previous_hostname": "odl-old-a"}),),
        )
        self.connection.commit()
        provider = RenamingProvider()
        provider.named.update({"srv-a": slug, "srv-b": "odl-old-b"})
        lease = pool.acquire(
            self.connection,
            [machine("srv-a", hostname="odl-old-a"),
             machine("srv-b", hostname="odl-old-b")],
            slug=slug, now=NOW, provider=provider,
        )
        self.assertEqual(lease.server_id, "srv-b", "the failed machine was drawn first")
        self.assertEqual([server_id for server_id, name in provider.named.items()
                          if name == slug], ["srv-b"],
                         "two machines are named %s" % slug)

    def test_an_expired_bound_lease_drops_the_row_not_the_machine(self) -> None:
        self.tenants()
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until="2026-12-07T10:00:00Z")
        self.connection.execute(
            "INSERT INTO tenants (slug, server_id) VALUES ('odl-new', 'srv-a')"
        )
        self.connection.commit()
        actions = pool.reap(self.connection, now=NOW)
        self.assertEqual([item["action"] for item in actions], ["dropped"])
        self.assertIsNone(pool.row(self.connection, "srv-a"))

    def test_a_held_recycle_lock_defers_the_reaper(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-live", reserved_until="2026-12-07T10:00:00Z")
        descriptor = os.open(str(self.lock), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            captured = io.StringIO()
            with contextlib.redirect_stdout(captured):
                actions = pool.reap(self.connection, now=NOW)
            self.assertEqual(actions, [])
            self.assertIn("pool: reap deferred — recycle in flight",
                          captured.getvalue())
            self.assertEqual(pool.row(self.connection, "srv-a")["state"],
                             "reserved")
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)

    def test_an_expired_lease_is_not_reaped_before_its_deadline(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z", state="reserved",
                    reserved_by="odl-live", reserved_until="2026-12-07T13:00:00Z")
        self.assertEqual(pool.reap(self.connection, now=NOW), [])
        self.assertEqual(pool.row(self.connection, "srv-a")["state"], "reserved")

    def test_status_renders_the_available_and_the_held_rows(self) -> None:
        self.insert("srv-a", "2026-12-01T00:00:00Z")
        self.insert("srv-b", "2026-12-01T01:00:00Z", state="reserved",
                    reserved_by="odl-new", reserved_until=SOON, hostname="odl-new")
        self.insert("srv-c", "2026-12-01T02:00:00Z", state="wiping",
                    reserved_by="odl-new", reserved_until=SOON, hostname="odl-new")
        lines = pool.status_lines(self.connection)
        self.assertEqual(lines[0], "pool: 1 available, 1 reserved, 1 wiping")
        self.assertIn("pool: srv-a odl-old available since 2026-12-01T00:00:00Z",
                      "\n".join(lines))
        self.assertIn("pool: srv-b odl-new reserved held by odl-new until "
                      "2026-12-07T14:00:00Z", "\n".join(lines))
        self.assertIn("pool: srv-c odl-new wiping held by odl-new until "
                      "2026-12-07T14:00:00Z", "\n".join(lines))


class PoolProviderScanTests(unittest.TestCase):
    """A drawn machine's name goes back only through `provider=`.

    `pool.settle` and `pool.reap` rename the box to the pool's own name. The
    key-mint failure after a draw (t_f2802c3a's round 1, 2026-12-09) and the
    reaper's missing rename (t_1739c99d) both left a machine named for an
    account that never got it. `test_settle_without_a_provider_leaves_the_name_alone`
    keeps that omission a valid API use, so a per-call test cannot see a *new*
    call site or a refactor that drops the keyword; this walks the tree instead.
    """

    def planted(self, source: str) -> Path:
        """A throwaway `odilectl/` holding one source file, named `planted.py`."""
        directory = Path(tempfile.mkdtemp(prefix="odile-pool-scan-"))
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        root = directory / "odilectl"
        root.mkdir()
        (root / "planted.py").write_text(source, encoding="utf-8")
        return root

    def assert_provider_on_every_call(
            self, directory: Path) -> list[tuple[str, bool]]:
        """Fail naming `path:line` for every providerless pool rename in the tree."""
        calls = pool_rename_calls_in(directory)
        self.assertTrue(
            calls,
            f"no pool.settle/pool.reap call under {directory}: the scan is "
            "walking the wrong tree")
        offenders = sorted(site for site, passes in calls if not passes)
        if offenders:
            self.fail(
                "pool.settle/pool.reap without provider= leaves the machine "
                "named for an account that never got it:\n  "
                + "\n  ".join(offenders))
        return calls

    def test_every_pool_settle_and_reap_call_passes_a_provider(self) -> None:
        self.assertTrue(ODILECTL.is_dir(), f"missing {ODILECTL}")
        calls = self.assert_provider_on_every_call(ODILECTL)
        for site, passes in sorted(calls):
            print(f"pool provider scan: {site} "
                  f"provider={'yes' if passes else 'MISSING'}")

    def test_the_guard_is_red_on_a_planted_omission_and_names_path_and_line(self) -> None:
        root = self.planted(
            "def run(pool, pool_module, ctx, conn, lease):\n"
            "    try:\n"
            '        pool.settle(conn, lease, reason="build: refused")\n'
            "    except Exception:\n"
            '        pool_module.reap(conn, now="2026-12-09T00:00:00Z")\n')
        with self.assertRaises(AssertionError) as caught:
            self.assert_provider_on_every_call(root)
        message = str(caught.exception)
        self.assertIn("odilectl/planted.py:3", message)
        self.assertIn("odilectl/planted.py:5", message)

    def test_the_guard_passes_a_provider_and_ignores_another_object(self) -> None:
        root = self.planted(
            "def run(pool, pool_module, ctx, conn, lease):\n"
            '    pool.settle(conn, lease, reason="retry", provider=ctx.provider)\n'
            "    pool_module.reap(conn, now=NOW, provider=ctx.provider)\n"
            '    ctx.dns.settle("odl-name", apply=True)\n')
        calls = self.assert_provider_on_every_call(root)
        self.assertEqual([site for site, passes in calls if not passes], [])
        self.assertEqual(len(calls), 2,
                         "the dns client's settle is not the pool's")


class SuiteLockDefaultTests(unittest.TestCase):
    """ODL-1126: importing this module installs the suite's temp lock default."""

    def test_the_suite_default_lock_path_is_not_the_host_recycle_lock(self) -> None:
        self.assertEqual(pool.LOCK_PATH, test_suite_isolation.ISOLATED_LOCK_PATH)
        self.assertNotEqual(pool.LOCK_PATH, test_suite_isolation.LIVE_LOCK_PATH)
        self.assertEqual(os.environ.get("RECYCLE_LOCK_PATH"),
                         str(test_suite_isolation.ISOLATED_LOCK_PATH))


if __name__ == "__main__":
    unittest.main()
