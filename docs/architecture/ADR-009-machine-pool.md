# ADR-009 — A freed machine is drawn before one is bought: the pool's reservation

**Status:** Accepted · 7 December 2026 · Architect · card `t_efb44177` (ODL-1012)
**Answers:** A2 follow-up — how a machine released by one account reaches the next
one, what an invitation may hold, and which machine may be drawn.
**Short answer:** the pool is a queue, not a shelf. A row in `machine_pool` moves
`available -> reserved -> wiping` and is deleted when the new tenant's row records
the machine; the claim is one conditional `UPDATE` on `released_at` order; a lease
is 7200 s and a reaper returns an expired one to `available` unless a tenant row
already names the machine, in which case the row is dropped. A draw always ends in
a full recycle — fresh disk, fresh boot key, fresh inference key — and a failed
recycle returns the machine to `available`, never to the tenant. Only a Blackbox
Nano may be drawn for a person; a Core is skipped by name. An invitation holds
nothing: `invitation_codes` gains no machine column, and the pool is read only by
a confirmed account at provisioning.
**Related:** `docs/MVP-V0.1.md` §6.1 (invariant 1: one user, one VM), §6.2
(provisioning), §12 D1, D4, D13, D14; A2's objective and exit criteria 3, 4 and 7
(`docs/backlog.yaml`); `docs/ops/SERVURY-TERM-POLICY.md`; A7's objective and
`docs/product/ROADMAP-ALPHA0.md` §2.2; `docs/runbooks/recycle.md` §1–§3;
`docs/runbooks/offboard.md`; `docs/runbooks/image.md` §13; `docs/evidence/a7-first-human/handover.py`
and `handover-odl-69f886.log` (the reference recycle);
`odilectl/offboard.py` (`record_pool`, `pool_row`), `odilectl/provision.py`
(`run`, `_provision_one`, `provision_queue`), `odilectl/claim.py`
(`provision_tenant`, `_find_machine`), `odilectl/state.py` (`release`,
`reconcile`).
**Decision owner:** Architect. This ADR changes no access model, adds no provider,
network path, trust boundary or standing credential, and strengthens no sentence in
`docs/CLAIMS.md`: it makes the shipped sentence "The machine goes back to the
recycle pool instead of being destroyed" (`docs/CLAIMS.md` §6, v3.11i) true at the
provisioning end. Savio is not escalated; his 2026-12-07 answer is recorded in §4.8.

---

## 1. The invariant at risk

Four sentences can be falsified by this change:

- **A2 exit criterion 3.** "A recycled machine carries nothing from the previous
  tenant: a fresh disk, a fresh boot key and a fresh inference key." A draw that
  hands a machine over *as it lies* — the old disk, the old `bb.key` in the
  measured line, the old NEAR key in the seed — passes the provider's `active`
  check and fails this sentence. The draw therefore never hands a machine over; it
  always ends in the recycle of §5.
- **A2 exit criterion 7.** "A new tenant machine is ordered on the lowest tier at
  the 31-day term — Blackbox Nano, renewed 31 days at a time — **after every free
  subscribed machine has been considered**, and a larger tier or a longer term
  names its measured reason on the card." Today "considered" is false: nothing
  reads the pool (measurement in §2), so every registration with an empty balance
  fails at `provider.create` while a paid machine sits idle. A draw that considers
  the pool but picks a Core for a person breaks the same criterion from the other
  side, because Servury cannot downgrade a machine.
- **MVP §6.1 invariant 1.** "One user, one VM, one bill." `tenant_state.server_id`
  and `tenants.server_id` are `UNIQUE`; two accounts naming one machine is not
  representable. The draw must not create the race that would try: a machine is
  claimed before it is renamed, and a machine a tenant row already names is never
  drawable.
- **The claim model.** A code binds one account. `invitation_codes` carries
  `redeemed_by_account_id` and no machine column (§2, measured). Binding a
  machine to a code would let an unredeemed invitation hold a paid box for up to
  14 days, and a revocation would orphan it; Savio rejected it in words (§4.8).

The access model is untouched: the recycle adds no operator key, no root password
and no standing credential to the tenant. The only secrets it handles are the ones
the design already handles — the tenant's **public** boot key, a single-use setup
token that is public while it lives (`deploy/image/odile-firstboot.py` §"the token
is the badge"), and the fence's allow-list.

## 2. Measured, 2026-12-07

**The pool holds two paid machines and nothing draws from it.** Bench database
`/var/lib/odile-test/waitlist.db`, read-only:

```
sqlite3 -readonly /var/lib/odile-test/waitlist.db \
  "SELECT server_id, ipv4, hostname, released_at, state, detail FROM machine_pool ORDER BY released_at"
<id>|69.80.225.x|odl-12bceb|2026-12-01T19:02:21Z|available|{"reason": "offboard", "slug": "odl-12bceb"}
<id>|69.80.225.y|odl-348b2c|2026-12-01T19:02:47Z|available|{"reason": "offboard", "slug": "odl-348b2c"}
```

The first is a **Blackbox Nano** (plan 138), paid to 2026-12-28; the second a
**Blackbox Core** (plan 108), paid to 2026-12-30. The provider ids are on the leak
gate's forbid list and the two IPv4s are `public-ip` findings, so both are
redacted here; the raw rows are in the card's comment (`t_efb44177`). The provider
read-back (`?action=servers`, 2026-12-07) names both `active` with those plans and
expiries.

**The only reader is a status printer.**

```
$ grep -rn 'FROM machine_pool' --include=*.py .
./odilectl/offboard.py:750:        "SELECT server_id, ipv4, hostname, released_at, state FROM machine_pool"
./tests/test_offboard.py:276:                "SELECT * FROM machine_pool ORDER BY server_id")
```

**Both ordering paths buy or match by hostname, never look at the pool.**
`odilectl/provision.py:2129` builds `existing = [machine for machine in
ctx.provider.list() if machine.hostname == spec.hostname]` and calls
`provider.create(spec)` when it is empty; the same shape is at
`odilectl/claim.py` `_find_machine` (`provider.list()` by hostname, `None` ->
`provider.create`). So a freed, already-paid machine is invisible, and the dev
balance ($0.26) makes the pool the only way to serve the next tester at no charge.

**The reference recycle, measured live.** `docs/evidence/a7-first-human/handover.py`
recycled the first walk's machine on 2026-12-07; its log (`handover-odl-69f886.log`)
holds two runs and gives the wall clock this ADR sizes the lease from. The first
(04:44:04Z) composed the line, built and published the pair by 04:52:55Z
(8 m 51 s), trimmed the fence, ran the panel, and restored the fence at 04:59:02Z
with `sha256 … match=True` and `mode 600`; it was interrupted during its `/verify`
wait. The second, successful run (05:08:12Z → 05:33:18Z, **25 m 06 s**) rebuilt and
published the pair (05:08:17Z → 05:17:13Z, 8 m 56 s), ran the panel with its 420 s
wait, and got `/verify` 200 at 05:33:17Z. The 7200 s lease is **4.8×** that
measured run, and `pool.touch` at each phase means the deadline bounds a stalled
step, not the whole recycle.

**The first run proves the build must carry the real `snpreport`.** The first
run (04:44:04Z) baked the bench stand-in — `snpreport bench stand-in
(command-line-derived keys; no /dev/sev-guest on HQ)` at 04:45:31Z, sha256
`53c72f06…` — and `/verify` never answered; the last refusal is 05:07:41Z. The
second run passed `--snpreport` the real binary from
`$ODILE_BLACKBOX_CHROOT/usr/local/lib/bb/snpreport` (sha256
`1e2a6c0782bebf471a6973a2bf1f0eee5fac86005a5ee56c5b8939ef40cacc77`) and got
200 at 05:33:17Z. The mechanism is in `handover.py`: the stand-in's boot report
reads `status: report_failed` on a real SNP guest, `odile-access-report` fails,
and `/verify` never answers. A recycle that silently falls back to the stand-in
therefore reproduces the first run exactly; §5 step 3 makes the real binary a
precondition and refuses otherwise.

**The workers' sandbox hides the build's own inputs.** Both worker units run
`PrivateTmp=yes` today. Measured on HQ with the same property
(`systemd-run -p PrivateTmp=yes … ls /var/tmp`), the unit sees an empty
`/var/tmp` while the build's initramfs chroot is `/var/tmp/bb/chroot` (4.2 GB)
and its output is disk-backed: the reference run's pair is 9.5 GB on disk and
the host has 15 GB of RAM, so a tmpfs at the default half-RAM cannot hold it.
The unit binds the host chroot and a disk-backed scratch tree into its private
`/var/tmp` (§6) instead of writing the host's shared `/var/tmp`.

**The provider hands back the network facts, structurally.** `?action=boot-image`
returns `network.{ipv4, gateway4, ipv6, gateway6, interface, nameservers,
suggested_cmdline}` and `image.cmdline`; `?action=servers` returns `plan_id` and
`plan` per machine. The line of §5 step 2 is therefore composed from facts, not
parsed out of the previous tenant's text, and the tier filter costs no extra call.

**Both paths fire for one slug.** Two probes on the merged tree (merged at
`3a0274a6`), each seeding a live row, a live machine named the slug and one
`available` pool row:

- **`provision`.** `odilectl provision odl-7f3a2c --apply` through `cli.main`
  with a recorded transport: `pool: draw srv-pool0001 odl-7f3a2c reserved
  until …`, the pooled machine renamed to the slug, one recycle; then
  `_record_machine` refuses it — "odl-7f3a2c is provisioning and its state row
  names 'abc12345'; the order for srv-pool0001 was not recorded" — and
  `pool.settle` returns the row `available`, `failures = 1`. The provider now
  lists two machines named `odl-7f3a2c`; the next run refuses at
  `len(existing) > 1`.
- **`claim`.** `claim.provision_tenant` in `tests/test_claim.py`'s own fixtures
  (`recycle` patched): a `provisioned` row naming `srv-live0001` whose facts
  were never staged — the kill window between the row commit and
  `outbox.stage` — with `srv-live0001` live under the slug and `srv-pool0001`
  available. It draws and recycles `srv-pool0001`, repoints the row to it, and
  leaves `srv-live0001` `active` under the slug with **no row naming it**:
  `live-not-named-by-row=['srv-live0001']`, a paid orphan (A2 exit criterion
  4). No exception, no line.

The sentence behind both is one: the draw fires without asking whether the row
already has a machine. §4.6 ordered the draw before the hostname list and
stopped there.

**`invitation_codes` has no machine column** (`app.py`, `CREATE TABLE
invitation_codes`): `code_hash`, `code_prefix`, `generated_at`, `expires_at`,
`days`, `created_by`, `revoked_at/by`, `redeemed_by_account_id`, `redeemed_at`,
`detail`. A code binds one account already; this ADR adds nothing to it.

## 3. Options

| | A — a machine per invitation (rejected) | B — `detail.reservation` under the existing states (rejected) | C — `reserved` as a state value + lease columns (chosen) | D — adopt by `server_id`, no rename (rejected) |
|---|---|---|---|---|
| Who holds a machine | the code, before any account exists | the provisioning run, in JSON | the provisioning run, in columns and a state | the provisioning run |
| Unredeemed code | holds a paid box up to 14 days; revocation orphans it | n/a | holds nothing | holds nothing |
| Operator view | a code's machine is invisible until redeemed | a row says `available` while it is held — the one column the printer reads lies | reserved names the holder and the deadline | a machine keeps a foreign hostname |
| Reaper's authority | n/a | a JSON path; a malformed detail is indistinguishable from "free" | `state` + `reserved_until`, a closed set and a column | n/a |
| Cost | a column on `invitation_codes`, an allocation verb, a reaper for orphaned holds, and a claim-class change | no migration | one table rebuild (the CHECK), four columns, one state | changes `_find_machine`, `destroy`'s survey and `status`'s filter |
| Failure it invites | wasted machines, Savio's own objection | a held machine drawn twice, or held forever | a stale lease (the reaper, §4.5) | a duplicate order for a live machine whose hostname never matched |

**Why C over B.** The card asks for one of two shapes and this is the one where the
schema, not a JSON convention, carries the invariant. SQLite cannot alter a CHECK,
so both shapes need work on the table; the rebuild is done once, in one
transaction, and from then on a reservation without an owner and a deadline is not
representable (`CHECK (state = 'available' OR (reserved_by IS NOT NULL AND …))`).
With B, `state = 'available'` is a lie for the minutes a machine is held, and the
reaper's predicate is `json_extract(detail, '$.reservation.expires_at')` — a typo
in the writer becomes a machine held forever, because "no reservation" and
"malformed reservation" read the same. A fact that an operator and a reaper both
depend on belongs in a column. The lease's *provenance* stays in `detail`; the
authority is the state and the two columns.

**Why not A.** Savio's answer, verbatim in §4.8. A code that holds a machine
wastes it for the invitation's 14-day life; a code that is never redeemed leaves a
paid box idle until its term ends; a revoked or expired code needs a release path
of its own; and the machine would be chosen *before* the account exists, so a
14-day gap between invitation and redemption is a machine nobody can use.

**Why not D.** The provider hostname is the join key three tools rely on:
`run()`'s duplicate guard (`provision.py:2129`), `destroy`'s survey
(`offboard.py:470`) and `status --slug` (`status.py:153`). A drawn machine that
keeps a foreign hostname makes the guard blind (a later run orders a second
machine while the tenant row names the first), makes `destroy <slug>` find no
machine (the release still works from the row, but the grant check and the "still
running at the provider" line lose their subject), and makes `status <slug>` print
no machine. The reference handover renames first for exactly this reason
(`handover.py:205`, "Rename the provider hostname first: provision reuses by
hostname"). The rename is one call, `?action=hostname`, already used by the
handover; §6 puts it behind the `Provider` interface so it is no longer a raw
`urllib` POST.

## 4. Decision

### 4.1 The state machine

```
                 acquire (conditional UPDATE)
   available ───────────────────────────────▶ reserved
       ▲                                        │  │
       │  release(failure) / reap(expired,     │  │ panel POST
       │  unbound): failures+1                  │  ▼
       └────────────────────────────────────────┤ wiping
                                                │  │
                     tenant row records it ─────┘  │ release(failure) / reap
                             (row deleted)         ▼
                                              available
```

- **`available`** — released by its last account, no lease, drawable. Written by
  `pool.record_pool` (a release) and by `pool.release`/`pool.reap`.
- **`reserved`** — one provisioning run holds it: `reserved_by` (the slug),
  `reserved_at`, `reserved_until`. Written only by `pool.acquire` and
  `pool.touch`.
- **`wiping`** — the panel recycle is in flight; the disk may be gone. Written by
  the recycle immediately before the panel POST; same lease. Not drawable.
- **Deleted** — the tenant's row records the machine (`pool.bind`), in the same
  commit when the caller has one. The row's history lives on in the tenant's
  `provisioned` event (`pooled: true`), not in the pool.

`ready` is retired: no writer ever set it (`record_pool` always wrote
`available`), and the migration maps it to `available`. `wiping` is kept because
the panel's destructive step deserves a name an operator can see; the reaper treats
`reserved` and `wiping` alike.

### 4.2 The schema and its migration

```sql
CREATE TABLE IF NOT EXISTS machine_pool (
    server_id      TEXT    PRIMARY KEY,
    ipv4           TEXT,
    hostname       TEXT,
    released_at    TEXT    NOT NULL,
    state          TEXT    NOT NULL DEFAULT 'available'
                   CHECK (state IN ('available', 'reserved', 'wiping')),
    reserved_by    TEXT,
    reserved_at    TEXT,
    reserved_until TEXT,
    failures       INTEGER NOT NULL DEFAULT 0,
    detail         TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    CHECK (state = 'available'
           OR (reserved_by IS NOT NULL AND reserved_at IS NOT NULL
               AND reserved_until IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS machine_pool_draw ON machine_pool(state, released_at);
```

Columns touched: `machine_pool` only — `plan_id` is **not** stored (the provider's
list is the truth and it is already fetched), and `tenants`, `tenant_state`,
`invitation_codes` and `accounts` do not move. `reserved_until` is an ISO-8601 UTC
string (`YYYY-MM-DDTHH:MM:SSZ`), compared as text; a caller that passes an epoch
integer silently breaks the comparison (SQLite orders numbers before text), so the
reaper's and the claim's `now` are ISO strings and a test pins it.

`pool.ensure(connection)` is the migration and is idempotent by the stored DDL, not
by catching an error: it reads `sqlite_master.sql`; absent -> create; present and
already naming `reserved_until` -> nothing; present and old -> one transaction
that creates the new table, copies every row (`ready` -> `available`), drops the
old, renames, and re-creates the index. It is called by `record_pool` and by each
provisioning entry point before its first draw. `CREATE TABLE IF NOT EXISTS` alone
is a no-op on a live table, which is why the old `POOL_SCHEMA` cannot simply be
edited in place. The bench's two rows copy as `available` with `reserved_*` NULL;
the migration is run twice on a fixture in `tests/test_pool.py`.

`record_pool` moves to `odilectl/pool.py` (`offboard.POOL_SCHEMA` stays a
re-export so the existing `tests/test_offboard.py` reference does not move), and
it stops using `INSERT OR REPLACE`:

```sql
INSERT INTO machine_pool (server_id, ipv4, hostname, released_at, state, detail)
VALUES (?, ?, ?, ?, 'available', ?)
ON CONFLICT(server_id) DO UPDATE SET
  ipv4 = ?, hostname = ?, released_at = ?, detail = ?
WHERE machine_pool.state = 'available';
```

`rowcount = 0` means the row is `reserved`/`wiping`: a release raced a claim, the
lease is kept, and the line `pool: <id> kept reserved by <holder>; release by
<slug> ignored` is logged (`<holder>` is `reserved_by`, the run that owns the
lease; `<slug>` is the releasing tenant). `REPLACE` would have deleted the lease
and re-opened the machine.

### 4.3 The atomic claim

The caller already has the provider list. The helper reads the rows, orders them,
and claims one candidate at a time:

```sql
SELECT server_id, ipv4, hostname, released_at, failures
  FROM machine_pool
 WHERE state = 'available'
 ORDER BY (failures > 0), released_at, server_id;

UPDATE machine_pool
   SET state = 'reserved', reserved_by = ?, reserved_at = ?, reserved_until = ?
 WHERE server_id = ? AND state = 'available';
```

`cursor.rowcount == 1` means this run won the machine; `0` means another run took
it and the loop moves to the next candidate. Two concurrent claims cannot take one
machine: SQLite serialises writers, and the second `UPDATE` matches no row because
the state is no longer `available`. No transaction is held across the provider
call, so a slow rename cannot block another worker's draw. A candidate is skipped,
with a line, when the provider list does not name it, when its state is not
`active`, when its plan is not drawable (§4.4), or when a `tenants`/`tenant_state`
row already names its `server_id` (`UNION ALL` over the two columns). The last
check is what keeps the `UNIQUE` promises from being tested at all.

### 4.4 The order: FCFS, the tier, the term

**FCFS key.** `released_at` ascending, `server_id` ascending for determinism,
among machines that have not failed a recycle. A machine with `failures > 0` sorts
after every machine that has not failed, so a broken machine cannot block the pool
at the head of the queue; it is still drawn when nothing healthier is left. This is
the card's `released_at` key, plus a named retry-last rule for the one case where
strict order would starve every registration. `released_at` is never rewritten on
release or reap: a machine that returns to the pool keeps its place (and its
failure count) unless it is served.

**Tier.** `DRAWABLE_PLANS = frozenset({138, 139, 141})` — Blackbox Nano in Canada,
the Netherlands and the US. A Blackbox Core (plan 108 Canada, 127 US) is **never**
drawn for a person: Servury cannot downgrade a machine, so a tester placed on a
Core cannot later move to a Nano without a rebuild (A2's objective, Savio
2026-11-24; `docs/product/ROADMAP-ALPHA0.md` §2.2 rule 2). The skip is by name:
`pool: skip <id> plan 108 (Blackbox Core) — never drawn for a person`. A plan
outside the three is skipped the same way. The **first tester's already-paid
365-day Nano** keeps its own rule: if it returns to the pool it is plan 138 and
drawable, and the draw changes nothing about its `expires_at` — a machine already
paid for a longer term keeps it (`SERVURY-TERM-POLICY.md` rule 4). The draw also
does not touch the **order** rule: with an empty pool, `provider.create` still
orders a Nano at `default_days` (31), and a Core is never ordered for a person.
An **internal R&D** machine uses a free Core first; the pool is not the R&D
queue, and a Core in it is simply skipped.

**Term.** A drawn machine keeps the `expires_at` the provider reports. Once the
tenant row names it, `tools/servury_renew.py` renews it like any live account's
machine (the 7-day window, 31 days). A pooled machine that nobody draws is not
renewed — it is a cache of paid time — and the provider deletes it after its term
plus 24 h; the row then has no provider machine and is skipped (`pool: skip <id>
not on the provider account`) until the reaper's prune drops it.

### 4.5 The lease and the reaper

`RESERVATION_TTL_SECONDS = 7200`. The recycle renews the lease at each phase
(rename, build, publish, panel, verify) with `pool.touch`, so the deadline bounds
a *stalled* step, not the whole run: the measured end-to-end is 25 m 06 s (§2), so
7200 s is 4.8× it.

The reaper (`pool.reap`) runs at the top of both provisioning entry points — no
new timer — and does four things:

1. **Defers while a recycle is in flight.** It takes `flock(LOCK_EX | LOCK_NB)` on
   `/var/lib/odile/recycle.lock`, the same lock the recycle holds from its first
   step to `pool.bind`; a held lock means a live recycle, so it reaps nothing this
   tick and logs `pool: reap deferred — recycle in flight`. This is what makes a
   slow-but-live recycle un-reapable, and the lease's expiry meaningful only for a
   dead process.
2. **Returns an expired, unbound lease to `available`**: `failures = failures + 1`
   and `detail.last_failure = {at, step, reason}`. The machine is not lost; the
   next draw recycles it again.
3. **Drops an expired, bound row**: `DELETE` when a `tenants` or `tenant_state`
   row names the `server_id`. This is the crash window between the tenant's row
   write and `pool.bind`; the machine is the tenant's, so the pool row must go, not
   the machine.
4. **Prunes an available row whose machine is gone**, only when a caller passes a
   provider list that succeeded and the row is at least a day old: `odilectl pool
   reap --apply` does; the workers' tick does not (it has no list at the top) and
   only logs the skip when it draws past the row. The age guard is what keeps one
   empty `?action=servers` answer from emptying the pool.

```sql
UPDATE machine_pool
   SET state = 'available', reserved_by = NULL, reserved_at = NULL,
       reserved_until = NULL, failures = failures + 1,
       detail = json_set(detail, '$.last_failure',
                         json_object('at', ?, 'step', 'lease expired', 'reason', ?))
 WHERE state IN ('reserved', 'wiping') AND reserved_until <= ?
   AND NOT EXISTS (SELECT 1 FROM tenants      WHERE server_id = machine_pool.server_id)
   AND NOT EXISTS (SELECT 1 FROM tenant_state WHERE server_id = machine_pool.server_id);

DELETE FROM machine_pool
 WHERE state IN ('reserved', 'wiping') AND reserved_until <= ?
   AND (EXISTS (SELECT 1 FROM tenants      WHERE server_id = machine_pool.server_id)
        OR  EXISTS (SELECT 1 FROM tenant_state WHERE server_id = machine_pool.server_id));
```

The tables are read only when `sqlite_master` has them (a host that never ran the
web app has no `tenants`); a missing table is "no tenant names it".

### 4.6 Resume, rename, and settle

- **Resume.** `acquire` first looks for a row with `reserved_by = slug` and
  `state IN ('reserved','wiping')` — a previous run of the *same* tenant died
  mid-recycle. It renews the lease and returns it; no rename, no re-claim.
- **Rename.** A freshly claimed machine is renamed to the slug through
  `Provider.rename` before it is returned. A rename failure releases the lease
  (`failures + 1`), logs it, and moves to the next candidate; if every candidate
  fails, `acquire` returns `None` and the caller orders a new machine. The rename
  is idempotent (setting a hostname twice), so an ambiguous timeout is not a
  reason to terminate anything.
- **Settle.** `pool.settle(connection, lease)` is the `finally` of everything
  between `pool.acquire` and `pool.bind` — the key mint and the recycle's own
  steps — not only of the recycle: if a tenant row names the machine, the pool
  row is deleted (the record landed); otherwise the lease is
  released to `available` with `failures + 1`. It is idempotent (`pool.bind`
  has already deleted the row on success), and it is the only place a drawn
  machine can go back to the pool. The window starts at `pool.acquire`: the
  backup pair is minted before the draw on both paths (`_provision_backup`
  precedes the acquire in `provision.run` and in `claim.provision_tenant`), so
  a failure there holds no lease and settles nothing. The measured gap:
  `provision.run` holds the lease across `_issue_key`, so a failure there leaves
  the row `reserved` for the whole 7200 s TTL — the reap backstop, but two hours
  of a paid machine held by a run that already exited. A failure before the
  recycle is HQ's, not the machine's, and still counts one failure: the
  alternative, a second verb that releases without counting, needs a classifier
  for every exception in the window, and `failures` only sorts the machine last
  (§4.4); it does not quarantine it.

### 4.7 What a failed recycle does

The tenant row is written **after** the recycle, so a failed recycle leaves a row
that names no machine and a pool row that returns to `available` with
`failures + 1`. The machine never becomes the tenant's:

| failure | tenant row | pool row | caller |
|---|---|---|---|
| rename | unchanged (names nothing) | `available`, `failures+1` | next candidate, else order |
| line compose / build / publish | unchanged | `available`, `failures+1` | retryable failure; no order |
| panel recycle | unchanged | `wiping` -> `available`, `failures+1` | retryable failure; no order |
| `/verify` timeout | unchanged | `available`, `failures+1` | retryable failure; no order |
| process killed | unchanged | lease expires; the reaper returns it (unbound) | next tick |
| record landed, bind lost | **names the machine** | the reaper deletes the row (bound) | nothing to do |

A drawn machine is **never terminated** on failure. `claim.provision_tenant`'s
existing `except` calls `provider.terminate(machine.server_id)` for the machine in
scope (`claim.py:1587-1594`); the builder narrows it to `created_here` and lets
`pool.settle` handle a drawn machine. For a **created** machine the existing
cleanup stands: the order's failure terminates what the run created, so no billed
orphan remains (A2 exit criterion 4).

### 4.8 What an invitation binds: nothing

Savio, 2026-12-07, quoted verbatim as recorded in ODL-1012's context
(`docs/backlog.yaml`, card `t_efb44177`):

> "hardcoding machines to invitations don't sound like a good idea. A number of unredeemed invitations could waste a bunch of supposedly free machines. Recycle machines on a first-come-first-served basis sound like a better approach."

Recorded as the decision:

1. **`invitation_codes` gains no machine column.** A code binds one account
   (`redeemed_by_account_id`) and nothing else.
2. **An unredeemed or unconfirmed code holds no machine.** The draw is reachable
   only from provisioning, and provisioning is reachable only for a confirmed
   account: `provision._queue_rows` (provision.py:2377) requires
   `provision_state = 'queued'` and `email_verified_at IS NOT NULL`;
   `claim.eligible` (claim.py:1802) requires a paid plan, a boot key, a claim and
   no ready event. An invitation that is never redeemed, or redeemed but never
   confirmed, is invisible to the pool.
3. **The machine is chosen when a confirmed account reaches provisioning**, from
   the pool first, and from the provider only if the pool has no drawable Nano.
4. Revoking a code changes nothing about the pool; deleting an account returns its
   machine to `available` (`odilectl/offboard.py`'s `pool.record` step).

### 4.9 The row's machine beats the draw (2026-12-07, round-2 review)

Two paths can serve a slug: the **hostname path** (the provider already lists a
machine named the slug, and the run reuses or adopts it) and the **draw**.
§4.6 ordered the draw *before* the hostname list because a machine named the
slug may be a draw that died between the rename and the record; it did not say
what happens when the tenant's row already names a machine and a pool row is
available. Both fire, and §2 measures the cost.

**Decision: a machine the tenant's row names wins over a draw.** A run draws
only when its tenant's row names no machine.

- **`provision.run`.** Past `_refuse_an_unrecordable_order`,
  `state_now in MACHINE_STATES` already means the provider's single
  non-terminated machine for the slug *is* the row's own: the guard returns
  only in that case and refuses every other live row. So the gate is exactly
  that predicate: on a live row the run reaps at the top (`pool.ensure` +
  `pool.reap`, the entry-point tick of §4.5), then takes the reuse branch — no
  draw, no lease, no rename — and the pool connection closes before the branch
  runs. Any other row (`invited`, `claimed`, a reopened `destroyed`) still
  draws first, and a draw that died mid-recycle is finished by
  `pool.acquire`'s resume, because its row named nothing when the process
  died.
- **`claim.provision_tenant`.** `_provision_pooled` reaps first, then returns
  `None` — no draw, no lease, no rename — when the tenant row's `server_id`
  names a machine the provider lists at the slug's hostname and not
  `terminated`/`failed`. That is exactly the machine `_find_machine` adopts,
  so the run takes the adoption path. The run fetches **one** provider list
  and passes it to both the draw and `_find_machine`: a gate and an adoption
  that read two lists can disagree. A row that names no machine still draws
  before adoption, and a resumed lease still wins, for the same reason as
  above.
- **The dry run** prints the decision it will take — `pool.draw: none
  (odl-7f3a2c is ready and names abc12345; the reuse path serves it)` — not a
  draw that will not happen.

**Why reuse wins.** The idle pooled machine is the cheaper resource, but not
when the tenant already has one: drawing then means the 25-minute recycle of
§2 spent on a box the run cannot record, two machines named the slug (invariant
1's "one user, one VM" read at the provider) and, on the claim path, a paid
orphan, which A2 exit criterion 4 forbids. Reuse is also what the operator
asked for: `provision <slug>` on a live tenant is a re-run of *that* machine —
the reuse path records it without an order — not a silent migration to another
one.

**Why not the draw (option b), repointing the row.** Letting the draw win needs
an edge from a machine state back to `provisioning`, which §4.1 and
`_refuse_an_unrecordable_order` exist to forbid. It gives the state machine two
ways to say "the machine is gone", and it makes a re-run of `provision` on a
healthy tenant silently migrate it onto a pooled box, abandoning the live one
unless the abandoned id is released to the pool as well — a second bookkeeping
path, for no benefit.

**Why not accept it (option c).** The failure is loud but leaves a state the
tools refuse to change: two machines named the slug make `run()`'s
`len(existing) > 1` guard refuse the next provision, and the claim variant
leaves a paid machine no row names. A guard that has to be cleared by hand at
the provider is not a contract.

**What this does not change.** The draw is still before *hostname adoption*
when the row names nothing — the half-recycled draw — because only a row that
names a machine skips it. `pool.acquire`'s resume, the reaper's bound-row drop
(§4.5.3) and §4.7's failure semantics are unchanged. A host that already ran
the broken interaction keeps its residue until one of the two machines is
renamed or terminated; the `len(existing) > 1` guard (provision) and
`_find_machine`'s sibling (claim) name it, and no new state is invented for
it. No access model, provider, network path, trust boundary or standing
credential moves, and no sentence in `docs/CLAIMS.md` gets stronger: this makes
"The machine goes back to the recycle pool instead of being destroyed" true at
one more edge.

## 5. The recycle order

The reference is `docs/evidence/a7-first-human/handover.py`, hardcoded to one
server, one slug and one release. The builder generalises it; it does not copy it.

0. **Take the lock.** `flock(LOCK_EX|LOCK_NB)` on `/var/lib/odile/recycle.lock`.
   Busy -> release the lease (no failure count: the fence is ours, not the
   machine's) and fail retryable (`recycle <slug>: FAILED at fence: held`). The
   lock spans the fence, the panel POST and the `/verify` wait, so two recycles
   cannot interleave and the reaper defers instead of reaping a live lease.
1. **Read the network facts.** `?action=boot-image&id=<id>`; take
   `network.{ipv4, gateway4, ipv6, gateway6, nameservers, suggested_cmdline}` and
   only those. Never log the whole object (its `image.cmdline` is the previous
   tenant's line). A missing `ipv4`/`gateway4`/`gateway6` is a refusal **before**
   any write: `recycle <slug>: FAILED at line: no network facts; machine <id> back
   in the pool`.
2. **Compose the line.** One line, these tokens in this order, and nothing else:

   ```
   root=/dev/mapper/root_crypt ro console=tty0 console=ttyS0,115200 consoleblank=0 systemd.show_status=1 <ip=>
   bb.release=<release> bb.host=<slug> bb.iid=<server_id>
   bb.ip4=<ipv4/prefix> bb.gw4=<gateway4> bb.ip6=<ipv6/prefix> bb.gw6=<gateway6>
   bb.dns=<nameservers,comma> bb.key=<base64(type + key)> seal_id=<new 16 hex>
   odile.token=<the run's 64-hex setup token> odile.seed_url=<config>
   odile.public_url=https://<slug>.<tenant zone>
   ```

   `<ip=>` is the provider's `ip=` token from `suggested_cmdline` with field 5,
   the hostname, replaced by the slug; `<release>` is the build root's
   `release/release.json`; `bb.key` is **the key type and key only — the comment
   is dropped**, so a person's email in a comment never reaches a public artefact.
   The block wraps for width only: the value is one physical line, tokens
   space-separated, and a newline in it would change the measurement. Write it
   with `os.open(O_CREAT|O_EXCL|O_NOFOLLOW, 0o600)` inside a 0700 directory; the
   file is the only copy and is removed in the `finally`.
3. **Build and publish the pair.** `sealed-initrd.sh --chroot
   "$ODILE_BLACKBOX_CHROOT" --source "$ODILE_BLACKBOX_SOURCE" --snpreport
   "$ODILE_BLACKBOX_CHROOT/usr/local/lib/bb/snpreport"`,
   `sealed-image.sh --production --cmdline-file <line>`, `uki.sh --in … --sign
   --pin …`, then `deploy_releases.py --publish-disk` and `publish_uki.py`.
   `ODILE_BLACKBOX_CHROOT` defaults to `/var/tmp/bb/chroot` and
   `ODILE_BLACKBOX_SOURCE` to `/var/tmp/bb/src/blackbox-images` (the host's
   `/tmp/blackbox-images` is a symlink to it); both are passed explicitly so the
   build does not depend on the host's `/tmp`. The real `snpreport` is
   `$ODILE_BLACKBOX_CHROOT/usr/local/lib/bb/snpreport`, pinned to sha256
   `1e2a6c0782bebf471a6973a2bf1f0eee5fac86005a5ee56c5b8939ef40cacc77`
   (`deploy/image/sealed-initrd.sh:87`): the helper hashes it before the build
   and refuses when it is absent or differs — it never silently substitutes the
   TCG stand-in (§2). The build root is `pool_recycle_root`: the config key when
   set, otherwise the running package's own checkout
   (`Path(odilectl.__file__).resolve().parents[1]`), which is `/opt/odile` on
   production and the release directory behind `/opt/odile-test/current` on the
   bench; the key in `/root/.odile/config.yaml` and
   `/root/.odile/config.test.yaml` is for a reviewed head built elsewhere (the
   handover's `/var/tmp/odl975-build` is the precedent). The helper refuses when
   that root's `release/release.json` is missing, because its `release` is the
   `bb.release` the line claims and the disk bakes. The build directory is a
   0700 `mktemp -d` under the unit's disk-backed scratch
   (`/var/tmp/odile-build`, bound from `/var/lib/odile/recycle`; §6), with
   `umask 077`, `TMPDIR` and `ODILE_SEALED_ROOTFS` pointing there, and is
   deleted after publish; today's tools write `boot/cmdline` and `seal.txt`
   0644 into a 0755 tree, which the helper must not inherit.
4. **Trim the fence, byte-for-byte.** `/root/.odile/servury_uki_server_id` must
   name exactly one id, and it must be this machine. `Fence` reads the resting
   bytes, mode and uid; writes a `.resting` copy (0600) and a `.trimmed` marker
   (pid, boot id, digest); replaces the file in one `os.replace`; and restores the
   resting bytes in the `finally`, verifying `sha256`, `mode 600` and `uid 0`. All
   three files live directly in `/root/.odile`, which is what the unit's
   `ReadWritePaths` names — never the sidecars, which do not exist at unit start
   and would be a 226/NAMESPACE failure (§6). A process killed mid-window leaves
   a `.trimmed` marker whose pid is dead; the next `Fence` entry
   (`Fence.recover()`) restores from `.resting` before doing anything. Without
   that, a trimmed fence survives as exactly one id and `tools/uki_cycle.py`'s
   default target would silently become the pooled machine.
5. **Recycle with the panel.** `tools/servury_panel.py --recycle --server <id>
   --os debian13 --want-snp --want-fde --want-measured --ssh-key-file <pubkey>
   --boot-url/--boot-sha256 --disk-url/--disk-sha256 --cmdline-file <line>
   --format raw --apply --confirm --wait 420`. The state moves to `wiping`
   immediately before this POST. The panel's output is captured with a timeout;
   `odile.token` is redacted from every logged line.
6. **Create the DNS record, then wait for `/verify`.** `dns.ensure` for
   `<slug>.<zone> -> ipv4` before the wait (idempotent; the caller's later ensure
   reads `same`), then `https://<slug>.<zone>/verify` until 200 or the
   `VERIFY_TIMEOUT_SECONDS` bound of **1800 s** (ODL-1121, 2026-12-31: raised
   from 900 s after the bench's `fleet-rowan-45` run measured 990 s to `/verify`
   200 and an installer that ran 14 m 49 s). On timeout: `wiping -> available`,
   failure line, retryable.
7. **Disarm the console.** The panel's `--recycle` arms the serial log and never
   disarms it; the boot transcript prints the measured line. `--console --action
   off` after the wait, or in the `finally` if the wait fails.
8. **Record and bind.** The caller writes the tenant row (server_id, ipv4,
   expires_at, release), then `pool.bind(connection, server_id)` deletes the pool
   row; in `claim.provision_tenant` the delete rides the same commit.

The first boot remains the machine's own step (the seal, the seed exchange, the
installer). The recycle ends when `/verify` answers.

## 6. The interface

| file | function / change |
|---|---|
| `odilectl/pool.py` (new) | `POOL_SCHEMA`, `DRAWABLE_PLANS`, `RESERVATION_TTL_SECONDS`; `ensure(conn)`, `record_pool(conn, slug, released, *, reason, at)`, `row(conn, server_id)`, `rows(conn)`, `peek(conn, machines, *, slug)` (read-only, for the dry run), `acquire(conn, machines, *, slug, now) -> Lease\|None`, `touch(conn, lease, *, now)`, `settle(conn, lease, *, reason)`, `release(conn, lease, *, reason, failed=True)`, `bind(conn, server_id)`, `reap(conn, *, now, machines=None) -> list[dict]`, `status_lines(conn)` |
| `odilectl/recycle.py` (new) | `Fence` (recover, widen, restore), `compose_line(...)`, `build_pair(config, *, line, release, out)` -> `Pair` (disk/uki files+shas), `publish(pair)` -> URLs, `recycle(config, *, lease, public_key, token, release, out)` -> `RecycleResult`; `build_pair` resolves `pool_recycle_root` (the config key, else `Path(odilectl.__file__).resolve().parents[1]`), refuses when `release/release.json` is missing, hashes `$ODILE_BLACKBOX_CHROOT/usr/local/lib/bb/snpreport` against `1e2a6c07…` and refuses absent/mismatch, and passes `--chroot`/`--source` explicitly |
| `odilectl/providers/base.py`, `odilectl/providers/servury.py` | `Provider.rename(server_id, hostname) -> Machine` as a **sixth abstract method**; the Servury adapter posts `?action=hostname` and re-reads the machine. Every implementation is named and must carry it: `ServuryProvider` (`providers/servury.py:62`); `_RecordingProvider` (`provision.py:2336`, instantiated at `2473` — the account queue's only path) delegates and records it, or the queue dies with `TypeError: Can't instantiate abstract class _RecordingProvider`; `StubProvider` (`tests/test_state.py:104`); `FixtureProvider` (`tests/test_claim.py:137`); `FixtureProvider` (`tests/test_seed.py:1182`). `tests/test_odilectl.py` has no Provider subclass — it drives `ServuryProvider(..., transport=RecordedTransport(...))` (lines 167, 562), which is how the adapter is covered. There is no raising default on the ABC: a default would let a provider instantiate and fail only at the first draw, the failure this ADR exists to remove. |
| `odilectl/provision.py` | `run()`: fetch the list once, `pool.acquire` **before** the hostname-reuse list **when the row names no machine** (§4.9: a live row takes the §4.5 reap and then the reuse branch, with no draw); on a lease, `bind()` the seed token, `recycle()`, then poll/record; `settle` is the `finally` of acquire→bind (§4.6); the dry run adds a `pool.draw` action whose value is the lease, `none`, or the §4.9 skip. `_record_machine()` records; the drawn branch calls `pool.bind` after it (`_provision_drawn`). `provision_queue()`: `pool.reap` first. |
| `odilectl/claim.py` | `provision_tenant()`: reap, one `provider.list()` passed to both the draw and `_find_machine`; `pool.acquire` **before** `_find_machine` (a machine named the slug may be half-recycled) **unless the row's `server_id` names the listed machine at the slug** (§4.9), in which case `_provision_pooled` returns `None` and the run adopts it; rotate the token, `recycle`, then write the row and `pool.bind`; narrow the `except`'s `terminate` to `created_here` (a hostname-adopted or pool-drawn machine is settled, never terminated); `settle` the lease. `run_pending()` unchanged except the reap now inside. The `provisioned` event carries `pooled: true` and the pool row's `released_at`. |
| `odilectl/offboard.py` | `POOL_SCHEMA` re-export; `record_pool`/`pool_row` delegate to `pool`; the `already_released` branch writes the missing pool row instead of reporting "nothing to write"; the printer renders `reserved`/`wiping` with the holder and the deadline. |
| `odilectl/state.py`, `odilectl/reconcile.py` | a pooled `server_id` is not `unknown_vm`: `reconcile.py` reads `pool.rows()` and passes the ids, so a reconcile run does not tell an operator to adopt or destroy a machine the pool is holding. |
| `odilectl/cli.py` | `odilectl pool status [--json]`, `odilectl pool reap [--apply]` |
| `deploy/claim-worker/odile-claim.service`, `deploy/bench/deploy_bench.py` | sandbox and timeout. Keep `PrivateTmp=yes`; bind the build's inputs into it: `BindPaths=/var/tmp/bb` (the host chroot and source tree) and `BindPaths=/var/lib/odile/recycle:/var/tmp/odile-build` (disk-backed scratch), with `scripts/deploy.sh` creating `/var/lib/odile/recycle` 0700 root first. `ReadWritePaths` gains `/root/.odile` — the existing directory, not its `.resting`/`.trimmed` sidecars, which do not exist at unit start and are a 226/NAMESPACE failure — plus `/var/tmp/bb`, `/var/tmp/odile-build` and `/srv/odile-releases`; `/var/lib/odile` already. `Environment=TMPDIR=/var/tmp/odile-build`, `ODILE_BLACKBOX_CHROOT=/var/tmp/bb/chroot`, `ODILE_BLACKBOX_SOURCE=/var/tmp/bb/src/blackbox-images`, `ODILE_SEALED_ROOTFS=/var/tmp/odile-build/sealed-rootfs`. `TimeoutStartSec=5400` (ODL-1121 raised it from 3600 s when `/verify` went to 1800 s): the measured 25 m 06 s recycle (2026-12-07, §2) less its 16 m 04 s panel-plus-`/verify` span leaves 9 m 02 s of build and fence steps (the build+publish pair alone is 8 m 56 s), plus the panel's 420 s wait + the 1800 s `/verify` bound + the up-to-900 s provider poll = 3662 s (61 m 02 s); 5400 s keeps the ~1.5× headroom the old 3600 s gave 25 m 06 s + 900 s (2406 s). A killed run is safe (`pool.reap`, `Fence.recover`). |
| tests | new `tests/test_pool.py`, `tests/test_recycle.py`; extend `tests/test_odilectl.py` (the Servury adapter's `rename`), `tests/test_claim.py` (its `FixtureProvider`, the drawn path, and `ClaimWorkerUnitTests` for every unit path — `/root/.odile` covers the fence, no sidecar is named, and every named path exists at start), `tests/test_seed.py` (its `FixtureProvider`), `tests/test_state.py` (its `StubProvider`), `tests/test_bench_deploy.py` (the bench unit template), `tests/test_offboard.py`, `tests/test_servury_panel.py` |

**Log lines** (grep-able, all on one physical line in the code):
`pool: draw <id> <slug> reserved until <iso> (plan <n>, released <iso>)`;
`pool: draw none — <n> Core skipped, <n> failed, <n> missing`;
`pool: skip <id> taken; next candidate`;
`pool: skip <id> plan <n> (<plan>) — never drawn for a person`;
`pool: skip <id> not on the provider account`;
`pool: skip <id> named by tenant <slug>`;
`pool: draw skipped — <slug> is <state> and names <id>; the reuse path serves it`;
`pool: resume <id> <slug> (lease renewed until <iso>)`;
`pool: release <id> available (<reason>); failures=<n>`;
`pool: settle <id> dropped (recorded by <slug>)`;
`pool: reap <id> available (lease expired at <iso>)`;
`pool: reap <id> dropped (bound to <slug>)`;
`pool: reap deferred — recycle in flight`;
`recycle <slug>: line composed (bb.iid=<id>, bb.key=<fingerprint>, odile.token=<redacted>)`;
`recycle <slug>: snpreport 1e2a6c07… (servury-release-chip-derived)`;
`recycle <slug>: pair disk <sha16>… uki <sha16>… published`;
`recycle <slug>: fence trimmed <id>, restored sha256 match=True mode 600`;
`recycle <slug>: panel recycle complete in <n>s; /verify 200 after <n>s`;
`recycle <slug>: FAILED at <step>: <reason>; machine <id> back in the pool`.

**Dry run.** `odilectl provision <slug> --dry-run` names the draw before it names
`provider.create`: `pool.draw: <id> (plan 138, released <iso>)` or `pool.draw: none
(<reason>)`. A live row prints the §4.9 skip — `pool.draw: none (<slug> is
<state> and names <id>; the reuse path serves it)` — without reading the pool. It
reads `pool.rows()` tolerantly (a missing table is an empty pool) and writes
nothing.

## 7. Failure modes, each mapped to a state and a line

| # | failure | state | line |
|---|---|---|---|
| 1 | two workers claim one machine | one wins, one moves on | `pool: skip <id> taken; next candidate` |
| 2 | pool has no drawable Nano | none (no call) | `pool: draw none — 1 Core skipped` |
| 3 | pool row's machine gone / terminated | stays `available`, skipped | `pool: skip <id> not on the provider account` |
| 4 | pool row's machine named by a tenant | stays `available`, skipped | `pool: skip <id> named by tenant <slug>` |
| 5 | rename fails | `available`, `failures+1` | `pool: release <id> available (rename failed: …)` |
| 6 | line compose refuses (no network facts) | `available`, `failures+1` | `recycle <slug>: FAILED at line: …; machine <id> back in the pool` |
| 7 | build or publish fails | `available`, `failures+1` | same, step `build`/`publish` |
| 7a | real `snpreport` absent or hash mismatch | `available`, `failures+1`, before the panel | `recycle <slug>: FAILED at build: no real snpreport at <path>` / `snpreport sha256 <x> is not 1e2a6c07…` |
| 8 | fence busy | `available`, `failures` unchanged | `recycle <slug>: FAILED at fence: held` |
| 9 | panel recycle fails | `wiping -> available`, `failures+1` | same, step `panel` |
| 10 | `/verify` times out | `wiping -> available`, `failures+1` | same, step `verify` |
| 11 | process killed mid-recycle | lease expires; unbound -> `available` | `pool: reap <id> available (lease expired at …)` |
| 12 | killed or raises after record, before bind | bound -> row dropped | `pool: reap <id> dropped (bound to <slug>)` (kill) / `pool: settle <id> dropped (recorded by <slug>)` (raise) |
| 13 | release races a claim | `reserved` kept | `pool: <id> kept reserved by <holder>; release by <slug> ignored` |
| 14 | tenant row already names the machine | not drawable | `pool: skip <id> named by tenant <slug>` |
| 15 | key mint or any step between the draw and the tenant's record fails | `available`, `failures+1` (settle) | `pool: release <id> available (<reason>); failures=<n>` |

## 8. What is deliberately out

- **Pre-warming** — a machine wiped before it is needed. The draw recycles on
  demand; the cost is the ~25 minutes measured in §2, paid once per registration.
- **A multi-region pool** — the plan ids are Servury's (138/139/141 are three
  Nano locations, one provider account). A second provider or account is a
  separate decision.
- **A pool-wide capacity ceiling** — how many machines may sit free. The pool is
  bounded today by what offboard releases.
- **Any change to the 14-day trial** — `trial_ends_at` stops nothing (ODL-982);
  the pool does not touch it.
- **A machine per invitation** — §3, §4.8.
- **Quarantine after N failures** — `failures` is written and the machine sorts
  last; a named `pool quarantine` verb is not built. An operator sees the count in
  `odilectl pool status` and can release the machine by hand.
- **Renewing an undrawn pooled machine** — it keeps its paid term and expires if
  nobody draws it; the pool is a cache of paid time, not a subscription.
- **The empty-cmdline UKI and the pin's `cmdline` field** (`docs/runbooks/recycle.md`
  §2.0's target shape) — the reference publishes a per-tenant UKI whose baked line
  carries the live setup token and the public key. That adds no reader: the only
  party who knows the URL before boot is the host, which already reads the panel's
  command line, and the token is single-use and spent at first boot. It is a
  pre-existing leak of the *artifact* pipeline, not of the pool; it stays a
  separate card.
- **The fresh order's image install** — `provider.create` still leaves a stock
  Debian that a recycle installs; this card recycles only a drawn machine. The
  fresh path is unchanged and its operator step remains a known A2 gap.
- **A new provider call, a new credential, a new timer or a second database** —
  the draw reuses `?action=servers`, `?action=boot-image` and `?action=hostname`
  (each already used by the panel tool or the reference handover), the existing
  reseller key, the existing workers and the existing SQLite file.

## 9. Reversibility

**Two-way in code until the first draw.** Removing `pool.acquire` and the recycle
call restores today's behaviour in one commit; the migrated table still reads
(`available` rows, `reserved_*` NULL) and `offboard`'s release still writes it.
The `Provider.rename` method is additive and unused by the old path. The fence
sidecars are inert without the recycle.

**One-way at the first tenant served from the pool.** After that, a rolled-back
build stops drawing and every registration pays again, while the pool rows (and
their failure counts) stay. The data is not destructive either way: the table is a
queue, not a ledger.

**Two-way for the §4.9 gate.** It reads the tenant row and the one provider
list the run already fetched; removing it restores the draw-first order in one
commit. The pool schema, the lease and the reaper do not move.

## 10. Evidence

```
$ sqlite3 -readonly /var/lib/odile-test/waitlist.db \
    "SELECT server_id, ipv4, hostname, released_at, state, detail FROM machine_pool ORDER BY released_at"
<id>|69.80.225.x|odl-12bceb|2026-12-01T19:02:21Z|available|{"reason": "offboard", "slug": "odl-12bceb"}
<id>|69.80.225.y|odl-348b2c|2026-12-01T19:02:47Z|available|{"reason": "offboard", "slug": "odl-348b2c"}

$ grep -rn 'FROM machine_pool' --include=*.py .
./odilectl/offboard.py:750:        "SELECT server_id, ipv4, hostname, released_at, state FROM machine_pool"
./tests/test_offboard.py:276:                "SELECT * FROM machine_pool ORDER BY server_id")

$ /usr/bin/python3 tools/leak_scan.py --tree        # the ADR is in the scanned tree
PASS: nothing to leak in 553 files

$ systemd-run -p PrivateTmp=yes … ls /var/tmp
# empty: /var/tmp is a private tmpfs; the host chroot and the 9.5 GB output are not in it

$ make check
make check: OK
```

The reference log's `snpreport` lines are the build precondition of §5 step 3:
`04:45:31Z snpreport bench stand-in …` + `snpreport_sha256=53c72f06…` on the
first run, and `05:09:38Z snpreport Servury's release binary (sha256
1e2a6c07…) — chip-derived keys` + `snpreport_source=servury-release-chip-derived`
on the second. The `systemd-run` line is the measured `/var/tmp` visibility
check behind §2's sandbox paragraph.

The leak run's full line (including its byte total) and `make check`'s full line
are in the card's evidence. The provider read-back on 2026-12-07
(`?action=servers`) names the two machines `active`, plan 138 (Nano) and plan 108
(Core), expiries 2026-12-28 and 2026-12-30; `?action=boot-image` returns the
`network` object §5 step 1 reads. The reference handover's log is
`docs/evidence/a7-first-human/handover-odl-69f886.log` (§2's timings). The file's
own sha256 at the reviewed head is recorded in the card comment with the branch
head, because a file cannot contain its own digest.

## 11. The builder card

One card, lane **backend**, size **M**, cut from this ADR as `t_56d5525a`
(board-only) and carrying §4–§7 as its definition of done: the migration and its
idempotence test; `pool.acquire`'s conditional `UPDATE` and the two-worker test;
the FCFS/tier/term filters and the Core skip; the lease, `touch` and the
lock-deferring reaper; the rename behind `Provider.rename`; the recycle order of
§5 including the fence's `.resting` recovery, the 0600 line, the real
`--snpreport` (absent or mismatched refuses; never the stand-in), the
disk-backed build scratch behind `PrivateTmp`, and the console
disarm; the failure semantics of §4.7 (a drawn machine never terminated); the unit
sandbox and timeout; reconcile's pooled ids; the dry-run action; and `odilectl pool
status`.

**Follow-up (round-2 review, 2026-12-07).** §4.9 and §4.6's settle window are
cut as `t_7ebde5a9` (board-only), which carries the gate at both entry points,
the one-list rule, the dry-run line, the settle-on-every-failure window, and
one test per entry point that seeds *both* paths — a live row and a drawable
machine — because the reuse test passes today only with an empty pool
(`test_provision_apply_reuses_an_active_machine`).
