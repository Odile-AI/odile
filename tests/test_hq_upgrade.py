#!/usr/bin/python3
"""The HQ upgrade wrapper, exercised against a temporary git repo (ODL-1044).

Every case builds its own world under a temp directory:

  * an `upstream` repository with commits `v1.0.0`, `v1.0.1`, and a newer
    `v1.0.2` the fork does not contain;
  * a `checkout` clone on the newest fork branch (`odile/v1.0.2`, built from
    `odile/v1.0.1` at the `v1.0.1` tag) — the shape HQ runs;
  * a fake `hermes` (update check, pm, webapp, pause/resume/send, `-z` canary),
    a fake `systemctl` that writes the gateway's `gateway_state.json` record and
    serve's reported commit when it restarts a listener, and a fake
    `systemd-run` that runs its command — so the transient-unit path is
    exercised without touching this host's units;
  * the gateway's own runtime record (`$HERMES_HOME/gateway_state.json`:
    `code_sha`, live `pid`, `gateway_state`, fresh `updated_at`) and one
    loopback `/api/health` server for serve whose `commit` is a file the fake
    `systemctl` writes.

The gateway half of the landing polls `gateway_state.json` (`code_sha` == the
checkout HEAD, live pid, fresh heartbeat, running/degraded), never the retired
Webapp listener on 9120 (ODL-1108).

The wrapper is a shell program, so these are subprocess cases: exit codes, git
state, the log file, the order of the two restarts, and the one Matrix line.
Nothing here reads `/root/.hermes` or restarts a real service, so the module
passes on a public clone and never mutates the live install.

    /usr/bin/python3 -m unittest tests.test_hq_upgrade -v
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "hq_upgrade.sh"

# A worker shell can carry GIT_DIR/GIT_WORK_TREE from its own checkout.
GIT_ENV = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}

# The retired Webapp /api/health probe (ODL-1108). Assert the probe label is
# gone, never a bare four-digit substring: the fixture's commit timestamps are
# real time, so its 40-hex merge SHA is random per run and ~1 run in 1,800
# contains "9120" by chance (GitHub run 52594596167, merge commit
# 69120568007e582a3b8f025ab33b9088090d5ef5).
RETIRED_9120_PROBE = "gateway 9120: /api/health"


def assert_retired_probe_absent(case: unittest.TestCase, log: str) -> None:
    case.assertNotIn(
        RETIRED_9120_PROBE,
        log,
        "the log still carries the retired 9120 /api/health probe",
    )


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(("git", *args), cwd=str(cwd), env=GIT_ENV,
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def git_ok(*args: str, cwd: Path) -> bool:
    done = subprocess.run(("git", *args), cwd=str(cwd), env=GIT_ENV,
                          capture_output=True, text=True)
    return done.returncode == 0


def dead_pid() -> int:
    """A pid that `ps -p` proves dead: a child that has exited and been reaped."""
    for _ in range(5):
        child = subprocess.Popen(["/bin/true"])
        child.wait()
        probe = subprocess.run(("ps", "-p", str(child.pid)), capture_output=True)
        if probe.returncode != 0:
            return child.pid
    raise AssertionError("could not find a dead pid")


class GatewayState:
    """A fixture `gateway_state.json`: the gateway's own booted-commit record.

    The record's pid is the test runner's own process (alive for the case), so
    the wrapper's live-pid check sees a real process, as it would on the host.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.pid = os.getpid()

    def write(self, commit: str, *, state: str = "running", age_s: int = 0,
              pid: int | None = None, code_sha: str | None = None) -> None:
        stamp = (datetime.now(timezone.utc) - timedelta(seconds=age_s)).isoformat()
        record = {
            "pid": self.pid if pid is None else pid,
            "kind": "hermes-gateway",
            "gateway_state": state,
            "updated_at": stamp,
            "code_sha": commit if code_sha is None else code_sha,
            "code_version": "1.0.2",
        }
        self.path.write_text(json.dumps(record) + "\n", encoding="utf-8")

    def commit(self) -> str:
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        return str(record.get("code_sha") or "") if isinstance(record, dict) else ""


class HealthServer:
    """A loopback /api/health whose commit is whatever the state file says (serve)."""

    def __init__(self, commit_file: Path) -> None:
        self.commit_file = commit_file
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's name
                body = json.dumps({"ok": True, "commit": outer.commit()}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base name
                return

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def commit(self) -> str:
        try:
            return self.commit_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/api/health"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


FAKE_HERMES = r"""#!/usr/bin/env bash
set -u
STATE="${FAKE_STATE:?}"
printf '%s\n' "$*" >>"$STATE/hermes.log"
case ${1:-} in
    update)
        if [ -f "$STATE/update-check.txt" ]; then cat "$STATE/update-check.txt"; else
            echo "✓ No newer release: stable v1.0.2; this checkout is newer and waits for the next release."
        fi
        exit 0
        ;;
    -z)
        usage=""
        prev=""
        for a in "$@"; do
            [ "$prev" = "--usage-file" ] && usage=$a
            prev=$a
        done
        [ -n "$usage" ] && printf '{"session_id": "local-canary-probe-1"}\n' >"$usage"
        printf '%s\n' "${FAKE_CANARY:-OK}"
        exit 0
        ;;
    --version)
        echo "hermes ${FAKE_VERSION:-1.0.2}"
        exit 0
        ;;
    pm)
        case ${2:-} in
            install)
                for marker in "${HQ_UPGRADE_HERMES_HOME:-/nonexistent}"/installs/*/source-completion-pending; do
                    [ -e "$marker" ] && rm -f -- "$marker"
                done
                exit 0
                ;;
            status)
                echo "pm: environment matches the lockfile"
                exit 0
                ;;
        esac
        exit 0
        ;;
    webapp)
        exit 0
        ;;
    -p)
        shift 2
        case ${1:-} in
            pause)
                mkdir -p "${HQ_UPGRADE_HERMES_HOME:?}"
                printf '{"reason":"fixture"}\n' >"${HQ_UPGRADE_HERMES_HOME:?}/ESTOP"
                echo "⏸️  Hermes paused"
                exit 0
                ;;
            resume)
                rm -f "${HQ_UPGRADE_HERMES_HOME:?}/ESTOP"
                echo "▶️  Hermes resumed"
                exit 0
                ;;
            send)
                shift
                target=""
                if [ "${1:-}" = "-t" ]; then target=${2:-}; shift 2; fi
                printf 'target=%s text=%s\n' "$target" "$*" >>"$STATE/matrix.out"
                exit 0
                ;;
        esac
        exit 0
        ;;
esac
exit 0
"""

FAKE_SYSTEMCTL = r"""#!/usr/bin/env bash
set -u
STATE="${FAKE_STATE:?}"
printf 'systemctl %s\n' "$*" >>"$STATE/order.log"
# A restart certifies whatever tree the checkout has: the fake listener comes up
# on the checkout's real HEAD, not on a snapshot taken when the fixture was made.
head=$(git -C "${HQ_UPGRADE_CHECKOUT:?}" rev-parse HEAD 2>/dev/null) || head=$(cat "$STATE/head")
case " $* " in
    *" hermes-gateway.service "*)
        [ -f "$STATE/gateway-fails" ] && exit 1
        if [ ! -f "$STATE/gateway-stays-old" ]; then
            pid=$(cat "$STATE/gateway.pid" 2>/dev/null) || pid=""
            [ -n "$pid" ] || pid=$$
            updated=$(date -u +%Y-%m-%dT%H:%M:%S.000000+00:00)
            printf '{"pid": %s, "kind": "hermes-gateway", "gateway_state": "running", "updated_at": "%s", "code_sha": "%s", "code_version": "1.0.2"}\n' \
                "$pid" "$updated" "$head" >"${HQ_UPGRADE_GATEWAY_STATE:-${HQ_UPGRADE_HERMES_HOME:?}/gateway_state.json}"
        fi
        ;;
    *" hermes-serve.service "*)
        [ -f "$STATE/serve-fails" ] && exit 1
        if [ ! -f "$STATE/serve-stays-old" ]; then
            printf '%s\n' "$head" >"$STATE/serve.commit"
        fi
        ;;
esac
exit 0
"""

FAKE_SYSTEMD_RUN = r"""#!/usr/bin/env bash
set -u
STATE="${FAKE_STATE:?}"
printf 'systemd-run %s\n' "$*" >>"$STATE/order.log"
# The ESTOP watchdog is a transient unit of its own: the real runner schedules
# it at once and returns, so the fake records the call and returns too.
case " $* " in
    *" --estop-watch "*)
        [ -f "$STATE/watchdog-fails" ] && exit 1
        exit 0
        ;;
esac
if [ -f "$STATE/runner-fails" ]; then
    echo "systemd-run: refused (fixture)" >&2
    exit 1
fi
envs=()
args=()
while [ $# -gt 0 ]; do
    case $1 in
        --setenv=*) envs+=("${1#--setenv=}"); shift ;;
        --user|--collect|--wait|--pipe) shift ;;
        --unit=*|--description=*|--property=*|--working-directory=*) shift ;;
        *) args+=("$1"); shift ;;
    esac
done
for kv in "${envs[@]}"; do export "$kv"; done
exec "${args[@]}"
"""

RESTART_WINDOW = r"""#!/usr/bin/python3
import os
import sys

state = os.environ["FAKE_STATE"]
rc = int(open(os.path.join(state, "board.rc"), encoding="utf-8").read().strip() or "0")
if rc == 0:
    print("restart-window: 0 live runs; an update may proceed")
else:
    print("restart-window: 1 live run (t_abcdef); refused")
sys.exit(rc)
"""

FAKE_CHECKER = r"""#!/usr/bin/python3
import os
import sys
import time

state = os.environ["FAKE_STATE"]
with open(os.path.join(state, "checker.log"), "a", encoding="utf-8") as handle:
    handle.write(" ".join(sys.argv[1:]) + "\n")
delay = os.path.join(state, "checker.sleep")
if os.path.exists(delay):
    with open(os.path.join(state, "checker.started"), "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    time.sleep(float(open(delay, encoding="utf-8").read().strip() or "0.3"))
path = os.path.join(state, "checker.rc")
sys.exit(int(open(path, encoding="utf-8").read().strip()) if os.path.exists(path) else 0)
"""


class Fixture:
    """One temporary HQ: upstream tags, a fork checkout, fakes and listeners."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.upstream = root / "upstream"
        self.checkout = root / "checkout"
        self.state = root / "state"
        self.bin = root / "bin"
        self.logs = root / "logs"
        self.stage_root = root / "stage-root"
        self.hermes_home = root / "home"
        for directory in (self.state, self.bin, self.logs, self.stage_root,
                          self.hermes_home / "installs" / "deadbeef"):
            directory.mkdir(parents=True, exist_ok=True)
        self._repos()
        self._fakes()
        self.gateway = GatewayState(self.hermes_home / "gateway_state.json")
        self.serve = HealthServer(self.state / "serve.commit")

    # -- repositories ------------------------------------------------------

    def _commit(self, repo: Path, message: str, files: dict[str, str]) -> str:
        for name, text in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git("add", "-A", cwd=repo)
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-q", "-m", message, cwd=repo)
        return git("rev-parse", "HEAD", cwd=repo)

    def _repos(self) -> None:
        self.upstream.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "-b", "main", cwd=self.upstream)
        base = self._commit(self.upstream, "upstream v1.0.0", {"base.txt": "one\n"})
        git("tag", "v1.0.0", base, cwd=self.upstream)
        second = self._commit(self.upstream, "upstream v1.0.1", {"base.txt": "two\n"})
        git("tag", "v1.0.1", second, cwd=self.upstream)
        newer = self._commit(self.upstream, "upstream v1.0.2", {
            "base.txt": "three\n",
            "tests/settle.txt": "upstream re-cut the boot sweep to settle before boot\n",
        })
        git("tag", "v1.0.2", newer, cwd=self.upstream)
        self.tag_older = base          # v1.0.0, an ancestor of the fork
        self.tag_contained = second    # v1.0.1, the fork's base
        self.tag_newer = newer         # v1.0.2, not contained

        subprocess.run(("git", "clone", "-q", str(self.upstream), str(self.checkout)),
                       env=GIT_ENV, check=True)
        git("checkout", "-q", "-b", "odile/v1.0.1", self.tag_contained, cwd=self.checkout)
        fork_one = self._commit(self.checkout, "fork: keep the boot-settle test", {
            "tests/settle.txt": "fork keeps its boot-settle test; the worker waits for the sweep\n",
        })
        git("checkout", "-q", "-b", "odile/v1.0.2", fork_one, cwd=self.checkout)
        self.head = self._commit(self.checkout, "fork: second replay commit", {
            "docs/fork.txt": "the fork's own tree\n",
        })
        # The branch the checkout runs is the newest odile/v* branch.
        git("tag", "v2.0.0", self.head, cwd=self.checkout)  # the "equal" release
        self.branch = "odile/v1.0.2"
        (self.state / "head").write_text(self.head + "\n", encoding="utf-8")

    def _fakes(self) -> None:
        for name, body in (("hermes", FAKE_HERMES), ("systemctl", FAKE_SYSTEMCTL),
                           ("systemd-run", FAKE_SYSTEMD_RUN)):
            path = self.bin / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        window = self.state / "restart_window.py"
        window.write_text(RESTART_WINDOW, encoding="utf-8")
        window.chmod(0o755)
        checker = self.state / "check_takeover.py"
        checker.write_text(FAKE_CHECKER, encoding="utf-8")
        checker.chmod(0o755)
        (self.state / "board.rc").write_text("0\n", encoding="utf-8")
        (self.state / "gateway.pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
        self.outside_cgroup = self.state / "cgroup.outside"
        self.gateway_cgroup = self.state / "cgroup.gateway"
        self.outside_cgroup.write_text(
            "0::/user.slice/user-0.slice/user@0.service/app.slice/ssh.service\n",
            encoding="utf-8")
        self.gateway_cgroup.write_text(
            "0::/user.slice/user-0.slice/user@0.service/app.slice/hermes-gateway.service\n",
            encoding="utf-8")

    def add_release(self, tag: str, files: dict[str, str]) -> str:
        """A new upstream tag the fork does not contain yet (the upgrade path)."""
        commit = self._commit(self.upstream, f"upstream {tag}", files)
        git("tag", tag, commit, cwd=self.upstream)
        return commit

    # -- state -------------------------------------------------------------

    def health_at(self, commit: str) -> None:
        self.gateway.write(commit)
        (self.state / "serve.commit").write_text(commit + "\n", encoding="utf-8")

    def head_short(self) -> str:
        return git("rev-parse", "--short=12", "HEAD", cwd=self.checkout)

    def log_files(self) -> list[Path]:
        return sorted(self.logs.glob("hq-upgrade-*.log"))

    def log_text(self) -> str:
        files = self.log_files()
        return files[-1].read_text(encoding="utf-8") if files else ""

    def order(self) -> list[str]:
        try:
            return (self.state / "order.log").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []

    def restarts(self) -> list[str]:
        """The gateway/serve restart calls, without the ESTOP watchdog."""
        return [line for line in self.order() if line.startswith("systemctl ")]

    def matrix(self) -> str:
        try:
            return (self.state / "matrix.out").read_text(encoding="utf-8")
        except OSError:
            return ""

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            "PATH": f"{self.bin}:/usr/local/bin:/usr/bin:/bin",
            "HOME": str(self.root / "user-home"),
            "LANG": "C.UTF-8",
            "FAKE_STATE": str(self.state),
            "HQ_UPGRADE_CHECKOUT": str(self.checkout),
            "HQ_UPGRADE_HERMES_HOME": str(self.hermes_home),
            "HQ_UPGRADE_HERMES_BIN": str(self.bin / "hermes"),
            "HQ_UPGRADE_GATEWAY_STATE": str(self.gateway.path),
            "HQ_UPGRADE_SERVE_URL": self.serve.url,
            "HQ_UPGRADE_LOG_DIR": str(self.logs),
            "HQ_UPGRADE_STAGE_ROOT": str(self.stage_root),
            "HQ_UPGRADE_RUNNER": str(self.bin / "systemd-run"),
            "HQ_UPGRADE_RESTART_WINDOW": str(self.state / "restart_window.py"),
            "HQ_UPGRADE_BOARD_SYNC": str(self.state / "no-board-sync.py"),
            "HQ_UPGRADE_CHECKER": str(self.state / "check_takeover.py"),
            "HQ_UPGRADE_MATRIX_TARGET": "matrix:!fixture-room",
            "HQ_UPGRADE_CGROUP_FILE": str(self.outside_cgroup),
            "HQ_UPGRADE_POLL_INTERVAL": "0.05",
            "HQ_UPGRADE_GATEWAY_TIMEOUT": "5",
            "HQ_UPGRADE_SERVE_TIMEOUT": "5",
            "HQ_UPGRADE_CANARY_TIMEOUT": "30",
            "HQ_UPGRADE_DISPATCHER_TIMEOUT": "0",
        }
        env.update(extra)
        return env

    def run(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return self.run_with(args, extra)

    def run_with(self, args: tuple[str, ...], extra: dict[str, str],
                 drop: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
        env = self.env(**extra)
        for key in drop:
            env.pop(key, None)
        return subprocess.run(
            ("/bin/bash", str(TOOL), *args),
            cwd=str(self.root), env=env, capture_output=True,
            text=True, timeout=120,
        )

    def close(self) -> None:
        self.serve.close()


class FixtureCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odl-hq-upgrade-", dir="/var/tmp"))
        self.fx = Fixture(self.tmp)

    def tearDown(self) -> None:
        self.fx.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- shared assertions -------------------------------------------------

    def assert_on_branch(self) -> None:
        self.assertEqual(git("symbolic-ref", "--short", "HEAD", cwd=self.fx.checkout),
                         self.fx.branch)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.fx.checkout), self.fx.head)

    def assert_refused(self, done: subprocess.CompletedProcess[str], needle: str) -> None:
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("REFUSE", done.stdout)
        self.assertIn(needle, done.stdout)


# --------------------------------------------------------------------------- gates


class RefusalTests(FixtureCase):
    def test_force_is_refused_by_name(self) -> None:
        done = self.fx.run("--release", "v1.0.1", "--force")
        self.assert_refused(done, "--force")
        self.assertEqual(self.fx.order(), [])
        self.assertFalse((self.fx.state / "hermes.log").exists())

    def test_a_live_board_is_refused_and_nothing_is_touched(self) -> None:
        (self.fx.state / "board.rc").write_text("2\n", encoding="utf-8")
        self.fx.health_at("0" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "live board")
        self.assertEqual(self.fx.order(), [])
        self.assert_on_branch()

    def test_a_live_update_lock_is_refused(self) -> None:
        marker = self.fx.hermes_home / ".hermes-update-in-progress"
        marker.write_text(f"{os.getpid()}\n2026-12-12T00:00:00Z\nct:0.000\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "live update artifact")
        self.assertTrue(marker.exists(), "a live lock must not be cleared")
        self.assertEqual(self.fx.order(), [])

    def test_a_live_pull_claim_is_refused(self) -> None:
        common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir",
                          cwd=self.fx.checkout))
        claim = common / "hermes-update-pull.claim"
        claim.write_text(f"pid={os.getpid()}\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "live update artifact")
        self.assertTrue(claim.exists(), "a live claim must not be cleared")

    def test_a_pidless_pull_marker_refuses_because_recovery_is_owed(self) -> None:
        common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir",
                          cwd=self.fx.checkout))
        marker = common / "hermes-update-pull"
        marker.write_text("pre=" + "0" * 40 + "\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "owed pull recovery")
        self.assertTrue(marker.exists(), "the recovery marker must not be cleared")

    def test_a_missing_hermes_binary_is_refused(self) -> None:
        done = self.fx.run("--check", HQ_UPGRADE_HERMES_BIN=str(self.fx.root / "no-hermes"))
        self.assert_refused(done, "REFUSE hermes")

    def test_a_detached_head_is_refused(self) -> None:
        git("checkout", "-q", "--detach", "HEAD", cwd=self.fx.checkout)
        done = self.fx.run("--check")
        self.assert_refused(done, "detached HEAD")

    def test_a_dirty_checkout_is_refused(self) -> None:
        (self.fx.checkout / "dirty.txt").write_text("x\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "dirty checkout")

    def test_an_older_fork_branch_is_not_an_upgrade(self) -> None:
        git("checkout", "-q", "odile/v1.0.1", cwd=self.fx.checkout)
        done = self.fx.run("--release", "v1.0.1")
        self.assert_refused(done, "newest fork branch")

    def test_a_usage_error_without_a_release_or_check(self) -> None:
        done = self.fx.run()
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("--release", done.stdout)

    def test_check_reports_a_live_board_without_refusing(self) -> None:
        (self.fx.state / "board.rc").write_text("2\n", encoding="utf-8")
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("board: live", done.stdout)

    def test_a_stale_lock_is_cleared_and_the_before_after_is_logged(self) -> None:
        pid = dead_pid()
        marker = self.fx.hermes_home / ".hermes-update-in-progress"
        marker.write_text(f"{pid}\n2026-12-12T00:00:00Z\nct:0.000\n", encoding="utf-8")
        self.fx.health_at("0" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(marker.exists())
        log = self.fx.log_text()
        self.assertIn(f"stale update artifact: {marker}", log)
        self.assertIn(f"before: {marker}", log)
        self.assertIn(f"after: {marker} absent", log)

    def test_check_reports_a_stale_lock_without_clearing_it(self) -> None:
        pid = dead_pid()
        marker = self.fx.hermes_home / ".hermes-update-in-progress"
        marker.write_text(f"{pid}\n", encoding="utf-8")
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("would clear", done.stdout)
        self.assertTrue(marker.exists())


# --------------------------------------------------------------------------- releases


class ReleaseCheckTests(FixtureCase):
    def setUp(self) -> None:
        super().setUp()
        self.fx.health_at(self.fx.head)

    def test_the_clean_tree_answers_no_newer_release(self) -> None:
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("No newer release", done.stdout)
        self.assertIn("canary: OK", done.stdout)
        self.assert_on_branch()

    def test_an_older_release_is_contained_and_the_check_passes(self) -> None:
        done = self.fx.run("--check", "--release", "v1.0.0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("the live install is on", done.stdout)
        self.assert_on_branch()

    def test_a_release_equal_to_the_branch_head_is_contained(self) -> None:
        done = self.fx.run("--check", "--release", "v2.0.0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_on_branch()

    def test_a_newer_release_is_staged_and_rebase_needed(self) -> None:
        done = self.fx.run("--check", "--release", "v1.0.2")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("staged, rebase needed", done.stdout)
        self.assertIn("rebase card:", done.stdout)
        self.assertIn("v1.0.2", done.stdout)
        self.assert_on_branch()
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.fx.checkout), self.fx.head)

    def test_check_fails_when_a_listener_is_split(self) -> None:
        (self.fx.state / "serve.commit").write_text("f" * 40 + "\n", encoding="utf-8")
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL serve 9119", done.stdout)
        self.assertIn("FAIL check", done.stdout)

    def test_check_fails_when_the_gateway_record_is_split(self) -> None:
        self.fx.gateway.write("f" * 40)
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL gateway", done.stdout)
        self.assertIn("gateway_state.json", done.stdout)
        self.assertIn("f" * 40, done.stdout)
        self.assertIn("FAIL check", done.stdout)

    def test_check_fails_when_the_gateway_heartbeat_is_stale(self) -> None:
        self.fx.gateway.write(self.fx.head, age_s=300)
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL gateway", done.stdout)
        self.assertIn("gateway_state.json", done.stdout)
        self.assertNotIn("PASS", done.stdout)

    def test_check_fails_when_the_gateway_pid_is_dead(self) -> None:
        self.fx.gateway.write(self.fx.head, pid=dead_pid())
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL gateway", done.stdout)
        self.assertIn("gateway_state.json", done.stdout)

    def test_check_fails_when_the_gateway_state_file_is_missing(self) -> None:
        self.fx.gateway.path.unlink()
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL gateway", done.stdout)
        self.assertIn("gateway_state.json", done.stdout)

    def test_check_fails_when_the_canary_does_not_answer_ok(self) -> None:
        done = self.fx.run("--check", FAKE_CANARY="Not OK")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL canary", done.stdout)
        log = self.fx.log_text()
        self.assertIn("-z Reply with exactly: OK", (self.fx.state / "hermes.log").read_text())

    def test_check_fails_on_an_owed_update_tail(self) -> None:
        tail = self.fx.hermes_home / "installs" / "deadbeef" / "source-completion-pending"
        tail.write_text("pending\n", encoding="utf-8")
        done = self.fx.run("--check")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("owed update tail", done.stdout)
        self.assertTrue(tail.exists(), "a dry run must not clear the tail")

    def test_a_release_absent_from_origin_is_refused(self) -> None:
        done = self.fx.run("--check", "--release", "v9.9.9")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("not a tag", done.stdout)


# --------------------------------------------------------------------------- staging


class StagingTests(FixtureCase):
    def test_a_newer_release_is_staged_in_a_clone_and_hq_stays_on_the_branch(self) -> None:
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--release", "v1.0.2")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("staged, rebase needed", done.stdout)
        self.assertIn("rebase card:", done.stdout)
        self.assert_on_branch()

        stage = self.fx.stage_root / "odile-hq-v1.0.2"
        self.assertTrue((stage / ".git").exists(), "the stage is a scratch clone")
        report = (stage / "STAGE-REPORT.txt").read_text(encoding="utf-8")
        self.assertIn("release=v1.0.2", report)
        self.assertIn("branch=odile/v1.0.2", report)
        self.assertIn("conflicts=1", report)
        self.assertIn("tests/settle.txt", report)
        # The merge is left mid-flight for the rebase card, and the live checkout
        # never moved onto the release commit.
        self.assertTrue(git_ok("rev-parse", "--verify", "MERGE_HEAD", cwd=stage))
        self.assertNotEqual(git("rev-parse", "HEAD", cwd=self.fx.checkout), self.fx.tag_newer)

    def test_a_second_run_reuses_the_stage_instead_of_wiping_it(self) -> None:
        self.fx.health_at(self.fx.head)
        self.assertEqual(self.fx.run("--release", "v1.0.2").returncode, 3)
        stage = self.fx.stage_root / "odile-hq-v1.0.2"
        marker = stage / "RESOLVED-BY-HAND.txt"
        marker.write_text("kept\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.2")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertTrue(marker.exists(), "the rebase card's work must survive a rerun")


# --------------------------------------------------------------------------- moving onto the release


class ReleaseMoveTests(FixtureCase):
    """The rerun lands: a completed stage, a local branch or a fork branch moves HQ.

    The card's headline is that a real upgrade is one command, so the wrapper must
    take HQ onto the release-containing tree itself. `run -> conflict -> the rebase
    card resolves the stage -> rerun -> exit 0` is the lifecycle these cases walk.
    """

    SETTLE = "upstream v1.0.3 re-cut the boot sweep\n"

    def setUp(self) -> None:
        super().setUp()
        self.fx.add_release("v1.0.3", {"tests/settle.txt": self.SETTLE})

    def stage_for(self, tag: str = "v1.0.3") -> Path:
        return self.fx.stage_root / f"odile-hq-{tag}"

    def resolve_stage(self, tag: str = "v1.0.3") -> str:
        """The rebase card's half: resolve the conflict in the stage and commit it."""
        stage = self.stage_for(tag)
        (stage / "tests" / "settle.txt").write_text("resolved by the rebase card\n", encoding="utf-8")
        git("add", "tests/settle.txt", cwd=stage)
        git("-c", "user.name=Rebase", "-c", "user.email=rebase@example.invalid",
            "commit", "-q", "--no-edit", cwd=stage)
        return git("rev-parse", "HEAD", cwd=stage)

    def checked_out(self) -> tuple[str, str]:
        return (git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout),
                git("rev-parse", "HEAD", cwd=self.fx.checkout))

    def assert_listeners_on(self, head: str) -> None:
        self.assertEqual(self.fx.gateway.commit(), head)
        self.assertEqual(self.fx.serve.commit(), head)
        order = self.fx.order()
        gateway = next(i for i, line in enumerate(order) if "hermes-gateway.service" in line)
        serve = next(i for i, line in enumerate(order) if "hermes-serve.service" in line)
        self.assertLess(gateway, serve, "serve is restarted last")
        log = self.fx.log_text()
        self.assertIn(f"gateway: gateway_state.json code_sha {head}", log)
        self.assertIn(f"serve 9119: /api/health reports {head}", log)
        self.assertIn("canary: OK", log)
        assert_retired_probe_absent(self, log)

    def test_the_rerun_after_the_rebase_card_lands_the_completed_stage(self) -> None:
        self.fx.health_at("a" * 40)
        first = self.fx.run("--release", "v1.0.3")
        self.assertEqual(first.returncode, 3, first.stdout + first.stderr)
        self.assertIn("staged, rebase needed", first.stdout)
        self.assert_on_branch()

        new_head = self.resolve_stage()
        second = self.fx.run("--release", "v1.0.3")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        # HQ is on the fork branch that carries the release, at the merged tree —
        # never on the release tag, never detached.
        self.assertEqual(self.checked_out(), ("odile/v1.0.3", new_head))
        self.assertNotEqual(new_head, self.fx.tag_newer)
        self.assert_listeners_on(new_head)
        self.assertIn("landed", self.fx.matrix())

    def test_a_local_branch_that_contains_the_release_is_switched_to(self) -> None:
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        new_head = self.resolve_stage()
        stage = self.stage_for()
        # The branch exists on HQ but the switch has not run (the state the review
        # probed): only the local ref carries the merge.
        git("fetch", "-q", str(stage), "stage/v1.0.3:refs/heads/odile/v1.0.3", cwd=self.fx.checkout)
        shutil.rmtree(stage)

        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.checked_out(), ("odile/v1.0.3", new_head))
        self.assert_listeners_on(new_head)

    def test_a_branch_pushed_to_the_fork_is_fetched_and_landed(self) -> None:
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        new_head = self.resolve_stage()
        stage = self.stage_for()
        fork = self.fx.root / "fork.git"
        git("init", "-q", "--bare", str(fork), cwd=self.fx.root)
        git("remote", "add", "odile", str(fork), cwd=stage)
        git("push", "-q", "odile", "HEAD:refs/heads/odile/v1.0.3", cwd=stage)
        git("remote", "add", "odile", str(fork), cwd=self.fx.checkout)
        shutil.rmtree(stage)  # the fork branch is the only source left

        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("== fetch odile looking for the fork branch", done.stdout)
        self.assertEqual(self.checked_out(), ("odile/v1.0.3", new_head))
        self.assert_listeners_on(new_head)
        self.assertEqual(git("rev-parse", "refs/heads/odile/v1.0.3", cwd=self.fx.checkout), new_head)

    def test_a_branch_named_for_the_release_is_fast_forwarded(self) -> None:
        git("branch", "-m", "odile/v1.0.3", cwd=self.fx.checkout)
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        new_head = self.resolve_stage()

        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("fast-forward", done.stdout)
        self.assertEqual(self.checked_out(), ("odile/v1.0.3", new_head))
        self.assert_listeners_on(new_head)

    def _seed_listener_log(self, head: str, extra: str = "") -> None:
        """The listener records and log assert_listeners_on reads, without a run."""
        self.fx.gateway.write(head)
        (self.fx.state / "serve.commit").write_text(head + "\n", encoding="utf-8")
        (self.fx.state / "order.log").write_text(
            "systemctl --user restart hermes-gateway.service\n"
            "systemctl restart hermes-serve.service\n",
            encoding="utf-8",
        )
        (self.fx.logs / "hq-upgrade-20261229T192054Z.log").write_text(
            f"switch: odile/v1.0.3 fast-forwarded to {head}, which contains v1.0.3\n"
            f"gateway: gateway_state.json code_sha {head}\n"
            f"serve 9119: /api/health reports {head}\n"
            "canary: OK\n"
            + extra,
            encoding="utf-8",
        )

    def test_a_log_whose_commit_sha_contains_9120_is_accepted(self) -> None:
        # The 19:23:29Z false positive: the fixture's merge commit SHA contains
        # "9120" inside the hex, not a probe line.
        head = "69120568007e582a3b8f025ab33b9088090d5ef5"
        self.assertIn("9120", head)
        self._seed_listener_log(head)
        self.assert_listeners_on(head)

    def test_a_log_carrying_the_retired_9120_probe_is_rejected(self) -> None:
        head = "69120568007e582a3b8f025ab33b9088090d5ef5"
        self._seed_listener_log(
            head,
            extra=f"FAIL gateway 9120: /api/health reports 'abc', the checkout is {head}\n",
        )
        with self.assertRaises(AssertionError):
            self.assert_listeners_on(head)

    def test_check_names_a_completed_stage_as_ready_to_land_without_moving_hq(self) -> None:
        self.fx.health_at(self.fx.head)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        self.resolve_stage()

        done = self.fx.run("--check", "--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("ready to land", done.stdout)
        self.assert_on_branch()
        self.assertEqual(self.fx.order(), [], "a dry run restarts nothing")

    def test_a_completed_stage_with_uncommitted_work_is_not_landed(self) -> None:
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        self.resolve_stage()
        (self.stage_for() / "docs" / "fork.txt").write_text("not committed\n", encoding="utf-8")

        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("uncommitted work", done.stdout)
        self.assert_on_branch()
        self.assertEqual(self.fx.order(), [])

    def test_landing_below_a_newer_local_branch_is_refused(self) -> None:
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        self.resolve_stage()
        git("branch", "odile/v9.0.0", self.fx.head, cwd=self.fx.checkout)

        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("REFUSE", done.stdout)
        self.assertIn("odile/v9.0.0", done.stdout)
        self.assert_on_branch()
        self.assertEqual(self.fx.order(), [])

    def test_a_stage_that_cannot_clone_is_exit_4_with_one_matrix_line(self) -> None:
        self.fx.health_at("a" * 40)
        blocker = self.fx.state / "blocker"
        blocker.write_text("a file, not a directory\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.2",
                           HQ_UPGRADE_STAGE_DIR=str(blocker / "stage"))
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL stage", done.stdout)
        self.assertIn("FAILED", self.fx.matrix())
        self.assertIn("Log:", self.fx.matrix())
        self.assert_on_branch()

    def test_a_failed_stage_resumes_dispatch_so_the_box_is_never_left_paused(self) -> None:
        # The 2026-12-13 shape: a stage fails, the pause it ran under stays
        # engaged, and every card's `make acceptance` is blocked until a human
        # resumes by hand. A failed stage must lift the pause itself.
        self.fx.health_at("a" * 40)
        blocker = self.fx.state / "blocker"
        blocker.write_text("a file, not a directory\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.2",
                           HQ_UPGRADE_STAGE_DIR=str(blocker / "stage"))
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        calls = (self.fx.state / "hermes.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls.count("-p default resume"), 1, calls)
        self.assertNotIn("-p default pause", calls,
                         "a stage pauses nothing; it lifts the pause it inherited")
        sent = [line for line in calls if " send -t " in line]
        self.assertEqual(len(sent), 1, calls)
        self.assertLess(calls.index("-p default resume"), calls.index(sent[0]),
                        "dispatch is resumed before the CoS is told")


class DetachedReleaseRecoveryTests(FixtureCase):
    """`hermes update` leaves the checkout detached at the release tag. When a local
    fork branch already contains that release, that branch is where HQ belongs —
    the wrapper switches back onto it before the landing, and a dry run says so
    without moving anything. Any other detached HEAD still refuses.
    """

    SETTLE = "upstream v1.0.3 re-cut the boot sweep\n"

    def setUp(self) -> None:
        super().setUp()
        self.fx.add_release("v1.0.3", {"tests/settle.txt": self.SETTLE})

    def stage_and_resolve(self) -> str:
        self.fx.health_at("a" * 40)
        self.assertEqual(self.fx.run("--release", "v1.0.3").returncode, 3)
        stage = self.fx.stage_root / "odile-hq-v1.0.3"
        (stage / "tests" / "settle.txt").write_text("resolved by the rebase card\n", encoding="utf-8")
        git("add", "tests/settle.txt", cwd=stage)
        git("-c", "user.name=Rebase", "-c", "user.email=rebase@example.invalid",
            "commit", "-q", "--no-edit", cwd=stage)
        return git("rev-parse", "HEAD", cwd=stage)

    def local_branch_for_release(self, new_head: str) -> None:
        stage = self.fx.stage_root / "odile-hq-v1.0.3"
        git("fetch", "-q", str(stage), "stage/v1.0.3:refs/heads/odile/v1.0.3", cwd=self.fx.checkout)
        shutil.rmtree(stage)  # only the local branch carries the merge now

    def detach_at_release(self) -> str:
        tag = git("rev-parse", "v1.0.3^{commit}", cwd=self.fx.checkout)
        git("checkout", "-q", "--detach", tag, cwd=self.fx.checkout)
        self.fx.health_at(tag)
        return tag

    def test_release_recovers_a_detached_release_head_onto_the_branch(self) -> None:
        new_head = self.stage_and_resolve()
        self.local_branch_for_release(new_head)
        self.detach_at_release()
        done = self.fx.run("--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("detached release HEAD", done.stdout)
        self.assertIn("recover: HQ is on odile/v1.0.3", done.stdout)
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout), "odile/v1.0.3")
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.fx.checkout), new_head)
        self.assertEqual(self.fx.gateway.commit(), new_head)
        self.assertEqual(self.fx.serve.commit(), new_head)

    def test_check_reports_a_recoverable_detached_release_without_moving_hq(self) -> None:
        new_head = self.stage_and_resolve()
        self.local_branch_for_release(new_head)
        self.detach_at_release()
        done = self.fx.run("--check", "--release", "v1.0.3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("recover: a dry run switches nothing", done.stdout)
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout), "HEAD")
        self.assertEqual(self.fx.order(), [], "a dry run restarts nothing")

    def test_a_detached_release_head_no_local_branch_contains_is_refused(self) -> None:
        git("fetch", "-q", "origin", "refs/tags/v1.0.3:refs/tags/v1.0.3", cwd=self.fx.checkout)
        self.detach_at_release()
        done = self.fx.run("--release", "v1.0.3")
        self.assert_refused(done, "detached HEAD")
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout), "HEAD")

    def test_recovery_refuses_when_the_containing_branch_is_not_the_newest(self) -> None:
        new_head = self.stage_and_resolve()
        self.local_branch_for_release(new_head)
        git("branch", "odile/v9.0.0", self.fx.head, cwd=self.fx.checkout)
        self.detach_at_release()
        done = self.fx.run("--release", "v1.0.3")
        self.assert_refused(done, "detached HEAD")
        self.assertIn("newest fork branch is odile/v9.0.0", done.stdout)
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout), "HEAD")
        self.assertEqual(self.fx.order(), [])


# --------------------------------------------------------------------------- landing


class LandingTests(FixtureCase):
    def test_a_contained_release_lands_gateway_then_serve_and_verifies(self) -> None:
        self.fx.health_at("a" * 40)  # both listeners on the old commit
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("landed:", done.stdout)
        self.assert_on_branch()

        order = self.fx.order()
        gateway = next(i for i, line in enumerate(order) if "systemctl --user restart hermes-gateway.service" in line)
        serve = next(i for i, line in enumerate(order) if "systemctl restart hermes-serve.service" in line)
        self.assertTrue(any(line.startswith("systemd-run") for line in order),
                        "each restart runs from a transient unit")
        self.assertLess(gateway, serve, "serve is restarted last")
        self.assertEqual(self.fx.gateway.commit(), self.fx.head)
        self.assertEqual(self.fx.serve.commit(), self.fx.head)

        calls = (self.fx.state / "hermes.log").read_text(encoding="utf-8")
        self.assertIn("pm install", calls)
        self.assertIn("webapp --build-only", calls)
        self.assertIn("pm status", calls)
        self.assertIn("--version", calls)
        self.assertIn("-z Reply with exactly: OK", calls)
        self.assertIn("sessions delete local-canary-probe-1 --yes", calls)
        self.assertIn("landed", self.fx.matrix())

        log = self.fx.log_text()
        self.assertIn(f"gateway: gateway_state.json code_sha {self.fx.head}", log)
        self.assertIn(f"serve 9119: /api/health reports {self.fx.head}", log)
        self.assertIn("canary: OK", log)
        assert_retired_probe_absent(self, log)

    def test_the_checker_runs_on_the_tree_before_any_restart(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        checker = (self.fx.state / "checker.log").read_text(encoding="utf-8")
        self.assertIn(f"--checkout {self.fx.checkout}", checker)

    def test_a_checker_that_refuses_the_tree_stops_before_the_restart(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.state / "checker.rc").write_text("1\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL checker", done.stdout)
        self.assertEqual(self.fx.restarts(), [])
        self.assertFalse((self.fx.hermes_home / "ESTOP").exists())
        self.assertIn("checker", self.fx.matrix())

    def test_the_matrix_room_comes_from_the_host_route_when_no_target_is_given(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.hermes_home / "config.yaml").write_text(
            "gateway:\n"
            "  profile_routes:\n"
            "    - name: personal-dm\n"
            "      platform: matrix\n"
            "      chat_id: '!personal:matrix.org'\n"
            "    - name: odile-room\n"
            "      platform: matrix\n"
            "      chat_id: '!odile-room:matrix.org'\n",
            encoding="utf-8",
        )
        done = self.fx.run_with(("--release", "v1.0.1"), {}, drop=("HQ_UPGRADE_MATRIX_TARGET",))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("target=matrix:!odile-room:matrix.org", self.fx.matrix())
        self.assertNotIn("personal", self.fx.matrix())

    def test_an_owed_tail_is_finished_and_cleared_before_the_restart(self) -> None:
        self.fx.health_at(self.fx.head)
        tail = self.fx.hermes_home / "installs" / "deadbeef" / "source-completion-pending"
        tail.write_text("pending\n", encoding="utf-8")
        done = self.fx.run("--release", "v2.0.0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(tail.exists())
        self.assertIn("source-completion-pending", self.fx.log_text())

    def test_both_listeners_already_on_head_are_not_restarted(self) -> None:
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.fx.restarts(), [])
        self.assertIn("no restart", done.stdout)
        self.assertIn(f"gateway: gateway_state.json code_sha {self.fx.head}", done.stdout)

    def test_serve_failing_to_report_head_is_exit_4_and_one_matrix_line(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.state / "serve-stays-old").write_text("1\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL serve 9119", done.stdout)
        self.assertIn("FAILED", self.fx.matrix())
        self.assertIn("Log:", self.fx.matrix())
        # The gateway was already restarted; serve is last, so it never came up.
        order = self.fx.order()
        self.assertTrue(any("hermes-gateway.service" in line for line in order))
        self.assertTrue(any("hermes-serve.service" in line for line in order))
        self.assert_on_branch()

    def test_a_failed_canary_after_both_restarts_is_exit_4(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1", FAKE_CANARY="still booting")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL canary", done.stdout)
        self.assertIn("FAILED", self.fx.matrix())

    def test_a_gateway_restart_unit_that_fails_is_exit_4(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.state / "gateway-fails").write_text("1\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("gateway restart unit failed", done.stdout)
        self.assertNotIn("hermes-serve.service", "".join(self.fx.order()))

    def test_a_gateway_that_never_reports_head_after_restart_is_exit_4(self) -> None:
        # The restart unit succeeds, but the gateway_state.json record keeps the
        # old code_sha: the poll times out and the landing fails before serve.
        self.fx.health_at("a" * 40)
        (self.fx.state / "gateway-stays-old").write_text("1\n", encoding="utf-8")
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("FAIL gateway", done.stdout)
        self.assertIn("gateway_state.json", done.stdout)
        self.assertIn("a" * 40, done.stdout)
        self.assertIn("FAILED", self.fx.matrix())
        self.assertNotIn("hermes-serve.service", "".join(self.fx.order()))
        self.assert_on_branch()

    def test_the_gateway_state_knob_defaults_to_hermes_home_gateway_state_json(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run_with(("--release", "v1.0.1"), {},
                                drop=("HQ_UPGRADE_GATEWAY_STATE",))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.fx.gateway.commit(), self.fx.head)
        self.assertIn(f"gateway: gateway_state.json code_sha {self.fx.head}", done.stdout)

    def test_the_log_is_named_after_the_run_and_the_release_is_never_checked_out(self) -> None:
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        logs = self.fx.log_files()
        self.assertEqual(len(logs), 1)
        self.assertRegex(logs[0].name, r"^hq-upgrade-\d{8}T\d{6}Z\.log$")
        self.assertIn(f"checkout: {self.fx.branch} {self.fx.head} clean", logs[0].read_text())
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.fx.checkout),
                         self.fx.branch)
        self.assertNotEqual(git("rev-parse", "HEAD", cwd=self.fx.checkout),
                            self.fx.tag_contained)


# --------------------------------------------------------------------------- detach and ESTOP safety (ODL-1091)


class DetachTests(FixtureCase):
    """A --release started inside the gateway's cgroup must not die with the
    gateway it restarts: it re-execs in a transient user unit before pausing, or
    refuses before setting ESTOP. Out of the cgroup it still runs in place; a
    dry run never detaches."""

    def test_a_landing_from_the_gateway_cgroup_re_execs_detached_before_pausing(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1",
                           HQ_UPGRADE_CGROUP_FILE=str(self.fx.gateway_cgroup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        detach = [line for line in self.fx.order()
                  if "--unit=odile-hq-upgrade-" in line and "-land --collect" in line]
        self.assertEqual(len(detach), 1, self.fx.order())
        self.assertIn("--setenv=HQ_UPGRADE_DETACHED=1", detach[0])
        self.assertIn("== detach:", done.stdout)
        self.assertLess(done.stdout.index("== detach:"), done.stdout.index("== pause dispatch"))
        log = self.fx.log_text()
        self.assertIn("== pause dispatch", log)
        self.assertIn("== resume dispatch", log)
        self.assertIn("landed: v1.0.1", log)
        self.assertFalse((self.fx.hermes_home / "ESTOP").exists())
        self.assertEqual(len(self.fx.restarts()), 2)

    def test_a_landing_that_cannot_detach_refuses_before_estop(self) -> None:
        (self.fx.state / "runner-fails").write_text("1\n", encoding="utf-8")
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--release", "v1.0.1",
                           HQ_UPGRADE_CGROUP_FILE=str(self.fx.gateway_cgroup))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("REFUSE detach", done.stdout)
        self.assertIn("was not set", done.stdout)
        self.assertFalse((self.fx.hermes_home / "ESTOP").exists())
        self.assertEqual(self.fx.restarts(), [])
        hermes_log = self.fx.state / "hermes.log"
        self.assertFalse(hermes_log.exists() and "-p default pause" in hermes_log.read_text())

    def test_a_landing_from_outside_the_gateway_cgroup_runs_in_place(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("== detach:", done.stdout)
        self.assertFalse(any("-land --collect" in line and "--unit=odile-hq-upgrade-" in line
                             for line in self.fx.order()))

    def test_an_already_detached_landing_does_not_detach_again(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1",
                           HQ_UPGRADE_CGROUP_FILE=str(self.fx.gateway_cgroup),
                           HQ_UPGRADE_DETACHED="1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("== detach:", done.stdout)
        self.assertIn("== pause dispatch", self.fx.log_text())
        self.assertFalse((self.fx.hermes_home / "ESTOP").exists())

    def test_a_dry_run_inside_the_gateway_cgroup_never_detaches(self) -> None:
        self.fx.health_at(self.fx.head)
        done = self.fx.run("--check", HQ_UPGRADE_CGROUP_FILE=str(self.fx.gateway_cgroup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("== detach:", done.stdout)
        self.assertEqual(self.fx.restarts(), [])

    def test_a_sigterm_to_the_caller_does_not_stop_the_detached_landing(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.state / "checker.sleep").write_text("0.5\n", encoding="utf-8")
        env = self.fx.env(HQ_UPGRADE_CGROUP_FILE=str(self.fx.gateway_cgroup))
        caller = subprocess.Popen(
            ("/bin/bash", str(TOOL), "--release", "v1.0.1"),
            cwd=str(self.fx.root), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        started = self.fx.state / "checker.started"
        try:
            deadline = time.time() + 10
            while time.time() < deadline and not started.exists():
                time.sleep(0.02)
            self.assertTrue(started.exists(), "the detached landing did not start")
            self.assertTrue((self.fx.hermes_home / "ESTOP").exists())
            caller.terminate()
            caller.communicate(timeout=10)  # the caller dies; the unit does not
            self.assertEqual(caller.returncode, -15)
            deadline = time.time() + 20
            while time.time() < deadline and "landed: v1.0.1" not in self.fx.log_text():
                time.sleep(0.05)
        finally:
            if caller.poll() is None:
                caller.kill()
                caller.wait()
        log = self.fx.log_text()
        self.assertIn("== pause dispatch", log)
        self.assertIn("== resume dispatch", log)
        self.assertIn("landed: v1.0.1", log)
        self.assertFalse((self.fx.hermes_home / "ESTOP").exists())
        self.assertEqual(self.fx.gateway.commit(), self.fx.head)
        self.assertEqual(self.fx.serve.commit(), self.fx.head)
        self.assertEqual(len(self.fx.restarts()), 2)


class EstopSafetyTests(FixtureCase):
    """No exit path leaves ESTOP set: the landing arms an outside watchdog
    before pausing, its own exit/signal trap resumes, and the watchdog clears
    or names a stale sentinel when the landing is gone."""

    def estop(self) -> Path:
        return self.fx.hermes_home / "ESTOP"

    def test_the_estop_watchdog_is_armed_before_pause(self) -> None:
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        log = self.fx.log_text()
        self.assertLess(log.index("== estop watchdog:"), log.index("== pause dispatch"))
        watch = [line for line in self.fx.order()
                 if "--estop-watch" in line and "-estop-watch" in line]
        self.assertEqual(len(watch), 1, self.fx.order())
        self.assertFalse(self.estop().exists())

    def test_a_watchdog_that_cannot_be_armed_refuses_before_estop(self) -> None:
        (self.fx.state / "watchdog-fails").write_text("1\n", encoding="utf-8")
        self.fx.health_at("a" * 40)
        done = self.fx.run("--release", "v1.0.1")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("REFUSE watchdog", done.stdout)
        self.assertFalse(self.estop().exists())
        self.assertEqual(self.fx.restarts(), [])
        hermes_log = self.fx.state / "hermes.log"
        self.assertFalse(hermes_log.exists() and "-p default pause" in hermes_log.read_text())

    def test_the_watchdog_resumes_and_names_a_stale_estop(self) -> None:
        self.estop().write_text('{"reason":"fixture"}\n', encoding="utf-8")
        landing_file = self.fx.state / "landing.pid"
        landing_file.write_text(f"{dead_pid()}\n", encoding="utf-8")
        done = self.fx.run_with(
            ("--estop-watch", str(landing_file), "odile-hq-upgrade-test-land",
             str(self.fx.logs / "x.log")),
            {"HQ_UPGRADE_WATCHDOG_POLL": "0.02", "HQ_UPGRADE_WATCHDOG_CAP": "2",
             "HQ_UPGRADE_WATCHDOG_ALERT_AFTER": "9999"})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(self.estop().exists())
        self.assertFalse(landing_file.exists())
        calls = (self.fx.state / "hermes.log").read_text(encoding="utf-8").splitlines()
        self.assertIn("-p default resume", calls)
        sent = [line for line in calls if " send -t " in line]
        self.assertEqual(len(sent), 1, calls)
        self.assertIn("watchdog", sent[0])
        self.assertIn("ESTOP", sent[0])
        self.assertIn("resumed by the watchdog", self.fx.matrix())

    def test_the_watchdog_names_a_landing_that_holds_estop_past_the_threshold(self) -> None:
        self.estop().write_text('{"reason":"fixture"}\n', encoding="utf-8")
        landing_file = self.fx.state / "landing.pid"
        landing_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
        env = self.fx.env(HQ_UPGRADE_WATCHDOG_POLL="0.05",
                          HQ_UPGRADE_WATCHDOG_CAP="3",
                          HQ_UPGRADE_WATCHDOG_ALERT_AFTER="0")
        proc = subprocess.Popen(
            ("/bin/bash", str(TOOL), "--estop-watch", str(landing_file),
             "odile-hq-upgrade-test-land", str(self.fx.logs / "x.log")),
            cwd=str(self.fx.root), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.time() + 5
            while time.time() < deadline and "still holding" not in self.fx.matrix():
                time.sleep(0.05)
            self.assertIn("still holding", self.fx.matrix(),
                          "the watchdog must name a landing that holds ESTOP")
            self.assertTrue(self.estop().exists(),
                            "naming a live landing must not lift its pause")
            landing_file.unlink()
            out, _ = proc.communicate(timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        self.assertEqual(proc.returncode, 0, out)
        self.assertFalse(self.estop().exists())
        self.assertIn("resumed by the watchdog", self.fx.matrix())

    def test_the_watchdog_does_not_lift_the_pause_under_a_live_landing(self) -> None:
        self.estop().write_text('{"reason":"fixture"}\n', encoding="utf-8")
        landing_file = self.fx.state / "landing.pid"
        landing_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
        done = self.fx.run_with(
            ("--estop-watch", str(landing_file), "odile-hq-upgrade-test-land",
             str(self.fx.logs / "x.log")),
            {"HQ_UPGRADE_WATCHDOG_POLL": "0.05", "HQ_UPGRADE_WATCHDOG_CAP": "1",
             "HQ_UPGRADE_WATCHDOG_ALERT_AFTER": "0"})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.estop().exists(),
                        "a watchdog cap must not resume under a live landing")
        calls = (self.fx.state / "hermes.log").read_text(encoding="utf-8").splitlines()
        self.assertNotIn("-p default resume", calls)
        self.assertIn("still holding", self.fx.matrix())

    def test_a_sigterm_mid_landing_resumes_dispatch_and_removes_estop(self) -> None:
        self.fx.health_at("a" * 40)
        (self.fx.state / "checker.sleep").write_text("0.4\n", encoding="utf-8")
        proc = subprocess.Popen(
            ("/bin/bash", str(TOOL), "--release", "v1.0.1"),
            cwd=str(self.fx.root), env=self.fx.env(), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        started = self.fx.state / "checker.started"
        try:
            deadline = time.time() + 10
            while time.time() < deadline and not started.exists():
                time.sleep(0.02)
            self.assertTrue(started.exists(), "the tree checker did not start")
            self.assertTrue(self.estop().exists(), "pause must have written the sentinel")
            proc.terminate()
            out, _ = proc.communicate(timeout=20)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        self.assertEqual(proc.returncode, 143, out)
        self.assertFalse(self.estop().exists())
        self.assertIn("resume dispatch", out)
        calls = (self.fx.state / "hermes.log").read_text(encoding="utf-8").splitlines()
        self.assertIn("-p default resume", calls)
        self.assertIn("INTERRUPTED", self.fx.matrix())


if __name__ == "__main__":
    unittest.main()
