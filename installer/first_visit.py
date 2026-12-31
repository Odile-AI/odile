#!/usr/bin/python3
"""odile first-visit service — sign in to the guest and show the recovery code.

B-once (Savio, 2026-11-20; card ODL-925): the registration password is the
machine's sign-in, written into the tenant ``.env`` at provision, so the first
visit is a **login**, not a setup. The installer writes this service's state
and its unit; the user opens ``https://<slug>.odile.fyi/first-visit`` from the
ready email, signs in with the password they chose at registration, and is
shown a recovery code once, with the saved-code checkbox. A classic install with no
seed — the image's bench path and a hand-run ``--first-visit`` — keeps the
setup page: there the visit chooses the sign-in, as it did before B-once.

No first-visit link carries the setup token any more and no page accepts one:
``?t=`` answers 410 ("already set"), the stale-link answer. The setup token's
two remaining jobs are machine-side — it authenticates the seed exchange
(``{token, instance_id}`` -> ``POST /seed``, which carries the NEAR key) and
it seals the rebuild blob (``seed/seed.py``) — and neither is this service's.

    GET  /first-visit             the form: a sign-in (seeded) or a setup (classic),
                                  or the code field on a rebuilt machine;
                                  a valid forwarded session goes to ``/`` (303)
    POST /first-visit             verify the password, or write the setup hash;
                                  rekey the repository, then ``/``
    GET  /login                   the vendor's page, replaced: 302 to ``/first-visit``
    GET  /first-visit/restore     the code form (a rebuild, before the sign-in)
    POST /first-visit/restore     derive P, prove it, start the restore
    GET  /first-visit/restoring   the restore's own status page (meta refresh, no JS)
    GET  /first-visit/recovery    410: the file and its routes retired with v3.13
    GET  /first-visit/reset       the reset form (recovery code + new sign-in)
    POST /first-visit/reset       write a new hash; rotate the session secret
    GET  /first-visit/replace     the replace form (the current sign-in)
    POST /first-visit/replace     mint a new code, show it once, push it to HQ
    GET  /health                  ok
    GET  /odile.css               the one component sheet
    GET  /reveal.js               the first-party password-reveal script
    GET  /favicon.ico             the website icon, 16/32/48
    GET  /icon-32.png             the website icon, 32
    GET  /icon-192.png            the website icon, 192
    GET  /icon-512.png            the website icon, 512
    GET  /apple-touch-icon.png    the website icon, 180 on an opaque mount

A refused link renders one of two pages: a state with a recovery hash offers
the reset code, and a state without one (the sign-in was never set) offers the
ready email's page instead of ``/first-visit/reset``, which would answer 409
there.

Design notes a reviewer should check:

* **``signin_set_at`` is a fact about the ``.env``, not about this page.**
  ``docs/security/DECISION-first-visit-state.md`` §1: it means "the ``.env``
  holds a usable sign-in the owner can use" — the seeded first boot wrote the
  seed's verifier and stamped it, the classic page's POST wrote one, or the
  demo deploy installed one. It also picks this page's mode: set means the
  visit is a login, unset means the classic setup. ``first_login_at`` is the
  visit's own record, written beside it in one state write on success.
* **Nothing in a URL is a credential.** The setup token is not on this page
  at all: ``?t=`` (any value, valid or not) answers 410, and the form carries
  no token field. The sign-in is the password the user typed.
* **The code is never a bearer in a URL.** The done page shows the code and
  the saved-code checkbox only; since v3.13 there is no file and no download
  token (ADR-backup §8.1). The code is only ever POSTed: at
  ``/first-visit/restore`` (a rebuild) and at ``/first-visit/reset`` (change
  the sign-in). Neither spends it.
* **The code is stable (ODL-926).** It does not rotate on use and never
  expires: one code verifies at HQ and on this machine, and a burn on one side
  cannot reach the other, so a rotation on use would leave a stale code at one
  end (docs/product/DECISION-one-recovery-code.md §2.2). It is replaced only
  on request, from this machine, at ``/first-visit/replace``: the current
  sign-in is asked for, a new code is minted from the same alphabet, its
  scrypt hash is written in one transaction, the code is shown once with the
  save-it checkbox, and the push to HQ is requested.
  The front-end is stable between visits; the account follows the push.
* **One sign-in (ODL-1019, D4-A).** The page is the only sign-in the invited
  flow shows. The POST already holds the plaintext password it verified, so it
  asks the gateway (``POST /auth/password-login`` on ``--webapp-host``:``--
  webapp-port``, the loopback listener the tenant's config names) for the
  session and relays every ``Set-Cookie`` header to the browser verbatim.
  The loopback request carries the browser's own ``Host`` and
  ``X-Forwarded-Proto``, so the gateway's cookie names are the ones it will
  read on the next request (``__Host-`` over HTTPS, bare over HTTP). The
  gateway's username is the fixed one in the tenant ``.env``; no page renders
  it. When the visit has nothing left to show (the code was issued on an
  earlier visit) the answer is ``303`` to ``/``; the first sign-in still shows
  the code once, with the session already in the browser. ``GET /login`` — the
  vendor's own page — answers ``302`` to this page, so the flow's fallback is
  never a second form asking for a "tenant". ``--webapp-port 0`` disables the
  relay: a hand-run service with no gateway behind it, as in the unit tests.
* **The push rides the heartbeat key.** The new hash is POSTed to HQ's
  ``/tenant/recovery`` by ``scripts/heartbeat.py recovery``, signed with the
  Ed25519 key the machine's first heartbeat registered — no new secret. The
  timer retries every five minutes until HQ acknowledges, so a push that failed
  while HQ was down heals without the user doing anything.
* **The recovery file retires with v3.13 (ADR-backup §5/§8.1).** The done page
  shows the code and the saved-code checkbox only: no file, no download, no
  download token. The first visit derives ``P`` from the code, rekeys the
  repository, proves it with ``restic snapshots`` and promotes it into
  ``/etc/odile/repo-key`` (0600); ``GET /first-visit/recovery`` answers 410,
  the page is same-origin and ``Referrer-Policy: no-referrer``, and Caddy
  discards the access log.
* **A whole-machine restore must not restore ``/etc/odile`` (A3's rule).** The
  state file holds this machine's sign-in hash and recovery-code hash; a restore
  that brought back the backup's copy would revoke the code the user was shown
  after the rebuild. A3's restore excludes it (or rotates the code afterwards);
  this service only records the rule, because the state is the anchor the code
  is verified against.
* **A rebuilt machine asks for the recovery code before the sign-in (ODL-937,
  v3.13).** When the seed's ``previous_instance`` is in the state's ``restore``
  block, the page serves the code field first (ADR-backup §7.2 steps 3–6). The
  order is load-bearing: the reborn home is empty, and letting the user in
  before the restore shows them an agent with no memory. The typed code derives
  ``P`` and writes ``/etc/odile/repo-key`` for **this** machine (``pending``
  first, promoted after ``restic snapshots`` proves it), then the page starts
  ``odile-restore.service``; the status page polls the state with a meta
  refresh, so it needs no JavaScript. ``--restore`` *is* that
  unit's program: it resolves the snapshot (the seed's ``backup_snapshot``, or
  ``latest`` when the seed names none), stops the backup timer and the agent,
  runs ``backup.py restore <id> --target / --include <home>``, writes the
  seed's ``sign_in_hash`` over the restored ``.env`` (the backup's copy is the
  retired password, ADR-backup §6), starts the agent, takes one fresh snapshot
  and starts the timer again. Only after it succeeds does the page offer the
  sign-in.
* **The code grammar is the only paste grammar.** A pasted file is refused by
  the code grammar before any restic call; a wrong code reaches restic and
  exits 12; both read as ``This file does not open this backup.``
* **The fingerprint is the certificate the browser is using.** When the request
  arrived over TLS (Caddy's ``X-Forwarded-Proto: https``), the service reads
  the certificate for the request's host from Caddy's store and puts its
  SHA-256 on the signed heartbeat's ``facts.tls`` — the account page's pin
  (v3.13, decision A) — never into a file.
  With no certificate (a bench, or a host Caddy has not issued for yet) the
  placeholder stays and the page says it is pending. Any other proxy protocol
  keeps the placeholder: this service never claims a TLS value it did not see.
* **The retired download is a 410.** ``GET /first-visit/recovery`` renders the
  page's own sign-in state with the notice ``The recovery file is retired; use
  your recovery code.`` — a kept bookmark lands somewhere useful, and nothing
  is served from disk.
* **The token never leaves a hash.** The state keeps the setup token's
  SHA-256, never the plaintext; the token itself is not this page's any more
  (it is the seed badge and the rebuild-seal key). The tenant Caddyfile logs to
  ``output discard`` and the page is ``Referrer-Policy: no-referrer``.
* **One writer.** ``POST`` holds an ``flock`` on ``<state>.lock`` across
  read-verify-write, so two clicks cannot both rotate the recovery code, and no
  writer stamps ``signin_set_at`` while the ``.env`` still holds a placeholder.
* **The hash format is Hermes's**, not this program's: the provider stores
  ``scrypt$n$r$p$salt$dk`` with n=2**14, r=8, p=1. The installer has its own
  copy of the two functions and ``tests/test_first_visit.py`` proves the copies
  agree byte for byte in both directions.
* **The icons are the reviewed set, served from disk.** `/verify` and the
  first-visit page link the five website-icon files by their site paths; this
  service answers exactly those five and nothing else, with the reviewed
  content types and a one-year immutable cache. The request path is a key in
  the table below, so no filename comes from the request and there is no
  traversal to guard; a missing file is a 404, not a 500.
* **Fail loudly.** A write or a restart that fails answers 500 and leaves the
  token unspent, so the user can try again; the reason goes to stdout (journal)
  and never contains a secret.

Standard library only. No JavaScript on the page. 390 px is the tested floor.

    /usr/bin/python3 first_visit.py --port 8091 \
        --state /etc/odile/first-visit.json \
        --env-file /home/odile/.hermes/.env \
        --page /usr/local/lib/odile/first-visit.html
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import html
import http.client
import json
import os
import re
import secrets
import shlex
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple, Sequence
from urllib.parse import parse_qs, quote, urlparse

DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8091
# The tenant gateway's loopback listener (ODL-1019). 0 disables the sign-in
# relay and the forwarded-cookie check, which is the shape of a hand-run
# service with no gateway behind it (the unit tests, and a machine whose
# installer did not pass the port). The tenant's own unit passes
# `--webapp-port <the Webapp's port>` — the same value Caddy proxies to.
DEFAULT_WEBAPP_HOST = "127.0.0.1"
DEFAULT_WEBAPP_PORT = 0
GATEWAY_TIMEOUT = 10
# Seconds the classic setup waits for a gateway this same POST restarted.
GATEWAY_START_WAIT = 15
GATEWAY_PROVIDER = "basic"
DEFAULT_STATE = "/etc/odile/first-visit.json"
DEFAULT_ENV = "/home/odile/.hermes/.env"
DEFAULT_PAGE = "/usr/local/lib/odile/first-visit.html"
DEFAULT_RELOAD = "systemctl restart odile-agent"
# Nothing writes this after v3.13; the one-time migration reads its password
# (ADR-backup §5, decision 4) and the rekey deletes it.
DEFAULT_RECOVERY = "/etc/odile/recovery.txt"
DEFAULT_KEY_FILE = "/etc/odile/repo-key"
# The installer writes this beside the key file once its last step
# (`ensure_backup_repo`) has returned and the machine is provisioned
# (ODL-1123). Until it exists the tenant is still installing: `/first-visit`
# answers a retryable still-finishing page instead of trying to re-key a key
# file or repository that are not there yet.
PROVISIONED_NAME = "provisioned.json"
# The machine's own access report (ODL-473). The boot oneshot writes it 0644
# from `verify_and_unlock.sh --mode access --out`; the support bundle reads it.
# The tenant's /verify page is not this service's: it is `verify/verify.py`
# under `odile-verify.service` on its own loopback port (t_4fcd465f). The
# renderer below stays for HQ's demo page (`web/verify.html`), which app.py
# serves and the demo-host checks exercise.
DEFAULT_VERIFY_PAGE = "/usr/local/lib/odile/verify.html"
DEFAULT_REPORT = "/var/lib/odile/access-report.txt"
DEFAULT_ATTEST = "/var/lib/odile/attestation.json"
# After the sign-in hash replaces the placeholder, the report's sign-in line
# would still describe the old file; ask the boot oneshot to rewrite it. It is
# a separate unit, so a slow scan never delays the POST's response. `restart`,
# not `start`: the unit is RemainAfterExit=yes and already active after boot,
# so a start would be a no-op and the report would keep the placeholder line.
DEFAULT_REPORT_COMMAND = "systemctl restart --no-block odile-access-report.service"
# The replace action asks systemd to try the push now; the five-minute timer
# retries until HQ acknowledges, so a failed start is not a failed replace.
DEFAULT_PUSH_COMMAND = ""
# The restore (ODL-937, ADR-backup §7.2 step 4): the page starts this oneshot
# and polls the state. `--no-block` matters: the unit takes minutes, and the
# POST's response must not wait for it.
DEFAULT_RESTORE_COMMAND = "systemctl start --no-block odile-restore.service"
# What `--restore` (the unit's program) drives. Every path is the installer's
# own placement; nothing here is derived from the request.
DEFAULT_HOME = "/home/odile"
DEFAULT_BACKUP = "/usr/local/lib/odile/backup.py"
DEFAULT_REPO_FILE = "/etc/odile/backup-repo.txt"
DEFAULT_BACKUP_KEY = "/etc/odile/backup-ssh/id_ed25519"
DEFAULT_BACKUP_KNOWN_HOSTS = "/etc/odile/backup-ssh/known_hosts"
DEFAULT_BACKUP_STATUS = "/var/lib/odile/backup.json"
DEFAULT_AGENT_UNIT = "odile-agent"
DEFAULT_TIMER_UNIT = "odile-backup-tenant.timer"
# The code field holds one line (about 60 bytes); 32 KB is the POST limit, so
# a pasted log file is refused rather than buffered.
RESTORE_MAX_PASTE = 32 * 1024
# Caddy stores a leaf certificate at <root>/<issuer>/<host>/<host>.crt. Read
# only; the unit's ReadWritePaths already includes /etc/odile for the write-back.
DEFAULT_CADDY_STORES = (
    "/var/lib/caddy/.local/share/caddy/certificates",
    "/root/.local/share/caddy/certificates",
)
# The website icon set (ODL-504/ODL-505). The installer writes these five
# files, pinned inside the signed installer, into this root; the pages link
# them by the site paths below. A request path is a key in this table — the
# filename never comes from the request — so the route cannot traverse.
DEFAULT_ICONS = "/usr/local/lib/odile/icons"
# The one component sheet (ODL-1049). The installer writes it here from its
# pinned copy; both pages link it at `/odile.css`, and this service answers
# that exact path for `/first-visit` and for `/verify` (Caddy routes the sheet
# here beside the icons). One file, no third-party request.
DEFAULT_CSS = "/usr/local/lib/odile/odile.css"
# The password-reveal script (ODL-1115, COMPONENTS-SPEC §3.1): first-party and
# same-origin, written beside the page by the installer from its pinned copy and
# answered at `/reveal.js`. Only the pages carrying `<script src="/reveal.js">`
# get the `script-src 'self'` header; every other page keeps default-src 'none'.
DEFAULT_SCRIPT = "/usr/local/lib/odile/reveal.js"
REVEAL_SCRIPT_TAG = b'<script src="/reveal.js" defer></script>'
CSP_DEFAULT = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
CSP_SCRIPT = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src data:; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'"
)


def csp_for(body: bytes) -> str:
    """The Content-Security-Policy header for one response body."""
    return CSP_SCRIPT if REVEAL_SCRIPT_TAG in body else CSP_DEFAULT


ICON_ROUTES = {
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/icon-32.png": ("icon-32.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}
# The same cache the HQ routes send (ODL-504): the bytes never change under a
# name, and the name changes when the rendition does.
ICON_CACHE = "public, max-age=31536000, immutable"

# The two keys this service owns in the tenant .env; the rest of the file
# (the cookie secret) is preserved exactly.
PASSWORD_KEY = "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"
USERNAME_KEY = "HERMES_DASHBOARD_BASIC_AUTH_USERNAME"
SECRET_KEY = "HERMES_DASHBOARD_BASIC_AUTH_SECRET"
DEFAULT_USERNAME = "odile"

STATE_VERSION = 1
MAX_BODY = 8 * 1024
MIN_PASSWORD = 16
MAX_PASSWORD = 1024
RATE_LIMIT = 10
RATE_WINDOW = 600
# Recovery code alphabet: no I, O, 0 or 1, so a code read off a screen and
# typed on a phone is unambiguous. Five groups of four is ~100 bits.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_GROUPS = 5
CODE_GROUP_LEN = 4
TOKEN_RE = re.compile(r"^[0-9a-f]{64}$")
CODE_RE = re.compile(r"^[A-HJ-NP-Z2-9]{%d}$" % (CODE_GROUPS * CODE_GROUP_LEN))

# The installer's file grammar; the service completes one field and serves the
# rest byte for byte. Tenant: names the download; Certificate SHA-256: is the
# only line this service ever rewrites. The restore (ODL-937) reads the same
# `Backup password:` line the installer writes and `scripts/backup.py` opens
# the repository with — one grammar for all three.
RECOVERY_TENANT_RE = re.compile(r"^Tenant:[ \t]*(\S+)[ \t]*$", re.M)
RECOVERY_CERT_RE = re.compile(r"^Certificate SHA-256:([ \t]*)(.*)$", re.M)
RECOVERY_PASSWORD_RE = re.compile(r"^Backup password:\s*(\S+)\s*$", re.M)
RECOVERY_REPO_RE = re.compile(r"^Repository:[ \t]*(\S+)[ \t]*$", re.M)
RECOVERY_HOSTKEY_RE = re.compile(r"^Host key line:[ \t]*(.+?)[ \t]*$", re.M)
RECOVERY_ROKEY_RE = re.compile(r"^Read-only key:[ \t]*\n(.*?)(?:\n\n|\Z)", re.M | re.S)
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")

# The three copy sentences the restore page may show (ODL-937's table,
# verbatim: the card's text is the page's text). A truncated paste and a
# wrong password share one sentence, because the page cannot tell them apart
# and restic reports both as "wrong password or no key found" (exit 12).
RESTORE_WRONG_COPY = "This file does not open this backup."
RESTORE_OTHER_COPY = "This file is for a different machine."
RESTORE_PASTE_FIELD = "recovery"
# The restore's own states; anything else is read as "waiting", so a state
# written by an older installer still renders the paste.
RESTORE_STATES = ("waiting", "restoring", "ok", "wrong_password", "failed")
# The restoring page polls itself with a meta refresh (no JavaScript). It is a
# head element, so `render` fills the page's `{{REFRESH}}` slot with it only
# for that state; every other state gets an empty string.
RESTORE_REFRESH_META = ('<meta http-equiv="refresh" '
                        'content="5;url=/first-visit/restoring">')

# A user can paste anything into the recovery-code field, braces included, so
# that slot is filled after the unfilled-slot check through a sentinel.
CODE_SENTINEL = "\x00recovery-code\x00"
ERROR_FIELDS = ("code", "password", "password2", "recovery")

BLOCK_RE = re.compile(
    r"<!--(form|signin|signed-in|done|recover|recovery-done|reset-done|reset"
    r"|replace|replaced-done|refused-unknown|refused-set|refused"
    r"|restore|restoring|restored)-->(.*?)<!--/\1-->", re.S)

_hits: dict[str, list[float]] = {}
_lock = threading.Lock()


# --------------------------------------------------------------------- hashing

def hash_password(password: str) -> str:
    """The Hermes dashboard provider's scrypt format, stdlib only."""
    n, r, p, dklen, salt_bytes = 2**14, 8, 1, 32, 16
    salt = secrets.token_bytes(salt_bytes)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=0
    )
    return "scrypt${}${}${}${}${}".format(
        n, r, p, base64.b64encode(salt).decode(), base64.b64encode(derived).decode()
    )


def verify_password(password: str, encoded: str) -> bool:
    """Constant-time check of a stored hash; False on any malformed input."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = encoded.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
    except (ValueError, TypeError):
        return False
    if not (16 <= len(salt) <= 64 and 16 <= len(expected) <= 128):
        return False
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected), maxmem=0
        )
    except (ValueError, MemoryError):
        return False
    return secrets.compare_digest(actual, expected)


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return "Use at least %d characters." % MIN_PASSWORD
    if len(password) > MAX_PASSWORD:
        return "Use at most %d characters." % MAX_PASSWORD
    return None


def new_recovery_code() -> str:
    groups = [
        "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_GROUP_LEN))
        for _ in range(CODE_GROUPS)
    ]
    return "-".join(groups)


def normalise_code(raw: str) -> str:
    """Uppercase, letters and digits only; a pasted code with spaces works."""
    return re.sub(r"[^A-Z2-9]", "", raw.upper())


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "strict")).hexdigest()


# ----------------------------------------------------------------------- state

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def empty_state() -> dict:
    return {
        "version": STATE_VERSION,
        "token_sha256": "",
        "created_at": utc_now(),
        "used_at": None,
        "signin_set_at": None,
        # The visit's own record (ODL-925): when the owner first signed in.
        # Written beside signin_set_at in one state write; null until then.
        "first_login_at": None,
        "recovery_hash": None,
        "recovery_issued_at": None,
        # Legacy marker (ODL-579). Kept so an older state still validates; the
        # code is stable now (ODL-926) and nothing reads this key.
        "recovery_used_at": None,
        # When HQ last acknowledged this hash (ODL-926): set by the push client
        # after a 200. A hash that does not match its `recovery_pushed_hash`
        # is pending; the five-minute timer retries until it lands.
        "recovery_pushed_at": None,
        "recovery_pushed_hash": None,
        # v3.13: a code has been minted (and the repository rekeyed to it) but
        # the page that shows it has not been written yet. The next sign-in
        # re-shows the pending code instead of minting a second one
        # (ADR-backup §7.4); the code itself waits in the key file's sibling.
        "recovery_pending": False,
    }


def validate_state(state: object) -> dict:
    """The one shape this program will load; anything else is a loud failure."""
    if not isinstance(state, dict):
        raise ValueError("the state file is not a JSON object")
    if state.get("version") != STATE_VERSION:
        raise ValueError("unsupported state version %r" % (state.get("version"),))
    token_hash = state.get("token_sha256")
    if not isinstance(token_hash, str) or not TOKEN_RE.match(token_hash):
        raise ValueError("token_sha256 is not 64 lowercase hex")
    for key in ("used_at", "signin_set_at", "first_login_at", "recovery_issued_at",
                "recovery_used_at", "recovery_pushed_at", "download_expires_at",
                "download_used_at"):
        value = state.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError("%s is not a string or null" % key)
    pending = state.get("recovery_pending")
    if pending is not None and not isinstance(pending, bool):
        raise ValueError("recovery_pending is not a boolean")
    download = state.get("download_sha256")
    if download is not None and not (isinstance(download, str)
                                     and TOKEN_RE.match(download)):
        raise ValueError("download_sha256 is not 64 lowercase hex or null")
    recovery = state.get("recovery_hash")
    if recovery is not None and not (isinstance(recovery, str) and recovery.startswith("scrypt$")):
        raise ValueError("recovery_hash is not an scrypt hash")
    pushed = state.get("recovery_pushed_hash")
    if pushed is not None and not (isinstance(pushed, str) and pushed.startswith("scrypt$")):
        raise ValueError("recovery_pushed_hash is not an scrypt hash")
    validate_restore(state.get("restore"))
    return state


# The state's `restore` block (ODL-937) is written by the installer from the
# seed and then by this service. Every value is a string; the status is one of
# the five states the page knows. The read-only key and the sign-in hash are
# secrets of the same class as the .env, and the state is 0600 root already.
RESTORE_KEYS = ("previous_instance", "instance_id", "slug", "repo_url", "snapshot",
                "host_key", "host_key_line", "readonly_key", "sign_in_hash",
                "started_at", "restored_at", "snapshot_id", "snapshot_time",
                "restore_error")


def validate_restore(block: object) -> None:
    if block is None:
        return
    if not isinstance(block, dict):
        raise ValueError("restore is not a JSON object")
    for key in RESTORE_KEYS:
        value = block.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError("restore.%s is not a string or null" % key)
    status = block.get("status")
    if status is not None and status not in RESTORE_STATES:
        raise ValueError("restore.status %r is not one of %s"
                         % (status, ", ".join(RESTORE_STATES)))


def restore_block(state: dict) -> dict:
    """The rebuild block the installer wrote, or {} on a first install."""
    block = state.get("restore")
    return block if isinstance(block, dict) else {}


def is_rebuild(state: dict) -> bool:
    """True when the seed named the machine this one replaces."""
    return bool(restore_block(state).get("previous_instance"))


def restore_status(state: dict) -> str:
    status = restore_block(state).get("status")
    return status if status in RESTORE_STATES else "waiting"


def paste_needed(state: dict) -> bool:
    """True while a rebuilt machine has not yet restored its data."""
    return is_rebuild(state) and restore_status(state) != "ok"


def load_state(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit("error: %s does not exist; the installer writes it" % path)
    except OSError as exc:
        raise SystemExit("error: cannot read %s: %s" % (path, exc))
    try:
        return validate_state(json.loads(raw))
    except ValueError as exc:
        raise SystemExit("error: %s: %s" % (path, exc))


def initialise_state(path: Path, token: str, *, created_at: str | None = None) -> dict:
    """Write a fresh state for a token whose plaintext the user holds.

    The installer calls this on the first run and never on a re-run: a machine
    that already carries a state keeps it, so a redeploy cannot re-open a
    first visit that is done.
    """
    if not TOKEN_RE.match(token):
        raise SystemExit("error: the first-visit token is not 64 lowercase hex")
    state = empty_state()
    state["token_sha256"] = hash_token(token)
    if created_at:
        state["created_at"] = created_at
    save_state(path, state)
    return state


def save_state(path: Path, state: dict) -> None:
    validate_state(state)
    body = json.dumps(state, indent=2, sort_keys=True) + "\n"
    write_atomic(path, body.encode("utf-8"), 0o600)


def write_atomic(path: Path, data: bytes, mode: int, owner: tuple[int, int] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".%s." % path.name, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        if owner is not None:
            os.chown(tmp_name, owner[0], owner[1])
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def locked(state_path: Path):
    """One writer across read-verify-write; the lock file is the ledger's neighbour."""
    lock_path = state_path.with_name(state_path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


# --------------------------------------------------------------- key file
# The recovery file retires with v3.13 (ADR-backup §5/§8.1).  What the page
# owns now is the machine's key file and the derivation that fills it; the
# legacy file is a **reader** for the one-time migration.

class KeyFileError(Exception):
    """The page could not write or read the machine's key file."""


def _sibling(name: str):
    """Import a module that sits beside the page at install, or in `scripts/`.

    On a tenant both modules land in `/usr/local/lib/odile/` beside the page;
    in the tree they are `scripts/`. The import is **lazy** (inside the call),
    so the installer's embedded source still boots and execs from a temp
    directory where no sibling module exists (`test_the_embedded_service_still_boots`).
    """
    try:
        return __import__(name)
    except ModuleNotFoundError:
        here = str(Path(__file__).resolve().parent.parent / "scripts")
        if here not in sys.path:
            sys.path.insert(0, here)
        return __import__(name)


def request_host(raw: str) -> str:
    """The Host header's hostname, lowercased; '' when it is not usable."""
    if not raw:
        return ""
    try:
        host = urlparse("//" + raw).hostname or ""
    except ValueError:
        return ""
    host = host.strip().lower().rstrip(".")
    return host if HOST_RE.match(host) else ""


def pending_code_path(key_file: Path) -> Path:
    """The 0600 sibling that holds a code already minted but not yet shown.

    The first visit commits `hash(C)` before the response, so a crash after
    the promote and before the bytes reach the browser would leave a keyed
    repository and no seen code (ADR-backup §7.4).  The flag in the state says
    a code is pending; this file is where the code waits until the page that
    shows it is written.  It is not the state (which never contains the code)
    and it lives beside the key for exactly one response.
    """
    return key_file.with_name(key_file.name + ".pending-code")


def remember_pending_code(key_file: Path, code: str) -> None:
    write_atomic(pending_code_path(key_file), code.encode("ascii"), 0o600)


def pop_pending_code(key_file: Path) -> str | None:
    path = pending_code_path(key_file)
    try:
        code = path.read_text(encoding="ascii").strip()
    except OSError:
        code = ""
    try:
        path.unlink()
    except OSError:
        pass
    return code or None


def parse_paste(text: str, slug: str, repo: str) -> tuple[dict[str, str], str]:
    """One pasted **legacy** recovery file: (the fields, the refusal or "").

    Kept as a reader until the last legacy machine has migrated (ADR-backup
    §8.1).  The page no longer calls it: a rebuild takes a code, and a file
    pasted into the code field is refused by the code grammar.  Its one caller
    left is the migration's own tests and `odilectl` tooling.
    """
    if not text or len(text) > RESTORE_MAX_PASTE:
        return {}, RESTORE_WRONG_COPY
    match = RECOVERY_PASSWORD_RE.search(text)
    if match is None:
        return {}, RESTORE_WRONG_COPY
    password = match.group(1)
    if len(password) < MIN_PASSWORD or any(char.isspace() for char in password):
        return {}, RESTORE_WRONG_COPY
    tenant = RECOVERY_TENANT_RE.search(text)
    if tenant is None:
        return {}, RESTORE_WRONG_COPY
    if slug and tenant.group(1) != slug:
        return {}, RESTORE_OTHER_COPY
    repository = RECOVERY_REPO_RE.search(text)
    if repository is not None and repo and repository.group(1) != repo.strip():
        return {}, RESTORE_OTHER_COPY
    fields = {"backup_password": password}
    if repository is not None:
        fields["repository"] = repository.group(1)
    return fields, ""


def recovery_status(state: dict, raw: str) -> str:
    """'ok' or 'bad' for a code presented at any use site.

    The code is stable (ODL-926): a use does not spend it and it never expires,
    so a verifying code is always 'ok'. The legacy ``recovery_used_at`` marker
    is no longer read; an older state that carries one still accepts its code.
    """
    stored = state.get("recovery_hash")
    if not isinstance(stored, str) or not stored.startswith("scrypt$"):
        return "bad"
    normalised = normalise_code(raw)
    if not CODE_RE.match(normalised):
        return "bad"
    return "ok" if verify_password(normalised, stored) else "bad"


def mint_code(state: dict) -> str:
    """Issue the next code and make it live; returns the code to show once.

    The one rotation is a replace on request (ODL-926), not a use: the caller
    writes this hash in the same transaction that retires the old one. The
    push marker is left as it was, so the new hash reads as pending until HQ
    acknowledges it.
    """
    code = new_recovery_code()
    state["recovery_hash"] = hash_password(normalise_code(code))
    state["recovery_issued_at"] = utc_now()
    state["recovery_used_at"] = None
    return code


def push_pending(state: dict) -> bool:
    """True when the live hash is not the one HQ acknowledged."""
    stored = state.get("recovery_hash")
    return bool(stored) and state.get("recovery_pushed_hash") != stored


# --------------------------------------------------------------------- the env

def env_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def render_env(text: str, password_hash: str, secret: str | None = None) -> str:
    """Replace the hash line, and the session secret when one is given.

    A line is replaced in place; a file without the key gets it appended, so a
    hand-edited .env still converges. Comments are preserved because they are
    the installer's explanation of the allowlist. ``secret=None`` keeps the
    existing secret byte for byte.
    """
    lines = text.splitlines()
    replaced = False
    secret_replaced = secret is None
    rendered: list[str] = []
    for line in lines:
        if line.startswith(PASSWORD_KEY + "="):
            rendered.append("%s=%s" % (PASSWORD_KEY, password_hash))
            replaced = True
        elif secret is not None and line.startswith(SECRET_KEY + "="):
            rendered.append("%s=%s" % (SECRET_KEY, secret))
            secret_replaced = True
        else:
            rendered.append(line)
    if not replaced:
        rendered.append("%s=%s" % (PASSWORD_KEY, password_hash))
    if not secret_replaced:
        rendered.append("%s=%s" % (SECRET_KEY, secret))
    body = "\n".join(rendered)
    return body + "\n" if body and not body.endswith("\n") else body


def write_env_hash(env_path: Path, password_hash: str, *,
                   rotate_secret: bool = False) -> str:
    """Write the hash into the tenant .env; return the username it names.

    Setting the sign-in the first time keeps the session-signing secret the
    first boot generated for this machine
    (``HERMES_DASHBOARD_BASIC_AUTH_SECRET``) byte for byte, so the owner's
    browsers stay signed in through the password they just chose. A **reset**
    passes ``rotate_secret=True``: the same write replaces the secret with 32
    fresh bytes, so every cookie signed with the old value is refused on its
    next request — the other signed-in browsers end with the old sign-in
    (ODL-579, ADR-006 §5 defect 3). A file without a secret is refused rather
    than written: the tenant would come back with no way to sign a cookie.
    """
    try:
        original = env_path.read_text(encoding="utf-8")
        stat = env_path.stat()
    except FileNotFoundError:
        raise SystemExit("error: %s does not exist; run the installer first" % env_path)
    except OSError as exc:
        raise SystemExit("error: cannot read %s: %s" % (env_path, exc))
    if not (env_values(original).get(SECRET_KEY) or "").strip():
        raise SystemExit(
            "error: %s has no %s; the first-visit write would leave the tenant "
            "with no session secret" % (env_path, SECRET_KEY))
    secret = None
    if rotate_secret:
        secret = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    owner = (stat.st_uid, stat.st_gid)
    updated = render_env(original, password_hash, secret)
    if updated != original:
        write_atomic(env_path, updated.encode("utf-8"), stat.st_mode & 0o777, owner)
    return env_values(updated).get(USERNAME_KEY) or DEFAULT_USERNAME


def stored_hash(env_path: Path) -> str:
    """The tenant .env's sign-in hash, or '' when there is none.

    Read per request, never cached: a reset writes the file while the service
    runs, and the next sign-in must verify against the new hash.
    """
    try:
        text = env_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return (env_values(text).get(PASSWORD_KEY) or "").strip()


def signin_is_set(state: dict) -> bool:
    """True once the .env holds a usable sign-in (DECISION-first-visit-state §1).

    The state key is the writer's record, not a fact only this page can make:
    the seeded first boot stamps it, the classic page's POST stamps it, and a
    deploy that installs a sign-in stamps it. It picks the form this page
    serves — login when set, the classic setup when not.
    """
    return bool(state.get("signin_set_at"))


# ------------------------------------------------------------- the restore run
#
# `--restore` is the program `odile-restore.service` runs (ADR-backup §7.2
# step 5). It is deliberately in this file: the snapshot, the key file and
# the sign-in hash are this service's own documents, and the unit carries no
# copy of them. Every external command is a path the installer placed, and
# `--systemctl` is a flag so the suite can drive the whole sequence with a stub.

class RestoreError(Exception):
    """A restore that stopped before restic could report anything."""


def run_tool_full(argv: list[str], timeout: int = 3600) -> tuple[int, str, str]:
    """(returncode, stdout, stderr) for one child process; 124 on a timeout."""
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout,
            env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                 "LANG": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %ds" % timeout
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)
    return done.returncode, done.stdout, done.stderr


def run_tool(argv: list[str], timeout: int = 3600) -> tuple[int, str]:
    """(returncode, the last non-empty line of output) for one child process."""
    code, stdout, stderr = run_tool_full(argv, timeout)
    detail = (stderr or stdout).strip().splitlines()
    return code, detail[-1] if detail else ""


def read_key_file(path: Path) -> str:
    """The key file's `current`, by `repo_key`'s own reader, or RestoreError.

    The restore refuses before the agent is stopped and before restic runs when
    the machine has no key yet (a rebuilt machine whose code has not been typed).
    """
    try:
        repo_key = _sibling("repo_key")
        return repo_key.current_key(path)
    except (OSError, ValueError) as exc:
        raise RestoreError("cannot read %s: %s" % (path, exc)) from None


def set_restore_status(state_path: Path, **changes: str) -> dict:
    """One locked read-modify-write of the restore block."""
    with locked(state_path):
        state = load_state(state_path)
        block = state.setdefault("restore", {})
        for key, value in changes.items():
            block[key] = value
        save_state(state_path, state)
        return state


def backup_argv(args: argparse.Namespace, *rest: str) -> list[str]:
    """`backup.py` with this machine's own paths; the key is in the key file."""
    return [args.backup, *rest, "--repo-file", args.repo_file,
            "--key-file", args.key_file, "--key", args.key,
            "--known-hosts", args.known_hosts]


def systemctl(args: argparse.Namespace, verb: str, unit: str) -> int:
    """A best-effort unit action: a stopped timer is not a failed restore."""
    code, detail = run_tool([args.systemctl, verb, unit], timeout=120)
    print("restore: systemctl %s %s -> %d%s"
          % (verb, unit, code, (" (%s)" % detail) if detail else ""), flush=True)
    return code


def snapshot_info(args: argparse.Namespace, target: str) -> tuple[int, dict | None]:
    """The snapshot `target` names: `{"id", "time"}`, resolved before the restore.

    `latest` is resolved **before** the restore's own run, so the id the page
    shows is the snapshot that was restored and not the fresh one the run after
    it creates.
    """
    code, stdout, _detail = run_tool_full(
        backup_argv(args, "snapshot-info", target, "--json"),
        timeout=args.restore_timeout)
    if code != 0:
        return code, None
    try:
        document = json.loads(stdout or "{}")
    except ValueError:
        return code, None
    if not isinstance(document, dict) or not document.get("id"):
        return code, None
    return code, document


def restore_main(args: argparse.Namespace) -> int:
    """The unit's program: restore one snapshot over this machine's home.

    Exit 0 ok, 12 the key does not open the repository (a wrong code; restic's
    own code), 1/3 anything else, 2 not a rebuild. The timer is
    stopped before the first write that can touch the home, and started only
    after a restore that succeeded and rewrote the seed's sign-in — so a
    half-restored home is never snapshotted and a wrong paste never becomes a
    false "backup failed".
    """
    state_path = Path(args.state)
    state = load_state(state_path)
    block = restore_block(state)
    if not is_rebuild(state):
        print("restore: this machine is not a rebuild (the seed names no previous machine)")
        return 2
    try:
        read_key_file(Path(args.key_file))
    except RestoreError as exc:
        set_restore_status(state_path, status="failed", restore_error=str(exc))
        print("restore: %s" % exc, flush=True)
        return 3
    print("restore: of %s, snapshot %s"
          % (block.get("previous_instance", "?"),
             block.get("snapshot") or "latest (the seed names none)"), flush=True)
    systemctl(args, "stop", args.timer_unit)
    systemctl(args, "stop", args.agent_unit)
    set_restore_status(state_path, status="restoring", started_at=utc_now(),
                       restore_error="")

    code, info = snapshot_info(args, block.get("snapshot") or "latest")
    if info is None:
        systemctl(args, "start", args.agent_unit)
        if code == 12:
            # `restic snapshots` is where a wrong password is first seen, and
            # backup.py propagates its 12 for the page's own sentence.
            set_restore_status(state_path, status="wrong_password",
                               restore_error="restic exit 12 reading the repository")
            print("restore: the key does not open this backup (restic 12)",
                  flush=True)
            return 12
        set_restore_status(state_path, status="failed",
                           restore_error="the repository named no snapshot")
        print("restore: the repository named no snapshot", flush=True)
        return 3
    snapshot = str(info.get("id"))
    code, detail = run_tool(
        backup_argv(args, "restore", snapshot, "--target", "/", "--include", args.home),
        timeout=args.restore_timeout)
    if code == 12:
        systemctl(args, "start", args.agent_unit)
        set_restore_status(state_path, status="wrong_password",
                           restore_error="restic exit 12: %s" % (detail or "wrong password"))
        print("restore: the key does not open this backup (restic 12)", flush=True)
        return 12
    if code != 0:
        systemctl(args, "start", args.agent_unit)
        set_restore_status(state_path, status="failed",
                           restore_error="restic restore exited %d: %s" % (code, detail))
        print("restore: restic restore exited %d" % code, flush=True)
        return code

    # The restore put back the backup night's `.env`, i.e. the verifier of the
    # password the user may have retired. The seed's verifier goes back before
    # the page offers the sign-in (ADR-backup §6, ADR-004 §5.3).
    seed_hash = block.get("sign_in_hash") or ""
    if seed_hash:
        try:
            write_env_hash(Path(args.env_file), seed_hash)
            print("restore: the sign-in hash is the seed's verifier again", flush=True)
        except SystemExit as exc:
            systemctl(args, "start", args.agent_unit)
            set_restore_status(state_path, status="failed",
                               restore_error="the sign-in hash was not written: %s" % exc)
            print("restore: %s" % exc, flush=True)
            return 1
    systemctl(args, "start", args.agent_unit)

    # One fresh snapshot so the newest run in the repository is this machine's
    # and its ExecStartPost heartbeat tells HQ the restore finished (ADR-005
    # §5.3). A failure here is recorded, not fatal: the data is back.
    run_code, run_detail = run_tool(
        backup_argv(args, "run", "--home", args.home,
                    "--slug", block.get("slug") or "", "--status", args.status_file),
        timeout=args.restore_timeout)
    systemctl(args, "start", args.timer_unit)
    set_restore_status(
        state_path, status="ok", snapshot_id=snapshot,
        snapshot_time=str(info.get("time") or ""), restored_at=utc_now(),
        restore_error=("" if run_code == 0 else
                       "the first snapshot after the restore exited %d: %s"
                       % (run_code, run_detail)))
    print("restore: ok, snapshot %s of %s" % (snapshot[:12], info.get("time") or "?"),
          flush=True)
    return 0


# ------------------------------------------------------------------- rendering

def page_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit("error: cannot read the page %s: %s" % (path, exc))


class FieldError(NamedTuple):
    """One message, the field it renders under, and the fields it marks."""

    message: str
    field: str
    invalid: tuple[str, ...]


def error_slot(message: str) -> str:
    return '<p class="err" id="error" role="alert">%s</p>' % html.escape(message)


def notice_slot(message: str) -> str:
    """A form-level line above the button; its own id, so a field error keeps
    ``#error`` and both can announce independently."""
    if not message:
        return ""
    return '<p class="err" id="notice" role="alert">%s</p>' % html.escape(message)


def field_attrs(field: str, error: FieldError | None, hint: str = "") -> str:
    """aria-invalid and aria-describedby for one field, and nothing else."""
    described = [hint] if hint else []
    attributes: list[str] = []
    if error is not None and field in error.invalid:
        attributes.append('aria-invalid="true"')
        described.append("error")
    if described:
        attributes.append('aria-describedby="%s"' % " ".join(described))
    return "".join(" " + attribute for attribute in attributes)


def wordmark(keep: str) -> str:
    """A link only where the workspace is reachable; a span before the sign-in.

    ``refused-unknown`` means the state carries no recovery hash, so the
    sign-in was never set and opening ``/`` would only meet a password prompt
    no one can answer. ``form`` and ``signin`` are the two ways the visit
    arrives — a classic setup or the B-once login — and both stay plain: the
    visitor has not typed anything yet. The restore's two working states stay
    plain for the same reason: the home is empty until the snapshot is back.
    """
    if keep in ("form", "signin", "reset", "refused-set", "refused-unknown",
                "restore", "restoring"):
        return '<span class="brand">Odile</span>'
    return '<a class="brand" href="/">Odile</a>'


def password_error(password: str, repeat: str) -> FieldError | None:
    """The message and the fields it concerns, at the field, not as a summary."""
    problem = password_problem(password)
    if problem is not None:
        return FieldError(problem, "password", ("password",))
    if password != repeat:
        return FieldError("The two passwords do not match.", "password2",
                          ("password", "password2"))
    return None


def render(template: str, keep: str, *, title: str, error: FieldError | None = None,
           notice: str = "", token: str = "", username: str = DEFAULT_USERNAME,
           code: str = "", recovery: str = "",
           heading: str = "", snapshot_id: str = "", snapshot_time: str = "",
           refresh: str = "") -> str:
    """Keep one state block, drop the rest, then fill the slots.

    Values go in last, so a literal ``{{TOKEN}}`` typed by a user is never
    read back as one of our slots. The recovery-code field is the one slot a
    user can fill with braces, so it goes in after the unfilled-slot check.
    ``notice`` is a form-level line (the rate limit and a refused write), never
    a field error. ``heading`` is the done page's h1: the action this visit
    completed (a seeded login signed in, a classic setup set the sign-in),
    never a fixed sentence. There is no file slot since v3.13: the done page
    shows the code and the saved-code checkbox only.
    """
    def pick(match: re.Match[str]) -> str:
        return match.group(2) if match.group(1) == keep else ""

    body = BLOCK_RE.sub(pick, template)
    body = body.replace("{{BRAND}}", wordmark(keep))
    # The restore's busy state is the page the server answers with, so the
    # attribute belongs to the one state whose work is in flight (spec §4.1);
    # every other state's <main> carries no busy claim.
    body = body.replace("{{MAIN_ATTRS}}",
                        ' aria-busy="true"' if keep == "restoring" else "")
    for field in ERROR_FIELDS:
        if error is not None and error.field == field:
            body = body.replace("<!--%s-error-->" % field, error_slot(error.message))
        else:
            body = body.replace("<!--%s-error-->" % field, "")
    # The comp's wrong-password line is the password field's own: it renders
    # inside the field's block, 8 px under the input (row 3, ODL-1051), and the
    # input points at it: one `#notice`, one `role=alert`, no second alert.
    signin_error = ""
    if keep == "signin" and error is not None and error.field == "password":
        signin_error = ('<p class="err form-err" id="notice" role="alert">%s</p>'
                        % html.escape(error.message))
    body = body.replace("<!--signin-error-->", signin_error)
    body = body.replace("<!--notice-->", notice_slot(notice))
    # The recovery code is the one field whose hint names where the code came
    # from and that its case does not matter (ODL-1051, row 6's label work).
    body = body.replace("{{CODE_ATTRS}}", field_attrs("code", error, "code-hint"))
    body = body.replace("{{RECOVERY_ATTRS}}", field_attrs("recovery", error))
    body = body.replace("{{PASSWORD_ATTRS}}", field_attrs("password", error, "password-hint"))
    # The sign-in block renders no hint, so its field points at the error only;
    # that error is the form-level #notice the comp puts above the button.
    if keep == "signin" and error is not None and error.field == "password":
        body = body.replace("{{SIGNIN_PASSWORD_ATTRS}}",
                            ' aria-invalid="true" aria-describedby="notice"')
    else:
        body = body.replace("{{SIGNIN_PASSWORD_ATTRS}}", field_attrs("password", error))
    body = body.replace("{{PASSWORD2_ATTRS}}", field_attrs("password2", error))
    body = body.replace("{{ID}}", html.escape(snapshot_id))
    body = body.replace("{{TIME}}", html.escape(snapshot_time))
    body = body.replace("{{REFRESH}}", refresh)
    body = body.replace("{{TITLE}}", html.escape(title))
    body = body.replace("{{DONE_HEADING}}", html.escape(heading))
    body = body.replace("{{RECOVERY}}", html.escape(recovery))
    body = body.replace("{{USERNAME}}", html.escape(username))
    body = body.replace("{{TOKEN}}", html.escape(token, quote=True))
    body = body.replace("{{CODE}}", CODE_SENTINEL)
    if "{{" in body:
        raise SystemExit("error: the page has an unfilled slot")
    body = body.replace(CODE_SENTINEL, html.escape(code, quote=True))
    return body


# ------------------------------------------------------ the machine's report
#
# app.py renders the same template on HQ; the two parsers and the two renders
# are kept identical byte for byte by tests/test_verify.py. The report file is
# written by root (`verify_and_unlock.sh --mode access --out`) and read here by
# a service that runs as root, but the page is public: every value is escaped
# and a file that is not the exact shape the script writes is "bad", never
# markup.

ACCESS_REPORT_MAX = 64 * 1024
ACCESS_TAGS = ("usable keys", "boot key", "seal", "sign-in hash", "operator key")
ACCESS_GRANT_TAG = "support grant"
ACCESS_HEAD = "read from your machine, "
ACCESS_TITLE = "verify_and_unlock \u2014 access report"
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
HEX96_RE = re.compile(r"^[0-9a-f]{96}$")
VERIFY_BLOCK_RE = re.compile(
    r"<!--(demo|tenant|bench|machine|noaccess|pass)-->(.*?)<!--/\1-->", re.S)


def access_report(path: Path) -> dict:
    """The machine's own access report, or why the page cannot show it.

    ``{"state": "ok", "at": <ISO>, "text": <the report>}``, ``{"state":
    "missing"}`` when the file does not exist, ``{"state": "bad"}`` when it
    does and is not what ``--mode access --out`` writes. A file that exists
    and does not parse is never silently replaced by the bench block.

    Two shapes are the script's own: five rows and a PASS/FAIL verdict, or the
    same five plus a ``support grant`` row and an OPEN verdict while a grant is
    live (t_e23f3288). A grant row without an OPEN verdict (or the reverse) is
    a bad file, not a state the page may guess at.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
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


def attestation_report(path: Path) -> dict | None:
    """The served attestation summary the page's report card shows, or None.

    The same shape and the same checks as app.py's ``cached_report``: the page
    only renders values attest.py could have written.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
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
    return {"measurement": measurement, "fetched_at": fetched_at,
            "meta": "version %d, %d bytes" % (version, size)}


def access_verdict(text: str) -> str:
    """The verdict word on an access report's last line: PASS, FAIL or OPEN."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    match = re.match(r"\s*(PASS|FAIL|OPEN)\b", lines[-1])
    return match.group(1) if match else ""


# The comp's two /verify sentences and its one action per state (ODL-1003).
# The template's <!--pass--> block carries the deck's sign-in sentence, so the
# constant stops at "ready email." and the machine's page prints it once.
VERIFY_PASS_SENTENCE = ("PASS means the machine booted the image whose fingerprint "
                        "is the Measurement line in the recovery kit attached to "
                        "your ready email.")
VERIFY_FAIL_SENTENCE = ("Do not sign in. Write to help@odile.fyi with the "
                        "measurement; the machine is rebuilt before the first visit.")
VERIFY_PASS_ACTION = '<a class="quiet" href="/first-visit">Open the first-visit page</a>'
VERIFY_FAIL_ACTION = ('<a class="quiet" href="mailto:help@odile.fyi">'
                      'Write to help@odile.fyi</a>')
VERIFY_RETRY_ACTION = '<a class="quiet" href="/verify">Try again</a>'


def render_verify_page(template: str, report: dict, attestation: dict | None) -> str:
    """The tenant's /verify: the same template HQ serves, in its tenant state.

    One chrome block (tenant) and one access block (machine, or noaccess when
    the report is missing or malformed) survive. The card's state word is the
    access report's own verdict (PASS, or OPEN while a grant is live, both pass
    the five rows; FAIL fails one). Values go in after the blocks are chosen,
    so a slot in a dropped block never reaches a browser.
    """
    if attestation is None:
        report_values = {"FETCHED_AT": "unavailable", "MEASUREMENT": "unavailable",
                         "REPORT_META": "unavailable"}
    else:
        report_values = {
            "FETCHED_AT": html.escape(attestation["fetched_at"]),
            "MEASUREMENT": html.escape(attestation["measurement"]),
            "REPORT_META": html.escape(attestation["meta"]),
        }
    verdict = ""
    if report["state"] == "ok":
        keep = {"tenant", "machine"}
        verdict = access_verdict(report["text"])
        report_values["REPORT_AT"] = html.escape(report["at"])
        report_values["REPORT_TEXT"] = html.escape(report["text"])
        report_values["ACCESS_CAUSE"] = ""
    elif report["state"] == "bad":
        keep = {"tenant", "noaccess"}
        report_values["REPORT_AT"] = ""
        report_values["REPORT_TEXT"] = ""
        report_values["ACCESS_CAUSE"] = ("The report file on this machine is not "
                                        "in the shape the reporter writes. Run it again.")
    else:
        keep = {"tenant", "noaccess"}
        report_values["REPORT_AT"] = ""
        report_values["REPORT_TEXT"] = ""
        report_values["ACCESS_CAUSE"] = ("The machine has not written its access "
                                        "report yet. <a href=\"/verify\">Try again</a> in a minute.")
    if verdict == "FAIL":
        state, line = "fail", "FAIL"
        sentence, action = VERIFY_FAIL_SENTENCE, VERIFY_FAIL_ACTION
    elif verdict:
        state, line = "pass", "PASS"
        sentence, action = VERIFY_PASS_SENTENCE, VERIFY_PASS_ACTION
        # The deck's sign-in sentence is the release page's own bytes, kept
        # only in this state: FAIL says "Do not sign in".
        keep.add("pass")
    else:
        state, line = "unavailable", "Report unavailable."
        sentence = "The CPU has not produced a report yet. Try again in a minute."
        action = VERIFY_RETRY_ACTION
    report_values.update({"REPORT_STATE": state, "REPORT_LINE": line,
                          "REPORT_SENTENCE": html.escape(sentence),
                          "REPORT_ACTION": action, "REPORT_CAUSE": "",
                          "TITLE": html.escape("Verify \u2014 Odile"),
                          "ROBOTS": "noindex"})
    body = VERIFY_BLOCK_RE.sub(
        lambda match: match.group(2) if match.group(1) in keep else "", template)
    for name, value in report_values.items():
        body = body.replace("{{%s}}" % name, value)
    leftover = re.search(r"\{\{[A-Z_]+\}\}", body)
    if leftover:
        raise SystemExit("error: the verify page left %s unfilled" % leftover.group(0))
    return body


# ---------------------------------------------------------------------- server

def gateway_request(host: str, port: int, method: str, path: str, *,
                    headers: dict[str, str] | None = None,
                    body: bytes = b"") -> tuple[int, list[tuple[str, str]], bytes]:
    """One loopback request to the tenant gateway (ODL-1019).

    Returns ``(status, headers, body)``; ``(0, [], b"")`` when nothing answers
    on the port, so a page never fails because the gateway is down. The caller
    sends the browser's own ``Host``/``X-Forwarded-Proto``, which is what makes
    the gateway's ``__Host-`` cookie names the ones it will read next; and it
    reads every ``Set-Cookie`` header, because the sign-in sets four.
    """
    if not port:
        return 0, [], b""
    head = {"Accept": "application/json", "Connection": "close",
            "Content-Length": str(len(body))}
    head.update(headers or {})
    try:
        connection = http.client.HTTPConnection(
            host or DEFAULT_WEBAPP_HOST, port, timeout=GATEWAY_TIMEOUT)
        try:
            connection.request(method, path, body=body, headers=head)
            response = connection.getresponse()
            return response.status, response.getheaders(), response.read()
        finally:
            connection.close()
    except (OSError, http.client.HTTPException) as exc:
        print("first-visit: the gateway did not answer %s %s: %s"
              % (method, path, exc), flush=True)
        return 0, [], b""


class FirstVisit:
    """The configuration one server instance serves from."""

    def __init__(self, state: Path, env: Path, page: Path, recovery: Path,
                 reload_command: list[str] | None, bind: str, port: int,
                 caddy_stores: Sequence[Path] = (),
                 verify_page: Path = Path(DEFAULT_VERIFY_PAGE),
                 report: Path = Path(DEFAULT_REPORT),
                 attest: Path = Path(DEFAULT_ATTEST),
                 report_command: list[str] | None = None,
                 icons: Path = Path(DEFAULT_ICONS),
                 css: Path = Path(DEFAULT_CSS),
                 script: Path = Path(DEFAULT_SCRIPT),
                 push_command: list[str] | None = None,
                 restore_command: list[str] | None = None,
                 webapp_host: str = DEFAULT_WEBAPP_HOST,
                 webapp_port: int = DEFAULT_WEBAPP_PORT,
                 key_file: Path = Path(DEFAULT_KEY_FILE),
                 backup: Path = Path(DEFAULT_BACKUP),
                 repo_file: Path = Path(DEFAULT_REPO_FILE),
                 backup_key: Path = Path(DEFAULT_BACKUP_KEY),
                 known_hosts: Path = Path(DEFAULT_BACKUP_KNOWN_HOSTS)):
        self.state = state
        self.env = env
        self.page = page
        # `recovery` is the **legacy** file: a reader for the one-time
        # migration, deleted once the rekey proves. The key file is the
        # machine's own store (v3.13).
        self.recovery = recovery
        self.key_file = key_file
        # The installer writes it beside repo-key at the end of the install;
        # deriving it from the key file keeps a simulation's scratch root and
        # the tenant's /etc/odile in agreement without another flag.
        self.provisioned_file = self.key_file.with_name(PROVISIONED_NAME)
        self.backup = backup
        # The backup program's own paths: defaults are the tenant's /etc/odile
        # files, and the simulation passes its scratch root's copies.
        self.repo_file = repo_file
        self.backup_key = backup_key
        self.known_hosts = known_hosts
        self.reload_command = reload_command
        self.bind = bind
        self.port = port
        self.caddy_stores = tuple(caddy_stores)
        self.verify_page = verify_page
        self.report = report
        self.attest = attest
        self.report_command = report_command or []
        self.icons = icons
        self.css = css
        self.script = script
        self.push_command = push_command or []
        self.restore_command = restore_command or []
        self.webapp_host = webapp_host or DEFAULT_WEBAPP_HOST
        self.webapp_port = int(webapp_port or 0)

    # -- the gateway's own session (ODL-1019) ----------------------------

    def gateway(self) -> bool:
        """True when this service may ask the tenant gateway for a session."""
        return bool(self.webapp_port)

    @staticmethod
    def gateway_headers(host: str, secure: bool) -> dict[str, str]:
        """The browser's own origin shape, so the gateway names its cookies the
        way it will read them on the next request (``__Host-`` over HTTPS)."""
        headers = {"X-Forwarded-Proto": "https" if secure else "http"}
        if host:
            headers["Host"] = host
        return headers

    def gateway_login(self, username: str, password: str, host: str, secure: bool,
                      wait: float = 0.0) -> list[str]:
        """The gateway's ``Set-Cookie`` values for a verified password.

        Called only after this page has verified the password against the
        ``.env``, so a wrong password never reaches the vendor's own throttled
        route. Every header is kept verbatim: the sign-in sets four cookies and
        the browser must receive each one's name, path and flags as the
        gateway wrote them. ``[]`` when the gateway is off or refuses.

        ``wait`` covers a gateway this POST has just restarted (the classic
        setup): the unit's ``Type=simple`` returns at exec, before uvicorn
        binds, so an unreachable port is retried for that many seconds. A
        refusal (401/429/…) is final and never retried.
        """
        if not self.gateway():
            return []
        body = json.dumps({"provider": GATEWAY_PROVIDER, "username": username,
                           "password": password, "next": "/"}).encode("utf-8")
        headers = dict(self.gateway_headers(host, secure))
        headers["Content-Type"] = "application/json"
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            status, reply_headers, reply = gateway_request(
                self.webapp_host, self.webapp_port, "POST", "/auth/password-login",
                headers=headers, body=body)
            if status or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        cookies = [value for name, value in reply_headers
                   if name.lower() == "set-cookie" and value]
        if status != 200 or not cookies:
            print("first-visit: the gateway session was not relayed "
                  "(%d, %d cookie(s)): %s"
                  % (status, len(cookies),
                     reply[:120].decode("utf-8", "replace").strip()), flush=True)
            return []
        print("first-visit: the gateway session relayed (%d cookies)" % len(cookies),
              flush=True)
        return cookies

    def gateway_signed_in(self, cookie: str, host: str, secure: bool) -> bool:
        """Whether a forwarded cookie is a live session on this machine.

        The gateway's ``/api/sessions`` is the oracle: 200 means a verified
        session, 401 means none (a sign-out, a rotated secret, another
        machine's cookie). Any other answer — including a gateway that is not
        up — is "not signed in", so the page renders its form instead of
        guessing.
        """
        if not self.gateway() or not cookie.strip():
            return False
        headers = dict(self.gateway_headers(host, secure))
        headers["Cookie"] = cookie.strip()
        status, _, _ = gateway_request(self.webapp_host, self.webapp_port, "GET",
                                       "/api/sessions", headers=headers)
        return status == 200

    # -- helpers ---------------------------------------------------------

    def template(self) -> str:
        return page_text(self.page)

    def username(self) -> str:
        try:
            values = env_values(self.env.read_text(encoding="utf-8"))
        except OSError:
            return DEFAULT_USERNAME
        return values.get(USERNAME_KEY) or DEFAULT_USERNAME

    def reload(self) -> None:
        """Restart the gateway so it reads the new hash; no secret in argv."""
        if not self.reload_command:
            return
        try:
            result = subprocess.run(
                self.reload_command, capture_output=True, text=True, timeout=120,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                     "LANG": "C.UTF-8"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("the agent did not restart: %s" % exc)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise RuntimeError("the agent did not restart (%d): %s"
                               % (result.returncode, detail[-1] if detail else "no output"))
        print("first-visit: agent restarted", flush=True)

    def push(self) -> None:
        """Ask for the recovery hash to be pushed; the timer is the fallback.

        Best effort by design: a replace must not fail because HQ is down. The
        five-minute unit retries until the account acknowledges (ODL-926).
        """
        if not self.push_command:
            return
        try:
            result = subprocess.run(
                self.push_command, capture_output=True, text=True, timeout=60,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                     "LANG": "C.UTF-8"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            print("first-visit: recovery push not started: %s" % exc, flush=True)
            return
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()
            print("first-visit: recovery push not started (%d): %s"
                  % (result.returncode, detail[-1] if detail else "no output"),
                  flush=True)
            return
        print("first-visit: recovery push requested", flush=True)

    # -- the key's moments (v3.13) ---------------------------------------

    def derive(self, code: str) -> str:
        """`P` from the one derivation module, imported lazily."""
        module = _sibling("recovery_key")
        return module.derive_repo_password(code)

    def write_pending(self, code: str) -> str:
        """Persist `P` as the key file's `pending` **before** anything proves it.

        A fresh machine keeps the install-time key as `current`; a rebuild has
        no key file at all, so `P` is written as both (the file must exist
        before `rekey` runs, and `current` is never read until it promotes).
        """
        repo_key = _sibling("repo_key")
        keys = self.derive(code)
        current: str | None = None
        if self.key_file.exists():
            current = repo_key.read(self.key_file).current
        if current is None:
            repo_key.write(self.key_file, keys, pending=keys)
        else:
            repo_key.write(self.key_file, current, pending=keys)
        return keys

    def rekey(self, code: str) -> tuple[int, str]:
        """Persist, prove, promote — and delete the legacy file on success.

        Returns `(restic's exit code, detail)`: 0 is done, 12 is "no key opens
        the repository" (a wrong code), anything else is a failed proof. The
        order is ADR-backup §7.2's: `write_pending` puts `P` in the key file,
        `backup.py rekey` moves the repository to it with `restic key passwd`,
        proves it with `snapshots`, promotes and deletes the legacy file. The
        page shows no code until this returns 0.
        """
        try:
            self.write_pending(code)
        except (OSError, ValueError) as exc:
            return 1, "the key file was not written: %s" % exc
        handle = tempfile.NamedTemporaryFile(
            "w", prefix="odile-code-", suffix=".txt", delete=False, encoding="utf-8")
        try:
            with handle:
                handle.write(code + "\n")
            run_env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                       "LANG": "C.UTF-8"}
            # The test harness isolates restic's cache under its temp root the
            # same way the tenant unit isolates it with ReadWritePaths.
            if os.environ.get("RESTIC_CACHE_DIR"):
                run_env["RESTIC_CACHE_DIR"] = os.environ["RESTIC_CACHE_DIR"]
            done = subprocess.run(
                [str(self.backup), "rekey", "--repo-file", str(self.repo_file),
                 "--key-file", str(self.key_file),
                 "--key", str(self.backup_key),
                 "--known-hosts", str(self.known_hosts),
                 "--recovery", str(self.recovery), "--code-file", handle.name],
                capture_output=True, text=True, timeout=600,
                env=run_env,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return 1, "the rekey did not run: %s" % exc
        finally:
            try:
                os.unlink(handle.name)
            except OSError:
                pass
        detail = (done.stderr or done.stdout).strip().splitlines()
        return done.returncode, detail[-1] if detail else "rekey exited %d" % done.returncode

    def migration_needed(self, code: str) -> bool:
        """Whether the reset must attempt the one-time migration rekey.

        ADR §7.2's Reset row: "none on a v3.13 machine". A machine whose key
        file already carries the derived `P` and has no legacy file left is
        migrated, so the reset never calls restic (and never depends on the
        storage box). Anything else — a legacy file still present, an
        install-time key, a crashed attempt's `pending` — attempts the rekey.
        An unreadable derivation or key file also attempts it, so a broken
        state is never silently treated as migrated.
        """
        try:
            derived = self.derive(code)
            repo_key = _sibling("repo_key")
            keys = repo_key.read(self.key_file)
        except (ImportError, OSError, ValueError):
            return True
        return not (keys.current == derived and not self.recovery.exists())

    def rekey_best_effort(self, code: str) -> tuple[int, str]:
        """Attempt the reset's migration rekey and undo it when it fails.

        ADR §7.2 makes the reset's rekey **best-effort**: the sign-in is
        written whether or not the repository rekey proves. On a non-zero exit
        the key file is restored byte-for-byte (absent stays absent, a crashed
        attempt's `current`/`pending` stay exactly as they were), so
        `repo_key.choose` keeps the legacy file as the machine's key and the
        nightly run is never pointed at a key restic did not prove. The legacy
        file is untouched on failure; the success path is `rekey`'s own
        promote-and-delete.
        """
        try:
            before: bytes | None = self.key_file.read_bytes()
        except OSError:
            before = None
        rc, detail = self.rekey(code)
        if rc == 0:
            return rc, detail
        try:
            if before is None:
                self.key_file.unlink(missing_ok=True)
            else:
                write_atomic(self.key_file, before, 0o600)
        except OSError as exc:
            print("first-visit: the failed rekey's key file was not put back: %s"
                  % exc, file=sys.stderr, flush=True)
        return rc, detail

    # -- responses -------------------------------------------------------

    def provisioned(self) -> bool:
        """True once the installer has written its completion marker.

        A fresh tenant answers `/verify` 200 as soon as Caddy has a
        certificate, which can be 47 s or more before the installer writes
        `/etc/odile/repo-key` and initialises the backup repository (measured
        2026-12-31 on `fleet-rowan-45`). While this marker is absent the page
        must not attempt a re-key: it serves a retryable still-finishing page.
        """
        return self.provisioned_file.is_file()

    def still_finishing(self) -> bool:
        """True in the fresh-tenant install window, before any key exists.

        The installer writes `/etc/odile/backup-repo.txt` (from the seed) before
        Caddy has a certificate, then `ensure_repo_key` and `ensure_backup_repo`
        after `wait_for_acme`, and `/etc/odile/provisioned.json` last. So a
        reachable fresh tenant can have the repo file configured and no key
        file yet (measured 2026-12-31 on `fleet-rowan-45`: `/verify` 200 at
        04:27:31Z, the POST 500 at 04:27:57Z, key and init 47 s later). A
        fixture with no repo file (a backup stub) is not this window, and a
        present key file means the re-key path has what it needs; the
        completion marker covers a rebuild that skips the key write.
        """
        return (not self.provisioned() and not self.key_file.exists()
                and self.repo_file.is_file())

    def still_finishing_page(self) -> tuple[int, str]:
        """503 with one retry control while the installer has not finished.

        A standalone page, not a state of the reviewed template: the template
        is pinned in the signed installer and has no still-finishing state,
        and this is the one response a visitor can meet before the machine is
        ready. It links only the component sheet and the retry route.
        """
        body = (
            "<!doctype html>\n"
            '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "<title>Your machine is still finishing setup \u2014 Odile</title>\n"
            '<meta name="robots" content="noindex">\n'
            '<meta name="color-scheme" content="light">\n'
            "<link rel='stylesheet' href='/odile.css'>\n"
            "</head>\n<body>\n"
            '<a class="skip" href="#main">Skip to content</a>\n'
            '<main id="main" class="main report">\n'
            '<div class="stack">\n'
            '<header class="top"><span class="brand">Odile</span></header>\n'
            "<h1>Your machine is still finishing setup.</h1>\n"
            '<p class="lede">The installer has not finished yet. '
            "Try again in a minute.</p>\n"
            '<div class="act"><a class="primary" href="/first-visit">'
            "Try again</a></div>\n"
            "</div>\n</main>\n</body>\n</html>\n"
        )
        return 503, body

    def done(self, keep: str, title: str, code: str, username: str,
             heading: str = "") -> tuple[int, str]:
        """The one page that shows the code — and nothing else (v3.13).

        ``title`` and ``heading`` name the action the visitor just completed:
        the seeded login signed in, the classic setup set the sign-in, a code
        was replaced.
        """
        body = render(self.template(), keep, title=title, recovery=code,
                      username=username, heading=heading)
        return 200, body

    def signed_in(self) -> tuple[int, str]:
        """The page's ``signed-in`` state (ODL-926); the POST no longer serves it.

        A later sign-in has nothing left to show — the code was issued on an
        earlier visit — so the POST answers 303 to ``/`` with the gateway's
        session instead (ODL-1019). The state stays in the reviewed page and
        here for a caller that has something to say after a sign-in.
        """
        body = render(self.template(), "signed-in",
                      title="You are signed in — Odile", username=self.username())
        return 200, body

    def reset_done(self) -> tuple[int, str]:
        """After a reset: the sign-in is new, the code is unchanged, no file."""
        body = render(self.template(), "reset-done",
                      title="Your sign-in is reset — Odile",
                      username=self.username())
        return 200, body

    def replace_form(self, error: FieldError | None = None,
                     notice: str = "") -> tuple[int, str]:
        """The replace form: it asks for this machine's current sign-in."""
        body = render(self.template(), "replace",
                      title="Replace your recovery code — Odile", error=error,
                      notice=notice, username=self.username())
        return 200, body

    def refused(self, code: int, state: dict) -> tuple[int, str]:
        """The closed-link page, chosen by what the state actually holds.

        A set sign-in is the "already set" answer. When no recovery code has
        been issued yet (the seeded state before its first sign-in) the reset
        route answers 409, so the block's one action is the tokenless page that
        signs in. A machine with no sign-in at all (a classic install) points
        at the same tokenless page, which is its setup form.
        """
        if not signin_is_set(state):
            keep = "refused-unknown"
        elif state.get("recovery_hash"):
            keep = "refused"
        else:
            keep = "refused-set"
        body = render(self.template(), keep, title="This link is closed — Odile")
        return code, body

    def form(self, error: FieldError | None = None,
             notice: str = "") -> tuple[int, str]:
        """The classic setup page: no seed, so the visit chooses the sign-in."""
        body = render(self.template(), "form", title="Choose your sign-in — Odile",
                      error=error, notice=notice, username=self.username())
        return 200, body

    def signin_form(self, error: FieldError | None = None,
                    notice: str = "") -> tuple[int, str]:
        """The B-once login: one password field, no token, no repeat."""
        body = render(self.template(), "signin", title="Sign in — Odile",
                      error=error, notice=notice, username=self.username())
        return 200, body

    # -- the rebuild's restore (ODL-937) ---------------------------------

    def start_restore(self) -> bool:
        """Start the restore unit; True when the command accepted the job.

        The command is ``systemctl start --no-block odile-restore.service``, so
        a True answer means systemd took the job, not that the restore
        finished: the status page polls the state the unit writes.
        """
        if not self.restore_command:
            return False
        try:
            result = subprocess.run(
                self.restore_command, capture_output=True, text=True, timeout=60,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                     "LANG": "C.UTF-8"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            print("first-visit: the restore did not start: %s" % exc,
                  file=sys.stderr, flush=True)
            return False
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()
            # The command *is* the restore when it runs synchronously (a stub,
            # or `--restore-command` naming this program). Its exit code is the
            # restore's outcome and is already in the state; only a command
            # that could not run at all fails the POST.
            print("first-visit: the restore command exited %d: %s"
                  % (result.returncode, detail[-1] if detail else "no output"),
                  flush=True)
        print("first-visit: the restore was started", flush=True)
        return True

    def restore_form(self, error: FieldError | None = None,
                     notice: str = "") -> tuple[int, str]:
        """The rebuild form: one code field, no file paste, no token (v3.13)."""
        body = render(self.template(), "restore", title="Your machine is back — Odile",
                      error=error, notice=notice)
        return 200, body

    def restoring_page(self) -> tuple[int, str]:
        """The status page while the unit runs; its own meta refresh polls."""
        body = render(self.template(), "restoring", title="Restoring your data — Odile",
                      refresh=RESTORE_REFRESH_META)
        return 200, body

    def restored_page(self, block: dict) -> tuple[int, str]:
        """The snapshot that came back, before any sign-in is offered.

        The id is the first 12 hex characters — the same substring the account
        page shows — so the owner's check is one string against another.
        """
        body = render(self.template(), "restored", title="Your data is back — Odile",
                      snapshot_id=str(block.get("snapshot_id") or "")[:12],
                      snapshot_time=str(block.get("snapshot_time") or ""))
        return 200, body

    def reset_form(self, error: FieldError | None = None, code: str = "",
                   notice: str = "") -> tuple[int, str]:
        body = render(self.template(), "reset", title="Reset your sign-in — Odile",
                      error=error, notice=notice, username=self.username(), code=code)
        return 200, body

    def icon(self, path: str) -> tuple[int, str, bytes] | None:
        """One website-icon response: (status, content type, body).

        ``None`` when ``path`` is not one of the five routes, so the caller
        keeps its 404. A missing or unreadable file is a 404 too: the page's
        icon must never be the reason a request 500s. The body is the installed
        file's own bytes — the ones the signed installer pinned.
        """
        route = ICON_ROUTES.get(path)
        if route is None:
            return None
        name, ctype = route
        try:
            data = (self.icons / name).read_bytes()
        except OSError:
            return 404, "text/plain; charset=utf-8", b"not found\n"
        return 200, ctype, data

    def stylesheet(self) -> tuple[int, str, bytes]:
        """The component sheet's bytes, or a 404 that must not be cached.

        The body is the installed file — the bytes the signed installer pinned
        — read per request like the page, so a re-install is served without a
        restart. A missing file is a 404, never a 500: the sheet must not be
        the reason a page fails to load its icons or its form.
        """
        try:
            data = self.css.read_bytes()
        except OSError:
            return 404, "text/plain; charset=utf-8", b"not found\n"
        return 200, "text/css", data

    def reveal_script(self) -> tuple[int, str, bytes]:
        """The reveal script's bytes, or a 404 that must not be cached.

        The body is the installed file — the bytes the signed installer pinned
        — read per request like the sheet, so a re-install is served without a
        restart. A missing file is a 404, never a 500: the page still renders
        and its form still submits without the script.
        """
        try:
            data = self.script.read_bytes()
        except OSError:
            return 404, "text/plain; charset=utf-8", b"not found\n"
        return 200, "text/javascript; charset=utf-8", data

    # -- /verify (ODL-473) -----------------------------------------------

    def verify(self) -> tuple[int, str]:
        """The machine's own access report, rendered on the tenant's page.

        A missing report file is a page state, not an error: the boot oneshot
        may still be running, and the page says so and offers a retry. The
        template is read per request so a re-installed page is served without a
        restart; a missing template is a 500, never a half page.
        """
        try:
            template = page_text(self.verify_page)
        except SystemExit:
            return 500, "The verify page is not installed on this machine.\n"
        return 200, render_verify_page(template, access_report(self.report),
                                       attestation_report(self.attest))

    def refresh_report(self) -> None:
        """Ask the boot oneshot to rewrite the report after the sign-in is set.

        The sign-in line would otherwise name the placeholder .env forever.
        Best effort: a machine whose systemd says no keeps its old report and
        the next boot rewrites it; the POST has already succeeded and must not
        be failed by a background refresh.
        """
        if not self.report_command:
            return
        try:
            done = subprocess.run(
                self.report_command, capture_output=True, text=True, timeout=30,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                     "LANG": "C.UTF-8"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            print("first-visit: the access report did not refresh: %s" % exc,
                  file=sys.stderr, flush=True)
            return
        if done.returncode != 0:
            detail = (done.stderr or done.stdout).strip().splitlines()
            print("first-visit: the access report did not refresh (%d): %s"
                  % (done.returncode, detail[-1] if detail else "no output"),
                  file=sys.stderr, flush=True)
            return
        print("first-visit: the access report refresh requested", flush=True)


def check_token(state: dict, token: str) -> str:
    """'ok', 'used' or 'unknown' — never the reason a token looks wrong."""
    if not token or not TOKEN_RE.match(token):
        return "unknown"
    if not secrets.compare_digest(hash_token(token), state.get("token_sha256", "")):
        return "unknown"
    return "used" if state.get("used_at") else "ok"


def allow(ip: str, *, window: int = RATE_WINDOW, limit: int = RATE_LIMIT,
          bucket: str = "") -> bool:
    """One in-memory bucket per client and route; the IP is hashed and never written."""
    now = time.time()
    key = hashlib.sha256((bucket + "\x00" + ip).encode("utf-8", "replace")).hexdigest()[:16]
    with _lock:
        recent = [stamp for stamp in _hits.get(key, []) if now - stamp < window]
        if len(recent) >= limit:
            _hits[key] = recent
            return False
        recent.append(now)
        _hits[key] = recent
        if len(_hits) > 512:
            for stale in [name for name, stamps in _hits.items()
                          if not stamps or now - stamps[-1] > window]:
                _hits.pop(stale, None)
    return True


def build_handler(service: FirstVisit):
    class Handler(BaseHTTPRequestHandler):
        server_version = "odile-first-visit"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 20

        def log_message(self, format, *args):
            pass  # one journal line per state change; no access log

        def send_response(self, code, message=None):
            self.log_request(code)
            self.send_response_only(code, message)
            self.send_header("Date", self.date_time_string())

        def _send(self, code: int, body: str, head: bool = False,
                  ctype: str = "text/html; charset=utf-8", close: bool = False,
                  filename: str = "", cookies: Sequence[str] = (),
                  extra_headers: Sequence[tuple[str, str]] = ()) -> None:
            self._send_bytes(code, body.encode("utf-8"), head, ctype,
                             close=close, filename=filename, cookies=cookies,
                             extra_headers=extra_headers)

        def _send_bytes(self, code: int, data: bytes, head: bool = False,
                        ctype: str = "text/html; charset=utf-8", close: bool = False,
                        filename: str = "", cache: str = "no-store",
                        cookies: Sequence[str] = (),
                        extra_headers: Sequence[tuple[str, str]] = ()) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            # The gateway's own Set-Cookie values, verbatim and in order
            # (ODL-1019): the browser must store every name, path and flag the
            # gateway wrote, or the session it just granted is not the one the
            # next request presents.
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
            for name, value in extra_headers:
                self.send_header(name, value)
            if filename:
                self.send_header("Content-Disposition",
                                 'attachment; filename="%s"' % filename)
            if close:
                # An unread request body would become the next request line
                # (RFC 9112 §9.3); a refusal that cannot drain it ends the
                # connection instead of corrupting the next one.
                self.send_header("Connection", "close")
                self.close_connection = True
            self.send_header("Cache-Control", cache)
            if cache == "no-store":
                self.send_header("Pragma", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Permissions-Policy",
                "camera=(), microphone=(), geolocation=(), interest-cohort=()",
            )
            self.send_header(
                "Content-Security-Policy",
                csp_for(data),
            )
            self.end_headers()
            if not head:
                self.wfile.write(data)

        def do_HEAD(self):
            self._get_path(head=True)

        def do_GET(self):
            self._get_path(head=False)

        def _redirect(self, location: str, cookies: Sequence[str] = (),
                      code: int = 303) -> None:
            """A 303 after a POST, so a reload re-reads the status page.

            ``code=302`` is ``GET /login``: the vendor page's own shape (a GET
            redirect), not a POST's.
            """
            self.send_response(code)
            self.send_header("Location", location)
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()

        # -- GET ---------------------------------------------------------

        def _load_state(self) -> dict | None:
            """The state, or a 500 when it is missing or malformed.

            ``load_state`` raises ``SystemExit`` for the CLI's sake; in a
            request handler that would end the thread with no answer at all.
            """
            try:
                return load_state(service.state)
            except SystemExit as exc:
                print("first-visit: %s" % exc, file=sys.stderr, flush=True)
                self._send(500, "The sign-in page is not configured on this machine.\n",
                           ctype="text/plain; charset=utf-8")
                return None

        def _host(self) -> str:
            return request_host(self.headers.get("Host", ""))

        def _secure(self) -> bool:
            """Only the protocol Caddy says it terminated counts, never a guess."""
            proto = self.headers.get("X-Forwarded-Proto", "")
            return proto.split(",")[0].strip().lower() == "https"

        def _get_path(self, head: bool) -> None:
            url = urlparse(self.path)
            path = url.path
            query = parse_qs(url.query, keep_blank_values=True)
            if path == "/health":
                return self._send(200, "ok\n", head, "text/plain; charset=utf-8")
            # The website icon (ODL-505): five exact paths, the reviewed set.
            # The bytes are immutable under their names, so a 200 may be
            # cached for a year; a 404 is not, or a half-written install would
            # be remembered as a missing icon.
            icon = service.icon(path)
            if icon is not None:
                code, ctype, data = icon
                return self._send_bytes(code, data, head, ctype,
                                        cache=ICON_CACHE if code == 200 else "no-store")
            # The one component sheet (ODL-1049): one exact path, the same
            # immutable cache as the icons and a no-store 404 beside it.
            if path == "/odile.css":
                code, ctype, data = service.stylesheet()
                return self._send_bytes(code, data, head, ctype,
                                        cache=ICON_CACHE if code == 200 else "no-store")
            # The password-reveal script (ODL-1115): one exact path, the same
            # immutable cache as the sheet and a no-store 404 beside it.
            if path == "/reveal.js":
                code, ctype, data = service.reveal_script()
                return self._send_bytes(code, data, head, ctype,
                                        cache=ICON_CACHE if code == 200 else "no-store")
            if path in ("/login", "/login/"):
                # The vendor's own page (Hermes v0.23.0, no template seam) asks
                # for a "tenant" and is the second sign-in D4-A removed. Caddy
                # routes this one path to the page that is the sign-in, so the
                # invited flow never renders it (ODL-1019).
                return self._redirect("/first-visit", code=302)
            if path in ("/first-visit/recovery", "/first-visit/recovery/"):
                # The file and its routes retired with v3.13 (ADR-backup
                # §8.1). A kept bookmark or an older kit's link lands here and
                # gets the page's own sign-in at the retired status: paper, the
                # one field, the code link, and the sentence as #notice.
                _, body = service.signin_form(
                    notice="The recovery file is retired; use your recovery code.")
                return self._send(410, body, head)
            if path in ("/first-visit/restoring", "/first-visit/restoring/"):
                # The restore's own status page (ODL-937): a meta refresh every
                # five seconds, no JavaScript, and the id it restored before the
                # sign-in is offered.
                state = self._load_state()
                if state is None:
                    return
                if not is_rebuild(state):
                    return self._send(404, "not found\n", head, "text/plain; charset=utf-8")
                status = restore_status(state)
                if status == "restoring":
                    code, body = service.restoring_page()
                elif status == "waiting":
                    code, body = service.restore_form()
                elif status == "ok":
                    code, body = service.restored_page(restore_block(state))
                elif status == "wrong_password":
                    code, body = service.restore_form(FieldError(
                        RESTORE_WRONG_COPY, RESTORE_PASTE_FIELD, (RESTORE_PASTE_FIELD,)))
                else:
                    code, body = service.restore_form(
                        notice="The restore did not finish. Try again.")
                return self._send(code, body, head)
            if path in ("/first-visit/restore", "/first-visit/restore/"):
                state = self._load_state()
                if state is None:
                    return
                if not is_rebuild(state):
                    return self._send(404, "not found\n", head, "text/plain; charset=utf-8")
                if restore_status(state) == "ok":
                    return self._redirect("/first-visit")
                if restore_status(state) == "restoring":
                    # A reload or Back during the restore lands on the status
                    # page, never on a live paste box that would start the unit
                    # a second time.
                    code, body = service.restoring_page()
                    return self._send(code, body, head)
                code, body = service.restore_form()
                return self._send(code, body, head)
            if path in ("/first-visit", "/first-visit/"):
                # Before provisioned: the /verify page answers 200 once Caddy
                # has a certificate, which precedes the installer's key file
                # and backup repository (ODL-1123). Do not touch the state or
                # mint a code in that window; show the retry page.
                if service.still_finishing():
                    code, body = service.still_finishing_page()
                    return self._send(code, body, head,
                                      extra_headers=(("Retry-After", "15"),))
                # B-once (ODL-925): no first-visit link carries the setup
                # token, and no page accepts one. Any `?t=`, valid, unknown or
                # empty, is the stale A-era link: 410, the "already set"
                # answer, and it never renders a form or writes the .env. The
                # token's jobs are machine-side now (the seed exchange and the
                # rebuild seal).
                if "t" in query:
                    state = self._load_state()
                    if state is None:
                        return
                    code, body = service.refused(410, state)
                    return self._send(code, body, head)
                state = self._load_state()
                if state is None:
                    return
                if paste_needed(state):
                    # A rebuilt machine's home is empty: the code
                    # comes before the sign-in (ADR-004 §5.3). A reload while
                    # the unit runs serves the status page, not the paste.
                    if restore_status(state) == "restoring":
                        code, body = service.restoring_page()
                    else:
                        code, body = service.restore_form()
                elif signin_is_set(state):
                    # A signed-in browser goes straight in: the first visit is
                    # the only sign-in, so this page is not a second form for a
                    # session the browser already holds (ODL-1019).
                    if service.gateway_signed_in(self.headers.get("Cookie", ""),
                                                 self._host(), self._secure()):
                        return self._redirect("/")
                    code, body = service.signin_form()
                else:
                    code, body = service.form()
                return self._send(code, body, head)
            if path in ("/first-visit/reset", "/first-visit/reset/"):
                state = self._load_state()
                if state is None:
                    return
                if not state.get("recovery_hash"):
                    code, body = service.refused(409, state)
                    return self._send(code, body, head)
                code, body = service.reset_form()
                return self._send(code, body, head)
            if path in ("/first-visit/replace", "/first-visit/replace/"):
                state = self._load_state()
                if state is None:
                    return
                if not state.get("recovery_hash"):
                    # There is no code to replace yet: the one action is the
                    # sign-in page that mints the first one.
                    code, body = service.refused(409, state)
                    return self._send(code, body, head)
                code, body = service.replace_form()
                return self._send(code, body, head)
            return self._send(404, "not found\n", head, "text/plain; charset=utf-8")

        # -- POST --------------------------------------------------------

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if path not in ("/first-visit", "/first-visit/reset",
                            "/first-visit/replace", "/first-visit/restore"):
                # Drain a small body so the next request on this connection
                # starts where it should; a large one is not worth reading.
                if 0 < length <= MAX_BODY:
                    self.rfile.read(length)
                return self._send(405, "method not allowed\n",
                                  ctype="text/plain; charset=utf-8", close=length > MAX_BODY)
            limit = RESTORE_MAX_PASTE * 3 if path == "/first-visit/restore" else MAX_BODY
            if length <= 0 or length > limit:
                return self._send(413, "That request was too large.\n",
                                  ctype="text/plain; charset=utf-8", close=True)
            raw = self.rfile.read(length).decode("utf-8", "replace")
            fields = parse_qs(raw, keep_blank_values=True)
            if path == "/first-visit" and service.still_finishing():
                # The body is already drained, so the next request on this
                # connection starts cleanly (RFC 9112 §9.3). Nothing is
                # written, and the re-key is not attempted.
                code, body = service.still_finishing_page()
                return self._send(code, body,
                                  extra_headers=(("Retry-After", "15"),))
            if not allow(self.client_address[0]):
                return self._too_many(path)
            if path == "/first-visit":
                return self._set_signin(fields)
            if path == "/first-visit/restore":
                return self._restore_code(fields)
            if path == "/first-visit/replace":
                return self._replace_code(fields)
            return self._reset_signin(fields)

        def _too_many(self, path: str) -> None:
            """The rate limit as a page, not a bare string.

            The visitor is re-shown the state they were on (a login or the
            classic setup, a reset or the recovery page) with one form-level
            ``role="alert"`` line above the button, rather than the text/plain
            white page this route used to answer.
            """
            notice = "Too many attempts. Try again in ten minutes."
            if path == "/first-visit":
                state = self._load_state()
                if state is None:
                    return
                if paste_needed(state):
                    code, body = service.restore_form(notice=notice)
                elif signin_is_set(state):
                    code, body = service.signin_form(notice=notice)
                else:
                    code, body = service.form(notice=notice)
            elif path == "/first-visit/restore":
                code, body = service.restore_form(notice=notice)
            elif path == "/first-visit/replace":
                code, body = service.replace_form(notice=notice)
            else:
                code, body = service.reset_form(notice=notice)
            return self._send(429, body)

        def _set_signin(self, fields: dict[str, list[str]]) -> None:
            """Sign in (seeded) or set the sign-in (classic); show the code once.

            Seeded: ``signin_set_at`` is already set because the .env holds
            the registration password's verifier, so this POST *verifies* with
            ``verify_password`` and writes no hash. A wrong password re-renders
            the one-field form and counts against the POST rate limit.
            Classic (no seed): nothing wrote a usable sign-in, so the visit
            chooses one and the hash is written, as the A-era page did.
            Both end in one state write that records ``first_login_at`` and
            ``signin_set_at`` beside the recovery code.
            """
            password = (fields.get("password") or [""])[0]
            repeat = (fields.get("password2") or [""])[0]
            cookies: list[str] = []
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                login = signin_is_set(state)
                if login:
                    stored = stored_hash(service.env)
                    if not stored or not verify_password(password, stored):
                        code, body = service.signin_form(FieldError(
                            "That password does not match this machine's sign-in.",
                            "password", ("password",)))
                        return self._send(code, body)
                    username = service.username()
                    # The password is verified here; the gateway is asked for
                    # its own session with the same password (ODL-1019). A
                    # gateway that is down sets no cookie and the visit still
                    # gets its page — /login then lands back on this form.
                    cookies = service.gateway_login(
                        username, password, self._host(), self._secure())
                else:
                    problem = password_error(password, repeat)
                    if problem is not None:
                        code, body = service.form(problem)
                        return self._send(code, body)

                    password_hash = hash_password(password)
                    try:
                        username = write_env_hash(service.env, password_hash)
                        service.reload()
                    except (SystemExit, RuntimeError) as exc:
                        print("first-visit: refused: %s" % exc, file=sys.stderr, flush=True)
                        # The page, with the notice, not a bare string: the
                        # visitor can retry the same form (brand round).
                        notice = "The sign-in was not set. Try again."
                        page = (service.signin_form(notice=notice) if login
                                else service.form(notice=notice))
                        return self._send(500, page[1])
                    # The gateway reads the hash at start, so it was restarted
                    # above; give its listener the second that restart needs
                    # (ODL-1019). The classic setup is one sign-in too.
                    cookies = service.gateway_login(
                        username, password, self._host(), self._secure(),
                        wait=GATEWAY_START_WAIT)

                at = utc_now()
                # The code is minted once, at the first sign-in (ODL-926), and
                # the repository is rekeyed to `P(C)` **before** the page shows
                # it (pending → prove → promote → commit → show, ADR-backup
                # §7.2). A crash after the promote re-shows the same code: the
                # `recovery_pending` flag plus the key file's sibling hold it
                # until the page is written, so a retry never mints a second.
                first = not state.get("recovery_hash")
                reissue = bool(state.get("recovery_pending"))
                code_value = pop_pending_code(service.key_file) if reissue else ""
                if not code_value and (first or reissue):
                    code_value = mint_code(state)
                    rc, detail = service.rekey(code_value)
                    if rc != 0:
                        # Do not commit `hash(C)`: the next attempt mints again
                        # and the rekey converges on whichever key is live.
                        print("first-visit: the rekey failed (%d): %s" % (rc, detail),
                              file=sys.stderr, flush=True)
                        notice = ("The backup was not keyed. Try again."
                                  if rc != 12 else
                                  "That recovery code does not open this backup.")
                        page = (service.signin_form(notice=notice) if login
                                else service.form(notice=notice))
                        return self._send(500, page[1])
                    remember_pending_code(service.key_file, code_value)
                    state["recovery_pending"] = True
                state["first_login_at"] = state.get("first_login_at") or at
                # `signin_set_at` is a fact about the .env (DECISION-first-visit-
                # state §1): the seeded deploy already made it true, and a
                # classic setup makes it true with the write above. Both keys
                # land in this one write.
                state["signin_set_at"] = state.get("signin_set_at") or at
                if not login:
                    state["used_at"] = at
                save_state(service.state, state)
                show = bool(code_value)
            print("first-visit: %s for %r"
                  % ("signed in" if login else "sign-in set", username), flush=True)
            # The report's sign-in line describes the .env the classic setup
            # just wrote; on the seeded path it already names the owner's hash.
            if not login:
                service.refresh_report()
            if not show:
                # Nothing left to show: the code was issued on an earlier
                # visit, and the session cookie in this response is the whole
                # answer (ODL-1019). A 303 makes the browser follow with GET /,
                # which now opens the workspace instead of the vendor's login.
                return self._redirect("/", cookies)
            # The code exists only in this response: no-store, and the state
            # keeps its scrypt hash, never the code. The push that mirrors it
            # at the account is requested now; the timer retries.
            service.push()
            # The h1 and the title name the action this visit completed. On the
            # seeded path the registration password was *verified* (a sign-in);
            # on the classic path the visit *chose* the sign-in.
            if login:
                title, heading = "You are signed in \u2014 Odile", "You are signed in."
            else:
                title, heading = "Your sign-in is set \u2014 Odile", "Your sign-in is set."
            status, body = service.done("done", title, code_value, username, heading)
            # The session travels with the page that shows the code, so the
            # page's one action — Open your workspace — is already signed in.
            self._send(status, body, cookies=cookies)
            # The page that shows the code is written; clear the pending flag.
            # A crash between the two re-shows the same code, never a second.
            with locked(service.state):
                state = self._load_state()
                if state is not None:
                    pop_pending_code(service.key_file)
                    state["recovery_pending"] = False
                    save_state(service.state, state)
            return

        def _restore_code(self, fields: dict[str, list[str]]) -> None:
            """Take the code typed on a rebuilt machine: refuse early, prove, start.

            v3.13: one field, the code grammar only. A pasted recovery file is
            refused by that grammar before anything is written or run (ADR
            §7.4), and the machine derives `P` itself, proves it with
            `backup.py rekey`, and only then starts the restore unit.
            """
            raw = (fields.get(RESTORE_PASTE_FIELD) or [""])[0]
            normalised = normalise_code(raw)
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                block = restore_block(state)
                if not is_rebuild(state):
                    return self._send(404, "not found\n",
                                      ctype="text/plain; charset=utf-8")
                if not CODE_RE.match(normalised):
                    # A pasted file lands here too: the name says code, the
                    # grammar refuses a document, and restic is never called.
                    print("first-visit: rebuild input refused (not a code)", flush=True)
                    status, body = service.restore_form(FieldError(
                        RESTORE_WRONG_COPY, RESTORE_PASTE_FIELD, (RESTORE_PASTE_FIELD,)))
                    return self._send(status, body)
            rc, detail = service.rekey(normalised)
            if rc != 0:
                print("first-visit: rebuild code refused (%d): %s" % (rc, detail),
                      flush=True)
                if rc == 12:
                    set_restore_status(service.state, status="wrong_password",
                                       restore_error="restic exit 12 reading the repository")
                else:
                    set_restore_status(service.state, status="failed",
                                       restore_error=detail)
                status, body = service.restore_form(FieldError(
                    RESTORE_WRONG_COPY, RESTORE_PASTE_FIELD, (RESTORE_PASTE_FIELD,)))
                return self._send(status, body)
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                block = restore_block(state)
                for key in ("snapshot_id", "snapshot_time", "restored_at"):
                    block[key] = ""
                block["status"] = "restoring"
                block["started_at"] = utc_now()
                block["restore_error"] = ""
                save_state(service.state, state)
            if not service.start_restore():
                set_restore_status(service.state, status="failed",
                                   restore_error="the restore service did not start")
                status, body = service.restore_form(
                    notice="The restore did not start. Try again.")
                return self._send(status, body)
            return self._redirect("/first-visit/restoring")

        def _reset_signin(self, fields: dict[str, list[str]]) -> None:
            """Reset the sign-in with the code; migrate a legacy repository first.

            The reset is one of the v3.13 migration's machine-side moments
            (ADR §8): the owner types the code, the machine derives `P`, rekeys
            from the legacy file's password, writes the key file and deletes
            the file. The rekey is **best-effort** (ADR §7.2's Reset row): the
            sign-in write never waits on it, a failure puts the key file back
            as it was and leaves the legacy file for the next reset, replace or
            rebuild, and a v3.13 machine (key file already `P`, no legacy file)
            never calls restic at all.
            """
            code_value = (fields.get("code") or [""])[0]
            password = (fields.get("password") or [""])[0]
            repeat = (fields.get("password2") or [""])[0]
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                stored = state.get("recovery_hash")
                if not isinstance(stored, str) or not stored.startswith("scrypt$"):
                    status, body = service.refused(409, state)
                    return self._send(status, body)
                if recovery_status(state, code_value) != "ok":
                    status, body = service.reset_form(
                        FieldError("That recovery code does not match.", "code", ("code",)),
                        code_value)
                    return self._send(status, body)
                problem = password_error(password, repeat)
                if problem is not None:
                    status, body = service.reset_form(problem, code_value)
                    return self._send(status, body)
            # The migration rides this moment, and ADR §7.2 makes it
            # **best-effort**: the sign-in write below never waits on it. A
            # failure is logged, the key file is put back as it was (so the
            # legacy file stays the machine's key), and the next reset, replace
            # or rebuild retries. A v3.13 machine skips it: `current` is
            # already `P` and there is no legacy file to migrate.
            code = normalise_code(code_value)
            if service.migration_needed(code):
                rc, detail = service.rekey_best_effort(code)
                if rc != 0:
                    print("first-visit: the reset's best-effort rekey failed "
                          "(%d): %s; the legacy key is kept and the next reset, "
                          "replace or rebuild retries it" % (rc, detail),
                          file=sys.stderr, flush=True)
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                password_hash = hash_password(password)
                try:
                    # The reset rotates the session secret in the same write as
                    # the hash (ADR-006 §5 defect 3): every other signed-in
                    # browser on this machine is refused on its next request.
                    username = write_env_hash(service.env, password_hash,
                                              rotate_secret=True)
                    service.reload()
                except (SystemExit, RuntimeError) as exc:
                    print("first-visit: refused: %s" % exc, file=sys.stderr, flush=True)
                    status, body = service.reset_form(
                        notice="The sign-in was not reset. Try again.")
                    return self._send(500, body)
                save_state(service.state, state)
            print("first-visit: sign-in reset with the recovery code; the code is "
                  "unchanged, the session secret rotated", flush=True)
            service.refresh_report()
            status, body = service.reset_done()
            return self._send(status, body)

        def _replace_code(self, fields: dict[str, list[str]]) -> None:
            """Mint a new code on request, rekey to it, show it once, push it.

            The signed-in action of the one-card model (ODL-926): the current
            sign-in is presented, the new code is minted and the repository is
            rekeyed `P`->`P'` before anything is shown (ADR §7.2), then the new
            hash replaces the old one in one state write. HQ keeps the old hash
            until the push lands.
            """
            password = (fields.get("password") or [""])[0]
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                if not state.get("recovery_hash"):
                    status, body = service.refused(409, state)
                    return self._send(status, body)
                stored = stored_hash(service.env)
                if not stored or not verify_password(password, stored):
                    status, body = service.replace_form(FieldError(
                        "That password does not match this machine's sign-in.",
                        "password", ("password",)))
                    return self._send(status, body)
                username = service.username()
            # A replace rekeys `P` -> `P'` (ADR §7.2's three moments); a
            # failure leaves the old code live and the page shows why.
            code_value = new_recovery_code()
            rc, detail = service.rekey(normalise_code(code_value))
            if rc != 0:
                print("first-visit: the replace's rekey failed (%d): %s" % (rc, detail),
                      file=sys.stderr, flush=True)
                status, body = service.replace_form(
                    notice="The new code was not keyed. Try again.")
                return self._send(500, body)
            with locked(service.state):
                state = self._load_state()
                if state is None:
                    return
                # The rekey proved; retire the old hash in the same write that
                # makes the new one live, and hold the code until it is shown.
                state["recovery_hash"] = hash_password(normalise_code(code_value))
                state["recovery_issued_at"] = utc_now()
                state["recovery_used_at"] = None
                state["recovery_pending"] = True
                remember_pending_code(service.key_file, code_value)
                save_state(service.state, state)
            print("first-visit: recovery code replaced for %r; "
                  "the old code is retired on this machine" % username, flush=True)
            service.push()
            status, body = service.done("replaced-done", "Your new recovery code \u2014 Odile",
                                        code_value, username)
            self._send(status, body)
            with locked(service.state):
                state = self._load_state()
                if state is not None:
                    pop_pending_code(service.key_file)
                    state["recovery_pending"] = False
                    save_state(service.state, state)
            return

    return Handler


def serve(service: FirstVisit) -> int:
    server = ThreadingHTTPServer((service.bind, service.port), build_handler(service))
    server.daemon_threads = True
    print("first-visit on %s:%d · state %s · env %s · icons %s · gateway %s"
          % (service.bind, service.port, service.state, service.env, service.icons,
             "%s:%d" % (service.webapp_host, service.webapp_port)
             if service.gateway() else "off (no sign-in relay)"),
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


# ------------------------------------------------------------------------- cli

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Set the Odile sign-in at first visit.")
    parser.add_argument("--bind", default=DEFAULT_BIND)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--webapp-host", default=DEFAULT_WEBAPP_HOST,
                        help="the tenant gateway's loopback host the sign-in "
                             "relay and the forwarded-cookie check use "
                             "(default %s)" % DEFAULT_WEBAPP_HOST)
    parser.add_argument("--webapp-port", type=int, default=DEFAULT_WEBAPP_PORT,
                        help="the tenant gateway's loopback port (the Webapp's "
                             "own port); 0 disables the relay and the "
                             "forwarded-cookie check (default %d)"
                             % DEFAULT_WEBAPP_PORT)
    parser.add_argument("--state", default=DEFAULT_STATE)
    parser.add_argument("--env-file", default=DEFAULT_ENV)
    parser.add_argument("--page", default=DEFAULT_PAGE)
    parser.add_argument("--recovery-file", default=DEFAULT_RECOVERY,
                        help="the legacy recovery file: read for the one-time "
                             "migration and deleted after the rekey "
                             "(default %s)" % DEFAULT_RECOVERY)
    parser.add_argument("--key-file", default=DEFAULT_KEY_FILE,
                        help="the machine's repository key file (default %s)"
                             % DEFAULT_KEY_FILE)
    parser.add_argument("--caddy-store", action="append", default=None,
                        help="Caddy certificate store root; repeatable "
                             "(default: the two tenant roots)")
    parser.add_argument("--reload-command", default=DEFAULT_RELOAD,
                        help="command run after a hash is written; empty disables it")
    parser.add_argument("--verify-page", default=DEFAULT_VERIFY_PAGE,
                        help="the /verify template (default %s)" % DEFAULT_VERIFY_PAGE)
    parser.add_argument("--report-file", default=DEFAULT_REPORT,
                        help="the access report the boot oneshot writes (default %s)"
                             % DEFAULT_REPORT)
    parser.add_argument("--attest-file", default=DEFAULT_ATTEST,
                        help="the served attestation summary (default %s)" % DEFAULT_ATTEST)
    parser.add_argument("--report-command", default=DEFAULT_REPORT_COMMAND,
                        help="command run after a sign-in is set, to rewrite the "
                             "access report; empty disables it")
    parser.add_argument("--push-command", default=DEFAULT_PUSH_COMMAND,
                        help="command run when a code is minted, to push its hash "
                             "to HQ now; the five-minute timer is the fallback")
    parser.add_argument("--restore-command", default=DEFAULT_RESTORE_COMMAND,
                        help="command the rebuild page runs to start the restore "
                             "unit; empty leaves the paste unsupported")
    parser.add_argument("--restore", action="store_true",
                        help="run one restore from the state and the seed's key "
                             "(the program odile-restore.service runs) and exit")
    parser.add_argument("--home", default=DEFAULT_HOME,
                        help="the tenant home the restore includes (default %s)" % DEFAULT_HOME)
    parser.add_argument("--backup", default=DEFAULT_BACKUP,
                        help="the tenant backup program (default %s)" % DEFAULT_BACKUP)
    parser.add_argument("--repo-file", default=DEFAULT_REPO_FILE,
                        help="the seed-written repository URL (default %s)" % DEFAULT_REPO_FILE)
    parser.add_argument("--key", default=DEFAULT_BACKUP_KEY,
                        help="the read-write SFTP key (default %s)" % DEFAULT_BACKUP_KEY)
    parser.add_argument("--known-hosts", default=DEFAULT_BACKUP_KNOWN_HOSTS,
                        help="the pinned host-key file (default %s)" % DEFAULT_BACKUP_KNOWN_HOSTS)
    parser.add_argument("--status-file", default=DEFAULT_BACKUP_STATUS,
                        help="the backup status record (default %s)" % DEFAULT_BACKUP_STATUS)
    parser.add_argument("--agent-unit", default=DEFAULT_AGENT_UNIT,
                        help="the gateway unit the restore stops and starts")
    parser.add_argument("--timer-unit", default=DEFAULT_TIMER_UNIT,
                        help="the backup timer the restore stops and starts")
    parser.add_argument("--systemctl", default="systemctl",
                        help="the systemd client (a stub in the suite)")
    parser.add_argument("--restore-timeout", type=int, default=3300,
                        help="seconds one restore child may run (default 3300)")
    parser.add_argument("--icons", default=DEFAULT_ICONS,
                        help="the website-icon set this service serves "
                             "(default %s)" % DEFAULT_ICONS)
    parser.add_argument("--css", default=DEFAULT_CSS,
                        help="the component sheet both pages link "
                             "(default %s)" % DEFAULT_CSS)
    parser.add_argument("--reveal", default=DEFAULT_SCRIPT,
                        help="the password-reveal script served at /reveal.js "
                             "(default %s)" % DEFAULT_SCRIPT)
    parser.add_argument("--print-state", action="store_true",
                        help="print a secret-free summary of the state file and exit")
    return parser


def summary(state: dict) -> dict:
    block = restore_block(state)
    return {
        "version": state["version"],
        "token_sha256": state["token_sha256"][:16] + "…",
        "created_at": state["created_at"],
        "used_at": state["used_at"],
        "signin_set_at": state["signin_set_at"],
        "first_login_at": state.get("first_login_at"),
        "recovery_hash": ("scrypt…" if state.get("recovery_hash") else None),
        "recovery_issued_at": state["recovery_issued_at"],
        "recovery_used_at": state["recovery_used_at"],
        "recovery_pushed_at": state.get("recovery_pushed_at"),
        "recovery_pushed_hash": ("scrypt…" if state.get("recovery_pushed_hash") else None),
        "recovery_push_pending": push_pending(state),
        "recovery_pending": bool(state.get("recovery_pending")),
        # The rebuild block (ODL-937), secret-free: no key and no verifier.
        "restore": {
            "rebuild": is_rebuild(state),
            "status": restore_status(state),
            "previous_instance": block.get("previous_instance"),
            "snapshot": block.get("snapshot") or None,
            "snapshot_id": block.get("snapshot_id") or None,
            "snapshot_time": block.get("snapshot_time") or None,
            "started_at": block.get("started_at") or None,
            "restored_at": block.get("restored_at") or None,
            "error": block.get("restore_error") or None,
        } if state.get("restore") else None,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state_path = Path(args.state)
    if args.print_state:
        print(json.dumps(summary(load_state(state_path)), indent=2))
        return 0
    if args.restore:
        return restore_main(args)
    reload_command = shlex.split(args.reload_command) if args.reload_command else []
    report_command = shlex.split(args.report_command) if args.report_command else []
    push_command = shlex.split(args.push_command) if args.push_command else []
    restore_command = (shlex.split(args.restore_command) if args.restore_command else [])
    stores = (tuple(Path(raw) for raw in args.caddy_store) if args.caddy_store
              else tuple(Path(raw) for raw in DEFAULT_CADDY_STORES))
    service = FirstVisit(
        state=state_path,
        env=Path(args.env_file),
        page=Path(args.page),
        recovery=Path(args.recovery_file),
        key_file=Path(args.key_file),
        backup=Path(args.backup),
        repo_file=Path(args.repo_file),
        backup_key=Path(args.key),
        known_hosts=Path(args.known_hosts),
        reload_command=reload_command,
        bind=args.bind,
        port=args.port,
        caddy_stores=stores,
        verify_page=Path(args.verify_page),
        report=Path(args.report_file),
        attest=Path(args.attest_file),
        report_command=report_command,
        icons=Path(args.icons),
        css=Path(args.css),
        script=Path(args.reveal),
        push_command=push_command,
        restore_command=restore_command,
        webapp_host=args.webapp_host,
        webapp_port=args.webapp_port,
    )
    page_text(service.page)  # fail before binding, not on the first visit
    # A machine where ODL-473 has not landed has no verify page; /verify then
    # answers 500 with one line instead of stopping the page that sets the
    # sign-in. The template is checked per request, so the first boot can
    # install it after this unit started.
    load_state(service.state)
    return serve(service)


if __name__ == "__main__":
    sys.exit(main())
