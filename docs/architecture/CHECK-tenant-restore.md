# CHECK — the tenant restore drill has an age, a verdict and a reader

**Status:** Proposed · 4 December 2026 · Architect.
**Answers:** A4 — failure study: GitLab's database deletion. Which backup and
restore check did GitLab lack, and where does Odile's M2 restore drill lack it?
**Source:** GitLab, “Postmortem of database outage of January 31”, 2017-02-10,
<https://about.gitlab.com/blog/postmortem-of-database-outage-of-january-31/>
(read 2026-12-04).
**Decision:** the tenant carries the last restore drill's time and verdict as a
signed-heartbeat fact, and `odilectl health` raises a distinct `restore` alert
when the last passing drill is absent or older than **35 days**. Architecture
owns the bound; Builder implements the timer, the heartbeat field and the alert.

## 1. What GitLab had, and why every path failed

GitLab.com ran four recovery mechanisms, and the incident defeated all four:

| Mechanism | What it was | Why it did not restore |
|---|---|---|
| `pg_dump` to S3, every 24 h | Logical backup from an application server | `pg_dump` 9.2 against PostgreSQL 9.6: a major-version mismatch terminated the job; the S3 bucket was empty. The cron failure mail was rejected because DMARC was not enabled for it, so no one knew. |
| LVM snapshot, every 24 h | Disk snapshot loaded into staging | The newest usable copy was six hours old; the restore used it and lost the writes in between. |
| Azure disk snapshots | Daily, for NFS servers | Not enabled for the database servers — “we assumed our other backup procedures were sufficient.” |
| Streaming replication | Hot standby for failover | Broke when the primary removed WAL segments the secondary still needed; the secondary was wiped during the repair, then the primary was wiped by mistake. Replication was never a disaster-recovery copy. |

The postmortem's 5 Whys ends on the check, not the command:

> **Why was the backup procedure not tested on a regular basis?** Because there
> was no ownership, as a result nobody was responsible for testing this
> procedure.

Its improvement list names the same two mechanisms: “Assign an owner for data
durability” (infrastructure#1163) and a backup monitoring dashboard.

## 2. The missing check

The check is a falsifiable sentence, not a job:

> At every moment, the last successful **restore** drill is at most 35 days old
> and its verdict is `pass`, and that fact is readable by a watchdog that does
> not depend on the backup job.

Three parts are required, and GitLab had none of them:

1. **A schedule.** A restore is exercised at a fixed interval, not only when a
   machine is built or a milestone closes.
2. **A record.** The drill writes a time, a verdict and the measured restore
   duration, so “it worked” is a datum, not a memory.
3. **An independent reader and an owner.** A process outside the backup job
   checks the record's age and verdict, alerts on absence, and one seat owns the
   bound. GitLab's only alarm travelled through the failing job's own mail path.

A backup job's exit code proves the upload, not the restore. That distinction is
the whole failure study.

## 3. Odile at this head, measured 2026-12-04

**What exists.** M2's exit criterion is “restore drill passes”
(`docs/MVP-V0.1.md` §M2). The drill is implemented and was run once against the
demo tenant's real repository: ODL-938 (`t_7010af06`), 2026-11-28, destroy →
rebuild → paste → restore, recorded in `docs/evidence/a3-bx11-drill.md`.

`backup.py drill` is the cheap recurring form: it writes a canary, backs up the
home, deletes the canary, restores it from the snapshot into a temporary
directory, compares SHA-256 and writes
`/var/lib/odile/backup-drill.json` with `at`, `verdict`, `rpo_seconds` and
`rto_seconds` (`scripts/backup.py`, `command_drill`). Measured locally on
2026-12-04: `verdict PASS in 1.5s`, `rto_seconds 0.758`
(`docs/ops/evidence/2026-12-04-architect/drill-run.txt`).

**What is missing.**

- The installed timer runs `run` and `heartbeat` only
  (`SERVICE_TEMPLATE`, `ExecStart`); no unit schedules `drill`, and
  `command_drill` has no caller outside its argument parser
  (`docs/ops/evidence/2026-12-04-architect/gap.txt`).
- The signed heartbeat carries `last_backup_at` and the `backup` object only;
  the drill record is not read (`command_heartbeat`).
- `odilectl health` raises the `backup` alert from `last_backup_at` against
  `BACKUP_ALERT_SECONDS` (36 h); there is no drill-age or drill-verdict clause.
- So after the one-time M2 drill, the nightly signal stays green while the
  restore path can rot: a restic version change, the recovery-password path or
  the first-visit restore unit can break without touching `run`'s exit code.

**The in-repo contrast.** HQ's own backup already implements the check for its
R2 copy: `tools/backup_hq.py status` fails when `drill.json` is absent, older
than 35 days, or not `pass`, and when `check.json` (weekly
`restic check --read-data-subset=10%`) is older than 8 days. The tenant path is
the same product promise and does not have it.

## 4. The check to build

1. **Schedule.** A monthly `odile-backup-drill` oneshot, after the nightly
   snapshot, runs `backup.py drill` and writes the record. Maximum age: 35 days
   — one missed monthly slot, the same bound HQ uses.
2. **Fact.** `backup.py heartbeat` adds `last_restore_at`, `restore_verdict`
   and `restore_rto_seconds` from the drill record; absence is `null`, not an
   omitted key (facts are additive and ignorable — ADR-008 §3.5's rule).
3. **Reader.** `odilectl health` adds a distinct `restore` alert kind when the
   drill is absent, older than 35 days, or `verdict != pass`. The signed
   heartbeat already survives guest death as a `down` row, so the reader is not
   inside the job it watches.
4. **Owner.** Architecture owns the bound and this document; Builder implements
   the timer, the heartbeat field and the alert; Verifier checks that a
   backdated record turns the alert on, not only that a fresh one is quiet.

**Prototype.** `docs/ops/evidence/2026-12-04-architect/restore_freshness_check.py`
implements clauses 1 and 2 as a read-only check (verdict `pass`, age ≤ 35 d).
Four cases were run: fresh record PASS; 40-day-old record FAIL; `verdict: fail`
FAIL; missing record FAIL (`restore_freshness_check.txt`).

**Companion gap, named not solved.** The tenant has no scheduled `restic check`
either; HQ's 8-day `check.json` clause is the model. The same heartbeat object
can carry `last_check_at` when that card is cut.

## 5. What this check does not prove

- A single-file canary restore is **not** a whole-machine RTO; the whole-machine
  path is ODL-938's rebuild and first-visit restore. The 35-day drill keeps the
  cheap path honest between real rebuilds.
- A passing drill does not prove the include set contains everything; the
  exclusions remain a judgement (ADR-004 §3.3).
- It does not prove the bytes survive at the vendor; that is the box's own
  snapshots and `restic check`.

## 6. Cost and reversal

One timer, one heartbeat field, one alert kind, one test. No schema change, no
new credential, no tenant access. Reversible in one commit. The cost of not
doing it is GitLab's shape: every nightly run green, every restore path dead,
and the first real rebuild discovers it.
