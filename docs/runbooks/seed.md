# Seed service — one-time token → signed tenant config

**Status:** v0, built by ODL-204 · **Service:** `seed/seed.py` · **Route:** `POST https://odile.fyi/seed`
**Consumers:** the signed installer (ODL-203); `odilectl rotate-token` (M2)

A freshly installed machine knows two things: the setup token its owner received
in the "ready" email, and its own Servury instance id. It exchanges both at
`/seed` for the tenant config. The token works once, dies after 24 hours, and is
bound to the tenant *and* the instance id, so a leaked token cannot seed a
different machine. HQ stores only a SHA-256 hash of the token; no tenant login
credential exists at HQ or in transit.

```
installer ──POST /seed {token, instance_id}──▶ Caddy :443 ──▶ seed/seed.py :8081 ──▶ SQLite
     ◀── 200 seed JSON + X-Odile-Signature: ed25519=… ────────────────────────────┘
     verifies the signature against the Odile public key in the recovery kit,
     writes /etc/odile/seed.json (0600), then installs
```

TLS is Caddy's job, as it is for the waitlist. The service itself binds
`127.0.0.1` and speaks plain HTTP.

## 1. The exchange contract

Request — `POST /seed`, `Content-Type: application/json`, body at most 4 KiB:

```json
{"token": "<64 lowercase hex>", "instance_id": "<servury instance id>"}
```

The token travels in the **body**, never in the URL, so no proxy access log can
capture it. The service keeps no access log of its own.

Success — `200`, `Cache-Control: no-store`, and the signed body:

```json
{
  "slug": "odl-7f3a2c",
  "instance_id": "srv-…",
  "near_api_key": "…",
  "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214",
  "support_public_key": "ssh-ed25519 AAAA… support@odile.fyi",
  "backup_repo_url": "sftp:odile-backup@backup.odile.fyi:/tenants/odl-7f3a2c",
  "mail_relay": {"host": "mail.odile.fyi", "port": 587,
                 "username": "odl-7f3a2c@mail.odile.fyi", "secret": "…",
                 "tls_ca": "-----BEGIN CERTIFICATE-----\n…\n-----END CERTIFICATE-----\n"},
  "hermes_version": "2026.11.1"
}
```

These nine fields are the v0 contract; the test suite pins the set. `{slug}` in
any config string is substituted for the tenant's slug. `near_api_key` is the
**instance's own** key, minted at provision by the provider's API (ODL-242, §2a);
the config's `near_api_key` is only the shared fallback for a bench or a manual
seed. `sign_in_hash` is the account's scrypt verifier — the installer-format
string the registration password hashes to (ODL-341 writes it, B-once, ODL-925);
the installer writes it into the tenant `.env` before the Webapp's first boot, so
the machine's sign-in is the password chosen at registration and the seed carries
**no plaintext password**. The body contains **no user login credential in the
clear**: no SSH private key, no passphrase, no plaintext Webapp password, no LUKS
material, and not even the user's public key or email address. The inference and
mail-relay values are machine API credentials the installer writes into local
config, not credentials that open the machine.

The relay's own certificate travels inside `mail_relay.tls_ca` (ODL-469). It is
not a secret: the relay's certificate is self-signed, so a tenant without it
fails STARTTLS with `CERTIFICATE_VERIFY_FAILED` and the brief never leaves the
machine. The installer caches it at `/etc/odile/mail-ca.pem` (0644) and the
installed sender reads the same PEM out of the seed.

Refusals are JSON `{"error": "...", "reason": "..."}`:

| Status | `reason` | Meaning | What to do |
|---|---|---|---|
| 400 | `bad_request` | body is not JSON, empty, or has the wrong shape | fix the installer request |
| 400 | `bad_token` / `bad_instance` | malformed token or instance id | copy both values exactly |
| 403 | `wrong_instance` | the token belongs to another machine | rotate a token for this instance |
| 404 | `unknown_token` | no such hash | typo or token from an older rotation; rotate |
| 410 | `used` | already exchanged (or rotated away) | use the cached seed, or rotate |
| 410 | `expired` | 24 hours have passed | rotate |
| 413 | `too_large` | body over 4 KiB | send only the two fields |
| 503 | `no_inference_key` | no key can ride this token: the tenant owns a key (§2a) but no raw key waits for it, or a tenant with no key record has no config `near_api_key` | run `odilectl provision <slug> --apply` again; the token is not spent (see §2a) |
| 500 | `internal` | signing key or config broken | `journalctl -u odile-seed`; the detail is on stderr |
| 502/curl 7 | — | Caddy route or service down | `systemctl status odile-seed`, then the Caddy block in §3 |

A refused request never burns the token: the conditional `UPDATE` that consumes
it runs only after every check passes. Two simultaneous exchanges produce one
`200` and one `410` — covered by `test_concurrent_redemption_yields_exactly_one_seed`.

## 2. Token lifecycle

- 32 random bytes, hex-encoded (64 characters), minted by `secrets.token_hex`.
- Stored as `sha256(token)` in `seed_tokens`; the plaintext exists only in the
  command output that minted it (and in the ready email).
- One use; `used_at` is set by the exchange. `rotate` also sets `used_at` on
  every live token, which is how "ended" appears in `token list`.
- 24-hour expiry, `CHECK (expires_at > created_at)` in the schema.
- Bound to `tenant_id` **and** `instance_id`; the exchange compares the
  instance id before consuming the token.
- Rotate after a rebuild, a suspected leak, or an expiry. The token is the
  machine-side seed badge — the `{token, instance_id}` exchange above and the
  rebuild seal — never a first-visit link: since B-once (ODL-925) the ready
  email names the tokenless `/first-visit` and the seed carries the sign-in
  verifier, not a plaintext password.

Mint, inspect, rotate (run as the `odile` user or root; the DB is the same one
`app.py` uses):

```sh
/usr/bin/python3 /opt/odile/seed/seed.py token issue  --tenant odl-7f3a2c
/usr/bin/python3 /opt/odile/seed/seed.py token list   --tenant odl-7f3a2c
/usr/bin/python3 /opt/odile/seed/seed.py token rotate --tenant odl-7f3a2c --dry-run
/usr/bin/python3 /opt/odile/seed/seed.py token rotate --tenant odl-7f3a2c
```

`issue` prints the token once, last line, and a note on stderr:

```
tenant:   odl-7f3a2c
instance: srv-…
expires:  2026-11-07T12:00:00Z
token:    <64 hex>
```

`issue` refuses a tenant with no `server_id` unless `--instance` is given — a
token that is not bound to an instance is not a seed token. `token list` prints
only the first 8 hash characters:

```
hash8     created              expires              state    instance
d116232c  2026-11-06T12:00:00Z 2026-11-07T12:00:00Z ended    srv-…
7718abf3  2026-11-06T12:00:00Z 2026-11-07T12:00:00Z live     srv-…
```

`rotate --dry-run` prints how many live tokens would end and changes nothing.

On a tenant that owns its own inference key (§2a) both mint commands carry that
key: `issue` and `rotate` re-bind the raw key waiting in the handoff to the
token they print, so the seed it buys still carries the tenant's own key and
its `spendLimit`, and the output names the key (`key: odile-<slug> sk-…****`).
When no raw key waits — the machine already exchanged it, so HQ holds only the
label and first characters — nothing can be re-bound, and both refuse
`409 key_left_hq` **before** they end a live token or write a ledger row:

```
seed: key_left_hq: no raw inference key waits for odl-7f3a2c: its key sk-…****
is recorded, but the machine already exchanged it, so a token minted here could
only seed the config's shared key; run `odilectl provision odl-7f3a2c --apply`
to mint a replacement (the machine must be installed again), then use the token
it prints
```

`odilectl provision` is the one command that can mint a replacement, because
the provider's management credential lives in `odilectl`, not in this service.
A tenant with no key record — the bench and manual shape — is unchanged, and a
`--dry-run` answers the same refusal rather than promising a token the real run
would refuse.

### Where the ledger lives

`seed_tokens` is an additive table created idempotently by `seed.py`, in the
same SQLite file as `tenants` (`/var/lib/odile/waitlist.db`). It is separate
from `claims` on purpose: a claim token opens the claim page, a setup token
seeds a machine, and neither may be redeemed as the other. Schema v2's
`tenants.setup_token_hash` is a single hash with no expiry or `used_at`, so it
cannot express single-use plus expiry; it stays reserved for the invite-stage
token. If a later card consolidates the two, move the ledger — do not fork it.

## 2a. The inference key — issue, fund, zero, revoke (ODL-242)

Every instance runs inference on **its own** NEAR AI key. There is no meter, no
proxy and no per-request ledger in the path: the machine calls
`https://cloud-api.near.ai/v1` directly with the key in `/etc/odile/key.env`
(0600 root), and the cap is the provider's per-key `spendLimit`, set when the key
is minted (`docs/product/SPIKE-near-key-api.md` §3.1, §7). This section is the
operator's part: what HQ holds, what it must not, and the four moments.

### The one config switch

The mint needs the account's management credential — a rotating session
credential, not the inference key. In `/root/.odile/config.yaml` (0600):

```yaml
near_account: /root/.odile/near-account.json   # the switch: without it, no mint
near_workspace_id: 220b244c-…                  # the org's `default` workspace
near_org_id: dedd2da9-…                        # for `odilectl keys --check`
near_spend_limit_usd: 10                       # A2's envelope (t_ad1783c4)
seed_keys: /var/lib/odile/seed-keys.json       # must match ODILE_SEED_KEYS
```

`/root/.odile/near-account.json` is 0600 and holds `user_agent`,
`access_token`, `refresh_token` and `refreshed_at`. **The user agent is part of
the credential**: the console's refresh route answers `401 Failed to refresh
token` for a different one. `odilectl` refreshes on a `401`, writes the rotated
pair to that file *before* using it, and refuses a group- or world-readable
file. Every refresh rotates the refresh token; a human console session holding
the same one is invalidated, so keep one holder (the control plane).

Without `near_account` nothing is minted and the seed carries the config's
shared `near_api_key` — alpha.0's manual path and the bench/sim shape. That is
one line, never a default, so a host with no credential cannot mint by accident.
It reaches only a tenant with **no** key record: a tenant that already owns a key
cannot be put back on the shared one. `odilectl provision` on such a tenant
refuses **before** the order — `exit 4`, zero `POST …/create` calls:

> provision: odl-keyc owns the NEAR AI key sk-…**** (odile-odl-keyc), but this
> config has no `near_account`, so this run could neither re-bind nor replace it;
> restore the switch or destroy the tenant first

A token minted behind its back still exchanges to `503 no_inference_key`.

### 1. Issue — at provision, before the order

```sh
odilectl provision odl-7f3a2c --key ~/.ssh/ada.pub --apply
```

The command mints `POST /v1/workspaces/<workspace>/api-keys` with
`{"name": "odile-odl-7f3a2c", "spendLimit": {"amount": 10000000000, "currency": "USD"}}`
**before** `provider.create`, so a provider refusal leaves no paid machine
without a key. A rebuild (a `destroyed` row reopened) mints a new key. A second
run on a *live* machine re-issues the setup token without ordering a machine,
and what that costs depends on where the raw key is: if it still waits in the
handoff, the same key is re-bound to the new token and nothing is minted; if the
machine already exchanged it, HQ holds no copy, so the run mints a new key —
`keys.issue` revokes the old one at the provider first and the report says the
live machine must be installed again with the new token.

A tenant with a key record never falls back to the config's shared key, on any
path that mints a token:

| Path | Raw key still waits | Raw key already left HQ |
|---|---|---|
| `odilectl provision <slug> --apply` | the same key is re-bound to the new token; nothing minted | a new key is minted (the old one revoked at the provider); install the machine again |
| `seed.py token rotate` / `token issue` | the same key is re-bound to the token just printed; an earlier live token for the tenant then answers `503 no_inference_key` (it no longer owns the key) | refused `409 key_left_hq`, nothing minted, no live token ended; run `odilectl provision` |
| the exchange (`POST /seed`) | the seed carries that key; the entry is removed | refused `503 no_inference_key`, token unspent; run `odilectl provision` |

The exchange line is the last guard: a token minted behind these commands' back
(a hand-edited ledger row) still cannot put the shared key on a machine that
owns one.

What HQ keeps — the account record, one row per key, written once:

```sh
sqlite3 /var/lib/odile/waitlist.db \
  "select key_id, slug, label, key_prefix, spend_limit_nano, state, instance_id
     from tenant_keys order by issued_at;"
# key_id=…  slug=odl-7f3a2c  label=odile-odl-7f3a2c  key_prefix=sk-…****
# spend_limit_nano=10000000000  state=issued  instance_id=srv-…
```

and what the command reports back:

```sh
odilectl keys odl-7f3a2c            # the record only, offline
odilectl keys odl-7f3a2c --check    # plus the provider's usage and the balance
```

The label is `odile-<slug>` (no random suffix: destroy must be able to derive it
from what HQ holds). The prefix is the provider's own masked `key_prefix`
(`sk-…****`) — the first characters, never the key.

The **raw** key goes into the seed once, through a second one-shot handoff:
`odilectl provision` writes it to `/var/lib/odile/seed-keys.json` (0600), bound
to the setup token's SHA-256. The exchange that spends the token hands the key
over and removes the entry in the same exchange. Exactly three paths remove an
entry — that redeem, the next `provision` (which rewrites it), and destroy — so
an ordered machine that is never installed keeps its raw key at HQ until one of
them runs. A key bound to another token is not handed over; a seed with no key
anywhere refuses `503 no_inference_key` **without** spending the token.

### 2. Fund — alpha.0 has no plan price and no monthly credit

Savio buys credit on the account in the console (Stripe or crypto — the only
console-only operation, SPIKE §4); the key draws on the account's shared pool.
There is no code path that moves money. The public sentence is
`docs/CLAIMS.md` §1 Money and place ("the key's prepaid credit is the
allowance"); this runbook coins none.

### 3. Zero — the provider refuses, the machine keeps running

Two refusals, both from the provider, both `402`:

| The key's `spendLimit` reached | The org has no credit |
|---|---|
| `{"error":{"message":"API key spend limit exceeded. Spent: $x, Limit: $y","type":"api_key_limit_exceeded"}}` | `{"error":{"message":"No spending limit configured. Please contact support to set up credits.","type":"no_limit_configured"}}` |

`odilectl keys <slug> --check` derives the same state from the provider's own
numbers (`at_limit`, `no_credit`, `ok`) and prints one sentence; it stores
nothing. The check is **post-charge**: the request admitted while usage is under
the limit is billed in full, so the last admitted request can cross the limit by
up to its own cost (measured at `2,180` nano-USD over a nominal `$0.05`, SPIKE
§6–§7). Keep the last request small; do not expect an exact stop.

The user sees the provider's message through the agent, and the machine and its
cron jobs keep running — inference stops, nothing else does.

### 4. Revoke — destroy, then the old key cannot spend

```sh
odilectl destroy odl-7f3a2c --export ~/odl-7f3a2c.tar.gz --apply
```

`destroy` revokes the key before it releases the machine (the plan's
`key.revoke` step, after the DNS delete): it lists the workspace's keys
(`GET /v1/workspaces/<workspace>/api-keys`), finds the one whose `name` **and**
`key_prefix` match the record, and `DELETE`s that id (`204`). The record is
marked `revoked` with the reason, and the waiting raw key (if any) is removed
from the handoff. A second destroy converges: a key the provider no longer lists
is recorded as revoked without another call. A host with no `near_account` says
`not revoked (no near_account in the config)` and marks nothing.

A rebuilt machine takes a new key (issue, above), and the old machine's key
answers `401 invalid_api_key` at its next call — revoke is immediate, with no
grace period.

### Measured 2026-11-22 (this host, the live account; first run)

- **Issue, twice.** Two `odilectl provision --apply` runs on a scratch root,
  against a recorded machine provider and the live management API: labels
  `odile-odl-evida` (`sk-635****`) and `odile-odl-evida2` (`sk-b01****`), each
  `spendLimit` 10 000 000 000 nano (`$10`), two different key ids. The real
  seed service signed both seeds; each carried its own key and neither carried
  the other's; the installer's own `ensure_key_env` wrote each scratch
  `/etc/odile/key.env` at 0600 and the file matched its seed byte for byte;
  `seed-keys.json` was `{}` after both exchanges, and the state database
  contained no raw key.
- **The wall, live.** A key minted with `$0.001` reached
  `402 {"message":"API key spend limit exceeded. Spent: $0.001011, Limit: $0.001",
  "type":"api_key_limit_exceeded"}`; per-key `usage` was `1,011,000` nano (the
  post-charge overshoot: `11,000` nano over the nominal cap). `hermes chat
  --oneshot` on that key printed the provider's sentence verbatim plus its
  billing copy and an "Out of credits — Add credits with Custom" panel.
- **The machine kept running.** A no-agent cron job (the tenant's watchdog
  shape) fired on schedule — `Last run … ok`, `Dispatch: on time` — while the
  chat turn was refused, and fired again the next minute.
- **The other refusal.** `no_limit_configured` cannot be produced on a funded
  org, so a scratch Hermes pointed at a local server replaying the provider's
  *recorded* `402` body (`raw/06-chat-no-credit.json`) printed `HTTP 402: No
  spending limit configured. Please contact support to set up credits.` with the
  same billing copy.
- **Revoke.** `DELETE …/api-keys/<id>` answered `204`; the list no longer named
  the key; the old key answered `401 invalid_api_key` on
  `chat/completions`. Two destroys resolved each id from the list call by
  `name` + `key_prefix` and left the handoff empty.
- **Re-issue, both shapes** (a later run against the same account). On a live
  machine, `provision` mints a new setup token without ordering. With the raw
  key still waiting (`odl-reisb`), nothing was minted: the entry was re-bound
  to the new token, that token's seed carried the same `sk-485****`, and the
  replaced token answered `410 used`. With the key already exchanged
  (`odl-reisa`), HQ had no copy: the run minted `sk-6ca****`, the old
  `sk-0b5****` vanished from the list call and answered `401 invalid_api_key`,
  and the new token's seed carried `sk-6ca****`. Neither seed carried the
  config's `sk-fed…` fallback; both destroys resolved from the list call
  (`204`), the keys then answered `401`, and the handoff ended `{}`.
- **Re-issue by rotation, both shapes.** `seed.py token rotate` on the same
  live account (recorded machine provider, real seed service): with the raw key
  still waiting (`odl-rotd`), nothing was minted — the output named the key
  (`key: odile-odl-rotd sk-370**** (re-bound to this token)`), the handoff
  moved to the printed token's hash, that token's seed carried `sk-370****` and
  not the shared fallback, and the token rotate ended answered `410 used`. With
  the key already exchanged (`odl-rotc`), `rotate` and `issue` both answered
  `exit 2` and `key_left_hq: … run odilectl provision odl-rotc --apply`, the
  ledger was byte-identical before and after, and a token row written behind
  their back still exchanged to `503 no_inference_key` (no shared key in the
  body) with the row left `live`. `odilectl provision` then minted `sk-4c7****`
  (`state: reissued`), the old `sk-3d6****` answered `401 invalid_api_key`, and
  the new token's seed carried `sk-4c7****`. Both destroys resolved from the
  list call (`204` → `401`), and the handoff ended `{}` with 0 keys left.

- **The §6a re-arm, both shapes** (the card's fixtures: the real seed service,
  a recorded machine provider; `probe6a.py`). *A tenant that owns its key*
  (`odl-keya`, the shape every `near_account`-configured provision leaves): the
  first exchange answered
  `200` with the instance's own key and emptied the handoff; un-ending that
  token's row (`used_at = NULL`, expiry +30 days) made it `live` again, and the
  reinstall's exchange answered

  ```
  503 {"error":"odl-keya owns its own NEAR AI key, but no raw key waits for
  this token; run `odilectl provision odl-keya --apply` again (the token is not
  spent) and redeem the token it prints","reason":"no_inference_key"}
  ```

  with the row still **unspent**. `provision --apply` then reported

  ```
  "state": "reissued", "key_prefix": "sk-…****"
  "reason": "it replaces sk-…****, which was revoked at the provider; the live
  machine must be installed again with the new setup token to pick the new key
  up"
  ```

  with one provider `DELETE` recorded for the old key, and the new token's seed
  carried the new key only (the old one and the shared fallback both `False`;
  handoff `{}`). *A tenant with no key record* (`odl-keyb`, the bench/manual
  shape): the same reset replayed the seed, which carried the config's shared
  key. §6a now says which repair applies.
- **The `near_account` switch refuses a keyed tenant before the order.**
  `provision` with the switch removed on a tenant that owns a key exits `4`
  with the message quoted in §2a above and made **zero**
  `POST …/create` calls.

Values differ run to run: a second run of the probes above minted
`sk-143****`/`sk-f50****` and reached `Spent: $0.0010209`; the shapes were
identical.

## 3. HQ setup (one time)

Run as root on `odile.fyi`. Steps 1–2 (the keys and the seed config) are the
one-time prep the deploy assumes. Steps 3–4 (the unit and the route) are
committed in `deploy/seed/` and applied by `./scripts/deploy.sh`; [`deploy.md`](deploy.md)
§3 is the deploy section, and the commands here remain the manual fallback and
the record of what the deploy does.

1. **Two keys, one chain** (Ed25519; ODL-514). The key that signs seeds is no
   longer the key that signs releases:

   | Key | Where it lives | What it signs |
   |---|---|---|
   | release key | CI-held; never on this box | the installer, `manifest.json`, `release.json`, and the seed certificate |
   | seed key | here, `/root/.odile/seed-signing.pem` (0600, root) | every tenant seed |

   The release public half is `installer/odile-signing-key.pub`; the key being
   retired ships beside it as `installer/odile-signing-key.prev.pub` for one
   release. The seed public half is `deploy/seed/seed-key.pub`, and
   `deploy/seed/seed-key.crt` is the release key's Ed25519 signature over that
   public key's bytes. Both are public and committed.

   **The seed key** is created by the deploy, once, when it is absent —
   `deploy/seed/deploy_seed.py` calls `ensure_seed_key`, writes the key 0600
   root and its public half to `deploy/seed/seed-key.pub`. It never replaces a
   key that exists. By hand, the same thing:

   ```sh
   /usr/bin/python3 /opt/odile/seed/seed.py keygen --out /root/.odile/seed-signing.pem
   # key:         /root/.odile/seed-signing.pem (0600)
   # public:      /root/.odile/seed-signing.pem.pub (0644)
   # fingerprint: sha256:…
   ```

   **The certificate** is cut in the release workflow (ODL-517) by
   `make seed-cert`, signed with the release key the CI signing backend holds. A
   freshly generated seed key has no certificate until then, and the deploy
   refuses to install the service on a key whose certificate does not verify
   (`error: deploy/seed/seed-key.crt does not verify against
   installer/odile-signing-key.pub`). That refusal is the safety property: a
   service that signs seeds nobody can verify is worse than a service that does
   not start.

   The release key is CI-held and never lands on this box (ODL-515 adds the
   signer seam, ODL-517 wires it). It is an **operator signature — provenance,
   not a hardware measurement** (CLAIMS §3, gap 1).

### 3a. The signing ceremony

Signing runs in the release workflow (ODL-517); no release key lives on this
box and no human signs a release by hand. The key is held by the CI signing
backend — the backend is chosen on `t_54b8f354`; Security recommends Cloud KMS
Ed25519 via OIDC, with a non-exportable key. ODL-515 adds the `SIGNER=` seam
and re-cuts this paragraph when the backend lands; ODL-517 runs it. The signing
order in the workflow is:

```sh
make release-sign FILE=manifest.json
make release-sign FILE=release.json
make release-sign FILE=installer/odile_install.py
make seed-cert    FILE=deploy/seed/seed-key.pub
make pin-sign     # ODL-515: the measurement pin
```

`release-sign` signs one file; `seed-cert` certifies the seed public key. The
targets take two forms of signer:

- `KEY=<path>` — a file key, the form a hand-run or a test uses. A `KEY=` that
  resolves under `/root` is refused: *the key that signs releases never lives
  on the HQ box*.
- `SIGNER=<command>` — the CI form, added by ODL-515. The release workflow
  passes the backend's signer command here, so the key is never a file on any
  machine. Until ODL-515 lands, `KEY=` is the only implemented form.

Each `release-sign` prints the file's `sha256sum` and the base64 signature
*before* it writes `<FILE>.sig`, and verifies it against
`installer/odile-signing-key.pub` (override with `PUBKEY=` while a new key is
being cut). `seed-cert` writes the 64-byte certificate to
`deploy/seed/seed-key.crt` and copies the certified public key to
`deploy/seed/seed-key.pub`; a second run over the same key produces identical
bytes (Ed25519 is deterministic).

The workflow commits the result: `*.sig`, `deploy/seed/seed-key.crt` and
`deploy/seed/seed-key.pub`. Then deploy, which checks the chain before it
starts the service:

```sh
./scripts/deploy.sh
```

**Moving from the file key to the CI key** is the same ceremony, one file
different: the old public half moves to
`installer/odile-signing-key.prev.pub`, the new one is written to
`installer/odile-signing-key.pub`, and the sequence above runs through the CI
signer. Seeds served during the cut keep verifying because the first boot and
the installer both accept a certificate signed by the current key **or** the
retiring one, and the installer prints which one verified. `.prev.pub` ships for one release and is then
removed. The seed key itself only changes if the seed certificate is re-cut — a
new seed key without a new certificate is a deploy refusal, not a silent break.

The recovery kit carries the certificate beside both public halves — the
release key and the seed key — each labelled, so the kit stays an anchor
whichever key signed.

Verification, by hand, at any point:

```sh
$ openssl dgst -verify installer/odile-signing-key.pub \
      -signature deploy/seed/seed-key.crt deploy/seed/seed-key.pub
Verified OK
$ sha256sum deploy/seed/seed-key.pub deploy/seed/seed-key.crt
```

2. **Seed config** (root-only). The inference key and the relay credential come
   from the HQ secret store (`/root/.odile/`, mode 0600 — AGENTS.md). `{slug}`
   is substituted per tenant.

   ```sh
   umask 077
   cat > /root/.odile/seed-config.json <<'JSON'
   {
     "near_api_key": "…",
     "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214",
     "support_public_key": "ssh-ed25519 AAAA… support@odile.fyi",
     "backup_repo_url": "sftp:odile-backup@backup.odile.fyi:/tenants/{slug}",
     "hermes_version": "2026.11.1",
     "mail_relay": {"host": "mail.odile.fyi", "port": 587,
                    "username": "{slug}@mail.odile.fyi", "secret": "…",
                    "tls_ca": "-----BEGIN CERTIFICATE-----\n…\n-----END CERTIFICATE-----\n"}
   }
   JSON
   chmod 600 /root/.odile/seed-config.json
   ```

   The service refuses to start on a config or key that is group- or
   world-readable, so a bad `umask` fails loudly instead of leaking the NEAR key.

   **The host is `mail.odile.fyi`** (ODL-469). The live config named
   `smtp.mail.odile.fyi` until 22 November 2026; that name is NXDOMAIN, and the
   submission host is `mail.odile.fyi` (the same machine, port 587). `tls_ca` is
   that host's own certificate — it is self-signed, so `openssl s_client` is
   where the PEM comes from, not a public bundle:

   ```sh
   openssl s_client -connect mail.odile.fyi:587 -starttls smtp \
     -servername mail.odile.fyi </dev/null 2>/dev/null |
     openssl x509 > /tmp/mail-ca.pem
   /usr/bin/python3 - <<'PY'   # inline the PEM into the 0600 config
   import json, pathlib
   path = pathlib.Path("/root/.odile/seed-config.json")
   config = json.loads(path.read_text())
   config["mail_relay"]["host"] = "mail.odile.fyi"
   config["mail_relay"]["tls_ca"] = pathlib.Path("/tmp/mail-ca.pem").read_text()
   path.write_text(json.dumps(config, indent=2) + "\n")
   PY
   ```

   The service **requires** `mail_relay.tls_ca` and refuses a config without
   it (or with something that is not a PEM): a seed minted without the CA is a
   tenant whose brief silently cannot send. Make the edit with a `.bak` beside
   the file, and restart the unit so `LoadCredential=` hands the service the new
   copy.

3. **Unit** — `/etc/systemd/system/odile-seed.service`, committed at
   `deploy/seed/odile-seed.service`; `./scripts/deploy.sh` installs it. It runs as `odile`
   because it parses internet input; `LoadCredential=` hands it the two
   root-owned files without a copy in a home directory.

   ```ini
   [Unit]
   Description=Odile seed service (one-time token -> signed tenant config)
   After=network-online.target
   Wants=network-online.target

   [Service]
   Type=simple
   User=odile
   Group=odile
   WorkingDirectory=/opt/odile
   StateDirectory=odile
   StateDirectoryMode=0700
   Environment=ODILE_DB=/var/lib/odile/waitlist.db
   Environment=ODILE_SEED_BIND=127.0.0.1
   Environment=ODILE_SEED_PORT=8081
   Environment=PYTHONUNBUFFERED=1
   LoadCredential=seed-config:/root/.odile/seed-config.json
   LoadCredential=seed-key:/root/.odile/seed-signing.pem
   ExecStart=/usr/bin/python3 /opt/odile/seed/seed.py serve
   Restart=always
   RestartSec=2
   NoNewPrivileges=yes
   ProtectSystem=strict
   ProtectHome=yes
   PrivateTmp=yes
   RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
   RestrictNamespaces=yes
   LockPersonality=yes
   StandardOutput=journal
   StandardError=journal

   [Install]
   WantedBy=multi-user.target
   ```

   ```sh
   systemctl daemon-reload
   systemctl enable --now odile-seed
   curl -fsS http://127.0.0.1:8081/health     # ok
   ```

   Run it as `odile`, the same user as `app.py`: both open the same SQLite
   file and its WAL sidecars, and two different users on one WAL database is a
   permission bug waiting for the first concurrent write.

   `LoadCredential=` is what lets an unprivileged service use the seed key:
   `/root` is 0700, so `odile` cannot read `/root/.odile/seed-signing.pem`
   itself. Do **not** add `Environment=ODILE_SEED_SIGNING_KEY=…` to the unit —
   the variable wins over the credential, and the service would fail on a file
   it cannot read. Keep the variable for a hand-run `serve` as root (and for the
   rehearsal in §5), where it names the same key:

   ```sh
   ODILE_SEED_SIGNING_KEY=/root/.odile/seed-signing.pem \
     /usr/bin/python3 /opt/odile/seed/seed.py serve
   ```

   The service loads one key and one certificate: the seed key above and
   `deploy/seed/seed-key.crt` (from the tree it runs in). It verifies the
   certificate against `installer/odile-signing-key.pub` at start and refuses
   to boot when the pair does not hang together, printing the ceremony step in
   the error. The release key is not loaded by this unit at all.

4. **Caddy route** — committed at `deploy/seed/odile-seed.caddy`; `./scripts/deploy.sh`
   splices it between `# BEGIN odile-seed` and `# END odile-seed`.
   `admin off`, so a change is a restart. In the
   `odile.fyi` site block, replace the bare `reverse_proxy 127.0.0.1:8080`
   with two handlers so `/seed` and only `/seed` reaches the seed service;
   keep `header` and `log` as they are.

   ```caddyfile
   odile.fyi {
       encode zstd gzip

       header {
           Server odile
           Strict-Transport-Security "max-age=31536000; includeSubDomains"
       }

       log {
           output discard
       }

       @seed path /seed
       handle @seed {
           reverse_proxy 127.0.0.1:8081
       }

       handle {
           reverse_proxy 127.0.0.1:8080
       }
   }
   ```

   ```sh
   caddy validate --config /etc/caddy/Caddyfile
   systemctl restart caddy
   curl -s -o /dev/null -w 'GET /seed -> %{http_code}\n' https://odile.fyi/seed   # 405
   curl -s -o /dev/null -w 'GET /     -> %{http_code}\n' https://odile.fyi/        # 200
   ```

   `GET /seed` is 405 by design: the exchange is a POST so the token never
   lands in a URL.

## 4. Installer side (the contract ODL-203 implements)

The installer holds `TOKEN` (from the ready email) and `INSTANCE_ID` (the
machine's own Servury id, readable from the metadata service). It verifies the
response before parsing it, and caches the verified bytes so a re-run is
idempotent.

```sh
umask 077
curl -sS --fail-with-body -X POST https://odile.fyi/seed \
  -H 'Content-Type: application/json' \
  -d "{\"token\":\"$TOKEN\",\"instance_id\":\"$INSTANCE_ID\"}" \
  -D /run/odile-seed.headers -o /run/odile-seed.json

SIG=$(awk 'tolower($1) == "x-odile-signature:" { sub(/^ed25519=/, "", $2); print $2 }' \
        /run/odile-seed.headers | tr -d '\r')
printf '%s' "$SIG" | base64 -d > /run/odile-seed.sig

# 1. the certificate inside the body: the release key's signature over the seed key
/usr/bin/python3 - <<'PY'
import base64, json
seed = json.load(open("/run/odile-seed.json"))
open("/run/odile-seed-key.pub", "w").write(seed["signing_key"])
open("/run/odile-seed-key.crt", "wb").write(base64.b64decode(seed["signing_key_cert"]))
PY
openssl dgst -verify odile-signing-key.pub \
  -signature /run/odile-seed-key.crt /run/odile-seed-key.pub
# Verified OK

# 2. the body: the certified seed key
openssl dgst -verify /run/odile-seed-key.pub \
  -signature /run/odile-seed.sig /run/odile-seed.json
# Verified OK

install -m 0600 /run/odile-seed.json /etc/odile/seed.json
rm -f /run/odile-seed.headers /run/odile-seed.json /run/odile-seed.sig \
      /run/odile-seed-key.pub /run/odile-seed-key.crt
```

`odile-signing-key.pub` is the file shipped beside the installer; it is the
kit's `signing_public_key` and the key that signed the installer itself. The
seed body is signed by the *seed* key (a different key), which the body carries
together with `signing_key_sha256` (the SHA-256 of that public key's file bytes)
and `signing_key_cert` (the release key's signature over them). The installer
walks that chain and prints the release key that certified the seed key. A seed
issued before ODL-514 carries none of the three and is checked against the
release key directly — the old shape still verifies. (The installer writes no
copy under `/etc/odile` — it holds the kit's PEM for the run and caches only
the seed and its signature.)

`seed.py verify` is the same check with a friendlier exit code:

```sh
/usr/bin/python3 /opt/odile/seed/seed.py verify \
  --pubkey odile-signing-key.pub --sig "$SIG" --body /etc/odile/seed.json
# signature: OK (certified by …/odile-signing-key.pub)   (exit 0)
# signature: BAD (...) and exit 1 otherwise
```

Rules the installer must keep:

- **Verify before parse, every run**, including a cached `/etc/odile/seed.json`.
  The signature covers the exact bytes; a one-byte edit fails.
- **Cache at `/etc/odile/seed.json`, mode 0600.** A second run reads the cache
  and skips the exchange; the token is already spent. `--refresh` means mint a
  new token with `rotate`, then exchange.
- **Never print the seed.** It carries the NEAR key and the mail relay secret.
- The signature is Odile's operator key, not a hardware measurement. Say so if
  the installer prints provenance.

## 5. Rehearse the four exchanges

This is the whole DoD on a throwaway database, with the real service, the real
signature check and the real refusals. The rehearsal mints a throwaway seed key
*and* a throwaway release key, because the service refuses to start unless the
release key certifies the seed key (ODL-514): at HQ the seed key lives at
`/root/.odile/seed-signing.pem` and the release key is CI-held and never lands
on this machine. `ODILE_SEED_SIGNING_KEY`, `ODILE_SEED_CERT` and
`ODILE_SEED_RELEASE_PUBKEY` are how a hand-run service names them. Run it from
the repo root; it needs `/usr/bin/python3`, `openssl`, `curl` and a free port
(18081 here).

```sh
set -eu
T=$(mktemp -d)
export ODILE_DB="$T/waitlist.db"
export ODILE_SEED_CONFIG="$T/seed-config.json"
export ODILE_SEED_SIGNING_KEY="$T/seed-signing.pem"
export ODILE_SEED_CERT="$T/seed-key.crt"
export ODILE_SEED_RELEASE_PUBKEY="$T/release-signing.pub"
export ODILE_SEED_PORT=18081
export ODILE_SEED_BIND=127.0.0.1
umask 077

/usr/bin/python3 seed/seed.py keygen
# the release key, and its certificate over the seed public key (ODL-514)
openssl genpkey -algorithm ED25519 -out "$T/release-signing.pem"
openssl pkey -in "$T/release-signing.pem" -pubout -out "$T/release-signing.pub"
openssl dgst -sign "$T/release-signing.pem" -out "$ODILE_SEED_CERT" \
  "$ODILE_SEED_SIGNING_KEY.pub"
chmod 644 "$ODILE_SEED_CERT"
cat > "$ODILE_SEED_CONFIG" <<'JSON'
{
  "near_api_key": "near-rehearsal-key",
  "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214",
  "support_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIREHEARSAL support@odile.fyi",
  "backup_repo_url": "sftp:odile-backup@backup.odile.fyi:/tenants/{slug}",
  "hermes_version": "2026.11.1",
  "mail_relay": {"host": "mail.odile.fyi", "port": 587,
                 "username": "{slug}@mail.odile.fyi", "secret": "rehearsal-relay",
                 "tls_ca": "-----BEGIN CERTIFICATE-----\nREHEARSAL\n-----END CERTIFICATE-----\n"}
}
JSON
/usr/bin/python3 seed/seed.py init
/usr/bin/python3 - "$ODILE_DB" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
for slug, server in (("odl-alpha", "srv-alpha"), ("odl-beta", "srv-beta")):
    con.execute("INSERT INTO tenants (slug, email, server_id, created_at) VALUES (?, ?, ?, ?)",
                (slug, slug + "@example.com", server, "2026-11-06T12:00:00Z"))
con.commit()
PY
/usr/bin/python3 seed/seed.py serve > "$T/serve.log" 2>&1 &
SERVE_PID=$!
trap 'kill $SERVE_PID 2>/dev/null || true; wait $SERVE_PID 2>/dev/null || true; rm -rf "$T"' EXIT
for _ in $(seq 1 100); do
  curl -fsS "http://127.0.0.1:$ODILE_SEED_PORT/health" >/dev/null 2>&1 && break
  sleep 0.05
done

ask() {  # ask <token> <instance> <outfile> -> "<code> <body>"
  code=$(curl -sS -o "$3" -D "$3.headers" -w '%{http_code}' \
    -X POST "http://127.0.0.1:$ODILE_SEED_PORT/seed" \
    -H 'Content-Type: application/json' \
    -d "{\"token\":\"$1\",\"instance_id\":\"$2\"}")
  printf '%s %s\n' "$code" "$(cat "$3")"
}

TOKEN=$(/usr/bin/python3 seed/seed.py token issue --tenant odl-alpha | awk '/^token:/{print $2}')
echo "1. valid        -> $(ask "$TOKEN" srv-alpha "$T/valid.json")"
echo "2. replay       -> $(ask "$TOKEN" srv-alpha "$T/replay.json")"

EXPIRED=$(/usr/bin/python3 seed/seed.py token issue --tenant odl-alpha | awk '/^token:/{print $2}')
/usr/bin/python3 - "$ODILE_DB" "$EXPIRED" <<'PY'
import hashlib, sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("UPDATE seed_tokens SET created_at = '2026-11-04T12:00:00Z',"
            " expires_at = '2026-11-05T12:00:00Z' WHERE token_hash = ?",
            (hashlib.sha256(sys.argv[2].encode()).hexdigest(),))
con.commit()
PY
echo "3. expired      -> $(ask "$EXPIRED" srv-alpha "$T/expired.json")"

OTHER=$(/usr/bin/python3 seed/seed.py token issue --tenant odl-beta | awk '/^token:/{print $2}')
echo "4. wrong tenant -> $(ask "$OTHER" srv-alpha "$T/wrong.json")"

SIG=$(awk 'tolower($1) == "x-odile-signature:" { sub(/^ed25519=/, "", $2); print $2 }' \
        "$T/valid.json.headers" | tr -d '\r')
/usr/bin/python3 seed/seed.py verify --pubkey "$ODILE_SEED_RELEASE_PUBKEY" \
  --sig "$SIG" --body "$T/valid.json"
# signature: OK (certified by …/release-signing.pub)
printf '%s' "$SIG" | base64 -d > "$T/valid.sig"
# the body is signed by the seed key the certificate names
/usr/bin/python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); open(sys.argv[2],"w").write(s["signing_key"])' \
  "$T/valid.json" "$T/seed.pub"
openssl dgst -verify "$T/seed.pub" -signature "$T/valid.sig" "$T/valid.json"
# Verified OK
```

Expected shapes, all observed on the build box:

```
1. valid        -> 200 {"backup_repo_url":"sftp:…/odl-alpha",…,"slug":"odl-alpha"}
2. replay       -> 410 {"error":"token already used","reason":"used"}
3. expired      -> 410 {"error":"token expired","reason":"expired"}
4. wrong tenant -> 403 {"error":"token is bound to another instance","reason":"wrong_instance"}
signature: OK (certified by …/release-signing.pub)
Verified OK
```

Also worth checking after a rehearsal (never in production output):

```sh
/usr/bin/python3 - "$ODILE_DB" "$TOKEN" "$T/valid.json" <<'PY'
import hashlib, json, sqlite3, sys
seed = json.load(open(sys.argv[3]))
con = sqlite3.connect(sys.argv[1])
stored = con.execute("SELECT token_hash FROM seed_tokens WHERE token_hash = ?",
                     (hashlib.sha256(sys.argv[2].encode()).hexdigest(),)).fetchone()
raw = json.dumps(seed).lower()
print("stored as sha256:", stored is not None)
print("fields:", sorted(seed))
print("no user key:", all(k not in raw
      for k in ("password", "passphrase", "private key", "luks")))
PY
```

## 6. Failure modes and recovery

| Symptom | Likely cause | Fix |
|---|---|---|
| `410 used` on the first attempt | the installer retried or reused an old token | use the cached `/etc/odile/seed.json`; otherwise `rotate` and re-email |
| `410 used` on a **reinstall** of an image already built | the token baked into that image's command line was spent by its first boot | tenant with no key record: un-end that row (§6a). Tenant that owns a key: the exchange answers `503 no_inference_key` instead (§6a) — `odilectl provision <slug> --apply` mints the replacement key and the token that carries it, and the machine is installed with that token; `rotate` mints a plaintext the sealed command line does not carry |
| `410 expired` | more than 24 h between email and install | `rotate`; the ready email's token is dead by design |
| `403 wrong_instance` | token minted for another instance (rebuild, swap) | `rotate --instance <new id>` |
| `404 unknown_token` | typo, or a token from before a rotation | `token list --tenant <slug>`; rotate |
| `key_left_hq` (CLI, exit 2) | `token issue`/`token rotate` on a tenant whose raw key already left HQ (§2a) | `odilectl provision <slug> --apply`, then install the machine again with the token it prints |
| `502` through Caddy | seed service down or route missing | `systemctl status odile-seed`; `journalctl -u odile-seed`; re-check §3.4 |
| service exits at boot, `chmod 600` in the log | config or key is group/world-readable | `chmod 600` the file named in the message |
| service exits at boot, `field … missing` | incomplete config | fix `seed-config.json`; the message names the field, never its value |
| `500 internal` | OpenSSL missing, key unreadable, DB locked | the journal carries the detail; the client gets no secret |

A refused exchange never consumes the token, so the fix is usually "correct the
request and retry"; only `used`/`expired` need a rotation.

### 6a. Reinstalling a machine re-presents a spent token

`odile-firstboot` reads `odile.token=` from the measured command line and
exchanges it once per fresh install. A machine rebuilt from the same image wipes
`/etc/odile/seed.json`, so it exchanges again — with the same token, because the
plaintext is baked into the image it has just booted. The ledger marked that
token used at the first boot, so the second exchange answers `410 used`. The
release installer says so and offers the one instruction that cannot work here:

> error: seed exchange refused with 410 (used) and no cached seed exists.
> The setup token is single-use; ask Odile for a new one, or restore
> `/etc/odile/seed.json` and `/etc/odile/seed.sig` from the first run.

A token minted by `rotate` goes nowhere near a command line already sealed into
the image, so "a new one" is not available to a built image. `odile-firstboot`
prints `odile-firstboot: fail-closed: seed token used` on the serial console and
exits **0** by design (fail-closed is "not installed", never "failed boot"). The
release-setup run behind it installs nothing and logs `=== rc=1` — and writes its
done marker anyway, carrying `rc=1`, so every later boot prints
`already converged` and the failure is sticky: `--force` is the only re-run
([`demo-public.md`](demo-public.md) §6). The box comes up with the tenant's own
Caddy block only and serves nothing.

Which repair applies depends on one thing: does the tenant own its own NEAR AI
key? Every tenant `odilectl provision` creates on a config with a `near_account`
has one (ODL-242). A config without `near_account` — alpha.0's manual path
(§2a) — mints nothing, so its provisions create the tenant with no key record
and the seed carries the shared `near_api_key`; a bench or manual tenant with no
key record is the same shape.

| The tenant | After the reset, the reinstall's exchange answers | The repair |
|---|---|---|
| **owns a key** (a live `tenant_keys` row) | `503 no_inference_key` — "… owns its own NEAR AI key, but no raw key waits for this token; run `odilectl provision <slug> --apply` again (the token is not spent) …" — and the row stays **unspent** | mint again and install with the new token (below) |
| **no key record** (bench/manual) | `200`; the seed carries the config's shared `near_api_key` (`503` if the config has none) | un-end the row, below |

For a tenant with **no** key record the repair is to un-end the row of the token
that image carries, **before** the reinstall and in the same maintenance window:

```sh
# 1. a copy you can put back. The database is WAL, so a plain cp of the .db
#    alone can miss rows that are committed but still only in the -wal
sudo sqlite3 /var/lib/odile/waitlist.db \
  ".backup '/root/.odile/waitlist.db.bak-$(date -u +%Y%m%dT%H%M%SZ)'"

# 2. the token the image carries, and its row's hash (only the hash is stored)
objcopy -O binary --only-section=.cmdline odile-tenant.efi /tmp/cmdline
TOKEN=$(tr -d '\0' < /tmp/cmdline | tr ' ' '\n' | sed -n 's/^odile.token=//p')
HASH=$(printf '%s' "$TOKEN" | sha256sum | awk '{print $1}')

# 3. clear used_at and push the expiry out; the only rules are later than
#    created_at (the table's CHECK) and later than the install
sudo -u odile sqlite3 /var/lib/odile/waitlist.db \
  "update seed_tokens set used_at = NULL,
     expires_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+30 days')
   where token_hash = '$HASH';"

# 4. read it back: no used_at, the new expiry
sudo -u odile sqlite3 /var/lib/odile/waitlist.db \
  "select substr(token_hash,1,8), used_at, expires_at
     from seed_tokens where token_hash = '$HASH';"
```

`token list --tenant <slug>` shows the same row `live` again. Without the image
in hand the blunt form names the instance instead of the hash:

```sh
sudo -u odile sqlite3 /var/lib/odile/waitlist.db \
  "update seed_tokens set used_at = NULL,
     expires_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+30 days')
   where instance_id = '<servury id>';"
```

That one un-ends **every** token the instance ever held, including the ones
`rotate` and `bind` ended. For a tenant with no key record each still redeems
only this tenant's own seed (§7), so it is not a cross-tenant hole — it is a
wider set of plaintexts that can replay the seed, some of them in old ready
emails. For a tenant that owns a key every un-ended token answers `503`
instead (below), so there the blunt form only leaves rows `live` that seed
nothing. Name the hash when you can.

**A tenant that owns its key: mint again, and install with the new token.** The
reset cannot repair that tenant. Its first boot removed the raw key from the
seed handoff (`take_issued_key`) and HQ keeps no copy, so the un-ended row has
nothing to hand over — the exchange refuses `503 no_inference_key` rather than
seeding the config's shared key, because a machine that owns a key must keep its
own `spendLimit` and its own revoke. The key is minted again:

```sh
odilectl provision <slug> --apply     # a live machine: re-issues, orders nothing
#   inference: odile-… sk-…**** (cap $10.00; the provider's spendLimit)
#   inference: it replaces sk-…****, which was revoked at the provider; the live
#              machine must be installed again with the new setup token to pick
#              the new key up
#   setup token: <64 hex>
```

The run revokes the old key at the provider — the running machine's next
inference call answers `401 invalid_api_key` — and mints the new one with this
instance's `spendLimit`. The token it prints must reach the command line the
machine boots, because the token being exchanged is the one on that line:

- **A per-release UKI** (the production shape): the line is entered in the panel
  ([`image.md`](image.md) §9 step 2), so replace `odile.token=` there and
  reinstall; the boot exchanges the new token and installs with the new key.
- **A UKI with the line baked in**: the disk is sealed to exactly the bytes the
  UKI measures, so rebuild it with a line carrying the new `odile.token=`
  (`sealed-image.sh --cmdline-file FILE`, [`image.md`](image.md) §5,
  "Rebuilding to an existing line") and boot that.

Measured 2026-11-22 on this host with the card's fixtures (`probe6a.py`; the
transcript is in §2a's Measured block): the first exchange answered `200` with
the instance's own key and left the handoff `{}`; after the reset the exchange
answered `503 no_inference_key` with the row still unspent; `provision --apply`
minted a second key and the provider recorded one `DELETE` for the first; the
new token's seed carried the new key only. The same reset on a tenant with no
key record replayed the seed with the config's shared key.

What the reset does and does not move:

- **Copy with `.backup`, not `cp`.** Measured 2026-11-15 on this schema: a row
  a live writer had committed was in `/var/lib/odile/waitlist.db` and absent
  from a plain `cp` of that one file, because WAL keeps it in the `-wal` until
  the next checkpoint; `sqlite3 .backup` carried it. A `cp` is not a backup of
  this database.
- **Run the update as `odile`**, the user that owns `/var/lib/odile` (0700) and
  runs the service. Root writes it too — SQLite gives the `-wal`/`-shm` it
  creates the database file's owner, measured after a `kill -9` — but `odile`
  is the one user the state directory is meant for.
- **Reset and reinstall in one window.** While `used_at` is NULL the
  *still-running* machine's boot-record POST is refused `409 not_redeemed`
  (`record_for_token` requires a spent token). The **log** line says so — on a
  converged boot the console is exactly `odile-firstboot: same` — and the
  machine keeps serving. For a tenant with no key record the reinstall's own
  exchange spends the row again; for a tenant that owns a key the exchange
  refuses `503 no_inference_key` and the row stays unspent, so the reinstall
  that follows `provision` (with the token it printed) leaves the un-ended row
  live and unused — harmless.
- **An expired row does not break a running machine, but it silences the boot
  record.** The exchange installs once; the same token is also the bearer for
  the boot-record POST on every boot, and `record_for_token` answers an expired
  row `410 expired`. That is non-fatal (the console still says `same`), but the
  ledger's boot record (`boot_release`, `first_visit`) stops refreshing;
  `recorded_at` never moves on a replay — it is the first record's stamp, like
  `installed_at` (ODL-218 follow-up). Nothing on the box changes until the next
  reinstall, and a reset re-arms the record along with the token.
- **A replay hands over machine credentials — for a tenant with no key record.**
  That seed carries the mail relay secret, the config's shared NEAR key, and a
  tenant provisioned as a rebuild also gets the seed's rebuild marker —
  `backup.previous_instance`, the dead machine's id, which makes the first
  visit ask for the typed recovery code rather than start a fresh install
  (`docs/runbooks/backup.md` §2.2 — no file field and no paste; the
  `/var/lib/odile/seed-rebuilds.json` password block ODL-937 retired): the
  reset re-arms a machine's credentials, not just its install, and whoever
  holds that image holds the token. A tenant
  that owns its own key is the exception: its exchange refuses
  `503 no_inference_key` (above) and hands over nothing at all until
  `provision` has minted a replacement key.

A machine booted from an image **built with someone else's `bb.iid`** answers
`403 wrong_instance` only while that token is unspent; once the token has been
spent, the exchange answers `410 used` first (`redeem` checks `used_at` before
`instance_id`). The exchange posts the `bb.iid` baked into the image, not the
hardware's id, so staging the same image on a new Servury instance is still this
case — the reset follows the id in the command line (or the token hash), never
the new server id. A rebuild mints a fresh token bound to the new id
(`odilectl provision`, or `token rotate --tenant <slug> --instance <new id>`)
and builds a new line carrying it. For a tenant that owns an inference key whose
raw key has already left HQ, `token rotate` refuses `key_left_hq` (§2a): use
`odilectl provision <slug> --apply`, which mints the replacement key and the
token that carries it, then install the machine with that token.

## 7. Security notes

- **No tenant login credential at HQ.** The ledger holds a hash; the seed holds
  API credentials for inference and mail, plus a *public* support key. No SSH
  private key, passphrase, Webapp password or LUKS key exists here.
- **Token at rest:** SHA-256 of 32 random bytes. A database leak does not yield
  a usable token.
- **Token in transit:** in the POST body over TLS; never a URL, never a query
  string, never logged by this service (no access log), never echoed in a
  response.
- **Binding:** tenant + instance id. A token copied from another tenant's email
  fails with 403 and does not burn.
- **Signing:** Ed25519 over the exact response bytes, from the *seed* key
  `/root/.odile/seed-signing.pem` (0600) — not the release key — handed to the
  unprivileged service via `LoadCredential=`. Each seed carries the seed public
  key, `signing_key_sha256` over its bytes, and `signing_key_cert`, the release
  key's signature over those bytes. The installer verifies the certificate
  against the release public key in the recovery kit (or the key being retired,
  during a rotation) and the body against the certified seed key; it prints
  which key verified. The signature proves the bytes came from Odile, not from
  the host or the network; the certificate is what binds the seed key to the
  release key without putting the release key on this box.
- **Two keys, one chain:** the uid that serves the site can read the seed key
  through the unit's credential directory, and that is all it can read. The
  release key is CI-held; `make release-sign` and `make seed-cert` refuse a
  `KEY=` under `/root`, and the release workflow signs through `SIGNER=`
  (ODL-515) so the key is never a file on this box.
- **File modes enforced:** config and key 0600 (group/world bits refuse boot);
  `/etc/odile/seed.json` 0600; the service binds loopback only.
- **Rotation:** `token rotate` ends every live token for the tenant in one
  transaction, then mints one new token. Do it on rebuild, leak, or expiry. On a
  tenant that owns an inference key (§2a) it re-binds the waiting raw key to the
  new token, or refuses `key_left_hq` when the raw key has already left HQ.

## 8. Rollback and destroy

The service is additive: no schema is dropped, no tenant row is touched.

```sh
systemctl disable --now odile-seed
```

Then edit `/etc/caddy/Caddyfile`. The managed region is
`# BEGIN odile-seed` … `# END odile-seed`, and it carries both routes: deleting
it whole would leave the site with no handler at all. Delete the matcher and the
seed handler, and keep the app's catch-all:

```caddyfile
	handle {
		reverse_proxy 127.0.0.1:8080
	}
```

```sh
systemctl restart caddy
# /seed now falls through to app.py, which answers 404; tokens are inert.
```

`token rotate` invalidates live tokens without stopping anything. Deleting a
tenant's rows is `DELETE FROM seed_tokens WHERE tenant_id = ?` (the table has no
append-only trigger; a token row is operational state, not the event log).

## 9. Handoffs

- **ODL-203 (installer)** implements §4 and needs `odile-signing-key.pub` in the
  release bundle. That PEM is the kit's `signing_public_key`; the seed key is a
  second key, and the kit carries both halves plus the certificate that binds
  them (ODL-514). The certificate check is the one place the installer must not
  improvise.
- **M2 `odilectl rotate-token`** maps to `seed/seed.py token rotate`; `--dry-run`
  is already there.
- **The public signing key is served** at
  `https://odile.fyi/odile-signing-key.pub` (CLAIMS §4.6): `app.py` reads
  `installer/odile-signing-key.pub` from the deployed tree on every request
  (200, `application/x-pem-file`, `Cache-Control: public, max-age=300`), so the
  PEM a stranger fetches is the kit's `signing_public_key`. Writing its
  fingerprint into a user artifact is retired with the recovery file (v3.13):
  the certificate pin is the account page's, fed by the machine's signed
  heartbeat (`facts.tls`).
- **Not in v0:** email delivery of the token, and a web form. The token is
  handed over by the ready email; the seed is fetched by the installer.
  Per-tenant NEAR keys landed with ODL-242 (§2a): one minted key per instance,
  the raw key through the handoff file, the label and first characters in
  `tenant_keys`, and the key revoked at destroy.
