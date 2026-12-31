"""`offboard` — the whole of leaving: the bundle, the grant, DNS, the machine, the backup.

`odilectl destroy <slug>` is the offboard path. One run, in order, and each
step is a line in the plan before the first one happens. The machine is **not
terminated**: it is a prepaid box (31 days by default since 2026-12-02, per the
term policy under `docs/ops/`), so the delete releases it (the handover step
`odilectl release` runs) and records it in `machine_pool` for the next
provision to adopt. `--backup-choice keep30` keeps the encrypted
backup 30 days; the daily `odile-purge.timer` deletes it on the day.

1. `export.verify` — the bundle the user downloaded: its SHA-256, its size and
   the members the card names (home, memory, skills and the session store). HQ
   never reads the tenant's files: the tar is written on the machine by the
   user's own `odile-export` and downloaded to the user; this step checks the
   copy the operator holds.
2. `support.check` — the tenant's own `/verify` page, over HTTPS. A live grant
   refuses the destroy unless `--force`: `odile-support revoke` on the guest is
   the user's closure, and destroying under a live grant leaves nothing to
   revoke.
3. `dns.delete` — the A record for `<slug>.<zone>`, through the same client the
   provision path uses. Absent is success.
4. `key.revoke` — the tenant's NEAR AI key (ODL-242): the id is resolved from
   the provider's key list by the label and the first characters HQ holds, and
   deleted; the waiting raw key is removed from the seed handoff.
5. `state.destroy` — the tenant row moves to `destroyed` with one event that
   carries the bundle's facts, the grant report, the DNS record and the backup's
   choice: `keep30` records `purge_after = now + 30 days`.
6. `machine.release` — the existing handover step (`odilectl release`): the
   machine columns are cleared from the tenant row and the web row, the machine
   stays running at the provider, and `detail.released` keeps its id. The
   provider is never called to terminate.
7. `pool.record` — one row in `machine_pool` (`server_id`, `ipv4`, `hostname`,
   `released_at`, `state` `available`, `detail`) so the next provision can adopt
   the machine before ordering. If adoption overruns, this table and the
   release stay and adoption is a runbook step; the machine is not terminated
   either way.
8. `backup.repository` — ODL-1124: when the tenant's repository holds **no
   snapshot**, the old-keyed directory is deleted before the row moves, so the
   next registration under the same slug is a fresh install whose own key
   initialises the repository. A repository with a snapshot is kept untouched
   and a rebuild restores from it.
9. `backup.retain` — the encrypted repository's own retention date (`keep_until`,
   30 days) and the choice; the daily `odile-purge.timer` runs
   `odilectl purge --due`, which deletes every snapshot with the tenant's
   read-write key on the day the row's `purge_after` passes and records
   `subaccount_deleted_at`.

A second run converges: an absent record, an already-released row and a
`destroyed` row are each reported as already done. `--skip-export` is for a
tenant that never held data (a scratch machine) or one whose survey recorded a
backup (`--copy-is-backup` makes the plan say so); every other destroy needs
the bundle.

The guest's `odile-export` is `EXPORT_PROGRAM` below, printed byte-for-byte by
`odilectl export <slug> --script` and embedded in the signed installer by
`installer/embed_export.py`, which places it at `/usr/local/bin/odile-export`.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import dns as dns_module
from . import keys as keys_module
from . import pool as pool_module
from . import purge as purge_module
from .core import Context, Report, applied, plan
from .errors import OdileError, ProviderError, UsageError
from .health import HeartbeatStore
from .providers.base import Machine
from .state import DEFAULT_STATE_DB, StateStore, UnknownTenant
from .status import backup_report

RETENTION_DAYS = 30
# The one choice a delete offers (ODL-982): the encrypted backup is kept 30
# days and the daily timer deletes it on the day. A6's `purge` and `keep7`
# choices are retired; `purge` remains the timer's own verb.
PURGE_DELAY_DAYS = 30
BACKUP_CHOICES = ("keep30",)
# The four things the card names, plus the home's own agent instructions. A
# bundle missing any of them is not the tenant's data.
REQUIRED_MEMBERS = (
    "AGENTS.md",
    ".hermes",
    ".hermes/memories",
    ".hermes/skills",
    ".hermes/state.db",
)

VERIFY_TIMEOUT = 8.0
LISTING_LINES = 40

# The recycle pool (ODL-982): one row per machine a delete released instead of
# terminating. The table lives in the same state database as `tenant_state`
# (created idempotently here, because `odilectl/state.py` is outside this
# card's touches); the next provision adopts `state = 'available'` before it
# orders. The no-go drop in the card is the provision-side adoption, not the
# table: the delete path always records the machine.
# The recycle pool's schema lives in `odilectl/pool.py` (ADR-009 §4.2); this
# name stays a re-export so `tests/test_offboard.py` and every caller that
# spells `offboard.POOL_SCHEMA` keep reading the one table. `record_pool` and
# `pool_row` delegate there too; the delete path is one writer among the pool's
# own (draw, reap, bind).
POOL_SCHEMA = pool_module.POOL_SCHEMA

# The test seams, module globals for the same reason `reconcile.py` has one:
# the CLI builds a real client from the config, and a test substitutes a
# recorded transport without a flag on the command.
DNS_TRANSPORT: Callable[[str, str, dict, bytes | None], tuple[int, bytes]] | None = None
VERIFY_FETCH: Callable[[str], bytes] | None = None
CLOCK: Callable[[], float] = time.time
SLEEP: Callable[[float], None] = time.sleep

# The guest program. `odilectl export <slug> --script` prints it unchanged.
EXPORT_PROGRAM = r"""#!/bin/sh
# odile-export — the tenant's own copy of its home, memory, skills and sessions.
#
# ODL-218. Run it in the Webapp's Terminal pane as the tenant user; it writes
# one gzipped tar in the home and prints its path, size and SHA-256. Download
# that file from the Files pane. Nothing at Odile reads it.
#
# The bundle is the home's *data*: the agent's instructions, memory, skills,
# sessions and configuration (.hermes), and the user's own files (documents,
# workspace, AGENTS.md). The runtime is excluded because a rebuilt guest
# reinstalls it and it does not fit on the guest's own disk: the Hermes
# checkout, the node tools, the installed bundles, caches and logs. Any other
# name in the home can be added: `odile-export <name> <dir> ...`.
#
# The session store and the task board are copied with SQLite's own backup API,
# so each is consistent while the agent is running; their -wal/-shm files are
# never copied raw. The bundle carries every secret in the data (.env, /etc/odile/key.env) because it is the user's.
set -eu
name=${1:-$(hostname)}
[ $# -gt 0 ] && shift
home=${HOME:-/home/tenant}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="${home}/odile-export-${name}-${stamp}.tar.gz"
members=""
for candidate in AGENTS.md documents workspace .hermes "$@"; do
    if [ -e "${home}/${candidate}" ]; then
        members="${members} ${candidate}"
    fi
done
if [ -z "${members}" ]; then
    echo "odile-export: nothing to export in ${home}" >&2
    exit 1
fi
# Outside the home: TMPDIR on a tenant is ${HOME}/.hermes/cache/scratch, and a
# stage there would make `tar .hermes` copy a directory into itself.
stage=$(mktemp -d /var/tmp/odile-export.XXXXXX)
staging_archive="${stage}.tar"
trap 'rm -rf "${stage}" "${staging_archive}"' EXIT INT TERM
# The member list is a list on purpose: unquoted so tar splits it. The first
# tar writes a file, not a pipe: `tar | tar` reports the extractor's status, so
# a tar that read a file twice (exit 2) would still print "wrote".
# shellcheck disable=SC2086
tar -C "${home}" -cf "${staging_archive}" \
    --exclude='.cache' --exclude='.npm' --exclude='node_modules' \
    --exclude='.hermes/cache' --exclude='.hermes/logs' \
    --exclude='.hermes/tools' --exclude='.hermes/installs' \
    --exclude='.hermes/hermes-agent' --exclude='.hermes/runtime' \
    --exclude='.hermes/audio_cache' --exclude='.hermes/image_cache' \
    --exclude='.hermes/models_dev_cache.json' \
    --exclude='.hermes/state.db' --exclude='.hermes/state.db-wal' \
    --exclude='.hermes/state.db-shm' --exclude='.hermes/kanban.db' \
    --exclude='.hermes/kanban.db-wal' --exclude='.hermes/kanban.db-shm' \
    --exclude='*.lock' --exclude='*.sock' \
    ${members}
tar -C "${stage}" -xf "${staging_archive}"
rm -f "${staging_archive}"
# Each live SQLite store is copied by SQLite's own backup API, never raw: a
# checkpoint between two raw copies leaves a stale database beside its WAL.
/usr/bin/python3 - "${stage}" "${home}/.hermes/state.db" .hermes/state.db \
    "${home}/.hermes/kanban.db" .hermes/kanban.db <<'PYDB'
import os
import sqlite3
import sys

stage = sys.argv[1]
pairs = sys.argv[2:]
for index in range(0, len(pairs), 2):
    source_path, relative = pairs[index], pairs[index + 1]
    if not os.path.exists(source_path):
        continue
    target_path = os.path.join(stage, relative)
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    source = sqlite3.connect("file:%s?mode=ro" % source_path, uri=True)
    target = sqlite3.connect(target_path + ".copy")
    with target:
        source.backup(target)
    target.close()
    source.close()
    os.replace(target_path + ".copy", target_path)
PYDB
tar --create --gzip --file "${out}" -C "${stage}" .
chmod 0644 "${out}"
printf 'wrote %s\n' "${out}"
printf 'bytes %s\n' "$(wc -c < "${out}")"
printf 'sha256 %s\n' "$(sha256sum "${out}" | cut -d' ' -f1)"
printf 'members %s\n' "${members# }"
"""
# ------------------------------------------------------------------- the bundle


@dataclass(frozen=True)
class Bundle:
    """What one downloaded bundle is: its bytes, its hash and its members."""

    path: Path
    bytes: int
    sha256: str
    entries: int
    top: tuple[str, ...]
    missing: tuple[str, ...]
    listing: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not self.missing

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.path.name,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "entries": self.entries,
            "top": list(self.top),
            "missing": list(self.missing),
        }


def _digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def inspect_bundle(path: Path) -> Bundle:
    """Read a bundle once: hash it, count it, and check the members.

    A file that is not a gzipped tar is a usage error, not a provider error:
    the operator passed the wrong file.
    """
    path = Path(path).expanduser()
    if not path.exists():
        raise UsageError(f"no bundle at {path}")
    if not path.is_file():
        raise UsageError(f"{path} is not a regular file")
    sha256, size = _digest(path)
    entries = 0
    top: set[str] = set()
    seen: set[str] = set()
    listing: list[str] = []
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                name = member.name[2:] if member.name.startswith("./") else member.name
                if not name or name == "." or name == "./":
                    continue
                entries += 1
                first = name.split("/", 1)[0]
                top.add(first)
                clean = name.rstrip("/")
                for required in REQUIRED_MEMBERS:
                    if clean == required or clean.startswith(required + "/"):
                        seen.add(required)
                if len(listing) < LISTING_LINES:
                    listing.append(("-" if member.isdir() else "f") + " " + clean)
    except (tarfile.TarError, OSError) as error:
        raise UsageError(f"{path} is not a gzipped tar: {error}") from None
    missing = tuple(name for name in REQUIRED_MEMBERS if name not in seen)
    return Bundle(
        path=path,
        bytes=size,
        sha256=sha256,
        entries=entries,
        top=tuple(sorted(top)),
        missing=missing,
        listing=tuple(listing),
    )


def bundle_lines(bundle: "Bundle", *, listing: bool = False) -> list[str]:
    """The human facts of one bundle; `listing` adds its first entries."""
    lines = [
        f"  bundle:    {bundle.path}",
        f"  size:      {bundle.bytes} bytes in {bundle.entries} entries",
        f"  sha256:    {bundle.sha256}",
        f"  top:       {', '.join(bundle.top) or '-'}",
    ]
    if bundle.missing:
        lines.append(f"  missing:   {', '.join(bundle.missing)}")
    else:
        lines.append("  members:   home, memory, skills and the session store are present")
    if listing and bundle.listing:
        lines.append(f"  listing:   the first {len(bundle.listing)} entries")
        lines.extend(f"    {entry}" for entry in bundle.listing)
    return lines


# -------------------------------------------------------------------- the grant


_GRANT_LINE = re.compile(r"operator key\s+(PASS|FAIL)\s+(.+)", re.IGNORECASE)


def probe_grant(url: str, *, fetch: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """Read the tenant's own `/verify` page; never a shell on the machine.

    `none` is the default state; `live` means the report says an operator key
    is in `authorized_keys`; `unknown` is a machine that did not answer (an
    initramfs, a scratch box, a dead DNS name). `unknown` never blocks: the
    guest is the only place a grant lives, and it is about to be destroyed.
    """
    reader = fetch or VERIFY_FETCH or _http_get
    report: dict[str, Any] = {"status": "unknown", "source": url, "line": None, "error": None}
    try:
        body = reader(url)
    except (urllib.error.URLError, OSError, ValueError) as error:
        report["error"] = str(error)
        return report
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    match = _GRANT_LINE.search(text)
    if not match:
        report["error"] = "the page carried no operator-key row"
        return report
    verdict, detail = match.group(1).upper(), " ".join(match.group(2).split())
    report["line"] = f"operator key {verdict} {detail}"
    report["status"] = "live" if verdict == "FAIL" else "none"
    return report


def _http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=VERIFY_TIMEOUT) as response:
        return response.read()


# ------------------------------------------------------------------- the backup


def backup_facts(
    ctx: Context, slug: str, heartbeat_db: Path, *, recorded: str | None = None
) -> dict[str, Any]:
    """The last heartbeat's backup fields, and the date the copy is deleted.

    A second destroy must not push the deletion date forward: a row that
    already recorded `keep_until` keeps it.
    """
    try:
        beats = HeartbeatStore.open(heartbeat_db)
    except Exception:  # a missing or unreadable store is not a destroy blocker
        beats = None
    try:
        beat = beats.latest(slug) if beats is not None else None
        report = backup_report(beat)
    finally:
        if beats is not None:
            beats.close()
    now = int(CLOCK())
    keep_until = now + RETENTION_DAYS * 86400
    if recorded:
        try:
            keep_until = int(
                datetime.strptime(recorded, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=timezone.utc)
                .timestamp()
            )
        except ValueError:
            keep_until = now + RETENTION_DAYS * 86400
    return {
        "status": report["status"],
        "repo": report.get("repo"),
        "snapshot": report.get("snapshot"),
        "last_backup_at": report.get("last_backup_at"),
        "repo_bytes": report.get("repo_bytes"),
        "days": RETENTION_DAYS,
        "keep_until": _iso(keep_until),
        "keep_until_epoch": keep_until,
        "due": now >= keep_until,
    }


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ the survey


@dataclass
class Survey:
    """Everything the plan is built from, gathered before the first write."""

    slug: str
    machine: Machine | None
    tenant: Any | None
    record: Any | None
    record_name: str | None
    zone: str
    grant: dict[str, Any]
    bundle: Bundle | None
    backup: dict[str, Any]
    skip_export: bool
    choice: str = "keep30"
    copy_is_backup: bool = False
    key_record: Any | None = None
    key_account: Any | None = None
    repository: dict[str, Any] | None = None


def _state_path(ctx: Context, args) -> Path:
    explicit = getattr(args, "db", None)
    if explicit:
        return Path(explicit).expanduser()
    return ctx.config.path_value("state_db", DEFAULT_STATE_DB) or Path(DEFAULT_STATE_DB)


def _tenant_role(ctx: Context, args) -> str | None:
    """The tenant's `role`, read-only, before any provider or DNS call.

    ODL-1112: an operator-owned tenant (`role != 'account'`) is never destroyed
    by accident. The read is a read-only connection so a refusal writes nothing
    — not even the additive schema migration `StateStore.open` would commit.
    None means no tenant row (or no state database yet): nothing to refuse.
    """
    path = _state_path(ctx, args)
    if not path.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return None
    try:
        if con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tenant_state'"
        ).fetchone() is None:
            return None
        columns = {row[1] for row in con.execute("PRAGMA table_info(tenant_state)")}
        if "role" not in columns:
            row = con.execute(
                "SELECT state FROM tenant_state WHERE slug = ?", (args.slug,)
            ).fetchone()
            return "account" if row is not None else None
        row = con.execute(
            "SELECT role FROM tenant_state WHERE slug = ?", (args.slug,)
        ).fetchone()
        if row is None:
            return None
        return row[0] or "account"
    except sqlite3.Error:
        return None
    finally:
        con.close()


def _dns_client(ctx: Context):
    zone = dns_module.validate_zone(ctx.config.get("dns_zone") or dns_module.DEFAULT_ZONE)
    transport = DNS_TRANSPORT
    if transport is None:
        token = dns_module.load_token(ctx, _NoFlags())
    else:
        token = ctx.config.get("dns_token") or "test-token"
    return dns_module.CloudflareDNS(
        token, zone, zone_id=ctx.config.get("dns_zone_id"), transport=transport
    )


class _NoFlags:
    """The DNS token loader reads `--token-file`; the destroy command has none."""

    token_file = None


def inspect_repository(ctx: Context, slug: str) -> dict[str, Any]:
    """What the tenant's repository holds, read with the stored read-write key.

    ODL-1124: destroy needs to know whether the old repository has anything to
    restore before it decides whether the next same-slug registration is a
    rebuild or a fresh install. The repository password is the user's and is
    not needed: the pair's read-write SFTP key lists `snapshots/` directly.
    Any failure is reported, never guessed — the caller keeps the repository
    and the rebuild marker when the fact cannot be read.
    """
    store_path = purge_module.store_of_record(ctx, slug)
    if not store_path.is_file():
        return {"state": "no_pair", "snapshots": None, "will_delete": False,
                "repo": None, "store": str(store_path)}
    try:
        pair = purge_module.load_pair(store_path, slug)
    except UsageError as error:
        return {"state": "unreadable", "snapshots": None, "will_delete": False,
                "repo": None, "error": str(error)[:300]}
    repo = pair.repo_url
    try:
        with tempfile.TemporaryDirectory(prefix="odile-offboard-repo-") as directory:
            transport = purge_module.transport_for(repo, pair, Path(directory))
            relative = transport.path.strip("/")
            top = purge_module.sftp_list(transport, relative)
            snapshots = purge_module.sftp_list(transport, f"{relative}/snapshots")
        if snapshots:
            state = "kept"
        elif top:
            state = "empty"
        else:
            state = "absent"
        return {
            "state": state,
            "snapshots": len(snapshots),
            "will_delete": state == "empty",
            "repo": repo,
        }
    except (OdileError, OSError, UsageError) as error:
        return {"state": "unchecked", "snapshots": None, "will_delete": False,
                "repo": repo, "error": str(error)[:300]}


def _sftp_remove_tree(transport) -> dict[str, int]:
    """Delete one restic repository directory through its read-write SFTP key.

    The layout is restic's own (`config`, `keys/`, `snapshots/`, `index/`,
    `locks/`, `data/<2 hex>/<file>`); `data/` is laid out in 256 empty
    directories even before the first snapshot, so one batched session removes
    files by pattern and `rmdir`s the known-empty directories from one listing
    instead of opening an SFTP session per data directory. The root `rmdir`
    proves the directory is gone so the next `backup.py init` starts clean
    rather than meeting an old-keyed `config`.
    """
    repo = transport.path.strip("/")
    top = purge_module.sftp_list(transport, repo)
    commands: list[str] = []
    files = 0
    data_dirs: list[str] = []
    for name in top:
        if name in ("keys", "snapshots", "index", "locks"):
            folder = f"{repo}/{name}"
            for child in purge_module.sftp_list(transport, folder):
                commands.append(f"-rm {folder}/{child}")
                files += 1
            commands.append(f"-rmdir {folder}")
        elif name == "data":
            folder = f"{repo}/data"
            data_dirs = purge_module.sftp_list(transport, folder)
            commands.append(f"-rm {folder}/*/*")
            commands += [f"-rmdir {folder}/{child}" for child in data_dirs]
            commands.append(f"-rmdir {folder}")
        else:
            commands.append(f"-rm {repo}/{name}")
            files += 1
    commands.append(f"-rmdir {repo}")
    purge_module._sftp_run(transport, commands)
    parent, _, leaf = repo.rpartition("/")
    if parent and leaf in purge_module.sftp_list(transport, parent):
        raise OdileError(f"the repository directory {repo} is still there after the delete")
    return {"files": files, "entries": len(top), "data_dirs": len(data_dirs)}


def delete_empty_repository(
    ctx: Context, slug: str, plan: dict[str, Any]
) -> dict[str, Any]:
    """Delete a repository the survey proved has no snapshot (ODL-1124)."""
    repo = str(plan.get("repo") or "")
    try:
        pair = purge_module.load_pair(purge_module.store_of_record(ctx, slug), slug)
        with tempfile.TemporaryDirectory(prefix="odile-offboard-repo-") as directory:
            transport = purge_module.transport_for(pair.repo_url, pair, Path(directory))
            removed = _sftp_remove_tree(transport)
    except (OdileError, OSError, UsageError, ProviderError) as error:
        raise ProviderError(
            f"destroy: the empty repository {repo or slug} was not deleted: {error}"
        ) from None
    return {
        **plan,
        "state": "empty_deleted",
        "snapshots": 0,
        "will_delete": False,
        "deleted_files": removed["files"],
        "deleted_at": _iso(int(CLOCK())),
    }


def _repository_line(repository: dict[str, Any]) -> str:
    state = repository.get("state")
    repo = repository.get("repo") or "-"
    if state == "empty_deleted":
        return (
            f"  repository: deleted {repo} (0 snapshots, {repository.get('deleted_files', 0)} "
            "file(s); the next registration initialises a fresh one)"
        )
    if state == "kept":
        return (
            f"  repository: kept {repo} ({repository.get('snapshots')} snapshot(s); "
            "a rebuild restores from it)"
        )
    if state == "absent":
        return f"  repository: none at {repo} (already absent)"
    if state == "no_pair":
        return "  repository: not inspected (no backup pair recorded)"
    if state == "empty":
        return f"  repository: {repo} has 0 snapshots; destroy deletes it"
    return f"  repository: not inspected ({repository.get('error') or state})"


def _survey(ctx: Context, args, bundle: Bundle | None) -> Survey:
    slug = args.slug
    skip_export = bool(getattr(args, "skip_export", False))
    copy_is_backup = bool(getattr(args, "copy_is_backup", False))
    choice = getattr(args, "backup_choice", None) or "keep30"
    if choice not in BACKUP_CHOICES:
        raise UsageError(
            f"destroy: --backup-choice must be one of {', '.join(BACKUP_CHOICES)}, "
            f"not {choice!r}"
        )

    zone = dns_module.validate_zone(ctx.config.get("dns_zone") or dns_module.DEFAULT_ZONE)
    # The record hangs under the tenant's own name (`tenant_domain`), not the
    # apex zone the token talks to: the same rule `odilectl dns` follows.
    domain = dns_module.tenant_zone(ctx.config)
    try:
        name = dns_module.record_name(slug, domain)
    except ValueError:
        name = None  # a machine named outside the slug grammar has no record
    record = _dns_client(ctx).find(name) if name else None

    machines = [machine for machine in ctx.provider.list() if machine.hostname == slug]
    if len(machines) > 1:
        raise ProviderError(
            f"destroy: {len(machines)} machines are named {slug}; refusing to guess which to terminate"
        )
    machine = machines[0] if machines else None

    state_db = _state_path(ctx, args)
    store = StateStore.open(state_db)
    try:
        try:
            tenant = store.get(slug)
        except UnknownTenant:
            tenant = None
        key_record = store.key_for(slug)
    finally:
        store.close()

    heartbeat_db = ctx.config.path_value("heartbeat_db", state_db) or state_db
    recorded = None
    if tenant is not None:
        recorded = ((tenant.detail or {}).get("backup") or {}).get("keep_until")
    return Survey(
        slug=slug,
        machine=machine,
        tenant=tenant,
        record=record,
        record_name=name,
        zone=zone,
        grant=probe_grant(f"https://{name or slug + '.' + domain}/verify"),
        bundle=bundle,
        backup=backup_facts(ctx, slug, Path(heartbeat_db), recorded=recorded),
        skip_export=skip_export,
        choice=choice,
        copy_is_backup=copy_is_backup,
        key_record=key_record,
        key_account=keys_module.account_from_config(ctx.config),
        repository=inspect_repository(ctx, slug),
    )


# ------------------------------------------------------------------- the steps


def _actions(survey: Survey, args) -> list[dict[str, Any]]:
    """The ordered plan: every action, with the facts it will act on."""
    if survey.bundle is not None:
        export = {
            "action": "export.verify",
            "file": survey.bundle.path.name,
            "sha256": survey.bundle.sha256,
            "bytes": survey.bundle.bytes,
            "entries": survey.bundle.entries,
            "members": "ok" if survey.bundle.complete else "missing",
        }
    elif survey.skip_export:
        # ODL-1035: the flag's sentence follows the measured state. The
        # recorded backup is the copy only when a heartbeat carried one;
        # `no_backup` and `no_heartbeat` both mean no copy of the data exists
        # anywhere.
        if survey.copy_is_backup and survey.backup["status"] == "reported":
            result = "skipped (--skip-export; the A3 backup is the copy of the tenant's data)"
        elif survey.copy_is_backup:
            result = (
                "skipped (--skip-export; no backup was recorded — the machine's "
                "data is not copied anywhere)"
            )
        else:
            result = "skipped (--skip-export)"
        export = {"action": "export.verify", "result": result}
    else:
        export = {"action": "export.verify", "result": "no bundle given (--export PATH)"}

    grant = {
        "action": "support.check",
        "url": survey.grant["source"],
        "result": survey.grant["status"],
    }
    if survey.grant.get("line"):
        grant["line"] = survey.grant["line"]

    dns_action = {
        "action": "dns.delete",
        "zone": survey.zone,
        "name": survey.record_name,
        "type": "A",
        "record_id": survey.record.id if survey.record else None,
        "result": (
            "present"
            if survey.record
            else ("absent" if survey.record_name else "not a tenant slug")
        ),
    }

    machine_id = (
        (getattr(survey.tenant, "server_id", None) if survey.tenant is not None else None)
        or (survey.machine.server_id if survey.machine is not None else None)
    )
    if machine_id:
        release = {
            "action": "machine.release",
            "server_id": machine_id,
            "hostname": survey.slug,
            "then": "cleared from the tenant row and the web row; the machine keeps "
                    "running at the provider (odilectl release, the handover step)",
        }
        pool = {
            "action": "pool.record",
            "table": "machine_pool",
            "server_id": machine_id,
            "state": "available",
            "then": "the next provision adopts it before ordering (a runbook step "
                    "until it does)",
        }
    else:
        release = {"action": "machine.release", "slug": survey.slug,
                   "result": "no machine to release"}
        pool = {"action": "pool.record", "slug": survey.slug, "result": "nothing to pool"}

    if survey.tenant is None:
        state = {"action": "state.destroy", "slug": survey.slug, "result": "no tenant row"}
    elif survey.tenant.state == "destroyed":
        state = {"action": "state.destroy", "slug": survey.slug, "result": "already destroyed"}
    else:
        state = {
            "action": "state.destroy",
            "slug": survey.slug,
            "from": survey.tenant.state,
            "detail": "bundle, grant, DNS, machine and retention",
        }

    repository_state = survey.repository or {"state": "no_pair", "snapshots": None,
                                             "will_delete": False, "repo": None}
    repo_state = repository_state.get("state")
    if repo_state == "empty":
        repository_result = (
            "delete: the repository has 0 snapshots; destroy deletes the old-keyed "
            "directory so the next registration initialises a fresh one"
        )
    elif repo_state == "kept":
        repository_result = (
            f"keep: {repository_state.get('snapshots')} snapshot(s); a same-slug "
            "rebuild restores from it"
        )
    elif repo_state == "empty_deleted":
        repository_result = "deleted: the repository had 0 snapshots and is gone"
    elif repo_state == "absent":
        repository_result = "none: the repository directory is already absent"
    elif repo_state == "no_pair":
        repository_result = "not inspected: no backup pair recorded"
    else:
        repository_result = f"not inspected: {repository_state.get('error') or repo_state}"
    repository_action = {
        "action": "backup.repository",
        "repo": repository_state.get("repo"),
        "state": repo_state,
        "snapshots": repository_state.get("snapshots"),
        "will_delete": bool(repository_state.get("will_delete")),
        "result": repository_result,
    }
    purge_at = _iso(int(CLOCK()) + PURGE_DELAY_DAYS * 86400)
    backup = {
        "action": "backup.retain",
        "repo": survey.backup.get("repo"),
        "snapshot": survey.backup.get("snapshot"),
        "status": survey.backup["status"],
        "keep_until": survey.backup["keep_until"],
        "days": RETENTION_DAYS,
        "choice": survey.choice,
        "purge_after": purge_at,
        # ODL-1035: a state with no recorded backup has no deletion date to
        # print; the timer still runs, and `purge --due` (ODL-1037) is its verb.
        "then": (
            f"left alone; the daily timer deletes it after {purge_at}"
            if survey.backup["status"] == "reported"
            else "nothing recorded to keep"
        ),
    }
    if survey.key_record is None:
        key_action: dict[str, Any] = {
            "action": "key.revoke",
            "slug": survey.slug,
            "result": "no key record for this tenant",
        }
    elif survey.key_account is None:
        key_action = {
            "action": "key.revoke",
            "label": survey.key_record.label,
            "key_prefix": survey.key_record.key_prefix,
            "result": "skipped (no near_account in the config)",
        }
    else:
        key_action = {
            "action": "key.revoke",
            "label": survey.key_record.label,
            "key_prefix": survey.key_record.key_prefix,
            "state": survey.key_record.state,
            "workspace": survey.key_account.workspace_id,
            "resolve": "the list call's id where name and key_prefix both match",
            "then": "remove the waiting raw key from the seed handoff",
        }
    return [export, grant, dns_action, key_action, state, release, pool,
            repository_action, backup]


def _notes(survey: Survey, args) -> list[str]:
    purge_at = _iso(int(CLOCK()) + PURGE_DELAY_DAYS * 86400)
    # ODL-1035: the notes follow the same measurement as the plan's export and
    # backup lines. With no recorded backup there is no repository to leave
    # alone and no deletion date to name, so the no-backup notes say exactly
    # that instead of repeating the reported state's sentence.
    if survey.backup["status"] == "reported":
        choice_note = (
            f"--backup-choice keep30: the encrypted backup is left alone and the row "
            f"records purge_after {purge_at}; the daily odile-purge.timer deletes it "
            "after that instant (HQ holds no repository password)"
        )
        retention_note = (
            f"the row also keeps keep_until ({RETENTION_DAYS} days), the repository's own "
            "retention date, unchanged by the choice"
        )
    else:
        choice_note = (
            "--backup-choice keep30: no backup was recorded, so there is nothing to "
            "keep and no repository for the daily timer to delete"
        )
        retention_note = (
            f"the row records keep_until ({RETENTION_DAYS} days) for the schema, but no "
            "repository's retention date: nothing was recorded"
        )
    notes = [
        "the bundle is written on the guest by the user's own odile-export and "
        "downloaded by the user; HQ checks the operator's copy, not the machine",
        "a live support grant refuses the destroy unless --force: its closure is "
        "`odile-support revoke` on the guest",
        choice_note,
        "the machine is not terminated: it is released to the recycle pool and "
        "keeps running at the provider for the next tenant",
        retention_note,
        "the tenant's NEAR AI key is revoked once the machine is released: the id is "
        "resolved from the provider's list by the label and first characters HQ "
        "holds, and the old machine's key cannot spend afterwards",
    ]
    if survey.bundle is None and not survey.skip_export:
        notes.append("pass --export PATH (the downloaded bundle) or --skip-export")
    if survey.bundle is not None and not survey.bundle.complete:
        notes.append(
            "the bundle is missing " + ", ".join(survey.bundle.missing)
        )
    if survey.grant["status"] == "unknown":
        notes.append(
            f"the tenant's /verify did not answer ({survey.grant.get('error')}); "
            "no grant was found, and the machine is destroyed either way"
        )
    return notes


def _detail(survey: Survey, *, dns_result: str, reason: str,
            key_result: dict[str, Any] | None = None) -> dict[str, Any]:
    detail: dict[str, Any] = {
        "reason": reason,
        "grant": {"status": survey.grant["status"], "source": survey.grant["source"]},
        "dns": {
            "name": survey.record_name,
            "zone": survey.zone,
            "action": dns_result,
            "record_id": survey.record.id if survey.record else None,
        },
        "backup": {
            "repo": survey.backup.get("repo"),
            "snapshot": survey.backup.get("snapshot"),
            # ODL-1035: the console reads this row after the destroy and
            # chooses its notice from these two facts, exactly as the survey
            # read them. Without them the row cannot tell `reported` from
            # `no_backup`/`no_heartbeat` and the notice promises a backup
            # that never existed.
            "status": survey.backup["status"],
            "last_backup_at": survey.backup.get("last_backup_at"),
            "keep_until": survey.backup["keep_until"],
            "days": RETENTION_DAYS,
            "choice": survey.choice,
            "purge_after": _iso(int(CLOCK()) + PURGE_DELAY_DAYS * 86400),
        },
    }
    if survey.repository is not None:
        detail["backup"]["repository"] = dict(survey.repository)
    if key_result is not None:
        detail["key"] = key_result
    if survey.bundle is not None:
        detail["export"] = survey.bundle.to_dict()
    else:
        detail["export"] = {"skipped": True} if survey.skip_export else None
    if survey.machine is not None:
        detail["machine"] = {
            "server_id": survey.machine.server_id,
            "ipv4": survey.machine.ipv4,
        }
    return detail


def record_pool(connection: sqlite3.Connection, slug: str, released: dict[str, Any] | None,
                *, reason: str, at: str) -> dict[str, Any] | None:
    """Record a released machine in the pool; see `odilectl.pool.record_pool`.

    Kept as the delete path's name (ADR-009 §6): an upsert that keeps a live
    lease is the pool module's rule, not this file's.
    """
    return pool_module.record_pool(connection, slug, released, reason=reason, at=at)


def pool_row(connection: sqlite3.Connection,
             server_id: str | None) -> dict[str, Any] | None:
    """The one `machine_pool` row for `server_id`, or None; read-only."""
    return pool_module.row(connection, server_id)


def _revoke_key(ctx: Context, survey: Survey, lines: list[str], state_db: Path) -> dict[str, Any]:
    """Revoke the tenant's inference key after its machine is gone.

    The provider's list call is the id resolver: HQ holds the label and the
    first characters, and a key is only deleted when both match — so a label
    reused by another key cannot revoke the wrong one. The waiting raw key in
    the seed handoff is removed too: nothing at HQ should outlive the instance
    it belonged to.

    A host with no `near_account` has no management credential, so it says so
    and marks nothing; the record still names the key a later `destroy` on a
    configured host will revoke.
    """
    record = survey.key_record
    if record is None:
        lines.append("  key:        no key record for this tenant; nothing to revoke")
        return {"result": "none", "slug": survey.slug}
    account = survey.key_account
    if account is None:
        lines.append(
            f"  key:        {record.label} {record.key_prefix} not revoked "
            "(no near_account in the config)"
        )
        return {
            "result": "skipped",
            "reason": "no near_account in the config",
            "label": record.label,
            "key_prefix": record.key_prefix,
            "state": record.state,
        }
    store = StateStore.open(state_db)
    try:
        try:
            revoked = keys_module.revoke_for(account, store, survey.slug)
        except ProviderError as error:
            raise ProviderError(
                f"destroy: {record.label} was not revoked, so the old machine's key "
                f"can still spend: {error}"
            ) from None
    finally:
        store.close()
    dropped = keys_module.drop_waiting_key(ctx.config, survey.slug)
    if revoked is None:
        lines.append(f"  key:        {record.label} has no record to revoke")
        return {"result": "none", "label": record.label, "key_prefix": record.key_prefix}
    if revoked.resolved == "list":
        lines.append(
            f"  key:        {revoked.label} {revoked.key_prefix} revoked at the provider "
            f"(id {revoked.key_id} resolved from the list call)"
        )
    else:
        lines.append(
            f"  key:        {revoked.label} {revoked.key_prefix} was already absent at "
            "the provider; the record is marked revoked"
        )
    if dropped:
        lines.append("  key:        the waiting raw key was removed from the seed handoff")
    return {**revoked.to_dict(), "waiting_key_removed": dropped}


# --------------------------------------------------------------------- the run


def execute(ctx: Context, args, *, name: str = "destroy") -> Report:
    """Plan or apply the offboard path; `destroy.py` calls this."""
    slug = args.slug
    # ODL-1112: an operator-owned tenant (`tenant_state.role != 'account'`) is
    # refused in dry run and apply, before the provider list, DNS, key, state
    # or pool is touched — unless the operator passes --operator-tenant.
    role = _tenant_role(ctx, args)
    if role is not None and role != "account" and not getattr(args, "operator_tenant", False):
        raise ProviderError(
            f"destroy: {slug} is an operator-owned tenant (role={role!r}); "
            "odilectl destroy refuses an operator tenant unless --operator-tenant "
            "is passed"
        )
    export_path = getattr(args, "export", None)
    skip_export = bool(getattr(args, "skip_export", False))
    bundle = inspect_bundle(Path(export_path)) if export_path else None

    # The bundle is an input, so its refusals come before any call: a missing
    # or incomplete bundle must not read the provider, the zone or the guest.
    if ctx.mutate:
        if bundle is None and not skip_export:
            raise UsageError(
                "destroy: pass --export PATH (the bundle you downloaded) or --skip-export "
                "for a tenant that never held data"
            )
        if bundle is not None and not bundle.complete:
            raise UsageError(
                "destroy: the bundle is missing "
                + ", ".join(bundle.missing)
                + "; export again before destroying"
            )

    survey = _survey(ctx, args, bundle)
    actions = _actions(survey, args)
    notes = _notes(survey, args)

    if not ctx.mutate:
        fields: dict[str, Any] = {
            "slug": slug,
            "server_id": survey.machine.server_id if survey.machine else None,
            "dns": {
                "name": survey.record_name,
                "zone": survey.zone,
                "record_id": survey.record.id if survey.record else None,
            },
            "grant": survey.grant,
            "backup": survey.backup,
            "repository": survey.repository,
            "backup_choice": survey.choice,
            "purge_after": _iso(int(CLOCK()) + PURGE_DELAY_DAYS * 86400),
        }
        if survey.bundle is not None:
            fields["export"] = survey.bundle.to_dict()
        return plan(name, ctx, actions, notes, **fields)

    # The grant is read from the guest, so its refusal comes after the survey
    # and still before the first write.
    if survey.grant["status"] == "live" and not getattr(args, "force", False):
        raise UsageError(
            f"destroy: {slug} reports a live support grant ({survey.grant.get('line')}); "
            "revoke it on the guest with `odile-support revoke`, or pass --force"
        )

    # ODL-1124: a repository with no snapshot has nothing to keep or restore;
    # its old-keyed directory is deleted before any other write so the next
    # same-slug registration can initialise a fresh repository with its own
    # key. A repository with a snapshot is left untouched for the rebuild.
    if (survey.repository or {}).get("will_delete"):
        survey.repository = delete_empty_repository(
            ctx, slug, survey.repository or {}
        )

    lines: list[str] = []
    if survey.bundle is not None:
        lines.append(
            f"  bundle:     {survey.bundle.path.name} sha256 {survey.bundle.sha256} "
            f"({survey.bundle.bytes} bytes, {survey.bundle.entries} entries)"
        )
    else:
        # ODL-1035: with `--copy-is-backup` the bundle line names the state the
        # survey measured. A recorded backup is the copy; no recorded backup
        # means the data is not copied anywhere, and the line says so.
        if survey.copy_is_backup and survey.backup["status"] != "reported":
            lines.append(
                "  bundle:     skipped (--skip-export; no backup was recorded)")
        else:
            lines.append("  bundle:     skipped (--skip-export)")
    lines.append(f"  grant:      {survey.grant['status']} ({survey.grant['source']})")

    if survey.record_name:
        change = _dns_client(ctx).remove(survey.record_name, apply=True)
        dns_result = change.action
        if change.action == "deleted":
            lines.append(
                f"  dns:        removed {survey.record_name} (record {change.record.id})"
            )
        else:
            lines.append(f"  dns:        {survey.record_name} was already absent in {survey.zone}")
        record_id = change.record.id if change.record else None
    else:
        dns_result = "not a tenant slug"
        record_id = None
        lines.append(f"  dns:        {slug} is not a tenant slug; no record to delete")

    if survey.machine is not None:
        lines.append(
            f"  machine:    {survey.machine.server_id} ({slug}) is at the provider "
            f"({survey.machine.ipv4}); it is released, not terminated"
        )
    else:
        lines.append(f"  machine:    {slug} is not listed at {ctx.provider.name}")

    reason = getattr(args, "reason", None) or "offboard"
    key_result = _revoke_key(ctx, survey, lines, _state_path(ctx, args))
    state_db = _state_path(ctx, args)
    store = StateStore.open(state_db)
    released: dict[str, Any] | None = None
    pooled: dict[str, Any] | None = None
    released_id: str | None = None
    already_released = False
    pooled_written = False
    try:
        tenant = None
        try:
            tenant = store.get(slug)
        except UnknownTenant:
            tenant = None
        if tenant is None:
            lines.append(f"  state:      no tenant row for {slug}; nothing to mark")
        elif tenant.state == "destroyed" and not tenant.server_id:
            already_released = True
            lines.append(f"  state:      {slug} was already destroyed and released")
            # The row let go of the machine, so the pool row (if the first run
            # wrote one) is found by the id `release` kept in the detail.
            tenant_detail = tenant.detail if isinstance(tenant.detail, dict) else {}
            released_id = (
                (tenant_detail.get("released") or {}).get("server_id")
                or (tenant_detail.get("machine") or {}).get("server_id")
            )
            pooled = pool_row(store.connection, released_id)
            if pooled is None and released_id:
                # A release whose pool write was lost (a crash between the
                # release and this row) is repaired here instead of reported as
                # "nothing to write": the machine is free and must be drawable.
                record = tenant_detail.get("released")
                if not isinstance(record, dict):
                    record = tenant_detail.get("machine")
                if isinstance(record, dict):
                    pooled = record_pool(
                        store.connection, slug, record, reason=reason,
                        at=_iso(int(CLOCK())),
                    )
                    pooled_written = pooled is not None
        else:
            if tenant.state != "destroyed":
                detail = _detail(
                    survey,
                    dns_result=dns_result,
                    reason=reason,
                    key_result=key_result,
                )
                store.transition(slug, "destroyed", detail=detail)
                lines.append(f"  state:      {slug}: {tenant.state} -> destroyed (one event)")
            else:
                lines.append(
                    f"  state:      {slug} is destroyed; its machine is still on the row")
            # The handover step, `odilectl release`: the row lets go of the
            # machine, the machine keeps running, and the provider is not asked
            # to terminate anything.
            result = store.release(slug, reason=f"offboard: {reason}")
            released = result.released
            if released:
                named = ", ".join(
                    str(released[name]) for name in ("server_id", "hostname", "ipv4")
                    if released.get(name))
                lines.append(
                    f"  machine:    released {named} (still running at the provider)")
            pooled = record_pool(store.connection, slug, released,
                                 reason=reason, at=_iso(int(CLOCK())))
            if pooled:
                if pooled.get("state") == "available":
                    lines.append(
                        f"  pool:       machine_pool {pooled['server_id']} available "
                        f"since {pooled['released_at']}")
                else:
                    lines.append(
                        f"  pool:       machine_pool {pooled['server_id']} "
                        f"{pooled['state']} held by {pooled.get('reserved_by')} "
                        f"until {pooled.get('reserved_until')}")
    finally:
        store.close()

    if already_released:
        if pooled:
            if pooled_written:
                lines.append(
                    f"  pool:       machine_pool {pooled['server_id']} available "
                    f"since {pooled['released_at']} (written now)"
                )
            elif pooled["state"] == "available":
                lines.append(
                    f"  pool:       machine_pool {pooled['server_id']} {pooled['state']} "
                    f"since {pooled['released_at']}; nothing to write"
                )
            else:
                lines.append(
                    f"  pool:       machine_pool {pooled['server_id']} {pooled['state']} "
                    f"held by {pooled.get('reserved_by')} until "
                    f"{pooled.get('reserved_until')}; nothing to write"
                )
        elif released_id:
            lines.append(
                f"  pool:       no machine_pool row for {released_id}; nothing to write"
            )
        else:
            lines.append("  pool:       no machine was released; nothing to pool")

    if survey.backup["status"] == "reported":
        lines.append(
            f"  backup:     kept until {survey.backup['keep_until']} "
            f"({RETENTION_DAYS} days){_backup_bits(survey.backup)}"
        )
        if survey.backup["due"]:
            lines.append(
                f"  backup:     due now — the daily timer deletes it: {survey.backup['repo']}")
    else:
        # ODL-1035: no recorded backup means no copy and no deletion date to
        # print, even on a row whose `keep_until` was written by an early run.
        lines.append("  backup:     none recorded — nothing to keep")
    lines.append(_repository_line(survey.repository or {"state": "no_pair"}))

    payload: dict[str, Any] = {
        "slug": slug,
        "server_id": (
            released.get("server_id") if released else
            (survey.machine.server_id if survey.machine else None)),
        "released": released,
        "already_released": already_released,
        "pool": pooled,
        "dns": {
            "name": survey.record_name,
            "zone": survey.zone,
            "action": dns_result,
            "record_id": record_id,
        },
        "grant": survey.grant,
        "backup": survey.backup,
        "repository": survey.repository,
        "key": key_result,
        "backup_choice": survey.choice,
        "purge_after": _iso(int(CLOCK()) + PURGE_DELAY_DAYS * 86400),
    }
    if survey.bundle is not None:
        payload["export"] = survey.bundle.to_dict()
    return applied(name, ctx, lines, **payload)


def _backup_bits(backup: dict[str, Any]) -> str:
    bits = []
    if backup.get("snapshot"):
        bits.append(f"snapshot {str(backup['snapshot'])[:8]}")
    if backup.get("repo"):
        bits.append(str(backup["repo"]))
    if backup["status"] == "no_heartbeat":
        bits.append("no heartbeat carried a repository")
    return ", " + ", ".join(bits) if bits else ""
