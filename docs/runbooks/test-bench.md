# The test bench — test.odile.fyi

**Status:** v0, built by ODL-339 (A1) · **Deployer:** `deploy/bench/deploy_bench.py`
**Host:** the HQ box, beside production · **Address:** `test.odile.fyi`
**Serves:** the same account site as `odile.fyi` and a second seed service

The bench is a second environment on the same machine: the same `app.py`, the
same `seed/seed.py` and the same Caddy, with their own values, ports, database,
seed config and release tree. A development deploy goes to the bench first, so
a card never lands on `odile.fyi` to find out whether it works.

It is **not** a tenant machine and **not** a fork. There is one code tree; the
bench is a second set of values, two units and one Caddy block. Ports 8082
(site) and 8083 (seed) are the bench's; production keeps 8080/8081.

## 1. What exists

| Piece | Bench | Production |
|---|---|---|
| Release tree | `/opt/odile-test/releases/<id>`, `current` and `previous` symlinks | `/opt/odile` |
| Database | `/var/lib/odile-test/waitlist.db` (empty at creation; `init_db()` writes the schema) | `/var/lib/odile/waitlist.db` (real addresses — never copied) |
| Attestation report | `/var/lib/odile-test/attestation.json` | `/var/lib/odile/attestation.json` |
| Roadmap cache | `/var/lib/odile-test/roadmap.html` | `/var/lib/odile/roadmap.html` |
| Runtime values | `/etc/odile-bench/bench.env` (0644) | inside `odile.service` |
| Seed config | `/root/.odile/seed-config.test.json` (0600) | `/root/.odile/seed-config.json` (0600) |
| Seed key | `/root/.odile/seed-signing.pem` via `LoadCredential` (same key, never copied) | same file |
| Units | `odile-bench.service` (site), `odile-bench-seed.service` (seed) | `odile.service`, `odile-seed.service` |
| Caddy | a `# BEGIN odile-bench` … `# END odile-bench` block | the `odile.fyi` site |
| DNS | `test.odile.fyi` A, DNS-only | `odile.fyi` A, DNS-only |

The bench's seed config is **derived** from the production one (the box holds
one inference key and one relay secret) with two changes: the backup repository
is `/tenants/test-{slug}` and an `environment: bench` marker. It is created at
0600, root-owned, and never committed — and it is not frozen at creation. Every
deploy loads the `seed/seed.py` it ships (the config's only authority) and asks
that loader whether the file loads; when the loader refuses the file, the
deployer merges only the required keys that are **absent** from it, taking each
value from production's config and naming every added path in its output
(`merge … adds mail_relay.tls_ca`). A key the operator set is never rewritten,
even when its value is wrong: the seed's own message names it and the deploy
prints the one line that repairs it. Deleting the file still rebuilds it from
production, but only a malformed file needs that now — a deploy refuses and
names a malformed one rather than overwriting it — not the way a key `main`
gains reaches the bench.

The roadmap cache is refreshed by the bench's own unit and timer,
`odile-bench-roadmap.service` / `.timer` (ODL-980): the timer runs every
fifteen minutes (`OnCalendar=*:0/15`, `Persistent`), root, from the live HQ
checkout, and writes `/var/lib/odile-test/roadmap.html` from
`docs/backlog.yaml` atomically, naming the HQ revision in
`/var/lib/odile-test/roadmap-source`. A deploy still generates the cache when
the file is missing or older than fifteen minutes, and otherwise leaves it
(`same … the bench's own cache, Ns old`). A missing file is the app's own
one-line 503 (`roadmap not generated yet`), not an error page.

`test.odile.fyi` is a name inside the `odile.fyi` zone, not a new hostname and
not a new box. The card and `docs/backlog.yaml` print `203.0.113.139` as the
documentation stand-in for the HQ address; the deployer does not contain the
real address — it discovers the machine's own IPv4 (`ip -4 route get
203.0.113.1`) and publishes that. `--dns-ip <address>` overrides it.

## 2. Before the first apply

The deployer needs root (units, `/etc/caddy`, `/var/lib/odile-test`), the
`odile` service account (created by `installer/odile_install.py`), and these
three files:

```sh
ls -l /root/.odile/seed-config.json          # production seed config, 0600
ls -l /root/.odile/seed-signing.pem          # the seed key, 0600
ls -l /root/.odile/cloudflare_dns_token      # Zone:DNS:Edit on odile.fyi only, 0600
```

The Cloudflare token is read at run time and never printed. If it cannot write
the `test` label, the deploy stops with the API's own error — comment on the
card, do not invent a hostname.

## 3. Deploy

```sh
./deploy/bench/deploy_bench.py --dry-run        # names every write, writes nothing
./deploy/bench/deploy_bench.py                  # apply this checkout
./deploy/bench/deploy_bench.py                  # a second time: `bench: nothing to do`
./deploy/bench/deploy_bench.py --source <tree>  # apply another checkout (rollback test)
```

The dry run prints one line per step: `would create` for a directory, database
or config; `would merge` for an absent required key in the seed config;
`would write` for `bench.env`, a unit, the Caddyfile and the DNS record;
`would copy` for a release; `would point` for the `current` symlink;
`would generate` for the roadmap cache; and `would probe` for the three
checks. It runs no mutating command and moves no file it names: planning the
seed config writes the document it would write to a transient 0600
`.seed-config.check.*` beside it, so the shipped seed can read it, and removes
it before exiting — the config's own bytes are untouched.

An apply is idempotent. A converged host prints `same` for every step and ends
`bench: nothing to do`, with no `systemctl` restart and no Caddy write. The
release is named by the sha256 of the source tree's files, so applying the
same checkout twice reuses one release directory.

Both units run the release through `/opt/odile-test/current`, so a rollback is
a symlink flip plus two restarts — the env file, the seed config and the Caddy
block do not change.

## 4. Verify

```sh
dig +short test.odile.fyi
curl -sS -o /dev/null -w '%{http_code}\n' https://test.odile.fyi/
curl -sS -o /dev/null -w '%{http_code}\n' https://test.odile.fyi/seed   # 405, POST only

sqlite3 /var/lib/odile-test/waitlist.db 'select count(*) from tenants'
stat -c '%a %U:%G %n' /var/lib/odile-test/waitlist.db /root/.odile/seed-config.test.json

systemctl is-active odile-bench odile-bench-seed
readlink -f /opt/odile-test/current /opt/odile-test/previous
grep -n 'BEGIN odile-bench' /etc/caddy/Caddyfile
```

The site is the account site, not a redirect, but `/` is not the same page on
the two hosts. The bench unit sets `ODILE_HOME=home`, so
`https://test.odile.fyi/` answers the homepage; production's unit sets no
`ODILE_HOME`, so its `/` keeps the shipped waitlist page. Measured
2026-12-14T06:17Z at commit `87d6e0f1`: `https://test.odile.fyi/` 200 at
45,486 B (`<title>Odile — your own computer, with an agent inside it.</title>`)
and `https://odile.fyi/` 200 at 70,253 B (`<title>Odile</title>`). The account
site's own pages are one build: `/login` answers byte-identical bodies on both
hosts (`sha256sum` of the two responses equal) and the bench's `/register` is
the register form — which is why §9 probes `/register` rather than `/`. Bench
pages carry `Server: odile-bench` and `X-Robots-Tag: noindex, nofollow` from
the bench block.

The deployer also measures production around every apply and rollback: the
sha256 of `https://odile.fyi/`, `/roadmap` and `/attestation`, and
`systemctl show -p NRestarts odile.service`. It prints each hash and fails the
run if any of them moved.

## 5. Certificate and renewal

Caddy obtains the certificate for `test.odile.fyi` itself on the first
`systemctl restart caddy` that loads the bench block; there is no certificate
file and no cron job to manage. Automatic renewal is Caddy's own: it renews
each certificate roughly a third of its lifetime before expiry, without a
restart and without a unit of ours.

```sh
journalctl -u caddy --since '10 minutes ago' | grep 'test.odile.fyi'
echo | openssl s_client -connect test.odile.fyi:443 -servername test.odile.fyi 2>/dev/null \
  | openssl x509 -noout -subject -dates
```

The journal line is `certificate obtained successfully` with
`identifier=test.odile.fyi`. DNS is DNS-only (not proxied), so the certificate
is the box's own and the ACME challenge reaches it directly. If the name does
not resolve, Caddy retries with backoff and the deploy's probe fails after
`CERT_SECONDS` — fix the record, do not hand-copy a certificate.

## 6. Rollback

```sh
./deploy/bench/deploy_bench.py --rollback --dry-run   # names the flip
./deploy/bench/deploy_bench.py --rollback             # previous release back
systemctl is-active odile-bench
```

A rollback returns the release that was live before the last apply and swaps
`previous` to the release it just left, so it is itself reversible. It restarts
both units because the bytes they run moved, then probes the bench and
re-measures production. A host that has never had two releases has no
`previous`, and the command exits 2 with that sentence rather than guessing.

There is one deploy and one rollback in A1. The release tree keeps every
release directory it has copied; remove old ones only after checking
`readlink current` and `readlink previous`.

## 7. Destroy the bench

The card asks for a deploy and a rollback, not a destroy, so this is a printed
path rather than an exercised one. Run it in this order:

```sh
systemctl disable --now odile-bench.service odile-bench-seed.service
rm -f /etc/systemd/system/odile-bench.service /etc/systemd/system/odile-bench-seed.service
systemctl daemon-reload
# Remove the marked block from /etc/caddy/Caddyfile (keep every other byte),
# or restore the newest /etc/caddy/Caddyfile.bak-bench-* copy, then:
caddy validate --config /etc/caddy/Caddyfile && systemctl restart caddy
rm -rf /opt/odile-test /var/lib/odile-test /etc/odile-bench
rm -f /root/.odile/seed-config.test.json
# Delete the test.odile.fyi A record through the same Cloudflare token.
```

`/root/.odile/seed-signing.pem` is **not** removed: production's seed service
uses it too.

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `bench: deployed` but `https://test.odile.fyi/` answers 000/503 | certificate not issued yet, or DNS not resolving | `journalctl -u caddy`, `dig +short test.odile.fyi`; re-run the deploy once the record resolves |
| `odile-bench` inactive, `journalctl -u odile-bench` shows `address already in use` | 8082 is taken by something else | `./scripts/check_bench.sh --probe` names the holder; the deployer refuses it before writing. Kill the holder, or let the deployer reap it when its `.worktrees/<card>` directory is gone |
| `odile-bench-seed` fails `seed config … missing`, and the file is gone | `/root/.odile/seed-config.test.json` was deleted while the unit was running | re-run the deploy (it recreates the file from production's config) and `systemctl restart odile-bench-seed` |
| `odile-bench-seed` fails `seed config … mail_relay.tls_ca is missing or invalid` (or another key) on a file that is **present** | a required key that `main`'s `seed/seed.py` gained after the bench config was written (ODL-949) | re-run the deploy — it merges the absent key from production's config and names it — then `systemctl restart odile-bench-seed`. If the deploy names a present-but-wrong value instead, its `fix:` line is the repair |
| `odile-bench-seed` fails `seed config … is not valid JSON` | `/root/.odile/seed-config.test.json` was edited or truncated until it no longer parses; the deployer refuses it in place (`error: … is not valid JSON`) rather than overwriting it | delete `/root/.odile/seed-config.test.json`, re-run the deploy (it rebuilds the file from production's config), then `systemctl restart odile-bench-seed` |
| `caddy validate rejected …; restored it` | the block was edited into invalid Caddy syntax | the live file is unchanged; fix `deploy/bench/bench.caddy` and re-run |
| `error: production moved during the bench run` | a production deploy or the roadmap timer ran mid-apply | re-run the bench deploy when production is quiet; the bench itself is fine |
| `error: the Cloudflare token cannot see the odile.fyi zone` | wrong or rotated token | replace `/root/.odile/cloudflare_dns_token`; do not edit DNS by hand |
| a recycle from the served tree dies `build: sealed-initrd.sh exited 2: sealed-initrd: missing hook …/current/spike/sealed-unlock/initramfs/bb-sealed-unlock` | the release was deployed from a card worktree, which carries no `spike/` (host-only, `.git/info/exclude`), so `deploy_bench.py`'s `EXTRA_SOURCE_FILES` copy was skipped and the served tree has no hook | build the tenant pair from a tree that carries the hooks (the main checkout at the same commit — `release/odile_install.py` and `release/release.json` are byte-identical), or redeploy after the follow-up that resolves them from the main checkout; measured 2026-12-28, ODL-1098 |

## 9. The liveness probe, and the five-minute timer (ODL-936)

On 2026-11-21 `test.odile.fyi` answered `404` for half a day while `/health`
answered `200`: `odile-bench.service` had restarted 17,060 times because an
orphaned `seed.py serve` from a deleted card worktree held `127.0.0.1:8082`.
`check_bench.sh` is manual and `/health` is not the bench's page, so nothing
noticed. Two things now do.

**The probe, in one line.** It needs no record, no tenant and no database:

```sh
./scripts/check_bench.sh --probe
# bench probe: OK https://test.odile.fyi/register -> 200 server: odile-bench (the account site); 127.0.0.1:8082 pid 3204328 /usr/bin/python3 /opt/odile-test/current/app.py
```

That line is the bench's own output at `2026-12-02T11:39:40Z`; the pid and
command are whoever holds 8082, so a later run prints its own.

Green requires three things at once: `200`, `server: odile-bench`, and the
register form (`id="register"`, not the waitlist's `id="join"`) in the body of
the account page at `$BENCH_ACCOUNT_URL` — `https://test.odile.fyi/register`
by default, because `/` is the homepage whenever the unit sets
`ODILE_HOME=home` and that page carries no form. The header alone is Caddy's —
the bench block sets it — so it proves the name reached the bench, not which
process answered; a foreign server on 8082 answers `200` through the same
Caddy. A red probe prints exactly one line and exits 1, naming the pid and
command that hold the port (or `nobody listening`). `BENCH_ACCOUNT_URL`,
`BENCH_URL` and `BENCH_PORT` override the target for a drill.

**The timer.** `deploy/bench/deploy_bench.py` installs and enables
`odile-bench-probe.service` and `odile-bench-probe.timer`; the timer runs the
probe every five minutes (`OnCalendar=*:0/5`, `Persistent=true`). Before it
probes, the tick clears the 2026-11-21 orphan from 8082 — a holder whose
working directory is a `.worktrees/<card>` that no longer exists — and starts
`odile-bench` when it did, so a scratch service removed with its worktree is
repaired inside five minutes instead of waiting for a human to run the deployer.
A foreign holder is left alone: the apply's exit 2 and the probe's red line are
its answers. A red tick raises one alert in the existing HQ path — the
`odilectl.health` ledger, the outbox and the configured transports, `slug
bench`, `kind down` — with the probe's line as the symptom; the same alert stays
open (no repeat) until a green tick resolves it. A stopped unit and a foreign
listener each produce a red line and one ledger row. A red tick exits 1, so
systemd shows `odile-bench-probe.service` failed until the next green tick; the
timer keeps firing, so it is a status cosmetic, not a stall.

```sh
systemctl list-timers odile-bench-probe.timer
systemctl start odile-bench-probe.service      # one tick by hand
journalctl -u odile-bench-probe.service -n 20
/usr/bin/python3 -m odilectl health            # the open/resolved bench alert
```

**The port guard.** Before its first write, every apply and rollback inspects
8082 and 8083. A holder inside the bench unit is the healthy case. A holder
whose working directory is a `.worktrees/<card>` that no longer exists is the
2026-11-21 orphan: it is named and killed (SIGTERM, then SIGKILL). Any other
holder stops the deploy with exit 2, naming the pid, the command and its cwd —
production is not measured and nothing is written.

## 10. An image re-cut re-records the baseline in the same card

`docs/evidence/a1-bench-baseline.json` records the tenant's expected launch
measurement. A tenant image re-cut changes that number, and from that moment
`check_bench.sh` is red on two checks until the record moves with it. A re-cut
card is therefore not done until it has re-recorded the baseline and the full
check is 16/16, in that card:

```sh
# the pin's 96 hex is the tenant's own /verify value, after the re-cut boot
./scripts/check_bench.sh --record --expect <the pin's 96 hex>
./scripts/check_bench.sh                        # must end: check_bench: PASS (16 checks)
```

The record is a capture: it also holds the three production pages as served and
`NRestarts`. Never edit it by hand; `--record` replaces it in one rename (a
sibling temp file, `fsync`, `os.replace`), so an interrupted record leaves the
whole previous baseline behind rather than half a file. The current value at
2026-11-22 is `2caf4a5b…` (the 2026.11.21 image), up from `674cc40d…`;
`docs/evidence/a1-bench.md` §12 carries the transcript.

## 11. A fresh bench registration: the queue, the pool, and a Core handover (ODL-1098)

The bench's register timer (`odile-bench-register.timer`, every two minutes)
drains confirmed accounts with `odilectl.provision --worker --apply --config
/root/.odile/config.test.yaml`. Measured on 2026-12-28 on the bench serving
`2026.12.27-1` (a control registration at a control mailbox):

- **The draw skips a pooled Core.** The only available machine was `<pooled-machine-id>`
  (Blackbox Core, plan 108); the draw prints `pool: skip <id> plan 108
  (Blackbox Core) — never drawn for a person` and `pool: draw none — 1 Core
  skipped` (ADR-009 §4.4; only plans 138/139/141 are drawn).
- **An empty balance orders nothing.** The worker then tried to buy a Nano and
  failed `create: HTTP 402: Payment failed: Insufficient account balance: this
  costs $4.74 and the balance is $0.26.`; the account row goes `failed` and the
  account page reads `The order could not be paid`. `POST /account/retry` (the
  page's own form) moves it back to `queued`.
- **A queued machine is adopted by hostname, not drawn.** Rename the provider
  machine to the slug (`POST https://servury.com/api/reseller.php?action=hostname&id=<server>`
  with `{"hostname":"<slug>"}`, the key in `/root/.odile/config.test.yaml`),
  re-queue the account, and the next timer tick adopts it with no order:
  `provision <slug>: server <id> at <ipv4>; … dns created; setup token bound
  until …` and `waiting for https://<slug>.test.odile.fyi/verify`. This is
  `docs/runbooks/recycle.md` §3a. `odilectl provision <slug> --key <tenant pub>
  --apply --config /root/.odile/config.test.yaml` in the same tree prints the
  one-time setup token the recycle needs (`provision: nothing ordered (the
  machine already exists)`).
- **The recycle then builds the pair from the tree it runs from.** The bench
  unit runs from `/opt/odile-test/current`; a card-worktree deploy leaves that
  tree without the host-only `spike/` hooks (see §8) and the build stops at
  `sealed-initrd: missing hook`. Ran from the main checkout at the same commit
  the build succeeds: `panel recycle complete in 382s; /verify 200 after 326s`.
  The tenant's own install log then names the served installer (`ce5ff90b…`,
  release `2026.12.27-1`).
- **A fresh tenant's `/first-visit` sign-in was a 500** (`The backup was not
  keyed. Try again.`) because no backup repository was initialised at install;
  the Webapp's own sign-in (`POST /auth/password-login`, username `tenant`, the
  registration password) answered 200 and the signed-in surfaces worked. Filed
  as its own card (2026-12-28).
- **Offboard through the admin flow** (`POST /admin/delete` on the account's
  page, the address typed exactly) returns the machine to `machine_pool` as
  `available` (`released_at`, detail `{"reason": "offboard", "slug": "<slug>"}`)
  and removes the account row.
- **The two backup-pair paths must name the same file (ODL-1118).**
  `ODILE_SEED_BACKUP_PAIRS` in `/etc/odile-bench/bench.env` (rendered from
  `deploy/bench/bench.env:22`, `/var/lib/odile-test/seed-backup-pairs.json`)
  is the file `odile-bench-seed.service` reads, and `seed_backup_pairs` in
  `/root/.odile/config.test.yaml` is the file the register worker
  (`odilectl provision --worker --apply --config /root/.odile/config.test.yaml`)
  writes; without the key the worker falls back to production's
  `/var/lib/odile/seed-backup-pairs.json` and a fresh bench tenant has no
  backup pair. `./deploy/bench/deploy_bench.py` now compares the key with the
  rendered env line: it adds the absent `seed_backup_pairs: <path>` line on
  apply (`would add` in `--dry-run`), prints `same` when the paths agree, and
  refuses before its first write when the key names another path or the file
  is missing.

## 12. A deleted account's same-address re-registration (ODL-1124)

`/admin/delete` releases the row the way `odilectl/state.py`'s `release` does:
`tenant_state.server_id` is NULL and the dead machine's id stays in
`detail.released.server_id`. Before the row moves, `odilectl destroy` now reads
the repository's `snapshots/` through the pair's read-write SFTP key — the
password is the user's and not needed (`docs/runbooks/backup.md` §2.2):

- **zero snapshots** (or the directory already absent): the old-keyed
  repository is deleted before any other destroy write and the row records
  `detail.backup.repository = {"state": "empty_deleted", "snapshots": 0,
  "deleted_files": N, "deleted_at": …}` (or `"absent"`); the next provision
  under the same slug clears every `previous_instance` (row detail, pair store,
  seed) so the installer takes the fresh path: its own repository key,
  `backup.py init`, and the ordinary "Sign in" first-visit form;
- **one or more snapshots**: the repository is untouched, the row records
  `{"state": "kept", "snapshots": N}`, and the next same-slug provision carries
  the dead id into `tenant_state.detail.previous_instance`, the pair store and
  `seed.backup.previous_instance`, so `/first-visit` asks for the recovery code
  and restores.

`odilectl destroy --dry-run`/`--json` prints the `backup.repository` action
(`state`, `snapshots`, `will_delete`, `result`) and deletes nothing; the plan
and the apply output name the two states in one line. An unreadable listing
records `"unchecked"` and keeps the repository rather than deleting bytes it
could not inspect.

On the next same-slug registration, a destroyed row with no snapshot fact — a
row destroyed before ODL-1124 (no `backup.repository` key, account 20's
original shape) or one recorded `unchecked` — is read over SFTP at provision
time before any paid call: snapshots keep the rebuild marker, zero snapshots
delete the old-keyed directory and take the fresh path, and a repository that
still cannot be read refuses the provision with its error rather than guessing.
A repository `purge` has since deleted (`detail.backup.purged`, or the BX11
exit's `detail.backup.subaccount_deleted_at`) is a fresh install without
reading the box. `StateStore.reopen` stamps the dead id and the repository
fact (`detail.previous_repository`) on the `claimed` row, so a retry after a
crash between the reopen and the pair write keeps the same decision.

Measured on the bench 2026-12-31 (release `109e880d0c04`, this worktree):

- 11:27:49Z cleanup `/admin/delete` of the old account 20: row `destroyed`,
  `server_id` NULL, `released.server_id=<dead-machine-id>`, repository `absent`
  (the fixture's renamed directory), `will_delete=false`.
- 11:27:56Z register → confirm → `ready` 11:58:41Z → `/first-visit` GET 200
  "Sign in" → POST 200 `<h1>Save your recovery code</h1>` (code present).
- 11:59:07Z `/admin/delete` of that fresh install: survey listed
  `data/restic` with 0 snapshots → deleted 2 top files plus the 256 empty
  `data/<2 hex>/` directories over SFTP; row `destroyed`,
  `detail.released.server_id=<dead-machine-id>`,
  `detail.backup.repository.state=empty_deleted` (deleted_at 12:07:27Z),
  pair store `previous_instance=""`.
- 12:08:01Z the same address registered again: same slug `easy-salmon-54`,
  `previous_instance` empty in row and pair store, provision reopened the
  destroyed row and drew the same released machine. The guest's own ACME
  certificate wait failed by 15 min (the bench had already issued one for the
  same host an hour earlier), so the first attempt ended `failed: verify … did
  not answer 200 within 1800s` at 12:55:47Z; `POST /account/retry` re-queued
  it; see `docs/ops/evidence/ODL-1124/README.md` §5 for the transcript and the
  remaining retry result.

The full delete takes about three minutes of SFTP round trips because restic
lays out 256 empty `data/<2 hex>/` directories even before the first snapshot;
the batch sends one `rmdir` per directory in one SFTP session instead of
opening a new session per directory.

Round 2 measured 2026-12-31 16:19Z–17:28Z on the bench (`cbcf85fd064c`,
`docs/ops/evidence/ODL-1124/README.md` §7): a fresh address (account 21, slug
`quick-salmon-54`) went register → confirm → `ready` 16:54:08Z → `/first-visit`
GET 200 "Sign in" → POST 200 `<h1>Save your recovery code</h1>` (prefix
`TSLV`) → `/admin/delete` 16:58:03Z (zero-snapshot repository deleted,
`empty_deleted`, released the dead machine, pair `previous_instance=""`) → the
same address re-registered 16:58:03Z as the same slug → `ready` 17:27:23Z with
`previous_instance=""` in the row and pair store → `/first-visit` GET 200
"Sign in" → POST 200 with a recovery code (prefix `UQM6`). The earlier
address on the reused slug still failed ACME for 15 min on every boot (three
fresh builds over 3.5 h, `no valid certificate … within 15 minutes`, rc=1);
a fresh hostname gets its certificate in two attempts. On that branch the
destroyed row's `previous_repository` stamp (written by `reopen`) is what a
retry reads; a legacy or `unchecked` row is read over SFTP at provision time
and an unreadable repository refuses the provision before a machine is
ordered.

## 13. A hostname that used the CA's certificate limit — `odilectl reslug` (ODL-1128)

Let's Encrypt's **Duplicate Certificate** limit is **5 certificates per exact
hostname set per 7 days**. Each rebuild of the same slug gets a new boot and
a new certificate, so five rebuilds inside a week exhaust the hostname's
allowance; every later ACME issuance is refused (`TLSV1_ALERT_INTERNAL_ERROR`
in the installer's console, the installer ending `error: no valid certificate
for <slug>.<zone> within 15 minutes`) until the oldest certificate leaves the
7-day window.

Measured on the bench 2026-12-31 (`easy-salmon-54.test.odile.fyi`;
`docs/ops/evidence/2026-12-31-fleet-rowan-45-test/README.md` §8 and
`docs/ops/evidence/ODL-1124/README.md` §7.1): Certificate Transparency listed
exactly 5 certificates for the hostname — 2026-12-30T09:50:37Z,
2026-12-30T12:19:53Z, 2026-12-31T08:33:48Z, 2026-12-31T08:34:58Z,
2026-12-31T10:58:51Z — from five rebuilds in 25 h. Three later builds over
3.5 h failed ACME (90 attempts, all `TLSV1_ALERT_INTERNAL_ERROR`), the worker
recorded only `verify: https://easy-salmon-54.test.odile.fyi/verify did not
answer 200 within 1800s`, and the account went `failed` with the ordinary
retry form. Fresh hostnames built the same day got a certificate in ~2 min
(`fleet-rowan-45` 04:27Z, `quick-salmon-54` 16:49Z). The oldest certificate
leaves the window on 2027-01-06T09:50:37Z; a fresh slug has no certificate
history.

When to use it: a destroyed tenant whose same-slug rebuilds keep failing
`/verify` with no certificate (the account reason now also says *the CA did
not issue a certificate for <host>*), and CT shows the hostname's 5
certificates in the last 7 days. Destroy the tenant first (`odilectl destroy`
or `/admin/delete`): `reslug` refuses a live tenant by name.

```sh
odilectl reslug easy-salmon-54 --reason 'ACME certificate limit'          # dry run: names every write
odilectl reslug easy-salmon-54 --reason 'ACME certificate limit' --apply  # one transaction
```

What it does, in one SQLite transaction: draws a fresh unused slug with
`dns.new_slug` (never a current or retired slug) and moves every slug-keyed
row — `tenants`, `tenant_state`, `tenant_state_events`, `tenant_keys`,
`heartbeat_keys`, `heartbeats`, `health_alerts`, `upgrade_windows`,
`heartbeat_tls`, and any `accounts` row. The old slug stays recorded in
`tenant_state.detail` as `previous_slug` / `previous_slugs` and under
`reslug` (reason, old pair); the append-only triggers on
`tenant_state_events` and `tenant_keys` are dropped and recreated inside the
same transaction, so a crash rolls both back. The old backup pair is retired
by name (`odile-<old>.env` → `odile-<old>.retired-<new>.env`, seed handoff
entry removed) and its sub-account ids/usernames are recorded in the detail
without copying any private key; the next provision for the new slug mints a
fresh pair. The old DNS record was already removed by the destroy step.

Re-registering the same address then reads `tenants` by email (the new slug)
and the next provision builds on the fresh hostname; the old slug is never
handed out again because `app._slug_taken` / `dns.new_slug` refuse a slug
recorded in `previous_slugs`. A second `reslug <old>` is a harmless read that
prints `already reslugged to <new>`.

The certificate-quota failure is **named**, not auto-reslugged: the card
implements the naming path (the account's `provision_reason` says the CA did
not issue for the hostname and the page keeps failed/retry); a re-provision
does not silently pick a new slug when a hostname has 5 certificates in 7
days. No ACME or CA behaviour is changed: no third-party CA, no certificate
reuse change, no wildcard.
