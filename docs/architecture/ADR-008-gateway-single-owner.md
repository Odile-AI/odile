# ADR-008 — One gateway, and the systemd user unit is its only supervisor

**Status:** Accepted · 27 November 2026 · Architect · card `t_1d677e3b` (ODL-355)
**Amended:** 28 November 2026 · `t_542ba140` · §3.2, §6 and §10: a unit systemd marked `failed`
is state `S` — the client starts it; the service probe no longer answers `service_failed`.
**Amended:** 29 November 2026 · `t_64f74e30` · §1 I5, §3.6, §4 state `Z`, §5, §6, §7 and §10:
the zero-owner case — a system timer outside the gateway starts the unit only when no owner
serves, and its silence pages Savio.
**Amended:** 29 November 2026 · `t_64f74e30` · §3.6: drill 1 measured that the third signal
needs write access to the home's `gateway.lock` inside the unit's sandbox, and added the
`--self-check` canary so a probe that cannot answer pages instead of going quiet.
**Amended:** 29 November 2026 · `t_f6910c4e` (re-measured 30 November 2026) · the header, the
short answer, §1 I6, §2, §3.5 and §5–§10: the 300 s stop envelope does not cover the longest
scheduled job — measured across all eleven execution stores (the default profile's included),
the longest observed execution is **10,135 s (2 h 48 m 55 s)** (`default` job `1492465f2043`,
`Odile upskill session (9-day rotation)`, completed 2026-11-24T06:30:20→09:19:16), and the
same job's longest cut run is 7,307 s (2 h 1 m 47 s, `interrupted` 2026-11-29T12:43:16→14:45:03);
the next longest are `product-lead` 3,903 s (65 m 3 s, cut by a cron-fire ownership loss) and
3,428 s (57 m 8 s, completed), and the CoS pulse's own maximum is 2,587 s (43 m 7 s), not the
1,413 s the follow-up card quoted. A cron occurrence cut by a planned drain is **re-fired for
the same `scheduled_instant`** by the successor when the job declares
`resume_after_restart: true` (one completion; up to three re-arms of the cut
occurrence — the 21:00Z drill consumed two, then completed the re-fire); the envelope stays
the shutdown bound, and the longest job declares the flag in `t_69f6e778`. Implementation
`t_f98f1f1d` (`0003-cron-resume-after-restart.patch`,
`tests/test_cron_resume_after_restart.py`); drill `t_f6910c4e`/`t_f98f1f1d`, README §7.14.
**Answers:** ODL-355 — after a boot or `systemctl --user restart hermes-gateway`,
which process serves the host gateway; what a `hermes` CLI call does when the unit
is stopped; and what `ExecStart` must do when the host lock is held by another pid.
**Amended:** 10 December 2026 · card `t_ea583962`; re-cut 11 December 2026 · cards
`t_62997dfb` and `ODL-372` · §6's patch route is superseded for this tree by ADR-011, and
it was retired in two halves: `t_62997dfb` deleted the three patch files (they no longer
applied to v1.0.0; measured: 3 of 3 conflict), re-cut the three driving tests and the
checker's patch-path rows, and kept `apply-patches.sh` as a no-op over the empty
`patches/`; the pin card `t_6e5d4367` deletes the script. The behaviours ride the fork
branch `odile/v1.0.0`'s commits (`b83ebb22834`, `fc41600a53d`), and HQ runs the newest
head. The v0.23.3 pin shape (the commit `7deab5b227` plus `apply-patches.sh`) was an
interim from 09:29:13Z to 20:24:47Z and is history, not a standing shape: HQ is never
pinned to an older checkout and never reverted (ADR-011 §3.6). `check-takeover.py`
asserts the commits' symbols rather than a patch that applies.
**Short answer:** the unit owns the gateway, and only the unit starts one. A
`hermes` CLI that needs a gateway starts `hermes-gateway.service` and waits for it;
it never spawns a detached gateway while a unit is installed. A supervised
`gateway run` — the process systemd started, not a CLI that inherited its
environment — **takes the host over** when a foreign pid holds the lock (drain
first, then claim) instead of attaching and exiting. `Restart=on-failure` plus the
base unit's `RestartForceExitStatus=75` and `RestartPreventExitStatus=78` is the
exit-code contract; the takeover removes the exit that made `Restart=always` write
135 `Scheduled restart job` rows. PIDFile adoption loses because the adopted pid
lives outside the unit's cgroup, where the unit's stop cannot reach it. A cron
fire cut by the stop drain is not lost to the envelope: a job that declares
`resume_after_restart: true` is re-fired for its `scheduled_instant` by the
successor (one completion; up to three re-arms), and the 300 s envelope remains a
bound on shutdown, not on job length.
**Related:** `docs/ops/OPERATING.md` § “One gateway — the unit owns it”;
`docs/ops/evidence/2026-11-25-gateway-unit/README.md`; Hermes checkout
`edc8a222a8` (`hermes_cli/gateway.py`, `hermes_cli/gateway_runtime.py`,
`hermes_cli/gateway_runtime_service_identity.py`, `gateway/host_attach.py`,
`gateway/run_bootstrap.py`, `gateway/run.py`, `gateway/run_shutdown.py`,
`gateway/status.py`, `gateway/runtime_contract.py`, `gateway/session_kanban.py`,
`gateway/lifecycle_ledger.py`); the follow-up's checkout `7deab5b` plus the
ODL-355 patches (`cron/jobs.py`, `cron/scheduler.py`,
`cron/scheduler_authority.py`, `cron/executions.py`); cards ODL-355,
`t_542ba140`, `t_436574a6`, `t_e45873ef`, `t_8b331a57`, `t_f6910c4e`,
`t_f98f1f1d`.
**Decision owner:** Architect. This ADR adds no new provider, network path, trust
boundary or standing credential: the page is one more check in the existing
Healthchecks.io project, pinged from HQ through the existing
`/usr/local/sbin/odile-deadman-ping` helper to the same host (`hc-ping.com`)
`HQ alive` already reaches, with a ping URL (not a token) at
`/etc/odile-deadman/gateway.ping`. The follow-up's re-fire is a local Hermes
patch over the existing cron job store; it adds no provider, path or credential.
It strengthens no sentence in `docs/CLAIMS.md`: it makes an existing operating
rule true on one host. Savio is not escalated.

---

## 1. The invariant at risk

**The rule.** The board, every managed worker, every cron session and the
five-minute watchdog are clients of **one** gateway process on this host. That
process is a child of `hermes-gateway.service`. If the unit does not own it, then
`systemctl --user restart` stops nothing, the 420 s stop envelope and the 300 s
drain apply to nothing, and a gateway that dies leaves no supervisor to bring it
back. ODL-355 measured both halves of the breach: a gateway outside the unit
(PID 2259, launched from a console TTY at 03:11:22Z) and a unit that attached to
it, exited clean, and was restarted 135 times in 21 minutes.

The invariant, as sentences that can be falsified:

- **I1 — one owner.** At most one `gateway run` process serves the host, and it
  is the pid `systemctl --user show hermes-gateway -p MainPID` names.
- **I2 — every start ends owned.** After a boot, `systemctl --user start`, or
  `systemctl --user restart`, either I1 holds or the unit is parked (MainPID 0,
  a named reason in the journal) — never a restart loop.
- **I3 — the CLI asks, it does not spawn.** A `hermes` CLI call that needs a
  gateway and finds none starts the unit and waits; with a unit installed it
  never leaves a gateway outside it.
- **I4 — no storm.** A steady host writes 0 `Scheduled restart job` rows in any
  ten-minute window.
- **I5 — zero owners is repaired from outside the gateway.** When the unit is
  stopped (`inactive` or `failed`), no `gateway run` process exists and the CLI's
  discovery answers `absent`, a system timer outside the unit's cgroup starts
  `hermes-gateway.service` within fifteen minutes. A live unit, an `activating`
  one and a console owner are left untouched; a probe that cannot prove absence
  starts nothing; and a loss the timer cannot repair reaches Savio from outside
  HQ.
- **I6 — the occurrence survives.** A scheduled cron occurrence is either
  completed inside the stop envelope or, for a job that declares
  `resume_after_restart: true`, re-fired by the successor for the same
  `scheduled_instant` (one completion; up to three `resume_attempts`, one per
  drain cut — three failed fires of the occurrence can each earn a re-fire, and
  a re-fire that is itself cut earns its own, README §7.14/§7.15); the cut
  attempt delivers nothing and counts no completion. A job that does not declare
  the flag must fit the envelope or accept a named cut.

I2 is the strong form: it includes the state the previous design left open — the
unit stopped while a foreign pid serves (drill 2 C3) — and its parked branch
covers a foreign owner the start may not signal, so the state cannot loop in
either shape. I3 is the form the parent card's second Definition-of-Done bullet
tests. I5 is the state I2's parked branch leaves to a human: §3.6 records the
14 h 37 m between 2026-11-28T22:06:11Z and 2026-11-29T12:43:16Z, when the park
and the foreign owner's death left the host in `S` and every client that could
have started the unit was a child of the dead gateway.

## 2. What was measured

All commands ran on this host on 2026-11-27; the Hermes checkout is
`edc8a222a8`. The drill rows are from
`docs/ops/evidence/2026-11-25-gateway-unit/README.md` and
`/root/.odile/evidence/ODL-355/drill-2.log`, whose hashes the parent card
verified. The follow-up rows below were measured on the same host on
2026-11-30T01:33Z against checkout `7deab5b` plus patches `0001`–`0003`, from
**all eleven** execution stores read read-only (`mode=ro`): the default
profile's `/root/.hermes/cron/executions.db` plus every
`/root/.hermes/profiles/*/cron/executions.db`. The sweep and its script are
`raw/2026-11-29-resume/37-all-stores-sweep.py` / `.txt` (41 rows in
`SHA256SUMS`, `sha256sum -c` rc 0). The pulse rows are the same store §7.13 of
the evidence README quotes. The 21:00Z drill row was measured with `0003`
applied on the same checkout (README §7.14).

The 2026-11-29T20:10Z sweep this section first used read only the ten
`profiles/*/cron/executions.db` stores and missed the default profile's store,
which holds the longest run on the host. The corrected sweep is the artifact
named above; every number in this section is from it. The 3,903 s / 3,428 s
pair it replaced was the ten-seat-store maximum, not the host's.

| Fact | Measured | Source |
|---|---|---|
| The base unit ships `Restart=always`, `RestartSec=5`, `RestartForceExitStatus=75`, `SuccessExitStatus=75`, `RestartPreventExitStatus=78`, `KillMode=mixed`, `TimeoutStopSec=330`; the installed drop-ins add `TimeoutStopSec=420`, `OOMPolicy=continue`, `Restart=on-failure`. `MainPID=3047799`, `NRestarts=0`, one `gateway run` pid. | `systemctl --user show` and `pgrep -af '[g]ateway run'` | this host |
| Under the unit's environment (`INVOCATION_ID` set), a second `gateway run` attaches and exits **75**: `✓ The host gateway already serves profile 'default' — nothing to start.` | `hermes -p default gateway run --quiet` → rc 75 | this host |
| From a plain shell (no `INVOCATION_ID`), the same attach exits **0**. | `env -u INVOCATION_ID … gateway run --quiet` → rc 0 | this host |
| `Restart=on-failure` does **not** stop an exit-75 loop: `RestartForceExitStatus=75` forces the restart. | throwaway unit, exit 75 every start → `NRestarts=5` in 6 s | this host |
| `RestartPreventExitStatus=75` **does** stop it, and parks every exit 75 — including the drain-aware relaunch. | same unit with both lists → `ActiveState=failed`, `NRestarts=0` | this host |
| The stray state still loops with `restart.conf` installed: unit start attaches, exits 75, restarts every ~9 s; `MainPID=0`, state `activating`. | drill 2 C3: **11** restart rows in 10 min | drill-2.log:100–109 |
| With the unit stopped and no owner, a CLI call starts the unit and the unit owns the result: `ensure` → `state: ready`, then `MainPID=2874849` serving. | drill 2 A2 | drill-2.log:78–85 |
| The CLI's start path is already the unit: discovery returns `ExistingService(backend='systemd', start_argv=('systemctl','--user','--no-ask-password','start','hermes-gateway.service'))`; `next_start_action(absent, installed_service=True)` is `start-service`, and `spawn-unmanaged` only when no service is installed. | read-only probe against the checkout | this host |
| `hermes gateway ensure` refuses a unit whose `ExecStart` is not `gateway run` plus only `--quiet` or `--external-supervisor`, and refuses any `ExecStartPre`: `service_identity_unverified`, exit 7, whenever the gateway is not already answering. | drill A (2026-11-25) and `verify_gateway_argv` / `verify_systemd` | drill-2 evidence; identity module |
| Linger is on (`Linger=yes`), the unit is `enabled`, `WantedBy=default.target`; there is one `hermes-gateway.service` and no profile unit. | `loginctl show-user root -p Linger`; `systemctl --user list-unit-files` | this host |
| The 03:41:00–04:02:13 storm: 135 `Scheduled restart job` rows, each naming PID 2259; the pulse run was recorded `interrupted` at 04:08:18. | parent evidence dossier | `docs/ops/evidence/2026-11-25-gateway-unit/README.md` |
| The longest scheduled job is **not** the CoS pulse: the longest **observed** and longest **completed** execution is **10,135 s (2 h 48 m 55 s)** — `default` job `1492465f2043` (`Odile upskill session (9-day rotation)`, `30 6 * * *`), execution `e1faaea0b7…`, 2026-11-24T06:30:20→09:19:16, completed. The same job's longest cut run is **7,307 s (2 h 1 m 47 s)** (`a6c7542d…`, the 06:30Z occurrence fired as a 12:43:16 catch-up after the 2026-11-29 outage and recorded `failed`/`interrupted` at 14:45:03). The next longest are `product-lead` job `b073063c164a` (`Odile product pulse`, `0 6,18 * * *`) at **3,903 s (65 m 3 s)** (`dd43e699e6…`, 2026-11-26T06:01:04→07:06:07, cut by a cron-fire ownership loss) and `product-lead` job `cfdff9156f39` (`Odile product review`, `0 5 * * 1`) at **3,428 s (57 m 8 s)** (`72dac106dc…`, 2026-11-17T21:22:43→22:19:51, completed); a deleted default-profile job id `07f509cbd46a` retains a 3,466 s completed run. The CoS pulse's own maximum is **2,587 s (43 m 7 s)** (2026-11-28T12:00:14→12:43:21, execution `97bc615bb5…`); the follow-up card's 23 m 33 s is the 2026-11-29 catch-up (`9224f03121…`), not the maximum. Fifteen jobs have at least one finished run longer than 300 s in the retained stores; the upskill session is the only one that exceeds two hours. | `sqlite3 -readonly <store>/executions.db "select … order by (julianday(finished_at)-julianday(started_at)) desc"`; `37-all-stores-sweep.py` | all 11 stores, 2026-11-30T01:33Z (`37-all-stores-sweep.txt`) |
| The 300 s stop drain is the chat budget; `cron_drain_timeout` is a **floor clamped under the shutdown-watchdog leash**: `resolve_cron_drain_budget` returns `max(restart_drain_timeout, min(cron_drain_timeout, leash − elapsed − 10 s))`, and `leash = restart_drain_timeout + 60`. At `restart_drain_timeout=300` the chat drain already dominates: a `cron_drain_timeout` at or below 300 s changes nothing, and anything in (300 s, 350 s] buys at most 50 s before the leash minus the 10 s reserve clamps it at 350 s; above 350 s it is clamped. The host leaves it at its 30 s default and the measured hand-out window is 290.1 s. Raising the cron budget to cover a 2 h 49 m job requires raising the chat drain first, and `TimeoutStopSec=420` with it. | `gateway/restart.py::resolve_cron_drain_budget`, `gateway/shutdown_watchdog.py::resolve_shutdown_watchdog_delay`; unit `TimeoutStopUSec=7min` | this host |
| `restart_after_turn_timeout` (default 1800 s) waits for in-flight cron only on the **in-band** `/restart`/SIGUSR1 path; a `systemctl --user restart` is a SIGTERM stop and goes straight to the 300 s drain (15:05:56 `Stopping` → 15:11:04 hard drain). | `gateway/restart.py`; `run_shutdown.py`; journal 2026-11-29T15:05–15:12 | this host, evidence §7.13 |
| A cron turn is hosted by the gateway's session authority (`cron/scheduler_authority.py::run_canonical_job` → `cron.submit`), so no external worker outlives a gateway stop with its turn intact: the 15:00 pulse's worker lost the admission at 15:10:49 (`Cron execution unverified; … Gateway disconnected`), and the successor recorded the orphan `failed/interrupted` at 15:12:23. | journal 2026-11-29T15:10:49; `426892be1b…` row; §7.13 | this host |
| A job's `resume_after_restart` re-fire is claimed by the successor's normal due scan, not a new supervisor: the job's fire claim fences the cut attempt (the successor cannot claim until the cut mark clears it; a killed worker's 300 s claim TTL is the bound), and the re-fire's execution carries the cut occurrence's `scheduled_instant`. The 21:00Z drill measured the pair: cut `85c816ea…` failed/`interrupted`, re-fire `fe0156be…` completed 18 m 52 s later with the same `scheduled_instant` (README §7.14). | `cron/jobs.py::mark_job_run`, `claim_job_for_fire`, `fire_claim_fence`; drill `t_f98f1f1d` | checkout `7deab5b` + patches; README §7.14 |
| The 21:00Z restart took 5 m 57 s end to end (`Stopping` 21:02:10 → `Stopped`/`Started` 21:08:07), inside `TimeoutStopSec=420`; the successor kept `MainPID=2446577`, `NRestarts=0`, one `gateway run`, 0 `Scheduled restart job` rows. | journal 21:02–21:08; `29-window.txt`, `20-after-unit.txt`, `28-scheduled-restart-count.txt` | this host; README §7.14 |

Two consequences drive the decision. First, **exit 75 is the loop**: the
supervised attach path returns 75, and the unit's own `RestartForceExitStatus=75`
turns that into a restart every `RestartSec`, whatever `Restart=` says. Second,
**the unit's command may not change**: every wrapper, `--replace`, or
`ExecStartPre` that would let the unit adopt or retire a stray makes the CLI's
own identity check refuse the unit, so the CLI cannot start it at all.

A third consequence drives the follow-up: **the envelope cannot track the
longest job.** The measured 10,135 s is 33.8× the 300 s drain; covering it with
`restart_drain_timeout` would make a systemd restart or takeover wait up to
2 h 50 m, grow the shutdown-watchdog leash and `TimeoutStopSec` with it, and
leave a wedged unit unkillable for that long. The 300 s envelope is a bound on
shutdown latency; durability has to come from the occurrence, not from a longer
wait (§3.5, I6).

## 3. The decision

### 3.1 The owner is the unit's own process

`systemctl --user start` and `systemctl --user restart` are the only ways a
gateway starts on this host. `hermes` CLI calls and client entrypoints start the
unit; a gateway process is never spawned beside it while a unit is installed.

The unit keeps `Type=simple` and `ExecStart=… hermes gateway run` exactly as
Hermes generates it. The new behaviour is in the start path, gated on the caller
being the process systemd started: `systemctl --user show hermes-gateway -p
MainPID` names this pid (a fallback of `INVOCATION_ID` plus a parent whose comm is
`systemd` covers the first millisecond). A worker or cron session that inherited
the unit's environment is not the MainPID, so a stray `gateway run` typed in a
session keeps the old attach semantics.

### 3.2 The CLI asks systemd (option a); it does not leave a pid to adopt (option b)

When a `hermes` CLI call needs a gateway and none serves, the CLI runs the
installed unit's start command and waits for readiness — `start-service`, not
`spawn-unmanaged`. This is already the upstream path
(`gateway_runtime.ensure_gateway_runtime` → `start_existing_gateway_service`),
measured in drill 2 A2, and this ADR pins it: with a unit installed, there is no
fallback to an unmanaged spawn. The unmanaged spawn survives only for hosts with
no service manager (Termux, a bare checkout), which is not this host.

**A stopped unit is startable whatever systemd recorded about its last exit.** A
`systemctl --user stop` whose gateway is killed on the way out — the shutdown
watchdog exits 1 after a drain that wedges for 360 s — leaves the unit
`ActiveState=failed`, and `start` clears that state and runs it (measured on a
throwaway user unit, 2026-11-28). That is state `S` of §4, not a refusal: the
service probe asks `systemctl … start` for it exactly as for `inactive`, and the
identity check still binds the unit. Before that, the probe answered
`service_failed` for `failed`, so a client that found a stopped unit started
nothing and the host stayed without a gateway — §4's `S` row was only true for a
unit that happened to exit 0.

The alternative — the CLI starts a gateway and the unit adopts the already-serving
pid through `PIDFile=` — loses for five mechanical reasons:

1. **The adopted pid is outside the unit's cgroup.** `KillMode=mixed` sends
   SIGTERM to the main process but SIGKILL to the control group
   (`systemd.kill(5)`), so a gateway that ignores SIGTERM survives its own unit
   stop and the next start makes two.
2. **The unit loses accounting and OOM policy for the one process that matters.**
   `Memory=`, `Tasks=`, `CPU=` and `OOMPolicy=continue` (ODL-335) all describe a
   cgroup the adopted pid is not in.
3. **`systemctl status` and `is-active` would claim a supervisor that does not
   exist.** Journal attribution goes too: the adopted process keeps the stdout it
   was started with, not the unit's `StandardOutput=journal`.
4. **It changes the normal start path.** `Type=forking` requires `gateway run` to
   daemonize; the no-owner start forks, the stray-owner start does not, and the
   process is two different shapes depending on the state.
5. **It is invisible to the CLI's own check.** Hermes' identity verifier reads
   `ExecStart`, `Environment`, `ExecStartPre` and friends; it does not read
   `Type=` or `PIDFile=`. The CLI would report a supervised unit whose supervisor
   is a pointer.

### 3.3 When the lock is held: a supervised start takes over, it does not attach

**The trigger is this home's runtime lock, not the host record.** A supervised
`gateway run` takes the host over whenever a live pid owns *either* the host
gateway record *or* this profile home's `gateway.lock` / `gateway.pid`. The
second shape is reachable today and is the one that still loops: when
`host_gateway()` finds no record, `gateway/host_attach.py::decide` returns
`START`; `gateway/run_bootstrap.py:807-809` then finds the live pid through
`get_running_pid()` and calls
`_start_gateway_replace_existing_instance(pid, replace=False)`, which prints “did
not publish a host record” and returns `False`, so
`hermes_cli/gateway.py:4545-4547` exits **1** — and under `Restart=on-failure`
with `RestartSec=5` and no start limit that is a `Scheduled restart job` every
five seconds. The supervised start applies the handover below to that pid too.

The handover is what `--replace` does — but **without the flag**, so the unit's
command stays inside the identity allowlist:

1. prove the target: the same fail-closed rule `--replace` already uses
   (`gateway/run.py::_replace_target_belongs_to_other_profile`) — this home's
   pid record must name that pid with the live start time, carry a stamped
   `hermes_home`, and the live argv must not contradict it; a record that
   predates the stamp, names another home, or fails the start-time check is
   **unprovable**, and is never signalled;
2. write the takeover marker for the foreign pid (so it exits 0, not 1);
3. SIGTERM it and let its own drain run — up to `agent.restart_drain_timeout`
   plus the 30 s teardown envelope (330 s), clamped below `TimeoutStopSec=420`;
4. if it is still alive, SIGKILL, then reap its children and remove its pid file;
5. claim the host lock and serve.

The new process is the unit's MainPID from the moment systemd forks it; it
becomes the serving pid when the handover completes. Clients in the window see
the old owner `ready` (it still serves in-flight turns) and the new one
`starting`; `ensure` returns ready once either serves. A handover that cannot
complete — the target cannot be proven ours, or survives SIGKILL — exits **78**
with a `gateway_takeover_refused` log line, so the unit parks (MainPID 0, one
gateway still serving) instead of looping.

This is one layer of two. The other is the exit code: a supervised **ATTACH**
(no takeover applied, e.g. an older checkout) exits **0** and parks the unit
under `Restart=on-failure`, not 75. Only a transient refusal (an owner that has
not answered yet) and a lost host-lock race keep 75. A partial or stale patch
therefore still cannot produce the 135-row storm: it parks instead.

### 3.4 The exit-code contract and the unit directives

| Exit | Meaning | Unit reaction |
|---|---|---|
| 0 | clean: operator stop, idle exit, nothing to do (attach) | parks under `Restart=on-failure` |
| 1 | crash or startup failure | relaunch after `RestartSec=5` |
| 75 | transient: drain-aware relaunch, lost host-lock race, liveness watchdog | `RestartForceExitStatus=75` relaunches after 5 s |
| 78 | permanent: config refusal, takeover refused | `RestartPreventExitStatus=78` parks the unit |

One directive changes, and this host already carries it:
`/root/.config/systemd/user/hermes-gateway.service.d/restart.conf` has set
`Restart=on-failure` since 2026-11-25 15:13, and `systemctl --user show
hermes-gateway -p Restart` reads `on-failure` today. What is pending is the
**tracked copy** — `deploy/hermes-gateway/restart.conf`, which `t_542ba140` adds
so the next host gets the rule — not a change to this host's unit. The exact
directive set, one change and nothing else:

| Directive | Base unit | Decision | Where |
|---|---|---|---|
| `Restart` | `always` | **`on-failure`** | drop-in `deploy/hermes-gateway/restart.conf` |
| `ExecStart` | `…/hermes gateway run` | unchanged (identity allowlist) | base unit, Hermes-generated |
| `RestartSec` | `5` | unchanged | base unit |
| `RestartForceExitStatus` | `75` | unchanged | base unit |
| `SuccessExitStatus` | `75` | unchanged | base unit |
| `RestartPreventExitStatus` | `78` | unchanged; the takeover refusal uses it | base unit |
| `StartLimitIntervalSec` | `0` | unchanged — the no-storm guarantee is the takeover and the park, not rate limiting | base unit |
| `Type` | `simple` | unchanged — no `PIDFile`, no `forking` | base unit |
| `KillMode` / `KillSignal` | `mixed` / `SIGTERM` | unchanged — SIGTERM reaches the MainPID, the drain runs | base unit |
| `TimeoutStopSec` | `330` → `420` | unchanged | `drain.conf` |
| `OOMPolicy` | `continue` | unchanged | `oom.conf` |
| `ExecStop` / `ExecStopPost` | stop mark / cgroup cleanup | unchanged | base unit |

Linger (`loginctl enable-linger root`, measured `Linger=yes`) is the boot half:
the user manager, and so the unit, exists before any CLI can start a gateway. It
is a host setting, not a directive, and the boot check in `OPERATING.md` proves
it.

### 3.5 The drain and takeover protocol

A gateway passes through four lifecycle states — `absent`, `starting`, `ready`,
`draining` — and returns to `absent` when it is gone; the same module carries
three refusal verdicts (`incompatible`, `inaccessible`, `conflict`) for an owner
that will not serve (`gateway/runtime_contract.py:6-8`). A restart's after-turn
wait is `draining` with `drain_reason=restart_wait` and remains attachable; a
stop drain is `draining` with no reason and is not.

- **On SIGTERM or takeover**, the gateway stops accepting new turns
  (`runtime_draining`), keeps in-flight turns running, and drains for up to
  `agent.restart_drain_timeout` (300 s, `config.yaml`). New work is refused, not
  queued.
- **A client** that races the drain gets `Gateway draining: not_ready`
  (`hermes_cli/gateway_client.py`), attaches again when the next owner is ready,
  or waits out `restart_wait` to answer a parked approval.
- **An in-flight card run** that cannot finish is closed by its owner with an
  explicit `worker_lost` event (`gateway/session_kanban.py::record_worker_loss`),
  not left owned. The board sweep books the run (`stale_lock=… [managed worker
  lost: …]`), returns the card to ready — or to review when the run carried
  `retry_status: review` — and resets `consecutive_failures`. No human step.
- **A cron session** inside the envelope completes. One cut off by the hard drain
  is marked `failed`/`interrupted` by the escalation, and the successor
  **re-fires the cut occurrence** when the job declares
  `resume_after_restart: true` (one completion; up to three `resume_attempts`): the
  re-fire carries the cut occurrence's `scheduled_instant`, the cut attempt
  counts no completion, and the job's output is delivered exactly once (the cut
  attempt's `delivery_outcome` is not `delivered` or `queued`; a queued send
  suppresses the re-fire — the patch reads the job's `last_delivery_queued` at
  the failed mark). The envelope stays the 300 s shutdown bound — it does **not**
  grow to the longest job. A job without the flag must fit the envelope or
  accept a named cut. The check is the before/after
  `hermes -p <profile> cron history <job>` lines: the cut row plus a
  `completed` row carrying the same `scheduled_instant`, and the cut row's
  `delivery_outcome` not `delivered`/`queued`. The trigger is the job's flag and
  a failed `mark_job_run`, not the stop's cause: a crash takes the same path,
  deliberately, because the job declared its side effects idempotent.
- **The cron contract is I6, not an envelope.** The follow-up's all-store
  measurement (`t_f6910c4e`, §2; `37-all-stores-sweep.txt`) found the longest
  observed and completed execution at 10,135 s (2 h 48 m 55 s, the `default`
  profile's `Odile upskill session`, job `1492465f2043`) and its longest cut run
  at 7,307 s (2 h 1 m 47 s, `interrupted`); the next longest are 3,903 s (65 m
  3 s, cut by an ownership loss) and 3,428 s (57 m 8 s), and the CoS pulse's max
  is 2,587 s (43 m 7 s). A drain that covered 10,135 s would make every systemd
  restart or takeover wait up to 2 h 50 m — 33.8× the current bound — grow the
  shutdown-watchdog leash and `TimeoutStopSec` with it, and leave a wedged unit
  unkillable for that long; `cron_drain_timeout` is clamped under that leash, so
  raising it alone buys at most 50 s (300 s → 350 s). The re-fire is the smaller
  contract:
  it holds for a job of any length, keeps the 300 s stop, and is checked by a
  pair of ledger rows rather than by a stopwatch. It is opt-in because a re-fire
  repeats the job's side effects; a job whose side effects are local or
  idempotent declares it, a post or a charge does not. The cap is three
  `resume_attempts` per occurrence, so a restart storm cannot multiply a
  20-minute job; after the cap the natural next slot runs and the job records
  `resume_exhausted`. A planned drain marked the same cut twice before the
  re-cut — the dying gateway's restart-safe worker exit and the successor's
  reconcile — so the 21:00Z drill was at 2/3 before its re-fire; the fix merged
  at `25d3307c` keys the coalescing on the previous mark's audit pair, so one
  cut spends one attempt and the post-cut budget is three re-fires, not one
  (README §7.14/§7.15). A successor does not need a new hook: the cut mark puts
  `next_run_at` back to the consumed occurrence and the ordinary due scan fires
  it, with the existing fire claim fencing the cut worker's release (a killed
  worker's 300 s claim TTL is the bound).
- **The lifecycle ledger** is the forensic proof: the single graceful-exit funnel
  calls `mark_exited` — `gateway/run.py::_exit_after_graceful_shutdown` →
  `_mark_exited` → `gateway/lifecycle_ledger.py`, and the two watchdog exits
  call it directly at `gateway/shutdown_watchdog.py:174` and
  `hermes_startup_watchdog.py:172` — so `state/gateway.lifecycle.json` reads
  `phase=exited` and the next boot writes no `gateway.previous_unclean_exit`
  line for that pid. **No ledger edit is needed and no card touches
  `gateway/run.py`**: the funnel already exists; `0002` only makes the run and
  cron outcomes explicit. A takeover the target survives writes the same clean
  exit on the old owner (the marker is consumed by its SIGTERM handler, which
  then drains and exits 0); a SIGKILL fallback leaves the previous life unclean,
  which is the truth — the process was killed, and the takeover does not forge a
  clean exit.
- **The ledger line and the run outcome are the contract**: a planned restart
  leaves a clean previous life and a reclaim, never `exited UNCLEANLY (no exit
  path ran)`.

### 3.6 Zero owners: a dead-man outside the gateway

Every state in §4 assumes a client exists to ask. `S` is repaired by a CLI call;
`F′` parks the unit while an unprovable owner keeps serving. The missing state is
the one between them: the unit parked at 78, the console owner died, and no
client is left — because the board, the dispatcher, the cron scheduler and the
five-minute watchdog were all children of the gateway that is gone.

Measured 2026-11-28/29. The unit stopped at 22:04:39Z, started at 22:04:44 and
attached to the console owner ("The host gateway already serves profile
'default' — nothing to start"), stopped again at 22:05:17, and at 22:06:11 the
next start printed `gateway_takeover_refused: PID 624470 holds this home's
gateway lock and cannot be proved ours` and exited 78.
`RestartPreventExitStatus=78` parked it (`ActiveState=failed`, `MainPID=0`). The
console owner — the ODL-355 verify drill's (`t_e45873ef`) — served until its
transient scope ended at 22:16, then nothing served. The next `Started
hermes-gateway.service` row is 2026-11-29T12:43:16Z, a root SSH start: 14 h
37 m. Eight live card runs were lost (the watchdog reclaimed them at 12:43:35),
the 00/03/06/09 pulses never fired (`hermes cron list` records the 00:00 run at
12:43:16, 12 h 43 m late), and the off-host watcher could not see it: it probes
`https://odile.fyi/health`, which `odile.service` kept answering.

**The check.** `odile-gateway-deadman.timer` is a *system* timer on HQ:
`OnCalendar=*:0/1`, outside the gateway's cgroup and outside the user manager
the unit belongs to. It runs `deploy/hermes-gateway/gateway-deadman.py`, which
asks three independent questions and acts only when all three say no:

| Signal | Command | "No owner" |
|---|---|---|
| unit | `systemctl --user show hermes-gateway -p ActiveState -p MainPID` | `ActiveState` is `inactive` or `failed` (`activating`/`deactivating` is systemd supervising) |
| process | the argv-adjacent `gateway run` scan, the strict form of `pgrep -af '[g]ateway run'` | no pid |
| answer | `discover_gateway_endpoint('/root/.hermes')` — the CLI's own read-only discovery | `absent` (`ready`/`starting`/`draining` is an owner; `inaccessible`/`incompatible`/`conflict` is an owner a human must repair) |

The decision is a five-way classification:

- `owned` — a `gateway run` process exists, or discovery answers
  `ready`/`starting`/`draining`: nothing; ping the dead-man.
- `supervised` — the unit is `active`/`activating`/`deactivating`: nothing; ping.
- `updating` — `hermes update` owns the install; the CLI's own fence
  `hermes_cli.update_lock.update_in_progress` says its marker is live or the
  checkout lock is held: nothing; ping. The update stopped or drained the gateway on purpose and starts
  it again with the new checkout; a dead-man that started the unit here would
  run `gateway run` against a half-written tree.
- `zero-owner` — all three signals say no: after **two consecutive ticks** (the
  debounce against a restart's `inactive` instant) start
  `hermes-gateway.service`, at most three attempts, 300 s apart, then stop and
  let the silence page.
- `ambiguous` — no unit and no process, but discovery cannot prove `absent`
  (`inaccessible`, `incompatible`, `conflict`, an import or bus failure):
  nothing, and **no ping** — the check has lost the ability to prove a gateway
  serves, and that is what Savio must hear.

**The first drill failed, and that is the most useful line in this section.**
2026-11-29, `t_64f74e30`: the unit was parked exactly as on 11-28 (console owner
serving, `systemctl --user start` → exit 78, `ActiveState=failed`,
`MainPID=0`), then the console owner was killed at 15:30:03Z. The host was
zero-owner for 905 s. The dead-man ticked sixteen times and never started it:
every tick classified `ambiguous` with `probe=inaccessible`. Cause, measured in a
transient unit carrying the dead-man's own properties: the CLI's
`_is_gateway_runtime_lock_active_strict` opens `<home>/gateway.lock` with `r+`
(a non-blocking flock to tell a reservation from an absence, plus the 0644→0600
upgrade), and `ProtectHome=read-only` made that open raise
`OSError [Errno 30] Read-only file system`; `missing_owner_state` then answered
`inaccessible` — for every host, for ever. With an owner present the probe is
never consulted (`processes` decides first), so no hermetic test had exercised
it. The page worked (an `ambiguous` tick stops the ping), which is why the loss
was visible at all; the repair did not. The check's own flips name it: down at
15:35:00Z, five minutes after the last owner died, and up at 15:46:03Z when the
driver's cleanup brought the unit back — no ping in between.

Three changes, all in this card:

- the unit grants write to exactly the two paths the CLI's lock probe touches —
  `ReadWritePaths=/root/.hermes /root/.local/state/hermes` — and keeps the rest
  of `/root` read-only. The third signal now runs with the CLI's own authority;
  there is no vendored reimplementation of the lock verdict to drift;
- `ExecStartPre=… --self-check` is a canary: a tick whose home lock exists but
  is not writable in the unit's filesystem view fails *before* the ping, so a
  structurally dead probe pages Savio within five minutes and shows in
  `systemctl --failed` instead of holding a silent `ambiguous`;
- the tick line names the lock (`lock=0600/ro`) whenever the probe is not an
  owner, and `--probe` prints all three signals, the verdict and the lock view.
  The failure above took twenty minutes to explain from `probe=inaccessible`
  alone.

`inaccessible` stays `ambiguous`. Treating "no process, no unit, discovery
refuses" as absence would start the unit on a genuinely foreign lock — the
exit-78 park-then-fail loop, three attempts, then a page — and would hide a
broken third signal instead of repairing it.

**The repair is `systemctl --user start hermes-gateway.service`** — the same
command §3.1 makes the only start. The dead-man does not call `hermes gateway
ensure`: with a unit installed the CLI starts the unit anyway (§3.2), but on a
host whose unit file is missing `ensure` falls back to `spawn-unmanaged`, which
would break I1. `systemctl start` either starts the installed unit or fails; a
failure is recorded and the page follows.

**The page is a dead-man too.** While the classification is `owned`,
`supervised`, `updating` or `held`, the script pings a Healthchecks.io check
(`/etc/odile-deadman/gateway.ping`, mode 0600 root, through
`/usr/local/sbin/odile-deadman-ping gateway`); while it is `zero-owner` or
`ambiguous` the ping stops. The check is `timeout=60, grace=240` in the existing
project, so five minutes without a ping email Savio. No Matrix token lives on
HQ for this, and the path does not depend on the gateway, on Hermes, or on this
script. A dead host is still the existing `HQ alive` check's.

**A planned stop is held, not raced.** `systemctl --user stop` is a legitimate
operation (drills, maintenance), and the dead-man would undo it within two
minutes. The operator creates `/etc/odile-gateway-deadman/hold` first; the
script then leaves the unit alone and keeps pinging, and `rm` resumes
supervision. A forgotten hold hides a real loss — the price of an explicit
operator hold, and the reason it is named here rather than inferred from
`Result=`.

**Why this is not the timer §5 rejects.** That alternative starts the unit every
N minutes *whatever the host is doing* — a second supervisor, and it papers over
ownership. This timer's steady-state action is nothing: it reads the unit, the
process table and the CLI's discovery, and it starts the unit only in the one
state where every other owner is provably absent. It cannot restart a healthy
unit, cannot fight systemd's own `Restart=` handling, and cannot appear beside a
console owner. The predicate, not the cadence, is the decision.

**What it does not cover.** A unit that is `active` but whose gateway never
answers is left to systemd and the in-process shutdown watchdog (exit 75
relaunches it); a dead user manager is `ambiguous` and pages; a dead host is the
`HQ alive` check; a `held` host is uncovered by construction; and a home whose
`gateway.lock` the unit cannot open `r+` is covered by the `--self-check` canary,
not by the decision — it pages, it does not start.

The artifacts are `deploy/hermes-gateway/gateway-deadman.py`,
`odile-gateway-deadman.service` and `odile-gateway-deadman.timer` (installed at
`/opt/odile-gateway-deadman/` and `/etc/systemd/system/`, §6). State lives at
`/var/lib/odile-gateway-deadman/state.json` — the last tick, the zero-owner
window, the attempts and the last start result — and
`gateway-deadman.py --status` prints it.

## 4. Behaviour matrix

`R` = unit active and owns; `S` = unit stopped, no serving gateway; `F` = unit
stopped, a foreign pid holds the host lock and serves; `F′` = the same kind of
foreign pid holds this home's `gateway.lock` / `gateway.pid` but publishes no
usable host record — the state `gateway/run_bootstrap.py:44-45` names (“an older
build, or an unwritable lock directory”); `Z` = `S` observed with no client —
the unit is stopped, no `gateway run` process exists and the CLI's discovery
answers `absent`, so the dead-man of §3.6 is the only actor left. “CLI” is any
`hermes` client entrypoint that needs a gateway (chat, TUI, cron, `gateway
ensure`).

| State | CLI call | `systemctl --user start` | `systemctl --user restart` |
|---|---|---|---|
| **R** | discovery is `ready`; attaches; no start; exit 0 | no-op (already active); MainPID unchanged | planned-stop marker, drain ≤ 300 s inside `TimeoutStopSec=420`, new ExecStart owns; 0 restart rows |
| **S** | `start-service` → `systemctl … start`; waits; `ready`; MainPID owns; 0 rows | starts; claims lock; MainPID owns; 0 rows | stop is a no-op, then start; MainPID owns; 0 rows |
| **Z** | if any client calls, it is `S`; with no client the dead-man of §3.6 does the same after two ticks | starts; claims lock; MainPID owns; 0 rows | stop is a no-op, then start; MainPID owns; 0 rows |
| **F** | discovery is `ready` (the foreign owner serves); attaches; **creates no second gateway**; the unit stays inactive until an explicit start | takeover: marker, SIGTERM, drain ≤ 330 s, SIGKILL if needed, claim; MainPID owns after the handover; 0 rows | same as start (inactive stop is a no-op); takeover; MainPID owns; 0 rows |
| **F′** | `ready` when the owner answers its own control socket, `starting` (wait-owner) when it does not; either way it attaches or waits, **creates no second gateway**, and the unit stays inactive | takeover by lock pid: proof, marker, SIGTERM, drain ≤ 330 s, SIGKILL if needed, claim; MainPID owns; an unprovable record exits 78, unit parked, foreign owner serving; 0 rows | same as start (inactive stop is a no-op); 0 rows |

Three notes the matrix does not show. In `F` and `F′`, an ordinary client call
does **not** restart a unit an operator stopped — the repair is an explicit start
(or the boot check); in `F′` the client cannot even see an absent owner while the
lock is held, so when the owner does not answer it waits and reports `starting`.
In `F` and `F′`, a takeover that cannot prove the target exits 78: the unit reads
`failed`, MainPID is 0, the foreign gateway still serves, and the journal names
`gateway_takeover_refused`; no loop. An unprovable owner is a human repair, not a
unit SIGTERM: the refusal prints the pid and the remedy (`hermes gateway stop`, or
remove the stale PID record), and `hermes gateway run --replace` from a console
refuses by the same fail-closed rule.

## 5. Alternatives rejected

| Alternative | Why it loses |
|---|---|
| `Restart=always` kept, attach path unchanged | the measured 135-row storm; `RestartForceExitStatus=75` restarts even under `on-failure` |
| `RestartPreventExitStatus=75` added | parks the drain-aware relaunch too (`NRestarts=0`, `failed`), so a self-restart leaves the host without a gateway |
| `--replace` in `ExecStart` (the first ODL-355 attempt) | `service_identity_unverified`, exit 7, whenever the gateway is not answering; the CLI then cannot start the unit (drill A). Upstream retired its own `20-replace.conf` for the same reason |
| `ExecStartPre=hermes gateway stop` | the identity verifier rejects any `ExecStartPre`; same exit 7 |
| `PIDFile=` / `Type=forking` adoption | §3.2: outside the cgroup, no accounting, SIGKILL misses it, invisible to the CLI check |
| A blocking `ExecStart` that waits for the lock | MainPID would name a waiter, not the serving gateway; `pgrep -af 'gateway run'` would show two; `is-active` would claim a service the host does not have |
| A timer that starts the unit every N minutes | a second supervisor, and it papers over ownership instead of deciding it. **Kept as the rejection for that shape only:** §3.6's timer runs every minute and acts only when the unit is stopped, no `gateway run` process exists and discovery answers `absent`; its steady-state action is nothing, so it cannot restart a healthy unit or fight systemd's own restart |
| `OnFailure=` on the user unit, starting the unit again | fires only on a transition to `failed`, so a plain `inactive` stop (and the `S` half of the incident) is invisible; it lives in the same user manager as the unit it repairs; and an `OnFailure` job that starts its own unit is a job-ordering knot |
| A user timer (`systemctl --user`) instead of a system timer | the same user manager whose unit parked — the check must outlive the manager, not share its failure domain |
| The off-host watcher plus a public gateway probe | a new public surface, or an inbound path from `hqrecover` with a standing credential, to answer "does the gateway serve" — and it can only page, not start the unit. It is a trust-boundary change this ADR may not make |
| `hermes gateway ensure` as the repair | with a unit installed it starts the unit (§3.2), but on a host whose unit file is missing it falls back to `spawn-unmanaged` and breaks I1. `systemctl --user start` either starts the installed unit or fails |
| Extend the stop envelope to the longest job (`restart_drain_timeout` ≈ 10,200 s, `TimeoutStopSec` ≈ 10,300 s) | the longest observed and completed execution is 10,135 s (2 h 48 m 55 s, the default profile's `Odile upskill session`, `1492465f2043`), not the 3,903 s the first sweep found nor the 1,413 s the follow-up card quoted; every `systemctl --user restart` and takeover could then wait up to 2 h 50 m, the shutdown-watchdog leash (drain + 60 s) and the unit's stop envelope grow with it, and a wedged gateway is unkillable for that long. `cron_drain_timeout` is clamped under the leash, so raising it alone buys at most 50 s. The envelope is a shutdown bound, not a function of the slowest job (§2, §3.5) |
| Bound every long job under 300 s (option 3) | fifteen jobs have a retained run over 300 s, the five longest 2 h 49 m, 65 m, 58 m, 57 m and 43 m; a 300 s cap cuts near-complete runs and loses their output by design, and an LLM turn cannot be given a hard runtime without a product redesign that turns it into a script job. It also re-introduces the same maintenance rule with a smaller number |
| Resume the cut agent session (`resume_pending` semantics) | the transcript is resumable, but the tail tool call can re-execute and the canonical cron path deliberately pauses an unknown admission rather than replaying it (`cron/scheduler_authority.py::reconcile_pending`). The re-fire is the smaller, testable contract; a session-level resume is a later upgrade if a re-fire's duplicate side effects prove unacceptable |
| Park-only (ATTACH exits 0, no takeover) | stops the storm but leaves I2 false in state `F`; kept as the fallback layer inside §3.3, not as the decision |

## 6. Deployment, reversibility, and the post-update check

**Superseded route.** This section is the record of the patch era, not a standing
instruction. The behaviour change *was* a patch to the Hermes checkout, following the
`t_0284f0cf` practice: edit the checkout, save the diff as a tracked patch artifact, and
re-apply it after an update if the autostash conflicts. That was the shape before the
v1.0.0 replay. ADR-011 retired the route: the behaviours now ride the fork branch
`odile/v1.0.0`, whose newest head HQ runs, and the artifacts retired in two halves
(below). Never re-apply a patch, and never check the live checkout out at an older sha
(ADR-011 §3.6).

**Retired 11 December 2026 (`t_62997dfb`, ADR-011 §3.4.5).** The three rows below that
name `patches/0001`–`0003` are history: the files are deleted, because the fork branch
`odile/v1.0.0`'s commits (`b83ebb22834` for the takeover and the Kanban hand-off,
`fc41600a53d` for the cron re-fire) carry the behaviours, and `check-takeover.py` asserts
those symbols instead of a patch that applies. The `apply-patches.sh` row stays: over the
now-empty `patches/` the script prints `no patches` and exits 0, so the post-update step
is still safe to run, and the suite pins that (the pin card `t_6e5d4367` deletes the
script). The rows stay for the history of who owned each hunk.

**Retired 10 December 2026 (`t_6e5d4367`, ADR-011 §3.4.5).** The three rows
below that name `patches/0001`–`0003` and the `apply-patches.sh` row no longer
ship: the files are deleted, the behaviours ride the fork branch
`odile/v1.0.0`'s commits, and `check-takeover.py` asserts their symbols instead
of a patch that applies. The rows stay for the history of who owned each hunk.

| Artifact | Owner card | Touches |
|---|---|---|
| `deploy/hermes-gateway/restart.conf` | `t_542ba140` | the one unit directive |
| `deploy/hermes-gateway/patches/0001-supervised-takeover.patch` | `t_542ba140` | `hermes_cli/gateway.py` (takeover hook, supervised ATTACH exit 0), `gateway/run_bootstrap.py` (proof of the lock holder, the no-host-record takeover branch, 330 s takeover wait), `hermes_cli/gateway_runtime_service.py` (a unit systemd marked `failed` is startable — §3.2, §4 state `S`) |
| `deploy/hermes-gateway/patches/0002-drain-and-reclaim.patch` | `t_436574a6` | `gateway/run_shutdown.py`, `gateway/session_managed_worker.py`, `gateway/session_kanban.py` — the reclaim and cron contract of §3.5 |
| `deploy/hermes-gateway/patches/0003-cron-resume-after-restart.patch` | `t_f98f1f1d` | `cron/jobs.py` — the `resume_after_restart` re-fire of a cut occurrence in `mark_job_run`: reset `next_run_at` to the consumed occurrence, do not count the cut attempt, keep the delivery guard, cap `resume_attempts` at three re-arms, and keep `last_resume` as the audit link. No new scheduler hook: the successor's due scan fires it. |
| `tests/test_cron_resume_after_restart.py` | `t_f98f1f1d` | the flag on/off, the one-occurrence count, the delivery guard, the extra/one-shot exclusions, the three-re-arm cap, and the checkout-carries-the-re-fire check (fail-not-skip once the checkout exists). |
| `deploy/hermes-gateway/apply-patches.sh` | `t_542ba140` | applied `patches/*.patch` in name order after `git apply --check`; `--reverse` reverted; idempotent. Since `t_62997dfb` the directory is empty, so it prints `no patches` and exits 0; `t_6e5d4367` deletes the script. Never run against the live checkout (ADR-011 §3.6) |
| `deploy/hermes-gateway/check-takeover.py` | `t_542ba140` | exit 1 when the hook, the exit contract, or the pinned branch's takeover/hand-off/re-fire symbols are absent from the checkout; skipped when the checkout is absent. Its patch-path rows retired with the artifacts (`t_62997dfb`); the symbol/commit check stays (ADR-011 §3.4.5) |
| `deploy/hermes-gateway/gateway-deadman.py`, `odile-gateway-deadman.service`, `odile-gateway-deadman.timer` | `t_64f74e30` | §3.6: a *system* timer outside the gateway and its user manager, the three-signal decision, the start and the dead-man ping; the unit's `ReadWritePaths=` grant for the lock the CLI's probe opens `r+`, and the `--self-check` canary that fails the tick (and so pages) when that lock is not writable |
| `tests/test_gateway_deadman.py` | `t_64f74e30` | the decision table, the two-tick confirmation, the 300 s retry and three-attempt cap, the hold, the ping rule, the argv-adjacent process scan, the sandbox contract (`ReadWritePaths=`, `ExecStartPre=… --self-check`, the `lock=` token, `--probe`), and the tracked unit/timer contract |
| Healthchecks.io check `HQ gateway` + `/etc/odile-deadman/gateway.ping` | `t_64f74e30` | the page: `timeout=60, grace=240` in the existing project, pinged while an owner serves or a hold/update explains its absence, silent on `zero-owner` and `ambiguous`; no Matrix token on HQ |
| `tests/test_gateway_unit_dropins.py` | `t_542ba140` | `restart.conf`, the no-drop-in-overrides-identity rule, and the lock-held start path with the exit-code contract (lifted from `odl/ODL-355` and extended) |

The three patches touched disjoint files, so the cards ran in parallel; apply order was
name order, `0001` safe alone (the takeover drains through the handler the gateway already
has), `0002` making the in-flight run and cron outcomes of §3.5 explicit, and `0003` inert
until a job declares `resume_after_restart`, so a fleet could take it before the flag.
They are retired now; the behaviour order is the branch history's.
`tests/test_gateway_unit_dropins.py` existed only on the superseded `odl/ODL-355` branch
at the time (head `0580d2a`, five tests over the two drop-ins); `t_542ba140` lifted it to
`main` and added the lock-held start path, the exit-code contract, and the symbol check.

`hermes update` no longer autostashes a patch (there is none); after every update, run
`check-takeover.py` and
`systemctl --user show hermes-gateway -p ExecStart` (still `… gateway run` with
no flag), then `hermes gateway ensure --json` (`state: ready`).

The dead-man's install is four files and one check: the script at
`/opt/odile-gateway-deadman/gateway-deadman.py` (0755), the two units at
`/etc/systemd/system/` (0644), `systemctl daemon-reload && systemctl enable
--now odile-gateway-deadman.timer`, and the Healthchecks ping URL at
`/etc/odile-deadman/gateway.ping` (0600 root). Its state is
`/var/lib/odile-gateway-deadman/state.json`; `--dry-run` prints the decision
without starting or sending anything, `--status` prints the state, `--probe`
prints the three signals, the verdict and the lock view (what a failed drill
needs), and `--self-check` is the unit's `ExecStartPre` canary. A
`systemctl --user stop` that an operator means is marked by
`/etc/odile-gateway-deadman/hold` (see §3.6).

**Reversibility.** Two-way. Removing `restart.conf` and running `systemctl --user
daemon-reload` restores `Restart=always`; reverting the pin to the pre-replay commit
(`e89b13c77b`) plus a unit restart restores the attach behaviour (`apply-patches.sh
--reverse` is a no-op over the retired `patches/`); `systemctl disable --now
odile-gateway-deadman.timer` and removing the two unit files stops the dead-man
(one more `daemon-reload`), and nothing else reads its state. The unit file
itself is never edited (Hermes rewrites it on update; drop-ins survive, the same
rule as `drain.conf` and `oom.conf`). The decision stops being cheap only if a
future Hermes release changes `_attach_to_host_gateway_or_guard` or the identity
allowlist; the branch's commits and `check-takeover.py` name exactly what to
re-verify. The dead-man's one dependency on the checkout is
`discover_gateway_endpoint`; a release that removes it makes every tick
`ambiguous` (no start, no ping) — a page, not a silent failure, and the exact
signal to re-verify after an update.

## 7. Definition of Done mapped to runnable checks

| DoD bullet | Check | Pass |
|---|---|---|
| One gateway, unit owns it, no storm after boot or restart | `systemctl --user restart hermes-gateway`; then `mp=$(systemctl --user show hermes-gateway -p MainPID --value)`; `pgrep -af '[g]ateway run'`; `journalctl --user -u hermes-gateway --since '-10 min'` | `mp` is non-zero, exactly one `gateway run` line and its pid equals `mp`, 0 `Scheduled restart job` rows, `NRestarts=0` |
| A CLI call while the unit is stopped leaves the unit owning | `systemctl --user stop hermes-gateway`; `hermes gateway ensure --json`; re-read `MainPID` and `pgrep -af '[g]ateway run'` | `state: ready`, `endpoint.supervisor: systemd`, one line, `MainPID` equals its pid |
| The foreign-pid state is repaired by a start | stop the unit; start a console `gateway run` with the supervisor markers unset (`env -u INVOCATION_ID -u HERMES_GATEWAY_EXTERNAL_SUPERVISOR hermes -p default gateway run --quiet &`) and wait for `hermes gateway ensure --json` to read `ready`; `systemctl --user start hermes-gateway`; re-read `MainPID` and `pgrep -af '[g]ateway run'`. For `F′`, with the same console owner still serving, `mv ~/.local/state/hermes/gateway-locks/host-gateway.json` aside — the order is the test: a starting gateway publishes the record at host-lock claim (`gateway/run.py:4765-4774`) and republishes it at channel-ready (`gateway/run.py:4908-4926` via `gateway/run_bootstrap.py:895`) and on a profile rescan (`gateway/run_adapters.py:1081`), so a record moved aside before the console start is republished and the step only re-tests `F`; confirm the record is absent (`test ! -e ~/.local/state/hermes/gateway-locks/host-gateway.json`) while `~/.hermes/gateway.pid` still names the console pid, then `systemctl --user start hermes-gateway` (or start the owner with `HERMES_GATEWAY_LOCK_DIR` naming a path that cannot be opened — `COULD_NOT_OPEN` — for the same state with no ordering window) | one line, `MainPID` equals its pid, the foreign pid gone, 0 rows; or exit 78 with `gateway_takeover_refused` and one gateway still serving — the same for `F′` when the owner's pid record proves `hermes_home`, and 78 when it does not |
| Restart with a card running is graceful | run a drill card whose worker sleeps; `systemctl --user restart hermes-gateway`; `hermes kanban show <task>`; before/after `hermes -p <profile> cron history <pulse>`; `state/gateway.lifecycle.json` | the run ends `worker_lost` and the card is re-claimed; the pulse's cut row is `failed`/`interrupted` and a `completed` re-fire carries the same `scheduled_instant` (a job without `resume_after_restart` that finishes inside the envelope reads `completed` directly); `phase=exited`; no `gateway.previous_unclean_exit` for that pid. The 21:00Z drill reads exactly this: five runs reclaimed, cut `85c816ea…` → re-fire `fe0156be…` completed, same `scheduled_instant` (README §7.14) |
| The unit is the command the CLI can verify | `systemctl --user show hermes-gateway -p Restart -p RestartForceExitStatus -p RestartPreventExitStatus -p ExecStart -p TimeoutStopUSec -p OOMPolicy -p KillMode`; `python3 deploy/hermes-gateway/check-takeover.py` | `Restart=on-failure`, `75`, `78`, `ExecStart=… gateway run`, `7min`, `continue`, `mixed`; the checker exits 0 |
| OPERATING.md records the rule | `grep -n 'systemctl --user show hermes-gateway -p MainPID' docs/ops/OPERATING.md`; `grep -n 'systemctl --user restart hermes-gateway' docs/ops/OPERATING.md`; `grep -n 'hermes gateway ensure' docs/ops/OPERATING.md`; `grep -ni 'takeover' docs/ops/OPERATING.md`; `! grep -q 're-runs the same attach and parks' docs/ops/OPERATING.md` | the three commands are present with their expected output; the page names the takeover and the 78 park fallback, and the pre-0001 sentence `re-runs the same attach and parks` is gone |
| A parked unit with no owner returns by itself | drill 1 (transcript `docs/ops/evidence/2026-11-29-gateway-deadman/`): park the unit as on 2026-11-28 — an `F′` console owner with no host record and an unprovable pid record, then a start that exits 78 — then kill the owner and wait for the timer | within fifteen minutes `ActiveState=active`, a non-zero `MainPID`, one `pgrep -af '[g]ateway run'` line equal to it, and one dead-man journal line `zero-owner … action=start`; the before rows show `ActiveState=failed`, `MainPID=0`, the console pid |
| A healthy unit is not restarted | drill 2, 30 one-minute samples of `systemctl show` and `pgrep -af '[g]ateway run'` | `MainPID` unchanged, exactly one `gateway run` line, 0 `Scheduled restart job` rows since the drill start, and the dead-man's `starts_total` unchanged |

The drills restart the gateway, so the driver runs from a transient
`systemd-run --user --scope` outside the unit's cgroup (the ODL-355 drill's
shape: the driver must survive the restart it performs), through
`tools/restart_window.py` or inside the 03:00–03:30Z window; the evidence quotes
the gate's verdict.

## 8. What the implementation cards may not re-decide

- **One unit, one gateway, all profiles.** `hermes-gateway.service` is the only
  gateway unit; every profile is served by its multiplexer. A second profile unit
  is out of scope. So is an owner that answers `multiplex: False`: that is the
  pre-migration per-profile fleet, where Hermes starts beside it by design; fold
  it in once with `hermes gateway migrate --multiplex`. I1 is stated for the
  multiplex host this ADR governs.
- **The unit's command does not change.** `ExecStart` stays `… gateway run`; no
  `--replace`, no wrapper, no `ExecStartPre`, no `PIDFile`, no `Type=forking`.
- **The takeover is in-process, not in the unit.** A supervised start takes over;
  the unit file names none of it.
- **The trigger is this home's lock, and the pid is proved before it is
  signalled.** `F` and `F′` of §4 are one behaviour; a builder may not leave the
  no-host-record branch on its current `return False` (exit 1, the 5 s loop). An
  owner the fail-closed pid-record proof cannot establish exits 78, never 1 and
  never a blind SIGTERM.
- **Exit codes keep their meaning.** 0 clean, 1 crash, 75 transient, 78
  permanent. No `RestartPreventExitStatus=75`, no `Restart=no`, no start limit.
- **The three patches were disjoint (historical).** `0001` owned `hermes_cli/gateway.py`,
  `gateway/run_bootstrap.py` and `hermes_cli/gateway_runtime_service.py` (the
  `failed`-is-startable probe of §3.2, state `S` of §4); `0002` owned the drain
  and reclaim modules; `0003` owned `cron/jobs.py` (the `resume_after_restart`
  re-fire of §3.5). None edited another's files. The artifacts retired in two
  halves — `t_62997dfb` deleted the patches, `t_6e5d4367` deletes the script;
  the split survives as the replay's three commits (ADR-011 §3.1).

## 9. Consequences and risks

- A unit start is now authoritative: `systemctl start` on a host with a console
  gateway drains it. That is the repair the foreign-pid state needs; the drain
  envelope bounds it.
- The takeover can outlive a client's 60 s `ensure` deadline while the old owner
  finishes a long turn. The client retries and joins the same start; systemd
  serialises the unit and the host lock arbitrates the race, so no second
  gateway is spawned.
- The patch was a local Hermes modification — tracked, checkable and reversible — and
  `hermes update` autostashed it; a conflicting update was caught by `check-takeover.py`,
  not by a silent revert to the storm. The branch's commits replaced it (ADR-011 §3.4.5);
  the failure that proved the need for a post-update check is the 10 December tree/process
  split (ADR-011 §3.6).
- **The re-fire repeats the job's side effects.** A `resume_after_restart` job
  runs again from its prompt, not from the cut transcript; a tool call that had
  already run runs again. The flag is therefore opt-in and belongs to jobs whose
  side effects are local or idempotent by instruction. The pulse declares it
  because its prompt keeps its board actions one-per-issue (`board_sync release`
  is idempotent, one ops card per issue, no duplicate comment): the 21:00Z
  re-fire created `t_ef329145` (ODL-973) at 21:20 and its comment at 21:20:57 —
  actions the cut attempt had not reached, so the pair did not duplicate them —
  and the cut/re-fire pair delivered nothing (`delivery_outcome=suppressed`).
  A job that posts, charges or sends a one-off message does not declare it. The
  flag does not cover an arbitrary external side effect.
- **The cap counts cuts; the coalescing keys on the previous mark's audit
  pair.** `t_52624112` merged a coalescing (`main` `7f5c449`;
  `0003-cron-resume-after-restart.patch`, blob
  `2b3a3648edbe9f9b616d42b3a0a07d4c295dcdd2`) intended to make the dying
  gateway's restart-safe worker exit (`fire ?`, no execution id) and the
  successor's receipt recovery of the same execution spend one
  `resume_attempt`. It keyed on `next_run_at` still naming the consumed
  occurrence. A real successor claims first: `claim_job_for_fire` advances
  `next_run_at` to the natural next slot before the receipt-recovery mark reads
  the record, so that key missed. On the 2026-11-30T06:30Z drill `resume 1/3`
  was written at 06:40:40 by the dying gateway and `resume 2/3` at 06:42:24 by
  the successor, naming the same cut execution `f15e2d5f…` for the same
  `scheduled_instant` (README §7.15) — one cut again spent two of the three
  attempts, the limit §7.14 recorded on the 21:00Z pulse that `7f5c449` was
  merged to close. The occurrence still completed once: the re-fire ran
  1 h 32 m 03 s and success cleared the counter. The measured `resume 2/3` left
  one attempt, though — a cut re-fire would have spent the third and the next
  mark would record `resume_exhausted`, so on that path the normal post-cut
  budget was one more re-fire, not three. The re-cut merged at `main` `25d3307c`
  (patch blob `0bd1162732daa37136673ff5d2066734b80acf2e`) keys the coalescing
  on `(last_resume.slot, last_resume.of)`, the previous mark's own audit pair,
  which the successor's claim cannot advance. Its test reproduces the measured
  order and pins one cut to one attempt
  (`tests/test_cron_resume_after_restart.py`); a different execution at the
  same slot, a re-fire that was itself cut, earns its own attempt, so three
  failed fires of an occurrence each earn a re-fire and the fourth mark records
  `resume_exhausted`. A first mark that named no execution coalesces whichever
  execution reaches that slot next; that bound errs toward a re-fire
  (`t_1fb13746`).
- **A job without the flag is still cut at 300 s.** I6 is conditional by
  design: the job owner either fits the envelope or accepts a named cut. Fifteen
  jobs have at least one retained run over 300 s (`37-all-stores-sweep.txt`);
  the two over an hour (2 h 49 m and 65 m) must declare the flag or accept a
  named cut, and the longest — the default profile's
  `Odile upskill session (9-day rotation)` (`1492465f2043`, `30 6 * * *`),
  10,135 s (2 h 48 m 55 s) completed and 7,307 s (2 h 1 m 47 s) cut
  `interrupted` — **declares the flag** since 2026-11-30 (`deliver: local`,
  `resume_after_restart: true` set through `cron.jobs.update_job`, with a
  step-0 commit so a re-fire cannot skip a cut unit). A real 06:30Z drill, not
  a synthetic job: the drain cut it 5 m 03 s in, the successor re-fired the same
  `scheduled_instant` once and it completed in 1 h 32 m 03 s, having committed
  the cut unit's artifact before choosing the next (card `t_69f6e778`; README
  §7.15). Next in order: the product pulse (`b073063c164a`, 3,903 s, cut), the
  product review (`cfdff9156f39`, 3,428 s), the already-flagged CoS pulse
  (`8798bce1c58c`, 2,587 s), the default integrate (`1e86309163dc`, 2,405 s),
  the growth post/learning/sync jobs (2,142 s / 1,946 s / 1,881 s), the default
  weekly plan (`ff1f2ef7984e`, 1,923 s) and the finance memo (`00edd12cce5a`,
  1,556 s). A job whose retained runs are all under 300 s needs no decision.
- The envelope and its supervisors do not move: `restart_drain_timeout=300`,
  `TimeoutStopSec=420`, the shutdown-watchdog leash (`drain + 60`), the
  dead-man's 300 s retry and the five-minute watchdog cadence are unchanged by
  the re-fire. A re-fire is work inside the successor, not a second supervisor
  and not a new process outside the unit.
- The foreign-pid state is still reachable by a deliberate console `gateway run`,
  with or without a published host record. Under this ADR a start takes a
  provable owner over and parks at 78 on an unprovable one, so `F` is
  self-healing and `F′` is either self-healing or a named, non-looping repair;
  the boot check names the state (`MainPID=0`) if nobody starts the unit.
- No tenant claim moves: every tenant already runs one gateway under one unit;
  this makes the same rule true on HQ.

## 10. What pins it — the post-implementation inventory

At the time of this ADR the tracked tree carries none of the artifacts below: the
host carries the three drop-ins, the git-excluded `docs/ops/` carries the
timeline and the drill-2 transcript, and the test exists only on the superseded
`odl/ODL-355` branch. Each row names the card that produces the artifact and the
property it must assert; a row whose artifact never lands, or lands without its
assertion, is an acceptance failure for the verifier, not a documentation gap.

| Artifact | Produced by | Asserts |
|---|---|---|
| `tests/test_gateway_unit_dropins.py` | `t_542ba140` | `restart.conf` sets `Restart=on-failure` and leaves `RestartForceExitStatus` and `RestartPreventExitStatus` to the base unit; no drop-in sets `ExecStart`, an identity-changing directive or `--replace`; the lock-held start path and the 0/1/75/78 contract of §3.4 hold. The pre-ADR copy (five tests over the two drop-ins) is on `odl/ODL-355` at `0580d2a`; it must be lifted to `main` and extended. |
| `deploy/hermes-gateway/check-takeover.py` | `t_542ba140` | the takeover hook, the exit contract and the pinned branch's takeover/hand-off/re-fire symbols are present in the checkout, and a `failed` unit is started rather than refused; skipped when the checkout is absent, so a public clone stays green. The patch-path rows retired with the artifacts (`t_62997dfb`); the symbol/commit check stays (ADR-011 §3.4.5) |
| `deploy/hermes-gateway/gateway-deadman.py`, `odile-gateway-deadman.service`, `odile-gateway-deadman.timer`, `tests/test_gateway_deadman.py` | `t_64f74e30` | the timer is a *system* unit with `OnCalendar=*:0/1`; the classification starts only on `zero-owner` (unit stopped **and** no `gateway run` process **and** discovery `absent`), never on a live/activating unit or a console owner; the start is `systemctl --user start` and the page is the Healthchecks ping's absence; a held host is left alone; the retry interval and the three-attempt cap mean a park cannot loop |
| Drill transcripts in `docs/ops/evidence/2026-11-25-gateway-unit/` | `t_e45873ef` | the four states of §4 — `R` (restart), `S` (drill 2 A2), `F` (drill 2 C3) and `F′` ordered as §7 row 3 says — each with `systemctl show`, `pgrep`, the journal rows, the ledger line and the cron history. Already on file: `S` (A2), `F` (C3) and the C4 repair. Still unwritten: `R`, `F′` and the restart-with-a-card run. |
| `docs/ops/OPERATING.md` § “One gateway — the unit owns it” | `t_8b331a57` | the operator commands and the expected output of §7; the page names the takeover and the 78 park fallback, and the pre-0001 sentence (“re-runs the same attach and parks”) is gone |
| the retired `deploy/hermes-gateway/patches/0003-cron-resume-after-restart.patch` (deleted 11 December 2026 by `t_62997dfb`; the behaviour rides `fc41600a53d`), `tests/test_cron_resume_after_restart.py`, the follow-up drill in `docs/ops/evidence/2026-11-25-gateway-unit/raw/2026-11-29-resume/` and README §7.14 | `t_f98f1f1d` | a failed fire of a `resume_after_restart` job resets `next_run_at` to the consumed occurrence, counts no completion and claims no delivery; the successor's due scan fires it once; the completed re-fire carries the same `scheduled_instant`, and the cut row's `delivery_outcome` is not `delivered`/`queued`; a job without the flag, an extra fire and a one-shot are untouched; three failed re-arms stop at the cap with `resume_exhausted`; the 21:00Z pulse drill's before/after `hermes -p chief-of-staff cron history 8798bce1c58c` lines and the pair of `executions.db` rows (cut `85c816ea…` failed/`interrupted` → re-fire `fe0156be…` completed, same `scheduled_instant`) are in README §7.14 and `raw/2026-11-29-resume/`. |
| `raw/2026-11-29-resume/37-all-stores-sweep.py` / `.txt` (41 rows in `SHA256SUMS`) and the upskill bundle README §7.15 | `t_f6910c4e` (sweep), `t_69f6e778` (flag and drill) | the sweep enumerates all eleven stores — the default included, and job ids whose `jobs.json` record is gone — so the host's longest run is named, not the ten-seat maximum; the default profile's upskill job declares `resume_after_restart`, its re-fire selects the same unit or commits the cut unit first, and a real 06:30Z restart shows the cut/re-fire pair once with no duplicate `LEARNING-LOG` entry. |

Two notes make the table checkable. `docs/ops/` is git-excluded on this host
(`.git/info/exclude:876`), so the `docs/ops/` rows (the drill transcripts, the
OPERATING page and the follow-up's resume transcript) are written in the main
checkout, not on a branch, and their evidence is the file and transcript hash in
the handoff — the same rule the parent evidence card followed. And the `F′` drill
is pinned on `t_e45873ef` by a card comment rather than in its body, because the
card's four listed drills were written before this ADR and do not include it; the
ADR's pre-handoff draft claimed all four artifacts in the present tense while
only the host's drop-ins existed, and this table replaces that claim.

