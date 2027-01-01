#!/usr/bin/python3
"""The outbox mailer: one consumer, one send per file, bytes unchanged.

`tools/outbox_mailer.py` is the consumer the queue never had. `app.py`'s
`queue_confirm` and `odilectl.claim`'s ready mail write `.eml` files under
`<outbox>/{confirm,ready,repoint}/`; until this card nothing submitted them, and
the first human tester's mail was handed to Postfix by hand. These tests pin the
three promises that make the hand-over safe:

* the bytes a fake sendmail receives are the bytes on disk, compared by sha256,
  for a plain confirmation and for the multipart ready message with its
  recovery-kit attachment;
* a file is submitted once: a second run sends nothing, a re-queued file (the
  same path written again, as a resent confirmation does) is sent again, and a
  run killed between the move and the post-send record is never re-sent;
* a dry run lists what it would send and writes nothing.

The once-only rule is the card's fallback, made explicit: the file is moved
into `sent/` (with a receipt claiming it) *before* sendmail is invoked, so a
crash can lose a message but can never duplicate one. `AnInterruptedRun` below
proves both halves: sendmail observes an empty queue, and a run killed before its
outcome is recorded leaves the file in `sent/`, its receipt at `claimed`, and no
second submission.

Medium tests: a real subprocess, real files, and a fake sendmail that records
its stdin. No network, no Postfix, no database.

    /usr/bin/python3 -m unittest tests.test_outbox_mailer -v
"""

from __future__ import annotations

import email
import fcntl
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from email import policy as email_policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from tests import test_suite_isolation  # noqa: E402
except ImportError:  # pragma: no cover - run as `python tests/test_outbox_mailer.py`
    import test_suite_isolation  # noqa: E402

import odilectl.claim as claim  # noqa: E402

TOOL = ROOT / "tools" / "outbox_mailer.py"
PYTHON = "/usr/bin/python3"
FROM = "Odile <invite@mail.odile.fyi>"
MEASUREMENT = "ab" * 48
FAKE = """#!/usr/bin/python3
import json, os, pathlib, sys

root = pathlib.Path(os.environ["FAKE_SENDMAIL_ROOT"])
root.mkdir(parents=True, exist_ok=True)
argv = sys.argv[1:]
(root / "argv.jsonl").open("a", encoding="utf-8").write(json.dumps(argv) + "\\n")
queue = pathlib.Path(os.environ["FAKE_OUTBOX"])
seen = {
    "argv": argv,
    # The fd sendmail was handed is the copy under sent/: the move precedes the
    # submission, which is the whole of the once-only rule.
    "stdin": os.readlink("/proc/self/fd/0") if os.path.exists("/proc/self/fd/0") else "",
    "queued": sorted(str(p.relative_to(queue)) for p in queue.rglob("*.eml")
                     if "sent" not in p.parts),
    "sent": sorted(str(p.relative_to(queue)) for p in (queue / "sent").rglob("*.eml"))
           if (queue / "sent").is_dir() else [],
}
(root / "seen.jsonl").open("a", encoding="utf-8").write(json.dumps(seen) + "\\n")
if os.environ.get("FAKE_SENDMAIL_KILL_BEFORE_READ") == "1":
    os.kill(os.getppid(), 9)
    sys.exit(0)
data = sys.stdin.buffer.read()
received = root / "received"
received.mkdir(exist_ok=True)
number = len(list(received.glob("*.eml"))) + 1
(received / ("%03d.eml" % number)).write_bytes(data)
if os.environ.get("FAKE_SENDMAIL_KILL_AFTER_READ") == "1":
    os.kill(os.getppid(), 9)
    sys.exit(0)
sys.exit(int(os.environ.get("FAKE_SENDMAIL_EXIT", "0")))
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def confirmation(to: str, token: str, *, subject: str = "Confirm your email address") -> bytes:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(idstring="odile-confirm.test", domain="odile.fyi")
    message.set_content(
        "Hello,\n\nOpen this link to confirm your address:\n\n"
        "https://test.odile.fyi/confirm?t=%s\n\n— Odile\n" % token
    )
    return message.as_bytes()


def stage_ready(outbox: pathlib.Path, slug: str, to: str) -> pathlib.Path:
    """The claim's shape: the kit is staged, then the ready mail is built.

    `queue_ready_email` attaches `<outbox>/ready/<slug>-recovery-kit.txt`
    when it exists (the claim writes it before the machine reports), so a
    fixture that wants the multipart message stages the kit first.
    """
    (outbox / "ready" / ("%s-recovery-kit.txt" % slug)).write_text(
        "ODILE RECOVERY KIT — %s\n\nmachine: odl-test01\n" % slug, encoding="utf-8")
    return claim.queue_ready_email(
        outbox, slug=slug, to=to, url="https://%s.test.odile.fyi" % slug,
        measurement=MEASUREMENT, at=1796190000)


def receipt(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class MailerBase(unittest.TestCase):
    """A throwaway outbox, a fake sendmail, and the committed tool."""

    def setUp(self) -> None:
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="odile-mailer-unit-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.outbox = self.root / "outbox"
        for queue in ("confirm", "ready", "repoint"):
            (self.outbox / queue).mkdir(parents=True)
        self.fake_root = self.root / "fake"
        self.fake_root.mkdir()
        self.sendmail = self.root / "sendmail"
        self.sendmail.write_text(FAKE, encoding="utf-8")
        self.sendmail.chmod(0o755)
        self.env = dict(os.environ)
        self.env.update({"FAKE_SENDMAIL_ROOT": str(self.fake_root),
                         "FAKE_OUTBOX": str(self.outbox)})
        for name in ("FAKE_SENDMAIL_KILL_BEFORE_READ", "FAKE_SENDMAIL_KILL_AFTER_READ",
                     "FAKE_SENDMAIL_EXIT"):
            self.env.pop(name, None)

    def run_tool(self, *args: str, env: dict | None = None,
                 outbox: pathlib.Path | None = None) -> subprocess.CompletedProcess:
        command = [PYTHON, str(TOOL), "--outbox", str(outbox or self.outbox),
                   "--sendmail", str(self.sendmail), *args]
        return subprocess.run(command, capture_output=True, text=True,
                              env=env or self.env, timeout=60)

    def received(self) -> list[bytes]:
        return [path.read_bytes() for path in
                sorted((self.fake_root / "received").glob("*.eml"))]

    def argv(self) -> list[list[str]]:
        path = self.fake_root / "argv.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def seen(self) -> list[dict]:
        path = self.fake_root / "seen.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def receipts(self, queue: str = "confirm") -> list[pathlib.Path]:
        return sorted((self.outbox / "sent" / queue).glob("*.json"))


class DryRunTests(MailerBase):
    def test_a_dry_run_lists_both_messages_and_writes_nothing(self) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        stage_ready(self.outbox, "odl-test01", "b@example.com")
        before = {path: sha256(path.read_bytes()) for path in self.outbox.rglob("*")
                  if path.is_file()}
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("confirm/11.eml", result.stdout)
        self.assertIn("ready/odl-test01.eml", result.stdout)
        self.assertEqual(self.argv(), [], "a dry run invoked sendmail")
        self.assertFalse((self.outbox / "sent").exists(), "a dry run wrote sent/")
        after = {path: sha256(path.read_bytes()) for path in self.outbox.rglob("*")
                 if path.is_file()}
        self.assertEqual(before, after)
        self.assertTrue((self.outbox / "confirm" / "11.eml").is_file())


class SubmitTests(MailerBase):
    def test_apply_submits_both_messages_byte_for_byte_and_moves_them(self) -> None:
        plain = confirmation("a@example.com", "c" * 64)
        queued_confirm = self.outbox / "confirm" / "11.eml"
        queued_confirm.write_bytes(plain)
        ready = stage_ready(self.outbox, "odl-test01", "b@example.com")
        queued_ready = self.outbox / "ready" / "odl-test01.eml"
        ready_bytes = queued_ready.read_bytes()
        self.assertEqual(sha256(ready_bytes), sha256(ready.read_bytes()))
        # The ready message is the multipart one: the kit rides as an attachment.
        parsed = email.message_from_bytes(queued_ready.read_bytes())
        attachments = [part for part in parsed.walk() if part.get_filename()]
        self.assertEqual(len(attachments), 1)
        self.assertTrue((attachments[0].get_filename() or "").endswith("-recovery-kit.txt"))

        result = self.run_tool("--apply")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

        received = self.received()
        self.assertEqual(len(received), 2, "one message per queued file")
        # Match by Message-ID, so a change in sort order cannot pair the wrong
        # bytes: each received copy hashes equal to the queued file it came from.
        expected = {email.message_from_bytes(plain)["Message-ID"]: sha256(plain),
                    email.message_from_bytes(ready_bytes)["Message-ID"]:
                        sha256(ready_bytes)}
        for data in received:
            self.assertEqual(sha256(data), expected[email.message_from_bytes(data)["Message-ID"]])
        self.assertEqual(sorted(expected.values()), sorted(sha256(data) for data in received))

        calls = self.argv()
        self.assertEqual(len(calls), 2)
        for args in calls:
            self.assertEqual(args[:2], ["-f", "invite@mail.odile.fyi"])
            self.assertIn("-t", args)
        self.assertFalse(queued_confirm.exists())
        self.assertFalse(queued_ready.exists())
        self.assertTrue((self.outbox / "sent" / "confirm" / "11.eml").is_file())
        self.assertTrue((self.outbox / "sent" / "ready" / "odl-test01.eml").is_file())
        for path in self.receipts():
            record = receipt(path)
            self.assertEqual(record["status"], "sent", record)
            self.assertEqual(record["from"], "invite@mail.odile.fyi")
            self.assertEqual(record["sendmail"], str(self.sendmail))
        # The move precedes the submission: sendmail's stdin is the copy under
        # sent/, not the queue file.
        for observation in self.seen():
            opened = pathlib.Path(observation["stdin"]).relative_to(self.outbox)
            self.assertEqual(opened.parts[0], "sent", observation)
            self.assertIn(str(opened), observation["sent"])
            self.assertNotIn(str(opened), observation["queued"])

    def test_a_second_run_sends_nothing_and_exits_zero(self) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        first = self.run_tool("--apply")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_tool("--apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("nothing to send", second.stdout)
        self.assertEqual(len(self.argv()), 1, "the second run submitted a message again")

    def test_a_requeued_file_is_sent_again(self) -> None:
        source = self.outbox / "confirm" / "11.eml"
        first_bytes = confirmation("a@example.com", "c" * 64)
        source.write_bytes(first_bytes)
        self.assertEqual(self.run_tool("--apply").returncode, 0)
        # A resent confirmation writes the same path with a fresh token; its
        # reappearance is a new queue item, not the one already sent.
        second_bytes = confirmation("a@example.com", "d" * 64)
        source.write_bytes(second_bytes)
        result = self.run_tool("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.argv()), 2)
        sent = sorted((self.outbox / "sent" / "confirm").glob("*.eml"))
        self.assertEqual(len(sent), 2, "the first sent copy was overwritten")
        self.assertEqual({sha256(path.read_bytes()) for path in sent},
                         {sha256(first_bytes), sha256(second_bytes)})

    def test_a_failed_send_is_recorded_and_never_retried(self) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        env = dict(self.env, FAKE_SENDMAIL_EXIT="75")
        first = self.run_tool("--apply", env=env)
        self.assertEqual(first.returncode, 1, first.stdout + first.stderr)
        self.assertFalse((self.outbox / "confirm" / "11.eml").exists())
        [record_path] = self.receipts()
        record = receipt(record_path)
        self.assertEqual(record["status"], "failed", record)
        self.assertEqual(record["exit"], 75)
        second = self.run_tool("--apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("nothing to send", second.stdout)
        self.assertEqual(len(self.argv()), 1, "a failed submission was retried")


class InterruptedRunTests(MailerBase):
    """The accepted crash case: a message may be lost, never sent twice."""

    def send_once_and_die(self, variable: str) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        env = dict(self.env)
        env[variable] = "1"
        killed = self.run_tool("--apply", env=env)
        self.assertEqual(killed.returncode, -9, killed.stdout + killed.stderr)
        # The move is the record: the queue is empty and the copy is in sent/.
        self.assertFalse((self.outbox / "confirm" / "11.eml").exists())
        [sent] = list((self.outbox / "sent" / "confirm").glob("*.eml"))
        [record_path] = self.receipts()
        self.assertEqual(receipt(record_path)["status"], "claimed",
                         "the receipt must precede the move and the submission")
        # A second run marks the interrupted claim and sends nothing.
        second = self.run_tool("--apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("nothing to send", second.stdout)
        self.assertEqual(receipt(record_path)["status"], "unknown")
        self.assertEqual(len(self.argv()), 1, "the interrupted file was sent twice")
        self.assertTrue(sent.is_file())

    def test_a_run_killed_after_submission_never_resends(self) -> None:
        self.send_once_and_die("FAKE_SENDMAIL_KILL_AFTER_READ")
        self.assertEqual(len(self.received()), 1, "sendmail never read the message")

    def test_a_run_killed_before_submission_never_duplicates(self) -> None:
        self.send_once_and_die("FAKE_SENDMAIL_KILL_BEFORE_READ")
        self.assertEqual(self.received(), [], "the fake never reached stdin")
        [sent] = list((self.outbox / "sent" / "confirm").glob("*.eml"))
        self.assertTrue(sent.is_file(), "the accepted crash case loses the file, in sent/")


class QueueShapeTests(MailerBase):
    def test_only_the_three_named_directories_are_drained(self) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        (self.outbox / "change").mkdir()
        (self.outbox / "change" / "11-old.eml").write_bytes(confirmation("a@example.com", "e" * 64))
        (self.outbox / "stray.eml").write_bytes(confirmation("a@example.com", "f" * 64))
        result = self.run_tool("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.argv()), 1)
        self.assertTrue((self.outbox / "change" / "11-old.eml").is_file())
        self.assertTrue((self.outbox / "stray.eml").is_file())

    def test_a_message_without_a_from_is_left_queued_and_the_run_fails(self) -> None:
        broken = EmailMessage()
        broken["To"] = "a@example.com"
        broken["Subject"] = "No sender"
        (self.outbox / "confirm" / "11.eml").write_bytes(broken.as_bytes())
        result = self.run_tool("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("From", result.stderr)
        self.assertTrue((self.outbox / "confirm" / "11.eml").is_file())
        self.assertEqual(self.argv(), [])

    def test_a_missing_outbox_is_skipped(self) -> None:
        result = self.run_tool("--apply", outbox=self.root / "no-such-outbox")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("absent", result.stdout)

    def test_a_lock_holder_makes_a_second_run_skip(self) -> None:
        (self.outbox / "confirm" / "11.eml").write_bytes(confirmation("a@example.com", "c" * 64))
        lock = (self.outbox / ".mailer.lock").open("w")
        self.addCleanup(lock.close)
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = self.run_tool("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("another run holds the lock", result.stdout)
        self.assertEqual(self.argv(), [])
        self.assertTrue((self.outbox / "confirm" / "11.eml").is_file())


class DeploymentTests(unittest.TestCase):
    """The committed units and the deploy lines, as the card states them."""

    SERVICE = ROOT / "deploy" / "mailer" / "odile-mailer.service"
    TIMER = ROOT / "deploy" / "mailer" / "odile-mailer.timer"
    DEPLOY = ROOT / "scripts" / "deploy.sh"

    def test_the_service_is_a_root_oneshot_after_postfix_with_a_300s_cap(self) -> None:
        text = self.SERVICE.read_text(encoding="utf-8")
        for line in ("Type=oneshot", "User=root", "After=postfix.service",
                     "TimeoutStartSec=300", "WorkingDirectory=/opt/odile"):
            self.assertIn(line, text)
        start = [line for line in text.splitlines()
                 if line.startswith("ExecStart=") and "outbox_mailer.py" in line]
        self.assertEqual(len(start), 1, "one ExecStart runs the mailer")
        self.assertIn("--apply", start[0])
        self.assertIn("/var/lib/odile/outbox", start[0])
        self.assertIn("/var/lib/odile-test/outbox", start[0])
        writable = next(line for line in text.splitlines()
                        if line.startswith("ReadWritePaths="))
        self.assertIn("/var/lib/odile", writable)
        self.assertIn("-/var/lib/odile-test", writable)
        self.assertIn("/var/spool/postfix", writable)

    def test_the_timer_runs_every_minute_and_catches_up_after_boot(self) -> None:
        text = self.TIMER.read_text(encoding="utf-8")
        self.assertIn("Persistent=true", text)
        self.assertIn("Unit=odile-mailer.service", text)
        self.assertIn("WantedBy=timers.target", text)
        calendar = next(line for line in text.splitlines()
                        if line.startswith("OnCalendar="))
        self.assertIn(calendar.split("=", 1)[1].strip(), ("*-*-* *:*:00", "minutely"))

    def test_the_deploy_installs_enables_and_ticks_the_mailer(self) -> None:
        lines = self.DEPLOY.read_text(encoding="utf-8").splitlines()
        installs = [line for line in lines if line.strip().startswith("install ")
                    and "deploy/mailer/" in line]
        self.assertTrue(any("odile-mailer.service" in line for line in installs))
        self.assertTrue(any("odile-mailer.timer" in line for line in installs))
        enable = next((index for index, line in enumerate(lines)
                       if "systemctl enable --now odile-mailer.timer" in line), None)
        start = next((index for index, line in enumerate(lines)
                      if "systemctl start odile-mailer.service" in line), None)
        self.assertIsNotNone(enable, "deploy.sh never enables the mailer timer")
        self.assertIsNotNone(start, "deploy.sh never runs one mailer tick")
        assert enable is not None and start is not None
        self.assertLess(enable, start)
        self.assertTrue(any("journalctl" in line and "odile-mailer.service" in line
                            for line in lines[start:start + 4]),
                        "the deploy must show the tick's own line")


if __name__ == "__main__":
    unittest.main()
