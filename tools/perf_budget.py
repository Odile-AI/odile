#!/usr/bin/python3
"""P1 performance budget gate (ODL-992).

`make check` and CI run this over the measured snapshot of the tenant-served
first route, `docs/benchmarks/p1-first-route.json`, and exit non-zero when a
P1 budget regresses. The snapshot is the measurement, not a target: the limits
live here, read from P1's exit criteria and the Product Lead's
2026-12-21T21:33Z counting rule, and every row names the sentence it enforces.

The budgets (P1 exit criteria 1, 2 and 6):

  * first-route unique `/assets/*` requests <= 60 (criterion 1; the
    `docs/product/DECISION-first-route-budget-and-splash.md` answer of
    2026-12-21T21:33Z counts unique `/assets/*` requests on a pristine tenant,
    0 clicks, installer-seeded guidance ledger);
  * first-route transfer <= 1,200,000 B (criterion 1; restored by ODL-1088 on
    the slim dashboard first route — the 2026-12-25T18:07Z re-cut to
    3,500,000 B is superseded, `docs/product/DECISION-dashboard-first-route-budget.md`
    §3 re-assigned the phone target to ODL-1088);
  * `html_entry` JS+CSS gzip -9 <= 1,200,000 B on the tenant-served merged
    build (criterion 1; the metric ODL-989/ODL-1069/ODL-1075/ODL-1076 used:
    the JS/CSS files `index.html` references, gzip level 9);
  * first-message Shiki (criterion 2): a prose reply fetches 0 highlighter
    bytes and 0 `shiki*` requests; a fenced reply's added highlighter chunks
    are <= 1,000,000 B gzip -9; no reply main-thread task exceeds 200 ms at
    4x CPU (criterion 2; restored by ODL-1088 — the 2026-12-26T17:00Z re-cut
    to 300 ms is superseded, `docs/product/DECISION-p1-reply-longtask-budget.md`
    §3 assigned the return to 200 ms to ODL-1088);
  * composer paint p50 <= 1,000 ms warm at 4x CPU and <= 5,000 ms cold on
    Fast-3G (criterion 1; restored by ODL-1088, measured 463 ms warm /
    1,108 ms cold), measured on a pristine tenant whose first route opens
    with the composer on screen (ODL-1071).

ODL-1088 (P1 follow-up, `docs/ops/evidence/ODL-1088/README.md`,
`docs/evidence/p1-first-route-budget.md` §11) superseded the Product Lead's
2026-12-25T18:07Z criterion-1 re-cut (transfer 3,500,000 B / warm 12,000 ms /
cold 15,500 ms) and 2026-12-26T17:00Z criterion-2 re-cut (reply long task
300 ms): the slim dashboard first route (src/dashboard-entry.tsx) measures
6 unique `/assets/*`, 169,393 B transfer, `html_entry` gzip -9 101,888 B,
composer p50 463 ms warm / 1,108 ms cold and reply worst 65 ms prose / 64 ms
fence, so the committed P1 targets are the limits again and P1's re-cut
`open:` notes are superseded by this card. The 2026-12-25/26 decisions remain
in `docs/product/DECISION-dashboard-first-route-budget.md` and
`docs/product/DECISION-p1-reply-longtask-budget.md` as history.

The snapshot is pinned to the tenant build it measured: its
`hermes_commit`, `build.source_sha256` and `build.plain_output_sha256` must
match `installer/odile_install.py`'s `HERMES_COMMIT` and `release/manifest.json`
(`tests/test_perf_budget.py` asserts this). A pin move therefore re-measures:
the budget cannot go green on a build it never measured.

This tool covers the emulated budgets only: Chromium on the tenant-served
merged image build, at a 4x CPU throttle and Fast-3G. The handset leg is NOT
MET — no mid-range Android and no iPhone exist at HQ (ODL-1041, `t_c720937c`,
has been blocked `needs_input` on its phone checkpoint since 2026-12-10), and
no device model, OS version or network is named. Only P1 exit criterion 4's
installable half is waived, under the 2026-12-21T09:30Z P1 `open:` answer
(ODL-389) and `DECISION-odile-mobile.md` §12.5, and it is recorded NOT MET
with that waiver. Criterion 1's handset composer-paint clause (`at p50 5 s or
less on a mid-range Android and an iPhone`) and criterion 6's real-Android-
and-iPhone evidence carry no waiver and stay NOT MET. The snapshot's
`handset_leg` block names each item; the dated table is
`docs/evidence/p1-first-route-budget.md` §13.

Use `--snapshot PATH` to check another snapshot (the tests drive the fixtures
through this). The measurement state is checked before the budgets: a snapshot
with clicks, a visible splash or a hidden composer is not a pristine first
route and is refused as invalid (exit 2), not scored.

Usage:
    ./tools/perf_budget.py [--snapshot PATH]

Exit codes: 0 every budget within its limit, 1 a budget is over its limit,
2 the snapshot is missing or invalid.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_SNAPSHOT = REPO / "docs" / "benchmarks" / "p1-first-route.json"


class SnapshotError(Exception):
    """The snapshot cannot be read as a P1 first-route measurement."""


class Budget:
    """One limit and the measured value read from the snapshot."""

    __slots__ = ("key", "limit", "value", "source")

    def __init__(self, key: str, limit: float, value: float, source: str) -> None:
        self.key = key
        self.limit = limit
        self.value = value
        self.source = source

    @property
    def ok(self) -> bool:
        return self.value <= self.limit


def _get(data: object, *path: str) -> object:
    current = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            raise SnapshotError(f"the snapshot has no {'.'.join(path)}")
        current = current[key]
    return current


def _number(value: object, name: str) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SnapshotError(f"{name} is not a number: {value!r}")
    return value


def _median(runs: object, name: str) -> int | float:
    if not isinstance(runs, list) or not runs:
        raise SnapshotError(f"{name} is not a non-empty list of run times")
    values = [_number(v, f"{name}[{i}]") for i, v in enumerate(runs)]
    return statistics.median(values)


def _fmt(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def check_probe_state(data: object) -> None:
    """Refuse a snapshot that is not a pristine first route with a composer."""
    route = _get(data, "first_route")
    problems = []
    if not isinstance(route, dict):
        raise SnapshotError("first_route is not an object")
    if route.get("clicks") != 0:
        problems.append(f"clicks={route.get('clicks')!r} (the first route is measured with 0 clicks)")
    if route.get("splash_visible") is not False:
        problems.append(f"splash_visible={route.get('splash_visible')!r} (the first visit must open on the composer, ODL-1071)")
    if route.get("composer_visible") is not True:
        problems.append(f"composer_visible={route.get('composer_visible')!r}")
    if route.get("composer_on_screen") is not True:
        problems.append(f"composer_on_screen={route.get('composer_on_screen')!r}")
    if problems:
        raise SnapshotError("not a pristine first route: " + "; ".join(problems))


def budgets(data: dict) -> list[Budget]:
    """The P1 budgets, read against one measured snapshot."""
    prose = _get(data, "first_message", "prose")
    fence = _get(data, "first_message", "fence")
    if not isinstance(prose, dict) or not isinstance(fence, dict):
        raise SnapshotError("first_message prose/fence are not objects")
    prose_long = _number(_get(prose, "reply_max_longtask_ms"), "first_message.prose.reply_max_longtask_ms")
    fence_long = _number(_get(fence, "reply_max_longtask_ms"), "first_message.fence.reply_max_longtask_ms")
    warm = _get(data, "composer", "warm_4x_cpu", "runs_ms")
    cold = _get(data, "composer", "cold_fast3g", "runs_ms")
    return [
        Budget(
            "first_route_assets", 60,
            _number(_get(data, "first_route", "unique_assets"), "first_route.unique_assets"),
            "P1 criterion 1 · DoD 1 (2026-12-21T21:33Z: unique /assets/* requests)",
        ),
        Budget(
            "first_route_transfer_bytes", 1_200_000,
            _number(_get(data, "first_route", "transfer_bytes"), "first_route.transfer_bytes"),
            "P1 criterion 1 (ODL-1088 2026-12-26: restored 1,200,000 B transfer limit on the slim dashboard first route)",
        ),
        Budget(
            "html_entry_gzip9_bytes", 1_200_000,
            _number(_get(data, "html_entry", "gzip9_bytes"), "html_entry.gzip9_bytes"),
            "P1 criterion 1 · DoD 1 (html_entry JS+CSS gzip -9, tenant-served merged build)",
        ),
        Budget(
            "first_message_prose_highlighter_gzip9_bytes", 0,
            _number(_get(prose, "new_highlighter_gzip9_bytes"), "first_message.prose.new_highlighter_gzip9_bytes"),
            "P1 criterion 2 (no highlighter bytes on a prose reply)",
        ),
        Budget(
            "first_message_prose_shiki_requests", 0,
            _number(_get(prose, "shiki_requests"), "first_message.prose.shiki_requests"),
            "P1 criterion 2 (no shiki* request on a prose reply)",
        ),
        Budget(
            "first_message_fence_highlighter_gzip9_bytes", 1_000_000,
            _number(_get(fence, "new_highlighter_gzip9_bytes"), "first_message.fence.new_highlighter_gzip9_bytes"),
            "P1 criterion 2 (added highlighter bytes on a fenced reply, gzip -9)",
        ),
        Budget(
            "first_message_reply_max_longtask_ms", 200,
            max(prose_long, fence_long),
            "P1 criterion 2 (ODL-1088 2026-12-26: restored 200 ms reply main-thread task limit at 4x CPU, prose or fence)",
        ),
        Budget(
            "composer_warm_4x_p50_ms", 1_000,
            _median(warm, "composer.warm_4x_cpu.runs_ms"),
            "P1 criterion 1 (ODL-1088 2026-12-26: restored 1,000 ms composer paint p50 limit, 4x CPU warm)",
        ),
        Budget(
            "composer_cold_fast3g_p50_ms", 5_000,
            _median(cold, "composer.cold_fast3g.runs_ms"),
            "P1 criterion 1 (ODL-1088 2026-12-26: restored 5,000 ms composer paint p50 limit, Fast-3G cold)",
        ),
    ]


def header(data: dict, snapshot: Path) -> list[str]:
    try:
        measured_at = data["measured_at"]
        release = data["release_id"]
        branch = data["hermes_branch"]
        commit = str(data["hermes_commit"])[:12]
        surface = data["surface"]
    except KeyError as exc:
        raise SnapshotError(f"the snapshot has no {exc.args[0]}") from exc
    return [
        f"P1 performance budget — ODL-992 · snapshot {snapshot}",
        f"  measured {measured_at} · release {release} · fork {branch} @ {commit} · {surface}",
    ]


def render(rows: list[Budget]) -> list[str]:
    lines = []
    for row in rows:
        status = "ok  " if row.ok else "FAIL"
        lines.append(
            f"  {status}  {row.key:<46} {_fmt(row.value):>10}  <= {_fmt(row.limit):>9}  {row.source}"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P1 performance budget gate (ODL-992)")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT),
                        help="measurement snapshot JSON (default: the committed P1 snapshot)")
    args = parser.parse_args(argv)
    snapshot = Path(args.snapshot)
    try:
        text = snapshot.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"perf-budget: cannot read {snapshot}: {exc}", file=sys.stderr)
        return 2
    try:
        data = json.loads(text)
    except ValueError as exc:
        print(f"perf-budget: {snapshot} is not JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print(f"perf-budget: {snapshot} is not a JSON object", file=sys.stderr)
        return 2
    try:
        check_probe_state(data)
        head = header(data, snapshot)
        rows = budgets(data)
    except SnapshotError as exc:
        print(f"perf-budget: INVALID snapshot {snapshot} — {exc}", file=sys.stderr)
        return 2
    failed = [row for row in rows if not row.ok]
    print("\n".join(head + render(rows)))
    if failed:
        print(f"perf-budget: FAIL — {len(failed)} of {len(rows)} budget(s) over the P1 limit: "
              + ", ".join(row.key for row in failed))
        return 1
    print(f"perf-budget: PASS — {len(rows)} budget(s) within the P1 limits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
