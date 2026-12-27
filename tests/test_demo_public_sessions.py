"""The demo keeps a judge's session — no prune, no seed rewrite, no caps.

t_ee5aac66 (Savio, 2026-11-13): *"they are free to make changes, can see past
sessions, no unexpected reverts / locks / deletes, etc.; simply that this is a
shared instance."*

The apply program is pure Python, so the behaviour is tested here directly:
the seed's content is written once and never again (a stale persisted model
route is migrated on a warm move), the receipt belongs to the seed, and the
config's turn and session limits are the owner's (the demo writes none).
The CLI surface is tested too: `--tune` and `--keep-hash` existed only for the
deleted boot re-assert.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPLY = ROOT / "deploy" / "demo-host" / "apply_demo_public.py"
CHECK = ROOT / "deploy" / "demo-host" / "check_demo_public.py"
CHECK_HOST = ROOT / "deploy" / "demo-host" / "check_demo_host.sh"
CONSOLE = ROOT / "deploy" / "demo-host" / "tenant_console.py"


def console_module():
    """Load tenant_console once, under a name of its own.

    `check_demo_public.py` imports `tenant_console` when `check_module()`
    runs; a second module object keeps this file's monkeypatching of `fetch`
    away from any other test's.
    """
    name = "odile_tenant_console_lifecycle"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, CONSOLE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def apply_module():
    spec = importlib.util.spec_from_file_location("odile_apply_sessions", APPLY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def check_module():
    spec = importlib.util.spec_from_file_location("odile_check_public", CHECK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def host_report_fields(report: dict) -> str:
    """Run check_demo_host.sh's own field generator over one report object.

    The text is cut from the script, not copied: a copy would keep passing
    after the script's generator and its case arms drifted apart (round 2).
    """
    text = CHECK_HOST.read_text(encoding="utf-8")
    marker = """FIELDS=$(REPORT="$REPORT" python3 - <<'PY'"""
    start = text.index(marker)
    start = text.index("\n", start) + 1
    end = text.index("\nPY\n)", start)
    source = text[start:end]
    out = subprocess.run([sys.executable, "-c", source],
                         env=dict(os.environ, REPORT=json.dumps(report)),
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def meter_verdict(fields: str) -> str:
    """The check's meter case arm, run against one ``FIELDS`` line: ok or bad."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    hit = text.index('*"meter_object=False"*')
    start = text.rindex('case "$FIELDS" in', 0, hit)
    end = text.index("\nesac", hit)
    block = text[start:end]
    script = ("ok() { echo ok; }\n"
              "bad() { echo bad; }\n"
              f"FIELDS={shlex.quote(fields)}\n{block}\nesac\n")
    out = subprocess.run(["/bin/bash", "-c", script], capture_output=True,
                         text=True, check=True)
    return out.stdout.strip()


def provider_verdict(fields: str) -> str:
    """The check's provider-row case arm, run against one ``FIELDS`` line.

    Since ODL-1084 the demo's config names the in-process ``near-e2ee``
    provider, and ``apply_demo_public.py --report`` prints ``model.provider``
    as the row's name; the arm must accept exactly that label and keep failing
    the retired ``Near AI`` row (or any other).
    """
    text = CHECK_HOST.read_text(encoding="utf-8")
    hit = text.index('*"provider=near-e2ee')
    start = text.rindex('case "$FIELDS" in', 0, hit)
    end = text.index("\nesac", hit)
    block = text[start:end]
    script = ("ok() { echo ok; }\n"
              "bad() { echo bad; }\n"
              f"FIELDS={shlex.quote(fields)}\n{block}\nesac\n")
    out = subprocess.run(["/bin/bash", "-c", script], capture_output=True,
                         text=True, check=True)
    return out.stdout.strip()


class SeedTests(unittest.TestCase):
    """The seed is a row plus two messages plus a receipt, written once.

    Its title, flags, messages and receipt are the owner's after that; only a
    stale persisted model route is migrated (SeedRouteMigrationTests).
    """

    def setUp(self) -> None:
        self.module = apply_module()
        self.con = self.module.sqlite3.connect(":memory:")
        self.con.executescript(self.module.SCHEMA)
        self.addCleanup(self.con.close)

    def messages(self) -> int:
        return self.con.execute("SELECT count(*) FROM messages WHERE session_id = ?",
                                (self.module.SESSION_ID,)).fetchone()[0]

    def test_the_seed_title_is_owned_by_the_user_not_the_llm_titler(self) -> None:
        """Hermes's titler overwrites a lower provenance on the first turn.

        Measured on the 1-vCPU Nano (ODL-1078): the seed was written with
        `title_source` `seed`, which Hermes does not know and ranks below
        `llm`, so the first check turn replaced "Start here — Odile demo"
        with the turn's own answer (`Seed-…`). `user` is Hermes's highest title authority
        (TitleSource.USER; its llm write is refused on a row that ranks at or
        above it), so the seed's title survives every later turn.
        """
        self.module.insert_seed(self.con, 1000.0, "Welcome.\n")
        title, source = self.con.execute(
            "SELECT title, title_source FROM sessions WHERE id = ?",
            (self.module.SESSION_ID,)).fetchone()
        self.assertEqual(title, self.module.SESSION_TITLE)
        self.assertEqual(source, "user", "the seed's title must outrank Hermes's llm titler")
        self.assertNotEqual(source, "seed", "an unknown provenance ranks below llm and gets overwritten")

    def test_a_fresh_database_gets_the_seed_and_its_receipt(self) -> None:
        self.assertTrue(self.module.insert_seed(self.con, 1000.0, "Welcome.\n"))
        self.assertTrue(self.module.receipt(self.con, 1000.0))
        row = self.con.execute("SELECT title, pinned, message_count FROM sessions"
                               " WHERE id = ?", (self.module.SESSION_ID,)).fetchone()
        self.assertEqual(row, (self.module.SESSION_TITLE, 1, 2))
        self.assertEqual(self.messages(), 2)

    def test_an_existing_seed_is_never_rewritten(self) -> None:
        self.module.insert_seed(self.con, 1000.0, "Welcome.\n")
        self.module.receipt(self.con, 1000.0)
        # A judge renames, unpins and archives it, and a later turn appends.
        self.con.execute("UPDATE sessions SET title = 'a judge renamed this', pinned = 0,"
                         " archived = 1, message_count = 5 WHERE id = ?",
                         (self.module.SESSION_ID,))
        self.con.execute("INSERT INTO messages (session_id, role, content, timestamp,"
                         " message_uid, active, compacted, display_order)"
                         " VALUES (?,?,?,?,?,?,?,?)",
                         (self.module.SESSION_ID, "assistant", "a later turn", 1500.0,
                          "uid", 1, 0, 3))
        receipt_key = self.module.RECEIPT_PREFIX + self.module.SESSION_ID
        before = self.con.execute("SELECT value FROM state_meta WHERE key = ?",
                                  (receipt_key,)).fetchone()[0]

        self.assertFalse(self.module.insert_seed(self.con, 2000.0, "Welcome.\n"))
        self.assertFalse(self.module.receipt(self.con, 2000.0))

        row = self.con.execute("SELECT title, pinned, archived, message_count FROM sessions"
                               " WHERE id = ?", (self.module.SESSION_ID,)).fetchone()
        self.assertEqual(row, ("a judge renamed this", 0, 1, 5))
        self.assertEqual(self.messages(), 3)
        self.assertEqual(self.con.execute("SELECT value FROM state_meta WHERE key = ?",
                                          (receipt_key,)).fetchone()[0], before)

    def test_a_recreated_seed_lifts_its_deletion_tombstone(self) -> None:
        """A delete writes a tombstone; a re-created seed that keeps it cannot answer."""
        tombstone = self.module.RETIRED_PREFIX + self.module.SESSION_ID
        self.module.insert_seed(self.con, 1000.0, "Welcome.\n")
        self.con.execute("INSERT INTO state_meta (key, value) VALUES (?, ?)",
                         (tombstone, '{"retired_at": 1, "own": true}'))
        self.assertTrue(self.module.clear_seed_tombstone(self.con))
        self.assertFalse(self.module.clear_seed_tombstone(self.con))
        self.assertEqual(self.messages(), 2)

        # The other path: the row is gone (a delete) and the tombstone is
        # still there; writing the seed back must lift it.
        self.con.execute("DELETE FROM messages WHERE session_id = ?", (self.module.SESSION_ID,))
        self.con.execute("DELETE FROM sessions WHERE id = ?", (self.module.SESSION_ID,))
        self.con.execute("INSERT INTO state_meta (key, value) VALUES (?, ?)",
                         (tombstone, '{"retired_at": 2, "own": true}'))
        self.assertTrue(self.module.insert_seed(self.con, 2000.0, "Welcome.\n"))
        self.assertEqual(self.con.execute("SELECT count(*) FROM state_meta WHERE key = ?",
                                          (tombstone,)).fetchone()[0], 0)
        self.assertEqual(self.messages(), 2)

    def test_a_seed_deleted_by_its_owner_is_written_again(self) -> None:
        """The seed row absent is the one case that writes it: a reinstall path."""
        self.module.insert_seed(self.con, 1000.0, "Welcome.\n")
        self.con.execute("DELETE FROM messages WHERE session_id = ?", (self.module.SESSION_ID,))
        self.con.execute("DELETE FROM sessions WHERE id = ?", (self.module.SESSION_ID,))

        self.assertTrue(self.module.insert_seed(self.con, 2000.0, "Welcome.\n"))
        self.assertEqual(self.messages(), 2)

    def test_no_cap_survives_in_the_receipt(self) -> None:
        frozen = self.module.rendered_receipt(0.0)["policy"]["config_json"]
        config = self.module.json.loads(frozen)
        self.assertNotIn("max_concurrent_sessions", config)
        self.assertNotIn("max_turns", (config.get("agent") or {}))


class ConfigTests(unittest.TestCase):
    """The demo owns the model pin and four settings; the limits are the owner's."""

    def setUp(self) -> None:
        self.module = apply_module()

    def test_a_tuned_config_keeps_the_owners_limits(self) -> None:
        owner = ("model:\n  provider: near-e2ee\n"
                 "  base_url: https://cloud-api.near.ai/v1\n"
                 f'  default: "{self.module.NEAR_MODEL}"\n'
                 "agent:\n  max_turns: '150'\n"
                 "webapp:\n  public_url: \"https://demo.odile.fyi\"\n"
                 "max_concurrent_sessions: 4\n")
        tuned, changed = self.module.tune_config(owner)
        self.assertEqual(tuned, owner)
        self.assertEqual(changed, [])

    def test_a_config_without_limits_gains_none(self) -> None:
        bare = ("model:\n  provider: custom\n"
                "custom_providers:\n  - name: Old Provider\n"
                "    base_url: http://127.0.0.1:8099/v1\n"
                "    key_env: OLD_PROVIDER_API_KEY\n"
                "webapp:\n  port: 9130\n")
        tuned, changed = self.module.tune_config(bare)
        self.assertNotIn("max_turns", tuned)
        self.assertNotIn("max_concurrent_sessions", tuned)
        self.assertNotIn("max_turns", changed)
        self.assertNotIn("max_concurrent_sessions", changed)

    def test_the_report_carries_the_session_count_the_check_compares(self) -> None:
        """The cleanup baseline is the store's own count, not the 20-row list."""
        text = APPLY.read_text(encoding="utf-8")
        self.assertIn("SELECT count(*) FROM sessions", text)
        self.assertIn('"session_count": session_count', text)

    def test_the_report_keeps_reading_the_agent_log(self) -> None:
        """t_098d9cee's max_iterations_lines is the exit line, not a cap value."""
        text = APPLY.read_text(encoding="utf-8")
        self.assertIn("def max_iterations_lines", text)
        self.assertIn("AGENT_LOG", text)
        self.assertIn("exits = max_iterations_lines()", text)


class HostReportFieldTests(unittest.TestCase):
    """The machine-side check accepts the old report too (round 2's defect).

    ``--tenant`` uploads *this* check and reads the tenant's installed
    ``apply_demo_public.py --report``; until the next deploy that installed
    apply prints the old meter object. The generator must therefore print the
    old enabled/active/installed triple, and the case arm must accept the
    absent values while still failing a live meter. Without this test the
    generator can print one shape and the case arm match another — which is
    exactly what round 2 found.
    """

    def test_the_new_report_without_a_meter_object_passes(self) -> None:
        fields = host_report_fields({"config": {"near_ai_direct": True}})
        self.assertIn("meter_object=False", fields)
        self.assertEqual(meter_verdict(fields), "ok")

    def test_the_old_report_with_an_absent_meter_passes(self) -> None:
        fields = host_report_fields(
            {"meter": {"enabled": "not-found", "active": "inactive",
                       "unit_installed": False}})
        self.assertIn("meter_object=True", fields)
        self.assertIn("meter=not-found/inactive/False", fields)
        self.assertEqual(meter_verdict(fields), "ok")

    def test_the_old_report_with_a_live_meter_still_fails(self) -> None:
        fields = host_report_fields(
            {"meter": {"enabled": "enabled", "active": "active",
                       "unit_installed": True}})
        self.assertIn("meter=enabled/active/True", fields)
        self.assertEqual(meter_verdict(fields), "bad")

    def test_an_e1_report_names_near_e2ee_at_the_near_ai_endpoint(self) -> None:
        """ODL-1084: the provider row's name is ``model.provider`` now."""
        fields = host_report_fields(
            {"provider": {"name": "near-e2ee",
                          "base_url": "https://cloud-api.near.ai/v1"}})
        self.assertIn("provider=near-e2ee at=https://cloud-api.near.ai/v1", fields)
        self.assertEqual(provider_verdict(fields), "ok")

    def test_the_retired_near_ai_row_fails_the_provider_arm(self) -> None:
        fields = host_report_fields(
            {"provider": {"name": "Near AI",
                          "base_url": "https://cloud-api.near.ai/v1"}})
        self.assertIn("provider=Near AI at=", fields)
        self.assertEqual(provider_verdict(fields), "bad")

    def test_a_custom_provider_on_the_right_route_fails_the_provider_arm(self) -> None:
        fields = host_report_fields(
            {"provider": {"name": "custom",
                          "base_url": "https://cloud-api.near.ai/v1"}})
        self.assertEqual(provider_verdict(fields), "bad")

    def test_near_e2ee_on_another_route_fails_the_provider_arm(self) -> None:
        fields = host_report_fields(
            {"provider": {"name": "near-e2ee",
                          "base_url": "https://example.invalid/v1"}})
        self.assertEqual(provider_verdict(fields), "bad")


class NoBootReassertTests(unittest.TestCase):
    """The boot re-assert machinery is gone, and a leftover unit is removed."""

    def setUp(self) -> None:
        self.module = apply_module()

    def test_the_program_names_the_leftover_unit_but_ships_no_template(self) -> None:
        text = APPLY.read_text(encoding="utf-8")
        self.assertNotIn("UNIT_TEMPLATE", text)
        self.assertFalse(hasattr(self.module, "ensure_unit"))
        self.assertFalse(hasattr(self.module, "ensure_no_meter"))
        self.assertFalse(hasattr(self.module, "prune"))
        self.assertEqual(self.module.DEMO_UNIT, "odile-demo-public")

    def test_the_meter_adoption_shim_is_gone(self) -> None:
        """2026-11-14 13:55Z: the adoption was dead code, so it was deleted."""
        for name in ("METER_UNIT", "METER_KEY", "METER_UNIT_FILE",
                     "METER_URL_MARKERS", "_looks_like_meter"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(self.module, name))
        report = APPLY.read_text(encoding="utf-8")
        self.assertNotIn('"meter":', report)
        # The key is the profile's own, with the installer's root-only store
        # as the one fallback on a rebuilt machine.
        self.assertIn("KEY_STORE = Path(\"/etc/odile/key.env\")", report)

    def test_the_old_boot_flags_are_not_cli_options(self) -> None:
        parser = self.module.argparse.ArgumentParser()
        self.assertIn("--report", APPLY.read_text(encoding="utf-8"))
        options = {line.strip() for line in APPLY.read_text(encoding="utf-8").splitlines()
                   if 'parser.add_argument("--' in line}
        self.assertFalse(any("--tune" in line for line in options))
        self.assertFalse(any("keep-hash" in line for line in options))
        self.assertTrue(parser is not None)

    def test_removing_the_old_unit_stops_it_before_unlinking(self) -> None:
        """An already-run oneshot is `active (exited)`; status must not lie."""
        target = Path(tempfile.mkdtemp(prefix="odile-unit-")) / "odile-demo-public.service"
        self.addCleanup(lambda: target.parent.exists() and __import__("shutil").rmtree(
            target.parent, ignore_errors=True))
        target.write_text("[Unit]\nDescription=old\n", encoding="utf-8")
        calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            calls.append(list(command))
            stdout = "active" if command[1] == "is-active" else "enabled"
            return types.SimpleNamespace(stdout=stdout, stderr="", returncode=0)

        with unittest.mock.patch.object(self.module, "UNIT_TARGET", target), \
                unittest.mock.patch.object(self.module, "run", fake_run):
            self.assertTrue(self.module.remove_boot_unit(False))
        self.assertFalse(target.exists())
        verbs = [command[1] for command in calls]
        self.assertIn("stop", verbs)
        self.assertIn("disable", verbs)
        self.assertIn("reset-failed", verbs)
        self.assertIn("daemon-reload", verbs)
        self.assertLess(verbs.index("stop"), verbs.index("disable"))
        self.assertLess(verbs.index("stop"), verbs.index("daemon-reload"))


class CheckCleanupTests(unittest.TestCase):
    """Every session the check opens is deleted, and a leak fails the check."""

    def setUp(self) -> None:
        self.module = check_module()
        self.module.OPENED.clear()
        self.addCleanup(self.module.OPENED.clear)

    def test_connect_opens_and_records_the_console_session(self) -> None:
        class FakeConsole:
            session_id = ""
            on_session = None

            def create_session(self) -> str:
                self.session_id = "local-" + "c0" * 32
                if self.on_session is not None:
                    self.on_session(self.session_id)
                return self.session_id

        fake = FakeConsole()
        with unittest.mock.patch.object(self.module.tenant_console, "connect_any",
                                        return_value=fake):
            console = self.module.connect("judge", "password")
        self.assertEqual(console.session_id, "local-" + "c0" * 32)
        self.assertEqual(self.module.OPENED, [console.session_id])

    def test_every_explicitly_opened_session_is_recorded(self) -> None:
        class FakeConsole:
            session_id = ""
            opened = 0
            on_session = None

            def create_session(self) -> str:
                self.opened += 1
                self.session_id = f"local-{self.opened}"
                if self.on_session is not None:
                    self.on_session(self.session_id)
                return self.session_id

        fake = FakeConsole()
        fake.on_session = self.module.OPENED.append   # what `connect` sets
        self.assertEqual(self.module.open_session(fake), "local-1")
        self.assertEqual(self.module.open_session(fake), "local-2")
        self.assertEqual(self.module.OPENED, ["local-1", "local-2"])

    def _machine(self, console_id: str, opened: list[str], *, delete_works: bool = True):
        """A fake tenant: the console's `--report --session-id` and the API."""
        rows = {session_id: True for session_id in opened + [console_id]}

        class Console:
            session_id = console_id

            def run(self, command: str, check: bool = True) -> dict:
                session_id = command.rsplit(" ", 1)[-1]
                return {"code": 0, "stderr": "",
                        "stdout": json.dumps({"id": session_id,
                                              "exists": session_id in rows})}

        class Machine:
            deleted: list[str] = []

            @staticmethod
            def http(url, *, method="GET", body=None, headers=None, cookie=""):
                if url.endswith("/api/sessions"):
                    return 200, json.dumps({"sessions": [
                        {"id": session_id, "runtime_revision": 0, "runtime_generation": 0}
                        for session_id in rows]}).encode(), {}
                session_id = url.split("/api/sessions/", 1)[1].split("?", 1)[0]
                if method == "DELETE":
                    if session_id not in rows:
                        return 404, b'{"ok": false}', {}
                    if delete_works:
                        rows.pop(session_id)
                    Machine.deleted.append(session_id)
                    return 200, b'{"ok": true}', {}
                return (200 if session_id in rows else 404), b'{}', {}

        return Console(), Machine()

    def test_the_sweep_deletes_every_session_the_check_opened(self) -> None:
        console, machine = self._machine("local-console", ["local-a", "local-b"])
        self.module.OPENED.extend(["local-a", "local-b", "local-console"])
        with unittest.mock.patch.object(self.module, "http", machine.http):
            console, survivors = self.module.sweep_sessions(console, "password", "cookie")
        self.assertEqual(sorted(machine.deleted), ["local-a", "local-b"])
        self.assertEqual(survivors, [])
        # The console's own row stays: its shell is the report transport, and
        # the caller deletes it last.
        self.assertEqual(console.session_id, "local-console")

    def test_a_delete_that_does_not_delete_is_a_survivor(self) -> None:
        """The negative control: a 200 that leaves the row must fail the check."""
        console, machine = self._machine("local-console", ["local-a"], delete_works=False)
        self.module.OPENED.extend(["local-a", "local-console"])
        with unittest.mock.patch.object(self.module, "http", machine.http), \
                unittest.mock.patch.object(self.module.time, "sleep", lambda *_: None):
            _, survivors = self.module.sweep_sessions(console, "password", "cookie")
        self.assertEqual(survivors, ["local-a"])

    def test_a_503_is_retried(self) -> None:
        answers = iter([(503, b'{"detail":"storage_unavailable"}'),
                        (200, b'{"ok": true}')])
        calls: list[str] = []

        exists = {"local-a"}
        def fake_http(url, *, method="GET", body=None, headers=None, cookie=""):
            if url.endswith("/api/sessions"):
                return 200, b'{"sessions": [{"id": "local-a", "runtime_revision": 0}]}', {}
            if method == "DELETE":
                calls.append("delete")
                code, text = next(answers)
                if code == 200:
                    exists.clear()
                return code, text, {}
            return (200 if "local-a" in exists else 404), b'{}', {}

        with unittest.mock.patch.object(self.module, "http", fake_http), \
                unittest.mock.patch.object(self.module.time, "sleep", lambda *_: None):
            ok, code, _ = self.module.delete_session("cookie", "local-a")
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.assertEqual(calls, ["delete", "delete"])

    def test_a_row_already_gone_is_a_success(self) -> None:
        """A second cleanup pass must not retry a dead id for twelve seconds."""
        calls: list[str] = []

        def fake_http(url, *, method="GET", body=None, headers=None, cookie=""):
            calls.append(method)
            return 404, b'{"detail":"Session not found"}', {}

        with unittest.mock.patch.object(self.module, "http", fake_http):
            ok, code, text = self.module.delete_session("cookie", "local-a")
        self.assertTrue(ok)
        self.assertEqual(code, 404)
        self.assertEqual(text, "already gone")
        self.assertEqual(calls, ["GET"])

    def test_an_unreadable_report_still_deletes_the_row(self) -> None:
        """A `--report` that cannot run is not evidence the row is gone.

        Measured live 2026-12-10: `sudo: The "no new privileges" flag is set`
        made every `--report` answer empty, and `if not row.get("exists")`
        read that as "already gone" — so the sweep skipped the delete. The
        fenced delete's own GET 404 is the proof that does not need the report.
        """
        rows = {"local-a": True, "local-console": True}

        class Console:
            session_id = "local-console"

            def run(self, command: str, check: bool = True) -> dict:
                return {"code": 1, "stderr": "sudo: The \"no new privileges\" flag is set",
                        "stdout": ""}

        def fake_http(url, *, method="GET", body=None, headers=None, cookie=""):
            if url.endswith("/api/sessions"):
                return 200, json.dumps({"sessions": [
                    {"id": key, "runtime_revision": 0, "runtime_generation": 0}
                    for key in rows]}).encode(), {}
            session_id = url.split("/api/sessions/", 1)[1].split("?", 1)[0]
            if method == "DELETE":
                if session_id not in rows:
                    return 404, b'{"ok": false}', {}
                rows.pop(session_id)
                return 200, b'{"ok": true}', {}
            return (200 if session_id in rows else 404), b'{}', {}

        self.module.OPENED.extend(["local-a", "local-console"])
        with unittest.mock.patch.object(self.module, "http", fake_http), \
                unittest.mock.patch.object(self.module.time, "sleep", lambda *_: None):
            _, survivors = self.module.sweep_sessions(Console(), "password", "cookie")
        self.assertEqual(survivors, [])
        self.assertEqual(rows, {"local-console": True})


class ProbeMachine:
    """A fake tenant: `session.create` mints a row, the fence deletes it.

    The store carries the two rows the demo always keeps — the seed and the
    2026-12-08 incident — so a cleanup that deletes more than its own row is
    visible here. `fetch` is the dashboard API `tenant_console.fetch` talks
    to: the row's own revision/generation fence, and a 404 after the delete.
    """

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {
            "local-seed": {"runtime_revision": 1, "runtime_generation": 2,
                           "first_prompt": "Start here"},
            "local-incident": {"runtime_revision": 6, "runtime_generation": 6,
                               "first_prompt": "Run sshx install"},
        }
        self.created = 0
        self.deleted: list[str] = []
        self.queries: list[dict[str, str]] = []
        self.delete_codes: list[int] = []

    def call(self, method: str, params: dict, *, timeout: float | None = None) -> dict:
        if method != "session.create":
            raise AssertionError(f"unexpected rpc {method}")
        self.created += 1
        session_id = f"local-probe-{self.created}"
        self.rows[session_id] = {
            "runtime_revision": 7 + self.created,
            "runtime_generation": 3,
            "first_prompt": "Reply with exactly: ok",
        }
        return {"result": {"session_id": session_id}}

    def fetch(self, url: str, *, method: str = "GET",
              cookie: str = "") -> tuple[int, str]:
        path, _, query = url.partition("?")
        session_id = path.rsplit("/", 1)[-1]
        if method == "DELETE":
            self.queries.append(dict(part.split("=", 1)
                                     for part in query.split("&") if part))
            if session_id not in self.rows:
                return 404, '{"detail":"Session not found"}'
            if self.delete_codes:
                code = self.delete_codes.pop(0)
                if code != 200:
                    return code, '{"detail":"storage_unavailable"}'
            self.rows.pop(session_id)
            self.deleted.append(session_id)
            return 200, '{"ok": true}'
        if session_id in self.rows:
            return 200, json.dumps({"id": session_id, **self.rows[session_id]})
        return 404, '{"detail":"Session not found"}'


class ConsoleSessionLifecycleTests(unittest.TestCase):
    """One probe's session lifecycle: mint, record, delete, prove 404.

    The subject is `tenant_console.Console` and its `session_scope`, driven
    against `ProbeMachine` — no socket, no live tenant. The properties are the
    caller's: every minted id is deleted with the row's own fence, the row
    answers 404 afterwards, and a body that raises still gets the delete.
    """

    def setUp(self) -> None:
        self.module = console_module()
        self.machine = ProbeMachine()
        self.console = self.module.Console("https://demo.example")
        self.console.call = self.machine.call
        patcher = unittest.mock.patch.object(self.module, "fetch", self.machine.fetch)
        patcher.start()
        self.addCleanup(patcher.stop)
        sleeper = unittest.mock.patch.object(self.module.time, "sleep", lambda *_: None)
        sleeper.start()
        self.addCleanup(sleeper.stop)

    def prompt_rows(self) -> list[str]:
        return [session_id for session_id, row in self.machine.rows.items()
                if row.get("first_prompt") == "Reply with exactly: ok"]

    def test_a_normal_probe_deletes_with_the_rows_own_fence(self) -> None:
        with self.module.session_scope(self.console) as session_id:
            self.assertEqual(session_id, "local-probe-1")
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertEqual(self.machine.queries[0]["expected_revision"], "8")
        self.assertEqual(self.machine.queries[0]["expected_generation"], "3")
        self.assertEqual(len(self.machine.queries[0]["request_id"]), 32)
        self.assertEqual(set(self.machine.rows), {"local-seed", "local-incident"})
        self.assertEqual(self.prompt_rows(), [], "a check-prompt row survived")

    def test_a_probe_that_raises_after_create_still_deletes(self) -> None:
        class ProbeKilled(RuntimeError):
            pass

        with self.assertRaises(ProbeKilled):
            with self.module.session_scope(self.console):
                self.assertEqual(self.console.session_id, "local-probe-1")
                raise ProbeKilled("killed after the answer")
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertNotIn("local-probe-1", self.machine.rows)
        self.assertEqual(self.prompt_rows(), [])

    def test_every_id_the_console_mints_is_deleted(self) -> None:
        with self.module.session_scope(self.console):
            self.console.create_session()
            self.console.open_session()  # the alias still records
        self.assertEqual(self.machine.deleted,
                         ["local-probe-1", "local-probe-2", "local-probe-3"])
        self.assertEqual(self.console.close_sessions(), [], "a second close is a no-op")
        self.assertEqual(self.machine.deleted, ["local-probe-1", "local-probe-2",
                                                "local-probe-3"])

    def test_keep_is_the_only_opt_out(self) -> None:
        with self.module.session_scope(self.console, keep=True) as session_id:
            pass
        self.assertEqual(self.machine.deleted, [])
        self.assertIn(session_id, self.machine.rows)

    def test_a_200_that_leaves_the_row_is_a_leak(self) -> None:
        """The proof is the GET, not the delete's status: a survivor raises."""
        self.machine.delete_codes = [503] * 8
        with self.assertRaises(self.module.SessionLeak) as caught:
            with self.module.session_scope(self.console):
                pass
        self.assertIn("local-probe-1", str(caught.exception))
        self.assertIn("local-probe-1", self.machine.rows)


class CreatedSessionGateTests(unittest.TestCase):
    """The check's last gate: every id *the run created* answers GET 404.

    A judge's own session can appear while the check runs and is not the
    check's to delete, so the gate is a set of ids the run minted — never the
    store's count, never a row the run found. The seed and the incident row
    are in neither set.
    """

    def setUp(self) -> None:
        self.module = check_module()

    @staticmethod
    def http_for(rows: set[str]):
        def fake_http(url, *, method="GET", body=None, headers=None, cookie=""):
            if method != "GET":
                raise AssertionError("the gate must not delete anything")
            session_id = url.split("/api/sessions/", 1)[1].split("?", 1)[0]
            if session_id in rows:
                return 200, b'{"id": "x"}', {}
            return 404, b'{"detail":"Session not found"}', {}
        return fake_http

    def test_a_judge_session_present_does_not_fail_the_gate(self) -> None:
        rows = {"local-seed", "local-incident", "local-judge-opened-midrun"}
        with unittest.mock.patch.object(self.module, "http", self.http_for(rows)):
            self.assertEqual(
                self.module.leftover_sessions("cookie", ["local-probe", "local-console"]),
                [])

    def test_a_leftover_fails_with_its_id(self) -> None:
        rows = {"local-probe"}
        with unittest.mock.patch.object(self.module, "http", self.http_for(rows)):
            leftovers = self.module.leftover_sessions(
                "cookie", ["local-probe", "local-console"])
        self.assertEqual(len(leftovers), 1)
        self.assertIn("local-probe", leftovers[0])
        self.assertIn("200", leftovers[0])

    def test_the_gate_is_the_last_check_after_the_console_session(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        gate = text.index("every session this run created answers GET 404")
        self.assertLess(text.index("DELETE the check's own console session"), gate)
        self.assertLess(gate, text.index("demo public check: {'PASS'"))


class FakeRootTransport:
    """The serial console `main()` opens, with nothing on the wire.

    `main()` names the transport it uses and closes it in a `finally`; those
    three attributes are the whole surface this suite needs.
    """

    server = "e-srv-fake"
    relay = "sv-fake-1"

    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class BaselineCrashTests(unittest.TestCase):
    """A baseline reader that dies must not cost the run its own row.

    Measured live 2026-12-10: `tenant_session_ids()` failed on `sudo: The
    "no new privileges" flag is set` *before* the check's try block, so the
    console session it had opened was never swept and the run ended on a
    traceback. The baseline now sits inside the try, and the post-run readers
    are best-effort: the delete and the by-id gate run either way.

    With `--password-file`, `main()` first opens the machine's *serial* console
    (`--root-transport` defaults to `serial`), so that transport is faked here
    too. Left real, the test reaches the live Servury panel and, when its
    socket is cold, `main()` answers 2 at the "no root transport" branch
    instead of the faked baseline's 1 (measured 2026-12-11: pass in 7.7 s with
    the panel warm, `AssertionError: 2 != 1` in 22.2 s with it cold).
    """

    def setUp(self) -> None:
        self.module = check_module()
        self.module.PASSED = 0
        self.module.FAILED = 0
        self.module.OPENED.clear()
        self.addCleanup(self.module.OPENED.clear)
        handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        handle.write("demo-password-for-the-tests")
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        self.password_file = handle.name
        # The panel is a tripwire: a regression that lets the real `connect`
        # run reds here in milliseconds with the reason, rather than waiting on
        # a socket — or passing, whenever the socket happens to be warm.
        panel = unittest.mock.patch.object(
            self.module.serial_console, "ticket",
            lambda *a, **k: self.fail("the test opened the live Servury panel"))
        panel.start()
        self.addCleanup(panel.stop)
        self.serial_error: Exception | None = None
        self.serial_servers: list[str] = []
        self.root = FakeRootTransport()
        connect = unittest.mock.patch.object(self.module.serial_console, "connect",
                                             self.fake_serial_connect)
        connect.start()
        self.addCleanup(connect.stop)
        # `main()` attaches the root transport process-wide; reset it so the
        # next test does not inherit this one's fake.
        self.addCleanup(self.module.tenant_console.set_root, None)

    def fake_serial_connect(self, server: str = "", **kwargs) -> FakeRootTransport:
        self.serial_servers.append(server)
        if self.serial_error is not None:
            raise self.serial_error
        return self.root

    def test_a_baseline_reader_that_dies_still_deletes_and_gates(self) -> None:
        module = self.module
        store = {"local-console": True}

        class Console:
            session_id = "local-console"

            def create_session(self) -> str:
                self.session_id = "local-console"
                return self.session_id

        console = Console()

        def fake_connect(*args, **kwargs):
            module.OPENED.append("local-console")
            return console

        def fake_state(client, password=""):
            return {}, client

        def fake_ids(client, password=""):
            # The real reader reconnects on failure; each reconnect mints a
            # console session *after* the sweep has run (the live defect).
            session_id = f"local-reconnect-{len(module.OPENED)}"
            module.OPENED.append(session_id)
            store[session_id] = True
            raise module.tenant_console.ConsoleError(
                'sudo: The "no new privileges" flag is set')

        def fake_sweep(client, password, cookie):
            return client, []

        def fake_delete(cookie, session_id, attempts=6):
            store.pop(session_id, None)
            return True, 200, '{"ok": true}'

        def fake_http(url, *, method="GET", body=None, headers=None, cookie=""):
            session_id = url.split("/api/sessions/", 1)[1].split("?", 1)[0]
            return (200 if session_id in store else 404), b"{}", {}

        with unittest.mock.patch.object(module, "public_checks", lambda *a: "cookie"), \
                unittest.mock.patch.object(module, "connect", fake_connect), \
                unittest.mock.patch.object(module, "tenant_state", fake_state), \
                unittest.mock.patch.object(module, "tenant_session_ids", fake_ids), \
                unittest.mock.patch.object(module, "sweep_sessions", fake_sweep), \
                unittest.mock.patch.object(module, "delete_session", fake_delete), \
                unittest.mock.patch.object(module, "http", fake_http), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = module.main(["--password-file", self.password_file,
                                "--target", "203.0.113.87"])

        self.assertEqual(code, 1, "the baseline failure is still a failure")
        self.assertEqual(store, {}, "the console session this run opened survived")
        self.assertIn("ok   every session this run created answers GET 404", out.getvalue())
        # The serial transport was opened once (faked), named, and closed again.
        self.assertEqual(self.serial_servers, [""],
                         "`--console-server` was not passed blank")
        self.assertIn("-- root transport: serial console on servury e-srv-fake",
                      out.getvalue())
        self.assertTrue(self.root.closed, "main() left the serial console open")

    def test_no_root_transport_is_rc_2_and_touches_no_tenant(self) -> None:
        """The other branch: a panel that will not open is a prerequisite.

        Pinned without a socket so the two outcomes of `main()`'s serial guard
        are both covered: the faked baseline above answers 1, a transport that
        raises `SerialError` answers 2 and never reaches the tenant half.
        """
        module = self.module
        self.serial_error = module.serial_console.SerialError("the socket closed")
        tenant = unittest.mock.patch.object(
            module, "connect",
            lambda *a, **k: self.fail("the tenant half ran with no root transport"))
        tenant.start()
        self.addCleanup(tenant.stop)
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = module.main(["--password-file", self.password_file,
                                "--target", "203.0.113.87"])

        self.assertEqual(code, 2, "a missing root transport is rc 2")
        self.assertIn("no root transport", err.getvalue())
        self.assertIn("the socket closed", err.getvalue())
        self.assertEqual(module.OPENED, [], "a session was minted with no transport")
        self.assertNotIn("demo public check:", out.getvalue())


class SharedDemoConcurrencyTests(unittest.TestCase):
    """A judge's own traffic must not turn the check red (t_693bc8eb).

    The demo is a shared, public instance, so a session can appear at any
    moment. The check's cleanup used an exact global session count, and its
    deploy leg compared ``messages_sha256`` for sessions it does not own; one
    of the verifier's two live runs went red on exactly that (82 before, 83
    after, all eight of the check's own ids gone). The leak gate stays by id;
    the count and digest assertions are by id and by ownership.
    """

    def setUp(self) -> None:
        self.module = check_module()

    @staticmethod
    def _row(**fields) -> dict:
        row = {"exists": True, "started_at": 1.0, "pinned": 0, "hidden": 0,
               "archived": 0, "messages_sha256": "a" * 64, "messages": 2}
        row.update(fields)
        return row

    def test_an_external_session_between_the_snapshots_passes(self) -> None:
        before = {"local-seed", "local-console"}
        after = {"local-seed", "local-console", "local-judge-opened-midrun"}
        self.assertEqual(self.module.session_ids_problem(before, after, []), "")
        # The assertion this replaced was an exact global count equality, so
        # the judge's own session alone turned it red with the machine correct.
        self.assertNotEqual(len(after), len(before))

    def test_the_checks_own_console_session_may_go(self) -> None:
        """A reconnect replaces the console's row; the sweep deletes the old one."""
        before = {"local-seed", "local-console-1"}
        after = {"local-seed", "local-console-2"}
        self.assertEqual(
            self.module.session_ids_problem(before, after, ["local-console-1"]), "")

    def test_a_session_that_vanishes_still_fails(self) -> None:
        problem = self.module.session_ids_problem({"local-seed", "local-x"},
                                                  {"local-seed"}, [])
        self.assertIn("gone", problem)
        self.assertIn("local-x", problem)

    def test_an_unreadable_snapshot_fails(self) -> None:
        self.assertIn("could not be read",
                      self.module.session_ids_problem(None, {"local-seed"}, []))

    def test_an_external_turn_on_a_sampled_session_passes(self) -> None:
        before = {"check-owned": self._row(), "local-seed": self._row(),
                  "local-judge": self._row(messages_sha256="b" * 64)}
        after = {"check-owned": self._row(), "local-seed": self._row(),
                 "local-judge": self._row(messages_sha256="c" * 64, messages=3,
                                          last_activity_at=9.0)}
        sample = ["check-owned", "local-seed", "local-judge"]
        self.assertEqual(
            self.module.deploy_session_drift(sample, before, after,
                                             {"check-owned", "local-seed"}), [])
        # The old assertion compared this digest for every sampled session,
        # including the judge's, whose own turn moved it.
        self.assertNotEqual(before["local-judge"]["messages_sha256"],
                            after["local-judge"]["messages_sha256"])

    def test_an_owned_session_changing_still_fails(self) -> None:
        before = {"check-owned": self._row()}
        after = {"check-owned": self._row(messages_sha256="d" * 64)}
        self.assertTrue(self.module.deploy_session_drift(
            ["check-owned"], before, after, {"check-owned"}))

    def test_a_sampled_session_disappearing_still_fails(self) -> None:
        before = {"local-judge": self._row()}
        after = {"local-judge": {"id": "local-judge", "exists": False}}
        self.assertEqual(
            self.module.deploy_session_drift(["local-judge"], before, after, set()),
            ["local-judge: gone"])

    def test_the_floor_survives_the_console_row_changing_between_snapshots(self) -> None:
        """Measured 2026-12-10 on the demo, `NoNewPrivileges=yes`.

        The check's own apply restarts `odile-agent`; the idle console row is
        dropped or recreated by that restart, so the report's `session_count`
        fell 3 → 2 while the id set held 3 both times and the run leaked
        nothing. The floor is read from the id snapshots, so it stays 2 → 2.
        """
        before = {"local-seed", "local-incident", "local-console-1"}
        after = {"local-seed", "local-incident", "local-console-2"}
        opened = ["local-console-1", "local-console-2"]
        self.assertEqual(self.module.session_ids_problem(before, after, opened), "")
        self.assertEqual(self.module.found_floor(before, after, opened), (2, 2))

    def test_the_floor_shrinks_when_a_found_session_is_lost(self) -> None:
        self.assertEqual(
            self.module.found_floor({"local-seed", "local-x"}, {"local-seed"}, []),
            (2, 1))

    def test_the_floor_is_unknown_when_a_snapshot_is_unreadable(self) -> None:
        self.assertIsNone(self.module.found_floor(None, {"local-seed"}, []))

    def test_the_ids_come_from_the_machines_own_store(self) -> None:
        commands: list[str] = []
        uploads: list[tuple[str, str]] = []

        class Console:
            def put(self, local: str, remote: str, *, mode: str = "0644") -> None:
                uploads.append((Path(local).read_text(encoding="utf-8"), remote))

            def run(self, command: str, check: bool = True) -> dict:
                commands.append(command)
                return {"code": 0, "stderr": "",
                        "stdout": json.dumps(["local-a", "local-b"])}

        ids, _ = self.module.tenant_session_ids(Console())
        self.assertEqual(ids, {"local-a", "local-b"})
        source, remote = uploads[0]
        self.assertIn("SELECT id FROM sessions", source)
        self.assertIn("mode=ro", source)
        self.assertEqual(remote, self.module.SESSION_IDS_REMOTE)
        # `shell.exec` refuses `python3 -c` (measured live 2026-11-18: 4001
        # dangerous_command), so the query must travel as a file it runs.
        self.assertEqual(commands[0], f"sudo /usr/bin/python3 {remote}")
        self.assertNotIn(" -c ", commands[0])
        # The staged copy is removed again, by a relative name — and as root:
        # the console's upload installs it `-o root -g root`, so the tenant's
        # own `rm` answers `Operation not permitted` (measured 2026-11-19: code
        # 1, the file survived three runs). The Webapp's guard refuses an
        # absolute `sudo rm`, so the working shape is `cd` plus the bare name,
        # as the secret's own removal already does. It is staged in the
        # tenant's home, not `/tmp`: the unit's `PrivateTmp=yes` hides its
        # /tmp from the serial console that runs the root half.
        stage = self.module.tenant_console.STAGE
        self.assertEqual(commands[-1], f"cd {stage} && sudo rm -f {self.module.SESSION_IDS_NAME}")
        self.assertTrue(commands[-1].startswith(f"cd {stage} && sudo rm -f "),
                        "the staged reader is root-installed; only root removes it")

    def test_an_answer_that_is_not_a_list_is_unreadable(self) -> None:
        class Console:
            def put(self, local: str, remote: str, *, mode: str = "0644") -> None:
                pass

            def run(self, command: str, check: bool = True) -> dict:
                return {"code": 1, "stderr": "no such file", "stdout": ""}

        ids, _ = self.module.tenant_session_ids(Console())
        self.assertIsNone(ids)


class CheckSurfaceTests(unittest.TestCase):
    """The live check asks for a fourth session, not for a cap."""

    def test_caps_are_replaced_by_a_fourth_session(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        self.assertNotIn("--caps", text)
        self.assertNotIn("max_concurrent_sessions", text)
        self.assertNotIn("max_turns", text)
        self.assertIn("--sessions", text)

    def test_the_check_asserts_no_demo_unit_and_no_demo_timer(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        self.assertIn("odile-demo-*", text)
        self.assertIn("list-unit-files", text)
        self.assertIn("list-timers", text)
        # The old unit's full name would fail the card's own fence.
        self.assertNotIn("odile-demo-public.service", text)

    def test_the_check_asserts_the_seed_by_id_and_messages(self) -> None:
        """A judge may rename or unpin the seed; that must not turn it red."""
        text = CHECK.read_text(encoding="utf-8")
        self.assertNotIn('session.get("title") ==', text)
        self.assertNotIn('row.get("title") or ""', text)
        self.assertIn("the seeded session is the constant id with its messages", text)
        self.assertIn("the seeded session is listed with its messages", text)

    def test_the_staged_session_id_reader_is_removed_as_root(self) -> None:
        """The console's upload installs it root-owned; a tenant `rm` fails."""
        text = CHECK.read_text(encoding="utf-8")
        self.assertIn("cd {tenant_console.STAGE} && sudo rm -f {SESSION_IDS_NAME}", text)
        self.assertNotIn("cd {tenant_console.STAGE} && rm -f {SESSION_IDS_NAME}", text)
        # An absolute `sudo rm` is refused by the Webapp's dangerous_command
        # guard, so the working shape is `cd` + the bare name. The staging
        # directory is the tenant's home: `odile-agent` has `PrivateTmp=yes`,
        # so a file written under the Webapp's /tmp is invisible to the
        # serial console that installs it as root (measured 2026-12-10).
        self.assertNotIn("sudo rm -f /tmp/", text)
        self.assertNotIn("SESSION_IDS_REMOTE = \"/tmp/\"", text)

    def test_the_check_cleans_up_every_session_it_opens(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        self.assertIn("sweep_sessions", text)
        # t_693bc8eb: the demo is shared, so the cleanup compares ids, never
        # an exact global count that a judge's own session moves.
        self.assertIn("every session the check found is still there", text)
        self.assertIn("every session the check opened is gone", text)
        self.assertIn("--report --session-id", text)
        # The list endpoint is a 20-row window; it must not decide existence.
        self.assertIn("at most 20 rows", text)


class DeployCleanupTests(unittest.TestCase):
    """The deploy leaves no console session behind either (t_ee5aac66)."""

    def test_the_deploy_records_and_deletes_every_console_session(self) -> None:
        text = (ROOT / "deploy" / "demo-host" / "deploy_demo_public.py").read_text(
            encoding="utf-8")
        self.assertIn("def open_console_session", text)
        self.assertIn("def cleanup_console_sessions", text)
        self.assertIn("return _run(argv)", text)
        # Three call sites: the first console, the one after the apply, and the
        # one after the restart (the definition carries a type annotation).
        self.assertEqual(text.count("open_console_session(console)"), 3)
        # The only raw `console.open_session()` is inside the recorder.
        self.assertEqual(text.count("console.open_session()"), 1)


class HostCheckSessionLeakTests(unittest.TestCase):
    """One run of check_demo_host.sh leaves no "Reply with exactly: ok" row.

    Savio, 2026-11-16: the demo's sidebar carried ~20 such rows, one per run
    of the host check — the socket leg mints a session and step 11's restart
    reaps it as a startup orphan. The check now deletes the id it minted, by
    id, with the tenant's own CLI, on the success and the failure path, and
    proves the delete with the machine's own `--report --session-id`.
    """

    def functions(self) -> str:
        """The check's own session-lifecycle shell functions, cut from the script."""
        text = CHECK_HOST.read_text(encoding="utf-8")
        start = text.index("count_check_prompt_rows() {")
        end = text.index("\n}\n", text.index("cleanup_on_exit() {")) + 3
        return text[start:end]

    def scratch(self) -> Path:
        directory = Path(tempfile.mkdtemp(prefix="odile-host-cleanup-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(directory, ignore_errors=True))
        return directory

    def stub_sudo(self, directory: Path) -> tuple[Path, Path]:
        """A `sudo` that records its argv and answers with SUDO_RC."""
        binary = directory / "bin" / "sudo"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\n"
                          "printf '%s\\n' \"$*\" >> \"$SUDO_LOG\"\n"
                          "exit \"${SUDO_RC:-0}\"\n", encoding="utf-8")
        binary.chmod(0o755)
        log = directory / "sudo.log"
        return binary.parent, log

    def stub_apply(self, directory: Path) -> None:
        """The installed report: exists follows REPORT_EXISTS, as the real one does."""
        (directory / "apply_demo_public.py").write_text(
            "import json, os, sys\n"
            "print(json.dumps({'id': sys.argv[-1],\n"
            "                  'exists': os.environ.get('REPORT_EXISTS') == '1'}))\n",
            encoding="utf-8")

    def run_functions(self, directory: Path, body: str, *args: str,
                      env: dict | None = None) -> subprocess.CompletedProcess:
        script = (
            "set -u\n"
            "DEMO_USER=tenant\n"
            "DEMO_HOME=/home/tenant\n"
            f"LIB={shlex.quote(str(directory))}\n"
            f"STATE_DB={shlex.quote(str(directory / 'state.db'))}\n"
            "CHECK_PROMPT='Reply with exactly: ok'\n"
            "PASS=0\nFAIL=0\n"
            "ok() { printf 'ok   %s\\n' \"$*\"; PASS=$((PASS + 1)); }\n"
            "bad() { printf 'FAIL %s\\n' \"$*\"; FAIL=$((FAIL + 1)); }\n"
            "note() { printf '     %s\\n' \"$*\"; }\n"
            "SESSION_CLEANED=0\n"
            f"{self.functions()}\n"
            f"{body} " + " ".join(shlex.quote(argument) for argument in args) + "\n"
            "rc=$?\n"
            "printf 'PASS=%d FAIL=%d\\n' \"$PASS\" \"$FAIL\"\n"
            "exit \"$rc\"\n"
        )
        environment = dict(os.environ, SUDO_LOG=str(directory / "sudo.log"),
                           PATH=f"{directory / 'bin'}:{os.environ['PATH']}")
        environment.update(env or {})
        return subprocess.run(["/bin/bash", "-c", script], env=environment,
                              capture_output=True, text=True)

    def test_the_minted_session_is_deleted_with_the_tenants_own_cli(self) -> None:
        directory = self.scratch()
        _, log = self.stub_sudo(directory)
        self.stub_apply(directory)
        session_id = "local-" + "a1" * 32
        result = self.run_functions(directory, "cleanup_check_session", session_id,
                                    env={"REPORT_EXISTS": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok   the session this check minted is gone", result.stdout)
        self.assertIn("PASS=1 FAIL=0", result.stdout)
        self.assertEqual(
            log.read_text(encoding="utf-8").strip(),
            "-u tenant env HOME=/home/tenant HERMES_HOME=/home/tenant/.hermes"
            " /home/tenant/.hermes/hermes-agent/hermes sessions delete --yes " + session_id)

    def test_a_failed_delete_is_a_failure(self) -> None:
        directory = self.scratch()
        self.stub_sudo(directory)
        self.stub_apply(directory)
        result = self.run_functions(directory, "cleanup_check_session", "local-b2",
                                    env={"SUDO_RC": "1", "REPORT_EXISTS": "0"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL hermes sessions delete --yes local-b2", result.stdout)
        self.assertIn("PASS=0 FAIL=1", result.stdout)

    def test_a_row_that_survives_the_delete_is_a_failure(self) -> None:
        directory = self.scratch()
        self.stub_sudo(directory)
        self.stub_apply(directory)
        result = self.run_functions(directory, "cleanup_check_session", "local-c3",
                                    env={"REPORT_EXISTS": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL the session this check minted still exists", result.stdout)

    def test_the_quiet_cleanup_prints_nothing_and_still_deletes(self) -> None:
        directory = self.scratch()
        _, log = self.stub_sudo(directory)
        self.stub_apply(directory)
        result = self.run_functions(directory, "cleanup_check_session", "local-d4", "quiet",
                                    env={"REPORT_EXISTS": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "PASS=0 FAIL=0")
        self.assertIn("sessions delete --yes local-d4", log.read_text(encoding="utf-8"))

    def test_the_exit_trap_deletes_a_session_the_run_left(self) -> None:
        directory = self.scratch()
        _, log = self.stub_sudo(directory)
        self.stub_apply(directory)
        result = self.run_functions(
            directory, "SESSION_ID=local-e5; cleanup_on_exit",
            env={"REPORT_EXISTS": "0", "JAR": "/nonexistent"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("sessions delete --yes local-e5", log.read_text(encoding="utf-8"))
        self.assertIn("PASS=0 FAIL=0", result.stdout)

    def test_the_exit_trap_removes_the_scan_temp_files(self) -> None:
        """The run's one EXIT trap owns the two scan files, not only the jar.

        The old trap was armed before the backup block and then replaced by the
        one before the sign-in leg, so every run left two empty files behind.
        This runs the trap itself: the shell prints the paths it made, exits,
        and the trap must have removed both.
        """
        directory = self.scratch()
        result = self.run_functions(
            directory,
            'SCAN_FILE=$(mktemp); SCAN_NEW=$(mktemp); trap cleanup_on_exit EXIT;'
            ' printf "%s\\n%s\\n" "$SCAN_FILE" "$SCAN_NEW"')
        self.assertEqual(result.returncode, 0, result.stderr)
        scan, new = result.stdout.split()[:2]
        self.assertFalse(Path(scan).exists(), f"the scan file survived the trap: {scan}")
        self.assertFalse(Path(new).exists(), f"the scan-new file survived the trap: {new}")
        # The trap that removes them is armed before either file exists: a run
        # that dies inside the backup block leaves neither behind.
        text = CHECK_HOST.read_text(encoding="utf-8")
        self.assertLess(text.index("trap cleanup_on_exit EXIT"),
                        text.index("SCAN_FILE=$(mktemp)"),
                        "the EXIT trap is armed after the scan files are created")
        self.assertEqual(text.count("\ntrap cleanup_on_exit EXIT\n"), 1,
                         "the local half must arm cleanup_on_exit exactly once")

    def test_the_count_query_counts_only_the_checks_prompt_rows(self) -> None:
        """The fence's number is the store's own count, first user message only."""
        directory = self.scratch()
        con = sqlite3.connect(str(directory / "state.db"))
        con.executescript(
            "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, message_count INTEGER);"
            "CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,"
            " content TEXT, display_order INTEGER);")
        rows = {
            "s-first": [("user", "Reply with exactly: ok", 1), ("assistant", "ok", 2)],
            "s-later": [("user", "hello", 1), ("user", "Reply with exactly: ok", 2)],
            "s-near": [("user", "Reply with exactly: ok.", 1)],
            "s-system": [("system", "rules", 1), ("user", "Reply with exactly: ok", 2)],
        }
        for session_id, messages in rows.items():
            con.execute("INSERT INTO sessions VALUES (?, NULL, ?)", (session_id, len(messages)))
            for role, content, order in messages:
                con.execute("INSERT INTO messages (session_id, role, content, display_order)"
                            " VALUES (?, ?, ?, ?)", (session_id, role, content, order))
        con.commit()
        con.close()
        result = self.run_functions(directory, "count_check_prompt_rows")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split("PASS=")[0].strip(), "2")

    def test_the_cleanup_runs_before_the_restart_leg(self) -> None:
        text = CHECK_HOST.read_text(encoding="utf-8")
        self.assertLess(text.index('cleanup_check_session "$SESSION_ID"'),
                        text.index('echo "== restart"'))
        # The before-count is taken before the socket mints a row.
        self.assertLess(text.index("SESSION_BEFORE=$(count_check_prompt_rows)"),
                        text.index('send_request(tls, 2, "session.create"'))

    def test_the_tenant_driver_hands_the_cleanup_its_own_user_and_home(self) -> None:
        text = CHECK_HOST.read_text(encoding="utf-8")
        self.assertIn('"$BACKUP_SHA" "$DEMO_USER" "$DEMO_HOME"', text)
        self.assertIn("console_user, console_home = sys.argv[7:9]", text)


class HostDriverConsoleTests(unittest.TestCase):
    """The --tenant driver deletes the console sessions it opened, by id."""

    def driver_function(self, name: str) -> str:
        return driver_function(name)

    def test_every_console_session_is_deleted_and_proved_gone(self) -> None:
        calls: list[str] = []

        class ConsoleError(RuntimeError):
            pass

        class FakeConsole:
            def run(self, command: str, check: bool = True) -> dict:
                calls.append(command)
                if "--report --session-id" in command:
                    return {"code": 0, "stdout": json.dumps({"id": "x", "exists": False})}
                return {"code": 0, "stdout": "Deleted session 'x'."}

        class FakeModule:
            pass

        FakeModule.ConsoleError = ConsoleError

        namespace = {
            "json": json,
            "tenant_console": FakeModule,
            "REMOTE_FILES": "odile-check-demo-host.sh odile-check-demo-host.log",
            "CONSOLES": ["local-a" + "0" * 64, "local-b" + "1" * 64],
            "console_user": "tenant",
            "console_home": "/home/tenant",
            "connect": lambda: (_ for _ in ()).throw(SystemExit(2)),
        }
        exec(compile(self.driver_function("cleanup"), "check_demo_host-driver", "exec"),
             namespace)
        namespace["cleanup"](FakeConsole())
        deletes = [call for call in calls if "sessions delete --yes" in call]
        reports = [call for call in calls if "--report --session-id" in call]
        self.assertEqual(len(deletes), 2)
        self.assertEqual(len(reports), 2)
        self.assertEqual(
            deletes[0],
            "sudo -u tenant env HOME=/home/tenant HERMES_HOME=/home/tenant/.hermes"
            " /home/tenant/.hermes/hermes-agent/hermes sessions delete --yes local-a"
            + "0" * 64)
        self.assertIn("local-b" + "1" * 64, deletes[1])

    def test_a_reconnected_console_session_is_recorded(self) -> None:
        class FakeConsole:
            session_id = ""

            def open_session(self) -> str:
                self.session_id = "local-" + "c7" * 32
                return self.session_id

        class FakeModule:
            class ConsoleError(RuntimeError):
                pass

        namespace = {"tenant_console": FakeModule, "CONSOLES": []}
        exec(compile(self.driver_function("tracked"), "check_demo_host-driver", "exec"),
             namespace)
        console = namespace["tracked"](FakeConsole())
        self.assertEqual(console.open_session(), "local-" + "c7" * 32)
        self.assertEqual(console.open_session(), "local-" + "c7" * 32)
        self.assertEqual(namespace["CONSOLES"], ["local-" + "c7" * 32])


def host_check_function(name: str) -> str:
    """One shell function, body included, cut from the check."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def host_check_literal(name: str) -> str:
    """One top-level ``NAME=value`` assignment, cut from the check."""
    for line in CHECK_HOST.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line
    raise AssertionError(f"{name}= is not an assignment in {CHECK_HOST}")


def driver_function(name: str) -> str:
    """One function of the `--tenant` driver, body included, cut from the check."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index(f"def {name}(")
    end = text.index("\n\n\nclient = connect()", start)
    return text[start:end]


def driver_literal(name: str) -> str:
    """One top-level ``NAME = …`` assignment from the embedded driver."""
    for line in CHECK_HOST.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name} = "):
            return line
    raise AssertionError(f"{name} = is not a literal in {CHECK_HOST}'s driver")


def host_check_statement(label: str) -> str:
    """One ``expect "<label>" ...`` statement, continuation lines included."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index(f'expect "{label}"')
    lines = text[start:].split("\n")
    statement = [lines[0]]
    while statement[-1].rstrip().endswith("\\"):
        statement.append(lines[len(statement)])
    return "\n".join(statement)


def host_check_arm(functions: tuple[str, ...], literals: tuple[str, ...], body: str,
                   env: dict | None = None) -> subprocess.CompletedProcess:
    """Run cut pieces of check_demo_host.sh under its own ok/bad/expect."""
    script = ("set -u\n"
              "ok() { printf 'ok\\n'; }\n"
              "bad() { printf 'bad\\n'; }\n"
              + host_check_function("expect")
              + "".join(host_check_function(name) for name in functions)
              + "".join(host_check_literal(name) + "\n" for name in literals)
              + body + "\n")
    environment = dict(os.environ)
    environment.update(env or {})
    return subprocess.run(["/bin/bash", "-c", script], env=environment,
                          capture_output=True, text=True)


def host_check_result_functions() -> str:
    """The check's own `ok`/`bad`/`expect`, labels and formats included.

    `ok` and `bad` are one-line definitions, so a single-function cut runs on
    to `expect()`'s closing brace: exactly the three helpers the §2 block
    calls, with the labels the transcript carries.
    """
    return host_check_function("ok")


def host_check_root_block() -> str:
    """The driver's serial-root block, from `root = None` through its print.

    Cut to the print rather than to the next `try:`, so the block is the same
    text wherever a mutant moves it: a driver that opened the transport after
    its first `client.put` must fail the caller's assertion, not this cut.
    """
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index("root = None\n")
    tail = '      f"(relay {root.relay}): every sudo runs there")\n'
    end = text.index(tail, start) + len(tail)
    return text[start:end]


def host_check_console_server_switch() -> str:
    """The `--console-server` switch, cut whole with its literal and export."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index("CONSOLE_SERVER=${CONSOLE_SERVER:-}\n")
    end = text.index("\ndone\n", start) + len("\ndone\n")
    return text[start:end]


def host_check_env_allowlist_block() -> str:
    """§2 of the check — the .env allowlist and the root-only key — cut whole."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    start = text.index("# 2. The .env is the installer's allowlist")
    end = text.index("\n# 3. The listeners", start)
    return text[start:end]


@contextlib.contextmanager
def slow_page(delay: float, code: int = 200):
    """A local HTTP page that answers after ``delay`` seconds, on a free port.

    The subject of the test below, not a sync sleep: the leg's budget is only
    observable against a page that answers slower than the old one.
    """
    body = b"a slow page\n"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server's name)
            time.sleep(delay)
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    class Quiet(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address) -> None:
            # curl's --max-time closes the socket mid-sleep; that is the point.
            return

    server = Quiet(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def matcher_verdict(block: str) -> str:
    """The check's matcher assertion over one Caddy block: ok or bad."""
    statement = host_check_statement("named matchers in the demo block")
    with tempfile.TemporaryDirectory(prefix="odile-matchers-") as directory:
        path = Path(directory) / "block.caddy"
        path.write_text(block, encoding="utf-8")
        result = host_check_arm(("name_set", "matcher_set"), ("DEMO_MATCHERS",),
                                f"BLOCK_FILE={shlex.quote(str(path))}\n{statement}")
    return result.stdout.strip()


def timer_verdict(listing: str) -> str:
    """The check's timer assertion over one `systemctl list-timers` listing."""
    statement = host_check_statement("odile timers on this machine")
    with tempfile.TemporaryDirectory(prefix="odile-timers-") as directory:
        bin_dir = Path(directory) / "bin"
        bin_dir.mkdir()
        systemctl = bin_dir / "systemctl"
        systemctl.write_text("#!/bin/bash\ncat <<'LIST'\n"
                             + listing.rstrip("\n") + "\nLIST\n", encoding="utf-8")
        systemctl.chmod(0o755)
        result = host_check_arm(("name_set", "odile_timer_set"), ("ODILE_TIMERS",),
                                statement,
                                env={"PATH": f"{bin_dir}:{os.environ['PATH']}"})
    return result.stdout.strip()


def caddy_verdict(fields: str) -> str:
    """The check's Caddy case arm over one ``FIELDS`` line: ok or bad."""
    text = CHECK_HOST.read_text(encoding="utf-8")
    hit = text.index('*"caddy_same=True markers=[1, 1] matchers=')
    start = text.rindex('case "$FIELDS" in', 0, hit)
    end = text.index("\nesac", hit)
    block = text[start:end]
    script = ("ok() { printf 'ok\\n'; }\n"
              "bad() { printf 'bad\\n'; }\n"
              + host_check_literal("DEMO_MATCHERS") + "\n"
              + f"FIELDS={shlex.quote(fields)}\n{block}\nesac\n")
    result = subprocess.run(["/bin/bash", "-c", script], capture_output=True,
                            text=True)
    return result.stdout.strip()


def report_caddy(matchers: list[str], *, same: bool = True) -> dict:
    """One report's ``caddy`` object, as apply_demo_public.py writes it."""
    return {"installed_sha256": "a" * 64,
            "live_block_sha256": ("a" if same else "b") * 64,
            "markers": [1, 1], "matchers": list(matchers), "residue_lines": 0}


class HostCheckDriftTests(unittest.TestCase):
    """t_a9edc561: the host check names the demo its own tree ships.

    The matcher set and the timer names are cut out of check_demo_host.sh and
    run here, so a literal edited on one side only reddens in this file instead
    of on the machine. The three matchers are the runbook's (§4); the three
    timers are the nightly backup, the five-minute heartbeat and the unit
    deploy/attest-refresh/ installs.
    """

    def block(self, *names: str) -> str:
        """A Caddy site block that defines ``@name`` for each name, in order."""
        body = "".join(f"\t@{name} path /{name}\n"
                       f"\thandle @{name} {{\n\t\trespond 200\n\t}}\n"
                       for name in names)
        return "site {\n" + body + "}\n"

    def listing(self, *units: str) -> str:
        """A `systemctl list-timers` listing, one timer per unit."""
        return "\n".join(f"n/a n/a n/a {unit} {unit[:-len('.timer')]}.service"
                         for unit in units) + "\n"

    # The matcher set, cut from the expect line that runs on the machine.

    def test_the_matcher_set_passes_in_any_order(self) -> None:
        for order in (("apidocs", "favicon", "tabicons"),
                      ("tabicons", "favicon", "apidocs"),  # the live block's order
                      ("favicon", "tabicons", "apidocs")):
            with self.subTest(order=order):
                self.assertEqual(matcher_verdict(self.block(*order)), "ok")

    def test_a_matcher_this_tree_does_not_ship_fails(self) -> None:
        self.assertEqual(
            matcher_verdict(self.block("apidocs", "favicon", "tabicons", "vendor")),
            "bad")

    def test_a_missing_matcher_fails(self) -> None:
        self.assertEqual(matcher_verdict(self.block("apidocs", "tabicons")), "bad")

    # The same set through the machine's own report and the case arm.

    def test_the_report_matchers_pass_in_any_order(self) -> None:
        fields = host_report_fields(
            {"caddy": report_caddy(["tabicons", "favicon", "apidocs"])})
        self.assertIn("matchers=apidocs favicon tabicons", fields)
        self.assertEqual(caddy_verdict(fields), "ok")

    def test_a_report_matchers_are_a_sorted_set(self) -> None:
        fields = host_report_fields({"caddy": report_caddy(["@tabicons", "apidocs"])})
        self.assertIn("matchers=apidocs tabicons", fields)

    def test_a_report_with_an_extra_matcher_fails(self) -> None:
        fields = host_report_fields(
            {"caddy": report_caddy(["apidocs", "favicon", "tabicons", "vendor"])})
        self.assertIn("vendor", fields)
        self.assertEqual(caddy_verdict(fields), "bad")

    def test_a_report_with_no_matcher_fails(self) -> None:
        fields = host_report_fields({"caddy": report_caddy([])})
        self.assertEqual(caddy_verdict(fields), "bad")

    # The timers, by name.

    def test_the_three_timers_pass_in_systemd_order(self) -> None:
        listing = self.listing("odile-heartbeat.timer", "odile-attest-refresh.timer",
                               "odile-backup-tenant.timer")
        self.assertEqual(timer_verdict(listing), "ok")

    def test_a_fourth_odile_timer_fails(self) -> None:
        listing = self.listing("odile-attest-refresh.timer", "odile-backup-tenant.timer",
                               "odile-claim.timer", "odile-heartbeat.timer")
        self.assertEqual(timer_verdict(listing), "bad")

    def test_a_missing_timer_fails(self) -> None:
        listing = self.listing("odile-attest-refresh.timer", "odile-backup-tenant.timer")
        self.assertEqual(timer_verdict(listing), "bad")

    def test_other_timers_are_not_counted(self) -> None:
        listing = (self.listing("odile-attest-refresh.timer", "odile-backup-tenant.timer",
                                "odile-heartbeat.timer")
                   + "n/a n/a n/a sysstat-collect.timer sysstat-collect.service\n"
                   + "n/a n/a n/a hermes-disk-care.timer hermes-disk-care.service\n")
        self.assertEqual(timer_verdict(listing), "ok")

    def test_the_runbook_names_the_same_three_matchers(self) -> None:
        runbook = (ROOT / "docs" / "runbooks" / "demo-public.md").read_text(encoding="utf-8")
        for name in ("@apidocs", "@favicon", "@tabicons"):
            self.assertIn(name, runbook)


class VerifyLegBudgetTests(unittest.TestCase):
    """The machine's own /verify leg waits for the page it fetches.

    Measured on the demo tenant, 2026-11-21: the page renders in 6.8 s
    (odile-audit's boot-key row walks the tenant's home), and the leg's 10 s
    budget answered '000' once in three runs. This runs the leg's own statement
    from check_demo_host.sh — its real curl — against a page that answers after
    10.5 s: the old budget is red here, the raised one green.
    """

    def test_the_own_name_verify_leg_waits_out_a_page_slower_than_ten_seconds(self) -> None:
        statement = host_check_statement("GET $MACHINE_URL/verify")
        with slow_page(delay=10.5) as url:
            result = host_check_arm((), ("MACHINE_URL",), statement,
                                    env={"MACHINE_URL": url})
        self.assertEqual(result.stdout.strip(), "ok", result.stderr)


class BackupRepoChoiceTests(unittest.TestCase):
    """t_4cb379bf: the check keeps the box the machine was provisioned with.

    On 2026-12-10T10:10Z the check demoted the demo's live off-site box to
    HQ's stand-in: its candidate regex read only the `sftp://user@host` form,
    so the BX11 colon form (`sftp:user@host:path`) yielded no host, and the
    stand-in's host key was never pinned, so every nightly run after that
    failed before auth. These run the check's own choice and pin functions,
    cut from `check_demo_host.sh`, against fixture roots.
    """

    FUNCTIONS = ("sftp_parts", "host_resolves", "landing_host", "seed_repo_url",
                 "choose_backup_repo", "host_key_name", "known_host_entry",
                 "append_lines")
    LITERALS = ("LANDING_BACKUP_USER",)

    def arm(self, body: str, etc: Path, **env: str) -> subprocess.CompletedProcess:
        environment = {"ODILE_ETC": str(etc),
                       "LANDING_URL": env.pop("LANDING_URL", "https://odile.fyi/")}
        environment.update(env)
        return host_check_arm(self.FUNCTIONS, self.LITERALS, body, env=environment)

    def choice(self, etc: Path, override: str = "") -> str:
        """The URL `choose_backup_repo` picks for one fixture root."""
        body = ("URL=$(choose_backup_repo %s odl-test01)\n"
                "printf '%%s\\n' \"$URL\"\nsftp_parts \"$URL\"\n"
                "printf 'host=%%s port=%%s path=%%s user=%%s\\n'"
                " \"$SFTP_HOST\" \"$SFTP_PORT\" \"$SFTP_PATH\" \"$SFTP_USER\""
                % shlex.quote(override))
        result = self.arm(body, etc)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def make_etc(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        directory = tempfile.TemporaryDirectory(prefix="odile-repo-choice-")
        self.addCleanup(directory.cleanup)
        etc = Path(directory.name) / "etc"
        etc.mkdir()
        return directory, etc

    def test_the_colon_form_is_kept_and_parsed(self) -> None:
        """The BX11 form was invisible to the old regex and got demoted."""
        _, etc = self.make_etc()
        (etc / "backup-repo.txt").write_text(
            "sftp:u728180-sub3@localhost:data/restic\n", encoding="utf-8")
        self.assertEqual(self.choice(etc),
                         "sftp:u728180-sub3@localhost:data/restic\n"
                         "host=localhost port= path=data/restic user=u728180-sub3")

    def test_a_url_form_keeps_its_port_and_path(self) -> None:
        _, etc = self.make_etc()
        (etc / "backup-repo.txt").write_text(
            "sftp://odile-backup@localhost:2222/tenants/odl-test01\n",
            encoding="utf-8")
        self.assertEqual(self.choice(etc),
                         "sftp://odile-backup@localhost:2222/tenants/odl-test01\n"
                         "host=localhost port=2222 path=/tenants/odl-test01"
                         " user=odile-backup")

    def test_a_placeholder_candidate_falls_through_to_the_seed(self) -> None:
        """`backup.odile.fyi` is the seed's placeholder, not a destination."""
        _, etc = self.make_etc()
        (etc / "backup-repo.txt").write_text(
            "sftp://odile-backup@does-not-resolve:2222/tenants/odl-test01\n",
            encoding="utf-8")
        seed = {"slug": "odl-test01",
                "backup_repo_url": "sftp:u728180-sub3@localhost:data/restic"}
        (etc / "seed.json").write_text(json.dumps(seed), encoding="utf-8")
        self.assertEqual(self.choice(etc),
                         "sftp:u728180-sub3@localhost:data/restic\n"
                         "host=localhost port= path=data/restic user=u728180-sub3")

    def test_the_stand_in_names_the_account_the_sftp_sshd_allows(self) -> None:
        """sshd_odile_backup.conf's `AllowUsers odile-backup` is the only login."""
        _, etc = self.make_etc()
        repo = self.choice(etc, override="")
        self.assertEqual(repo,
                         "sftp://odile-backup@odile.fyi:2222/tenants/odl-test01\n"
                         "host=odile.fyi port=2222 path=/tenants/odl-test01"
                         " user=odile-backup")

    def test_appending_a_key_to_a_pin_without_a_trailing_newline_starts_a_line(self) -> None:
        """A hand-edited known_hosts may lack the last newline; two keys must not merge."""
        directory, etc = self.make_etc()
        pin = Path(directory.name) / "known_hosts"
        scanned = Path(directory.name) / "scan"
        pin.write_text("[odile.fyi]:2222 ssh-ed25519 AAAAold", encoding="utf-8")
        scanned.write_text("[odile.fyi]:2222 ssh-ed25519 AAAAnew\n", encoding="utf-8")
        body = ("append_lines %s %s\nprintf 'done\\n'\n"
                % (shlex.quote(str(pin)), shlex.quote(str(scanned))))
        result = self.arm(body, etc)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pin.read_text(encoding="utf-8"),
                         "[odile.fyi]:2222 ssh-ed25519 AAAAold\n"
                         "[odile.fyi]:2222 ssh-ed25519 AAAAnew\n")

    def test_appending_to_a_terminated_or_empty_pin_adds_no_blank_line(self) -> None:
        directory, etc = self.make_etc()
        scanned = Path(directory.name) / "scan"
        scanned.write_text("[odile.fyi]:2222 ssh-ed25519 AAAAnew\n", encoding="utf-8")
        for name, before in (("terminated", "[odile.fyi]:2222 ssh-ed25519 AAAAold\n"),
                             ("empty", "")):
            with self.subTest(name=name):
                pin = Path(directory.name) / name
                pin.write_text(before, encoding="utf-8")
                body = ("append_lines %s %s\nprintf 'done\\n'\n"
                        % (shlex.quote(str(pin)), shlex.quote(str(scanned))))
                result = self.arm(body, etc)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(pin.read_text(encoding="utf-8"),
                                 before + "[odile.fyi]:2222 ssh-ed25519 AAAAnew\n")

    def test_an_override_wins_over_a_resolving_live_file(self) -> None:
        _, etc = self.make_etc()
        (etc / "backup-repo.txt").write_text(
            "sftp:u728180-sub3@localhost:data/restic\n", encoding="utf-8")
        self.assertEqual(
            self.choice(etc, override="sftp:other@localhost:data/decoy").splitlines()[0],
            "sftp:other@localhost:data/decoy")

    def test_the_known_hosts_name_follows_the_dialled_port(self) -> None:
        """Port 22 is the bare name; any other port is `[host]:port`."""
        _, etc = self.make_etc()
        body = ("REPO_HOST=localhost\n"
                "printf '%s|' \"$(host_key_name '')\" \"$(host_key_name 22)\""
                " \"$(host_key_name 2222)\"\n")
        result = self.arm(body, etc)
        self.assertEqual(result.stdout.strip(), "localhost|localhost|[localhost]:2222|")

    def test_a_pinned_key_is_found_by_its_host_and_a_missing_one_is_not(self) -> None:
        directory, etc = self.make_etc()
        key = Path(directory.name) / "hostkey"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                        "-C", "fixture", "-f", str(key)], check=True)
        public = (key.with_suffix(".pub")).read_text(encoding="utf-8").split()
        known = Path(directory.name) / "known_hosts"
        known.write_text("localhost %s %s\n[localhost]:2222 %s %s\n"
                         % (public[0], public[1], public[0], public[1]),
                         encoding="utf-8")
        known_arg = shlex.quote(str(known))
        body = ("printf '%%s|' \"$(known_host_entry localhost %s)\""
                " \"$(known_host_entry '[localhost]:2222' %s)\""
                " \"$(known_host_entry elsewhere %s)\"\n"
                % (known_arg, known_arg, known_arg))
        result = self.arm(body, etc)
        fields = result.stdout.strip().split("|")
        self.assertTrue(fields[0].startswith("localhost ssh-ed25519"), fields)
        self.assertTrue(fields[1].startswith("[localhost]:2222 ssh-ed25519"), fields)
        self.assertEqual(fields[2], "")


class HostRootTransportTests(unittest.TestCase):
    """t_48ba41a1: the `--tenant` driver's serial root, driven from cut pieces.

    `serial_console.server_id()` tells a caller to *pass `--console-server`*.
    The check printed that advice and had no such switch, and no unit test
    drove its serial wiring at all — the only evidence was a live A/B. These
    cut the switch and the root block out of `check_demo_host.sh` and run them
    the way the shell and the embedded driver do.
    """

    def run_root_block(self, server: str) -> tuple[list[str], list]:
        calls: list[str] = []
        events: list = []
        root = types.SimpleNamespace(server="test-console-server", relay="sv-test",
                                     close=lambda: None)

        class SerialError(RuntimeError):
            pass

        def connect(value: str):
            calls.append(value)
            events.append("open")
            return root

        class FakeClient:
            def put(self, source: str, remote: str, **_kwargs) -> None:
                events.append(("put", remote))

        namespace = {
            "os": os,
            "serial_console": types.SimpleNamespace(SerialError=SerialError,
                                                    connect=connect),
            "tenant_console": types.SimpleNamespace(
                set_root=lambda value: events.append(("set_root", value))),
            # The block is cut up to the first put; a mutant that moves the
            # transport below one has to fail an assertion here, not a NameError.
            "client": FakeClient(),
            "script_path": "/tmp/check.sh",
            "password_path": "/tmp/pass",
            "backup_path": "/tmp/backup.py",
            "REMOTE_SCRIPT": "/run/check.sh",
            "REMOTE_PW": "/run/pass",
            "REMOTE_BACKUP": "/run/backup.py",
        }
        with unittest.mock.patch.dict(os.environ, {"CONSOLE_SERVER": server}):
            exec(compile(host_check_root_block(), "check_demo_host-root", "exec"),
                 namespace)
        return calls, events

    def test_the_root_opens_before_the_first_write(self) -> None:
        block = host_check_root_block()
        self.assertIn("tenant_console.set_root(root)", block)
        self.assertNotIn("client.put(", block)
        text = CHECK_HOST.read_text(encoding="utf-8")
        self.assertLess(text.index("root = serial_console.connect("),
                        text.index("    module_digests = upload(client)"))
        _, events = self.run_root_block("")
        self.assertEqual(
            [event if isinstance(event, str) else event[0] for event in events],
            ["open", "set_root"])

    def test_the_driver_hands_the_server_id_to_the_transport(self) -> None:
        calls, _ = self.run_root_block("abc12345")
        self.assertEqual(calls, ["abc12345"])
        # No switch and no file value: the transport's own default applies.
        calls, _ = self.run_root_block("")
        self.assertEqual(calls, [""])

    def run_switch(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        script = (
            "set -u\n"
            + host_check_console_server_switch()
            + "printf 'mode=%s console=%s child=%s\\n' \"$MODE\" \"$CONSOLE_SERVER\""
              " \"$(/bin/bash -c 'printf %s \"$CONSOLE_SERVER\"')\"\n")
        environment = {name: value for name, value in os.environ.items()
                       if name != "CONSOLE_SERVER"}
        environment.update(env or {})
        return subprocess.run(["/bin/bash", "-c", script, "check_demo_host.sh", *args],
                              env=environment, capture_output=True, text=True)

    def test_the_tenant_switch_takes_the_console_server(self) -> None:
        result = self.run_switch("--tenant", "--console-server", "abc12345")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         "mode=tenant console=abc12345 child=abc12345")

    def test_the_equals_form_and_the_environment_carry_it_too(self) -> None:
        result = self.run_switch("--tenant", "--console-server=abc12345")
        self.assertEqual(result.stdout.strip(),
                         "mode=tenant console=abc12345 child=abc12345")
        result = self.run_switch("--tenant", env={"CONSOLE_SERVER": "envval"})
        self.assertEqual(result.stdout.strip(),
                         "mode=tenant console=envval child=envval")
        result = self.run_switch("--tenant")
        self.assertEqual(result.stdout.strip(), "mode=tenant console= child=")
        # `--local` runs as root on the machine; the switch is accepted there
        # too so one command line works in both modes.
        result = self.run_switch("--local", "--console-server", "xyz98765")
        self.assertEqual(result.stdout.strip(),
                         "mode=local console=xyz98765 child=xyz98765")

    def test_a_switch_without_a_value_is_refused(self) -> None:
        result = self.run_switch("--tenant", "--console-server")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--console-server needs a server id", result.stderr)


class EnvAllowlistTests(unittest.TestCase):
    """§2 of the check: the profile `.env` allowlist and the root-only key.

    Round 1 of t_ac8e31ef left these three rows pinned only by the live
    116/116 transcript. All three are exercised here against fixture roots: a
    profile `.env`, a fixture `/etc/odile`, a `systemctl` stub, and a real
    process whose environment does — or does not — carry the key.
    """

    KEY = "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"
    GOOD_ENV = (
        "HERMES_DASHBOARD_BASIC_AUTH_USERNAME=***\n"
        "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=***\n"
        "HERMES_DASHBOARD_BASIC_AUTH_SECRET=***\n")

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="odile-env-allowlist-")
        self.addCleanup(self.directory.cleanup)
        base = Path(self.directory.name)
        self.etc = base / "etc"
        self.etc.mkdir()
        key_env = self.etc / "key.env"
        key_env.write_text(f"{self.KEY}=fixture\n", encoding="utf-8")
        key_env.chmod(0o600)
        self.profile_env = self.etc / "profile.env"
        self.bin = base / "bin"
        self.bin.mkdir()
        stub = self.bin / "systemctl"
        stub.write_text(
            "#!/bin/bash\n"
            'case "$*" in\n'
            "    *EnvironmentFiles*) printf '%s\\n' \"${STUB_ENV_FILES:-}\" ;;\n"
            "    *MainPID*) printf '%s\\n' \"${STUB_PID:-}\" ;;\n"
            "esac\n", encoding="utf-8")
        stub.chmod(0o755)

    def process(self, *, carries: bool) -> str:
        """A live process whose /proc/<pid>/environ does or does not carry the key."""
        environment = {name: value for name, value in os.environ.items()
                       if name != self.KEY}
        if carries:
            environment[self.KEY] = "fixture"
        handle = subprocess.Popen(["/bin/sleep", "30"], env=environment)
        self.addCleanup(handle.wait)
        self.addCleanup(handle.kill)
        return str(handle.pid)

    def failures(self, profile: str, *, env_files: str | None = None,
                 carries: bool = True) -> tuple[list[str], subprocess.CompletedProcess]:
        self.profile_env.write_text(profile, encoding="utf-8")
        body = (f"ENV_PATH={shlex.quote(str(self.profile_env))}\n"
                f"ODILE_ETC={shlex.quote(str(self.etc))}\n"
                + host_check_env_allowlist_block())
        script = ("set -u\nPASS=0\nFAIL=0\n"
                  + host_check_result_functions() + body + "\n")
        environment = dict(os.environ)
        environment.update({
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "STUB_ENV_FILES": (str(self.etc / "key.env")
                               if env_files is None else env_files),
            "STUB_PID": self.process(carries=carries),
        })
        result = subprocess.run(["/bin/bash", "-c", script], env=environment,
                                capture_output=True, text=True)
        return ([line[len("FAIL "):] for line in result.stdout.splitlines()
                 if line.startswith("FAIL ")], result)

    def test_a_clean_machine_passes_every_row(self) -> None:
        failures, result = self.failures(self.GOOD_ENV)
        self.assertEqual(failures, [], result.stdout + result.stderr)
        for label in ("lines outside the allowlist: 0",
                      "allowlisted lines: 3",
                      "seat-secret lines: 0",
                      "inference-key lines in the profile .env: 0",
                      "odile-agent's EnvironmentFile names",
                      "key.env inference-key lines: 1",
                      "the gateway process environment carries the key: 1"):
            self.assertIn("ok   " + label, result.stdout)

    def test_an_inference_key_in_the_profile_env_fails(self) -> None:
        failures, result = self.failures(self.GOOD_ENV + f"{self.KEY}=leaked\n")
        # The key line is also outside the three-name allowlist; both rows
        # red, which is what the live check does with the same bytes.
        self.assertIn("inference-key lines in the profile .env: got '1', expected '0'",
                      failures, result.stdout)
        self.assertIn("lines outside the allowlist: got '1', expected '0'",
                      failures, result.stdout)

    def test_a_seat_secret_outside_the_allowlist_fails(self) -> None:
        failures, result = self.failures(self.GOOD_ENV + "GITHUB_TOKEN=leaked\n")
        self.assertIn("lines outside the allowlist: got '1', expected '0'",
                      failures, result.stdout)
        self.assertIn("seat-secret lines: got '1', expected '0'",
                      failures, result.stdout)

    def test_a_unit_without_the_environment_file_fails(self) -> None:
        failures, result = self.failures(self.GOOD_ENV, env_files="/etc/other.env")
        self.assertTrue(any("EnvironmentFile does not name" in failure
                            for failure in failures), result.stdout)

    def test_a_gateway_process_without_the_key_fails(self) -> None:
        failures, result = self.failures(self.GOOD_ENV, carries=False)
        self.assertEqual(
            failures,
            ["the gateway process environment carries the key: got '0', expected '1'"],
            result.stdout)


class BackupModulePlacementTests(unittest.TestCase):
    """t_3b64ce01: the modules `backup.py` imports from its own directory.

    v3.13 (2026-12-09-1) gave `scripts/backup.py` siblings it imports from
    the directory it is installed into — `repo_key` for every restic call,
    `tls_cert` for the heartbeat's certificate digest, and `recovery_key` for
    the recovery flow — and the installer writes all three
    (`ensure_modules_source`). A warm-moved tenant does not re-run the
    installer, and the demo check uploaded only the program, so its
    `backup.py` died `ModuleNotFoundError: repo_key` on every run. These run
    the check's own `install_modules`, cut from `check_demo_host.sh`, against
    fixture roots: an absent module is installed from the upload, a machine's
    own module is never rewritten, and a missing one is named.
    """

    NAMES = ("recovery_key", "repo_key", "tls_cert", "heartbeat")

    def root(self) -> tuple[Path, Path]:
        """A fixture `$ODILE_LIB` and `$ODILE_RUN`, both empty."""
        directory = tempfile.TemporaryDirectory(prefix="odile-backup-modules-")
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        lib = base / "usr-local-lib-odile"
        run = base / "run"
        lib.mkdir()
        run.mkdir()
        return lib, run

    def upload(self, run: Path, payloads: dict[str, bytes]) -> dict[str, str]:
        """Write this run's uploaded copies under ``run``; return their shas."""
        shas = {}
        for name, payload in payloads.items():
            (run / f"odile-{name}.py").write_bytes(payload)
            shas[name] = hashlib.sha256(payload).hexdigest()
        return shas

    def placement(self, lib: Path, run: Path,
                  shas: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        """Run the check's placement block over one fixture root, its real verbs."""
        script = (
            "set -u\n"
            "ok() { printf 'ok   %s\\n' \"$*\"; }\n"
            "bad() { printf 'FAIL %s\\n' \"$*\"; }\n"
            "note() { printf '     %s\\n' \"$*\"; }\n"
            + host_check_function("module_sha")
            + host_check_function("install_modules")
            + host_check_literal("MODULE_NAMES") + "\n"
            + host_check_literal("ODILE_LIB") + "\n"
            + host_check_literal("ODILE_RUN") + "\n"
            + "install_modules\n")
        environment = {name: value for name, value in os.environ.items()
                       if not name.endswith("_SHA")}
        environment.update({"ODILE_LIB": str(lib), "ODILE_RUN": str(run)})
        for name, sha in (shas or {}).items():
            environment[f"{name.upper()}_SHA"] = sha
        return subprocess.run(["/bin/bash", "-c", script], env=environment,
                              capture_output=True, text=True)

    @unittest.skipUnless(os.geteuid() == 0, "install -o root -g root needs root")
    def test_the_absent_modules_are_installed_from_the_upload(self) -> None:
        """The warm-move shape: the program is there, none of its siblings."""
        lib, run = self.root()
        (lib / "backup.py").write_bytes(b"# the machine's program\n")
        (lib / "backup.py").chmod(0o755)
        payloads = {name: f"# {name} from the tree\n".encode() for name in self.NAMES}
        shas = self.upload(run, payloads)
        result = self.placement(lib, run, shas)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        for name in self.NAMES:
            target = lib / f"{name}.py"
            self.assertTrue(target.is_file(), result.stdout)
            self.assertEqual(target.read_bytes(), payloads[name])
            self.assertEqual(target.stat().st_mode & 0o777, 0o755)
            self.assertIn(f"installed {target} (uploaded with this check", result.stdout)
        # The program's own copy is untouched: this block places siblings only.
        self.assertEqual((lib / "backup.py").read_bytes(), b"# the machine's program\n")

    @unittest.skipUnless(os.geteuid() == 0, "install -o root -g root needs root")
    def test_a_machines_own_module_is_kept_and_the_transcript_says_so(self) -> None:
        """An existing module wins; the tree's sha is printed beside it."""
        lib, run = self.root()
        old = b"# the machine's repo_key, from an older release\n"
        (lib / "repo_key.py").write_bytes(old)
        (lib / "repo_key.py").chmod(0o755)
        payloads = {name: f"# {name} from the tree\n".encode() for name in self.NAMES}
        shas = self.upload(run, payloads)
        result = self.placement(lib, run, shas)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((lib / "repo_key.py").read_bytes(), old)
        self.assertIn(f"kept         {lib / 'repo_key.py'}", result.stdout)
        self.assertIn("the machine's copy wins", result.stdout)
        # Both copies are named, so an operator can see which one the run kept.
        self.assertIn(hashlib.sha256(old).hexdigest()[:12], result.stdout)
        self.assertIn(shas["repo_key"][:12], result.stdout)
        for name in ("recovery_key", "tls_cert"):
            self.assertEqual((lib / f"{name}.py").read_bytes(), payloads[name])

    @unittest.skipUnless(os.geteuid() == 0, "install -o root -g root needs root")
    def test_a_module_that_matches_this_checkout_is_reported_as_present(self) -> None:
        lib, run = self.root()
        payloads = {name: f"# {name} from the tree\n".encode() for name in self.NAMES}
        for name, payload in payloads.items():
            (lib / f"{name}.py").write_bytes(payload)
            (lib / f"{name}.py").chmod(0o755)
        result = self.placement(lib, run, self.upload(run, payloads))
        self.assertNotIn("FAIL", result.stdout)
        self.assertNotIn("kept ", result.stdout)
        for name in self.NAMES:
            self.assertIn(f"{lib / (name + '.py')} exists (sha256 ", result.stdout)

    def test_a_missing_module_with_no_upload_is_named(self) -> None:
        """A `--local` run on a warm-moved machine that was not uploaded to."""
        lib, run = self.root()
        result = self.placement(lib, run)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in self.NAMES:
            self.assertIn(f"FAIL {lib / f'{name}.py'} is missing", result.stdout)
        self.assertIn("backup.py imports", result.stdout)

    @unittest.skipUnless(os.geteuid() == 0, "install -o root -g root needs root")
    def test_a_corrupt_upload_is_refused_and_not_installed(self) -> None:
        lib, run = self.root()
        (run / "odile-repo_key.py").write_bytes(b"# truncated\n")
        result = self.placement(lib, run, {"repo_key": "0" * 64})
        self.assertIn("FAIL the uploaded repo_key module is not this checkout's", result.stdout)
        self.assertFalse((lib / "repo_key.py").exists())

    def test_the_program_and_the_modules_share_one_directory(self) -> None:
        """One `$ODILE_LIB` decides where both land; a test points it at a root."""
        self.assertEqual(host_check_literal("BACKUP"), "BACKUP=$ODILE_LIB/backup.py")
        self.assertEqual(host_check_literal("ODILE_LIB"),
                         "ODILE_LIB=${ODILE_LIB:-/usr/local/lib/odile}")

    def test_the_names_are_the_modules_the_shipped_programs_import(self) -> None:
        """A sibling added to the programs has to reach the check's list.

        Both forms count: `backup.py` loads its siblings with
        `sibling_module("…")`, while `heartbeat.py` reaches `tls_cert` with a
        plain `import` inside the function that reads it. A census that reads
        only the first form cannot see a module the shipped programs really
        import.
        """
        scripts = ROOT / "scripts"
        siblings = {path.stem for path in scripts.glob("*.py")}
        imported = set()
        for path in sorted(scripts.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            imported.update(re.findall(r'sibling_module\(\s*"([a-z_]+)"\s*\)', text))
            for name in re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)",
                                   text, re.MULTILINE):
                if name in siblings and name != path.stem:
                    imported.add(name)
        self.assertIn("tls_cert", imported)
        self.assertEqual(imported, set(self.NAMES))


class TenantModuleUploadTests(unittest.TestCase):
    """t_3b64ce01: `--tenant` uploads the modules beside the program."""

    NAMES = BackupModulePlacementTests.NAMES

    def namespace(self, scripts: Path) -> dict:
        namespace: dict = {
            "os": os,
            "hashlib": hashlib,
            "sys": types.SimpleNamespace(argv=["check"] * 9 + [" ".join(self.NAMES)]),
        }
        for literal in ("MODULE_NAMES", "REMOTE_SCRIPT", "REMOTE_PW",
                        "REMOTE_BACKUP", "REMOTE_MODULES"):
            exec(driver_literal(literal), namespace)
        namespace.update({
            "script_path": str(scripts / "check_demo_host.sh"),
            "password_path": str(scripts / "pass"),
            "backup_path": str(scripts / "backup.py"),
        })
        return namespace

    def test_every_module_is_uploaded_and_its_tree_sha_returned(self) -> None:
        with tempfile.TemporaryDirectory(prefix="odile-upload-") as directory:
            scripts = Path(directory)
            payloads = {"backup": b"# the program\n",
                        **{name: f"# {name}\n".encode() for name in self.NAMES}}
            for name, payload in payloads.items():
                (scripts / f"{name}.py").write_bytes(payload)
            namespace = self.namespace(scripts)
            exec(compile(driver_function("upload"), "check_demo_host-driver", "exec"),
                 namespace)
            puts: list[tuple[str, str]] = []

            class FakeClient:
                def put(self, local: str, remote: str, **_kwargs) -> None:
                    puts.append((Path(local).name, remote))

            digests = namespace["upload"](FakeClient())
        self.assertEqual(
            {remote for _, remote in puts},
            {"/run/odile-check-demo-host.sh", "/run/odile-check-demo-host.pass",
             "/run/odile-backup.py"}
            | {f"/run/odile-{name}.py" for name in self.NAMES})
        self.assertEqual({name for name, _ in puts},
                         {"check_demo_host.sh", "pass", "backup.py"}
                         | {f"{name}.py" for name in self.NAMES})
        self.assertEqual(
            digests,
            {name: hashlib.sha256(payloads[name]).hexdigest() for name in self.NAMES})

    def test_the_shell_passes_the_names_to_the_driver_and_the_shas_to_the_run(self) -> None:
        text = CHECK_HOST.read_text(encoding="utf-8")
        start = text.index("VERDICT=$(python3 - ")
        argv = text[start:text.index("import json", start)]
        self.assertIn('"${MODULE_NAMES[*]}"', argv)
        launch = text[text.index("    launch = ("):]
        launch = launch[:launch.index(")\n")]
        self.assertIn("module_env", launch)
        self.assertIn("--setenv={name.upper()}_SHA=", text)

    def test_the_uploads_are_cleaned_up_with_the_program(self) -> None:
        text = CHECK_HOST.read_text(encoding="utf-8")
        start = text.index("REMOTE_FILES = (")
        block = text[start:text.index(")\n", start)]
        self.assertIn("odile-{name}.py", block)
        self.assertIn("MODULE_NAMES", block)


class SeedRouteMigrationTests(unittest.TestCase):
    """A warm-moved demo migrates the seed's frozen pre-E1 route (t_569719c1).

    A tenant moved from pre-E1 to the near-e2ee config keeps the seeded row's
    persisted `model_config.gateway_runtime` (`provider: custom`, the old
    model). Hermes's `resume_route` reads that nested route before config.yaml,
    so the demo's front door would bypass near-e2ee forever unless the apply
    migrates the route itself and keeps every other part of the row.
    """

    STALE_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"

    def setUp(self) -> None:
        self.module = apply_module()
        self.con = self.module.sqlite3.connect(":memory:")
        self.con.executescript(self.module.SCHEMA)
        self.addCleanup(self.con.close)

    def pre_e1_seed(self) -> str:
        m = self.module
        m.insert_seed(self.con, 1000.0, "Welcome.\n")
        m.receipt(self.con, 1000.0)
        self.con.execute(
            "UPDATE sessions SET model = ?, model_config = ?, title = ?, pinned = 0,"
            " archived = 1, message_count = 5 WHERE id = ?",
            (self.STALE_MODEL,
             json.dumps({"seeded": True,
                         "gateway_runtime": {"provider": "custom",
                                             "base_url": m.NEAR_BASE_URL,
                                             "model": self.STALE_MODEL}}),
             "a judge renamed this", m.SESSION_ID))
        self.con.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, message_uid,"
            " active, compacted, display_order) VALUES (?,?,?,?,?,?,?,?)",
            (m.SESSION_ID, "assistant", "a later turn", 1500.0, "uid", 1, 0, 3))
        return m.RECEIPT_PREFIX + m.SESSION_ID

    def test_a_pre_e1_seed_route_is_migrated_and_the_rest_is_kept(self) -> None:
        m = self.module
        receipt_key = self.pre_e1_seed()
        before_receipt = self.con.execute("SELECT value FROM state_meta WHERE key = ?",
                                          (receipt_key,)).fetchone()[0]
        self.assertTrue(m.migrate_seed_route(self.con))
        model, raw = self.con.execute(
            "SELECT model, model_config FROM sessions WHERE id = ?",
            (m.SESSION_ID,)).fetchone()
        config = json.loads(raw)
        self.assertEqual(model, m.SESSION_MODEL)
        self.assertEqual(config["gateway_runtime"],
                         {"provider": m.PROVIDER_NAME, "base_url": m.NEAR_BASE_URL,
                          "model": m.SESSION_MODEL})
        self.assertTrue(config["seeded"], "the seed's other model_config keys are kept")
        self.assertEqual(
            self.con.execute("SELECT title, pinned, archived, message_count FROM sessions"
                             " WHERE id = ?", (m.SESSION_ID,)).fetchone(),
            ("a judge renamed this", 0, 1, 5),
            "the seed's title and flags are the owner's")
        self.assertEqual(self.con.execute("SELECT count(*) FROM messages WHERE session_id = ?",
                                          (m.SESSION_ID,)).fetchone()[0], 3,
                         "the seed's messages are untouched")
        self.assertEqual(self.con.execute("SELECT value FROM state_meta WHERE key = ?",
                                          (receipt_key,)).fetchone()[0], before_receipt,
                         "the seed's receipt pointer is untouched")
        self.assertEqual(m.seed_route_problem(model, raw), "")
        self.assertFalse(m.migrate_seed_route(self.con), "a second apply is a no-op")

    def test_a_near_e2ee_seed_route_is_left_byte_identical(self) -> None:
        m = self.module
        m.insert_seed(self.con, 1000.0, "Welcome.\n")
        config = {"seeded": True, "gateway_runtime": {
            "provider": m.PROVIDER_NAME, "base_url": m.NEAR_BASE_URL,
            "api_mode": "chat_completions", "model": m.SESSION_MODEL,
            "fallback_active": False}}
        self.con.execute("UPDATE sessions SET model = ?, model_config = ? WHERE id = ?",
                         (m.SESSION_MODEL, json.dumps(config), m.SESSION_ID))
        before = self.con.execute("SELECT model, model_config FROM sessions WHERE id = ?",
                                  (m.SESSION_ID,)).fetchone()
        self.assertFalse(m.migrate_seed_route(self.con))
        after = self.con.execute("SELECT model, model_config FROM sessions WHERE id = ?",
                                 (m.SESSION_ID,)).fetchone()
        self.assertEqual(after, before)

    def test_a_fresh_seed_without_a_persisted_route_is_converged(self) -> None:
        m = self.module
        m.insert_seed(self.con, 1000.0, "Welcome.\n")
        row = self.con.execute("SELECT model, model_config FROM sessions WHERE id = ?",
                               (m.SESSION_ID,)).fetchone()
        self.assertEqual(m.seed_route_problem(*row), "",
                         "a row with no frozen route resolves from config.yaml")
        self.assertFalse(m.migrate_seed_route(self.con))

    def test_a_top_level_pre_e1_route_is_migrated(self) -> None:
        m = self.module
        m.insert_seed(self.con, 1000.0, "Welcome.\n")
        self.con.execute(
            "UPDATE sessions SET model = ?, model_config = ? WHERE id = ?",
            (self.STALE_MODEL,
             json.dumps({"seeded": True, "provider": "custom",
                         "base_url": m.NEAR_BASE_URL, "model": self.STALE_MODEL}),
             m.SESSION_ID))
        self.assertTrue(m.migrate_seed_route(self.con))
        model, raw = self.con.execute(
            "SELECT model, model_config FROM sessions WHERE id = ?",
            (m.SESSION_ID,)).fetchone()
        config = json.loads(raw)
        self.assertEqual(model, m.SESSION_MODEL)
        self.assertEqual((config["provider"], config["base_url"], config["model"]),
                         (m.PROVIDER_NAME, m.NEAR_BASE_URL, m.SESSION_MODEL))
        self.assertEqual(config["gateway_runtime"] if "gateway_runtime" in config else None,
                         None, "no nested route is invented where there was none")
        self.assertFalse(m.migrate_seed_route(self.con))

    def test_a_custom_billing_route_is_migrated(self) -> None:
        """Hermes's `resume_route` reads the billing columns as a third route."""
        m = self.module
        m.insert_seed(self.con, 1000.0, "Welcome.\n")
        self.con.execute(
            "UPDATE sessions SET billing_provider = 'custom', billing_base_url = ?,"
            " model_config = ? WHERE id = ?",
            (m.NEAR_BASE_URL, json.dumps({"seeded": True}), m.SESSION_ID))
        row = m._seed_row(self.con)
        self.assertIn("billing_provider", m.seed_route_problem(*row),
                      "a seed row billed to the custom route is stale")
        self.assertEqual(m.seed_persisted_route(*row[1:], model=m.SESSION_MODEL),
                         {"provider": "custom", "base_url": m.NEAR_BASE_URL,
                          "model": m.SESSION_MODEL},
                         "the report names the custom route the billing columns pin")
        self.assertTrue(m.migrate_seed_route(self.con))
        self.assertEqual(
            self.con.execute("SELECT billing_provider, billing_base_url FROM sessions"
                             " WHERE id = ?", (m.SESSION_ID,)).fetchone(),
            (m.PROVIDER_NAME, m.NEAR_BASE_URL),
            "the billing columns move to near-e2ee / Near AI")
        self.assertEqual(m.seed_route_problem(*m._seed_row(self.con)), "")
        self.assertFalse(m.migrate_seed_route(self.con), "a second apply is a no-op")
        self.assertEqual(
            self.con.execute("SELECT title, pinned FROM sessions WHERE id = ?",
                             (m.SESSION_ID,)).fetchone(),
            (m.SESSION_TITLE, 1), "the seed's title and pinned flag are untouched")


class WarmApplySeedRouteTests(unittest.TestCase):
    """`ensure_session` (the apply's seed step) migrates a warm pre-E1 row."""

    STALE_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"

    def setUp(self) -> None:
        self.module = apply_module()
        tmp = tempfile.mkdtemp(prefix="odile-seed-route-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.db = Path(tmp) / "state.db"
        con = sqlite3.connect(self.db)
        con.executescript(self.module.SCHEMA)
        con.commit()
        con.close()
        self.start = Path(tmp) / "start-here.md"
        self.start.write_text("Welcome to the demo.\n", encoding="utf-8")
        self.original = (self.module.STATE_DB, self.module.START_HERE)
        setattr(self.module, "STATE_DB", self.db)
        setattr(self.module, "START_HERE", self.start)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        setattr(self.module, "STATE_DB", self.original[0])
        setattr(self.module, "START_HERE", self.original[1])

    def _run(self, *extra: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), unittest.mock.patch("os.chown"):
            code = self.module.main(["--write", "--session-only", *extra])
        return code, out.getvalue()

    def _seed_pre_e1(self) -> None:
        code, _ = self._run()
        self.assertEqual(code, 0)
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "UPDATE sessions SET model = ?, model_config = ?, title = ?, pinned = 0"
                " WHERE id = ?",
                (self.STALE_MODEL,
                 json.dumps({"seeded": True,
                             "gateway_runtime": {"provider": "custom",
                                                 "base_url": self.module.NEAR_BASE_URL,
                                                 "model": self.STALE_MODEL}}),
                 "a judge renamed this", self.module.SESSION_ID))
            con.commit()
        finally:
            con.close()

    def test_apply_migrates_a_pre_e1_seed_route_then_reports_same(self) -> None:
        self._seed_pre_e1()
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("moved the seeded session route", out)
        con = sqlite3.connect(self.db)
        try:
            model, raw = con.execute(
                "SELECT model, model_config FROM sessions WHERE id = ?",
                (self.module.SESSION_ID,)).fetchone()
            title, pinned = con.execute(
                "SELECT title, pinned FROM sessions WHERE id = ?",
                (self.module.SESSION_ID,)).fetchone()
        finally:
            con.close()
        self.assertEqual(model, self.module.SESSION_MODEL)
        route = json.loads(raw)["gateway_runtime"]
        self.assertEqual((route["provider"], route["base_url"], route["model"]),
                         (self.module.PROVIDER_NAME, self.module.NEAR_BASE_URL,
                          self.module.SESSION_MODEL))
        self.assertEqual((title, pinned), ("a judge renamed this", 0),
                         "the row's title and flags stay the owner's")

        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("same", out)
        self.assertNotIn("moved the seeded session route", out)

    def test_dry_run_plans_the_move_and_writes_nothing(self) -> None:
        self._seed_pre_e1()
        code, out = self._run("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would move the seeded session route", out)
        con = sqlite3.connect(self.db)
        try:
            model, raw = con.execute(
                "SELECT model, model_config FROM sessions WHERE id = ?",
                (self.module.SESSION_ID,)).fetchone()
        finally:
            con.close()
        self.assertEqual(model, self.STALE_MODEL)
        self.assertEqual(json.loads(raw)["gateway_runtime"]["provider"], "custom")

    def test_apply_migrates_a_billing_only_custom_seed_route(self) -> None:
        """A row with no model_config route and billing `custom` is stale."""
        code, _ = self._run()
        self.assertEqual(code, 0)
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "UPDATE sessions SET billing_provider = 'custom', billing_base_url = ?,"
                " model_config = ? WHERE id = ?",
                (self.module.NEAR_BASE_URL, json.dumps({"seeded": True}),
                 self.module.SESSION_ID))
            con.commit()
        finally:
            con.close()
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("moved the seeded session route", out)
        con = sqlite3.connect(self.db)
        try:
            row = con.execute(
                "SELECT model, billing_provider, billing_base_url FROM sessions"
                " WHERE id = ?", (self.module.SESSION_ID,)).fetchone()
        finally:
            con.close()
        self.assertEqual(row, (self.module.SESSION_MODEL, self.module.PROVIDER_NAME,
                               self.module.NEAR_BASE_URL))
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("same", out)
        self.assertNotIn("moved the seeded session route", out)


class CheckSeedRouteTests(unittest.TestCase):
    """check_demo_public.py reds a seed whose resolved route is still `custom`."""

    STALE_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"

    def setUp(self) -> None:
        self.check = check_module()

    def test_a_near_e2ee_seed_route_passes(self) -> None:
        self.assertEqual(self.check.seed_route_problem({
            "id": self.check.SESSION_ID, "messages": 42, "model": self.check.SESSION_MODEL,
            "route": {"provider": self.check.PROVIDER_NAME,
                      "base_url": self.check.NEAR_BASE_URL,
                      "model": self.check.SESSION_MODEL}}), "")
        self.assertEqual(self.check.seed_route_problem({
            "id": self.check.SESSION_ID, "messages": 42,
            "model": self.check.SESSION_MODEL, "route": None}), "")

    def test_a_custom_seed_route_fails_naming_the_provider(self) -> None:
        problem = self.check.seed_route_problem({
            "id": self.check.SESSION_ID, "messages": 42,
            "model": self.STALE_MODEL,
            "route": {"provider": "custom", "base_url": self.check.NEAR_BASE_URL,
                      "model": self.STALE_MODEL}})
        self.assertIn(self.STALE_MODEL, problem)
        self.assertIn(self.check.SESSION_MODEL, problem)
        wrong_provider = self.check.seed_route_problem({
            "id": self.check.SESSION_ID, "messages": 42,
            "model": self.check.SESSION_MODEL,
            "route": {"provider": "custom", "base_url": self.check.NEAR_BASE_URL,
                      "model": self.check.SESSION_MODEL}})
        self.assertIn("custom", wrong_provider)
        self.assertIn("near-e2ee", wrong_provider)

    def test_a_billing_derived_custom_route_fails_the_check(self) -> None:
        apply = apply_module()
        route = apply.seed_persisted_route(
            json.dumps({"seeded": True}), "custom", apply.NEAR_BASE_URL,
            apply.SESSION_MODEL)
        problem = self.check.seed_route_problem({
            "model": self.check.SESSION_MODEL, "route": route})
        self.assertIn("custom", problem)
        self.assertIn(self.check.PROVIDER_NAME, problem)

    def test_a_route_without_a_base_url_takes_the_provider_row_endpoint(self) -> None:
        self.assertEqual(self.check.seed_route_problem({
            "model": self.check.SESSION_MODEL,
            "route": {"provider": self.check.PROVIDER_NAME, "base_url": None,
                      "model": self.check.SESSION_MODEL}}), "")
        self.assertIn("base_url", self.check.seed_route_problem({
            "model": self.check.SESSION_MODEL,
            "route": {"provider": self.check.PROVIDER_NAME,
                      "base_url": "https://elsewhere.example/v1",
                      "model": self.check.SESSION_MODEL}}))

    def test_resume_info_on_custom_fails(self) -> None:
        self.assertIn("custom", self.check.seed_resume_problem({
            "info": {"provider": "custom", "model": self.STALE_MODEL}}))
        self.assertIn(self.check.SESSION_MODEL, self.check.seed_resume_problem({
            "info": {"provider": self.check.PROVIDER_NAME, "model": self.STALE_MODEL}}))
        self.assertEqual(self.check.seed_resume_problem({
            "info": {"provider": self.check.PROVIDER_NAME,
                     "model": self.check.SESSION_MODEL}}), "")

    def fake_state(self, route_provider: str) -> dict:
        committed = hashlib.sha256(self.check.COMMITTED_BLOCK.read_bytes()).hexdigest()
        timer = hashlib.sha256(
            (self.check.HERE / "odile-attest-refresh.timer").read_bytes()).hexdigest()
        return {
            "config": {"near_ai_direct": True},
            "provider": {"name": self.check.PROVIDER_NAME,
                         "base_url": self.check.NEAR_BASE_URL,
                         "key_env": self.check.NEAR_KEY_ENV},
            "env_keys": [],
            "verify": {"demo_lede": True, "demo_command": True,
                       "demo_command_after_machine": True, "customer_lede": False,
                       "rollback": True},
            "caddy": {"installed_sha256": committed, "live_block_sha256": committed,
                      "markers": [1, 1], "matchers": [], "residue_lines": 0,
                      "active": "active"},
            "attest_refresh": {"timer": "active", "enabled": "enabled",
                               "result": "success",
                               "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                           time.gmtime()),
                               "unit_sha256": timer},
            "session": {"id": self.check.SESSION_ID, "messages": 42,
                        "model": self.check.SESSION_MODEL,
                        "route": {"provider": route_provider,
                                  "base_url": self.check.NEAR_BASE_URL,
                                  "model": self.check.SESSION_MODEL}},
        }

    def test_tenant_checks_prints_a_failing_row_for_a_custom_seed(self) -> None:
        state = self.fake_state("custom")

        class Console:
            def run(self, command, check=True):
                return {"stdout": "", "stderr": "", "code": 0}

        out = io.StringIO()
        self.check.tenant_state = lambda console, password="": (state, console)
        self.check.no_demo_units = lambda console: None
        with contextlib.redirect_stdout(out):
            self.check.tenant_checks(Console())
        text = out.getvalue()
        self.assertEqual(self.check.FAILED, 1, text)
        self.assertIn("FAIL the seeded session", text)
        self.assertIn("custom", text)

    def test_tenant_checks_passes_a_near_e2ee_seed(self) -> None:
        state = self.fake_state(self.check.PROVIDER_NAME)

        class Console:
            def run(self, command, check=True):
                return {"stdout": "", "stderr": "", "code": 0}

        out = io.StringIO()
        self.check.tenant_state = lambda console, password="": (state, console)
        self.check.no_demo_units = lambda console: None
        with contextlib.redirect_stdout(out):
            self.check.tenant_checks(Console())
        self.assertEqual(self.check.FAILED, 0, out.getvalue())

    def test_seed_turn_check_reds_a_resume_on_custom(self) -> None:
        marker = {"value": None}
        stale = self.STALE_MODEL

        class Console:
            def call(self, method, params, timeout=60):
                if method == "session.resume":
                    rows = [{"role": "user", "content": "Start here — Odile demo"},
                            {"role": "assistant", "content": "Welcome."}]
                    if marker["value"]:
                        rows.append({"role": "assistant", "content": marker["value"]})
                    return {"error": None, "result": {
                        "info": {"provider": "custom", "model": stale},
                        "messages": rows}}
                if method == "prompt.submit":
                    marker["value"] = str(params.get("text", "")).split(": ")[-1]
                    return {"error": None, "result": {}}
                return {"error": None, "result": {}}

        out = io.StringIO()
        with unittest.mock.patch("time.sleep"), contextlib.redirect_stdout(out):
            self.check.seed_turn_check(Console(), "")
        text = out.getvalue()
        self.assertEqual(self.check.FAILED, 1, text)
        self.assertIn("FAIL the resumed seed", text)
        self.assertIn("provider='custom'", text)


if __name__ == "__main__":
    unittest.main()
