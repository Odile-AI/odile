#!/usr/bin/python3
"""The machine's own /verify page: every claim, with where it was checked.

Serve this on the guest and a sceptical stranger can read the machine's own
records for ninety seconds: the live SEV-SNP boot report, the full launch
measurement, the release and vCPU count, the boot key in the measured command
line (fingerprint only, no private half), every line in authorized_keys, the
SSH host key, root lock, password authentication, the panel's root reset (there
is no guest agent), the accounts, the LUKS keyslots, the boot/unlock state, the
support-grant state, the signed manifest, and the three deeper checks a laptop
can run. Every row carries one tag: `checked from your laptop` or `read from
the machine`. A root shell can change the machine rows; the CPU's signature is
what it cannot fake.

Where the numbers come from, all read from the machine and none invented:

  /var/lib/odile/attestation.json   the boot report (ODL-397) — measurement,
                                    report bytes, release, command line, vCPUs
  /etc/odile/boot-record.json       what the user verified at install (ODL-396)
  /proc/cmdline                     the measured command line's bb.key=
  /etc/ssh/ssh_host_ed25519_key.pub the host key the user compares
  /etc/passwd, /etc/shadow          the accounts and root's lock
  /run/bb/sealed-unlock.state       the initramfs seal's boot outcome
  <home>/.hermes/.env               the scrypt sign-in hash, never the password
  /etc/odile/manifest.json(.sig)    the signed app-layer manifest
  odile-audit --json                the handoff audit (ODL-208), for the
                                    access rows it already checks
  odile-support status --json       the grant state (ODL-217), read from the
                                    program that writes it
  cryptsetup luksDump               the root container's header, header only

The audit and the support program are the machine's own reviewed programs, so
the page never re-implements a verdict: it wraps theirs. A row whose program is
not on this machine says so instead of guessing.

`odile-audit` walks the machine's persistent state and is the slow source: 1.7 s
on a 2 vCPU tenant and 15-30 s on a 1 vCPU Nano, which is the whole page's cost
on the smallest machine sold. Under `--serve` one answer is therefore kept for
`--audit-ttl` seconds (default 20): a request inside that window renders it as it
is, a request after it is answered from the same answer at once while one
background thread reads a new one, and the page's provenance line says when the
audit it shows was read (`audit as of …`). The rows the audit feeds — the boot
key, authorized_keys, root's shadow entry, sshd's password setting, the accounts,
the login list — change on a human timescale, so a window that short costs no
accuracy; a support grant's key line appears within it. Every other source is
still read per request, and `--json`/`--out` never use the cache.

    /usr/bin/python3 verify/verify.py                      # the page on stdout
    /usr/bin/python3 verify/verify.py --json               # the same rows
    /usr/bin/python3 verify/verify.py --out /var/lib/odile/verify.html
    /usr/bin/python3 verify/verify.py --serve --port 8098  # Caddy's upstream
    /usr/bin/python3 verify/verify.py --check-template templates/verify.html
                                        # exit 0 if every slot is filled by this program

On a bench, point it at a mounted machine root and the dump the audit uses:

    /usr/bin/python3 verify/verify.py --root /mnt/guest \
        --luks-dump /tmp/luks.txt --now 2026-11-13T12:00:00Z

`--now` pins the provenance line. Nothing is written except `--out`, which is
atomic and 0644. `--serve` answers `/`, `/verify` and `/verify/` with the
page (Caddy proxies the last two), `/health` with `ok` and everything else
with 404, `Cache-Control: no-store`; it holds no state and runs no timer. On a
guest the `odile-verify.service` unit runs it as root because
the handoff audit reads `/etc/shadow` and sshd's journal, and it binds loopback
on 127.0.0.1:8098: Caddy is the public listener at `/verify`.
"""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Beside the program on a tenant (/usr/local/lib/odile/verify.html, written by
# the installer's embedded copy), the repository template on a checkout.
_TEMPLATE_BESIDE = Path(__file__).resolve().parent / "verify.html"
TEMPLATE_PATH = _TEMPLATE_BESIDE if _TEMPLATE_BESIDE.is_file() else ROOT / "templates" / "verify.html"
DEFAULT_PORT = 8098
#: Seconds one handoff audit answers every request (1.7 s of CPU on 2 vCPU,
#: 15-30 s on a 1 vCPU Nano). Short enough that a support grant's key line is
#: on the page inside half a minute, long enough that a visitor never waits for
#: the walk twice in a row.
AUDIT_TTL = 20.0

ATTESTATION = "/var/lib/odile/attestation.json"
BOOT_RECORD = "/etc/odile/boot-record.json"
CMDLINE = "/proc/cmdline"
HOST_KEYS = ("/etc/ssh/ssh_host_ed25519_key.pub",
             "/etc/ssh/ssh_host_ecdsa_key.pub",
             "/etc/ssh/ssh_host_rsa_key.pub")
SEAL_STATE = "/run/bb/sealed-unlock.state"
MANIFEST = "/etc/odile/manifest.json"
MANIFEST_SIG = "/etc/odile/manifest.json.sig"
MANIFEST_KEY = "/etc/odile/odile-signing-key.pub"
AUDIT_PROGRAM = "/usr/local/bin/odile-audit"
SUPPORT_PROGRAM = "/usr/local/sbin/odile-support"
#: The machine's own access report, written by `verify_and_unlock.sh --mode
#: access --out` on the boot oneshot and quoted on the page as the comp's one
#: pre. Its last line is the verdict the card's state word takes (PASS, FAIL, or
#: OPEN while a support grant is live).
ACCESS_REPORT = "/var/lib/odile/access-report.txt"
ACCESS_REPORT_MAX = 64 * 1024
#: The installer's completion marker (ODL-1123): on a fresh tenant `/verify`
#: answers 503 until this exists, because a 200 is what the recycle wait and
#: the account queue's guest probe read as "the installer finished" and it
#: must not precede `ensure_repo_key`/`ensure_backup_repo`.
PROVISIONED = "/etc/odile/provisioned.json"
ACCESS_TAGS = ("usable keys", "boot key", "seal", "sign-in hash", "operator key")
ACCESS_GRANT_TAG = "support grant"
ACCESS_HEAD = "read from your machine, "
ACCESS_TITLE = "verify_and_unlock \u2014 access report"
#: One chrome state (tenant) and one access state (machine, or noaccess) survive
#: a render; the rest are removed, so a slot in a dropped block never reaches a
#: browser. The same markers app.py and installer/first_visit.py read.
VERIFY_BLOCK_RE = re.compile(
    r"<!--(demo|tenant|bench|machine|noaccess|pass)-->(.*?)<!--/\1-->", re.S)
#: The comp's two card sentences and one action per state (/verify, ODL-1003).
#: The deck's sign-in sentence is written once, in the release page itself
#: (templates/verify.html), so the tree's release page carries it as bytes a
#: stranger can grep; the slot above it carries the state's own sentence.
SIGNIN_SENTENCE = "Check the report before you sign in; it says PASS or FAIL."
PASS_SENTENCE = ("PASS means the machine booted the image whose fingerprint is the "
                 "Measurement line in the recovery kit attached to your ready email.")
FAIL_SENTENCE = ("Do not sign in. Write to help@odile.fyi with the measurement; the "
                 "machine is rebuilt before the first visit.")
PASS_ACTION = '<a class="quiet" href="/first-visit">Open the first-visit page</a>'
FAIL_ACTION = '<a class="quiet" href="mailto:help@odile.fyi">Write to help@odile.fyi</a>'
RETRY_ACTION = '<a class="quiet" href="/verify">Try again</a>'
UNAVAILABLE_LINE = "Report unavailable."
UNAVAILABLE_SENTENCE = "The CPU has not produced a report yet. Try again in a minute."

GRANT_STATE = "/var/lib/odile/support-grant.json"
STATUS_URL = "https://odile.fyi/status"
# The deck's own command for the header, printed on every LUKS row. The LUKS
# container is not the mapper: `cryptsetup luksDump /dev/mapper/root_crypt` is
# refused because the mapper is plaintext (docs/runbooks/support.md, measured on
# the tenant). `cryptsetup status` names the device the mapper was opened from,
# which is what luksDump reads.
LUKS_DEVICE = "cryptsetup status root_crypt | sed -n 's/^ *device: *//p'"
LUKS_COMMAND = ('cryptsetup luksDump "$(%s)" | '
                "sed -n '/Keyslots:/,/Tokens:/p'" % LUKS_DEVICE)

HEX96_RE = re.compile(r"^[0-9a-f]{96}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
# A machine value the eye compares character by character: a fingerprint, a
# hash (full or truncated), a timestamp, a path, a config pair. Rendered in the
# mono role wherever it appears in a row's value.
VALUE_RE = re.compile(
    r"SHA256:[A-Za-z0-9+/=]{16,}"                     # an OpenSSH key fingerprint
    r"|\b[0-9a-f]{96}\b"                              # the launch measurement
    r"|\b[0-9a-f]{64}\b"                              # a SHA-256
    r"|\b[0-9a-f]{8,}\u2026"                          # a truncated hash
    r"|\b[0-9a-f]{12}\b"                              # a grant id
    r"|\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\b"      # a UTC timestamp
    r"|\b(?:PasswordAuthentication|PermitRootLogin) \S+\b"  # sshd's answer
    r"|(?:/[A-Za-z0-9._*<>-]+)+")                     # a path on the machine
PUBKEY_ALGOS = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256",
                "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
                "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com",
                "the-platform-does-not-know-this-algorithm")
GUEST_AGENT_PATHS = ("/usr/local/bin/bb-agent", "/usr/sbin/bb-agent",
                     "/usr/bin/blackbox-agent", "/usr/local/bin/servury-agent",
                     "/usr/sbin/servury-agent")
GUEST_AGENT_NAMES = ("servury", "blackbox", "bb-agent", "servury-agent")

LAPTOP_TAG = "checked from your laptop"
MACHINE_TAG = "read from the machine"

# The seal's signed policy (SNP guest policy) and the two .env keys the
# sign-in row reads. The sign-in row never prints the hash, only that it is a
# scrypt hash and that no plaintext password sits beside it.
SEAL_POLICY = 0x30000
SIGNIN_HASH_KEY = "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"
SIGNIN_PASSWORD_KEY = "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD"
SCRYPT_RE = re.compile(
    r"^scrypt\$\d+\$\d+\$\d+\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+$")


class PageError(Exception):
    """Bad input: a missing template, an unreadable root."""


# ---------------------------------------------------------------------------
# reading the machine


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(text: str | None) -> datetime | None:
    if not isinstance(text, str) or not ISO_RE.match(text.strip()):
        return None
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None


def iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def read_json(path: Path) -> dict | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def access_report(path: Path) -> dict:
    """The machine's own access report, or why the page cannot show it.

    ``{"state": "ok", "at": <ISO>, "text": <the report>, "verdict": <word>}``,
    ``{"state": "missing"}`` when the file does not exist, ``{"state": "bad"}``
    when it does and is not what ``--mode access --out`` writes. The shape is
    the same parser app.py and installer/first_visit.py keep: two shapes are
    the script's own, five rows and a PASS/FAIL verdict, or the same five plus
    a ``support grant`` row and an OPEN verdict while a grant is live.
    """
    try:
        data = path.read_text(encoding="utf-8", errors="replace")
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
    match = re.match(r"^  (PASS|FAIL|OPEN) \u2014 ", verdict)
    if not match:
        return {"state": "bad"}
    if granted != (match.group(1) == "OPEN"):
        return {"state": "bad"}
    return {"state": "ok", "at": at, "text": "\n".join(lines[1:]),
            "verdict": match.group(1)}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(blob_b64: str) -> str:
    """The OpenSSH SHA256 fingerprint of one base64 public-key blob."""
    return "SHA256:" + base64.b64encode(
        hashlib.sha256(base64.b64decode(blob_b64)).digest()).decode().rstrip("=")


def parse_public_key(line: str) -> tuple[str, str, str] | None:
    fields = line.split()
    for index in range(len(fields) - 1):
        if fields[index] not in PUBKEY_ALGOS:
            continue
        try:
            base64.b64decode(fields[index + 1], validate=True)
        except (ValueError, TypeError):
            continue
        return fields[index], fields[index + 1], " ".join(fields[index + 2:])
    return None


def cmdline_token(cmdline: str, name: str) -> str | None:
    match = re.search(r"(?:^|\s)%s=(\S+)" % re.escape(name), cmdline)
    return match.group(1) if match else None


def run(argv: list[str], *, timeout: int = 60, env: dict | None = None):
    try:
        return subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(argv, 127, "", str(exc))


@dataclass
class Row:
    name: str
    state: str            # PASS, FAIL, INFO or N/A
    value: str
    tag: str              # "laptop" or "machine"
    command: str = ""
    # Values the reader compares character by character, set in the mono role.
    # Fingerprints, hashes, timestamps and paths are found automatically; this
    # tuple adds the ones no pattern can know (a release id, a tool name).
    mono: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {"name": self.name, "state": self.state, "value": self.value,
                "tag": self.tag, "command": self.command}


@dataclass
class Source:
    """One program the page reads, and the JSON it answered with."""

    document: dict | None = None
    error: str = ""


@dataclass
class Cached:
    """One program's answer for this request, and when it was read.

    ``read_at`` is the wall clock at which the program last answered (the ISO
    string the page prints as ``audit as of …``), and ``fresh`` is True when
    this very request ran the program.
    """

    source: Source
    read_at: str
    fresh: bool


class AuditCache:
    """The handoff audit's answer, kept briefly and refreshed behind a request.

    ``produce`` runs the program (``Machine.audit``). An empty cache reads it
    once and every concurrent caller waits for that one read; a fresh answer is
    returned as it is; a stale one is returned at once while one background
    thread replaces it, so a visitor never waits for the slow program twice in
    a row. A failed answer is never treated as fresh: the next request retries
    it, because a machine that has just booted may not have written the files
    the audit walks yet. ``clock`` and ``stamp`` are injectable so the tests can
    drive the window without sleeping.
    """

    def __init__(self, produce, *, ttl: float = AUDIT_TTL,
                 clock=time.monotonic, stamp=None):
        self.produce = produce
        self.ttl = max(0.0, float(ttl))
        self.clock = clock
        self.stamp = stamp or (lambda: iso(now_utc()))
        self._lock = threading.Lock()
        self._source: Source | None = None
        self._read_at = ""
        self._read_clock = 0.0
        self._refreshing = False

    def get(self) -> Cached:
        """This request's answer, reading it only when the cache is empty.

        ``fresh`` is True only when this call ran the program; an answer kept
        from an earlier read says when it was read, inside the window or past
        it, so the page can name the one it shows.
        """
        with self._lock:
            if self._source is None:
                return self._read()
            age = self.clock() - self._read_clock
            usable = age < self.ttl and self._source.document is not None
            if not usable and not self._refreshing:
                self._refreshing = True
                threading.Thread(target=self._refresh, daemon=True,
                                 name="odile-audit-refresh").start()
            return Cached(self._source, self._read_at, False)

    def _read(self) -> Cached:
        # Called with the lock held: one read, and every caller that arrived
        # while it ran finds the answer in the cache.
        source = self.produce()
        self._source = source
        self._read_at = self.stamp()
        self._read_clock = self.clock()
        return Cached(source, self._read_at, True)

    def _refresh(self) -> None:
        try:
            source = self.produce()
            read_at = self.stamp()
            read_clock = self.clock()
            with self._lock:
                self._source = source
                self._read_at = read_at
                self._read_clock = read_clock
        finally:
            with self._lock:
                self._refreshing = False


@dataclass
class Machine:
    root: Path
    now: datetime
    luks_dump: Path | None = None
    audit_program: Path | None = None
    support_program: Path | None = None
    #: The access report to quote (default ACCESS_REPORT under the root).
    access_report: Path | None = None
    now_pinned: bool = False
    #: The audit's answer when the caller already has one (``--serve`` keeps it
    #: for ``AUDIT_TTL``); None means collect() reads the audit itself.
    cached_audit: Cached | None = None
    rows: list[Row] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)
    #: The machine's own access report, parsed (``access_report``'s dict).
    access: dict = field(default_factory=dict)

    def path(self, absolute: str) -> Path:
        if str(self.root) == "/":
            return Path(absolute)
        return self.root / absolute.lstrip("/")

    def read(self, absolute: str) -> str:
        return read_text(self.path(absolute))

    # -- programs -----------------------------------------------------------

    def program(self, override: Path | None, default: str) -> Path:
        if override is not None:
            return override
        if str(self.root) == "/":
            return Path(default)
        return self.path(default)

    def run_program(self, path: Path, arguments: list[str], env: dict | None = None) -> Source:
        if not path.is_file():
            return Source(None, "not installed on this machine yet (%s)" % path)
        argv = [sys.executable, str(path)]
        if str(self.root) != "/":
            argv += ["--root", str(self.root)]
        argv += arguments
        done = run(argv, env=env)
        if done.returncode not in (0, 1):
            detail = (done.stderr or done.stdout).strip().splitlines()
            return Source(None, "no answer (%s)" % (detail[-1] if detail else
                                                    "exit %d" % done.returncode))
        try:
            document = json.loads(done.stdout)
        except ValueError:
            return Source(None, "its answer was not JSON")
        return Source(document if isinstance(document, dict) else None,
                      "" if isinstance(document, dict) else "its answer was not a JSON object")

    def audit(self) -> Source:
        arguments = ["--json"]
        if self.luks_dump is not None:
            arguments = ["--luks-dump", str(self.luks_dump)] + arguments
        return self.run_program(self.program(self.audit_program, AUDIT_PROGRAM),
                                arguments)

    def support(self) -> Source:
        env = dict(os.environ)
        env["ODILE_SUPPORT_NOW"] = iso(self.now)
        return self.run_program(self.program(self.support_program, SUPPORT_PROGRAM),
                                ["status", "--json", "--no-expire"], env)

    # -- the machine's records ---------------------------------------------

    def attestation(self) -> tuple[dict | None, bytes | None, str]:
        document = read_json(self.path(ATTESTATION))
        if document is None:
            return None, None, "no boot report at %s" % ATTESTATION
        if document.get("available") is not True:
            return None, None, str(document.get("error") or "the boot report is unavailable")
        measurement = document.get("measurement")
        if not isinstance(measurement, str) or not HEX96_RE.match(measurement):
            return None, None, "the boot report has no 96-hex measurement"
        try:
            report = base64.b64decode(document.get("report_b64") or "", validate=True)
        except ValueError:
            return None, None, "the boot report's bytes are not base64"
        if not report:
            return None, None, "the boot report has no bytes"
        return document, report, ""

    def boot_record(self) -> dict | None:
        document = read_json(self.path(BOOT_RECORD))
        if document is None or document.get("schema") != "odile.boot-record.v1":
            return None
        return document

    def cmdline(self) -> str:
        return self.read(CMDLINE).strip()

    def boot_key(self) -> tuple[str, str, int]:
        """(public key line, fingerprint, count of bb.key= tokens)."""
        values = re.findall(r"(?:^|\s)bb\.key=(\S+)", self.cmdline())
        if len(values) != 1:
            return "", "", len(values)
        try:
            line = base64.b64decode(values[0], validate=True).decode(
                "utf-8", "replace").strip()
        except (ValueError, UnicodeDecodeError):
            return "", "", 1
        parsed = parse_public_key(line)
        if parsed is None:
            return "", "", 1
        return line, fingerprint(parsed[1]), 1

    def host_key(self) -> tuple[str, str]:
        for absolute in HOST_KEYS:
            text = self.read(absolute).strip()
            parsed = parse_public_key(text)
            if parsed is not None:
                return fingerprint(parsed[1]), absolute
        return "", ""

    def accounts(self) -> list[tuple[str, int, str, str]]:
        rows = []
        for line in self.read("/etc/passwd").splitlines():
            fields = line.split(":")
            if len(fields) < 7:
                continue
            try:
                uid = int(fields[2])
            except ValueError:
                continue
            rows.append((fields[0], uid, fields[5], fields[6]))
        return rows

    def agent_user(self) -> str:
        for name, uid, home, shell in self.accounts():
            if uid >= 1000 and shell not in ("", "/usr/sbin/nologin", "/bin/false"):
                if (self.path(home) / ".hermes").is_dir():
                    return name
        for name, uid, home, shell in self.accounts():
            if uid >= 1000 and shell not in ("", "/usr/sbin/nologin", "/bin/false"):
                return name
        return ""

    def guest_agent(self) -> str:
        """A Servury/Blackbox guest agent, if this machine carries one."""
        for absolute in GUEST_AGENT_PATHS:
            if self.path(absolute).exists():
                return absolute
        for name, _uid, _home, _shell in self.accounts():
            if name in GUEST_AGENT_NAMES:
                return "the %s account" % name
        for unit in sorted(glob.glob(str(self.path("/etc/systemd/system") / "*"))):
            base = os.path.basename(unit).lower()
            if "servury" in base or "blackbox" in base:
                return os.path.basename(unit)
        return ""

    def seal_state(self) -> str:
        return self.read(SEAL_STATE).strip()

    def home_of(self, user: str) -> str:
        for name, _uid, home, _shell in self.accounts():
            if name == user:
                return home
        return ""

    def seal(self, document: dict | None, report: bytes | None) -> tuple[str, str, tuple[str, ...]]:
        """(state, detail, mono) for the signed seal policy and the seal_id.

        The policy is the report's own first 8-byte field; ``seal_id`` is in
        the measured command line and must still be the running one. This is
        the same check ``verify_and_unlock.sh --mode access`` prints, so the
        page and the report cannot disagree about the seal.
        """
        if not report or len(report) < 16:
            return "FAIL", "no report bytes to read a policy from", ()
        policy = int.from_bytes(report[8:16], "little")
        signed = report[0x90:0xC0].hex() if len(report) >= 0xC0 else ""
        measured = document.get("cmdline") if isinstance(document, dict) else ""
        if not isinstance(measured, str):
            measured = ""
        seal_id = cmdline_token(measured, "seal_id")
        running_seal = cmdline_token(self.cmdline(), "seal_id")
        problems = []
        if policy != SEAL_POLICY:
            problems.append("policy is 0x%x, not 0x%x" % (policy, SEAL_POLICY))
        if len(signed) != 96 or signed == "0" * 96:
            problems.append("the signed report carries no measurement")
        if seal_id is None:
            problems.append("the measured command line has no seal_id")
        elif running_seal != seal_id:
            problems.append("the running command line has no measured seal_id")
        detail = "policy 0x%x; seal_id %s; measurement %s" % (
            policy, seal_id or "missing", signed or "missing")
        if problems:
            detail += " (%s)" % "; ".join(problems)
        marks = tuple(mark for mark in ("0x%x" % policy, seal_id or "", signed)
                      if mark)
        return ("FAIL" if problems else "PASS"), detail, marks

    def signin_hash(self) -> tuple[str, str, str]:
        """(state, detail, command) for the scrypt sign-in hash, never its value."""
        user = self.agent_user()
        home = self.home_of(user) if user else ""
        if not home:
            return "N/A", "no agent account with a home directory", ""
        absolute = home.rstrip("/") + "/.hermes/.env"
        command = "grep -c '^%s=' %s" % (SIGNIN_HASH_KEY, absolute)
        path = self.path(absolute)
        if not path.is_file():
            return "FAIL", "no %s" % absolute, command
        values = {}
        for line in read_text(path).splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip()
        encoded = values.get(SIGNIN_HASH_KEY, "")
        plaintext = SIGNIN_PASSWORD_KEY in values
        valid = bool(SCRYPT_RE.match(encoded))
        if valid:
            try:
                valid = int(encoded.split("$")[1]) >= 16384
            except (IndexError, ValueError):
                valid = False
        if not encoded:
            return "FAIL", "no scrypt hash in %s" % absolute, command
        if plaintext:
            return "FAIL", "plaintext password in %s" % absolute, command
        if not valid:
            return "FAIL", "the hash in %s is not scrypt" % absolute, command
        return ("PASS",
                "scrypt hash present in %s; no plaintext password" % absolute,
                command)

    def luks_device(self) -> str:
        """The block device the root mapper was opened from, or ''.

        `cryptsetup luksDump /dev/mapper/root_crypt` is refused: the mapper is
        the plaintext device, not the LUKS container (docs/runbooks/support.md,
        measured on the tenant). `cryptsetup status` names the container; a
        machine without it falls back to the mounted root's source, and a
        source that is itself a mapper is reported as-is rather than guessed.
        """
        status = run(["cryptsetup", "status", "root_crypt"])
        for line in (status.stdout + status.stderr).splitlines():
            match = re.match(r"^\s*device:\s+(\S+)", line)
            if match and Path(match.group(1)).exists():
                return match.group(1)
        mounted = run(["findmnt", "-no", "SOURCE", "/"])
        source = (mounted.stdout or "").strip().splitlines()
        if source and Path(source[0]).exists() and not source[0].startswith("/dev/mapper/"):
            return source[0]
        return ""

    def luks(self) -> tuple[list[str], list[str], str]:
        """(keyslots, tokens, command) from the header, never the volume."""
        if self.luks_dump is not None:
            dump = read_text(self.luks_dump)
            command = "cryptsetup luksDump (from %s)" % self.luks_dump
        elif str(self.root) == "/":
            device = self.luks_device()
            done = run(["cryptsetup", "luksDump", device]) if device else None
            dump = (done.stdout + done.stderr) if done is not None else ""
            command = "cryptsetup luksDump %s" % device if device else "lsblk -f"
        else:
            # A mounted guest root's /dev/mapper name is not a host device; the
            # bench passes the dump it took inside the guest with --luks-dump.
            dump, command = "", "cryptsetup luksDump (a mounted root needs --luks-dump)"
        keyslots, tokens = [], []
        section = ""
        for line in dump.splitlines():
            stripped = line.strip()
            if stripped in ("Keyslots:", "Tokens:", "Digests:", "Data segments:"):
                section = stripped
                continue
            match = re.match(r"^(\d+):\s+(\S+)", stripped)
            if not match:
                continue
            if section == "Keyslots:":
                keyslots.append(match.group(1))
            elif section == "Tokens:":
                tokens.append(match.group(1))
        return keyslots, tokens, command

    def manifest(self) -> tuple[str, str, str]:
        """(state, detail, key fingerprint) for the signed app-layer manifest."""
        path = self.path(MANIFEST)
        signature_path = self.path(MANIFEST_SIG)
        key_path = self.path(MANIFEST_KEY)
        if not path.is_file():
            return "N/A", "no signed manifest at %s" % MANIFEST, ""
        try:
            data = path.read_bytes()
            document = json.loads(data)
        except (OSError, ValueError):
            return "FAIL", "the manifest at %s is not JSON" % MANIFEST, ""
        if not isinstance(document, dict):
            return "FAIL", "the manifest at %s is not a JSON object" % MANIFEST, ""
        if not signature_path.is_file() or not key_path.is_file():
            return "N/A", ("the manifest is present but its signature or key is "
                           "missing; verify it against the key in your recovery kit"), ""
        try:
            raw = b"".join(signature_path.read_bytes().split())
            signature = base64.b64decode(raw, validate=True) if len(raw) != 64 else raw
        except ValueError:
            return "FAIL", "the manifest signature is not base64", ""
        if len(signature) != 64:
            return "FAIL", "the manifest signature is not 64 bytes", ""
        key_fingerprint = self.signing_key_fingerprint(key_path)
        handle = tempfile.NamedTemporaryFile(prefix="odile-manifest-", delete=False)
        try:
            handle.write(signature)
            handle.close()
            # `openssl dgst -verify` reads the data on stdin.
            done = subprocess.run(["openssl", "dgst", "-verify", str(key_path),
                                   "-signature", handle.name],
                                  input=data, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return "FAIL", "openssl could not check the manifest signature", key_fingerprint
        finally:
            try:
                os.unlink(handle.name)
            except OSError:
                pass
        generated = document.get("generated_at")
        installer = document.get("installer_sha256")
        detail = []
        if isinstance(generated, str):
            detail.append("generated %s" % generated)
        if isinstance(installer, str):
            detail.append("installer %s…" % installer[:12])
        if done.returncode == 0:
            detail.append("signature verified with Odile's key %s" % key_fingerprint)
            return "PASS", " · ".join(detail), key_fingerprint
        detail.append("signature BAD: the bytes do not match the signature")
        return "FAIL", " · ".join(detail), key_fingerprint

    def signing_key_fingerprint(self, key_path: Path) -> str:
        try:
            done = subprocess.run(["openssl", "pkey", "-pubin", "-in", str(key_path),
                                   "-outform", "DER"], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if done.returncode != 0 or not done.stdout:
            return ""
        digest = hashlib.sha256(done.stdout).digest()
        return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


# ---------------------------------------------------------------------------
# the rows


def audit_row(source: Source, name: str) -> dict | None:
    if source.document is None:
        return None
    for check in source.document.get("checks") or []:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def value_marks(text: str) -> tuple[str, ...]:
    """Every machine value in a row's text, in the order it appears."""
    return tuple(dict.fromkeys(match.group(0) for match in VALUE_RE.finditer(text)))


def from_audit(source: Source, name: str, page_name: str,
               mono: tuple[str, ...] = ()) -> Row:
    check = audit_row(source, name)
    if check is None:
        return Row(page_name, "N/A",
                   "the handoff audit did not report this row (%s)" % (source.error or "no answer"),
                   "machine", "sudo odile-audit")
    return Row(page_name, "PASS" if check.get("ok") else "FAIL",
               str(check.get("detail") or ""), "machine",
               str(check.get("command") or ""), mono=mono)


def collect(machine: Machine) -> Machine:
    """Every row the page shows, built from the machine and its programs."""
    # The handoff audit walks the machine's persistent state: 1.7 s on the demo
    # tenant even after t_87943990 made the walk a find(1) one, and 15-30 s on a
    # 1 vCPU Nano. Under --serve the caller hands in one answer kept for
    # AUDIT_TTL; otherwise the audit runs while the cheap sources beside it are
    # gathered and the page waits for it, not for it plus them.
    audit = None
    audit_as_of = ""
    if machine.cached_audit is not None:
        audit = machine.cached_audit.source
        if not machine.cached_audit.fresh:
            audit_as_of = machine.cached_audit.read_at
    audit_source = {}

    def read_audit():
        try:
            audit_source["source"] = machine.audit()
        except Exception as error:  # noqa: BLE001 - re-raised on this thread
            audit_source["error"] = error

    auditor = threading.Thread(target=read_audit, daemon=True)
    if audit is None:
        auditor.start()
    support = machine.support()
    document, report, report_error = machine.attestation()
    record = machine.boot_record()
    boot_line, boot_fingerprint, boot_count = machine.boot_key()
    host_fingerprint, host_path = machine.host_key()
    keyslots, tokens, _luks_command = machine.luks()
    seal = machine.seal_state()
    agent = machine.guest_agent()
    manifest_state, manifest_detail, signing_fingerprint = machine.manifest()
    stamp_text = iso(machine.now)
    if audit is None:
        auditor.join()
        if "error" in audit_source:
            raise audit_source["error"]
        audit = audit_source["source"]

    release = None
    vcpus = None
    if document is not None:
        release = document.get("release") if isinstance(document.get("release"), str) else None
        reported = document.get("vcpus")
        if isinstance(reported, int) and not isinstance(reported, bool):
            vcpus = reported
    if record is not None:
        release = release or (record.get("release") if isinstance(record.get("release"), str) else None)
        recorded = record.get("vcpus")
        if vcpus is None and isinstance(recorded, int) and not isinstance(recorded, bool):
            vcpus = recorded

    machine.access = access_report(
        machine.access_report or machine.path(ACCESS_REPORT))
    machine.values = {
        "stamp": stamp_text,
        "measurement": document.get("measurement") if document else "",
        "measurement_short": (document.get("measurement") or "")[:16] if document else "",
        "release": release or "",
        "vcpus": str(vcpus) if vcpus is not None else "",
        "report_fingerprint": sha256_hex(report) if report else "",
        "report_format": ("SEV-SNP v%d" % document["report_version"]
                          if document is not None
                          and isinstance(document.get("report_version"), int)
                          and not isinstance(document.get("report_version"), bool)
                          else ""),
        "fetched_at": document.get("fetched_at") if document and isinstance(
            document.get("fetched_at"), str) else "",
        "boot_key": boot_fingerprint,
        "host_key": host_fingerprint,
        "signing_key": signing_fingerprint,
        "state": "available" if document is not None else "unavailable",
        "state_text": "" if document is not None else report_error,
        # Set only when the audit shown was read by an earlier request; the
        # page prints it beside the stamp so a cached answer is never passed
        # off as a fresh one.
        "audit_as_of": audit_as_of,
    }

    # -- from your laptop ---------------------------------------------------
    laptop = [
        Row("chain", "CHECK",
            "AMD VCEK \u2192 ASK \u2192 ARK, and the ARK is pinned at SHA-256 "
            "69:d0:63:b4\u2026:9a:54:0b:cd. snpguest walks the chain on your own "
            "computer.", "laptop",
            mono=("69:d0:63:b4\u2026:9a:54:0b:cd", "snpguest")),
        Row("signature", "CHECK",
            "ECDSA P-384 over the report's signed bytes, with the VCEK. Change one "
            "byte and the signature fails.", "laptop"),
        Row("pin", "CHECK",
            "Rebuild the measurement from the published UKI, the firmware, the vCPU "
            "count and the command line (sev-snp-measure); it must equal the "
            "measurement below and the Measurement line in the recovery kit "
            "attached to your ready email.", "laptop",
            mono=("sev-snp-measure",)),
    ]

    # -- read from the machine ---------------------------------------------
    reported = []
    if document is None:
        reported.append(Row("report", "FAIL", report_error, "machine",
                            "curl -s https://<slug>.odile.fyi/attestation"))
        reported.append(Row("measurement", "N/A", "no report to measure", "machine"))
        reported.append(Row("release", "N/A", "no report to name a release", "machine"))
    else:
        fetched = machine.values["fetched_at"]
        report_bytes = report if report is not None else b""
        report_hash = sha256_hex(report_bytes)
        reported.append(Row(
            "report", "PASS",
            "fetched %s; the SHA-256 of the signed %d-byte report is %s" % (
                fetched, len(report_bytes), report_hash),
            "machine", "curl -s https://<slug>.odile.fyi/attestation",
            mono=(fetched, "%d-byte" % len(report_bytes), report_hash)))
        reported.append(Row(
            "measurement", "PASS", document["measurement"], "machine",
            "curl -s https://<slug>.odile.fyi/attestation | "
            "jq '{measurement, report_version, fetched_at}'",
            mono=(document["measurement"],)))
        if release:
            detail = release
            marks = [release]
            if vcpus is not None:
                detail += " \u00b7 %d vCPU" % vcpus
                marks.append("%d vCPU" % vcpus)
            if record is not None and record.get("measurement") not in (None, document["measurement"]):
                reported.append(Row(
                    "release", "FAIL",
                    "the installer's boot record names a different measurement than "
                    "the live report", "machine"))
            elif record is not None and record.get("release") not in (None, release):
                reported.append(Row(
                    "release", "FAIL",
                    "the installer recorded release %s, the live report names %s" % (
                        record.get("release"), release), "machine"))
            else:
                reported.append(Row("release", "PASS", detail, "machine",
                                    mono=tuple(marks)))
        else:
            reported.append(Row(
                "release", "N/A",
                "the report names no release id; the boot image is older than the "
                "release field", "machine"))

    # The boot key is the one key in the measured command line: the audit reads
    # /proc/cmdline and names the fingerprint, so the binding is the row itself.
    reported.append(from_audit(audit, "boot key", "boot key", mono=("bb.key",)))
    # The door, not the key: every line in authorized_keys must be that same
    # measured boot key. During a grant this row fails and names the grant's key,
    # which is what the ODL-217 drill measured on the live tenant.
    reported.append(from_audit(audit, "authorized keys", "authorized keys"))

    if host_fingerprint and boot_fingerprint and host_fingerprint != boot_fingerprint:
        reported.append(Row(
            "host key", "PASS",
            "%s from %s \u2014 the machine's SSH host key, distinct from the boot key"
            % (host_fingerprint, host_path), "machine",
            "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub",
            mono=(host_fingerprint, host_path)))
    elif host_fingerprint:
        reported.append(Row(
            "host key", "FAIL",
            "%s is the boot key as well; the host key must be a different key"
            % host_fingerprint, "machine",
            "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub",
            mono=(host_fingerprint,)))
    else:
        reported.append(Row("host key", "FAIL",
                            "no SSH host key on the machine", "machine"))

    reported.append(from_audit(audit, "root password", "root password"))
    reported.append(from_audit(audit, "password auth", "password auth",
                               mono=("PasswordAuthentication no",)))
    if agent:
        reported.append(Row("panel root reset", "FAIL",
                            "a guest agent is installed: %s \u2014 the panel may reset root"
                            % agent, "machine", "getent passwd"))
    else:
        reported.append(Row(
            "panel root reset", "PASS",
            "none \u2014 no guest agent on the machine", "machine",
            "getent passwd; ls /etc/systemd/system"))
    reported.append(from_audit(audit, "operator account", "accounts"))
    reported.append(from_audit(audit, "login history", "logins"))

    if keyslots and len(keyslots) == 1 and not tokens:
        reported.append(Row("LUKS", "PASS",
                            "one keyslot (slot %s), no token: one volume key, no "
                            "second way in" % keyslots[0], "machine",
                            LUKS_COMMAND, mono=("slot %s" % keyslots[0],)))
    elif not keyslots:
        reported.append(Row("LUKS", "FAIL",
                            "cannot read the root container's LUKS header",
                            "machine", LUKS_COMMAND))
    elif (support.document is not None and support.document.get("grant")
          and len(keyslots) == 2 and not tokens):
        reported.append(Row("LUKS", "INFO",
                            "2 keyslots (%s) \u2014 the second is the support grant's "
                            "handover; after revoke the header must be one keyslot again"
                            % ", ".join(keyslots), "machine", LUKS_COMMAND,
                            mono=(", ".join(keyslots),)))
    else:
        reported.append(Row("LUKS", "FAIL",
                            "%d keyslots (%s)%s" % (
                                len(keyslots), ", ".join(keyslots),
                                " and %d token(s)" % len(tokens) if tokens else ""),
                            "machine", LUKS_COMMAND,
                            mono=(", ".join(keyslots),) if keyslots else ()))

    if seal == "opened":
        reported.append(Row("boot and unlock", "PASS",
                            "booted %s; the initramfs seal opened the root "
                            "(/run/bb/sealed-unlock.state: opened)" % (
                                machine.values["fetched_at"] or "at an unrecorded time"),
                            "machine", "cat /run/bb/sealed-unlock.state"))
    elif seal.startswith("opened-bootstrap"):
        reported.append(Row("boot and unlock", "INFO",
                            "first boot: the bootstrap key opened the root; the "
                            "chip-derived key is added on this boot", "machine",
                            "cat /run/bb/sealed-unlock.state"))
    elif seal:
        reported.append(Row("boot and unlock", "FAIL",
                            "/run/bb/sealed-unlock.state says %r" % seal,
                            "machine", "cat /run/bb/sealed-unlock.state"))
    else:
        reported.append(Row("boot and unlock", "N/A",
                            "this image does not record an initramfs unlock "
                            "(/run/bb/sealed-unlock.state is absent)", "machine",
                            "cat /run/bb/sealed-unlock.state"))

    seal_verdict, seal_detail, seal_marks = machine.seal(document, report)
    reported.append(Row("seal policy", seal_verdict, seal_detail, "machine",
                        "cat /proc/cmdline", mono=seal_marks))

    signin_state, signin_detail, signin_command = machine.signin_hash()
    reported.append(Row("sign-in hash", signin_state, signin_detail, "machine",
                        signin_command))

    reported.append(support_row(machine, support, keyslots))
    reported.append(Row("manifest", manifest_state, manifest_detail, "machine",
                        "curl -s https://<slug>.odile.fyi/manifest | jq"))
    reported.append(Row(
        "app layer", "INFO",
        "not hardware-measured: Hermes, the installer and the skills are pinned by "
        "the signed manifest and a published hash, and the manifest records the "
        "machine as provisioned", "machine"))

    machine.rows = laptop + reported
    return machine


def support_row(machine: Machine, support: Source, keyslots: list[str]) -> Row:
    """The grant state, from the program that writes it."""
    if support.document is None:
        return Row("support access", "N/A",
                   "the grant program is not installed on this machine yet (%s)"
                   % (support.error or "no answer"), "machine",
                   "odile-support status")
    grant = support.document.get("grant")
    if isinstance(grant, dict):
        keys = support.document.get("authorized_keys") or {}
        lines = keys.get("lines")
        grant_lines = keys.get("grant_lines")
        detail = "grant live: %s" % (grant.get("grant_id") or "no id")
        if isinstance(grant.get("expires_at"), str):
            detail += ", expires %s" % grant["expires_at"]
        if grant.get("reason"):
            detail += ", reason %s" % grant["reason"]
        if isinstance(lines, int):
            detail += " \u00b7 %d keys in authorized_keys" % lines
        if isinstance(grant_lines, int) and grant_lines:
            detail += " (%d grant)" % grant_lines
        detail += " \u00b7 %d keyslots" % len(keyslots)
        if grant.get("key_fingerprint"):
            detail += " \u00b7 support key %s" % grant["key_fingerprint"]
        if not grant.get("key_installed"):
            detail += " \u00b7 the key line is missing from authorized_keys"
        grant_id = grant.get("grant_id")
        return Row("support access", "INFO", detail, "machine",
                   "odile-support status",
                   mono=(grant_id,) if isinstance(grant_id, str) and grant_id else ())
    expired = support.document.get("expired_at")
    revoked = support.document.get("revoked_at")
    if isinstance(expired, str):
        return Row("support access", "PASS", "no grant (expired %s)" % expired,
                   "machine", "odile-support status")
    if isinstance(revoked, str):
        return Row("support access", "PASS", "no grant (revoked %s)" % revoked,
                   "machine", "odile-support status")
    return Row("support access", "PASS", "no grant", "machine", "odile-support status")


# ---------------------------------------------------------------------------
# the page


class Verdict:
    LABELS = {"PASS": "PASS", "FAIL": "FAIL", "CHECK": "CHECK",
              "INFO": "NOTE", "N/A": "N/A"}

    @classmethod
    def css(cls, state: str) -> str:
        return {"PASS": "pass", "FAIL": "fail", "CHECK": "note",
                "INFO": "note", "N/A": "none"}.get(state, "none")

    @classmethod
    def label(cls, state: str) -> str:
        return cls.LABELS.get(state, "N/A")


def row_html(row: Row) -> str:
    value = html.escape(row.value)
    # The mono role is the machine-value role (BRAND.md §Typography): every hash,
    # fingerprint, timestamp and path in a value is set in it, so a stranger can
    # compare the page with their own command output character by character.
    marks = tuple(dict.fromkeys(
        mark for mark in row.mono + value_marks(row.value) if mark.strip()))
    for mark in sorted(marks, key=len, reverse=True):
        escaped = html.escape(mark)
        if escaped in value:
            value = value.replace(escaped, '<span class="mono">%s</span>' % escaped)
    parts = [
        '<tr class="check">',
        '<th scope="row">%s</th>' % html.escape(row.name),
        '<td><span class="verdict %s">%s</span> %s' % (
            Verdict.css(row.state), Verdict.label(row.state), value),
    ]
    if row.command:
        parts.append(' <code class="cmd">%s</code>' % html.escape(row.command))
    parts.append('</td><td class="prov">%s</td></tr>' % html.escape(
        LAPTOP_TAG if row.tag == "laptop" else MACHINE_TAG))
    return "".join(parts)


#: Every slot this program fills. `--check-template` refuses a page that
#: carries a name outside this set, and `render` asserts the set is exactly
#: what it fills, so a page and a renderer from different trees can never be
#: installed together — the demo answered 500 "the template left
#: {{REPORT_STATE}} unfilled" after exactly that pairing (t_1b8fe0a4).
RENDER_SLOTS = frozenset({
    "TITLE", "ROBOTS", "STAMP", "MEASUREMENT", "FETCHED_AT", "REPORT_META",
    "REPORT_STATE", "REPORT_LINE", "REPORT_SENTENCE", "REPORT_ACTION",
    "REPORT_AT", "REPORT_TEXT", "ACCESS_CAUSE", "STATE_BLOCK", "HEAD",
    "LAPTOP_ROWS", "MACHINE_ROWS",
})
SLOT_RE = re.compile(r"\{\{([A-Z_]+)\}\}")


def template_slots(template: str) -> set[str]:
    """The slot names a page carries."""
    return set(SLOT_RE.findall(template))


def check_template(path: Path) -> int:
    """Exit 0 when this program fills every slot the page carries.

    install-stack.sh runs this before it copies the pair: a page from one tree
    with a renderer from another is visible here, before either byte lands.
    """
    try:
        template = path.read_text(encoding="utf-8")
    except OSError as error:
        print("verify: cannot read %s: %s" % (path, error), file=sys.stderr)
        return 2
    missing = sorted(template_slots(template) - RENDER_SLOTS)
    if missing:
        print("verify: %s carries %s, which this program does not fill"
              % (path.name, ", ".join("{{%s}}" % name for name in missing)),
              file=sys.stderr)
        return 2
    print("verify: %s, %d slots, all filled"
          % (path.name, len(template_slots(template))))
    return 0


def render(machine: Machine, template: str) -> str:
    """The page, with the card's one state and the machine's own access report.

    The state word is the access report's own verdict (PASS, or OPEN while a
    support grant is live, both pass the five rows; FAIL fails one), so the card
    the machine shows is the check the machine ran. A missing or malformed
    report is the card's ``Report unavailable.`` state with one retry action.
    """
    values = machine.values
    report = machine.access
    if report.get("state") == "ok":
        keep = {"tenant", "machine"}
        report_at = html.escape(report.get("at") or "")
        report_text = html.escape(report.get("text") or "")
        access_cause = ""
        failed_rows = [row for row in machine.rows if row.state == "FAIL"]
        if report.get("verdict") == "FAIL" or failed_rows:
            state, line = "fail", "FAIL"
            sentence, action = FAIL_SENTENCE, FAIL_ACTION
        else:  # PASS, or OPEN (the five access rows still pass)
            state, line = "pass", "PASS"
            sentence, action = PASS_SENTENCE, PASS_ACTION
            # The deck's sign-in sentence is the release page's own bytes,
            # kept only in this state: FAIL says "Do not sign in".
            keep.add("pass")
    else:
        keep = {"tenant", "noaccess"}
        state, line = "unavailable", UNAVAILABLE_LINE
        sentence, action = UNAVAILABLE_SENTENCE, RETRY_ACTION
        report_at = report_text = ""
        if report.get("state") == "bad":
            access_cause = ("The report file on this machine is not in the shape the "
                            "reporter writes. Run it again.")
        else:
            access_cause = ('The machine has not written its access report yet. '
                            '<a href="/verify">Try again</a> in a minute.')
    body = VERIFY_BLOCK_RE.sub(
        lambda match: match.group(2) if match.group(1) in keep else "", template)
    filled: set[str] = set()
    for name, value in (
        ("TITLE", "Verify \u2014 Odile"),
        ("ROBOTS", "noindex"),
        ("STAMP", html.escape(values["stamp"])),
        # The demo page's one-line verifier command carries {{MEASUREMENT}}
        # (deploy/demo-host/apply_demo_public.py), and the card's table shows
        # the same value. Filled here, never left to a second renderer.
        ("MEASUREMENT", html.escape(values.get("measurement") or "unavailable")),
        ("FETCHED_AT", html.escape(values.get("fetched_at") or "unavailable")),
        ("REPORT_META", html.escape(values.get("report_format") or "unavailable")),
        ("REPORT_STATE", state),
        ("REPORT_LINE", line),
        ("REPORT_SENTENCE", html.escape(sentence)),
        ("REPORT_ACTION", action),
        ("REPORT_AT", report_at),
        ("REPORT_TEXT", report_text),
        ("ACCESS_CAUSE", access_cause),
        ("STATE_BLOCK", ""),
        ("HEAD", ""),
        ("LAPTOP_ROWS", "".join(row_html(row) for row in machine.rows
                                if row.tag == "laptop")),
        ("MACHINE_ROWS", "".join(row_html(row) for row in machine.rows
                                 if row.tag == "machine")),
    ):
        filled.add(name)
        body = body.replace("{{%s}}" % name, value)
    if filled != RENDER_SLOTS:
        raise AssertionError("RENDER_SLOTS drifted from render(): %s"
                             % sorted(filled ^ RENDER_SLOTS))
    leftover = sorted(template_slots(body))
    if leftover:
        raise PageError("the template left {{%s}} unfilled" % leftover[0])
    return body


def document(machine: Machine) -> dict:
    groups = [
        {"name": "From your laptop", "tag": "laptop",
         "rows": [row.as_dict() for row in machine.rows if row.tag == "laptop"]},
        {"name": "From the machine", "tag": "machine",
         "rows": [row.as_dict() for row in machine.rows if row.tag == "machine"]},
    ]
    failed = [row.name for row in machine.rows if row.state == "FAIL"]
    return {"schema": 1, "stamp": machine.values["stamp"],
            "state": machine.values["state"],
            "summary": ("PASS \u2014 no row failed" if not failed else
                        "FAIL \u2014 %d row(s): %s" % (len(failed), ", ".join(failed))),
            "groups": groups}


# ---------------------------------------------------------------------------
# serving


class Handler(BaseHTTPRequestHandler):
    root: Path = Path("/")
    luks_dump: Path | None = None
    audit_path: Path | None = None
    support_path: Path | None = None
    access_report: Path | None = None
    audit_cache: AuditCache | None = None
    stamp: datetime | None = None
    template_path: Path = TEMPLATE_PATH
    #: None disables the fresh-tenant gate. The gate is opt-in on purpose:
    #: the tenant's `odile-verify.service` unit passes
    #: `--provisioned-file /etc/odile/provisioned.json` (the installer writes
    #: the unit and the marker), while a host that runs the program without
    #: the flag — the demo host's existing unit, a fixture `--root` — serves
    #: the page with no gate.
    provisioned_file: Path | None = None
    server_version = "odile-verify"
    sys_version = ""

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _machine(self) -> Machine:
        # One Machine per request: collect() fills it in, so two requests must
        # never share one. The audit's answer is the one thing shared, through
        # the cache the server built (a request never runs it twice in a row).
        cached = self.audit_cache.get() if self.audit_cache is not None else None
        return Machine(root=self.root, now=self.stamp or now_utc(),
                       luks_dump=self.luks_dump, audit_program=self.audit_path,
                       support_program=self.support_path,
                       access_report=self.access_report, cached_audit=cached)

    def _send(self, status: int, body: bytes, content_type: str,
              extra_headers: tuple[tuple[str, str], ...] = ()) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in extra_headers:
            self.send_header(name, value)
        self.send_header(
            "Content-Security-Policy",
            # `style-src 'self'` beside `'unsafe-inline'`: the page links the one
            # component sheet at /odile.css (ODL-1049), and a header that omits
            # 'self' blocks it even though the page's own meta allows it — both
            # policies are enforced, so the intersection is what a browser
            # applies. Measured on this page 2026-12-13 (ODL-1051): the sheet
            # never loaded and every field rule fell back to Times New Roman.
            "default-src 'none'; style-src 'self' 'unsafe-inline'; font-src data:; "
            "img-src data:; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.split("?")[0] in ("/", "/verify", "/verify/"):
            # ODL-1123: on a fresh tenant a 200 here means the installer has
            # finished, not merely that Caddy has a certificate. The marker is
            # written after ensure_repo_key and ensure_backup_repo; until it
            # exists answer 503 so neither the recycle wait nor the account
            # queue's readiness probe can record provision_state = ready.
            if self.provisioned_file is not None and not self.provisioned_file.is_file():
                self._send(
                    503,
                    b"The machine is still finishing its install. "
                    b"Try again in a minute.\n",
                    "text/plain; charset=utf-8",
                    extra_headers=(("Retry-After", "15"),),
                )
                return
            try:
                page = render(collect(self._machine()), read_text(self.template_path))
            except PageError as exc:
                self._send(500, ("%s\n" % exc).encode("utf-8"), "text/plain; charset=utf-8")
                return
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path.split("?")[0] == "/health":
            self._send(200, b"ok\n", "text/plain; charset=utf-8")
            return
        self._send(404, b"not found\n", "text/plain; charset=utf-8")

    do_HEAD = do_GET


def serve(machine: Machine, template_path: Path, bind: str, port: int,
          audit_ttl: float = AUDIT_TTL,
          provisioned_file: Path | None = None) -> int:
    if not template_path.is_file():
        print("verify: no template at %s" % template_path, file=sys.stderr)
        return 2
    # One audit answers every request in the window, and the first request does
    # not pay for it: the server reads it once in the background as it starts.
    cache = AuditCache(machine.audit, ttl=audit_ttl)
    threading.Thread(target=cache.get, daemon=True,
                     name="odile-audit-warm").start()
    handler = type("BoundHandler", (Handler,), {
        "root": machine.root, "luks_dump": machine.luks_dump,
        "audit_path": machine.audit_program, "support_path": machine.support_program,
        "access_report": machine.access_report, "audit_cache": cache,
        "stamp": machine.now if machine.now_pinned else None,
        "template_path": template_path,
        "provisioned_file": provisioned_file})
    with ThreadingHTTPServer((bind, port), handler) as server:
        host, chosen = server.server_address[:2]
        print("http://%s:%d/" % (host, chosen), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


# ---------------------------------------------------------------------------
# the command line


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render the machine's own /verify page.")
    parser.add_argument("--root", default="/", help="the machine root (default /)")
    parser.add_argument("--out", help="write the page here (atomic, 0644)")
    parser.add_argument("--json", action="store_true", help="print the rows")
    parser.add_argument("--serve", action="store_true", help="serve the page")
    parser.add_argument("--bind", default="127.0.0.1", help="address to bind")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help="port to bind (default %d)" % DEFAULT_PORT)
    parser.add_argument("--audit", help="the handoff audit program (default %s)" % AUDIT_PROGRAM)
    parser.add_argument("--support", help="the grant program (default %s)" % SUPPORT_PROGRAM)
    parser.add_argument("--luks-dump", help="read this luksDump output instead of a live device")
    parser.add_argument("--access-report", help="the access report to quote (default %s)" % ACCESS_REPORT)
    parser.add_argument("--now", help="pin the provenance clock (ISO-8601 UTC)")
    parser.add_argument("--audit-ttl", type=float, default=AUDIT_TTL,
                        help="seconds one handoff audit answers every request "
                             "under --serve (default %g)" % AUDIT_TTL)
    parser.add_argument("--template", default=str(TEMPLATE_PATH),
                        help="the page template (default %s)" % TEMPLATE_PATH)
    parser.add_argument("--provisioned-file",
                        help="answer 503 on / and /verify until this installer "
                             "completion marker exists; the installed "
                             "odile-verify.service passes %s, and without the "
                             "flag the page has no gate (opt-in)" % PROVISIONED)
    parser.add_argument("--check-template", metavar="PAGE",
                        help="exit 0 when every slot PAGE carries is one this "
                             "program fills; install-stack.sh's guard")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.check_template:
        return check_template(Path(args.check_template).resolve())
    root = Path(args.root).resolve()
    if not root.is_dir():
        print("verify: --root is not a directory: %s" % root, file=sys.stderr)
        return 2
    if args.now:
        stamp = parse_iso(args.now)
        if stamp is None:
            print("verify: --now is not an ISO-8601 UTC time: %s" % args.now, file=sys.stderr)
            return 2
    else:
        stamp = now_utc()
    luks_dump = Path(args.luks_dump).resolve() if args.luks_dump else None
    if luks_dump is not None and not luks_dump.is_file():
        print("verify: --luks-dump does not exist: %s" % luks_dump, file=sys.stderr)
        return 2
    access_path = Path(args.access_report).resolve() if args.access_report else None
    machine = Machine(root=root, now=stamp, luks_dump=luks_dump,
                      audit_program=Path(args.audit) if args.audit else None,
                      support_program=Path(args.support) if args.support else None,
                      access_report=access_path,
                      now_pinned=bool(args.now))
    template_path = Path(args.template).resolve()

    if args.serve:
        # Opt-in gate (ODL-1123 follow-up): only an explicit --provisioned-file
        # gates the page. The tenant's odile-verify.service unit names
        # /etc/odile/provisioned.json, so a fresh tenant stays 503 until the
        # installer writes it; a host whose unit carries no flag (the demo
        # host) and a fixture --root keep serving 200.
        provisioned = (Path(args.provisioned_file).resolve()
                       if args.provisioned_file else None)
        return serve(machine, template_path, args.bind, args.port, args.audit_ttl,
                     provisioned_file=provisioned)
    if not template_path.is_file():
        print("verify: no template at %s" % template_path, file=sys.stderr)
        return 2
    collect(machine)
    if args.json:
        print(json.dumps(document(machine), indent=2, sort_keys=True))
        return 0
    try:
        page = render(machine, read_text(template_path))
    except PageError as exc:
        print("verify: %s" % exc, file=sys.stderr)
        return 2
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(".%s.%d.tmp" % (target.name, os.getpid()))
        temporary.write_text(page, encoding="utf-8")
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
        print("verify: wrote %s (%d bytes)" % (target, len(page)), file=sys.stderr)
        return 0
    sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
