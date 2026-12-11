# The demo tenant was rooted through the published judge login — Security's verdict

**Card:** t_62a1c926 · **Date:** 2026-12-09 · **Seat:** Security
**Machine under audit:** the demo tenant (`demo.odile.fyi`; the slug and address are
in the HQ-only records) · **Base:** `main` `629657a`
**Full evidence, commands and raw output:** `docs/ops/evidence/t_62a1c926/`
(HQ-only, by the `docs/ops/` decision; the raw files name the address, the
instance id and the tenant slug, so they are not in this tree).

**One sentence.** On 2026-12-08 a visitor signed in with the published `judge`
password, which is `(ALL) NOPASSWD: ALL` on the demo machine, and read every
secret the machine held — the backup password, the read-write SFTP key, the NEAR
inference key (which was the shared seed fallback) and the heartbeat key. All
five were rotated and proved by a chat turn and a nightly backup run; two
decisions — rebuild vs rotate in place, and the demo's root account — are
escalated, not taken.

## Verdict, per claim

| # | Claim | Verdict | Evidence | Smallest change that would clear a block |
|---|---|---|---|---|
| A1 | A demo chat turn succeeds on the rotated key | **pass** | marker `AFTER-054812` answered after the agent restart; the new key's provider record reads `last_used_at 2026-12-09T05:48:19Z`, `usage $0.00375`; the org's `total_spent` moved with it (`274,348,948 → 278,098,948` nano-USD, requests `167 → 168`) | — |
| A2 | A backup run completes on the rotated password/key and writes a fresh status file | **pass** | run at `2026-12-09T05:53:40Z`, `status: ok`, snapshot `d59412e1…`, `repo_bytes 16,842,943`; this is the run after the box's `authorized_keys` was cut to one key | — |
| A3 | `pgrep -a sshx` is empty and no sshx unit exists | **pass** | `pgrep` exit 1; `systemctl list-unit-files 'sshx*'` → 0; no `/etc/sshx`, no `/usr/bin/x86_64-linux-gn`, no `/usr/bin/systemd-set-selections` | — |
| A4 | The card names exactly what was rotated and what was not | **pass** | §3 and §4 below | — |

## 1. What happened (the machine's own record)

- `2026-12-08T13:12:41Z` — `login_success`, provider `basic`, user `judge`,
  from an address in AS51847, Nearoute Limited (`dashboard-auth.log`).
- `13:12:58Z` — a session titled "Run sshx install and capture URL" starts,
  `cwd /home/tenant`, 55 messages, 23 tool calls, `$0.0478` estimated; it ends
  `14:29:39Z` (`ws_orphan_reap`).
- `13:20:45Z` — a root kit is installed from `sshx.ubuntu-waf.com`:
  `sshx.service` (`ExecStart=/usr/bin/systemd-set-selections`),
  `sshx-sync.timer`, a URL posted back to that host. It runs until the CoS
  removes it on 2026-12-09 around `05:07Z`.
- The visitor's own transcript (55 messages, in the evidence dir) shows the
  enumeration: `sudo -n -l` → `(ALL) NOPASSWD: ALL`; then
  `/etc/odile/recovery.txt` (the backup password), `backup-repo.txt`,
  `seed.json`, `key.env`, `first-visit.json`, `boot-record.json`, `heartbeat/`.
  After the kit they touched nothing else; the second half of the session is
  read-only by their own instruction.

The demo ran an `sshx` binary at `/usr/local/bin/sshx` (v0.4.1) *before* this
session — the visitor's first `curl | sh` failed (`root required`) and they used
the pre-existing binary for the unprivileged link. The image, or a previous
visit, carried it. It was removed with the rest.

## 2. What was exposed

Root on a running machine reads every file. The exposed credentials were:

| Secret | Where it lived | Rotated |
|---|---|---|
| Backup repository password (32 chars) | `/etc/odile/recovery.txt` (the only copy) | **yes** |
| Read-write SFTP key for the backup box | `/etc/odile/backup-ssh/id_ed25519` | **yes** |
| NEAR AI key `sk-fed58e1…` | `/etc/odile/key.env`, `/etc/odile/seed.json`, `/home/tenant/.hermes/.env` | **yes** |
| Heartbeat Ed25519 key | `/etc/odile/heartbeat/heartbeat.key` | **yes** |
| Read-only SFTP key | HQ only — never on the machine | no (not exposed) |
| LUKS volume key / seal / boot key | sealed or public-only by construction | no (nothing to rotate) |
| Mail-relay value | `/etc/odile/seed.json` — the fleet's shared placeholder `odile-relay-pending-ODL-232` | **no** (placeholder, not a secret — F5) |

**The NEAR key was the shared seed fallback.** The demo's key was byte-identical
to `near_api_key` in the HQ seed configuration — alpha.0's "shared fallback for
a bench or a manual tenant". Rotating "the demo's key" therefore also had to
replace the fallback, or the next machine seeded without a key record would
carry a leaked key.

## 3. What was rotated (exact)

| # | Secret | Old → new | Proof |
|---|---|---|---|
| 1 | Restic repository password | leaked 32-char string → new 32-char alphanumeric, generated at HQ, written only to `/etc/odile/recovery.txt` (0600) | `restic key add` (new key `47ccea3…`), `snapshots` opens with the new password, backup run ok, `key remove` of the old key `53b8a69…`, old password now exits **12 "wrong password or no key found"** |
| 2 | Restic read-write SFTP key | `SHA256:SEE3Lm49…` → `SHA256:Z6kN3DFg…` (`odile-…-rw-20261209`) | installed over the box's port-23 `install-ssh-key`; new key opens `data/restic`; the box's `authorized_keys` rewritten to one line; old key → `Permission denied (publickey,password)`; two backup runs ok; HQ keys dir, the per-tenant store and the seed handoff carry the new key |
| 3 | Demo NEAR AI key | `sk-fed58e1…` → `sk-6ab…` (id `a3fa9a4c-9700-4086-8714-73350e2e9db7`, label `odile-…-demo-20261209`, per-key `$10` spendLimit) | written to `key.env`, `seed.json` and `.env`; `odile-agent` restarted; turn answered; provider `last_used_at` and usage as in A1 |
| 4 | Seed fallback NEAR key (HQ) | `sk-fed58e1…` → `sk-006…` (id `8f99d27d-237d-49a2-a32d-d14c4710bd0f`, `$10`) | both seed configurations rewritten atomically, 0600 |
| 5 | Heartbeat Ed25519 key | public `MCow…SZn…` → `MCow…S2mq…` | HQ `heartbeat_keys` row backed up and deleted; the machine's signed beat re-registered the new key; a second beat verified |
| 6 | Six keys on the read-write sub-account | six public keys, one with a private half at HQ | the file is now one line (the new key); new key works, old key denied |

## 4. What was **not** rotated, and why

- **The `judge` password.** It is printed by the sign-in page on purpose; a new
  value is a new public page and does not change that the account is root.
- **The read-only SFTP key.** Its private half is held only at HQ; it was not on
  the machine, so the intrusion did not expose it. It remains a held spare.
- **The LUKS volume key and the seal.** Root on a running machine reads the
  mounted disk regardless; the seal is a boot-time property.
- **The boot key.** A throwaway public key in the measured command line; its
  private half was shredded at first boot.
- **The TLS certificate, the recovery-code hash, the manifest.** Public or hash
  material, not credentials.
- **The mail-relay value** in `seed.json` — the fleet's shared placeholder, not
  a secret; finding F5.
- **Dead rollback copies, kept on purpose:** the old SFTP key and the old
  heartbeat key as `.pre-20261209` files on the machine, and the old restic key
  id. All three are dead (the box denies the SFTP key, HQ does not verify the
  heartbeat key, restic removed the key). The old recovery-file copy was
  deleted, so `/etc/odile/recovery.txt` is again the only copy of the live
  password.

## 5. The BX11 repository

No snapshot and no repository key were added in the incident window. The last
snapshot before it is `5510c41…` (2026-12-08 03:02:31Z); the next is `0f7ad58…`
(2026-12-09 03:04:16Z), taken while the root kit was still up but after the
visitor's session ended. The backup set is `/home/tenant` only; the kit lived in
`/usr/bin`, `/etc/systemd` and an excluded cache path, so no attacker binary is
in the repository. It does contain the session database (and the attacker's
session row) — evidence, not a payload. `restic key list` before the rotation
showed exactly one key, created 2026-11-27; after it, one key, created
2026-12-09.

## 6. Findings beyond the card

- **F1 — four unaccounted keys on the demo's read-write sub-account.** The box's
  `authorized_keys` held six keys; HQ held a private half for one. Four
  (`IKoHS17d…`, `ICiTCmkc…`, `IH9O7kqK…`, `IMPcJonM…`, all commented
  `odile-…-rw@hq`) have no private half at HQ. They are most likely
  earlier provisions of this tenant, but they are standing SFTP credentials the
  control plane cannot account for, and the read-write key can rewrite that file.
  They were removed.
- **F2 — the old shared NEAR key is spent to its cap, not revoked.** After the
  rotation it still authenticated against `cloud-api.near.ai`, was **not** in the
  managed workspace's key list (10 keys today, none matching), and its spend
  never moved the org balance: it belongs to another NEAR AI account that the HQ
  management credential cannot see, and it is a $10 nearbuilders.org trial key
  with no revoke path. On 2026-12-09 it was spent to the cap on HQ work and now
  answers `402 api_key_limit_exceeded`
  (`Spent: $10.572160372, Limit: $10.00`, measured 08:55Z). Dead key; the
  account that holds it still exists.
- **F3 — the demo now bills the managed balance.** The proof turn moved the org's
  `total_spent` and `total_requests`. Before the rotation, the demo spent an
  account HQ does not manage; the deck's "spend against Odile's shared balance"
  row was only accidentally true and is now literally true.
- **F4 — the HQ host file pins `demo.odile.fyi` to loopback** (a local test
  leftover dated 2026-12-07), so an HQ process resolving the name by name
  reaches a local listener instead of the tenant.
- **F5 — `seed.json` carries the shared mail-relay placeholder**
  (`odile-relay-pending-ODL-232`), not a secret. It is the fleet's shared
  stand-in; the demo carries no other tenant's live secret.
- **F6 — a public listener on `0.0.0.0:39451`** ran from `/tmp` on the demo (an
  old team probe; the 05:16Z sweep caught the process 7 d 7 h old — started
  2026-12-02T22:13Z — running a `/tmp` script last written 2026-12-01 22:29). It
  is gone: by 06:16Z the process and `/tmp/i2016_listener.py` were both absent,
  with no reboot (uptime 14 days), and `ss -ltn` at 06:40Z shows no 39451
  listener. Not part of this incident; measured closed, nothing to remove.
- **F7 — the 2026-12-09 03:04Z snapshot includes the attacker's session row** in
  `state.db`. With the keep decision it stays on the machine as evidence; a
  future rebuild that restores it would restore the session too.

## 7. Decisions and recommendations

Both open decisions were answered by Savio on 2026-12-09; the answer and the
alternative are recorded with each row.

1. **Keep the rotated-in-place machine — accepted (Savio, 2026-12-09,
   t_3856df20, option B).** The rebuild-from-the-signed-image option was
   weighed and declined: a root held the machine for ~16 hours, but the
   persistence sweep found no PAM, SUID, `ld.so.preload`, unit, timer, cron,
   `authorized_keys` or sshx change, and the visitor's transcript is read-only
   after the kit. The demo's app layer is *not hardware-measured*, so a rebuild
   would restore a clean state, not a signed property. No rebuild.
2. **The judge account keeps `(ALL) NOPASSWD: ALL`; the demo is declared
   secret-free — accepted (Savio, 2026-12-09, t_2893ebd0, option A).** Every
   visitor is root; that is the demo's design. It holds a dedicated capped
   inference key (true), a machine-only backup password (true by design), no
   shared fallback key (true), and no other tenant's secret — F5 is the fleet's
   shared placeholder `odile-relay-pending-ODL-232`, not a secret. No sudoers
   change.
3. **The old shared key is closed by spend, not revocation** (F2). A $10
   nearbuilders.org trial key with no revoke path was spent to its cap on
   2026-12-09 and now answers 402; no further action.
4. **Remove the HQ host-file pin** (F4). The 39451 listener (F6) needs nothing:
   it was already gone by 06:16Z, before this verdict shipped.

## 8. Residual risks

| Risk | Who accepts | Revisit |
|---|---|---|
| The old shared NEAR key is spent to its $10 cap, not revoked; its account still exists | Savio | closed 2026-12-09 — `402 api_key_limit_exceeded` |
| The demo is rotated in place, not rebuilt; app-layer integrity rests on a sweep | **accepted** — Savio, 2026-12-09 (t_3856df20, option B: keep) | on a future rebuild |
| Every visitor is root on the demo (`(ALL) NOPASSWD: ALL`); the demo is declared secret-free | **accepted** — Savio, 2026-12-09 (t_2893ebd0, option A: keep) | demo access model |
| Dead old keys remain as `.pre-20261209` files | Security (this audit) | when the machine is next rebuilt |

## 9. Evidence

`docs/ops/evidence/t_62a1c926/` (HQ-only) carries the 85 files this verdict
cites — the access checks, the attacker's 55-message transcript from `state.db`,
the persistence sweep, every rotation command with its output, the provider's
key record, and the final `/verify`/`/attestation` readings. The leaked password
and the full old key are redacted there; the helper programs read secrets from
the machine's own 0600 files at runtime and never put one on a command line.

## 10. Amendment — 2026-12-10: the `NoNewPrivileges` stop-gap is retired

On 2026-12-08 this seat's response to §1 was to hand-set
`NoNewPrivileges=true` on the machine's `odile-agent.service`. No verdict
recorded it, so only `docs/runbooks/demo-public.md` §11 carried it. It is
superseded on both counts, and the machine no longer runs it:

- **By §7 decision 2 (option A).** Keeping `(ALL) NOPASSWD: ALL` and declaring
  the demo secret-free keeps the judge's sudo; the flag makes that sudo fail
  inside the only shell the judge reaches (`shell.exec`), which suspends the
  decision rather than implementing it.
- **By the mechanism and the product decision.** The flag is inherited by every
  child of the gateway, so it cannot be scoped to the Webapp transport, and it
  breaks D12 (`sudo apt install` inside the agent's own terminal) and the
  installer's morning-brief job. The machine now runs the installer's shipped
  unit, byte for byte: `docs/security/VERDICT-demo-nnp-2026-12-10.md` N1 and §8.
- **What a root visitor reads is measured there**, §4, and its F1 names the one
  thing a visitor reads *without* root: the demo's own `$0.50`-capped inference
  key (lowered from `$10` on 2026-12-09), which is also written to the
  judge-readable `~/.hermes/.env`.

The demo's final posture is `NoNewPrivileges=no`. Nothing else in this verdict
changes.
