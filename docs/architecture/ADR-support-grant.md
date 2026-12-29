# ADR-012 — Support by grant: the control at the account page, a signed pull to the guest, and what the tester sees

**Status:** Proposed as the S1 answer · 24 December 2026 · Architect · card `t_b135f036`
(ODL-1079). The architecture below is decided and answers S1's three open questions
so the gate can cut the build cards without a second ADR. **Two items are Savio's and
are flagged, not written as approved:** the access-model note in §3.5 (a signed pull
makes Odile's online signing key able to start a grant) and the new Data-handling
sentence in §5 (the grant row's actor and the session times the machine reports).
Both are marked **NOT APPROVED** where they appear.
**Number:** ADR-012. `docs/architecture/` already holds 001–011 (004 is
`ADR-backup.md`, 005 `ADR-upgrades-and-model.md`, 006 `ADR-account-credential.md`,
007 `ADR-007-destroyed-slug.md`, 008 `ADR-008-gateway-single-owner.md`, 009
`ADR-009-machine-pool.md`, 010 `ADR-010-odile-mobile.md`, 011
`ADR-011-hermes-v1.0.0.md`); 012 is free and the file keeps the card's name.
**Answers:** S1's three open questions (`docs/backlog.yaml`, gate `S1`;
`docs/product/ROADMAP-ALPHA0.md` §2.1): (a) where the account-page control lives so
it survives a broken workspace and what channel carries a grant to a guest that holds
no operator key; (b) one support key for the fleet or one per tenant, where its
private half is held, and how it rotates; (c) what the tester sees while a grant is
live — a countdown, the session log, or both.
**Binds:** the `grants` row and a new `grant_reports` store in `app.py`'s schema; the
account page's Support access section (`web/account.html`, `render_account_page`);
the signed document `odile.support-grant.v1`; the new guest route on
`seed/seed.py serve` and its Caddy matcher in `deploy/seed/odile-seed.caddy`; the
guest program `support/odile_support.py` (`odile-support sync`) and a new
`odile-support-sync.timer` in `installer/odile_install.py`; the `docs/CLAIMS.md`
rows listed in §5.
**Related:** `docs/MVP-V0.1.md` §4 capability 14, §6.6 (support, by grant only),
§6.8 (what each party can see), §7 (claims ladder), §12; `docs/product/ROADMAP-ALPHA0.md`
§2.1 (S1); `docs/CLAIMS.md` §1 Access, §1 First run and support, §1 Data handling,
§4.7, §5; `docs/security/CLAIMS-VERDICT-strict.md` A10, §4.7; ADR-006
(`ADR-account-credential.md`: B-once, the D-2 residual, no HQ→guest write path after
provision); `support/odile_support.py`; `verify/verify.py` (`support_row`);
`seed/seed.py` (`build_seed`, `verify_seed_body`); `scripts/heartbeat.py`; the
support runbook `docs/runbooks/support.md` §§1–8; cards ODL-217, ODL-474, ODL-578,
ODL-1079.
**Decision owner:** Architect for the control's location, the channel, the schema, the
key scheme and the view. **Escalated to Savio (access model):** §3.5's note that the
account page's grant is delivered by a key Odile holds, so the user's action is a
gate in Odile's code rather than a proof the machine verifies from the user — and the
Access-row caveat §5 shows goes with that same sign-off. **Escalated to Product
Lead / Savio (copy):** §5's re-cut Data-handling row and privacy inventory.
Nothing here adds a provider, a price, a standing credential, a new secret or an
operator SSH key.
**No code in this card.** Every symbol named below is the contract the build cards
implement; the build cards carry the tests.
**Superseded 2026-12-29 (`t_5bc6fee7`) — the no-JavaScript clauses.** Savio removed
the blanket script ban (chat 2026-12-29 06:00 UTC; `BRAND.md` §Interaction, *Script
is first-party, and the page stands without it*). The no-JavaScript clauses below —
§0 item 4, §2's `/account` bullet, §3.1.1 *Grant form*, §3.3, §4's C-family
rejection, the S1-C4 scope row, exit criterion 7 and §7's last bullet — are superseded
to that rule: a public page may carry same-origin first-party script (`<script src>`,
no inline script, no `on*` attribute, no third-party origin) and every task still
completes with script disabled. The server-rendered view, the 30-second meta refresh
and the CSP posture stand at this cut; a build card that adds script re-cuts the
page's own CSP then. The dated 24 December clause text stays as the record; S1-C4's
scope clause is re-cut in place.

---

## 0. The short answer

1. **The control lives on the account page at HQ** (`https://odile.fyi/account`,
   served by `app.py`), in one Support access section: reason, duration (24 hours
   default, 72 at most on this control), a confirmation that carries the deck's
   handover rows verbatim, **Grant support**, **Revoke**, **End session**. It works
   with the workspace stopped because it never calls the guest: it writes the HQ
   `grants` row and reads the machine's last report.
2. **The channel is a guest-initiated pull of a signed grant.** A root timer on the
   guest (`odile-support-sync.timer`, a fixed 10 s tick) runs `odile-support sync`,
   which POSTs to a new HQ route `https://odile.fyi/tenant/support-grant` when the
   server-directed due time has come — every 30 s while no grant is live and every
   10 s while one is. The request is signed with the guest's existing heartbeat
   Ed25519 key — no new credential. The answer is a JSON document signed with the
   seed signing key the guest already trusts through the release-key certificate
   chain; the guest verifies it, then installs, keeps, closes or ends the same
   `authorized_keys` line and state file `odile-support grant` writes today. It is
   the same direction as the heartbeat and the recovery push: the guest calls HQ;
   HQ never calls the guest.
3. **One fleet support key.** The private half is held by the support operator off
   HQ, never on a tenant and never in the repository or the seed config; the public
   half is in the seed config (for the alpha.0 command) and inside every signed grant
   document (for the channel). Rotation is a new keypair, the new public half in the
   seed config and the next grant documents, revocation of any live grant under the
   old key, and destruction of the old private half after the last grant it authorised
   ends. A per-tenant key is a key store at HQ for a blast radius the grant's own
   time-box already bounds, and the document carries the key, so per-tenant keys can
   be added later without a guest change.
4. **The tester sees both:** a server-rendered countdown (the expiry and the time
   left, refreshed by a 30-second meta refresh while a grant is pending or live, no
   JavaScript) and the session list the machine reports (start, end or open, duration,
   exit), with **End session** on an open session and the post-revoke checklist. The
   machine's `/var/log/odile-support.log` stays the authoritative log.
5. **What proves it:** the HQ `grants` row (reason, start, expiry, actor, revoked_at),
   the machine's own state and log (`event=grant`, `event=reassert`, `event=start`,
   `event=end`, `event=revoke`, `event=expire`), `/verify`'s support-access row, and
   the last report HQ received from the machine (which the account page shows with its
   age).
6. **The one open decision.** A grant the machine accepts because Odile signed it is a
   grant an Odile operator (who can read the signing key or write the row) can cause
   without the user's press; the operator still needs the support private key, which
   the support operator holds, to open a session, and the two are the same small team
   today. Before S1, installing the support key required root on the machine. That is
   a new trust boundary, so §3.5 writes it down and escalates it: Savio accepts it
   (the recommendation, with the mitigations below) or re-cuts S1's exit criterion 1
   to a two-step confirmation on the machine, which keeps the old property and does
   not meet "one action on the account page"; the Access-row caveat (§5) is settled
   in the same sign-off.

---

## 1. The invariants at risk

Written so someone can falsify each one against the code.

- **I1 — default off, no standing credential.** Between grants,
  `/root/.ssh/authorized_keys` holds only the measured boot key's public line and the
  machine says `no grant`; no operator private key exists on the machine; no operator
  SSHD key is added by provisioning. **Preserved by every option here**: the channel
  only installs the same public key line behind the same forced command.
- **I2 — the user holds the switch; nobody at Odile can open a machine uninvited.**
  Today this is a key-material property: the only way to put a support key in
  `authorized_keys` is root on the machine (`sudo odile-support grant`) or the agent,
  which runs as the user's workspace with sudo. **At risk in this ADR.** Under a
  signed pull the machine trusts a certified Odile key to say "the user granted it";
  the user's press is enforced by HQ's handler and database, not by a secret only the
  user holds. See §3.5.
- **I3 — HQ is not in the prompt path, and there is no HQ→guest write path after
  provision** (B-once; ADR-006). The channel keeps the direction guest→HQ (the
  heartbeat and `/tenant/recovery` already ride it) and adds no HQ-initiated
  connection. **Preserved.** A push design (HQ or the browser calling the guest) would
  weaken it.
- **I4 — expiry is local and absolute.** A grant stops accepting new logins at its
  `expires_at` on the machine's own clock, whether HQ, the network or the timer is up.
  **Preserved:** the expiry is an absolute UTC instant in the state file; the forced
  command reads the state on every connection and refuses past it; the timer only
  converges the `authorized_keys` line.
- **I5 — the proof is on the machine.** `/verify` shows the grant state as the machine
  reads it; the log is written on the machine; a root shell can edit it. **Preserved:**
  the channel writes the same state and log; the page's session list is labelled as
  what the machine reported.
- **I6 — a state with a machine has a reader.** A grant requested at HQ while the
  machine is unreachable is visible as pending with the machine's last check-in time,
  never rendered as live from the HQ row alone. **Added by this design.**

---

## 2. What exists today (measured at this head, 24 December 2026)

**Guest half — built and drilled (ODL-217, placed by ODL-474).**

- `/usr/local/sbin/odile-support` (0755 root; `support/odile_support.py`, embedded by
  `installer/embed_support.py`) with `status`, `grant --hours N`, `revoke`, `expire`,
  `session`; `odile-diag` beside it.
- `grant` reads one bare public key from `/etc/odile/support-key.pub`, writes
  `/var/lib/odile/support-grant.json` (0644), writes exactly one `authorized_keys`
  line with `command="… session"`, `no-agent-forwarding,no-port-forwarding`,
  `no-X11-forwarding,no-user-rc`, marker `odile-support-grant-<grant_id>` (12 lowercase
  hex), installs and enables `odile-support-expire.timer` (every 30 s; also
  `OnBootSec=20s`, `Persistent=true`), and logs `event=grant` to
  `/var/log/odile-support.log`.
- The forced command `session` re-reads the state on every connection, refuses a
  revoked or expired grant, writes `event=start` / `event=end` (with `rc`, `seconds`,
  `signal`), and the timer's `expire` converges both directions: it expires a due
  grant (`expired_at` tombstone, line removed) and re-asserts a live grant's line
  after a boot (the boot-time installer rewrites `authorized_keys` to the boot key
  alone) — the `event=reassert` path.
- `/verify` (`verify/verify.py --serve`, Caddy `/verify`) calls `odile-support status
  --json --no-expire` and shows a `support access` row: `grant live` with id, expiry,
  reason, keyslot count and key fingerprint, or `no grant` / expired / revoked. The
  access report (`verify_and_unlock.sh --mode access`) adds a sixth `support grant
  OPEN` row while a grant is live and fails a hand-written grant-shaped line.
- **Two gaps today:** (i) `odile-support-expire.timer` is installed by `grant`, so a
  machine with no grant has no timer; (ii) the state records `reason` but no source,
  and there is no channel, no `actor`, and no session list.
- The guest already has an Ed25519 identity: `/etc/odile/heartbeat/heartbeat.key`
  (0600 root) registered at HQ in `heartbeat_keys` on the first signed beat (TOFU);
  it signs the nightly backup heartbeat and the 5-minute `odile-recovery-push.timer`
  push to `/tenant/recovery`. Both go to `https://odile.fyi`.

**Seed and the trust chain.**

- One `support_public_key` in the seed config — a single fleet key, the same public
  key in every tenant seed today — filled into the seed by `seed/seed.py`
  (`build_seed`), written to `/etc/odile/support-key.pub` by the installer.
- Every seed carries `signing_key`, `signing_key_sha256` and `signing_key_cert`: the
  online seed signing key, certified by the offline release key. The installer
  (`verify_seed_body`, `certify_seed_key`, `seed_key_candidates`) checks the
  certificate against the release public key(s) it carries or the recovery kit pins
  (`odile-signing-key.pub`, and `.prev.pub` while a rotation is being cut), checks
  `signing_key_sha256`, then checks the Ed25519 signature over the exact body bytes.
  The same logic is the template for the grant document's verification.
- `seed/seed.py serve` runs as the unprivileged `odile` user under
  `deploy/seed/odile-seed.service`, holds the seed key through
  `LoadCredential=seed-key` and the config through `LoadCredential=seed-config`, and
  is the only process with that key. `deploy/seed/odile-seed.caddy` is the committed
  HQ route block: `@seed path /seed` → `127.0.0.1:8081` (the seed service),
  `@odile_heartbeat path /heartbeat` and `@odile_heartbeat_health path
  /heartbeat/health` → `127.0.0.1:8099` (the heartbeat receiver; health is rewritten
  to `/health`), and the bare `handle` catch-all → `127.0.0.1:8080` (`app.py`). The
  grant fetch in §3.1.2 is a fourth matcher in this fragment, beside `@seed`.

**HQ.**

- `grants` exists in `app.py`'s schema with columns `id`, `tenant_id`, `reason`,
  `created_at`, `expires_at`, `revoked_at` and the check `expires_at > created_at`.
  **No code writes it today** (grep of the tree: `grants` appears only in the schema
  and its index; `docs/MVP-V0.1.md` §6.8 says the account-page control's to write).
  It is disclosed on `web/privacy.html`'s inventory and in the approved row "A support
  grant is the reason, the start and the expiry at HQ, and a line in the log on your
  machine."
- `/account` is `app.py`'s server-rendered account page: one first-party cookie, no
  JavaScript (the page's own CSP is `default-src 'none'; …; form-action 'self'` and
  the page carries no `<script>`; `tests/test_legal.py` pins the legal pages' no-JS
  and the app sends the same CSP on every response), a same-origin POST check, and it
  works with the guest down because it renders from `accounts` and `tenants` rows. It
  has no support section today.
- `/tenant/recovery` is the existing guest-written route (`_tenant_recovery`):
  `X-Odile-Signature: ed25519=<b64>` over the exact JSON body, verified with
  `verify_ed25519` against `heartbeat_keys` for the slug; 409 when no key is
  registered, 401 on a bad signature. The grant fetch reuses this shape.
- HQ's store at this head holds the public support key in the seed config and no
  support private key: `find` under the HQ credential store for a support key file
  returns no private key; the seed config's `support_public_key` is the public line
  only. The private half is the support operator's; the runbook card in §6 records
  custody and rotation evidence.

**What the tester cannot do today.** The grant command needs a terminal (`sudo
odile-support grant --hours 24`) or the agent in the workspace. When the workspace is
the broken thing, the surface that would carry the ask is the one that is down. That
is S1.

---

## 3. The decision

### 3.1 (a) Where the control lives and the channel to the guest

#### 3.1.1 The control: the account page at HQ

- **Location:** `https://odile.fyi/account`, the signed-in account page `app.py`
  already serves. One section, **Support access**, at the bottom of the page's
  `<!--ready-->` state (a machine exists). It renders from the `grants` row and the
  tenant's one `grant_reports` row (§3.4) and **never calls the guest**; with the
  Webapp stopped, the VM stopped and the guest unreachable, the page still shows the
  true state and records a request.
- **Grant form (signed-in, same-origin, no JS):** reason (required, one line, at most
  200 characters after trimming and collapsing whitespace), duration in whole hours
  (default 24, minimum 1, maximum 72 on this control — the guest's own CLI ceiling
  stays 720 h, unchanged), a confirmation block that carries the deck's rows verbatim
  (§5), and one primary button **Grant support**.
- **Revoke:** sets `revoked_at` and `closed_at` on the open row and answers `303` back
  to `/account` (POST-redirect-GET, so a reload never posts twice).
- **End session:** sets `end_sessions_at` on the newest row while the machine reports
  an open session; the next signed pull carries `end_sessions: true`. One action;
  bounded by the live poll (≤ 10 s).
- **Why HQ and not the guest:** the account page is independent of the guest's
  Hermes/Webapp. The HQ app holds the account session, the account row, the database
  the `grants` inventory already names, and the disclaimer copy. The only control
  that survives "the workspace is down and the tester has no terminal" is one that
  does not run on the workspace.

#### 3.1.2 The channel: the guest pulls a signed grant

**The wire, both directions.**

- **Request** — `POST https://odile.fyi/tenant/support-grant`,
  `Content-Type: application/json`, body ≤ 16 KiB, `Cache-Control: no-store` on the
  answer. Routed to the seed service (it holds the signing key and shares the
  database): a new `@odile_support_grant path /tenant/support-grant` matcher in
  `deploy/seed/odile-seed.caddy` beside `@seed path /seed` → `127.0.0.1:8081`,
  leaving the fragment's `@odile_heartbeat` / `@odile_heartbeat_health` matchers
  (`:8099`) and its bare `handle` catch-all (`127.0.0.1:8080`, `app.py`) unchanged.
  The body is:

  ```json
  {
    "schema": "odile.support-grant.request.v1",
    "slug": "<slug>",
    "instance_id": "<the machine's provider id>",
    "report": {
      "grant_id": "<12 hex or null>",
      "state": "live|ended|none",
      "source": "account-page|cli|null",
      "expires_at": "<ISO-8601 Z or null>",
      "key_installed": true,
      "sessions": [
        {"started_at": "<ISO-8601 Z>", "ended_at": "<ISO-8601 Z or null>",
         "seconds": 42, "rc": 0}
      ]
    }
  }
  ```

  `state` is `none` when the machine holds no grant; then `grant_id`, `source` and
  `expires_at` are `null`, `key_installed` is `false`, and `sessions` is `[]`.
  `source` is `account-page` or `cli` and `grant_id`/`expires_at` are present
  whenever `state` is `live` or `ended`. The route refuses (`400`, nothing stored) a
  report that breaks those pairings.

  Signed with the machine's heartbeat key: header `X-Odile-Signature: ed25519=<b64>`
  over the exact body bytes, identical to `/tenant/recovery`. The route verifies with
  `verify_ed25519` against `heartbeat_keys` for the slug, checks `instance_id` against
  the tenant's recorded `server_id` the way `_tenant_recovery` does, and answers 409
  when no heartbeat key is registered yet (the recovery-push timer registers it on its
  first 5-minute tick after install; the guest retries on its next tick).
  A bad signature is 401 and changes nothing. Nothing in the body is logged.

- **Answer** — `200` JSON, signed with the seed key: header
  `X-Odile-Signature: ed25519=<b64>` over the exact response bytes, and the body
  carries the certificate chain the seed carries:

  ```json
  {
    "schema": "odile.support-grant.v1",
    "slug": "<slug>",
    "issued_at": "<ISO-8601 Z>",
    "poll_after_seconds": 10,
    "grant": {
      "grant_id": "<12 hex>",
      "state": "live|revoked|expired",
      "reason": "<the user's line>",
      "created_at": "<ISO-8601 Z>",
      "expires_at": "<ISO-8601 Z>",
      "revoked_at": "<ISO-8601 Z or null>",
      "end_sessions": false,
      "support_public_key": "ssh-ed25519 AAAA… <comment>",
      "support_key_fingerprint": "<SHA256 fingerprint>"
    },
    "signing_key": "-----BEGIN PUBLIC KEY-----…",
    "signing_key_sha256": "<sha256 of the PEM bytes>",
    "signing_key_cert": "<base64 of the release key's 64-byte signature>"
  }
  ```

  `grant` is `null` when the tenant has no row. `poll_after_seconds` is 30 when the
  answer carries no live grant (`null`, `expired`, `revoked`) and 10 while `live`; the
  guest clamps it to 10–300 s (the tick floor is 10 s, §3.1.2) and falls back to 30
  on a failed poll. The answer is minted live: no cache, `Cache-Control: no-store`.

**What the HQ route computes** (one SQLite read, one optional update, one signature):

1. Look up the tenant's newest row (the open one if there is one). An open row past
   `expires_at` is closed (`closed_at = expires_at`) and served `state: "expired"`.
2. A row with `revoked_at` set is served `state: "revoked"` (and `end_sessions` true
   while the machine's report still shows an open session for that id). A row closed by
   expiry is served `state: "expired"` for as long as it is the newest, so a machine
   that was offline when the grant ended learns it on its next tick.
3. An open row inside its window is served `state: "live"` with the key the channel
   installs (`support_public_key`) and its fingerprint. **The fetcher never serves
   `live` for a row past its expiry and never invents a row**; no row at all serves
   `grant: null`.
4. Write the request's `report` into `grant_reports` keyed by `tenant_id` (one row
   per machine, overwritten in place on every accepted poll — including a
   `state: none` report — `reported_at` = now, capped at 20 sessions; no IP
   address, no command text).

**What the guest verifies before it acts** (`odile-support sync`):

1. The body is valid JSON with `schema == "odile.support-grant.v1"`.
2. The certificate: `signing_key_sha256` equals the SHA-256 of the `signing_key` PEM
   bytes; `signing_key_cert` is 64 bytes and verifies against the release public key
   anchors the installer already uses (`/etc/odile/odile-signing-key.pub` and the
   `.prev.pub` it ships beside it — the `seed_key_candidates` list).
3. The Ed25519 signature in `X-Odile-Signature` over the exact response bytes
   verifies with that `signing_key` (the same openssl path `verify_ed25519` uses).
4. `slug` equals the machine's own slug (from `/etc/odile/seed.json`; fall back to
   nothing — refuse if unknown).
5. If `grant` is present: `grant_id` matches `^[0-9a-f]{12}$`; `created_at < expires_at`;
   `expires_at − created_at ≤ 72 h` (the control's ceiling, enforced again on the
   machine); `support_public_key` parses as one bare public key and its fingerprint
   equals `support_key_fingerprint`; a `state` outside `live|revoked|expired` is
   refused (facts are additive; an unknown action is not).
6. Any failure logs `event=sync_refused detail=…` (no secret) and leaves the machine
   exactly as it was. **A bad or missing answer never revokes, never extends.**

**What the guest applies** — the same state machine `grant`/`revoke`/`expire` already
own (`support/odile_support.py`), extended with a `source` field and one creation
watermark shared by both paths:

| Answer | Machine state (channel-sourced) | Action | Log line |
|---|---|---|---|
| `live`, new id, `created_at` **later than** `creation_watermark` | no live grant, a channel grant, or a CLI grant | write the state (`source: account-page`), replace the one grant line behind `command="… session"` with the doc's key, install the timer; tombstone the superseded grant and move the watermark to this id's `created_at` | `event=grant via=account-page` (and `replaced=<old id>` when one was live) |
| `live`, new id, `created_at` **not later than** `creation_watermark` | any — the machine holds a newer creation (a CLI grant, or an earlier channel grant) | refuse the document (a creation equal or older than the newest one this machine has applied or tombstoned never opens the door); advance nothing; report the state the machine holds | none |
| `live`, same id | same id live | converge: put the line back if a boot removed it, key unchanged (the doc must name the same fingerprint) | `event=reassert` if it wrote |
| `revoked` for the current id, or `expired` | same id live | remove the line, write `revoked_at`/`expired_at`, keep the tombstone | `event=revoke via=account-page` / `event=expire` |
| `revoked`/`expired` for an older id | no grant or a different current grant | ignore; advance nothing | none |
| `grant: null` (no row) | a channel grant live | fail closed: treat as revoke (remove line, tombstone) — HQ has no live row for it | `event=revoke via=account-page reason=no-row` |
| `grant: null` (no row) | a CLI grant live | untouched — sync never closes a `source: cli` grant; it reports it | none |
| `end_sessions: true` on the doc for the current grant id | the current grant is this id (live or revoked) | SIGTERM each pid in `/run/odile-support/session-<grant_id>.json`; the wrapper writes its `event=end` | `event=end_session via=account-page` |

- **The state file** gains `source` (`account-page` | `cli`) and
  `creation_watermark` (the `created_at` and `grant_id` of the newest grant the
  machine has applied, superseded, or tombstoned — from either path: a channel grant
  applied or revoked, or a local CLI grant); `grant_id`, `created_at`, `expires_at`,
  `key_type`, `key_blob`, `key_fingerprint`, `key_comment`, `reason` stay the shape
  `odile-support status --json` and `/verify` already read. `verify/verify.py` needs no
  change beyond showing `source` if the build card chooses; its `support access` row
  is the machine's answer either way.
- **Replay and ordering.** A `live` document is applied only when its `created_at` is
  later than `creation_watermark.created_at`; a `grant_id` already tombstoned is
  refused forever; a revocation applies only to the id it names. A tie is refused:
  a creation equal to the watermark never opens the door. `created_at` is HQ's clock
  for a channel row and the machine's clock for a local grant; both sides run NTP
  (the installer depends on it), and when a skewed guest clock makes a later channel
  grant look older, the refusal is fail-closed — the machine keeps its CLI grant and
  the page shows the out-of-band notice — and the user can grant again from the page
  once the local grant ends. This makes a replayed old grant document — after a
  revoke, after expiry, after the grant ended — a no-op, and makes a replayed
  current document idempotent. The row's `created_at` is minted by HQ at insert and
  never rewritten; an edit of an old row back to life is a new row with a new id and
  a later `created_at`.
- **Precedence between the two paths** (the local command in alpha.0 and the channel
  in S1 — craft's "second path to the same job"): one live grant per machine, one
  key line, one watermark. **The most recent creation wins.** A channel grant with a
  later `created_at` replaces a live CLI grant and logs `replaced=`; a local
  `odile-support grant` with a later `created_at` replaces a live channel grant and
  logs `replaced=`; the superseded id is tombstoned and `creation_watermark` moves to
  the winner's `created_at`. **A CLI grant created later than a channel row is not
  replaced by that row**: the document's `created_at` is not later than the
  watermark, so the machine keeps the CLI grant, reports it, and the page shows the
  out-of-band notice until the row ends or is revoked. `sync` never revokes or alters
  a `source: cli` grant. A signed no-row answer (`grant: null`) closes only a channel
  grant.
- **The timer.** `odile-support-sync.timer` (root) is a repeating timer on the same
  pattern as `odile-support-expire.timer` (`support/odile_support.py:92-103`): a
  oneshot `odile-support-sync.service` (`ExecStart=<program> sync --quiet`) triggered
  by `OnActiveSec=10s`, `OnUnitActiveSec=10s`, `OnBootSec=20s`, `AccuracySec=1s`
  (`Persistent=true` is carried only to match the expire timer; it is inert for the
  monotonic triggers). **`OnUnitActiveSec=10s` is the repeating trigger** — the
  service runs again 10 s after the previous run finished, for as long as the timer
  is active. The installer places and enables it from first boot (unlike the expire
  timer, which `grant` installs today); `sync` also runs the expiry convergence, so
  one timer replaces the expire timer for channel grants and the expire timer stays
  as the CLI's. With the Webapp stopped the timer runs; with the VM rebooting it
  fires `OnBootSec=20s` after the boot.
- **Cadence: a fixed 10 s tick, server-directed skip.** The systemd trigger is
  static and never changes; `sync` decides whether a tick makes a request. The state
  carries the last signed answer's `poll_after_seconds` (clamped 10–300 s; default
  30) and `next_poll_at` (= the instant of the last poll + that value; after a failed
  poll, now + 30). Every tick `sync` first does the local work with no network —
  expire a due grant, re-assert a live line — then exits 0 without a POST if
  `now < next_poll_at`, or POSTs when `now >= next_poll_at` (the first tick after
  install has no state and no `next_poll_at`, so it POSTs), stores the new
  `next_poll_at`, and applies the answer. The server's 30 (idle) and 10 (live) are
  whole multiples of the tick, so the due poll lands on a tick: an idle machine
  POSTs every ~30 s (three ticks), a machine with a live grant every ~10 s (every
  tick). A future value that is not a multiple of 10 is honoured at the first tick
  at or after its due time (effective interval `ceil(value / 10) × 10 s`), never
  sooner than 10 s. With `AccuracySec=1s`, every "≤ 30 s" and "≤ 10 s" bound in
  §3.3, §3.7 and §6 is understood as "plus up to one second of timer accuracy". At
  most one small POST per tick per tenant: on a ten-machine bench that is about
  2,900 requests a day per idle machine, up to about 8,600 a day while a grant is
  live — well inside the existing single-process budget and the same order as the
  5-minute recovery push.

#### 3.1.3 Why not the guest endpoint the account page calls

A push through the browser (the account page renders a hidden signed grant and the
form posts straight to `https://<slug>.odile.fyi/support/grant`) needs no poll timer,
but it makes the user's switch depend on the guest being reachable at the moment the
user presses the button. A revoke pressed while the guest is down would not land, and
the only closure left would be the grant's expiry; re-delivering it requires a retry
queue at HQ — a pull with extra steps. It also adds an internet-facing write endpoint
that edits `authorized_keys` on the guest, widening the account page's CSP
(`form-action 'self'` today) to the tenant origin, and replays of the form after a
revoke are not bounded by anything on the machine without the tombstone rule a pull
gets for free. A server-side HQ→guest call is worse: it is a new HQ→guest write path
against B-once, and it fails the same way when the guest is down. Full table in §4.

### 3.2 (b) The support key: one for the fleet, private half off HQ

- **Decision:** one fleet Ed25519 support keypair. The **private half is held by the
  support operator off HQ** — not on any tenant, not in the repository, not in the
  seed config, not in the HQ credential store; the operator's custody (a
  password-manager-attached file or a hardware token the ssh client can use) is named
  in the support runbook with the key's fingerprint and a dated check. The **public
  half** is the `support_public_key` in the seed config (for the alpha.0 CLI path) and
  is carried **inside every signed grant document** (for the channel).
- **What the guest installs:** a channel grant installs the key the signed document
  names (validated, fingerprint matched, printed and logged), not
  `/etc/odile/support-key.pub`. That is what lets the operator rotate the key without
  re-seeding every machine: a machine with an old `/etc/odile/support-key.pub` still
  accepts a new grant that carries the new public key. The local CLI path keeps
  reading `/etc/odile/support-key.pub` unchanged.
- **Where the signing key lives:** the grant document is signed with the **seed
  signing key** the guest already trusts through the release-key certificate — no new
  secret is created, and the fetch route lives in the already-certified seed service
  that holds the key via `LoadCredential=seed-key`. The response carries the same
  `signing_key` / `signing_key_sha256` / `signing_key_cert` triple the seed carries, so
  a later dedicated grant-signing key (certified by the offline release key) can
  replace it with no guest change and no re-seed — a rotation path, not a new root.
  This ADR's cost note: the seed key's scope grows from "sign one seed at a one-time
  token" to "sign grants at any time"; §3.5 records that.
- **Rotation (one page, ops-owned):**
  1. On the operator's machine, generate a new Ed25519 keypair; never write the private
     half to HQ or a tenant.
  2. Put the new public line in `support_public_key` in the seed config and deploy it
     (future seeds; the CLI path on machines re-seeded or rebuilt after this date).
  3. New grants name the new key in the signed document (the channel path switches at
     once, whatever `/etc/odile/support-key.pub` says on an old machine).
  4. Revoke any live grant made under the old key (`grants.revoked_at` at the account
     page, or `odile-support revoke` on the machine); let a grant that the user wants
     to keep run out under the old key at most its 72 h.
  5. After the last grant under the old key has ended, destroy the old private half and
     record the date in the support runbook.
  6. Prove it: one channel grant, one session, and the machine's state/log show the
     new fingerprint; `ssh-keygen -lf` on the machine's `/etc/odile/support-key.pub`
     agrees with the seed config for a fresh seed.
  - The old key is retired by revocation records and by the grant's expiry, not by
    trusting that no copy exists.
- **Not per tenant.** A per-tenant key means N private keys (a store at HQ or N
  operator-held files), issuance at provision or first grant, and per-tenant rotation;
  the only benefit is that one leaked key cannot open a second tenant's live grant. In
  this product the grant is already per-tenant, time-boxed (≤ 72 h), user-initiated
  and logged, and the default has no line at all, so the fleet key's usable window is
  the intersection of "the key is stolen and used" and "a grant is live on a machine
  that did not end it" — small, visible, and reduced to zero by revoking and rotating.
  A per-tenant store at HQ would also read, to any auditor, as exactly the standing
  per-tenant key store the product says it does not have. The grant document carries
  the public key, so per-tenant keys are a later change with no guest rewrite if a
  real need appears.
- **Measured custody today:** the public key is one line in the seed config, the same
  in every seed; the private half is not in the tree (`leak`/secret scan), not in
  `seed-config.json`, and a search of HQ's credential store finds no support private
  key file. The build cards' runbook work records the operator's custody line with the
  public key's fingerprint.

### 3.3 (c) What the tester sees while a grant is live: both

The account page's Support access section, server-rendered, no JavaScript, in six
states. The machine's own `/verify` and log remain the second reader; the page states
that the log is written on the machine and that a root shell can edit it (a deck row).

| State | When | What the page shows | Controls |
|---|---|---|---|
| **off** | no open row and the machine's latest report is `state: none` (or no report has arrived) | "Support access: off" and the Grant form | reason field, duration (24 default, 1–72), handover copy, **Grant support** |
| **requested** | row open, and the machine's latest report is absent, not this row's `grant_id`, or `reported_at` older than 2 min | "Waiting for your machine to check in — it last checked in at HH:MM UTC." Expiry and time left; meta refresh 30 s | **Revoke** |
| **live** | the machine's latest report carries this row's `grant_id`, `state: live`, `key_installed: 1`, `reported_at` within 2 min | "Grant live — ends <date> <time> UTC (<N> h <M> m left)". Reason. Meta refresh 30 s. The session list; **End session** on an open session | **Revoke**, **End session** |
| **revoking** | `revoked_at` set, the machine has not yet acknowledged | "Revoking — the machine checks every 10 seconds while a grant is live." | none |
| **ended** | `revoked_at` or `expires_at` reached and the report agrees (or the row is past expiry) | "Grant ended — revoked at <time>" or "expired at <time>"; the session list; the post-revoke checklist | none; **Grant support** again |
| **out-of-band** | the machine's latest report is `live` (or `ended`) and its `grant_id` is not the newest HQ row's id (a local CLI grant, or a signed grant whose row is gone) | "Your machine reports a support grant this page did not start: <id>, expires <time>. To end it on the machine: `sudo odile-support revoke`." | none |

State precedence: the row's own end state wins over a stale report — a row with
`revoked_at` is never rendered **live**; **out-of-band** shows whenever the report's
live grant id is not the newest HQ row's id; the report's age decides **requested**
versus **live** (older than 2 minutes while the row is open reads **requested**).
Every read above is one lookup of the tenant's single `grant_reports` row (§3.4) —
`WHERE tenant_id = ?`.

- **The countdown** is the expiry and the time left computed at render from the row's
  `expires_at`, kept current by `<meta http-equiv="refresh" content="30">` while a
  grant is pending or live (no script; CSP-safe). It never ticks on a client clock; the
  machine's own clock is the one that expires the grant.
- **The session list** is what the machine reported in its last pull: for each session,
  start, end or **open**, duration, and exit code or signal. It is capped at the last 20
  sessions for the current grant; the machine's log is the authoritative record and the
  page links to `/verify` and names `/var/log/odile-support.log`. The remote address
  and the original SSH command stay in the machine's log only and are not reported.
- **The post-revoke and post-expiry checklist** is the deck's support answer: check
  `authorized_keys`, `cryptsetup luksDump` and `crontab -l` on the machine; an open
  session keeps running until it exits or **End session** is pressed; a root shell can
  add a keyslot or leave a service behind.
- **End session** (one action, per ROADMAP §2.1): sets `end_sessions_at`; the next
  signed pull carries `end_sessions: true`; the guest's `sync` signals the wrapper's
  recorded pid and the wrapper writes `event=end signal=SIGTERM`. Bound: one live poll
  (≤ 10 s). If nobody presses it, the session runs until it exits, as the deck says.

### 3.4 The HQ record the control writes: schema and migration

Additive only; `PRAGMA user_version` stays 4 (the `_add_column` convention the
schema's own comments state); no existing row is rewritten; the live database has zero
`grants` rows today, and the migration is safe on a copy twice.

**`grants` — four new columns and one index:**

| Column | Type | Meaning |
|---|---|---|
| `grant_id` | TEXT, then a unique index (nullable for old rows) | the 12-hex id minted at insert; the same id the guest's state, the `authorized_keys` marker and the log lines carry. SQLite cannot add a `UNIQUE` column by `ALTER TABLE`, so the column is plain and `CREATE UNIQUE INDEX grants_grant_id ON grants(grant_id)` carries the uniqueness (NULLs are distinct) |
| `actor` | TEXT | the signed-in account that started it: `account:<accounts.id>`; written once, never rewritten; survives the account row (the grants record stays with the machine record) |
| `end_sessions_at` | TEXT | when the account pressed **End session**; the fetcher signs `end_sessions: true` while it is set and the machine reports an open session |
| `closed_at` | TEXT | set to `revoked_at` on revoke and to `expires_at` when the fetcher or the handler finds the row past expiry; `NULL` while open |

`CREATE UNIQUE INDEX IF NOT EXISTS grants_one_open ON grants(tenant_id) WHERE
closed_at IS NULL` and `CREATE UNIQUE INDEX IF NOT EXISTS grants_grant_id ON
grants(grant_id)`. The first is the one-live-grant invariant as a property of the
store: two simultaneous POSTs cannot open two rows; the loser gets "a grant is live"
(the page shows the live one). `revoked_at` keeps its meaning and its inventory row.

**New store `grant_reports` — one latest report per machine, keyed by `tenant_id`,
overwritten in place on every accepted poll:**

| Column | Type | Meaning |
|---|---|---|
| `tenant_id` | INTEGER PRIMARY KEY | the machine; the key is the tenant, not the grant id, so a machine holding no grant (`state: none`) has a row to overwrite and the page always has a last check-in time. No foreign key, so a report is never blocked by an account row's deletion and is removed with the machine record |
| `reported_at` | TEXT NOT NULL | when HQ received the report — the page's "last checked in" time |
| `state` | TEXT NOT NULL CHECK (`none`,`live`,`ended`) | what the machine says it holds |
| `grant_id` | TEXT | the id the machine reported; `NULL` iff `state = none` |
| `source` | TEXT | `account-page` or `cli`; `NULL` iff `state = none` |
| `expires_at` | TEXT | the machine's own expiry for the grant it reports — the page needs it for the out-of-band row, where no HQ row exists to read an expiry from; `NULL` iff `state = none` |
| `key_installed` | INTEGER NOT NULL DEFAULT 0 CHECK (`key_installed IN (0,1)`) | whether the machine's `authorized_keys` carries the grant line |
| `sessions` | TEXT NOT NULL DEFAULT `'[]'` CHECK (`json_valid(sessions)`) | the capped session times the machine reported (≤ 20 entries; no address, no command) |

One row constraint makes the `none` shape legal and the `live`/`ended` shape
complete — the store cannot hold a `none` report with a grant id, nor a `live`
report without one:

```sql
CHECK (
  (state = 'none' AND grant_id IS NULL AND source IS NULL
     AND expires_at IS NULL AND key_installed = 0 AND sessions = '[]')
  OR
  (state IN ('live','ended') AND grant_id IS NOT NULL
     AND length(grant_id) = 12 AND source IN ('account-page','cli')
     AND expires_at IS NOT NULL)
)
```

**How §3.3 reads it:** each state is a primary-key read `WHERE tenant_id = ?`; an
absent row means "never checked in". **off** = no open `grants` row and the report's
`state = none` (or no row); **requested** = an open row whose `grant_id` differs from
the report's, or no report, or `reported_at < now − 2 min`; **live** = the report's
`grant_id` equals the open row's, `state = live`, `key_installed = 1`, within
2 minutes; **revoking** and **ended** read the row's `revoked_at`/`closed_at` and
the report agrees; **out-of-band** = the report's `state` is `live`/`ended` and its
`grant_id` is not the newest HQ row's id. A machine that never had a grant still has
a row after its first poll (`state: none`), so the page has its check-in time.

**What a grant POST writes:** `tenant_id` (the signed-in account's machine),
`grant_id` (12 hex from `secrets.token_hex(6)`), `reason` (trimmed, 1–200 characters;
an empty or over-long reason is a form error, not a row), `created_at` = now,
`expires_at` = now + hours (integer 1–72), `actor` = `account:<id>`; one transaction
that first closes any open row whose `expires_at ≤ now` and then inserts; the
`UNIQUE` index refuses a second open row. `revoked_at`, `closed_at` and
`end_sessions_at` are written by their own handlers under the same session and
same-origin gates the account page already uses. No password, no key material and no
session content beyond the capped times is stored.

**Migration and rollback.** `_add_column` for each column; the `CREATE TABLE IF NOT
EXISTS` for `grant_reports` and the index in `SCHEMA`; the privacy inventory edit
(§5) in the same commit as the schema; rollback is `DROP TABLE`/column drop on a copy
with no data dependency — the grant record is new, so rollback loses no history that
existed before S1. `tests/test_legal.py` fails until the inventory names every new
column, which is the reminder that the copy change is part of the card.

### 3.5 The trust boundary, written down (dated 24 December 2026)

Before S1, the only way to open a support line was root on the machine. After S1 the
machine will install the line when a document signed by Odile's certified seed key
says the user granted it. The signing key is held online by `odile-seed.service`
(`LoadCredential=seed-key`), readable by root on HQ. So the boundary moves:

| Holder | Can | Cannot |
|---|---|---|
| **Support operator** (holds the support private key off HQ) | Start a root session through the forced command **only while a machine carries a live grant line**; every session logs `event=start`/`event=end`; use the key for nothing else (no forwarding, no arbitrary command) | Open a machine with no live grant; log in after expiry or revoke; tunnel or run a command outside the forced command; avoid the machine's log (though a root session can edit it) |
| **HQ operator / anyone with root on HQ (reads the seed signing key, writes the row or the route)** | **NEW — cause a channel grant (≤ 72 h) on any machine running the sync timer, without the user's press**, which lets a holder of the support private key open a session; write or alter the `grants` row; stop or delete the machine; set DNS and the boot image (detectable, the existing §3 gaps); read the account's metadata | Use the seed key as an SSH key; open a session without the support private key; read the disk, the prompts or the files without a grant; recover a plaintext password (HQ holds only the scrypt verifier); hide a grant from the machine's own log or `/verify`; open a machine with the channel withdrawn |
| **Odile, as the control plane** | Stop/delete the machine; DNS; a different boot image (detectable by measurement); read the `grants` and `grant_reports` rows it wrote | Read the disk, prompts or files; be in the prompt path; read the session log except the capped times the machine reports |
| **The user (the account)** | Start, revoke and end a grant from the account page; run the local command on the machine; see and edit the log as root | Prevent an Odile operator with root on HQ from causing a grant (the one thing this ADR puts on Savio's desk) |
| **The host (Servury)** | Watch serial/VNC; stop the VM; hold ciphertext | Log in; read memory or disk (the existing disk caveat is §6.8's, unchanged here) |
| **Network observer** | See TLS metadata and timing to `odile.fyi` and the guest | Read the grant document (TLS), forge one (signature), or read the session content (SSH ciphertext) |
| **NEAR AI** | Not in this path | — |

**The note Savio must answer (access model; NOT APPROVED, not written as approved):**
under the recommended pull channel, the approved sentence "No one at Odile can log in
unless you grant it: no standing key, no root password, no disk passphrase." is still
true of Odile's *code paths* (the grant row is written only by the signed-in account's
handler, and the document is minted only from a row by the fetch route) but no longer a
property the *machine* can verify: an Odile operator with root on HQ can read the seed
signing key, write a row (or the route) and cause a grant without the user's press,
and the machine will install the line; a holder of the support private key can then
open a session. That is a new trust boundary, and per `docs/AGENT-ORG.md` and
`ROADMAP-ALPHA0.md` §2.1 it is the Architect's to write down and Savio's to accept.
Mitigations that go with the recommendation if
accepted: the grant is bounded (≤ 72 h, one at a time), starts no session by itself
(the support operator still needs the private key), is logged on the machine
(`event=grant via=account-page`), shown on `/verify`, reported to the account page and
surfaced as an out-of-band grant there; revoke and expiry close new logins; the
account page's handler is the only minter (no generic signing surface on HQ); and the
route is its own function in the seed service, not a signing oracle. **The deck's
Access row is part of this same decision, not a later optional:** if Savio accepts the
boundary, the approved sentence "No one at Odile can log in unless you grant it" must
not stand uncaveated beside an accepted boundary that says an Odile operator can cause
a grant without the user's press. The wording is his and the Product Lead's — either a
fourth "gap we state before anyone asks" or a re-cut of the Access row's first
sentence; candidate gap sentence (NOT APPROVED): "The account page's grant is signed by
a key Odile holds online; an Odile operator could start a grant. Every grant is logged
on your machine and shown on your account page and `/verify`." If Savio declines the
boundary, the alternative that keeps the pre-S1 property is the two-step confirmation
on the machine (§4 A4): the account page records a request and the user confirms it on
the guest's own sign-in page, which keeps a user-held credential (the machine's
sign-in password) as the proof; it fails S1's "one action on the account page" and
needs that criterion re-cut.

### 3.6 The privacy-first test, per option

Each option, against the five questions S1 names.

**Question (a) — control and channel.**

Cost and who pays, for the recommended option: **Odile** builds and runs one HQ route
and one root timer; the poll is about 2,900 small requests a day per idle machine; the
**tester** pays a wait of at most 30 s for a grant to be picked up and at most 10 s for
a revoke or **End session** to be acknowledged (each plus up to 1 s of timer accuracy;
the page shows pending until the machine acks); **Savio** pays the decision in §3.5.
The rejected options' costs are in §4.

| | **A1 guest pulls a signed grant (recommended)** | **A2 account page pushes to a guest endpoint (browser)** | **A3 HQ server pushes to a guest endpoint** | **A4 two-step: HQ request + confirm on the guest page** | **A5 status quo (CLI/agent)** |
|---|---|---|---|---|---|
| Who holds the key | Support key: operator off HQ. Grant signing key: HQ (`odile-seed` credential); guest holds the certified public key only | same | same | the user's machine sign-in password (verifier on the guest, HQ's copy is the account hash); no signing key on the channel | support key operator off HQ; the user's root/agent on the machine |
| Odile uninvited? | **Yes in the boundary's sense: an Odile operator with root on HQ can cause a ≤ 72 h grant without the user's press** (the support private key is still needed to open a session) (§3.5) — the one escalation | same | same | No, if the user's machine sign-in was changed after provision (the B-once residual is the old password only) | No |
| Where data goes | Grant row (reason, start, expiry, actor, end/revoked) and the capped session report at HQ; TLS guest→HQ; the log stays on the machine; no remote address reported | same grant row; session list needs a second path (browser read of the guest or a report) | same | the request row at HQ; the grant stays local | HQ row none; the log on the machine only |
| What proves it | `/verify`, the machine log, the HQ row and the report; the signed document verifies against the release-certified key | same, but a revoke pressed while the guest is down is unproven until expiry | same | `/verify` + the log; the row is only a request | `/verify` + the log |
| Reboot / failure | Grant live across reboot: state on disk + timer re-asserts ≤ 30 s; expired: refused by `session` on every connection and the timer removes the line, even with HQ down; open session at expiry: runs until it exits or **End session** (≤ 10 s); workspace down at request: HQ row waits, the timer picks it up ≤ 30 s (guest up) or on boot; guest offline at revoke: picked up on the next tick/boot, bounded by expiry; HQ down: local state unchanged, expiry local | Grant live across reboot: the same local state survives, but the account page cannot re-deliver; expired: local; open session at expiry: the same; workspace down at request: works (guest Caddy up) only if the browser can reach the guest; guest offline at revoke: **not delivered** until expiry unless a queue is added; VM down at request: fails at the click, no record for retry | same as A2, plus an HQ→guest write path | The grant is local once confirmed; the guest is the authority; grant live across a reboot, expired and open-session at expiry behave as the local state does; workspace down at request: the confirm page is the guest's separate first-visit service, up while the Webapp is down — but it is a second action; guest offline at revoke: the confirm never happened | Grant live across reboot, expired and open-session at expiry behave as today (they are the guest's); workspace down at request: no way to start (the failure S1 exists for) |

**Question (b) — the support key.**

Cost and who pays, for the recommended option: **the support operator** holds one
private key off HQ and runs the rotation in §3.2 (a few minutes of ops per rotation);
**Odile** adds the public-key field and fingerprint check to the document and the
grant; no per-tenant store, no new secret. For (b) and (c) the reboot/failure column
is the guest half the A1 row describes unless the cell says otherwise.

| | **B1 one fleet key (recommended)** | **B2 one key per tenant** | **B3 one key per operator** |
|---|---|---|---|
| Who holds the private half | The support operator, off HQ | HQ (a store of N) or N operator-held files | Each operator, off HQ |
| Odile uninvited? | No: a stolen key opens nothing without a live grant; a stolen key during a live grant opens that grant's machine until expiry/revoke | No by key alone; the same grant gate applies | No by key alone; the same gate |
| Where data goes | No data; one public fingerprint in the seed config and every grant document | N public keys in N seeds; the document names one | One public key per operator |
| What proves it | the fingerprint in the doc, the state and the log; `ssh-keygen -lf` on the machine | the same, per tenant | the same, per operator |
| Reboot / failure | key is public on the machine; a reboot keeps the grant line (state); expiry/revoke close it. Rotate by doc + revoke + destroy, no re-seed | same, plus one more key store to lose or leak; rotation per tenant needs each grant to carry the new key | same as B1 with several private keys to rotate |

**Question (c) — the view.**

Cost and who pays, for the recommended option: **Odile** builds the page states and
the report field; one bounded table; **Savio / the Product Lead** approve the one
Data-handling sentence in §5. The countdown and checklist are rows the deck already
carries.

| | **C1 countdown and session log (recommended)** | **C2 countdown only** | **C3 session log only** |
|---|---|---|---|
| Who holds the key | no key in the view; the page reads HQ rows | same | same |
| Odile uninvited? | the countdown never claims live without the machine's report; the out-of-band row surfaces a grant the page did not start | same | same |
| Where data goes | the capped session times are reported guest→HQ and stored in `grant_reports`; no address, no command | no session data at HQ | the same report as C1 |
| What proves it | the machine's report with its age; `/verify`; the log path named | the row's expiry and the machine's last check-in | the report |
| Reboot / failure | a report older than 2 min reads "waiting for your machine", never "live"; after a reboot the report lists no open session and the countdown is unchanged; a grant live across a reboot keeps its expiry | same | same, but the tester cannot see how long is left |
| Cost, who pays | one report field per poll, one bounded table, one sentence (Savio); Odile builds | smaller; fails the ROADMAP "shows the sessions the machine has logged" and S1's "the page shows the session" | fails the tester's first question ("how long left?"); no saving worth it |

### 3.7 Failure modes (each with its retry identity)

Retry identity per the craft rule: **same** = re-running the same command is safe;
**different** = a different operation; **none** = must not be retried.

| Failure | What happens | Retry | What the tester sees |
|---|---|---|---|
| **Grant live across a reboot** | State file survives; the boot-time installer rewrites `authorized_keys` to the boot key alone; the first sync tick after boot (`OnBootSec=20s`, `OnActiveSec=10s`) re-asserts the same line from the state — every tick does local convergence before any due poll — and logs `event=reassert` within ~20 s; the expiry is absolute and unchanged | same (`sync`) | The grant stays live with the same expiry; the page shows the same countdown; a session opened before the reboot is gone (the report lists no open session; the log's `start` without `end` stays as history) |
| **Expired grant** | `session` refuses every new connection because the state's `expires_at ≤ now`, whether or not the timer ran; the timer removes the line and writes `expired_at`, logs `event=expire`; the fetcher serves `state: "expired"` and closes the row; the page shows ended at `expires_at` | same (timer) / none for a login attempt | "no grant (expired …)" on the machine; expired on the page; SSH refused |
| **Open session at expiry** | It keeps running (the deck: expiry blocks new logins; an open session keeps running until it exits or you kill it); the page lists it as **open** from the report and offers **End session**; **End session** ends it in ≤ 10 s with `event=end signal=SIGTERM` | none (the user ends it or lets it exit) | "session open since …" + **End session**; after the signal, "ended (SIGTERM)" |
| **Workspace down when a grant is requested** | The account page is HQ and does not call the guest; the row is written; the guest's sync timer is a systemd unit independent of Hermes; with the Webapp down and the VM up the next due poll (≤ 30 s + 1 s timer accuracy) installs the line; a support session opens; the next report shows it | same (poll) | "Waiting for your machine…" then "Grant live"; then the open session |
| **VM down / powered off when requested** | The row waits; the timer runs `OnBootSec=20s` after boot; if the grant has expired by then the machine tombstones it and installs nothing (`event=expire`), never a short line | same (poll) | "Waiting for your machine" until it boots or the expiry passes |
| **Guest offline at revoke** | HQ's `revoked_at` is durable; the guest learns it on its next successful poll or first tick after boot; until then the grant is bounded by its own expiry; the page shows "Revoking — the machine checks every 10 seconds while a grant is live" and never "Revoked" before the report agrees | same (poll) | "Revoking…" then "Grant ended"; the SSH attempt is refused once the machine acks |
| **HQ down or unreachable at poll** | The guest logs nothing and changes nothing; the live grant keeps its local expiry; the sync timer retries on its own schedule | same (poll) | The page is down with HQ; the machine behaves as before |
| **A bad or forged answer** | Signature/cert/slug/shape check fails; `event=sync_refused`; no state change; a forged answer can never revoke, extend or install | same (poll; a transient bad answer resolves on the next) | unchanged |
| **Replayed old grant document** | Watermark (`created_at`) and tombstone (`grant_id`) refuse it; a replay of the current document is idempotent (`reassert` at most) | none (refused) | nothing changes |
| **Double press / two tabs** | POST-redirect-GET and the `grants_one_open` partial unique index: one row; the second submission shows the live grant ("a grant is live"), not a second row | same (shows the open grant) | one grant |
| **Clock skew** | The guest's clock expires the grant; a clock ahead ends early, behind lasts up to the skew; the document refuses `expires_at − created_at > 72 h`; the installer already depends on NTP | none | expiry as the machine's clock shows on `/verify` |
| **Report stale (timer dead, or the machine cannot reach HQ)** | The page shows the last check-in time and, past 2 minutes, "waiting for your machine" instead of "live"; the grant still expires locally and `session` refuses; the line may remain if the timer never runs, but no new login opens | same (poll) | "waiting for your machine" + last check-in; never a stale "live" |
| **HQ database restored without the grant row** | The fetcher serves `grant: null`; a channel grant is closed (fail-closed); a CLI grant is untouched; the page shows the machine's report as out-of-band | same (poll) | the out-of-band row until the machine closes it |
| **Sync timer missing or stopped** | No channel grants arrive; an existing channel grant is still closed by the forced command at expiry and by the CLI's `revoke`; `/verify` shows the state; the page's report goes stale | n/a | "waiting for your machine" — a visible fault, not silence |
| **`End session` for a grant that has no open session** | `end_sessions_at` is harmless; the guest has no pid to signal; the next report says `ended`/none; the page shows no open session | same (idempotent) | no open session listed |
| **Account deleted while a grant is live** | the delete path destroys the machine; the grant row stays with the machine record as the inventory says; no machine polls, no session can open; a live session dies with the VM | none | the account page is gone with the account |

### 3.8 How hard each decision is to reverse

| Decision | Door | Stops being cheap after |
|---|---|---|
| Control on the HQ account page | **two-way** — one page and one handler | nothing notable; it is the surface the deck names |
| Pull vs push channel and the wire schema | **two-way, slow** — a contract between HQ and every tenant with a sync timer; a change is an installer re-embed, re-sign and release, plus a transition window for old timers | the first release that ships `odile-support-sync.timer` to a tenant; before that a rewrite is one merge |
| Reuse the seed signing key | **two-way** — the document carries the cert chain, so a dedicated grant-signing key is a server-side change and a new certificate; no guest change | the first grant signed on a production tenant (history keeps the old signature) |
| Fleet key vs per-tenant | **two-way** — the document names the key, so per-tenant keys need no guest change | nothing; the wire field is the door |
| Both countdown and session list | **two-way** — additive report fields; the list can be dropped or kept | a published public sentence that promises it (§5's row) |
| The `grants` columns and `grant_reports` | **two-way** — additive migration, no pre-existing rows; rollback is a drop | the first real grant row (history is the record) |
| The access-model note (§3.5) | **one-way in the field** — once a release ships a signing-key-driven grant, the ability exists on every tenant; a later retreat to a user-held proof is a new mechanism and a public re-cut | the first tenant that runs the sync timer |

---

## 4. Alternatives rejected

**A2 — the account page calls a guest endpoint through the browser's form.**
Cost: a new internet-facing write endpoint on every guest beside `/verify` (a root
program behind Caddy that edits `authorized_keys`); the account page's CSP
(`form-action 'self'`) widened to the tenant origin; the form carries the signed grant
as a hidden field; no timer. Rejected because a revoke pressed while the guest is
unreachable is not delivered and has no retry, a replayed old form would need the
tombstone rule a pull gets for free, and it is a second public write surface for the
same job. Who pays: Odile builds it and the tester pays the failure (a switch that
does not work when the machine is down). Full privacy-first row in §3.6.
**A3 — HQ's server calls the guest endpoint.** Adds an HQ→guest write path after
provision (against B-once's "no HQ→guest write path"), the same offline failure, and a
new network path from HQ to every tenant. Rejected. Cost: a new trust-boundary
direction; who pays: everyone's model of who can write a tenant.
**A4 — two-step: the account page records a request, the user confirms on the guest's
own sign-in page.** Keeps the pre-S1 property (the proof is a credential the user
holds on the machine — the machine's sign-in password, whose hash the guest owns; HQ's
copy is stale after a change on the machine); the guest's first-visit service still
runs while the Webapp is down, so the "workspace stopped" case works. Rejected as the
recommendation because it is two actions across two origins, the user may not remember
a machine sign-in that has diverged from the account password (D-11), and it
fails S1 exit criterion 1 as written. Who pays: the tester (friction) and the roadmap
(a re-cut). Held as the fallback if Savio declines the boundary in §3.5.
**A5 — keep the CLI/agent path.** Cost nothing new; rejected because it fails exactly
when the workspace is the thing that is broken — the gate's whole reason.
**B2 — per-tenant support keys.** Rejected: N private keys at HQ (or N operator-held
files) for a blast radius the grant's time-box and the default-off line already bound;
a key store at HQ is what the product says does not exist. Cost: a store, issuance,
per-tenant rotation; who pays: Odile operations and the audit story. Kept as a later
change if a need appears; the document already names the key.
**B3 — one key per support operator.** Not rejected as a principle — the document's
public key field admits it and the fleet key is the single-operator case of it. Not
adopted now because there is one operator and a second offline key is a rotation for
which nobody is waiting; if the team grows, each operator gets a key and a grant names
one. Who pays: Odile operations (one more offline key to hold, rotate and name in the
runbook); the tester pays nothing.
**C2 — countdown only.** Rejected: ROADMAP §2.1 and S1 exit criterion 2 say the page
shows the session, and "watch a support session" is the tester's proof the handover is
real. Saves one report field and one sentence; fails the gate. Who pays: the tester
(cannot see the session) and the gate (exit criterion 2 fails).
**C3 — log only.** Rejected: the tester's first question is how long the door is open;
the expiry is already in the row and rendering it is free. Who pays: the tester
(cannot see how long is left) for no saving — the report fields and row read are the
same as C1.
**The "make the user's press a cryptographic signature" family** (a browser key, a
recovery-code-derived key, a per-account device key): it would keep I2's key-material
form, but the account page is no-JS by design (CSP `default-src 'none'` and the legal
pages' no-JS test), the account has no device key in alpha.0 (no app, no 2FA — D-1),
and a recovery-code signer means typing the code on every grant, which is neither
"super easy" nor a small card. Rejected for S1; named so the §3.5 choice is explicit.

---

## 5. `docs/CLAIMS.md` and the public copy each surface needs

No approved sentence changes meaning except the one Data-handling row below, which is
**proposed on Savio's / the Product Lead's desk and is not approved until they say
so**. The Access row and the caveat §3.5 requires are the same Savio decision as the
boundary itself — not a separate or optional item (see the Access row below).

| Surface | Approved rows it carries (verbatim or a meaning-preserving subset) | Change |
|---|---|---|
| Account page — **Grant support** confirmation | "Support access exists only when you grant it, for as long as you grant it." · "A support grant is a time-boxed door into the running machine. It ends for new logins when it expires or you revoke it." · "A grant is a handover, not a peek." · "A grant can read the mounted disk, every file, the agent's memory and past prompts, the sign-in hash, and the backup key the machine holds, derived from your recovery code." · "It can add a LUKS keyslot or copy the volume key, so it can keep disk access after the grant." | **None** — the rows are the deck's. The page must not use "A root shell, for 24 hours — only when you grant it." next to a 72-hour choice, because "for 24 hours" is not the selected duration |
| Account page — **live** and **ended** states, session list, End session | "Expiry and revoke block new logins. An open session keeps running until it exits or you kill it." · "The grant log is written on the machine; a root shell can edit it." · (post-revoke checklist, deck §5) "…ask the agent to check `authorized_keys`, `cryptsetup luksDump` and `crontab -l` after revoke." | **None** for the sentences; **new Data-handling row below** for the actor and the session times the page shows |
| Account page — out-of-band notice | a machine-reported fact ("your machine reports a support grant this page did not start"); no privacy/security property is asserted | Product Lead copy review; no deck row |
| `web/privacy.html` inventory | every new column must be named (`grants.grant_id`, `grants.actor`, `grants.end_sessions_at`, `grants.closed_at`, `grant_reports.*`) — `tests/test_legal.py` fails otherwise | **factual table edit**, with the row below |
| `docs/CLAIMS.md` §1 Data handling — the grant row sentence | today: "A support grant is the reason, the start and the expiry at HQ, and a line in the log on your machine." | **PROPOSED RE-CUT — NOT APPROVED. Savio / Product Lead.** Candidate: "A support grant is the reason, the start, the expiry and who started it at HQ, the session times the machine reports, and a line in the log on your machine." |
| `docs/CLAIMS.md` §1 Access — the core row and the §3 gaps | "No one at Odile can log in unless you grant it: no standing key, no root password, no disk passphrase." and the three gaps | **Part of the §3.5 Savio decision — NOT APPROVED. Savio / Product Lead.** If the boundary is accepted, the row needs its caveat in the same sign-off — either a fourth gap sentence (candidate in §3.5) or a re-cut of the row's first sentence — and the gate must not publish an accepted channel under the uncaveated row. This card writes neither |
| Machine `/verify` | already carries the support-access row and the access report's `support grant OPEN` row | none; the channel writes the same state |

The exact approved rows for the handover copy are the ones §1 of `docs/CLAIMS.md`
carries under *Access* and *First run and support*; the build card for the account page
pins them with the existing claims tests. No new price, provider or reliability
sentence is added. The 72-hour ceiling and the 24-hour default are control bounds, not
claims.

---

## 6. The S1 build cards this unblocks, and what the exit criteria are judged on

**Cards the S1 gate cuts from this ADR** (names only; ids are the gate's):

| Card | Scope | Depends on |
|---|---|---|
| **S1-C1 — the control's record and the account-page control** | `grants` columns (`grant_id`, `actor`, `end_sessions_at`, `closed_at`), the `grants_one_open` index, `grant_reports` keyed by `tenant_id` with the `none` row shape and its CHECK; the Support access section in `app.py` / `web/account.html` with the form (reason, 24 default, 1–72), POST→303, same-origin + session gates, the one-live-grant transaction, and the handover copy; unit tests including the double-submit race and the tenant-keyed report overwrite (a `state: none` report replaces the previous one); the privacy inventory cells and the deck row in the same commit once §5 is approved | §5's Data-handling row approval (Savio / Product Lead) and the §3.5 Savio decision (boundary + Access-row caveat) |
| **S1-C2 — the signed fetch and the report at HQ** | `POST /tenant/support-grant` on `seed/seed.py serve`, the `@odile_support_grant path /tenant/support-grant` matcher in `deploy/seed/odile-seed.caddy` → `127.0.0.1:8081` (beside `@seed`, ahead of the `:8080` catch-all), heartbeat-key request verification (the `_tenant_recovery` shape), the live/expired/revoked/null computation, the signed `odile.support-grant.v1` answer with the certificate chain, `poll_after_seconds` 30/10, the `grant_reports` write keyed by `tenant_id` (including `state: none`, the `live`/`ended`/`none` pairings, 400 on a broken pairing), the body caps and 409/401 statuses; tests: signature, tamper, stale id, unknown schema, revoked/expired/null, clock, `none` report | S1-C1 (the schema) |
| **S1-C3 — the guest's `odile-support sync` and its timer** | `sync` in `support/odile_support.py`: verify the document (cert against the release anchors, `signing_key_sha256`, signature, slug, caps, key fingerprint), the state's `source`, `creation_watermark` and `next_poll_at`, the apply table in §3.1.2 (including the "not later than the watermark" refusal and the CLI-later case), the tombstone/replay rule, the `end_sessions` signal, the report (including `state: none` with null `grant_id`/`source`/`expires_at`); `odile-support-sync.timer` with `OnUnitActiveSec=10s` installed from first boot by the installer, and the fixed-10 s-tick / skip-until-`next_poll_at` cadence; the `session` wrapper writing its pid/tty record for **End session**; the embed (`installer/embed_support.py`), the re-sign and the release cut; tests with a fake HQ and a throwaway `--root`: the toggle (a grant is fetched on the first tick once due, skipped before `next_poll_at`), the 30 s idle / 10 s live intervals, the unit file's repeating trigger, the boot rewrite; a driven version of the whole path | S1-C1, S1-C2 |
| **S1-C4 — the view: countdown, session list, End session, out-of-band, checklist** | the six states of §3.3 from the row + the report; the 30-second meta refresh while pending/live; the session list (capped 20, escaped); **End session** writing `end_sessions_at`; the stale-report rule (2 minutes → "waiting for your machine"); the out-of-band notice; the post-revoke checklist; the page renders script-free at this cut (any script added is same-origin first-party only, `BRAND.md` §Interaction, and re-cuts the CSP in that card); claims and legal tests; the copy pins | S1-C1, S1-C2, §5 approved |
| **S1-C5 — the runbook and the S1 drill** | `docs/runbooks/support.md` extended (the channel, the timer, the recovery, the rotation in §3.2, the operator's custody line, and the drill steps with a script under `tools/`), the S1 evidence run on the bench with a two-minute grant row for the expiry leg, a recording on a phone and a laptop, the tester walk | S1-C3, S1-C4 |

The gate may merge C4 into C1 (the page's state and the view are one screen); it may
not fold C2 or C3 into another card — the wire contract and the guest program are the
two halves the gate needs separately verifiable.

**What each S1 exit criterion is judged on** (`docs/backlog.yaml` gate `S1`):

| # | Exit criterion | The measurement that decides it |
|---|---|---|
| 1 | a signed-in tester starts a grant in one action, with a reason and a duration (24 default, 72 max), and the page shows the grant live with its expiry | the account page's POST: one row in `grants` with the reason, `created_at`, `expires_at`, `actor`; the page's live state after the machine's report; the guest's state file and `/verify`; a reload after the 303 creates no second row (the unique index refuses it) |
| 2 | the control works with the workspace stopped: Webapp down, machine up — a grant starts, a session opens, the page shows the session | the drill with `odile-agent.service` stopped: the grant POST writes the row; the sync timer (root, independent) installs the line ≤ 30 s; `ssh` through the forced command opens; the next report lists the session **open**; the page shows it with the countdown |
| 3 | the key is behind a forced command; a session writes `event=start` and `event=end`; a command outside the forced command is refused; `/verify` shows the grant | the machine's `/var/log/odile-support.log` lines with the grant id; the `authorized_keys` line carrying `command="… session"` and the four refusal options, so a client-supplied command is not executed (it rides `SSH_ORIGINAL_COMMAND` into the log's `command=` field and the wrapper starts the login shell) and a port-forward or agent-forward attempt is refused; `/verify`'s `support access` row shows the grant live with expiry, reason and fingerprint; `verify_and_unlock.sh --mode access` shows the sixth row while live |
| 4 | expiry ends new logins: after the chosen hours the line is gone, the machine records the expiry, an SSH attempt is refused | the expiry leg: a row written with `expires_at` two minutes out through the same handler/signer (so the document is real), the guest's tick installs it, then at `expires_at` `event=expire`, the line removed, `ssh` exit 255 `Permission denied (publickey)`, `/verify` says expired; and the same with the sync timer stopped, proving the forced command refuses from the state alone |
| 5 | revoke ends new logins immediately; the same control ends an open session in one action; an open session nobody ends keeps running; the page tells the tester what a grant could leave behind and how to check | the revoke leg: press **Revoke**, the page's "Revoking" until the machine's report agrees (≤ 10 s with a live poll), the line removed, a new `ssh` refused, `event=revoke via=account-page`; an open session still listed **open** and ended by **End session** in ≤ 10 s (`event=end signal=SIGTERM`); a second session left running until it exits; the page's handover rows and post-revoke checklist read against the deck |
| 6 | default is no grant: before a grant and after revoke or expiry, `authorized_keys` holds no `odile-support` line, the machine says no grant, `/verify` agrees; HQ records the reason, the start and the expiry | the default checks (`grep -c odile-support /root/.ssh/authorized_keys` → 0; `odile-support status` → `no grant`; `/verify` `no grant`); the `grants` row with reason, `created_at`, `expires_at` (and the §5 actor once approved); after revoke/expiry the row's `revoked_at`/`closed_at` and the machine's tombstone |
| 7 | a tester who did not build it grants, watches a session, revokes and reads the log unaided on the bench, on a phone and a laptop; the copy on the screen carries no unapproved claim | the recorded tester walk (phone + laptop, workspace stopped); the copy ledger: every sentence on the account page mapped to a deck row (§5) or a factual state notice; `tools/claims_lint.py`, `tests/test_legal.py`, `tests/test_claims.py`, the no-JS test; the claim approval recorded |

---

## 7. What the build cards may not re-decide

- The control is the account page at HQ; no guest-side control form.
- The channel is guest-initiated pull; no guest endpoint the account page calls, no
  HQ→guest call.
- The request is signed by the heartbeat key (no new credential); the answer is signed
  by a release-certified key and carries the certificate chain; the guest verifies the
  chain and the exact bytes before acting.
- One live grant per machine (`grants_one_open`); one key line; the newest creation
  wins between the CLI and the channel (one `creation_watermark`; a creation equal to
  or older than it is refused); sync never touches a `source: cli` grant.
- The forced command, its options and the state's shape stay what ODL-217 proved; the
  channel writes the same line.
- Expiry is local and absolute; a failed poll changes nothing; a signed no-row answer
  closes only a channel grant; replayed documents are refused by the creation
  watermark and tombstone.
- The channel's trigger is the fixed 10 s tick (`odile-support-sync.timer` with
  `OnUnitActiveSec=10s`), the cadence is `poll_after_seconds` honoured by
  `next_poll_at` skip inside `sync`, and every latency bound is stated against that
  tick (plus 1 s timer accuracy) — S1-C3 does not re-cut it.
- `grant_reports` is keyed by `tenant_id` (one latest report per machine), not by
  grant id; a `state: none` report with null `grant_id`/`source`/`expires_at` is a
  legal, stored shape the page reads for **off**, **requested** and the stale-report
  rule.
- The 72-hour ceiling is on this control (the CLI's 720 stays); the reason is required
  and capped at 200 characters; the duration is whole hours 1–72 with 24 default.
- The document schema name and fields; unknown fields ignored, unknown state refused.
- The report carries session times only (≤ 20, capped) — never an IP address, never a
  command, never file content.
- The fleet support key, its public half in the seed config and the document, its
  private half off HQ; no per-tenant key store at HQ; no secret in git.
- The view is both the countdown and the session list; no JavaScript; no new public
  sentence until §5 is approved.

## 8. Open items

1. **Savio (access model — one decision, and no channel card before it):** accept the
   §3.5 boundary (the recommendation) or re-cut S1 exit criterion 1 to the two-step
   A4 confirmation and keep the pre-S1 property; and in the same sign-off settle the
   Access row's caveat in §5 (the fourth gap sentence or a re-cut of the row) — the
   boundary is not separable from the sentence the deck states beside it.
2. **Savio / Product Lead (copy):** approve the Data-handling re-cut in §5 and the
   privacy inventory fields (the Access-row caveat is item 1). The C1 migration
   card's inventory edit waits on it.
3. **Security (walk-through, not a blocker):** the §3.5 table read against the code
   path once S1-C2's signer exists, the way Security reads a trust-boundary ADR:
   Status, every dated note, each Can/Cannot cell against the code path it names.
4. **Build (recorded in the runbook, not this card):** the operator's custody line for
   the fleet key (where the private half is held, the public key's fingerprint, the
   date checked) and the rotation record.
