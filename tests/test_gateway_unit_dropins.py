#!/usr/bin/python3
"""The systemd user unit is the gateway's only owner: drop-ins, the patch, and the exit contract.

Lifted from `odl/ODL-355` at `0580d2a` (five tests over the two drop-ins) and extended with
ADR-008 §3.3/§3.4's lock-held start path and its 0/1/75/78 exit contract.

Measured 2026-11-25 (ODL-355). A gateway launched from a console TTY owned the host; when
`hermes-gateway.service` started, `gateway run` without `--replace` **attached** to that owner,
printed "nothing to start" and exited — 75 under the unit's environment. `Restart=always` and
`RestartForceExitStatus=75` read both exits as "bring me back" and wrote 135
`Scheduled restart job` rows in 21 minutes; when the ad-hoc owner was then killed, the 03:00
pulse run was recorded `interrupted`. ADR-008's answer has three layers, and each is pinned here:

* `deploy/hermes-gateway/restart.conf` parks a clean exit (`Restart=on-failure`) and leaves the
  base unit's `RestartForceExitStatus=75` / `RestartPreventExitStatus=78` alone;
* no drop-in changes the unit's execution identity — Hermes' `verify_gateway_argv` accepts
  `gateway run` plus only `--quiet`/`--external-supervisor`, so `--replace` in `ExecStart` makes
  `hermes gateway ensure` exit 7 `service_identity_unverified` whenever nothing answers (drill A);
* `patches/0001-supervised-takeover.patch` makes the unit's own process take a foreign lock
  holder over, and an unprovable holder exit 78 (`gateway_takeover_refused`) instead of 1.

Two groups need the Hermes checkout (with the patch applied) and skip without it, so a public clone
and a sibling card's worktree stay green; the first two read only tracked files:

* `RestartContractTests` and `ServiceIdentityTests` read the tracked drop-ins: `Restart=on-failure`,
  no restated 75/78 lists, and no `ExecStart`, identity-changing directive or `--replace`;
* `PatchArtifactTests` drives `apply-patches.sh` (dry run, apply, idempotent re-apply, reverse) and
  `check-takeover.py`'s patch-path rule against temporary trees;
* `LockHeldStartPathTests` runs the patched takeover in a child process against a throwaway
  HERMES_HOME and a fake lock holder — a provable one is signalled and replaced, an unprovable
  one is never signalled and exits 78, a SIGTERM-ignoring one is SIGKILLed — pins the MainPID
  predicate that tells the unit's process from a worker that merely inherited `INVOCATION_ID`, and
  runs the real service-probe state table against a fake `systemctl`: a unit systemd marked
  `failed` (what a stop during a wedged drain leaves) is startable — ADR-008 §4 state `S` — and a
  `deactivating` one is still refused. A fake `process_ownership` whose `reserve()` raises drives
  the reserve path's own 78 guard — the start that loses the lock after the browse-window wait used
  to return `False` (exit 1, a `Scheduled restart job` every `RestartSec`). The driver's children
  get the checkout's own dependency tree on `PYTHONPATH`, so neither `TMPDIR` nor a host-wide
  `.pth` decides whether they can import it;
* `ExitCodeDrillTests` (opt-in, `ODILE_GATEWAY_UNIT_DRILL=1`; no checkout needed) runs a throwaway
  systemd user unit per exit code and asserts what systemd does with it: 0 parks, 1 and 75
  relaunch, 78 parks.

`deploy/hermes-gateway/check-takeover.py` is the operator-facing half: run it after every
`hermes update`, because the patch is a local modification the update autostashes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "hermes-gateway"
PATCH = DEPLOY / "patches" / "0001-supervised-takeover.patch"
CHECK_TOOL = DEPLOY / "check-takeover.py"
APPLY_TOOL = DEPLOY / "apply-patches.sh"
CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))

# `systemctl show` properties Hermes' verifier refuses when a drop-in sets them:
# they can change the execution identity, environment or namespace at start.
IDENTITY_DIRECTIVES = (
    "ExecStartPre=",
    "ExecCondition=",
    "DynamicUser=",
    "EnvironmentFiles=",
    "PAMName=",
    "RootDirectory=",
    "RootImage=",
    "User=",
)


def directives(name: str) -> list[str]:
    """The non-comment lines of a drop-in, in order."""
    text = (DEPLOY / name).read_text(encoding="utf-8")
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def all_directives() -> list[tuple[str, str]]:
    return [
        (path.name, line)
        for path in sorted(DEPLOY.glob("*.conf"))
        for line in directives(path.name)
    ]


def checkout_carries_patch() -> bool:
    """The checkout exists and the tracked patch is applied to it (the deployed state)."""
    if not (CHECKOUT / "gateway" / "run_bootstrap.py").is_file():
        return False
    if not PATCH.is_file():
        return False
    done = subprocess.run(
        ["git", "-C", str(CHECKOUT), "apply", "--reverse", "--check", str(PATCH)],
        capture_output=True, text=True, env=clean_env(),
    )
    return done.returncode == 0


def clean_env(**overrides: str) -> dict[str, str]:
    """This process's environment without git's hook plumbing.

    git exports GIT_DIR / GIT_INDEX_FILE / GIT_WORK_TREE to the pre-commit hook, so a
    ``git -C <temp-dir>`` call made while ``make check-fast`` runs would operate on THIS
    worktree instead of the temporary repository (measured: a temp repo's ``git commit`` moved
    the card branch's HEAD to an empty tree). Any subprocess that owns its own repository
    starts clean.
    """
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(overrides)
    return env


def run_tool(*args: str, tool: Path = CHECK_TOOL) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(tool), *args], capture_output=True, text=True, timeout=120, env=clean_env(),
    )


# Asks a checkout which dependency environment its own launcher would select. Stdlib plus
# `pm.environments` (which imports only hermes_constants), so /usr/bin/python3 can answer.
SITE_SCRIPT = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from pathlib import Path\n"
    "import pm.environments as envs\n"
    "venv = envs.committed_venv(Path(sys.argv[1]))\n"
    "print(envs.site_packages(venv) if venv else '')\n"
)


def checkout_site_packages() -> str:
    """The checkout's committed dependency site-packages, or ``""`` when it has none.

    The driver children import the checkout's real code, so they need the dependency tree its
    launcher selects. ``hermes_bootstrap`` activates that tree from the process ``HERMES_HOME``,
    and the driver redirects ``HERMES_HOME`` at a throwaway home: whether the tree is then found
    depends on where the home sits — one under the Hermes root borrows the install's state, one
    under ``/tmp`` does not, and ``gateway.run`` dies on ``import dotenv``. Measured 2026-11-28:
    the four ``drive()`` tests errored with ``ModuleNotFoundError: No module named 'dotenv'``
    only when ``TMPDIR`` was unset, which is exactly how ``make acceptance`` runs. Asking the
    checkout and passing the answer makes the child's environment independent of ``TMPDIR``.
    """
    if not (CHECKOUT / "pm" / "environments.py").is_file():
        return ""
    env = clean_env()
    env.pop("HERMES_HOME", None)  # the install's own home, not this process's profile
    done = subprocess.run(
        [sys.executable, "-c", SITE_SCRIPT, str(CHECKOUT)],
        capture_output=True, text=True, timeout=120, env=env,
    )
    if done.returncode != 0 or not done.stdout.strip():
        return ""
    return done.stdout.strip().splitlines()[-1].strip()


def driver_env(**overrides: str) -> dict[str, str]:
    """``clean_env`` plus the checkout's dependency tree on ``PYTHONPATH``."""
    inherited = os.environ.get("PYTHONPATH", "")
    parts = [path for path in (checkout_site_packages(), inherited) if path]
    return clean_env(PYTHONPATH=os.pathsep.join(parts), **overrides)


class RestartContractTests(unittest.TestCase):
    def test_a_clean_exit_parks_instead_of_restarting(self) -> None:
        lines = directives("restart.conf")
        self.assertIn("Restart=on-failure", lines)
        self.assertNotIn("Restart=always", lines)

    def test_the_exit_75_and_78_contract_stays_with_the_base_unit(self) -> None:
        # A drop-in that set either would replace the base unit's value silently: 75 is the
        # drain-aware relaunch, 78 the permanent refusal the takeover parks on.
        lines = directives("restart.conf")
        self.assertFalse(
            [line for line in lines if line.startswith("RestartForceExitStatus=")]
        )
        self.assertFalse(
            [line for line in lines if line.startswith("RestartPreventExitStatus=")]
        )


class ServiceIdentityTests(unittest.TestCase):
    def test_no_drop_in_overrides_the_execstart(self) -> None:
        overrides = [
            f"{name}: {line}"
            for name, line in all_directives()
            if line.startswith("ExecStart=")
        ]
        self.assertEqual([], overrides, overrides)

    def test_no_drop_in_sets_an_identity_changing_directive(self) -> None:
        changing = [
            f"{name}: {line}"
            for name, line in all_directives()
            if line.startswith(IDENTITY_DIRECTIVES)
        ]
        self.assertEqual([], changing, changing)

    def test_no_drop_in_passes_replace(self) -> None:
        # `--replace` is the flag that broke `hermes gateway ensure`; the unit takes a foreign
        # owner over from inside the start path, never from its command line.
        replace = [
            f"{name}: {line}"
            for name, line in all_directives()
            if "--replace" in line
        ]
        self.assertEqual([], replace, replace)


class PatchArtifactTests(unittest.TestCase):
    def test_the_checker_is_green_without_a_checkout(self) -> None:
        # The public-clone half: patch paths and the drop-in contract, no Hermes tree needed.
        done = run_tool("--checkout", "/nonexistent/hermes-agent")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("SKIP checkout", done.stdout)

    def test_a_patch_outside_the_adr_table_fails_the_checker(self) -> None:
        with tempfile.TemporaryDirectory(prefix="odile-check-paths-") as tmp:
            deploy = Path(tmp) / "deploy" / "hermes-gateway"
            (deploy / "patches").mkdir(parents=True)
            shutil.copyfile(DEPLOY / "restart.conf", deploy / "restart.conf")
            (deploy / "patches" / "0009-rogue.patch").write_text(
                "--- a/gateway/run.py\n+++ b/gateway/run.py\n@@ -1 +1 @@\n-x\n+y\n",
                encoding="utf-8",
            )
            done = run_tool("--repo", tmp, "--checkout", "/nonexistent/hermes-agent")
            self.assertEqual(1, done.returncode, done.stdout)
            self.assertIn("outside ADR-008 §6: gateway/run.py", done.stdout)

    @unittest.skipUnless(checkout_carries_patch(), "needs a Hermes checkout carrying the patch")
    def test_apply_patches_is_idempotent_and_dry_runs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="odile-apply-") as tmp:
            checkout = Path(tmp) / "checkout"
            (checkout / "hermes_cli").mkdir(parents=True)
            (checkout / "gateway").mkdir()
            for rel in ("hermes_cli/gateway.py", "gateway/run_bootstrap.py",
                        "hermes_cli/gateway_runtime_service.py"):
                shutil.copyfile(CHECKOUT / rel, checkout / rel)
            git = ["git", "-C", str(checkout), "-c", "user.email=t@example.invalid",
                   "-c", "user.name=t"]
            env = clean_env()
            subprocess.run(["git", "init", "-q", str(checkout)], check=True, env=env)
            # The deployed files carry the patch; reverse it so the copy starts unpatched.
            subprocess.run(["git", "-C", str(checkout), "apply", "--reverse", str(PATCH)],
                           check=True, env=env)
            subprocess.run([*git, "add", "."], check=True, env=env)
            subprocess.run([*git, "commit", "-qm", "pre-patch"], check=True, env=env)

            tool = Path(tmp) / "deploy" / "hermes-gateway"
            shutil.copytree(DEPLOY, tool)
            # The fixture carries only the patch under test. `deploy/hermes-gateway/patches/` is
            # shared with other cards (0002-drain-and-reclaim.patch lands on main), and
            # apply-patches.sh is right to fail a patch whose targets are not in this checkout —
            # so leave the others out rather than demand this fixture hold every card's files.
            for other in (tool / "patches").glob("*.patch"):
                if other.name != PATCH.name:
                    other.unlink()
            before = (checkout / "gateway" / "run_bootstrap.py").read_bytes()

            dry = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout),
                                  "--dry-run"], capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, dry.returncode, dry.stderr)
            self.assertIn("would apply", dry.stdout)
            self.assertEqual(before, (checkout / "gateway" / "run_bootstrap.py").read_bytes())

            first = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout)],
                                   capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, first.returncode, first.stderr)
            self.assertIn("applied", first.stdout)
            second = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout)],
                                    capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, second.returncode, second.stderr)
            self.assertIn("already applied", second.stdout)
            # The applied copy matches the checkout the patch came from.
            self.assertEqual((CHECKOUT / "gateway" / "run_bootstrap.py").read_bytes(),
                             (checkout / "gateway" / "run_bootstrap.py").read_bytes())

            revert = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout),
                                     "--reverse"], capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, revert.returncode, revert.stderr)
            self.assertEqual(before, (checkout / "gateway" / "run_bootstrap.py").read_bytes())
            again = subprocess.run([str(tool / "apply-patches.sh"), "--checkout", str(checkout),
                                    "--reverse"], capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(0, again.returncode, again.stderr)
            self.assertIn("already reverted", again.stdout)


# The child that drives the patched start path. It imports the checkout deliberately (the real
# code, not a mock) in its own process, under a throwaway HERMES_HOME, so the suite's interpreter
# and sys.path are untouched.
DRIVER = r'''
import asyncio, json, os, subprocess, sys

sys.path.insert(0, os.environ["HERMES_CHECKOUT"])
import gateway.run_bootstrap as bootstrap
import gateway.status as status
import hermes_cli.gateway as gateway_cli

HOME = os.environ["HERMES_HOME"]
mode = sys.argv[1]
marked = []
_real_marker = status.write_takeover_marker
status.write_takeover_marker = lambda pid, **kw: (
    marked.append(pid), _real_marker(pid, **kw))[1]


def holder(ignore_sigterm=False):
    if ignore_sigterm:
        return subprocess.Popen([sys.executable, "-c",
                                 "import signal, time\n"
                                 "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                                 "time.sleep(300)"])
    return subprocess.Popen(["sleep", "300"])


def record(pid, hermes_home):
    from gateway.status import _build_pid_record, get_process_start_time
    entry = _build_pid_record()
    entry.update(pid=pid, start_time=get_process_start_time(pid),
                 argv=["hermes-gateway", "run"], hermes_home=hermes_home)
    with open(os.path.join(HOME, "gateway.pid"), "w", encoding="utf-8") as handle:
        json.dump(entry, handle)


out = {}
if mode == "predicate":
    os.environ["INVOCATION_ID"] = "probe"
    out = {
        "self": gateway_cli._gateway_mainpid_is_self(mainpid=os.getpid()),
        "other": gateway_cli._gateway_mainpid_is_self(mainpid=os.getpid() + 1,
                                                      parent_comm="bash"),
        "fallback": gateway_cli._gateway_mainpid_is_self(mainpid=0, parent_comm="systemd"),
        "no_systemd_parent": gateway_cli._gateway_mainpid_is_self(mainpid=0,
                                                                  parent_comm="python3"),
    }
    del os.environ["INVOCATION_ID"]
    out["no_invocation"] = gateway_cli._gateway_mainpid_is_self(mainpid=os.getpid())
elif mode == "takeover":
    owner = holder()
    record(owner.pid, HOME)
    asyncio.run(bootstrap._start_gateway_take_over_host(owner.pid, drain_wait_s=2.0))
    out = {"holder": owner.poll(), "marker_pids": marked,
           "pid_file": os.path.exists(os.path.join(HOME, "gateway.pid"))}
elif mode == "sigkill":
    owner = holder(ignore_sigterm=True)
    record(owner.pid, HOME)
    asyncio.run(bootstrap._start_gateway_take_over_host(owner.pid, drain_wait_s=1.0))
    out = {"holder": owner.poll(), "marker_pids": marked,
           "wait": bootstrap._takeover_drain_wait_s()}
elif mode == "refuse":
    owner = holder()
    record(owner.pid, "/somewhere/else")
    code = None
    try:
        asyncio.run(bootstrap._start_gateway_take_over_host(owner.pid, drain_wait_s=1.0))
    except SystemExit as exc:
        code = exc.code
    state = {}
    try:
        with open(os.path.join(HOME, "gateway_state.json"), encoding="utf-8") as handle:
            state = json.load(handle)
    except OSError:
        pass
    out = {"exit": code, "holder_alive": owner.poll() is None, "marker_pids": marked,
           "pid_file": os.path.exists(os.path.join(HOME, "gateway.pid")),
           "exit_reason": state.get("exit_reason")}
    if owner.poll() is None:
        owner.kill()
elif mode == "service_state":
    # The real state table (`_systemd` + `verify_systemd` + `start_existing_gateway_service`)
    # against a fake `systemctl`, so `ActiveState=failed` is measured, not asserted in prose.
    import pathlib
    import time
    from hermes_cli import gateway_runtime_service as service
    home = pathlib.Path(os.environ["HERMES_HOME"])
    account = pathlib.Path(os.environ["HOME"])
    # A temp HOME is not the account home, so the unit is named with this home's suffix — the
    # same name the probe asks systemd about.
    suffix = service.service_suffix(home)
    unit = f"hermes-gateway{'-' + suffix if suffix else ''}.service"
    unit_dir = account / ".config" / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / unit).write_text("[Service]\n", encoding="utf-8")
    bin_dir = account / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "systemctl"
    fake.write_text(pathlib.Path(os.environ["FAKE_SYSTEMCTL_SRC"]).read_text(encoding="utf-8"),
                    encoding="utf-8")
    fake.chmod(0o755)
    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]
    log = account / "systemctl.log"
    os.environ["FAKE_SYSTEMCTL_LOG"] = str(log)
    out = {"unit": unit}
    try:
        found = service._systemd(home, time.monotonic() + 30)
        out.update(backend=found.backend, start_argv=list(found.start_argv),
                   running=found.running)
        service.start_existing_gateway_service(found, deadline=time.monotonic() + 30)
    except service.RuntimeStartError as exc:
        out["error"] = exc.reason
    out["calls"] = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
elif mode == "reserve":
    # `_start_gateway_reserve_profiles` against a fake `process_ownership` whose reserve() raises.
    # The real `_reserve_waiting_out_browse_reconcile` is kept; only the ownership object and the
    # wait loop's one seam are substituted, so the branch measured is the real one.
    import gateway.runtime_ownership as ownership_module
    from gateway.runtime_ownership import OwnershipConflict
    import hermes_cli.gateway as gateway_cli

    class ConflictOwnership:
        homes = set()

        def reserve(self, homes):
            raise OwnershipConflict("gateway.lock held by PID 4242")

        def release(self, home):
            raise AssertionError("release() called for a home that was never granted")

    ownership_module.process_ownership = ConflictOwnership()
    ownership_module.reserve_waiting_out_transient_holders = (
        lambda ownership, homes, **kw: ownership.reserve(homes))
    # The multiplexer verdict is a second, independent exit-78 branch (a named profile already
    # served by the default multiplexer); stub it False so the guard under test is the only one.
    gateway_cli.named_profile_served_by_running_multiplexer = lambda *a, **k: False

    def attempt():
        try:
            return bootstrap._start_gateway_reserve_profiles([])
        except SystemExit as exc:
            return exc.code

    out = {}
    gateway_cli._gateway_mainpid_is_self = lambda *a, **k: True
    out["unit"] = attempt()
    state = {}
    try:
        with open(os.path.join(HOME, "gateway_state.json"), encoding="utf-8") as handle:
            state = json.load(handle)
    except OSError:
        pass
    out["exit_reason"] = state.get("exit_reason")
    # A stray `gateway run` that inherited the unit's environment keeps the ordinary exit-1 path.
    gateway_cli._gateway_mainpid_is_self = lambda *a, **k: False
    out["stray"] = attempt()
print(json.dumps(out))
'''


# A `systemctl` stand-in for the state-table probe: it answers one `show` from `FAKE_SHOW`, an
# empty `show-environment`, and logs every call. The system scope has no unit (LoadState=not-found),
# which is what `_systemd` reads as "nothing installed there".
FAKE_SYSTEMCTL = r'''#!/usr/bin/python3
import os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_SYSTEMCTL_LOG"], "a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\n")
user = "--user" in args
if "show-environment" in args:
    # A real user manager's environment carries the account's HOME; the probe reads the service
    # home from here when the unit sets no HERMES_HOME of its own.
    if user:
        print("HOME=" + os.environ["HOME"])
    sys.exit(0)
if "show" in args:
    print(os.environ["FAKE_SHOW"] if user else "LoadState=not-found")
    sys.exit(0)
sys.exit(0)
'''


def show_props(state: str) -> str:
    """`systemctl show --all`'s shape for this home's unit in one ActiveState."""
    return "\n".join([
        "LoadState=loaded",
        f"ActiveState={state}",
        f"SubState={state}",
        "UnitFileState=enabled",
        "User=",
        "DynamicUser=no",
        "ExecStart={ path=/usr/local/bin/hermes ; argv[]=/usr/local/bin/hermes gateway run ; "
        "ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }",
        "Environment=",
        "EnvironmentFiles=",
        "PassEnvironment=",
        "UnsetEnvironment=",
        "PAMName=",
        "RootDirectory=",
        "RootImage=",
        "ExecStartPre=",
        "ExecCondition=",
        "DropInPaths=",
    ])


@unittest.skipUnless(checkout_carries_patch(), "needs a Hermes checkout carrying the patch")
class LockHeldStartPathTests(unittest.TestCase):
    """ADR-008 §3.3: a supervised start takes a foreign holder over, or parks at 78."""

    maxDiff = None

    def drive(self, mode: str) -> dict:
        home = tempfile.mkdtemp(prefix=f"odile-gateway-{mode}-")
        self.addCleanup(shutil.rmtree, home, True)
        env = driver_env(
            HERMES_HOME=home,
            HERMES_CHECKOUT=str(CHECKOUT),
            # gateway.run imports hermes_bootstrap, whose launch tail would sync dependencies and
            # re-exec this child when it thinks the install is stale.
            HERMES_DISABLE_LAZY_INSTALLS="1",
            INVOCATION_ID="odile-test",
        )
        done = subprocess.run(
            [sys.executable, "-c", DRIVER, mode],
            capture_output=True, text=True, timeout=300, env=env,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_a_provable_holder_is_marked_signalled_and_replaced(self) -> None:
        out = self.drive("takeover")
        self.assertIsNotNone(out["holder"], "the holder is still running after the takeover")
        self.assertEqual(1, len(out["marker_pids"]), out["marker_pids"])
        self.assertFalse(out["pid_file"], "the old owner's PID record survived the takeover")

    def test_a_holder_that_ignores_sigterm_is_sigkilled_after_the_drain_wait(self) -> None:
        out = self.drive("sigkill")
        self.assertEqual(-9, out["holder"], "the SIGTERM-ignoring holder was not SIGKILLed")
        self.assertGreaterEqual(out["wait"], 30.0)
        self.assertLessEqual(out["wait"], 420.0, "the drain wait outlives TimeoutStopSec=420")

    def test_an_unprovable_holder_is_never_signalled_and_parks_at_78(self) -> None:
        out = self.drive("refuse")
        self.assertEqual(78, out["exit"])
        self.assertTrue(out["holder_alive"], "an unprovable owner was signalled")
        self.assertEqual([], out["marker_pids"])
        self.assertTrue(out["pid_file"], "the unprovable PID record was removed")
        self.assertEqual("gateway_takeover_refused", out["exit_reason"])

    def test_a_lost_lock_race_parks_the_units_own_start_at_78(self) -> None:
        """The reserve path's guard: a unit start that cannot reserve a home parks at 78.

        The takeover function's 78 covers an unprovable *owner*; this covers a lock the start
        cannot take. Without the guard the old `return False` was exit 1 under
        `Restart=on-failure`, i.e. a `Scheduled restart job` every `RestartSec`.
        """
        out = self.drive("reserve")
        self.assertEqual(78, out["unit"], out)
        self.assertEqual("gateway_takeover_refused", out["exit_reason"], out)
        self.assertIs(False, out["stray"],
                      "a stray that merely inherited INVOCATION_ID must keep the exit-1 path")

    def test_only_the_units_mainpid_takes_the_host_over(self) -> None:
        out = self.drive("predicate")
        self.assertTrue(out["self"])
        self.assertFalse(out["other"], "a worker that inherited INVOCATION_ID read as the unit")
        self.assertTrue(out["fallback"], "the first-millisecond parent answer is missing")
        self.assertFalse(out["no_systemd_parent"])
        self.assertFalse(out["no_invocation"], "a bare shell read as supervised")

    def test_a_driver_child_carries_the_checkouts_own_dependency_tree(self) -> None:
        """The driver env supplies the checkout's dependencies, whatever the host has installed.

        `hermes_bootstrap` selects the dependency tree from the process `HERMES_HOME`, and the
        driver redirects that at a throwaway home: one under `/tmp` does not borrow the install's
        state, and `gateway.run` then dies on `import dotenv`. Measured 2026-11-28 on the
        acceptance host — the four `drive()` tests errored on exactly that, with `make acceptance`
        running without `TMPDIR` while a worker shell that set `TMPDIR` under the Hermes root was
        green. `-S` also removes site processing, so a host-wide `.pth` (another card's temporary
        dependency dir) cannot stand in: the only tree left is the one `driver_env` passes.
        """
        site = checkout_site_packages()
        self.assertTrue(site, "the checkout publishes no dependency environment to pass")
        home = tempfile.mkdtemp(prefix="odile-gateway-deps-", dir="/tmp")
        self.addCleanup(shutil.rmtree, home, True)
        env = driver_env(HERMES_HOME=home, HERMES_DISABLE_LAZY_INSTALLS="1")
        env.pop("TMPDIR", None)
        done = subprocess.run(
            [sys.executable, "-S", "-c",
             # The driver's own order, then the import whose absence was the failure.
             "import sys; sys.path.insert(0, sys.argv[1]); import gateway.run_bootstrap;"
             " import hermes_cli.gateway; import gateway.run; import dotenv;"
             " print(dotenv.__file__)",
             str(CHECKOUT)],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertTrue(done.stdout.strip().startswith(site), done.stdout)

    def drive_service_state(self, state: str) -> dict:
        """Run the real `_systemd` state table against a fake `systemctl` in its own HOME."""
        account = tempfile.mkdtemp(prefix=f"odile-unit-state-{state}-")
        self.addCleanup(shutil.rmtree, account, True)
        home = Path(account) / ".hermes"
        home.mkdir()
        fake = Path(account) / "fake-systemctl"
        fake.write_text(FAKE_SYSTEMCTL, encoding="utf-8")
        fake.chmod(0o755)
        env = driver_env(
            HOME=account,
            HERMES_HOME=str(home),
            HERMES_CHECKOUT=str(CHECKOUT),
            HERMES_DISABLE_LAZY_INSTALLS="1",
            FAKE_SYSTEMCTL_SRC=str(fake),
            FAKE_SHOW=show_props(state),
        )
        done = subprocess.run(
            [sys.executable, "-c", DRIVER, "service_state"],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_a_failed_unit_is_started_not_refused(self) -> None:
        """ADR-008 §4 state S: `systemctl --user stop` can leave `failed` (the drain watchdog's
        exit 1). The client must ask systemd to start that unit, not answer `service_failed`."""
        out = self.drive_service_state("failed")
        self.assertNotIn("error", out, out)
        self.assertFalse(out["running"], "a failed unit was reported as serving")
        self.assertEqual(["--user", "--no-ask-password", "start", out["unit"]],
                         out["start_argv"][-4:])
        self.assertTrue(
            any(call.endswith(f"--no-ask-password start {out['unit']}") for call in out["calls"]),
            out["calls"],
        )

    def test_a_draining_unit_is_still_refused(self) -> None:
        out = self.drive_service_state("deactivating")
        self.assertEqual("service_draining", out.get("error"), out)
        self.assertEqual([], [call for call in out["calls"] if " start " in call], out["calls"])


@unittest.skipUnless(os.environ.get("ODILE_GATEWAY_UNIT_DRILL") == "1",
                     "opt-in: ODILE_GATEWAY_UNIT_DRILL=1 runs a throwaway systemd user unit")
class ExitCodeDrillTests(unittest.TestCase):
    """What systemd does with each exit under the unit's contract — measured, not asserted in prose.

    The unit name is this test's own and transient; the properties are the base unit's
    (`RestartForceExitStatus=75`, `RestartPreventExitStatus=78`) plus `restart.conf`'s
    `Restart=on-failure`. `RestartSec=1` keeps the drill short; the directive is not the contract.
    """

    unit = "odile-exit-code-drill"

    def setUp(self) -> None:
        subprocess.run(["systemctl", "--user", "reset-failed", self.unit],
                       capture_output=True)
        self.addCleanup(subprocess.run, ["systemctl", "--user", "reset-failed", self.unit],
                        capture_output=True)

    def start(self, code: int) -> None:
        done = subprocess.run([
            "systemd-run", "--user", "--unit", self.unit,
            "--property=Type=simple", "--property=Restart=on-failure",
            "--property=RestartForceExitStatus=75", "--property=RestartPreventExitStatus=78",
            "--property=RestartSec=1", "--property=StartLimitIntervalSec=0",
            sys.executable, "-c", f"import sys; sys.exit({code})",
        ], capture_output=True, text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stderr)

    def show(self, prop: str) -> str:
        done = subprocess.run(["systemctl", "--user", "show", self.unit, "-p", prop, "--value"],
                              capture_output=True, text=True, timeout=60)
        return done.stdout.strip()

    def waits_for_restart(self) -> int:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            count = int(self.show("NRestarts") or 0)
            if count:
                return count
            time.sleep(0.2)
        return 0

    def test_a_clean_exit_parks(self) -> None:
        self.start(0)
        time.sleep(1.5)
        self.assertEqual("inactive", self.show("ActiveState"))
        self.assertEqual(0, int(self.show("NRestarts") or 0))

    def test_a_crash_relaunches(self) -> None:
        self.start(1)
        self.assertGreaterEqual(self.waits_for_restart(), 1)
        subprocess.run(["systemctl", "--user", "stop", self.unit], capture_output=True)

    def test_a_transient_exit_relaunches_under_on_failure(self) -> None:
        self.start(75)
        self.assertGreaterEqual(self.waits_for_restart(), 1)
        subprocess.run(["systemctl", "--user", "stop", self.unit], capture_output=True)

    def test_a_permanent_exit_parks_even_though_it_is_a_failure(self) -> None:
        self.start(78)
        time.sleep(1.5)
        # A prevented exit is still a FAILURE (Result=exit-code, status 78) that is not retried:
        # MainPID 0, NRestarts 0, one named reason on stderr — half of the old 5 s storm gone.
        self.assertEqual("failed", self.show("ActiveState"))
        self.assertEqual("exit-code", self.show("Result"))
        self.assertEqual("78", self.show("ExecMainStatus"))
        self.assertEqual(0, int(self.show("NRestarts") or 0))


if __name__ == "__main__":
    unittest.main()
