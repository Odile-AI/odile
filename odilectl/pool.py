"""The recycle pool — a queue of paid machines, not a shelf.

ADR-009. A machine released by an offboard is recorded here in `available`;
the next confirmed account draws it with one conditional `UPDATE`, so two
workers can never take the same box, and a drawn machine is recycled before it
serves. The table lives in the state database beside `tenant_state`.

The states are closed (`available`, `reserved`, `wiping`) and a table CHECK
makes a held machine without a holder and a deadline unrepresentable. `ready`
was never written by any code path and is mapped to `available` by `ensure`;
`wiping` marks the panel's destructive step and is treated like `reserved` by
the reaper.

Two rules shape the module:

* **Idempotent by the stored DDL, not by catching an error.** `ensure` reads
  `sqlite_master.sql` and rebuilds an old table in one transaction; a live
  `CREATE TABLE IF NOT EXISTS` is a no-op and cannot add the CHECK.
* **The lease is a column.** `reserved_by`, `reserved_at` and `reserved_until`
  are the authority an operator, a second worker and the reaper all read;
  provenance stays in `detail`. Times are ISO-8601 UTC text, never epoch
  integers, because the reaper compares them as text.
"""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from .core import Context, Report
from .errors import ProviderError
from .providers.base import Machine, Provider
from .state import DEFAULT_STATE_DB

NAME = "pool"
HELP = "Read or reap the recycle pool: machines released by an offboard."
EXAMPLE = "odilectl pool status"

# A person may only be placed on a Blackbox Nano. The vendor cannot downgrade a
# machine, so a Core drawn for a tester could never become a Nano without a
# rebuild (ADR-009 §4.4).
DRAWABLE_PLANS = frozenset({138, 139, 141})
CORE_PLANS = frozenset({108, 127})

# The measured recycle is 25 m 06 s; the lease is 4.8x it and is renewed at
# every phase, so it bounds a stalled step, not the whole run.
RESERVATION_TTL_SECONDS = 7200

# The same lock the recycle holds from its first step to `pool.bind`.
LOCK_PATH = Path("/var/lib/odile/recycle.lock")
LOCK_TIMEOUT_SECONDS = 0.0

POOL_SCHEMA = """\
CREATE TABLE IF NOT EXISTS machine_pool (
    server_id      TEXT    PRIMARY KEY,
    ipv4           TEXT,
    hostname       TEXT,
    released_at    TEXT    NOT NULL,
    state          TEXT    NOT NULL DEFAULT 'available'
                   CHECK (state IN ('available', 'reserved', 'wiping')),
    reserved_by    TEXT,
    reserved_at    TEXT,
    reserved_until TEXT,
    failures       INTEGER NOT NULL DEFAULT 0,
    detail         TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    CHECK (state = 'available'
           OR (reserved_by IS NOT NULL AND reserved_at IS NOT NULL
               AND reserved_until IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS machine_pool_draw ON machine_pool(state, released_at);
"""

# The build side's new table. It is renamed into place inside `ensure`'s one
# transaction; a stray copy from a killed migration is dropped first.
_NEW_TABLE = """\
CREATE TABLE machine_pool_new (
    server_id      TEXT    PRIMARY KEY,
    ipv4           TEXT,
    hostname       TEXT,
    released_at    TEXT    NOT NULL,
    state          TEXT    NOT NULL DEFAULT 'available'
                   CHECK (state IN ('available', 'reserved', 'wiping')),
    reserved_by    TEXT,
    reserved_at    TEXT,
    reserved_until TEXT,
    failures       INTEGER NOT NULL DEFAULT 0,
    detail         TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    CHECK (state = 'available'
           OR (reserved_by IS NOT NULL AND reserved_at IS NOT NULL
               AND reserved_until IS NOT NULL))
);
"""


def log(line: str) -> None:
    """One grep-able pool line (ADR-009 §6)."""
    print(line, flush=True)


@dataclass(frozen=True)
class Lease:
    """One provisioning run's hold on one machine."""

    server_id: str
    slug: str
    ipv4: str | None = None
    hostname: str | None = None
    released_at: str = ""
    reserved_until: str = ""
    plan_id: int | None = None
    expires_at: int | None = None
    machine: Machine | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "server_id": self.server_id,
            "slug": self.slug,
            "ipv4": self.ipv4,
            "hostname": self.hostname,
            "released_at": self.released_at,
            "reserved_until": self.reserved_until,
            "plan_id": self.plan_id,
            "expires_at": self.expires_at,
        }


def _stamp(value: Any = None) -> str:
    """An ISO-8601 UTC second; an epoch int is accepted, the column is text."""
    if value is None:
        moment = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    elif isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(value, timezone.utc)
    else:
        return str(value)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _until(now: Any, seconds: int = RESERVATION_TTL_SECONDS) -> str:
    moment = datetime.now(timezone.utc) if now is None else now
    if isinstance(moment, str):
        try:
            moment = datetime.strptime(moment, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            moment = datetime.now(timezone.utc)
    elif isinstance(moment, (int, float)):
        moment = datetime.fromtimestamp(moment, timezone.utc)
    elif moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return _stamp(moment.astimezone(timezone.utc) + timedelta(seconds=seconds))


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, name: str) -> set[str]:
    try:
        return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({name})")}
    except sqlite3.Error:
        return set()


def ensure(conn: sqlite3.Connection) -> str:
    """Create the table, migrate an old one, or do nothing; by the stored DDL.

    `CREATE TABLE IF NOT EXISTS` is a no-op on a live table, so the new CHECK
    cannot arrive that way. The old table is rebuilt in one transaction:
    build, copy, drop, rename, index. Every legacy state becomes `available`
    (`ready` was never written; a legacy `wiping` row has NULL holder columns
    and would violate the new CHECK), and `released_at` is preserved.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'machine_pool'"
    ).fetchone()
    if row is None:
        conn.executescript(POOL_SCHEMA)
        conn.commit()
        return "created"
    columns = _columns(conn, "machine_pool")
    if {"reserved_until", "failures", "reserved_by"} <= columns:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS machine_pool_draw"
            " ON machine_pool(state, released_at)"
        )
        conn.commit()
        return "same"
    try:
        conn.execute("BEGIN")
        conn.execute("DROP TABLE IF EXISTS machine_pool_new")
        conn.execute(_NEW_TABLE)
        conn.execute(
            "INSERT INTO machine_pool_new"
            " (server_id, ipv4, hostname, released_at, state, reserved_by,"
            "  reserved_at, reserved_until, failures, detail)"
            " SELECT server_id, ipv4, hostname, released_at, 'available',"
            "        NULL, NULL, NULL, 0, detail"
            "   FROM machine_pool"
        )
        conn.execute("DROP TABLE machine_pool")
        conn.execute("ALTER TABLE machine_pool_new RENAME TO machine_pool")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS machine_pool_draw"
            " ON machine_pool(state, released_at)"
        )
        conn.commit()
        return "migrated"
    except Exception:
        conn.rollback()
        raise


def _row_dict(row: sqlite3.Row | Sequence[Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return dict(row)
    return dict(zip(_COLUMNS, row))


_COLUMNS = (
    "server_id", "ipv4", "hostname", "released_at", "state",
    "reserved_by", "reserved_at", "reserved_until", "failures", "detail",
)
# The pre-ADR table's columns, for a read that reaches the database before
# `ensure` has migrated it (an operator command on an upgraded host).
_LEGACY_COLUMNS = ("server_id", "ipv4", "hostname", "released_at", "state", "detail")
_SELECT = "SELECT " + ", ".join(_COLUMNS) + " FROM machine_pool"


def row(conn: sqlite3.Connection, server_id: str | None) -> dict[str, Any] | None:
    """The one pool row for `server_id`, or None; read-only, tolerant.

    Tolerant also of a table the migration has not touched yet: an operator
    running `offboard` or `reconcile` before the first provisioning call reads
    the old five columns and gets them, rather than a traceback.
    """
    if not server_id or not _has_table(conn, "machine_pool"):
        return None
    try:
        found = conn.execute(_SELECT + " WHERE server_id = ?", (server_id,)).fetchone()
        return _row_dict(found)
    except sqlite3.OperationalError:
        legacy = conn.execute(
            "SELECT server_id, ipv4, hostname, released_at, state, detail"
            " FROM machine_pool WHERE server_id = ?",
            (server_id,),
        ).fetchone()
        if legacy is None:
            return None
        return dict(zip(_LEGACY_COLUMNS, legacy))


def rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every pool row, read-only; a host that never released has an empty pool."""
    if not _has_table(conn, "machine_pool"):
        return []
    try:
        found = conn.execute(_SELECT + " ORDER BY released_at").fetchall()
    except sqlite3.OperationalError:
        # A legacy table before `ensure` ran: the ids are what callers need.
        return [
            dict(zip(_LEGACY_COLUMNS, legacy))
            for legacy in conn.execute(
                "SELECT server_id, ipv4, hostname, released_at, state, detail"
                " FROM machine_pool ORDER BY released_at"
            )
        ]
    return [item for item in (_row_dict(entry) for entry in found) if item is not None]


def _detail(row: dict[str, Any]) -> dict[str, Any]:
    try:
        parsed = json.loads(row.get("detail") or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _holder(conn: sqlite3.Connection, server_id: str) -> str | None:
    """The tenant slug naming this machine, if a tenant row already does.

    `tenants` and `tenant_state` both carry `server_id`; a host that never ran
    the web app has neither table, and a missing table is "no tenant names it".
    """
    for table in ("tenants", "tenant_state"):
        if not _has_table(conn, table):
            continue
        found = conn.execute(
            f"SELECT slug FROM {table} WHERE server_id = ? LIMIT 1", (server_id,)
        ).fetchone()
        if found is not None:
            return str(found[0])
    return None


def record_pool(
    conn: sqlite3.Connection,
    slug: str,
    released: dict[str, Any] | None,
    *,
    reason: str,
    at: str,
) -> dict[str, Any] | None:
    """Record a released machine as `available`; keep a live lease untouched.

    An upsert, not `INSERT OR REPLACE`: a release that races a claim must not
    delete the claim's lease and re-open a machine another run is recycling.
    `rowcount == 0` means the row is `reserved`/`wiping`, and the line names
    the holder (the run that owns the lease) and the releaser.
    """
    if not released:
        return None
    server_id = released.get("server_id")
    if not server_id:
        return None
    ensure(conn)
    detail = {"slug": slug, "reason": reason}
    cursor = conn.execute(
        "INSERT INTO machine_pool"
        " (server_id, ipv4, hostname, released_at, state, detail)"
        " VALUES (?, ?, ?, ?, 'available', ?)"
        " ON CONFLICT(server_id) DO UPDATE SET"
        "   ipv4 = ?, hostname = ?, detail = ?"
        " WHERE machine_pool.state = 'available'",
        (server_id, released.get("ipv4"), released.get("hostname"), at,
         json.dumps(detail, sort_keys=True),
         released.get("ipv4"), released.get("hostname"),
         json.dumps(detail, sort_keys=True)),
    )
    conn.commit()
    if cursor.rowcount == 0:
        kept = row(conn, str(server_id)) or {}
        log("pool: %s kept reserved by %s; release by %s ignored"
            % (server_id, kept.get("reserved_by") or "?", slug))
        return kept
    # `released_at` is never rewritten on a release (ADR-009 §4.4): a machine
    # that returns to the pool keeps its place in the FCFS queue.
    return row(conn, str(server_id))


def _lease_from_row(row: dict[str, Any], *, slug: str,
                    machine: Machine | None = None) -> Lease:
    return Lease(
        server_id=str(row["server_id"]),
        slug=slug,
        ipv4=row.get("ipv4") or (machine.ipv4 if machine else None),
        hostname=row.get("hostname") or (machine.hostname if machine else None),
        released_at=str(row.get("released_at") or ""),
        reserved_until=str(row.get("reserved_until") or ""),
        plan_id=machine.plan_id if machine else None,
        expires_at=machine.expires_at if machine else None,
        machine=machine,
    )


def _available(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    found = conn.execute(
        _SELECT + " WHERE state = 'available'"
        " ORDER BY (failures > 0), released_at, server_id"
    ).fetchall()
    return [_row_dict(item) for item in found]


def _drawable(machine: Machine | None, server_id: str,
              machines: dict[str, Machine],
              conn: sqlite3.Connection, seen: dict[str, int],
              out) -> bool:
    """Skip a candidate with its named line; True when it may be drawn."""
    if machine is None or server_id not in machines:
        seen["missing"] += 1
        out("pool: skip %s not on the provider account" % server_id)
        return False
    if machine.state != "active":
        seen["failed"] += 1
        out("pool: skip %s not active (%s)" % (server_id, machine.state))
        return False
    if machine.plan_id in CORE_PLANS:
        seen["core"] += 1
        out("pool: skip %s plan %s (Blackbox Core) — never drawn for a person"
            % (server_id, machine.plan_id))
        return False
    if machine.plan_id not in DRAWABLE_PLANS:
        seen["failed"] += 1
        out("pool: skip %s plan %s — not drawable for a person"
            % (server_id, machine.plan_id))
        return False
    holder = _holder(conn, server_id)
    if holder:
        seen["named"] += 1
        out("pool: skip %s named by tenant %s" % (server_id, holder))
        return False
    return True


def _resume(conn: sqlite3.Connection, slug: str, now: Any,
            out) -> Lease | None:
    found = conn.execute(
        _SELECT + " WHERE reserved_by = ? AND state IN ('reserved', 'wiping')"
        " ORDER BY reserved_at LIMIT 1",
        (slug,),
    ).fetchone()
    if found is None:
        return None
    lease = _lease_from_row(_row_dict(found), slug=slug)
    lease = touch(conn, lease, now=now)
    out("pool: resume %s %s (lease renewed until %s)"
        % (lease.server_id, slug, lease.reserved_until))
    return lease


def peek(conn: sqlite3.Connection, machines: Iterable[Machine] | None, *,
         slug: str, out=log) -> Lease | None:
    """The machine `acquire` would draw, without claiming or writing anything.

    The dry run has no provider list (it makes no network call), so a candidate
    is chosen from the pool's own order and the named-tenant skip alone; when a
    list is supplied the tier and provider-state filters apply too.
    """
    if not _has_table(conn, "machine_pool"):
        out("pool.draw: none (no machine_pool table yet)")
        return None
    resumed = conn.execute(
        _SELECT + " WHERE reserved_by = ? AND state IN ('reserved', 'wiping')"
        " ORDER BY reserved_at LIMIT 1",
        (slug,),
    ).fetchone()
    if resumed is not None:
        lease = _lease_from_row(_row_dict(resumed), slug=slug)
        out("pool.draw: %s (resumed by %s, reserved until %s)"
            % (lease.server_id, slug, lease.reserved_until))
        return lease
    listing = {machine.server_id: machine for machine in (machines or [])} or None
    seen = {"core": 0, "failed": 0, "missing": 0, "named": 0}
    for candidate in _available(conn):
        server_id = str(candidate["server_id"])
        machine = listing.get(server_id) if listing is not None else None
        if listing is not None:
            if not _drawable(machine, server_id, listing, conn, seen, lambda line: None):
                continue
        elif _holder(conn, server_id):
            seen["named"] += 1
            continue
        lease = _lease_from_row(candidate, slug=slug, machine=machine)
        if lease.plan_id is not None:
            out("pool.draw: %s (plan %s, released %s)"
                % (lease.server_id, lease.plan_id, lease.released_at))
        else:
            out("pool.draw: %s (released %s)" % (lease.server_id, lease.released_at))
        return lease
    out("pool.draw: none (%d Core skipped, %d failed, %d missing, %d named)"
        % (seen["core"], seen["failed"], seen["missing"], seen["named"]))
    return None


def acquire(
    conn: sqlite3.Connection,
    machines: Iterable[Machine],
    *,
    slug: str,
    now: Any,
    provider: Provider | None = None,
    out=log,
) -> Lease | None:
    """Claim one drawable machine for `slug`, or return None.

    The provider list is already fetched by the caller. The claim is one
    conditional `UPDATE`; `rowcount == 1` means this run won the machine. A
    rename failure releases the lease (`failures + 1`) and the loop moves on.
    `provider=None` is the test seam that claims without a rename; production
    always passes one.
    """
    ensure(conn)
    reap(conn, now=now, provider=provider, out=out)
    resumed = _resume(conn, slug, now, out)
    if resumed is not None:
        return resumed
    listing = {machine.server_id: machine for machine in machines}
    seen = {"core": 0, "failed": 0, "missing": 0, "named": 0}
    for candidate in _available(conn):
        server_id = str(candidate["server_id"])
        machine = listing.get(server_id)
        if machine is None:
            seen["missing"] += 1
            out("pool: skip %s not on the provider account" % server_id)
            continue
        if not _drawable(machine, server_id, listing, conn, seen, out):
            continue
        reserved_until = _until(now)
        cursor = conn.execute(
            "UPDATE machine_pool"
            "   SET state = 'reserved', reserved_by = ?, reserved_at = ?,"
            "       reserved_until = ?"
            " WHERE server_id = ? AND state = 'available'",
            (slug, _stamp(now), reserved_until, server_id),
        )
        conn.commit()
        if cursor.rowcount != 1:
            out("pool: skip %s taken; next candidate" % server_id)
            continue
        lease = _lease_from_row(
            {**candidate, "reserved_until": reserved_until, "reserved_by": slug},
            slug=slug, machine=machine,
        )
        if provider is not None:
            # The provider's own name for the box, before the draw takes it.
            # A failed draw must put this back (see `_restore_name`), or the
            # machine keeps the account's name and every later run refuses
            # `2 machines are named <slug>` (measured 2026-12-09T04:23:47Z and
            # 04:40:05Z).
            pool_name = lease.hostname or ""
            try:
                fresh = provider.rename(server_id, slug)
            except Exception as error:  # a rename is idempotent; try the next box
                reason = "rename failed: %s" % str(error)[:200]
                out("pool: skip %s %s" % (server_id, reason))
                release(conn, lease, reason=reason, failed=True, out=out)
                continue
            machine = fresh
            lease = replace(lease, machine=machine, hostname=machine.hostname)
            if pool_name and pool_name != slug:
                conn.execute(
                    "UPDATE machine_pool"
                    "   SET detail = json_set(COALESCE(detail, '{}'),"
                    "                        '$.previous_hostname', ?)"
                    " WHERE server_id = ?",
                    (pool_name, server_id),
                )
                conn.commit()
            lease = touch(conn, lease, now=now)
        out("pool: draw %s %s reserved until %s (plan %s, released %s)"
            % (server_id, slug, lease.reserved_until,
               machine.plan_id, lease.released_at))
        return lease
    out("pool: draw none — %d Core skipped, %d failed, %d missing, %d named"
        % (seen["core"], seen["failed"], seen["missing"], seen["named"]))
    return None


def touch(conn: sqlite3.Connection, lease: Lease, *, now: Any,
          out=log) -> Lease:
    """Renew the lease at rename/build/publish/panel/verify."""
    reserved_until = _until(now)
    conn.execute(
        "UPDATE machine_pool SET reserved_until = ?"
        " WHERE server_id = ? AND state IN ('reserved', 'wiping')",
        (reserved_until, lease.server_id),
    )
    conn.commit()
    return replace(lease, reserved_until=reserved_until)


def release(
    conn: sqlite3.Connection,
    lease: Lease,
    *,
    reason: str,
    failed: bool = True,
    now: Any = None,
    out=log,
) -> dict[str, Any] | None:
    """Return a lease to `available`; the failure path increments `failures`."""
    found = row(conn, lease.server_id)
    if found is None:
        return None
    step = reason.split(":", 1)[0].strip() or "release"
    if failed:
        statement = (
            "UPDATE machine_pool SET state = 'available', reserved_by = NULL,"
            " reserved_at = NULL, reserved_until = NULL,"
            " failures = failures + 1,"
            " detail = json_set(COALESCE(detail, '{}'), '$.last_failure',"
            "                   json_object('at', ?, 'step', ?, 'reason', ?))"
            " WHERE server_id = ?"
        )
        conn.execute(statement, (_stamp(now), step, reason[:500], lease.server_id))
    else:
        conn.execute(
            "UPDATE machine_pool SET state = 'available', reserved_by = NULL,"
            " reserved_at = NULL, reserved_until = NULL"
            " WHERE server_id = ?",
            (lease.server_id,),
        )
    conn.commit()
    kept = row(conn, lease.server_id) or {}
    out("pool: release %s available (%s); failures=%s"
        % (lease.server_id, reason, kept.get("failures", 0)))
    return kept


def bind(conn: sqlite3.Connection, server_id: str, *, out=log) -> bool:
    """The tenant's row records the machine: the pool row has served its turn."""
    found = row(conn, server_id)
    if found is None:
        return False
    conn.execute("DELETE FROM machine_pool WHERE server_id = ?", (server_id,))
    conn.commit()
    out("pool: settle %s dropped (recorded by %s)"
        % (server_id, found.get("reserved_by") or "?"))
    return True


def settle(conn: sqlite3.Connection, lease: Lease, *, reason: str = "",
           now: Any = None, provider: Provider | None = None,
           out=log) -> dict[str, Any] | None:
    """The idempotent finally of a drawn branch, including the machine's name.

    A tenant row naming the machine means the record landed: the pool row is
    dropped. Otherwise the lease returns to `available` with `failures + 1`.
    A row already `available` (a recycle that released it) is left alone, so a
    settle after a release does not count the failure twice.

    The draw renames the machine to the account's slug, so a failed draw leaves
    it named for an account that never got it; every later run then refuses
    `2 machines are named <slug>` (measured 2026-12-09T04:23:47Z and
    04:40:05Z). `provider` is the seam that puts the pool's own name back. The
    pending name lives in `detail.previous_hostname` ('' once restored), so a
    settle without a provider -- every caller before this card -- leaves it for
    the next one instead of forgetting it.
    """
    found = row(conn, lease.server_id)
    if found is None:
        return None
    if found.get("state") == "available":
        return _restore_name(conn, found, provider=provider, out=out)
    holder = _holder(conn, lease.server_id)
    if holder:
        conn.execute("DELETE FROM machine_pool WHERE server_id = ?",
                     (lease.server_id,))
        conn.commit()
        out("pool: settle %s dropped (recorded by %s)" % (lease.server_id, holder))
        return None
    released = release(conn, lease, reason=reason or "settle", failed=True,
                       now=now, out=out)
    if released is None:
        return None
    return _restore_name(conn, released, provider=provider, out=out)


def _restore_name(conn: sqlite3.Connection, found: dict[str, Any], *,
                  provider: Provider | None = None, out=log,
                  verb: str = "settle") -> dict[str, Any]:
    """Put the pool's name back on a machine the draw renamed, once.

    The name to restore is `detail.previous_hostname`, recorded at the draw.
    A row reserved before this ran carries none, so its own `hostname` column
    (the name it was released under) is the fallback. An empty remembered name
    means "already restored" and nothing happens. A refused rename keeps the
    name pending so the next settle retries; a settle without a provider
    attempts nothing and forgets nothing. `verb` names the caller in the log.
    """
    server_id = str(found["server_id"])
    detail = _detail(found)
    if "previous_hostname" in detail:
        previous = str(detail.get("previous_hostname") or "")
    else:
        previous = str(found.get("hostname") or "")
    if not previous:
        return found
    if str(detail.get("previous_hostname") or "") != previous:
        conn.execute(
            "UPDATE machine_pool"
            "   SET detail = json_set(COALESCE(detail, '{}'),"
            "                        '$.previous_hostname', ?)"
            " WHERE server_id = ?",
            (previous, server_id),
        )
        conn.commit()
    if provider is None:
        return row(conn, server_id) or found
    try:
        provider.rename(server_id, previous)
    except Exception as error:  # keep the name pending; the next settle retries
        out("pool: %s %s is back in the pool but still named for the "
            "account; renaming it %s failed: %s"
            % (verb, server_id, previous, str(error)[:200]))
        return row(conn, server_id) or found
    conn.execute(
        "UPDATE machine_pool"
        "   SET hostname = ?,"
        "       detail = json_set(COALESCE(detail, '{}'),"
        "                         '$.previous_hostname', '')"
        " WHERE server_id = ?",
        (previous, server_id),
    )
    conn.commit()
    out("pool: %s %s renamed back to %s" % (verb, server_id, previous))
    return row(conn, server_id) or found


def _lock():
    """Open and try to hold the recycle lock; None means 'defer'."""
    try:
        descriptor = os.open(str(LOCK_PATH), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    return descriptor


def _unlock(descriptor: int | None) -> None:
    if descriptor is None:
        return
    try:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def reap(conn: sqlite3.Connection, *, now: Any, machines: Iterable[Machine] | None = None,
         provider: Provider | None = None, apply: bool = True,
         out=log) -> list[dict[str, Any]]:
    """Return expired leases to the pool, or drop the ones a tenant owns.

    Defers while a recycle holds `/var/lib/odile/recycle.lock`, so a
    slow-but-live run is never reaped. `machines` is passed only by
    `odilectl pool reap --apply`, which also prunes an `available` row whose
    machine has been gone for a day; the workers have no list at the top.

    A killed worker's last write may be the draw's rename to the account's
    slug, so an expired lease is returned to `available` *and* renamed back to
    the pool's own name. `provider` is the seam that does it; a reap without
    one records the name in `detail.previous_hostname` so a later settle (or
    the next draw's failure) finishes the job instead of forgetting it.
    """
    if not _has_table(conn, "machine_pool"):
        return []
    descriptor = _lock()
    if descriptor is None and LOCK_PATH.exists():
        out("pool: reap deferred — recycle in flight")
        return []
    try:
        moment = _stamp(now)
        expired = [
            _row_dict(item) for item in conn.execute(
                _SELECT + " WHERE state IN ('reserved', 'wiping')"
                " AND reserved_until <= ? ORDER BY reserved_until",
                (moment,),
            )
        ]
        actions: list[dict[str, Any]] = []
        for found in expired:
            server_id = str(found["server_id"])
            holder = _holder(conn, server_id)
            if holder:
                if apply:
                    conn.execute(
                        "DELETE FROM machine_pool WHERE server_id = ?", (server_id,)
                    )
                    conn.commit()
                out("pool: reap %s dropped (bound to %s)" % (server_id, holder))
                actions.append({"server_id": server_id, "action": "dropped",
                                "bound_to": holder})
                continue
            if apply:
                conn.execute(
                    "UPDATE machine_pool SET state = 'available',"
                    " reserved_by = NULL, reserved_at = NULL, reserved_until = NULL,"
                    " failures = failures + 1,"
                    " detail = json_set(COALESCE(detail, '{}'), '$.last_failure',"
                    "                   json_object('at', ?, 'step', 'lease expired',"
                    "                               'reason', ?))"
                    " WHERE server_id = ? AND state IN ('reserved', 'wiping')"
                    "   AND reserved_until <= ?",
                    (_stamp(None), "lease expired at %s" % found["reserved_until"],
                     server_id, moment),
                )
                conn.commit()
            out("pool: reap %s available (lease expired at %s)"
                % (server_id, found["reserved_until"]))
            if apply:
                # The draw's rename is undone before the row can be drawn
                # again; a reap with no provider records the name and leaves
                # the rename to the next settle (or the next draw's failure).
                released_row = row(conn, server_id)
                if released_row is not None:
                    _restore_name(conn, released_row, provider=provider,
                                  out=out, verb="reap")
            actions.append({"server_id": server_id, "action": "available",
                            "expired_at": found["reserved_until"]})
        if machines is not None:
            listing = {machine.server_id for machine in machines}
            day_ago = _stamp(None)
            day_ago_dt = datetime.now(timezone.utc) - timedelta(days=1)
            cutoff = _stamp(day_ago_dt)
            for found in _available(conn):
                server_id = str(found["server_id"])
                if server_id in listing:
                    continue
                if str(found.get("released_at") or "") > cutoff:
                    continue
                if apply:
                    conn.execute(
                        "DELETE FROM machine_pool WHERE server_id = ?", (server_id,)
                    )
                    conn.commit()
                out("pool: reap %s pruned (not on the provider account)" % server_id)
                actions.append({"server_id": server_id, "action": "pruned"})
        return actions
    finally:
        _unlock(descriptor)


def status_lines(conn: sqlite3.Connection) -> list[str]:
    """The operator's view: every row, its holder and its deadline."""
    found = rows(conn)
    counts = {"available": 0, "reserved": 0, "wiping": 0}
    for item in found:
        counts[item.get("state") or "available"] = (
            counts.get(item.get("state") or "available", 0) + 1)
    lines = ["pool: %d available, %d reserved, %d wiping"
             % (counts.get("available", 0), counts.get("reserved", 0),
                counts.get("wiping", 0))]
    if not found and not _has_table(conn, "machine_pool"):
        lines.append("pool: no machine_pool table yet (no machine has been released)")
        return lines
    for item in found:
        server_id = item.get("server_id")
        host = item.get("hostname") or "-"
        failures = item.get("failures") or 0
        state = item.get("state") or "available"
        if state == "available":
            lines.append("pool: %s %s available since %s (failures %s)"
                         % (server_id, host, item.get("released_at"), failures))
            continue
        lines.append("pool: %s %s %s held by %s until %s (released %s, failures %s)"
                     % (server_id, host, state, item.get("reserved_by"),
                        item.get("reserved_until"), item.get("released_at"),
                        failures))
    return lines


# ------------------------------------------------------------------ the command


def add_arguments(parser) -> None:
    parser.add_argument(
        "action", nargs="?", choices=("status", "reap"), default="status",
        help="status (read-only) or reap (return expired leases)",
    )


def _state_path(ctx: Context) -> Path:
    return Path(ctx.config.path_value("state_db", DEFAULT_STATE_DB)
                or DEFAULT_STATE_DB)


def run(ctx: Context, args) -> Report:
    path = _state_path(ctx)
    action = getattr(args, "action", "status")
    if action == "status":
        if not path.is_file():
            return Report(
                {"ok": True, "command": NAME, "dry_run": True, "pool": []},
                ["pool: no machine_pool table yet (no machine has been released)"],
            )
        # Read-only: a status must not create the database it inspects.
        connection = sqlite3.connect("file:%s?mode=ro" % path, uri=True,
                                    timeout=5.0)
    else:
        connection = sqlite3.connect(str(path), timeout=5.0)
    connection.row_factory = sqlite3.Row
    try:
        if action == "reap":
            now = _stamp(None)
            machines = ctx.provider.list() if ctx.mutate else None
            actions = reap(connection, now=now, machines=machines,
                           provider=ctx.provider if ctx.mutate else None,
                           apply=ctx.mutate)
            lines = ["pool: %d lease(s) %s"
                     % (len(actions), "reaped" if ctx.mutate else "would be reaped")]
            lines.extend("  %s %s" % (item["server_id"], item["action"])
                         for item in actions)
            payload = {"ok": True, "command": NAME, "dry_run": not ctx.mutate,
                       "actions": actions}
        else:
            lines = status_lines(connection)
            payload = {"ok": True, "command": NAME, "dry_run": True,
                       "pool": rows(connection)}
    finally:
        connection.close()
    return Report(payload, lines)
