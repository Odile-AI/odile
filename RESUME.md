# ODL-355 — RESUME after the drill (read this first)

This worktree is mid-card. Run 1 wrote the fix and the evidence, launched the
drill, and blocked the card so the drill could restart the gateway without
re-spawning this worker into the middle of it. The drill script unblocks the card
when the gateway is healthy.

## What is already done (verify, do not redo)

- `deploy/hermes-gateway/restart.conf` — `Restart=on-failure` (new, tracked).
- `deploy/hermes-gateway/adopt.conf` — `ExecStart=` + `gateway run --replace`
  (new, tracked).
- `tests/test_gateway_unit_dropins.py` — pins both (new, tracked).
- Both drop-ins are **installed** on the host and loaded:
  `systemctl --user show hermes-gateway -p Restart -p ExecStart` must say
  `Restart=on-failure` and `argv[]=… gateway run --replace`.
- `docs/ops/OPERATING.md` (local-only, main checkout) has the new section
  “One gateway — the unit owns it” under “Platform restarts”.
- `docs/ops/evidence/2026-11-25-gateway-unit/README.md` (local-only) has the
  incident record and the pre-change evidence; its `<!-- DRILLS -->` marker is
  where the drill results go.
- Raw transcripts: `/root/.odile/evidence/ODL-355/raw/` and the drill log at
  `/root/.odile/evidence/ODL-355/drill.log`.

## What run 2 must do

1. Read `/root/.odile/evidence/ODL-355/drill.log`. Confirm the final state:
   `MainPID` non-zero, exactly one `gateway run` pid equal to it, `NRestarts`,
   0 `Scheduled restart job` rows in the last 10 minutes.
2. Fill in the `<!-- DRILLS -->` section of the evidence README with the A/B/C
   results and quote the exact measured lines (A: ensure exit + MainPID/serving;
   B: restart rows/NRestarts, the drill card's `task_runs` rows showing
   `crashed`/`worker_lost` and its re-claim; C: the “Replacing existing gateway
   instance” line and the final MainPID). Copy the README to the worktree.
3. Copy `docs/ops/OPERATING.md` from `/root/odile` into this worktree (it is
   local-only; the worktree copy is for the record).
4. `hermes -p chief-of-staff cron runs 8798bce1c58c --limit 6`: the 03:11 run is
   `failed/interrupted`; 06:00 and 09:00 are `completed`. If the 12:00 pulse has
   finished by now, quote it too. Add the before/after lines to the README.
5. Run `make check` from this worktree (background, log to `/var/tmp/odile-355/`)
   and then `make acceptance CARD=ODL-355` from `/root/odile`.
6. Commit (`git add -A`), then `kanban_request_review` with the handoff: the
   invariant, the decision, the drill results, the files, and the checkpoint that
   this was a card-authorised restart outside the 03:00–03:30Z window (the gate's
   refusal at 10:57Z is in `drill.log`).

## Known facts to keep straight

- PID 2259 was a **TTY launch at 03:11:22Z**, 31 s before the pulse (exit-diag
  `stdin_is_tty: true`) — not the pulse's own gateway. The README records the
  correction; do not repeat the card's original inference.
- The drop-in `--replace` gives an old owner 20 s after SIGTERM before SIGKILL;
  the drain-aware path is `systemctl --user restart` (TimeoutStopSec=420). Say
  which one each drill used.
- The drill card is `t_153b6f13` (`/root/.odile/evidence/ODL-355/drill-card-id`).
  It holds a `sleep 1500` so it is running when the restart drill fires; after
  the drills, close it with
  `env -u HERMES_DELEGATED_CHILD_CONTEXT hermes kanban --board odile complete t_153b6f13 --summary "drill card: worker killed and re-claimed by the ODL-355 gateway drill"`
  so it does not keep a slot for 25 minutes.
- Delete this file (`git rm RESUME.md`) before the final commit: it is a note
  between runs, not a deliverable.
