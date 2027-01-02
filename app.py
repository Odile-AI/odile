#!/usr/bin/python3
"""odile — waitlist service and the account site.

Standard library only. No JavaScript, no third-party requests, no access log.
Stores one row per signup (email, timestamp, confirmation token, and an
append-only event for the funnel). Schema v2 adds the claim-first spine:
tenants, claims, events and support grants. Schema v4 adds `accounts`: the
account the alpha tester signs in to, its scrypt verifier (the same value the
machine's sign-in is written from, ODL-341/ODL-925), its confirmed address,
its 14-day trial and the one provision it may queue.

It also serves the proof surfaces: the cached attestation, the verifier bundle,
the published signing key and the signed release the guest's `odile-update`
fetches (docs/runbooks/update.md).

    ODILE_PORT=8080 ODILE_DB=/tmp/waitlist.db ./app.py
"""
import base64
import gzip
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import shlex
import shutil
import struct
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse

from odilectl import claim
from odilectl.dns import new_slug
from odilectl.state import slug_taken
from status import status as status_page

ROOT = os.path.dirname(os.path.abspath(__file__))
# ODL-1049: the page root is overridable so a test can serve a tree with
# one file absent; the shipped value is the repository's own `web/`.
WEB = os.environ.get("ODILE_WEB", os.path.join(ROOT, "web"))
EMAILS = os.path.join(ROOT, "templates", "emails")

# The first-party static set (ODL-504, ODL-1049). One set, immutable: a
# browser that has seen a byte of it never asks again. The bytes are the
# committed files; tests/test_web_icon.py pins status, type, body and cache.
# `/odile.css` is the one component sheet every page links (ODL-1049): the
# same file the signed installer writes on a tenant machine.
ICON_FILES = {
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/icon-32.png": ("icon-32.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
    "/odile.css": ("odile.css", "text/css"),
    # The password-reveal script (ODL-1115, COMPONENTS-SPEC §3.1): first-party,
    # loaded as `<script src="/reveal.js" defer></script>` by the four password
    # surfaces. Served here and by installer/first_visit.py on a tenant.
    "/reveal.js": ("reveal.js", "text/javascript; charset=utf-8"),
}

# BRAND.md §Interaction *Script is first-party, and the page stands without
# it*: a page that carries the first-party reveal script (ODL-1115,
# COMPONENTS-SPEC §3.1) re-cuts its own CSP to `script-src 'self'`; every other
# response stays `default-src 'none'` and names no script-src. The page's meta
# policy says the same; the header follows the body being sent, so a
# script-free page cannot inherit a script grant from a sibling.
REVEAL_SCRIPT_TAG = '<script src="/reveal.js" defer></script>'
CSP_DEFAULT = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
CSP_SCRIPT = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src data:; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'"
)


def csp_for(body) -> str:
    """The Content-Security-Policy header for one response body."""
    if isinstance(body, str) and REVEAL_SCRIPT_TAG in body:
        return CSP_SCRIPT
    return CSP_DEFAULT


DB_PATH = os.environ.get("ODILE_DB", "/var/lib/odile/waitlist.db")
ATTEST_PATH = os.environ.get("ODILE_ATTEST", "/var/lib/odile/attestation.json")
# The roadmap page is generated state, not a template: tools/roadmap_page.py
# writes it from docs/backlog.yaml and the board on a 15-minute timer, and
# this route serves those bytes. Unlisted by design (noindex in the page, no
# link from any other page) — not that the path is a secret.
ROADMAP_PATH = os.environ.get("ODILE_ROADMAP", "/var/lib/odile/roadmap.html")

BIND = os.environ.get("ODILE_BIND", "0.0.0.0")
PORT = int(os.environ.get("ODILE_PORT", "80"))

# Odile's published signing key: the one copy the installer and the recovery
# kit carry, served at the URL docs/CLAIMS.md §4.6 names.
SIGNING_KEY = os.path.join(ROOT, "installer", "odile-signing-key.pub")

# The signed release, served at the URLs docs/runbooks/update.md §3 defines.
# Artifact names are fixed by the release schema (an unknown name is refused),
# so the route is an exact-path map: a request cannot name a path inside the
# directory, only one of these eight. `webapp.tar.gz` exists only in a release
# that moves the Webapp bundle; `odile_install.py.sig` is what makes the
# download pass `--verify-signature` without the repository.
RELEASE_DIR = os.environ.get("ODILE_RELEASE_DIR", os.path.join(ROOT, "release"))
RELEASE_FILES = {
    "/release.json": ("release.json", "application/json"),
    "/release.json.sig": ("release.json.sig", "application/octet-stream"),
    "/manifest.json": ("manifest.json", "application/json"),
    "/manifest.json.sig": ("manifest.json.sig", "application/octet-stream"),
    "/odile_install.py": ("odile_install.py", "text/plain; charset=utf-8"),
    "/odile_install.py.sig": ("odile_install.py.sig", "application/octet-stream"),
    "/skills.tar.gz": ("skills.tar.gz", "application/gzip"),
    "/webapp.tar.gz": ("webapp.tar.gz", "application/gzip"),
}

MAX_BODY = 8 * 1024
RATE_LIMIT = int(os.environ.get("ODILE_RATE_LIMIT", "6"))   # signups per IP
RATE_WINDOW = 600       # seconds

# ------------------------------------------------------------------ accounts
#
# The tester's account (ODL-341). One password is minted here as a scrypt
# verifier; the same value travels to the machine as the seed's `sign_in_hash`
# (B-once, Savio 2026-11-20, card t_ab499d49), so the account and the machine
# start from one secret and change separately afterwards.
def _account_host() -> str:
    """The configured account host: never the request's `Host` header.

    `docs/product/DECISION-password-reset.md` §3.1: a link in a mail is built
    from the site's own name, so a forged Host cannot make the confirmation
    point at another machine.
    """
    raw = (os.environ.get("ODILE_ACCOUNT_HOST") or "https://odile.fyi").strip()
    return raw.rstrip("/")


ACCOUNT_HOST = _account_host()
# The confirmation mail is queued as a file and sent by the existing mailer;
# the format is the claim worker's (`<outbox>/confirm/<id>.eml`, 0600).
OUTBOX = os.environ.get("ODILE_OUTBOX", "/var/lib/odile/outbox")
CONFIRM_SUBJECT = "Confirm your email address"
CONFIRM_SENDER = "Odile <invite@mail.odile.fyi>"
CONFIRM_TTL_HOURS = 24
# The admin console (ODL-582). The admin is a configured address, never a
# column: a database write cannot mint an admin, and no accounts column becomes
# a value a gate could present. The file path is the default because the
# service unit carries no environment for it; a host writes one address at
# /var/lib/odile/admin-email (0600). An absent or malformed value means no
# admin, so the console fails closed.
ADMIN_EMAIL_FILE = os.environ.get("ODILE_ADMIN_EMAIL_FILE",
                                  "/var/lib/odile/admin-email")
# The provider's credit snapshot (ODL-963). A root timer runs
# `odilectl keys usage` every five minutes and writes this file; the page only
# reads it, because odile.service runs as `odile` and may not read the rotating
# management credential the read needs. `ODILE_KEYS_USAGE` points a test (or a
# host) at another path.
KEYS_USAGE_DEFAULT = "/var/lib/odile/keys-usage.json"
KEYS_USAGE_ENV = "ODILE_KEYS_USAGE"
# Fifteen minutes: three timer ticks. A missing file, or one older than this,
# is unknown, never zero.
KEYS_USAGE_STALE_SECONDS = 15 * 60
KEYS_USAGE_SOURCE = ("Credit is the provider's own read of each key, "
                     "taken every five minutes.")
# The console that holds the keys (odilectl.keys.CONSOLE_URL). The page links
# to it; the link carries no token and no key.
NEAR_CONSOLE_URL = "https://cloud.near.ai"
REPOINT_ACTION = "repoint"
REPOINT_CONFIRM_SUBJECT = "Confirm your new email"
REPOINT_NOTICE_SUBJECT = "Your Odile account's email changed"
# One confirmation template, two bodies: the registration one (ODL-581's
# templates/emails/confirm.txt) and the re-point one, whose machine already
# exists. Both obey BRAND.md §Email: one action, no address in the body, the
# alpha footer.
REPOINT_CONFIRM_BODY = """Hello,

Open this link to confirm your new email for your Odile account:

{{CONFIRM}}

Your machine, its sign-in and its recovery code are unchanged.

— Odile

Private alpha · Odile pays for the machine and the inference · no price
"""
REPOINT_NOTICE_BODY = """Hello,

The email on your Odile account was changed on {{DATE}}.

The machine, its sign-in and its recovery code are unchanged.

If you did not ask for this, reply to the email that invited you.

— Odile

Private alpha · Odile pays for the machine and the inference · no price
"""
# The owner's own change of address (ODL-962). Two bodies, one to each inbox,
# composed here like the re-point pair and on the same rules: one action, the
# sign-off, the alpha footer. The old address is told and confirms the move;
# the new address confirms it owns the mailbox. Only both together rewrite the
# account, so a stolen cookie that also guessed the password still has to hold
# both mailboxes.
CHANGE_PENDING = ("Confirm the change from both inboxes: the one you are leaving"
                  " and the one you are moving to.")
CHANGE_CLOSED = "That confirmation link is no longer valid."
CHANGE_OLD_SUBJECT = "Confirm the move of your Odile account"
CHANGE_NEW_SUBJECT = "Confirm your new email"
CHANGE_OLD_BODY = """Hello,

Confirm the move of your Odile account to
{{NEW_EMAIL}}.
If you did not ask for this, ignore this message; nothing
changes.

{{CONFIRM}}

— Odile

Private alpha · Odile pays for the machine and the inference · no price
"""
CHANGE_NEW_BODY = """Hello,

Confirm that this email address belongs to your Odile account.

{{CONFIRM}}

— Odile

Private alpha · Odile pays for the machine and the inference · no price
"""
TRIAL_DAYS = 14
# One scrypt verifier for the account and the machine (the installer's format,
# n=2**14 r=8 p=1, 16-byte salt, 32-byte key); `hashlib.scrypt` is stdlib.
SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN, SCRYPT_SALT = 2**14, 8, 1, 32, 16
PASSWORD_MIN = 16
# The session cookie is first-party and HttpOnly; its value carries the
# account's `session_epoch`, so a code reset can end every other browser by
# bumping one integer.
SESSION_COOKIE = "odile_account"
SESSION_VERSION = "v1"
SESSION_KEY_PATH = os.environ.get("ODILE_SESSION_KEY_FILE",
                                  "/var/lib/odile/account-session.key")
# The suffix a machine's name is built from: `odile.fyi` in production, the
# bench's `test.odile.fyi` on the bench (deploy/bench/bench.env).
TENANT_DOMAIN = os.environ.get("ODILE_TENANT_DOMAIN", "odile.fyi")

# The retired demo front door. `/judge` is printed on the title and end cards
# of the posted demo cut (docs/ops/evidence/2026-11-07-demo/demo-final.mp4), so
# the address must keep answering after the page is gone: a permanent redirect
# to the tenant's own sign-in, never a 404. The demo is the tenant machine, not
# an HQ page; the two nav links on the landing page point at this URL directly.
DEMO_LOGIN_URL = "https://demo.odile.fyi/login"

# odile.fyi/verify is the demo tenant's page, not HQ's (ODL-562). The demo's
# own page pairs the v3.8b tenant sentence with the report and the access
# report of one machine; HQ's guest is a different machine and has no tenant
# access report. The Host gate keeps a DNS fallback (demo.odile.fyi -> HQ, with
# the demo role) from redirecting to itself.
DEMO_HOST = "demo.odile.fyi"
DEMO_VERIFY_URL = "https://demo.odile.fyi/verify"

# The verifier bundle /verify offers: the script, its one module, the pin and
# AMD's ASK and ARK. The chip-specific VCEK is fetched from AMD's KDS for the
# report's chip and TCB, so no machine's certificate is published here.
VERIFIER_BUNDLE_FILES = (
    ("odile-verify", "odile-verify/odile-verify", 0o755),
    ("tools/snp_report.py", "odile-verify/tools/snp_report.py", 0o644),
    ("odile-verify.pin", "odile-verify/odile-verify.pin", 0o644),
    ("tests/fixtures/amd/ark.pem", "odile-verify/tests/fixtures/amd/ark.pem", 0o644),
    ("tests/fixtures/amd/ask.pem", "odile-verify/tests/fixtures/amd/ask.pem", 0o644),
)
_bundle: bytes | None = None

EMAIL_RE = re.compile(
    r"^[^@\s]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)

_hits: dict[str, list[float]] = {}
_lock = threading.Lock()


# --------------------------------------------------------------------------- db

# Schema v3. One constant, applied by both the service on boot and
# `manage.py migrate`, so the live database and a test database cannot drift.
# Every statement is IF NOT EXISTS: running this twice changes nothing.
#
# v3 adds `tenants.release`: the release the account page, the ready mail and
# the daily brief read. It is the pin's `provision_release` from the order
# until the machine's boot record names what it installed — that observation
# wins, and every writer converges the row on it (ODL-398, ODL-947).
# The migration is an additive `ALTER TABLE`, guarded by
# `PRAGMA table_info`, because `CREATE TABLE IF NOT EXISTS` cannot add a
# column to a table that already exists.
#
# v4 adds `accounts` (ODL-341): the tester's account, its confirmation, the
# 14-day trial and the one provision it may queue. The account's password_hash
# is a scrypt verifier, never a password; the same value is what the seed
# carries as `sign_in_hash`, so the machine and the account share one initial
# secret (B-once). The account is the identity; `tenants` is the machine.
#
# ODL-578 adds `accounts.recovery_hash` the same way: an additive column
# reported in `migrate()`'s `added` list, so an existing database converges on
# the next service start without a version move (the convention
# `tenants.release` set). `PRAGMA user_version` stays 4 because the column
# changes no existing shape.
#
# No passwords, passphrases, private keys or IP history are stored. The one
# password-shaped value is the account's scrypt verifier (`accounts.
# password_hash`), which cannot be typed back into anything. A token is kept as
# a hash, never as itself; the only key material is the throwaway boot key,
# whose private half was never written.
SCHEMA_VERSION = 4
SCHEMA_TABLES = ("waitlist", "tenants", "claims", "events", "grants", "accounts",
                 "admin_log", "email_changes", "invitation_codes")

# The log's index and its two append-only triggers, as one text: the schema
# creates them and `migrate()`'s table rebuild recreates them from the same
# statements, so the rebuilt table cannot come back without its fence.
#
# The UPDATE trigger names every value a line is: only one transition passes —
# the account link going from an id to NULL, which is exactly what
# `ON DELETE SET NULL` does when the account is deleted. Any other UPDATE
# aborts, so the line survives its account and nothing can rewrite it.
ADMIN_LOG_GUARDS = (
    "CREATE INDEX IF NOT EXISTS admin_log_account ON admin_log(account_id, id)",
    """
CREATE TRIGGER IF NOT EXISTS admin_log_no_update
BEFORE UPDATE ON admin_log
WHEN NOT (OLD.account_id IS NOT NULL AND NEW.account_id IS NULL
          AND NEW.id IS OLD.id
          AND NEW.actor IS OLD.actor
          AND NEW.action IS OLD.action
          AND NEW.previous_email IS OLD.previous_email
          AND NEW.new_email IS OLD.new_email
          AND NEW.detail IS OLD.detail
          AND NEW.created_at IS OLD.created_at)
BEGIN
    SELECT RAISE(ABORT, 'the admin log is append-only');
END""",
    """
CREATE TRIGGER IF NOT EXISTS admin_log_no_delete
BEFORE DELETE ON admin_log
BEGIN
    SELECT RAISE(ABORT, 'the admin log is append-only');
END""",
)

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS waitlist (
    id           INTEGER PRIMARY KEY,
    email        TEXT    NOT NULL UNIQUE,
    created_at   TEXT    NOT NULL,
    token        TEXT    NOT NULL UNIQUE,
    source       TEXT    NOT NULL DEFAULT 'web',
    unsubscribed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tenants (
    id               INTEGER PRIMARY KEY,
    slug             TEXT    NOT NULL UNIQUE,
    email            TEXT    NOT NULL UNIQUE,
    ssh_public_key   TEXT,
    state            TEXT    NOT NULL DEFAULT 'invited'
                     CHECK (state IN ('invited', 'claimed', 'provisioned', 'installed',
                                      'active', 'waiting_for_owner', 'churned')),
    server_id        TEXT    UNIQUE,
    ipv4             TEXT,
    plan             TEXT,
    -- the release the machine reports it installed (the pin before its first
    -- boot record; ODL-398, ODL-947)
    release          TEXT,
    expires_at       TEXT,
    setup_token_hash TEXT    UNIQUE,
    claimed_at       TEXT,
    installed_at     TEXT,
    last_heartbeat   TEXT,
    created_at       TEXT    NOT NULL,
    -- a claimed machine carries a boot key; under the strict bar it is a
    -- throwaway public key with no private half
    CHECK (claimed_at IS NULL OR ssh_public_key IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS tenants_state ON tenants(state);
CREATE INDEX IF NOT EXISTS tenants_heartbeat ON tenants(last_heartbeat);

CREATE TABLE IF NOT EXISTS claims (
    id         INTEGER PRIMARY KEY,
    tenant_id  INTEGER NOT NULL REFERENCES tenants(id),
    token_hash TEXT    NOT NULL UNIQUE,
    created_at TEXT    NOT NULL,
    expires_at TEXT    NOT NULL,
    used_at    TEXT
);

CREATE INDEX IF NOT EXISTS claims_tenant ON claims(tenant_id);

-- A claim is redeemed once: the first UPDATE records used_at, a later one aborts.
CREATE TRIGGER IF NOT EXISTS claims_single_use
BEFORE UPDATE OF used_at ON claims
WHEN OLD.used_at IS NOT NULL AND NEW.used_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'claim already used');
END;

-- `activated` is written once by `record_activation` from the guest's own
-- first sign-in and first user-requested file, carried on a signed heartbeat
-- (ODL-1064). `manage.py funnel` and `manage.py retention` read that row and
-- never infer activation from a tenant's state.
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY,
    tenant_id   INTEGER REFERENCES tenants(id),
    waitlist_id INTEGER,
    kind        TEXT    NOT NULL
                CHECK (kind IN ('signup', 'invited', 'claimed', 'provisioned', 'installed',
                                'activated', 'waiting_for_owner', 'churned')),
    detail      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    created_at  TEXT    NOT NULL,
    -- every event has a subject: a tenant, or a waitlist row before there is one.
    -- The waitlist id is not a foreign key on purpose: `manage.py rm` may remove
    -- the address while the count stays in the log, and the log is append-only.
    CHECK (tenant_id IS NOT NULL OR waitlist_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS events_kind_time ON events(kind, created_at);
CREATE INDEX IF NOT EXISTS events_tenant ON events(tenant_id);

-- The event log is evidence: rows may be added, never rewritten or removed.
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only');
END;

CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only');
END;

CREATE TABLE IF NOT EXISTS grants (
    id         INTEGER PRIMARY KEY,
    tenant_id  INTEGER NOT NULL REFERENCES tenants(id),
    reason     TEXT    NOT NULL DEFAULT '',
    created_at TEXT    NOT NULL,
    expires_at TEXT    NOT NULL,
    revoked_at TEXT,
    CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS grants_tenant ON grants(tenant_id, expires_at);

-- The tester's account (ODL-341). Keyed by the address it was registered
-- with; `slug` is the machine's name, made at registration so the account has
-- something to point at before the tenant row is filled.
--
-- The trial is written once, in the same INSERT as the row: `trial_ends_at` is
-- `trial_started_at` + 14 days (Savio, 2026-11-20, card t_ad1783c4). Nothing
-- later updates either column.
--
-- `provision_state` is the queue: registration writes 'unverified', the
-- confirmation POST moves it to 'queued' exactly once, the root worker claims
-- a queued row as 'building' and records the machine id, the IPv4 and the
-- key's label and first characters, or 'failed' with the provider's reason
-- (retryable by the account page's retry action). 'building' with a
-- `server_id` is the provider-active state (ODL-947): the machine is ordered
-- and the row is not ready. A later run of the same worker asks the machine's
-- own `/attestation` and `/verify`; only then does the row become 'ready', in
-- the same run that queues the one ready email.
CREATE TABLE IF NOT EXISTS accounts (
    id                    INTEGER PRIMARY KEY,
    slug                  TEXT    NOT NULL UNIQUE,
    email                 TEXT    NOT NULL UNIQUE,
    -- a scrypt verifier (`scrypt$n$r$p$salt$dk`), never a password
    password_hash         TEXT    NOT NULL,
    -- the hash of the machine's recovery code (ODL-578), pushed by the
    -- machine at its first sign-in and null until then. The account reset
    -- verifies the typed code against this value, so it works with the
    -- machine down; the plaintext never reaches HQ.
    recovery_hash         TEXT,
    -- the one confirmation token, as a SHA-256; never the token itself
    confirm_token_hash    TEXT    NOT NULL UNIQUE,
    confirm_expires_at    TEXT    NOT NULL,
    email_verified_at     TEXT,
    -- bumped to end every other browser's session (ODL-578 owns the bump)
    session_epoch         INTEGER NOT NULL DEFAULT 1,
    trial_started_at      TEXT    NOT NULL,
    trial_ends_at         TEXT    NOT NULL,
    provision_state       TEXT    NOT NULL DEFAULT 'unverified'
                          CHECK (provision_state IN ('unverified', 'queued',
                                                     'building', 'ready', 'failed')),
    provision_queued_at   TEXT,
    provision_started_at  TEXT,
    provision_finished_at TEXT,
    provision_reason      TEXT,
    -- what the machine is: the provider's id, its address and the inference
    -- key's label and first characters (the raw key is never stored, ODL-242)
    server_id             TEXT,
    ipv4                  TEXT,
    key_label             TEXT,
    key_prefix            TEXT,
    created_at            TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS accounts_provision ON accounts(provision_state);

-- The admin log (ODL-582, widened by ODL-965). It records every action the
-- console takes: who did it, to which account, and when. It is the only place
-- a previous address survives, so `/forgot` can still take the old address as
-- the account's name while the new one waits to be confirmed. Append-only,
-- like `events`: a log line is evidence.
--
-- A line outlives its account, so `account_id` is nullable with ON DELETE SET
-- NULL and `detail` carries the JSON that names the account's address once the
-- row is gone; the two address columns are nullable because an action (a code
-- mint, say) need not move an address. SQLite cannot relax a NOT NULL or add a
-- foreign-key action in place, so `migrate()` runs the table-rebuild recipe
-- once; the index and both triggers below are its constants.
CREATE TABLE IF NOT EXISTS admin_log (
    id             INTEGER PRIMARY KEY,
    account_id     INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    actor          TEXT    NOT NULL,
    action         TEXT    NOT NULL,
    previous_email TEXT,
    new_email      TEXT,
    created_at     TEXT    NOT NULL,
    detail         TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail))
);
-- The owner's change of address (ODL-962). One row per account while a change
-- is pending: the unique partial index is what makes "one pending change" a
-- property of the store, not a promise of the handler. `old_token_hash` and
-- `new_token_hash` are the SHA-256 of the two mailed tokens — the tokens
-- themselves exist only in their links. Both confirmation times are written by
-- the confirm route; only when both are set does one transaction move
-- `accounts.email`, set `email_verified_at`, move `tenants.email` for the same
-- slug and stamp `completed_at`. A completed row is the record of the move; a
-- second submit replaces the pending row in place and resets both times.
CREATE TABLE IF NOT EXISTS email_changes (
    id               INTEGER PRIMARY KEY,
    account_id       INTEGER NOT NULL REFERENCES accounts(id),
    new_email        TEXT    NOT NULL,
    old_token_hash   TEXT    NOT NULL,
    new_token_hash   TEXT    NOT NULL,
    old_confirmed_at TEXT,
    new_confirmed_at TEXT,
    expires_at       TEXT    NOT NULL,
    completed_at     TEXT,
    created_at       TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS email_changes_pending
ON email_changes(account_id) WHERE completed_at IS NULL;

CREATE INDEX IF NOT EXISTS email_changes_old_token
ON email_changes(old_token_hash);

CREATE INDEX IF NOT EXISTS email_changes_new_token
ON email_changes(new_token_hash);

-- One invitation code, minted by hand in the console (ODL-966). The plaintext
-- is shown once, at mint, and never stored again: `code_hash` is its SHA-256
-- over the normalised alphabet (spaces and hyphens stripped, uppercased) and
-- `code_prefix` the first two characters of the six the code carries, so a
-- human can tell two outstanding codes apart in the list without the whole
-- code sitting in plaintext (ODL-1002). `expires_at` is `generated_at + days`,
-- written once; expiry is computed from the clock, never swept, so
-- `code_state()` and the registration gate read the same row.
--
-- A redeemed code names the account it created. `ON DELETE SET NULL` keeps a
-- code row from blocking the account delete (ODL-964); `detail` may carry the
-- redeemer's address, as an admin-log line does, so a redeemed code still
-- names who it let in once the account is gone.
CREATE TABLE IF NOT EXISTS invitation_codes (
    id                     INTEGER PRIMARY KEY,
    code_hash              TEXT    NOT NULL UNIQUE,
    code_prefix            TEXT    NOT NULL UNIQUE,
    generated_at           TEXT    NOT NULL,
    expires_at             TEXT    NOT NULL,
    days                   INTEGER NOT NULL CHECK (days BETWEEN 1 AND 30),
    created_by             TEXT    NOT NULL,
    revoked_at             TEXT,
    revoked_by             TEXT,
    redeemed_by_account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    redeemed_at            TEXT,
    detail                 TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    CHECK (expires_at > generated_at)
);

CREATE INDEX IF NOT EXISTS invitation_codes_account
ON invitation_codes(redeemed_by_account_id);
""" + "\n" + ";\n\n".join(ADMIN_LOG_GUARDS) + ";\n"

# One signup event per waitlist row, with the signup's own timestamp. The WHERE
# clause is what makes the backfill idempotent on the next migrate.
BACKFILL_SIGNUPS = """
INSERT INTO events (waitlist_id, kind, detail, created_at)
SELECT w.id, 'signup', json_object('source', w.source), w.created_at
FROM waitlist AS w
WHERE NOT EXISTS (
    SELECT 1 FROM events AS e
    WHERE e.kind = 'signup' AND e.waitlist_id = w.id AND e.created_at = w.created_at
);
"""


def db():
    con = sqlite3.connect(DB_PATH, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _add_column(con, table: str, column: str, declaration: str) -> bool:
    """Add one additive column when it is absent; True when this run added it.

    `CREATE TABLE IF NOT EXISTS` is a no-op on an existing table, so a new
    column needs an explicit `ALTER TABLE`. The guard is the table's own
    description, which makes the migration safe to run on every service start
    and twice on a copy of the live database.
    """
    columns = {row[1] for row in con.execute("PRAGMA table_info(%s)" % table)}
    if column in columns:
        return False
    con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, declaration))
    return True


def _needs_admin_log_rebuild(con) -> bool:
    """True when `admin_log` is still ODL-582's shape (or a half-rebuilt one)."""
    columns = {row[1]: row for row in con.execute("PRAGMA table_info(admin_log)")}
    if not columns:
        return False  # a fresh database: SCHEMA created the widened table
    keys = {row[3]: row for row in con.execute("PRAGMA foreign_key_list(admin_log)")}
    account = keys.get("account_id")
    return (
        "detail" not in columns
        or columns["account_id"][3] != 0
        or columns["previous_email"][3] != 0
        or columns["new_email"][3] != 0
        or account is None
        or account[6] != "SET NULL"
    )


def _rebuild_admin_log(con) -> bool:
    """Rebuild `admin_log` into ODL-965's shape once; True when it ran.

    SQLite cannot drop a NOT NULL or add `ON DELETE SET NULL` in place, so
    this is the table-rebuild recipe: a new table under a temporary name,
    every row copied id for id, the old table dropped, the new one renamed,
    and the index and both append-only triggers recreated from the same
    statements the schema uses. Foreign keys are suspended for the copy and
    checked before the commit, so a line whose account vanished is caught here
    rather than landing in the table.
    """
    if not _needs_admin_log_rebuild(con):
        return False
    if con.in_transaction:
        con.commit()
    enforcing = con.execute("PRAGMA foreign_keys").fetchone()[0]
    if enforcing:
        con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            """
            CREATE TABLE rebuilt_admin_log (
                id             INTEGER PRIMARY KEY,
                account_id     INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
                actor          TEXT    NOT NULL,
                action         TEXT    NOT NULL,
                previous_email TEXT,
                new_email      TEXT,
                created_at     TEXT    NOT NULL,
                detail         TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail))
            )
            """)
        con.execute(
            "INSERT INTO rebuilt_admin_log (id, account_id, actor, action,"
            " previous_email, new_email, created_at)"
            " SELECT id, account_id, actor, action, previous_email, new_email,"
            " created_at FROM admin_log")
        con.execute("DROP TABLE admin_log")
        con.execute("ALTER TABLE rebuilt_admin_log RENAME TO admin_log")
        for statement in ADMIN_LOG_GUARDS:
            con.execute(statement)
        broken = con.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise sqlite3.IntegrityError(
                "the admin log rebuild left %d foreign-key violation(s)"
                % len(broken))
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        if enforcing:
            con.execute("PRAGMA foreign_keys = ON")
    return True


def migrate(con):
    """Create or upgrade the schema in place, and report what changed.

    Idempotent by construction: safe against a copy of the live database, safe
    on every service start, and safe to run twice. Existing waitlist rows are
    left alone; their signup events are backfilled once.
    """
    existing = {
        row[0]
        for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    con.executescript(SCHEMA)
    added = []
    if _add_column(con, "tenants", "release", "TEXT"):
        added.append("tenants.release")
    if _add_column(con, "accounts", "recovery_hash", "TEXT"):
        added.append("accounts.recovery_hash")
    if _rebuild_admin_log(con):
        added.append("admin_log.rebuilt")
    backfilled = con.execute(BACKFILL_SIGNUPS).rowcount
    con.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
    con.commit()
    return {
        "version": SCHEMA_VERSION,
        "backfilled": backfilled,
        "added": added,
        "tables": {
            name: {
                "created": name not in existing,
                "rows": con.execute("SELECT count(*) FROM %s" % name).fetchone()[0],
            }
            for name in SCHEMA_TABLES
        },
    }


def init_db():
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    con = db()
    migrate(con)
    # The claim spine is additive to the v2 schema: the setup-token ledger and
    # the tenant state machine live in the same file, created idempotently.
    claim.ensure_schema(con)
    con.close()


# --------------------------------------------------------------------- helpers

def attested():
    """Short fingerprint of this guest's SEV-SNP launch measurement."""
    try:
        with open(ATTEST_PATH, encoding="utf-8") as f:
            data = json.load(f)
        m = data.get("measurement", "")
        if len(m) == 96:
            return m[:12] + "\u2026" + m[-10:]
    except (OSError, ValueError):
        pass
    return "unavailable"


def allow_key(key: str, limit: int, window: int) -> bool:
    """One in-memory bucket: True while `key` has spent fewer than `limit` hits.

    `key` is hashed before it is stored, so an email address or an IP never
    reaches the dictionary in clear — the bucket is a memory-only record and
    nothing here touches disk. Two callers need their own numbers: the older
    routes spend `RATE_LIMIT`/`RATE_WINDOW`, and the account reset spends 5 per
    address and 20 per IP per hour (ODL-578, decision §3.1).
    """
    digest = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]
    now = time.time()
    with _lock:
        q = [t for t in _hits.get(digest, []) if now - t < window]
        if len(q) >= limit:
            _hits[digest] = q
            return False
        q.append(now)
        _hits[digest] = q
        if len(_hits) > 4000:
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > window]:
                _hits.pop(k, None)
    return True


def allow(ip: str, bucket: str = "") -> bool:
    """In-memory rate limit, one bucket per route. The IP never touches disk.

    `bucket` separates routes that must not spend each other's budget: a burst
    on the public registration POST cannot exhaust the confirmation POST's
    (ADR-006 §7 gates both), and the waitlist keeps its old one-bucket shape
    because its call site passes no bucket.
    """
    return allow_key(bucket + "\x00" + ip, RATE_LIMIT, RATE_WINDOW)


def signing_key() -> bytes:
    """The committed bytes of installer/odile-signing-key.pub, read per request.

    The deployed tree holds the only copy, so the body served at
    /odile-signing-key.pub cannot drift from the key the installer and the
    recovery kit carry.
    """
    with open(SIGNING_KEY, "rb") as handle:
        return handle.read()


def page(name: str, **subs) -> str:
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        body = f.read()
    for key, value in subs.items():
        body = body.replace("{{%s}}" % key, value)
    return body


def err_slot(message: str, slot_id: str = "email-err") -> str:
    """The in-place error paragraph: one message, tied to the field it names."""
    return '<p class="err" id="%s" role="alert">%s</p>' % (slot_id, html.escape(message))


def form_err_slot(message: str) -> str:
    """The form-level error: one alert, 16 px above the action (`id=notice`).

    BRAND.md §Component states and ODL-1001 §17: a form-level error is the
    page's own slot, never a field's, and one submit never paints two alerts.
    """
    return ('<p class="err form-err" id="notice" role="alert">%s</p>'
            % html.escape(message))


BLOCK_RE = re.compile(r"<!--(form|done)-->(.*?)<!--/\1-->", re.S)
# The claim page has three states, not two: a block that is not the current
# state is removed from the page, so no unsubstituted slot reaches a browser.
CLAIM_BLOCK_RE = re.compile(r"<!--(form|done|error)-->(.*?)<!--/\1-->", re.S)


def render_index(*, done: bool = False, email: str = "", error: str = "",
                 title: str = "Odile", robots: str = "index") -> str:
    """One page, two states: the form (with an optional error beside the field),
    or the confirmation. The unused block is removed on the server, so a person
    who has just signed up never sees an email field or a Join button again."""
    body = page(
        "index.html",
        TITLE=html.escape(title),
        ROBOTS=robots,
        INVALID=' aria-invalid="true" aria-describedby="email-err"' if error else "",
        AUTOFOCUS=" autofocus" if error else "",
    )
    keep = "done" if done else "form"
    body = BLOCK_RE.sub(lambda m: m.group(2) if m.group(1) == keep else "", body)
    body = body.replace("<!--state-->", err_slot(error) if error else "")
    # The address goes in last: a literal {{...}} typed into the field must never
    # be read back as a slot of ours.
    return body.replace("{{EMAIL}}", html.escape(email, quote=True))


def home_enabled() -> bool:
    """Whether `/` serves the v3 home page instead of the waitlist.

    The bench's unit sets ``ODILE_HOME=home``; production's unit sets nothing,
    so production's `/` stays the waitlist until Savio approves the flip
    (docs/product/HOMEPAGE.md §10). Unset, empty or misspelled is the waitlist:
    the flag fails closed like ``register_open()``.
    """
    return (os.environ.get("ODILE_HOME") or "").strip().lower() == "home"


# The closed door's band is one state of the page, not a second file: the
# comp emits home-open/home-closed from one template (docs/design/homepage-v3/
# build.py), and the served page keeps that shape with a block.
HOME_WAITLIST_RE = re.compile(r"<!--waitlist-->(.*?)<!--/waitlist-->", re.S)


def render_home(*, robots: str = "noindex") -> str:
    """The home page: one template, two door states, no hard-coded door.

    The door labels and hrefs come from ``register_open()``, so the bench
    (``ODILE_REGISTER=open``) reads "Register" and a closed host reads "Join
    waitlist" and carries the band. ``robots`` is ``noindex`` while the page is
    bench-only; the production flip (docs/product/HOMEPAGE.md §10) passes
    ``index`` in the same commit that sets the flag.
    """
    open_door = register_open()
    body = page(
        "home.html",
        ROBOTS=robots,
        DOOR_LABEL="Register" if open_door else "Join waitlist",
        DOOR_HREF="/register" if open_door else "#waitlist",
    )
    return HOME_WAITLIST_RE.sub(lambda match: "" if open_door else match.group(1),
                                body)


def valid_email(raw: str) -> str | None:
    email = raw.strip().strip("<>").lower()
    if len(email) < 6 or len(email) > 254:
        return None
    return email if EMAIL_RE.match(email) else None


def admin_email() -> str | None:
    """The one configured admin address, or None when none is configured.

    Read per request, not at import: a host replaces one file (or one env
    value) and the console opens without a restart, and a service with no
    configured address has no admin at all — the gate fails closed. The value
    is an address, never a credential, so no accounts row needs a flag a guest
    could present to its gate.
    """
    raw = os.environ.get("ODILE_ADMIN_EMAIL")
    if raw is None:
        path = os.environ.get("ODILE_ADMIN_EMAIL_FILE") or ADMIN_EMAIL_FILE
        try:
            with open(path, encoding="utf-8") as handle:
                raw = handle.readline()
        except OSError:
            return None
    candidate = (raw or "").strip()
    return valid_email(candidate) if candidate else None


def is_admin_email(email: str | None) -> bool:
    """The one admin predicate: the exact configured address, or nobody.

    Both decisions read this function, never their own copy of the comparison.
    `_admin_account` uses it to gate every console request and `_signin` uses it
    to choose where a fresh session lands; if the two drifted, an account could
    be sent to `/admin` and then answer 403 (ODL-999).

    Read per call, so a host that replaces the env value or the file moves both
    answers without a restart. `admin_email()` normalises the configured side
    through `valid_email`, and every write to `accounts.email` goes through the
    same function, so the equality is exact on two already-lowercased values.
    A missing configuration answers False: no configured admin, no admin.
    """
    admin = admin_email()
    return bool(admin) and email == admin


# ------------------------------------------------------------------ the claim
#
# The strict claim takes an email and a consent tick, nothing else: no public
# key, no passphrase, no command. The boot key is the one piece of plumbing the
# provider still wants at create time, so the service stores a throwaway public
# key whose private half was never written. The disk opens on the measured
# image, not on this key (docs/product/CLAIMS-RECUT-STRICT.md A2/A4).

CLAIM_TITLES = {
    "form": "Claim — Odile",
    "done": "Your machine is claimed — Odile",
    "error": "This claim link is closed — Odile",
}


def throwaway_boot_key() -> str:
    """A one-line ed25519 public key with no private half, ever written.

    The SSH wire format is two strings: the key type and 32 bytes of key
    material. The bytes are random and the matching private key is discarded by
    construction, so the tenant has zero usable user keys. Servury still takes
    an ``ssh_key`` at create time; this is that value and nothing else.
    """
    blob = struct.pack(">I", len(b"ssh-ed25519")) + b"ssh-ed25519"
    blob += struct.pack(">I", 32) + secrets.token_bytes(32)
    return "ssh-ed25519 %s odile-throwaway" % base64.b64encode(blob).decode("ascii")


# ------------------------------------------------------------------- accounts

ACCOUNT_BLOCK_RE = re.compile(
    r"<!--(form|done|confirm|used|used-ready|expired|invalid)-->(.*?)<!--/\1-->", re.S)
# Every confirm answer is the h1 (BRAND.md §Account and machine pages, "the h1
# is the state"). The old GET's button block is gone with the button: a GET
# spends the token (Product Lead, 2026-12-04), so a live link is never a page.
CONFIRM_NEXT = {
    "register": '<p class="note next"><a href="/register">Register again</a></p>',
    "signin": '<p class="note next"><a href="/signin">Sign in to your account</a></p>',
}
#: The confirm route's burst sentence. One string, both methods: a 429 is a
#: form-level alert (`id=notice`) and the one control is sign-in, because the
#: reader may already have confirmed on another tab.
CONFIRM_RATE = "Too many confirmations from here. Try again in ten minutes."

ACCOUNT_TITLES = {
    "form": "Register \u2014 Odile",
    "done": "Check your email \u2014 Odile",
    "confirm": "Confirm your email \u2014 Odile",
    "used": "This email is already confirmed \u2014 Odile",
    "used-ready": "This email is already confirmed \u2014 Odile",
    "expired": "That confirmation link has expired \u2014 Odile",
    "invalid": "That confirmation link is not valid \u2014 Odile",
}
ACCOUNT_FIELDS = ("code", "email", "password", "password2", "consent")
#: The code field's help id in web/register.html. It is the control's
#: description in every state, so a screen-reader user hears where a code
#: comes from; a refusal appends the error to the same attribute (ODL-967,
#: Brand gate round 2, must 1).
CODE_HELP_ID = "code-help"
#: The password's persistent hint in web/register.html — the no-JS equivalent
#: of Resend's live checklist (ODL-1001 §8). It is the control's description in
#: every state; a refusal appends the error slot to the same attribute.
PASSWORD_HINT_ID = "password-hint"
#: The user-filled code slot's stand-in, substituted after the unfilled check.
CODE_SENTINEL = "\x00code\x00"


def hash_password(password: str) -> str:
    """The installer's scrypt format, stdlib only (`scrypt$n$r$p$salt$dk`).

    This is deliberately the same format the guest's first-visit service writes
    (installer/odile_install.py:hash_password, n=2**14 r=8 p=1); the seed's
    `sign_in_hash` is byte-equal to this value at signing time (ODL-341), so
    the account and the machine start from one verifier.
    """
    salt = secrets.token_bytes(SCRYPT_SALT)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R,
        p=SCRYPT_P, dklen=SCRYPT_DKLEN, maxmem=0,
    )
    return "scrypt${}${}${}${}${}".format(
        SCRYPT_N, SCRYPT_R, SCRYPT_P,
        base64.b64encode(salt).decode(), base64.b64encode(derived).decode(),
    )


def verify_password(password: str, encoded: str) -> bool:
    """Constant-time check of a stored verifier; False on any malformed input."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = (encoded or "").split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode(), validate=True)
        wanted = base64.b64decode(dk_b64.encode(), validate=True)
        derived = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n_s), r=int(r_s),
            p=int(p_s), dklen=len(wanted), maxmem=0,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived, wanted)


# One verifier for an address that has no account, so a sign-in with an
# unknown email spends the same scrypt work as a known one (no timing oracle
# for "is this address registered?", ASVS V2.2.1). Built once, lazily.
_DUMMY_HASH: str | None = None

def verify_password_or_dummy(password: str, encoded: str | None) -> bool:
    global _DUMMY_HASH
    if not encoded:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = hash_password("x" * PASSWORD_MIN)
        verify_password(password, _DUMMY_HASH)
        return False
    return verify_password(password, encoded)


def normalise_recovery_code(raw: str) -> str:
    """What the user typed, in the form the guest hashed it.

    The first-visit page prints the code in groups and accepts a pasted code
    with spaces or lower case; the machine hashes the upper-case letters and
    digits only (installer/first_visit.py:normalise_code). The account reset
    must read the same value, or the one code only works at HQ when typed
    without its dashes (ODL-926).
    """
    return re.sub(r"[^A-Z2-9]", "", (raw or "").upper())


def _slug_taken(con: sqlite3.Connection, slug: str) -> bool:
    """Does any tenant row name ``slug``, or was it retired by a reslug?

    ODL-1021: the draw happens inside the registration transaction, so the
    predicate sees the rows the transaction can see. ODL-1128: a reslugged
    tenant's old slug moves out of every table and stays recorded only in
    `tenant_state.detail.previous_slugs`, so the predicate consults that too
    and the old hostname is never handed out again. It is a redraw hint, not
    the guard — the UNIQUE constraints and the surrounding IntegrityError
    retry still decide a race between two registrations.
    """
    return slug_taken(con, slug)


# ------------------------------------------------------- the recovery code
#
# ODL-578, docs/product/DECISION-one-recovery-code.md §2.3 and §3.1. The
# machine mints one recovery code at the first sign-in and pushes its scrypt
# hash here; the plaintext stays on the machine, so `/forgot` verifies a
# value HQ holds. That is what makes the account reset work **with the machine
# down**. The push is signed with the Ed25519 key `heartbeat_keys` already
# registers for the slug (scripts/heartbeat.py is the other end of that wire),
# so this endpoint adds no secret and no bearer.
SCRYPT_TEXT_RE = re.compile(
    r"^scrypt\$(\d+)\$(\d+)\$(\d+)\$([A-Za-z0-9+/]+={0,2})\$([A-Za-z0-9+/]+={0,2})\Z"
)
RECOVERY_MAX = 512          # one installer string is ~90 bytes
RECOVERY_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")
RECOVERY_HEADER = "X-Odile-Signature"
FORGOT_LIMIT_ADDRESS = 5
FORGOT_LIMIT_IP = 20
FORGOT_WINDOW = 3600
MACHINE_RESET_PATH = "/first-visit/reset"


def is_scrypt_verifier(value) -> bool:
    """True for the installer's own scrypt string and for nothing else.

    `installer/first_visit.py:hash_password` writes
    `scrypt$16384$8$1$<salt>$<key>` (n=2**14, r=8, p=1, 16-byte salt, 32-byte
    key) and `app.hash_password` is byte-compatible with it, so this is the
    format the tree produces and the reset consumes. The parameter bounds keep
    a correctly signed but hostile value from making every later reset cost
    minutes of CPU.
    """
    if not isinstance(value, str) or not value or len(value) > RECOVERY_MAX:
        return False
    match = SCRYPT_TEXT_RE.match(value)
    if match is None:
        return False
    n_text, r_text, p_text, salt_text, key_text = match.groups()
    try:
        n, r, p = int(n_text), int(r_text), int(p_text)
        salt = base64.b64decode(salt_text.encode(), validate=True)
        derived = base64.b64decode(key_text.encode(), validate=True)
    except (ValueError, TypeError):
        return False
    if not (1024 <= n <= 2 ** 20) or n & (n - 1):
        return False
    if not (1 <= r <= 32) or not (1 <= p <= 16):
        return False
    return 16 <= len(salt) <= 64 and 16 <= len(derived) <= 128


def verify_ed25519(body: bytes, signature: bytes, public_key_pem: str) -> bool:
    """True when `signature` is Ed25519 over these exact bytes (openssl).

    The standard library has no Ed25519, so this is the same call
    `scripts/heartbeat.py:verify_ed25519` makes at the heartbeat receiver: the
    machine signs one wire shape and every HQ endpoint agrees on it. A
    malformed key or a missing openssl answers False rather than raising, so a
    bad request cannot take the service down.
    """
    if not isinstance(public_key_pem, str) \
            or not public_key_pem.strip().startswith("-----BEGIN PUBLIC KEY-----"):
        return False
    if len(signature) != 64:
        return False
    binary = shutil.which("openssl")
    if not binary:
        return False
    with tempfile.TemporaryDirectory(prefix="odile-recovery-") as directory:
        public = os.path.join(directory, "public.pem")
        signature_path = os.path.join(directory, "signature.bin")
        with open(public, "w", encoding="utf-8") as handle:
            handle.write(public_key_pem if public_key_pem.endswith("\n")
                         else public_key_pem + "\n")
        with open(signature_path, "wb") as handle:
            handle.write(signature)
        try:
            done = subprocess.run(
                [binary, "dgst", "-verify", public, "-signature", signature_path],
                input=body, capture_output=True,
            )
        except OSError:
            return False
    return done.returncode == 0


def decode_signature(raw: str) -> bytes:
    """The 64-byte signature in the header, or b"" when it is not one."""
    try:
        value = base64.b64decode((raw or "").strip().encode("ascii"), validate=True)
    except (ValueError, TypeError, UnicodeEncodeError):
        return b""
    return value if len(value) == 64 else b""


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _session_key() -> bytes:
    """The HMAC key for the account cookie: a 0600 file, created once.

    Not a credential a person holds and not a per-tenant secret; it only signs
    a first-party cookie, so a restart keeps every browser signed in. The file
    is read per request so a host can rotate it by replacing one file (a
    rotation ends every session, which is the intended effect).
    """
    try:
        with open(SESSION_KEY_PATH, "rb") as handle:
            key = handle.read()
        if len(key) >= 32:
            return key
    except OSError:
        pass
    parent = os.path.dirname(SESSION_KEY_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    key = secrets.token_bytes(32)
    try:
        fd = os.open(SESSION_KEY_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        with open(SESSION_KEY_PATH, "rb") as handle:
            return handle.read()
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(key)
    except OSError:
        pass
    return key


def session_value(account_id: int, epoch: int) -> str:
    """`v1.<id>.<epoch>.<mac>`: the epoch is the row's, never the cookie's."""
    body = "%s.%d.%d" % (SESSION_VERSION, int(account_id), int(epoch))
    mac = hmac.new(_session_key(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return "%s.%s" % (body, mac)


def read_session(value: str | None) -> tuple[int, int] | None:
    """(account id, epoch) from a cookie value, or None if it is forged/old.

    A non-ASCII value is malformed — a hand-edited cookie, or one a proxy
    re-encoded — and takes the same answer as a forged one. `session_value()`
    mints ASCII only, so no valid cookie carries a byte above 0x7e; without
    this check `body.encode("ascii")` raises `UnicodeEncodeError` and
    `compare_digest` raises `TypeError` on a non-ASCII mac, and either escapes
    the handler as a dropped connection instead of a 303 to `/login`.
    """
    if not value or not value.isascii():
        return None
    parts = value.strip().split(".")
    if len(parts) != 4 or parts[0] != SESSION_VERSION:
        return None
    body = ".".join(parts[:3])
    mac = hmac.new(_session_key(), body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, parts[3]):
        return None
    try:
        return int(parts[1]), int(parts[2])
    except ValueError:
        return None


def cookie_header(account_id: int, epoch: int, *, secure: bool) -> str:
    """The one first-party cookie: HttpOnly, Lax, no domain, path `/`.

    The path is `/`, not `/account`: the cookie opens every signed-in surface
    (`/account`, `/account/<slug>`, `/admin`), and `_clear_cookie()` names the
    same Path so the sign-out clears what the sign-in set.
    """
    cookie = "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000" % (
        SESSION_COOKIE, session_value(account_id, epoch))
    return cookie + ("; Secure" if secure else "")


def _clear_cookie() -> str:
    return "%s=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" % SESSION_COOKIE


def confirm_expiry(now: datetime | None = None) -> str:
    when = (now or datetime.now(timezone.utc)) + timedelta(hours=CONFIRM_TTL_HOURS)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def trial_end(start: str) -> str:
    """`trial_ends_at`: registration's instant plus 14 days, written once."""
    at = datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (at + timedelta(days=TRIAL_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")


# The brand's date form is `6 November 2026`: no ordinal, no comma
# (BRAND.md §Voice, dates and times). The month names are literal rather than
# `%B`, so the service's locale cannot change a public page.
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


def brand_date(stamp: str) -> str:
    """An ISO timestamp as the brand's date: `4 December 2026`."""
    try:
        at = datetime.strptime((stamp or "")[:10], "%Y-%m-%d")
    except ValueError:
        return stamp or ""
    return "%d %s %d" % (at.day, MONTHS[at.month - 1], at.year)


def admin_log_time(stamp: str) -> str:
    """An ISO-8601 instant as the console's operator time, in UTC.

    BRAND.md §Voice, dates and times: an operator time carries the zone and
    is UTC (`09:41 UTC`), and the sheet's only date-and-time composite is
    time-first — `03:10 UTC on 15 December 2026`. The log keeps the second
    because two actions can share a minute and the line is evidence.
    """
    try:
        at = datetime.strptime(stamp or "", "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return stamp or ""
    return "%s UTC on %d %s %d" % (at.strftime("%H:%M:%S"), at.day,
                                   MONTHS[at.month - 1], at.year)


def pinned_measurement() -> str:
    """The 96-hex launch measurement the release pin promises.

    The pin is the image's build-time expectation and the value a rebuild is
    compared with (docs/runbooks/verify.md). ODL-947 retired it from the
    email's body: the recovery kit attached to that mail prints the machine's
    own boot-report measurement, because a machine's boot legitimately differs
    from the pin (its measured command line carries the instance id, the
    address and the sealed line).
    """
    with open(os.path.join(ROOT, "odile-verify.pin"), encoding="utf-8") as handle:
        value = str(json.load(handle).get("measurement", "")).strip().lower()
    if not re.fullmatch(r"[0-9a-f]{96}", value):
        raise RuntimeError("the release pin carries no 96-hex measurement")
    return value


def queue_ready(row: sqlite3.Row, tenant: sqlite3.Row | None, *,
                measurement: str | None = None, domain: str | None = None,
                outbox: str | None = None) -> str:
    """Queue the ready email for one ready account, with no setup token.

    B-once retires the setup token from the ready email (Savio, 2026-11-20);
    the token keeps its machine-side jobs — the seed badge and the rebuild-seal
    key — and no link here carries it. The message is built in one place,
    `odilectl.claim.queue_ready_email`, from the facts sidecar, so a second
    press re-queues byte-for-byte the same message: same Date, same
    Message-ID, same body, same attachment and the same multipart boundary.
    A press after the mailer removed the `.eml` restores those same bytes
    rather than minting a new message.

    ODL-947: `measurement` is the machine's own boot-report measurement, the
    value the worker read from the machine's `/attestation` once its `/verify`
    answered. With a facts sidecar already written, the sidecar's value is the
    mail's. A sidecar that still carries the release pin is a row or a fact
    file from before this card (the mail's old value) and is re-cut from the
    machine itself; so is a legacy account with no sidecar. If the machine has
    not reported yet the press fails rather than printing the release pin as if
    it were this machine's. `domain` and `outbox` let the root worker (the
    account queue) write the same bytes from another process, with the bench's
    own suffix and queue.
    """
    slug = row["slug"]
    outbox_dir = outbox or OUTBOX
    suffix = domain or TENANT_DOMAIN
    host = "%s.%s" % (slug, suffix)
    url = "https://" + host
    value = measurement
    if value is None:
        staged = claim.ReadyOutbox(outbox_dir).facts(slug)
        staged_value = str((staged or {}).get("measurement") or "").strip().lower()
        if not staged_value or staged_value == pinned_measurement():
            # No sidecar, or one whose value is still the release pin: a row or
            # a sidecar from before this card, or facts staged at order time,
            # before the machine reported. The press reads the machine's own
            # boot-report value. If the machine has not answered, the press
            # fails rather than printing the pin as if it were this machine's.
            value = claim.machine_measurement(suffix, slug)
            if value is None:
                raise RuntimeError(
                    "the machine has not reported its measurement yet")
    return str(claim.queue_ready_email(
        outbox_dir,
        slug=slug,
        to=row["email"],
        url=url,
        measurement=value or "",
        host=host,
        ipv4=(tenant["ipv4"] if tenant is not None else row["ipv4"]),
        server_id=(tenant["server_id"] if tenant is not None
                   else row["server_id"]),
        release=(tenant["release"] if tenant is not None else None),
        at=int(time.time()),
    ))


def queue_confirm(account: dict, token: str, *, subject: str = CONFIRM_SUBJECT,
                  body: str | None = None) -> str:
    """Write the confirmation mail once per account; return its path.

    The bytes are ODL-581's template; this only fills its one `{{CONFIRM}}`
    slot with the configured account host. There is no Reply-To in alpha.0:
    `help@odile.fyi` has no reader yet (the Designer's ODL-581 nit), and a
    reply to a transactional sender is the honest default. The link is the
    only place the token travels.

    ODL-582 passes its own subject and body for a re-point: the machine
    already exists, so the registration template's "the machine is built and
    starts itself" would be false. The link, the outbox path and the 0600
    queue are unchanged, so the mailer needs one fewer new thing.
    """
    if body is None:
        with open(os.path.join(ROOT, "templates", "emails", "confirm.txt"),
                  encoding="utf-8") as handle:
            body = handle.read()
    link = "%s/confirm?t=%s" % (ACCOUNT_HOST, token)
    body = body.replace("{{CONFIRM}}", link)
    if "{{" in body:
        raise RuntimeError("the confirmation template has an unfilled slot")
    directory = os.path.join(OUTBOX, "confirm")
    os.makedirs(directory, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    path = os.path.join(directory, "%d.eml" % int(account["id"]))
    message = EmailMessage()
    message["From"] = CONFIRM_SENDER
    message["To"] = account["email"]
    message["Subject"] = subject
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(idstring="odile-confirm.%s" % account["slug"],
                                       domain="odile.fyi")
    message.set_content(body)
    fd = os.open(path + ".tmp", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(message.as_bytes())
    os.replace(path + ".tmp", path)
    return path


def queue_repoint_notice(account: dict, previous_email: str) -> str:
    """Write the notice the old address gets after a re-point; return its path.

    It is a separate directory (`<outbox>/repoint/`) because it is not a
    confirmation and carries no action: a mailer that drains `confirm/` must
    not mistake it for one. The file name carries a digest of the previous
    address, so a second re-point adds a second notice instead of replacing
    the first. A bounce on this message is a delivery event after the queue and
    cannot undo the change (the row and the admin log are committed first).
    """
    body = REPOINT_NOTICE_BODY.replace("{{DATE}}", brand_date(now_iso()))
    if "{{" in body:
        raise RuntimeError("the re-point notice has an unfilled slot")
    directory = os.path.join(OUTBOX, "repoint")
    os.makedirs(directory, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    digest = hashlib.sha256(previous_email.encode("utf-8")).hexdigest()[:12]
    path = os.path.join(directory, "%d-%s.eml" % (int(account["id"]), digest))
    message = EmailMessage()
    message["From"] = CONFIRM_SENDER
    message["To"] = previous_email
    message["Subject"] = REPOINT_NOTICE_SUBJECT
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(
        idstring="odile-repoint.%s" % account["slug"], domain="odile.fyi")
    message.set_content(body)
    fd = os.open(path + ".tmp", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(message.as_bytes())
    os.replace(path + ".tmp", path)
    return path


def queue_change_message(account: dict, *, side: str, to: str, token: str,
                         subject: str, body: str, new_email: str) -> str:
    """Write one side's change-of-address mail; return its path.

    Two messages make one pending change (ODL-962): `side="old"` goes to the
    address being left and asks it to confirm the move, `side="new"` goes to
    the address being moved to and asks it to confirm the mailbox. The path is
    `<outbox>/change/<account id>-<side>.eml`, so a second submit replaces the
    pair instead of stacking a third and fourth; the old links stop working
    because the row's token hashes were replaced, not because a file moved.

    The 0600 file, the atomic replace and the one `.eml` are `queue_confirm`'s
    discipline; the one link is the only place its token travels.
    """
    link = "%s/account/email/confirm?side=%s&t=%s" % (ACCOUNT_HOST, side, token)
    rendered = body.replace("{{CONFIRM}}", link).replace("{{NEW_EMAIL}}", new_email)
    if "{{" in rendered:
        raise RuntimeError("the change-of-address body has an unfilled slot")
    directory = os.path.join(OUTBOX, "change")
    os.makedirs(directory, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    path = os.path.join(directory, "%d-%s.eml" % (int(account["id"]), side))
    message = EmailMessage()
    message["From"] = CONFIRM_SENDER
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(
        idstring="odile-change.%s.%s" % (account["slug"], side), domain="odile.fyi")
    message.set_content(rendered)
    fd = os.open(path + ".tmp", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(message.as_bytes())
    os.replace(path + ".tmp", path)
    return path


def pending_change(con, account_id: int) -> sqlite3.Row | None:
    """The account's live pending change, or None.

    "One pending change" is the store's rule (the partial unique index on
    `email_changes`); this read adds the clock, so an expired row blocks a new
    submit no longer, and the account page stops asking for a confirmation that
    can no longer arrive.
    """
    return con.execute(
        "SELECT * FROM email_changes WHERE account_id = ? AND completed_at IS NULL"
        " AND expires_at > ? ORDER BY id DESC LIMIT 1",
        (int(account_id), now_iso()),
    ).fetchone()


def open_change(con, account_id: int) -> sqlite3.Row | None:
    """The row that is not completed — expired or not.

    The write path needs the row itself, because the partial unique index still
    holds the slot of an expired change: a submit after the 24 hours replaces
    that row in place rather than inserting a second one.
    """
    return con.execute(
        "SELECT * FROM email_changes WHERE account_id = ? AND completed_at IS NULL"
        " ORDER BY id DESC LIMIT 1", (int(account_id),)).fetchone()


def log_admin(con, actor: str, action: str, account_id: int | None = None,
              previous_email: str | None = None, new_email: str | None = None,
              detail: dict | None = None) -> int:
    """Append one line to the admin log; return its id.

    The only writer of `admin_log` in this service (ODL-965): every console
    action calls it inside its own transaction, and a route added later is
    expected to call it once on success (``tests/test_admin`` walks the
    dispatcher table for exactly that). `actor` is the signed-in admin's
    address and `created_at` is this function's own time, so no action can
    leave a line that names neither who nor when.

    The line outlives its account — `account_id` becomes NULL when the row is
    deleted — so `detail` carries `{"email": <the account's address>}`, and
    whatever an action chose with it (the delete's backup choice, ODL-964), for
    the console to name the account once the live row is gone.
    """
    if not str(actor or "").strip():
        raise ValueError("an admin log line needs an actor")
    if not str(action or "").strip():
        raise ValueError("an admin log line needs an action")
    payload = "{}" if detail is None else json.dumps(
        detail, sort_keys=True, separators=(",", ":"))
    cursor = con.execute(
        "INSERT INTO admin_log (account_id, actor, action, previous_email,"
        " new_email, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (account_id, actor, action, previous_email, new_email, payload,
         now_iso()),
    )
    return int(cursor.lastrowid)


def is_repoint(con, row: sqlite3.Row) -> bool:
    """True when this unverified row is waiting on a re-pointed address.

    The admin log is the record that the address moved; the accounts table
    grows no flag (the schema keeps the column set the privacy page lists).
    After the confirmation `email_verified_at` is set and this answers False
    even though the log line stays.
    """
    if row["email_verified_at"]:
        return False
    return con.execute(
        "SELECT 1 FROM admin_log WHERE account_id = ? AND action = ?"
        " AND new_email = ? ORDER BY id DESC LIMIT 1",
        (int(row["id"]), REPOINT_ACTION, row["email"]),
    ).fetchone() is not None


def account_for_name(con, email: str) -> sqlite3.Row | None:
    """The account a typed address names: current address first, old one second.

    Under code-only recovery the address is the account's *name* and the code
    is the credential (DECISION-one-recovery-code.md §3.3), so a re-point must
    not strand the person who still types the old address. The admin log keeps
    the previous addresses; the current address always wins, so an address
    freed by a re-point and later registered by someone else resolves to the
    new account.
    """
    row = con.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
    if row is not None:
        return row
    return con.execute(
        "SELECT a.* FROM admin_log AS l JOIN accounts AS a ON a.id = l.account_id"
        " WHERE l.action = ? AND l.previous_email = ? ORDER BY l.id DESC LIMIT 1",
        (REPOINT_ACTION, email),
    ).fetchone()


def render_register(*, state: str = "form", email: str = "",
                    error: str = "", field: str = "", consent: bool = False,
                    next_action: str = "", code: str = "",
                    open_url: str = "") -> str:
    """One page, the form and the answers a mailed link can give.

    The register form is one thing and one action (ODL-1001 §8): h1, five
    fields and the honeypot, no lede, no money notice. Each of the five fields
    owns one error slot; only the invalid field carries `aria-invalid` and the
    ARIA pair. The code field's help and the password's persistent hint are
    their controls' descriptions in every state — normal and refused — and a
    refusal appends the error to the same attribute. A message that names no
    field (a rate limit, a database failure) lands in the page's own
    `id=notice` slot, so no error is ever silent.

    A confirm answer is the h1: `used`, `used-ready`, `expired` and `invalid`
    each render one quiet way back (ODL-1001 §10). `confirm` remains only for
    the one state where a live link could not be spent — the 429 burst — and
    names the way to sign in. The typed invitation code and the address are
    re-filled on a refusal, so one wrong character costs one correction
    (ODL-967).
    """
    body = page("register.html", TITLE=html.escape(ACCOUNT_TITLES[state]),
                ROBOTS="noindex" if state != "form" else "index")
    body = ACCOUNT_BLOCK_RE.sub(
        lambda match: match.group(2) if match.group(1) == state else "", body)
    body = body.replace("{{CONFIRM_NEXT}}", CONFIRM_NEXT.get(next_action, ""))
    # The success page's window is the code's own constant, so the sentence
    # ("Follow the link within 24 hours…") cannot drift from the TTL that
    # `mint_confirmation` enforces (ODL-1047).
    body = body.replace("{{CONFIRM_TTL}}", str(CONFIRM_TTL_HOURS))
    body = body.replace(
        "{{CONFIRM_ERROR}}",
        form_err_slot(error) if error and state == "confirm" else "",
    )
    owner = field if field in ACCOUNT_FIELDS else ""
    body = body.replace(
        "{{FORM_ERROR}}",
        form_err_slot(error)
        if error and state == "form" and not owner else "",
    )
    body = body.replace("{{CONSENT_CHECKED}}", " checked" if consent else "")
    for name in ACCOUNT_FIELDS:
        hit = bool(error) and state == "form" and owner == name
        slot_id = "%s-err" % name
        # The code field always describes its help and the password its hint;
        # a refusal appends that field's error to the same one attribute.
        described = []
        if name == "code":
            described.append(CODE_HELP_ID)
        if name == "password":
            described.append(PASSWORD_HINT_ID)
        if hit:
            described.append(slot_id)
        attrs = ' aria-describedby="%s"' % " ".join(described) if described else ""
        if hit:
            attrs = ' aria-invalid="true"' + attrs
        body = body.replace("{{%s_INVALID}}" % name.upper(), attrs)
        body = body.replace(
            "{{%s_ERROR}}" % name.upper(),
            err_slot(error, slot_id) if hit else "",
        )
    body = body.replace("{{EMAIL}}", html.escape(email))
    body = body.replace("{{OPEN}}", html.escape(open_url, quote=True))
    # The typed code is a user-filled slot: it goes in last, through a
    # sentinel, so the unfilled-slot check below runs on everything else and a
    # literal {{...}} typed into the field is never read back as one of ours.
    body = body.replace("{{CODE}}", CODE_SENTINEL)
    if "{{" in body:
        raise RuntimeError("the registration page has an unfilled slot")
    return body.replace(CODE_SENTINEL, html.escape(code))


def render_account(*, title: str, body: str) -> str:
    """The sign-in seam: the account page's own paper and shell, one body.

    `/login` and `/signin` are one form, and the same seam carries a page-level
    error and the two 413 answers. The shell and the stylesheet are read from
    `web/account.html`, so the sign-in screen cannot drift from the document
    shell the rest of the first hour uses (ODL-1001 §5, §13); the state blocks,
    the record, the settings and the inserted-body marker are stripped, and the
    caller's body takes the marker's place. Deliberately small and
    server-rendered: no JavaScript, no second stylesheet.
    """
    shell = page("account.html", TITLE=html.escape(title))
    shell = ACCOUNT_STATE_RE.sub("", shell)
    shell = ACCOUNT_SIGNED_IN_RE.sub("", shell)
    shell = ACCOUNT_ACTIONS_RE.sub("", shell)
    shell = ACCOUNT_RECORD_RE.sub("", shell)
    return ACCOUNT_BODY_RE.sub(lambda match: body, shell)


def render_deleted(*, machine: bool = True) -> str:
    """The answer once the account is gone (ODL-982; ODL-1113 lede variant).

    Served from `web/account.html`, not the sign-in seam: the finished page is
    the one that carries the `::selection` pair, the embedded display face, the
    sheet's focus ring and the three icon links (docs/brand/REVIEW-t_42e7f786
    Musts 1-2). The deleted block is kept, the signed-in furniture and the
    three forms are stripped with the page's own regexes, and the way back is
    `<p class="note way">` so it stays a 44 px target.

    `machine=False` is an account whose delete ran no destroy because the
    ownership predicate was false (ODL-1111 §3): its lede is `No machine was
    linked to this account.` and never claims the recycle pool. The default
    keeps the owner's sentence verbatim.

    The session cookie is cleared in the same response, so a second press of
    the form has no session and redirects harmlessly to /login. The sentence is
    the deck's row (docs/CLAIMS.md v3.11g), not new copy.
    """
    body = page("account.html", TITLE=html.escape("Your account is deleted \u2014 Odile"))
    body = ACCOUNT_STATE_RE.sub(
        lambda match: match.group(2) if match.group(1) == "deleted" else "", body)
    body = ACCOUNT_SIGNED_IN_RE.sub("", body)
    body = ACCOUNT_ACTIONS_RE.sub("", body)
    body = ACCOUNT_RECORD_RE.sub("", body)
    body = ACCOUNT_BODY_RE.sub("", body)
    body = body.replace("{{DELETED_LEDE}}", html.escape(
        DELETED_LEDE_OWNER if machine else DELETED_LEDE_UNLINKED))
    body = body.replace("{{BACKUP_RETENTION}}", html.escape(BACKUP_RETENTION_SENTENCE))
    if "{{" in body:
        raise RuntimeError("the deleted answer has an unfilled slot")
    return body


def signin_body(*, email: str = "", error: str = "",
                action: str = "/signin", signed_out: bool = False) -> str:
    """The comp's sign-in screen: h1, one lede, two fields, one filled action.

    ODL-1001 §13. A wrong password is a form-level line under the password and
    above the button — `id=notice`, one alert, the address kept — so the retry
    is visible and nothing dead-ends; the two quiet links reach the reset and
    the register page.

    ODL-1010: `signed_out` is the landing `POST /account/signout` names
    (`/login?signed-out=1`), never a browser state. The note names this browser
    and nothing else, so it is true on every signed-in state the control renders
    on (ODL-1009 C5); a plain visit and a failed sign-in leave it False and say
    nothing about a session.
    """
    slot = form_err_slot(error) if error else ""
    invalid = ' aria-invalid="true" aria-describedby="notice"' if error else ""
    note = ('<p class="note" role="status">You are signed out of this browser.</p>'
            if signed_out else "")
    return (
        '<div class="stack">'
        "<h1>Open your account.</h1>"
        "%s"
        '<p class="lede">Your account page holds your machine\'s address and its state.</p>'
        '<form method="post" action="%s" novalidate>'
        '<label for="email">Email</label>'
        '<input id="email" name="email" type="email" value="%s" maxlength="254" '
        'autocomplete="email" inputmode="email" spellcheck="false">'
        '<label for="password">Password</label>'
        '<input id="password" name="password" type="password" minlength="%d" '
        'autocomplete="current-password"%s>'
        "%s"
        '<button type="submit">Sign in</button>'
        "</form>"
        # The one link the reset is reachable from (decision §3.1 step 1): one
        # target, 44 px, in the page's own note row.
        '<p class="note next"><a href="/forgot">Forgot your password?</a></p>'
        '<p class="note next"><a href="/register">Register</a></p>'
        "</div>"
        '<p class="foot"><a href="/">odile.fyi</a><a href="/faq">Questions</a>'
        '<a href="/privacy">Privacy</a></p>'
        % (note, html.escape(action, quote=True), html.escape(email), PASSWORD_MIN,
           invalid, slot)
    )


# Four states, one page. The block names are the row's state, not a URL: the
# unused blocks are removed on the server, so no unsubstituted slot reaches a
# browser. `confirm` is the address that is not verified yet; it wins over
# `provision_state`, which is still `unverified`.
ACCOUNT_STATE_RE = re.compile(
    r"<!--(confirm|repoint|building|ready|unlinked|failed|missing|refused|link-pending|link-changed|link-closed|deleted)-->(.*?)<!--/\1-->", re.S)
ACCOUNT_ACTIONS_RE = re.compile(r"<!--(actions)-->(.*?)<!--/actions-->", re.S)
# ODL-1113, ODL-1111 §2: the shared settings block is one markup for `ready`
# and `unlinked`; these markers keep the machine clauses when the account owns
# its machine and the unlinked replacement note when it does not.
ACCOUNT_MACHINE_ONLY_RE = re.compile(
    r"<!--machine-only-->(.*?)<!--/machine-only-->", re.S)
ACCOUNT_UNLINKED_ONLY_RE = re.compile(
    r"<!--unlinked-only-->(.*?)<!--/unlinked-only-->", re.S)
# The one record panel (ODL-1001 §7): present only where the page holds a
# machine state — confirm, building, ready. A dead link and the signed-in 404
# have no machine to name.
ACCOUNT_RECORD_RE = re.compile(r"<!--record-->(.*?)<!--/record-->", re.S)
ACCOUNT_RECORD_STATES = ("confirm", "building", "ready")
# The failed state's fallback support note belongs to the build (ODL-1011). A
# 402 or a 409 is not a repeated build failure and its one action is the retry,
# so the note is dropped there rather than naming a second action beside it.
ACCOUNT_BUILD_NOTE_RE = re.compile(
    r"<!--build-failure-->(.*?)<!--/build-failure-->", re.S)
# The sign-in/simple-answer seam inserts its body where the account page's
# state blocks sit, and every full render strips the marker.
ACCOUNT_BODY_RE = re.compile(r"<!--body-->(.*?)<!--/body-->", re.S)
# The trial line and the password note are the signed-in page's; a mailed-link
# answer renders the same paper without them (ODL-962 round 2).
ACCOUNT_SIGNED_IN_RE = re.compile(r"<!--(signed-in)-->(.*?)<!--/\1-->", re.S)
ACCOUNT_PAGE_TITLES = {
    "confirm": "Check your email \u2014 Odile",
    "repoint": "Confirm your new email \u2014 Odile",
    "building": "Building \u2014 Odile",
    "ready": "Your machine is ready \u2014 Odile",
    "unlinked": "No machine is linked \u2014 Odile",
    "failed": "The machine could not be built \u2014 Odile",
    "missing": "That page is not here \u2014 Odile",
}
# ODL-1111 §3: the deletion confirmation's lede, true only when the delete ran
# a destroy for an owned machine; the unlinked account's delete touched no
# machine, so it says no machine was linked.
DELETED_LEDE_OWNER = (
    "The machine is back in the recycle pool and its address is gone.")
DELETED_LEDE_UNLINKED = "No machine was linked to this account."

# A failed provision is three different stories (ODL-1011), and the page keeps
# them apart: the provider's code in `accounts.provision_reason` says which.
# Each case carries its title, its heading and the one lead-in sentence naming
# the one next action; the retry form below is the same `POST /account/retry`
# in all three. A 402 and a 409 are order failures, so neither may claim the
# build failed ("The 402 and 409 cases do not claim the build itself failed").
FAILURE_CASES = {
    "payment": ("The order could not be paid \u2014 Odile",
                "The order could not be paid.",
                "Trying again needs credit on our account."),
    "soldout": ("The plan is sold out right now \u2014 Odile",
                "The plan is sold out right now.",
                "Try again later."),
    "build": ("The machine could not be built \u2014 Odile",
              "The machine could not be built.",
              "The build failed. Try again."),
}
FAILURE_402_RE = re.compile(r"\b402\b")
FAILURE_409_RE = re.compile(r"\b409\b")


def failure_case(reason: str | None) -> str:
    """Which failure the row's reason records: `payment`, `soldout` or `build`.

    `provision_reason` is the provisioner's own sentence, prefixed with the
    provider's code (`create: HTTP 402: ...`); the phrase is read as well
    because a reason written by hand carries no code. Anything else — a 404
    plan error, a 500, an empty reason — is the build, which keeps ODL-978's
    copy. One reason cannot be both: the payment test runs first.
    """
    text = (reason or "").strip().lower()
    if ("insufficient account balance" in text or "payment failed" in text
            or FAILURE_402_RE.search(text)):
        return "payment"
    if "sold out" in text or FAILURE_409_RE.search(text):
        return "soldout"
    return "build"

# The account page's own actions (ODL-578, re-cut by ODL-1110): the two
# recovery-code reset links and D-16's lost-code block, both verbatim from
# docs/product/DECISION-one-recovery-code.md §4 in web/account.html — this page
# does not coin a fourth wording.
# The change-of-address form's own fields (ODL-962). They are separate from
# the delete form's so an error lands under the input it names in the right
# form: the two forms sit on one page and both ask for the password.
ACCOUNT_EMAIL_FIELDS = ("new_email", "current_password")
# The delete form's own fields (ODL-982): the account's address typed exactly
# and the password again. Their names are their own, for the same reason the
# email form's are: two forms on one page, one error slot each.
ACCOUNT_DELETE_FIELDS = ("delete_email", "delete_password")


def tenant_tls(con: sqlite3.Connection, slug: str) -> dict | None:
    """The last certificate fact the machine reported, or None (v3.13).

    `facts.tls` on the signed heartbeat is stored by the receiver in
    `heartbeat_tls`, one row per slug. A database that predates the table has
    none; the account page then says the machine has not reported it.
    """
    try:
        row = con.execute(
            "SELECT host, sha256, at, received_at FROM heartbeat_tls WHERE slug = ?",
            (slug,)).fetchone()
    except sqlite3.Error:
        return None
    return dict(row) if row is not None else None


def certificate_line(tls: dict | None, slug: str) -> str:
    """The account page's certificate sentence: the pin, its host, its age.

    The host must be the tenant's own `<slug>.<domain>`: a beat that named
    another host is not this machine's certificate. The value is escaped and
    the time is the machine's `at` (when it computed the digest), never the
    server's clock — the page says "reported", not "current" (ADR-backup §7.4).
    """
    if not tls:
        return "The machine has not reported it yet."
    host = str(tls.get("host") or "")
    expected = "%s.%s" % (slug, TENANT_DOMAIN)
    digest = str(tls.get("sha256") or "")
    at = tls.get("at")
    if host != expected or not digest.startswith("sha256:"):
        return "The machine has not reported it yet."
    moment = datetime.fromtimestamp(int(at), timezone.utc)
    # A9's approved clause ("the machine reports it, and a renewal changes it")
    # with the report's own time as the value: the page says "reports", never
    # "current", and claims_lint cannot see a Python string, so the sentence is
    # the deck's, not a new one (Brand review, t_6b4d8cc5 Should 2).
    return ('<span class="fingerprint">%s</span><br>'
            '<span class="note">The machine reports it at %s UTC on %d %s %d, '
            'and a renewal changes it.</span>'
            % (html.escape(digest), moment.strftime("%H:%M"), moment.day,
               ("January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December")[moment.month - 1],
               moment.year))


def account_state(row: sqlite3.Row, *, repointed: bool = False) -> str:
    """The one state the page shows, from the account row and the admin log.

    `repointed` distinguishes the two unverified states: a fresh registration
    is told to check its email, and an account whose address an admin moved is
    told to confirm the new address. Both are `email_verified_at IS NULL`.
    """
    if not row["email_verified_at"]:
        return "repoint" if repointed else "confirm"
    state = row["provision_state"]
    if state in ("unverified", "queued", "building"):
        return "building"
    return "ready" if state == "ready" else "failed"


def render_account_page(row: sqlite3.Row, tenant: sqlite3.Row | None = None,
                        state: str | None = None, *, tls: dict | None = None,
                        error: str = "",
                        field: str = "", repointed: bool = False,
                        email_change: str | None = None,
                        form: str = "", owns_machine: bool = False) -> str:
    """The finished account page, server-rendered from the account and tenant.

    The machine's address and IPv4 come from the tenant row (the record of the
    machine); the state and the trial come from the account row (the person's
    record). The trial line is one date in the brand's form, read from
    `trial_ends_at`; there is no clock and no countdown. No JavaScript, no
    third-party request. `state="missing"` renders the signed-in 404: the same
    paper page, one way back to `/account`, no machine named.

    ODL-578 adds the account's own actions: the code reset (`/forgot`) and the
    machine's reset, with the lost-code block (D-16) in the delete section.
    The two reset links name the machine, so the `failed` state (which names
    no machine, ODL-583) and the signed-in 404 drop them; the lost-code block
    carries no machine name. ODL-1113 moves the shared actions block out of
    the `<!--ready-->` state once and renders it for `ready` and `unlinked`
    only (ODL-1111 §2): `state != "missing"` also rendered it on confirm,
    repoint, building and failed once the block sat outside the states.

    ODL-1113: `owns_machine` is the caller's `account_owns_machine` answer; a
    `ready` row whose predicate is false renders the `unlinked` state instead
    (ODL-1111), so no machine URL, report link or reset link reaches the page.
    Callers pass the predicate result (fail-closed default False).

    ODL-962 adds the change of address under those actions. `email_change` is
    `"pending"` while both inboxes still have to confirm, or the new address
    when the move has just landed — the one line the browser that made the
    second confirmation sees. `form` says which of the page's forms owns a
    page-level error (a rate limit), so it lands beside the form that spent it.

    ODL-1011 adds the failure's own reason: a `failed` row renders
    `provision_reason` (the provider's sentence, HTML-escaped) under one
    lead-in sentence, and `FAILURE_CASES` picks the heading and the one next
    action from the provider's code, so a 402, a 409 and a build failure are
    three pages instead of one. The retry form is the same on all three.
    """
    state = state or account_state(row, repointed=repointed)
    if state == "ready" and not owns_machine:
        state = "unlinked"
    failure = failure_case(row["provision_reason"]) if state == "failed" else "build"
    title = FAILURE_CASES[failure][0] if state == "failed" else ACCOUNT_PAGE_TITLES[state]
    reason = (row["provision_reason"] or "").strip()
    slug = row["slug"]
    # ODL-1113: the unlinked state owns no machine, so no host is built for
    # it; every other state keeps the machine host the page already printed.
    host = "" if state == "unlinked" else "%s.%s" % (slug, TENANT_DOMAIN)
    ipv4 = (tenant["ipv4"] if tenant is not None and tenant["ipv4"] else row["ipv4"]) or ""
    body = page("account.html", TITLE=html.escape(title))
    body = ACCOUNT_STATE_RE.sub(
        lambda match: match.group(2) if match.group(1) == state else "", body)
    body = ACCOUNT_SIGNED_IN_RE.sub(lambda match: match.group(2), body)
    body = ACCOUNT_ACTIONS_RE.sub(
        lambda match: match.group(2) if state in ("ready", "unlinked") else "",
        body)
    body = ACCOUNT_MACHINE_ONLY_RE.sub(
        lambda match: match.group(1) if state == "ready" else "", body)
    body = ACCOUNT_UNLINKED_ONLY_RE.sub(
        lambda match: match.group(1) if state == "unlinked" else "", body)
    body = ACCOUNT_RECORD_RE.sub(
        lambda match: match.group(1) if state in ACCOUNT_RECORD_STATES else "",
        body)
    body = ACCOUNT_BUILD_NOTE_RE.sub(
        lambda match: match.group(1) if failure == "build" else "", body)
    body = ACCOUNT_BODY_RE.sub("", body)
    if email_change == "pending":
        notice = '<p class="note" role="status">%s</p>' % CHANGE_PENDING
    elif email_change:
        notice = ('<p class="note" role="status">Your email is changed to'
                  ' <strong>%s</strong>.</p>' % html.escape(email_change))
    else:
        notice = ""
    values = {
        "EMAIL": html.escape(row["email"]),
        "MACHINE": html.escape(host),
        "TLS": certificate_line(tls, slug),
        "IPV4": html.escape(ipv4),
        "REPORT": html.escape("https://%s/verify" % host, quote=True),
        "OPEN": html.escape("https://%s/login" % host, quote=True),
        "TRIAL": html.escape(brand_date(row["trial_ends_at"])),
        # ODL-1011: the failure's heading and its one next action come from
        # the provider's code, and the provider's own sentence is rendered
        # under one lead-in sentence. It is provider text, so it is escaped;
        # an empty reason leaves the line out, not the case's copy.
        "FAILED_TITLE": html.escape(FAILURE_CASES[failure][1]),
        "FAILED_LEDE": html.escape(FAILURE_CASES[failure][2]),
        "FAILED_REASON": (
            '<p class="note">This is the reason we recorded: <q>%s</q></p>'
            % html.escape(reason)
            if state == "failed" and reason else ""),
        # A failed build has no machine to reset, and the state must not name
        # one (ODL-583); the link is dropped, not the whole block. ODL-1113:
        # the unlinked state owns no machine, so its settings block prints no
        # machine reset link either.
        "MACHINE_RESET_LINK": "" if state in ("failed", "missing", "unlinked") else
        '<p class="note"><a href="https://%s%s">Reset the sign-in on your machine</a></p>'
        % (html.escape(host, quote=True), MACHINE_RESET_PATH),
    }
    owner = field if field in (ACCOUNT_EMAIL_FIELDS
                               + ACCOUNT_DELETE_FIELDS) else ""
    page_level = bool(error) and not owner
    values["EMAIL_CHANGE_FORM_ERROR"] = (
        err_slot(error, "account-email-err")
        if page_level and form == "email" else "")
    values["ACCOUNT_DELETE_ERROR"] = (
        err_slot(error, "account-delete-err")
        if page_level and form == "delete" else "")
    # A page-level refusal for a state action (the resend's 429) has no form
    # section to sit beside, so it lands above that state's action — the comp's
    # one form-level slot, `id=notice` (ODL-1001 §17).
    values["STATE_ERROR"] = form_err_slot(error) if page_level and form == "state" else ""
    values["BACKUP_RETENTION"] = html.escape(BACKUP_RETENTION_SENTENCE)
    values["EMAIL_CHANGE_NOTICE"] = notice
    for name in ACCOUNT_EMAIL_FIELDS + ACCOUNT_DELETE_FIELDS:
        hit = bool(error) and field == name
        slot_id = "%s-err" % name
        values["%s_INVALID" % name.upper()] = (
            ' aria-invalid="true" aria-describedby="%s"' % slot_id if hit else "")
        values["%s_ERROR" % name.upper()] = err_slot(error, slot_id) if hit else ""
    for key, value in values.items():
        body = body.replace("{{%s}}" % key, value)
    if "{{" in body:
        raise RuntimeError("the account page has an unfilled slot")
    return body


# The three answers a mailed change-of-address link can give when the browser
# is not the account's own (ODL-962). They are the account page's own paper and
# display face — `web/account.html`, `::selection` and the embedded Cormorant
# included — with the signed-in furniture (the trial line and the forms)
# removed. Each answer is one heading and its detail; no answer repeats its
# heading in the sentence below it.
CHANGE_TITLES = {
    "pending": "Confirm the change \u2014 Odile",
    "changed": "Your email is changed \u2014 Odile",
    "closed": "Confirm the change \u2014 Odile",
}


def render_change(*, state: str, new_email: str = "") -> str:
    """One page for a confirmation link opened outside the account's browser.

    The signed-in copy of each answer is the account page itself (the pending
    note or the success line); this is the same page — its paper, its
    `::selection` pair and its embedded display face — without the trial line
    and the two forms, so a link opened on a phone still says what happened in
    the account's own type. No JavaScript.
    """
    key = "link-%s" % state
    body = page("account.html", TITLE=html.escape(CHANGE_TITLES[state]))
    body = ACCOUNT_STATE_RE.sub(
        lambda match: match.group(2) if match.group(1) == key else "", body)
    body = ACCOUNT_SIGNED_IN_RE.sub("", body)
    body = ACCOUNT_ACTIONS_RE.sub("", body)
    body = ACCOUNT_RECORD_RE.sub("", body)
    body = ACCOUNT_BODY_RE.sub("", body)
    body = body.replace("{{TLS}}", "")
    body = body.replace("{{NEW_EMAIL}}", html.escape(new_email))
    body = body.replace("{{CHANGE_PENDING}}", CHANGE_PENDING)
    body = body.replace("{{CHANGE_CLOSED}}", CHANGE_CLOSED)
    if "{{" in body:
        raise RuntimeError("the change answer has an unfilled slot")
    return body


# The cross-site form refusal (ODL-978's nit-later card). Every guarded POST in
# this service refuses another site's origin with 403 before it reads a field,
# so nothing is written; what the handler answers is this page instead of a bare
# `text/plain` line — the only undesigned answer left on a form. The paper and
# the way back are the account page's own: a heading that names the refusal, one
# sentence, and the page whose form was refused.
REFUSAL_TITLE = "That form came from another site \u2014 Odile"
# The page each guarded form belongs to, and the one action on its refusal.
# `/login` and `/signin` are one form under two names; the console's four
# routes are that page's forms.
REFUSAL_BACK = {
    "signin": ("/login", "Go to sign in"),
    "forgot": ("/forgot", "Go to the reset page"),
    "account": ("/account", "Go to your account"),
    "admin": ("/admin", "Go to the console"),
}


def render_refusal(*, back: str, label: str) -> str:
    """The one 403 body for a form POST whose Origin is another site.

    Built from `web/account.html` the way a mailed-link answer is: the same
    paper, the signed-in furniture and the forms removed, and only the
    `refused` block kept. The two slots are the link back to the page whose
    form was refused, so the answer always names a way forward. No JavaScript.
    """
    body = page("account.html", TITLE=html.escape(REFUSAL_TITLE))
    body = ACCOUNT_STATE_RE.sub(
        lambda match: match.group(2) if match.group(1) == "refused" else "", body)
    body = ACCOUNT_SIGNED_IN_RE.sub("", body)
    body = ACCOUNT_ACTIONS_RE.sub("", body)
    body = ACCOUNT_RECORD_RE.sub("", body)
    body = ACCOUNT_BODY_RE.sub("", body)
    body = body.replace("{{REFUSAL_BACK}}", html.escape(back, quote=True))
    body = body.replace("{{REFUSAL_LABEL}}", html.escape(label))
    if "{{" in body:
        raise RuntimeError("the refusal has an unfilled slot")
    return body


# The account reset (ODL-578). The page copy is docs/product/DECISION-one-
# recovery-code.md §3.1 and §5 and lives in web/forgot.html; this module owns
# the two strings the handler has to compare or answer. Nothing here is mailed:
# a code-only reset sends nothing, by decision.
FORGOT_TITLES = {
    "form": "Reset your account password \u2014 Odile",
    "done": "Your account password is changed \u2014 Odile",
}
FORGOT_MISMATCH = "That email and recovery code do not match."
FORGOT_RATE = "Too many attempts. Try again in an hour."
FORGOT_FIELDS = ("email", "code", "password", "password2")
FORGOT_BLOCK_RE = re.compile(r"<!--(form|done)-->(.*?)<!--/\1-->", re.S)
# ODL-1113: the done page's machine sentences and its reset link. When the
# account does not own a live machine the render gets no `machine_reset` URL,
# and both the "your machine's sign-in did not change" lede and the link
# paragraph are dropped together — the page names no machine and prints no
# link. `web/forgot.html` is not in this card's touches, so the template's
# exact done-block markup is matched here.
FORGOT_MACHINE_DONE_RE = re.compile(
    r'<div role="status">\s*'
    r'<p class="lede">Your machine\'s sign-in did not change; reset it on the '
    r'machine with the same code\.</p>\s*'
    r'</div>\s*'
    r'<p class="note next"><a href="\{\{MACHINE_RESET\}\}">'
    r'Reset the sign-in on your machine</a></p>\s*')


def render_forgot(*, state: str = "form", email: str = "", error: str = "",
                  field: str = "", machine_reset: str = "") -> str:
    """One page, two states: the form and the success page.

    The wrong email-or-code is one message for two fields, so it is not a
    summary over the form: it renders under the recovery-code input (the value
    the reader has to correct) and both `#email` and `#code` carry the ARIA
    pair pointing at it, like /signin's own pair error. The two shape errors
    stay on the field they name, like every other form in this service.
    """
    body = page("forgot.html", TITLE=html.escape(FORGOT_TITLES[state]),
                ROBOTS="noindex")
    body = FORGOT_BLOCK_RE.sub(
        lambda match: match.group(2) if match.group(1) == state else "", body)
    pair_error = bool(error) and state == "form" and field not in FORGOT_FIELDS
    body = body.replace(
        "{{FORM_ERROR}}", form_err_slot(error) if pair_error else "")
    for name in FORGOT_FIELDS:
        hit = bool(error) and state == "form" and field == name
        slot_id = "%s-err" % name
        described = slot_id if hit else (
            "notice" if pair_error and name in ("email", "code") else "")
        body = body.replace(
            "{{%s_INVALID}}" % name.upper(),
            ' aria-invalid="true" aria-describedby="%s"' % described
            if described else "",
        )
        body = body.replace(
            "{{%s_ERROR}}" % name.upper(),
            err_slot(error, slot_id) if hit else "",
        )
    if machine_reset:
        body = body.replace("{{MACHINE_RESET}}",
                            html.escape(machine_reset, quote=True))
    else:
        body = FORGOT_MACHINE_DONE_RE.sub("", body)
        body = body.replace("{{MACHINE_RESET}}", "")
    # The address goes in last, so a literal `{{...}}` typed into the field is
    # never read back as a slot of ours (the ODL-457 rule).
    return body.replace("{{EMAIL}}", html.escape(email, quote=True))


# The console (ODL-582), its first action. The page is admin-only; the
# forbidden state is the same paper with one way back. `allowed` and
# `forbidden` are the two blocks in web/admin.html.
ADMIN_BLOCK_RE = re.compile(r"<!--(allowed|forbidden)-->(.*?)<!--/\1-->", re.S)
ADMIN_TITLES = {
    "allowed": "The console \u2014 Odile",
    "forbidden": "Not here \u2014 Odile",
    # ODL-1034: one title per view, so a bookmark names the view it holds.
    "accounts": "Accounts \u2014 The console",
    "invitations": "Invitations \u2014 The console",
    "log": "Log \u2014 The console",
    "detail": "Account \u2014 The console",
    "missing": "No account \u2014 The console",
}
ADMIN_ERRORS = {
    "no-account": "No account has that email.",
    "same": "That is already the account's email.",
    "taken": "That email already has an account.",
    "shape": "That doesn't look like an email address.",
}

# The delete action (ODL-964, re-cut by ODL-982). The console and the account
# page run the same `odilectl destroy` a human runs, as root, because the
# provider, Cloudflare and NEAR AI credentials are 0600 root under /root/.odile
# and odile.service is uid odile. The sudoers rule is one program and one verb
# (deploy/console/odile-delete.sudoers). A backup the survey records is kept
# 30 days, then the daily timer deletes it; the machine is released to the
# recycle pool, never terminated. The page's own slot names are here so the
# render and the handler cannot drift from the template.
DELETE_ACTION = "delete"
DELETE_CHOICES = ("keep30",)
DELETE_NOTICES = {
    "keep30": ("Deleted. The machine is back in the recycle pool, its DNS name and "
               "NEAR AI key are gone, and the encrypted backup is deleted by the "
               "daily timer after {purge_after}."),
}
# ODL-1035: the two-state confirmation. `_admin_delete` reads the destroyed
# row's `detail.backup` after the destroy and uses this sentence unless the
# survey recorded a backup (`status == "reported"`); `no_backup` and
# `no_heartbeat` both mean no copy exists, so there is no timer date to name.
DELETE_NO_BACKUP_NOTICE = (
    "Deleted. The machine is back in the recycle pool, its DNS name and NEAR AI "
    "key are gone. No backup was recorded for this machine, so nothing is kept "
    "and there is nothing to restore."
)
# The sentence the account page and the console carry (Savio's 2026-12-01
# answer, v3.11g; qualified 2026-12-08 by ODL-1036 and the deck's v3.13a row).
# The measured `no_backup` delete (odl-69f886) can happen at hour 2, before a
# machine ever had a backup, so the row says "if there is one". One string, so
# the surfaces cannot drift.
BACKUP_RETENTION_SENTENCE = (
    "When your account is deleted, the encrypted backup, if there is one, is "
    "kept 30 days, then deleted. Odile can delete it, not read it."
)
# The one root verb, as argv: no shell, so no argument the console builds can
# become a second command. `ODILE_DESTROY_CMD` is the operator's seam (and the
# test's): argv, split on whitespace, never a shell string.
DESTROY_CMD_ENV = "ODILE_DESTROY_CMD"
DESTROY_COMMAND = ("sudo", "-n", "/usr/bin/python3", "-m", "odilectl", "destroy")
DESTROY_TIMEOUT = 1800.0

# Every console action is one POST route under /admin. This table is the one
# list the router, `tests/test_admin`'s route walk and the next action read: a
# route that leaves it out is not reachable, and one that joins it without
# calling `log_admin` on success fails the walk (ODL-965).
ADMIN_POST_ROUTES = {
    "/admin/repoint": "_admin_repoint",
    "/admin/delete": "_admin_delete",
    # ODL-966: mint one invitation code, and revoke one that is outstanding.
    # The two code actions act on a code, not on an account, so their log
    # lines carry `account_id` NULL and the prefix in `detail`.
    "/admin/codes": "_admin_codes",
    "/admin/codes/revoke": "_admin_codes_revoke",
}

def destroy_command() -> list[str]:
    """The argv the console runs for a delete: `odilectl destroy`, as root.

    `ODILE_DESTROY_CMD` replaces it whole (argv, split like a shell line), for
    a host whose paths differ and for the tests, which point it at a fixture
    that records its own arguments and answers the destroy's JSON.
    """
    override = (os.environ.get(DESTROY_CMD_ENV) or "").strip()
    if override:
        return shlex.split(override)
    return list(DESTROY_COMMAND)


def run_destroy(slug: str, choice: str) -> dict:
    """Run the destroy for one slug; return its facts, never raise.

    The answer is `{"ok", "exit", "payload", "error"}`. `--json` is what the
    console reads: on success the report's object (whose `purged` or
    `purge_failed` carries the backup's outcome), on failure the CLI's one
    error object, whose sentence names the step that failed and the provider's
    own reason. A process that cannot be started, or that exits without a JSON
    object, is a failure with the text it printed.
    """
    argv = [
        *destroy_command(), slug, "--skip-export", "--copy-is-backup",
        "--backup-choice", choice, "--apply", "--json",
    ]
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=DESTROY_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {"ok": False, "exit": None, "payload": None,
                "error": "The destroy did not run: %s" % error}
    payload = None
    try:
        parsed = json.loads(done.stdout.strip() or "null")
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        payload = parsed
    if payload is not None and done.returncode == 0 and payload.get("ok") is not False:
        return {"ok": True, "exit": done.returncode, "payload": payload, "error": None}
    reason = None
    if payload is not None and isinstance(payload.get("error"), str):
        reason = payload["error"]
    if not reason:
        text = (done.stderr or done.stdout or "").strip().splitlines()
        reason = text[-1] if text else "the destroy exited %s without a reason" % done.returncode
    return {"ok": False, "exit": done.returncode, "payload": payload, "error": reason}


def _admin_log_account(entry) -> str:
    """The account a log line names: the live row, else the detail's address.

    A line outlives its account (`account_id` is NULL after the delete), so
    the address the action wrote into `detail` is what the console shows; a
    line written before ODL-965 carries no detail and falls back to the two
    address columns, so an older re-point still reads as it did.
    """
    if entry["account_email"]:
        return entry["account_email"]
    try:
        detail = json.loads(entry["detail"] or "{}")
    except (TypeError, ValueError):
        detail = {}
    if isinstance(detail, dict) and isinstance(detail.get("email"), str):
        return detail["email"]
    return entry["previous_email"] or entry["new_email"] or ""


def keys_usage_path() -> str:
    """The snapshot the page reads: the environment's path, else the timer's."""
    return os.environ.get(KEYS_USAGE_ENV) or KEYS_USAGE_DEFAULT


def nano_usd(nano) -> str | None:
    """Nano-USD as the provider prints it (`$0.011749728`), trimmed.

    Nine decimals is the unit the provider bills in (`scale: 9`), so no digit
    of its figure is lost: the console's own Usage/Limit column reads
    `$0.011749728 / $10` for the same key, and eight decimals would print
    `$0.01174973`. Trailing zeros go, so a cap of ten dollars is `$10`.
    """
    if not isinstance(nano, int) or isinstance(nano, bool):
        return None
    whole, fraction = divmod(nano, 1_000_000_000)
    text = ("$%d.%09d" % (whole, fraction)).rstrip("0").rstrip(".")
    return text or "$0"


def read_keys_usage(path: str | None = None, now: float | None = None) -> dict:
    """The provider's last read, and whether it is fresh enough to trust.

    A missing file, malformed JSON, a missing or unreadable `fetched_at`, or a
    timestamp older than fifteen minutes is `fresh: False` with whatever time
    the file names. The caller renders that as `unknown — last read HH:MMZ`;
    it never becomes a zero. A future timestamp (a clock that stepped back) is
    stale too, because a read from the future cannot be the last five minutes.
    """
    empty = {"fresh": False, "fetched_at": None, "last_read": None,
             "org": None, "keys": {}}
    chosen = path or keys_usage_path()
    try:
        with open(chosen, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError):
        return empty
    if not isinstance(document, dict):
        return empty
    fetched = document.get("fetched_at")
    if not isinstance(fetched, str) or len(fetched) < 20 or fetched[10] != "T":
        return empty
    try:
        epoch = datetime.strptime(
            fetched, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return empty
    moment = time.time() if now is None else now
    age = moment - epoch
    fresh = 0 <= age <= KEYS_USAGE_STALE_SECONDS
    keys = {}
    for entry in document.get("keys") or []:
        if isinstance(entry, dict) and isinstance(entry.get("prefix"), str):
            keys[entry["prefix"]] = entry
    org = document.get("org")
    return {
        "fresh": fresh,
        "fetched_at": fetched,
        "last_read": fetched[11:16] + "Z",
        "org": org if isinstance(org, dict) else None,
        "keys": keys,
    }


def _row_field(row, name: str):
    """One name out of a sqlite3.Row or a plain mapping, absent as `None`."""
    try:
        keys = row.keys()
    except AttributeError:
        return None
    return row[name] if name in keys else None


def account_owns_machine(con, row, tenant=None, spine=None) -> bool:
    """True only when this account is still the person the machine belongs to.

    ODL-1112: the delete routes destroy a machine only for its owner; ODL-1113
    reads the same predicate on every account-facing surface that would print
    a machine URL, a machine fact or a machine reset link. All of these must
    hold: the account is `ready` with a non-empty `server_id`; a `tenants` row
    for the account's slug exists, names that same `server_id` and has not
    churned; and, when the `tenant_state` spine table exists, its row for the
    slug exists, is live (not invited, claimed, provisioning or destroyed) and
    carries the `account` role — read from `tenant_state.role` when the column
    exists, otherwise the default `account`. A database with no `tenant_state`
    table is not a failure: the `tenants` clauses decide. Accepts `sqlite3.Row`
    or plain mapping rows; `tenant` and `spine` let a caller pass rows it has
    already read (ODL-1113). One predicate, never a second copy.
    """
    if _row_field(row, "provision_state") != "ready":
        return False
    server_id = _row_field(row, "server_id")
    if not isinstance(server_id, str) or not server_id:
        return False
    slug = _row_field(row, "slug")
    if not isinstance(slug, str) or not slug:
        return False
    if tenant is None:
        tenant = con.execute(
            "SELECT * FROM tenants WHERE slug = ?", (slug,)).fetchone()
    elif _row_field(tenant, "slug") not in (None, slug):
        return False
    if tenant is None:
        return False
    tenant_server_id = _row_field(tenant, "server_id")
    if tenant_server_id is None or tenant_server_id != server_id:
        return False
    if _row_field(tenant, "state") == "churned":
        return False
    spine_exists = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table'"
        " AND name = 'tenant_state'").fetchone()
    if spine_exists is None:
        return True
    if spine is None:
        spine = con.execute(
            "SELECT * FROM tenant_state WHERE slug = ?", (slug,)).fetchone()
    elif _row_field(spine, "slug") not in (None, slug):
        return False
    if spine is None:
        return False
    if _row_field(spine, "state") in (
            "invited", "claimed", "provisioning", "destroyed"):
        return False
    columns = {info[1] for info in con.execute("PRAGMA table_info(tenant_state)")}
    role = _row_field(spine, "role") if "role" in columns else "account"
    return role == "account"


# The invitation code (ODL-966). A7's exit criteria 1 and 4: a code is minted
# in the console, handed out by hand, and dies `days` after the mint unless it
# is redeemed or revoked first.
#
# The alphabet drops the four characters a reader confuses when copying a code
# by hand — 0/O and 1/I — and the code is shown as one block, so a hyphen is
# only a typed separator and never a character. Normalisation strips spaces and
# hyphens and uppercases before hashing, so a code typed back with a hyphen or
# in lower case still finds its row.
#
# ODL-1002 (Product Lead, 2026-12-04T05:05Z; display change 2026-12-04T13:22Z):
# six characters, 30 bits, shown `ABCDEF`. Four characters is 20 bits and
# near-certain to be hit inside the 14-day life at a thousand rotating IPs; six
# is the alpha's floor. The length is set explicitly. `INVITATION_PREFIX` is
# two: the console's `code_prefix` identifier keeps four of the six characters
# out of the store. The 1,024-value prefix space is the named alpha.1 trigger,
# not this card's change.
INVITATION_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
INVITATION_LENGTH = 6
INVITATION_PREFIX = 2
INVITATION_DAYS = 14
INVITATION_DAYS_MIN = 1
INVITATION_DAYS_MAX = 30
INVITATION_SHOWN_ONCE = "This is the only time the code is shown."
INVITATION_DAYS_ERROR = "Use a whole number of days between 1 and 30."
INVITATION_UNKNOWN = "No invitation code has that prefix."
INVITATION_REVOKED = "The code %s is revoked."
INVITATION_REDEEMED = "The code %s was redeemed; it cannot be revoked."
INVITATION_EXPIRED = "The code %s expired at %s; it cannot be revoked."
# One sentence for every bad code — unknown, revoked, expired or already
# redeemed — so `/register` cannot be asked which of the four a code is
# (ODL-967).
INVITATION_INVALID = "That invitation code is not valid, or it has been used."
MINT_ACTION = "mint"
REVOKE_ACTION = "revoke"


def iso_stamp(moment: datetime) -> str:
    """One instant as the store's canonical UTC text (`2026-12-13T12:00:00Z`)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalise_invitation_code(raw) -> str:
    """A typed code as it is stored: spaces and hyphens gone, uppercased."""
    return re.sub(r"[\s-]+", "", str(raw or "")).upper()


def hash_invitation_code(raw) -> str:
    """The SHA-256 of the normalised code — the only form the store keeps."""
    return hashlib.sha256(
        normalise_invitation_code(raw).encode("ascii", "replace")).hexdigest()


def format_invitation_code(normalised: str) -> str:
    """A normalised code as the one block a person reads and types (`ABCDEF`)."""
    return normalised


def new_invitation_code() -> tuple[str, str, str]:
    """(the plaintext as shown, the stored hash, the stored prefix).

    `secrets` decides the code, so a mint cannot be predicted from another
    code's date. The code is six characters shown as one block (`ABCDEF`); the
    prefix is its first two characters, so the console's unique `code_prefix`
    names a code without storing four of its six characters in plaintext
    (ODL-1002).
    """
    normalised = "".join(secrets.choice(INVITATION_ALPHABET)
                         for _ in range(INVITATION_LENGTH))
    return (format_invitation_code(normalised),
            hashlib.sha256(normalised.encode("ascii")).hexdigest(),
            normalised[:INVITATION_PREFIX])


def invitation_days(raw) -> int | None:
    """The mint's optional `days` field: blank is the default, else 1-30.

    `None` means the field itself is wrong, so the console answers a field
    error and mints nothing. A value the store's CHECK would refuse is refused
    here, before any write.
    """
    text = str(raw or "").strip()
    if not text:
        return INVITATION_DAYS
    try:
        days = int(text, 10)
    except ValueError:
        return None
    if INVITATION_DAYS_MIN <= days <= INVITATION_DAYS_MAX:
        return days
    return None


def code_state(row, now: datetime | None = None) -> str:
    """The one place the four states are decided, from the row and the clock.

    `redeemed` wins because the account the code created is the strongest fact
    the row can carry; then `revoked`; then `expired`, which is `expires_at <=
    now` computed on every read — never a sweep, so the list and the
    registration gate cannot disagree about a code. Both sides of the
    comparison are the store's canonical 20-character UTC text, which sorts
    chronologically, so the comparison is the instant's.
    """
    if _row_field(row, "redeemed_at"):
        return "redeemed"
    if _row_field(row, "revoked_at"):
        return "revoked"
    expires = str(_row_field(row, "expires_at") or "")
    moment = now if now is not None else datetime.now(timezone.utc)
    if expires and expires <= iso_stamp(moment):
        return "expired"
    return "outstanding"


def invitation_code_row(con, raw):
    """The row a typed code names, whatever state it is in, or None.

    The lookup is by the normalised code's SHA-256 alone, so a code typed
    with another grouping, or in lower case, still finds its row; the state is
    then `code_state`'s answer, read from the row and the clock (ODL-967).
    """
    return con.execute(
        "SELECT * FROM invitation_codes WHERE code_hash = ?",
        (hash_invitation_code(raw),)).fetchone()


def consume_invitation_code(con, code_id: int, account_id: int, stamp: str,
                            email: str) -> bool:
    """Spend a code in the caller's transaction; True when this write won.

    The whole of the one-code-one-account rule is this WHERE clause: a row is
    spendable only while it is unredeemed, unrevoked and unexpired, so the
    `rowcount` is 1 for exactly one writer even when two posts with one code
    run at the same instant. A loser reads 0 and its caller rolls the whole
    transaction — the tenant row, the account row, the event — back.
    `detail` keeps the redeemer's address, so a code outlives its account
    (`ON DELETE SET NULL`) and still names who it let in.
    """
    cur = con.execute(
        "UPDATE invitation_codes"
        " SET redeemed_by_account_id = ?, redeemed_at = ?,"
        " detail = json_object('email', ?)"
        " WHERE id = ? AND redeemed_by_account_id IS NULL"
        " AND revoked_at IS NULL AND expires_at > ?",
        (account_id, stamp, email, code_id, stamp))
    return cur.rowcount == 1


def _code_redeemer(code) -> str:
    """The address a redeemed code created: the live account, else the detail.

    A code outlives its account (`ON DELETE SET NULL`), so a redeemed code
    whose row is gone still names who it let in when the redemption wrote the
    address into `detail`; an unredeemed code has no redeemer and shows an em
    dash.
    """
    live = _row_field(code, "account_email")
    if live:
        return str(live)
    try:
        detail = json.loads(_row_field(code, "detail") or "{}")
    except (TypeError, ValueError):
        detail = {}
    if isinstance(detail, dict) and isinstance(detail.get("email"), str):
        return detail["email"]
    return "\u2014"


def machine_state(row) -> tuple[str, bool]:
    """The Machine cell's first line, and whether the row is a live machine.

    The first line answers "is there a machine, and where is it": the order
    queue's word while a machine is being ordered (`unverified`, `queued`,
    `building`) or after a failed order (`failed`), and the tenant record's
    word once the account says `ready` — that record is the machine, so the
    line carries the tenant's state and expiry, or `not bound` when the tenant
    row does not name the account's own machine (no row, no id, a different
    id). Nothing here reads the provider: `tenants.state` is the boot
    record's word and `tenants.server_id` is the machine the tenant row holds.

    A row is live exactly when the tenant record is `active` and names the
    account's machine, with or without an expiry instant — the instant decides
    whether the line can print a date, not whether the machine is live. The
    live count and the page's own lines are past the same function, so the
    summary cannot drift from the rows.
    """
    state = _row_field(row, "provision_state") or ""
    server = _row_field(row, "server_id")
    tenant_state = _row_field(row, "tenant_state")
    tenant_server = _row_field(row, "tenant_server_id")
    expires = _row_field(row, "tenant_expires_at")
    if state == "unverified":
        return "\u2014 \u00b7 waiting for confirmation", False
    if state == "queued":
        return "\u2014 \u00b7 queued", False
    if state == "building":
        return (("%s \u00b7 building" % server), False) if server else (
            "\u2014 \u00b7 building", False)
    if state == "failed":
        return (("%s \u00b7 build failed" % server), False) if server else (
            "\u2014 \u00b7 order failed", False)
    # `tenants.state` is NOT NULL, so a tenant row that names the machine
    # always has the word this line prints.
    if (state == "ready" and server and tenant_server and tenant_state
            and str(tenant_server) == str(server)):
        line = "%s \u00b7 %s" % (server, tenant_state)
        if expires:
            line += " to %s" % str(expires)[:10]
        return line, tenant_state == "active"
    return (("%s \u00b7 not bound" % server), False) if server else (
        "\u2014 \u00b7 not bound", False)


def _credit_cell(prefix, usage: dict) -> str:
    """`spent $X of $10 at HH:MMZ`, or unknown with what is known.

    Each half is a nowrap span: the figure never splits from its limit and the
    read's time never splits inside `HH:MMZ`, so a narrow cell wraps between
    the two phrases rather than through either (BRAND.md §Typography, the
    numbers bullet — the same rule the log's Time column carries). With no
    read at all the cell says `nothing read yet`: there is no time to name and
    "never" is a claim about the future the page cannot make (Brand gate
    round 2, should).
    """
    if not prefix:
        return "\u2014"
    stamp = usage.get("last_read")
    entry = usage.get("keys", {}).get(str(prefix))
    unknown = ("unknown <span class=\"when\">\u2014 last read %s</span>" % stamp
               if stamp else
               'unknown <span class="when">\u2014 nothing read yet</span>')
    if not usage.get("fresh") or entry is None:
        return unknown
    spent = nano_usd(entry.get("spent_nano"))
    if spent is None:
        return unknown
    limit = nano_usd(entry.get("spend_limit_nano"))
    if limit is None:
        return ('<span class="figure">spent %s</span>'
                ' <span class="when">at %s</span>' % (spent, stamp))
    return ('<span class="figure">spent %s of %s</span>'
            ' <span class="when">at %s</span>' % (spent, limit, stamp))


def _credit_note(usage: dict) -> str:
    """The source sentence and the org's remaining figure, once, above the table."""
    stamp = usage.get("last_read")
    org = usage.get("org") or {}
    remaining = nano_usd(org.get("remaining_nano"))
    limit = nano_usd(org.get("spend_limit_nano"))
    if usage.get("fresh") and remaining is not None:
        if limit is not None:
            held = ("The organization holds %s of %s remaining, read at %s."
                    % (remaining, limit, stamp))
        else:
            held = "The organization holds %s remaining, read at %s." % (
                remaining, stamp)
    elif stamp:
        held = ("The organization's remaining balance is unknown \u2014 "
                "last read %s." % stamp)
    else:
        held = ("The organization's remaining balance is unknown \u2014 "
                "nothing has been read yet.")
    return KEYS_USAGE_SOURCE + " " + held


def invitation_template() -> str:
    """`templates/emails/invite.txt`, with its one `{{CODE}}` slot.

    Read before a mint writes its row, so a missing template or a lost slot
    refuses the mint instead of losing a plaintext code to a 500. The file is
    the message: the email a person receives and the console's answer are the
    same bytes, and `tests/test_invitations.py` holds the pair equal modulo
    the code.
    """
    with open(os.path.join(EMAILS, "invite.txt"), encoding="utf-8") as handle:
        body = handle.read()
    if body.count("{{CODE}}") != 1:
        raise RuntimeError(
            "templates/emails/invite.txt has no single {{CODE}} slot")
    return body


def invitation_message(code: str) -> str:
    """The invitation's body with its code filled — one message, both faces."""
    return invitation_template().replace("{{CODE}}", code)


# --------------------------------------------------------------------------
# ODL-1034: the console's views. The comp is `docs/design/admin-console/`
# (`build.py` generates every state) and the spec is
# `docs/design/ADMIN-CONSOLE-SPEC.md` §2-§8; every visible string below is
# that spec's §15 inventory, so the built page and the certified comp cannot
# drift. Three GET views and one detail, zero JavaScript, plain forms: the URL
# is the view, so a filtered list is bookmarkable and Back returns to it.
# --------------------------------------------------------------------------
CONSOLE_TABS = (("Accounts", "/admin", "accounts"),
                ("Invitations", "/admin/invitations", "invitations"),
                ("Log", "/admin/log", "log"))
# Fifty rows to a page on every list (spec §4.3/§4.7): the one page size.
CONSOLE_PAGE_SIZE = 50
ACCOUNT_FILTERS = (("all", "All states"), ("unconfirmed", "Unconfirmed"),
                   ("queued", "Queued"), ("building", "Building"),
                   ("failed", "Failed"), ("live", "Live"), ("bound", "Bound"),
                   ("not-bound", "Not bound"))
CODE_FILTERS = (("all", "All codes"), ("outstanding", "Outstanding"),
                ("redeemed", "Redeemed"), ("revoked", "Revoked"),
                ("expired", "Expired"))
ACCOUNT_SORTS = ("email", "credit")
CONSOLE_DIRECTIONS = ("asc", "desc")

EMPTY_ACCOUNTS = "No account has registered yet."
# A bucket's empty sentence is written, not assembled from its control label:
# "No account is failed." / "No account is not bound." read wrong (Brand gate
# round 3, finding 5). The remaining buckets keep the generated sentence.
ACCOUNT_EMPTY_STATES = {
    "failed": "No account has a failed order.",
    "not-bound": "No account is waiting for its machine.",
}
EMPTY_CODES = "No code has been minted yet."
EMPTY_LOG = "No admin action has been logged yet."
NO_SUCH_ID = "No account has that id."
NO_SUCH_ID_BODY = "It may have been deleted, or the id was never an account."
BACKUP_NONE = "No backup recorded"
ALREADY_DELETED = "Already deleted."
REVOKE_CONFIRM = "Revoke the code %s? The code stops working now."
REVOKE_KEEP = "Keep it"
NOTE_ACCOUNTS = (
    "Machine state is the HQ record, not a live read from Servury. Active "
    "means the machine's first visit was recorded and the tenant record names "
    "it; not bound means the account says ready but the tenant record does not "
    "name its machine.")
NOTE_DELETE = (
    "The delete releases the machine to the recycle pool \u2014 it is not "
    "terminated \u2014 and removes its DNS name and its NEAR AI key, then the "
    "account row, and one line is written to the log. The machine's record "
    "stays.")
NOTE_REPOINT = (
    "After the hand identity check: the tester names a line from a file they "
    "asked their agent for. The machine, its sign-in and its recovery code are "
    "not touched.")
NOTE_REPOINT_AFTER = (
    "The confirmation goes to the new email and a notice to the old one. The "
    "old email still works as the account's name until the new one is "
    "confirmed.")
NOTE_CODES = ("One code per person, handed over by hand. A code works until "
              "its expiry, unless it is redeemed or revoked first.")

# The chip's tone is supplementary; the word is the signal (spec §4.5). The
# closed sets below are the comp's, so a state never paints a tone it was not
# measured with, and `Unconfirmed` never matches on a suffix. A mint, a re-point
# and a revoke are completed actions, so the Log paints them `ok` and only a
# delete `bad` (comp `states/log-22.html`; Brand gate round 3, finding 3).
CHIP_OK = ("confirmed", "active", "outstanding", "redeemed",
           "mint", "repoint", "revoke")
CHIP_BAD = ("order failed", "build failed", "expired", "revoked", "delete")


def chip_tone(word) -> str:
    """The tone for one state's word: the whole word, never a suffix."""
    head = str(word).strip().split(" to ", 1)[0].strip().lower()
    if head in CHIP_OK:
        return "ok"
    if head in CHIP_BAD:
        return "bad"
    return "pending"


def _chip(word, tone: str | None = None) -> str:
    kind = tone or chip_tone(word)
    return '<span class="chip %s">%s</span>' % (kind, html.escape(str(word)))


def account_bucket(row) -> str:
    """The Status filter's bucket, read off the line `machine_state` paints.

    One source for the word and the bucket: the filter is applied to the same
    line the row prints, so the counts line and the rows cannot disagree.
    """
    line, live = machine_state(row)
    word = line.split(" \u00b7 ", 1)[1] if " \u00b7 " in line else line
    head = word.split(" to ", 1)[0]
    if head == "waiting for confirmation":
        return "unconfirmed"
    if head in ("queued", "building"):
        return head
    if head in ("order failed", "build failed"):
        return "failed"
    if head == "not bound":
        return "not-bound"
    return "live" if live else "bound"


def _status_cell(row) -> str:
    """The Status cell: the machine id (mono) and the state word as a chip."""
    line, _live = machine_state(row)
    lead, separator, rest = line.partition(" \u00b7 ")
    if not separator:
        return '<span class="mono">%s</span>' % html.escape(line)
    return '<span class="mono">%s</span> <span class="sep">\u00b7</span> %s' % (
        html.escape(lead), _chip(rest))


def _key_mono(row) -> str:
    """The key's label and first six characters, or an em dash when none."""
    label = _row_field(row, "key_label")
    prefix = _row_field(row, "key_prefix")
    shown = str(prefix).split("*", 1)[0][:6] if prefix else ""
    parts = [html.escape(str(label))] if label else []
    if shown:
        parts.append(html.escape(shown))
    if not parts:
        return '<span class="mono">\u2014</span>'
    return '<span class="mono">%s</span>' % " \u00b7 ".join(parts)


def credit_nano(prefix, usage: dict):
    """The key's used credit in nano-USD, or None when the read cannot name it."""
    if not prefix or not usage.get("fresh"):
        return None
    entry = usage.get("keys", {}).get(str(prefix))
    if entry is None:
        return None
    spent = entry.get("spent_nano")
    if not isinstance(spent, int) or isinstance(spent, bool):
        return None
    return spent


def _credit_mono(prefix, usage: dict) -> str:
    spent = credit_nano(prefix, usage)
    if spent is None:
        return '<span class="mono">%s</span>' % _credit_cell(prefix, usage)
    limit = nano_usd((usage.get("keys", {}).get(str(prefix)) or {}).get(
        "spend_limit_nano"))
    figure = nano_usd(spent)
    pair = ("spent %s of %s" % (figure, limit)) if limit is not None else (
        "spent %s" % figure)
    return '<span class="mono">%s</span> <span class="mono">at %s</span>' % (
        html.escape(pair), html.escape(str(usage.get("last_read"))))


def console_query(qs) -> dict:
    """The Accounts view's query contract (spec §4.3), every value validated.

    An unknown filter, sort or direction is the default rather than an error:
    the URL is the view, and a stale bookmark answers the unfiltered list
    instead of a 400. `page` past the last answers the last page.
    """
    def one(name: str) -> str:
        return (qs.get(name) or [""])[0]

    state = one("state").strip() or "all"
    if state not in [value for value, _label in ACCOUNT_FILTERS]:
        state = "all"
    sort = one("sort").strip() or "email"
    if sort not in ACCOUNT_SORTS:
        sort = "email"
    direction = one("dir").strip() or "asc"
    if direction not in CONSOLE_DIRECTIONS:
        direction = "asc"
    return {"q": one("q").strip()[:254], "state": state, "sort": sort,
            "dir": direction, "page": console_page(one("page"))}


def console_page(raw) -> int:
    """`page`, an integer at least 1; anything else is the first page."""
    try:
        value = int(str(raw or "").strip(), 10)
    except ValueError:
        return 1
    return value if value >= 1 else 1


def console_url(path: str, params: dict) -> str:
    """One view's URL: only the parameters that are set, in a stable order."""
    kept = [(name, str(value)) for name, value in params.items()
            if value not in ("", None)]
    return path + ("?" + urlencode(kept) if kept else "")


def console_nav(view: str) -> str:
    """The three tabs, the current one underlined and marked `aria-current`."""
    links = []
    for label, href, key in CONSOLE_TABS:
        mark = ' aria-current="page"' if key == view else ""
        links.append('<a href="%s"%s>%s</a>' % (href, mark, label))
    return '<nav class="tabs" aria-label="Console views">%s</nav>' % "\n    ".join(links)


def _page_window(page: int, pages: int) -> list[int | None]:
    """At most nine page links; `None` is the ellipsis between runs."""
    if pages <= 9:
        return list(range(1, pages + 1))
    wanted = sorted({1, pages, page - 1, page, page + 1})
    wanted = [number for number in wanted if 1 <= number <= pages]
    window: list[int | None] = []
    for number in wanted:
        if window and isinstance(window[-1], int) and number - window[-1] > 1:
            window.append(None)
        window.append(number)
    return window


def _pager(path: str, params: dict, page: int, pages: int, label: str) -> str:
    """`Previous · 1 2 3 · Next`; the current page is text and ink, not colour."""
    if pages <= 1:
        return ""

    def href(number: int) -> str:
        changed = dict(params)
        changed["page"] = number
        return html.escape(console_url(path, changed), quote=True)

    bits = [('<a href="%s">Previous</a>' % href(page - 1)) if page > 1
            else '<span class="off">Previous</span>']
    for number in _page_window(page, pages):
        if number is None:
            bits.append('<span class="off">\u2026</span>')
        elif number == page:
            bits.append('<span class="current" aria-current="page">%d</span>' % number)
        else:
            bits.append('<a href="%s" aria-label="Page %d">%d</a>'
                        % (href(number), number, number))
    bits.append(('<a href="%s">Next</a>' % href(page + 1)) if page < pages
                else '<span class="off">Next</span>')
    return '<nav class="pager" aria-label="%s">%s</nav>' % (
        html.escape(label), " ".join(bits))


def _table(caption: str, headers: str, rows: list[str], empty: str) -> str:
    """One data table: a visible caption, scoped headers, one full-width empty row."""
    body = "\n".join(rows) if rows else empty
    return ('<div class="tablewrap"><table class="data">\n<caption>%s</caption>\n'
            '<thead><tr>%s</tr></thead>\n<tbody>%s</tbody></table></div>'
            % (html.escape(caption), headers, body))


def _empty_row(sentence: str, action: tuple[str, str] | None, columns: int) -> str:
    link = ('<p><a href="%s">%s</a></p>' % (html.escape(action[1]), html.escape(action[0]))
            if action else "")
    return ('<tr class="empty"><td class="cell-empty" colspan="%d" data-label="">'
            '<div class="empty"><p>%s</p>%s</div></td></tr>'
            % (columns, html.escape(sentence), link))


def _notice_block(notice: str) -> str:
    return ('<div role="status" class="main-notice"><p class="ok">%s</p></div>'
            % html.escape(notice)) if notice else ""


def _sort_header(field: str, label: str, query: dict) -> str:
    """One sortable header: a 44 px link, `aria-sort`, and the arrow as text."""
    current = query["sort"] == field
    mark = ""
    aria = ""
    if current:
        mark = ' <span aria-hidden="true">%s</span>' % (
            "\u2191" if query["dir"] == "asc" else "\u2193")
        aria = ' aria-sort="%s"' % ("ascending" if query["dir"] == "asc" else "descending")
    changed = dict(query)
    changed["sort"] = field
    changed["dir"] = "desc" if current and query["dir"] == "asc" else "asc"
    changed["page"] = 1
    return '<th scope="col"%s><a href="%s">%s%s</a></th>' % (
        aria, html.escape(console_url("/admin", changed), quote=True), label, mark)


def accounts_caption(query: dict, pages: int) -> str:
    """The table's caption: what is sorted, or what the filter kept (spec §4.4)."""
    base = {"email": ("Sorted by account, A to Z.", "Sorted by account, Z to A."),
            "credit": ("Sorted by credit used, low to high.",
                       "Sorted by credit used, high to low.")}[query["sort"]][
                           0 if query["dir"] == "asc" else 1]
    if query["q"]:
        return "Accounts, by email."
    if query["state"] != "all":
        return {
            "live": "Filtered to live machines.",
            "bound": "Filtered to bound machines.",
            "failed": "Filtered to failed accounts.",
            "not-bound": "Filtered to not-bound accounts.",
        }.get(query["state"], "Filtered to %s accounts." % query["state"])
    if pages > 1:
        return base + " 50 accounts on each page."
    return base


def _matches_query(row, q: str) -> bool:
    """Search is a trimmed, case-insensitive substring of email or slug."""
    if not q:
        return True
    needle = q.lower()
    return any(needle in str(_row_field(row, name) or "").lower()
               for name in ("email", "slug"))


def _sort_accounts(rows, query: dict, usage: dict):
    """Email (case-insensitive) or used credit; an unknown credit sorts last."""
    reverse = query["dir"] == "desc"
    if query["sort"] == "email":
        return sorted(rows, key=lambda row: str(_row_field(row, "email") or "").lower(),
                      reverse=reverse)
    known = [row for row in rows
             if credit_nano(_row_field(row, "key_prefix"), usage) is not None]
    unknown = [row for row in rows
               if credit_nano(_row_field(row, "key_prefix"), usage) is None]
    known.sort(key=lambda row: credit_nano(_row_field(row, "key_prefix"), usage),
               reverse=reverse)
    return known + unknown


def accounts_counts(window, shown: int, total: int, pages: int) -> str:
    """The counts line reconciles the rows the table renders, never a second query."""
    confirmed = sum(1 for row in window if _row_field(row, "email_verified_at"))
    live = sum(1 for row in window if machine_state(row)[1])
    machines = "machine" if live == 1 else "machines"
    if len(window) != total:
        noun = "account" if total == 1 else "accounts"
        return "%d of %d %s \u00b7 %d confirmed \u00b7 %d live %s" % (
            len(window), total, noun, confirmed, live, machines)
    noun = "account" if len(window) == 1 else "accounts"
    return "%d %s \u00b7 %d confirmed \u00b7 %d live %s" % (
        len(window), noun, confirmed, live, machines)


def accounts_view(rows, usage: dict, query: dict, *, notice: str = "") -> str:
    """The Accounts view (`/admin`): find an account, then open it."""
    every = list(rows)
    kept = [row for row in every if _matches_query(row, query["q"])]
    if query["state"] != "all":
        kept = [row for row in kept if account_bucket(row) == query["state"]]
    kept = _sort_accounts(kept, query, usage)
    pages = max(1, (len(kept) + CONSOLE_PAGE_SIZE - 1) // CONSOLE_PAGE_SIZE)
    page = min(query["page"], pages)
    window = kept[(page - 1) * CONSOLE_PAGE_SIZE:page * CONSOLE_PAGE_SIZE]

    body_rows = []
    for row in window:
        email = html.escape(str(_row_field(row, "email") or ""))
        body_rows.append(
            '<tr>\n<td class="cell-account" data-label="Account">'
            '<a class="row-link" href="/admin/accounts/%d">%s</a></td>\n'
            '<td data-label="Status">%s</td>\n'
            '<td data-label="Email">%s</td>\n'
            '<td data-label="NEAR AI API Key">%s</td>\n'
            '<td data-label="Credit">%s</td>\n'
            '<td data-label=""><a class="rowaction" href="%s" target="_blank"'
            ' rel="noopener" aria-label="Open the NEAR AI console for %s">Open</a></td>\n'
            '</tr>' % (int(_row_field(row, "id") or 0), email, _status_cell(row),
                       _chip("Confirmed" if _row_field(row, "email_verified_at")
                             else "Unconfirmed"),
                       _key_mono(row),
                       _credit_mono(_row_field(row, "key_prefix"), usage),
                       NEAR_CONSOLE_URL, email))

    if not window:
        if not every:
            empty = (EMPTY_ACCOUNTS, ("Invitations", "/admin/invitations"))
        elif query["q"]:
            empty = ("No account matches \u201c%s\u201d." % query["q"],
                     ("Clear", "/admin"))
        else:
            label = dict(ACCOUNT_FILTERS).get(query["state"], query["state"])
            empty = (ACCOUNT_EMPTY_STATES.get(
                query["state"], "No account is %s." % label.lower()),
                     ("Show all", "/admin"))
        body_rows = [_empty_row(empty[0], empty[1], 6)]

    headers = "".join([
        _sort_header("email", "Account", query),
        '<th scope="col">Status</th>',
        '<th scope="col">Email</th>',
        '<th scope="col">NEAR AI API Key</th>',
        _sort_header("credit", "Credit", query),
        '<th scope="col">Console</th>',
    ])
    table = _table(accounts_caption(query, pages), headers, body_rows,
                   _empty_row(EMPTY_ACCOUNTS, None, 6))

    params = {"q": query["q"], "state": query["state"], "sort": query["sort"],
              "dir": query["dir"]}
    options = "\n".join('<option value="%s"%s>%s</option>' % (
        value, " selected" if value == query["state"] else "", html.escape(label))
        for value, label in ACCOUNT_FILTERS)
    clear = ('<a class="quiet" href="/admin">Clear</a>'
             if query["q"] or query["state"] != "all" else "")
    filters = (
        '<form class="filters" method="get" action="/admin" aria-label="Filter accounts">\n'
        '<div class="field"><label class="label--caps" for="q">Search</label>'
        '<input id="q" name="q" type="search" value="%s" maxlength="254"'
        ' autocomplete="off" placeholder="Email or slug"></div>\n'
        '<div class="field state"><label class="label--caps" for="state">Status</label>'
        '<select id="state" name="state">%s</select></div>\n'
        '<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>\n'
        '</form>' % (html.escape(query["q"], quote=True), options, clear))
    pager = _pager("/admin", params, page, pages, "Account pages")
    note = '<p class="note">%s</p>' % html.escape(NOTE_ACCOUNTS)
    credit_note = '<p class="note">%s</p>' % _credit_note(usage)
    return ("<h1>Accounts.</h1>\n%s\n<p class=\"counts\">%s</p>\n%s\n%s\n%s\n%s\n%s"
            % (_notice_block(notice),
               html.escape(accounts_counts(window, len(kept), len(every), pages)),
               filters, table, note, pager, credit_note))


def invitations_view(codes, query: dict, *, confirm: str = "", notice: str = "",
                     error: str = "", days_error: str = "",
                     days_value: str = "", issued: dict | None = None) -> str:
    """The Invitations view (`/admin/invitations`): mint, read, revoke."""
    every = list(codes)
    kept = [code for code in every
            if query["state"] == "all" or code_state(code) == query["state"]]
    pages = max(1, (len(kept) + CONSOLE_PAGE_SIZE - 1) // CONSOLE_PAGE_SIZE)
    page = min(query["page"], pages)
    window = kept[(page - 1) * CONSOLE_PAGE_SIZE:page * CONSOLE_PAGE_SIZE]

    rows = []
    for code in window:
        prefix = str(_row_field(code, "code_prefix") or "")
        state = code_state(code)
        action = ""
        if state == "outstanding" and prefix != confirm:
            action = ('<a class="rowaction" href="/admin/invitations?confirm=%s">Revoke</a>'
                      % html.escape(prefix, quote=True))
        rows.append(
            '<tr>\n<td data-label="Code"><span class="mono">%s</span></td>\n'
            '<td data-label="Minted"><span class="mono">%s</span></td>\n'
            '<td data-label="Expires"><span class="mono">%s</span></td>\n'
            '<td data-label="State">%s</td>\n'
            '<td data-label="Redeemed by">%s</td>\n'
            '<td data-label="">%s</td>\n</tr>'
            % (html.escape(prefix),
               html.escape(admin_log_time(str(_row_field(code, "generated_at") or ""))),
               html.escape(admin_log_time(str(_row_field(code, "expires_at") or ""))),
               _chip(state), html.escape(_code_redeemer(code)), action))

    if not window:
        if not every:
            empty = (EMPTY_CODES, None)
        else:
            label = dict(CODE_FILTERS).get(query["state"], query["state"])
            empty = ("No code is %s." % label.lower(),
                     ("Show all", "/admin/invitations"))
        rows = [_empty_row(empty[0], empty[1], 6)]

    tally = {state: 0 for state in ("outstanding", "redeemed", "revoked", "expired")}
    for code in window:
        tally[code_state(code)] += 1
    if len(window) != len(every):
        base = "%d of %d codes" % (len(window), len(every))
    else:
        base = "%d %s" % (len(window), "code" if len(window) == 1 else "codes")
    counts = " \u00b7 ".join([base] + ["%d %s" % (tally[state], state)
                                       for state in ("outstanding", "redeemed",
                                                     "revoked", "expired")])
    headers = "".join('<th scope="col">%s</th>' % label for label in (
        "Code", "Minted", "Expires", "State", "Redeemed by", "Action"))
    table = _table(
        "Newest minted first. The prefix names a code; the plaintext is shown "
        "once, at the mint.", headers, rows,
        _empty_row(EMPTY_CODES, None, 6))

    err = ('<p class="err" id="days-err" role="alert">%s</p>'
           % html.escape(days_error) if days_error else "")
    invalid = ' aria-invalid="true" aria-describedby="days-err"' if days_error else ""
    autofocus = ' autofocus' if days_error else ""
    mint = (
        '<form id="invitations" class="filters mint" method="post"'
        ' action="/admin/codes" aria-label="Mint an invitation code"'
        ' novalidate>\n'
        '<div class="field days"><label for="days">Days until the code expires</label>'
        '<input id="days" name="days" type="number" inputmode="numeric" min="1"'
        ' max="30" step="1" placeholder="14" value="%s" autocomplete="off"%s%s>%s</div>\n'
        '<div class="acts"><button type="submit">Mint a code</button></div>\n'
        '</form>' % (html.escape(days_value, quote=True), invalid, autofocus, err))

    confirm_panel = ""
    if confirm:
        confirm_panel = (
            '<div class="notice" role="group" aria-label="Revoke confirmation">'
            '<p><strong>%s</strong></p>'
            '<form class="inline" method="post" action="/admin/codes/revoke">'
            '<input type="hidden" name="prefix" value="%s">'
            '<button class="secondary" type="submit">Revoke the code</button> '
            '<a class="quiet" href="/admin/invitations">%s</a></form></div>'
            % (html.escape(REVOKE_CONFIRM % confirm),
               html.escape(confirm, quote=True), html.escape(REVOKE_KEEP)))
    issued_html = ""
    if issued:
        issued_html = (
            '<div class="issued" role="status"><p class="ok">The invitation, '
            'ready to send.</p><pre class="invitation">%s</pre>'
            '<p class="note">%s It expires at %s.</p></div>'
            % (html.escape(issued["body"]), html.escape(INVITATION_SHOWN_ONCE),
               html.escape(admin_log_time(issued["expires"]))))

    options = "\n".join('<option value="%s"%s>%s</option>' % (
        value, " selected" if value == query["state"] else "", html.escape(label))
        for value, label in CODE_FILTERS)
    clear = ('<a class="quiet" href="/admin/invitations">Clear</a>'
             if query["state"] != "all" else "")
    filters = (
        '<form class="filters" method="get" action="/admin/invitations"'
        ' aria-label="Filter invitation codes">\n'
        '<div class="field state"><label class="label--caps" for="state">State</label>'
        '<select id="state" name="state">%s</select></div>\n'
        '<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>\n'
        '</form>' % (options, clear))
    pager = _pager("/admin/invitations", {"state": query["state"]}, page, pages,
                   "Invitation pages")
    # The codes section owns its own answer slots (Brand gate round 2, must 3):
    # a refused or accepted revoke is this section's news, and it must not
    # render inside the mint's field 400 px above the code it names.
    codes_err = ('<p class="err" id="codes-err" role="alert">%s</p>'
                 % html.escape(error)) if error else ""
    return ("<h1>Invitations.</h1>\n<p class=\"counts\">%s</p>\n%s\n"
            '<p class="note">%s</p>\n%s\n%s\n%s\n%s\n%s' %
            # The notice sits directly above the control it is about (spec
            # §4.9), which on this view is the code list, not the mint.
            (html.escape(counts), mint, html.escape(NOTE_CODES), issued_html,
             confirm_panel, _notice_block(notice),
             filters + "\n" + codes_err + "\n" + table, pager))


def log_caption(query: dict) -> str:
    """The Log's caption names the filter it kept (spec §4.4, §7).

    The comp's filtered state says `Filtered to deletes.`; an unfiltered log
    keeps the view's own sentence. A stored action is pluralised with one `s`
    because the closed set is delete/repoint/mint/revoke (Brand gate round 3,
    finding 4).
    """
    action = query["action"]
    actor = query["actor"]
    if action == "all" and actor == "all":
        return "Every console action, newest first."
    if action != "all" and actor != "all":
        return "Filtered to %ss by %s." % (action, actor)
    if action != "all":
        return "Filtered to %ss." % action
    return "Filtered to lines by %s." % actor


def log_view(entries, shown: int, total: int, query: dict, *, actions, actors) -> str:
    """The Log view (`/admin/log`): what was done, by whom, when."""
    rows = []
    for entry in entries:
        action = str(_row_field(entry, "action") or "")
        rows.append(
            '<tr>\n<td data-label="Time"><span class="mono">%s</span></td>\n'
            '<td data-label="Actor"><span class="mono">%s</span></td>\n'
            '<td data-label="Action">%s</td>\n'
            '<td data-label="Account">%s</td>\n</tr>'
            % (html.escape(admin_log_time(str(_row_field(entry, "created_at") or ""))),
               html.escape(str(_row_field(entry, "actor") or "")),
               _chip(action),
               # A code action names no account; the cell says so with the
               # sheet's em dash rather than painting an empty box (spec §4.5).
               html.escape(_admin_log_account(entry)) or "\u2014"))
    if not rows:
        if total == 0:
            empty = (EMPTY_LOG, ("Mint an invitation", "/admin/invitations"))
        elif query["action"] != "all":
            empty = ("No line is a %s." % query["action"], ("Show all", "/admin/log"))
        else:
            empty = ("No line is by %s." % query["actor"], ("Show all", "/admin/log"))
        rows = [_empty_row(empty[0], empty[1], 4)]
    headers = "".join('<th scope="col">%s</th>' % label for label in (
        "Time (UTC)", "Actor", "Action", "Account"))
    table = _table(log_caption(query), headers, rows,
                   _empty_row(EMPTY_LOG, None, 4))
    # The reconciles-the-rows rule (spec §4.2): the first number is the lines
    # this page paints, the second every line, so page 2 of 51 reads
    # `50 of 51 lines` and a filtered page reads `6 of 22 lines`.
    if len(entries) != total:
        counts = "%d of %d lines \u00b7 newest first" % (len(entries), total)
    else:
        counts = "%d %s \u00b7 newest first" % (
            total, "line" if total == 1 else "lines")

    def options(pairs, current):
        return "\n".join('<option value="%s"%s>%s</option>' % (
            value, " selected" if value == current else "", html.escape(label))
            for value, label in pairs)

    clear = ('<a class="quiet" href="/admin/log">Clear</a>'
             if query["action"] != "all" or query["actor"] != "all" else "")
    filters = (
        '<form class="filters" method="get" action="/admin/log"'
        ' aria-label="Filter the log">\n'
        '<div class="field state"><label class="label--caps" for="action">Action</label>'
        '<select id="action" name="action">%s</select></div>\n'
        '<div class="field state"><label class="label--caps" for="actor">Actor</label>'
        '<select id="actor" name="actor">%s</select></div>\n'
        '<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>\n'
        '</form>' % (options([("all", "All actions")] + [
            # The value is the store's string; the label is the comp's
            # capitalised control ("All actions", "Delete", …).
            (action, action.capitalize()) for action in actions], query["action"]),
            options([("all", "All actors")] + [
                (actor, actor) for actor in actors], query["actor"]), clear))
    pages = max(1, (shown + CONSOLE_PAGE_SIZE - 1) // CONSOLE_PAGE_SIZE)
    page = min(query["page"], pages)
    pager = _pager("/admin/log", {"action": query["action"],
                                 "actor": query["actor"]}, page, pages,
                   "Log pages")
    return ("<h1>Log.</h1>\n<p class=\"counts\">%s</p>\n%s\n%s\n%s"
            % (html.escape(counts), filters, table, pager))


def _backup_line(backup: dict) -> str:
    """The machine's own backup, as the delete panel states it before the button."""
    stamp = backup.get("last_backup_at") if isinstance(backup, dict) else None
    if isinstance(stamp, bool):
        stamp = None
    if isinstance(stamp, (int, float)):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))
    if isinstance(stamp, str) and re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
        return "Last backup %s" % admin_log_time(stamp)
    return BACKUP_NONE


def detail_record(row, usage: dict, backup: dict) -> str:
    """The one record panel: identity, machine, key, credit, slug, backup."""
    email = html.escape(str(_row_field(row, "email") or ""))
    confirmed = _chip("Confirmed" if _row_field(row, "email_verified_at")
                      else "Unconfirmed")
    key = _key_mono(row)
    if _row_field(row, "key_label"):
        key += (' <a class="quiet" href="%s" target="_blank" rel="noopener"'
                ' aria-label="Open the NEAR AI console for %s">Open</a>'
                % (NEAR_CONSOLE_URL, email))
    return (
        '<section class="record" aria-label="The account\'s record">\n<dl>\n'
        '<dt>Account</dt><dd class="identity">%s %s</dd>\n'
        '<dt>Status</dt><dd>%s</dd>\n'
        '<dt>Email</dt><dd>%s</dd>\n'
        '<dt>NEAR AI API Key</dt><dd>%s</dd>\n'
        '<dt>Credit</dt><dd>%s</dd>\n'
        '<dt>Slug</dt><dd><span class="mono">%s</span></dd>\n'
        '<dt>Backup</dt><dd class="backup">%s</dd>\n'
        '</dl></section>' % (
            email, confirmed, _status_cell(row), confirmed, key,
            _credit_mono(_row_field(row, "key_prefix"), usage),
            html.escape(str(_row_field(row, "slug") or "")),
            html.escape(_backup_line(backup))))


def detail_view(row, usage: dict, backup: dict, *, notice: str = "",
                error: str = "", field: str = "", values: dict | None = None) -> str:
    """The account detail (`/admin/accounts/<id>`): the record and its two actions."""
    values = values or {}
    account_id = int(_row_field(row, "id") or 0)
    email = html.escape(str(_row_field(row, "email") or ""))
    repoint_values = {
        "current_email": values.get("current_email", str(_row_field(row, "email") or "")),
        "new_email": values.get("new_email", ""),
    }
    delete_email = str(values.get("delete_email", "") or "")

    new_err = ('<p class="err" id="new_email-err" role="alert">%s</p>'
               % html.escape(error) if error and field == "new_email" else "")
    new_invalid = (' aria-invalid="true" aria-describedby="new_email-err"'
                   if error and field == "new_email" else "")
    # An error state puts focus back on the invalid field (spec §4.9), the way
    # the delete field already does below (Brand gate round 3, finding 6).
    new_focus = ' autofocus' if error and field == "new_email" else ""
    # The shipped console had a slot under the current-email field too
    # (`{{CURRENT_EMAIL_ERROR}}`); the redesign dropped it, so a 404 or 422 for
    # a mistyped *current* address answered with no sentence at all.
    current_err = ('<p class="err" id="current_email-err" role="alert">%s</p>'
                   % html.escape(error) if error and field == "current_email" else "")
    current_invalid = (' aria-invalid="true" aria-describedby="current_email-err"'
                       if error and field == "current_email" else "")
    current_focus = ' autofocus' if error and field == "current_email" else ""
    page_err = ('<p class="err" role="alert">%s</p>' % html.escape(error)
                if error and field == "" else "")
    repoint = (
        '<section class="job" aria-labelledby="repoint">\n'
        '<h2 id="repoint">Re-point the email</h2>\n'
        '<p class="note">%s</p>\n%s\n'
        '<form class="job" method="post" action="/admin/repoint" novalidate>\n'
        '<input type="hidden" name="account_id" value="%d">\n%s\n'
        '<label for="current_email">The account\'s current email</label>\n'
        '<input id="current_email" name="current_email" type="email" value="%s"'
        ' maxlength="254" autocomplete="off" spellcheck="false"%s%s>\n%s\n'
        '<label for="new_email">The new email</label>\n'
        '<input id="new_email" name="new_email" type="email" value="%s"'
        ' maxlength="254" autocomplete="off" spellcheck="false"%s%s>%s\n'
        '<button type="submit">Re-point the email</button>\n</form>\n'
        '<p class="note">%s</p>\n</section>' % (
            html.escape(NOTE_REPOINT), _notice_block(notice), account_id,
            page_err, html.escape(str(repoint_values["current_email"]), quote=True),
            current_invalid, current_focus, current_err,
            html.escape(str(repoint_values["new_email"]), quote=True), new_invalid,
            new_focus, new_err, html.escape(NOTE_REPOINT_AFTER)))

    del_err = ('<p class="err" id="delete_email-err" role="alert">%s</p>'
               % html.escape(error) if error and field == "delete_email" else "")
    del_invalid = (' aria-invalid="true" aria-describedby="delete_email-err"'
                   if error and field == "delete_email" else "")
    del_focus = ' autofocus' if error and field in (DELETE_ACTION, "delete_email") else ""
    del_page_err = ('<p class="err" id="delete-err" role="alert">%s</p>'
                    % html.escape(error) if error and field == DELETE_ACTION else "")
    delete = (
        '<section class="job" aria-labelledby="delete">\n'
        '<h2 id="delete">Delete the account</h2>\n'
        '<p class="note">%s</p>\n'
        '<p class="note">%s</p>\n'
        '<p class="backup"><span class="mono">%s</span></p>\n'
        '<form class="job" method="post" action="/admin/delete" novalidate>\n'
        '<input type="hidden" name="account_id" value="%d">\n'
        '<label for="delete_email">The account\'s email, typed exactly</label>\n'
        '<input id="delete_email" name="email" type="email" value="%s"'
        ' maxlength="254" autocomplete="off" spellcheck="false"%s%s>\n%s\n%s\n'
        '<button class="secondary" type="submit">Delete the account</button>\n'
        '</form>\n</section>' % (
            html.escape(NOTE_DELETE), html.escape(BACKUP_RETENTION_SENTENCE),
            html.escape(_backup_line(backup)), account_id,
            html.escape(delete_email, quote=True), del_invalid, del_focus,
            del_err, del_page_err))
    return "<h1>Account.</h1>\n%s\n%s\n%s" % (
        detail_record(row, usage, backup), repoint, delete)


def _deleted_notice(qs) -> str:
    """The Accounts view's post-delete notice, from a closed set of query values.

    `POST /admin/delete` answers 303 here, so a reload does not repeat the
    action and Back shows the list the operator came from. `purge` is the
    destroy's own instant, validated before it is printed; `already` is the
    second delete's one sentence (no second log line).
    """
    which = (qs.get("deleted") or [""])[0].strip()
    if which == "keep30":
        purge = (qs.get("purge") or [""])[0].strip()
        stamp = admin_log_time(purge) if re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", purge) else "30 days"
        return DELETE_NOTICES["keep30"].format(purge_after=stamp)
    if which == "none":
        return DELETE_NO_BACKUP_NOTICE
    if which == "already":
        return ALREADY_DELETED
    return ""


def missing_account_view() -> str:
    """The detail's 404: one sentence, one way back (`detail-deleted`)."""
    return ('<h1>%s</h1>\n<p class="lede">%s</p>\n'
            '<p class="note"><a href="/admin">Back to Accounts</a></p>'
            % (html.escape(NO_SUCH_ID), html.escape(NO_SUCH_ID_BODY)))


def render_admin(*, allowed: bool, body: str = "", view: str = "accounts",
                 title: str | None = None) -> str:
    """One template, two blocks: the console the admin sees, or the refusal.

    The shell, the sheet and the nav are the comp's (`web/admin.html` is
    generated from `docs/design/admin-console/build.py`); each view contributes
    its own `<h1>` and body. The refusal is the shipped page unchanged. No
    JavaScript and no third-party request, like every other surface here.
    """
    title = title or ADMIN_TITLES["allowed" if allowed else "forbidden"]
    document = page("admin.html", TITLE=html.escape(title), ROBOTS="noindex")
    document = ADMIN_BLOCK_RE.sub(
        lambda match: match.group(2)
        if match.group(1) == ("allowed" if allowed else "forbidden") else "",
        document)
    if not allowed:
        return document
    nav_slot = "\x00odile-nav\x00"
    view_slot = "\x00odile-view\x00"
    document = document.replace("{{NAV}}", nav_slot).replace("{{VIEW}}", view_slot)
    if "{{" in document:
        raise RuntimeError("the console page has an unfilled slot")
    # The view goes in last, so a literal `{{...}}` in an address is never
    # read back as a slot of ours (the ODL-457 rule).
    return document.replace(nav_slot, console_nav(view)).replace(view_slot, body)


# The claim form has two fields, and each owns one error slot: the message
# renders inside that field's block and only that input carries the ARIA pair.
# The closed page has no field, so its message is page-level (`claim-err`).
CLAIM_FIELDS = ("email", "consent")


def render_claim(*, state: str, email: str = "", token: str = "",
                 error: str = "", field: str = "") -> str:
    """One template, three states: the form, the claimed page and a closed link.

    A form error belongs to a field: the consent message renders inside the
    checkbox row with the ARIA pair on ``#consent``, and every other form
    error sits under the email field. Slots are replaced in two passes: the
    fixed values first, the invitation's own address last, so a literal
    ``{{...}}`` in an address cannot be read back as one of our slots.
    """
    body = page("claim.html", TITLE=html.escape(CLAIM_TITLES[state]), ROBOTS="noindex")
    body = CLAIM_BLOCK_RE.sub(lambda m: m.group(2) if m.group(1) == state else "", body)
    body = body.replace("{{TOKEN}}", html.escape(token, quote=True))
    owner = field if field in CLAIM_FIELDS else "email"
    for name in CLAIM_FIELDS:
        hit = bool(error) and state == "form" and owner == name
        slot_id = "%s-err" % name
        body = body.replace(
            "{{%s_INVALID}}" % name.upper(),
            ' aria-invalid="true" aria-describedby="%s"' % slot_id if hit else "",
        )
        body = body.replace(
            "{{%s_ERROR}}" % name.upper(),
            err_slot(error, slot_id) if hit else "",
        )
    body = body.replace(
        "{{CLAIM_ERROR}}",
        err_slot(error, "claim-err") if error and state == "error" else "",
    )
    return body.replace("{{EMAIL}}", html.escape(email))


def render_ceremony() -> str:
    """The first-visit explainer the ready email links to.

    It adds no claim of its own: every sentence is a row in the decided v3.9
    text until ODL-462 lands it in docs/CLAIMS.md.
    """
    return page("ceremony.html", TITLE="First visit — Odile", ROBOTS="noindex")


# The cached report is written by root from /dev/sev-guest, but /verify is a
# public page: only values with the exact shape attest.py writes are rendered,
# so a corrupted or hostile cache becomes "unavailable", not markup.
HEX96_RE = re.compile(r"^[0-9a-f]{96}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

# The report `verify_and_unlock.sh --mode access --out` writes on the machine
# (ODL-473). The boot oneshot writes it as root 0644; /verify reads it. It is
# not templated: the page shows the lines the script printed, escaped. A live
# support grant adds a sixth row (`support grant  OPEN  …`) and an OPEN verdict
# (t_e23f3288); a machine with no grant keeps the five-row PASS/FAIL shape.
ACCESS_REPORT_PATH = os.environ.get("ODILE_ACCESS_REPORT",
                                    "/var/lib/odile/access-report.txt")
ACCESS_REPORT_MAX = 64 * 1024
ACCESS_TAGS = ("usable keys", "boot key", "seal", "sign-in hash", "operator key")
ACCESS_GRANT_TAG = "support grant"
ACCESS_HEAD = "read from your machine, "
ACCESS_TITLE = "verify_and_unlock \u2014 access report"
# Blocks: one chrome state and one access state survive a render; the rest are
# removed, so a slot in a dropped block can never reach a browser.
VERIFY_BLOCK_RE = re.compile(
    r"<!--(demo|tenant|bench|machine|noaccess|pass)-->(.*?)<!--/\1-->", re.S)


def access_report() -> dict:
    """The machine's own access report, in the shape the script writes.

    Returns ``{"state": "ok", "at": <ISO>, "text": <the report>}``,
    ``{"state": "missing"}`` when no file exists, or ``{"state": "bad"}`` when
    the file is present but is not what ``--mode access --out`` writes. A
    report file that exists and does not parse is never silently dropped: the
    page says so instead of showing the bench block as if it were this
    machine's state.

    Two shapes are the script's own: five rows and a PASS/FAIL verdict, or the
    same five plus a ``support grant`` row and an OPEN verdict while a grant is
    live. A grant row without an OPEN verdict (or the reverse) is a bad file,
    not a state the page may guess at.
    """
    try:
        with open(ACCESS_REPORT_PATH, encoding="utf-8", errors="replace") as handle:
            data = handle.read(ACCESS_REPORT_MAX + 1)
    except FileNotFoundError:
        return {"state": "missing"}
    except OSError:
        return {"state": "bad"}
    if len(data) > ACCESS_REPORT_MAX:
        return {"state": "bad"}
    lines = data.splitlines()
    if len(lines) not in (10, 11) or not lines[0].startswith(ACCESS_HEAD):
        return {"state": "bad"}
    at = lines[0][len(ACCESS_HEAD):]
    if not ISO_RE.match(at):
        return {"state": "bad"}
    if lines[1] != ACCESS_TITLE or lines[2] != "":
        return {"state": "bad"}
    granted = len(lines) == 11
    tags = ACCESS_TAGS + ((ACCESS_GRANT_TAG,) if granted else ())
    for index, tag in enumerate(tags):
        row = lines[3 + index]
        if tag == ACCESS_GRANT_TAG:
            if not re.match(r"^  %s +OPEN +" % re.escape(tag), row):
                return {"state": "bad"}
        elif not re.match(r"^  %s +(PASS|FAIL) +" % re.escape(tag), row):
            return {"state": "bad"}
    if lines[3 + len(tags)] != "":
        return {"state": "bad"}
    verdict = lines[4 + len(tags)]
    if not re.match(r"^  (PASS|FAIL|OPEN) \u2014 ", verdict):
        return {"state": "bad"}
    if granted != verdict.startswith("  OPEN "):
        return {"state": "bad"}
    return {"state": "ok", "at": at, "text": "\n".join(lines[1:])}


def app_role(role: str = "") -> str:
    """The role this app renders: ``demo`` on HQ, ``tenant`` on a tenant.

    One normalisation for the page render and the `/verify` Host gate, so the
    two cannot disagree about what the environment said.
    """
    name = (role or os.environ.get("ODILE_ROLE") or "demo").strip().lower()
    return name if name in ("demo", "tenant") else "demo"


def register_open() -> bool:
    """Whether `/register` serves its form. Fail-closed (ODL-949).

    Production has no invitation code until A7 and no worker that drains its
    `accounts`, so only a unit that says ``open`` — the bench's — opens the
    door. Unset, empty or misspelled is closed: a lost line closes the door
    instead of reopening it.
    """
    return (os.environ.get("ODILE_REGISTER") or "").strip().lower() == "open"


def access_verdict(text: str) -> str:
    """The verdict word on an access report's last line: PASS, FAIL or OPEN."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    match = re.match(r"\s*(PASS|FAIL|OPEN)\b", lines[-1])
    return match.group(1) if match else ""


# The comp's two /verify sentences and its one action per state (ODL-1003).
# HQ's copy has no <!--pass--> block, so this constant is the single carrier
# of the deck's sign-in sentence; the tenant template adds it as page bytes.
VERIFY_PASS_SENTENCE = ("PASS means the machine booted the image whose fingerprint "
                        "is the Measurement line in the recovery kit attached to "
                        "your ready email. Check the report before you sign in; "
                        "it says PASS or FAIL.")
VERIFY_FAIL_SENTENCE = ("Do not sign in. Write to help@odile.fyi with the "
                        "measurement; the machine is rebuilt before the first visit.")
VERIFY_PASS_ACTION = (
    '<a class="quiet" href="%s">Open the first-visit page</a>')
VERIFY_FAIL_ACTION = (
    '<a class="quiet" href="mailto:help@odile.fyi">Write to help@odile.fyi</a>')
VERIFY_RETRY_ACTION = '<a class="quiet" href="/verify">Try again</a>'


def render_verify(role: str = "") -> str:
    """The proof page: the report card, the access report, the three gaps.

    The sentence set is docs/CLAIMS.md §3 and the attestation rows; the page
    adds no claim of its own. The card's state word is the access report's own
    verdict (PASS, or OPEN while a support grant is live, both pass the five
    rows; FAIL fails one). On the demo role with no report file the page keeps
    the 10 November bench block, whose own verdict is PASS.

    ``role`` is ``demo`` on HQ and ``tenant`` on a tenant machine. Every value
    goes in escaped: the file is root-written but the page is public. There is
    no demo note: the public demo moved to the tenant (ODL-503).
    """
    role = app_role(role)
    values: dict[str, str] = {}
    report = cached_report()
    if report is None:
        values.update({"FETCHED_AT": "unavailable", "MEASUREMENT": "unavailable",
                       "REPORT_META": "unavailable"})
    else:
        measurement, fetched_at, meta = report
        values.update({"FETCHED_AT": html.escape(fetched_at),
                       "MEASUREMENT": html.escape(measurement),
                       "REPORT_META": html.escape(meta)})
    access = access_report()
    verdict = ""
    if access["state"] == "ok":
        keep = {"machine"}
        verdict = access_verdict(access["text"])
        values["REPORT_AT"] = html.escape(access["at"])
        values["REPORT_TEXT"] = html.escape(access["text"])
        values["ACCESS_CAUSE"] = ""
    elif access["state"] == "bad":
        keep = {"noaccess"}
        values["REPORT_AT"] = ""
        values["REPORT_TEXT"] = ""
        values["ACCESS_CAUSE"] = ("The report file on this machine is not in the "
                                  "shape the reporter writes. Run it again.")
    elif role == "demo":
        keep = {"bench"}
        verdict = "PASS"
        values["REPORT_AT"] = ""
        values["REPORT_TEXT"] = ""
        values["ACCESS_CAUSE"] = ""
    else:
        keep = {"noaccess"}
        values["REPORT_AT"] = ""
        values["REPORT_TEXT"] = ""
        values["ACCESS_CAUSE"] = ("The machine has not written its access report "
                                  "yet. <a href=\"/verify\">Try again</a> in a minute.")
    if verdict == "FAIL":
        state, line = "fail", "FAIL"
        sentence, action = VERIFY_FAIL_SENTENCE, VERIFY_FAIL_ACTION
    elif verdict:
        state, line = "pass", "PASS"
        href = "https://demo.odile.fyi/first-visit" if role == "demo" else "/first-visit"
        sentence, action = VERIFY_PASS_SENTENCE, VERIFY_PASS_ACTION % href
        keep.add("pass")
    else:
        state, line = "unavailable", "Report unavailable."
        sentence = "The CPU has not produced a report yet. Try again in a minute."
        action = VERIFY_RETRY_ACTION
    values.update({"REPORT_STATE": state, "REPORT_LINE": line,
                   "REPORT_SENTENCE": html.escape(sentence),
                   "REPORT_ACTION": action, "REPORT_CAUSE": ""})
    keep.add(role)
    body = page("verify-public.html", TITLE="Verify \u2014 Odile", ROBOTS="noindex")
    body = VERIFY_BLOCK_RE.sub(
        lambda match: match.group(2) if match.group(1) in keep else "", body)
    for name, value in values.items():
        body = body.replace("{{%s}}" % name, value)
    leftover = re.search(r"\{\{[A-Z_]+\}\}", body)
    if leftover:
        raise ValueError("the verify page left %s unfilled" % leftover.group(0))
    return body


def cached_report() -> tuple[str, str, str] | None:
    """(measurement, fetched_at, 'version N, M bytes') or None.

    Reads the same JSON /attestation serves; no device call on a page view.
    """
    try:
        with open(ATTEST_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("available") is not True:
        return None
    measurement = data.get("measurement")
    fetched_at = data.get("fetched_at")
    version = data.get("report_version")
    size = data.get("report_size")
    if not (isinstance(measurement, str) and HEX96_RE.match(measurement)):
        return None
    if not (isinstance(fetched_at, str) and ISO_RE.match(fetched_at)):
        return None
    if not isinstance(version, int) or isinstance(version, bool):
        return None
    if not isinstance(size, int) or isinstance(size, bool):
        return None
    return measurement, fetched_at, "version %d, %d bytes" % (version, size)


def render_faq() -> str:
    """The FAQ: the access model and the three gaps, in the deck's sentences.

    The page adds no claim of its own: every sentence is a row in
    docs/CLAIMS.md, and tests/test_claims.py checks that mechanically.
    """
    return page("faq.html", TITLE="Questions \u2014 Odile", ROBOTS="index")


def render_legal(name: str, title: str) -> str:
    """The paperwork: privacy and terms, in the same voice.

    Static pages with no JavaScript. The privacy page's inventory is bound to
    the live schema by tests/test_legal.py; its prose is bound to CLAIMS.md by
    tests/test_claims.py. Terms makes no privacy or security claim that is not
    also a deck row. `/abuse` is retired to a 301 at `/terms` (ODL-903): every
    sentence it carried lives on one of these two pages.
    """
    return page(name, TITLE="%s \u2014 Odile" % title, ROBOTS="index")


def verifier_bundle() -> bytes:
    """The verifier and everything it needs, as one deterministic tar.gz.

    A judge can run the proof from the page without a repository checkout. The
    archive is built from the reviewed files in this tree; no request can name
    a path outside VERIFIER_BUNDLE_FILES.

    The gzip header carries ``mtime=0`` and every tar member carries mtime 0,
    so the bytes — and the sha256 the page names — depend on the reviewed files
    alone, not on the second the service happened to build them. Tarfile's
    default gzip writer stamps the current time, which made the published hash
    move on every restart with identical inputs.
    """
    global _bundle
    if _bundle is not None:
        return _bundle
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
            for source, arcname, mode in VERIFIER_BUNDLE_FILES:
                with open(os.path.join(ROOT, source), "rb") as handle:
                    data = handle.read()
                info = tarfile.TarInfo(arcname)
                info.size = len(data)
                info.mode = mode
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                tar.addfile(info, io.BytesIO(data))
    _bundle = buf.getvalue()
    return _bundle


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_activation(con, *, slug: str, detail: dict, created_at: str | None = None) -> bool:
    """Write the one `activated` event for a guest's first user-requested file.

    The producer is the guest's own record, carried by a signed heartbeat and
    handed to this function by the receiver (`scripts/heartbeat.py`). The
    ordering that makes the event true is checked here, against the records HQ
    already holds: the tenant exists and is installed, and the event log holds
    no earlier `activated` line for it. A second file, a second heartbeat and
    a replayed body therefore all land on the existing row.

    One statement, so two receiver threads cannot both see "absent" and both
    insert: SQLite serialises the write, and the `NOT EXISTS` is evaluated
    under the same lock as the insert.
    """
    stamp = created_at or now_iso()
    cur = con.execute(
        "INSERT INTO events (tenant_id, kind, detail, created_at)"
        " SELECT t.id, 'activated', ?, ? FROM tenants AS t"
        " WHERE t.slug = ? AND t.installed_at IS NOT NULL"
        "   AND NOT EXISTS (SELECT 1 FROM events AS e"
        "                   WHERE e.tenant_id = t.id AND e.kind = 'activated')",
        (json.dumps(detail, sort_keys=True), stamp, slug),
    )
    con.commit()
    return cur.rowcount == 1


# ---------------------------------------------------------------------- server

class Handler(BaseHTTPRequestHandler):
    server_version = "odile"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # no access log, by design
    def log_message(self, fmt, *args):
        pass

    def send_response(self, code, message=None):
        """Omit the Server header: the reverse proxy sets one, and a second
        copy of it is just noise."""
        self.log_request(code)
        self.send_response_only(code, message)
        self.send_header("Date", self.date_time_string())

    def _send(self, code, body, ctype="text/html; charset=utf-8", head=False, cache="no-store",
              location=None, headers=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        if location is not None:
            self.send_header("Location", location)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), interest-cohort=()")
        self.send_header(
            "Content-Security-Policy",
            csp_for(body),
        )
        self.end_headers()
        if not head:
            self.wfile.write(data)

    # -- routing ----------------------------------------------------------

    def do_HEAD(self):
        self._dispatch(head=True)

    def do_GET(self):
        self._dispatch(head=False)

    def _dispatch(self, head):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)

        if path in ("/", "/index.html"):
            token = (qs.get("t") or [""])[0]
            if token:
                con = db()
                row = con.execute("SELECT email FROM waitlist WHERE token = ?", (token,)).fetchone()
                con.close()
                if row:
                    return self._send(200, render_index(
                        done=True, email=row["email"],
                        title="You're on the list \u2014 Odile", robots="noindex"), head=head)
            # The bench serves the v3 home page at `/`; production, which does
            # not set ODILE_HOME, keeps the shipped waitlist (t_a7052e95).
            if home_enabled():
                return self._send(200, render_home(), head=head)
            return self._send(200, render_index(), head=head)
        if path == "/register":
            # The door is the bench's until A7 (ODL-949): production answers
            # 302 to the waitlist before the page renders.
            if not register_open():
                return self._send(302, "", head=head, location="/")
            return self._send(200, render_register(), head=head)
        if path == "/confirm":
            token = (qs.get("t") or [""])[0].strip()
            if not token:
                return self._send(405, "method not allowed: POST a confirmation token\n",
                                  "text/plain; charset=utf-8", head=head)
            return self._confirm_page(token, head)
        if path in ("/login", "/signin"):
            # ODL-1010: the note is the sign-out landing only, never a plain
            # visit; the form still posts to the path the browser is on. The
            # sentence must be true where it lands (ODL-1009 C5), so a signed-in
            # browser that types the URL itself is not told a session ended —
            # the ODL-1009 round-2 nit-later this card carries.
            return self._send(200, render_account(
                title="Sign in \u2014 Odile",
                body=signin_body(
                    action=path,
                    signed_out=bool(qs.get("signed-out"))
                    and self._session_account() is None)), head=head)
        if path == "/forgot":
            # The account reset (ODL-578): one form, no token, no mail.
            return self._send(200, render_forgot(), head=head)
        if path == "/forgot/done":
            return self._forgot_done(head)
        if path == "/account":
            return self._account_page(head)
        if path == "/account/email/confirm":
            # The mailed link's one action (ODL-962). It is answered before the
            # `/account/<slug>` branch below, which would read the rest of the
            # path as a machine name.
            return self._account_email_confirm(head, qs)
        if path == "/admin":
            return self._admin_page(head, qs)
        if path == "/admin/invitations":
            return self._admin_invitations(head, qs)
        if path == "/admin/log":
            return self._admin_log_view(head, qs)
        if path.startswith("/admin/accounts/"):
            # The object's own URL. The gate inside runs before the id is
            # parsed, so a non-admin cannot probe which ids exist.
            return self._admin_detail(head, path[len("/admin/accounts/"):], qs)
        if path == "/account/signout":
            # POST only (ODL-1010, memo §4.3). Answered before the
            # `/account/<slug>` branch below, which would read "signout" as a
            # machine name and answer the branded 404 whose sentence ("belongs
            # to another account") is false. A link, a prefetch or a crawler
            # ends nothing.
            return self._send(405, "method not allowed: POST to sign out\n",
                              "text/plain; charset=utf-8", head=head)
        if path.startswith("/account/"):
            # The same page addressed by the machine it belongs to: a
            # signed-in request for another account's machine is a branded 404
            # with one way back, not bare text (Brand gate round 2, should 2).
            slug = path[len("/account/"):].strip("/")
            if path not in ("/account/retry", "/account/resend") and slug \
                    and "/" not in slug:
                return self._account_page(head, slug)
            return self._account_missing(head)
        if path == "/claim":
            # The one-time token in the invite is what opens the page. A bare
            # GET keeps the method note ODL-220 pinned for an API caller.
            token = (qs.get("t") or [""])[0].strip()
            if not token:
                return self._send(405, "method not allowed: POST a claim\n",
                                  "text/plain; charset=utf-8", head=head)
            return self._claim_page(token, head)
        if path == "/ceremony":
            return self._send(200, render_ceremony(), head=head)
        if path == "/first-visit-preview":
            # A read-only snapshot of the reviewed first-visit screen (ODL-500).
            # It is a public page like the others: no form, no script, and the
            # same paper/ink tokens and embedded Cormorant face.
            return self._send(200, page(
                "first-visit-preview.html",
                TITLE="First visit — Odile",
                BRAND='<a class="brand" href="/">Odile</a>',
            ), head=head)
        if path == "/attestation":
            return self._send(200, self._attestation(), "application/json", head=head)
        if path == "/verify":
            # GET and HEAD alike: the HQ app is not the machine the demo's
            # sentence describes (ODL-562). Only the demo host renders the
            # page, so a DNS fallback cannot loop; a tenant always renders.
            role = app_role()
            host = (self.headers.get("Host") or "").split(":", 1)[0].strip().lower()
            if role == "demo" and host != DEMO_HOST:
                return self._send(302, "", head=head, location=DEMO_VERIFY_URL)
            return self._send(200, render_verify(role), head=head)
        if path == "/faq":
            return self._send(200, render_faq(), head=head)
        if path == "/privacy":
            return self._send(200, render_legal("privacy.html", "Privacy"), head=head)
        if path == "/terms":
            return self._send(200, render_legal("terms.html", "Terms"), head=head)
        if path == "/abuse":
            # The page is retired, the address is not: a conventional abuse
            # report belongs in the same spool as every other message, and
            # every sentence the page carried lives on privacy or terms.
            # 301, not the signup flow's 303, because the move is permanent —
            # and no query string is carried, or the redirect would become a
            # second front door into this service.
            return self._permanent_redirect("/terms")
        if path == "/judge":
            # The page is retired, the address is not: both cards of the posted
            # demo cut print it. A judge who types it lands on the tenant's own
            # sign-in page. 301, not the signup flow's 303, because the move is
            # permanent — and no query string is carried, or the redirect would
            # become a second front door into this service.
            return self._permanent_redirect(DEMO_LOGIN_URL)
        if path == "/roadmap":
            # State, not a page: read on every request so a regeneration lands
            # without a restart, and let neither the browser nor a proxy keep a
            # copy. A missing file is one line of 503, not a traceback.
            try:
                with open(ROADMAP_PATH, "rb") as handle:
                    state = handle.read()
            except OSError:
                return self._send(503, "roadmap not generated yet\n",
                                  "text/plain; charset=utf-8", head=head)
            return self._send(200, state, "text/html; charset=utf-8", head=head,
                              cache="no-store")
        if path == "/status":
            # The same renderer as `status/status.py --stdout`, computed from
            # the heartbeat history on every request: a regeneration lands
            # without a restart and no visitor reads a stale figure. A database
            # without the heartbeat history is one line of 503, not a
            # traceback; the page names no tenant by construction.
            try:
                body, _ = status_page.build(DB_PATH)
            except status_page.StatusError:
                return self._send(503, "the status page has no history yet\n",
                                  "text/plain; charset=utf-8", head=head,
                                  cache="no-store")
            return self._send(200, body, "text/html; charset=utf-8", head=head,
                              cache="no-store")
        if path == "/odile-verify.tar.gz":
            return self._send(200, verifier_bundle(), "application/gzip", head=head,
                              cache="public, max-age=300")
        if path == "/odile-signing-key.pub":
            # The public key, not a page: no JavaScript, no request, one copy.
            try:
                key = signing_key()
            except OSError:
                return self._send(500, "signing key unavailable\n",
                                  "text/plain; charset=utf-8", head=head)
            return self._send(200, key, "application/x-pem-file", head=head,
                              cache="public, max-age=300")
        if path in RELEASE_FILES:
            # A release is never served stale: read the file on every request,
            # and let neither the browser nor the guest keep a copy.
            name, ctype = RELEASE_FILES[path]
            try:
                with open(os.path.join(RELEASE_DIR, name), "rb") as handle:
                    data = handle.read()
            except OSError:
                return self._send(404, "not found\n", "text/plain; charset=utf-8",
                                  head=head)
            return self._send(200, data, ctype, head=head, cache="no-store")
        if path == "/health":
            return self._send(200, "ok\n", "text/plain; charset=utf-8", head=head)
        if path == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8", head=head)
        if path in ICON_FILES:
            name, ctype = ICON_FILES[path]
            try:
                with open(os.path.join(WEB, name), "rb") as handle:
                    icon = handle.read()
            except OSError:
                return self._send(404, "not found\n", "text/plain; charset=utf-8", head=head)
            return self._send(200, icon, ctype, head=head,
                              cache="public, max-age=31536000, immutable")
        if path.startswith("/bg-") and path.endswith(".webp"):
            try:
                with open(os.path.join(WEB, os.path.basename(path)), "rb") as f:
                    art = f.read()
            except OSError:
                return self._send(404, "not found\n", "text/plain; charset=utf-8", head=head)
            return self._send(200, art, "image/webp", head=head,
                              cache="public, max-age=31536000, immutable")
        return self._send(404, "not found\n", "text/plain; charset=utf-8", head=head)

    # -- pages ------------------------------------------------------------

    def _attestation(self):
        try:
            with open(ATTEST_PATH, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {"available": False, "guest": "sev-snp"}
        return json.dumps(data, indent=2) + "\n"

    # -- signup -----------------------------------------------------------

    def _client_ip(self) -> str:
        """Caddy terminates TLS on loopback and sets X-Forwarded-For."""
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1"):
            forwarded = self.headers.get("X-Forwarded-For", "")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return ip

    def _drain_body(self, limit=MAX_BODY):
        """Consume the request body before refusing it; False means close.

        A POST answered without reading its body leaves those bytes in the
        socket. On a kept-alive connection (this handler speaks HTTP/1.1) the
        next request then parses the leftover as its request line: measured
        live, a guest's heartbeat body that answered 405 here made an unrelated
        GET /roadmap answer 400 (ODL-980). Read what we understand; close on
        anything we do not (chunked, oversized, negative or malformed length),
        so a refused body never becomes the next request.
        """
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            return False
        chunked = "chunked" in (self.headers.get("Transfer-Encoding") or "").lower()
        if chunked or length < 0 or length > limit:
            self.close_connection = True
            return False
        if length:
            self.rfile.read(length)
        return True

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/tenant/recovery":
            # The machine's signed push of its recovery-code hash (ODL-578). It
            # is JSON with a signature header, not a form, so it is answered
            # before the form parser touches the body.
            return self._tenant_recovery()
        if path not in ("/waitlist", "/claim", "/register", "/confirm", "/signin",
                        "/login", "/account/retry", "/account/resend",
                        "/account/signout",
                        "/account/email", "/account/delete",
                        "/forgot") + tuple(ADMIN_POST_ROUTES):
            self._drain_body()
            return self._send(405, "method not allowed\n", "text/plain; charset=utf-8",
                              headers={"Connection": "close"} if self.close_connection else None)
        if path == "/register" and not register_open():
            # Closed before the form is parsed: no row, no tenant, no mail.
            # The body is still drained, or the unread bytes become the next
            # request line on a kept-alive connection (RFC 9112 §9.3; measured
            # live as a 501 on the following GET). An oversized or chunked
            # body we do not understand closes the connection instead.
            try:
                length = int(self.headers.get("Content-Length", "0"))
                malformed = False
            except ValueError:
                length = 0
                malformed = True
            chunked = "chunked" in (self.headers.get("Transfer-Encoding") or "").lower()
            if malformed or chunked or length < 0 or length > MAX_BODY:
                self.close_connection = True
                return self._send(302, "", location="/", headers={"Connection": "close"})
            if length:
                self.rfile.read(length)
            return self._send(302, "", location="/")

        try:
            length = int(self.headers.get("Content-Length", "0"))
            malformed = False
        except ValueError:
            length = 0
            malformed = True
        # The retry and resend actions are forms with no fields: an empty body
        # is the request, not a malformed one (the page's button is the POST).
        # A mint is the same: its only field is optional, so no body at all is
        # the fourteen-day default (ODL-966).
        empty_ok = path in ("/account/retry", "/account/resend", "/admin/codes",
                            "/account/signout")
        chunked = "chunked" in (self.headers.get("Transfer-Encoding") or "").lower()
        if malformed or chunked or length < 0 or length > MAX_BODY or (length == 0 and not empty_ok):
            # A body too large to read, a chunked one with no length to read
            # by, or a length we cannot parse stays in the socket, so the
            # refusal closes the connection instead of letting it become the
            # next request line (ODL-980 follow-up; the same rule the 405
            # branch applies).
            close = None
            if malformed or chunked or length < 0 or length > MAX_BODY:
                self.close_connection = True
                close = {"Connection": "close"}
            if path == "/claim":
                return self._send(413, "That request was too large.\n",
                                  "text/plain; charset=utf-8", headers=close)
            if path == "/register":
                return self._send(413, render_register(
                    error="That request was too large."), headers=close)
            if path == "/confirm":
                return self._send(413, render_register(
                    state="confirm", error="That request was too large.",
                    next_action="signin"), headers=close)
            if path == "/forgot":
                return self._send(413, render_forgot(
                    error="That request was too large."), headers=close)
            if path == "/account/email":
                return self._send(413, render_account(
                    title="Change your email \u2014 Odile",
                    body="<h1>Change your email.</h1>"
                         '<p class="lede">That request was too large.</p>'), headers=close)
            return self._send(413, render_account(
                title="Sign in \u2014 Odile", body=signin_body(
                    action=path if path in ("/login", "/signin") else "/signin",
                    error="That request was too large.")), headers=close)

        raw = self.rfile.read(length).decode("utf-8", "replace")
        fields = parse_qs(raw, keep_blank_values=True)
        if path == "/claim":
            return self._claim(fields)
        if path == "/register":
            return self._register(fields)
        if path == "/confirm":
            return self._confirm(fields)
        if path in ("/login", "/signin"):
            return self._signin(fields)
        if path == "/account/retry":
            return self._account_retry()
        if path == "/account/signout":
            return self._account_signout()
        if path == "/account/resend":
            return self._account_resend()
        if path == "/account/email":
            return self._account_email_change(fields)
        if path == "/account/delete":
            return self._account_delete(fields)
        if path == "/forgot":
            return self._forgot(fields)
        if path in ADMIN_POST_ROUTES:
            return getattr(self, ADMIN_POST_ROUTES[path])(fields)
        email_raw = (fields.get("email") or [""])[0]

        # honeypot: filled only by bots. Pretend everything went fine.
        if (fields.get("hp") or [""])[0].strip():
            return self._redirect("/")

        if not allow(self._client_ip()):
            return self._send(429, render_index(
                error="Too many signups from here. Try again in ten minutes.",
                email=email_raw))

        email = valid_email(email_raw)
        if not email:
            return self._send(422, render_index(
                error="That doesn't look like an email address.", email=email_raw))

        con = db()
        token = secrets.token_hex(12)
        stamp = now_iso()
        try:
            cur = con.execute(
                "INSERT INTO waitlist (email, created_at, token) VALUES (?, ?, ?)",
                (email, stamp, token),
            )
        except sqlite3.IntegrityError:
            row = con.execute(
                "SELECT token, unsubscribed FROM waitlist WHERE email = ?", (email,)
            ).fetchone()
            if row is None:
                con.close()
                return self._send(500, render_index(
                    error="Something broke. Try again?", email=email_raw))
            token = row["token"]
            if row["unsubscribed"]:
                con.execute("UPDATE waitlist SET unsubscribed = 0 WHERE email = ?", (email,))
                con.commit()
            con.close()
            return self._redirect("/?t=%s" % quote(token))
        # A new signup is the first event in the funnel; a duplicate is not.
        # The event points at the waitlist row, so `rm` leaves no address behind.
        con.execute(
            "INSERT INTO events (waitlist_id, kind, detail, created_at)"
            " VALUES (?, 'signup', ?, ?)",
            (cur.lastrowid, json.dumps({"source": "web"}), stamp),
        )
        con.commit()
        con.close()
        return self._redirect("/?t=%s" % quote(token))

    # -- claim ------------------------------------------------------------

    def _claim_row(self, token):
        """The claim and its tenant for one token, or None. Read-only."""
        con = db()
        try:
            return con.execute(
                "SELECT c.expires_at AS expires_at, c.used_at AS used_at,"
                " t.email AS email, t.state AS state, t.claimed_at AS claimed_at"
                " FROM claims AS c JOIN tenants AS t ON t.id = c.tenant_id"
                " WHERE c.token_hash = ?",
                (claim.hash_token(token),),
            ).fetchone()
        finally:
            con.close()

    def _claim_page(self, token, head):
        """GET /claim?t=…: the form, the claimed page, or a closed-link page.

        A GET never spends the token.
        """
        row = self._claim_row(token)
        if row is None:
            return self._send(404, render_claim(
                state="error", error="That claim link is not valid."), head=head)
        if row["used_at"] is not None:
            # A replay of the token that claimed this tenant reopens the
            # claimed page; a token revoked by a re-invite stays closed.
            if row["claimed_at"] == row["used_at"]:
                return self._send(200, render_claim(
                    state="done", email=row["email"]), head=head)
            return self._send(409, render_claim(
                state="error", error="That claim link has already been used."), head=head)
        if row["expires_at"] <= now_iso():
            return self._send(410, render_claim(
                state="error", error="That claim link has expired."), head=head)
        if row["state"] in claim.SETTLED_STATES:
            return self._send(409, render_claim(
                state="error", error="That claim link has already been used."), head=head)
        return self._send(200, render_claim(
            state="form", email=row["email"], token=token), head=head)

    def _claim(self, fields):
        """Record a claim: the token, the invited email and one consent tick.

        Two callers share the route. The no-JS page posts ``step=claim`` with
        the email and the consent checkbox, and the service stores a throwaway
        boot key with no private half. A bare token+key POST is the API contract
        ODL-220 pinned and keeps its plain-text answers.

        The paid work happens in the root worker (`python3 -m odilectl.claim
        run --apply`), because the provider and DNS credentials are root-only.
        A claim accepted here is therefore a success before the machine exists:
        the user is told the email will come.
        """
        token = (fields.get("token") or [""])[0].strip()
        key = (fields.get("key") or [""])[0]
        if key.strip():
            return self._claim_api(token, key)
        return self._claim_form(fields, token)

    def _claim_form(self, fields, token):
        """The no-JS page step: consent and the invited address, nothing else."""
        email_raw = (fields.get("email") or [""])[0].strip()
        consent = (fields.get("consent") or [""])[0].strip().lower()

        row = self._claim_row(token)
        if row is None:
            return self._send(404, render_claim(
                state="error", error="That claim link is not valid."))
        if row["used_at"] is not None:
            if row["claimed_at"] == row["used_at"]:
                return self._send(200, render_claim(
                    state="done", email=row["email"]))
            return self._send(409, render_claim(
                state="error", error="That claim link has already been used."))
        if row["expires_at"] <= now_iso():
            return self._send(410, render_claim(
                state="error", error="That claim link has expired."))
        if row["state"] in claim.SETTLED_STATES:
            return self._send(409, render_claim(
                state="error", error="That claim link has already been used."))

        if email_raw:
            email = valid_email(email_raw)
            if not email or email != row["email"]:
                return self._send(422, render_claim(
                    state="form", email=row["email"], token=token, field="email",
                    error="That email does not match the invitation."))
        if consent not in ("yes", "on", "1", "true"):
            return self._send(422, render_claim(
                state="form", email=row["email"], token=token, field="consent",
                error='Tick "I agree to the terms and the privacy policy." '
                      "before you claim."))

        con = db()
        try:
            result = claim.accept(con, token, throwaway_boot_key())
        except claim.ClaimRefused as error:
            if error.status == 422:
                return self._send(422, render_claim(
                    state="form", email=row["email"], token=token,
                    error=error.message))
            if error.status == 409:
                # A double-submit can lose the conditional UPDATE after the
                # row was read; the winner's claim is this token's claim, so
                # answer with the claimed page, not a refusal.
                again = self._claim_row(token)
                if (again is not None and again["used_at"] is not None
                        and again["claimed_at"] == again["used_at"]):
                    return self._send(200, render_claim(
                        state="done", email=again["email"]))
            return self._send(error.status, render_claim(
                state="error", error=error.message))
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return self._send(500, render_claim(
                state="error", error="Something broke. Try again?"))
        finally:
            con.close()
        return self._send(200, render_claim(state="done", email=result.email))

    def _claim_api(self, token, key):
        """The ODL-220 API contract: token and public key, plain-text answers."""
        con = db()
        try:
            claim.accept(con, token, key)
        except claim.ClaimRefused as error:
            return self._send(error.status, error.message + "\n",
                              "text/plain; charset=utf-8")
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return self._send(500, "Something broke. Try again?\n",
                              "text/plain; charset=utf-8")
        finally:
            con.close()
        return self._send(
            200,
            "Your machine is on its way.\n"
            "We will email you when the machine is ready.\n",
            "text/plain; charset=utf-8",
        )

    # -- the machine's recovery push (ODL-578) ----------------------------

    def _json(self, code: int, payload: dict, headers=None) -> None:
        """A JSON answer with the same headers as every other route."""
        return self._send(code, json.dumps(payload, sort_keys=True) + "\n",
                          "application/json", cache="no-store", headers=headers)

    def _tenant_recovery(self):
        """The machine pushes its recovery-code hash; HQ verifies and stores it.

        docs/product/DECISION-one-recovery-code.md §2.3: the guest mints the
        code at the first sign-in and only its scrypt hash crosses the wire.
        The signature is Ed25519 over these exact bytes, checked with `openssl`
        against the key `heartbeat_keys` registered for the slug — the same key
        the heartbeat already rides, so this route adds no secret. The answer
        names neither the hash nor the body, and nothing here is logged.

        Statuses: 200 `changed:true|false` (the second for the same value),
        409 for a slug with no registered key, 400 for a body or a value that
        is not the machine's own shape, 401 for a signature that does not
        verify, 404 for a registered slug with no account.
        """
        try:
            length = int(self.headers.get("Content-Length", "0"))
            malformed = False
        except ValueError:
            length = 0
            malformed = True
        chunked = "chunked" in (self.headers.get("Transfer-Encoding") or "").lower()
        if malformed or chunked or length <= 0 or length > MAX_BODY:
            # There is no length to read by, so a chunked or malformed body
            # stays in the socket: this refusal closes the connection rather
            # than let it become the next request line (ODL-980 follow-up).
            headers = None
            if malformed or chunked or length < 0 or length > MAX_BODY:
                self.close_connection = True
                headers = {"Connection": "close"}
            return self._json(400, {"ok": False,
                                    "error": "a JSON body is required"},
                              headers=headers)
        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self._json(400, {"ok": False, "error": "the body is not JSON"})
        if not isinstance(payload, dict):
            return self._json(400, {"ok": False, "error": "the body is not an object"})
        slug = payload.get("slug")
        instance_id = payload.get("instance_id")
        recovery_hash = payload.get("recovery_hash")
        if not isinstance(slug, str) or not RECOVERY_SLUG_RE.match(slug):
            return self._json(400, {"ok": False, "error": "slug is missing or malformed"})
        if not isinstance(instance_id, str) or not instance_id.strip() \
                or len(instance_id) > 128:
            return self._json(400, {"ok": False,
                                    "error": "instance_id is missing or malformed"})
        if not is_scrypt_verifier(recovery_hash):
            return self._json(400, {"ok": False,
                                    "error": "recovery_hash is not an installer scrypt string"})
        con = db()
        try:
            try:
                registered = con.execute(
                    "SELECT public_key FROM heartbeat_keys WHERE slug = ?",
                    (slug,)).fetchone()
            except sqlite3.OperationalError:
                # The heartbeat store may not exist on this database yet; a
                # missing table is no registered key, not a 500.
                registered = None
            if registered is None:
                return self._json(409, {"ok": False,
                                        "error": "no heartbeat key is registered for that slug"})
            signature = decode_signature(self.headers.get(RECOVERY_HEADER, ""))
            if not signature or not verify_ed25519(
                    body, signature, registered["public_key"]):
                return self._json(401, {"ok": False,
                                        "error": "the signature does not verify"})
            account = con.execute(
                "SELECT id, recovery_hash FROM accounts WHERE slug = ?",
                (slug,)).fetchone()
            if account is None:
                return self._json(404, {"ok": False,
                                        "error": "no account for that machine"})
            tenant = con.execute("SELECT server_id FROM tenants WHERE slug = ?",
                                 (slug,)).fetchone()
            # The recorded machine id: the tenant's (the record of the machine)
            # or, when that row is still empty, the account's copy. When neither
            # is recorded yet the signed slug is the only identity there is.
            recorded = tenant["server_id"] if tenant is not None else None
            if not recorded:
                owner = con.execute("SELECT server_id FROM accounts WHERE id = ?",
                                    (int(account["id"]),)).fetchone()
                recorded = owner["server_id"] if owner is not None else None
            if recorded and recorded != instance_id:
                return self._json(400, {"ok": False,
                                        "error": "instance_id is not this machine"})
            if account["recovery_hash"] == recovery_hash:
                return self._json(200, {"ok": True, "changed": False})
            con.execute("UPDATE accounts SET recovery_hash = ? WHERE id = ?",
                        (recovery_hash, int(account["id"])))
            con.commit()
        finally:
            con.close()
        return self._json(200, {"ok": True, "changed": True})

    # -- accounts ---------------------------------------------------------

    def _secure(self) -> bool:
        """True when the browser reached the app over TLS (Caddy's header)."""
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0]
        return proto.strip().lower() == "https"

    def _same_origin(self) -> bool:
        """Refuse a cross-site POST when the browser names its origin.

        A no-JS form post carries `Origin` in every current browser and
        `Referer` under the default policy; a browser that sends neither (a
        strict privacy setting) is allowed, so the page works without JS. The
        comparison is against the request's own `Host`, which Caddy sets from
        the site it matched, not from the client.
        """
        origin = (self.headers.get("Origin") or "").strip()
        if not origin or origin == "null":
            origin = (self.headers.get("Referer") or "").strip()
            if not origin:
                return True
        host = (self.headers.get("Host") or "").strip().lower()
        try:
            named = urlparse(origin).netloc.strip().lower()
        except ValueError:
            return False
        return bool(host) and named == host

    def _cross_site_refused(self, surface: str):
        """The one 403 body for a form POST that names another site's Origin.

        The guard is `_same_origin`, and every caller runs it before it reads a
        field, so the refusal changes no state. This only gives the refusal a
        designed answer: the account page's paper, the sentence that names it,
        and the link back to the page whose form was refused. `surface` names
        that page, so no handler invents a second wording (ODL-978's nit-later
        card).
        """
        back, label = REFUSAL_BACK[surface]
        return self._send(403, render_refusal(back=back, label=label))

    def _cookie_pair(self, row) -> dict:
        return {"Set-Cookie": cookie_header(int(row["id"]), int(row["session_epoch"]),
                                            secure=self._secure())}

    def _cookie_value(self) -> str | None:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            name, _, value = part.strip().partition("=")
            if name == SESSION_COOKIE:
                return value.strip()
        return None

    def _session_account(self):
        """The account row a signed-in browser names, or None. Read-only.

        The cookie's epoch must equal the row's: a bump (ODL-578's password
        change) ends every browser that was signed in before it, including a
        second one that never sees the new value.
        """
        parsed = read_session(self._cookie_value())
        if parsed is None:
            return None
        account_id, epoch = parsed
        con = db()
        try:
            row = con.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        finally:
            con.close()
        if row is None or int(row["session_epoch"]) != epoch:
            return None
        return row

    def _account_page(self, head, slug: str | None = None):
        """The finished page, read from the account row and its tenant row.

        A signed-out request goes to /login. A signed-in request naming a
        machine other than this account's is 404: the page is the person's, not
        a directory of tenants.
        """
        row = self._session_account()
        if row is None:
            return self._send(303, "", head=head, location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        if slug is not None and slug != row["slug"]:
            return self._account_missing(head, row)
        con = db()
        try:
            tenant = con.execute("SELECT * FROM tenants WHERE slug = ?",
                                 (row["slug"],)).fetchone()
            owns_machine = account_owns_machine(con, row, tenant=tenant)
            repointed = is_repoint(con, row)
            pending = pending_change(con, row["id"])
            tls = tenant_tls(con, row["slug"])
        finally:
            con.close()
        return self._send(200, render_account_page(
            row, tenant=tenant, repointed=repointed, tls=tls,
            email_change="pending" if pending is not None else None,
            owns_machine=owns_machine), head=head)

    def _repointed(self, row) -> bool:
        con = db()
        try:
            return is_repoint(con, row)
        finally:
            con.close()

    def _account_missing(self, head, row=None):
        """A signed-in 404 in the page's own paper, one link back to /account.

        A signed-out browser gets the same redirect /account gives. The page
        names no machine: the address asked for may be another account's.
        """
        if row is None:
            row = self._session_account()
        if row is None:
            return self._send(303, "", head=head, location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        return self._send(404, render_account_page(row, state="missing"), head=head)

    def _admin_account(self):
        """(the signed-in admin row, None) or (row-or-None, "login"|"forbidden")."""
        row = self._session_account()
        if row is None:
            return None, "login"
        if not is_admin_email(row["email"]):
            return row, "forbidden"
        return row, None

    def _admin_gate(self, head: bool = False):
        """The one gate: (the admin's row, None) or (None, True) once refused.

        It runs before any id or query is parsed on every `/admin*` path, so a
        non-admin's `/admin/accounts/<id>` is 403 before the row is looked up
        and the detail path is not an id oracle. `_send` answers without
        returning a value, so the refusal must pair the sent answer with a
        truthy sentinel: pairing it with `_send`'s None made `if denied:` read
        as admitted, and every admin POST ran on with `actor=None` after its
        303/403 had already gone out (measured 2026-12-29, t_6fb77ca2: an
        anonymous POST /admin/delete destroyed the machine before crashing on
        `actor["email"]`; the late destroy flaked `DeleteTests` under load).
        """
        row, verdict = self._admin_account()
        if verdict == "login":
            self._send(303, "", head=head, location="/login",
                       headers={"Set-Cookie": _clear_cookie()})
            return None, True
        if verdict == "forbidden":
            self._send(403, render_admin(allowed=False), head=head)
            return None, True
        return row, None

    def _admin_console(self, status: int, view: str, body: str, head: bool = False,
                       title: str | None = None):
        """One console answer: the shell, one view's body, this request's status.

        `view` is the tab that is current (the detail marks Accounts, since it
        is a row's destination and never a tab) and `title` is the document's
        own name, which the detail sets apart from its tab.
        """
        return self._send(status, render_admin(allowed=True, view=view, body=body,
                                               title=title or ADMIN_TITLES[view]),
                          head=head)

    def _admin_rows(self):
        """Every account with the tenant record its slug joins to (ODL-1005).

        One LEFT JOIN, one Status cell: the account row is the person and the
        order queue, the tenant row is the machine (`state` is the boot
        record's word, `server_id` the machine the record holds). LEFT, so an
        account whose tenant row is absent — or whose tenant row names no
        machine — still has a row on the page; `tenants.slug` is UNIQUE, so the
        join cannot duplicate an account. Ordering, filtering and paging are the
        view's job (`accounts_view`), because the Status word is computed.
        """
        con = db()
        try:
            return con.execute(
                "SELECT a.id AS id, a.email AS email, a.slug AS slug,"
                " a.email_verified_at AS email_verified_at,"
                " a.provision_state AS provision_state,"
                " a.key_label AS key_label, a.key_prefix AS key_prefix,"
                " a.server_id AS server_id,"
                " t.state AS tenant_state, t.expires_at AS tenant_expires_at,"
                " t.server_id AS tenant_server_id"
                " FROM accounts AS a LEFT JOIN tenants AS t ON t.slug = a.slug"
                " ORDER BY a.id").fetchall()
        finally:
            con.close()

    def _admin_row(self, account_id: int):
        """One account with the tenant join the detail's Status cell reads."""
        con = db()
        try:
            return con.execute(
                "SELECT a.id AS id, a.email AS email, a.slug AS slug,"
                " a.email_verified_at AS email_verified_at,"
                " a.provision_state AS provision_state,"
                " a.key_label AS key_label, a.key_prefix AS key_prefix,"
                " a.server_id AS server_id,"
                " t.state AS tenant_state, t.expires_at AS tenant_expires_at,"
                " t.server_id AS tenant_server_id"
                " FROM accounts AS a LEFT JOIN tenants AS t ON t.slug = a.slug"
                " WHERE a.id = ?", (int(account_id),)).fetchone()
        finally:
            con.close()

    def _admin_code_rows(self):
        """Every invitation code, newest minted first, with its account.

        The join is what puts a redeemer's address beside a redeemed code; a
        code whose account has been deleted keeps its row with `account_id`
        NULL (the foreign key's action), and `_code_redeemer` then reads the
        address the redemption wrote into `detail`.
        """
        con = db()
        try:
            return con.execute(
                "SELECT c.*, a.email AS account_email"
                " FROM invitation_codes AS c"
                " LEFT JOIN accounts AS a ON a.id = c.redeemed_by_account_id"
                " ORDER BY c.id DESC").fetchall()
        finally:
            con.close()

    def _admin_log_page(self, action: str, actor: str, page: int):
        """(the page's lines, the matching line count, every line's count, page).

        The filter is the store's own `admin_log.action`/`actor` column, exact
        match, and the order is `id DESC` — the newest first, so a line's place
        is its insert order and never a clock the host can step back.
        """
        where = []
        params: list = []
        if action != "all":
            where.append("l.action = ?")
            params.append(action)
        if actor != "all":
            where.append("l.actor = ?")
            params.append(actor)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        con = db()
        try:
            total = con.execute("SELECT count(*) FROM admin_log").fetchone()[0]
            shown = con.execute(
                "SELECT count(*) FROM admin_log AS l" + clause, params).fetchone()[0]
            pages = max(1, (shown + CONSOLE_PAGE_SIZE - 1) // CONSOLE_PAGE_SIZE)
            page = min(max(1, page), pages)
            rows = con.execute(
                "SELECT l.id, l.created_at, l.actor, l.action,"
                " l.previous_email, l.new_email, l.detail,"
                " a.email AS account_email"
                " FROM admin_log AS l"
                " LEFT JOIN accounts AS a ON a.id = l.account_id"
                + clause + " ORDER BY l.id DESC LIMIT ? OFFSET ?",
                params + [CONSOLE_PAGE_SIZE,
                          (page - 1) * CONSOLE_PAGE_SIZE]).fetchall()
            return rows, shown, total, page
        finally:
            con.close()

    def _admin_log_facets(self) -> tuple[list[str], list[str]]:
        """The distinct actions and actors the log's two filters offer."""
        con = db()
        try:
            actions = [row[0] for row in con.execute(
                "SELECT DISTINCT action FROM admin_log ORDER BY action")]
            actors = [row[0] for row in con.execute(
                "SELECT DISTINCT actor FROM admin_log ORDER BY actor")]
            return actions, actors
        finally:
            con.close()

    def _machine_backup(self, slug: str) -> dict:
        """The machine's own backup facts, from the record the timer keeps.

        `odilectl health` writes `last_backup_at` into `tenant_state.detail`;
        `odilectl destroy` writes the survey's `backup` object there. Either is
        the machine's backup; absent both, no backup was recorded. Nothing here
        reads the provider.
        """
        con = db()
        try:
            row = con.execute("SELECT detail FROM tenant_state WHERE slug = ?",
                              (slug,)).fetchone()
        finally:
            con.close()
        detail: dict = {}
        if row is not None:
            try:
                parsed = json.loads(row["detail"] or "{}")
            except (TypeError, ValueError):
                parsed = {}
            if isinstance(parsed, dict):
                detail = parsed
        facts = dict(detail.get("backup")) if isinstance(
            detail.get("backup"), dict) else {}
        if detail.get("last_backup_at") is not None:
            facts.setdefault("last_backup_at", detail["last_backup_at"])
        return facts

    def _detail_row(self, fields):
        """The account a form was posted from: its hidden id, else the email typed.

        The detail page carries the account's id in a hidden field, so an
        action always answers on the object's own page even when the operator
        types a different address. A hand-made post with no id falls back to
        the exact address, and one that names no account answers None.
        """
        raw = (fields.get("account_id") or [""])[0].strip()
        try:
            account_id = int(raw, 10)
        except ValueError:
            account_id = 0
        if account_id > 0:
            row = self._admin_row(account_id)
            if row is not None:
                return row
        typed = (fields.get("email") or fields.get("current_email") or [""])[0].strip()
        if typed:
            exact = self._account_exactly(typed)
            if exact is not None:
                return self._admin_row(int(exact["id"]))
        return None

    def _repoint_notice(self, account_id: int) -> str:
        """The success sentence for `?repointed=1`, from the line the action wrote."""
        con = db()
        try:
            line = con.execute(
                "SELECT previous_email, new_email FROM admin_log"
                " WHERE account_id = ? AND action = ? ORDER BY id DESC LIMIT 1",
                (int(account_id), REPOINT_ACTION)).fetchone()
        finally:
            con.close()
        if line is None or not line["new_email"]:
            return "The email is changed."
        return ("The email is changed. The confirmation goes to %s; the notice"
                " to %s. The machine is untouched."
                % (line["new_email"], line["previous_email"] or ""))

    def _accounts_answer(self, status: int, *, notice: str = "", head: bool = False):
        """The Accounts view as one action's answer, for a post with no object."""
        body = accounts_view(self._admin_rows(), read_keys_usage(),
                             {"q": "", "state": "all", "sort": "email",
                              "dir": "asc", "page": 1}, notice=notice)
        return self._admin_console(status, "accounts", body, head=head)

    def _detail_answer(self, account, status: int, *, error: str = "",
                       field: str = "", values: dict | None = None,
                       notice: str = "", head: bool = False):
        """The object's own page as one action's answer."""
        body = detail_view(account, read_keys_usage(),
                           self._machine_backup(str(account["slug"])),
                           notice=notice, error=error, field=field, values=values)
        return self._admin_console(status, "accounts", body, head=head,
                                   title=ADMIN_TITLES["detail"])

    def _invitations_answer(self, status: int, *, head: bool = False, **fields):
        """The Invitations view as one action's answer (a mint, a revoke)."""
        body = invitations_view(self._admin_code_rows(),
                               {"state": "all", "page": 1}, **fields)
        return self._admin_console(status, "invitations", body, head=head)

    def _admin_page(self, head, qs):
        """GET /admin: the Accounts view — find an account, then open it."""
        _row, denied = self._admin_gate(head)
        if denied:
            return denied
        body = accounts_view(self._admin_rows(), read_keys_usage(),
                             console_query(qs), notice=_deleted_notice(qs))
        return self._admin_console(200, "accounts", body, head=head)

    def _admin_invitations(self, head, qs):
        """GET /admin/invitations: mint a code, read the list, revoke one."""
        _row, denied = self._admin_gate(head)
        if denied:
            return denied
        state = (qs.get("state") or [""])[0].strip() or "all"
        if state not in [value for value, _label in CODE_FILTERS]:
            state = "all"
        confirm = normalise_invitation_code((qs.get("confirm") or [""])[0])[
            :INVITATION_PREFIX]
        body = invitations_view(
            self._admin_code_rows(), {"state": state, "page": console_page(
                (qs.get("page") or [""])[0])},
            confirm=confirm if re.fullmatch(r"[%s]{%d}" % (
                INVITATION_ALPHABET, INVITATION_PREFIX), confirm) else "")
        return self._admin_console(200, "invitations", body, head=head)

    def _admin_log_view(self, head, qs):
        """GET /admin/log: read what was done, by whom, when — newest first."""
        _row, denied = self._admin_gate(head)
        if denied:
            return denied
        actions, actors = self._admin_log_facets()
        action = (qs.get("action") or [""])[0].strip()[:64] or "all"
        actor = (qs.get("actor") or [""])[0].strip()[:254] or "all"
        # The filter is the store's exact value, so a URL naming an action the
        # store has never logged is the empty state the spec names
        # (`No line is a delete.`), not a silent reset to the unfiltered log.
        if action != "all" and action not in actions:
            actions = sorted(set(actions) | {action})
        if actor != "all" and actor not in actors:
            actors = sorted(set(actors) | {actor})
        page = console_page((qs.get("page") or [""])[0])
        rows, shown, total, page = self._admin_log_page(action, actor, page)
        body = log_view(rows, shown, total,
                        {"action": action, "actor": actor, "page": page},
                        actions=actions, actors=actors)
        return self._admin_console(200, "log", body, head=head)

    def _admin_detail(self, head, raw_id, qs):
        """GET /admin/accounts/<id>: act on one account, or say it is not here."""
        _row, denied = self._admin_gate(head)
        if denied:
            return denied
        try:
            account_id = int(str(raw_id).strip("/"), 10)
        except (TypeError, ValueError):
            account_id = 0
        account = self._admin_row(account_id) if account_id > 0 else None
        if account is None:
            return self._admin_console(404, "accounts", missing_account_view(),
                                       head=head,
                                       title=ADMIN_TITLES["missing"])
        notice = ""
        if (qs.get("repointed") or [""])[0] == "1":
            notice = self._repoint_notice(account_id)
        body = detail_view(account, read_keys_usage(),
                           self._machine_backup(str(account["slug"])),
                           notice=notice)
        return self._admin_console(200, "accounts", body, head=head,
                                   title=ADMIN_TITLES["detail"])

    def _admin_delete(self, fields):
        """POST /admin/delete: run the offboard, then remove the row and log it.

        ODL-964, A6's exit criteria 3 and 4; ODL-982 re-cut it and ODL-1034
        moved the form onto the account's own page. The order is the card's:
        the account's address typed exactly is required first (nothing is
        written for a bad field), then the same `odilectl destroy` a human runs
        — as root, through the one sudoers verb — with the account's slug,
        `--skip-export` (the recorded backup is the copy when one exists) and
        the one backup choice, `keep30`. Only a destroy that completed reaches
        the write: the `accounts` row's deletion and the append-only admin log
        line, one transaction. The `tenants` record stays `destroyed` — the
        privacy page's own sentence — and a second POST for the same address
        answers `Already deleted.` with no second line.

        ODL-1035: the confirmation names the state the destroy measured. The
        destroyed row's `detail.backup.status` is `reported` when a backup
        exists (today's date sentence); `no_backup`/`no_heartbeat` says no
        backup was recorded, so nothing is kept and nothing is restorable.
        """
        if not self._same_origin():
            return self._cross_site_refused("admin")
        actor, denied = self._admin_gate()
        if denied:
            return denied
        typed = (fields.get("email") or [""])[0].strip()
        # The second delete: the account row is gone, so the object page cannot
        # answer, and the machine record is the proof. Checked before the row
        # lookup, or the one harmless press answers `No account has that email.`
        if typed and valid_email(typed) and self._account_exactly(typed) is None \
                and self._destroyed_named(typed):
            return self._send(303, "", location="/admin?deleted=already")
        target = self._detail_row(fields)
        if target is None:
            return self._accounts_answer(404, notice=ADMIN_ERRORS["no-account"])

        def answer(status, *, error="", field="", values=None):
            return self._detail_answer(
                target, status, error=error, field=field,
                values=values or {"delete_email": typed})

        choice = DELETE_CHOICES[0]
        if not typed or not valid_email(typed):
            return answer(422, error=ADMIN_ERRORS["shape"], field="delete_email")
        account = self._account_exactly(typed)
        if account is None:
            if self._destroyed_named(typed):
                # The second attempt: the machine record is the proof, and
                # nothing is called, written or timed.
                return self._send(303, "", location="/admin?deleted=already")
            return answer(404, error=ADMIN_ERRORS["no-account"], field="delete_email")

        con = db()
        try:
            owns_machine = account_owns_machine(con, account)
        finally:
            con.close()
        if owns_machine:
            outcome = run_destroy(account["slug"], choice)
            if not outcome["ok"]:
                return answer(502, error=outcome["error"] or "The destroy did not complete.",
                              field=DELETE_ACTION)

        slug = account["slug"]
        address = account["email"]
        backup = self._tenant_backup(slug)
        con = db()
        try:
            # The line first, the row second: the log's foreign key is
            # ON DELETE SET NULL, so the delete that follows in the same
            # transaction leaves the line's `account_id` NULL and the address
            # in `previous_email`/`detail` for the console to show.
            log_admin(con, actor["email"], DELETE_ACTION,
                      account_id=int(account["id"]), previous_email=address,
                      detail={"email": address, "backup_choice": choice,
                              "slug": slug})
            con.execute("DELETE FROM accounts WHERE id = ?", (int(account["id"]),))
            con.commit()
        except sqlite3.Error:
            con.rollback()
            traceback.print_exc(file=sys.stderr)
            return answer(500, error=(
                "The machine is released but the account row was not removed. "
                "Run the delete again."), field=DELETE_ACTION)
        finally:
            con.close()

        purge_at = backup.get("purge_after")
        if backup.get("status") == "reported":
            if isinstance(purge_at, str) and re.fullmatch(
                    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", purge_at):
                return self._send(303, "", location="/admin?deleted=keep30&purge=%s"
                                  % quote(purge_at))
            return self._send(303, "", location="/admin?deleted=keep30")
        # ODL-1035: the row was destroyed with no recorded backup
        # (`no_backup` or `no_heartbeat`), so there is no copy and no date.
        return self._send(303, "", location="/admin?deleted=none")

    def _account_exactly(self, address: str):
        """The account whose stored address is exactly what was typed."""
        con = db()
        try:
            return con.execute(
                "SELECT * FROM accounts WHERE email = ?", (address,)).fetchone()
        finally:
            con.close()

    def _destroyed_named(self, address: str) -> bool:
        """True when a destroyed machine record still carries this address.

        The machine record is `tenant_state` (the destroy's writer); the
        address lives on the legacy `tenants` row for the same slug, which is
        the one the re-point action keeps in step. So the second POST finds
        the destroyed record even though the account row is gone.
        """
        con = db()
        try:
            row = con.execute(
                "SELECT 1 FROM tenant_state AS s JOIN tenants AS t ON t.slug = s.slug"
                " WHERE t.email = ? AND s.state = 'destroyed'",
                (address,)).fetchone()
        finally:
            con.close()
        return row is not None

    def _tenant_backup(self, slug: str) -> dict:
        """The destroyed row's `detail.backup`, read after the destroy."""
        con = db()
        try:
            row = con.execute(
                "SELECT detail FROM tenant_state WHERE slug = ?", (slug,)).fetchone()
        finally:
            con.close()
        if row is None:
            return {}
        try:
            detail = json.loads(row["detail"] or "{}")
        except (TypeError, ValueError):
            return {}
        backup = detail.get("backup") if isinstance(detail, dict) else None
        return backup if isinstance(backup, dict) else {}

    def _admin_repoint(self, fields):
        """POST /admin/repoint: rewrite the address, log it, queue both notices.

        docs/product/DECISION-password-reset.md §5 steps 2-4. The write is one
        transaction: the account's address (verified_at null, a fresh
        confirmation token), the machine's owner record, and the append-only
        admin log. `password_hash` and `recovery_hash` are not touched — the
        password and the code are not tied to the address. The two messages are
        queued after the commit; a delivery bounce on the old one is a later
        event and cannot undo the change.
        """
        if not self._same_origin():
            return self._cross_site_refused("admin")
        actor, denied = self._admin_gate()
        if denied:
            return denied
        current_raw = (fields.get("current_email") or [""])[0]
        new_raw = (fields.get("new_email") or [""])[0]
        values = {"current_email": current_raw.strip(), "new_email": new_raw.strip()}
        target = self._detail_row(fields)
        if target is None:
            return self._accounts_answer(404, notice=ADMIN_ERRORS["no-account"])

        def refused(status, message, field=""):
            return self._detail_answer(target, status, error=message, field=field,
                                       values=values)

        current = valid_email(current_raw)
        if not current:
            return refused(422, ADMIN_ERRORS["shape"], "current_email")
        new = valid_email(new_raw)
        if not new:
            return refused(422, ADMIN_ERRORS["shape"], "new_email")
        if new == current:
            return refused(422, ADMIN_ERRORS["same"], "new_email")

        token = secrets.token_hex(32)
        con = db()
        try:
            row = con.execute(
                "SELECT * FROM accounts WHERE email = ?", (current,)).fetchone()
            if row is None:
                return refused(404, ADMIN_ERRORS["no-account"], "current_email")
            # An address belongs to one account and one machine record; the
            # new one may be neither this account's nor another's.
            taken = con.execute(
                "SELECT 1 FROM accounts WHERE email = ? AND id != ?"
                " UNION ALL SELECT 1 FROM tenants WHERE email = ? AND slug != ?",
                (new, int(row["id"]), new, row["slug"])).fetchone()
            if taken is not None:
                return refused(422, ADMIN_ERRORS["taken"], "new_email")
            try:
                con.execute(
                    "UPDATE accounts SET email = ?, email_verified_at = NULL,"
                    " confirm_token_hash = ?, confirm_expires_at = ? WHERE id = ?",
                    (new, hash_token(token), confirm_expiry(), int(row["id"])),
                )
                con.execute(
                    "UPDATE tenants SET email = ? WHERE slug = ? AND email = ?",
                    (new, row["slug"], current),
                )
                log_admin(con, actor["email"], REPOINT_ACTION,
                          account_id=int(row["id"]),
                          previous_email=current, new_email=new,
                          detail={"email": new})
                con.commit()
            except sqlite3.IntegrityError:
                con.rollback()
                return refused(422, ADMIN_ERRORS["taken"], "new_email")
            fresh = con.execute("SELECT * FROM accounts WHERE id = ?",
                                (int(row["id"]),)).fetchone()
        finally:
            con.close()
        if fresh is None:
            # The commit landed; the re-read is the only thing that failed, so
            # the message says the change stands. A branded refusal, not a
            # text/plain branch (Brand gate round 1, should 4).
            return refused(500, "The email is changed, but the account could"
                               " not be re-read. Reload the console.")

        problems = []
        try:
            queue_confirm(dict(fresh), token, subject=REPOINT_CONFIRM_SUBJECT,
                          body=REPOINT_CONFIRM_BODY)
        except (OSError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            problems.append("the confirmation")
        try:
            queue_repoint_notice(dict(fresh), current)
        except (OSError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            problems.append("the notice")
        if problems:
            moved = self._admin_row(int(fresh["id"]))
            return self._detail_answer(
                moved, 500, notice="The email is changed.",
                error="%s could not be queued. The account page can send the"
                      " confirmation again." % " and ".join(problems).capitalize(),
                field="")
        return self._send(303, "", location="/admin/accounts/%d?repointed=1"
                          % int(fresh["id"]))

    def _admin_codes(self, fields):
        """POST /admin/codes: mint one invitation code, shown once.

        `days` is optional (blank is fourteen) and must be 1-30; a value
        outside it is a field error and mints nothing. The code is generated,
        hashed and prefixed here, and its plaintext leaves in this one
        response — no column, no log line and no later page carries it. The
        mint queues no mail: the answer is the whole invitation with the code
        filled, ready for the operator to copy and send, and the console and
        the email are one template (`invitation_template()`), so the message
        the reader gets is the message the operator pasted.
        """
        if not self._same_origin():
            return self._cross_site_refused("admin")
        row, denied = self._admin_gate()
        if denied:
            return denied
        raw = (fields.get("days") or [""])[0]
        days = invitation_days(raw)
        if days is None:
            return self._invitations_answer(422, days_error=INVITATION_DAYS_ERROR,
                                            days_value=raw.strip())
        # Read the template before the mint writes its row: a missing file or
        # a lost slot refuses the mint, rather than a 500 after the one
        # response that ever carries the plaintext.
        try:
            template = invitation_template()
        except (OSError, RuntimeError):
            return self._invitations_answer(
                500, days_error="The invitation could not be prepared."
                                " Nothing was minted.")
        created = datetime.now(timezone.utc)
        generated_at = iso_stamp(created)
        expires_at = iso_stamp(created + timedelta(days=days))
        plain = prefix = ""
        con = db()
        try:
            for _attempt in range(5):
                plain, digest, prefix = new_invitation_code()
                try:
                    con.execute(
                        "INSERT INTO invitation_codes (code_hash, code_prefix,"
                        " generated_at, expires_at, days, created_by, detail)"
                        " VALUES (?, ?, ?, ?, ?, ?, '{}')",
                        (digest, prefix, generated_at, expires_at, days,
                         row["email"]))
                    break
                except sqlite3.IntegrityError:
                    # The unique prefix (or the hash) already exists: mint a
                    # different code rather than answering an error the
                    # operator could do nothing about. The failed statement
                    # leaves the transaction usable.
                    continue
            else:
                return self._invitations_answer(
                    500, days_error="The code could not be minted. Try again?")
            log_admin(con, row["email"], MINT_ACTION,
                      detail={"prefix": prefix, "days": days,
                              "expires_at": expires_at})
            con.commit()
        finally:
            con.close()
        return self._invitations_answer(
            200, issued={"body": template.replace("{{CODE}}", plain),
                         "expires": expires_at},
            days_value=str(days))

    def _admin_codes_revoke(self, fields):
        """POST /admin/codes/revoke: revoke one outstanding invitation code.

        The first revoke stamps `revoked_at`/`revoked_by` and writes one log
        line; a second answers the same page and writes no second line, so the
        control is safe to press twice. A redeemed or expired code refuses with
        one sentence and changes nothing — the state comes from `code_state`,
        the same helper the list reads, so the two cannot disagree. The prefix
        is normalised first, so a paste with the hyphens (or in lower case)
        still finds its row.
        """
        if not self._same_origin():
            return self._cross_site_refused("admin")
        row, denied = self._admin_gate()
        if denied:
            return denied
        prefix = normalise_invitation_code((fields.get("prefix") or [""])[0])
        if len(prefix) != INVITATION_PREFIX or any(
                character not in INVITATION_ALPHABET for character in prefix):
            return self._invitations_answer(422, error=INVITATION_UNKNOWN)
        con = db()
        try:
            code = con.execute(
                "SELECT * FROM invitation_codes WHERE code_prefix = ?",
                (prefix,)).fetchone()
            if code is None:
                return self._invitations_answer(422, error=INVITATION_UNKNOWN)
            state = code_state(code)
            if state == "outstanding":
                now = datetime.now(timezone.utc)
                cursor = con.execute(
                    "UPDATE invitation_codes SET revoked_at = ?, revoked_by = ?"
                    " WHERE id = ? AND revoked_at IS NULL AND redeemed_at IS NULL"
                    " AND expires_at > ?",
                    (iso_stamp(now), row["email"], int(code["id"]),
                     iso_stamp(now)))
                if cursor.rowcount:
                    log_admin(con, row["email"], REVOKE_ACTION,
                              detail={"prefix": prefix})
                    con.commit()
                    return self._invitations_answer(
                        200, notice=INVITATION_REVOKED % prefix)
                # The row moved between the read and the write — a concurrent
                # redeem, a concurrent revoke, or the expiry instant itself —
                # so the write's own guards decide, and the answer comes from
                # the row as it is now, read the same way the first one was.
                con.commit()
                code = con.execute(
                    "SELECT * FROM invitation_codes WHERE code_prefix = ?",
                    (prefix,)).fetchone()
                if code is None:
                    return self._invitations_answer(422, error=INVITATION_UNKNOWN)
                state = code_state(code)
                if state == "revoked":
                    return self._invitations_answer(
                        200, notice=INVITATION_REVOKED % prefix)
                if state == "redeemed":
                    return self._invitations_answer(
                        422, error=INVITATION_REDEEMED % prefix)
                return self._invitations_answer(
                    422, error=INVITATION_EXPIRED % (
                        prefix, admin_log_time(str(code["expires_at"] or ""))))
            if state == "revoked":
                return self._invitations_answer(
                    200, notice=INVITATION_REVOKED % prefix)
            if state == "redeemed":
                return self._invitations_answer(
                    422, error=INVITATION_REDEEMED % prefix)
            return self._invitations_answer(
                422, error=INVITATION_EXPIRED % (
                    prefix, admin_log_time(str(code["expires_at"] or ""))))
        finally:
            con.close()

    def _account_retry(self):
        """Re-queue a failed provision: the retryable state's one move."""
        if not self._same_origin():
            return self._cross_site_refused("account")
        row = self._session_account()
        if row is None:
            return self._send(303, "", location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        con = db()
        try:
            con.execute(
                "UPDATE accounts SET provision_state = 'queued', provision_queued_at = ?,"
                " provision_reason = NULL, provision_finished_at = NULL"
                " WHERE id = ? AND provision_state = 'failed'",
                (now_iso(), int(row["id"])),
            )
            con.commit()
        finally:
            con.close()
        return self._send(303, "", location="/account")

    def _account_signout(self):
        """POST /account/signout: end this browser's session (ODL-1010 A).

        Option A only: the server never learns that the sign-out happened. It
        reads no row and writes no row, so a second press answers the same 303
        and changes nothing — and a copied `odile_account` cookie still opens
        `/account` until the account's `session_epoch` moves (the code reset's
        bump is the one account-side action that moves it, ODL-1110). One route
        serves the account page and the console; the refusal names the account
        page because one route names one surface (ODL-1009 §4.4). A cross-site
        POST is that 403 and ends nothing.
        """
        if not self._same_origin():
            return self._cross_site_refused("account")
        return self._send(303, "", location="/login?signed-out=1",
                          headers={"Set-Cookie": _clear_cookie()})

    def _account_answer(self, row, status, message, field="", *, form):
        """One refusal in the account page's own paper (429, 422).

        A rate limit and a field error both land on the finished page: a bare
        text/plain body would be the only page in this service that is not
        designed (Brand gate round 2, must 1). A field error keeps its own slot
        under the input it names; `form` picks which page-level slot a
        page-level error (a 429) lands in: the one beside the form that spent
        the bucket.
        """
        con = db()
        try:
            tenant = con.execute("SELECT * FROM tenants WHERE slug = ?",
                                 (row["slug"],)).fetchone()
            owns_machine = account_owns_machine(con, row, tenant=tenant)
            repointed = is_repoint(con, row)
            pending = pending_change(con, row["id"])
        finally:
            con.close()
        headers = {"Retry-After": str(RATE_WINDOW)} if status == 429 else None
        return self._send(status, render_account_page(
            row, tenant=tenant, error=message, field=field,
            repointed=repointed, form=form,
            email_change="pending" if pending is not None else None,
            owns_machine=owns_machine),
            headers=headers)

    def _account_resend(self):
        """Re-queue the mail the state owns; no new row, no new machine.

        In `ready` this is the plain resend (B-once means the ready email
        carries no setup token, so the same bytes, the same machine URL, the
        same state; a second press is idempotent in effect). ODL-947: the mail
        is queued once by the account queue when the machine answers, so this
        press restores it from the facts sidecar rather than being its only
        source. ODL-1113: a ready row whose ownership predicate is false has no
        machine email to re-send — it queues nothing and returns to /account
        like the states with no email. In `confirm` it re-sends the
        confirmation email with a fresh 24 h token — the mailed token is the
        only copy of its raw value, so the previous link stops working. In
        `building` and `failed` there is no email to send, so the press
        answers the page and changes nothing.
        """
        if not self._same_origin():
            return self._cross_site_refused("account")
        row = self._session_account()
        if row is None:
            return self._send(303, "", location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        if not allow(self._client_ip(), "resend"):
            return self._account_answer(
                row, 429, "Too many resends. Try again in ten minutes.",
                form="state")
        state = account_state(row, repointed=self._repointed(row))
        if state in ("confirm", "repoint"):
            return self._confirm_resend(row)
        if state != "ready":
            return self._send(303, "", location="/account")
        con = db()
        try:
            tenant = con.execute("SELECT * FROM tenants WHERE slug = ?",
                                 (row["slug"],)).fetchone()
            owns_machine = account_owns_machine(con, row, tenant=tenant)
        finally:
            con.close()
        if not owns_machine:
            return self._send(303, "", location="/account")
        try:
            queue_ready(row, tenant)
        except (claim.ClaimError, OSError, ValueError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            return self._send(500, "The ready email could not be queued. Try again?\n",
                              "text/plain; charset=utf-8")
        return self._send(303, "", location="/account")

    def _confirm_resend(self, row):
        """The confirm state's one action: a fresh token, the same account row.

        The conditional UPDATE refuses a row that was verified between the read
        and the write, so an account that has just confirmed never has its
        spent token rotated back into the slot.
        """
        token = secrets.token_hex(32)
        con = db()
        try:
            con.execute(
                "UPDATE accounts SET confirm_token_hash = ?, confirm_expires_at = ?"
                " WHERE id = ? AND email_verified_at IS NULL",
                (hash_token(token), confirm_expiry(), int(row["id"])),
            )
            con.commit()
            fresh = con.execute("SELECT * FROM accounts WHERE id = ?",
                                (int(row["id"]),)).fetchone()
            repointed = is_repoint(con, fresh) if fresh is not None else False
        finally:
            con.close()
        if fresh is None or fresh["email_verified_at"]:
            return self._send(303, "", location="/account")
        try:
            if repointed:
                queue_confirm(dict(fresh), token, subject=REPOINT_CONFIRM_SUBJECT,
                              body=REPOINT_CONFIRM_BODY)
            else:
                queue_confirm(dict(fresh), token)
        except (OSError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            return self._send(500, "The confirmation email could not be queued."
                                   " Try again?\n", "text/plain; charset=utf-8")
        return self._send(303, "", location="/account")

    def _account_email_change(self, fields):
        """The owner's own change of address: two mails, no account write yet.

        ODL-962. The current password is the guard a stolen cookie cannot pass;
        the two mailed links are the proof that both mailboxes agree. This route
        writes one pending row — replacing a live one, so the store still holds
        one — and queues exactly two messages. `accounts.email` is untouched
        until both sides confirm.
        """
        if not self._same_origin():
            return self._cross_site_refused("account")
        row = self._session_account()
        if row is None:
            return self._send(303, "", location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        if not allow(self._client_ip(), "account-email"):
            return self._account_answer(
                row, 429, "Too many changes. Try again in ten minutes.",
                form="email")
        current_password = (fields.get("current_password") or [""])[0]
        new_raw = (fields.get("new_email") or [""])[0]

        def refused(message, field):
            return self._account_answer(row, 422, message, field, form="email")

        if not verify_password_or_dummy(current_password, row["password_hash"]):
            return refused("That password does not match.", "current_password")
        new = valid_email(new_raw)
        if not new:
            return refused("That doesn't look like an email address.", "new_email")
        if new == row["email"]:
            return refused("That is already the account's email.", "new_email")

        # A second submit while a change is pending replaces it: the fresh
        # tokens are the only live ones, so the two older links stop working.
        old_token = secrets.token_hex(32)
        new_token = secrets.token_hex(32)
        stamp = now_iso()
        expiry = confirm_expiry()
        con = db()
        try:
            taken = con.execute(
                "SELECT 1 FROM accounts WHERE email = ? AND id != ?"
                " UNION ALL SELECT 1 FROM tenants WHERE email = ? AND slug != ?",
                (new, int(row["id"]), new, row["slug"])).fetchone()
            if taken is not None:
                return refused("That email already has an account.", "new_email")
            live = open_change(con, row["id"])
            if live is None:
                con.execute(
                    "INSERT INTO email_changes (account_id, new_email,"
                    " old_token_hash, new_token_hash, expires_at, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (int(row["id"]), new, hash_token(old_token),
                     hash_token(new_token), expiry, stamp))
            else:
                con.execute(
                    "UPDATE email_changes SET new_email = ?, old_token_hash = ?,"
                    " new_token_hash = ?, old_confirmed_at = NULL,"
                    " new_confirmed_at = NULL, expires_at = ?, created_at = ?"
                    " WHERE id = ?",
                    (new, hash_token(old_token), hash_token(new_token), expiry,
                     stamp, int(live["id"])))
            con.commit()
        finally:
            con.close()

        problems = []
        try:
            queue_change_message(dict(row), side="old", to=row["email"],
                                 token=old_token, subject=CHANGE_OLD_SUBJECT,
                                 body=CHANGE_OLD_BODY, new_email=new)
        except (OSError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            problems.append("the message to the email you are leaving")
        try:
            queue_change_message(dict(row), side="new", to=new,
                                 token=new_token, subject=CHANGE_NEW_SUBJECT,
                                 body=CHANGE_NEW_BODY, new_email=new)
        except (OSError, RuntimeError):
            traceback.print_exc(file=sys.stderr)
            problems.append("the message to the new email")
        if problems:
            return self._account_answer(
                row, 500, "The change is recorded, but %s could not be queued."
                          " Submit it again." % " and ".join(problems), form="email")
        return self._send(303, "", location="/account")

    def _account_delete(self, fields):
        """POST /account/delete: the account holder's own delete (ODL-982).

        Savio's 2026-12-01 answer: a redeemed account runs until its holder
        deletes it (or Savio does, from the console). This route is the same
        one offboard path the console runs — `odilectl destroy` with
        `keep30` — behind two proofs a stolen cookie cannot pass: the password
        again, and the account's own address typed exactly. On success the
        `accounts` row and the admin log line are written in one transaction,
        the session cookie is cleared, and the answer says what happened to the
        machine and the backup. A second press has no session, so it redirects
        to /login and changes nothing.
        """
        if not self._same_origin():
            return self._cross_site_refused("account")
        row = self._session_account()
        if row is None:
            return self._send(303, "", location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        if not allow(self._client_ip(), "account-delete"):
            return self._account_answer(
                row, 429, "Too many deletes. Try again in ten minutes.",
                form="delete")
        password = (fields.get("delete_password") or [""])[0]
        typed = (fields.get("delete_email") or [""])[0].strip()

        def refused(message, field):
            return self._account_answer(row, 422, message, field, form="delete")

        if not verify_password_or_dummy(password, row["password_hash"]):
            return refused("That password does not match.", "delete_password")
        if typed != row["email"]:
            return refused("Type the account's email exactly.", "delete_email")

        choice = DELETE_CHOICES[0]
        con = db()
        try:
            owns_machine = account_owns_machine(con, row)
        finally:
            con.close()
        if owns_machine:
            outcome = run_destroy(row["slug"], choice)
            if not outcome["ok"]:
                return self._account_answer(
                    row, 502, outcome["error"] or "The delete did not complete.",
                    field=DELETE_ACTION, form="delete")

        slug = row["slug"]
        address = row["email"]
        con = db()
        try:
            log_admin(con, address, DELETE_ACTION, account_id=int(row["id"]),
                      previous_email=address,
                      detail={"email": address, "backup_choice": choice,
                              "slug": slug, "surface": "account page"})
            con.execute("DELETE FROM accounts WHERE id = ?", (int(row["id"]),))
            con.commit()
        except sqlite3.Error:
            con.rollback()
            traceback.print_exc(file=sys.stderr)
            return self._account_answer(
                row, 500, "The machine is released but the account row was not "
                "removed. Run the delete again.", field=DELETE_ACTION,
                form="delete")
        finally:
            con.close()
        return self._send(200, render_deleted(machine=owns_machine),
                          headers={"Set-Cookie": _clear_cookie()})

    def _account_email_confirm(self, head, qs):
        """GET a mailed change-of-address link: one side, or the whole move.

        Either side may confirm first; the first records only its own time and
        leaves the account alone. The second runs the change in one transaction
        — `accounts.email`, `email_verified_at`, the tenant row's email and the
        row's `completed_at` — so the account never half-moves. The machine,
        its sign-in, the recovery code and the session epoch are not touched.
        A token past its expiry, a token from the other side and a token
        already spent answer the same sentence and write nothing.
        """
        token = (qs.get("t") or [""])[0].strip()
        side = (qs.get("side") or [""])[0].strip()
        if side not in ("old", "new") or not re.fullmatch(r"[0-9a-f]{64}", token):
            return self._send(404, render_change(state="closed"), head=head)
        token_column = "old_token_hash" if side == "old" else "new_token_hash"
        time_column = "old_confirmed_at" if side == "old" else "new_confirmed_at"
        stamp = now_iso()
        account_id = 0
        changed = None
        con = db()
        try:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM email_changes WHERE %s = ?" % token_column,
                (hash_token(token),)).fetchone()
            if (row is None or row["completed_at"] is not None
                    or row["expires_at"] <= stamp):
                con.rollback()
                return self._send(404, render_change(state="closed"), head=head)
            account_id = int(row["account_id"])
            if row[time_column] is None:
                con.execute(
                    "UPDATE email_changes SET %s = ? WHERE id = ?" % time_column,
                    (stamp, int(row["id"])))
                row = con.execute("SELECT * FROM email_changes WHERE id = ?",
                                  (int(row["id"]),)).fetchone()
            if row["old_confirmed_at"] and row["new_confirmed_at"]:
                changed = row["new_email"]
                account = con.execute("SELECT * FROM accounts WHERE id = ?",
                                      (account_id,)).fetchone()
                if account is None:
                    con.rollback()
                    return self._send(404, render_change(state="closed"), head=head)
                try:
                    con.execute(
                        "UPDATE accounts SET email = ?, email_verified_at = ?"
                        " WHERE id = ?", (changed, stamp, account_id))
                    con.execute("UPDATE tenants SET email = ? WHERE slug = ?",
                                (changed, account["slug"]))
                    con.execute(
                        "UPDATE email_changes SET completed_at = ? WHERE id = ?",
                        (stamp, int(row["id"])))
                    con.commit()
                except sqlite3.IntegrityError:
                    # The new address was taken between the submit and the
                    # second confirmation. Nothing moved; the person submits
                    # the change again with another address.
                    con.rollback()
                    traceback.print_exc(file=sys.stderr)
                    return self._send(409, render_change(state="closed"), head=head)
            else:
                con.commit()
        finally:
            con.close()

        signed = self._session_account()
        mine = signed is not None and int(signed["id"]) == account_id
        if changed:
            if mine:
                con = db()
                try:
                    fresh = con.execute("SELECT * FROM accounts WHERE id = ?",
                                        (account_id,)).fetchone()
                    tenant = con.execute("SELECT * FROM tenants WHERE slug = ?",
                                         (fresh["slug"],)).fetchone() \
                        if fresh is not None else None
                    repointed = is_repoint(con, fresh) if fresh is not None else False
                finally:
                    con.close()
                if fresh is not None:
                    con = db()
                    try:
                        owns_machine = account_owns_machine(
                            con, fresh, tenant=tenant)
                    finally:
                        con.close()
                    return self._send(200, render_account_page(
                        fresh, tenant=tenant, repointed=repointed,
                        email_change=changed, owns_machine=owns_machine),
                        head=head)
            return self._send(200, render_change(state="changed", new_email=changed),
                              head=head)
        if mine:
            # The account page already carries the pending sentence.
            return self._send(303, "", head=head, location="/account")
        return self._send(200, render_change(state="pending"), head=head)

    def _register(self, fields):
        """The public registration POST: one code, one account, one trial.

        Nothing is ordered here. The invitation code is read through
        `code_state()` before any write, so a missing, unknown, revoked,
        expired or already-redeemed code answers one sentence and writes no
        row. A valid code is spent by the same transaction that writes the
        tenant and the account: the conditional UPDATE's `rowcount` must be 1,
        so two posts with one code cannot both win and the loser rolls the
        whole transaction back and answers the same sentence. The row is
        written with its trial in the same INSERT — start = the redemption
        instant, end = start + 14 days — and the columns are never updated by
        anything this route does again. A second POST with a fresh code and
        the same address creates no second row — it re-sends the same one
        confirmation mail with a fresh token (the resend path) — and an
        already-confirmed address gets the confirmation page that points at
        sign-in.
        """
        email_raw = (fields.get("email") or [""])[0]
        code_raw = (fields.get("code") or [""])[0]
        consent_raw = (fields.get("consent") or [""])[0].strip().lower()
        consent_ticked = consent_raw in ("yes", "on", "1", "true")
        # honeypot: filled only by bots. Pretend everything went fine.
        if (fields.get("hp") or [""])[0].strip():
            return self._send(200, render_register(state="done", email=email_raw))
        if not allow(self._client_ip(), "register"):
            return self._send(429, render_register(
                error="Too many registrations from here. Try again in ten minutes.",
                email=email_raw, code=code_raw, consent=consent_ticked),
                headers={"Retry-After": str(RATE_WINDOW)})
        email = valid_email(email_raw)
        if not email:
            return self._send(422, render_register(
                error="That doesn't look like an email address.",
                email=email_raw, code=code_raw, field="email",
                consent=consent_ticked))
        password = (fields.get("password") or [""])[0]
        repeat = (fields.get("password2") or [""])[0]
        if len(password) < PASSWORD_MIN:
            return self._send(422, render_register(
                error="Use at least %d characters." % PASSWORD_MIN,
                email=email_raw, code=code_raw, field="password",
                consent=consent_ticked))
        if password != repeat:
            return self._send(422, render_register(
                error="The two passwords do not match.",
                email=email_raw, code=code_raw, field="password2",
                consent=consent_ticked))
        if not consent_ticked:
            return self._send(422, render_register(
                error='Tick "I agree to the terms and the privacy policy." '
                      "before you create the account.",
                email=email_raw, code=code_raw, field="consent"))

        def refused():
            """The one sentence, in the code field's own slot, and no write."""
            return self._send(422, render_register(
                error=INVITATION_INVALID, email=email_raw, code=code_raw,
                field="code", consent=consent_ticked))

        con = None
        try:
            con = db()
            # The gate (ODL-967): one read, one state, before any write.
            invitation = invitation_code_row(con, code_raw)
            if invitation is None or code_state(invitation) != "outstanding":
                return refused()
            row = con.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
            if row is not None:
                return self._resend(con, row)
            tenant = con.execute(
                "SELECT id, slug FROM tenants WHERE email = ?", (email,)).fetchone()
            stamp = now_iso()
            token = secrets.token_hex(32)
            slug = tenant["slug"] if tenant is not None else None
            prefix = str(invitation["code_prefix"])
            for _attempt in range(5):
                try:
                    if slug is None:
                        slug = new_slug(lambda candidate: _slug_taken(con, candidate))
                        tenant_cur = con.execute(
                            "INSERT INTO tenants (slug, email, ssh_public_key, state,"
                            " plan, created_at) VALUES (?, ?, ?, 'invited', 'alpha', ?)",
                            (slug, email, throwaway_boot_key(), stamp),
                        )
                        tenant_id = int(tenant_cur.lastrowid)
                    else:
                        tenant_id = int(tenant["id"])
                    cur = con.execute(
                        "INSERT INTO accounts (slug, email, password_hash,"
                        " confirm_token_hash, confirm_expires_at, trial_started_at,"
                        " trial_ends_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (slug, email, hash_password(password), hash_token(token),
                         confirm_expiry(), stamp, trial_end(stamp), stamp),
                    )
                    if not consume_invitation_code(
                            con, int(invitation["id"]), int(cur.lastrowid),
                            stamp, email):
                        # Another post with this code won between the read and
                        # this write: nothing of this post survives the rollback.
                        con.rollback()
                        return refused()
                    con.execute(
                        "INSERT INTO events (tenant_id, kind, detail, created_at)"
                        " VALUES (?, 'invited', ?, ?)",
                        (tenant_id, json.dumps(
                            {"source": "register", "code_prefix": prefix}), stamp),
                    )
                    con.commit()
                    break
                except sqlite3.IntegrityError:
                    con.rollback()
                    # The address or the slug was taken between the read and the
                    # write. An address is a resend; a slug collision only
                    # matters on the branch that made one.
                    again = con.execute(
                        "SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
                    if again is not None:
                        return self._resend(con, again)
                    if tenant is not None:
                        raise
                    slug = None
            else:
                return self._send(500, render_register(
                    error="Something broke. Try again?", email=email_raw,
                    code=code_raw, consent=consent_ticked))
            account = con.execute(
                "SELECT * FROM accounts WHERE id = ?", (cur.lastrowid,)).fetchone()
        except sqlite3.Error:
            # A database that will not open or read is still a screen, not a
            # closed connection: the same page-level slot as the exhausted
            # retry loop, so the button never appears to do nothing (Brand gate
            # round 2, should 3 — measured as RemoteDisconnected).
            return self._send(500, render_register(
                error="Something broke. Try again?", email=email_raw,
                code=code_raw, consent=consent_ticked))
        finally:
            if con is not None:
                con.close()
        queue_confirm(dict(account), token)
        return self._send(200, render_register(state="done", email=email))

    def _resend(self, con, row):
        """A repeat registration: no second row; one fresh confirmation mail.

        An address that is already confirmed gets the designed already-confirmed
        answer (ODL-1001 §10) — sign-in, or the machine when it is ready — and
        writes or queues nothing (ODL-1109).
        """
        if row["email_verified_at"]:
            return self._confirm_already(row)
        token = secrets.token_hex(32)
        con.execute(
            "UPDATE accounts SET confirm_token_hash = ?, confirm_expires_at = ? WHERE id = ?",
            (hash_token(token), confirm_expiry(), int(row["id"])),
        )
        con.commit()
        queue_confirm(dict(row), token)
        return self._send(200, render_register(state="done", email=row["email"]))

    def _machine_login(self, row) -> str | None:
        """The machine's own sign-in URL, or None while the account owns none.

        ODL-1113: the URL is built from `row["slug"]` only while the shared
        `account_owns_machine` predicate says the tenant row is this account's
        own live machine; otherwise a caller must not print a machine link.
        """
        con = db()
        try:
            if not account_owns_machine(con, row):
                return None
        finally:
            con.close()
        return "https://%s.%s/login" % (row["slug"], TENANT_DOMAIN)

    def _confirm_already(self, row, head=False):
        """The 200 answer for an address already confirmed.

        The h1 is the answer (ODL-1001 §10); a machine that is already ready
        offers the machine, every other one offers sign-in. ODL-1113: a ready
        account that no longer owns its live machine has no machine to offer,
        so it answers the plain `used` state and prints no link.
        """
        if row["provision_state"] == "ready":
            open_url = self._machine_login(row)
            if open_url is not None:
                return self._send(200, render_register(
                    state="used-ready", open_url=open_url), head=head)
        return self._send(200, render_register(state="used"), head=head)

    def _spend_confirm(self, row) -> str:
        """Spend the token through the one conditional UPDATE.

        Returns `"spent"` when this call flipped `email_verified_at` (and so
        queued exactly one provision), `"repointed"` for the address-only
        branch, or `"lost"` when another request won between the read and the
        write. ODL-341's gate is unchanged: the `rowcount` of the UPDATE is the
        only thing that queues.
        """
        stamp = now_iso()
        con = db()
        try:
            repointed = is_repoint(con, row) \
                and row["provision_state"] != "unverified"
            if repointed:
                # A re-pointed address confirms itself and nothing else: the
                # machine already exists, so no provision is queued and the
                # record's state stays where it was.
                cur = con.execute(
                    "UPDATE accounts SET email_verified_at = ?"
                    " WHERE id = ? AND email_verified_at IS NULL",
                    (stamp, int(row["id"])),
                )
                con.commit()
                return "repointed" if cur.rowcount == 1 else "lost"
            tenant = con.execute(
                "SELECT server_id, ipv4 FROM tenants WHERE slug = ?", (row["slug"],)
            ).fetchone()
            existing = tenant["server_id"] if tenant is not None else None
            # ODL-947: a machine that already exists is not ready until its own
            # report answers. The row stays `building`; the account queue's
            # second phase writes `ready` and the one ready mail.
            state = "building" if existing else "queued"
            cur = con.execute(
                "UPDATE accounts SET email_verified_at = ?, provision_state = ?,"
                " provision_queued_at = ?, server_id = COALESCE(server_id, ?),"
                " ipv4 = COALESCE(ipv4, ?) WHERE id = ? AND email_verified_at IS NULL",
                (stamp, state, None if existing else stamp,
                 tenant["server_id"] if tenant is not None else None,
                 tenant["ipv4"] if tenant is not None else None,
                 int(row["id"])),
            )
            con.execute(
                "UPDATE tenants SET claimed_at = COALESCE(claimed_at, ?) WHERE slug = ?",
                (stamp, row["slug"]),
            )
            con.commit()
            return "spent" if cur.rowcount == 1 else "lost"
        finally:
            con.close()

    def _confirm_landing(self, kind, token, head=False):
        """Where a spent (or lost-race) confirmation lands.

        `ready` is checked on the fresh row: a machine that has already
        answered goes to its own `/login`, everything else to `/account`'s
        building state. The account cookies ride only the `/account` branch.
        ODL-1113: a ready row that does not own its live machine lands on
        `/account`, never the machine's `/login`.
        """
        if kind == "repointed":
            fresh = self._account_for_token(token)
            if fresh is not None and fresh["provision_state"] == "ready":
                open_url = self._machine_login(fresh)
                return self._send(303, "", location=open_url or "/account",
                                  head=head)
            return self._send(303, "", location="/login", head=head)
        fresh = self._account_for_token(token)
        if fresh is not None and fresh["provision_state"] == "ready":
            open_url = self._machine_login(fresh)
            if open_url is not None:
                return self._send(303, "", location=open_url, head=head)
        headers = self._cookie_pair(fresh) if fresh is not None else {}
        return self._send(303, "", location="/account", headers=headers, head=head)

    def _confirm_page(self, token, head):
        """GET the mailed link: spend the token once, then land on the next state.

        The Product Lead's 2026-12-04 call: the GET spends through the same
        conditional UPDATE the POST uses, so exactly one provision is queued
        and the token stays single-use for 24 hours. A second open answers
        "already confirmed" as a success; an expired link is 410, an unknown
        one 404, and a burst keeps the route's 429 (ODL-1001 §10).
        """
        if not allow(self._client_ip(), "confirm"):
            return self._send(429, render_register(
                state="confirm", error=CONFIRM_RATE, next_action="signin"),
                headers={"Retry-After": str(RATE_WINDOW)}, head=head)
        row = self._account_for_token(token)
        if row is None:
            return self._send(404, render_register(state="invalid"), head=head)
        if row["email_verified_at"]:
            return self._confirm_already(row, head=head)
        if row["confirm_expires_at"] <= now_iso():
            return self._send(410, render_register(state="expired"), head=head)
        kind = self._spend_confirm(row)
        if kind == "lost":
            fresh = self._account_for_token(token)
            if fresh is None:
                return self._send(404, render_register(state="invalid"), head=head)
            return self._confirm_already(fresh, head=head)
        return self._confirm_landing(kind, token, head=head)

    def _account_for_token(self, token):
        if not re.fullmatch(r"[0-9a-f]{64}", token or ""):
            return None
        con = db()
        try:
            return con.execute("SELECT * FROM accounts WHERE confirm_token_hash = ?",
                               (hash_token(token),)).fetchone()
        finally:
            con.close()

    def _confirm(self, fields):
        """The confirmation POST: a compatible path for mail already sent.

        It spends the token exactly as the GET does — one conditional UPDATE,
        one queued provision, the single-use 24-hour token — and lands the same
        way. The newer confirmation mail links to the GET; this path stays so a
        page or mail already in a reader's hands still completes.
        """
        token = (fields.get("token") or [""])[0].strip()
        if not allow(self._client_ip(), "confirm"):
            return self._send(429, render_register(
                state="confirm", error=CONFIRM_RATE, next_action="signin"),
                headers={"Retry-After": str(RATE_WINDOW)})
        row = self._account_for_token(token)
        if row is None:
            return self._send(404, render_register(state="invalid"))
        if row["email_verified_at"]:
            # Harmless: the third and every later confirmation answers the same
            # success page.
            return self._confirm_already(row)
        if row["confirm_expires_at"] <= now_iso():
            return self._send(410, render_register(state="expired"))
        kind = self._spend_confirm(row)
        if kind == "lost":
            fresh = self._account_for_token(token)
            if fresh is None:
                return self._send(404, render_register(state="invalid"))
            return self._confirm_already(fresh)
        return self._confirm_landing(kind, token)

    def _signin(self, fields):
        """Email and password in, one session cookie out (no user enumeration)."""
        if not self._same_origin():
            return self._cross_site_refused("signin")
        action = urlparse(self.path).path
        if action not in ("/login", "/signin"):
            action = "/signin"
        email_raw = (fields.get("email") or [""])[0]
        if not allow(self._client_ip(), "signin"):
            return self._send(429, render_account(
                title="Sign in \u2014 Odile",
                body=signin_body(email=email_raw, action=action,
                                 error="Too many sign-ins from here. Try again in ten minutes.")),
                headers={"Retry-After": str(RATE_WINDOW)})
        email = valid_email(email_raw)
        password = (fields.get("password") or [""])[0]
        con = db()
        try:
            row = None
            if email:
                row = con.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
        finally:
            con.close()
        if row is None or not verify_password_or_dummy(password, row["password_hash"]):
            return self._send(401, render_account(
                title="Sign in \u2014 Odile",
                body=signin_body(email=email_raw, action=action,
                                 error="That email and password do not match.")))
        # The same predicate the console gate reads: the account sent to
        # /admin is exactly the account admitted there (ODL-999).
        landing = "/admin" if is_admin_email(row["email"]) else "/account"
        return self._send(303, "", location=landing, headers=self._cookie_pair(row))

    def _forgot(self, fields):
        """The account reset: email + recovery code + a new password, no mail.

        docs/product/DECISION-one-recovery-code.md §3.1. The code is verified
        against `accounts.recovery_hash` with the installer's own scrypt check
        (`verify_password` is byte-compatible with
        `installer/first_visit.py:verify_password`), and an address with no
        account — or an account whose machine has not pushed a code yet — spends
        the same work and answers the same string, so the page enumerates
        nothing. A success writes the new verifier, bumps `session_epoch` (every
        other browser of this account ends) and signs this browser in. Nothing
        is queued: a code-only reset sends no mail.
        """
        if not self._same_origin():
            return self._cross_site_refused("forgot")
        email_raw = (fields.get("email") or [""])[0]
        code = (fields.get("code") or [""])[0].strip()
        password = (fields.get("password") or [""])[0]
        repeat = (fields.get("password2") or [""])[0]
        email = valid_email(email_raw)
        if not email:
            return self._send(422, render_forgot(
                email=email_raw, field="email",
                error="That doesn't look like an email address."))
        if len(password) < PASSWORD_MIN:
            return self._send(422, render_forgot(
                email=email_raw, field="password",
                error="Use at least %d characters." % PASSWORD_MIN))
        if password != repeat:
            return self._send(422, render_forgot(
                email=email_raw, field="password2",
                error="The two passwords do not match."))
        # Five attempts per address and twenty per IP, per hour (decision
        # §3.1). The buckets are keyed by a hash, never by the address itself.
        address_ok = allow_key("forgot-address:" + email,
                               FORGOT_LIMIT_ADDRESS, FORGOT_WINDOW)
        ip_ok = allow_key("forgot-ip:" + self._client_ip(),
                          FORGOT_LIMIT_IP, FORGOT_WINDOW)
        if not (address_ok and ip_ok):
            return self._send(429, render_forgot(email=email_raw, error=FORGOT_RATE),
                              headers={"Retry-After": str(FORGOT_WINDOW)})
        con = db()
        try:
            # The address is the account's name, and the admin log keeps the
            # previous name: an old address still finds the account while the
            # person's next reset waits (DECISION-one-recovery-code.md §3.3).
            row = account_for_name(con, email)
            stored = row["recovery_hash"] if row is not None else None
            # The page prints the code in groups; the machine hashed the
            # letters and digits only, so the typed value is normalised the
            # same way before the verifier sees it (ODL-926).
            if not verify_password_or_dummy(normalise_recovery_code(code), stored):
                return self._send(401, render_forgot(
                    email=email_raw, error=FORGOT_MISMATCH))
            assert row is not None  # the verifier above passed, so the row exists
            con.execute(
                "UPDATE accounts SET password_hash = ?,"
                " session_epoch = session_epoch + 1 WHERE id = ?",
                (hash_password(password), int(row["id"])),
            )
            con.commit()
            fresh = con.execute("SELECT * FROM accounts WHERE id = ?",
                                (int(row["id"]),)).fetchone()
        finally:
            con.close()
        return self._send(303, "", location="/forgot/done",
                          headers=self._cookie_pair(fresh))

    def _forgot_done(self, head):
        """The success page: what changed, what did not, and the machine's reset.

        It needs the browser that just reset (the cookie), so the page cannot be
        read as a free-standing "your password changed" notice by anyone else.
        ODL-1113: the machine reset link (and the sentence naming the machine's
        sign-in) is printed only while `account_owns_machine` says the account
        owns its live machine; otherwise the done page names no machine and
        prints no link.
        """
        row = self._session_account()
        if row is None:
            return self._send(303, "", head=head, location="/login",
                              headers={"Set-Cookie": _clear_cookie()})
        con = db()
        try:
            owns_machine = account_owns_machine(con, row)
        finally:
            con.close()
        machine_reset = ""
        if owns_machine:
            host = "%s.%s" % (row["slug"], TENANT_DOMAIN)
            machine_reset = "https://%s%s" % (host, MACHINE_RESET_PATH)
        return self._send(200, render_forgot(
            state="done",
            machine_reset=machine_reset,
        ), head=head)

    def _permanent_redirect(self, location):
        """A retired address answers 301: the page now lives at `location`.

        Its own method rather than a status argument on `_redirect`: the signup
        flow's 303 is a temporary, uncached bounce back into this service, while
        a 301 is the one answer a printed address needs. Five minutes of cache
        is short enough to move the target again, long enough that a judge's
        browser does not ask twice.
        """
        self.send_response(301)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "public, max-age=300")
        self.end_headers()

    def _redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()


def main():
    init_db()
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    server.daemon_threads = True
    print("odile on %s:%d · db %s · measurement %s" % (BIND, PORT, DB_PATH, attested()), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
