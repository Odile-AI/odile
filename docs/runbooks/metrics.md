# Metrics — activation and week-4 retention

The north star is week-4 retention of activated alpha users. This runbook
states what activation means, where each fact is recorded, and the one command
that prints the number. The SQL lives in `manage.py retention`, not in this
page; this page explains the columns the command prints.

## The activation definition

A tester is activated when all four are true:

1. registered — the account and its `tenants` row exist;
2. machine provisioned — `tenants.installed_at` is set by the machine's own
   boot record;
3. first sign-in — the guest's `/first-visit` page has written
   `first_login_at`;
4. one agent turn that writes a file the user asked for — a file the agent
   left in `~/briefs/` or `~/workspace/` at or after that first sign-in.

The last two facts are the guest's own records. The machine carries them to HQ
on its next signed heartbeat; HQ then writes one `activated` event. No
operator key, no new credential and no HQ sign-in reaches the machine.

## Where each fact is recorded

| Fact | Record | Written by |
|---|---|---|
| Registered | `accounts` and `tenants` rows | the register/confirm flow |
| Machine provisioned | `tenants.installed_at` | `odilectl/bootrecord.py`, from the machine's first boot record |
| First sign-in | `first_login_at` in `/etc/odile/first-visit.json` | `installer/first_visit.py` |
| First user-requested file | the earliest file in `/home/odile/briefs/` or `/home/odile/workspace/` at or after the first sign-in | the agent's own turn (`AGENTS.md` names both directories) |
| User return | the latest `user` message in `/home/odile/.hermes/state.db` on a person's surface (`gui`, `desktop`, `tui`, `matrix`, `local`) | Hermes' session store |
| Activation event | one `events` row, `kind = 'activated'` | `app.record_activation`, called by the heartbeat receiver after the signature verifies |
| User-return fact on the wire | `facts.user.last_turn_at` in the signed heartbeat body | `scripts/backup.py heartbeat`, using `scripts/heartbeat.py:activation_facts` |

`facts.user.last_turn_at` counts a person's message only. Cron jobs,
one-shot scripted runs and subagent sessions are the machine talking to itself
and are excluded by the query.

## The command

```sh
./manage.py funnel                 # signups -> invited -> claimed -> installed -> activated -> active
./manage.py retention              # activated, week-4 cohort, week-4 retained, ratio
./manage.py retention --json       # the same numbers as one JSON line
./manage.py retention --now 2026-12-14T00:00:00Z   # measure at a fixed UTC time
```

`retention` never reads `tenants.last_heartbeat`. A machine that keeps beating
and whose user never returns is not retained. The cohort comes from the
`activated` events; the return comes from the heartbeat body's
`facts.user.last_turn_at`.

The week-4 window is the tenant's own `[activated_at + 28 days,
activated_at + 35 days)`. The lower edge is inside week 4; the upper edge is
the first second of week 5 and is outside. A tenant whose window has not opened
is not in the measurable cohort. `n/a` is printed when the cohort is zero.

The four lines mean:

| Line | Meaning |
|---|---|
| `activated` | distinct tenants with an `activated` event, the same count `funnel` prints |
| `week-4 cohort` | activated tenants whose week-4 window has opened |
| `week-4 retained` | cohort tenants with a user turn inside their own week-4 window |
| `week-4 retention` | `retained / cohort`, or `n/a` at zero |

## The weekly line

For the weekly report, read the JSON and print one sentence:

```sh
/usr/bin/python3 manage.py retention --json
# {"activated": 4, "week4_cohort": 2, "week4_retained": 1, "week4_ratio": 0.5}
```

> week-4 retention: 1 of 2 activated (50.0%), 4 activated in total.

The sentence is rendered from the command's output, never from memory.

## What is not retention

- a heartbeat, uptime or a running VM (`tenants.last_heartbeat`);
- a successful backup or a fresh backup fact;
- a cron job, a scheduled brief or a one-shot scripted run;
- a file that predates the first sign-in, or a sign-in with no file.

## Producer choice and why

The nightly signed backup heartbeat is the only signed beat a tenant sends
(`odile-backup-tenant.service`'s `ExecStartPost`), so the activation and
user-return facts ride it. The alternative — a separate heartbeat timer — would
need a new unit, a new schedule and a second sender on every machine for facts
that fit the existing beat. `scripts/backup.py heartbeat` merges
`scripts/heartbeat.py:activation_facts()` into the body it already signs; the
receiver verifies the signature and calls `app.record_activation`.

`scripts/heartbeat.py` and `scripts/backup.py` are embedded in the signed
installer, so a change to either is rebuilt with:

```sh
/usr/bin/python3 installer/embed_backup.py
/usr/bin/python3 installer/embed_first_visit.py
/usr/bin/python3 tools/recut_release.py
/usr/bin/python3 installer/odile_install.py --verify-signature \
    --pubkey installer/odile-signing-key.pub
```

`tools/recut_release.py` re-derives the manifest, the release document and
the `odile-verify.pin` entry from the new installer; `make check` fails if the
chain is left half-cut.

## Known limits

- `activated_at` is the time HQ received the beat that carried the facts, not
  the second the file was written. A machine activated before this code shipped
  is dated at its first beat after the deploy, so its week-4 window is anchored
  to that beat.
- The first-file fact is the earliest file in the two output directories, not
  a parsed tool call. A user who moves a file into `~/workspace/` before first
  signing in does not count; a file the agent leaves after the sign-in does.
- A user turn is a `user` message on a person's surface. A tenant who uses
  only a harness that writes no `user` message is not counted as returning.
