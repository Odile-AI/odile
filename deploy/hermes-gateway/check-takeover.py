#!/usr/bin/python3
"""Check that the Hermes checkout still carries ADR-008's single-owner start path.

`hermes update` finishes by checking out a release commit, so the checkout's *commits* are what
carry Odile's behaviours now (ADR-011 §3.4.5; `odile/v1.0.0` is the pin, and the three patch
artifacts are retired). An update that lands a tree without them silently reverts the behaviours
to the restart storm this ADR removed. Run this after every update:

    python3 deploy/hermes-gateway/check-takeover.py
    systemctl --user show hermes-gateway -p ExecStart     # still `… gateway run`, no flag
    hermes gateway ensure --json                          # state: ready

What it asserts:

* the lock-held start hook is in the checkout: the unit's own process is recognised (MainPID, not
  just an inherited INVOCATION_ID), it takes a provable foreign owner over, and an unprovable one
  exits 78 with `gateway_takeover_refused` — never 1, never a blind SIGTERM;
* the exit contract is intact: the transient exit is 75 and the permanent exit is 78 — the first
  stays in `gateway/restart.py`, the second moved to `hermes_constants.py` in v1.0.0 and is
  re-exported through `getattr`, so both homes are read — and the generated unit still installs
  `RestartForceExitStatus=<75>` and `RestartPreventExitStatus=<78>`; the tracked `restart.conf`
  sets `Restart=on-failure` and leaves those two lists to the base unit;
* a `hermes` client still starts a stopped unit that systemd marked `failed` — ADR-008 §4 state
  `S`: the probe must answer it with `start`, not with `service_failed`;
* the checkout's commits carry ADR-011 §3.3/§3.4's behaviours, by symbol: the supervised
  takeover helpers and the `drain_wait_s` replace path, `resume_after_restart`'s plan/settle, and
  the Kanban drain hand-off. A checkout that is present without them fails; the retired patch
  files are not consulted at all.

The checkout being absent is a skip, not a failure: a public clone of this repository has no
Hermes source tree, and `make check` must stay green there. Exit 0 = every check passed or was
skipped; 1 = the checkout does not carry the behaviour and the pin is wrong.
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from pathlib import Path

#: ADR-011 §3.4.5: what the pinned branch's commits must carry, as symbols in the files the
#: retired artifacts touched. A missing symbol is a failure, because the checkout is the pin.
BEHAVIOURS = {
    "supervised takeover": {
        "gateway/run_bootstrap.py": ("_start_gateway_take_over_host",
                                     "_refuse_supervised_takeover"),
        "hermes_cli/gateway.py": ("_gateway_mainpid_is_self",),
    },
    "resume_after_restart": {
        "cron/jobs.py": ("_plan_resume", "_settle_resume"),
    },
    "kanban drain hand-off": {
        "gateway/run_shutdown.py": ("_hand_off_kanban_turns",),
        "gateway/session_managed_worker.py": ("hand_off_kanban_turns", "kanban_turn_count"),
        "gateway/session_kanban.py": ("record_drain_handoff",),
    },
}

DEFAULT_CHECKOUT = "/root/.hermes/hermes-agent"
REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY = REPO_ROOT / "deploy" / "hermes-gateway"


class Report:
    """PASS/FAIL/SKIP lines with one exit status."""

    def __init__(self) -> None:
        self.failures = 0

    def ok(self, label: str, detail: str = "") -> None:
        print(f"PASS {label}" + (f" — {detail}" if detail else ""))

    def fail(self, label: str, detail: str) -> None:
        self.failures += 1
        print(f"FAIL {label} — {detail}")

    def skip(self, label: str, detail: str) -> None:
        print(f"SKIP {label} — {detail}")

    def check(self, label: str, condition: bool, detail: str) -> None:
        (self.ok if condition else self.fail)(label, detail)


def _functions(tree: ast.Module) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _names(node: ast.AST) -> set[str]:
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
    return found


def _strings(node: ast.AST) -> str:
    """Every string literal under ``node``, joined — f-string pieces included."""
    return "\n".join(
        child.value for child in ast.walk(node)
        if isinstance(child, ast.Constant) and isinstance(child.value, str)
    )


def _int_constant(tree: ast.Module, name: str) -> int | None:
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, int):
            return value.value
    return None


def check_behaviours(checkout: Path, report: Report) -> None:
    """Every behaviour the retired artifacts carried must be a symbol in the checkout."""
    for label, files in BEHAVIOURS.items():
        missing: list[str] = []
        for rel, names in files.items():
            path = checkout / rel
            if not path.is_file():
                missing.append(f"{rel} (file)")
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except SyntaxError as exc:
                missing.append(f"{rel} (does not parse: {exc})")
                continue
            functions = _functions(tree)
            missing.extend(f"{rel}::{name}" for name in names if name not in functions)
        report.check(f"behaviour: {label}", not missing,
                     ", ".join(missing) if missing
                     else ", ".join(f"{rel}::{name}" for rel, names in files.items() for name in names))


def check_commit(checkout: Path, report: Report) -> None:
    """Name the commit the checkout runs; that commit is the pin (ADR-011 §3.2)."""
    done = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True, text=True,
    )
    if done.returncode != 0:
        report.fail("commit", f"cannot read HEAD in {checkout}: {done.stderr.strip()}")
        return
    report.ok("commit", done.stdout.strip())


def check_restart_conf(report: Report) -> None:
    path = DEPLOY / "restart.conf"
    if not path.is_file():
        report.fail("restart.conf", f"{path} is missing")
        return
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    report.check("restart.conf parks a clean exit", "Restart=on-failure" in lines,
                 "Restart=on-failure" if "Restart=on-failure" in lines else "directive absent")
    overridden = [line for line in lines if line.startswith(
        ("RestartForceExitStatus=", "RestartPreventExitStatus="))]
    report.check("restart.conf leaves 75/78 to the base unit", not overridden,
                 "no RestartForce/PreventExitStatus" if not overridden else ", ".join(overridden))


def check_checkout(checkout: Path, report: Report) -> None:
    if not checkout.is_dir():
        report.skip("checkout", f"no Hermes checkout at {checkout} (public clone)")
        return

    cli_gateway = checkout / "hermes_cli" / "gateway.py"
    bootstrap = checkout / "gateway" / "run_bootstrap.py"
    restart = checkout / "gateway" / "restart.py"
    service_probe = checkout / "hermes_cli" / "gateway_runtime_service.py"

    for path in (cli_gateway, bootstrap, restart, service_probe):
        if not path.is_file():
            report.fail("checkout files", f"{path} is missing (a partial checkout?)")
            return

    cli_text = cli_gateway.read_text(encoding="utf-8")
    cli_tree = ast.parse(cli_text, filename=str(cli_gateway))
    cli_functions = _functions(cli_tree)
    hook = cli_functions.get("_gateway_mainpid_is_self")
    report.check("hook: the unit's own process is recognised", hook is not None,
                 "hermes_cli/gateway.py::_gateway_mainpid_is_self" if hook is not None
                 else "function absent")
    attach = cli_functions.get("_attach_to_host_gateway_or_guard")
    uses_hook = attach is not None and "_gateway_mainpid_is_self" in _names(attach)
    report.check("hook: a supervised ATTACH becomes a takeover", uses_hook,
                 "guarded by _gateway_mainpid_is_self" if uses_hook
                 else "the ATTACH branch does not consult _gateway_mainpid_is_self")
    contract_in_unit = ("RestartForceExitStatus=" in cli_text
                        and "RestartPreventExitStatus=" in cli_text)
    report.check("exit contract: the generated unit installs the 75/78 lists", contract_in_unit,
                 "RestartForceExitStatus=…/RestartPreventExitStatus=…" if contract_in_unit
                 else "the unit template lost its restart lists")

    boot_text = bootstrap.read_text(encoding="utf-8")
    boot_tree = ast.parse(boot_text, filename=str(bootstrap))
    boot_functions = _functions(boot_tree)
    refused = boot_functions.get("_refuse_supervised_takeover")
    refused_ok = refused is not None and "gateway_takeover_refused" in _strings(refused)
    report.check("hook: an unprovable owner exits 78 (`gateway_takeover_refused`)", refused_ok,
                 "gateway/run_bootstrap.py::_refuse_supervised_takeover" if refused_ok
                 else "the refusal helper or its journal token is absent")
    takeover = boot_functions.get("_start_gateway_take_over_host")
    report.check("hook: a supervised start takes the host over", takeover is not None,
                 "gateway/run_bootstrap.py::_start_gateway_take_over_host" if takeover is not None
                 else "function absent")
    runtime = boot_functions.get("_start_gateway_runtime")
    wired = runtime is not None and "_start_gateway_take_over_host" in _names(runtime)
    report.check("hook: the start path calls it", wired,
                 "start_gateway's host decision and duplicate guard" if wired
                 else "the start path never calls the takeover")
    replace = boot_functions.get("_start_gateway_replace_existing_instance")
    drain_wait = bool(replace is not None and (
        (replace.args.kwonlyargs and any(a.arg == "drain_wait_s" for a in replace.args.kwonlyargs))
        or any(a.arg == "drain_wait_s" for a in replace.args.args)))
    report.check("hook: the takeover waits the owner's drain", drain_wait,
                 "drain_wait_s parameter" if drain_wait else "no drain_wait_s on the replace path")

    restart_tree = ast.parse(restart.read_text(encoding="utf-8"), filename=str(restart))
    transient = _int_constant(restart_tree, "GATEWAY_SERVICE_RESTART_EXIT_CODE")
    permanent = _int_constant(restart_tree, "GATEWAY_FATAL_CONFIG_EXIT_CODE")
    # v1.0.0 moved the permanent exit into `hermes_constants` and re-exports it here through
    # `getattr(..., 78)`, so the restart module no longer holds an int literal. Follow the move
    # rather than fail a pin that carries the contract.
    moved = checkout / "hermes_constants.py"
    if permanent is None and moved.is_file():
        moved_tree = ast.parse(moved.read_text(encoding="utf-8"), filename=str(moved))
        permanent = _int_constant(moved_tree, "GATEWAY_FATAL_CONFIG_EXIT_CODE")
    report.check("exit contract: 75 is transient, 78 is permanent",
                 transient == 75 and permanent == 78,
                 f"GATEWAY_SERVICE_RESTART_EXIT_CODE={transient}, "
                 f"GATEWAY_FATAL_CONFIG_EXIT_CODE={permanent}")

    # ADR-008 §4 state S: a stopped unit that systemd marked `failed` (its last life was killed on
    # the way out, e.g. the 360 s shutdown watchdog) is still the unit a client must start. A probe
    # that refuses it answers `service_failed` and starts nothing, and the host stays without a
    # gateway — the state the check exists to catch after an update.
    probe_tree = ast.parse(service_probe.read_text(encoding="utf-8"), filename=str(service_probe))
    systemd = _functions(probe_tree).get("_systemd")
    refuses_failed = systemd is not None and "service_failed" in _strings(systemd)
    startable = systemd is not None and any(
        isinstance(node, ast.Compare)
        and any(isinstance(op, ast.NotIn) for op in node.ops)
        and any(isinstance(side, ast.Set) and "failed" in _strings(side) for side in node.comparators)
        for node in ast.walk(systemd)
    )
    report.check("cli: a failed unit is started, not refused", startable and not refuses_failed,
                 "gateway_runtime_service.py::_systemd — failed is startable"
                 if startable and not refuses_failed else
                 "service_failed refusal is back" if refuses_failed else
                 "the running flag no longer treats failed as stopped")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--checkout", default=DEFAULT_CHECKOUT,
                        help=f"Hermes checkout to inspect (default: {DEFAULT_CHECKOUT})")
    parser.add_argument("--repo", default=str(REPO_ROOT),
                        help="this repository's root (default: the script's own)")
    args = parser.parse_args(argv)

    global DEPLOY
    DEPLOY = Path(args.repo).resolve() / "deploy" / "hermes-gateway"
    checkout = Path(args.checkout).expanduser()

    report = Report()
    check_restart_conf(report)
    check_checkout(checkout, report)
    if checkout.is_dir():
        check_commit(checkout, report)
        check_behaviours(checkout, report)
    else:
        print(f"SKIP behaviours — resume_after_restart, the drain hand-off and the takeover are "
              f"asserted only against a checkout ({', '.join(BEHAVIOURS)})")
    if report.failures:
        print(f"\n{report.failures} check(s) failed — the checkout does not carry ADR-011's "
              f"behaviours; the pin (the branch's commits) is wrong.")
        return 1
    print("\nok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
