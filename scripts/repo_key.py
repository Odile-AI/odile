#!/usr/bin/python3
"""The machine's own store for the restic repository password (v3.13).

Before v3.13 the password lived in ``/etc/odile/recovery.txt`` — the file the
user downloaded and kept.  The card that removes the file
(``docs/architecture/ADR-backup.md`` v3.13) leaves the machine still needing the
key for every nightly run, so it lives here instead: **one root-only file, one
line of meaning, no grammar**.  It is not a recovery file: it carries no tenant,
no repository URL, no host key, no certificate, no read-only key and no
instructions, and no page ever serves it.

The file is JSON because a rekey needs two keys at once:

    {"version": 1, "current": "<the key restic opens today>",
     "pending": null, "written": "2026-12-08T12:00:00Z"}

**Why a file of its own and not the first-visit state.**  The state at
``/etc/odile/first-visit.json`` already holds the sign-in hash and the recovery
code's hash, and v3.12 proposed ``repo_key``/``pending_repo_key`` there.  But the
state has **two writers**: the page writes it under an ``flock``, and
``scripts/heartbeat.py recovery`` rewrites it after HQ acknowledges a push
*without* that lock.  A lost update in that read-modify-write would drop the one
secret that opens the backup, and nothing could derive it again — the machine
holds only ``hash(code)``.  A file with one writer class (the key moments:
first visit, replace, reset, rebuild) cannot lose the key to a push
acknowledgement.

**Why ``pending``.**  The rekey order is persist, prove, then promote
(ADR-backup §7.2): a crash after ``restic key passwd`` and before the commit
must leave a retry able to converge.  ``pending`` is the new key written before
restic runs; ``current`` is what the nightly run reads.  A backup run never
reads ``pending``.  If a rekey dies, the next attempt tries ``current`` and
``pending`` as the old key — one of them is live — and promotes on success.

**Precedence, stated once.**  A machine that has not migrated still has the
legacy recovery file.  ``choose(current, legacy)`` is the one rule: the key
file's ``current`` wins, the legacy file's ``Backup password:`` line is read
only when the key file has no key, and neither is an error naming both.  Once
the migration rekey proves, the legacy file is deleted; the key file is the only
place the key lives.

Pure standard library; the only I/O is the one path this module writes and
reads.

    /usr/bin/python3 -m unittest tests.test_repo_key -v
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

DEFAULT_KEY_FILE = "/etc/odile/repo-key"
DEFAULT_LEGACY_FILE = "/etc/odile/recovery.txt"
SCHEMA = 1
# The install password is 32 alphanumeric characters and the derived key P is
# 52 base32 characters; the floor is the same one backup.py's reader uses.
MIN_KEY = 16
MAX_KEY = 1024


class KeyFileError(ValueError):
    """The key file exists but is not one this module will read."""


class KeyMissing(Exception):
    """No key file and no legacy password: a machine that has not been keyed."""


class KeyFile(NamedTuple):
    current: str
    pending: str | None
    written: str


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _valid(key: object) -> bool:
    return (isinstance(key, str) and MIN_KEY <= len(key) <= MAX_KEY
            and not any(char.isspace() for char in key))


def read(path: str | Path) -> KeyFile:
    """The file's keys; anything that is not this shape is refused loudly."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise KeyFileError(f"{path} is not JSON: {exc}") from None
    if not isinstance(document, dict):
        raise KeyFileError(f"{path} is not a JSON object")
    if document.get("version") != SCHEMA:
        raise KeyFileError(f"{path} has version {document.get('version')!r}; "
                        f"this program reads {SCHEMA}")
    current = document.get("current")
    if not _valid(current):
        raise KeyFileError(f"{path} carries no usable current key")
    pending = document.get("pending")
    if pending is not None and not _valid(pending):
        raise KeyFileError(f"{path} carries an unusable pending key")
    written = document.get("written")
    if not isinstance(written, str) or not written:
        written = ""
    return KeyFile(str(current), str(pending) if pending is not None else None, written)


def write(path: str | Path, current: str, pending: str | None = None) -> None:
    """Write 0600 through a sibling temp file; never leave a half key file."""
    if not _valid(current):
        raise KeyFileError("refusing to write a current key that is not 16-1024 "
                        "non-space characters")
    if pending is not None and not _valid(pending):
        raise KeyFileError("refusing to write a pending key that is not 16-1024 "
                        "non-space characters")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({
        "version": SCHEMA,
        "current": current,
        "pending": pending,
        "written": utc_now(),
    }, indent=2, sort_keys=True) + "\n"
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(target.parent),
        prefix=target.name + ".", suffix=".tmp", delete=False)
    try:
        with handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, target)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def current_key(path: str | Path) -> str:
    """The key the nightly run reads; ``pending`` is never returned."""
    return read(path).current


def promote(path: str | Path) -> str:
    """Make ``pending`` the current key; a no-op when there is none.

    Called only after restic has proved the pending key opens the repository.
    Returns the key that is now current.
    """
    keys = read(path)
    if keys.pending is None:
        return keys.current
    write(path, keys.pending, pending=None)
    return keys.pending


def choose(current: str | None, legacy: str | None) -> tuple[str, str]:
    """``(password, source)`` — the key file wins over the legacy file.

    The precedence is one sentence (ADR-backup §5): the key file's ``current``
    is the machine's key; the legacy ``Backup password:`` line is read only on
    a machine that has not migrated.  ``source`` is ``"key-file"`` or
    ``"recovery-file"`` so a log line can say which one opened the repository
    without printing either.
    """
    if current:
        return current, "key-file"
    if legacy:
        return legacy, "recovery-file"
    raise KeyMissing(
        "no repository key: %s has no key and no legacy recovery file carries "
        "one" % DEFAULT_KEY_FILE)
