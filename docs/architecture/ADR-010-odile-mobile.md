# ADR-010 — Odile Mobile: one tenant origin, `/` desktop, `/m/` mobile

> Superseded 2026-12-10 (t_eb52d186, DECISION-odile-mobile §12)
>
> The renderer this ADR specifies is retired by ODL-1040. Hermes v1.0.0's
> webapp is the phone shell (`DECISION-odile-mobile` §12.1), so the vendored
> Hermes Mini tree, the plugin embed, the per-tenant flag and the surface
> cookie are gone: `/` is the phone surface, and `GET /m` and every path under
> it answer `302 /` with `Cache-Control: no-store`. The record is kept, not
> deleted.
>
> **Still true, and now the whole contract:** §0's invariants 1 (one tenant,
> one origin, one agent), 2 (nothing reaches a tenant from HQ), 4 (never a 500,
> a partial shell or a loop — reduced to the 302), 5 (the app layer is not a
> boot input; no plugin is measured) and 6 (the login `next` cannot leave the
> origin); §1's one origin and its `/m` routing row; §2's auth rows — the same
> session cookie, the same sign-in, one same-origin `next`; §5.3's "`/m*` is
> never a glob" (`/m` and `/m/*` stay separate, so `/manifest` and
> `/manifest.sig` keep their routes); §5.4's `reverse_proxy == 1` assertion;
> §7's backup coverage of `plugins/`; and §9's two rows — `/m…` → `302 /`,
> `/` → `200`.
>
> **Retired with the tree:** §3 (packaging and the plugin pin), §4 (the flag),
> §5.1–§5.2 (the on-span's evaluation order, the surface cookie and the
> user-agent rule), §5.3's vendor-asset block and PWA-scope rows, §10's
> `--mobile` commands and §12's on/off probe matrix. §6's desktop brand shim is
> unchanged: it is the brand's, not this ADR's, and its phone-width link now
> lands on the one responsive shell.

**Status:** Accepted · 7 December 2026 · Architect
**Answers:** ODL-1026 (board `t_d992e543`), from the decision on ODL-1025
(`docs/product/DECISION-odile-mobile.md`, decided 2026-12-07).
**Binds:** `installer/odile_install.py` (`CADDY_SITE_TEMPLATE`,
`ensure_caddy_site`, `TENANT_CONFIG_TEMPLATE`, `ensure_config`),
`installer/embed_mobile.py` (new), `deploy/image/hermes-mini/` (new),
`deploy/image/install-stack.sh`, `tests/test_installer_copy.py`,
`tests/test_attest.py`, `tests/test_first_visit.py`, `release/`.
**Related:** ADR-image-vs-installer §4/§6, ADR-backup §4/§7.4,
`docs/architecture/PIN-POLICY.md` §2 and §4.5, ADR-008 §4 (the gateway is one
process), `docs/CLAIMS.md` §3 gap 1, `docs/runbooks/install.md` §7 and §12.6,
`docs/runbooks/update.md` §6, `docs/runbooks/backup.md` §2.2.
**Decision owner:** Architect. The route table, the flag mechanism, the pin
record and the rollback are this seat's. **No escalation to Savio:** this adds
no access-model change, no new trust boundary (the plugin runs with the tenant
user's own access, which the tenant already has), no new provider or network
path, no standing credential, and no sentence stronger than `docs/CLAIMS.md`.
The residual risk owner for third-party in-process code is named by the memo
(§7) and is Savio.

---

## 0. The invariants at risk

1. **One tenant, one origin, one agent.** `https://<slug>.odile.fyi` stays the
   only surface; `/` and `/m/` are two views of the same gateway, session and
   `state.db`. No `m.odile.fyi`, no second tenant, no second login.
2. **Nothing new can reach a tenant from HQ.** The plugin is installed from the
   image and the signed installer; no operator key, no HQ login, no HQ route
   into `/m/` (`docs/MVP-V0.1.md` §6.1 invariants 2–4).
3. **The desktop `/` is byte-unchanged in behaviour.** A phone improvement may
   not move the laptop surface: same response bytes, same routes, same auth,
   one extra header matcher at most. `GET /?view=desktop` keeps the `200` it
   had before the flag existed and gains only the switch's own `Set-Cookie`
   (§5.2). The single additive desktop element is the brand shim's phone-width
   "Odile on your phone" link (§6), which is client-side, writes no cookie and
   redirects nothing.
4. **The flag is the only switch, and it fails closed.** Off is `302 /` on
   `/m…` and a plain desktop `200` on `/`; never a 500, never a partial shell,
   never a redirect loop, whatever cookie or query the browser still holds.
5. **The app layer is still not measured.** The plugin is an **app-layer pin**
   (signed manifest), not a boot input; `odile-verify.pin`, the release
   measurement and the `/attestation` claim do not move (PIN-POLICY §2, §4.5).
6. **The login `next` cannot leave the origin.** After percent-decoding it is
   an absolute path with exactly one leading `/`, no `//`, no backslash, no
   scheme and no host.

A change that breaks 1–6 is a different product. The rest of this document is
the mechanical answer to each.

---

## 1. Origin and the exact routes

One origin per tenant, `https://<slug>.odile.fyi`, the host Caddy already
terminates TLS for. The tenant Caddy site is rendered by the signed installer
from `installer/odile_install.py:CADDY_SITE_TEMPLATE`, spliced into
`/etc/caddy/Caddyfile` between `# BEGIN odile-<slug>` and `# END odile-<slug>`
by `ensure_caddy_site()`, and it has **one** writer on every install path:

- the image path (`deploy/image/install-stack.sh`, Webapp on `127.0.0.1:9130`)
  reaches the same renderer through `deploy/image/odile-release-setup.sh`,
  which runs `/usr/local/bin/odile-install.sh … --user tenant --port 9130`;
- the classic installer path renders it directly (`DEFAULT_TENANT_PORT = 9120`).

The template already parameterises the upstream as `127.0.0.1:{webapp_port}`, so
the `/m` block must never hard-code a port; it reuses `{webapp_port}`.

| Request | Flag | Response |
|---|---|---|
| `GET /m` | on | `308` to `/m/` |
| `GET /m/` | on | `302` to `/m/index.html` |
| `GET /m/index.html`, every `/m/*` | on | the plugin shell/assets, proxied to `/dashboard-plugins/hermes-mini{uri}` |
| `GET /`, any non-`/m` path | on | the desktop Webapp, unchanged |
| any path under `/m`, `/m/`, `/m/*`, `/dashboard-plugins/hermes-mini*` | **off** | `302` to `/`, `Cache-Control: no-store` |
| `GET /` | **off** | `200` desktop; cookie and `?view` are not read and not written |

Measured on the spike (`https://mini.odile.fyi`, 2026-12-07T19:39Z, anonymous):
`/m` → `308 /m/`; `/m/` → `302 /m/index.html`;
`/dashboard-plugins/hermes-mini/index.html` → `200`, 31,813 B, no cookie;
`/api/sessions` → `401`; `/login?next=/m/` → `200`. The tenant analogue of that
block is §5.1; the spike's own block is quoted there too.

The gateway route that serves the shell exists at the pinned tenant commit and
is public by design:
`hermes_cli/web_routers/dashboard_ui.py:serve_plugin_asset` (route
`/dashboard-plugins/{plugin_name}/{file_path:path}`) with the browser-asset
suffix allowlist `_PLUGIN_ASSET_CONTENT_TYPES` — `.html` is in it, which is why
`/m/index.html` is a shell and not a 404. The route's docstring is the contract:
"Unauthenticated on purpose: the SPA loads plugin JS via `<script src>` and CSS
via `<link href>`, which cannot attach an auth header."

**Not new:** no listener, no port, no DNS record, no certificate, no
`X-Forwarded-Prefix`, no gateway path patch. `/m` is a Caddy route in front of
the gateway that already exists.

---

## 2. Auth — the same cookie, the same sign-in, one `next`

The `/m/` shell is **static and public by design**: it contains no data, and an
anonymous request must be able to fetch it (a PWA launch paints the shell before
the session check). Every byte of data comes from `/api/…`, which is
authenticated by the tenant's existing basic-auth gate:

- `hermes_cli/dashboard_auth/middleware.py:_GATE_PUBLIC_PREFIXES` allowlists
  `/login`, `/auth/password-login`, `/dashboard-plugins/`, `/assets/`, the
  fonts and the icons. Everything else on `/api/*` is gated; an API request
  without a session gets `401` with a JSON envelope, never a redirect
  (`_unauth_response`: "API routes -> 401 JSON with `login_url`; HTML routes ->
  302 -> /login"). `/api/plugins/hermes-mini/*`, the plugin's whole backend, is
  under `/api/` and is therefore authenticated.
- **No second password, no second session, no HQ hop.** The plugin's
  `apiFetch` (`dashboard/app.js`) sends the same cookie; its WebSocket takes a
  ticket from `POST /api/auth/ws-ticket`; `HERMES_DASHBOARD_BASIC_AUTH_*` is
  the only gate.
- **`next` is the gateway's, not ours.** An HTML request without a session is
  redirected to `/login?next=<quoted path>` (`middleware._safe_next_target`);
  the login page posts to `/auth/password-login` and the route returns
  `{"ok": true, "next": <path>}` with `landing = _validate_post_login_target(next_raw) or "/"`
  (`hermes_cli/dashboard_auth/routes.py`). The validation is
  `is_safe_next_path` → `is_same_origin_path`
  (`hermes_cli/dashboard_auth/request_utils.py`): one leading `/`, no `//`, no
  backslash, no control character, no scheme or host, no `/api`, no `/auth`;
  it re-validates after every percent-decode hop. This is exactly invariant 6
  and the memo §2 rule — **the Builder must not re-implement it**, and must not
  add a mobile-specific login route.
- **The surface is preserved by the client's own 401 handler.** `apiFetch`'s
  401 branch takes `body.login_url` (which carries no `next` for an API path)
  and sets `next` to `location.pathname + location.search` before navigating.
  On `/m/index.html` that is a same-origin path, so the post-login 303 returns
  the user to the mobile shell. No plugin patch is needed; the *test* is the
  round trip (test matrix row 5).
- **CSRF/Origin is the gateway's existing rule, unchanged.** Cookie
  authenticated writes must come from the Webapp's own origin: the
  `SurfacePolicy.own_origin_cookie_writes` check and the `Sec-Fetch-Site`
  refusal in the middleware (`_own_origin_writes`,
  `_browser_says_other_page`) apply to `/api/plugins/hermes-mini/*` because the
  plugin's routes are `/api/*` routes. No new token, header or origin list.
- **The one new cookie is a preference, not a claim.** `odile_surface` is set
  on the tenant's own origin (`<slug>.odile.fyi`), host-only, `Secure`,
  `SameSite=Lax`, not HttpOnly, and it is not a credential: a forged one moves
  only that browser's own surface. `docs/CLAIMS.md`'s cookie sentences name the
  `odile.fyi` account page ("One first-party cookie keeps you signed in to your
  account page"; "The account cookie is HttpOnly and signed with a key held on
  the server"), a different origin and a different cookie; no deck row moves,
  and the ADR adds no public sentence.
- **Head-of-surface headers** are Caddy's, not the app's (§5.1): `Content-Security-Policy "frame-ancestors 'none'"`,
  `X-Content-Type-Options "nosniff"`, `Referrer-Policy "no-referrer"` on every
  `/m/*` response. `frame-ancestors` is the one CSP directive that cannot break
  the shell (it governs embedding only); a fuller policy is the Security card's
  to measure against the shell's inline scripts.

**Named gap, owned and dated — the login page's brand.** `/login` is rendered
by the gateway (`hermes_cli/dashboard_auth/login_page.py:_LOGIN_HTML_TEMPLATE`,
`render_login_html`), which hard-codes "Sign in — Hermes Agent", the
"NousResearch" wordmark and the vendor palette; there is no config knob. It is
therefore the *tenant's Hermes*, i.e. a commit on Odile's fork
(`Odile-AI/hermes-agent`, `odile/main`, pinned `e89b13c77b`), not a Caddy
response body Caddy 2.6 can rewrite. R0 ships the vendor login: the memo forbids
the string "Hermes Mini", which the login does not carry, and no canary
criterion names the login's brand. The re-cut is one fork commit plus the
`HERMES_COMMIT` move it forces (image, manifest, installer pin) and belongs to
the Designer's assets; the Builder records it in
`docs/evidence/odile-mobile-build.md` as a named gap, not a silent one.

---

## 3. Packaging — the pinned plugin, vendored, one writer

**Pin.** `ieatcode4breakfast/hermes-mini` at
`2e462f6904a09e8d9cac296457a6c8483570d860` (v0.4.3, MIT). The pin is the
commit, not the catalog entry: nothing is installed from the catalog, and the
plugin's `plugin.yaml` (`requires_hermes: ">=0.23.0"`) is checked against the
tenant's pinned Hermes (`e89b13c77b`) by the vendoring script.

**Vendored tree.** `deploy/image/hermes-mini/` holds the upstream files plus
Odile's patch set (below), `LICENSE`, `THIRD_PARTY_NOTICES.md` and an `UPSTREAM`
file recording the commit, the version, the license and the sha256 of every
file. The image places it at `/usr/local/lib/odile/hermes-mini/` (root, 0755)
from `deploy/image/install-stack.sh`; the signed installer embeds the same tree
(`installer/embed_mobile.py`, modelled on `installer/embed_backup.py`) and
copies it to `$HERMES_HOME/plugins/hermes-mini/` as the tenant user, 0755/0644,
never setuid, never writable by group or other. One writer:
`ensure_mobile_plugin()` in the installer (called from `main()` and from
`--mobile`), idempotent by content (`same` when converged), which removes files
the payload no longer carries only inside that directory.

**Why embed rather than a fourth release artifact.** `odile-update`'s
`ARTIFACT_NAMES` is `("installer", "skills", "webapp")`; the installer is the
artifact every path already delivers (first boot places
`/usr/local/bin/odile-install.sh` from the release bytes; `odile-update`
installs the `installer` artifact). Shipping the plugin in the installer adds
no artifact name, no new reader and no new signature. A new `plugins.tar.gz`
would be a new **action** for every reader (playbook principle 13) and would
touch `update/odile_update.py`, outside this card.

**Pin record.** `scripts/manifest.py` gains two **additive** keys, which an old
reader ignores: `plugins: {"hermes-mini": "<tree sha256>"}` and
`plugins_upstream: {"hermes-mini": {"commit": "2e462f6…", "version": "0.4.3", "license": "MIT"}}`.
The manifest is signed by `make release-sign FILE=release/manifest.json`; the
tree hash is what a user compares after
`sha256sum -r` over `$HERMES_HOME/plugins/hermes-mini`. `odile-verify.pin` and
the boot measurement are untouched (PIN-POLICY §4.5).

**No catalog install, no auto-update.** `plugins` is a **new** managed block, not
an existing one: `MANAGED_KEYS` (`installer/odile_install.py:310`) does not carry
it today, and neither `TENANT_CONFIG_TEMPLATE` nor `templates/config.yaml` has a
`plugins:` key. The same commit adds it everywhere the copy gate looks: that
constant; the `TENANT_CONFIG_TEMPLATE` constant **and** `templates/config.yaml`,
which `self_test()` compares byte for byte; the "Seven managed blocks" header
comment in both (it becomes "Eight"); and `tests/test_installer_copy.py` — a
per-key assertion beside `test_auxiliary_is_a_managed_block`, plus
`test_the_header_comment_names_every_managed_block`, whose `#   * ` list must
equal `MANAGED_KEYS` and whose "Seven managed blocks" literal must move. The
block carries `auto_apply: false` and `auto_update_check_hours: 0`. The
plugin's enablement is the explicit deny-list the gateway documents
(`plugins.disabled` wins over `plugins.enabled`, `hermes_cli/plugins_cmd.py`),
toggled by the flag (§4) — not by a catalog record.

**Odile's patch set, each with its test** (the Security card verifies these
independently; ODL-1027):

1. Brand and PWA: `dashboard/pwa.json` (`name`, `short_name`, `start_url:
   "/m/"`, `scope: "/m/"`, `display: standalone`, the three icons),
   `dashboard/index.html` (`<title>`, `application-name`, the two `theme-color`
   metas, the manifest link), `dashboard/style.css` (`#restartBtn` hidden, the
   paper/ink theme).
2. Service worker: `dashboard/sw.js` — cache name `odile-mini-v1`, the
   `SCOPE_PATH`/`SHELL_SET` fetch filter (it never intercepts `/api/*`,
   `/login` or `/auth/*`), and the **activate filter**, which today tests
   `key.startsWith("hermes-mini-v")` against a cache named `odile-mini-v1` and
   therefore never prunes; it becomes the cache's own prefix.
3. Push payload is **content-free** (`push_store.py:notify` and the
   `__init__.py` call sites): `title` and `body` become the generic product and
   agent name; `kind`, `session_id`, `tag`, `ts` and an opaque item id stay;
   no message, command, question, reply text or `match` leaves the guest. The
   tap fetches after unlock. Test: captured payload keys and the absence of the
   turn's text.
4. Restart is **guarded**, not merely hidden: `dashboard/plugin_api.py:gateway_restart`
   requires an explicit confirmation in the request (a JSON body or a query
   flag the app sends); without it the route answers `409` and does not spawn
   the restart, and the 60 s rate limit stays. Test: unconfirmed POST → 409,
   gateway PID unchanged.
5. Sign-out **revokes push and purges the cache**: the `/m/` drawer gets the
   gateway's own sign-out (`/auth/logout`), preceded by
   `POST /api/plugins/hermes-mini/push/unsubscribe` + `subscription.unsubscribe()`
   and a service-worker message that deletes the shell cache. Test: after
   sign-out `subscriptions.json` holds no endpoint for that browser and the
   cache is gone.
6. Narration is **pinned to the tenant's own NEAR AI route** in the managed
   `auxiliary` block (`auxiliary.hermes_mini_narration`: provider `custom`, the
   tenant's model), so the plugin's narration line cannot ride a third-party
   auxiliary provider when Hermes' `title_generation` default moves. Test: the
   resolved auxiliary route names the NEAR endpoint.

**Update and rollback.** `hermes update` and `hermes webapp --build-only`
rebuild `apps/desktop/dist-webapp` (the desktop shell) and never enter
`$HERMES_HOME/plugins/`; the mobile brand therefore does not depend on the
desktop brand shim (§6). A release that changes the vendored tree moves the
installer, the manifest and `release.json`; the tenant gets it through the
documented update path (`docs/runbooks/update.md` §6) and the next installer
run converges the plugin from the payload. Rollback of the *plugin code* is the
next release's payload (the tree is in the backup as well, §7); rollback of the
*surface* is the flag (§4).

---

## 4. The feature flag

**Key and home.** `$HERMES_HOME/config.yaml` → `webapp.mobile.enabled`
(boolean; absent, `false` or unparseable = **off**). It is the memo §4 key,
per tenant, inside the home that the nightly backup already covers, and legible
to `hermes config get webapp.mobile.enabled`.

**Reader.** The installer is the only reader, at render time
(`render_tenant_config()` and `mobile_span(enabled)`); Caddy never reads the
flag. The managed `webapp` block gains `mobile: {enabled: <value>}`, and the
value is **rendered from the current file**, not from the template default:
`merge_block()` drops a current line whose key path the template names, so a
template that hard-coded `false` would silently turn the canary off on the next
installer run. Test: install → `--mobile on` → install again → `same`, flag
still on.

**Apply.** One command, no rebuild, no token:

```sh
/usr/local/bin/odile-install.sh --mobile on      # or: off | status
```

`--mobile` is a mode of the signed installer, not a second program: it needs no
seed, no token and no layout guesswork. In order it (1) reads the existing
span, (2) rewrites only the bytes between `# BEGIN odile-mobile` and
`# END odile-mobile` inside the tenant's own block — so the host, the upstream
port and every other route stay byte-identical, (3) writes the flag and the
`plugins.disabled` entry, each atomically, (4) runs `caddy validate`, then
(5) opens or closes the route **before** the plugin state changes under it:
`on` restarts `odile-agent` first and then Caddy, `off` restarts Caddy first
and then `odile-agent`, so no request ever reaches a route whose plugin is in
the other state, and (6) probes `/m` and `/`. `status` prints the flag, the
span variant, the plugin tree's sha256 (the value to compare with
`manifest.json`'s `plugins.hermes-mini`) and the same probes, and changes
nothing. A missing or duplicated
marker pair is a refusal (`splice_marked`'s rule), never a guess.

**Fail-closed.** `caddy validate` failure → the previous Caddyfile is restored,
nothing restarts, exit 1. A probe failure after a restart → the previous
Caddyfile and config are restored, both units restarted, exit 1. The flag flip
is idempotent: the second run prints `same` and restarts nothing.

**Off is total.** `/m`, `/m/`, `/m/*` **and** `/dashboard-plugins/hermes-mini*`
answer `302 /` with `Cache-Control: no-store`; `GET /` is a desktop `200`
whatever the cookie, the query or the user agent says, so a stale
`odile_surface=mobile` cannot loop (`/` → `/m/` → `/`); the plugin is in
`plugins.disabled`, so its hooks do not run on the desktop surface either. No
500, no partial shell. Rollback is this one command; cookie surgery is never
needed (the stale cookie is inert and merely resumes its meaning if the flag
returns).

**Canary.** The canary tenant only (memo §4: the H1 walk machine, the one
non-demo human tenant). The flip is the command above run on that machine by
its owner; the public demo tenant (`demo.odile.fyi`) is not the canary and
stays off.

**Rejected: read the flag per request in a new process.** A `forward_auth`
sidecar or a small surface handler would let a file change take effect without a
restart, but it puts a new process on the critical path of `GET /` — the
desktop's front door — and `forward_auth` answers 502 when that process is
down. A one-second, tenant-local Caddy restart on an explicit operator command
is the smaller failure surface. **Rejected: a symlinked Caddy snippet** — the
flag would live in `/etc/caddy` (not backed up, invisible to `config get`), and
a restore would silently revert it. **Rejected: edit `config.yaml` only** — it
has no effect until something renders, which is the bug the command exists to
prevent.

---

## 5. The routing interface

### 5.1 Placement and the rendered block

The span is inserted at the template's existing splice slot — the
`{first_visit_handle}` line, i.e. **after** `handle /attestation` and the exact
`/verify`, `/first-visit*`, icon and `/manifest` routes, and **before** the
catch-all `handle { reverse_proxy 127.0.0.1:{webapp_port} }`. Caddy `handle`
blocks are mutually exclusive and evaluated in file order, so this is what makes
`/m` win over the catch-all; the same slot is why the exact routes keep their
precedence. The template's slot, as rendered (its source doubles the literal
braces for `str.format`, the way `{{host}}` already appears there):

```
	{first_visit_handle}
	{mobile_span}
	handle {
		reverse_proxy 127.0.0.1:{webapp_port} {
			header_up Host {host}
			flush_interval -1
		}
	}
```

Flag **on** renders (validated verbatim on Caddy 2.6.2 — the tenant's pinned
package, `OS_PACKAGE_PINS["caddy"] = "2.6.2-12+deb13u1"`; `caddy validate` →
`Valid configuration`):

```
	# BEGIN odile-mobile
	@m_view_desktop {
		method GET
		path /m/
		query view=desktop
	}
	header @m_view_desktop Set-Cookie "odile_surface=desktop; Path=/; Max-Age=15552000; Secure; SameSite=Lax"
	redir @m_view_desktop / 302

	@m_view_mobile {
		method GET
		path /m/
		query view=mobile
	}
	header @m_view_mobile Set-Cookie "odile_surface=mobile; Path=/; Max-Age=15552000; Secure; SameSite=Lax"
	redir @m_view_mobile /m/index.html 302

	@m_root path /m
	redir @m_root /m/ 308

	@m_dir path /m/
	redir @m_dir /m/index.html 302

	@root_view_desktop {
		method GET
		path /
		query view=desktop
	}
	header @root_view_desktop Set-Cookie "odile_surface=desktop; Path=/; Max-Age=15552000; Secure; SameSite=Lax"

	@root_view_mobile {
		method GET
		path /
		query view=mobile
	}
	header @root_view_mobile Set-Cookie "odile_surface=mobile; Path=/; Max-Age=15552000; Secure; SameSite=Lax"
	redir @root_view_mobile /m/ 302

	@root_cookie_mobile {
		method GET
		path /
		header Accept *text/html*
		not query view=desktop
		header_regexp Cookie odile_surface=mobile
	}
	redir @root_cookie_mobile /m/ 302

	@root_phone {
		method GET
		path /
		header Accept *text/html*
		not query view=*
		not header_regexp Cookie odile_surface=
		not header Sec-CH-UA-Mobile ?0
		header_regexp User-Agent "(?i)(iPhone|iPod|Windows Phone|Opera Mini|Android.+Mobile)"
	}
	header @root_phone Set-Cookie "odile_surface=mobile; Path=/; Max-Age=15552000; Secure; SameSite=Lax"
	redir @root_phone /m/ 302

	@m_asset path /m/*
	header @m_asset X-Content-Type-Options "nosniff"
	header @m_asset Referrer-Policy "no-referrer"
	header @m_asset Content-Security-Policy "frame-ancestors 'none'"
	handle_path /m/* {
		rewrite * /dashboard-plugins/hermes-mini{uri}
		reverse_proxy 127.0.0.1:{webapp_port} {
			header_up Host {host}
			flush_interval -1
		}
	}
	# END odile-mobile
```

Flag **off** renders:

```
	# BEGIN odile-mobile
	@mobile_off {
		path /m /m/* /dashboard-plugins/hermes-mini /dashboard-plugins/hermes-mini/*
	}
	header @mobile_off Cache-Control "no-store"
	redir @mobile_off / 302
	# END odile-mobile
```

Against the spike, two deliberate changes, both measured. The spike's block,
quoted from its live Caddyfile (§12 has the probes):

```
	@mini_root path /m
	redir @mini_root /m/ 308
	@mini_dir path /m/
	redir @mini_dir /m/index.html 302
	handle_path /m/* {
		rewrite * /dashboard-plugins/hermes-mini{uri}
		reverse_proxy 127.0.0.1:9200 {
			header_up Host {host}
			flush_interval -1
		}
	}
```

and what changes:

- the spike's `redir @mini_dir /m/index.html 302` and
  `handle_path /m/* { rewrite * /dashboard-plugins/hermes-mini{uri} }` are kept
  verbatim; its `reverse_proxy 127.0.0.1:9200` becomes
  `127.0.0.1:{webapp_port}`, and its `X-Forwarded-Host`/`X-Forwarded-Proto`
  are not added, because the tenant template's catch-all does not send them
  either and `webapp.public_url` already makes the gateway build its origin
  check from `Host` (the template's own comment);
- the flag-off span and the `/` rules do not exist in the spike, which served
  one surface on one host.

### 5.2 Evaluation order

`flag → explicit → cookie → first-visit heuristic`, as the memo §2 requires.
Two readings are fixed here so the Builder and the verifier read the memo the
same way. First, the memo's "200 mobile" row — `GET /m/?view=mobile` — names
the **surface served**, not the final status code: `/m/` reaches the shell
through the spike's internal `302` to `/m/index.html`, which memo §2 explicitly
permits ("`/m/` may 302 internally to `/m/index.html` (the spike's shape)
provided it stays in scope and `Page.getInstallabilityErrors` stays empty").
Second, the memo's "200 desktop"
row — `GET /?view=desktop` — is served **in place**: the span sets the cookie
on the desktop's own `200`, exactly as row 60 says and exactly as the flag-off
(and pre-flag) response already behaves, because a redirect to `/` would turn a
desktop request that has always been `200` into a `302` and move invariant 3.
`/m/?view=desktop` does redirect to `/`: the desktop payload cannot be served
under a `/m/` path. "Tablet" and "desktop" share one response (200, no cookie),
so the router only needs the phone test.

The explicit switch therefore *consumes* `?view` in one of two ways: a
redirect to the other URL drops the query (`/?view=mobile` → `/m/`,
`/m/?view=desktop` → `/`, `/m/?view=mobile` → `/m/index.html`), while
`/?view=desktop` names the URL it is already on, so it writes the cookie and
serves the desktop `200` without moving the browser. A reload of the clean URL
keeps the choice through the cookie; a bookmark of `/?view=desktop` re-asserts
the same desktop choice and cannot bounce (the `@root_cookie_mobile` rule is
guarded with `not query view=desktop`).

1. **Flag.** Off renders the off span; nothing below exists. On renders the
   rules.
2. **Explicit.** `?view=mobile` and `?view=desktop` are the first two `/m/`
   rules and the first two `/` rules. They win over everything below and set
   the cookie; the three cross-URL switches redirect once, and
   `/?view=desktop` serves the desktop `200` in place.
3. **Cookie.** `odile_surface=mobile` redirects `GET /`; `odile_surface=desktop`
   needs no rule (it simply falls through to the desktop). The cookie is
   host-only, `Path=/`, `Max-Age=15552000`, `Secure`, `SameSite=Lax`, **not
   HttpOnly** (the switch reads it), and is **not a credential**: a forged one
   changes only that browser's own surface.
4. **Heuristic.** Only a top-level `GET /` with no cookie, no `?view`, and
   `Accept: text/html` is classified. `Sec-CH-UA-Mobile: ?0` vetoes; `iPhone`,
   `iPod`, `Windows Phone`, `Opera Mini`, `Android … Mobile` are phones;
   everything else — including iPad, iPadOS's desktop UA (`Macintosh … Mobile`)
   and Android tablets — is not, and falls through to the desktop unchanged.
   Tablets and desktops share one outcome (200, no cookie), so the router
   needs only the phone test; the quiet "Odile on your phone" link is the
   brand shim's job (§6), client-side, and writes no cookie.

Measured (Caddy 2.6.2, `evidence/probe-on.txt`): `/m` 308, `/m/` 302 index,
`/m/app.js` 200 rewritten, `/?view=mobile` 302 `/m/` + cookie, `/?view=desktop`
200 desktop + cookie in place (the upstream sees `/?view=desktop`), `/` with
cookie `mobile` 302 `/m/`, `/` with cookie `desktop` 200, iPhone 302 + cookie,
iPad 200, iPadOS desktop UA 200, Android phone 302 + cookie, Android tablet 200,
`Sec-CH-UA-Mobile: ?0` over an iPhone UA 200, `Accept: */*` 200, `/?foo=bar`
over an iPhone UA 302, `/manifest` 200, `/?view=desktop` with cookie `mobile`
200 + cookie `desktop`, `/m/?view=desktop` 302 `/` + cookie, `/m/?view=mobile`
302 index + cookie, `POST /` and `HEAD /` not redirected.

### 5.3 The guards

- **No fetch, asset or WebSocket redirect.** Only `GET /m`, `GET /m/` and a
  top-level `GET /` redirect; every `/m/*` asset and every other path is
  proxied untouched. On `/`, the two *implicit* redirecting rules (the `mobile`
  cookie and the phone heuristic) require `Accept: text/html` and `method GET`;
  the explicit `?view=` rules need only the method, because the query itself is
  the intent. This is load-bearing, not decoration:
  the plugin's boot does `fetch('/', {credentials: 'include'})` to scrape the
  dashboard's `__HERMES_AUTH_REQUIRED__` and loopback token, and that fetch
  sends `Accept: */*` — a redirect there would hand the plugin the mobile shell
  instead of the dashboard HTML it is reading. Measured: `Accept: */*` over an
  iPhone UA answers 200, not 302.
- **No mid-session redirect.** Once `/m/index.html` is served, nothing in the
  span matches it or its assets; only the two explicit `GET /m/?view=` rows and
  `GET /` itself (its `?view=mobile`, cookie-`mobile` and phone rules) ever move
  the browser. `GET /m/index.html?view=desktop` stays mobile: the path is
  explicit.
- **`/m*` is never a glob.** The off span and the `@m_root` matcher name `/m`
  and `/m/*` separately. A `path /m*` matcher would swallow `/manifest` and
  `/manifest.sig` (ODL-472) — measured: `/manifest` stays 200 with the off span
  present.
- **The vendor asset path is blocked when off.** `/dashboard-plugins/hermes-mini*`
  is otherwise readable by anyone (it is the public shell), so leaving it open
  would make the "off" surface reachable at its vendor URL and make rollback a
  lie. Measured: with the off span, both the shell and its assets answer
  `302 /`.
- **PWA scope is `/m/`.** `pwa.json` carries `"start_url": "/m/"` and
  `"scope": "/m/"`; the service worker registers from `/m/index.html` with
  `{ scope: './' }`, which resolves to `/m/`; its fetch filter returns unless
  the URL is same-origin and under `SCOPE_PATH`, so it never sees `/api/*`,
  `/login` or `/auth/*`. A launch never passes `/`. `/m/`'s internal 302 to
  `/m/index.html` stays in scope and the spike's installability probe is
  empty; the Builder re-measures it on the tenant (row 6). The gateway sends
  `Cache-Control: no-store, no-cache, must-revalidate` on the shell
  (`serve_plugin_asset`), so the PWA's offline copy is the service worker's
  precache, never the HTTP cache; a shell change reaches an installed app when
  the worker's cache name moves (§3 patch 2), which is why the name is part of
  the release, not a runtime detail.
- **The login keeps the surface** by the gateway's `next` (§2), and the two
  `GET /m/?view=` rows are the only quick switches; the "Desktop version" link
  is `/?view=desktop`, never a bare `/`, which would bounce back on the
  `mobile` cookie.

### 5.4 The test the block must not fool

The installer's `self_test()` asserts `block.count("reverse_proxy") == 1` (and
`== 8` for the first-visit shape, `== 3` for the manifest shape);
`tests/test_attest.py:339` asserts `== 1` over the rendered site (its `9120` at
:253 is the port fixture). The flag-on span adds one `reverse_proxy`; the
flag-off span adds none. Both numbers move with the flag, so the same commit
re-cuts those assertions to the *rendered* shape (off: unchanged counts; on:
`+1`) and adds the ordering assertion the suite does not have today: every
`# BEGIN odile-mobile` line index is smaller than the catch-all's
`handle {\n\t\treverse_proxy 127.0.0.1:{webapp_port}` index. (The existing index
tests — `test_the_caddy_block_routes_first_visit_before_the_webapp` in
`tests/test_first_visit.py`, and `tests/test_installer_copy.py:665` — find the
catch-all by the literal
`handle {\n\t\treverse_proxy 127.0.0.1:9120`, so they cannot see a block placed
after it.)

---

## 6. Brand injection

**What is branded, and where it lives.** The mobile brand is *inside the
vendored plugin tree*, file by file: `dashboard/pwa.json` (name, short name,
description, icons), `dashboard/index.html` (`<title>`, `application-name`, the
two `theme-color` metas, the manifest link, `apple-touch-icon`), the icon files,
`dashboard/style.css` (paper/ink), and the cache name in `dashboard/sw.js`.
There is no per-tenant value in any of them: the product name is Odile, the
agent's own name comes from the tenant profile at runtime
(`mini_core.agent_identity()`), and the tenant identity is the origin itself. So
"per-tenant brand" is one reviewed tree per release, not a render step — the
smallest surface that satisfies the memo's `#1` rule ("`Hermes Mini` never
user-visible"; measured: the live shell's `<title>` is `Odile` and `pwa.json`'s
`short_name` is `Odile`).

**Survival.** `hermes update` and `hermes webapp --build-only` rebuild
`apps/desktop/dist-webapp`; `deploy/image/odile-webapp-brand.py` re-asserts the
desktop brand through `odile-webapp-brand.path` and the
`10-odile-webapp-brand.conf` `ExecStartPre` drop-in. Neither touches
`$HERMES_HOME/plugins/`, so the mobile brand cannot be reverted by a desktop
rebuild — its only writer is `ensure_mobile_plugin()`. A user who deletes or
edits a plugin file gets the payload back on the next installer run or
`--mobile`; the evidence records the pre/post tree hash.

**The desktop handoff is the desktop's own shim.** The quiet "Odile on your
phone" link on a tablet/phone-width desktop window is a client-side element the
Designer specifies; it is rendered by the existing brand shim
(`deploy/image/webapp-brand.js`), writes no cookie, and must not redirect. The
desktop is otherwise untouched: same bundle, same brand, same `odile-brand.js`
and chrome tags.

**The login page** is the named gap of §2 — a gateway artifact, not a plugin
one.

---

## 7. Data, backup and restore

**What the plugin writes.** Under `$HERMES_HOME/data/hermes-mini/`
(`mini_core.data_dir()`): `app-chats.json` (the app-chat registry — which
chat each app-created session belongs to), `activity.json`, `seen.json`,
`inbox-read.json`, and `push/` at mode 0700 holding `vapid_private.pem` (0600),
`subscriptions.json` (0600) and `muted-sessions.json` (0600), all written
through `push_store._atomic_write` (temp file 0600, then `os.replace`). The
VAPID key is tenant-generated, never leaves the guest, and is the one thing
whose loss breaks existing subscriptions: a restore must bring it back, and no
repair may regenerate it while subscriptions exist.

**Backup already covers it.** `scripts/backup.py:command_run` snapshots the
whole home (`restic backup <home>`), with `DEFAULT_EXCLUDES` naming only
rebuildable trees (`.hermes/hermes-agent`, `.hermes/tools`, `.hermes/installs`,
`.hermes/cache`, `.hermes/logs`, the audio/image caches, `.cache`, `.npm`, the
uv store, `node_modules`, `__pycache__`). Neither `.hermes/data` nor
`.hermes/plugins` is excluded, so plugin state **and** plugin code are in every
nightly snapshot and every restore with **no change to the unit**. The plugin's
footprint is well under the repository's 2 GB fair-use cap
(`DEFAULT_TENANT_CAP_BYTES`); the largest files are the two 512 px icons.

**Restore.** The rebuild page runs `first_visit.py --restore`, which resolves
the snapshot and runs `backup.py restore <snapshot> --target / --include <home>`
(`docs/runbooks/backup.md` §2.2; `docs/architecture/ADR-backup.md` §7.4). After
it, the user is back on their own last state: the flag, `data/hermes-mini/`,
the VAPID key and the subscriptions all come from the snapshot. The plugin
*tree* also comes from the snapshot, so a machine rebuilt from a newer image can
carry an older plugin until the installer converges it — one
`odile-install.sh --mobile <current flag>` does that (it runs
`ensure_mobile_plugin()`, which is idempotent), and the checklist names it. Test
(row 8): restore → `/m/` serves the restored flag, a push still delivers (same
VAPID key), and the convergence run prints `same` or rewrites the tree to the
manifest's hash.

**What a rollback leaves.** With `--mobile off`: the flag `false`, the plugin
in `plugins.disabled`, the off span in Caddy, `data/hermes-mini/` and the
plugin tree on disk (dormant, still backed up), the VAPID key and subscriptions
intact (so re-enabling resumes push), and the browser's shell cache
(`odile-mini-v1`) until the user clears site data or signs out. An installed
PWA launched with the flag off follows `/m/` → `302 /` and paints the desktop
inside its standalone window: no loop, no error, and the honest consequence of
"off is desktop". Removing the plugin entirely (memo §5, second step) is
`rm -rf $HERMES_HOME/plugins/hermes-mini` plus the `plugins.disabled` entry;
the data directory is the user's and stays.

---

## 8. The trust boundary

**In-process, and stated plainly.** The plugin is imported into the tenant's
gateway process, under the tenant user, on loopback. It is therefore
**root-equivalent inside the tenant in the only sense that matters here**: it
can read and write everything the gateway user can — `$HERMES_HOME/state.db`,
`.env` (the sign-in hash and session secret), `config.yaml`, the NEAR key path
the agent uses, the VAPID private key, every session and every file the agent
owns — and it can register hooks that run on every turn
(`pre_llm_call`, `post_llm_call`, `transform_tool_result`,
`pre_approval_request`, `on_human_input_request`, `pre_tool_call`). It cannot
read another tenant's anything: there is one tenant per VM.

**What it adds to the boundary: nothing outward.**

- **No operator key, no HQ reach.** No new `authorized_keys` entry, no new
  listener, no HQ route, no control-plane call. The only new inbound surface is
  `/m/`, authenticated by the tenant's own cookie.
- **Egress map.** The plugin's own HTTP client exists only for Web Push:
  `push_store.py` POSTs each encrypted payload to the subscription's own
  endpoint (Google FCM, Mozilla, Apple — the browser's choice), content-free
  after patch 3 of §3. Narration leaves through the host's auxiliary route,
  pinned to NEAR AI (§3 patch 6). Dictation uses the host's existing
  `/api/audio/transcribe`; images are the agent's existing third-party-image
  caveat. No telemetry, no analytics, no extra provider.
- **Secrets stay put.** The VAPID private key is generated in the guest, 0600,
  and never leaves it; the auth cookie is the tenant's; HQ keeps only the
  account password hash (CLAIMS §1 Data handling).
- **The one disclosure, named as accepted.** The plugin's own status route (the
  memo's `/status`, under `/api/plugins/hermes-mini/`) answers the config path
  and the gateway pid — to the *signed-in* tenant user, because every
  `/api/plugins/*` path is behind the gate, and its side effect is bounded by
  its own rate limit. The gateway's `/api/status` is public by design
  (`hermes_cli/dashboard_auth/public_paths.py:PUBLIC_API_PATHS`, the vendor's
  cookie-less liveness probe, "No secrets" by its own contract) and is the
  desktop's surface, unchanged by this ADR. Memo §7 condition 8 is met by
  "named as accepted for the tenant's own user"; no patch, and no claim depends
  on either route.

**Residual risk, named.** Third-party in-process code with the tenant user's own
access: one maintainer, unsigned upstream releases, pinned by SHA and vendored
by us. That risk is the memo §7 decision (accept with conditions), owned by
Savio, verified independently by ODL-1027, and reversible by the flag. This ADR
adds no new class of risk; it makes the class explicit and gives the switch.

---

## 9. The test matrix

Every row is a real command with an expected result; the Builder records the
transcript in `docs/evidence/odile-mobile-build.md`, the verifier re-runs it.

| # | Case | Probe | Pass |
|---|---|---|---|
| 1 | Fresh install | `installer/odile_install.py --root <dir>` (scratch), then `--mobile status` on the tenant; `curl -sI https://<slug>/m` | Caddyfile renders the off span, `same` on a second run; `/m` is 302; the plugin tree hash equals the manifest's `plugins.hermes-mini` |
| 2 | Existing-tenant upgrade | the release that carries the new installer, applied by `docs/runbooks/update.md` §6; the next installer run | `ensure_mobile_plugin` prints `same` or `write`, `/m` is 302, desktop `/` unchanged, `--mobile status` names the flag |
| 3 | Flag off | `curl -sI` for `/m`, `/m/`, `/m/index.html`, `/dashboard-plugins/hermes-mini/index.html`, `/dashboard-plugins/hermes-mini/app.js`; `curl -sL` count on `/m` | every `/m` and vendor path is `302 /` with `no-store`; `/` is 200 desktop with a `mobile` cookie and with `?view=mobile`; `curl -L /m` ends at 200 in one hop; no 500 |
| 4 | Desktop unchanged | body sha256 of `GET /` before and after; `/api/status`, `/manifest`, `/verify`, `/first-visit`; `odile-webapp-brand.py --dry-run` | identical bytes and headers; the brand helper prints `same`; no new `Set-Cookie` on a plain `GET /` |
| 5 | `/m` auth | anonymous `GET /m/index.html` (200); `GET /api/sessions` (401); `GET /login?next=/m/index.html` (200); sign in; `GET /login?next=//evil.example`, `/\evil.example`, `https://evil.example` | shell 200; API 401 with `login_url`; post-login 303 lands on `/m/index.html`; each hostile `next` lands on `/` |
| 6 | PWA install/relaunch | CDP `Page.getInstallabilityErrors`; `Application` manifest read; warm relaunch at 4× CPU throttle | empty error list; name/short name/icons/`start_url`/`scope` are Odile's and `/m/`; composer paints ≤1 s |
| 7 | Push | subscribe on Android; captured payload JSON; delivery with the app closed; iPhone installed delivery or a recorded blocker | payload carries a generic title/body and ids only; delivery works; no message, command, question or reply text |
| 8 | Sign-out | the drawer's sign-out; `subscriptions.json`; `caches.keys()` | cookie gone, subscription revoked, `odile-mini-v1` deleted, next sign-in returns to `/m/index.html` |
| 9 | Update/rollback | `hermes update`; `hermes webapp --build-only`; `--mobile off`; `--mobile on` again; `backup.py run` and the restore drill | plugin tree and state unchanged by the rebuilds; `off` restores the desktop in one command; `on` restores `/m/`; the snapshot contains `data/hermes-mini` and `plugins/hermes-mini`; after restore both are back |

---

## 10. Implementation checklist

**Files the Builder touches.** ODL-1029's `touches` names
`installer/odile_install.py`, `installer/odile_install.py.sig`,
`deploy/image/install-stack.sh`, `release/`, `tests/test_installer_copy.py`,
`docs/evidence/odile-mobile-build.md` and the desktop brand files. This ADR
adds seven paths to that card's `touches`, and they are landed where the scope
gate reads them: the `ODL-1029` row in `docs/backlog.yaml` and the card body of
`t_482cc033` (regenerated with `tools/board_sync.py refresh --apply`).
`docs/backlog.yaml` is host-only — `.git/info/exclude:60` — so it is not in
this branch's diff; this section is the reason it moved. The seven paths:
`installer/embed_mobile.py`, `deploy/image/hermes-mini/`, `templates/config.yaml`
(the reviewed source of `TENANT_CONFIG_TEMPLATE`; `self_test()` compares the two
byte for byte), `scripts/manifest.py` (the pin record), `tests/test_mobile_route.py`,
and the two assertion files the `/m` block moves (`tests/test_attest.py`,
`tests/test_first_visit.py`).

1. `deploy/image/hermes-mini/` — vendor `2e462f6…`; apply patches 1–6 of §3;
   `LICENSE`, `THIRD_PARTY_NOTICES.md`, `UPSTREAM` (commit, version, license,
   per-file sha256).
2. `installer/embed_mobile.py` — embed the tree (mirror
   `installer/embed_backup.py`'s shape and its `--self-test` hook).
3. `installer/odile_install.py` — `MOBILE_SPAN_ON`/`MOBILE_SPAN_OFF` and
   `mobile_span(enabled)`; the `{mobile_span}` line in `CADDY_SITE_TEMPLATE`; a
   `--mobile {on,off,status}` mode; `ensure_mobile_plugin()`; the
   `webapp.mobile.enabled` render in `TENANT_CONFIG_TEMPLATE` /
   `render_tenant_config()` (read the current value) and in
   `templates/config.yaml`, which `self_test()` compares to the constant byte
   for byte; the new managed `plugins` block (`MANAGED_KEYS`, the template pair,
   `test_the_header_comment_names_every_managed_block` and its "Seven managed
   blocks" literal); the `plugins.disabled` and `auxiliary.hermes_mini_narration`
   merges; the `apply_caddyfile()` helper shared by `ensure_caddy_site()` and
   `--mobile`; the `self_test()` re-cuts (§5.4).
4. `deploy/image/install-stack.sh` — install the tree at
   `/usr/local/lib/odile/hermes-mini/` from the image.
5. `scripts/manifest.py` — the two additive keys (§3).
6. Tests — `tests/test_mobile_route.py` (route table, both spans, the flag's
   idempotency and fail-closed path, the render-preserves-flag case), plus the
   re-cut assertions in `tests/test_installer_copy.py`, `tests/test_attest.py`,
   `tests/test_first_visit.py`.
7. `docs/evidence/odile-mobile-build.md` — the diff, the plugin SHA and
   license, the tree hash, the manifest/service-worker inventory, the probes,
   the update/rollback transcript.

**Commands.**

```sh
# install / repair (idempotent; a second run prints `same`)
./installer/embed_mobile.py
./installer/odile_install.py --self-test
./installer/odile_install.py --root /var/tmp/odile-mobile-sim --dry-run   # render proof

# the flag, on a tenant (no token, no rebuild)
/usr/local/bin/odile-install.sh --mobile status
/usr/local/bin/odile-install.sh --mobile on        # off | status
curl -sI https://<slug>/m | head -1                 # 308 when on, 302 when off

# brand re-assert (desktop) and the mobile tree
/usr/local/lib/odile/odile-webapp-brand.py --home /home/tenant --dry-run
sha256sum -r /home/tenant/.hermes/plugins/hermes-mini   # compare with manifest plugins.hermes-mini

# backup and restore
python3 /usr/local/lib/odile/backup.py run --slug <slug>
python3 /usr/local/lib/odile/backup.py restore latest --target / --include /home/tenant
/usr/local/bin/odile-install.sh --mobile status     # after a rebuild: then <on|off> converges the plugin tree

# the signed-installer release cut (docs/runbooks/update.md §5; install.md §7)
/usr/bin/python3 tools/recut_release.py --key <release key>   # copies to release/, re-derives the chain, signs all four
/usr/bin/python3 tools/recut_release.py --check                # every line must read ok
./installer/odile_install.py --verify-signature --pubkey installer/odile-signing-key.pub
make check
```

`tools/recut_release.py` reads the tree, copies the installer to `release/`,
re-derives `installer_sha256`/`audit_sha256`/`backup_sha256`, and signs the four
files; the three `make release-sign FILE=…` calls it replaces would re-sign
documents it overwrites in the same pass. Its default key is
`/root/.odile/installer-signing.pem`; `--key` names the release key explicitly
(`make release-sign` refuses a key under `/root`, the CI-held-key rule,
`docs/runbooks/seed.md` §5). The release that carries this change is the first
one whose `manifest.json` carries `plugins`, and `--check` is what proves the
four documents and the installer agree.

**Rollback, exactly.**

1. Surface: `/usr/local/bin/odile-install.sh --mobile off`. One command;
   `/m…` 302s, `/` is desktop, the plugin is disabled, no cookie work.
2. Plugin code: the next release's payload (or, with the flag off,
   `rm -rf $HERMES_HOME/plugins/hermes-mini` and the `plugins.disabled`
   entry).
3. Whole release: the installer and manifest of the previous release through
   `odile-update`'s documented rollback (`docs/runbooks/update.md` §6); the
   plugin tree, the flag and the data are the tenant's and survive it.

---

## 11. Alternatives rejected, and reversibility

- **A gateway middleware for the surface decision.** Rejected: `/` is the
  product's front door and the tenant's gateway is Odile's fork of a vendor
  app; a fork commit for a route table forces an image rebuild, a `HERMES_COMMIT`
  move and a new measurement story for a two-way decision. Caddy is the one
  component in the request path Odile already owns, renders and restarts.
- **A `forward_auth` sidecar reading the flag per request.** Rejected: a new
  process on `GET /`'s critical path, 502 when it is down, and a second place
  that knows the cookie. See §4.
- **A client-side redirect inside the desktop shell.** Rejected: it flashes the
  desktop chrome, which the memo's placement rule forbids, and it would run on
  every page, including a fetch.
- **A second host (`m.odile.fyi`) or a second tenant.** Rejected by the
  decision: it would need a second certificate, a second session and a second
  `state.db`, and would put HQ (or a proxy) back in the prompt path.
- **A per-tenant brand render for the plugin.** Rejected: the brand has no
  per-tenant value; one reviewed tree is smaller and hashable. The one
  per-tenant string, the agent's name, is already read at runtime.

**Reversibility.** Two-way, with named edges. The flag, the span and the plugin
tree are one release and one command to undo; the data is the tenant's and is
backed up. It stops being cheap when the *login brand* moves into the fork (a
`HERMES_COMMIT` move forces an image and a measurement), and when R4
default-on makes `/m/` the surface most users see. Neither has happened at this
ADR's date.

---

## 12. Evidence

All commands were run on 2026-12-07 (UTC); raw output is under the card's
HQ-local evidence directory, `spike/t_d992e543/evidence/` (not tracked).

```
$ caddy version
2.6.2
$ caddy validate --config Caddyfile-on --adapter caddyfile   # flag-on span, tenant Caddy
Valid configuration
$ caddy validate --config Caddyfile-off --adapter caddyfile  # flag-off span
Valid configuration

# flag ON, local Caddy 2.6.2 + a path-echo backend (probe-on.txt)
/m                       GET -> 308 /m/
/m/                      GET -> 302 /m/index.html
/m/index.html            GET -> 200  PATH=/dashboard-plugins/hermes-mini/index.html
/m/app.js                GET -> 200  PATH=/dashboard-plugins/hermes-mini/app.js
/?view=mobile            GET -> 302 /m/          Set-Cookie odile_surface=mobile; Path=/; Max-Age=15552000; Secure; SameSite=Lax
/?view=desktop           GET -> 200 (desktop)   Set-Cookie odile_surface=desktop; ...   # served in place, PATH=/?view=desktop
/ (cookie=mobile)        GET -> 302 /m/
/ (cookie=desktop)       GET -> 200
/ (iPhone)               GET -> 302 /m/          Set-Cookie odile_surface=mobile; ...
/ (iPad)                 GET -> 200
/ (iPadOS desktop UA)    GET -> 200
/ (Android phone)        GET -> 302 /m/          Set-Cookie odile_surface=mobile; ...
/ (Android tablet)       GET -> 200
/ (iPhone, CH ?0)        GET -> 200
/ (iPhone, Accept */*)   GET -> 200
/?foo=bar (iPhone)       GET -> 302 /m/
/manifest                GET -> 200
/?view=desktop (cookie=mobile) GET -> 200 (desktop) Set-Cookie odile_surface=desktop; ...
/m/?view=desktop         GET -> 302 /           Set-Cookie odile_surface=desktop; ...
/m/?view=mobile          GET -> 302 /m/index.html  Set-Cookie odile_surface=mobile; ...
/m/index.html headers    Content-Security-Policy: frame-ancestors 'none'; X-Content-Type-Options: nosniff; Referrer-Policy: no-referrer
POST /, HEAD /           not redirected (200 from the echo backend)
/m/index.html?view=desktop GET -> 200  PATH=/dashboard-plugins/hermes-mini/index.html?view=desktop   # path is explicit

# flag OFF, same Caddy (probe-off.txt)
/m, /m/, /m/index.html, /m/app.js, /m?x=1  GET -> 302 /   Cache-Control: no-store
/dashboard-plugins/hermes-mini/index.html  GET -> 302 /
/dashboard-plugins/hermes-mini/app.js      GET -> 302 /
/ (cookie=mobile)                          GET -> 200
/ (?view=mobile)                           GET -> 200
/ (iPhone)                                 GET -> 200
/manifest                                  GET -> 200
/verify                                    GET -> 200

# live spike, anonymous (spike-live-probes.txt)
/m                                                   308 https://mini.odile.fyi/m/
/m/                                                  302 https://mini.odile.fyi/m/index.html
/dashboard-plugins/hermes-mini/index.html            200 31813
/dashboard-plugins/hermes-mini/pwa.json              200 989
/api/sessions                                        401 93
/login?next=/m/                                      200 10183
pwa.json: name "Odile — mobile spike", short_name "Odile", start_url "/m/", scope "/m/", display "standalone"
```

`make check` at this head: see the handoff record (the ADR is docs-only; the
tracked tree is unchanged apart from this file and `PIN-POLICY.md`).
