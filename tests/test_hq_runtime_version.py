#!/usr/bin/python3
"""The live runtime must name the checkout it runs (ODL-1043, ODL-1108).

`make check-hq` runs `tools/hq_gate.py`; with no arguments that is the gate, and
it now asks the live install the question the 2026-12-10 incident answered the
hard way: *is the tree the commit the gateway and serve are running?*

The measured failure: a card reproduced a pin-shape measurement on the live
checkout (`git checkout --detach 7deab5b2`, `apply-patches.sh`), the gateway
kept v1.0.0 in memory while the tree went back to v0.23.3, and 40 worker runs
crashed between 17:31:54Z and 18:24:02Z with `invalid_managed_worker_bootstrap`.
A second card left a real `hermes update` on the live install: a dead update
lock, `update_paused`, and every new worker dying. So the gate checks three
shapes the incident produced, and the two the runbook forbids:

  * a **detached HEAD**: HQ runs the fork branch, never a commit. A detached
    commit that is an ancestor of the branch tip is a pin or a revert; one the
    branch does not contain is a bare release ("staged, not landed"). Both fail,
    and the failure prints both commits and the branch it compared;
  * a **service/tree split**: the gateway's own runtime record
    (`<HERMES_HOME>/gateway_state.json`: `code_sha`, live `pid`, `gateway_state`,
    `updated_at`) and `127.0.0.1:9119/api/health` (serve) must name the
    checkout's HEAD. The failure prints the service, what it reports and what
    the tree is;
  * a **tree a test left behind**: a dirty working tree, an update marker or
    checkout lock (live or stale), or an owed `source-completion-pending` tail;
  * the **canary**: `hermes -z "Reply with exactly: OK"` must answer `OK`, and
    the latest dispatcher pass that spawned a worker must read `crashed=0`.
    New spawns all dying while old workers live is the split signature.

Hermetic: every case builds a temporary git repository, a fixture
`gateway_state.json`, a loopback HTTP server or a fixture log, and points the
gate at them with flags. Nothing here reads `/root/.hermes/hermes-agent`, so the
module passes without the real HQ checkout (the public clone's case) and never
mutates the live install.

    /usr/bin/python3 -m unittest tests.test_hq_runtime_version -v
"""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "tools" / "hq_gate.py"

spec = importlib.util.spec_from_file_location("hq_gate_runtime", GATE)
if spec is None or spec.loader is None:  # pragma: no cover - a missing file is a hard error
    raise SystemExit(f"cannot import {GATE}")
hq_gate = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hq_gate
spec.loader.exec_module(hq_gate)

ANCHOR = "docs/ops/OPERATING.md#hermes-upgrades--forward-only"


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(("git", *args), cwd=str(cwd), capture_output=True, text=True,
                          check=True, env={k: v for k, v in os.environ.items()
                                           if not k.startswith("GIT_")})
    return done.stdout.strip()


def quiet_main(args: list[str]) -> tuple[int, str]:
    """`hq_gate.main` with its own output captured into a string."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = hq_gate.main(args)
    return code, buffer.getvalue()


def dead_pid() -> int:
    """A pid `os.kill(pid, 0)` proves dead: a child that has exited and been reaped."""
    for _ in range(5):
        child = subprocess.Popen(["/bin/true"])
        child.wait()
        try:
            os.kill(child.pid, 0)
        except ProcessLookupError:
            return child.pid
    raise AssertionError("could not find a dead pid")


class HealthServer:
    """A loopback `/api/health` that names one commit — serve, in miniature."""

    def __init__(self, commit: str, ok: bool = True) -> None:
        body = json.dumps({"ok": ok, "version": "1.0.2", "commit": commit}).encode()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - http.server's spelling
                if self.path != "/api/health":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002 - the stdlib's name
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/api/health"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@unittest.skipUnless(shutil.which("git"), "the fixtures build repositories; git is not installed")
class Fixture(unittest.TestCase):
    """A throwaway Hermes checkout: a fork branch, an older commit, a home, a log."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="hq-runtime-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.checkout = self.base / "hermes-agent"
        self.home = self.base / "hermes-home"
        self.home.mkdir()
        self.gateway_state = self.home / "gateway_state.json"
        self.log = self.base / "gateway.log"
        self.checkout.mkdir()
        git("init", "-q", "-b", "odile/v1.0.0", cwd=self.checkout)
        git("config", "user.email", "fixture@example.com", cwd=self.checkout)
        git("config", "user.name", "fixture", cwd=self.checkout)
        (self.checkout / "hermes_cli").mkdir()
        (self.checkout / "hermes_cli" / "main.py").write_text("v0 = 1\n", encoding="utf-8")
        git("add", "-A", cwd=self.checkout)
        git("commit", "-q", "-m", "v0.23.3", cwd=self.checkout)
        self.old = git("rev-parse", "HEAD", cwd=self.checkout)
        (self.checkout / "hermes_cli" / "main.py").write_text("v1 = 1\n", encoding="utf-8")
        git("commit", "-q", "-am", "v1.0.0", cwd=self.checkout)
        self.tip = git("rev-parse", "HEAD", cwd=self.checkout)
        self.servers: list[HealthServer] = []

    def health(self, commit: str, ok: bool = True) -> str:
        """A loopback serve `/api/health` that reports `commit`."""
        server = HealthServer(commit, ok=ok)
        self.addCleanup(server.close)
        self.servers.append(server)
        return server.url

    def write_gateway_state(self, commit: str | None = None, *, state: str = "running",
                            pid: int | None = None, age_s: float = 0,
                            code_sha: str | None = None, updated_at: str | None = None) -> Path:
        """Write the gateway's own runtime record: `<home>/gateway_state.json`."""
        sha = code_sha if code_sha is not None else (commit or self.tip)
        stamp = updated_at if updated_at is not None else (
            datetime.now(timezone.utc) - timedelta(seconds=age_s)).isoformat()
        record = {
            "pid": os.getpid() if pid is None else pid,
            "kind": "hermes-gateway",
            "gateway_state": state,
            "updated_at": stamp,
            "code_sha": sha,
            "code_version": "1.0.2",
        }
        self.gateway_state.write_text(json.dumps(record) + "\n", encoding="utf-8")
        return self.gateway_state

    def canary(self, reply: str) -> Path:
        """A stand-in for the `hermes` CLI: prints `reply`, whatever it is asked."""
        script = self.base / f"canary-{time.monotonic_ns()}.sh"
        script.write_text(f"#!/bin/sh\nprintf '%s\\n' {reply!r}\n", encoding="utf-8")
        script.chmod(0o755)
        return script

    def canary_recording(self, reply: str, session_id: str | None) -> tuple[Path, Path]:
        """A stand-in `hermes` CLI that records its argv and, given one, names a usage session."""
        calls = self.base / f"canary-calls-{time.monotonic_ns()}.log"
        script = self.base / f"canary-{time.monotonic_ns()}.sh"
        body = f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{calls}'\n"
        if session_id is not None:
            body += (
                "prev=''; usage=''\n"
                "for a in \"$@\"; do\n"
                "  [ \"$prev\" = '--usage-file' ] && usage=$a\n"
                "  prev=$a\n"
                "done\n"
                f"if [ -n \"$usage\" ]; then printf '{{\"session_id\": \"{session_id}\"}}\\n' > \"$usage\"; fi\n"
            )
        body += f"printf '%s\\n' '{reply}'\n"
        script.write_text(body, encoding="utf-8")
        script.chmod(0o755)
        return script, calls

    def run_gate(self, *args: str) -> tuple[int, str]:
        # Hermetic: never run the real `hermes` CLI, never probe the live ports.
        # A case that wants a canary or serve names its own; every other case
        # gets a refused port and no canary. The gateway is always the fixture
        # record under the fixture HERMES_HOME.
        extra = [] if any(flag in args for flag in ("--canary", "--no-canary")) else ["--no-canary"]
        refused = "http://127.0.0.1:1/api/health"
        if "--serve-url" not in args:
            extra += ["--serve-url", refused]
        return quiet_main([
            "--runtime-only",
            "--hermes-checkout", str(self.checkout),
            "--hermes-home", str(self.home),
            "--gateway-log", str(self.log),
            *extra,
            *args,
        ])

    def dispatcher_line(self, spawned: int, crashed: int, tag: str = "odile") -> None:
        """One dispatcher pass, in the gateway log's own shape."""
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(
                "2026-12-11 20:09:17,078 INFO gateway.run: "
                f"kanban dispatcher [{tag}]: spawned={spawned} reclaimed=0 "
                f"crashed={crashed} timed_out=0 promoted=0 auto_blocked=0\n"
            )

    def gateway_start(self, when: str = "2026-12-11 20:00:00,000") -> None:
        """The line the gateway writes once per start: the canary's window opens here."""
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(f"{when} INFO gateway.run: Gateway running with 1 platform(s)\n")

    def healthy(self) -> str:
        """The gateway record and serve both name the branch tip; serve's URL is returned."""
        self.write_gateway_state(self.tip)
        return self.health(self.tip)


class DetachedHeadTest(Fixture):
    def test_an_older_detached_commit_fails_and_prints_both_commits(self):
        git("checkout", "-q", "--detach", self.old, cwd=self.checkout)
        code, output = self.run_gate()
        self.assertEqual(code, 1, output)
        self.assertIn(self.old, output)
        self.assertIn(self.tip, output)
        self.assertIn("odile/v1.0.0", output)
        self.assertIn("detached", output)
        # The diagnosis is the fix: an ancestor is a pin or a revert, not a
        # release the branch has not been rebased onto.
        self.assertIn("ancestor", output)
        self.assertIn("pinned or reverted", output)
        self.assertIn(ANCHOR, output)

    def test_a_bare_release_the_branch_lacks_is_staged_not_landed(self):
        # The updater's own exit shape: a release commit the fork branch has not
        # been rebased onto. The runbook calls it "staged, not landed".
        git("checkout", "-q", "--orphan", "release", cwd=self.checkout)
        (self.checkout / "hermes_cli" / "main.py").write_text("v1 = 2\n", encoding="utf-8")
        git("add", "-A", cwd=self.checkout)
        git("commit", "-q", "-m", "release 1.0.2", cwd=self.checkout)
        git("checkout", "-q", "--detach", "HEAD", cwd=self.checkout)
        release = git("rev-parse", "HEAD", cwd=self.checkout)
        code, output = self.run_gate()
        self.assertEqual(code, 1, output)
        self.assertIn(release, output)
        self.assertIn("staged, not landed", output)
        self.assertIn(ANCHOR, output)

    def test_a_detached_tip_is_still_a_finding(self):
        # A detach is a finding even at the tip: the branch is what survives the
        # next update, and a detached tip is one `hermes update` from a pin.
        git("checkout", "-q", "--detach", self.tip, cwd=self.checkout)
        code, output = self.run_gate()
        self.assertEqual(code, 1, output)
        self.assertIn("is the fork tip", output)
        # At the tip it is a detach, not a rollback: the two diagnoses lead to
        # different fixes (`git switch` versus a rebase card).
        self.assertNotIn("ancestor", output)

    def test_the_fork_tip_is_chosen_by_version_not_by_name(self):
        # `odile/v1.0.10` is newer than `odile/v1.0.9`; a string sort says the
        # opposite, and the gate would compare the tree with an older branch.
        git("checkout", "-q", "--detach", self.tip, cwd=self.checkout)
        for name in ("odile/v1.0.9", "odile/v1.0.10"):
            git("branch", name, self.tip, cwd=self.checkout)
        git("branch", "-D", "odile/v1.0.0", cwd=self.checkout)
        self.assertEqual(hq_gate.fork_tip(self.checkout)[0], "odile/v1.0.10")


class ServiceSplitTest(Fixture):
    """The gateway record and serve's `/api/health` must both name the checkout."""

    def test_a_gateway_commit_that_differs_from_the_tree_fails(self):
        self.write_gateway_state(self.old)
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("gateway_state.json", output)
        self.assertIn(self.old, output)   # what the process booted
        self.assertIn(self.tip, output)   # what the tree is
        self.assertIn("PASS  serve 9119", output)
        self.assertIn(ANCHOR, output)
        self.assertNotIn("9120", output)

    def test_a_missing_gateway_state_file_fails(self):
        # No gateway_state.json under HERMES_HOME at all: the gateway's booted
        # commit cannot be proven, so the check fails naming the file.
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("gateway_state.json", output)
        self.assertIn(str(self.gateway_state), output)
        self.assertIn(ANCHOR, output)

    def test_a_gateway_state_file_that_is_not_json_fails(self):
        self.gateway_state.write_text("{not json\n", encoding="utf-8")
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("gateway_state.json", output)
        self.assertIn("not JSON", output)
        self.assertIn(ANCHOR, output)

    def test_a_stale_heartbeat_fails(self):
        # Housekeeping re-stamps `updated_at` every 60 s; 120 s is the TTL.
        self.write_gateway_state(self.tip, age_s=300)
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("stale", output)
        self.assertIn("120", output)
        self.assertIn("300", output)
        self.assertIn(ANCHOR, output)

    def test_a_dead_pid_fails(self):
        gone = dead_pid()
        self.write_gateway_state(self.tip, pid=gone)
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("not a live process", output)
        self.assertIn(str(gone), output)
        self.assertIn(ANCHOR, output)

    def test_a_startup_failed_gateway_fails(self):
        self.write_gateway_state(self.tip, state="startup_failed")
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("startup_failed", output)
        self.assertIn(ANCHOR, output)

    def test_a_non_40_hex_code_sha_fails(self):
        self.write_gateway_state(self.tip, code_sha="abc123")
        serve = self.health(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  gateway", output)
        self.assertIn("abc123", output)
        self.assertIn("40-hex", output)
        self.assertIn(ANCHOR, output)

    def test_a_healthy_gateway_record_passes_naming_pid_state_and_commit(self):
        serve = self.health(self.tip)
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS  gateway", output)
        self.assertIn(str(os.getpid()), output)
        self.assertIn("running", output)
        self.assertIn(self.tip, output)
        self.assertIn("gateway_state.json", output)
        self.assertIn("PASS  serve 9119", output)

    def test_a_degraded_gateway_state_passes(self):
        serve = self.health(self.tip)
        self.write_gateway_state(self.tip, state="degraded")
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS  gateway", output)
        self.assertIn("degraded", output)
        self.assertIn(self.tip, output)

    def test_the_serve_service_is_checked_too(self):
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.old), "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("PASS  gateway", output)
        self.assertIn("FAIL  serve 9119", output)

    def test_a_serve_that_does_not_answer_fails(self):
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", "http://127.0.0.1:1/api/health",
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  serve 9119", output)
        self.assertIn("no answer", output)

    def test_a_serve_health_body_that_is_not_ok_fails(self):
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip, ok=False),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL  serve 9119", output)
        self.assertIn("not ok", output)


class TreeBehindTest(Fixture):
    def test_a_dirty_working_tree_fails(self):
        (self.checkout / "hermes_cli" / "main.py").write_text("patched = 1\n", encoding="utf-8")
        serve = self.healthy()
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("dirty", output)
        self.assertIn("main.py", output)

    def test_a_live_update_marker_fails(self):
        (self.home / ".hermes-update-in-progress").write_text(f"{os.getpid()}\n", encoding="utf-8")
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn(".hermes-update-in-progress", output)
        self.assertIn("live", output)

    def test_a_dead_update_marker_fails_as_stale(self):
        gone = subprocess.Popen(["/bin/true"])
        gone.wait()
        (self.home / ".hermes-update-in-progress").write_text(f"{gone.pid}\n", encoding="utf-8")
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("stale", output)

    def test_a_checkout_lock_left_in_the_git_dir_fails(self):
        # `hermes update` holds `<git common dir>/hermes-update.lock` for its whole
        # tree; the 2026-12-10 run left it behind with a dead pid.
        (self.checkout / ".git" / "hermes-update.lock").write_text("3326868\n", encoding="utf-8")
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("hermes-update.lock", output)

    def test_an_owed_source_completion_tail_fails(self):
        pending = self.home / "installs" / "abc123" / "source-completion-pending"
        pending.parent.mkdir(parents=True)
        pending.write_text("", encoding="utf-8")
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("source-completion-pending", output)

    def test_a_checkout_on_a_foreign_branch_fails(self):
        git("checkout", "-q", "-b", "release-1.0.2", self.tip, cwd=self.checkout)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("release-1.0.2", output)
        self.assertIn("not the fork branch", output)

    def test_a_checkout_on_an_older_fork_branch_fails_as_a_revert(self):
        # The named failure this card exists for: `git switch odile/v1.0.0` then
        # a restart is a green run that silently restored the pin. The branch
        # name starts with `odile/`, but it is not the newest fork branch, and
        # its commit is contained in that branch's tip.
        git("branch", "odile/v1.0.1", self.tip, cwd=self.checkout)
        git("reset", "-q", "--hard", self.old, cwd=self.checkout)
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.checkout),
                         "odile/v1.0.0")
        self.write_gateway_state(self.old)
        code, output = self.run_gate("--serve-url", self.health(self.old), "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn(self.old, output)      # the reverted commit
        self.assertIn(self.tip, output)      # the fork tip it is contained in
        self.assertIn("odile/v1.0.0", output)
        self.assertIn("odile/v1.0.1", output)
        self.assertIn("branch-level revert", output)
        self.assertIn(ANCHOR, output)

    def test_a_checkout_beside_the_newest_fork_branch_fails(self):
        # A fork branch that the newest tip does not contain (the fork's
        # `odile/main` shape: a replay branch diverges at the upstream base) is
        # a split, not a rollback — a different diagnosis, a different fix.
        git("checkout", "-q", "--orphan", "odile/v0.23.3", cwd=self.checkout)
        (self.checkout / "hermes_cli" / "main.py").write_text("side = 1\n", encoding="utf-8")
        git("add", "-A", cwd=self.checkout)
        git("commit", "-q", "-m", "a fork branch beside the head", cwd=self.checkout)
        side = git("rev-parse", "HEAD", cwd=self.checkout)
        self.write_gateway_state(side)
        code, output = self.run_gate("--serve-url", self.health(side), "--no-canary")
        self.assertEqual(code, 1, output)
        self.assertIn("odile/v0.23.3", output)
        self.assertIn("odile/v1.0.0", output)
        self.assertIn("beside the newest fork branch", output)
        self.assertNotIn("branch-level revert", output)
        self.assertIn(ANCHOR, output)

    def test_the_newest_fork_branch_passes_among_older_ones(self):
        # Older fork branches stay in the repository; the checkout's branch is
        # the newest one, so the run is green.
        git("branch", "odile/v1.0.1", self.tip, cwd=self.checkout)
        git("branch", "-f", "odile/v0.23.3", self.old, cwd=self.checkout)
        serve = self.healthy()
        code, output = self.run_gate("--serve-url", serve, "--no-canary")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS  checkout", output)
        self.assertIn(self.tip, output)

    def test_an_explicit_branch_keeps_the_deliberate_rollback_case(self):
        # `--branch` is how a Savio-approved rollback card names the branch it
        # deliberately switched to; the containment check is against that name.
        git("branch", "odile/v1.0.1", self.tip, cwd=self.checkout)
        git("reset", "-q", "--hard", self.old, cwd=self.checkout)
        self.write_gateway_state(self.old)
        code, output = self.run_gate("--serve-url", self.health(self.old), "--no-canary",
                                     "--branch", "odile/v1.0.0")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS  checkout", output)


class CanaryTest(Fixture):
    def test_a_canary_that_answers_ok_passes(self):
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 0, output)
        self.assertIn("canary", output)
        self.assertIn("PASS", output)

    def test_the_canary_probe_session_is_deleted_after_the_answer(self):
        # `hermes -z` stores a one-shot session; the gate reads its id from
        # `--usage-file` and deletes the row, so a gate run leaves no Untitled
        # probe chat in a picker that lists one-shot sessions.
        self.write_gateway_state(self.tip)
        script, calls = self.canary_recording("OK", "local-canary-probe-1")
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(script))
        self.assertEqual(code, 0, output)
        lines = calls.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("-z Reply with exactly: OK --usage-file ", lines[0])
        self.assertEqual(lines[1], "sessions delete local-canary-probe-1 --yes")

    def test_a_canary_that_does_not_answer_ok_fails(self):
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("Hermes couldn't save")))
        self.assertEqual(code, 1, output)
        self.assertIn("canary", output)
        self.assertIn("OK", output)

    def test_the_dispatcher_pass_with_a_crash_fails(self):
        # The 2026-12-10 signature: the first pass after a restart spawns and
        # every spawn dies (`spawned=4 … crashed=8`).
        self.gateway_start()
        self.dispatcher_line(spawned=4, crashed=8)
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 1, output)
        self.assertIn("dispatcher", output)
        self.assertIn("crashed=8", output)

    def test_a_crash_long_after_the_restart_is_not_the_canary(self):
        # 2026-12-11T22:50:27Z, measured on HQ: a pass hours after the restart
        # read `spawned=3 crashed=3` because three workers' callers were killed
        # by the host gate lock — board churn, not a process/tree split. Only the
        # first spawning pass after a restart is the canary.
        self.gateway_start()
        self.dispatcher_line(spawned=1, crashed=0)
        self.dispatcher_line(spawned=3, crashed=3)
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 0, output)
        self.assertIn("spawned=1", output)
        self.assertNotIn("crashed=3", output)

    def test_an_idle_first_pass_is_read_through_to_the_first_spawn(self):
        # After a restart the first tick can be idle (`spawned=0`) while the
        # board fills; the canary is the first pass that actually spawned.
        self.gateway_start()
        self.dispatcher_line(spawned=0, crashed=0)
        self.dispatcher_line(spawned=2, crashed=0)
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 0, output)
        self.assertIn("spawned=2", output)

    def test_a_log_without_a_restart_skips_the_dispatcher(self):
        # A rotated log keeps the passes but not the start line: there is no
        # window to measure the canary in, so the check is a skip, not a guess.
        self.dispatcher_line(spawned=5, crashed=9)
        self.write_gateway_state(self.tip)
        code, output = self.run_gate("--serve-url", self.health(self.tip),
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 0, output)
        self.assertIn("SKIP  dispatcher", output)
        self.assertIn("no gateway start", output)


class ShapeTest(Fixture):
    def test_the_gate_skips_without_a_hermes_checkout(self):
        # The public clone's case: the tool ships, the live install does not.
        code, output = quiet_main(["--runtime-only", "--hermes-checkout",
                                   str(self.base / "absent")])
        self.assertEqual(code, 0, output)
        self.assertIn("skipped", output)

    def test_an_agreeing_runtime_passes(self):
        serve = self.healthy()
        self.gateway_start()
        self.dispatcher_line(spawned=1, crashed=0)
        code, output = self.run_gate("--serve-url", serve,
                                     "--canary", str(self.canary("OK")))
        self.assertEqual(code, 0, output)
        self.assertIn(self.tip, output)
        self.assertIn("hq-gate: OK", output)

    def test_the_gateway_url_flag_and_constant_are_gone(self):
        # ODL-1108: the gateway's commit is read from gateway_state.json; the
        # 9120 /api/health probe, its URL flag and its default are retired.
        self.assertFalse(hasattr(hq_gate, "DEFAULT_GATEWAY_URL"))
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as caught:
                quiet_main(["--runtime-only", "--gateway-url", "http://127.0.0.1:9120/api/health"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("unrecognized arguments: --gateway-url", errors.getvalue())

    def test_the_help_names_gateway_state_json_and_not_9120(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            with self.assertRaises(SystemExit) as caught:
                hq_gate.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        text = buffer.getvalue()
        self.assertIn("gateway_state.json", text)
        self.assertNotIn("9120", text)

    def test_the_retired_patch_script_and_its_artifacts_are_absent(self):
        # The landing (`t_6e5d4367`) deleted `apply-patches.sh` and the three
        # patch artifacts; a tree that still carries them is pre-landing and
        # would let a card reproduce the pin shape on the live checkout.
        self.assertFalse((ROOT / "deploy" / "hermes-gateway" / "apply-patches.sh").exists())
        self.assertFalse((ROOT / "deploy" / "hermes-gateway" / "patches").exists())
        # The published tree is a directory, not a checkout: there the on-disk
        # absence is the whole check, and `git ls-files` has no answer to give.
        inside = subprocess.run(("git", "rev-parse", "--is-inside-work-tree"), cwd=str(ROOT),
                                capture_output=True, text=True,
                                env={k: v for k, v in os.environ.items()
                                     if not k.startswith("GIT_")})
        if inside.stdout.strip() != "true":
            return
        tracked = git("ls-files", "deploy/hermes-gateway", cwd=ROOT).splitlines()
        self.assertNotIn("deploy/hermes-gateway/apply-patches.sh", tracked)
        self.assertFalse([path for path in tracked
                          if path.startswith("deploy/hermes-gateway/patches/")])

    def test_the_default_invocation_is_the_gate(self):
        # `make check-hq` calls the tool with no arguments: that is the gate, so
        # the live runtime is checked. A fixture passes --hq/--tree and gets the
        # overlay alone; --list is a listing, not a verdict.
        def runs(**kwargs) -> bool:
            return hq_gate.runs_runtime(**kwargs)

        self.assertTrue(runs(runtime=None, hq=None, tree=None, listing=False))
        self.assertFalse(runs(runtime=None, hq="/hq", tree=None, listing=False))
        self.assertFalse(runs(runtime=None, hq=None, tree="/tree", listing=False))
        self.assertFalse(runs(runtime=None, hq=None, tree=None, listing=True))
        self.assertFalse(runs(runtime=False, hq=None, tree=None, listing=False))
        self.assertTrue(runs(runtime=True, hq="/hq", tree="/tree", listing=False))


if __name__ == "__main__":
    unittest.main()
