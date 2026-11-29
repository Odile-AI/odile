#!/usr/bin/python3
"""The gateway dead-man for HQ (ODL-972).

Every minute a *system* timer runs this script outside the gateway: outside its
cgroup, outside its user manager, and outside the Hermes code path.  It asks one
question — **does any gateway serve this host?** — from three independent
signals, and acts only when all three say no:

  * **unit** — ``systemctl --user show hermes-gateway`` reports
    ``ActiveState=inactive`` or ``failed`` (not ``active``/``activating``/
    ``deactivating``);
  * **process** — no process serves ``gateway run`` (argv-adjacent tokens, the
    strict form of ``pgrep -af '[g]ateway run'``);
  * **answer** — the CLI's own read-only discovery, ``discover_gateway_endpoint``,
    returns ``absent``; any owner state (``ready``/``starting``/``draining``) is
    an owner.  The discovery does not change the gateway's state, but it opens
    ``<home>/gateway.lock`` with ``r+`` (a non-blocking flock to tell a
    reservation from an absence, and the 0644→0600 upgrade for an old home), so
    this unit grants write to exactly ``/root/.hermes`` and
    ``/root/.local/state/hermes`` and keeps the rest of ``/root`` read-only.
    Measured 2026-11-29: without that grant the probe raised
    ``OSError [Errno 30] Read-only file system`` and answered ``inaccessible``
    on every tick, so a zero-owner host never left ``ambiguous``.

When all three hold the script starts ``hermes-gateway.service`` — the only way
a gateway starts on this host (ADR-008 §3.1) — and records the attempt.  It
never restarts a live unit, never touches a console owner, and its normal action
is **nothing**.  That is the difference from the alternative ADR-008 §5 rejects
("a timer that starts the unit every N minutes"): this timer is a dead-man, not
a second supervisor.

The page is a dead-man too.  While a gateway serves, the script pings a
Healthchecks.io check (``/etc/odile-deadman/gateway.ping``, mode 0600 root,
through ``/usr/local/sbin/odile-deadman-ping gateway``); while it does not, the
ping stops and the check's silence emails Savio.  The paging path holds no
Matrix token on HQ and does not depend on the gateway, Hermes, or this script.

Why it exists — measured 2026-11-28/29: the unit parked at 22:06:11 on a
refused takeover (exit 78), the console owner that had been serving died at
22:16, and nothing served until a root SSH start at 2026-11-29T12:43:16Z — 14 h
37 m.  Eight live card runs were lost, the 00/03/06/09 pulses never fired, and
the off-host watcher could not see the gateway because it probes
``https://odile.fyi/health`` (``odile.service``), which stayed 200.

The contract in one sentence: **a host with zero owners returns to one owner
within fifteen minutes without a human, a live unit or console owner is left
untouched, and a loss the script cannot repair reaches Savio.**

    gateway-deadman.py            # one tick (the timer runs this)
    gateway-deadman.py --dry-run  # observe, print the decision; start/send/write nothing
    gateway-deadman.py --status   # print the state file as JSON
    gateway-deadman.py --probe    # print the three signals, the verdict and the lock view
    gateway-deadman.py --self-check  # exit 1 when the probe's lock is not writable here

A planned stop of the gateway is marked by creating
``/etc/odile-gateway-deadman/hold`` (any content); the script then leaves the
unit alone and keeps paging "alive".  Remove the file to resume supervision.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

DEFAULT_STATE = Path("/var/lib/odile-gateway-deadman/state.json")
DEFAULT_LOCK = Path("/var/lib/odile-gateway-deadman/lock")
DEFAULT_HOLD = Path("/etc/odile-gateway-deadman/hold")

DEFAULTS: dict = {
    "unit": "hermes-gateway.service",
    "hermes_home": "/root/.hermes",
    "checkout": "/root/.hermes/hermes-agent",
    "state_file": str(DEFAULT_STATE),
    "lock_file": str(DEFAULT_LOCK),
    "hold_file": str(DEFAULT_HOLD),
    "ping_command": ["/usr/local/sbin/odile-deadman-ping", "gateway"],
    "confirmations": 2,
    "retry_interval_s": 300,
    "max_attempts": 3,
    "systemctl_timeout_s": 30,
    "start_timeout_s": 120,
    "probe_timeout_s": 2.0,
    "ping_timeout_s": 20,
}

STATE_DEFAULTS: dict = {
    "schema": 1,
    "last_tick_at": None,
    "ticks_total": 0,
    "last_classification": None,
    "zero_owner_since": None,
    "zero_owner_epoch": None,
    "zero_owner_ticks": 0,
    "attempts": 0,
    "starts_total": 0,
    "last_start_at": None,
    "last_start_epoch": None,
    "last_start_result": None,
    "last_recovered_at": None,
    "last_error": None,
    "last_ping_at": None,
    "last_ping_ok": None,
    "last_ping_error": None,
}

# The classification of one tick.  Only ZERO_OWNER ever starts anything.
HELD = "held"
OWNED = "owned"
SUPERVISED = "supervised"
UPDATING = "updating"
ZERO_OWNER = "zero-owner"
AMBIGUOUS = "ambiguous"

# Discovery states that name an owner the CLI can attach to.
OWNER_STATES = frozenset({"ready", "starting", "draining"})
# Discovery states that mean "no owner": exactly the one the dead-man repairs.
# `inaccessible`, `incompatible` and `conflict` describe an owner that refuses
# or a version it cannot use: a human repair, so the dead-man only pages.
ABSENT_STATE = "absent"


def iso(epoch: float) -> str:
    """UTC, second precision — the format every journal line and state value uses."""
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_config(path: Path | None) -> dict:
    config = dict(DEFAULTS)
    if path is not None:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"{path} is not a JSON object")
        config.update(value)
    config["confirmations"] = max(1, int(config["confirmations"]))
    config["retry_interval_s"] = max(0, int(config["retry_interval_s"]))
    config["max_attempts"] = max(1, int(config["max_attempts"]))
    return config


def load_state(path: Path) -> dict:
    state = dict(STATE_DEFAULTS)
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return state
    try:
        value = json.loads(text)
    except ValueError:
        # A torn or hand-edited state file must not stop the dead-man.  Keep the
        # bytes for the next reader and start from defaults; the worst case is a
        # fresh two-tick confirmation before the next start.
        broken = Path(str(path) + f".corrupt-{int(time.time())}")
        Path(path).replace(broken)
        print(f"state {path} was not JSON; moved to {broken}", file=sys.stderr)
        return state
    if not isinstance(value, dict):
        return state
    state.update(value)
    return state


def save_state(path: Path, state: dict) -> None:
    """Atomic replace: a crash leaves the old bytes, never half a JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@dataclass(frozen=True)
class Process:
    pid: int
    argv: tuple[str, ...]

    def display(self) -> str:
        return " ".join(self.argv)[:200]


@dataclass(frozen=True)
class UnitObservation:
    active_state: str = ""
    sub_state: str = ""
    main_pid: int = 0
    result: str = ""
    exec_main_status: str = ""
    error: str = ""

    @property
    def active(self) -> bool:
        """Anything systemd is doing with the unit other than "stopped".

        `inactive` and `failed` are the two stopped states; `activating`,
        `deactivating`, `reloading` and the rest are transitions the dead-man
        must not interrupt — systemd is already supervising them.
        """
        if self.error:
            return False
        return self.active_state not in ("inactive", "failed", "")


@dataclass(frozen=True)
class Observation:
    unit: UnitObservation
    processes: tuple[Process, ...] = ()
    probe: str = "unknown"
    probe_error: str = ""
    hold: bool = False
    update: bool = False


def user_manager_env() -> dict[str, str]:
    """The environment `systemctl --user` needs when run from a system unit."""
    env = dict(os.environ)
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env["XDG_RUNTIME_DIR"] = runtime
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    return env


def observe_unit(config: dict) -> UnitObservation:
    command = [
        "systemctl", "--user", "show", str(config["unit"]),
        "-p", "ActiveState", "-p", "SubState", "-p", "MainPID",
        "-p", "Result", "-p", "ExecMainStatus",
    ]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True,
            timeout=int(config["systemctl_timeout_s"]), env=user_manager_env(), check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return UnitObservation(error=f"systemctl did not run: {error}"[:300])
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip() or f"exit {done.returncode}"
        return UnitObservation(error=detail[:300])
    props = {}
    for line in done.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            props[key.strip()] = value.strip()
    try:
        main_pid = int(props.get("MainPID") or 0)
    except ValueError:
        main_pid = 0
    return UnitObservation(
        active_state=props.get("ActiveState", ""),
        sub_state=props.get("SubState", ""),
        main_pid=main_pid,
        result=props.get("Result", ""),
        exec_main_status=props.get("ExecMainStatus", ""),
    )


def scan_gateway_processes(proc: Path = Path("/proc")) -> tuple[Process, ...]:
    """Every process whose argv carries the two adjacent tokens ``gateway run``.

    The strict form of ``pgrep -af '[g]ateway run'``: a shell that merely greps
    for the string passes ``[g]ateway run`` as one token and is not an owner; a
    console ``hermes -p default gateway run --quiet`` and the unit's own
    ``… -c <bootstrap> gateway run`` are.  This scan is the authority that a
    second gateway cannot appear: the dead-man starts the unit only when it finds
    none.
    """
    found: list[Process] = []
    own = os.getpid()
    try:
        entries = os.scandir(proc)
    except OSError:
        return ()
    with entries:
        for entry in entries:
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid == own:
                continue
            try:
                raw = Path(entry.path, "cmdline").read_bytes()
            except OSError:
                continue
            argv = tuple(part for part in raw.decode("utf-8", "replace").split("\0") if part)
            if any(argv[index] == "gateway" and argv[index + 1] == "run"
                   for index in range(len(argv) - 1)):
                found.append(Process(pid=pid, argv=argv))
    return tuple(found)


def probe_gateway(config: dict) -> tuple[str, str]:
    """The CLI's own read-only discovery: does an owner answer this home?

    Returns ``(state, error)``.  A checkout that cannot be imported is
    ``unknown`` — not an answer — so the dead-man never starts a unit on a
    probe it could not run (the process scan still proves there is no gateway).
    """
    checkout = str(config["checkout"])
    if checkout not in sys.path:
        sys.path.insert(0, checkout)
    try:
        from hermes_cli.gateway_runtime import discover_gateway_endpoint
    except Exception as error:  # noqa: BLE001 - any import failure is "unknown"
        return "unknown", f"import {checkout}: {error}"[:300]
    try:
        discovery = discover_gateway_endpoint(str(config["hermes_home"]),
                                              timeout=float(config["probe_timeout_s"]))
    except Exception as error:  # noqa: BLE001 - keep the tick alive; log the reason
        return "unknown", f"discovery: {error}"[:300]
    state = str(getattr(discovery, "state", "") or "unknown")
    reason = str(getattr(discovery, "reason_code", "") or "")
    return state, reason


def lock_view(config: dict, access_fn: Callable[[str, int], bool] = os.access) -> dict:
    """What this unit's filesystem view says about the lock discovery opens.

    ``discover_gateway_endpoint`` opens ``<home>/gateway.lock`` with ``r+`` to
    probe the reservation, so a read-only home makes it answer ``inaccessible``
    for every host — a silent dead end.  The tick line and ``--probe`` print
    this view, and ``--self-check`` refuses the tick when it is not writable.
    """
    lock = Path(str(config["hermes_home"])) / "gateway.lock"
    try:
        node = lock.lstat()
    except OSError:
        return {"path": str(lock), "exists": False, "mode": None, "writable": None}
    return {
        "path": str(lock),
        "exists": True,
        "mode": f"{stat.S_IMODE(node.st_mode):04o}",
        "writable": bool(access_fn(str(lock), os.W_OK)),
    }


def self_check(config: dict,
               access_fn: Callable[[str, int], bool] = os.access) -> tuple[int, str]:
    """The canary: a probe that cannot answer must fail the tick, not go quiet.

    Runs as ``ExecStartPre``.  A fresh home has no lock and is fine; a lock that
    exists but is not writable in this unit's filesystem view (``ProtectHome=``
    or ``ProtectSystem=`` too tight, an immutable file, a foreign owner) makes
    ``_is_gateway_runtime_lock_active_strict`` raise and discovery answer
    ``inaccessible`` forever, which would leave every zero-owner host
    ``ambiguous``.  A failing pre-start stops the Healthchecks ping, so the
    silence pages Savio within five minutes, and names the unit in
    ``systemctl --failed``.
    """
    view = lock_view(config, access_fn)
    if not view["exists"]:
        return 0, f"self-check ok: no {view['path']} yet (a fresh home reads `absent`)"
    if not view["writable"]:
        return 1, (
            f"self-check failed: {view['path']} exists (mode {view['mode']}) but is not writable "
            "in this unit's filesystem view; the CLI's discovery opens it r+ and would answer "
            "`inaccessible` on every tick. Grant ReadWritePaths= for the gateway home."
        )
    return 0, f"self-check ok: {view['path']} writable (mode {view['mode']})"


def probe_report(config: dict, stream=sys.stdout) -> int:
    """One tick's observation, printed: no lock, no state write, no start, no ping."""
    observation = observe(config)
    classification = classify(observation)
    state = load_state(Path(str(config["state_file"])))
    _, action = apply_tick(state, classification, time.time(), config)
    unit = observation.unit
    report = {
        "classification": classification,
        "action_would_be": action,
        "unit": {
            "active_state": unit.active_state,
            "sub_state": unit.sub_state,
            "main_pid": unit.main_pid,
            "result": unit.result,
            "exec_main_status": unit.exec_main_status,
            "error": unit.error or None,
        },
        "processes": [{"pid": process.pid, "argv": process.display()}
                      for process in observation.processes],
        "probe": observation.probe,
        "probe_reason": observation.probe_error or None,
        "update": observation.update,
        "hold": observation.hold,
        "lock": lock_view(config),
    }
    print(json.dumps(report, indent=1), file=stream)
    return 0


def update_owns_install(config: dict) -> tuple[bool, str]:
    """`hermes update` is mid-flight: its marker or its checkout lock is live.

    An update stops or drains the gateway on purpose and starts it again when
    the new checkout is in place.  A dead-man that started the unit here would
    run `gateway run` against a half-written tree; the CLI's own fence
    (`hermes_cli.update_lock.update_in_progress`) is the authority, read-only
    and the same one every launcher consults.
    """
    checkout = str(config["checkout"])
    if checkout not in sys.path:
        sys.path.insert(0, checkout)
    try:
        from hermes_cli.update_lock import update_in_progress
        return bool(update_in_progress(checkout)), ""
    except Exception as error:  # noqa: BLE001 - an unreadable fence is reported, not fatal
        return False, f"update fence: {error}"[:300]


def observe(config: dict) -> Observation:
    unit = observe_unit(config)
    processes = scan_gateway_processes()
    hold = Path(str(config["hold_file"])).exists()
    if hold:
        # A held host is deliberately stopped: no probe (which may be absent)
        # and no start.  The classification below decides.
        return Observation(unit=unit, processes=processes, probe="held", hold=True)
    updating, update_error = update_owns_install(config)
    probe, probe_error = probe_gateway(config)
    if update_error and not probe_error:
        probe_error = update_error
    return Observation(unit=unit, processes=processes, probe=probe,
                       probe_error=probe_error, update=updating)


def classify(observation: Observation) -> str:
    """One word for the host, decided from the three independent signals.

    The order is the safety: an owner by *any* signal wins.  ``zero-owner`` is
    the only classification that may start the unit, and it requires the unit to
    be stopped, no ``gateway run`` process, and the CLI's discovery to answer
    ``absent``.  ``ambiguous`` is "no unit and no process, but the answer probe
    could not prove absence" — left to a human, and its silence pages Savio.
    """
    if observation.hold:
        return HELD
    if observation.processes:
        return OWNED
    if observation.unit.active:
        return SUPERVISED
    if observation.update:
        # An update owns the install: it stopped the gateway on purpose and
        # will start it again with the new checkout.  Do not race it.
        return UPDATING
    if observation.unit.error:
        return AMBIGUOUS
    if observation.probe in OWNER_STATES:
        return OWNED
    if observation.probe == ABSENT_STATE:
        return ZERO_OWNER
    return AMBIGUOUS


def pings_dead_man(classification: str) -> bool:
    """The page is the *absence* of a ping; only a proven loss stops it.

    A held host is deliberately stopped and still pings, so a forgotten hold
    hides a real loss — the price of an explicit operator hold.  An ambiguous
    host stops pinging on purpose: the check has lost the ability to prove a
    gateway serves, and that is exactly what Savio must hear about.
    """
    return classification in (OWNED, SUPERVISED, HELD, UPDATING)


def apply_tick(state: dict, classification: str, now: float, config: dict) -> tuple[dict, str | None]:
    """Fold one classification into the state and decide the action.

    Pure: no clock, no subprocess, no disk.  The returned action is ``start``
    only when the zero-owner window has been confirmed and the retry budget is
    free; ``recovered`` is a journal note, not a network action.
    """
    new = dict(state)
    new["last_tick_at"] = iso(now)
    new["ticks_total"] = int(new.get("ticks_total") or 0) + 1
    new["last_classification"] = classification

    if classification in (OWNED, HELD, UPDATING):
        had_window = bool(new.get("zero_owner_since"))
        new["zero_owner_since"] = None
        new["zero_owner_epoch"] = None
        new["zero_owner_ticks"] = 0
        new["attempts"] = 0
        new["last_error"] = None
        if had_window:
            new["last_recovered_at"] = iso(now)
            return new, "recovered"
        return new, None

    if classification == SUPERVISED:
        # systemd is between states (or owns a process the scan did not name).
        # Keep any zero-owner window open: a unit that parks again is the same
        # outage, and its attempt budget must not reset on a transient start.
        return new, None

    if classification == AMBIGUOUS:
        # No unit and no process, but nothing proves the owner absent.  Do not
        # start; keep the window so the page spans the whole gap.
        return new, None

    # ZERO_OWNER
    if not new.get("zero_owner_since"):
        new["zero_owner_since"] = iso(now)
        new["zero_owner_epoch"] = int(now)
        new["zero_owner_ticks"] = 1
        new["attempts"] = 0
    else:
        new["zero_owner_ticks"] = int(new.get("zero_owner_ticks") or 0) + 1

    if int(new["zero_owner_ticks"]) < int(config["confirmations"]):
        return new, None
    attempts = int(new.get("attempts") or 0)
    if attempts >= int(config["max_attempts"]):
        return new, None
    last_start = new.get("last_start_epoch")
    # The retry interval spaces *retries* within one outage; the first attempt
    # of a new outage starts as soon as the second tick confirms it, even if the
    # previous outage's last attempt was a moment ago.
    if attempts and last_start and now - int(last_start) < int(config["retry_interval_s"]):
        return new, None
    new["attempts"] = attempts + 1
    new["last_start_epoch"] = int(now)
    new["last_start_at"] = iso(now)
    return new, "start"


def start_unit(config: dict) -> tuple[bool, str]:
    """Start the installed user unit — the only way a gateway starts (ADR-008 §3.1)."""
    command = ["systemctl", "--user", "start", str(config["unit"])]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True,
            timeout=int(config["start_timeout_s"]), env=user_manager_env(), check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"systemctl did not run: {error}"[:300]
    if done.returncode == 0:
        return True, ""
    detail = (done.stderr or done.stdout).strip() or f"exit {done.returncode}"
    return False, detail[:300]


def ping_dead_man(config: dict) -> tuple[bool, str]:
    """One HTTPS ping through the existing helper; silence is the alarm."""
    command = [str(part) for part in config["ping_command"]]
    if not Path(command[0]).is_file():
        return False, f"missing {command[0]}"
    try:
        done = subprocess.run(
            command, capture_output=True, text=True,
            timeout=int(config["ping_timeout_s"]), check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"ping did not run: {error}"[:300]
    if done.returncode == 0:
        return True, ""
    return False, ((done.stderr or done.stdout).strip() or f"exit {done.returncode}")[:300]


def describe(observation: Observation, state: dict, config: dict, action: str | None) -> str:
    unit = observation.unit
    parts = [iso(time.time()) if not state.get("last_tick_at") else str(state["last_tick_at"])]
    parts.append(state.get("last_classification") or "unknown")
    unit_text = unit.active_state or "error"
    if unit.sub_state:
        unit_text += f"/{unit.sub_state}"
    if unit.result:
        unit_text += f"/{unit.result}"
    if unit.exec_main_status and unit.exec_main_status != "0":
        unit_text += f"/{unit.exec_main_status}"
    parts.append(f"unit={unit_text}")
    parts.append(f"main_pid={unit.main_pid}")
    parts.append(f"procs={len(observation.processes)}")
    parts.append(f"probe={observation.probe}")
    if observation.processes:
        parts.append("pids=" + ",".join(str(process.pid) for process in observation.processes))
    if int(state.get("zero_owner_ticks") or 0):
        parts.append(f"zero_owner={state['zero_owner_since']}")
        parts.append(f"confirm={state['zero_owner_ticks']}/{config['confirmations']}")
        parts.append(f"attempts={state.get('attempts') or 0}/{config['max_attempts']}")
    if observation.probe_error:
        parts.append(f"probe_reason={json.dumps(observation.probe_error)}")
    if (not observation.hold and not observation.unit.active
            and observation.probe not in OWNER_STATES):
        # The one token that names the 2026-11-29 drill failure: a lock this
        # unit cannot open r+ makes discovery answer `inaccessible` for ever.
        view = lock_view(config)
        if not view["exists"]:
            parts.append("lock=none")
        else:
            parts.append(f"lock={view['mode']}/{'rw' if view['writable'] else 'ro'}")
    if unit.error:
        parts.append(f"unit_error={json.dumps(unit.error)}")
    if state.get("last_error"):
        parts.append(f"last_error={json.dumps(state['last_error'])}")
    if state.get("last_start_result"):
        parts.append(f"start={json.dumps(state['last_start_result'])}")
    if observation.update:
        parts.append("update=yes")
    if state.get("last_ping_ok") is False:
        parts.append(f"ping={json.dumps(state.get('last_ping_error') or 'failed')}")
    if action:
        parts.append(f"action={action}")
    return " ".join(parts)


def run_once(
    config: dict,
    state_path: Path,
    *,
    observe_fn: Callable[[dict], Observation] = observe,
    start_fn: Callable[[dict], tuple[bool, str]] = start_unit,
    ping_fn: Callable[[dict], tuple[bool, str]] = ping_dead_man,
    now: float | None = None,
    dry_run: bool = False,
    stream=sys.stdout,
) -> dict:
    state = load_state(state_path)
    moment = time.time() if now is None else now
    observation = observe_fn(config)
    classification = classify(observation)
    new_state, action = apply_tick(state, classification, moment, config)
    started: tuple[bool, str] | None = None
    pinged: tuple[bool, str] | None = None

    if action == "start" and not dry_run:
        started = start_fn(config)
        new_state["last_start_result"] = "ok" if started[0] else f"failed: {started[1]}"
        if started[0]:
            new_state["starts_total"] = int(new_state.get("starts_total") or 0) + 1
        else:
            new_state["last_error"] = started[1]

    if pings_dead_man(classification) and not dry_run:
        pinged = ping_fn(config)
        new_state["last_ping_ok"] = pinged[0]
        if pinged[0]:
            new_state["last_ping_at"] = iso(moment)
            new_state["last_ping_error"] = None
        else:
            new_state["last_ping_error"] = pinged[1]

    if not dry_run:
        save_state(state_path, new_state)

    # A steady, owned host is silent; a change, a loss, a held host and an
    # ambiguous one each write one line.  The Healthchecks ping is the proof a
    # silent tick ran.
    if classification != OWNED or action or int(new_state.get("zero_owner_ticks") or 0):
        print(describe(observation, new_state, config, action), file=stream)
        if dry_run and action == "start":
            print(f"DRY-RUN would run: systemctl --user start {config['unit']}", file=stream)

    return {
        "state": new_state,
        "observation": observation,
        "classification": classification,
        "action": action,
        "started": started,
        "pinged": pinged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The gateway dead-man for HQ (ODL-972)")
    parser.add_argument("--config", default=None, help="JSON config overlay (optional)")
    parser.add_argument("--state", default=None, help="override the state file")
    parser.add_argument("--hold", default=None, help="override the hold marker path")
    parser.add_argument("--unit", default=None, help="override the user unit name")
    parser.add_argument("--dry-run", action="store_true", help="observe and print; start/send/write nothing")
    parser.add_argument("--scan", action="store_true",
                        help="print the strict argv-adjacent `gateway run` scan as JSON and exit")
    parser.add_argument("--status", action="store_true", help="print the state file and exit")
    parser.add_argument("--self-check", action="store_true",
                        help="fail when the lock discovery opens is not writable in this sandbox")
    parser.add_argument("--probe", action="store_true",
                        help="print the three signals, the lock view and the decision; change nothing")
    args = parser.parse_args(argv)

    if args.scan:
        found = scan_gateway_processes()
        print(json.dumps([{"pid": process.pid, "argv": " ".join(process.argv)}
                          for process in found], indent=1))
        return 0

    try:
        config = load_config(Path(args.config) if args.config else None)
    except (OSError, ValueError) as error:
        print(f"config error: {error}", file=sys.stderr)
        return 2
    if args.hold:
        config["hold_file"] = args.hold
    if args.unit:
        config["unit"] = args.unit
    state_path = Path(args.state or config["state_file"])
    lock_path = Path(config["lock_file"])

    if args.status:
        print(json.dumps(load_state(state_path), indent=1, sort_keys=True))
        return 0

    if args.self_check:
        code, message = self_check(config)
        print(message, file=sys.stdout if code == 0 else sys.stderr)
        return code

    if args.probe:
        return probe_report(config)

    lock_handle = None
    if not args.dry_run:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_handle = open(lock_path, "a+", encoding="utf-8")  # noqa: SIM115 - held for the tick
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("locked: another tick is running", file=sys.stderr)
            return 0

    try:
        run_once(config, state_path, dry_run=args.dry_run)
    except OSError as error:
        print(f"state error: {error}", file=sys.stderr)
        return 3
    finally:
        if lock_handle is not None:
            lock_handle.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
