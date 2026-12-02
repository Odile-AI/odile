#!/usr/bin/python3
"""Drain an Odile outbox: submit every queued message once, byte for byte.

The account emails are written as files, not sent by the web process: `app.py`
queues a confirmation at `<outbox>/confirm/<account id>.eml`, the claim path
queues the ready mail at `<outbox>/ready/<slug>.eml`, and a re-point notice at
`<outbox>/repoint/<account id>-<digest>.eml`. Until this tool nothing drained
those files, so the first human tester's confirmation was handed to Postfix by
hand (`/usr/sbin/sendmail -f invite@mail.odile.fyi -t < the .eml`). This is the
one consumer: a root oneshot on a one-minute timer, run over both the
production and the bench outbox.

What it promises
----------------
* **The bytes are the file's.** Each message is submitted from its own bytes,
  opened from the copy under `sent/`, with `-f <its From address>` and `-t` so
  Postfix's `non_smtpd_milters` signs it with OpenDKIM. Nothing is rewritten:
  the From, To, Subject, Date and Message-ID are the producer's.
* **A file is submitted once.** `sendmail(1)` has no idempotency key, so
  exactly-once needs a transaction with the MTA that does not exist. The card's
  fallback is the rule: the file is renamed into `sent/` *before* sendmail is
  invoked, and a receipt is written beside it first. A crash between the move
  and the submission loses one message; it never duplicates one. The receipt's
  `status` says which happened: `claimed` (a run died before recording an
  outcome), `sent`, `failed`, or `unknown` (a previous run's `claimed`, marked
  at the next start). No state is "not queued and unrecorded".
* **A reappearing file is a new queue item.** The producers replace the same
  path atomically when they re-queue (a resent confirmation, a second press of
  the ready mail). Because the consumer only looks at the three queue
  directories, a new file at the same name is sent again; the earlier `sent/`
  copy is kept under a hash-suffixed name instead of being overwritten.
* **A dry run writes nothing.** It lists each message it would submit, with its
  From, recipients and sha256, and exits without creating `sent/` or a lock.

    /usr/bin/python3 tools/outbox_mailer.py --outbox /var/lib/odile/outbox
    /usr/bin/python3 tools/outbox_mailer.py --outbox /var/lib/odile/outbox --apply
    /usr/bin/python3 tools/outbox_mailer.py --outbox /var/lib/odile/outbox \\
        --outbox /var/lib/odile-test/outbox --apply

`--outbox` may repeat. A missing outbox is skipped (the bench outbox is absent
on a host with no bench); a held lock skips that outbox for this run. Exit 0
means every message in the queue was submitted or there was nothing to send;
exit 1 means at least one message was refused or its submission failed, and the
receipt says which.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from email import policy as email_policy
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parseaddr
from pathlib import Path

QUEUES = ("confirm", "ready", "repoint")
DEFAULT_SENDMAIL = "/usr/sbin/sendmail"
LOCK_NAME = ".mailer.lock"
SENT_NAME = "sent"
RECEIPT_SUFFIX = ".json"
# sendmail owns the message once it returns 0; a batch that starts a minute
# apart must never hold the timer's 300 s cap open on one stuck message.
SUBMIT_TIMEOUT = 60


class QueueError(Exception):
    """One queued file cannot be submitted; it stays where it is, loudly."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fsync_dir(path: Path) -> None:
    """Make a rename durable: a crash must not resurrect a file from `sent/`.

    A failure is raised, not swallowed: the submitter only runs after this
    returns, so a directory whose rename cannot be made durable leaves the
    message in `sent/` with a `failed` receipt instead of sending a message a
    reboot could put back in the queue.
    """
    handle = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def write_receipt(path: Path, record: dict) -> None:
    """Replace one receipt atomically; the reader never sees half a JSON line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(str(temporary), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    fsync_dir(path.parent)


def read_receipt(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def message_facts(data: bytes) -> tuple[str, list[str], str]:
    """The envelope sender, a human-readable recipient list, and the id.

    `sendmail -t` takes the recipients from the message itself; this parse is
    for the `-f` argument and the receipt, and it refuses a file `-t` would
    reject anyway (no From, no addressee) before anything moves.
    """
    if not data:
        raise QueueError("the file is empty")
    parsed = BytesHeaderParser(policy=email_policy.compat32).parsebytes(data)
    raw_from = parsed.get("From")
    if not raw_from:
        raise QueueError("no From header")
    _, address = parseaddr(str(raw_from))
    if not address or "@" not in address:
        raise QueueError("the From header carries no address")
    recipients: list[str] = []
    for field in ("To", "Cc", "Bcc"):
        for value in parsed.get_all(field) or []:
            for _, recipient in getaddresses([str(value)]):
                if recipient:
                    recipients.append(recipient)
    if not recipients:
        raise QueueError("no To, Cc or Bcc recipient")
    return address, recipients, str(parsed.get("Message-ID") or "").strip()


def record_path(sent_queue: Path, name: str, value: str) -> Path:
    """A sent copy that never overwrites an earlier one.

    The first send keeps the queue's own name. A re-queued message at the same
    name gets the content hash, and a byte-identical third copy a counter, so
    every send has its own bytes and its own receipt.
    """
    candidate = sent_queue / name
    if not candidate.exists():
        return candidate
    stem, suffix = os.path.splitext(name)
    candidate = sent_queue / ("%s.%s%s" % (stem, value[:12], suffix))
    number = 2
    while candidate.exists():
        candidate = sent_queue / ("%s.%s-%d%s" % (stem, value[:12], number, suffix))
        number += 1
    return candidate


def receipt_of(record: Path) -> Path:
    return record.with_name(record.name + RECEIPT_SUFFIX)


def reconcile(outbox: Path) -> None:
    """Mark a previous run's unfinished claim, so no state is unexplained.

    A receipt is written before the move, so `claimed` on disk at the start of a
    run means the process that claimed it died before recording an outcome: the
    message may or may not have been handed to Postfix. It is never resent; the
    status becomes `unknown` and the runbook says to check the MTA log by
    Message-ID before re-queueing it by hand.
    """
    sent = outbox / SENT_NAME
    if not sent.is_dir():
        return
    for path in sorted(sent.rglob("*" + RECEIPT_SUFFIX)):
        record = read_receipt(path)
        if not record or record.get("status") != "claimed":
            continue
        record["status"] = "unknown"
        record["recovered_at"] = now()
        record["note"] = ("the run that claimed this message died before it "
                          "recorded an outcome; never resent automatically")
        write_receipt(path, record)
        print("outbox %s: %s was claimed by an interrupted run; marked unknown"
              % (outbox, path.relative_to(outbox)), file=sys.stderr)


def acquire(outbox: Path):
    """One consumer per outbox: a second run skips instead of duplicating."""
    path = outbox / LOCK_NAME
    fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    try:
        os.fchmod(fd, 0o600)
    except OSError:
        pass
    return fd


def queued(outbox: Path) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    for queue in QUEUES:
        directory = outbox / queue
        if not directory.is_dir():
            continue
        found.extend((queue, path) for path in sorted(directory.glob("*.eml"))
                     if path.is_file())
    return found


def submit(sendmail: str, record: Path, sender: str) -> subprocess.CompletedProcess:
    with record.open("rb") as handle:
        return subprocess.run(
            [sendmail, "-f", sender, "-t", "-i"],
            stdin=handle,
            capture_output=True,
            text=True,
            timeout=SUBMIT_TIMEOUT,
        )


def drain(outbox: Path, sendmail: str, *, apply: bool) -> tuple[int, int, int]:
    """One outbox. Returns (sent, failed, refused); writes only when applying."""
    items = queued(outbox)
    if not items:
        print("outbox %s: nothing to send" % outbox)
        return 0, 0, 0
    sent = failed = refused = 0
    for queue, source in items:
        relative = source.relative_to(outbox)
        try:
            data = source.read_bytes()
            sender, recipients, message_id = message_facts(data)
        except (OSError, QueueError) as error:
            print("refused %s: %s (left in the queue)"
                  % (relative, error), file=sys.stderr)
            refused += 1
            continue
        value = digest(data)
        if not apply:
            print("would send %s  from %s  to %s  sha256 %s"
                  % (relative, sender, ", ".join(recipients), value))
            continue

        sent_queue = outbox / SENT_NAME / queue
        sent_queue.mkdir(parents=True, exist_ok=True)
        try:
            sent_queue.chmod(0o700)
        except OSError:
            pass
        record = record_path(sent_queue, source.name, value)
        receipt_path = receipt_of(record)
        entry = {
            "status": "claimed",
            "queue": queue,
            "source": str(relative),
            "record": str(record.relative_to(outbox)),
            "sha256": value,
            "size": len(data),
            "from": sender,
            "to": recipients,
            "message_id": message_id,
            "sendmail": sendmail,
            "at": now(),
        }
        # The receipt goes first and the move second: after the move the file
        # has a record, so a crash cannot leave it unsent and unrecorded.
        write_receipt(receipt_path, entry)
        try:
            os.replace(source, record)
            fsync_dir(record.parent)
        except OSError as error:
            entry["status"] = "failed"
            entry["failed_at"] = now()
            entry["error"] = "could not move the file into %s: %s" % (SENT_NAME, error)
            write_receipt(receipt_path, entry)
            print("failed %s: %s" % (relative, entry["error"]), file=sys.stderr)
            failed += 1
            continue
        fsync_dir(record.parent)

        # The producer replaces its path atomically, so the move can carry a
        # newer complete message than the bytes read above. Bind the receipt to
        # what is actually on disk, then submit exactly those bytes.
        try:
            on_disk = record.read_bytes()
            if digest(on_disk) != value:
                data = on_disk
                value = digest(data)
                sender, recipients, message_id = message_facts(data)
                entry.update({"sha256": value, "size": len(data), "from": sender,
                              "to": recipients, "message_id": message_id})
                write_receipt(receipt_path, entry)
        except (OSError, QueueError) as error:
            entry["status"] = "failed"
            entry["failed_at"] = now()
            entry["error"] = "the moved file could not be read back: %s" % error
            write_receipt(receipt_path, entry)
            print("failed %s: %s" % (relative, entry["error"]), file=sys.stderr)
            failed += 1
            continue

        try:
            proc = submit(sendmail, record, sender)
            outcome = "sent" if proc.returncode == 0 else "failed"
            entry["status"] = outcome
            entry["exit"] = proc.returncode
            entry[outcome + "_at"] = now()
            if proc.stderr.strip():
                entry["stderr"] = proc.stderr.strip()[:2000]
        except (OSError, subprocess.TimeoutExpired) as error:
            outcome = "failed"
            entry["status"] = outcome
            entry["failed_at"] = now()
            entry["error"] = str(error)[:2000]
        write_receipt(receipt_path, entry)
        if outcome == "sent":
            sent += 1
            print("sent %s -> %s  from %s  to %s  sha256 %s"
                  % (relative, entry["record"], sender, ", ".join(recipients), value))
        else:
            failed += 1
            detail = entry.get("stderr") or entry.get("error") or ""
            print("failed %s -> %s (exit %s) %s"
                  % (relative, entry["record"], entry.get("exit", "?"), detail),
                  file=sys.stderr)
    print("outbox %s: %d sent, %d failed, %d refused"
          % (outbox, sent, failed, refused))
    return sent, failed, refused


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Submit every queued outbox message once, byte for byte.")
    parser.add_argument("--outbox", action="append", required=True, metavar="DIR",
                        help="an outbox root (repeatable); confirm/, ready/ and "
                             "repoint/ are drained")
    parser.add_argument("--apply", action="store_true",
                        help="submit and move; without it the run is a dry run")
    parser.add_argument("--sendmail", default=DEFAULT_SENDMAIL, metavar="PATH",
                        help="the submission program (default %s)" % DEFAULT_SENDMAIL)
    args = parser.parse_args(argv)

    totals = [0, 0, 0]
    for raw in args.outbox:
        outbox = Path(raw).expanduser()
        if not outbox.is_dir():
            print("outbox %s: absent (skipped)" % outbox)
            continue
        lock = None
        if args.apply:
            lock = acquire(outbox)
            if lock is None:
                print("outbox %s: another run holds the lock (skipped)" % outbox)
                continue
            reconcile(outbox)
        try:
            counts = drain(outbox, args.sendmail, apply=args.apply)
        finally:
            if lock is not None:
                try:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                finally:
                    os.close(lock)
        totals = [left + right for left, right in zip(totals, counts)]
    return 1 if totals[1] or totals[2] else 0


if __name__ == "__main__":
    sys.exit(main())
