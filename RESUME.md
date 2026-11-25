# ODL-355 — RESUME after drill 2 (read this first)

This worktree is mid-card. Run 2 changed the design after drill 1 measured a
regression, installed the corrected drop-in, and launched drill 2 from a
`systemd-run --user` scope outside the gateway cgroup so the drill could restart
the unit without re-spawning this worker into the middle of it. The drill
restores a healthy unit and unblocks this card when it finishes.

## The design change run 2 made (read before reviewing the diff)

Drill 1's `adopt.conf` (`ExecStart=… gateway run --replace`) was **removed**.
It made `hermes gateway ensure` exit 7 `service_identity_unverified` whenever
the unit was not already serving, because Hermes' identity check accepts only
`gateway run` plus `--quiet`/`--external-supervisor`
(`hermes_cli/gateway_runtime_service_identity.py::verify_gateway_argv`). That is
the exact CLI path the card's DoD measures, so the unit keeps the
Hermes-generated plain `gateway run`; the CLI starts the unit, and the unit owns
the gateway. A gateway launched outside the unit now parks the unit (`inactive`,
no loop); ownership is recovered with `hermes -p default gateway stop` then
`systemctl --user start hermes-gateway`. The measured refusal and the probe are
in the evidence README (§“Why the adopt drop-in is not here”).

## What is already done (verify, do not redo)

- `deploy/hermes-gateway/adopt.conf` — deleted (HEAD of this branch).
- `deploy/hermes-gateway/restart.conf` — `Restart=on-failure`; comment updated
  with the two causes of a clean exit and the “do not add `--replace`” rule.
- `tests/test_gateway_unit_dropins.py` — pins the restart contract and pins
  that no drop-in overrides `ExecStart`, sets an identity-changing directive, or
  carries `--replace`; 5 tests pass.
- Host: `restart.conf` reinstalled from the worktree; `adopt.conf` removed;
  `systemctl --user daemon-reload`; `systemctl --user show hermes-gateway -p
  Restart -p ExecStart` → `Restart=on-failure`, `… gateway run` (no
  `--replace`). `MainPID` stayed 1819283 through the reload; the running process
  keeps its old argv until the drill restart.
- Read-only identity probe (`/root/.odile/evidence/ODL-355/probe_identity.py`):
  before the removal it printed `REJECTED Unverified: service_identity_unverified
  :: the command runs 'gateway run --replace', not gateway run`; after, it prints
  `ACCEPTED` (`raw2/probe-after-removal.txt`).
- `docs/ops/OPERATING.md` (HQ canonical, local-only, copied into this worktree)
  — the one-gateway section now records: linger, `restart.conf`, the
  `--replace` identity rule, the stray remediation, the unit restart command and
  the post-boot ownership check.
- `docs/ops/evidence/2026-11-25-gateway-unit/README.md` — the incident record,
  the adopt-drop-in correction, and the `<!-- DRILLS -->` marker.
- `docs/ops/evidence/2026-11-25-gateway-unit/drill-2.sh` — the new drill (also
  at `/root/.odile/evidence/ODL-355/drill-2.sh`).

## What run 3 must do

1. Read `/root/.odile/evidence/ODL-355/drill-2.log` (and `raw2/`). Confirm the
   final state: `MainPID` non-zero, exactly one `gateway run` pid equal to it,
   `NRestarts`, 0 `Scheduled restart job` rows in the last 10 minutes.
2. Fill the `<!-- DRILLS -->` marker in the evidence README with the **drill 2**
   results, quoting the exact measured lines:
   - B: the drill card's first run ends `worker_lost` + `crashed`; the second
     run is claimed and completes; `B1 measured` line (MainPID, serving,
     restart rows, NRestarts).
   - A: `ensure exit=0`, `A2 measured: MainPID=… serving=…`; the unit owns it.
   - C: `C3 measured: MainPID=0 …, state=inactive`, the `nothing to start` line
     naming the unmanaged pid, `C3 restart rows … 0`; then `C4 measured` with
     the unit owning the pid.
   - D: the `hermes cron runs 8798bce1c58c` lines — the 03:11 run is
     `failed/interrupted` (before); the 06:00, 09:00 and 12:00 runs are
     `completed` (after).
   Keep the drill 1 transcript referenced as `drill.log` / `drill.sh`; the new
   one is `drill-2.log` / `drill-2.sh`.
3. Update the last paragraph of OPERATING.md §“One gateway — the unit owns it”
   (“A restart with a card running stays graceful…”) with the measured drill 2
   lines, and keep the sweep sentence.
4. Copy the worktree's `docs/ops/OPERATING.md` and the evidence `README.md` to
   the HQ checkout's `docs/ops/…` (HQ is canonical and local-only; `/docs/ops/`
   is in `.git/info/exclude`, so neither is committed — the handoff quotes the
   diff and the verifier reads them at HQ).
5. Run `make check` from this worktree (background, log under `/var/tmp/odile-355/`)
   and then `make acceptance CARD=ODL-355` from the HQ checkout.
6. Commit (`git add -A`), delete this file (`git rm RESUME.md`) before the final
   commit, then `kanban_request_review` with the handoff: the invariant, the
   design change and why, the drill 2 results, the files, and the checkpoint
   that this was a card-authorised restart outside the 03:00–03:30Z window.

## Known facts to keep straight

- The drill card is created *by the drill* (id in
  `/root/.odile/evidence/ODL-355/drill-2-card-id`), assigned to `architect` with
  `--max-retries 3` so one drain cannot stick-block it. Its first run sleeps
  900 s and is killed by the restart; its second run completes immediately. It
  should be `done`; do not close it by hand unless the log says it is stuck.
- The 15:00 pulse was allowed to finish before the drill began, so the drill did
  not cut a long session. The 03:11 pulse (`a77b7df9…`, `failed/interrupted`) is
  the before line; the 12:00 pulse (`e3f09243…`, `completed`) is the after line.
- A `gateway run` launched outside the unit is **not** adopted by design. Do not
  reintroduce `--replace` to “fix” it — it breaks `hermes gateway ensure`.
- Delete this file (`git rm RESUME.md`) before the final commit: it is a note
  between runs, not a deliverable.
