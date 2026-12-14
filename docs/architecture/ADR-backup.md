# ADR-004 — The copy that outlives HQ: restic over SFTP to a Hetzner Storage Box BX11

**Status:** Proposed (v3.13 re-cut) · 8 December 2026 · Architect. **The 17 November
2026 cut named Backblaze B2 in Canada East as the destination; the 19 November
2026 re-cut made Cloudflare R2 the interim and kept B2 as the target. Both are
superseded. On 24 November 2026 Savio chose the Hetzner Storage Box BX11, on a
new Hetzner account dedicated to backups, as the destination for all Odile user
backups** (card `t_a548cb0a`). **The box is ordered and active in Helsinki,
Finland (`hel1`) as `odile-backups` — id 709870, created 2026-11-24 06:25:41Z —
and `t_12b3720a` was provisioning its first pair at 07:48Z.** He directed the **shape** on 17 November 2026 —
the copy lives at a third provider, neither the tenant's machine nor HQ, Odile
pays that provider and the subscription price carries it — and under
`docs/AGENT-ORG.md` §3 the **provider, the account, the region and the two
standing credentials on a tenant** are his to approve. He approved all four on
24 November 2026, and this ADR records what that buys, what it costs and what it
gives up.
**Answers:** ODL-570 — "which shape does the backup take, which third provider
keeps the copy, and how is a whole machine restored when the instance is already
gone?" — re-cut by ODL-915 (the R2 interim), by `t_8c2604c9` (v3), by
`t_91c0456f` (v3.12) and by `t_9645876b` (v3.13, this cut).
**Short answer:** keep **restic** and keep the **user's password** — and since
8 December 2026 that password is **derived from the one recovery code**, not a
second secret. Move the destination to **one BX11 Storage Box** — 1 TB,
**Helsinki, Finland (`hel1`)** — reached over **SFTP on port 22** with restic's
`sftp` backend. Each tenant gets **two sub-accounts**, both confined to the box's
`tenants/<slug>` directory: **`odile-<slug>-rw`** (`readonly: false`; its private
key is in the seed and on the guest) and **`odile-<slug>-ro`** (`readonly: true`;
its private key is in the seed only since v3.13 — no user artifact carries it,
§5). A read-only sub-account can
read, but it **cannot upload, delete or modify**. HQ provisions the pair through
the Hetzner Console API with **one project-scoped token**; the main account's
password never leaves Savio's console. List price: **€3.20/month excl. VAT for
the whole box** (≈$3.58 at `ADR-factory-backup.md` §4.2's rate), **$0.36 per
tenant at ten** and **$0.07 at fifty** — and it is the **sub-account count, not
the terabyte, that caps a box at fifty tenants**. The repository's password is
**`P = base32(HMAC-SHA256("odile-recovery-v1", normalise(code)))`** (§5); the
first visit rekeys the repository from the install-time random password to `P`,
so **one code opens the sign-in reset and the backup**. The machine keeps `P` in
**`/etc/odile/repo-key`** (0600 root, §5), never the code, and **the first visit
shows the code and offers no download: there is no recovery file to keep, print
or paste** (v3.13). A whole machine is
restored by rebuilding the image and having the user **type the recovery code
into one page on the new machine** — with one **sign-in with the password chosen at
registration** (B-once, ODL-925 — the first visit is a login, not a setup), no
CLI, no operator key, and nothing HQ **stores** can decrypt the repository
(the one path that can is a code an operator keeps from `/forgot`, §5).

### Change log

| Date | Cut | What changed | Why |
|---|---|---|---|
| 17 November 2026 | v1 | restic → **Backblaze B2, Canada East (Toronto)**; R2 rejected because it shares the Cloudflare account with `odile.fyi` DNS and HQ's only backup | Savio's shape; the lowest-risk third provider then |
| 19 November 2026 | v2 | Destination re-cut to **Cloudflare R2 interim**: `odile-t-<slug>` buckets, bucket-scoped keys, 2 GB per tenant, at most 3 buckets, a 9 GB account cap; B2 retained as the target | The B2 account was suspended at signup; unblock R&D without touching HQ's backup or the free tier |
| 19–20 November 2026 | v2.1, v2.2 | Review corrections; §8's rows named the cards that own them (ODL-924/933/934/935) | Round-1 review: an evidence row must reproduce at the head it ships with |
| 24 November 2026 | **v3 — this re-cut** | **Destination re-cut to a Hetzner Storage Box BX11** on a new, backup-only Hetzner account: one **sub-account pair per tenant** (`readonly: false` / `readonly: true`), one project-scoped **Console API token** at HQ, SFTP on port 22, a **staggered 02:00–06:00 UTC** nightly window sized to **10 concurrent connections**. **R2 and B2 are superseded**; the three-bucket ceiling and the 9 GB cap are R2 history, not current design. The durability trade is stated, not hidden: one box, RAID, snapshots on the same box | Savio, 2026-11-24: the B2 account never came back, R2 was an interim with no tenant data in it, and the Hetzner box is the provider he chose for all user backups |
| 24 November 2026 | v3, amended in place before review | The drill's three corrections: the pair must **nest** (two sub-accounts on one home share `.ssh/authorized_keys`, so a read-only key on the read-write home authenticates as read-write); the connection ceiling measures **25**, not the published 10 (the 26th is refused, box-wide); restic's colon `sftp:` URL carries **no port** (a port written there becomes part of the path) | `t_12b3720a` measured them, and each one changed a sentence |
| 24 November 2026 | v3.1 | Round-1 review corrections: the 26th-connection sentence (not the 11th); every `docs/CLAIMS.md` and public-tree pointer re-derived as a **section and row**, not a line; the 2 GB cap restated as **policy** (its constant, `restic stats` check and `over_cap` write are **added** by ODL-933's re-cut, not "kept"); the pair's name is in the API `name`, not `description`; the runbook banner names §1, §3.1, **§8 and §9** | Round-1 review: an evidence row must reproduce at the head it ships with |
| 25 November 2026 | v3.2 | Round-3 review corrections: the `AGENTS.md` citation re-derived from a line number to the rule's **section and text** (line 61 is now the standing-credential rule; the quoted rule had moved to 63); §11's convention widened to **every mutable document**; the drill's three corrections given their own row above | Round 3: the same pointer drift the round-1 audit cleared, this time in an HQ-local file no `git grep` can see |
| 25 November 2026 | v3.3 | Round-4 review corrections: the two `installer/odile_install.py` line pointers replaced by their **symbols** (`backup_unit_files`, `ensure_pin_files`); §11's citation rule extended to the **generated installer**; the verdict cited where it now lives (`main`), not on its old branch; the **RW-can-lock-out-RO** `authorized_keys` residual recorded with the nesting choice; the runbook's "box is empty" banner replaced by the landed drill's `stats` | ODL-926's merge changed 1,373 lines in that embedded file, so both numbers pointed at unrelated code at the tree that lands; the other three were the round's caveats, closed rather than carried |
| 25 November 2026 | v3.4 | **The first visit is a login, and the restore names the snapshot.** §6's second consequence, §7.1, §7.2 steps 2–6 and §7.3 are re-cut: the user **signs in with the password chosen at registration** (B-once, ODL-925) instead of setting a new sign-in; the first-visit service re-writes the seed's `sign_in_hash` **after** the restore and before the sign-in, because the restored `.env` is the backup night's copy of the verifier and would otherwise accept a **retired** password while refusing the current one; the rebuild seed carries the **T-0 snapshot id** (ADR-005 rev 7) and `backup.py restore <id>` restores that id, with `latest` only as the fallback for a seed that names none; §7.1 gains the T-0 precondition for a windowed rebuild; the "your machine is back" link loses the `?t=` token, which the page has refused with `410` since ODL-925 | ODL-925 landed B-once after v2, so "set a new sign-in" was false at this head — and the order it prescribed (*restore, then set*) now has the opposite failure: the restore is what overwrites the gate. ADR-005 rev 7's windowed rebuild is the flow that makes the T-0 concrete. ODL-937 (`t_c31fb2aa`) is the card that builds both |
| 26 November 2026 | v3.5 | **Attribution only, no decision moved.** §8 names what `t_12b3720a` superseded — the R2-era **destination half** of the old drill (the demo/bench bucket and token setup), not **ODL-938** — and gives the still-live **ODL-938** (`t_7010af06`) its own row for the BX11 destroy → rebuild → paste → restore drill that gates `t_66fcaa02` and `t_8eb17a54`; the provisioning row no longer claims ODL-924 retires `--backup-password-file` — the flag and `seed-rebuilds.json` keep working, with **ODL-937 named as the retirement trigger** — and §1 item 3 and §8's same-slug row are re-worded to match | ODL-351 re-cut the drill's card, and the ADR still named it dead: a builder reading §8 would execute ODL-924's scope against ODL-938's card |
| 26 November 2026 | v3.6 | **ODL-935's exit landed** (§8's exit row). The command is re-cut from the HQ-root `shutil.rmtree` to the BX11 path: the row's URL chooses the branch, the read-write key prunes the repository over SFTP (`restic forget --prune` with a supplied password, or the snapshot-object prune with the key when HQ has no password), both sub-accounts are deleted through the Console API, and `subaccount_deleted_at` is recorded. **A measured correction:** deleting a sub-account removes the account, not its home, so the surviving `tenants/<slug>` is not literally empty — it keeps `.ssh` and the repository's `config` and `keys/`, with no user data (the restic-mode prune leaves the four object directories empty; the key-only production prune removes them). The box's own 04:30 × 10 snapshots carry it for up to about ten days | The verifier's note on `t_1b578030` asked for the "no SFTP path today" label to be unwound with the code; the bench pair measured what that row had asserted |
| 26 November 2026 | v3.7 | **Citations only, no decision moved.** §2's third fact (the paragraph beginning "Three facts in that table") and §11's bullet beginning "The rebuild's password path" stop citing line numbers: the release-setup pointer is now the script's `--user tenant` invocation (`deploy/image/odile-release-setup.sh`), and the three `seed/seed.py` pointers are the names — `seal_backup_password`, the `backup_repo_url` seed key, and `build_seed`'s `fill(config["backup_repo_url"], slug)` | ODL-924's merge grew `seed/seed.py`, so the three numbers pointed at unrelated code at the merge head (inside `_keystream`, a `try:`, a comment), and the script's line had moved with it; §11's rule already says cite the symbol |
| 26 November 2026 | v3.8 | **Tense and attribution only, no decision moved — ODL-933 landed.** §4.3's `SFTP_HOST_RE` note records the shipped refusal (the colon form refuses a port **by name**, in the program's `sftp_target` and in the installer's `validate_backup_seed`); §7.4's cap paragraph, the "nightly timer fires before the user pastes" row and the destination-failure row are re-cut from "added by ODL-933's re-cut" to the shipped behaviour — `BACKUP_TENANT_CAP_BYTES`, the start-of-run and after-prune `restic stats`, `status: over_cap`, `ConditionPathExists=/etc/odile/recovery.txt` and `ensure_recovery`'s skip; §8's row 3 says landed | Card `t_fda54dd4` merges with the code, and the "at this head" labels it leaves behind would read as future at the tree that lands — the same rule v3.6 applied to ODL-935's row |
| 27 November 2026 | v3.9 | **Tense and date labels only, no decision moved.** §2's "The timer" and "The transport credential" rows are labelled with their measurement dates (2026-11-13; 2026-11-12/13) and their "Where" pointers moved to the shipped renderers (`backup_timer_start(slug)`, `ensure_pin_files`) and `backup.md` §1–§2; §4.3's "Today every tenant fires at 03:00" becomes the pre-decision state in the past tense; §11's appendix bullet names `BACKUP_TIMER_TEMPLATE`'s `{start}`/`backup_timer_start(slug)` shape with `RandomizedDelaySec=0` instead of the retired 03:00 constant and its 300 s delay | ODL-933 (26 November) landed the per-slug minute and the seed-written key, so the §2 rows read as present fact at this head and the appendix named a constant whose value had moved |
| 28 November 2026 | v3.10 | **The place row landed, and the ADR's hold on it is over.** §1 item 5, §4.4's hand-off, §8's stale row, §9's off-site row and §12's first bullet now say "Backups are off-site" was published on 28 November 2026 (`t_66fcaa02`) after ODL-938's drill, and name the measured destination: the demo tenant's own `tenants/<slug>` repository on the BX11 (id 709870, `hel1`, Helsinki, FI), restored into a rebuilt machine with `state.db` and `cron/jobs.json` equal to the T-0 dump. No decision moved — the destination, the pair and the drill are v3's | The hold this ADR wrote in v3 is over: a real tenant repository was written to the box and restored from it, and Product landed the sentence on `web/faq.html` and §4.4's destination cell on `web/privacy.html` |
| 8 December 2026 | v3.12 | **The recovery code becomes the repository key.** Savio's product model of 8 December 2026 ("one code opens both", card `t_91c0456f`) makes the code the one secret the owner keeps: the repository password is `P = base32(HMAC-SHA256("odile-recovery-v1", normalise(code)))`, derived by the machine at the first sign-in, at a replace and at a rebuild; the first visit rekeys the repository from the install-time random password to `P`, a replace rekeys `P`→`P'`, and a rebuild derives `P` from the pasted code and needs no file. The recovery file keeps `P` and the directions as the **rescue copy**; it stops being a second key. §1 items 3 and 4, §2's password and "HQ cannot read" rows (both minter paths named: `installer/odile_install.py` and the image's `deploy/image/recovery-seed.py`), §5 (every writer of the file's grammar, not "three programs"), §7.2 steps 3–6, §7.4's wrong-password and lost-file rows, §8, §8.1's build spec (including the image's two copy programs — `install-stack.sh`'s seed block and `sealed-image.sh`'s pair list — and the page's in-tree import), §9's retention, recovery-file and `docs/MVP-V0.1.md` §6.7 rows, §10 and §11 are re-cut; the derivation is pinned (`7HLHLTO…`, §5) with an OpenSSL reproduction and drilled on the BX11 (`docs/evidence/one-recovery-code-rekey.md`) | The split was history, not design: the repository is initialised at install, before any code exists, so the password had to be minted there. Savio's 8 December decision removes the second thing a user must keep; the mechanism is this ADR's and the only new power is an operator who keeps a code seen at `/forgot` (§5, §9). The copy census is the Product Lead's card |
| 8 December 2026 | v3.13 | **The recovery file retires; one code per account, and the certificate pin moves to the account page.** Savio, 8 December 2026, after reviewing v3.12: "Give up file and design recovery solely around one code per user account." The derived key `P`, the rekey primitive and the code-only rebuild stay; **the file itself goes**. §1 items 3–4, §2's password rows and a new fact 5, §5 (the machine's key file `/etc/odile/repo-key`, why not the first-visit state, the certificate pin's new home, the retired read-only key, the legacy grammar as a reader only), §6's rebuilt-not-restored row, §7.1, §7.2 steps 3–6 and the three key moments, §7.3, §7.4 (lost code, the dead file-only rescue, the migration, "HQ is gone", the renewed certificate, the manual beat), §8's builder and migration rows, §8.1's whole build spec (the retirement census, the file list, the tests, the migration, the drills), §9 (the pin row, the lost-code consequence and the `/forgot` caveat), §10, §11 and §12 are re-cut. `deploy/image/recovery-seed.py`'s renderer, the first-visit download routes and the installer's copy-confirmation gate retire with the artifact; the machine's only key store is the new root-only key file, and the certificate fingerprint is reported over the signed heartbeat and shown on the account page. The user-side restic path (the read-only key and `--no-lock` commands in the file) is **dropped**; the agent on a rebuilt machine is the restore path, and "HQ is gone" loses its user-side half — stated, not hidden | The file was the second thing a user had to keep and the only place the certificate pin could live without `/verify`'s own TLS channel. Removing it removes the file-only rescue (a lost code now loses the backup too) and the user's own restic route; the one code is the one secret, and the pin's home moves to the one channel a tenant-URL MITM does not control |
| 13 December 2026 | v3.13, re-cut | **Tense only, no decision moved.** §4.1's store-of-record paragraph, §7's opening sentence and §8's opening sentence are re-cut to what survives: the read-only private half travels in the seed as a held spare (there is no file for the guest to render), a rebuild keeps the same recovery **code**, not a file, and §8's opening now says what **was** new at v3, in the paragraph that also says v3.13 retires the file. Every other hit of the class in this ADR is its own record — the change log, the before-v3.13 rows, §7.4's legacy rows, §8.1's retirement census, §9–§11 and the evidence file's name — and keeps its words | Three sentences named a live file this ADR's own §8.1 retires, so the document contradicted itself at this head |

**Related:** `docs/MVP-V0.1.md` §6.1, §6.7, §8, §12 (D19); `docs/CLAIMS.md` §1
(Access: the recovery-code rows, and §1a's retired recovery-file rows; Money and place: the
Montréal/off-site row and the 30-day row; Reliability: "Backed up nightly") and
§1a ("Held from the public pages");
`docs/architecture/ADR-factory-backup.md` (ADR-003, the factory's own R2 copy)
§4.2–§4.4; `docs/architecture/ADR-007-destroyed-slug.md` (the same-slug
rebuild, landed); `docs/runbooks/backup.md` §1–§9; `docs/runbooks/offboard.md`
§4–§5; `docs/RESTORE.md` (HQ's own restore, not this); cards ODL-215, ODL-218,
`t_fec9f699`, `t_8eb17a54`, `t_ce52bb8d`, `t_9d6fb595`, `t_02b8df9d`, ODL-570,
ODL-915, ODL-924, ODL-933, ODL-934, ODL-935, ODL-937, ODL-938, `t_a548cb0a`,
`t_12b3720a`, `t_8c2604c9`, and the v3.12/v3.13 pair `t_91c0456f`
(one code derives the key) / `t_9645876b` (this cut, the file retires).
**Decision owner:** Architect for the mechanism, the include set, the schedule
and the restore path; **Savio for the provider, the account, the region, the
credentials and the durability trade** (§3 of the authority matrix). Product
lands any sentence that moves (`docs/CLAIMS.md`) — this ADR proposes one and
changes none.

---

## 1. The invariant at risk

Five sentences the product depends on: four are internal invariants, and the
fifth is a deck sentence still **held from the public pages** (`docs/CLAIMS.md`
§1a, "Held from the public pages").

1. **The copy survives the machine.** *True, drilled.* ODL-215's nightly restic
   snapshot and a destroy-and-restore were measured on 2026-11-12 (§2).
2. **The copy survives HQ.** **False at this head; the destination this ADR
   names is what makes it true.** The repository's destination is still HQ's own
   disk: `backup.odile.fyi` does not resolve, and the drill wrote to a dedicated
   chrooted `sshd` on HQ's port 2222, under `/srv/odile-backup/tenants/<slug>`
   (`docs/runbooks/backup.md` §3). HQ is itself one Servury guest: the address
   behind `mail.odile.fyi` — the public tree writes it as `203.0.113.139`
   (`docs/ops/PUBLIC-TREE.md`, the address row; local-only, so it is cited by
   row, not by line) — resolves to **AS395904 Servury, Montréal**,
   the same provider and the same city as the tenant machines. One Servury
   suspension, one dead host or one billing failure loses the tenant's machine,
   the control plane and the only copy at the same moment. **This is the
   invariant the card exists for**, and it is Savio's sentence of 17 November
   2026 restated. The R2 interim did not reach it: two buckets were created on
   2026-11-22 and two read-write token pairs worked on 2026-11-23, but no
   read-only twin was ever minted, **no tenant byte was written to them**, and
   the provisioning card (`t_83d6fd7d`) never landed. Under v3 the repository
   moves to a Hetzner box: a different provider from Servury, a different
   account from Cloudflare, a different country from the machine. The box exists
   — `stats` 0 bytes at 06:30Z, 1 MiB of the drill's own fixture at 07:48Z — so
   the sentence becomes true **only when it holds a tenant's repository**:
   `t_12b3720a` creates the first pair and runs the real drill.
3. **Only the user can read it.** *True, and now true of one secret.* No
   repository password exists in `/root/.odile`, `/etc/odile` or `/opt/odile`
   (measured, §2), so the storage path is clean. The rebuild path is clean too:
   since v3.12 the password is **derived from the recovery code**
   (`P = base32(HMAC-SHA256("odile-recovery-v1", normalise(code)))`, §5), and
   since v3.13 the user **types the code on the machine** — there is no file to
   download, keep or paste. The machine keeps `P` in `/etc/odile/repo-key`
   (0600 root, §5), never the code; `--backup-password-file` is retired by the
   page that accepts the code (ODL-937's re-cut, §8) and `/etc/odile/recovery.txt`
   is retired by this cut (§8.1).
   **What HQ can do, stated plainly:** the seed carries the tenant's
   read-write **private key** and its read-only twin, so HQ holds both keys and
   can read the ciphertext and write garbage; it cannot read one byte of
   plaintext, because the password is derived from a code HQ stores only as a
   scrypt hash. **The one path that widens this is `/forgot`:** the account
   reset posts the code to HQ, so an operator who keeps a code seen there can
   derive `P` and decrypt the repository — the same residual class as the
   registration password HQ sees at every sign-in (decision §2.1, D-2), one step
   wider because the code now opens data as well as sign-in. It is stated in §5
   and §9, not hidden; nothing HQ *stores* derives `P`.
   *Before v3.12* the split was the same residual in another form: the machine's
   file held a random password and root, or a support grant, could read it.
   Deriving `P` from the code does not add a party to that; HMAC is one-way, so
   root learns the backup key exactly as today and **not** the code. What it
   does add is that a **code** is now a data bearer: a leaked code opens the
   backup until it is replaced (decision §6's leak sentence, D-6/D-20 copy).
4. **The user can get the bytes back without us.** *Weaker since v3.13: true only
   through a machine Odile rebuilt.* `docs/MVP-V0.1.md` §6.7 and
   `docs/CLAIMS.md` §1 "Money and place", the 30-day row, promise that the
   encrypted backup is kept 30 days and that Odile can delete it, not read it —
   they do **not** promise a download. Under v3 the recovery file carried the
   repository URL, the host-key fingerprint and the **read-only private key**,
   so a user, their lawyer or their next provider could pull the repository with
   `restic` and `ssh`, without Odile and without a support grant. **v3.13 drops
   that route** (decision §5): the file is the thing Savio removed, the
   read-only key stays at HQ, and the restore path is **the agent on a rebuilt
   machine**, which needs Odile's published image and the seed's transport
   fields. The code alone still proves the key (`P`) and still restores into a
   machine Odile rebuilt — the drill in `docs/evidence/one-recovery-code-rekey.md`
   and this cut's `docs/evidence/no-recovery-file-v3.13.md` measure it — but a
   user standing on the repository with no Odile cannot open it. **The "HQ is
   gone" row in §7.4 is re-cut to say so**, and `docs/MVP-V0.1.md` §6.7's
   "downloaded or restored into a rebuilt machine" loses its "downloaded" half
   (Product, `t_2ba7816a`). What does not move: nothing HQ *stores* derives
   `P`, and the code still opens the backup on a machine we rebuilt.
5. **"Backups are off-site."** *In the deck and on the page since 28 November
   2026 (`t_66fcaa02`).* `docs/CLAIMS.md` §1 "Money and place" carries it; §1a
   held it until ODL-938's drill (`t_7010af06`, `docs/evidence/a3-bx11-drill.md`)
   measured the destination: a Hetzner Storage Box BX11 (id 709870, `hel1`,
   Helsinki, Finland, the EU), a different provider, account and country from
   HQ, holding the demo tenant's own repository in `tenants/<slug>` over SFTP,
   which the drill restored a rebuilt machine from. The destination cell's
   sentence is §4.4's. `t_5f10dd14` landed the 30-day retention row on 19
   November 2026 and, at that date, corrected `web/privacy.html`'s destination
   cell to "an SFTP storage box at HQ" because the bytes were then on HQ's disk;
   both page sentences are Product's, and this ADR itself published nothing.

**What this ADR preserves:** the shape (restic), the password (derived on the
guest from the user's code since v3.12, user-held, never stored at HQ), the
nightly timer, the status record and the heartbeat, the include set and every
measured number's meaning. **What it changes:** the
destination, the credential that reaches it, the schedule, and the path a
rebuilt machine takes to its own data. **What it gives up, named in §4.5:** the
only surviving copy moves from object storage with erasure coding (B2's 17+3)
to **one box with RAID and snapshots on the same box**. Savio overrode that
rejection on 24 November 2026; this ADR states the residual risk and the
mitigation instead of calling it gone. **What it must not do:** add an operator
key, an escrow or a recovery account; touch HQ's `hermes-hq-backup` bucket; or
sell a sentence the deck does not already own.

## 2. What exists today, measured

The demo tenant `odl-7971a8` — the runbooks' "live tenant", and the only
machine with a measured repository. Nothing in this table is a projection; each
line is a measurement with a date and a source.

| Fact | Value | Where |
|---|---|---|
| The nightly snapshot | 156,311 files / **3,139,596,963 bytes** in 27.3 s, 2026-11-12T19:02:41Z | `backup.md` §8 |
| The repository after the first full run | **1,017,111,156 bytes** (3.09× compression + dedup) | `backup.md` §8 |
| The tenant's home | 4.1 GB; root disk 7.3 GB with 883 MB free, 2026-11-13 | `offboard.md` §1 |
| File restore (Drill 1) | canary deleted → checksum-verified: **0.931 s** | `backup.md` §4 |
| Whole-machine restore (Drill 2) | 550 files / 3.630 MiB into a rebuilt guest: **0.861 s**; timed rebuild-and-restore **38m03s**; end-to-end **84m13s**; of the 38m03s, **14m24s** is the machine's own work (build 7m48s, boot to first-visit 6m29s, restore 0.861 s, transfer and checksum 6 s) | `backup.md` §5.5 |
| HQ cannot read the repository | no password in `/root/.odile`, `/etc/odile`, `/opt/odile` (`rc=1`); HQ holds only the code's scrypt hash, which does not derive `P`; `restic` with a wrong password — and with the key derived from a wrong code — exits 12; a data pack carries no plaintext name. **Re-measured 2026-12-08** (`docs/evidence/one-recovery-code-rekey.md`) | `backup.md` §1, 2026-11-12T23:24Z; §5; the v3.12 drill |
| The repository password | **Since v3.12** `P = base32(HMAC-SHA256("odile-recovery-v1", normalise(code)))` (52 characters, §5): derived on the machine by `scripts/recovery_key.py` (`derive_repo_password`) and, **since v3.13**, written to `/etc/odile/repo-key` (0600 root, `scripts/repo_key.py`) — v3.12 also wrote it to `/etc/odile/recovery.txt` and to the user's downloaded file, both retired by this cut. It replaces the install-time 32-character random password at the first sign-in; the key file carries that install password as `current` until then. Nobody at HQ holds it | §5; `scripts/recovery_key.py`; `scripts/repo_key.py`; `docs/evidence/no-recovery-file-v3.13.md` |
| The repository password, before v3.13 | written to `/etc/odile/recovery.txt` (0600) on the guest and in the user's downloaded recovery file, and (v3.12) to the same file's `Backup password:` line as a rescue copy. **v3.13 makes the legacy file a read-only migration source**: `scripts/backup.py` and the restore unit read it only when `/etc/odile/repo-key` has no key, and the first code-bearing moment then rekeys and deletes it (§8.1) | §5, §8.1; `deploy/image/recovery-seed.py` (`render`, retiring) |
| The repository password, before v3.12 | 32 random characters minted at install by **one of two writers** — `installer/odile_install.py`'s `generate_password` on the release-installer path, or `deploy/image/recovery-seed.py`'s own `generate_password` in the first-visit unit's `ExecStartPre` on an image-built tenant (the installer adopts the password that file holds) — in `/etc/odile/recovery.txt` (0600) on the guest and in the user's downloaded recovery file; nobody at HQ. Still the key of a tenant that has not been rekeyed yet (§8's migration) | `backup.md` §1; `deploy/image/recovery-seed.py` (`generate_password`, `render`); `installer/odile_install.py` (`generate_password`) |
| The transport credential (measured 2026-11-12/13) | an ed25519 key **generated on the guest**, public half registered on the box; the box's host key pinned in `known_hosts`; since ODL-924/933 the installer writes both files from the seed and the machine generates no key of its own | `backup.md` §1–§2 (the trust-boundary row and "the seed's half"), `installer/odile_install.py` (`ensure_pin_files`) |
| The destination | `sftp:odile-backup@backup.odile.fyi:/tenants/<slug>` — **a name that does not resolve**; the drill used `sftp://***@203.0.113.139:2222/tenants/<slug>` | `backup.md` §3, §9 |
| The include set | `--home` (which the installer sets to the tenant layout's home), minus `.hermes/hermes-agent`, `.hermes/tools`, `.hermes/installs`, `.hermes/cache`, `.hermes/logs`, `.hermes/audio_cache`, `.hermes/image_cache`, `.cache`, `.npm`, `.local/share/uv`, `node_modules`, `__pycache__` | `installer/odile_install.py` (`DEFAULT_EXCLUDES`) |
| Retention | 7 daily + 4 weekly, pruned on every run, grouped by `--host <slug>` so a rebuild stays one group | `backup.md` §2, §7 |
| The timer (measured 2026-11-13) | `OnCalendar=*-*-* 03:00:00`, `Persistent=true`, `RandomizedDelaySec=300` — **every tenant at the same clock time**; superseded by §4.3's per-slug minute | `installer/odile_install.py` (`BACKUP_TIMER_TEMPLATE`, now `OnCalendar=*-*-* {start}:00` filled by `backup_timer_start(slug)`, `RandomizedDelaySec=0`), `backup.md` §2 |

**Corrected by the BX11 drill (ODL-938, 2026-11-28).** The two snapshot rows
above are the **fixture `odl-fake01`**, not the demo tenant the table's opening
sentence names: `backup.md` §8's 2026-11-12 run is that fixture's, with a home
built to fill the include set. The demo tenant's own repository, written to the
BX11 on 2026-11-27 with its real include set, is **2,808,994 bytes for 515
files / 16,395,412 bytes** — its 4.2 GB home is 3.9 GB of install trees the
shipped `DEFAULT_EXCLUDES` skip. The 1.017 GB figure (and the "3 GB home" in
§7.2's transfer paragraph) describes the fixture and a home without the
excludes; the drill's own transfer measurement (1.0 GiB, 65.91 s up / 67.32 s
down, ~16 MB/s) bounds the modelled size. `docs/evidence/a3-bx11-drill.md` §2/§6.

**Three facts in that table are worse than the table looks, and each one is a
failure the builder did not test.**

1. **The destination shares HQ's fate.** The runbook says it in its own words:
   "the backup survives the tenant, not the loss of HQ" (`backup.md` §3). The
   stand-in was honest; the box that replaces it exists and holds only the
   drill's own fixture (`stats` 0 bytes at 06:30Z, 1 MiB at 07:48Z), so **no
   tenant byte has left HQ yet**, and `t_8eb17a54` is now "retire the stand-in",
   not "buy a box". The R2 interim put nothing in its buckets either.
2. **The rebuild path put the user's recovery file on HQ's disk.**
   *(v3.12: resolved for the normal path; v3.13: the file no longer exists.)*
   The `--backup-password-file` argument is a *path*, so the password is not on
   `argv`, but the file it names
   is on HQ while the rebuild runs — and the "HQ cannot read" measurement greps
   `/root/.odile`, `/etc/odile` and `/opt/odile`, none of which is a shell's `~`.
   A rebuild is also the one moment the repository password is *supposed* to be
   the user's alone. **Since v3.12 the rebuild is a paste on the machine and the
   normal path needs no file at all** (the code derives the key); since v3.13
   there is no file at all, and the user types the code.
3. **The include set is a flag, and the wrong flag succeeds.** The installer's
   backup unit is rendered from `layout.home` (`backup_unit_files` in
   `installer/odile_install.py`), which for a tenant is `/home/tenant`
   (`Layout.tenant`; `DEFAULT_HOME`; the image runs the installer with
   `--user tenant` in `deploy/image/odile-release-setup.sh`) — the same string
   the live unit the drill measured names (`backup.md` §2.1). So today the two
   homes agree, and **no migration or home-mapping is needed**: the failure is a
   rebuild whose unit or restore call drops `--home` or overrides it. A restore
   under a wrong `--home` succeeds, restores an empty tree, and reports `ok`.
   The drill must assert that `state.db` and `cron/jobs.json` came back, not
   that restic exited zero.
4. **The code is now a data bearer, and it passes through HQ at `/forgot`.**
   (v3.12.) The repository key is derived from the code, so anyone who sees the
   code can open the backup. HQ *stores* only its scrypt hash, which derives
   nothing; but the account reset is `POST /forgot` with the code in the form
   (`render_forgot`, `app.py`'s `/forgot` handler), so an operator who reads
   that request can keep the code and derive `P`. That is the D-2 residual
   (HQ sees the password at registration and sign-in) applied to the code, and
   it is the one place this cut widens the operator's power. It does not add a
   stored credential: the hash is not a bearer, and a code that is not seen at a
   reset is not at HQ in any form. The copy consequence is Product's (§9).
5. **The key's first proposed home would have lost it.** *(v3.13.)* v3.12 put
   `repo_key`/`pending_repo_key` in `/etc/odile/first-visit.json`. That state
   has **two writers**: the page rewrites it under an `flock`, and
   `scripts/heartbeat.py recovery` rewrites it after HQ acknowledges a push
   **without that lock** (its own read-modify-write). A lost update would drop
   the one secret that opens the backup, and the machine could not derive it
   again — it holds only `hash(code)`. A push acknowledgement racing a first
   visit is milliseconds of window with a total consequence. The key therefore
   lives in its own root-only file, `/etc/odile/repo-key`, with one writer class
   and a `pending` slot for the rekey's retry (§5). The state keeps only facts
   a lost update can afford to lose. The push's own race on `recovery_hash`
   predates this cut (it is the same read-modify-write without the page's lock);
   it is named here, not fixed, and it does not touch the key.

**The new destination, measured and read on 24 November 2026.** The box was
ordered at 06:25Z and answers the API; each row below says whether it is a
measurement of *our box* — `GET https://api.hetzner.com/v1/storage_boxes`,
recorded at `/root/.odile/hetzner-box.json` (0600, 06:30:36Z) — or a fact read
from the vendor's own pages.

| Fact | Value | Source, date |
|---|---|---|
| **The box, measured** | **id 709870, name `odile-backups`, username u728180, server `u728180.your-storagebox.de`, system `HEL1-BX192`, status `active`, created 2026-11-24T06:25:41Z**; `stats` **0 / 0 / 0 bytes at 06:30:36Z** and **1,048,576 bytes (`size_data`) at 07:48Z** — the drill's own repository (4 files, 1.023 MiB, snapshot `608ef125`), **no tenant repository** | `GET /storage_boxes/709870`, 06:30:36Z and 07:48Z; `/root/.odile/hetzner-box.json` (0600); `docs/evidence/hetzner-bx11/05-restic-drill.txt` |
| **Its settings as ordered, measured** | `location` **hel1 / Helsinki / FI**, network zone `eu-central`; `ssh_enabled: true`, `reachable_externally: true`, `samba`, `webdav`, `zfs` false; `snapshot_plan` **04:30 UTC, max 10**; `subaccounts_limit` **100**; `snapshot_limit` 10, `automatic_snapshot_limit` 10; size 1,099,511,627,776 bytes; `protection.delete` **false at 06:30Z, true at 07:48Z** (`t_12b3720a` set it) | same |
| **The API token, measured** | one project-scoped Console API token at `/root/.odile/hetzner-api-token` (**0600**, one `HETZNER_API_TOKEN` line); `GET /storage_boxes` with it answers the box above, so the scope works and HQ needs nothing else | measured 2026-11-24 06:27–06:30Z |
| The account's login, measured | the account password was accepted at `accounts.hetzner.com` and Hetzner demanded a **6-digit code mailed to the account address** (`/2fa`) at 04:57Z; the API token, not the password, is what HQ uses. **The password was removed from HQ on 2026-11-25 (ODL-924):** the file holds `HETZNER_LOGIN` only | measured 2026-11-24 04:57Z; login at `/root/.odile/hetzner-account.env` (0600, one `HETZNER_LOGIN` line, 57 bytes) |
| The product, read | **BX11: 1 TB, 100 sub-accounts, 10 snapshots (10 automated), 10 concurrent connections (published; 25 measured, §4.3), unlimited traffic, Germany (FSN1) or Finland (HEL1), no minimum contract term, cancellation immediately, €3.20/month excl. VAT, no setup fee** | `hetzner.com/storage/storage-box/` and `/bx11/`, read 2026-11-24 |
| Protocols, read | SFTP, SCP, rsync over SSH, BorgBackup, rclone, FTP/FTPS, SMB, WebDAV, HTTPS — **restic is listed as supported** | same page, read 2026-11-24 |
| SFTP and SSH ports, read | **SFTP/SCP on port 22 is always active and cannot be disabled; it has no interactive access.** "SSH Support" enables port **23** (interactive, rsync, Borg). Port 22 takes the public key in **RFC4716** format; port 23 takes **OpenSSH** format | `docs.hetzner.com/storage/storage-box/general` and `.../getting-started/creating-a-storage-box`, read 2026-11-24 |
| Sub-accounts, read | a sub-account gets **its own username, its own hostname (`uXXXXX-subN.your-storagebox.de`) and its own `authorized_keys`**; it sees only its `home_directory`; **a read-only sub-account "prevents it from uploading, deleting, and modifying files"** | API reference + product page, read 2026-11-24 |
| Durability, read | **RAID "which can withstand several drive failures"; "the data is not mirrored onto other servers"**; block checksums detect and correct bit errors | Hetzner's FAQ on the Storage Box page, read 2026-11-24 |
| The API, read | `https://api.hetzner.com/v1`, Console API token, project-scoped: `GET\|POST /storage_boxes`, `GET\|POST /storage_boxes/{id}/subaccounts`, `GET\|PUT\|DELETE /storage_boxes/{id}/subaccounts/{subaccount_id}`, `POST /storage_boxes/{id}/actions/{change_protection,change_type,reset_password,update_access_settings}`, and `POST /storage_boxes/{id}/subaccounts/{subaccount_id}/actions/update_access_settings`; the returned object carries `location`, `access_settings`, `snapshot_plan`, **`stats {size, size_data, size_snapshots}`** and `protection {delete}` | `docs.hetzner.cloud/reference/hetzner`, read 2026-11-24 |

## 3. The three shapes the card asks about

The card names three: a restic repository plus a password, a single encrypted
archive, and a user-driven download. They differ in what the provider can do,
what the user holds, and what has to exist for a restore. **The destination
changed the cost argument:** on a **flat €3.20/month for 1 TB**, all three
shapes cost the same until the tenants' repositories pass 1 TB, so cost no
longer separates them. What separates them is integrity, partial restore and
whether a drill exists.

| | **A. restic repository + password** | **B. one encrypted archive a night** | **C. user-driven download only** |
|---|---|---|---|
| What the provider holds | ciphertext (restic: AES-256-CTR + Poly1305-AES, scrypt KDF), object sizes, access times | one opaque blob per night; same visibility, no dedup, so 11 blobs for 7 daily + 4 weekly | the archive, for as long as the download window is open |
| The secret the user holds | **v3.13: the recovery code**, which derives the 52-character password at restore time (v3.12 and earlier: a 32-character password in the recovery file, plus the read-only key) | an age/tar passphrase (or an identity file) — the same shape in the user's hands | the passphrase, **and the file itself** |
| What Odile can do | delete, withhold, or write garbage (the read-write key and the API token); never forge a snapshot restic will accept (no password) | same | same, plus delete the copy the user never downloaded |
| Restore machinery | `restic restore` on the guest; partial restore and `restic check` exist | `age -d \| tar -x` — no partial restore, no integrity check, and a torn `state.db` unless the same WAL-safe staging is rebuilt by hand | the user's laptop must still have the file; no machine-side machinery at all |
| Nightly cost of a run | only the delta (measured: 27.3 s for 3.14 GB on the first run, seconds after) | a full 2–2.5 GB upload every night | none until the user asks |
| Cost per tenant / month | **$0.36 at ten tenants, $0.07 at fifty** — one flat box either way | the same flat box, ~24 GB used instead of ~2 GB | the same flat box, ~2 GB used |
| Verdict | **Chosen** | Rejected: not cost — integrity, partial restore and a full rewrite of the program and the drill are | Kept, but as the **exit** and the **second copy**, not as the backup |

**Why A.** It is the only one of the three with a measured restore, a measured
"HQ cannot read", a program in the installer and a runbook a stranger can follow.
B is a different program, a retired drill and a nightly full upload on a small
guest, to buy a single-file shape that a non-technical user cannot open without a
terminal anyway (`age`, `tar`). C alone fails the only case that matters — the
machine is gone and the user never downloaded — and it makes the RPO "whenever the
user last remembered" instead of "since 03:00". C was the right *exit* under v3 —
the recovery file carried the read-only key and the URL so a download needed no
handover — and **v3.13 gives that exit up**: the file is gone, so the user's
second copy is a rebuild Odile performs (§5, §9). The shape (A) does not change.

**What A does not buy, stated plainly.** A restic repository needs restic to read
it. That is fine here: restic is pinned in the image (0.18.0-1+b4) and any Linux
has it in its archive, and the exit path in §5 hands the user the URL, the key
and the password (or the code that derives it), not a tarball.

## 4. The destination

The shape is settled; the destination is the card's second question, and after
24 November 2026 it has **one answer**: the Hetzner Storage Box BX11, on the new
Hetzner account whose only workload is backups. Prices are list prices read on
24 November 2026 from the vendors' own pages where marked.

| | **Hetzner Storage Box BX11 — the destination** | Cloudflare R2 — *superseded 2026-11-24* | Backblaze B2, Canada East — *superseded 2026-11-24* |
|---|---|---|---|
| Protocol and path | **SFTP on port 22** (always on, no interactive access), `sftp:<subaccount>@<subaccount>.your-storagebox.de:repo`; restic's `sftp` backend | S3 API over HTTPS/443; restic's `s3` backend | S3 API over HTTPS/443; restic's `s3` backend |
| Where the bytes are | **Helsinki, Finland (`hel1`)** — chosen at order, and the box is active there (`HEL1-BX192`) | Cloudflare's default jurisdiction, a best-effort `enam` hint; not guaranteed to be in Canada | Toronto, Ontario — `ca-east-006` |
| Capacity and cost at our size | **1 TB flat, €3.20/mo excl. VAT (≈$3.58), unlimited traffic, no minimum term**; 100 sub-accounts (measured); 10 snapshots; **10 concurrent connections published, 25 measured** | 10 GB-month free across the account, then $0.015/GB-mo; no per-bucket cap (the 9 GB ceiling was ours) | first 10 GB free, then $6.95/TB-mo; 100 buckets/account |
| Cost per tenant / month at 1.017 GB | **$0.36 at ten tenants; $0.07 at fifty** — the box is one fixed cost | $0.00 inside the shared free tier; ≈$0.09 at a 15 GB envelope | $0.01 |
| Durability of the only surviving copy | **RAID, "the data is not mirrored onto other servers"**; block checksums; **10 snapshots on the same box** | 11 nines claimed, in the same account as HQ's DNS and HQ's only backup | 11 nines claimed; 17 data + 3 parity shards |
| Per-tenant scope | **one sub-account pair per tenant**, each with its own username, hostname and `authorized_keys`, confined to `tenants/<slug>` | one bucket per tenant, token restricted to it | one bucket per tenant, app key restricted to it |
| The credential the guest needs | the tenant's **read-write private key** (ed25519), in the seed; its public half on the read-write sub-account | an Object Read & Write token in the seed | an S3 application key in the seed |
| New network path from a tenant | **SFTP/22 out** to one hostname, with a pinned host key | HTTPS/443 | HTTPS/443 |
| Shared fate with today's copies | **none**: not Servury, not HQ, not Cloudflare, not the same country | the same Cloudflare account as `odile.fyi` DNS and HQ's only backup | none |
| Verdict | **Chosen by Savio, 24 November 2026** | Superseded | Superseded |

**Why one box and not a second copy.** A second box in a second location is
€6.40/month and would restore the durability property §4.5 gives up. It is
rejected here for the same reason ADR-003 §4.1 rejected a second HQ copy: a
second copy doubles what can be wrong at 03:00 and still needs its own drill, and
at alpha.0's size the first copy is the one that has to exist. **This is the
first thing to revisit** (§4.5).

### 4.1 The per-tenant layout

**The pair, and what each can do.** One tenant, one pair, **both inside the
tenant's directory `tenants/<slug>` but never on the same home directory** — and
that is a hard requirement, not tidiness. **The `.ssh/authorized_keys` file lives
in the home directory**, so two sub-accounts that share a home also share one
`authorized_keys`: the drill measured exactly that on 2026-11-24 — with both
accounts on `tenants/odl-bench`, its **read-only key authenticated to the
read-write sub-account and wrote a file** (the first RO account, id 392552,
reproduced twice before the re-cut). The measured pair is therefore
**`tenants/odl-bench` for `-rw`** and **`tenants/odl-bench/data` for `-ro`**, and
on that pair the RO key is denied on the read-write sub-account and reads the
repository on its own (`--no-lock`). The rule the ADR fixes: the read-only home
is a **subdirectory of the read-write home that holds the repository**, so the
user's key opens the repository and nothing above it:

| Sub-account | `access_settings` | The key | What it can do |
|---|---|---|---|
| `odile-<slug>-rw` | `readonly: false`, `ssh_enabled: true`, `reachable_externally: true`, `samba_enabled: false`, `webdav_enabled: false`; home `tenants/<slug>` | generated at provision, private half in the seed → `/etc/odile/backup-ssh/id_ed25519` (0600) | `init`, `backup`, `prune`, `check`, `restore` — everything restic does |
| `odile-<slug>-ro` | `readonly: true`, same rest; home **`tenants/<slug>/data`, a subdirectory of the rw home** (never the same home: shared keys) | generated at provision, private half in the seed only since v3.13 (it was in the user's recovery file before) | `snapshots`, `check`, `restore` — **it cannot upload, delete or modify**, and it cannot write restic's lock file, so every command carries `--no-lock`. **Since v3.13 nothing on the tenant or in the user's hands uses this key**; it is a held spare (§5) |

**What the nesting still gives up, and the choice made.** Because the read-only
home is a subdirectory of the read-write home, the read-write account can
rewrite `tenants/<slug>/data/.ssh/authorized_keys` and lock the read-only key
out: a **denial of service on the restore path, not an escalation** — the
read-write key already owns every byte the read-only key can see. The inverse
nesting (read-only home the parent, read-write home `tenants/<slug>/data`)
removes even that, but it is not the pair the drill measured and it would put the
read-write account's home below a read-only one. **This ADR keeps the measured
nesting and records the residual**; changing it later is a directory move and a
re-seeded URL, not a data migration (`t_12b3720a`'s verdict, "RW can rewrite
RO's `authorized_keys`").

**Naming.** Our name for the pair is `odile-<slug>-rw` / `odile-<slug>-ro`,
carried in the sub-account's **`name`** (the measured pair reads
`odile-odl-bench-rw` / `odile-odl-bench-ro` in `name`; `description` is empty on
both) and in the tenant row. **Hetzner
assigns the login**: the sub-account's login is `u<box>-sub<N>` and its
hostname is `u<box>-sub<N>.your-storagebox.de`, so the ADR never derives a login
from the slug — it records what the API returned. The pair is slug-scoped, and a
tenant cannot see another tenant's directory: each sub-account's home directory
is inside `tenants/<slug>` on the box, and the box's main account sees the tree
under its own `/home`.

**The repository URL** is the shipped program's grammar
(`scripts/backup.py:SFTP_HOST_RE`): `sftp:u<box>-sub<N>@u<box>-sub<N>.your-storagebox.de:repo`
— the path **relative to the sub-account's home**, so no absolute path and no
leading slash. That URL is one line in `/etc/odile/backup-repo.txt`, written
from the seed's `backup_repo_url` by `ensure_pin_files` in
`installer/odile_install.py`.

**The URL carries no port, and that is a measured trap.** restic's colon form
has no port field: `sftp:user@host:22/path` is the path `22/path`, and the drill
measured exactly that — its first `init` created a literal `22/` directory, and
the read-only account then saw `Lstat 22/restic/config`. The port belongs in
`sftp.command` (`-p 22`), which `scripts/backup.py` already builds; the URL stays
`sftp:user@host:repo`. (`SFTP_HOST_RE` accepts a port in the `sftp://` form; the
colon form refuses one **by name** — ODL-933 shipped that on both sides, the
program's `sftp_target` and the installer's `validate_backup_seed`.)

A fresh start without a restore (§7.4) is a new `repo-<4 hex>` directory
**inside the same sub-account** — no API call, no new sub-account — with the old
directory kept 30 days and then emptied by the exit.

**The store of record.** `detail` in the tenant row is the cache, not the store
of record: `reopen` (ADR-007) rewrites it on a destroy→rebuild. The durable copy
is `/root/.odile/hetzner/odile-<slug>.env` (0600), holding the box id, the two
sub-account ids and usernames, the repository URL and **both private keys**; the
reopen path re-reads it and re-records the row. Both keys are in it for the same
reason: the seed that provisions the guest carries both private halves, so the
read-only one has to travel there once — since v3.13 as a held spare, with no
file for the guest to render (§4.1, §5) — and a rebuild's seed (the "start
fresh" branch, §7.4) must deliver it again.

**The 2 GB fair-use cap is policy, and the program enforces it** (shipped by
ODL-933, `t_fda54dd4`). The cap is a per-repository envelope, not a provider
limit: `scripts/backup.py run` reads `BACKUP_TENANT_CAP_BYTES` (default
`2000000000`), reads the repository with `restic stats --mode raw-data` at the
start **and** after the prune, writes `status: over_cap` with the size, and a
run that starts over the cap **uploads nothing** — so growth stops at one
night's delta above 2.0 GB. The cap never deletes: the last good snapshot
stays until an operator prunes. **Fifty tenants at the cap use 100 GB of 1
TB**; the cap is a fair-use guard, not a capacity plan.

**The ceiling that replaces the three-bucket cap.** The ordered box reports
**`subaccounts_limit: 100`** (measured 2026-11-24 06:30Z), and a pair per tenant
means **50 tenants per box — the sub-account count, not the terabyte, is the
binding constraint**. It does not move with an upgrade: the feature table lists
100 sub-accounts and 10 concurrent connections for every BX tier, so a bigger
box buys capacity, not more tenants. The provisioning path therefore **counts
the pairs and refuses the 51st** — the same structural check the R2 layout made
on buckets — and the 51st tenant is the signal that a **second box** is the next
purchase.

### 4.2 The credentials, and what each one can reach

**The API token at HQ: one, project-scoped, and only for provisioning.** Savio
creates it in the Hetzner Console (Project → Security → API Tokens, Read &
Write) — card `t_a548cb0a` — and it lands at
`/root/.odile/hetzner-api-token` (0600). It is used by provisioning, by the
box's delete protection, and by the daily usage readback (§8), and by nothing
else:

- `POST /storage_boxes/{id}/actions/change_protection` — `delete` protection on
  the box (§4.5). Measured `false` at 06:30Z and **`true` at 07:48Z**, set by
  `t_12b3720a` before the first tenant byte, as designed. The `POST
  /storage_boxes` that ordered the box (id 709870, 06:25:41Z) is behind us and
  is not a code path.
- `GET /storage_boxes/{id}/subaccounts` and `POST …/subaccounts` — read the
  count and create the pair.
- `POST …/subaccounts/{subaccount_id}/actions/update_access_settings` — set or
  correct the access settings.
- `DELETE …/subaccounts/{subaccount_id}` — the exit and the rotation.
- `GET /storage_boxes` — the usage readback (`stats.size_data`,
  `stats.size_snapshots`).

**What it cannot reach.** A Hetzner Console API token is bound to its project.
The project (`odile-backups`) and the account are **dedicated to backups**, so
the token cannot reach HQ's Cloudflare account, Servury, or any other Hetzner
project or machine. It cannot read file contents — the API manages boxes,
sub-accounts and snapshots, not bytes — but it **can reset a sub-account's
password** and then log in with it, so it can reach the ciphertext. **It cannot
decrypt anything.** Two consequences follow, and both are wanted: the token is
"can delete, can roll back, cannot read plaintext", and it is the same class of
power the R2 bucket token had.

**The main account's password is not at HQ.** It stays in Savio's console. HQ
never needs it: the API token creates the sub-accounts, sets their passwords and
installs their keys. (Measured 2026-11-25, ODL-924: the file at
`/root/.odile/hetzner-account.env` held a `HETZNER_PASSWORD` line from the
drill's human card; that line was removed, and the 0600 file now carries
`HETZNER_LOGIN` only — 95 bytes before, 57 after.) **`protection.delete` is on
the box** — `t_12b3720a`'s first
write (§4.5), `true` since 07:48Z — so the token, or a tired operator with
`curl`, cannot delete the only copy; deleting the box is a two-step act in the
console.

**The sub-account password is a one-time provisioning value.** The API requires
one to create a sub-account; it is generated at provision, used once to install
the public key, and then reset to a new random value and discarded. HQ's real
credential is the API token, which can reset it again whenever a key has to be
re-installed. **Nothing at HQ holds a password that can open a door into a
tenant machine** — this credential opens one directory of one tenant's
ciphertext, outbound only.

**The key install, and its three sharp edges.** (1) **A sub-account has its own
`authorized_keys` only because its home directory is its own** — two accounts on
one home share the file, and the drill measured the read-only key authenticating
as read-write when they did (§4.1). (2) The key format depends on the port:
**RFC4716 for port 22, OpenSSH for port 23**. Provisioning installs both — the
port-23 `install-ssh-key` command does that in one step while "SSH Support" is
enabled — and the steady state is **port 22 only**, which cannot be disabled and
exposes no shell. (3) **`POST /storage_boxes/{id}/subaccounts` silently ignores
`access_settings`**: every create needs a follow-up
`…/actions/update_access_settings` and a readback, and the key must be installed
**while the home is still writable** — a sub-account already set
`readonly: true` refuses the install. So the order is: create → update the access
settings (ssh and external reachability on, still writable) → install both
formats → read back → set `readonly: true` → read back again. A key in the wrong
format fails as `Permission denied (publickey)`; `t_12b3720a` proves each step
with a real restic run and records the commands.

### 4.3 Concurrency, and the nightly window

**The published ceiling is 10 concurrent connections; the measured one is 25.**
The BX11 page lists 10, shared by every sub-account and the main account. The
drill measured the operative limit from HQ on 2026-11-24: **the 11th SFTP
session succeeds, 25 hold, and the 26th is refused** —
`Received disconnect … port 22:12: Maximum connections for host/user reached` —
and the refusal is **box-wide**: it hit a second sub-account while 25 were held
on the first. The design below sizes to the **smaller, published** number, so it
holds at either. Two facts make that a design constraint rather than a footnote:

1. **A restic run opens up to 5 SFTP connections by default**
   (`sftp.connections`, restic's own option, default 5). Two simultaneous runs
   at defaults sit on the published ceiling.
2. **Before this cut every tenant fired at 03:00**: measured 2026-11-13, `OnCalendar=*-*-* 03:00:00` and `RandomizedDelaySec=300`; ten tenants at defaults would have asked for 50 connections in the same five minutes.

**The decision.** The guest's unit carries **`-o sftp.connections=2`**, so one
nightly run asks for **two** connections: **five runs share the published 10,
twelve share the measured 25**.
The installer renders the timer from the slug instead of a constant:

```
window:   02:00-06:00 UTC            (240 minutes)
offset:   int(sha256(slug)[:2], 16) % 240
start:    02:00 UTC + offset         (02:00 ... 05:59)
```

The offset is stable across a rebuild (same slug, same minute) and needs no
state at HQ: the installer computes it, the timer carries it. **At a full box of
50 tenants the binding number is the run length `D`: average concurrent runs =
50 x D / 240.** At D = 10 minutes that is 2.1; at D = 20 minutes, 4.2; five runs
overlap at about **24 minutes** and twelve at about **58**. The measured first
run took **27.3 s** on the same host; the transatlantic upload term is the
unknown, and `t_12b3720a` measures it. **`RandomizedDelaySec` goes to 0** — the
fixed offset is the whole schedule and a random delay on top of it only blurs the
arithmetic.

**The failures this leaves, named.**

- **A run that is longer than the window assumes.** Five runs (the published
  ceiling) or twelve (the measured one) is the safe number, not a lock; the next
  connection is refused with the error above, restic exits non-zero, the run is
  `status: failed`, and the 36-hour freshness watchdog (ODL-216) catches two in
  a row. Nothing corrupts: restic's last good snapshot stays.
- **`Persistent=true` replays missed runs at boot.** After a box outage or a
  guest reboot every tenant that missed its window starts at once, offset
  included, and the ceiling can be exceeded. The consequence is the same bounded
  failure above: some runs fail, the next night retries, the watchdog reports a
  tenant that fails twice. Keeping `Persistent=true` is the right trade (a
  machine that was off at 02:13 still gets its snapshot); the stampede is the
  price and it is visible.
- **A restore is outside the window.** `odile-restore.service` stops the backup
  timer first (§7.2, step 5), so the one operation that legitimately needs more
  connections never competes with the nightly set.
- **The ceiling's refusal is measured, not guessed.** `t_12b3720a` holds 25
  parallel SFTP sessions on port 22, then records the 26th one's
  `Received disconnect … port 22:12: Maximum connections for host/user reached`
  — and the same refusal on the second sub-account while 25 are held, which is
  how the limit is known to be box-wide (§11).

### 4.4 Location: the bytes are in the EU, and that is a change

The machine is in **Montréal, Canada** (`docs/CLAIMS.md` §1 "Money and place",
the place row). The box is in
**Helsinki, Finland (`hel1`)** — `location: {name: hel1, city: Helsinki,
country: FI}`, `system: HEL1-BX192`, ordered on 24 November 2026. Germany
(`fsn1`) was the other location Hetzner offers and is **not** used; the location
is fixed at order. **Nothing about a restic repository depends on it**, and
moving it is `restic copy` to a second box (§10) — but the "where the bytes
are" answer changes, and the privacy page's destination cell must say so.

**The hand-off to Product Lead / Growth, in one sentence.** The cell that read
"an SFTP storage box at HQ" became, on 28 November 2026 (`t_66fcaa02`, after
ODL-938's drill):

> **"an SFTP storage box in the European Union (Finland), operated by Hetzner"**

and the place row's "Backups are off-site" landed in the same act, once
`t_12b3720a` had proved the box and the pair and ODL-938 had restored a real
tenant repository from it. That is the exact wording this card handed over;
this ADR edits no page and no `docs/CLAIMS.md` row.

**What it means for the trust boundary:** the ciphertext leaves Canada. A
tenant's data is protected by restic's encryption, not by jurisdiction, so the
move costs no security property — it costs the sentence "the bytes are in the
same country as the machine", which v1 (B2 Toronto) had and v3 does not. Stated
once, here, so no page has to discover it.

### 4.5 Durability: one box, RAID, snapshots on the same box

**This is the reason the 17 November cut rejected Hetzner, and Savio overrode it
on 24 November 2026.** The ADR does not pretend the objection was wrong; it
records what the risk is and what makes it bearable.

**The residual risk, in one paragraph.** The only surviving copy of a tenant's
home lives on **one box, in one Hetzner location, on one RAID set**. RAID
survives drive failures and its checksums correct bit errors, but **"the data is
not mirrored onto other servers"** — a rack, a datacentre, a filesystem or an
account-level failure takes the copy with it, and the 10 snapshots are **on the
same box**, so they protect against a bad prune, a wrong delete or a corrupted
file, not against losing the box. B2's erasure coding (17+3 across 20 pods) and
R2's multi-device storage both survived more than this. **What Savio bought with
that trade:** a provider that does not share an account, a country or a fate with
HQ, at a flat €3.20, with an API that automates provisioning and no per-bucket
credential to mint by hand.

**The mitigation, in four parts, none of which is "it will not happen":**

1. **Automatic snapshots at 04:30 UTC, 10 kept.** The plan is already set —
   measured `snapshot_plan: {hour: 4, minute: 30, max_snapshots: 10}` — and it
   covers the failure that actually happens in practice: an operator's bad
   `restic forget`, a tenant's wrong directory, a torn write. It does not cover
   the box dying; it covers us.
2. **`protection.delete` on the box.** Measured `false` at 06:30Z and **`true`
   at 07:48Z**, set by `t_12b3720a` before the first tenant byte. After that the
   API token cannot delete the box, and a human has to turn protection off
   first.
3. **The 30-day exit.** The promise does not change: after cancellation the
   repository is kept 30 days and then deleted (`docs/CLAIMS.md` §1 "Money and
   place", the 30-day row). During
   those 30 days the user has **the code** and can ask for a rebuild that
   restores from the copy; the read-only key and the URL are no longer in their
   hands, so a user-side copy needs Odile (v3.13, §5). That is the one thing the
   single-box mitigation gave up.
4. **No minimum contract term, cancellation immediately.** Leaving Hetzner costs
   one month, not a term. A provider failure is a migration, not a lock-in.

**What would make us revisit this — named now, so the decision has a trigger:**
the first paying tenant whose only copy is the box; the box passing ~25 tenants
(half its sub-account ceiling); any drill that loses a snapshot; or Hetzner
changing the RAID or snapshot terms. At that point the answer is a second BX11 in
the other location (€6.40/month total) and `restic copy` per tenant — the same
paragraph §10 already writes.

## 5. The trust boundary this creates

**The derivation, pinned (v3.12).** The repository's password is not a second
secret; it is a function of the one code:

```
P = base32(HMAC-SHA256(key = "odile-recovery-v1", msg = normalise(code)))
```

`normalise` is the first-visit page's own (`normalise_code`: uppercase, then
keep `A-Z2-9`), so a code pasted with dashes, spaces or lower case derives the
same key. The output is 52 characters of base32 over the 32-byte HMAC; the code
carries about 100 bits and the key carries exactly that much, which is the
strength of any 32-byte random password in this ADR.

**The pinned vector** — printed in `docs/evidence/one-recovery-code-rekey.md`
and pinned by `tests/test_recovery_key.py`, which reproduces it with the
standard library alone and (in the evidence) with OpenSSL:

```
code:  K7QM-3XPA-9RWD-2FHN-5TCB
P:     7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA
$ printf 'K7QM3XPA9RWD2FHN5TCB' | openssl dgst -sha256 -mac HMAC \
    -macopt key:odile-recovery-v1 -binary | base32 | tr -d '='
7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA
```

The label is a version, not a salt: changing `odile-recovery-v1` re-derives
every tenant's key and is a fleet rekey (§10), so it is frozen with the vector.

**Why HMAC and not the code itself.** Option B — use the normalised code as the
restic password — is simpler by one function and wrong by one property: the
machine must keep its repository key at `/etc/odile/repo-key` (0600, §5), and
root can read it. With B, root — or a support
grant that reads the file — would learn the **account-reset code** as well as
the backup key. HMAC is one-way: the machine learns `P`, not the code, and HQ's
scrypt hash of the code derives nothing. That is the whole reason for the extra
KDF. A slow KDF (scrypt/PBKDF2) buys nothing here — the code is already ~100
bits — and would run on every restic call; the derivation is a single HMAC.

**Why a rebuild keeps the same code.** The card's option is the one recorded:
a rebuild derives `P` from the typed code and does **not** mint a new code.
Minting one would re-key the repository at the moment the machine is least able
to prove anything, and it would add a second show-once window (the first visit
already has one). **Since v3.13 there is no file branch**: the page accepts only
a code, so a rebuild cannot mint a new one, and the code the user has keeps
working for the life of the tenant.

**Where the machine keeps `P`, and why not the state.** The machine must hold
the repository key for the nightly run, and after this cut it holds it in
**`/etc/odile/repo-key`** — 0600 root, one JSON object, written atomically by
`scripts/repo_key.py`. It is **not a recovery file**: it carries no tenant, no
repository URL, no host key, no certificate, no read-only key and no
instructions, and no page serves it. It has two fields of meaning:

```
{"version": 1, "current": "<the key restic opens today>",
 "pending": null, "written": "<when>"}
```

`current` is what `scripts/backup.py` and the restore unit read. `pending` is
the rekey's retry slot: the new key is written there before `restic key passwd`
runs, and promoted to `current` only after `snapshots` proves it (§7.2). A
backup run never reads `pending`. A crash between the two leaves a retry able to
try both candidates, one of which is live.

**Why a file of its own.** v3.12 proposed `repo_key`/`pending_repo_key` inside
`/etc/odile/first-visit.json` (§8.1 of that cut). That state has **two writers**
— the page under an `flock`, and `scripts/heartbeat.py recovery` after an HQ
acknowledgement, with its own read-modify-write and no such lock. A lost update
in that race would drop the only copy of `P`; the machine holds `hash(code)`, not
the code, so nothing could derive it again and the backup would be lost while the
sign-in reset still worked. §2 fact 5 states the failure; the dedicated file
removes it. The cost is one more path on the guest, and it is the smallest one
that can hold the key: no grammar, no user artifact, one writer class.

**The certificate pin's new home (decision A).** The file was the pin's home
because `/verify` is served over the same TLS channel the pin exists to check —
a DNS or certificate MITM would show its own certificate *and* its own
`/verify`. With the file gone the pin moves to **the account page at HQ**, fed
by a fact the machine reports over its **signed heartbeat**: `facts.tls =
{"host": <fqdn>, "sha256": "sha256:<hex>", "at": <unix>}`, computed from
**Caddy's local store** (never a self-connect — a self-connect through a
hijacked name would report the hijacker's certificate). The receiver validates
the fact and keeps the last one it accepted, keyed by slug; the account page
renders it with its time. A beat that does not carry the fact (the manual
`heartbeat.py collect` path) does not clear it; a renewed certificate updates it
at the next nightly beat. **The residual, stated:** the heartbeat key is
trust-on-first-use, so a party who knows the slug and beats before the machine
can register a key and forge the fact; the page's value is only as good as HQ's
key registry, and the operator can lie on it. The file's pin had the same
operator caveat and no third-party one. Binding the first beat's key to the
provision token is a named follow-up (§8.1), not part of this cut.

**What Hetzner holds:** ciphertext, each repository's size and object count, the
sub-account names and their directories (the slug is already public in the URL),
the times of access, the box's snapshot images, and the fact that a machine
writes nightly. **What it does not hold:** the password, the plaintext, file
names (restic encrypts them), or any way to produce a snapshot restic will
accept. It can delete or withhold; it cannot forge. **The box's main account** —
Savio's — has full access to every sub-account directory, so it can read every
tenant's ciphertext and nothing more.

**What HQ holds, and what it can do.** One **project-scoped Console API token**
(§4.2), and each tenant's **read-write private key** and **read-only private
key** in `/root/.odile/hetzner/odile-<slug>.env` (0600) and in the seed, because
the seed that provisions the guest has to carry them and a rebuild has to deliver
them again. **Since v3.13 the read-only key is in the seed only**: it no longer
renders a recovery file and no user artifact carries it, because the user-side
restore is dropped (§7.4). It adds no capability — it opens
the same ciphertext the read-write key already opens — and it is kept because the
pair is the provisioning unit; retiring the `-ro` account is a separate card
(§8.1). That means HQ **can read a
tenant's ciphertext, delete the repository and write garbage into it** — and
cannot read one byte of plaintext, because the password is derived from a code
HQ holds only as a scrypt hash and is not in the seed. **The one exception is
the code seen at `/forgot`:** the account reset posts the plaintext code to HQ
(`app.py`'s `/forgot` handler), so an operator who keeps it can derive `P` and
decrypt. That is the D-2 residual one step wider, it is stated here and in §9,
and it is why the retention row's "not read it" is re-cut with a caveat rather
than repeated bare. It could already delete any tenant's machine through the
Servury API, so this does not widen the availability power; it does add "can
overwrite", which is worth stating: an operator who wanted to destroy a backup
could, and an operator who wanted to read one could not — **from storage**.
**No HQ credential can reach `hermes-hq-backup`** — a different provider, a
different account, a different console.

**The rules this amends, named.** `AGENTS.md`'s `## Rules` say: *"Never store a
tenant passphrase, private key or Webapp password at HQ. Only the public key and
a hashed setup token."* **Under v3 the letter is amended, not satisfied: HQ holds
a backup private key.** It is not a key *to* the machine (no door in) — it
opens one directory of the tenant's own ciphertext, and it has to be in the
seed because the guest cannot register it before it boots. **`docs/MVP-V0.1.md`
§6.1 invariant 5 is the stronger sentence and is amended again by this cut:**
as corrected on 20 November 2026 (`t_2522fa72`) it names "the bucket-scoped
read-write token" as the thing that reaches HQ; under v3 the thing is **the
tenant's read-write SFTP private key**. What stays true is the invariant's
*purpose*: **the derived key never reaches HQ and nothing HQ stores derives
it, so HQ cannot read a backup except from a code it sees at `/forgot`.** The
MVP sentence is outside this card's `touches`; §8 names the card that re-cuts
it.

**What the guest holds.** `/etc/odile/backup-ssh/id_ed25519` (0600) and its
`known_hosts`, `/etc/odile/backup-repo.txt`, **`/etc/odile/repo-key`** (0600
root) and the cap in the unit's environment. The key file holds the
**derived** key `P` — or, before the first visit, the install-time random key it
replaces. The first-visit state holds the code's scrypt hash, **never the code**.
The legacy `/etc/odile/recovery.txt` survives only on a machine that has not had
a code-bearing moment since v3.13; the first one rekeys and deletes it (§8.1).
The SFTP key is **to the tenant's
own directory, outbound only** — it opens no door *into* the machine and no other
tenant's directory, and the machine is already root over itself. It is the same
class of thing as the SFTP key the v5 drill generated on the guest, except that
HQ generates it so the box can be ready before the guest boots. Under
`docs/AGENT-ORG.md` §3 this is "a standing credential on a tenant" and needs
Savio's yes; it is granted on the argument that it is a way *out* to the
tenant's own ciphertext, not a way *in*. The derived key does not change that
class: it is still a way out, and it is one-way derived from the code, so the
machine does not hold the reset code.

**What the user holds.** One secret — the **recovery code** — and no second
document. The code resets the sign-in at the account page and on the machine,
and (since v3.12) derives the repository key. **Since v3.13 there is no recovery
file, no download, no paste**: the first visit shows the code once, the machine
records only `hash(code)` and `P`, and the certificate pin the file used to
carry lives on the account page (§5, decision A). The card's sentence — "give up
file and design recovery solely around one code per user account" — is the whole
of what the user keeps.

**What the file was, and what is read of it now.** Before this cut the file was
`render_recovery`'s text: the tenant, the instance, the derived key, the
repository URL, the box's host key, the read-only key and the certificate. It is
**written by nothing after this cut**. Its three renderers retire with the
artifact — `render_recovery` (`installer/odile_install.py`), `compose_recovery`
(`installer/first_visit.py`) and `render` (`deploy/image/recovery-seed.py`) —
and so do the page's download routes and the installer's copy-confirmation gate
(§8.1's retirement census). What stays is the **reader**: `parse_recovery`
(installer), `parse_paste` (the page, until its code-only re-cut) and
`read_recovery_password` (`scripts/backup.py`) still parse a file written before
the cut, because a legacy machine's one-time migration reads its old key from
that file (`choose()` in `scripts/repo_key.py` states the precedence). A file
that is pasted after the cut is refused by the page's code grammar, not by the
parser.

**The user-side restic route is dropped (decision B).** The file carried the
repository URL, the host key, the read-only private key and the `--no-lock`
commands, so a user — or their lawyer, or their next provider — could pull the
repository on any laptop with restic and ssh. **v3.13 drops that route.** The
read-only key stays in the seed; the repository URL and host key stay in the
seed (non-secret, and shown on the account page); and **the agent on a rebuilt
machine is the restore path**. The reasons, in order: no public sentence
promises the user a download (§9); once the file goes, the read-only key has no
holder left; and a user-side restic route needs four things kept (URL, host key,
key, code), which is the second thing to keep this card exists to remove.
Rejected: (A) deriving the read-only key from the code — its public half must be
installed on a `readonly: true` account at the first visit, which is an API flip
with a writable window and a new guest→HQ→Hetzner path; (C) HQ serving the key
after code verification — the account page becomes a credential dispenser and
still needs HQ alive. **What this costs is stated, not hidden:** §1 invariant 4
weakens to "through a machine Odile rebuilt", and §7.4's "HQ is gone" row loses
its user-side half.

**The read-only sub-account** stays provisioned — the pair is the provisioning
unit (§4.1), and its measured property still holds (a nested `-ro` home cannot
write, delete or lock; §4.1's drill). Nothing uses its key now except HQ's copy
in the seed. Retiring the `-ro` account would halve the sub-account count and
double the 50-tenant box ceiling; that is a provisioning card of its own
(§8.1), not this cut.

**The key file and the legacy file in one sentence each.** The machine's key is
`/etc/odile/repo-key` (§5); the legacy `/etc/odile/recovery.txt` is a
migration-only reader's input and is deleted by the first code-bearing moment
after this cut. `scripts/backup.py` reads the key file first and the legacy file
only when the key file has no key; the restore unit does the same.

**A grant gains nothing new, which is why no access claim moves.** A support
grant could already read the machine's backup key (`docs/CLAIMS.md` §1
"Access", the grant row) and the read-write SFTP key beside it, so a grantee
could already copy the repository's bytes and its password. Since v3.13 the key
is in `/etc/odile/repo-key`, and a grant reads it exactly as it read the file;
the legacy file, where it survives, is the same read. **The key file holds `P`,
not the code**, so a grantee
who copies it gets the backup key and still not the account-reset code — the
derivation is one-way. A user who wants a grantee's copy to stop opening the
repository **replaces the recovery code**, which mints `C'`, derives `P'` and
rekeys the repository (§7's replace row); the grantee's copied `P` is dead. The
older rotation, `restic key add` / prove / `restic key remove`,
`docs/runbooks/backup.md` §7, still works on a machine that has not adopted the
code-driven rekey, and the read-only key — now held only at HQ — is rotated by
deleting the `-ro` sub-account and creating a new one on the same directory
(§4.2).

## 6. What "whole machine" means

The backup does not contain a machine. **A machine is the signed image plus one
home**, and the backup contains the home.

| In the repository (the home, `--home` from the layout) | Rebuilt, not restored |
|---|---|
| `.hermes/state.db` (the session store), `.hermes/memories/`, `.hermes/sessions/`, `.hermes/skills/`, `.hermes/config.yaml`, `.hermes/.env` (the sign-in hash), `cron/jobs.json`, `plugins/`, `skins/`, `platforms/`, `state/` | the OS, the kernel, the initramfs and the command line — the **signed, measured image** |
| the user's files, `workspace/`, `documents/`, `AGENTS.md`, `SOUL.md` | `.hermes/hermes-agent`, `.hermes/tools`, `.hermes/installs`, the caches (the pinned installer and `odile-update`) |
| | `/etc/odile/key.env` (the NEAR key) and the backup key — **re-issued in the seed** at provision |
| | `/etc/odile/repo-key` — **the code, derived on the machine** (§5); a rebuild's page writes it before the restore |
| | the TLS certificate (ACME, on first request) and `/var/lib/odile/backup.json` (the first post-rebuild run) |

Two consequences a reviewer should check. **First, a restore is only as good as
its `--home`** — §2 fact 3: a restore under the wrong path writes an empty tree
and exits 0 (both units name `/home/tenant` today; the failure is a rebuild that
overrides it), so the drill asserts content, not an exit code: `state.db` opens
and holds the sessions the user had, `cron/jobs.json` is present, and the `.env`
hash the restore put back equals the one the backup carried (checked before the
first-visit service re-writes it from the seed). **Second, the sign-in hash is in
the home, and the restore writes it back against the user's interest.** The page
verifies against `.hermes/.env` (`installer/first_visit.py`'s `--env-file`), and
that file is in the repository, so a restore puts the verifier **as of the backup
night** over the one the seed wrote at first boot. Under B-once (ODL-925) the seed
carries the account's current verifier (`sign_in_hash`), so the order is: restore
first, then **write the seed's verifier back**, then offer the sign-in (§7.3).
Reversed — or with the re-write omitted — a user who changed their password after
the backup night finds the **retired** password accepted and the current one
refused, silently. (The pre-B-once cut of this paragraph had the opposite fear,
"the restore replaces the password the user just chose", because the page used to
*set* one.) `/etc/odile` is not restored — the A3 rule — so the recovery-code
hash and the machine's own state survive either way.

## 7. The restore path, step by step

This is the answer to the card's third question. **The rebuild keeps the
tenant's slug** — the same URL, the same recovery code: the code is per account,
so it survives a rebuild, and the machine derives `P` from it and writes
`/etc/odile/repo-key` (0600; §5, §7.2). ADR-007 landed the
`destroyed → reopened` edge (`t_ce52bb8d`, merged at `4dc34ca`), so
`odilectl provision` on a destroyed row records the new machine and the URL does
not move.

### 7.1 What has to be true before the machine dies

- The nightly run has succeeded: the heartbeat's `last_backup_at` is under **36
  hours** old (the freshness watchdog, ODL-216 — `odilectl/health.py`,
  `BACKUP_ALERT_SECONDS = 36 * 60 * 60`) and `backup.json` says `ok`. For an
  **unplanned** rebuild this is the floor: the machine died, and the last night is
  the best copy there is.
- **For a planned, windowed rebuild the gate is the T-0, not last night**
  (ADR-005 §5.3): the quiesced run's status record says `ok`, its `snapshot` is
  non-empty, and its `last_success_at` is at or after the window start. HQ refuses
  to write the disk before that snapshot is on the record (ADR-005 §5.4), so the
  loss window is the minutes between the two.
- The user still has **the recovery code**, off the machine. Nothing else is
  needed from them — not a key, not a passphrase, not a file, not a shell. Since
  v3.13 the code is the only thing the user holds: it opens the restore, and
  there is no rescue copy to keep (a lost code loses the backup, §7.4).

### 7.2 Who does what, in order

| # | Who | What | Duration |
|---|---|---|---|
| 0 | the user / HQ | The URL fails or the heartbeat stops. The alpha path is an email to `help@odile.fyi`; the 36-hour check catches a silence nobody reported | detection, not a step |
| 1 | HQ | `odilectl provision <slug> --apply`: one machine in the same tenant row, the same slug, the published image, **no `--backup-password-file`**; the API token already holds the pair, and the seed carries the read-write key and the repository URL | the panel's order — **unmeasured for a rebuild**; the bench's build-to-first-visit term is 14m24s and the first boot's measured installer is 296–353 s |
| 2 | the machine | the signed image boots and the installer runs zero-touch; the seed carries the repository URL, the read-write key, the pinned host key and the tenant row's **previous instance id** (`previous_instance`, new in ADR-005 rev 7 — the rebuild marker the first visit reads), so the page knows this is a rebuild from the row and not from an operator flag somebody forgot — and, for a windowed rebuild, the **T-0 snapshot id** (`backup_snapshot`, ADR-005 §5.4). A seed cut before that key existed names none, and `latest` on a rebuilt machine *is* the T-0: nothing newer exists until the restore's own run | included above |
| 3 | the user | opens `https://<slug>.odile.fyi/first-visit` from the "your machine is back" email and **types the recovery code** into one field. There is no file field and no paste since v3.13; the page's grammar (`looks_like_code`: the text normalises to 20 characters of `A-HJ-NP-Z2-9`) is the whole interface. No token in the URL: the page has answered `410` to `?t=` since ODL-925 (`docs/runbooks/incidents.md`), because the sign-in is the password, not a link | under a minute |
| 4 | the machine | the first-visit service **derives `P` from the code** (`derive_repo_password`, the one derivation §5 pins), and **proves it with `restic snapshots` before anything is written** — a wrong code exits 12 and the page says "that code does not open your backup", the home untouched, the code retryable. It then **writes `/etc/odile/repo-key`** (0600 root, `current: P`, §5), records the code's scrypt hash in the first-visit state (so `/first-visit/reset` accepts the same code after the rebuild) and acknowledges the push, starts `odile-restore.service`, and the page polls a text status endpoint with a meta refresh (no JavaScript). **A code does not rekey a v3.13 machine**: the repository already has `P`, and the code is kept for the life of the tenant. **On a legacy machine the same step is the migration**: the repository is keyed by the install password; the page rekeys it to `P` (old key from the legacy file), proves, writes the key file and deletes the legacy file. There is no file-paste branch and no new-code mint on a rebuild | — |
| 5 | the machine | `odile-restore.service`: stop the backup timer and the agent unit, `backup.py restore <backup_snapshot> --target / --include <home>` — the password is the `P` in the key file step 4 wrote — start the agent unit, run one `backup.py run` so a fresh snapshot exists immediately, re-enable the timer, write the status. The timer is stopped first so a 02:00–06:00 run cannot snapshot a half-restored home; the restore's own run is the newest snapshot either way, and its `ExecStartPost` heartbeat is what tells HQ the restore finished (ADR-005 §5.3) | repo ÷ throughput; the measured repository is **1.017 GB** |
| 6 | the machine, then the user | the service re-writes the seed's `sign_in_hash` over the restored `.env` (§6) and the page says "Restored snapshot `<id>` of 2026-11-17T03:00Z — 156,311 files, 3.14 GB"; the user **signs in with the password they chose at registration** — the first visit is a login, not a setup (ODL-925) | under a minute |
| 7 | the user | checks one thing they care about — a file, the last brief, the agent's memory of yesterday — and the page's own report names the snapshot and its time | a minute |
| 8 | HQ | records the rebuild on the row: snapshot id, restore time, size; the next nightly run lands under the same `--host <slug>`, so the retention group stays one | — |

**The three moments a key is derived, and the one moment it is replaced.** The
rebuild above is the read path. The write paths are three, and they share one
primitive:

| Moment | Code in hand | Repository action | What is written |
|---|---|---|---|
| **First visit** (`/first-visit`, first POST) | the machine mints `C` in the same request | **rekey**: install-time random password → `P`; prove with `snapshots`; `key list` is one key; no nightly run mid-rekey (below) | `hash(C)` in the state, `P` in `/etc/odile/repo-key` (promoted after the proof), the legacy file deleted if it existed, then `C` is shown once — **no file, no download** |
| **Replace** (signed-in action) | the machine mints `C'` and shows it once | **rekey**: `P` → `P'`; prove; one key; no nightly run mid-rekey (below) | `hash(C')` in the state, the key file's `pending` written before the rekey and promoted after it, the push requested |
| **Reset** (`/first-visit/reset`, forgot sign-in) | the owner types `C`; a verifying code is proved | **none on a v3.13 machine**; on a legacy machine (still keyed by the install password) this is the **migration** rekey: the legacy file's password → `P`, idempotent, no nightly run mid-rekey (below); **best-effort** — the sign-in write never waits on it, and a failure leaves the legacy key and the file route and is retried at the next reset, replace or rebuild | a new sign-in; the key file written with `P` and the legacy file deleted when the migration ran |

**The rekey primitive, and its failure model.** It is `restic key passwd
--new-password-file` with the current password as the old key — restic creates
the new key, **validates it, and only then removes the old key id**, so a crash
inside the command leaves the repository openable by the old key or the new one,
never by neither. The order around it is what makes a retry safe: the machine
**writes the new `P` to the key file's `pending` before it calls restic** (the
key file never holds `C`); if the process dies after the command and before the
promote, the retry derives the same `P` from the same code and tries `key passwd`
with **the key file's `current` first and its `pending` second** — one of them
is the live key, and the second attempt converges. `pending` is promoted only
after `snapshots` proves, and the state's `hash(C)` commits only after the
promote, so the order is **pending → prove → promote → commit → show**. A retry
never doubles a rekey
because `key passwd` is attempted with a candidate old key: a wrong candidate
exits 12 and costs nothing. The one residue is a `key passwd` interrupted after
it created its new key id but before it removed the old: two live keys, cleaned
by the next run's `key list` check (§8's test), and both are machine-known —
never a code.

**The nightly run must not authenticate with a key the rekey retired.** The
rekey and `backup.py run` share the key file, and a run
that reads `current` between the `key passwd` and the promote would authenticate
with the dead key and report `status: failed` — a false alarm, not data loss, but
one the watchdog would page on. The builder closes it one of two ways and the
test pins whichever it picks: the rekey takes a `flock` that `backup.py run`
also takes, or `run` re-reads the key file and retries **once** on restic
exit 12 before writing `failed`. The second is the smaller change and the one
the drill's `rc=12` transcript supports; the first is the stronger guarantee.
The same applies to the restore unit, which already stops the timer.

**The transfer term, with its assumption stated.** The measured 38m03s restored a
3.630 MiB home from a repository on the same host, so it says nothing about a
3 GB home from a third provider. The repository is **1.017 GB**. The R2 transfer
measured on 19 November 2026 (13.6 MB/s single stream from Cloudflare) is
**history, not a Hetzner number**: the box is in the EU and the machine is in
Montréal, so the term is a transatlantic one. At 5 MB/s a 1.017 GB repository is
**3.5 minutes**; at 20 MB/s it is **55 seconds**; restic runs its transfers in
parallel across those two connections (§4.3). **The drill's first real numbers
on the box** — `restic init` 12.0 s, `backup` 8.7 s, `restore` 8.6 s for a
4-file / 1.023 MiB repository, with `sha256sum -c` and `diff -r` clean — bound
the **fixed cost** of an operation over the transatlantic link (connection
setup, host-key check, repository open) at roughly ten seconds; they say nothing
about throughput, because the repository is a thousandth of a tenant's. The
end-to-end estimate is
therefore **15–25 minutes**, comfortably inside the published hour — but **the
number that replaces 38m03s has to come from the drill in §8**, not from this
paragraph, and if it does not hold, `docs/CLAIMS.md` §1 "Reliability", the
"under an hour" row, is re-cut rather than stretched.

### 7.3 The user's four actions, in one paragraph

Open the link in the "your machine is back" email; **type the recovery code**;
wait for the page to say which snapshot came back; **sign in with the
password you chose at registration** and look at one thing that matters. No
terminal, no command, no SSH key, no file, no chat message containing a secret —
and no new password to invent, because the machine's gate is the account's verifier
(B-once, ODL-925), which the restore re-writes after the home comes back.

### 7.4 The branches, and the failures this shape has to answer

| Branch or failure | What happens |
|---|---|
| **Wrong code** | restic exits 12 (`wrong password or no key found`); the page says "that code does not open your backup", the home is untouched, the code can be retried. A code is checked by the page's own grammar before restic (20 characters of `A-HJ-NP-Z2-9` after normalisation), and a truncated entry fails at the page, so a bad code never reaches a restic call. **A file pasted into the code field is refused by the same grammar** — there is no file branch since v3.13 |
| **The restored `.env` is older than the account** | the sign-in accepts the **password the user retired** and refuses the current one — silently, and after a restore that otherwise succeeded. The control: the first-visit service writes the seed's `sign_in_hash` over the restored `.env` **after** the restore and **before** the page offers the sign-in (§6, §7.2 step 6; the same `write_env_hash` the installer uses); the drill asserts the `.env` hash equals the **seed's**, not the backup's, before the sign-in step |
| **The read-only key is used to restore** | **v3.13 retires this row's user path.** The key stays at HQ; nothing the user does needs it. The measured property it relied on — a read-only sub-account cannot write, delete or lock, and restic needs `--no-lock` against it — stays true of the pair and is still measured in §4.1 |
| **The user lost the code** | **v3.13: the sign-in and the backup are both lost.** The code is the only secret; there is no rescue copy, because the file that carried one is gone. The user starts a new account and the old backup is unreadable — `docs/CLAIMS.md` §1 *Access* already says "if you lose your recovery code there is no other way back", and v3.13 makes it true of the data too. The page says it in one sentence before the first visit shows the code. The old repository stays 30 days and is then deleted by the exit (ODL-935) |
| **A recovery file kept from before the cut** | the page accepts only a code, so a file pasted into the code field is refused by the grammar. The file's `Backup password:` line is also the **old** `P` after any replace, so it would exit 12 even if it parsed. Keeping it is harmless; it opens nothing the code does not. On a machine that has not migrated, the **machine** still reads the file as the old key for the migration rekey (§7.2 step 4), never the user |
| **The user lost the code but has the file** | **this rescue dies with v3.13.** The file no longer opens anything on a v3.13 page: the page has no file branch, and a file carries the key but not the code, so the machine could not record `hash(C)`. A legacy machine still on the v3.12 page can do it once (file paste → restore → new code) until that page is re-cut; after the cut, the file is a dead letter. The code is the one secret, and this is the second thing the card gives up |
| **A tenant whose repository is still keyed by the install password (before v3.12)** | a code-only paste exits 12 and the page says "that code does not open this backup". The migration rekey rides the **reset page** (the owner types the code, the machine derives `P` and rekeys from the legacy file's password), a **replace**, or a **rebuild** — and all three need the legacy file to be on the machine, because it holds the old key. No HQ task can do it: HQ never holds the code. A legacy tenant whose file is gone and whose code is held cannot migrate; its repository is unreadable. §8's migration row names the bench tenant, whose repository is empty, so its "migration" is its first `init` with `P` |
| **The first visit dies between the rekey and the code being shown** | the repository is keyed by `P(C)` and nobody has seen `C`: on the next visit the state already has `recovery_hash`, the page offers the login, and the backup is unreadable. **The v3.12 order commits before the show, so the response window is the hole.** The builder closes it with a `recovery_pending` flag (or by writing the state only after the response): the next sign-in re-shows the pending code instead of treating it as issued, and clears the flag when the page that shows it is written. The test injects a crash after the promote and before the response and asserts the same code is shown on retry — never a second code, because a second mint would rekey again |
| **The restore is interrupted** | `odile-restore.service` is a oneshot and the page re-offers the step; restic restore overwrites into the same target, so a second run converges. The backup timer stays stopped until a run completes, and if the user never comes back the 36-hour freshness watchdog is the signal. Nothing else in the machine depends on it, so the user is never blocked |
| **The process is killed mid-write** | `state.db` is overwritten under a live gateway — the torn-database failure `docs/RESTORE.md` §2 already refuses. The unit stops the agent first and starts it after; the drill asserts the session list is readable afterwards |
| **The nightly timer fires before the user types the code** | **The condition moves to the key file.** A v3.13 machine's backup **service** carries `ConditionPathExists=/etc/odile/repo-key`, and on a rebuild the installer **does not create that file** (`ensure_key` skips when the seed names the previous instance and the key file is absent, the rule `ensure_recovery` had). So a rebuilt-but-not-yet-restored machine's timer fires, the condition fails, the service is skipped silently, and no false "backup failed" reaches the watchdog. The code paste writes the key file, and `odile-restore.service` runs one snapshot before the next window. A **fresh** tenant gets the key file at install (the install-time random key), so its first backup is not suppressed. Until the builder flips the condition, the old one still names the legacy file, and `backup.py`'s precedence (key file, then legacy) keeps both orders correct |
| **The certificate is renewed** | Caddy issues a new leaf; the account page keeps showing the old fingerprint until the next accepted beat carries the new one — the nightly `backup.py heartbeat` recomputes it from the store's newest file, so the age in the page's sentence is the honest bound. A user comparing during the window sees a mismatch and can check the age. The page never claims "current"; it says when the machine reported it (§5) |
| **A manual beat lands without the certificate fact** | `scripts/heartbeat.py collect` is the other producer and does not carry `facts.tls` in this cut. The receiver stores the fact **when present** and never clears it on a beat that omits it, so the account page keeps the last reported value and its age instead of going blank. The builder's test builds both producers' bodies and asserts the reader keeps the last fact across the omit |
| **HQ is gone** | **v3.13: the user cannot open the backup alone.** The repository, the code and the published image are not enough without the seed's transport fields (the repository URL, the host key and the read-write key) — and the read-only key that used to let the user reach it is no longer in their hands. What survives is a rebuild *by Odile*: HQ's `odilectl`, the seed and the image. The destination is still off-site, so the *bytes* survive HQ; the *access* does not. This is the largest thing the card gives up, and §1 invariant 4 says it |
| **The box's host key changes** | `StrictHostKeyChecking=yes` with the pinned `known_hosts` fails the run with a host-key error — the safe direction, and every tenant fails at once because they share one box. The fix is one re-seed: the page or an installer re-run rewrites `known_hosts` from the box, and the runbook records `ssh-keyscan`'s output before and after. `t_12b3720a` records the box's fingerprint so the first change is detectable |
| **The sub-account is deleted, or the box is full** | restic fails with an authentication or quota error; the run is `status: failed` and the watchdog reports it. The provisioning path refuses the 51st pair (§4.1), so "full" is caught before a tenant exists rather than at 03:00 |
| **A password or code typed into the chat instead of the page** | it travels to NEAR AI's TEE in the prompt **and** lands in `state.db`, which is inside the backup it opens. **A code is worse than the old password**: it opens the backup, so the transcript that holds it is encrypted under a key the code derives — the file that contains the code also opens it. The restore step is a page POST for exactly this reason, and the help text says so |
| **The destination is down, or the repository is over the 2 GB cap** | the restore waits and retries; the machine is usable without it. A failed upload is a `status: failed` heartbeat, and a repository over the 2 GB cap is `status: over_cap` — the check shipped with ODL-933 (§8); the freshness watchdog reports either. The cap never silently deletes: the last good snapshot stays until an operator prunes |

## 8. What this changes in the code — cards, not prose

The ADR decides; the board builds. **The shipped program already speaks SFTP**
— `scripts/backup.py` parses `sftp:user@host:port/path`, builds an
`ssh -i <key> -s sftp` command with `BatchMode`, `IdentitiesOnly` and a pinned
`known_hosts`, and the installer places it — so this cut **adds no restic
backend**. The `s3:` branch the R2 cards planned was never shipped; it is
cancelled, not adapted. What was new at v3 was the credential, the schedule, the
recovery file and the provisioning; and since v3.12 the **derivation** that
turns the code into the credential — one module, `scripts/recovery_key.py`,
pinned by `tests/test_recovery_key.py` and reproduced by OpenSSL in
`docs/evidence/one-recovery-code-rekey.md`. **v3.13 adds two primitives and
removes one artifact:** `scripts/repo_key.py` (the machine's key file and the
legacy-file precedence, pinned by `tests/test_repo_key.py`) and the heartbeat's
certificate fact (§5); the recovery file retires.

| Card | What it must do | Depends on |
|---|---|---|
| **The box and the first pair — `t_12b3720a`** (done; supersedes the R2-era **destination half** of the old drill — the demo/bench bucket and token setup — not **ODL-938**, whose drill is its own row below) | The box is ordered and active (id 709870, `hel1`, snapshots 04:30 UTC × 10, `protection.delete` set at 07:48Z); create `odile-odl-bench-rw`/`-ro` on **nested homes** (§4.1), **`update_access_settings` after each create**, install both public keys before `readonly: true`, run a real `init`/`backup`/`snapshots`/`restore` with the read-write key, read the same repository with the read-only key (`--no-lock`), **measure the connection ceiling** (25 held, the 26th refused, box-wide), record the box fingerprint, and write `docs/evidence/hetzner-bx11/` with the commands and raw output (token redacted) | `t_a548cb0a` is **satisfied**: the token exists at `/root/.odile/hetzner-api-token` (0600) and answers the API |
| **Provisioning — the re-cut of ODL-924 (`t_83d6fd7d`)** | For each tenant: create the pair — `-rw` at `tenants/<slug>`, `-ro` at a **subdirectory of it that holds the repository** (never the same home: shared homes share `authorized_keys`, §4.1) — **call `update_access_settings` after every create** (the `POST` ignores `access_settings`), install each public half **while the home is still writable**, read both accounts back, and only then set `readonly: true`; generate both keypairs, reset and discard the sub-account passwords, write `/root/.odile/hetzner/odile-<slug>.env` (0600) and the row's `detail` (`backup_box_id`, `backup_subaccount_id`, `backup_readonly_subaccount_id`; the env file is the store of record and the reopen path re-records `detail` from it), put the repository URL, the read-write key, the host-key line and the read-only key in the seed **with the previous instance id**, and **refuse the 51st pair**. **`--backup-password-file` is not retired here**: the flag and `/var/lib/odile/seed-rebuilds.json` stay working exactly as today, with **ODL-937 (§8) named as the retirement trigger** — a machine rebuilt between this card and ODL-937's paste page still needs them | the evidence from `t_12b3720a` |
| **`backup.py` + installer — ODL-933 (`t_fda54dd4`), landed; re-cut by v3.13** | Shipped by ODL-933: **`-o sftp.connections=2`** on every SFTP call (and `-p 22` in `sftp.command`, since the colon form has no port field); the timer rendered from the slug (§4.3's offset, `RandomizedDelaySec=0`, `Persistent=true`); the **installer writes** `/etc/odile/backup-repo.txt`, `/etc/odile/backup-ssh/id_ed25519` (0600) and `known_hosts` from the seed, and no `backup-s3.env`; `BACKUP_TENANT_CAP_BYTES=2000000000` with the start-of-run read, the after-prune `restic stats --mode raw-data` and the `status: over_cap` write; `ConditionPathExists=/etc/odile/recovery.txt` on the backup **service**; and no recovery file on a rebuild (`ensure_recovery` skips only while the file is absent and the seed carries the previous instance id). **v3.13 re-cuts exactly two of those:** the condition and the `--recovery` argument move to `/etc/odile/repo-key`, and `ensure_recovery` becomes `ensure_repo_key` (§8.1). No `s3:` branch. `BACKUP_SHA256`, the embedded copy and the release pair are re-cut with the modules | the seed fields |
| **The usage readback — the re-cut of ODL-934 (`t_a316c2fe`)** | `odilectl backup-usage`: read `stats.size_data` and `stats.size_snapshots` from `GET /storage_boxes` with the existing API token, sum each tenant's last `restic stats` from its heartbeat, write `/var/lib/odile/backup/usage.json`, and feed the watchdog at **800 GB warn / 950 GB critical** (1 TB box, 2 GB cap, 50 tenants = 100 GB at the cap). No new credential: the API token is already there | provisioning |
| **First visit — ODL-937 (`t_c31fb2aa`) stands, with the v3.13 deltas** | the rebuild step: detect the previous instance id in the seed, ask for **the recovery code only** before the sign-in step, **derive `P` and prove it with `restic snapshots` before writing anything**, write `/etc/odile/repo-key` (0600, `current: P`), record `hash(C)` in the state and acknowledge the push, run `odile-restore.service`, **restore the seed's `backup_snapshot` (not `latest`; the card's DoD still says `latest` and is re-cut by this one)**, show the snapshot and its time (no JavaScript), and **re-write the seed's `sign_in_hash` after the restore, before the sign-in page** (§6, §7.2 step 6). **No file field, no file paste, no download anywhere on the page**; the first visit's done page shows the code and nothing else (§8.1). Its §8 row's bucket wording is re-cut to the repository URL | `backup.py`'s `restore` (already supports `--target /` and `--include`), `scripts/recovery_key.py`, `scripts/repo_key.py` |
| **The BX11 restore drill — ODL-938 (`t_7010af06`)** | destroy → rebuild → paste → restore against a **real tenant repository on the box** — the demo `odl-7971a8` after ODL-924 mints its pair and ODL-933 writes it, not `t_12b3720a`'s bench fixture — with `state.db` and `cron/jobs.json` asserted, both clocks stated, and the slug-hash offset and the 25-session ceiling recorded (`docs/evidence/a3-bx11-drill.md`); its number replaces 38m03s and decides whether "under an hour" stays (§7.2, §9). It gates `t_66fcaa02` ("Backups are off-site") and `t_8eb17a54` (delete the port-2222 stand-in) | ODL-924, ODL-933, ODL-937 |
| **Recovery file — retired by v3.13** | The artifact goes: no writer, no download, no paste. What the builder removes is named in §8.1's retirement census (`render_recovery`, `compose_recovery`, `deploy/image/recovery-seed.py`'s `render`, the page's download routes and `file_done`/`recover_form`, the installer's `confirm_recovery` gate, the image's `ExecStartPre`, the units' `--recovery-file`). What stays is the reader (`parse_recovery`, `parse_paste` until its re-cut, `read_recovery_password`) for the migration only | provisioning |
| **The one-code mechanism — the builder card the Product Lead names** | The code, once: `scripts/recovery_key.py` is the one derivation and `scripts/repo_key.py` is the one key store, both installed beside `first_visit.py` and `backup.py` on both build paths — the installer embeds and pins them like the other embedded programs, and on an image tenant `install-stack.sh`'s seed block installs them in the same step as the page from the copies `sealed-image.sh` bakes (§8.1); `--self-test` and the signature re-cut with them. `first_visit.py` calls the derivation at the first visit, at a replace, at a reset and at a rebuild (§7.2's three moments), writes `P` through `repo_key` and never the code, and follows the pending → prove → promote → commit → show order (§7.2); **it keeps no download route and renders no file block**; `backup.py` gains `rekey` (code from `--code-file` or stdin, never argv) and reads `--key-file` before `--recovery` (`repo_key.choose`); the backup and restore units' condition moves to the key file. **Tests** below. **Release:** `installer/embed_first_visit.py` refreshes the embedded `installer/first_visit.py`, `web/first-visit.html` and `scripts/heartbeat.py` with `FIRST_VISIT_SHA256`, `FIRST_VISIT_PAGE_SHA256` and `HEARTBEAT_SHA256`, and `installer/embed_backup.py` refreshes `scripts/backup.py` with `BACKUP_SHA256`; `tools/recut_release.py` then re-signs the installer and the release pair; the product copy is the Product Lead's card | this ADR's §5 vector, `tests/test_recovery_key.py` and `tests/test_repo_key.py` |
| **The certificate fact — the builder card's second half** | `scripts/tls_cert.py` (moved from `first_visit.py`: `leaf_der` slices the first PEM block, `certificate_sha256` reads Caddy's store with the newest-file rule; shared by the two heartbeat producers rather than copied), `backup.py heartbeat` and `heartbeat.py collect` emit `facts.tls={host,sha256,at}`, `odilectl/health.py` validates it and upserts a `heartbeat_tls` row keyed by slug (a beat that omits it does not clear it), and `app.py`'s account page renders the value and its age. `web/account.html` is shared with the change page, so the new slot must be filled by **both** renderers or the change page 500s. The first-beat key binding is a named follow-up (a provision-token check in the receiver) | `scripts/heartbeat.py`, `odilectl/health.py` |
| **Migration — existing tenants** | No HQ task can derive `P` (HQ never holds the code), so the rekey rides the next machine-side moment that holds the code: the **reset page** (the owner types the code; the machine rekeys the legacy file's password → `P`, idempotent, writes the key file and deletes the file), a **replace** (mints `C'` and rekeys `P`→`P'`), or a **rebuild** (derives `P`, rekeys from the legacy file, writes the key file, deletes the file). A code-only rebuild on a legacy repository exits 12 unless the legacy file is on the machine. The bench tenant `odl-69f886` is in this state today (random install password, a minted code, **no repository**: its configured `data/restic` was never initialised), so its "migration" is its first `init` with `P` — nothing to carry. No file remains on a tenant after its first code-bearing moment; the installer stops writing one on fresh installs at the same cut | the builder card |
| **The exit — the re-cut of ODL-935 (`t_1b578030`)** | at `keep_until`: forget and prune **every** snapshot with the tenant's **read-write key** (`restic snapshots --json` → `restic forget --prune <id>` for each), which removes all snapshot data and leaves only the repository's config and key files — no user data — then **`DELETE` both sub-accounts** with the API token and record `subaccount_deleted_at`. **Landed** (`t_1b578030`, 2026-11-26): the BX11 branch is chosen by the row's URL, and `t_9d6fb595`'s HQ-root path stays byte for byte for the demo and bench migration. **HQ holds no repository password** (§3), so at `keep_until` the command deletes the repository's snapshot objects with the read-write key; with a password file it runs `restic forget --prune <id>` for each — the record names the snapshot ids either way. **Measured 2026-11-26 (bench pairs, both modes):** deleting a sub-account removes the account, not its home, so `tenants/<slug>` stays — with `.ssh/authorized_keys`, the repository's `config` and `keys/`, and **no user data**. Both prunes end at the same place, and neither leaves user data: the **key-only production prune** (no password, the `keep_until` case) **removes** the four object directories (`data/`, `index/`, `snapshots/`, `locks/`), while **restic's own prune** under `--password-file` leaves them **empty**; the recorded `survivors.directory_note` follows whichever tree the run left. Only the box's **main account** can delete the directory, which HQ deliberately does not hold. The box's own 04:30 × 10 snapshots can carry it for up to about ten days. The promise is about the data, and the data is gone when the last snapshot is pruned and the two keys that could read it are deleted | provisioning |
| **The demo and bench repositories** | one command (`backup.py init` against the Hetzner URL, then `run`) for the demo and the bench; the HQ `sshd` on 2222 stays 30 days and is then deleted. **`t_8eb17a54` becomes "delete the stand-in"**, not "buy a storage box" | the drill |
| **The same-slug rebuild** | ADR-007 landed it (`t_ce52bb8d`, `4dc34ca`); the rebuild path's remaining dependency is **ODL-937**'s paste page, which retires `--backup-password-file` | — |

### 8.1 The build spec (files, tests, migration, drills)

**Files.** One derivation module, the programs that call it, one copy census.

| Path | Change |
|---|---|
| `scripts/recovery_key.py` | **landed** (v3.12): `KDF_LABEL`, `CODE_ALPHABET`/`CODE_RE`, `normalise_code`, `looks_like_code`, `derive_repo_password`. Pure stdlib, no I/O. The single source of the derivation |
| `scripts/repo_key.py` | **landed with this card**: `DEFAULT_KEY_FILE`, `read`/`write`/`current_key`/`promote`, and `choose(current, legacy)` — the precedence (key file wins; the legacy file is read only before a migration) and the `KeyMissing` error. 0600, atomic, `current`/`pending`, no grammar. `tests/test_repo_key.py` pins it, the pinned vector's key path and the no-file flow |
| `scripts/backup.py` | `rekey --key-file <path> --code-file <path>` (or the code on stdin, **never argv**): derive, write `pending`, `key passwd` from `current` (then `pending`), prove with `snapshots`, `promote`, `key list` must be one key. Every command reads the password through `repo_key.choose(key_file, read_recovery_password(recovery) if the file exists else None)`; `--key-file` is added to the common parser with the `/etc/odile/repo-key` default. `read_recovery_password` still accepts 52 and 32 characters. It resolves both modules from its own directory — `import recovery_key` / `import repo_key` when they sit beside it at install, with a `ModuleNotFoundError` fallback that inserts `Path(__file__).resolve().parent` (the tree's `scripts/`) and retries — because `tests/test_backup.py` execs `scripts/backup.py` by path with only `ROOT` on `sys.path` |
| `scripts/backup.py` (`heartbeat`) | the nightly beat adds `facts.tls={host, sha256, at}`: `--host <fqdn>` from the unit, and `certificate_sha256` imported from `scripts/tls_cert.py`. The value is recomputed from the store's newest leaf on every beat; a store it cannot read omits the fact rather than sending a placeholder |
| `scripts/tls_cert.py` | **new**: `leaf_der` (slice the first PEM block before `ssl.PEM_cert_to_DER_cert` — the whole-file call concatenates the chain or raises) and `certificate_sha256(host, stores)` (glob `*/<host>/<host>.crt`, newest mtime wins, `sha256:<hex>`). Moved out of `installer/first_visit.py`, which drops its copy when its file code retires; the two heartbeat producers import it rather than carrying a third and fourth copy |
| `scripts/heartbeat.py` | `collect` gains the same `facts.tls` fact and the same `--host`/`--certificate-store` flags; `_instance_id` stops reading the legacy file's `Instance:` line — the recovery-push unit passes `--instance-id` from the seed (the value the installer already has at unit-render time) |
| `installer/first_visit.py` | first visit, replace, reset and rebuild call the derivation (§7.2's three moments) and write the key through `repo_key` (`pending` → prove → `promote` → commit → show); **the download routes retire**: `_recovery_page`'s `?d=` branch, `_download_file`, `file_done`, `recover_form`, `_recover_file`, `issue_download`/`download_status`/`DOWNLOAD_TTL`, `recovery_file_block`, `RecoveryFile`, `complete_recovery`/`read_recovery`/`write_recovery`/`recovery_filename`, `certificate_sha256`/`leaf_der` and the `--recovery-file` argument; `compose_recovery`/`RECOVERY_TEXT` retire; `_restore_paste` becomes `_restore_code` (the code grammar only, no file branch, no new-code mint); the done page shows the code and the saved-code checkbox, with no file link. The page resolves both modules **lazily** — the import sits in the derive call, never at page import, so the installer's embedded source still boots and execs from a temp directory (`test_the_embedded_service_still_boots`, and `tests/test_verify.py`'s parser test, neither of which has a sibling module). At the call it tries `import recovery_key`/`import repo_key` beside the page (both land in `/usr/local/lib/odile/` at install), and a `ModuleNotFoundError` inserts `Path(__file__).resolve().parent.parent / "scripts"` — the tree layout `tests/test_first_visit.py` needs — and retries |
| `installer/odile_install.py` | embeds and pins the two modules the way it already carries `first_visit.py` and `backup.py` (`RECOVERY_KEY_SOURCE`, `REPO_KEY_SOURCE`, their pins, an `ensure_*_source` for each; `--self-test` checks all pins). **`render_recovery`, `parse_recovery`, `ensure_recovery`, `confirm_recovery` and the `--i-have-copied-it` gate retire**; a new `ensure_repo_key` writes the install-time 32-character key to `/etc/odile/repo-key` (0600) on a fresh tenant and **skips when the seed names the previous instance and the file is absent** (the rebuild rule, moved from `ensure_recovery`). `backup_unit_files` renders `ConditionPathExists={key_file}` and `--key-file {key_file}`; the restore unit's condition moves the same way. **The embed carriers** (the only supported way to refresh these copies, so a builder does not re-sign old bytes): `installer/embed_first_visit.py` re-embeds **three** files this cut changes — `installer/first_visit.py` (`FIRST_VISIT_SHA256`, `FIRST_VISIT_SOURCE`), `web/first-visit.html` (`FIRST_VISIT_PAGE_SHA256`, `FIRST_VISIT_PAGE`) and `scripts/heartbeat.py` (`HEARTBEAT_SHA256`, `HEARTBEAT_SOURCE`), plus the five icons it already carries; `installer/embed_backup.py` re-embeds `scripts/backup.py` (`BACKUP_SHA256`, `BACKUP_SOURCE`). A builder who edits `heartbeat.py` for `facts.tls` or `first_visit.py` for the code-only page and then runs only `recut_release.py` ships the old embedded copies and reds `test_the_embedded_service_and_page_are_the_reviewed_files` (`tests/test_first_visit.py:2456`). **Release:** `tools/recut_release.py` re-cuts and re-signs the installer, `release/odile_install.py`, `release/manifest.json` and `release/release.json`; `installer/odile_install.py --self-test` then checks all four pins |
| `deploy/image/recovery-seed.py` | **retires with the artifact.** Its `render` is the third recovery-file renderer and `generate_password` mints the install key; the builder moves the minters into the installer's `ensure_repo_key` and deletes the program, its `ExecStartPre` line in `deploy/image/odile-first-visit.service`, `install-stack.sh`'s install line, `sealed-image.sh`'s pair entry and `tests/test_sealed_image.py`'s equality pin |
| `deploy/image/install-stack.sh` | installs `repo_key.py` and `tls_cert.py` (and keeps `recovery_key.py`) in the seed-gated first-visit block beside `first_visit.py` and `backup.py`; **drops** `recovery-seed.py` |
| `deploy/image/sealed-image.sh` | bakes the same files: `"scripts/repo_key.py:repo_key.py:0755"`, `"scripts/tls_cert.py:tls_cert.py:0755"`, `"scripts/recovery_key.py:recovery_key.py:0755"`; **drops** `"deploy/image/recovery-seed.py:recovery-seed.py:0755"`. `CopyListTests` derives the requirement from install-stack's own `$HERE/` lines, so dropping a pair is red once the install line names the file, and dropping an install line is red by the derivation pin (`reads[...] == frozenset({"seed"})`) |
| `odilectl/health.py` | `_validated_facts` gains `facts.tls` (host matches `HOST_RE`, `sha256` matches `^sha256:[0-9a-f]{64}$`, `at` a positive int); `HeartbeatStore.record` upserts a `heartbeat_tls(slug, host, sha256, at, received_at)` row **only when the fact is present**, so a later beat without it does not clear the value; a `tls(slug)` accessor reads it |
| `app.py`, `web/account.html` | the account page renders the stored fingerprint and its `at` age, escaped, with the host checked against the tenant's own `<slug>.<domain>`. The template is shared with the change page (`render_change`), so **both** renderers fill the new slot or the change page raises on the unfilled `{{` |
| `scripts/heartbeat.py` (receiver tests) | a signed beat carrying a valid `facts.tls` is stored and readable; a malformed one is rejected 400 without losing the other facts; a beat without the fact leaves the stored value in place |
| `templates/recovery-kit.md`, `web/first-visit.html`, `web/faq.html`, `web/terms.html`, `web/account.html`, `web/forgot.html`, `web/verify.html`, `web/verify-public.html`, `docs/CLAIMS.md` | **the Product Lead's card** (`t_2ba7816a`), not the builder's: every sentence that says the code **and** a file are the way back, that the file holds the backup password or the certificate fingerprint, or that the agent can show the file again, dies; the first-visit page loses its download block and its saved-the-file line; the three-powers sentence's pin clause moves to the account page. The builder lands the page's *structure*; Product lands the words |

**The modules ship in the same install as the page.** `install-stack.sh` writes
`first_visit.py`, `backup.py`, `recovery_key.py`, `repo_key.py` and `tls_cert.py`
into `/usr/local/lib/odile/` in one seed-gated block, and `sealed-image.sh` bakes
the same five into `/usr/local/lib/odile-image/`, so there is no install on which
the page can derive and the modules it imports are missing.

**Retiring the recovery file.** The artifact is not left half-alive. The census
the builder works from, with each item's disposition: **the three renderers** —
`render_recovery` (`installer/odile_install.py`), `compose_recovery`
(`installer/first_visit.py` and its embedded copy) and `render`
(`deploy/image/recovery-seed.py`) — are deleted, with their equality pins
(`tests/test_first_visit.py`'s
`test_the_installer_and_the_service_render_the_same_bytes`,
`tests/test_sealed_image.py`'s seed test). **The page's download surface** —
`_download_file`, `_recover_file`, `file_done`, `recover_form`, `issue_download`,
`download_status`, `recovery_file_block`, the `?d=` branch of `_recovery_page`
and the `DOWNLOAD_TTL` state keys — is deleted, and `done()` renders no file
block. **The installer's gate** — `confirm_recovery`, `CONFIRM_PHRASE` and the
exit-4 "you copied it" path — is deleted. **The image's writer** —
`deploy/image/recovery-seed.py` and its `ExecStartPre` — is deleted. **The
units' `ConditionPathExists` and `--recovery-file`** move to the key file (both
the backup unit and `odile-restore.service`). **The readers stay** until the last
legacy machine has migrated: `parse_recovery` (installer), `parse_paste` (the
page, its file branch removed), `read_recovery_password` (`backup.py`),
`odilectl/restore.py` and `odilectl/purge.py`'s `_read_password` (HQ-side
`--password-file` work), and `scripts/heartbeat.py`'s `Instance:` read (moved to
`--instance-id`). **The docs and runbooks** that describe the file are listed in
the outside-touches table below. A fourth renderer — any new program that writes
the literal `Odile recovery file` — is a failure `tests/test_repo_key.py` catches
while the tree still has the three.

**Handover line to `t_2ba7816a`.** Every sentence that names the file must be
re-cut, and these are the five groups: **(1) the certificate pin** — the
three-powers sentence on `web/faq.html`, `web/verify.html`, `web/verify-public.html`
and `docs/FAQ.md` says the fingerprint is "in your recovery file"; it moves to
the account page, with the machine's signed heartbeat as the source and the
report time shown; the `/verify` copy is embedded and signed
(`installer/embed_verify.py`), so the builder re-embeds and re-signs in the same
release cut. **(2) the lost code** — "a recovery code and a recovery file are
the way back" and "the file opens your backup" die; the lost-code answer now
says the backup is lost too, because the rescue is gone. **(3) the machine-dies
answer** — `web/faq.html`'s "restore last night's backup with your recovery file
— the one you downloaded on your first visit" and "if the machine is still
running and you lost your copy, ask the agent to show you the file" become
"type your recovery code" and nothing to show. **(4) the support grant** — "the
backup password if the recovery file is still on the machine" becomes the key
file (`/etc/odile/repo-key`), which a grant can still read. **(5) the kit and
the page** — `templates/recovery-kit.md`'s "the recovery file holds the backup
password and this machine's certificate fingerprint", `web/privacy.html`'s
recovery-file inventory row, `web/terms.html`'s "except a support grant you make
while the recovery file remains on the machine", and `web/first-visit.html`'s
download block and "I have saved the code and the file" line. **`/forgot` posts
the code to HQ**, so "Odile can delete it, not read it" keeps that caveat (§5,
§9). Product lands all five; the builder touches none of them except the page's
structure.

**Tests.** `tests/test_recovery_key.py` (landed) pins the vector, the
normalisation and the page's own code grammar; `tests/test_repo_key.py` (landed
with this card) pins the key file, the precedence and the no-file flow at the
module boundary. The builder's tests, in the programs' existing suites (not
mocks of restic where a real repository is cheap):

1. `tests/test_first_visit.py`: **`test_the_first_visit_serves_no_download`** —
   the done page's HTML carries no `/first-visit/recovery` link and no
   `{{RECOVERY_FILE}}` block, `GET /first-visit/recovery` is 404/410, the first
   visit writes no `/etc/odile/recovery.txt` and no download token in the state,
   and the code is still shown once. Beside it: the first visit rekeys **before**
   the code is shown, in the pending → prove → promote → commit → show order; a
   crash injected after `key passwd` and before the promote converges on retry
   with `current`/`pending` as the old-key candidates; **a crash after the
   promote and before the response re-shows the same code** (the
   `recovery_pending` flag, §7.4), never a second code; the state never contains
   the code; the replace rekeys and the old `P` exits 12; the reset on a legacy
   machine rekeys from the legacy file's password, writes the key file and
   deletes the file, idempotently; a wrong code shows one sentence and leaves
   both key files untouched.
2. `tests/test_first_visit.py`: **`test_the_rebuilt_machine_restores_with_the_code_and_no_paste`**
   — a state whose `restore` block names the previous instance, one code typed,
   the derivation stubbed to a pinned `P`, `restic snapshots` proving it, the key
   file written, the restore started, and **no recovery file created anywhere**;
   a pasted recovery file is refused by the code grammar without a restic call.
3. `tests/test_backup.py`: `rekey` with a stub restic records `key passwd
   --new-password-file` with the pending key and promotes only after `snapshots`;
   `--key-file` wins over `--recovery` and a machine with only the key file opens
   the repository; `read_recovery_password` accepts 52 and 32 characters.
4. `tests/test_repo_key.py`: the key file's 0600/atomic/pending contract, the
   `choose()` precedence, and the ADR census (each renderer the tree still has
   is named in the retirement paragraph).
5. `tests/test_first_visit.py:2456`
   (`test_the_embedded_service_and_page_are_the_reviewed_files`): the
   installer's embedded `first_visit.py` and `web/first-visit.html` are
   byte-equal to the reviewed files and to `FIRST_VISIT_SHA256`/`FIRST_VISIT_PAGE_SHA256`;
   `installer/odile_install.py --self-test` (run by `make check`'s `self-test`)
   covers `HEARTBEAT_SHA256` and `BACKUP_SHA256` as well — the heartbeat pin has
   no separate module test. `tests/test_recipes.py` covers `embed_tenant.py`'s
   bundle and the installer signature (`test_the_installer_signature_verifies`),
   **not** this page or its pins: citing it for the embed check reads as covered
   and is not.
6. `tests/test_sealed_image.py`: `CopyListTests` carries `repo_key.py` and
   `tls_cert.py` on both build paths and no longer carries `recovery-seed.py`;
   `reads[...] == frozenset({"seed"})` for each new install line; the
   `recovery-seed.py` equality pin is deleted with the program.
7. `tests/test_heartbeat.py`: a signed beat with `facts.tls` is stored and
   readable; a malformed one is rejected without losing the beat's other facts;
   a beat that omits it leaves the last value and its `at` in place.
8. `tests/test_account.py`: the account page renders the fingerprint, its age and
   the escaped host; `render_change` fills the same slot (the shared template),
   and the `missing`/refused paths still render.
9. `tests/test_recovery_kit.py`: the kit's sentences are deck rows (Product's
   card re-pins it).

**Migration.** No HQ task, because HQ never holds the code (above). The one-time
path is the machine-side moment that holds the code — the reset page, a replace
or a rebuild — and each writes the key file and deletes the legacy file after
the rekey proves. The bench tenant `odl-69f886` has **no repository** (its
configured `data/restic` was never initialised), so its migration is its first
`init` with `P`; there is nothing to carry. No file remains on a tenant after its
first code-bearing moment, and a fresh v3.13 install never writes one.

**Drills (the builder's exit, page level).** (a) first-visit rekey on a fresh
tenant: `restic key list` is one key, `snapshots` opens with the code's `P`, and
`/etc/odile/recovery.txt` does not exist before or after; (b) code-only rebuild
into a fresh image: type only the code, restore, assert `state.db` and
`cron/jobs.json`, and `find / -name '*recovery*'` on the guest finds no file
outside the package tree; (c) old password exits 12 after a replace; (d) a wrong
code is refused on the page with one sentence; (e) a snapshot taken before the
rekey still restores; (f) a legacy tenant: the reset migrates, the key file is
written, the legacy file is gone, and a second reset is a no-op; (g) the
certificate fact: a beat with `facts.tls` lands, the account page shows it, and a
beat without it does not clear it. The repository-level halves of (a), (c), (d)
and (e), and the code-only restore of (b), are measured on the BX11 in
`docs/evidence/one-recovery-code-rekey.md` and at the key-file boundary in
`docs/evidence/no-recovery-file-v3.13.md`; the page halves and the image boot
are the builder's because the page that accepts a code does not exist at this
head.

**The sentences this cut leaves outside its own `touches`, handed over rather
than smuggled in:**

| Where | What is stale | Who re-cuts it |
|---|---|---|
| `docs/MVP-V0.1.md` §6.1 invariant 5 | names "the bucket-scoped read-write token" as what reaches HQ; under v3 it is the tenant's read-write **private key** (same purpose: the password never reaches HQ). **v3.12** adds one clause: the password is *derived from the code*, and the code passes through HQ at `/forgot`. **v3.13** adds a second: the machine's key file is `/etc/odile/repo-key`, and no recovery file exists | Product lead, with the provisioning card |
| `docs/CLAIMS.md` §1 *Access* and *Money and place* | D-6 ("the code resets your sign-in, the file opens your backup"), the recovery-file row ("the recovery file holds the backup password"), the retention row ("Odile can delete it, not read it") and the lost-code row. **v3.13**: the code opens both doors and is the only thing kept; the file rows die; "not read it" keeps the `/forgot` caveat; the lost-code row must say the backup is lost too | Product lead (`t_2ba7816a`) |
| `docs/CLAIMS.md` §3 item 3 and `docs/FAQ.md` | the three-powers sentence's parenthetical sends the reader to a recovery file for the certificate pin. **v3.13** moves it to the account page (fed by the signed heartbeat); the `/verify` and `/verify-public` copies are embedded and re-signed in the same release cut | Product lead (`t_2ba7816a`), with the builder's re-embed |
| `docs/product/DECISION-one-recovery-code.md` §2.2, §2.4, §4 | the code's power inventory and D-6/D-20 read as "the code and the file" — **v3.13** makes the code the only artifact and drops the file's jobs | Product lead (`t_2ba7816a`) |
| `AGENTS.md`'s defining-property paragraph | "no Webapp password at HQ" and "the user is the only keyholder" — true of stored credentials; the code's data power, the `/forgot` plaintext and the retired file are worth one clause | an attended session (HQ-local, write-protected for workers) |
| `docs/MVP-V0.1.md` §6.7 | three sentences: the destination is stale (Toronto was B2); "the **recovery code** resets the sign-in; the **recovery file** opens the backup — two artifacts … A restore needs the recovery file and one paste" is the model v3.13 deletes; and "the user can download it with the backup password before then" loses its route, because the user-side restic path is dropped. The milestone row ("downloaded or restored into a rebuilt machine") loses "downloaded" | Product lead (`t_2ba7816a`) |
| `docs/MVP-V0.1.md` §8 | the $0.60 backup line still covers the box at six or more tenants ($3.60 ≥ €3.20 ≈ $3.58); below six the box's €3.20 is a fixed cost the alpha absorbs, and at fifty the share is $0.07 | Finance / Product lead |
| `docs/runbooks/backup.md` §1, §2, §3.1, §6, §8, §9 | the R2 interim rows; the "file holds the password" table; "cannot read the recovery file" as a failure mode; the rebuild paste. **v3.13**: the key file, the migration, `find` proving no recovery file. The R2 history is the same row's second half | **re-cut by `t_c5ed427f`** (the docs re-cut; the `backup.py` card `t_fda54dd4` predates v3.13 and owned nothing here) |
| `docs/runbooks/install.md` §8 and its file table, `docs/runbooks/alerting.md`, `docs/runbooks/incidents.md` §4.4, `docs/runbooks/support.md`, `docs/runbooks/update.md`, `docs/runbooks/offboard.md` §5, `docs/ops/OPERATING.md`, `docs/ops/ENVIRONMENTS.md`, `docs/ops/CLI-TRUST-CHECKS.md`, the three `README.md`s | the install step 8 and its exit-4 "you copied it" gate; the 0600 recovery-file row; `cat`ing the file for a lost copy; the support bundle's exclusion; the `--password-file` argument; the rebuild `cat`/`init` commands; the pre-image snapshot list in `ADR-upgrades-and-model.md`. **v3.13** re-homes each to `/etc/odile/repo-key` or deletes it with the gate | **re-cut by `t_c5ed427f`** (with `installer/README.md` and `scripts/README.md`; `templates/README.md` was already re-cut by `t_2ba7816a`), except `docs/ops/OPERATING.md`, `docs/ops/ENVIRONMENTS.md`, `docs/ops/CLI-TRUST-CHECKS.md` (no hit at the head: nothing to re-home) and `docs/runbooks/support.md`'s grant sentence (`t_d97b2ad1`, a code message) |
| `templates/recovery-kit.md`, `web/privacy.html`'s recovery-file row, `web/terms.html`, `web/faq.html`, `web/first-visit.html` | the kit's "the recovery file holds the backup password and this machine's certificate fingerprint"; the inventory row; "except a support grant you make while the recovery file remains on the machine"; the machine-dies and lost-code answers; the page's download block and "I have saved the code and the file" | Product lead (`t_2ba7816a`) |
| `docs/architecture/ADR-factory-backup.md` §4.2, §4.4 | the Hetzner row says "rejected by decision C"; §4.4 says the tenant copies share Cloudflare's account and migrate to B2 | this card, a dated correction in that ADR only |
| `web/privacy.html`'s destination cell, `docs/CLAIMS.md` §1a's held row | the cell's wording, and the date "Backups are off-site" lands | **landed 28 November 2026 (`t_66fcaa02`)**: the cell is §4.4's sentence and the row is out of §1a |

## 9. Claims

| Sentence | Today | After this ADR |
|---|---|---|
| "Backups are off-site." (`CLAIMS.md` §1 "Money and place") | **landed 28 November 2026 (`t_66fcaa02`)**: the deck row and `web/faq.html` carry it, and `web/privacy.html`'s destination cell carries §4.4's sentence | **true in fact**: ODL-938's drill (28 November 2026, `docs/evidence/a3-bx11-drill.md`) restored the demo tenant's own `tenants/<slug>` repository from the Hetzner box — a different provider, account and country from the machine and HQ, in the EU — after destroying and rebuilding the machine. This ADR published nothing; the landing is Product's |
| "The encrypted backup is kept 30 days after cancellation, then deleted. Odile can delete it, not read it." (§1 "Money and place") | true on the storage path; conditional during a rebuild | **true of everything HQ stores, with one caveat (v3.12, unchanged by v3.13):** the password is derived from the code, and the code is posted to HQ at `/forgot`, so an operator who keeps a code seen there can derive it and read the backup — the D-2 residual, one step wider. Nothing stored derives the key; the rebuild is a code typed on the machine; the file is gone. At `keep_until` the repository's data and both sub-accounts are deleted and the `tenants/<slug>` directory is left with no user data (ODL-935, measured 2026-11-26); the 30 days and the deletion are unchanged. **The row as published needs the caveat, and that is Product's re-cut (§8)** |
| "A recovery code and a recovery file are the way back: … the file opens your backup." (§1 "Access") | true through the agent | **re-cut (v3.13): the code is the way back, and there is no file.** It resets the sign-in at HQ and on the machine and derives the repository key, so a code-only rebuild restores the data. The file sentence **dies**; the lost-code sentence in the same section must gain the data consequence: a lost code loses the sign-in **and** the backup. **This is a stronger sentence than today's on the code and a weaker one on the rescue**, and Product lands the wording (`t_2ba7816a`) |
| "The recovery file holds the backup password and the certificate fingerprint." (§1 "Access") | true | **dies (v3.13).** The file holds nothing; the machine holds `P` in `/etc/odile/repo-key`, and the certificate fingerprint moves to the account page (below). The row is deleted, not re-cut |
| "Odile keeps three powers … we control DNS for your slug (pin the certificate fingerprint in your recovery file — the one your machine first served; a renewal changes it)." (§3 item 3, `web/faq.html`, `web/verify.html`, `web/verify-public.html`, `docs/FAQ.md`) | true; the pin is in the file the user keeps | **re-cut (v3.13, decision A): the pin lives on the account page**, fed by the machine's signed heartbeat (`facts.tls`, §5). Same power, same detector for a third-party DNS/TLS MITM; **weaker against a malicious operator** (HQ renders the page) and against a party who beats first (the heartbeat key is trust-on-first-use — the residual named in §5). The `/verify` copies are embedded and re-signed in the same release cut. Product lands the words; the strength change is recorded here |
| "Backed up nightly. Rebuildable in under an hour — without a key." (§1 "Reliability") | measured at 38m03s against a repository on the same host | **re-measured on the real box, 2026-11-28 (ODL-938, `docs/evidence/a3-bx11-drill.md`) — and it holds.** The drill destroyed and rebuilt a machine from the signed image seeded with the demo tenant's own pair, pasted the user's recovery file on the page, and restored the real `tenants/odl-7971a8` repository through `u728180-sub3` over SFTP/22 from Helsinki: the machine's own work is **6m08s** (build-to-first-visit 368 s at the boot, paste-to-restored under a minute) and the transfer of the real repository (2,808,994 bytes) is seconds; a modelled 1.017 GB moves at the measured **16.3 MB/s / 15.9 MB/s** (1.0 GiB, 65.91 s up, 67.32 s down), i.e. ~65 s each way. The sentence stays; the number that replaces 38m03s is 6m08s for the machine's own work, and the caveats are the bench guest in place of the Servury VM, the real repository being 2.8 MB (not 1.017 GB — see §2's note) and one restic error on the first restore attempt that the retry converged. **v3.13: the paste is a typed code, the step is the same, and the benchmark stands** |
| `docs/MVP-V0.1.md` §6.7 "A restore needs the recovery file and one paste of its password in the browser" | true at this head — the file is the only artifact that carries the key | **superseded by v3.13:** the restore needs the **code**, typed into one field, and there is no file and no paste. The same paragraph's "two artifacts", "the recovery file opens the backup" and "the user can download it with the backup password before then" are the model this cut deletes — the last one because the user-side restic path is dropped (§5). Product re-cuts §6.7 (`t_2ba7816a`); the destination sentence in the same section is the separate row in §8 |

**30 November 2026 (v3.11f):** the retention row above is re-cut to A6's two
choices (ODL-964, `7dee0ac`): the console delete deletes the encrypted backup
with the account, or keeps it seven more days and then deletes it; the 30-day
date in this ADR is the manual `odilectl purge <slug>` path's `keep_until`.
`docs/CLAIMS.md` §1 *Money and place* carries the re-cut row, and §1 item 4's
"before the 30 days" and §4.5 item 3's "30-day exit" are read with this note.

**1 December 2026 (v3.11g):** the note above is superseded, not rewritten. The
retention row above is back to 30 days for every delete: `odilectl destroy`
offers one backup choice, `keep30` (ODL-982; Savio's answer to ODL-976, 06:52Z
on `t_e0eb0a1f`), and both the account page's `POST /account/delete` and the
console's `POST /admin/delete` write `purge_after = now + 30 days` on the
destroyed row, and the daily `odile-purge.timer` runs `odilectl purge --due`,
which deletes it on that day. The 30-day date in this ADR is now both the
timer's and the manual `odilectl purge <slug>` path's `keep_until`.
`docs/CLAIMS.md` §1 *Money and place* carries the re-cut row, and §1 item 4's
"before the 30 days" and §4.5 item 3's "30-day exit" are read with this note.

**8 December 2026 (v3.13a, ODL-1036):** the retention row quoted above is
qualified where it is published — "When your account is deleted, the encrypted
backup, if there is one, is kept 30 days, then deleted. Odile can delete it,
not read it." — because ODL-1035's measured `no_backup` delete (`odl-69f886`,
card `t_7cdab417`: installed 2026-12-07T05:52Z, deleted 2026-12-08T08:30Z,
`last_backup_at: null`) reaches the delete at hour 2 with no backup ever
recorded. The quote in the table above stays as the date's record; the deck's
v3.13a row (card `t_d0813734`) carries the qualifier in §1 and §5, and the
account page, `web/privacy.html`, `web/faq.html` and `templates/recovery-kit.md`
carry the qualified row. `web/terms.html`'s two clauses are the General
Counsel follow-up card `t_2abed10a`.

Nothing here adds an operator key, an escrow or a recovery account, and the
disk and the prompts are untouched. **Three properties get weaker in fact and
must not be published as stronger:** "the bytes are in the same country as the
machine" was true of B2 Toronto and is **false** of the Hetzner box in Finland;
since v3.12 "Odile can delete it, not read it" is true of stored credentials but
not of a code an operator keeps from `/forgot` (§5); and since v3.13 **the
user's own way to the bytes is gone** — no read-only key, no file, no restore
without a machine Odile rebuilt (§1 item 4, §7.4's "HQ is gone"). No approved row
carries the country sentence, and this ADR keeps it that way. The claim that gets
**stronger** is the user's: one code opens both doors and is the only thing to
keep, and that is Savio's 8 December model, landed by Product or not at all. The
pin's move is a mechanism change, not a stronger promise: it is fresher, and it
is weaker against a malicious operator and a first-beating stranger (§9's row).

## 10. Reversibility

**Two-way, with three named one-way doors.** Moving a repository is `--repo` (or
a new line in `/etc/odile/backup-repo.txt`) on the next `init`/`run` and a new
seed value; the old directory is kept 30 days and deleted (`backup.md` §7). The
program, the password and the restore command do not change. **The key-file move
is two-way**: a machine can write the key back into the legacy file and read it
from there again, and `repo_key.choose` already prefers the key file only while
it has a key, so a rollback is a file copy and a unit condition. **The file's
removal is one-way for the user, though, and it is the door this cut closes:**
once a tenant's first code-bearing moment deletes the file and the rekey proves,
the file-only rescue is gone for that tenant — a lost code has no second chance
(§7.4). The event after which the removal stops being cheap is the first
**legacy** tenant whose file is deleted: after that, restoring the file as a
feature means writing it again for every tenant, which is the artifact this card
removed. A fresh install never has one, so a rollback is only a rebuild away.
**Provisioning is API-driven**, so the
direction of travel v2 called cheap is now *scripted* cheap: deleting a pair is
`DELETE` on two sub-accounts, creating one is `POST` on two, and there is no
dashboard step and no hand-minted credential. **The code→key change itself is
two-way per tenant**: a machine can rekey back to a random password, and a legacy
machine adopts `P` at its next reset or replace (§8). It stops being cheap at the
first tenant whose only surviving copy is opened by a code-derived key — after
that, changing the derivation is a migration, not a config change.

**The one-way doors.** (1) **The box's location** is **Helsinki (`hel1`)**,
fixed at order; moving it to `fsn1` is a new box and a `restic copy`.
(2) **The sub-account ceiling** — 100 per box, fixed across every BX tier — is
why the *tenant* ceiling is 50 per box; scaling tenants is a second box, not an
upgrade. (3) **The derivation label `odile-recovery-v1` and the algorithm it
names.** Once a tenant's repository is keyed by `P`, a different label or hash
derives a different key: every tenant would have to rekey, and every backup file
written before the change would be opened by the old derivation only. The label
is therefore frozen with the pinned vector (§5); a future version is a new label
**and** a rekey of every tenant, with the old derivation kept in the code until
the last repository has migrated. Getting either of the first two wrong costs a
`restic copy` and a re-seeded URL, not the data; getting the third wrong costs a
fleet rekey, and a tenant whose code is lost in the middle of it costs a file.

**Moving to a second box, in one paragraph.** Per tenant and in this order:
create `odile-<slug>-rw`/`-ro` on the second box with the same
`home_directory`, install the new public keys, `restic init` with the **tenant's
existing password** (so the key file's `current` stays valid), `restic
copy --from-repo <the first box's repository>` to move every snapshot, run
`restic check` and one restore drill, then update the tenant row and the seed — the
machine's key file does not change, because the password (the code's derivation)
does not — keep the first box's
directory for 30 days, and delete the two old sub-accounts. `restic copy`
re-encrypts into the destination repository's key, and because both repositories
use the same password the user's one secret opens both during the overlap; under
v3.13 the user has that secret and the machine writes it to its key file, so no
artifact is re-rendered. The
same paragraph is the migration from the HQ stand-in in §8, with `--from-repo`
naming the chrooted `sshd`.

**It stops being cheap** at the first tenant whose only surviving copy is a
Hetzner box — i.e. at the first real restore or the first cancellation,
whichever comes first. After that, changing providers is a migration with a
30-day window, not a config change.

## 11. Evidence

Measured, at this head, unless marked *read* or *modelled*. **`docs/CLAIMS.md`
rows — and every other mutable document, `AGENTS.md` included — are cited by
section and text, never by line**: one edit shifts every number below (the v2.1
round found that; the v3.1 round re-derived nine pointers that had moved since
v2 shipped; round 3 found the same drift in an `AGENTS.md` line, which no
`git grep` could see because the file is HQ-local and untracked). **The generated
installer follows the same rule**: `installer/odile_install.py` is assembled by
`installer/embed_*.py` and grows on every embed (ODL-926's merge alone was a
1,373-line diff), so this ADR cites its functions and constants —
`backup_unit_files`, `ensure_pin_files`, `command_restore` — never a line. Both
installer pointers v3.2 carried pointed at unrelated code at the merge tree for
exactly that reason; round 4 found them.

- **The derivation (v3.12):** `scripts/recovery_key.py` (`KDF_LABEL`,
  `normalise_code`, `derive_repo_password`) and `tests/test_recovery_key.py`,
  which pins `K7QM-3XPA-9RWD-2FHN-5TCB` →
  `7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA` and reproduces it
  with the standard library alone. The same vector reproduced by a second
  implementation —
  `printf 'K7QM3XPA9RWD2FHN5TCB' | openssl dgst -sha256 -mac HMAC -macopt
  key:odile-recovery-v1 -binary | base32 | tr -d '='` — is in
  `docs/evidence/one-recovery-code-rekey.md` §1. The page's own grammar is
  pinned to the module's (`CODE_ALPHABET`, `CODE_GROUPS`, `CODE_GROUP_LEN`,
  `normalise_code`) by the same test.
- **The rekey and rebuild drill (v3.12, 8 December 2026):**
  `docs/evidence/one-recovery-code-rekey.md`. restic 0.18.1; a local throwaway
  repository and a throwaway repository on the BX11 through the bench tenant's
  own seed pair (`u728180-sub19`, SFTP/22, pinned `known_hosts`). Measured:
  first-visit rekey install→`P` `rc=0`, `snapshots` with `P` `rc=0`, old
  password `rc=12`, a wrong code's key `rc=12`, `key list` one key, the
  pre-rekey snapshot restored with `P` (sha256 equal), replace `P`→`P'` `rc=0`
  with the old `P` `rc=12`, and a code-only restore into a fresh tree with no
  recovery file (sha256 equal). The bird's-eye of each step is in that file's
  §2–§3; the raw transcripts are §4–§5.
- **The no-file drill (v3.13, 8 December 2026):**
  `docs/evidence/no-recovery-file-v3.13.md`. The v3.12 vector is re-run and
  still produces `7HLHLTO…`; the machine's key moves to `/etc/odile/repo-key`
  (`scripts/repo_key.py`), and the drill measures, at the key-file boundary and
  on the BX11 through the bench tenant's own seed pair: a rebuilt tree restored
  from a synthetic key file derived from the code with **no recovery file
  anywhere** (sha256 equal), a wrong code `rc=12`, the pre-rekey snapshot
  restored, a legacy repository rekeyed from its file's password with the file
  then deleted, and a second migration run that is a no-op. The bench tenant
  `odl-69f886` has no repository, so its "migration" is its first `init` with
  `P`; the drill records that. The page halves, the image boot and the
  certificate fact are the builder's (§8.1).
- **What the drill does not cover, named:** the page that accepts a code, the
  image boot and the state writes are the builder's (the page does not exist at
  this head); the drill proves the key-file boundary, the derivation and the
  code-only restore path, and §8's builder drills prove the rest.
- HQ's provider, read on 17 November 2026: `getent hosts mail.odile.fyi`, then
  `curl https://ipinfo.io/<that address>/json` → `"hostname": "mail.odile.fyi"`,
  `"city": "Montréal"`, `"org": "AS395904 Servury"`. The shipped tree carries the
  documentation-range alias for that address (`docs/ops/PUBLIC-TREE.md`, the
  same address row), and `docs/runbooks/backup-hq.md` §5 states that HQ is
  "one vCPU-class box".
- The numbers in §2: `backup.md` §4 (0.931 s), §5.5 (38m03s / 84m13s / 14m24s /
  0.861 s), §8 (156,311 files / 3,139,596,963 bytes; repository
  1,017,111,156 bytes; the `rc=1` password grep; the snapshot ids).
- The include set and its home: `installer/odile_install.py`
  (`DEFAULT_EXCLUDES`; `backup_unit_files` with `home=layout.home`;
  `Layout.tenant` → `/home/<user>`; `DEFAULT_HOME`; the unit's `--env-file`
  filled from `layout.hermes_home`), `deploy/image/odile-release-setup.sh` (the
  installer runs with `--user tenant`), `backup.md` §2.1, and
  `installer/first_visit.py`.
- The timer and the shipped SFTP path: `installer/odile_install.py`
  (`BACKUP_TIMER_TEMPLATE`'s `OnCalendar=*-*-* {start}:00` filled by
  `backup_timer_start(slug)` with `RandomizedDelaySec=0`; `ensure_pin_files`
  for `DEFAULT_KEY_DIR = /etc/odile/backup-ssh`, the read-write key and
  `known_hosts` written from the seed; `backup_repo_file` →
  `/etc/odile/backup-repo.txt`), `scripts/backup.py` (`SFTP_HOST_RE`,
  `sftp_args`, `resolve_repo`, and `command_init`'s `ssh-keygen`/`ssh-keyscan`
  fallback for a root the seed did not pin), `seed/seed.py` (`backup_repo_url`
  templated with the slug).
- The rebuild's password path: `docs/runbooks/offboard.md` §5 and
  `docs/runbooks/backup.md` §5.2, §9; `seed/seed.py` (`seal_backup_password`;
  the `backup_repo_url` seed key; `build_seed`'s
  `fill(config["backup_repo_url"], slug)`).
- **The first visit is a login (v3.4):** `installer/first_visit.py`'s
  `--env-file` (the page verifies against `~/.hermes/.env`) and its
  "must not restore `/etc/odile`" rule; `installer/odile_install.py`
  (`SEED_KEYS`' `sign_in_hash`, the seed write on a first visit,
  `write_env_hash`); `docs/CLAIMS.md` §1 *Access* (D-1's clause and the D-3
  row) and §4.4's "sign in with the password you chose when you registered".
  **The failure this cut fixes is the reverse of the one v2 named:** the restore
  writes the backup night's `.env` over the verifier, so the re-write from the
  seed has to happen *after* the restore and *before* the sign-in page.
- **The snapshot the restore names (v3.4):** `scripts/backup.py`
  (`command_restore`'s positional `snapshot`, default `latest`) and ADR-005
  §5.4's `backup_snapshot` seed key. `latest` on a rebuilt machine is the T-0 by
  construction — nothing newer exists until the restore's own run — which is why
  the fallback is safe and the key is still worth carrying: it makes the id a
  *statement* rather than an inference, and it is the id the account page shows.
- The restore primitives that already exist: `command_restore` in
  `installer/odile_install.py` (`--target`, repeatable `--include`);
  `backup.py init` answering `same` against an existing repository.
- The same-slug rebuild: `docs/architecture/ADR-007-destroyed-slug.md`;
  `t_ce52bb8d` merged at `4dc34ca`.
- **Hetzner, measured on 2026-11-24 06:30:36Z** (read-only, with the project
  token): `GET https://api.hetzner.com/v1/storage_boxes` → **one box: id
  709870, name `odile-backups`, `username` u728180, server
  `u728180.your-storagebox.de`, system `HEL1-BX192`, status `active`, created
  06:25:41Z, `stats` 0 / 0 / 0 bytes**; `GET /storage_boxes/709870` →
  `location` **hel1 / Helsinki / FI**, `subaccounts_limit` **100**,
  `snapshot_plan` **{hour 4, minute 30, max 10}**, `access_settings` {ssh true,
  reachable_externally true, samba/webdav/zfs false}, `protection.delete`
  **false**. **Re-read at 07:48Z:** `protection.delete` **true**,
  `stats.size_data` **1,048,576 bytes**, and **two sub-accounts — 392550
  `u728180-sub1` (`tenants/odl-bench`, `readonly: false`) and 392556
  `u728180-sub2` (`tenants/odl-bench/data`, `readonly: true`)** — both
  `ssh_enabled: true`, `reachable_externally: true`, samba/webdav false: the
  drill's first pair, with the read-only account rooted one level tighter
  — and **three behaviours measured, not read**: (a) **concurrency** — 11, 20
  and 25 parallel SFTP sessions succeeded on port 22 and the **26th was
  refused** (`Received disconnect … port 22:12: Maximum connections for
  host/user reached`), and the same refusal hit the second sub-account while 25
  were held on the first, so the limit is **box-wide and 25**; (b) **shared
  home** — with both accounts on `tenants/odl-bench` the **read-only key
  authenticated as the read-write account and wrote a file** (first RO id
  392552), which is why the pair nests; (c) **no port in the colon URL** —
  `sftp:user@host:22/path` created a literal `22/` directory and the RO account
  saw `Lstat 22/restic/config`. `POST /subaccounts` also ignored
  `readonly`/`ssh_enabled`/`reachable_externally` on create; each needed
  `update_access_settings` plus a readback. The tracked verdict is
  `docs/security/VERDICT-hetzner-bx11.md` **on `main`** (last changed at
  `cc5e337`; the drill's branch was `wt/t_12b3720a`, `8715a2f`), with the raw
  evidence in `docs/evidence/hetzner-bx11/` (HQ-only, git-excluded).
  Recorded at `/root/.odile/hetzner-box.json` (0600); the token is at
  `/root/.odile/hetzner-api-token` (0600, one `HETZNER_API_TOKEN` line) and the
  account login at `/root/.odile/hetzner-account.env` (0600). The account
  password plus a 6-digit email code were needed once, at 04:57Z; the token is
  what HQ uses, and `GET /storage_boxes` answering is the proof it works. The
  password line was removed from that file on 2026-11-25 (ODL-924); it holds
  `HETZNER_LOGIN` only, and the password is in Savio's console.
- **Hetzner, read on 2026-11-24:** `https://www.hetzner.com/storage/storage-box/`
  and `/storage/storage-box/bx11/` — BX11 1 TB, 100 sub-accounts, 10 snapshots
  (10 automated), 10 concurrent connections, unlimited traffic, Germany (FSN1)
  or Finland (HEL1), €3.20/month excl. VAT, €0.0051/hour, no setup fee, no
  minimum contract term, cancellation immediately, restic/Borg/rclone/rsync
  listed; the FAQ's RAID paragraph ("withstand several drive failures", "the
  data is not mirrored onto other servers", block checksums).
- **Hetzner's ports and keys, read on 2026-11-24:**
  `docs.hetzner.com/storage/storage-box/general` — "FTP/FTPS (port 21) and
  SFTP/SCP (SSH port 22) are always active and cannot be disabled"; "The option
  'SSH Support' only enables port 23"; port 22 takes RFC4716 keys, port 23
  OpenSSH keys — and `.../getting-started/creating-a-storage-box` for the same
  facts at order time.
- **The API, read on 2026-11-24:** `https://api.hetzner.com/v1` and
  `https://docs.hetzner.cloud/reference/hetzner` — the storage-box and
  sub-account endpoints (`GET|POST /storage_boxes`, `GET|POST
  /storage_boxes/{id}/subaccounts`, `GET|PUT|DELETE
  /storage_boxes/{id}/subaccounts/{subaccount_id}`), the `access_settings`
  fields (`readonly`, `ssh_enabled`, `reachable_externally`, `samba_enabled`,
  `webdav_enabled`), the "read-access … prevents it from uploading, deleting,
  and modifying files" paragraph, the per-sub-account `authorized_keys` and
  hostname, `stats {size, size_data, size_snapshots}`, `snapshot_plan`, and
  `POST /storage_boxes/{id}/actions/change_protection`.
- **restic's connection default, read on 2026-11-24:** the `sftp` backend's
  `connections` option, "set a limit for the number of concurrent connections
  (default: 5)" (`pkg.go.dev` for restic v0.19.1's
  `internal/backend/sftp`); the image pins 0.18.0, whose default is the same.
- **The R2 interim, 19–23 November 2026, as history:** two buckets
  (`odile-t-odl-7971a8`, `odile-t-odl-bench`) created 2026-11-22; two
  read-write token pairs working on 2026-11-23 (HeadBucket 200 · PUT/GET/DELETE
  200 · `hermes-hq-backup` 403 · `ListBuckets` AccessDenied); **no read-only
  twin minted, no tenant data written**, and the provisioning card never landed.
  **Both buckets measured empty on 2026-11-24 06:46Z — 0 objects, 0 bytes, 0
  multipart uploads — and no live config names them**: `/root/.odile/r2/` is
  absent, `seed-config.json` still points at the SFTP stand-in, there is no
  `backup-s3.env` on HQ, and the demo and bench repositories live under
  `/srv/odile-backup`. They are **slated for deletion in Savio's 24 November
  2026 cleanup, and were not yet deleted at this head**: `HeadBucket` still
  answers **200** on both at 06:56Z, so this ADR claims only what is measured —
  empty and unreferenced, not gone.
  HQ's own `hermes-hq-backup` readback of 19 November 2026 (75 objects /
  1,149,539,702 bytes, one snapshot `8d521571…`) stays in ADR-003, which owns
  that bucket.
- **B2, as history:** the account was suspended at signup; no key was ever
  minted, no byte written; `t_02b8df9d` closed as superseded on 2026-11-24.
- *Modelled, not measured:* the 15–25 minute end-to-end estimate; the
  transatlantic transfer term; the 2–2.5 GB size of a hypothetical full
  archive; the 800 GB / 950 GB readback thresholds; every per-tenant cost
  except the flat €3.20, which is the list price.

## 12. What this ADR does not do

- **One module and one test, no tenant byte moved.** Since v3.12 this ADR
  carries `scripts/recovery_key.py` and `tests/test_recovery_key.py` (the
  derivation and its vector); since v3.13 it also carries
  `scripts/repo_key.py` and `tests/test_repo_key.py` (the machine's key file,
  the precedence and the no-file flow). The rekey, the page, the installer and
  the certificate fact are the builder's card (§8). The only repository this cut
  wrote to is a throwaway on the bench pair, deleted after the drill
  (`docs/evidence/no-recovery-file-v3.13.md`); no tenant's repository was
  rekeyed, and the bench tenant `odl-69f886` has no repository at all — its
  first `init` will be with `P`.
- **No new claim in the deck, and one claim's mechanism moves.** §9 names the
  sentences that die (the recovery-file rows), the one that gets stronger (the
  code opens both) and the three properties that get weaker; the three-powers
  sentence's pin moves to the account page with its residual stated. Product
  lands them and Savio owns the model.
- **No `docs/MVP-V0.1.md` edit, no `docs/CLAIMS.md` edit, no `web/` edit** —
  all three are outside this card's `touches`; §8's table names the exact
  sentences and the seat that owns each.
- **No second copy** — §4 and §4.5: one box, one credential pair per tenant, one
  drill, and the revisit trigger named. **The read-only key no longer gives the
  user a copy**: it is provisioned and held only at HQ, and retiring the `-ro`
  account is a separate card (§8.1).
- **No `backup.odile.fyi`.** The name that never resolved is retired with the
  SFTP stand-in, and the box is addressed by the sub-account's own hostname, so
  the seed carries a URL with no DNS record of ours in it: one fewer name to own
  and one fewer name that can point at the wrong box.
- **No promise that the destination cannot lose the data.** A single RAID box
  can (a rack, a datacentre, a filesystem, an account suspension), and §4.5 says
  so with the mitigation rather than a claim. The residual risk is that the only
  surviving copy is a third party's on one box, and the mitigations are the
  snapshots, the delete protection, the 30-day exit and — **now only by asking
  Odile for a rebuild** — the restore; the user's own read-only copy is gone with
  the file (§5).
- **No change to ADR-003's decision.** HQ keeps its own Cloudflare R2 bucket,
  token and drill, and the factory's copy is untouched. **The tenant copies
  leave that account entirely**, which is the property ADR-003 §4.3 argued for
  and §4.4 lost for the interim: after this cut the two copies are at two
  providers again, and neither of them is Servury. ADR-003 §4.4 carries the
  dated correction.
