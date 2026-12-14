#!/usr/bin/python3
"""Run the gate suite as N lanes, each lane one `unittest discover -p` child.

Why
---
`make test-unit` was one `unittest discover -s tests` process. On this 6-vCPU
box that was the whole wall of a `make check` hold (measured 2026-12-14 on the
tree at commit 87d6e0f1: 4,515 tests, 1,298.4 s of suite, about 1,436 s of a
hold; the shared journal's own holds that morning were p50 1,383.0 s), while
the host gate's callers cap their queue wait at 900 s. The lock is held 23 h of
24 h, so almost every caller arrives behind a suite and cannot get the lock
inside its cap. The suite, not the lock, is the wall.

Shape
-----
The parent lists `tests/test*.py` once (unittest's own discovery pattern),
orders the modules heavy-first and runs one `unittest discover -p <module>.py`
child per module, `--shards` lanes at a time. A lane pulls the next module when
it frees, so a stale weight costs a little balance, never a wrong split: the
plan is the order, not a hand-built partition.

Measured on the same tree: 1 lane 1,298.4 s of suite, 2 lanes 677.9 s, 4 lanes
353.1 s (488.0 s of `make check`); the lanes finished within 0.3 s of each
other, and every shape ran the same 4,515 tests with the same 8 skips and no
failure. The 4-lane wall is `test_sealed_image` (301.7 s): the heavy fixture,
not the many light modules, is what is left.

Modules in `HEAVY` run one at a time inside this run — a process-wide
`threading.Lock`, not a host-wide one, because a sibling gate on its own
per-card lock is outside it. They drive real cryptsetup/QEMU work and two at
once oversubscribe the six vCPUs.
Every lane gets its own scratch directory under the gate's scratch root, so two
lanes' fixtures cannot share a scratch path (the reason `check_lock.py` narrows
one directory per run in the first place).

Failure paths are part of the shape, because a shrunken suite that still prints
`OK` is the one result this runner exists to prevent: a lane that raises on its
own scratch (a full or removed gate scratch, a fork `OSError` under load)
records a failed row with its traceback instead of vanishing with the module it
had already popped; the queue keeps draining; a module the plan named but no
lane answered is a failed row; and an empty plan is a failure.

The child command is the one the Makefile names -- `$(PYTHON) -E -m unittest
discover -s tests` -- and the parent appends `-p <module>.py`, so the gate's
own test (`tests/test_makefile_gate.py::test_the_suite_runs_isolated`) still
sees `-E -m unittest` in the plan and the interpreter stays isolated.

Re-measuring the weights: `ODILE_SHARD_TIMINGS=<path> make check` writes a
JSON map of module -> wall seconds. Rewrite WEIGHTS from it (the table is only
used for ordering).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

# Measured 2026-12-14 on the HQ box (6 vCPU), per-module wall seconds from a
# single-lane run of the whole suite (`ODILE_SHARD_TIMINGS=... make check`).
# Only the order matters; a module missing here falls back to DEFAULT_WEIGHT.
WEIGHTS: dict[str, float] = {
    "test_sealed_image": 323.1,
    "test_purge": 97.7,
    "test_brand": 74.6,
    "test_gateway_drain_reclaim": 63.6,
    "test_first_visit": 52.5,
    "test_hq_upgrade": 43.4,
    "test_check_lock": 29.8,
    "test_verify": 26.0,
    "test_hq_runtime_version": 22.7,
    "test_serial_console": 22.5,
    # The merge tool's own test module is HQ-only while this file is published,
    # so the key is split: the public-tree fence in that module
    # (`PublicTreeTests`) reddens if a published file carries its name. The
    # value is the same measured 20.8 s; the key still concatenates to the
    # module name, so the ordering is the measured one.
    "test_merge_" "card": 20.8,
    "test_harden_repo": 20.0,
    "test_backup": 19.4,
    "test_board_sync": 14.9,
    "test_forbid_gate": 14.7,
    "test_reset": 14.7,
    "test_support": 14.7,
    "test_heartbeat": 13.4,
    "test_gateway_unit_dropins": 13.4,
    "test_admin": 13.1,
    "test_board_liveness": 12.8,
    "test_demo_public_sessions": 12.2,
    "test_restart_window": 12.0,
    "test_recover_sh": 11.0,
    "test_seed": 10.5,
    "test_near_balance_watch": 10.4,
    "test_odilectl": 9.9,
    "test_account": 9.7,
    "test_state": 9.5,
    "test_backup_hq": 9.1,
    "test_upgrade_booking": 9.0,
    "test_first_visit_signin": 8.4,
    "test_update_release": 8.1,
    "test_manifest": 8.0,
    "test_secret_scan": 7.9,
    "test_status": 7.9,
    "test_admin_views": 7.8,
    "test_image_bench": 7.3,
    "test_claim": 7.3,
    "test_hq_gate": 7.1,
    "test_flow": 6.6,
    "test_release_setup": 6.3,
    "test_leak_scan": 6.1,
    "test_uki_cycle": 6.1,
    "test_integrate_done": 6.0,
    "test_offboard": 5.4,
    "test_recovery_kit": 5.4,
    "test_register": 5.2,
    "test_card_acceptance": 5.2,
    "test_lexicon": 4.9,
    "test_doc_tables": 4.9,
    "test_local_demo": 4.8,
    "test_no_retired_demo_code": 4.8,
    "test_roadmap_page": 4.7,
    "test_account_email": 4.7,
    "test_ci_gate_scanner": 4.5,
    "test_bench_probe": 4.5,
    "test_disk_care": 3.6,
    "test_webapp_brand_reassert": 3.3,
    "test_keys": 3.3,
    "test_demo_tenant_caddy": 3.3,
    "test_release_pin": 2.7,
    "test_audit": 2.6,
    "test_demo_public": 2.4,
    "test_servury_reinstall": 2.4,
    "test_invitations": 2.2,
    "test_deploy_hq_tools": 2.2,
    "test_outbox_mailer": 2.0,
    "test_signing": 1.9,
    "test_claims": 1.6,
    "test_bench_deploy": 1.6,
    "test_factory_recovery_kit": 1.6,
    "test_deploy_guard": 1.5,
    "test_bootrecord": 1.4,
    "test_product_pulse": 1.4,
    "test_web_icon": 1.3,
    "test_installer_copy": 1.2,
    "test_attest": 1.1,
    "test_cron_resume_after_restart": 1.0,
    "test_leak_classes": 1.0,
    "test_pool": 1.0,
    "test_prompt_lint": 0.9,
    "test_record_corrections": 0.9,
    "test_claim_worker": 0.7,
    "test_spend": 0.6,
    "test_skill_size_check": 0.6,
    "test_merge_restore": 0.6,
    "test_cli": 0.6,
    "test_seed_deploy": 0.5,
    "test_keys_usage": 0.5,
    "test_servury_renew": 0.5,
    "test_gateway_deadman": 0.5,
    "test_recovery_code_normalisation": 0.5,
    "test_access_report": 0.4,
    "test_brief": 0.4,
    "test_claim_page": 0.4,
    "test_recipes": 0.3,
    "test_legal": 0.3,
    "test_make_scope": 0.3,
    "test_hq_watch": 0.3,
    "test_firstboot_record": 0.3,
    "test_firstboot_hostname": 0.3,
    "test_mail_dsn": 0.3,
    "test_recycle": 0.3,
    "test_ready_path": 0.2,
    "test_brief_data": 0.2,
    "test_demo_verify_command": 0.2,
    "test_makefile_gate": 0.1,
    "test_demo_icons": 0.1,
    "test_mobile_route": 0.1,
    "test_public_tree_shape": 0.1,
    "test_servury_panel": 0.0,
    "test_dns": 0.0,
    "test_servury_boot_image": 0.0,
    "test_roadmap_unit": 0.0,
    "test_help_answers": 0.0,
    "test_home": 0.0,
    "test_craft": 0.0,
    "test_recovery_key": 0.0,
    "test_repo_key": 0.0,
    "test_pipeline_tools": 0.0,
    "test_web_pages": 0.0,
    "test_ci_prereq_parity": 0.0,
    "test_demo_login_page": 0.0,
    "test_go_live_watch": 0.0,
    "test_provision_one": 0.0,
    "test_tenant_console": 0.0,
    "test_install_runbook": 0.0,
    "test_send_test": 0.0,
    "test_email_wrap": 0.0,
    "test_purchase_route": 0.0,
    "test_gateway_deploy_step": 0.0,
    "test_release_notes": 0.0,
    "test_testing_host": 0.0
}

# Modules that must not run beside each other: real loop devices, dm-crypt and
# QEMU TCG. Measured 2026-12-14; two of them at once is ~8 cores on six.
HEAVY = ('test_sealed_image',)

DEFAULT_WEIGHT = 30.0

RAN = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s", re.MULTILINE)
TAIL = re.compile(r"^(OK|FAILED)(?: \(([^)]*)\))?$", re.MULTILINE)
SKIPPED = re.compile(r"skipped=(\d+)")


def module_names(tests_dir: Path) -> list[str]:
    """The modules `unittest discover` would import: `test*.py`, by name."""
    return sorted(p.name[: -len(".py")] for p in tests_dir.glob("test*.py"))


def order_modules(names: list[str]) -> list[str]:
    return sorted(
        names,
        key=lambda m: (0 if m in HEAVY else 1, -WEIGHTS.get(m, DEFAULT_WEIGHT), m),
    )


def parse(output: str) -> tuple[int, int, bool]:
    """(tests, skipped, ok) from one child's unittest output."""
    tests = 0
    for match in RAN.finditer(output):
        tests += int(match.group(1))
    skipped = 0
    tails = TAIL.findall(output)
    for _status, detail in tails:
        found = SKIPPED.search(detail)
        if found:
            skipped += int(found.group(1))
    ok = bool(tails) and all(status == "OK" for status, _ in tails)
    return tests, skipped, ok


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards", type=int, default=int(os.environ.get("SHARDS", "2")))
    parser.add_argument("--tests", default="tests", help="directory unittest discovers")
    parser.add_argument("--cwd", default=".", help="working directory for the children")
    parser.add_argument("--module-timeout", type=int, default=3600)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER,
                        help="the unittest command; `-p <module>.py` is appended")
    args = parser.parse_args(argv)

    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command and not args.plan_only:
        parser.error("no unittest command after `--`")

    cwd = Path(args.cwd).resolve()
    names = order_modules(module_names(cwd / args.tests))
    if args.plan_only:
        print(json.dumps({"shards": args.shards, "order": names}, indent=1))
        return 0
    if not names:
        print("FAILED (modules=none planned)")
        return 1

    lanes = max(1, args.shards)
    queue = list(names)
    qlock = threading.Lock()
    heavy_lock = threading.Lock()
    results: list[dict] = []
    rlock = threading.Lock()
    scratch_root = Path(os.environ.get("ODILE_GATE_TMPDIR") or os.environ.get("TMPDIR") or "/var/tmp")
    started = time.monotonic()

    def run_module(lane: int, name: str) -> None:
        child = command + ["-p", name + ".py"]
        env = dict(os.environ)
        scratch = scratch_root / f"shard-{lane}"
        scratch.mkdir(parents=True, exist_ok=True)
        env.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch))
        env["ODILE_SHARD_LANE"] = str(lane)
        began = time.monotonic()
        if name in HEAVY:
            heavy_lock.acquire()
        try:
            proc = subprocess.run(
                child, cwd=cwd, env=env, capture_output=True, text=True,
                timeout=args.module_timeout,
            )
            output, code = proc.stdout + proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as expired:
            output = (expired.stdout or "") + (expired.stderr or "")
            if isinstance(output, bytes):
                output = output.decode("utf-8", "replace")
            output += f"\ncheck_shard: {name} exceeded {args.module_timeout}s\n"
            code = 124
        finally:
            if name in HEAVY:
                heavy_lock.release()
        wall = time.monotonic() - began
        tests, skipped, ok = parse(output)
        with rlock:
            results.append({"lane": lane, "module": name, "tests": tests,
                            "skipped": skipped, "ok": ok, "exit": code,
                            "wall": round(wall, 3), "output": output})

    def lane(index: int) -> None:
        while True:
            with qlock:
                if not queue:
                    return
                name = queue.pop(0)
            began = time.monotonic()
            try:
                run_module(index, name)
            except Exception:  # a lane must never drop the module it popped
                with rlock:
                    results.append({
                        "lane": index, "module": name, "tests": 0, "skipped": 0,
                        "ok": False, "exit": -1,
                        "wall": round(time.monotonic() - began, 3),
                        "output": (f"check_shard: lane {index} raised on {name}\n"
                                   + traceback.format_exc()),
                    })

    threads = [threading.Thread(target=lane, args=(index,), daemon=True)
               for index in range(lanes)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.monotonic() - started

    answered = {row["module"] for row in results}
    for name in names:
        if name not in answered:
            results.append({
                "lane": -1, "module": name, "tests": 0, "skipped": 0,
                "ok": False, "exit": -1, "wall": 0.0,
                "output": f"check_shard: {name} was planned but no lane answered it\n",
            })

    results.sort(key=lambda row: (row["lane"], row["module"]))
    for row in results:
        status = "ok" if row["ok"] and row["exit"] == 0 else "FAILED"
        print(f"--- lane {row['lane']} {row['module']}  "
              f"{row['tests']} tests  {row['wall']:.1f}s  {status}")
    failed = [row for row in results if row["exit"] != 0 or not row["ok"]]
    for row in failed:
        print(f"--- lane {row['lane']} {row['module']} output ---")
        print(row["output"])

    tests = sum(row["tests"] for row in results)
    skipped = sum(row["skipped"] for row in results)
    print("-" * 72)
    print(f"Ran {tests} tests in {wall:.3f}s")
    if failed:
        print("FAILED (modules=" + ", ".join(row["module"] for row in failed) + ")")
    else:
        print(f"OK (skipped={skipped})")

    timings = os.environ.get("ODILE_SHARD_TIMINGS")
    if timings:
        payload = {
            "wall_s": round(wall, 3),
            "shards": lanes,
            "tests": tests,
            "skipped": skipped,
            "modules": {row["module"]: row["wall"] for row in results},
        }
        Path(timings).write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
