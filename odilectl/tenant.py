"""`tenant` — operator-owned tenants: `odilectl tenant adopt`.

ODL-1112. `tenant_state.role` defaults to `account`; `adopt` is the one writer
that moves a tenant to `role = 'demo'`, which makes it Odile's own tenant (the
public demo at https://demo.odile.fyi) and not a person's. Every reader
branches on `role != 'account'`, never on `== 'demo'`: the column is an open
enum whose only non-account value written today is `demo`.

Adopting retires the prior account in one transaction — one `admin_log` line
naming the account's address, then `DELETE FROM accounts` — and never calls
`destroy`: the machine, its DNS record, its NEAR key and its `machine_pool`
row are left exactly as they are, `tenant_state.state` does not move (the
demo's spine stays `first_visit`), and no `tenant_state_events` row is written
because the state did not move. The web `tenants` row's `email` becomes the
operator's `@odile.fyi` owner address.

Refusals exit 4 and write nothing: the tenant row must exist, must not be
`destroyed`, the account for the slug (when one exists) must name the same
machine, the owner must be an unused `@odile.fyi` address, and the account
must carry no `email_changes` row (its foreign key has NO ACTION, so the
account delete would otherwise fail as a bare SQLite error). A second `--apply`
finds no account and the same role/owner and prints `same`, writing nothing.
"""

from __future__ import annotations

import sqlite3
import sys
from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import Context, Report, applied, plan
from .errors import ProviderError, UsageError
from .state import DEFAULT_STATE_DB, StateStore

NAME = "tenant"
HELP = ("Operator-owned (demo) tenants: `adopt <slug> --role demo --owner <address> "
        "--reason TEXT` retires the prior account and marks the tenant.")
EXAMPLE = ("odilectl tenant adopt odl-7f3a2c --role demo --owner ops@odile.fyi "
           "--reason 'public demo' --apply")

VERBS = ("adopt",)
ROLE_DEMO = "demo"
OWNER_DOMAIN = "@odile.fyi"

# The app module carries the configured admin reader (`admin_email`) and the
# admin-log writer (`log_admin`), so the CLI reads the same file and the same
# env variable the console does instead of keeping a second copy.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TenantRefused(ProviderError):
    """A refused adopt: exit 4, nothing written (the card's contract)."""


def add_arguments(parser: ArgumentParser) -> None:
    parser.add_argument(
        "verb",
        choices=VERBS,
        help="adopt — retire the prior account and make the tenant operator-owned",
    )
    parser.add_argument("slug", help="the tenant's slug")
    parser.add_argument(
        "--role",
        required=True,
        metavar="ROLE",
        help="the operator role to write; only `demo` is accepted",
    )
    parser.add_argument(
        "--owner",
        required=True,
        metavar="ADDRESS",
        help="the operator's @odile.fyi address (tenant and account must not use it)",
    )
    parser.add_argument(
        "--reason",
        required=True,
        metavar="TEXT",
        help="why the tenant is Odile's; recorded in the admin_log line",
    )
    parser.add_argument(
        "--actor",
        metavar="ADDRESS",
        help="the admin_log actor (default: ODILE_ADMIN_EMAIL or the admin-email file)",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help="tenant state database (default: the config's state_db)",
    )


def _state_path(ctx: Context, args) -> Path:
    explicit = getattr(args, "db", None)
    if explicit:
        return Path(explicit).expanduser()
    return ctx.config.path_value("state_db", DEFAULT_STATE_DB) or Path(DEFAULT_STATE_DB)


def _app_module():
    import app  # local import: keeps `--help` free of app.py's module-level reads

    return app


def _configured_admin() -> str | None:
    """The configured admin address, read as `app.py`'s `admin_email()` does."""
    try:
        return _app_module().admin_email()
    except Exception:
        return None


def _tables(con: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _read_only(path: Path) -> sqlite3.Connection | None:
    """A read-only connection for the dry run; None when the file is absent."""
    if not path.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return None
    con.row_factory = sqlite3.Row
    return con


def _valid_owner(raw: str) -> str:
    candidate = _app_module().valid_email(raw)
    if (
        not candidate
        or not candidate.endswith(OWNER_DOMAIN)
        or candidate == OWNER_DOMAIN
    ):
        raise TenantRefused(
            f"tenant adopt: --owner must be an {OWNER_DOMAIN} address, not {raw!r}"
        )
    return candidate


def _inspect(
    con: sqlite3.Connection, slug: str, role: str, owner: str, *, reason: str
) -> dict[str, Any]:
    """Read the rows the adopt decides on; raise a named refusal when refused."""
    if role != ROLE_DEMO:
        raise TenantRefused(
            f"tenant adopt: --role must be {ROLE_DEMO!r}, not {role!r}"
        )
    if not reason.strip():
        raise TenantRefused("tenant adopt: --reason TEXT is required")
    tables = _tables(con)
    if "tenant_state" not in tables:
        raise TenantRefused(f"tenant adopt: no tenant row named {slug!r}")
    tenant = con.execute(
        "SELECT * FROM tenant_state WHERE slug = ?", (slug,)
    ).fetchone()
    if tenant is None:
        raise TenantRefused(f"tenant adopt: no tenant row named {slug!r}")
    if tenant["state"] == "destroyed":
        raise TenantRefused(
            f"tenant adopt: {slug} is destroyed; a destroyed tenant cannot be adopted "
            "(provision it under the same slug first, or adopt another one)"
        )
    tenant_role = tenant["role"] if "role" in tenant.keys() else "account"
    server_id = tenant["server_id"]

    web_row = None
    if "tenants" in tables:
        web_row = con.execute(
            "SELECT * FROM tenants WHERE slug = ?", (slug,)
        ).fetchone()
        if web_row is None:
            raise TenantRefused(f"tenant adopt: no tenants row named {slug!r}")

    account = None
    if "accounts" in tables:
        account = con.execute(
            "SELECT * FROM accounts WHERE slug = ?", (slug,)
        ).fetchone()
    if account is not None:
        if (account["server_id"] or None) != (server_id or None):
            raise TenantRefused(
                f"tenant adopt: the account for {slug} names machine "
                f"{account['server_id']!r}, not the tenant's {server_id!r}; that "
                "account is not this tenant's owner (a separate repair)"
            )
        if "email_changes" in tables:
            pending = con.execute(
                "SELECT COUNT(*) FROM email_changes WHERE account_id = ?",
                (int(account["id"]),),
            ).fetchone()[0]
            if pending:
                raise TenantRefused(
                    f"tenant adopt: account {int(account['id'])} has an email_changes "
                    "row and deleting it would break that foreign key; resolve the "
                    "email change first"
                )

    if "tenants" in tables:
        clash = con.execute(
            "SELECT slug FROM tenants WHERE email = ? AND slug != ?", (owner, slug)
        ).fetchone()
        if clash is not None:
            raise TenantRefused(
                f"tenant adopt: --owner {owner} already names tenant {clash['slug']!r}"
            )
    if "accounts" in tables:
        clash = con.execute(
            "SELECT slug FROM accounts WHERE email = ? AND slug != ?", (owner, slug)
        ).fetchone()
        if clash is not None:
            raise TenantRefused(
                f"tenant adopt: --owner {owner} already names the account for "
                f"{clash['slug']!r}"
            )

    same = (
        tenant_role == role
        and account is None
        and (web_row is None or web_row["email"] == owner)
    )
    return {
        "tenant": tenant,
        "tenant_role": tenant_role,
        "server_id": server_id,
        "web_row": web_row,
        "account": account,
        "has_tenants": "tenants" in tables,
        "has_admin_log": "admin_log" in tables,
        "same": same,
    }


def _actor(args) -> str | None:
    chosen = (getattr(args, "actor", None) or "").strip()
    return chosen or _configured_admin()


def _adopt(ctx: Context, args) -> Report:
    slug = (args.slug or "").strip()
    if not slug:
        raise UsageError("tenant adopt: a tenant slug is required")
    role = (args.role or "").strip()
    if role != ROLE_DEMO:
        raise TenantRefused(
            f"tenant adopt: --role must be {ROLE_DEMO!r}, not {role!r}"
        )
    owner = _valid_owner(args.owner or "")
    reason = (args.reason or "").strip()
    if not reason:
        raise TenantRefused("tenant adopt: --reason TEXT is required")

    path = _state_path(ctx, args)
    dry_copy = _read_only(path)
    if dry_copy is not None:
        try:
            if not ctx.mutate:
                info = _inspect(dry_copy, slug, role, owner, reason=reason)
                actor = _actor(args)
                if info["account"] is not None and not actor:
                    raise TenantRefused(
                        "tenant adopt: no --actor and no configured admin address "
                        "(ODILE_ADMIN_EMAIL or the admin-email file); the admin_log "
                        "line needs one"
                    )
                return _plan(ctx, args, slug, role, owner, reason, info)
        finally:
            dry_copy.close()
    if not ctx.mutate:
        raise TenantRefused(f"tenant adopt: no tenant row named {slug!r}")

    store = StateStore.open(path)
    con = store.connection
    try:
        try:
            con.execute("BEGIN IMMEDIATE")
            info = _inspect(con, slug, role, owner, reason=reason)
            actor = _actor(args)
            if info["account"] is not None and not actor:
                raise TenantRefused(
                    "tenant adopt: no --actor and no configured admin address "
                    "(ODILE_ADMIN_EMAIL or the admin-email file); the admin_log "
                    "line needs one"
                )
            if info["same"]:
                con.commit()
                return applied(
                    NAME, ctx,
                    [
                        f"  slug:      {slug}",
                        f"  role:      {role} (already)",
                        f"  owner:     {owner} (already)",
                        "  retired:   none (no account row)",
                        f"  machine:   {info['server_id'] or '-'} (unchanged)",
                    ],
                    head=f"tenant: same ({slug})",
                    slug=slug, role=role, owner=owner,
                    retired_account=None, machine=info["server_id"],
                    result="same", changed=False,
                )

            account = info["account"]
            retired = account["email"] if account is not None else None
            if account is not None:
                if not info["has_admin_log"]:
                    raise TenantRefused(
                        "tenant adopt: the account cannot be retired because this "
                        "database has no admin_log table to record it"
                    )
                app = _app_module()
                app.log_admin(
                    con, actor, "adopt", account_id=int(account["id"]),
                    previous_email=retired,
                    detail={
                        "slug": slug,
                        "role": role,
                        "owner": owner,
                        "reason": reason,
                        "machine": info["server_id"],
                    },
                )
                con.execute(
                    "DELETE FROM accounts WHERE id = ?", (int(account["id"]),)
                )
            if info["has_tenants"]:
                con.execute(
                    "UPDATE tenants SET email = ? WHERE slug = ?", (owner, slug)
                )
            stamp = datetime.fromtimestamp(
                store.now(), timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            con.execute(
                "UPDATE tenant_state SET role = ?, updated_at = ? WHERE slug = ?",
                (role, stamp, slug),
            )
            con.commit()
        except Exception:
            con.rollback()
            raise
    finally:
        store.close()

    return applied(
        NAME, ctx,
        [
            f"  slug:      {slug}",
            f"  role:      {info['tenant_role']} -> {role}",
            f"  owner:     {retired or 'none'} -> {owner}",
            f"  retired:   {retired or 'none (no account row)'}",
            f"  machine:   {info['server_id'] or '-'} (unchanged)",
            f"  reason:    {reason}",
        ],
        head=f"tenant: adopted {slug} (role={role})",
        slug=slug, role=role, owner=owner, retired_account=retired,
        machine=info["server_id"], reason=reason, actor=actor,
        result="adopted", changed=True,
    )


def _plan(ctx: Context, args, slug: str, role: str, owner: str, reason: str,
          info: dict[str, Any]) -> Report:
    account = info["account"]
    retired = account["email"] if account is not None else None
    actor = _actor(args)
    result = "same" if info["same"] else "adopt"
    action = {
        "action": "tenant.adopt",
        "slug": slug,
        "role": role,
        "owner": owner,
        "retired_account": retired,
        "machine": info["server_id"],
        "result": result,
    }
    notes = [
        "one transaction: admin_log line (when an account exists), DELETE accounts, "
        "UPDATE tenants.email, UPDATE tenant_state.role",
        "no provider call, no DNS, no machine_pool, no tenant_keys/NEAR, no "
        "seed_tokens/backup pair; tenant_state.state and its machine columns are "
        "unchanged and no tenant_state_events row is written",
    ]
    return plan(
        NAME, ctx, [action], notes,
        slug=slug, role=role, owner=owner, retired_account=retired,
        machine=info["server_id"], actor=actor, result=result,
    )


def run(ctx: Context, args) -> Report:
    verb = getattr(args, "verb", None)
    if verb != "adopt":
        raise UsageError(f"tenant: unknown verb {verb!r}")
    return _adopt(ctx, args)
