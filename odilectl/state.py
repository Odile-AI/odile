"""The tenant state machine and the reconcile that keeps it honest (ODL-212, re-cut ODL-460).

A tenant's life is the strict flow plus its operational states, and every move
between them is explicit:

    invited -> claimed -> provisioning -> first_boot -> first_visit -> ready
            -> waiting_for_owner -> suspended -> destroyed
    destroyed -> claimed   (reopen: a rebuild under the same slug)

`waiting_for_ceremony` and `installing` belonged to the ceremony model. The
zero-touch image replaces them with `first_boot` (the machine installs itself)
and `first_visit` (the user sets the Odile sign-in), and the steady state is
`ready`. Opening a v2 database rebuilds the two tables with the new vocabulary,
mapping the old words in place so one row per claim survives.

`TRANSITIONS` is the whole machine. `StateStore.transition()` refuses an edge
that is not in it, updates the row and writes one append-only event in the same
transaction, so a state that changed without a record is not representable.
`waiting_for_owner` is a first-class state: a stopped heartbeat plus the
initramfs host key recorded at provision moves a ready tenant there, and a
returning heartbeat moves it back.

`destroyed` is the end of a **machine**, not of the tenant (ODL-218 follow-up,
ADR-007). It has exactly one outgoing edge, `destroyed -> claimed`, taken by
`StateStore.reopen()`: `reconcile --apply` marks a missing machine destroyed, a
person cancels, and the way back is `odilectl provision <slug> --apply`, which
reopens the row before it orders. The reopen keeps every earlier event and
appends one `claimed` event whose detail carries the reason. `claimed` is
*before* the order, so entering it clears the dead machine's columns
(`server_id`, `hostname`, `ipv4`, `plan_id`, `release`, `expires_at`,
`initramfs_host_key`, `last_heartbeat`) and the row names no machine until the
next order. The slug survives, and with it `https://<slug>.odile.fyi` and the
backup repository's home (`tenants/<slug>`) — the clause `docs/CLAIMS.md` §1
already publishes ("Your slug is yours for the life of the tenant, so the URL
stays the same."). A new slug per machine was rejected: it changes the URL and
moves the repository, and it would make that sentence false. The provider's
DNS record is deleted at destroy, so a rebuild still re-creates the A record for
the same slug; the name does not change.

The reopen is half the way back. `odilectl provision` records the order in both
schemas: the state row carries the new machine and reaches `first_boot`, and
the web `tenants` row is pointed at the same `server_id` (address, expiry,
ordered release, `state='provisioned'`). `bootrecord.record_boot` reads that web
row and refuses a `claimed`/`provisioning` spine, so a rebuild that moved only
`tenant_state` would order a machine whose first boot could never be recorded —
the failure this card's review measured on 2026-11-16.

Storage is additive, in the same SQLite file as the waitlist (`state_db` in the
odilectl config, `/var/lib/odile/waitlist.db` by default), exactly as the seed
ledger adds `seed_tokens`: `tenant_state` is the machine spine and
`tenant_state_events` is its append-only log. The web app's `tenants` table
keeps the identity and claim fields; both are joined by slug. This module never
edits the web schema.

`reconcile()` compares those rows to the provider's `?action=servers` list and
returns findings — a missing machine, an expired machine, an unknown machine,
and a machine still running behind a destroyed tenant. It is read-only unless
`apply=True`; when it applies, it changes only the database, never the provider:
a missing machine is marked destroyed (the finding names the same-slug rebuild),
an expired ready machine suspended, and an unknown machine is left for a human
to adopt or destroy.

`release()` is the handover step (ODL-348 follow-up): the `destroy` command
runs it and writes the `machine_pool` row, because a recycled machine must
outlive the tenant it served. What keeps the id as the zombie marker is the
`destroyed` transition taken by `StateStore.destroy` (`transition(slug,
"destroyed")`), which leaves the machine columns in place;
`tenant_state.server_id` and `tenants.server_id` are `UNIQUE`, so the next
tenant's provision cannot record a machine an old row still names. `release`
clears the machine columns of both tables in one transaction, leaves the row
`destroyed` and its slug intact, and records the machine it let go in
`detail.released` — which is how `reconcile` still reports a destroyed row
whose machine lives on. This module still never edits the web schema. Three
paths write rows in the web app's `tenants` table: `release` is the one place
that NULLs the row's machine columns (`server_id`, `ipv4`), while
`record_release` (the order's pin on a re-run) and `record_boot_release` (the
machine's own boot record) each set its `release` column (ODL-947).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .errors import OdileError
from .providers.base import Machine, Provider

DEFAULT_STATE_DB = "/var/lib/odile/waitlist.db"

# The state schema revision, independent of app.SCHEMA_VERSION: this module
# adds its tables to the same SQLite file as the waitlist but never edits the
# web schema. v2 added `tenant_state.release` (ODL-398); v3 is the strict-flow
# vocabulary (ODL-460), and is rebuilt on open because a CHECK cannot be
# altered in place; v4 adds `tenant_state.role` (ODL-1112): `account` by
# default, any other value meaning an operator-owned tenant (only `demo` is
# written today; every reader branches on `role != 'account'`).
STATE_SCHEMA_VERSION = 4

# A release id comes from the pin (`provision_release`) or the guest's boot
# report, never from the provider. 2026.12, 2026.12.0 and 2026.11.23-5 are all
# valid ids: the last is the image release the machine reports in
# /run/blackbox/attest.json, and refusing its hyphen until ODL-947 meant a boot
# record naming the release the machine installed could not be recorded.
RELEASE_ID_RE = re.compile(r"^[0-9]{4}\.[0-9]{2}(?:\.[0-9]+)?(?:-[0-9]+)?$")

# Ten minutes without a heartbeat is a stopped machine, not a slow one: the
# guest's job fires every five minutes, so two misses is the smallest signal
# that is not a scheduling hiccup. ODL-216 uses the same window for its alert.
HEARTBEAT_STOP_SECONDS = 600

STATES = (
    "invited",
    "claimed",
    "provisioning",
    "first_boot",
    "first_visit",
    "ready",
    "waiting_for_owner",
    "suspended",
    "destroyed",
)

# A machine is supposed to exist at the provider in these states. `invited` and
# `claimed` are before the order; `destroyed` is after it. `first_boot` and
# `first_visit` are the zero-touch image's steps between the order and the
# workspace, and `ready` is the steady state the ceremony used to call `active`.
MACHINE_STATES = frozenset(
    {
        "provisioning",
        "first_boot",
        "first_visit",
        "ready",
        "waiting_for_owner",
        "suspended",
    }
)

TRANSITIONS: dict[str, tuple[str, ...]] = {
    "invited": ("claimed", "destroyed"),
    "claimed": ("provisioning", "destroyed"),
    "provisioning": ("first_boot", "destroyed"),
    "first_boot": ("first_visit", "destroyed"),
    "first_visit": ("ready", "destroyed"),
    "ready": ("waiting_for_owner", "suspended", "destroyed"),
    "waiting_for_owner": ("ready", "suspended", "destroyed"),
    "suspended": ("ready", "destroyed"),
    # The one edge back: a destroyed machine is replaced, the tenant and its
    # slug are not. Only `reopen()` takes it (ADR-007).
    "destroyed": ("claimed",),
}

# The columns a transition may fill in. Nothing else is writable through this
# module: the state and its evidence move together or not at all.
_FIELDS = (
    "server_id",
    "hostname",
    "ipv4",
    "plan_id",
    "release",
    "expires_at",
    "initramfs_host_key",
    "last_heartbeat",
)

# The same tuple, named for the commands that empty these columns: `release`
# reports exactly what it cleared, by these names.
MACHINE_FIELDS = _FIELDS

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenant_state (
    slug               TEXT    PRIMARY KEY,
    state              TEXT    NOT NULL
                       CHECK (state IN ('invited', 'claimed', 'provisioning',
                                        'first_boot', 'first_visit', 'ready',
                                        'waiting_for_owner',
                                        'suspended', 'destroyed')),
    role               TEXT    NOT NULL DEFAULT 'account',
    server_id          TEXT    UNIQUE,
    hostname           TEXT,
    ipv4               TEXT,
    plan_id            INTEGER,
    release            TEXT,
    expires_at         INTEGER,
    initramfs_host_key TEXT,
    last_heartbeat     INTEGER,
    detail             TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    created_at         TEXT    NOT NULL,
    updated_at         TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS tenant_state_state ON tenant_state(state);
CREATE INDEX IF NOT EXISTS tenant_state_heartbeat ON tenant_state(last_heartbeat);
CREATE INDEX IF NOT EXISTS tenant_state_server ON tenant_state(server_id);

CREATE TABLE IF NOT EXISTS tenant_state_events (
    id         INTEGER PRIMARY KEY,
    slug       TEXT    NOT NULL REFERENCES tenant_state(slug),
    kind       TEXT    NOT NULL
               CHECK (kind IN ('invited', 'claimed', 'provisioning',
                               'first_boot', 'first_visit', 'ready',
                               'waiting_for_owner', 'suspended', 'destroyed')),
    from_state TEXT,
    to_state   TEXT    NOT NULL,
    detail     TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    created_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS tenant_state_events_slug ON tenant_state_events(slug, id);
CREATE INDEX IF NOT EXISTS tenant_state_events_kind ON tenant_state_events(kind, id);

-- The transition log is evidence: rows may be added, never rewritten or
-- removed. The pair mirrors the web schema's triggers on `events`.
CREATE TRIGGER IF NOT EXISTS tenant_state_events_no_update
BEFORE UPDATE ON tenant_state_events
BEGIN
    SELECT RAISE(ABORT, 'tenant state events are append-only');
END;

CREATE TRIGGER IF NOT EXISTS tenant_state_events_no_delete
BEFORE DELETE ON tenant_state_events
BEGIN
    SELECT RAISE(ABORT, 'tenant state events are append-only');
END;

-- The inference key record (ODL-242): one row per key the account was given,
-- never the key itself. HQ holds the label and the first characters, which is
-- what `destroy` resolves the provider's id from; the raw `sk-…` goes into the
-- seed once and is stored nowhere here. Additive, like `seed_tokens`: no
-- `tenant_state` CHECK changed, so `STATE_SCHEMA_VERSION` stays put. The
-- partial unique index is the "one per user" rule at the storage layer: a
-- second live key for a slug cannot exist, so a rebuild must revoke the first.
CREATE TABLE IF NOT EXISTS tenant_keys (
    key_id           TEXT    PRIMARY KEY,
    slug             TEXT    NOT NULL,
    label            TEXT    NOT NULL,
    key_prefix       TEXT    NOT NULL,
    workspace_id     TEXT    NOT NULL,
    instance_id      TEXT,
    spend_limit_nano INTEGER,
    state            TEXT    NOT NULL CHECK (state IN ('issued', 'revoked')),
    issued_at        TEXT    NOT NULL,
    revoked_at       TEXT,
    detail           TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail))
);

CREATE INDEX IF NOT EXISTS tenant_keys_slug ON tenant_keys(slug, issued_at);
CREATE UNIQUE INDEX IF NOT EXISTS tenant_keys_one_live
    ON tenant_keys(slug) WHERE state = 'issued';

CREATE TRIGGER IF NOT EXISTS tenant_keys_written_once
BEFORE UPDATE OF key_id, slug, label, key_prefix, workspace_id, issued_at ON tenant_keys
BEGIN
    SELECT RAISE(ABORT, 'a key record is written once; only its state and detail move');
END;
"""

# The v2 -> v3 rebuild. The old table's CHECK only accepts the ceremony
# vocabulary, so SQLite's documented table-rebuild recipe is the only way to
# change it: new table, copy with the word mapping, drop, rename, recreate the
# indexes and triggers. It runs in one transaction with foreign keys off, so a
# crash leaves the v2 tables untouched. The retired words appear here, in the
# module docstring and in the test fixture and nowhere else: the mapping is the
# migration, not a live state.
_MIGRATE_STATES_V3 = """
BEGIN IMMEDIATE;

DROP TABLE IF EXISTS tenant_state_v3;
CREATE TABLE tenant_state_v3 (
    slug               TEXT    PRIMARY KEY,
    state              TEXT    NOT NULL
                       CHECK (state IN ('invited', 'claimed', 'provisioning',
                                        'first_boot', 'first_visit', 'ready',
                                        'waiting_for_owner',
                                        'suspended', 'destroyed')),
    role               TEXT    NOT NULL DEFAULT 'account',
    server_id          TEXT    UNIQUE,
    hostname           TEXT,
    ipv4               TEXT,
    plan_id            INTEGER,
    release            TEXT,
    expires_at         INTEGER,
    initramfs_host_key TEXT,
    last_heartbeat     INTEGER,
    detail             TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    created_at         TEXT    NOT NULL,
    updated_at         TEXT    NOT NULL
);

INSERT INTO tenant_state_v3 (
    slug, state, server_id, hostname, ipv4, plan_id, release, expires_at,
    initramfs_host_key, last_heartbeat, detail, created_at, updated_at
)
SELECT slug,
       CASE state
           WHEN 'waiting_for_ceremony' THEN 'first_boot'
           WHEN 'installing' THEN 'first_visit'
           WHEN 'active' THEN 'ready'
           ELSE state
       END,
       server_id, hostname, ipv4, plan_id, release, expires_at,
       initramfs_host_key, last_heartbeat, detail, created_at, updated_at
FROM tenant_state;

DROP TABLE tenant_state;
ALTER TABLE tenant_state_v3 RENAME TO tenant_state;

CREATE INDEX IF NOT EXISTS tenant_state_state ON tenant_state(state);
CREATE INDEX IF NOT EXISTS tenant_state_heartbeat ON tenant_state(last_heartbeat);
CREATE INDEX IF NOT EXISTS tenant_state_server ON tenant_state(server_id);

DROP TABLE IF EXISTS tenant_state_events_v3;
CREATE TABLE tenant_state_events_v3 (
    id         INTEGER PRIMARY KEY,
    slug       TEXT    NOT NULL REFERENCES tenant_state(slug),
    kind       TEXT    NOT NULL
               CHECK (kind IN ('invited', 'claimed', 'provisioning',
                               'first_boot', 'first_visit', 'ready',
                               'waiting_for_owner', 'suspended', 'destroyed')),
    from_state TEXT,
    to_state   TEXT    NOT NULL,
    detail     TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    created_at TEXT    NOT NULL
);

INSERT INTO tenant_state_events_v3 (id, slug, kind, from_state, to_state, detail, created_at)
SELECT id, slug,
       CASE kind
           WHEN 'waiting_for_ceremony' THEN 'first_boot'
           WHEN 'installing' THEN 'first_visit'
           WHEN 'active' THEN 'ready'
           ELSE kind
       END,
       CASE from_state
           WHEN 'waiting_for_ceremony' THEN 'first_boot'
           WHEN 'installing' THEN 'first_visit'
           WHEN 'active' THEN 'ready'
           ELSE from_state
       END,
       CASE to_state
           WHEN 'waiting_for_ceremony' THEN 'first_boot'
           WHEN 'installing' THEN 'first_visit'
           WHEN 'active' THEN 'ready'
           ELSE to_state
       END,
       detail, created_at
FROM tenant_state_events;

DROP TABLE tenant_state_events;
ALTER TABLE tenant_state_events_v3 RENAME TO tenant_state_events;

CREATE INDEX IF NOT EXISTS tenant_state_events_slug ON tenant_state_events(slug, id);
CREATE INDEX IF NOT EXISTS tenant_state_events_kind ON tenant_state_events(kind, id);

CREATE TRIGGER tenant_state_events_no_update
BEFORE UPDATE ON tenant_state_events
BEGIN
    SELECT RAISE(ABORT, 'tenant state events are append-only');
END;

CREATE TRIGGER tenant_state_events_no_delete
BEFORE DELETE ON tenant_state_events
BEGIN
    SELECT RAISE(ABORT, 'tenant state events are append-only');
END;

COMMIT;
"""


class StateError(OdileError):
    """The state store or the machine refused a move; no traceback needed."""


class UnknownTenant(StateError):
    """There is no tenant row with that slug."""


class InvalidTransition(StateError):
    """The edge is not in `TRANSITIONS`, or the row moved underneath us."""


class HostKeyUnknown(StateError):
    """The tenant has no recorded initramfs key, so nobody can call it a reboot."""


class HostKeyMismatch(StateError):
    """The port-22 key is not the key recorded at provision: not the known initramfs."""


class TransferConflict(StateError):
    """Another tenant owns the machine a record would name; nothing was written."""


@dataclass(frozen=True)
class Tenant:
    """One tenant row: the machine facts and the state they belong to."""

    slug: str
    state: str
    server_id: str | None
    hostname: str | None
    ipv4: str | None
    plan_id: int | None
    release: str | None
    expires_at: int | None
    initramfs_host_key: str | None
    last_heartbeat: int | None
    detail: dict[str, Any]
    created_at: str
    updated_at: str
    # `account` by default; any other value marks an operator-owned tenant
    # (only `demo` is written today). Every reader branches on `!= 'account'`.
    role: str = "account"


@dataclass(frozen=True)
class StateEvent:
    """One append-only transition record."""

    id: int
    slug: str
    kind: str
    from_state: str | None
    to_state: str
    detail: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class TenantKey:
    """One issued inference key: the label and first characters, never the key."""

    key_id: str
    slug: str
    label: str
    key_prefix: str
    workspace_id: str
    instance_id: str | None
    spend_limit_nano: int | None
    state: str
    issued_at: str
    revoked_at: str | None
    detail: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "key_id": self.key_id,
            "slug": self.slug,
            "label": self.label,
            "key_prefix": self.key_prefix,
            "workspace_id": self.workspace_id,
            "instance_id": self.instance_id,
            "spend_limit_nano": self.spend_limit_nano,
            "state": self.state,
            "issued_at": self.issued_at,
            "revoked_at": self.revoked_at,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class Drift:
    """One disagreement between the database and the provider."""

    kind: str  # missing_vm, expired_vm, unknown_vm, zombie_vm
    slug: str
    fix: str  # destroy, suspend, manual
    detail: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "slug": self.slug,
            "fix": self.fix,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class ReconcileReport:
    """The comparison's whole answer, with no hidden mutation."""

    tenants: int
    machines: int
    drift: tuple[Drift, ...]
    fixed: tuple[str, ...]
    applied: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenants": self.tenants,
            "machines": self.machines,
            "drift": [drift.to_dict() for drift in self.drift],
            "fixed": list(self.fixed),
            "applied": self.applied,
        }


@dataclass(frozen=True)
class Release:
    """What one `release` moved: the row after it, the machine it let go, the web rows cleared.

    `tenant` is None when the slug has no state row (an absent row is success);
    `released` is the `detail.released` record after the write, or None;
    `changed` is False when the world already agreed, which is what makes a
    second run a no-op down to `updated_at`.
    """

    tenant: "Tenant | None"
    released: dict[str, Any] | None
    web_cleared: int
    changed: bool


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone() is not None


# Every table whose rows carry the tenant's slug (ODL-1128). A reslug moves
# all of them in one transaction; `tenants` and `accounts` are keyed by their
# own id and carry the slug as a column, the rest are keyed by slug or hold it
# as the join key. The order is the order the report names them, and
# `tenant_state` is inserted under the new slug before its children move and
# removed from the old one after (its events hold a foreign key to it).
RESLUG_SLUG_TABLES = (
    "tenants",
    "tenant_state",
    "tenant_state_events",
    "tenant_keys",
    "heartbeat_keys",
    "heartbeats",
    "health_alerts",
    "upgrade_windows",
    "heartbeat_tls",
    "accounts",
)


def slug_taken(connection: sqlite3.Connection, slug: str) -> bool:
    """True when ``slug`` names any tenant row or was retired by a reslug.

    ODL-1128: the old slug of a reslugged tenant moves out of every table, so
    the unique constraints no longer see it. The row detail records it in
    `previous_slug` / `previous_slugs`, and this predicate makes both the
    registration draw and the reslug draw refuse to hand it out again.
    """
    for table in RESLUG_SLUG_TABLES:
        if not _table_exists(connection, table):
            continue
        if connection.execute(
                f"SELECT 1 FROM {table} WHERE slug = ? LIMIT 1", (slug,)
        ).fetchone() is not None:
            return True
    if _table_exists(connection, "tenant_state"):
        for row in connection.execute("SELECT detail FROM tenant_state"):
            detail = _detail(row[0])
            if detail.get("previous_slug") == slug:
                return True
            previous = detail.get("previous_slugs")
            if isinstance(previous, list) and slug in previous:
                return True
    return False


def find_reslugged(connection: sqlite3.Connection, old_slug: str) -> str | None:
    """The current slug of the tenant whose old slug was ``old_slug``, or None.

    A retried `odilectl reslug <old>` then names the row that already moved
    instead of refusing an unknown slug.
    """
    if not _table_exists(connection, "tenant_state"):
        return None
    for row in connection.execute("SELECT slug, detail FROM tenant_state ORDER BY slug"):
        detail = _detail(row[1])
        previous = detail.get("previous_slugs")
        if (detail.get("previous_slug") == old_slug
                or isinstance(previous, list) and old_slug in previous):
            return str(row[0])
    return None


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detail(text: str | None) -> dict[str, Any]:
    try:
        value = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _normal_key(value: str) -> str:
    return " ".join(value.split())


def _truthy(value: Any) -> bool:
    """Read the provider's flag without turning the string "false" into True."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return bool(value)


def _tenant(row: sqlite3.Row) -> Tenant:
    keys = row.keys()
    return Tenant(
        slug=row["slug"],
        state=row["state"],
        server_id=row["server_id"],
        hostname=row["hostname"],
        ipv4=row["ipv4"],
        plan_id=row["plan_id"],
        release=row["release"],
        expires_at=row["expires_at"],
        initramfs_host_key=row["initramfs_host_key"],
        last_heartbeat=row["last_heartbeat"],
        detail=_detail(row["detail"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        role=(row["role"] if "role" in keys else "account") or "account",
    )


def _event(row: sqlite3.Row) -> StateEvent:
    return StateEvent(
        id=row["id"],
        slug=row["slug"],
        kind=row["kind"],
        from_state=row["from_state"],
        to_state=row["to_state"],
        detail=_detail(row["detail"]),
        created_at=row["created_at"],
    )


def _tenant_key(row: sqlite3.Row) -> TenantKey:
    return TenantKey(
        key_id=row["key_id"],
        slug=row["slug"],
        label=row["label"],
        key_prefix=row["key_prefix"],
        workspace_id=row["workspace_id"],
        instance_id=row["instance_id"],
        spend_limit_nano=row["spend_limit_nano"],
        state=row["state"],
        issued_at=row["issued_at"],
        revoked_at=row["revoked_at"],
        detail=_detail(row["detail"]),
    )


def _migrate_release(connection: sqlite3.Connection) -> None:
    """Add `tenant_state.release` to an older row without losing anything.

    `CREATE TABLE IF NOT EXISTS` does not add a column to an existing table,
    so the upgrade is an explicit additive `ALTER TABLE`. `PRAGMA table_info`
    is the guard: run it on a new table and it does nothing, run it on the
    live table twice and only the first changes the schema. The migration
    lives here as well as in `StateStore.open` because claim and provision
    paths construct a store around a connection they already opened.
    """
    columns = {row[1] for row in connection.execute("PRAGMA table_info(tenant_state)")}
    if columns and "release" not in columns:
        connection.execute("ALTER TABLE tenant_state ADD COLUMN release TEXT")
        connection.commit()


def _migrate_role(connection: sqlite3.Connection) -> None:
    """Add `tenant_state.role` (ODL-1112) to an older table, idempotently.

    The same additive `ALTER TABLE` shape as `_migrate_release`: a fresh table
    already carries the column, a v3 table gains it once, and every existing
    row defaults to `account` (an operator-owned tenant is written only by
    `odilectl tenant adopt`). The migration lives here as well as in
    `StateStore.open` because claim and provision paths construct a store
    around a connection they already opened.
    """
    columns = {row[1] for row in connection.execute("PRAGMA table_info(tenant_state)")}
    if columns and "role" not in columns:
        connection.execute(
            "ALTER TABLE tenant_state ADD COLUMN role TEXT NOT NULL DEFAULT 'account'"
        )
        connection.commit()


def _migrate_states(connection: sqlite3.Connection) -> None:
    """Rebuild a v2 state database with the strict-flow vocabulary (ODL-460).

    `CREATE TABLE IF NOT EXISTS` cannot add a column to an existing table and
    cannot change a CHECK, so the upgrade is the explicit rebuild in
    `_MIGRATE_STATES_V3`. `sqlite_master` is the guard: a fresh table already
    carries `first_boot`, a migrated one does too, and a v2 table does not. The
    migration is idempotent because the second open sees the new words and
    returns.
    """
    tables = {
        row[0]: row[1] or ""
        for row in connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('tenant_state', 'tenant_state_events')"
        )
    }
    if "tenant_state" not in tables:
        return  # a bare connection; `StateStore.open` creates the schema
    if (
        "tenant_state_events" in tables
        and "first_boot" in tables["tenant_state"]
        and "first_boot" in tables["tenant_state_events"]
    ):
        return
    connection.commit()
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.executescript(_MIGRATE_STATES_V3)
    except sqlite3.Error as error:
        connection.rollback()
        raise StateError(f"cannot migrate the tenant state tables: {error}") from None
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def _clear_web_machine_rows(connection: sqlite3.Connection, slug: str) -> int:
    """NULL one web row's machine columns inside the caller's transaction."""
    if not _table_exists(connection, "tenants"):
        return 0
    cursor = connection.execute(
        "UPDATE tenants SET server_id = NULL, ipv4 = NULL"
        " WHERE slug = ? AND (server_id IS NOT NULL OR ipv4 IS NOT NULL)",
        (slug,),
    )
    return cursor.rowcount


def _release_write(
    connection: sqlite3.Connection, tenant: Tenant, *, reason: str, stamp: str
) -> tuple[dict[str, Any] | None, int, bool]:
    """The write half of `StateStore.release`, inside the caller's transaction.

    Commits nothing and rolls nothing back: the caller owns the transaction, so
    a machine transfer can retire the prior tenant and record the new owner in
    one commit (ODL-1112). Returns `(released_record, web_rows_cleared, changed)`;
    an already-released destroyed row is `(existing record, 0, False)`.
    """
    machine = {
        name: getattr(tenant, name)
        for name in _FIELDS
        if getattr(tenant, name) is not None
    }
    slug = tenant.slug
    web = None
    if _table_exists(connection, "tenants"):
        row = connection.execute(
            "SELECT state, server_id, ipv4 FROM tenants WHERE slug = ?", (slug,)
        ).fetchone()
        web = dict(row) if row is not None else None
    web_machine = bool(web and (web.get("server_id") or web.get("ipv4")))
    released = tenant.detail.get("released")
    if tenant.state == "destroyed" and not machine and not web_machine:
        return (released if isinstance(released, dict) else None), 0, False

    detail = dict(tenant.detail)
    record: dict[str, Any] | None = None
    if machine:
        record = dict(released) if isinstance(released, dict) else {}
        record.update(machine)
        record["at"] = stamp
        record["reason"] = reason or "handover"
        detail["released"] = record

    assignments = ["state = 'destroyed'"]
    assignments.extend(f"{name} = NULL" for name in _FIELDS)
    assignments.extend(["detail = ?", "updated_at = ?"])
    values: list[Any] = [json.dumps(detail, sort_keys=True), stamp, slug]
    event_detail: dict[str, Any] = {"reason": reason or "handover"}
    if record is not None:
        event_detail["released"] = {
            name: record[name]
            for name in ("server_id", "hostname", "ipv4")
            if record.get(name) is not None
        }
    cursor = connection.execute(
        f"UPDATE tenant_state SET {', '.join(assignments)} WHERE slug = ?", values
    )
    if cursor.rowcount != 1:
        raise StateError(f"{slug}: the row moved while it was released")
    if tenant.state != "destroyed":
        connection.execute(
            "INSERT INTO tenant_state_events (slug, kind, from_state, to_state,"
            " detail, created_at) VALUES (?, 'destroyed', ?, 'destroyed', ?, ?)",
            (
                slug,
                tenant.state,
                json.dumps(event_detail, sort_keys=True),
                stamp,
            ),
        )
    cleared = _clear_web_machine_rows(connection, slug)
    return record, cleared, True


def machine_transfer_conflict(
    connection: sqlite3.Connection, server_id: str | None, slug: str
) -> str | None:
    """Why `slug` may not record `server_id`, or None (read-only).

    One account owns a machine: another `tenant_state` row that names it is
    either an operator-owned tenant (any role other than `account` — refused
    for every transfer) or a live tenant (a state in `MACHINE_STATES` —
    refused; never silently retired from another tenant's record). A destroyed
    row is the zombie marker and is retired by `retire_machine_for` instead.
    """
    if not server_id or not _table_exists(connection, "tenant_state"):
        return None
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(tenant_state)")
    }
    if "role" in columns:
        row = connection.execute(
            "SELECT slug, state, role FROM tenant_state"
            " WHERE server_id = ? AND slug != ? ORDER BY slug",
            (server_id, slug),
        ).fetchone()
        other_slug, state, role = (row[0], row[1], row[2]) if row else (None, None, None)
    else:
        row = connection.execute(
            "SELECT slug, state FROM tenant_state"
            " WHERE server_id = ? AND slug != ? ORDER BY slug",
            (server_id, slug),
        ).fetchone()
        other_slug, state, role = ((row[0], row[1], "account") if row else (None, None, None))
    if row is None:
        return None
    if role != "account":
        return (
            f"{other_slug} is an operator-owned tenant (role={role!r}) and names "
            f"machine {server_id}; another tenant never records it — "
            f"`odilectl tenant` owns operator tenants"
        )
    if state in MACHINE_STATES:
        return (
            f"{slug} cannot record machine {server_id}: {other_slug} is {state} "
            f"and names it; free it first with `odilectl destroy {other_slug}` "
            f"or `odilectl release {other_slug}`"
        )
    return None


def retire_machine_for(
    connection: sqlite3.Connection,
    server_id: str | None,
    slug: str,
    *,
    reason: str = "machine transfer",
    stamp: str | None = None,
) -> dict[str, Any]:
    """Retire any prior owner of `server_id` inside the caller's transaction.

    Refuses (raises `TransferConflict`) when the prior owner is operator-owned
    or live. A destroyed prior row is the zombie marker: it is released with
    the `StateStore.release` write shape (machine columns cleared in
    `tenant_state` and `tenants`, `detail.released` kept, no state move), one
    `machine_pool` row naming the machine is deleted, and a prior `tenants`
    row alone has its `server_id`/`ipv4` cleared. Commits nothing: the caller
    writes the new owner's row and commits once, so both sides land together.
    """
    conflict = machine_transfer_conflict(connection, server_id, slug)
    if conflict:
        raise TransferConflict(conflict)
    summary: dict[str, Any] = {"released": [], "cleared_web": 0, "pool_deleted": 0}
    if not server_id:
        return summary
    when = stamp or _iso(int(time.time()))
    if _table_exists(connection, "tenant_state"):
        row = connection.execute(
            "SELECT * FROM tenant_state WHERE server_id = ? AND slug != ?",
            (server_id, slug),
        ).fetchone()
        if row is not None:
            tenant = _tenant(row)
            record, _cleared, _changed = _release_write(
                connection, tenant, reason=reason, stamp=when
            )
            summary["released"].append({"slug": tenant.slug, "released": record})
            if _table_exists(connection, "machine_pool"):
                cursor = connection.execute(
                    "DELETE FROM machine_pool WHERE server_id = ?", (server_id,)
                )
                summary["pool_deleted"] = cursor.rowcount
    if _table_exists(connection, "tenants"):
        cursor = connection.execute(
            "UPDATE tenants SET server_id = NULL, ipv4 = NULL"
            " WHERE server_id = ? AND slug != ?",
            (server_id, slug),
        )
        if cursor.rowcount:
            summary["cleared_web"] = cursor.rowcount
    return summary


class StateStore:
    """One SQLite connection to the tenant spine and its transition log."""

    def __init__(self, connection: sqlite3.Connection, *, clock: Callable[[], int | float] = time.time):
        self._con = connection
        self._clock = clock
        _migrate_release(connection)
        _migrate_states(connection)
        _migrate_role(connection)

    # ------------------------------------------------------------- lifecycle

    @classmethod
    def open(
        cls,
        path: str | Path = DEFAULT_STATE_DB,
        *,
        clock: Callable[[], int | float] = time.time,
    ) -> "StateStore":
        """Open (or create) the store; the additive schema is idempotent."""
        try:
            connection = sqlite3.connect(str(path), timeout=5.0)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            connection.commit()
        except sqlite3.Error as error:
            raise StateError(f"cannot open the state database {path}: {error}") from None
        return cls(connection, clock=clock)

    def close(self) -> None:
        self._con.close()

    @property
    def connection(self) -> sqlite3.Connection:
        """The raw connection; the event-log test uses it to try a rewrite."""
        return self._con

    def __enter__(self) -> "StateStore":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def now(self) -> int:
        return int(self._clock())

    # ------------------------------------------------------------------- read

    def get(self, slug: str) -> Tenant:
        row = self._con.execute(
            "SELECT * FROM tenant_state WHERE slug = ?", (slug,)
        ).fetchone()
        if row is None:
            raise UnknownTenant(f"no tenant named {slug!r}")
        return _tenant(row)

    def tenants(self) -> tuple[Tenant, ...]:
        rows = self._con.execute("SELECT * FROM tenant_state ORDER BY slug").fetchall()
        return tuple(_tenant(row) for row in rows)

    def events(self, slug: str | None = None) -> tuple[StateEvent, ...]:
        if slug is None:
            rows = self._con.execute(
                "SELECT * FROM tenant_state_events ORDER BY id"
            ).fetchall()
        else:
            rows = self._con.execute(
                "SELECT * FROM tenant_state_events WHERE slug = ? ORDER BY id", (slug,)
            ).fetchall()
        return tuple(_event(row) for row in rows)

    # ------------------------------------------------------------------ write

    def invite(self, slug: str, *, detail: dict[str, Any] | None = None,
               commit: bool = True) -> Tenant:
        """Create the tenant at `invited`; asking twice is the same row.

        `commit=False` keeps the write in the caller's open transaction, so a
        composite record (ODL-1112's machine transfer) is one commit.
        """
        slug = slug.strip()
        if not slug:
            raise ValueError("a tenant slug cannot be empty")
        existing = self._con.execute(
            "SELECT * FROM tenant_state WHERE slug = ?", (slug,)
        ).fetchone()
        if existing is not None:
            tenant = _tenant(existing)
            if tenant.state != "invited":
                raise StateError(
                    f"{slug} already exists in state {tenant.state}; invite creates only an invited tenant"
                )
            return tenant
        stamp = _iso(self.now())
        payload = json.dumps(detail or {}, sort_keys=True)
        try:
            self._con.execute(
                "INSERT INTO tenant_state (slug, state, detail, created_at, updated_at)"
                " VALUES (?, 'invited', ?, ?, ?)",
                (slug, payload, stamp, stamp),
            )
            self._con.execute(
                "INSERT INTO tenant_state_events (slug, kind, from_state, to_state, detail, created_at)"
                " VALUES (?, 'invited', NULL, 'invited', ?, ?)",
                (slug, payload, stamp),
            )
            if commit:
                self._con.commit()
        except Exception:
            if commit:
                self._con.rollback()
            raise
        return self.get(slug)

    def transition(
        self,
        slug: str,
        to_state: str,
        *,
        detail: dict[str, Any] | None = None,
        commit: bool = True,
        **fields: Any,
    ) -> Tenant:
        """Move one tenant along one declared edge and write one event.

        A repeat of the current state is a no-op (the world already agrees), so
        "run it again" is safe. Unknown columns are a programming error, not a
        silent write.
        """
        if to_state not in STATES:
            raise ValueError(f"unknown tenant state {to_state!r}")
        unknown = set(fields) - set(_FIELDS)
        if unknown:
            raise TypeError(f"unknown tenant field(s): {', '.join(sorted(unknown))}")
        if to_state == "claimed" and any(
            fields.get(name) is not None for name in _FIELDS
        ):
            raise TypeError(
                "a claimed row is before the order: claimed takes no machine fields"
            )
        tenant = self.get(slug)
        if tenant.state == to_state:
            return tenant
        allowed = TRANSITIONS[tenant.state]
        if to_state not in allowed:
            raise InvalidTransition(
                f"{slug}: {tenant.state} -> {to_state} is not a transition "
                f"(allowed: {', '.join(allowed) or 'none'})"
            )

        stamp = _iso(self.now())
        assignments = ["state = ?", "updated_at = ?"]
        values: list[Any] = [to_state, stamp]
        event_detail = dict(detail or {})
        if to_state == "claimed":
            # A claim is before the order, so it owns no machine facts. This is
            # what makes destroyed -> claimed a rebuild and not a relabel: the
            # dead machine's id, address, plan, release and host key all go,
            # and the next provision writes the new ones (ADR-007). The detail
            # is replaced when the caller brings one (always, for a reopen) and
            # kept on a plain invite -> claim, whose detail is the claim's.
            assignments.extend(f"{name} = NULL" for name in _FIELDS)
            if detail is not None or tenant.state == "destroyed":
                assignments.append("detail = ?")
                values.append(json.dumps(event_detail, sort_keys=True))
        else:
            for name in _FIELDS:
                if fields.get(name) is not None:
                    assignments.append(f"{name} = ?")
                    values.append(fields[name])
            if detail is not None:
                assignments.append("detail = ?")
                values.append(json.dumps(event_detail, sort_keys=True))
        values.append(slug)

        try:
            cursor = self._con.execute(
                f"UPDATE tenant_state SET {', '.join(assignments)}"
                " WHERE slug = ? AND state = ?",
                (*values, tenant.state),
            )
            if cursor.rowcount != 1:
                raise InvalidTransition(
                    f"{slug}: the row moved while {tenant.state} -> {to_state} was applied"
                )
            self._con.execute(
                "INSERT INTO tenant_state_events (slug, kind, from_state, to_state, detail, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    slug,
                    to_state,
                    tenant.state,
                    to_state,
                    json.dumps(event_detail, sort_keys=True),
                    stamp,
                ),
            )
            if commit:
                self._con.commit()
        except Exception:
            if commit:
                self._con.rollback()
            raise
        return self.get(slug)

    # -------------------------------------------------------- named moves

    def claim(self, slug: str, *, commit: bool = True) -> Tenant:
        """The claim step: `invited -> claimed`, a no-op on an already-claimed row.

        A destroyed tenant does not come back through this door. The one edge
        out of `destroyed` is the reopen, which must carry a reason and keep
        the earlier events; a bare claim here would write `claimed` with an
        empty detail and lose why the machine died (ADR-007).
        """
        tenant = self.get(slug)
        if tenant.state == "destroyed":
            raise InvalidTransition(
                f"{slug}: destroyed -> claimed is the reopen; call "
                "reopen(reason), which records why"
            )
        return self.transition(slug, "claimed", commit=commit)

    def provision(
        self,
        slug: str,
        *,
        server_id: str,
        hostname: str | None = None,
        ipv4: str | None = None,
        plan_id: int | None = None,
        release: str | None = None,
        expires_at: int | None = None,
        initramfs_host_key: str | None = None,
        detail: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> Tenant:
        """Record the provider's order: the one moment the host key is learned.

        `release` is the id the machine was ordered to boot, read from the
        pin's `provision_release` (ODL-398). It is never inferred from the
        provider.
        """
        return self.transition(
            slug,
            "provisioning",
            detail=detail,
            commit=commit,
            server_id=server_id,
            hostname=hostname,
            ipv4=ipv4,
            plan_id=plan_id,
            release=release,
            expires_at=expires_at,
            initramfs_host_key=initramfs_host_key,
        )

    def record_release(self, slug: str, release: str, *, commit: bool = True) -> Tenant:
        """Record the release the machine was ordered to boot when the row exists.

        Used by `provision` on a second run: the state has already moved past
        `claimed`, so there is no transition to make, but a row created before
        ODL-398 may still have a NULL release. The order's release converges —
        a newer pin on a rebuild is the release the new machine is ordered
        under — except once a boot record has named what the machine actually
        installed: that observation wins, so a re-run cannot walk the row back
        to a stale pin (ODL-947). A row that already names the value is not
        rewritten.
        """
        chosen = (release or "").strip()
        if not RELEASE_ID_RE.match(chosen):
            raise ValueError(f"release {release!r} is not a release id")
        tenant = self.get(slug)
        booted = str(tenant.detail.get("boot_release") or "").strip()
        if booted and booted != chosen:
            return tenant
        spine_same = tenant.release == chosen
        web_needs = False
        if _table_exists(self._con, "tenants"):
            web = self._con.execute(
                "SELECT release FROM tenants WHERE slug = ?", (slug,)
            ).fetchone()
            web_needs = web is not None and web["release"] != chosen
        if spine_same and not web_needs:
            return tenant
        stamp = _iso(self.now())
        try:
            if not spine_same:
                self._con.execute(
                    "UPDATE tenant_state SET release = ?, updated_at = ? WHERE slug = ?",
                    (chosen, stamp, slug),
                )
            if web_needs:
                # The app's row is what the account page and the ready mail
                # read; the two schemas cannot name different releases.
                self._con.execute(
                    "UPDATE tenants SET release = ? WHERE slug = ?",
                    (chosen, slug),
                )
            if commit:
                self._con.commit()
        except Exception:
            if commit:
                self._con.rollback()
            raise
        return self.get(slug)

    def record_boot_release(self, slug: str, release: str) -> list[str]:
        """Let the machine's own boot record name the release on both rows.

        The boot record is the one observation of what the machine installed, so
        it is authoritative where the order's pin is not: a recycle or a
        re-install that changed the release must move the `tenants` row and the
        `tenant_state` row to it (ODL-947). Returns the rows that moved, oldest
        name first; a row that already names the release is not rewritten.
        """
        chosen = (release or "").strip()
        if not RELEASE_ID_RE.match(chosen):
            raise ValueError(f"release {release!r} is not a release id")
        tenant = self.get(slug)
        moved: list[str] = []
        stamp = _iso(self.now())
        try:
            if _table_exists(self._con, "tenants"):
                cursor = self._con.execute(
                    "UPDATE tenants SET release = ? WHERE slug = ? AND release IS NOT ?",
                    (chosen, slug, chosen),
                )
                if cursor.rowcount:
                    moved.append("tenants.release")
            if tenant.release != chosen:
                self._con.execute(
                    "UPDATE tenant_state SET release = ?, updated_at = ? WHERE slug = ?",
                    (chosen, stamp, slug),
                )
                moved.append("tenant_state.release")
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return moved

    def await_boot(self, slug: str, *, commit: bool = True) -> Tenant:
        """The order exists; the machine now runs its zero-touch first boot."""
        return self.transition(slug, "first_boot", commit=commit)

    def start_first_visit(self, slug: str, *, detail: dict[str, Any] | None = None) -> Tenant:
        """The image finished; the user's first visit sets the sign-in."""
        return self.transition(slug, "first_visit", detail=detail)

    def note(self, slug: str, *, detail: dict[str, Any] | None = None,
             commit: bool = True, **fields: Any) -> Tenant:
        """Merge facts into the row without moving the state.

        A ready tenant's machine facts (the boot record the first boot
        reported) change without a transition; `detail` is merged, never
        replaced, because it is the current machine record, not an event. A
        payload that changes nothing writes nothing, so a repeated record is
        idempotent down to `updated_at`.
        """
        unknown = set(fields) - set(_FIELDS)
        if unknown:
            raise TypeError(f"unknown tenant field(s): {', '.join(sorted(unknown))}")
        tenant = self.get(slug)
        merged = dict(tenant.detail)
        merged.update(detail or {})
        assignments: list[str] = []
        values: list[Any] = []
        for name in _FIELDS:
            if fields.get(name) is not None and fields[name] != getattr(tenant, name):
                assignments.append(f"{name} = ?")
                values.append(fields[name])
        if merged != tenant.detail:
            assignments.append("detail = ?")
            values.append(json.dumps(merged, sort_keys=True))
        if not assignments:
            return tenant
        stamp = _iso(self.now())
        assignments.append("updated_at = ?")
        values.append(stamp)
        values.append(slug)
        try:
            self._con.execute(
                f"UPDATE tenant_state SET {', '.join(assignments)} WHERE slug = ?",
                values,
            )
            if commit:
                self._con.commit()
        except Exception:
            if commit:
                self._con.rollback()
            raise
        return self.get(slug)

    # --------------------------------------------------------------- the keys

    def keys(self, slug: str | None = None) -> tuple[TenantKey, ...]:
        """The key records, oldest first; one slug's, or every tenant's."""
        if slug is None:
            rows = self._con.execute(
                "SELECT * FROM tenant_keys ORDER BY issued_at, key_id"
            ).fetchall()
        else:
            rows = self._con.execute(
                "SELECT * FROM tenant_keys WHERE slug = ? ORDER BY issued_at, key_id",
                (slug,),
            ).fetchall()
        return tuple(_tenant_key(row) for row in rows)

    def key_for(self, slug: str) -> TenantKey | None:
        """The tenant's most recent key record — issued or revoked, never the key."""
        rows = self.keys(slug)
        return rows[-1] if rows else None

    def record_key(
        self,
        slug: str,
        *,
        label: str,
        key_id: str,
        key_prefix: str,
        workspace_id: str,
        instance_id: str | None = None,
        spend_limit_nano: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> TenantKey:
        """Write one issued key; a live predecessor for the slug is revoked here.

        Two facts move together, in one transaction: the new record and the
        ending of the tenant's previous *live* record. Revoke-then-record is
        what makes a rebuild honest — the provider already dropped the old key
        in `keys.issue`, and a row that still said `issued` would be a claim
        about a key nobody can spend.

        Writing the same `key_id` twice is a no-op, down to `issued_at`: a
        retried provision must not move the moment the key was minted.
        """
        stamp = _iso(self.now())
        payload = json.dumps(detail or {}, sort_keys=True)
        try:
            existing = self._con.execute(
                "SELECT * FROM tenant_keys WHERE key_id = ?", (key_id,)
            ).fetchone()
            if existing is not None:
                other = _tenant_key(existing)
                if other.slug != slug or other.label != label:
                    raise StateError(
                        f"the key id {key_id} is already recorded for {other.slug} "
                        f"({other.label}); a provider id must name one key"
                    )
            if existing is None:
                self._con.execute(
                    "UPDATE tenant_keys SET state = 'revoked', revoked_at = ?,"
                    " detail = ? WHERE slug = ? AND state = 'issued'",
                    (
                        stamp,
                        json.dumps({"reason": "superseded", "by": key_id}, sort_keys=True),
                        slug,
                    ),
                )
                self._con.execute(
                    "INSERT INTO tenant_keys (key_id, slug, label, key_prefix, workspace_id,"
                    " instance_id, spend_limit_nano, state, issued_at, revoked_at, detail)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'issued', ?, NULL, ?)",
                    (
                        key_id,
                        slug,
                        label,
                        key_prefix,
                        workspace_id,
                        instance_id,
                        spend_limit_nano,
                        stamp,
                        payload,
                    ),
                )
                self._con.commit()
            elif instance_id is not None:
                record = _tenant_key(existing)
                if record.instance_id != instance_id:
                    self._con.execute(
                        "UPDATE tenant_keys SET instance_id = ? WHERE key_id = ?",
                        (instance_id, key_id),
                    )
                    self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        chosen = self._con.execute(
            "SELECT * FROM tenant_keys WHERE key_id = ?", (key_id,)
        ).fetchone()
        if chosen is None:
            raise StateError(f"the key record {key_id} did not land for {slug}")
        record = _tenant_key(chosen)
        self._sync_account_key(record)
        return record

    def _sync_account_key(self, record: TenantKey) -> None:
        """Point the web `accounts` row at the newest key record (ODL-947).

        `tenant_keys` is the source; the account page, the ready mail and the
        daily brief read `accounts.key_label`/`key_prefix`, and a re-mint
        through `odilectl provision` used to leave those two columns naming a
        key the provider had already revoked. A row that already names the
        record is not rewritten, so a replay of the same key writes nothing.
        A state-only database has no `accounts` table and is left alone.
        """
        if not _table_exists(self._con, "accounts"):
            return
        try:
            self._con.execute(
                "UPDATE accounts SET key_label = ?, key_prefix = ?"
                " WHERE slug = ? AND (key_label IS NOT ? OR key_prefix IS NOT ?)",
                (record.label, record.key_prefix, record.slug,
                 record.label, record.key_prefix),
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise

    def revoke_key(self, key_id: str, *, reason: str = "") -> TenantKey | None:
        """Mark one key revoked; a second call changes nothing.

        The provider's delete is the fact this records. `reason` says how the
        id was resolved (`destroy`, or `not listed` when the provider had
        already dropped it), so the transcript can be read without guessing.
        """
        row = self._con.execute(
            "SELECT * FROM tenant_keys WHERE key_id = ?", (key_id,)
        ).fetchone()
        if row is None:
            return None
        record = _tenant_key(row)
        if record.state == "revoked":
            return record
        stamp = _iso(self.now())
        try:
            self._con.execute(
                "UPDATE tenant_keys SET state = 'revoked', revoked_at = ?, detail = ?"
                " WHERE key_id = ? AND state = 'issued'",
                (
                    stamp,
                    json.dumps({"reason": reason or "revoked"}, sort_keys=True),
                    key_id,
                ),
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        chosen = self._con.execute(
            "SELECT * FROM tenant_keys WHERE key_id = ?", (key_id,)
        ).fetchone()
        return _tenant_key(chosen) if chosen is not None else None

    def forget_initramfs_host_key(self, slug: str) -> Tenant:
        """Drop the initramfs host key once the strict image has booted.

        Under the zero-touch image there is no initramfs SSH wait to identify,
        so the column's old meaning is retired (ODL-467); the machine's current
        host key is carried in `detail.host_key` instead.
        """
        tenant = self.get(slug)
        if tenant.initramfs_host_key is None:
            return tenant
        try:
            self._con.execute(
                "UPDATE tenant_state SET initramfs_host_key = NULL, updated_at = ?"
                " WHERE slug = ?",
                (_iso(self.now()), slug),
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return self.get(slug)

    def ready(
        self,
        slug: str,
        *,
        ipv4: str | None = None,
        expires_at: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> Tenant:
        """The workspace is live: the steady state the ceremony called `active`."""
        return self.transition(
            slug, "ready", detail=detail, ipv4=ipv4, expires_at=expires_at
        )

    def suspend(self, slug: str, *, reason: str = "") -> Tenant:
        return self.transition(slug, "suspended", detail={"reason": reason})

    def resume(self, slug: str) -> Tenant:
        return self.transition(slug, "ready")

    def destroy(self, slug: str, *, reason: str = "") -> Tenant:
        return self.transition(slug, "destroyed", detail={"reason": reason})

    # -------------------------------------------------------------- handover

    def web_row(self, slug: str) -> dict[str, Any] | None:
        """The app's `tenants` row for ``slug``: its state and machine columns.

        None when this database carries no web schema (a state-only store) or
        no row for the slug. Read-only; `release` is the only write.
        """
        if not _table_exists(self._con, "tenants"):
            return None
        row = self._con.execute(
            "SELECT state, server_id, ipv4 FROM tenants WHERE slug = ?", (slug,)
        ).fetchone()
        return dict(row) if row is not None else None

    def release(self, slug: str, *, reason: str = "") -> "Release":
        """Let the machine go while the tenant row stays `destroyed`.

        `destroy` keeps the machine id as the zombie marker; a handover needs
        the opposite — the machine lives on and the next tenant records it — and
        both `server_id` columns are `UNIQUE`, so the id must move off the old
        row first. One transaction does all of it: the state row becomes
        `destroyed` (one event, when it was not already), every machine column
        is NULL, the departed machine is kept in `detail.released`, and the web
        row's `server_id`/`ipv4` are NULLed with it. A crash therefore leaves
        either both rows holding the id or neither.

        The slug, the detail's other keys, and the web row's `state` column are
        untouched. A second call, an already released row and an absent row all
        converge to `changed=False`. The provider is never called: this command
        cannot terminate, power or create a machine. The write half is
        `_release_write`, which commits nothing, so a machine transfer can run
        it inside its own transaction (ODL-1112).
        """
        try:
            tenant = self.get(slug)
        except UnknownTenant:
            web = self.web_row(slug)
            if web is None or not (web.get("server_id") or web.get("ipv4")):
                return Release(None, None, 0, False)
            try:
                cleared = _clear_web_machine_rows(self._con, slug)
                self._con.commit()
            except Exception:
                self._con.rollback()
                raise
            return Release(None, None, cleared, True)

        try:
            record, cleared, changed = _release_write(
                self._con, tenant, reason=reason, stamp=_iso(self.now())
            )
            if changed:
                self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        if not changed:
            return Release(tenant, record, 0, False)
        return Release(self.get(slug), record, cleared, True)

    def transfer_conflict(self, server_id: str, slug: str) -> str | None:
        """Why `slug` may not record `server_id`, or None (read-only)."""
        return machine_transfer_conflict(self._con, server_id, slug)

    def retire_for_transfer(self, server_id: str, slug: str, *,
                            reason: str = "machine transfer") -> dict[str, Any]:
        """Retire any prior owner of `server_id` without committing.

        The caller owns the transaction; see `retire_machine_for`.
        """
        return retire_machine_for(
            self._con, server_id, slug, reason=reason, stamp=_iso(self.now())
        )

    def _clear_web_machine(self, slug: str) -> int:
        """NULL the web row's machine columns inside the caller's transaction.

        The row's `state` is not this module's to move: `destroy` does not move
        it either, and the handover only needs the two `UNIQUE` columns free.
        """
        return _clear_web_machine_rows(self._con, slug)

    def reopen(self, slug: str, *, reason: str) -> Tenant:
        """Bring a destroyed tenant back under the same slug (ADR-007).

        The one edge back: it keeps the slug and every earlier event, clears
        the dead machine's columns through `transition(..., "claimed")`, and
        appends one `claimed` event whose detail carries `reason`. A second
        call on an already-claimed row is a no-op, so a retried rebuild writes
        one event. Any other state is refused: a live tenant is not reopened,
        it is provisioned or destroyed.
        """
        tenant = self.get(slug)
        if tenant.state == "claimed":
            return tenant
        if tenant.state != "destroyed":
            raise InvalidTransition(
                f"{slug}: {tenant.state} -> claimed is not a reprovision "
                "(only a destroyed tenant reopens)"
            )
        detail: dict[str, Any] = {
            "reason": reason,
            "reprovision": True,
            # ODL-1124: the repository fact the fresh/rebuild choice rests on,
            # stamped with the dead machine so a retry after a crash between
            # this reopen and the pair write reads the same decision instead
            # of guessing from an emptied row.
            "previous_repository": destroyed_repository_evidence(tenant.detail),
        }
        dead = destroyed_previous_instance(tenant)
        if dead:
            # release clears `server_id` and keeps the dead machine only in
            # `detail.released`. Carry its id into the new detail too.
            detail["previous_instance"] = dead
        return self.transition(slug, "claimed", detail=detail)

    # --------------------------------------------------------------- reslug

    def reslug(self, old_slug: str, new_slug: str, *, reason: str = "",
               old_pair: dict[str, Any] | None = None) -> dict[str, Any]:
        """Move a destroyed tenant to ``new_slug`` in one transaction (ODL-1128).

        Every slug-keyed row moves together: the web `tenants` and `accounts`
        rows, `tenant_state` (with its detail), its append-only events, the
        inference-key records and the heartbeat/health rows. The old slug stays
        recorded in `tenant_state.detail` (`previous_slug`, `previous_slugs`,
        `reslug` — reason and the retired backup pair), so a later draw sees it
        as taken and `odilectl reslug <old>` can answer "already moved".

        The append-only triggers on `tenant_state_events` and `tenant_keys`
        are dropped and recreated inside the same transaction: the rows move
        to the new slug without rewriting their contents, and a crash rolls
        the DDL back with the data. A live tenant is refused by name, and the
        new slug must be unused everywhere and not a retired slug.
        """
        try:
            self._con.commit()
            self._con.execute("BEGIN IMMEDIATE")
            row = self._con.execute(
                "SELECT * FROM tenant_state WHERE slug = ?", (old_slug,)
            ).fetchone()
            if row is None:
                raise UnknownTenant(f"no tenant named {old_slug!r}")
            if row["state"] != "destroyed":
                raise InvalidTransition(
                    f"{old_slug} is {row['state']}; only a destroyed tenant can be "
                    "reslugged (destroy it first)")
            if _table_exists(self._con, "accounts"):
                account = self._con.execute(
                    "SELECT provision_state FROM accounts WHERE slug = ?", (old_slug,)
                ).fetchone()
                if account is not None and account["provision_state"] in (
                        "building", "ready"):
                    raise InvalidTransition(
                        f"{old_slug} still has a live account "
                        f"({account['provision_state']}); destroy it first")
            if not new_slug or new_slug == old_slug:
                raise StateError("reslug needs a new slug different from the old one")
            if slug_taken(self._con, new_slug):
                raise StateError(
                    f"the slug {new_slug} is already in use or retired; draw again")

            stamp = _iso(self.now())
            detail = _detail(row["detail"])
            previous = detail.get("previous_slugs")
            previous_list = list(previous) if isinstance(previous, list) else []
            if detail.get("previous_slug") and detail["previous_slug"] not in previous_list:
                previous_list.append(detail["previous_slug"])
            if old_slug not in previous_list:
                previous_list.append(old_slug)
            detail["previous_slug"] = old_slug
            detail["previous_slugs"] = previous_list
            detail["reslug"] = {
                "at": stamp,
                "from": old_slug,
                "to": new_slug,
                "reason": reason,
                "previous_slug": old_slug,
                "old_pair": old_pair,
            }

            moved = {table: 0 for table in RESLUG_SLUG_TABLES}
            for table in ("tenants", "accounts"):
                if _table_exists(self._con, table):
                    moved[table] = self._con.execute(
                        f"UPDATE {table} SET slug = ? WHERE slug = ?",
                        (new_slug, old_slug)).rowcount

            # The new tenant_state row first: the events' foreign key names it.
            columns = [info[1] for info in self._con.execute(
                "PRAGMA table_info(tenant_state)")]
            expressions: list[str] = []
            values: list[Any] = []
            for column in columns:
                if column == "slug":
                    expressions.append("?")
                    values.append(new_slug)
                elif column == "detail":
                    expressions.append("?")
                    values.append(json.dumps(detail, sort_keys=True))
                elif column == "updated_at":
                    expressions.append("?")
                    values.append(stamp)
                else:
                    expressions.append(column)
            self._con.execute(
                f"INSERT INTO tenant_state ({', '.join(columns)})"
                f" SELECT {', '.join(expressions)} FROM tenant_state WHERE slug = ?",
                (*values, old_slug))
            moved["tenant_state"] = 1

            if _table_exists(self._con, "tenant_state_events"):
                self._con.execute("DROP TRIGGER IF EXISTS tenant_state_events_no_update")
                self._con.execute("DROP TRIGGER IF EXISTS tenant_state_events_no_delete")
                moved["tenant_state_events"] = self._con.execute(
                    "UPDATE tenant_state_events SET slug = ? WHERE slug = ?",
                    (new_slug, old_slug)).rowcount
                self._con.execute(
                    "CREATE TRIGGER tenant_state_events_no_update"
                    " BEFORE UPDATE ON tenant_state_events BEGIN"
                    " SELECT RAISE(ABORT, 'tenant state events are append-only'); END")
                self._con.execute(
                    "CREATE TRIGGER tenant_state_events_no_delete"
                    " BEFORE DELETE ON tenant_state_events BEGIN"
                    " SELECT RAISE(ABORT, 'tenant state events are append-only'); END")

            if _table_exists(self._con, "tenant_keys"):
                self._con.execute("DROP TRIGGER IF EXISTS tenant_keys_written_once")
                moved["tenant_keys"] = self._con.execute(
                    "UPDATE tenant_keys SET slug = ? WHERE slug = ?",
                    (new_slug, old_slug)).rowcount
                self._con.execute(
                    "CREATE TRIGGER tenant_keys_written_once"
                    " BEFORE UPDATE OF key_id, slug, label, key_prefix, workspace_id,"
                    " issued_at ON tenant_keys BEGIN"
                    " SELECT RAISE(ABORT, 'a key record is written once; only its"
                    " state and detail move'); END")

            for table in ("heartbeat_keys", "heartbeats", "health_alerts",
                          "upgrade_windows"):
                if _table_exists(self._con, table):
                    moved[table] = self._con.execute(
                        f"UPDATE {table} SET slug = ? WHERE slug = ?",
                        (new_slug, old_slug)).rowcount

            if _table_exists(self._con, "heartbeat_tls"):
                # The certificate pin's `host` is the FQDN the machine
                # reported; move its slug label with the row so the account
                # page never shows the retired hostname between reslug and
                # the new build's first beat.
                moved["heartbeat_tls"] = 0
                rows = self._con.execute(
                    "SELECT slug, host FROM heartbeat_tls WHERE slug = ?",
                    (old_slug,)).fetchall()
                for row in rows:
                    host = str(row[1] or "")
                    if host == old_slug or host.startswith(old_slug + "."):
                        host = new_slug + host[len(old_slug):]
                    self._con.execute(
                        "UPDATE heartbeat_tls SET slug = ?, host = ?"
                        " WHERE slug = ?", (new_slug, host, old_slug))
                    moved["heartbeat_tls"] += 1

            self._con.execute("DELETE FROM tenant_state WHERE slug = ?", (old_slug,))
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return {
            "old_slug": old_slug,
            "new_slug": new_slug,
            "moved": moved,
            "detail": detail,
            "stamp": stamp,
        }

    # ------------------------------------------------------- heartbeat

    def heartbeat(self, slug: str, *, at: int | None = None) -> Tenant:
        """Record a live guest; a beat from a legacy park is the return signal."""
        tenant = self.get(slug)
        if tenant.state == "destroyed":
            return tenant
        stamp = int(at if at is not None else self.now())
        if tenant.state == "waiting_for_owner":
            return self.transition(
                slug,
                "ready",
                last_heartbeat=stamp,
                detail={"reason": "heartbeat returned"},
            )
        try:
            self._con.execute(
                "UPDATE tenant_state SET last_heartbeat = ?, updated_at = ? WHERE slug = ?",
                (stamp, _iso(self.now()), slug),
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return self.get(slug)

    def park_for_owner(
        self,
        slug: str,
        *,
        observed_host_key: str,
        now: int | None = None,
        threshold: int = HEARTBEAT_STOP_SECONDS,
    ) -> bool:
        """Move a ready tenant to `waiting_for_owner` when the evidence fits.

        The evidence is three facts together: the tenant is ready, its last
        heartbeat is older than `threshold`, and port 22 answers with the
        initramfs host key recorded at provision. A different key is refused
        loudly — a changed key is not the machine coming back. ODL-467 retires
        the park itself once the sealed image boots without the initramfs wait.
        """
        tenant = self.get(slug)
        if tenant.state == "waiting_for_owner":
            return False
        if tenant.state != "ready":
            return False
        if tenant.last_heartbeat is None:
            return False
        moment = int(now if now is not None else self.now())
        age = moment - tenant.last_heartbeat
        if age < threshold:
            return False
        if not tenant.initramfs_host_key:
            raise HostKeyUnknown(
                f"{slug} has no recorded initramfs host key; cannot call a stopped "
                "heartbeat waiting_for_owner"
            )
        if _normal_key(observed_host_key) != _normal_key(tenant.initramfs_host_key):
            raise HostKeyMismatch(
                f"{slug}: observed host key {observed_host_key!r} is not the recorded "
                f"initramfs key {tenant.initramfs_host_key!r}"
            )
        self.transition(
            slug,
            "waiting_for_owner",
            detail={
                "reason": "heartbeat stopped",
                "heartbeat_age_seconds": age,
                "initramfs_host_key": observed_host_key,
            },
        )
        return True


# --------------------------------------------------------------------- reconcile


def _released_machine(tenant: Tenant) -> dict[str, Any]:
    """The machine a released row let go, as `release` recorded it."""
    value = tenant.detail.get("released") if isinstance(tenant.detail, dict) else None
    return value if isinstance(value, dict) else {}


def destroyed_repository_evidence(detail: Any) -> str:
    """What a destroyed row records about the old backup repository (ODL-1124).

    * `"empty"` — there is no snapshot to restore: destroy deleted a
      zero-snapshot repository (`empty_deleted`), the directory was already
      gone (`absent`), the tenant had no backup pair (`no_pair`), or `purge`
      has since deleted the repository (`detail.backup.purged`, or the BX11
      exit's `detail.backup.subaccount_deleted_at`).
    * `"snapshots"` — destroy recorded a kept repository with at least one
      snapshot, so a rebuild restores from it.
    * `"unknown"` — the row carries no fact either way: destroyed before this
      card (no `backup.repository`), a listing that failed (`unchecked` or
      `unreadable`), or a record that names no snapshot count. The caller
      must read the repository itself for this value, never guess.
    """
    backup = detail.get("backup") if isinstance(detail, dict) else None
    if not isinstance(backup, dict):
        return "unknown"
    if backup.get("purged") or backup.get("subaccount_deleted_at"):
        return "empty"
    repository = backup.get("repository")
    if not isinstance(repository, dict):
        return "unknown"
    state = repository.get("state")
    if state in ("empty_deleted", "absent", "no_pair"):
        return "empty"
    if state == "kept":
        snapshots = repository.get("snapshots")
        if isinstance(snapshots, int) and not isinstance(snapshots, bool) and snapshots > 0:
            return "snapshots"
    return "unknown"


def destroyed_previous_instance(tenant: Tenant) -> str:
    """The machine a destroyed tenant let go, the way `release` leaves it.

    `release` NULLs `tenant_state.server_id` and keeps the dead machine's id in
    `detail.released.server_id` (ODL-1122/ODL-1124). A row that never went
    through release (a reconcile-marked destroy or a legacy row) may still
    carry `server_id`, so that is the fallback; `detail.previous_instance` is
    the last resort for a row that already recorded the marker.
    """
    if tenant.state != "destroyed":
        return ""
    released = _released_machine(tenant)
    for value in (released.get("server_id"), tenant.server_id):
        if isinstance(value, str) and value:
            return value
    recorded = tenant.detail.get("previous_instance") if isinstance(tenant.detail, dict) else None
    return recorded if isinstance(recorded, str) and recorded else ""


def _match(tenant: Tenant, machines: Iterable[Machine]) -> Machine | None:
    """The provider row this tenant points at, by server id first, name second.

    A tenant before `provisioning` has no server id; only then is the hostname
    an identity. A destroyed tenant is matched so a machine that outlived its
    row is visible as a zombie, not silently ignored — including one the row
    released, whose id and hostname now live only in `detail.released` and whose
    provider name may already be the next tenant's slug.
    """
    if tenant.server_id:
        for machine in machines:
            if machine.server_id == tenant.server_id:
                return machine
        return None
    released = _released_machine(tenant) if tenant.state == "destroyed" else {}
    if released.get("server_id"):
        for machine in machines:
            if machine.server_id == released["server_id"]:
                return machine
    name = tenant.hostname or released.get("hostname") or tenant.slug
    if tenant.state in MACHINE_STATES or tenant.state == "destroyed":
        for machine in machines:
            if machine.hostname == name:
                return machine
    return None


def _machine_ids(
    tenants: Iterable[Tenant], machines: list[Machine]
) -> tuple[set[str], set[str]]:
    """The machines some row points at, and the subset a live row owns.

    `known` silences the unknown-machine finding for a destroyed row's zombie;
    `live` is what keeps that zombie silent once another, live tenant records
    the same machine — the handover is complete then, and the machine has an
    owner instead of a ghost.
    """
    known: set[str] = set()
    live: set[str] = set()
    for tenant in tenants:
        match = _match(tenant, machines)
        if match is None:
            continue
        known.add(match.server_id)
        if tenant.state != "destroyed":
            live.add(match.server_id)
    return known, live


def _expired_days(expires_at: int, now: int) -> int:
    return max(1, (now - expires_at + 86_399) // 86_400)


def reconcile(
    store: StateStore,
    provider: Provider,
    *,
    apply: bool = False,
    now: int | None = None,
    slug: str | None = None,
    pooled: Iterable[str] = (),
) -> ReconcileReport:
    """Compare the tenant rows to the provider's machine list.

    Read-only by default. `apply=True` repairs only what the database can
    truthfully say on its own: a machine the provider no longer lists marks the
    tenant destroyed, and an expired ready machine is suspended. An unknown
    machine has no owner in the database, so it is reported for a human; this
    function never terminates, creates or powers a machine.

    `pooled` is the recycle pool's `server_id` set (ADR-009 §6): a machine the
    pool holds has an owner even though no tenant row names it yet, so it is
    not an `unknown_vm` an operator is told to adopt or destroy.
    """
    held = {str(server_id) for server_id in pooled}
    moment = int(now if now is not None else time.time())
    machines = list(provider.list())
    all_tenants = store.tenants()
    known, live = _machine_ids(all_tenants, machines)
    scoped = [tenant for tenant in all_tenants if slug is None or tenant.slug == slug]

    drift: list[Drift] = []
    for tenant in scoped:
        match = _match(tenant, machines)
        if tenant.state == "destroyed":
            if (
                match is not None
                and match.state != "terminated"
                and match.server_id not in live
            ):
                released = _released_machine(tenant)
                detail: dict[str, Any] = {
                    "server_id": match.server_id,
                    "provider_state": match.state,
                    "raw_status": match.raw_status,
                }
                if released:
                    detail["released_at"] = released.get("at")
                    detail["released_hostname"] = released.get("hostname")
                drift.append(Drift("zombie_vm", tenant.slug, "manual", detail))
            continue
        if tenant.state not in MACHINE_STATES:
            continue
        if match is None or match.state == "terminated":
            drift.append(
                Drift(
                    "missing_vm",
                    tenant.slug,
                    "destroy",
                    {
                        "server_id": tenant.server_id,
                        "hostname": tenant.hostname or tenant.slug,
                        "tenant_state": tenant.state,
                        "provider_state": match.state if match is not None else None,
                        # The way back keeps the slug (ADR-007): --apply marks
                        # the row destroyed, and provision reopens it before it
                        # orders, so the URL and the repository do not move.
                        "rebuild": (
                            f"provision {tenant.slug}: same slug, "
                            "destroyed -> claimed (reopen)"
                        ),
                    },
                )
            )
            continue
        provider_expired = _truthy(match.detail.get("expired"))
        expired = provider_expired or (
            match.expires_at is not None and match.expires_at <= moment
        )
        if expired and tenant.state != "suspended":
            fix = "suspend" if tenant.state in ("ready", "waiting_for_owner") else "manual"
            drift.append(
                Drift(
                    "expired_vm",
                    tenant.slug,
                    fix,
                    {
                        "server_id": match.server_id,
                        "expires_at": match.expires_at,
                        "expired_days": (
                            _expired_days(match.expires_at, moment)
                            if match.expires_at is not None
                            else 0
                        ),
                        "provider_expired": provider_expired,
                        "tenant_state": tenant.state,
                        "provider_state": match.state,
                    },
                )
            )

    for machine in machines:
        if machine.server_id in known or machine.server_id in held:
            continue
        if machine.state == "terminated":
            continue
        if slug is not None and machine.hostname != slug:
            continue
        detail: dict[str, Any] = {
            "server_id": machine.server_id,
            "hostname": machine.hostname,
            "provider_state": machine.state,
            "expires_at": machine.expires_at,
            "raw_status": machine.raw_status,
        }
        try:
            owner = store.get(machine.hostname)
        except UnknownTenant:
            owner = None
        if owner is not None:
            detail["tenant_state"] = owner.state
        drift.append(
            Drift("unknown_vm", machine.hostname or machine.server_id, "manual", detail)
        )

    fixed: list[str] = []
    if apply:
        for finding in drift:
            if finding.fix == "destroy":
                store.destroy(
                    finding.slug, reason="reconcile: the provider lists no machine"
                )
                fixed.append(finding.slug)
            elif finding.fix == "suspend":
                store.suspend(
                    finding.slug, reason="reconcile: the machine is expired at the provider"
                )
                fixed.append(finding.slug)

    return ReconcileReport(
        tenants=len(scoped),
        machines=len(machines),
        drift=tuple(drift),
        fixed=tuple(fixed),
        applied=bool(apply),
    )
