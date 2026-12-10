# Odile Mobile — the pinned Hermes Mini plugin at `/m/`: Security's verdict

> Superseded 2026-12-10 (t_eb52d186, DECISION-odile-mobile §12)
>
> The tree this verdict audited is retired by ODL-1040: no tenant ships it, the
> plugin embed and the per-tenant flag are gone, and `GET /m` and every path
> under it answer `302 /` with `Cache-Control: no-store`. The verdict is kept,
> not deleted.
>
> **Surviving rows** — C4 (a push payload names a kind and ids, never a
> message, command, question or reply), C5 (sign-out revokes the subscription
> and clears the store), C6 (iOS always shows the notification), C7 (the `/m/`
> headers and the CSP: `frame-ancestors 'none'`, `nosniff`, `no-referrer`) and
> C11 (PWA and service-worker scope stay under `/m/`). They are the bar
> ODL-1041 must meet for the push half, and its DoD names all five; nothing
> here assumes them. The auth/denial rows this verdict shares with ADR-010 §2
> and §5.3 — one session cookie, one sign-in, one same-origin `next`, and no
> `/m*` glob that would swallow `/manifest` — are unchanged and still true.
> **Retired with the tree:** C1, C2, C3, C8, C9, C10 and C12 (the plugin's own
> routes, patches, referrer leaks, GET writes and narration pin).

**Card:** `t_6b247887` (ODL-1027) · **Date:** 2026-12-07 · **Seat:** Security
**Subject:** adopting the community Hermes Mini plugin in an Odile tenant as the
phone surface at `/m/`, per `docs/product/DECISION-odile-mobile.md` §7.
**Audited tree:** `2e462f6904a09e8d9cac296457a6c8483570d860` (tag `v0.4.3`,
tree `09c6351d1cdbab5b4c107c4a4810a23155ffd0aa`), MIT, read-only at
`/var/tmp/odile-mini-spike/src`; live probe of the disposable spike at
<https://mini.odile.fyi/m/>.
**Not audited:** the catalog pin (`a8e79bf5…`, version `0.2.1`), any later tag
(`v0.4.4` … `v0.5.0` exist in the clone), and the `/m/` route itself — it does
not exist in the pinned source; ODL-1029 builds it.

## Verdict

**`SECURITY: PASS WITH CONDITIONS`** — twelve conditions (C1–C12), each a patch
the Builder can apply with a test that proves it. No condition needs Savio's
acceptance, so **no human card is opened**. The one residual this adoption keeps
is the memo's own: third-party code running in-process with the tenant user's
access, owner **Savio** (`DECISION-odile-mobile.md` §7).

If C1, C4, C5, C6 and C7 do not land, the flag must stay off: those five are
what separate "the plugin works" from "the plugin is safe to hand a tenant".

The Product Lead's §7 conditions were the starting point. This audit verifies
them, re-scopes two (sign-out, narration), adds three the memo does not name —
the `pre_tool_call` tar regex (C3), the referrer leaks (C8) and PWA/service-worker
scope (C11) — and turns the memo's narration condition into a testable pin that
also covers the dictation lane (C12).

## 1. What is being trusted

The plugin's own `plugin.yaml` says `kind: standalone`, no Python dependencies,
and six hooks (`pre_tool_call`, `pre_approval_request`, `on_human_input_request`,
`post_llm_call`, `pre_llm_call`, `transform_tool_result`) plus a gateway
platform registration for scheduled-job delivery (`bridge.py:register_platform`).

Hermes' default `plugins.isolation` is `in_process`, and the tenant's gateway
mounts the dashboard (and through it every plugin router) inside the gateway
process (`gateway/run_api.py:49-55`; the tenant unit runs
`hermes gateway run`, `deploy/image/tenant.service:25-27`). So the plugin runs
**as the tenant user, inside the gateway process**, and can:

- read and write `$HERMES_HOME/state.db` (it does: `SessionStore` in
  `__init__.py:392`, `bridge.py:195`, and direct SQLite in `plugin_api.py`);
- read `$HERMES_HOME/.env`, `config.yaml`, the NEAR AI key at
  `/etc/odile/key.env` when the user is root-capable, and the VAPID key it
  writes itself;
- open network connections (it does: `httpx` POSTs to push endpoints,
  `push_store.py:513-527`);
- kill and restart the gateway (it does: `plugin_api.py:3766-3772`).

At the prompt layer it adds a turn rule **to app chats only** (`pre_llm_call`
returns a `context` string; the hook checks the session is an app chat),
appends a progress-update request to tool results during long turns
(`transform_tool_result`), and pre-approves nothing: `pre_tool_call` only
*blocks* edits to its own package directory, and the approval card still comes
from Hermes. Other surfaces' prompts are untouched.

That is not a new privilege: it is exactly the access the agent already has. It
adds **no operator key, no HQ reach, no new listener, no new cookie** (the
plugin sets no `Set-Cookie`), and no operator login: `/m/` is served on the
tenant origin behind the tenant's own sign-in. What it does add is a **third
party inside the trust boundary**, pinned and vendored, which is why the memo's
residual stays with Savio and why the pin is a condition (C10), not a footnote.

**Verdict: PASS, residual named.** The boundary is the tenant user's own; the
supply chain is where the risk lives.

## 2. Pinned facts (the pin, not the catalog)

| Fact | Value | Command |
|---|---|---|
| HEAD | `2e462f6904a09e8d9cac296457a6c8483570d860` | `git rev-parse HEAD` |
| Tag | `v0.4.3`, annotated, **unsigned** | `git describe --tags --exact-match`; `git tag -v v0.4.3` → `error: no signature found` |
| Commit signatures | none in the last 20 (`%G?` = `N`) | `git log --format='%h %G? %s' -20` |
| Contributors | 2 (`iEatCode4Breakfast` 228, `Hossam El Amraoui` 11) | `git shortlog -sn --all` |
| Age at pin | first commit 2026-11-09 | `git log --reverse --format='%h %ci %s' \| head -2` |
| Tree | `09c6351d1cdbab5b4c107c4a4810a23155ffd0aa` | `git rev-parse HEAD^{tree}` |
| Hermes requirement | `>=0.23.0`; Odile pins `v0.23.3` (`e89b13c7…`) | `plugin.yaml`; `installer/odile_install.py:136-137` |
| **Catalog pin** | **`a8e79bf5…`, version `0.2.1`** — a different, older tree | `grep 'sha:\|version:' /root/.hermes/hermes-agent/plugin-catalog/hermes-mini.yaml` |
| Tests | 477 tests, 135 skipped, **OK** in a clean-home namespace | see §7 evidence E11 |

Installing by name from the Hermes catalog gives **version 0.2.1**, not the
audited 0.4.3. The Builder must vendor the tree at the SHA above; C10 makes
that testable, and `grep -R a8e79bf5` in the tenant payload must find nothing.

## 3. Egress map — every remote destination

Method: `grep -RInE 'https?://'` over production Python/JS/HTML (tests and
`vendor/` excluded), plus a live header/DOM check of the shell. The plugin
contains **no provider URL at all**: chat rides the same-origin
`/api/ws` JSON-RPC and the gateway owns provider selection.

| Destination | What leaves the tenant | When | Who sees it |
|---|---|---|---|
| **NEAR AI** (`https://cloud-api.near.ai/v1`), via the gateway's main route | Whole turn: prompt, attached images (base64), files, tool calls and results, reply, plugin prompt sections | every message | NEAR AI enclave (TEE); Odile's servers never see it |
| **Narration aux model** — same main route (`auxiliary.title_generation`, `provider: auto`, `inherit_from`; possibly a fast model on the same provider), i.e. NEAR AI | Request ≤300 chars; per step: tool name ≤80, status ≤20, JSON args ≤200, host summary ≤200, thinking/interim ≤400; tree title ≤90; ≤20 prior steps ≤110 | during an app turn while the page is visible | same enclave; **not** a separate provider (verified in Hermes' `_main_route_target`: `auto` = the main provider and base URL) |
| **Web Push** — `fcm.googleapis.com`, `push.services.mozilla.com`, `web.push.apple.com`, `*.notify.windows.com` (allowlist `plugin_api.py:168-190`) | RFC 8291 AES-128-GCM payload: `kind`, `title` ≤120, `body` ≤180, `session_id`, `tag`, `ts`, `message_id`, `match` ≤200 (today: message text — C4) | opt-in, only after the bell is enabled | the push service sees ciphertext + endpoint/TTL/size/timing; **the lock screen sees plaintext** |
| **Remote image in a reply** — any `https` host the model writes | GET of that URL: tenant IP, timing, URL; `referrerpolicy=no-referrer`, no credentials | opt-in (model output) | that host |
| **Activity thumbnail** — https ref in a tool step | same as above, `no-referrer` | opt-in (model/tool output) | that host |
| **Link the model wrote** | navigation on click; `rel="noopener noreferrer"` | user click | the target site |
| **Connector OAuth page** (`connects`) | authorization URL opened in a new tab; `window.open(..., "noopener")` — **Referer may carry the tenant origin** (C8) | user tap | the provider's authorize page |
| **Viewer "Download"** on a remote image (`app.js:4144`) | cross-origin GET with default referrer policy (C8) | user tap | that host |
| **Dictation** — `POST /api/audio/transcribe` (same origin) | recorded audio; Hermes' STT provider resolves from `stt` config; **default is local faster-whisper** (`tools/transcription_tools.py:4`), and Odile's tenant template sets no `stt` block → audio stays on the machine | opt-in per dictation | nobody, unless a remote `stt.provider` is later set (C12) |
| **Wiki links** | href rewritten for display; **no server-side preview/unfurl and no HTTP client in the plugin** | never fetched | — |
| **Login** | same-origin `/login` on a 401 | conditional | — |

Two footnotes: the VAPID `sub` claim falls back to `https://hermes-mini.invalid`
(RFC 2606 reserved; never fetched — `push_store.py:69-70`), and every
`subprocess` call (ffmpeg for audio metadata, xclip for the computer viewer,
the restart `bash -c`) is local to the guest. No other network client exists:
`requests`/`urllib.request`/`aiohttp` are absent; the only outbound client is
`httpx` in `push_store.py`. There is no server-side link preview or unfurl.

**Telemetry: none.** A case-insensitive sweep for `sentry|posthog|gtag|segment|
mixpanel|datadog|plausible|umami|amplitude|matomo|sendBeacon` over non-vendor
code returns only false positives (`segment` as a stream field in `app.js`);
the shell has no external script, stylesheet, font, `@import`, CDN URL,
`preconnect` or `dns-prefetch`; the CSS has no `url()`/`@font-face`.
`README.md:377`'s "no telemetry, no analytics, no update checks" is true.

**"No third-party requests" would be false for `/m/`.** The public-site row
(`docs/CLAIMS.md` §1 *Data handling*) covers Odile's own pages, not a logged-in
app whose agent output can embed a remote image and whose push is opt-in. Do not
extend that sentence to `/m/`; if a phone sentence is ever wanted, it must be a
new deck row naming push, remote images and links.

**The plugin's own catalogue sentence is half true.** It describes the plugin as
"served from the dashboard behind its login (no own port)". That is true of the
**API routes** — every one is behind the tenant's sign-in — and false of the
**static page**: `/dashboard-plugins/hermes-mini/index.html` answers 200 with no
cookie (§7 E4/E8), by design, because a browser cannot attach a cookie to a
`<script src>`. The page carries no data; nothing is disclosed. Do not repeat
"behind the login" about `/m/` as a whole — say "`/m/`'s API is behind the
tenant's sign-in; its shell is public and empty".

**Verdict: PASS on "no telemetry"; the egress map above is the sentence to use.**

## 4. Findings

Severity is the risk *as shipped at the pin* to an Odile tenant whose user is
root on the machine. "Fails today" means the claim/behaviour is not true of the
pinned tree and a condition clears it.

| # | Area | Finding | Severity | Verdict | Condition |
|---|---|---|---|---|---|
| **F1** | Availability | `POST /gateway/restart` runs `bash -c` → `hermes gateway restart -y --detach`, then `kill <os.getpid()>`, then `exec hermes dashboard --port 9119`. On Odile the route's pid **is** the gateway serving 9130; `hermes dashboard` refuses to start when the live host record already serves 9130 (`main_dashboard.py:933-939`), so the webapp returns only through `gateway restart` + systemd `Restart=always`. A failed restart path leaves tenant `/m/` and `/` down. Auth-gated; never exercised on the spike (it runs a standalone `hermes dashboard --port 9200 --isolated`) | High (availability) | **fails today** | **C1** |
| **F2** | Availability | Model output goes to highlight.js 11.12.0 with **no size cap** (`md.js:67-70,142,264`). The vendored `bash` grammar is quadratic: measured 10 KB 128 ms, 20 KB 376 ms, **40 KB 1.59 s** (4× per doubling). 14 grammars are loaded, including markdown/rust/json with known quadratic cases. CVE-2026-133937 (highlight.js ≤11.12.0, livescript grammar) is real but livescript is *not* loaded | High (client DoS) | **fails today** | **C2** |
| **F3** | Availability | `pre_tool_call`'s plugin self-edit guard contains `\btar\s+[^\|;&]*-?x` in `_SHELL_WRITE_CMDS` (`__init__.py:524-531`), searched over the model's terminal command. Measured **20 KB 1.57 s, 40 KB 5.13 s, 80 KB 20.3 s**; Hermes caps hooks at 30 s and `pre_tool_call` is fail-closed, so a long command that mentions `plugins/hermes-mini` blocks the tool | Medium (agent self-DoS) | **fails today** | **C3** |
| **F4** | Privacy | Push payloads carry content: reply `body` 180 chars + `match` ≤200 chars of the **raw reply**; approval `body` = tool description **or the literal shell command**; clarify `body` = the question; job `body` = the result; reply `title` = chat title on side chats. The lock screen renders it. Approval notifications also carry **Approve/Deny actions**, so a lock-screen tap answers an approval the user never saw | High (privacy) | **fails today** | **C4** |
| **F5** | Privacy | No sign-out handling anywhere (`grep -riE 'logout\|sign_out\|signout'` over non-vendor code → 0 hits). A PushSubscription is origin-level and carries no identity; `subscriptions.json` has no account/device id, no device list, no remote revoke. A phone stays subscribed after sign-out and keeps receiving notifications until the bell is turned off | High (privacy) | **fails today** | **C5** |
| **F6** | Privacy/availability | The service worker returns **before** `showNotification()` when a window is visible and focused (`sw.js:266`). Android is fine; WebKit treats that as a silent push and can drop the subscription after repeated silent pushes. There is **no `pushsubscriptionchange` handler**, so an endpoint rotation silently ends delivery | Medium | **fails today** | **C6** |
| **F7** | XSS / headers | `/m/index.html` is served with `Cache-Control` only — **no CSP, no `frame-ancestors`, no `nosniff`, no `Referrer-Policy`** (live, §7 E4). DOMPurify 3.4.17 sanitises every model-controlled HTML path with a strong allowlist (`RETURN_DOM`, `ALLOW_DATA_ATTR:false`, 42 tags, 12 attributes, no `IN_PLACE`, no `SAFE_FOR_TEMPLATES`); links and images are narrowed again after sanitising. Two open DOMPurify advisories (HIGH `GHSA-hrxw-jjj6-2g2j` fixed 3.5.0; MODERATE `GHSA-qm7q-q8h9-jg8q` fixed 3.4.18) are `SAFE_FOR_TEMPLATES`-only and **not reachable in this config**. So this is a defence-in-depth gap, not an XSS proof | Medium (defence in depth) | **fails today** | **C7** |
| **F8** | Privacy (minor) | The viewer's Download re-fetches a cross-origin image with the default referrer (`app.js:4144`), and the connector OAuth link uses only `"noopener"` (`app.js:6136`), so the tenant origin can leak to those sites | Low | **fails today** | **C8** |
| **F9** | Config write on GET | `GET /status` calls `_ensure_home_target()` and writes `platforms.hermes-mini.home_channel` + `enabled: true` to `$HERMES_HOME/config.yaml` on first load (`plugin_api.py:4374-4395`); `GET /seen`, `/activity/{sid}` and `/bookmarks` write too. Auth-gated, idempotent after the first write | Low | **PASS, named** | **C9** |
| **F10** | Disclosure | `/status` and `/settings` return absolute `config_dir`, `data_dir`, `config_path`; no pid, no version, no secret (live, §7 E6/E7). Auth-gated; the tenant user is root on the box | Low | **PASS, named** | **C9** |
| **F11** | Auth / CSRF | Every plugin route sits under `/api/plugins/hermes-mini/` and inherits the app's auth middleware — live unauthenticated probe answers **401** `no_cookie`. The router itself carries no auth dependency, so a future mount outside `/api/` in loopback mode would be open (C11 guards the only planned mount). Cookies: `HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS; cookie writes reject wrong `Origin`/`Sec-Fetch-Site`; **no CSRF token**, GET is exempt — same-site subresources do not carry Lax cookies, so the exposed GET writes are top-level-navigation only. `/m/` has no session ticket; the noVNC viewer uses a 30 s single-use display ticket | — | **PASS** | — |
| **F12** | Data lifecycle | Plugin state is `$HERMES_HOME/data/hermes-mini/` (VAPID key 0600 in a 0700 dir; subscriptions/muted/app-chats/todos/bookmarks/activity/seen/inbox/pin/gateway-events 0600; plugin state is fsynced, push state is atomic but not — F16; 20-subscription cap). No plaintext secret beyond the VAPID private key (by design) and no secret in logs or argv. Browser caches: shell only (`hermes-mini-v146`) and the Android share-target cache (files, unencrypted, local, ≤1 h). A lost VAPID key silently voids every subscription; the nightly backup covers the tenant home and the restore takes `--include <home>`, so the key is inside it — the canary must prove it comes back | — | **PASS** | **C9** (backup assertion) |
| **F13** | Supply chain | One maintainer, two contributors, ~4 weeks old at the pin, unsigned tag and commits, no release checksums, catalog pin is a different tree (0.2.1). Install-by-name is the risk; the audited SHA must be vendored | High (supply chain) | **fails today** | **C10** |
| **F14** | PWA scope | The pinned manifest is `start_url`/`scope` `/dashboard-plugins/hermes-mini/`; the SW registers with `{scope:"./"}` and its fetch handler only touches files inside its scope. Served at `/m/` this is right **only if** `sw.js` is served from `/m/` and the manifest is rewritten. A SW registered at the origin root would control `/` and the desktop app | Medium (integration) | **conditional on the build** | **C11** |
| **F15** | Dictation | The mic is offered whenever `stt` is not explicitly disabled; Hermes' default is local faster-whisper (no egress), but a later `stt.provider` on a tenant silently changes the egress map | Low (conditional) | **PASS, pinned** | **C12** |
| **F16** | Durability | `push_store._atomic_write` (`push_store.py:132-146`) does `mkstemp` → `chmod 0600` → `os.replace` with **no fsync**; a host crash right after enabling can lose the newest VAPID key or subscription. A replaced VAPID key makes every push service reject the JWT, so delivery dies **silently** — the only recovery is toggling the bell off and on | Low (durability) | **PASS, named** | **C9** |

## 5. Conditions — exact patches and the tests that prove them

Each condition names the vendored file and symbol, the change, and a test the
Builder adds. "Vendored" means the copy Odile ships (C10), not a patch sent
upstream.

**C1 — disable the Restart control and the route.**
`dashboard/plugin_api.py::gateway_restart` — after the 60 s guard, return
`JSONResponse({"ok": False, "disabled": "odile-gateway-hosted"})` before
`_gateway_status()`/`subprocess.Popen`. `dashboard/app.js` — remove the
`#restartBtn` element or hide it unconditionally (drop the handler at
`app.js:8508-8561`).
*Test:* `tests/test_odile_restart_disabled.py` — POST `/gateway/restart` returns
`disabled` and no `Popen` runs (mock); the shipped `index.html`/`app.js` render
no restart control under `/m/`. Canary: the button is absent on the phone.

**C2 — cap highlighted code.**
`dashboard/md.js::highlightCode` — `if (text.length > 20000) return
escapeHtml(text);` before `hljs.highlight`; the fence renderer marks the block
"code too large to highlight" (a `class`, not a claim).
*Test:* `tests/test_odile_highlight_cap.py` — a 40 KB `bash` fence returns
escaped text and renders in < 50 ms (node fixture with the vendored grammar);
a 2 KB fence still highlights.

**C3 — make the tar guard cheap.**
`__init__.py::_SHELL_WRITE_CMDS` — replace `\btar\s+[^|;&]*-?x` with a
segment check: split the command on `[|;&]`, and treat a segment as a tar
extract when its first word is `tar` and any later word starts with `-` and
contains `x`. Keep the existing planted positives passing.
*Test:* `tests/test_odile_tar_guard.py` — an 80 KB command containing
`plugins/hermes-mini` and many `tar ` tokens completes in < 50 ms and the
guard still answers True for `tar xf plugins/hermes-mini`, False for
`tar cf out.tar plugins/hermes-mini`.

**C4 — content-free push payloads (and no blind approve).**
`__init__.py` — `_pre_approval_request`: body `"Approval needed"`; drop
`description`/`command`. `_on_human_input_request`: body `"A question is
waiting"`; drop the prompt. `_post_llm_call`: body `"New reply"`; drop
`match=_clip(response, 200)` and the side-chat title (title = agent name).
`bridge.py` job notify: body `"Scheduled job finished"`. Keep `kind`,
`session_id`, `message_id`, `tag`, `ts`. `dashboard/sw.js` — set `actions: []`
for every kind, so a lock-screen tap opens the approval card instead of
approving a command the user never saw.
*Test:* `tests/test_odile_push_content_free.py` — build an approval, clarify,
reply and job payload from source strings and assert no payload field contains
any of them; assert the allowed key set; assert the SW source has no
`actions:` array with approve/deny. Canary: a captured lock-screen payload
shows only the generic words.

**C5 — sign-out revokes this phone's subscription.**
`dashboard/app.js` drawer — add a "Sign out" item that (1) POSTs
`/push/unsubscribe` with the current endpoint, (2) `await subscription.unsubscribe()`,
(3) deletes the `hermes-mini-*` caches, (4) `fetch(PREFIX + "/auth/logout",
{method:"POST", credentials:"same-origin"})`, (5) `location.assign(PREFIX + "/login")`.
`docs/product/DECISION-odile-mobile.md` §3 — scope the sentence: a Web Push
subscription is origin-level, so **signing out on `/m/` revokes this phone's
subscription; a desktop sign-out does not reach the phone** (Product Lead edit,
not a public claim).
*Test:* `tests/test_odile_signout.py` — the sign-out path calls
`/push/unsubscribe` before `/auth/logout` (source/route assertion). Canary:
sign out on the phone → the endpoint disappears from `subscriptions.json` and a
subsequent reply delivers no notification.

**C6 — iOS: always show; re-subscribe on rotation.**
`dashboard/sw.js` — delete the focused-window early return (`sw.js:266`) so
every push calls `showNotification`; add a `pushsubscriptionchange` listener
that POSTs `event.newSubscription` (endpoint + `keys`) to `/push/subscribe`.
*Test:* `tests/test_odile_sw_push.py` — source assertions: no early return in
the push handler, a `pushsubscriptionchange` listener exists. Canary on a real
iPhone, focused and closed, plus one rotation simulated in DevTools.

**C7 — headers and CSP on the `/m/` handle.**
`installer/odile_install.py::CADDY_SITE_TEMPLATE` (the tenant block) — this
head has no `/m/` handle yet; ODL-1029 adds it. Inside the handle ODL-1029
adds, set:
`Content-Security-Policy "default-src 'self'; script-src 'self' 'sha256-…' ×4;
style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src
'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self';
object-src 'none'"`, `X-Content-Type-Options "nosniff"`, `Referrer-Policy
"no-referrer"`, `Permissions-Policy "camera=(), microphone=(self),
geolocation=()"`. The four hashes are the four inline `<script>` blocks in the
vendored `index.html` (525/1003/992/794 bytes today).
*Test:* `tests/test_odile_mobile_headers.py` — recompute the sha256 of each
inline script in the shipped page and assert each hash appears in the rendered
Caddy block (a page edit that forgets the header fails); canary
`curl -sI https://<slug>/m/index.html` asserts all four headers and that the
page still boots.

**C8 — stop the two referrer leaks.**
`dashboard/app.js:4144` — `fetch(item.url, {credentials:"same-origin",
referrerPolicy:"no-referrer"})`; `app.js:6136` —
`window.open(conn.openUrl(target), "_blank", "noopener,noreferrer")`.
*Test:* `tests/test_odile_referrer.py` — source assertions on both lines.

**C9 — name the GET writes and the path disclosure; prove idempotence and
backup.**
No code patch. Record in the integration notes and here: the first
authenticated `GET /status` writes `platforms.hermes-mini.home_channel` and
`enabled: true` once; `/seen`, `/activity/{sid}` and `/bookmarks` also write
on GET; `/status` and `/settings` return absolute paths and no secret. The
tenant user is root on the machine, so none of it crosses the boundary.
*Test:* `tests/test_odile_plugin_state.py` — two `/status` loads leave
`config.yaml` byte-identical (idempotent) and the installer's managed-config
merge keeps `platforms.hermes-mini`; a reboot keeps the VAPID key and the
subscription and a push still delivers; the restore drill brings back
`data/hermes-mini/push/vapid_private.pem` (0600) and a push still delivers. The
runbook names the silent-death recovery (toggle the bell off and on), because a
replaced VAPID key is invisible in the UI.

**C10 — vendor the exact commit; never the catalog.**
Ship the tree at `2e462f69…` (tree `09c6351d…`); add MIT + a
`THIRD_PARTY_NOTICES` entry; record `hermes-mini.commit` and
`hermes-mini.tree_sha256` in the signed manifest; no
`hermes plugins install hermes-mini`, no auto-update, no catalog sha.
*Test:* `tests/test_odile_vendor_pin.py` — the vendored tree hashes to the
manifest value; `grep -R a8e79bf5` finds nothing in the tenant payload; the
installer never calls the catalog install path. `make check` green.

**C11 — PWA and service worker stay under `/m/`.**
`dashboard/pwa.json` — `start_url: "/m/"`, `scope: "/m/"`; serve `sw.js` from
`/m/sw.js` so `register("sw.js", {scope:"./"})` resolves to `/m/`; never serve
`sw.js` at the origin root. The plugin API stays at the absolute
`/api/plugins/hermes-mini/` path (the app's `PREFIX` is `""` at `/m/`, verified
against the spike's Caddy shape; the spike already answers `/m/sw.js` 200 and
serves `start_url`/`scope` as `/m/` — §7 E26).
*Test:* `tests/test_odile_pwa_scope.py` — fetch `/m/pwa.json` (start_url/scope
`/m/`), fetch `/m/sw.js` (registration scope `/m/` via a CDP probe), and a
request to `/api/plugins/hermes-mini/status` is never served from the SW cache
(its path is outside `SCOPE_PATH`; `SHELL_SET` contains no API path).

**C12 — pin the two aux lanes.**
`installer/odile_install.py` — leave `stt` unset (local faster-whisper) or
write `stt.provider: local`; leave `auxiliary.title_generation` unset so the
plugin's narration inherits `auto` (= main provider and base URL, NEAR AI).
*Test:* `tests/test_odile_egress_pins.py` — the rendered tenant config has no
remote `stt.provider`, and the resolved narration route
(`plugin_api.py` task defaults + Hermes' `_main_route_target`) equals the main
provider/base URL. Canary: a narration line is produced while the tenant's only
provider is NEAR AI, and `/api/status` shows no second provider key.

## 6. Positive controls preserved

These are real and must survive the vendoring (a patch that drops one is a
regression, not a fix):

- **Sanitiser:** DOMPurify 3.4.17, `RETURN_DOM`, `ALLOW_DATA_ATTR:false`,
  narrow `ALLOWED_TAGS`/`ALLOWED_ATTR`, custom URI regexp; `harden()` narrows
  links to `http(s)`/`mailto` and images to `https`/`data:image` raster, adds
  `rel="noopener noreferrer"` and `referrerpolicy="no-referrer"`; no
  `IN_PLACE`, no `SAFE_FOR_TEMPLATES`, no `eval`/`new Function`/`document.write`.
- **API auth:** all plugin routes under `/api/`, cookie/token gate by
  middleware (live 401 `no_cookie`); static shell public by design and
  data-free. Two host controls (not code in the vendored drop) bound the
  static shell: `hermes_cli/web_routers/dashboard_ui.py:392`
  `_PLUGIN_ASSET_CONTENT_TYPES` is a suffix allowlist, so `.py`, `.yaml` and
  `.md` answer 404 (live), and the host's plugin-path resolver
  (`hermes_cli/agent_plugins.py:207`, `is_relative_to`) blocks traversal.
- **CSRF:** `SameSite=Lax`, `HttpOnly`, `Secure` on HTTPS; wrong
  `Origin`/`Sec-Fetch-Site` rejected on cookie writes. No token — acceptable
  while the only state-changing verbs a cross-site page can reach are the
  GET-writes named in F9.
- **Push crypto:** endpoint allowlist (four hosts + Apple), RFC 8291
  `aes128gcm`, 3000-byte payload cap, 20-subscription cap, TTL 3600,
  `Urgency: high`, 404/410 deletes the subscription, VAPID ES256 JWT with
  `aud`/`exp`/`sub`; no plaintext key in a log or argv.
- **Files:** VAPID private key and every state file 0600, push dir 0700, atomic
  writes — `plugin_api._atomic_json` fsyncs the file and its directory;
  `push_store._atomic_write` is `mkstemp` → `chmod 0600` → `os.replace`, atomic
  but **not fsynced** (F16).
- **No telemetry, no external script/font/CDN**; `README.md`'s "no telemetry"
  is true.
- **noVNC 1.7.0** with the host's 30 s single-use display ticket and clipboard
  only while the human holds control.
- **Self-protection:** `pre_tool_call` blocks a model-driven write to the
  plugin's own directory (`_targets_plugin`), so the agent cannot patch the
  plugin underneath itself; a human editing the vendored copy can.
- **No new cookie, no new listener, no operator key, no HQ reach.**

## 7. Evidence

Commands were run on 2026-12-07 (UTC) against the pinned tree and the
disposable spike. `$SRC=/var/tmp/odile-mini-spike/src`, `$SPIKE=/var/tmp/odile-mini-spike`.

| # | Command | Observed |
|---|---|---|
| E1 | `git rev-parse HEAD; git describe --tags --exact-match; git tag -v v0.4.3` | `2e462f69…`; `v0.4.3`; `error: no signature found` |
| E2 | `git log --format='%h %G? %s' -20` | every row `N` (unsigned) |
| E3 | `grep 'sha:\|version:' /root/.hermes/hermes-agent/plugin-catalog/hermes-mini.yaml` | `sha: a8e79bf5…`; `version: "0.2.1"` |
| E4 | `curl -sS -D - -o /dev/null https://mini.odile.fyi/m/index.html` | `200`; `cache-control: no-store…`; `content-type: text/html`; **no CSP, no X-Frame-Options, no X-Content-Type-Options, no Referrer-Policy** |
| E5 | `curl -sS -o /dev/null -w '%{http_code}' https://mini.odile.fyi/api/plugins/hermes-mini/status` (no cookie) | `401`; body `{"error":"unauthenticated",…"reason":"no_cookie"}` |
| E6 | same with a signed-in cookie | `200`; product/name/features + `"config_dir":"/var/tmp/odile-mini-spike/home/hermes-mini"`, `"data_dir":…/data/hermes-mini`; **no pid, no secret** |
| E7 | `curl -sS -b <cookie> …/api/plugins/hermes-mini/settings` | `200`; `config_path` absolute, no secret |
| E8 | `for p in plugin_api.py mini_core.py plugin.yaml; do curl …/dashboard-plugins/hermes-mini/$p; done` | `404 27` each (suffix allowlist); `index.html` → `200 31813` |
| E9 | `ls -la $SPIKE/home/data/hermes-mini/push/` | `drwx------`, `vapid_private.pem -rw-------`, `subscriptions.json -rw-------` |
| E10 | `grep -n -A4 'hermes-mini:' $SPIKE/home/config.yaml` | `home_channel: {platform: hermes-mini, chat_id: main, …}`, `enabled: true` — written by the first `GET /status` |
| E11 | `unshare -m bash -c 'mount --bind /tmp/empty-hermes /root/.hermes && HOME=<tmp> HERMES_HOME=<tmp>/.hermes /usr/bin/python3 -m unittest discover -s tests -t . -q'` | `Ran 477 tests in 42.455s` / `OK (skipped=135)` |
| E11b | same suite on the host without the namespace | `FAILED (failures=4, skipped=135)` — all four are identity tests, and `tests/support.py:36` hard-codes `/root/.hermes/hermes-agent` as the checkout, so `identity_profile()`/`profile_label()` resolve through the host's default profile (the failing avatar is `/root/.hermes/assets/avatar.png`, 2808 B) and its profile registry; the suite is not hermetic on a host that has a real default profile |
| E12 | `node` fixture: `hljs.highlight("a".repeat(n), {language:"bash"})` | `10000 128ms`, `20000 376ms`, `40000 1587ms` |
| E13 | `re.search(r"\btar\s+[^\|;&]*-?x", "tar "*n + "plugins/hermes-mini")` | `20000 1.571s`, `40000 5.13s`, `80000 20.319s` |
| E14 | `sed -n '404,419p' __init__.py` | `match=_clip(response, 200)`; body `_clip(_plain(shown))` |
| E15 | `sed -n '305,324p;330,351p' __init__.py` | approval body `_clip(description or command)`; clarify body `_clip(prompt)` |
| E16 | `sed -n '249,294p' dashboard/sw.js` | `if (windows.some(… focused)) return;` before `showNotification`; `actions` for approval |
| E17 | `grep -riE 'logout\|sign_out\|signout' --include=*.js --include=*.py --include=*.html . \| grep -v vendor` | no hits |
| E18 | `sed -n '3735,3818p' dashboard/plugin_api.py` | `gateway restart -y --detach`; `kill {os.getpid()}`; `exec hermes dashboard --port {port}` |
| E19 | `nl -ba deploy/image/tenant.service \| sed -n '25,27p'`; `nl -ba hermes_cli/main_dashboard.py \| sed -n '933,939p'` | `ExecStart=… hermes gateway run`, `Restart=always`; `Refusing to start: this host is already served by …` + `sys.exit(GATEWAY_FATAL_CONFIG_EXIT_CODE)` (=78) |
| E20 | `curl -sS -H 'Origin: https://evil.example' -D - -o /dev/null …/status` | `401`, no `Access-Control-Allow-*` |
| E21 | `grep -rniE 'sentry\|posthog\|gtag\|segment\|mixpanel\|datadog\|plausible\|umami\|amplitude\|matomo\|sendBeacon'` (non-vendor) | only `segment` as a stream field; no analytics client |
| E22 | `sed -n '168,190p' dashboard/plugin_api.py` | push host allowlist: fcm / mozilla / apple / notify.windows |
| E23 | `sed -n '502,527p' push_store.py` | `aes128gcm`, `TTL 3600`, `Urgency high`, `vapid t=…, k=…` |
| E24 | `sed -n '174,194p;264,270p' dashboard/md.js` | DOMPurify config; `harden(DOMPurify.sanitize(dirty, SANITIZE))` |
| E25 | `grep -c '<script' dashboard/index.html`; inline sizes | 4 inline blocks (525/1003/992/794 bytes) + `app.js` module |
| E26 | `curl -sS https://mini.odile.fyi/m/sw.js -o /dev/null -w '%{http_code}'`; `curl -sS https://mini.odile.fyi/m/pwa.json`; `grep -o 'serviceWorker.register([^)]*)'` on `/m/index.html` | `200` (14,320 B); `start_url /m/`, `scope /m/`; `serviceWorker.register("sw.js", { scope: "./" })` — resolves to `/m/` on the spike |

## 8. What this verdict does not cover

- **The `/m/` route** — the pinned plugin has none; the spike proves the Caddy
  shape (`handle_path /m/*` → `/dashboard-plugins/hermes-mini{uri}`), ODL-1029
  builds the tenant one. C11 is the security half of that integration.
- **The gateway-hosted restart path in the live** — the spike is a standalone
  `hermes dashboard --port 9200 --isolated`; F1 is a code+install-tree finding,
  not a measured tenant outage. The canary must confirm `/m/` survives a
  restart request once C1 hides the button (or that the button is gone).
- **iPhone behaviour** — no device here; F6/C6 are code findings plus a canary
  requirement on a real handset.
- **Later releases** — `v0.4.4` … `v0.5.0` exist and are not audited; the pin
  is the contract.

## 9. Residual risk

**Third-party in-process code with the tenant user's own access** — it can read
`state.db`, `.env`, provider keys and the VAPID key, and can kill the gateway.
Pinned at `2e462f6`, vendored, brand-namespaced, reversible by one flag; it
adds no operator key, no HQ reach and no escrow. **Owner: Savio**
(`DECISION-odile-mobile.md` §7). Revisit at the first upstream release Odile
wants, at which point the diff from `2e462f6` is the audit.
