# The public demo — demo.odile.fyi on Odile's tenant machine

A judge opens <https://demo.odile.fyi>, meets Odile's sign-in page, signs in as
`judge`, and lands in the Webapp of Odile's own tenant machine: the custom
measured image (`odl-69f886`, invoice abb16fdc's server `13474647`, release `2026.12.24-2`,
measurement `208b3c8d…`, 1 vCPU / 2 GB / 25 GB), one shared workspace, no nightly
reset and no meter. Card: ODL-503; rebuilt on the Nano by ODL-1078.

`https://odile.fyi/judge` was retired on 2026-11-14: ODL-901 answers it with a
301 to <https://demo.odile.fyi/login>, the address the posted cut prints. The
judge path is login → the landing (the Hermes dashboard: the sidebar with Chats
and the pinned `Start here — Odile demo`) → the seeded session → `/verify`;
`README.md` names the
login entry and the page prints the verifier line (a tenant run needs
`--expect`).

This is **Odile's tenant machine**: Odile holds the boot key and can log in,
the judge password is published on purpose, and the machine's `/verify` is the
page a judge should be sent to. It does not demonstrate a user-held key.

| Piece | Value |
|---|---|
| DNS | `demo.odile.fyi` A -> `203.0.113.87`, DNS-only (Cloudflare, `proxied=false`); the tenant is invoice abb16fdc's server `13474647` (`odl-69f886`) |
| TLS + proxy | Caddy on the tenant, block between `# BEGIN odile-demo-public` and `# END odile-demo-public` in `/etc/caddy/Caddyfile`; `admin off`, so a change needs `systemctl restart caddy` |
| Webapp | `127.0.0.1:9130`, the `tenant` gateway; `webapp.public_url` is `https://demo.odile.fyi` |
| Host check | Hermes refuses a Host header that is not the bound host or `webapp.public_url` (`400 Invalid Host header`); the demo host *is* the public_url, so the machine's own name `odl-69f886.test.odile.fyi` still answers `/verify`, `/first-visit` and `/manifest`, but its Webapp path is refused |
| State row and ownership | `odl-69f886` is an operator-owned tenant in the **bench** state DB `/var/lib/odile-test/waitlist.db` (the machine's measured `odile.seed_url` is `https://test.odile.fyi/seed`): `tenant_state.role=demo`, `tenants.email=help@odile.fyi`, no `accounts` row joins the slug. Production holds no row for invoice abb16fdc's server `13474647`. The machine's own name `odl-69f886.test.odile.fyi` is intentional — it is the measured `bb.host`: it answers `/verify`, `/manifest` and `/first-visit`, `/login` answers 302 `/first-visit`, and the Webapp path refuses the Host. Never run `odilectl destroy odl-69f886`: the role refuses it (exit 4) and `--operator-tenant` would pool the demo (ODL-1114) |
| Verification | release `2026.12.24-2`, 1 vCPU (the 1-vCPU Nano plan, `docs/runbooks/verify.md`); `/attestation` and `/verify` report measurement `208b3c8d1e6d2409a54347b951ce09b18ff2d8e609388f5589b24eaf1a90b86a87a59827de1be2d49a3303cdb5976a66`, `vcpus` 1; `./odile-verify https://demo.odile.fyi --expect 208b3c8d…` prints PASS on every row (ODL-1078) |
| Fit | 2 GB RAM / 25 GB disk, 8 GiB root image: `free -m` 908 used / 932 available, `df` 5.2 G used / 1.8 G free (75 %), gateway RSS 466 MB, the seeded state 647 KB (ODL-1078) |
| Gate | Hermes dashboard basic-auth provider (`HERMES_DASHBOARD_BASIC_AUTH_*` in `/home/tenant/.hermes/.env`, mode 0600) |
| Account | `judge`; the password is carried by the sign-in page's form (`deploy/demo-host/login.html`), never here |
| Sign-in page | `/srv/odile-demo/login.html`, Caddy's `handle /login*`. Committed and live are **one file**: sha256 `af9baa05282529991831dced9eab3b08751476581a5c99dd4f66160e5f180a70` (167,682 B), installed from `deploy/demo-host/login.html` by the demo deploy; until that deploy runs, the live copy is the pre-re-cut `077f47d541b8a9daab33cf7e607f1a2e7e03c561342230f62fa5f25437b89253` (167,642 B). It is t_9896a577's artwork page with ODL-504's icon head (three links + the credit comment) and ODL-505's three paths (t_6b25f6e5); t_56e20a53 re-cut three `//` comment lines inside the inline script and moved no rendered byte. `--no-login` remains for a deploy that must keep the machine's current page |
| Tab icon | three files beside the page — `web/favicon.ico` 11,790 B, `web/icon-32.png` 2,302 B, `web/apple-touch-icon.png` 47,543 B — put in `/srv/odile-demo` by the apply and answered by Caddy's `@tabicons` handle (`image/x-icon` for the `.ico`; one-year immutable). `/icon-192.png` and `/icon-512.png` stay the page server's, for the Webapp shell (§4) |
| Caddy block | `deploy/caddy/demo-tenant-site.caddy`, sha256 `dc5f432e1e3f892f9f76a7181e7aa9f7008de9989563b9772ecb3724562f9aec`, 5,311 B; no mutation matcher and no self-update matcher — every write reaches Hermes (§4) |
| Report refresh | `odile-attest-refresh.timer` on the tenant: every five minutes, root runs `/usr/local/lib/odile/attest.py` into `/var/lib/odile/attestation.json` (atomic rename). This is the row's "refreshes every five minutes" made true (t_145ca49c); the check fails any served `fetched_at` older than ten minutes |
| Seeded session | `Start here — Odile demo`, pinned, seeded with two messages, id `local-931d9e32…` (the identity the tenant's seeded row carries; `/judge` is a 301 since ODL-901 and no longer reads it); written **once**, when the row is absent; a later apply may migrate a stale persisted model route to `near-e2ee` / the pinned model — messages, title, flags and receipt stay the owner's. The two seed messages are the row's start: a judge's own turns (and `check_demo_public.py`'s marker turn) append to the transcript, so `message_count` grows past two. The title is written with Hermes `title_source` `user` (the highest authority) so the first turn's `llm` auto-titler never replaces it — a row seeded with an unknown provenance (`seed`) was retitled to the first turn's answer (`Seed-…`) on the Nano (ODL-1078), and a live row carrying such a value is converged to `user` as root in `/home/tenant/.hermes/state.db`. A delete of it does not stick — this is one shared demo and the seed is every visitor's front door, so the next apply puts it back; it is the only session an apply ever writes, and until an apply runs, a live check reports the seed missing. Every password run's own apply — the deploy-changes-no-session leg of `check_demo_public.py` (§4) — writes it back, so the next run is green. `Sessions` below is about a judge's own sessions, not this seed |
| Sessions | **a judge's own** sessions persist across deploys and reboots; a deploy writes no session and deletes none. Every R&D or testing session the team creates is deleted after use — `docs/ops/OPERATING.md` § *Demo host — a test leaves no session* — so the sidebar carries only the seed, the incident row and judges' own sessions |
| Meter | none in the path: model route is Near AI direct, and the one key is root-only in `/etc/odile/key.env` (the unit's `EnvironmentFile=`; the `.env` carries none — t_ac8e31ef); on this machine the meter is **removed** (unit not installed, no key file, user gone — t_e237e261), so nothing masks or starts it |
| HQ copy | **retired 2026-11-13; code deleted 2026-11-14** (t_9d7ee536): no account, home, unit or Caddy block on HQ, and this tree carries no deployer for one; the record still switches with one command, but HQ no longer serves the Host without a restore |

## 1. Committed files

| File | Role |
|---|---|
| `deploy/demo-host/deploy_demo_public.py` | one command: DNS, the tenant files over its own Webapp socket, the apply, the restart, the HTTPS verify; `--dry-run`, `--self-test` |
| `deploy/demo-host/apply_demo_public.py` | runs as root **on the tenant**: sign-in page, Caddy block, Hermes settings, judge account, seeded session (written once; a stale model route is migrated on a warm move), and the removal of the old boot unit; `--dry-run`, `--self-test`, `--report`, `--report --session-id` |
| `deploy/demo-host/tenant_console.py` | the transport: login, WS ticket, one `shell.exec` per command (a tenant has no SSH key); a command that invokes `sudo` is handed to `serial_console.py` (§11) |
| `deploy/demo-host/serial_console.py` | the root transport: one command at a time on the machine's serial console, through Servury's panel console (the getty's `tenant` sits outside the unit's sandbox, `NoNewPrivileges` included); `--run` for a human |
| `deploy/demo-host/check_demo_public.py` | the card's DoD over HTTPS plus the tenant's own report; `--target` for the two DNS rows (default: the tree's redacted `203.0.113.87`), `--persistence`, `--sessions` |
| `deploy/demo-host/check_demo_host.sh` | the host-state DoD on the machine that serves the demo: account/home modes, `odile-agent` + the gateway pid, 9130 loopback, the deployed pieces under `/usr/local/lib/odile-demo-public` and `/srv/odile-demo`, the Caddy block, one gateway, and a restart; `--tenant` from HQ through the tenant console, `--local` as root on the machine; exit 0/1/2 |
| `deploy/demo-host/create_dns.py` | the one Cloudflare record; idempotent; `--target 203.0.113.139` moves it to HQ's address (no demo there since 2026-11-13) |
| `deploy/demo-host/login.html` | Odile's sign-in page |
| `web/favicon.ico`, `web/icon-32.png`, `web/apple-touch-icon.png` | the three tab files the sign-in page links; the deploy ships them under pinned hashes and the apply puts them beside the page (t_6b25f6e5) |
| `deploy/demo-host/verify-lede.html` | the demo machine's `/verify` lede, one paragraph; the apply injects it into the release template's tenant block on this machine only (finding 1) |
| `deploy/demo-host/seed/session-receipt.json` | the reviewed receipt template the seeded session's row is minted from (cwd, route and caps rewritten for this machine) |
| `deploy/demo-host/seed/start-here-tenant.md` | the seeded session's answer |
| `deploy/caddy/demo-tenant-site.caddy` | the tenant's site block, committed source of truth |
| `deploy/demo-host/odile-attest-refresh.service`, `.timer` | the demo's five-minute report refresh; the wrapper is `deploy/attest-refresh/refresh.sh`, the same one HQ runs. Installed by the apply (§6b) |
| `deploy/attest-refresh/refresh.sh` | the atomic refresh wrapper: `attest.py` into a sibling temp file, `chmod 0644`, `mv` over the served copy |

## 2. Apply

```sh
cd <checkout>
./deploy/demo-host/deploy_demo_public.py --dry-run --target "$(dig +short demo.odile.fyi)"
./deploy/demo-host/deploy_demo_public.py --target "$(dig +short demo.odile.fyi)"
# only for a tree older than the live page — keep `/srv/odile-demo/login.html`:
./deploy/demo-host/deploy_demo_public.py --target "$(dig +short demo.odile.fyi)" --no-login
```

`--no-login` keeps `/srv/odile-demo/login.html` as the machine has it and does
not upload the tree's copy. Since t_9896a577's artwork page merged (main
`87a0f75`), the committed page *is* the artwork page (`94a22b03…`), so a
deploy from `main` installs it and the flag is not needed. The deploy asserts
the live page's markers either way, so a stale page still fails the gate check.

**The DNS step and the redacted address (ODL-563).** The tree names the tenant
`203.0.113.87` (§5) and the live zone's record holds the machine's real address,
so a run without `--target` would *update* the record to the redaction. The base
form above passes the live address; check the zone first and pass the same
value, so a converged zone prints `same`. The check's two DNS rows take the same
value as `--target` (§4), so the live proof is one flag on both programs:

```sh
./deploy/demo-host/create_dns.py --dry-run --target "$(dig +short demo.odile.fyi)"  # must print `same`
./deploy/demo-host/deploy_demo_public.py --target "$(dig +short demo.odile.fyi)" \
    --judge-password-file /path/to/judge-password
```

**Where the `sudo` runs, and the one transport it uses (§11).** The root
transport is **the machine's serial console** — `--root-transport serial`, the
default, no flag needed — and every `sudo` both commands run (the dry run's
staged installs included) goes over it. The Webapp socket keeps everything that
needs no root (the RPC, the tenant's own staging, the log read-back) and never
carries a `sudo`. That half needs the
panel's own session at HQ — the pasted browser cookie in
`/root/.odile/servury_panel.cookie`, else the jar beside it,
`/root/.odile/servury_panel.cookies` (§11 names the renewal: the login is
captcha-gated, so it is a browser step) — and the machine's
Servury id in `/root/.odile/demo-servury-server-id`; a missing one stops the
program with exit 2 before DNS or any upload, naming the file to write. Nothing
is installed on the machine for it and no credential is added to it.

**The other writer to the `/verify` template (measured 2026-11-15).** A forced
release re-cut writes the release page over the template: `odile-recut-run2`
ran `odile-release-setup.sh --force` at 20:12:29Z and the release installer
wrote its own `/verify` page (customer lede, no command) over
`/usr/local/lib/odile/verify.html`; `apply_demo_public.py --report` then read
`"demo_command": false` until the next deploy. `deploy/demo-host/deploy_demo_icons.py`
(t_6b25f6e5) also installs the release page (`templates/verify.html` and its
program `verify/verify.py`), but its `apply_demo_icons.py` now re-injects both
demo paragraphs — the lede and the
`<!--demo-check-->` section — so an icons deploy keeps the page the
demo-public deploy left (ODL-563 follow-up; the pre-fix run was measured
dropping the section at 01:09:17Z). Run the demo-public deploy after a forced
re-cut: its verify step records a FAIL for a `/verify` that does not carry
exactly one `<!--demo-check-->` section, or whose section does not follow the
`#machine` section the note's `measurement` row names (ODL-563), so a stale page
cannot print PASS.

The same re-cut also exposed an old image's listener: the machine's
`odile-manifest.service` predates ODL-521 and its dynamic user cannot traverse
`/etc/odile` once the current installer sets it to 0750 root:odile-manifest, so
`/manifest` answered 503. §6 carries the repair.

A converged machine prints `same` for every piece and still runs the restart
and the verify. The apply restarts Caddy (which drops the socket it is talking
over) and then `odile-agent`; the gateway takes ~35 s to answer again, and its
graceful shutdown can take up to `TimeoutStopSec=90`, so a restart is a
one-to-two-minute outage of the demo.

**The tree's own apply is gated (t_262f7168).** This deploy uploads the
`apply_demo_public.py` that sits beside it, so a checkout of another branch
carries that branch's copy. A copy from before t_ee5aac66 writes the seeded row
again and prunes sessions, and that is the shape of the 2026-11-17 failure: the
live check lost the seed's messages, found one session more than it opened, and
read `demo provisioned` where a converged machine reads `demo converged`.
`main`'s own fence test pins `main`'s copy, not the tree that deploys. Before
the DNS step the deploy now reads the file's contract line — `APPLY_CONTRACT` in
the apply, spelled `odile-demo-public-apply/2: seed written once, nothing
pruned` — and exits 2 with `error: refusing this tree: … carries no no-rewrite
marker` when it is absent. A refused tree changes nothing: no DNS call, no
console, no upload. The same refusal covers a tree with no apply beside the
deploy at all.

**The deploy is the re-assert — but a boot must not need it (t_1b8fe0a4).**
After Servury's Montreal reboot (2026-12-09 20:34:55Z) this machine's
`odile-firstboot` re-ran `install-stack.sh`, which rendered the config from the
image's bench template: `webapp.public_url` went back to
`http://tenant.odile.test:9130`, and `POST /auth/password-login` on
`demo.odile.fyi` answered `400 Invalid Host header` until this deploy (or the
CoS's manual repair) re-set the name. Two changes stop that at the source, and
neither is this deploy: the image installer renders `webapp.public_url` from
the measured line (`odile.public_url`, else `<slug>.<the seed host>`), keeps a
converged value over that derived name, and `odile-firstboot` records the
install before the first-visit page probe, so a converged machine's next boot
prints `odile-firstboot: same` instead of re-running the installer. The deploy
below is still the way back if a key was rewritten — it writes
`webapp.public_url` and the `.env` hash again.

### The report refreshes every five minutes — measured

The claims row "The report refreshes every five minutes" (`docs/CLAIMS.md` §1
*The demo machine*) is a row about this machine, and the tenant image alone does
not satisfy it: ODL-397 writes `/var/lib/odile/attestation.json` from the boot
report once, and the demo boot of 13 November was still being served on 16
November. The demo therefore runs the same root timer HQ's `/verify` has run
since ODL-322 — `odile-attest-refresh.timer`, every five minutes, the tenant's
own `/usr/local/lib/odile/attest.py`, an atomic rename over the file Caddy
serves. `apply_demo_public.py` §6b installs it (enabled, started, one refresh
now); `check_demo_public.py` fails a served `fetched_at` older than ten minutes
and fails the tenant's own file the same way, so a stopped timer cannot pass a
green gate. Inspect it on the machine with:

```sh
systemctl list-timers odile-attest-refresh.timer
systemctl show -p Result --value odile-attest-refresh.service
journalctl -u odile-attest-refresh.service -n 20 --no-pager
```

### The `/verify` lede is demo-only — the choice

The page a judge lands on must not open with the customer row — the grant row
`No one at Odile can log in unless you grant it.` that main landed at bd97247
(the ODL-474 follow-up, unchanged at f0a5e86) and that ODL-929's release cut
kept in `templates/verify.html` and the embedded copies. On this machine Odile
holds the boot key and the sign-in is the shared `judge` account.
`demo.odile.fyi/verify` therefore opens with

> This is Odile's tenant machine: one shared workspace on our measured AMD
> SEV-SNP machine. Odile holds this machine's boot key and can log in. The demo
> password is public by design. Every judge sees these sessions and files.

**The route (ODL-503 finding 1): a demo-only page, not a release re-cut.** The
signed installer's page (`templates/verify.html`, rendered by `verify/verify.py`
as root on 127.0.0.1:8098 since t_4fcd465f) carries one `<!--tenant-->` block
with the customer lede and no demo paragraph. Re-cutting the release to put the
demo row in that block would change what every customer machine verifies.
Instead:

- `deploy/demo-host/verify-lede.html` is the demo's one paragraph, assembled
  from `docs/CLAIMS.md` §"The demo machine" rows; `web/judge.html`, the
  second source until ODL-901 retired the page, is gone;
- `deploy/demo-host/verify-command.html` is the demo's one-line command
  section: the terminal block's last line is
  `cd odile-verify && ./odile-verify https://demo.odile.fyi --expect …`, and
  the page program (`verify/verify.py`) fills `{{MEASUREMENT}}` from the
  machine's own report when it renders the template.
  A tenant URL is not the pin's `source`, so the verifier's own rule needs
  `--expect`; the page is where a judge copies the number. `README.md` names
  the same form and sends the reader to the page for the live value;
  `check_demo_public.py` extracts that line and runs it out of the published
  tarball, so the page and the verifier cannot drift;
- `apply_demo_public.py` replaces the tenant block's one lede in
  `/usr/local/lib/odile/verify.html` — the template `odile-verify.service`
  reads per request — adds the command section after the `#machine` section
  (its note names the `measurement` row, so it follows the row it
  names), and keeps the release page at
  `/usr/local/lib/odile-demo-public/verify.html.release` for the rollback.
  The demo deploy's three `/verify` steps are one function,
  `ensure_verify_page`, in the order lede → command → release: the release
  step runs last and has the final word on both files, so a deploy that changes
  the lede and re-cuts the release page in the same run still leaves the copy
  byte-equal to the shipped page.
  Both demo steps store the page's *release body* (the page with the two
  injections undone), never the demo page, so a caller that runs the lede step
  alone — `apply_demo_icons.py` does — cannot put the demo lede and
  `<!--demo-check-->` in the rollback slot. The release page is the one the
  demo deploy uploads, `templates/verify.html`
  — the same bytes the signed installer embeds and writes at first boot. The
  apply checks the template's body under the two demo injections against that
  page; when the boot page predates a release cut it re-cuts
  `/usr/local/lib/odile/verify.html` from it and writes `verify.html.release`
  from the same bytes, so the rollback copy is the page this tree ships, not
  the image's first-boot copy (t_0dff2799: the boot page still carried
  ODL-929's retired `before you set your sign-in`). This is the "the demo
  deploy ships the release installer" route — it ships the installer's page,
  the one file the rollback needs, rather than the whole installer, which
  would rewrite the owner's config. A converged run prints one `same` line from
  the release step for the two files; `--dry-run` prints `would write` and
  writes nothing;
- the demo-public deploy's `apply --write` and the t_6b25f6e5 icons deploy are
  the two writers of this page. `odile-release-setup.service` converges
  **once** (t_ee5aac66 writes a done marker under `/var/lib/odile`), so after
  the first boot the release installer no longer rewrites the template; there
  is no boot unit and no `--tune` re-assert. The icons deploy installs
  `templates/verify.html` and `verify/verify.py` and its `apply_demo_icons.py`
  re-injects both the lede and
  the `<!--demo-check-->` section (§2), so it keeps this page; when it rewrites
  the page it stores the page's release body as the rollback copy, but it does
  not re-cut that copy from the shipped page — run the demo-public deploy after
  a forced re-cut;
- a customer machine never runs `apply_demo_public.py`, so its `/verify` keeps
  the general row. `tests/test_demo_public.py` renders both pages through the
  release renderer and pins the sentence each one shows. The same test runs
  the anchor against `installer/odile_install.py` and `release/odile_install.py`
  in `make check`: a re-cut that moves the tenant block or `#machine`, or adds
  a second lede, turns the gate red, and the apply then exits non-zero rather
  than serving a half page.

Rollback, as root on the machine:

```sh
sudo install -m 0644 /usr/local/lib/odile-demo-public/verify.html.release \
    /usr/local/lib/odile/verify.html
```

`verify.html.release` is the tree's release page, and every demo-public deploy
refreshes it from the `templates/verify.html` it uploads; a rollback therefore
serves the page this tree ships, rendered by `verify/verify.py` with the
machine's own values — not the page the image wrote at first boot (t_0dff2799).
That holds in the run that changes the lede too, because the release step runs
last: after it, the copy is byte-equal to the shipped page and `--report`'s
`rollback_is_release_page` is `true`.
The template is read per request, so no restart is needed. `--report` prints a
`verify` object with the template's hash, `demo_lede`, `demo_command`,
`customer_lede`, whether the rollback copy is present, its hash
(`rollback_sha256`) and whether it is the tree's release page
(`rollback_is_release_page`).

### The meter is gone

The demo used to stop and mask the meter here. It no longer does (t_ee5aac66:
the machine's meter state is its own), and the meter is **removed on this
machine**: on `odl-fake01` the unit is not installed
(`systemctl is-enabled odile-meter` → `not-found`), `/etc/odile/meter.key` is
gone and the `odile-meter` user is deleted (t_e237e261, merged into `main` at
`0a4b726`; the installer no longer installs the meter product-wide). The
`.env` carries **no** inference key: the machine's one key is root-only in
`/etc/odile/key.env`, which `odile-agent.service` reads through
`EnvironmentFile=`, and `apply_demo_public.py` reads it from there as its guard
(t_ac8e31ef). The old `/etc/odile/meter.key` fallback is deleted (t_dd815e89,
the CoS's 2026-11-14 13:55Z directive), and so is the profile `.env` copy.
`apply_demo_public.py --report` no longer
prints the unit's state; the check asserts the report carries no meter object
and that `systemctl is-enabled odile-meter` is `not-found`.

## 3. The spend risk, stated plainly

**There is no meter by decision.** The tenant's Hermes calls NEAR AI directly
with the machine's one key — `/etc/odile/key.env`, 0600 root:root, which
`odile-agent.service` reads through `EnvironmentFile=` — and nothing counts or
caps tokens. A stranger who has the published password can spend the trial
credit up to the provider's own balance. That is the same exposure a real tenant
has on the same route.

**There are no run caps either** (t_ee5aac66, Savio 2026-11-13: *"they are free
to make changes, can see past sessions, no unexpected reverts / locks /
deletes"*). A real tenant's config sets neither a turn limit nor a session
limit, so the demo sets neither and writes none: the turn and session limits in
`config.yaml` are the owner's, and a judge who sets one in Settings keeps it
across the next deploy. The old three-session / twenty-five-turn pair is
deleted. A fourth concurrent session runs — `check_demo_public.py --sessions`
measures exactly that.

The provider fallback / spare key is Savio's to set up in Hermes settings; the
tenant `.env` carries **no** inference key — it is the installer's three-key
dashboard allowlist, and the one key is root-only in the unit's
`EnvironmentFile=` (t_ac8e31ef, 2026-12-11). There is no daily spend check
and no daily reset and no prune: **a judge's own sessions** persist across
deploys and reboots, and the seeded session is written once (a stale persisted model route is
migrated on a warm move). A session the team
opens for R&D or testing is not a judge's and is deleted after use — the
cleanup is mechanical (`tenant_console.py`'s `create_session()` records every
id, `close_sessions()` / `session_scope()` deletes each and proves the `GET`
404), and `docs/ops/OPERATING.md` § *Demo host — a test leaves no session* is
the rule.

The provider row is **owned here too**: since ODL-1084 the tenant config's
model block names the in-process `near-e2ee` Hermes model-provider plugin
(`model.provider: near-e2ee`, `model.base_url: https://cloud-api.near.ai/v1`)
and there is no `custom_providers` row. `apply_demo_public.py` sets the
provider name, drops the retired plaintext `custom_providers` / `providers`
Near AI row (and the receipt snapshot's) on sight, and validates the YAML
before every write; `--report` prints the provider the machine actually uses
(`model.provider` and `model.base_url`), and `check_demo_public.py` fails on
any other label or route.

### What a judge can reach on this machine

The published password signs in as `judge`, and the transport it lands on runs
one command per `shell.exec` as `tenant` — an account with passwordless sudo
(`sudo -n id -un` → `root`). That is the demo's design: one shared machine,
Odile holds the boot key, and the public copy says so. These are the commands
that measure it, run through the tenant's own Webapp transport
(`tenant_console.py`); this is the 2026-12-11 23:44–23:47Z transcript:

```sh
$ id -un; sudo -n id -un
tenant
root
$ ls -l ~/.hermes/.env
-rw------- 1 tenant tenant 272 Dec 11 23:44 /home/tenant/.hermes/.env
$ grep -c "^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=" ~/.hermes/.env
0
$ ls -l /etc/odile/key.env; cat /etc/odile/key.env
-rw------- 1 root root 76 Dec  9 05:46 /etc/odile/key.env
cat: /etc/odile/key.env: Permission denied
$ env | grep -c "^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY="
1
$ env | sed -n "s/^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=//p" | cut -c1-6
sk-6ab
$ systemctl is-active odile-meter; systemctl is-enabled odile-meter
inactive
not-found
$ ls -ld /var/lib/odile
drwxr-xr-x 2 root root 4096 Dec 11 23:45 /var/lib/odile
$ sudo -n nft list ruleset
sudo: nft: command not found
```

Read it as three facts, not one:

- **The profile `.env` carries no inference key** (t_ac8e31ef, 2026-12-11). It
  is the installer's own three-key dashboard allowlist — 0600 `tenant:tenant`,
  272 B — and `/etc/odile/key.env` is 0600 `root:root`, so `tenant` cannot read
  the store. Before this card the same block read `grep -c` → 1 in a 348-byte
  profile `.env`; that copy is gone, and the key was **not** rotated.
- **The key is out of the judge's `shell.exec` environment; two paths to it
  remain.** `shell.exec` is a child of the gateway, whose environment systemd
  built from `EnvironmentFile=/etc/odile/key.env`, and the shipped release's
  Hermes strips `HERMES_CUSTOM_*_API_KEY` from that child's environment — so
  `env | grep -c` in the judge's own shell answers `0` since this machine moved
  to release `2026.12.07-2` / Hermes commit `3b7b27ab` (2026-12-13; §12's
  measured table, re-read 2026-12-13T03:53Z;
  the block above is the 2026-12-11 transcript from the release before the
  move, when the same command answered `1` and printed the prefix `sk-6ab`).
  The dashboard username and the scrypt verifier still appear in `env`
  (`…_BASIC_AUTH_` names → `2`): the pin's blocklist names
  `…_SECRET`/`…_PASSWORD`, not those. Dropping the `.env` line removed a
  duplicate plaintext file and made the unit's `EnvironmentFile=` authoritative
  — with a `.env` line present Hermes's `get_env_prefer_dotenv` prefers it, so
  rotating `key.env` alone would keep spending the old key — and the stack move
  did **not** make the key root-only on the demo. The exposure is option A's,
  and its cap is the provider's per-key `$0.50` limit
  (`docs/ops/evidence/2026-12-09-demo-key-spend-limit/`). A Hermes-side scrub
  of the shell's inherited environment was decided on t_b981bed1 (2026-12-12):
  **accept** — the pin already strips the key, and the scrub still leaves two
  paths to the same value: `/proc/<gateway>/environ` (same uid, `yama` `0`, no
  sudo; `grep -c` → `1`, unchanged by the move) and
  `sudo cat /etc/odile/key.env` (the judge's `tenant` is `NOPASSWD: ALL`; the
  value read through `sudo` hashes equal to the value the gateway carries and
  spends). See `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md`
  and §12.
- The meter and the egress shape are unchanged (below).

The 2026-11-14 01:39–01:46Z transcript, kept as history: `sudo -n id -un` →
`root`; the `.env` was 348 B with `grep -c` → 1; `systemctl is-enabled
odile-meter` answered `masked` at 01:4xZ and `not-found` from 15:05Z on (the
unit is gone — t_e237e261, §2); `ls -ld /var/lib/odile` read `odile-meter
odile-meter` at 01:4xZ and `root root` from 17:54Z; `sudo -n nft list ruleset`
answered `nft: command not found`. So the key the agent spends against was, and
is, the key the published password can read; the only cap is the provider's own
balance, because there is no meter to mask or start.

### Egress: no `nft` or `iptables` ruleset

This machine has no loaded `nft` or `iptables` ruleset, and the demo shell is
its owner's: `tenant` reaches the public internet like any tenant would. Those
are the two shapes the check below tests; an eBPF or container-network filter
is not measured (verdict §5). Measured 2026-11-15 through `tenant_console.py`:

```sh
$ command -v nft || echo nft-absent
nft-absent
$ command -v iptables iptables-legacy || echo iptables-absent
iptables-absent
$ sudo -n nft list ruleset
sudo: nft: command not found
$ curl -s -o /dev/null -w '%{http_code}\n' https://odile.fyi/
200
$ curl -s -o /dev/null -w '%{http_code}\n' https://example.com/
200
$ head -2 /etc/resolv.conf
nameserver 1.1.1.1
nameserver 9.9.9.9
```

The HQ demo had a filter, and its own header said what it was: *"Everything
else to 127.0.0.0/8 and ::1 is rejected. Internet traffic is untouched."* It
was a **loopback** filter — the demo shared the box with HQ, so the rule kept
the demo uid off `127.0.0.1` — not an egress control. So the sentence ODL-501
was asked to prove, "the demo profile cannot reach the internet except the meter
and DNS", was false as written: measured 2026-11-13, the demo profile fetched
`https://odile.fyi/` with a 200. The exact property, and the only one the rule
bought, is **the demo profile cannot reach any other loopback listener on the
box**. A service bound to `0.0.0.0` stayed reachable through the host's own
address under that rule — measured 2026-11-15 by loading the retired rule
shape, templated to an unprivileged uid: `127.0.0.1:8080` → connection refused,
`203.0.113.139:2222` (sshd, bound `0.0.0.0`) → open, `1.1.1.1:443` → open.

The profile and the filter are gone with the HQ demo (`1257777`, 2026-11-14),
and the meter is removed product-wide (t_e237e261), so the sentence is retired
rather than re-cut: the demo's exposure is the published password and the root
shell behind it, not the network. The egress block in `check_demo_host.sh`
fails if a loaded `nft` or `iptables` ruleset appears here, and records the
internet leg, so this paragraph cannot drift from the machine unnoticed. A
filter outside those two shapes — an eBPF program, or a container network that
does not program nft/iptables — would pass the block (verdict §5).

## 4. Verify

```sh
TARGET="$(dig +short demo.odile.fyi)"           # the zone's current A record
./deploy/demo-host/check_demo_public.py --target "$TARGET" --password-file /path/to/judge-password
./deploy/demo-host/check_demo_public.py --target "$TARGET" --password-file … --persistence
./deploy/demo-host/check_demo_public.py --target "$TARGET" --password-file … --sessions
```

The two DNS rows compare both public names with `--target`; its default is the
tree's redacted `203.0.113.87` (`create_dns.TENANT_IP`, the value the deploy's
own `--target` defaults to), so a live zone needs the flag. Without it those two
rows are the only failures — measured `FAIL (23 passed, 2 failed)`, both naming
`expected 203.0.113.87`; with it the public half is `PASS (25 passed, 0
failed)`, exit 0 (ODL-563 follow-up, t_48e59c67; §8).

`--persistence` writes a file in `/home/tenant/workspace` through the Webapp's
own shell, restarts `odile-agent`, reconnects and reads the file back (measured
2026-11-13: it survives). `--sessions` measures that a fourth concurrent
session runs.

The public half is not the whole definition of done: the machine's own state is
`deploy/demo-host/check_demo_host.sh` (§1). Run it from the repo root on HQ
through the tenant console, not over SSH — its restart leg restarts
`odile-agent`, the gateway that console talks over:

```sh
DEMO_PASSWORD_FILE=/root/.odile/judge-pass.txt ./deploy/demo-host/check_demo_host.sh --tenant
```

Measured 2026-11-14 on the tenant (review run): `demo-host check: PASS
(97 passed, 0 failed)`, rc 0. A `--tenant` run leaves nothing behind: every
session it opens is deleted — the one its socket chat leg mints included — and
a judge's session is left as it stands (the demo keeps its owner's state,
t_ee5aac66).

Every run with a password also measures the relay's core sentence: it opens a
session, gives it one turn, samples the sessions already on the machine (the
seed and up to four others with messages), runs the demo's own apply with
`--no-restart`, and compares. **A deploy changes no session** — for the
sessions the check owns (the one it creates and the seed), the row, its
messages and its title/pinned/hidden/archived flags are byte-identical across
the apply. Every other sampled session is a judge's: it must still **exist**,
and the judge's own turn landing on it while the apply runs is not a change the
check fails on. Every session the check opens is deleted at the end — the four
concurrent ones, the one it deletes, and the console's own `shell.exec`
session, which Hermes keeps as a row too. Existence is the machine's own
`--report --session-id`, never the list endpoint (that window is 20 rows). The
cleanup compares the **set of session ids**: every id it found before is still
there once the ids it opened are subtracted (the found set never shrinks), and
the leak gate stays by id (`every session the check
opened is gone (…): []`). The run's last gate asks `GET /api/sessions/<id>`
about every id it created and fails naming any that answers other than 404; a
judge's session appearing mid-run is not in that set, so it neither fails the
gate nor is deleted. The verifier's 2026-11-14 run had 82 before, 83 after,
and all 8 opened ids gone.

It also asserts there is **no `odile-demo-*` unit file and no `odile-demo-*`
timer** on the machine: `systemctl list-unit-files` and `systemctl list-timers`
both come back empty for that glob.

The block carries **no mutation matcher and no self-update matcher**
(t_69f1a5f3; Savio, 2026-11-13: "Remove everything about freezing in our
project codebase (self-update block included)"). There is no deny-by-default at
the edge, so every write a judge makes reaches Hermes. The check probes the open
shape: `PUT /api/config` and `POST /api/cron/jobs` with the judge session must
**reach Hermes** (422 for an empty body), `PUT /api/config` and
`POST /api/hermes/update` unauthenticated must be 401, a session the judge opens
must delete (`DELETE /api/sessions/<id>` 200, then 404), and `GET /api/sessions`
200 is the control. **A 403 from the edge is the regression**, not the
expectation; measured on this deploy 422 / 422 / 401 / 401 / 200 / 200 / 404.

The delete path is Hermes's, and it needs the session's receipt. A row whose
`gateway.local_policy.v1:<id>` receipt is absent from `state_meta` is refused
`503 storage_unavailable` by `session_local_recovery`, so a judge's Delete on
such a row does nothing (measured 2026-11-14 on two rows; reproduced after a
restart). The demo's own sessions all carry a receipt — the seed's is written
by the apply, and a Webapp-created session's by the gateway. For a receipt-less
row the owner path is:

```sh
sudo -u tenant env HOME=/home/tenant HERMES_HOME=/home/tenant/.hermes \
    hermes sessions delete --yes <id>
```

`--report` lists the live block's matcher names (`caddy.matchers`); the three
left are `@tabicons` (the sign-in page's three tab files), `@favicon` (the
`.ico`-only `Content-Type` matcher inside that handle) and `@apidocs`. A
block that names a `mutation` or `update` matcher fails both the deploy and the
check.

The three tab files are answered by the block itself, from the page root:
`@tabicons path /favicon.ico /icon-32.png /apple-touch-icon.png`,
`root * /srv/odile-demo`, one-year immutable, with `image/x-icon` set
explicitly for the `.ico` (Go's mime table would call it
`image/vnd.microsoft.icon`). The bytes are pinned in
`deploy/demo-host/deploy_demo_public.py`, `apply_demo_public.py` and
`check_demo_public.py`; the check asserts each served body's sha256, its type,
its cache and a HEAD with no body, probes two traversal paths, and the apply's
`--report` carries an `icons` object with the same pins, so the machine's own
copies are checked, not only the bytes at the edge.

The check also asserts the two Caddy copies by hash: the installed
`/usr/local/lib/odile-demo-public/demo-tenant-site.caddy` and the live block in
`/etc/caddy/Caddyfile` must both equal `deploy/caddy/demo-tenant-site.caddy`,
with one marker pair and no console banner (`ready: gateway.ready …`) after
`# END`. On 2026-11-13 a concurrent writer left the installed copy as the whole
6,772-byte Caddyfile and appended the banner to both files; the apply now
re-uploads the committed block and strips the banner, and the deploy fails if
either returns.

The tenant's own reading, as root on the machine or over the console:

```sh
sudo /usr/bin/python3 /usr/local/lib/odile-demo-public/apply_demo_public.py --report
```

It prints the config flags (`near_ai_direct`, `public_url`), the provider row
it actually uses, the `.env` key *names*, the `verify` object
(template hash, `demo_lede`, `customer_lede`, the rollback copy and whether it
is the tree's release page), the Caddy block's
hashes and residue count, the seeded session's row and the last runs' turn
counts. The check also reads the served `/verify` and fails if its first
paragraph is not `deploy/demo-host/verify-lede.html` or if the customer row
(the grant row above) still appears. `--report --session-id <id>` prints one session's row and a
digest of its messages, which is what the deploy-changes-no-session check
compares. What the same console reaches when it runs a shell — `tenant`,
passwordless root, the tenant's Near AI key — is the six-command block in §3,
with its outputs and dates.

## 5. The DNS record

`demo.odile.fyi` is one DNS-only A record, and `deploy/demo-host/create_dns.py`
is its only writer:

```sh
./deploy/demo-host/create_dns.py --target 203.0.113.87    # the tenant (idempotent)
./deploy/demo-host/create_dns.py --target 203.0.113.139   # back to HQ's address
```

The second line moves the record, not a demo: the HQ copy was retired on
2026-11-13 (account, home, units, Caddy block) and its code deleted on
2026-11-14 (t_9d7ee536), so a
working page behind that address needs an HQ demo rebuilt from git history. The
supported way back to a demo is to re-run the deploy against this tenant. Nothing
on the tenant changes either way: Caddy keeps answering `/verify` on the
machine's own name, and the record propagates in a minute.

## 6. Recovery

- **The Webapp is down but Caddy answers**: restart it over the serial console —
  `./deploy/demo-host/serial_console.py --run 'sudo systemctl restart odile-agent'`
  (§11) — or re-run the apply with
  `--write --password-file /run/odile-demo-secret`. The serial transport is the
  one that still works when the Webapp is not answering: it is a login session on
  the machine's own port, not a socket inside the unit.
- **Caddy is broken**: `caddy validate --config /etc/caddy/Caddyfile`; the
  apply backs the file up (`/etc/caddy/Caddyfile.odile-demo-public.bak`) and
  rolls back on failure.
- **`/manifest` answers 503 `manifest unavailable` after a forced re-cut**: the
  running image's `odile-manifest.service` predates ODL-521 — it has
  `DynamicUser=yes` and no `SupplementaryGroups=odile-manifest`, so the
  listener's dynamic user cannot traverse `/etc/odile` once the current release
  installer sets it to 0750 root:odile-manifest (measured 2026-11-15T20:12Z on
  this machine, ODL-563). Install the image's current unit —
  `deploy/image/odile-manifest.service`, which carries `User=odile-manifest-svc`
  and `SupplementaryGroups=odile-manifest` — over
  `/etc/systemd/system/odile-manifest.service` **and**
  `/usr/local/lib/odile-image/odile-manifest.service`, then
  `systemctl daemon-reload && systemctl restart odile-manifest`. The loopback
  (`http://127.0.0.1:8012/manifest`) and the machine's own name must both
  answer 200; the demo-public deploy's `GET …/manifest` row then passes.
- **The account is locked** (too many wrong passwords): the tenant's own
  recovery path is `/first-visit/reset` with the recovery code on the machine;
  then re-run the deploy to re-assert the judge hash.
- **A config key went back to the installer's value**: `odile-release-setup.service`
  converges **once** now (t_ee5aac66): its first run writes the signed
  installer's blocks and a done marker at `/var/lib/odile/release-setup.done`,
  and every later boot prints `already converged` and changes nothing. If the
  marker is missing on a machine that has run the installer, the script
  backfills it from its own log rather than run the single-use first-visit
  token again. To retry a failed first run on purpose:

  ```sh
  sudo tail -n 40 /var/log/odile-release-setup.log   # what the first run did
  sudo rm -f /var/lib/odile/release-setup.done
  sudo sh /usr/local/lib/odile-image/odile-release-setup.sh --force
  ```

  `--force` is the explicit retry: removing the marker alone is **not** enough,
  because the script finds its own log's earlier `=== odile-release-setup` line
  and backfills the marker instead of running the installer (measured
  2026-11-14). A forced run appends a new run block to the log and writes the
  marker with its exit code, so the next boot reads `already converged` again.
  The marker is `/var/lib/odile/release-setup.done`. The token the run needs is
  the `odile.token=` value sealed in `/proc/cmdline` (HQ's copy is
  `/root/.odile/demo-setup-token`; §10 has the `objcopy` read when the file is
  gone). A forced run writes the release installer's own `/verify` page over the
  demo template, so run the demo-public deploy afterwards: its release-page step
  re-cuts the template from the `templates/verify.html` it uploads and refreshes
  `verify.html.release` from the same bytes (§2).

  **The forced run shut the sign-in on a machine whose first visit was
  completed by the deploy, not the page** — the pre-fix record, measured
  2026-11-21 on this machine. The script runs the release installer with
  `--first-visit` and `--first-visit-token`, and `ensure_env` decided whether
  the `.env` hash was the owner's by `/etc/odile/first-visit.json`'s
  `signin_set_at` alone: `used_at` only closes the page's own link
  (`check_token`), and `first_visit_signin_set()` never read it.
  `apply_demo_public.py` wrote the `.env` directly and recorded nothing in the
  state, so a machine whose sign-in the deploy set carried the owner's hash
  with **no** `signin_set_at`; the forced run read that as a fresh machine and
  replaced the hash with a scrypt hash of a discarded random password (it
  printed `write the sign-in hash is a placeholder until first visit`), which
  nobody knows. The same run also put `webapp.public_url` back to the
  machine's slug, so `demo.odile.fyi` answered `400 Invalid Host header` and
  the machine's own name `401 Invalid credentials` — and the deploy could not
  run either, because it opens its console with that same account.

  **After t_27f378cc the deploy records the visit it made, so a forced run
  keeps a deploy-set sign-in.** Once `ensure_env` has written or verified the
  judge hash, it stamps `used_at` and `signin_set_at`, one UTC timestamp, in
  `/etc/odile/first-visit.json` — under the page's own `<state>.lock`, with
  every other key preserved, and never by creating the file. The state row the
  deploy prints is `write` on the first run and `same` afterwards, and `warn`
  when the state is missing. The report's sign-in-hash row read PASS before
  and after the forced run (measured 2026-11-21T19:59Z, and again
  2026-11-22T05:29Z with the deploy's own stamp); that row measures the hash,
  not `changed`. A state file that *does* carry `signin_set_at` keeps its
  sign-in through the forced run, but the run still resets
  `webapp.public_url`, so `demo.odile.fyi` answers 400 until a deploy re-sets
  it, while the machine's own name answers throughout.

  The forced run leaves the `.env` alone: the deploy writes the installer's own
  three-key template (`judge account, three keys`), so the forced run's row reads
  `same` — the pre-t_ac8e31ef four-key shape read `rewrite … (outside the
  allowlist: 1)` — and the inference key never enters the file, so
  `check_demo_public.py`'s "the .env carries no inference key" row stays green.
  The deploy depends on `/etc/odile/key.env` alone (present on this machine: 0600
  root:root, one 35-byte key, measured 2026-11-22); when that store is missing it
  stops at its tenant dry run with
  `error: /etc/odile/key.env is missing (the agent unit's EnvironmentFile)`.
  **The deploy below is the recovery either way — it depends on that store, not
  on the `.env` — and the page steps below are only needed where the
  first-visit state is missing:** there the deploy prints `warn` and records
  nothing, the installer still replaces the hash (the ODL-521 fence, unchanged),
  and the next release run that carries the token re-creates the state — which
  is what makes the page steps work. A state that is *malformed* is not the same
  case and nothing here repairs it: `install-stack.sh` keeps the file on a
  re-run ("a spent page stays spent"), the page's own service exits 1 at startup
  (`error: … Expecting property name …`) so the form is not served at all, and
  `ensure_first_visit` stops the release run **after** `ensure_env` has already
  replaced the hash (`error: <state>: Expecting property name …`, or
  `error: <state> is not a first-visit state` when the JSON parses but carries
  no 64-hex token hash); the deploy can only `warn`. Repair is to remove the
  file and let a release run carrying the token re-create it —
  `odile-release-setup.sh --force` reads that token from `/proc/cmdline`.

  1. Open the first-visit page **on the machine's own name**:
     `https://odl-fake01.odile.fyi/first-visit?t=<token>`. On the demo name
     `/first-visit` reaches the Webapp, which answers
     `302 /login?next=%2Ffirst-visit` and so back into the Host gate. The
     token is the `odile.token=` value sealed in the image's command line; HQ
     keeps this machine's at `/root/.odile/demo-setup-token`, and §10 has the
     `objcopy` read of the UKI for a machine whose file is gone. A token that
     has already set a sign-in answers 410 `This link is closed` and an
     unknown one 404, so a 200 form is the state that needs this step
     (measured 2026-11-21: the form was 200 on the machine's name and the demo
     name answered the 302; measured 2026-11-22, the spent token answers 410
     and a missing one 404).
  2. POST `t`, `password` and `password2` with the published password. The
     page answers "Your sign-in is set", writes the `.env` hash — the
     username and the session secret are kept byte for byte — restarts
     `odile-agent`, and shows the recovery code in that one response, so save
     it.
  3. Re-run the deploy from the machine's own base. It re-sets
     `webapp.public_url`, re-injects the `/verify` lede and its `--expect`
     section, and re-asserts the judge hash. The console account is `judge` —
     the apply wrote that username and the forced run keeps it; a machine that
     never ran the demo deploy opens it as `tenant` (§10):

     ```sh
     ./deploy/demo-host/deploy_demo_public.py --base https://odl-fake01.odile.fyi \
       --access-user judge --access-password-file <published> \
       --judge-password-file <published> --target "$(dig +short demo.odile.fyi)"
     ```

     After the recovery `check_demo_public.py --password-file <published>
     --target "$(dig +short demo.odile.fyi)"` passed 73/0 (measured
     2026-11-22T01:24Z), as it did on the run that first recovered the machine
     on 2026-11-21.

  The demo's old boot unit (`odile-demo-public`, which re-ran `apply --tune`
  after every boot) is removed by the apply and does not exist on the machine.
  Nothing re-asserts the demo config or the `/verify` lede at boot; the
  demo-public deploy is the one to run after a boot-time rewrite (§2).

### The 2026-12-09 boot rewrote the tenant name and the `/verify` pair (t_1b8fe0a4)

Measured on this machine after Servury's Montreal hardware upgrade restarted
every VM (2026-12-09 20:34:55Z boot, `odile-agent` 20:37:29Z):

- `/var/lib/odile/firstboot.json` still carried `ok: false` from the first
  boot's fail-closed first-visit page probe (410). The re-run check read `ok`,
  so the reboot ran `install-stack.sh` again; it wrote
  `/home/tenant/.hermes/config.yaml` from the image's bench template
  (`webapp.public_url: "http://tenant.odile.test:9130"`, mtime 20:35) and the
  release setup's done marker meant nothing re-asserted the name.
- Every public Host then answered `400 Invalid Host header`; only the loopback
  bind was accepted.
- `/verify` answered `500 the template left {{REPORT_STATE}} unfilled`: the
  installed page came from one tree and `verify.py` from another (a release
  that predates the slot).

The fixes, all in the image:

1. **The boot is idempotent for a converged tenant.** `odile-firstboot` writes
   `installed: true` (and the seed hash) the moment `install-stack.sh` returns
   0, before the page probe; `installed_already()` reads `installed` or the
   older `ok`. A page that does not answer leaves `ok: false` and the reason
   for the operator, but the next boot prints `odile-firstboot: same` and runs
   no installer.
2. **The installer renders the tenant's own name, and keeps it.**
   `install-stack.sh --public-url` (passed by `odile-firstboot`: the measured
   `odile.public_url`, else `<slug>.<the seed endpoint's host>`) is rendered
   into `webapp.public_url` and `dashboard.public_url`. A value the config
   already carries that is not the bench name wins over that boot-derived name,
   so a re-run cannot demote a converged machine: the demo's
   `https://demo.odile.fyi` stays `demo.odile.fyi` even though the boot derives
   `https://<slug>.odile.fyi` from its seed host. The name is escaped
   before it enters `sed`, so a URL carrying `&` or `|` is rendered literally.
3. **The `/verify` pair is one release or it is not installed.**
   `install-stack.sh` runs `verify.py --check-template verify.html` (every slot
   the page carries is one the program fills) and, when the image carries
   `release.json`, proves both files are the pair that release's own installer
   names (`verify_template_sha256` / `verify_program_sha256`). It then writes
   `/usr/local/lib/odile/verify.release` with the release id and both hashes.

A machine still on the old image is repaired by: setting `webapp.public_url`
back to its public name (or re-running the demo deploy, §2), replacing
`/usr/local/lib/odile/verify.*` from one tree, restarting `odile-agent` and
`odile-verify`, then re-running the deploy. The demo's repair on 2026-12-10
(CoS, backups in `/var/tmp/odl-demo-config.pre-fix-20261210.yaml`) is in this
card's evidence.

## 7. The seed's first turn (the part that is not obvious)

A session-scoped RPC only reaches a session the gateway holds **in memory**, so
the Webapp resumes the stored session when the judge opens it and only then
submits the prompt. Measured 2026-11-13: `session.resume` of the seeded id loads
its two messages and a `prompt.submit` after it runs a normal turn; a
`prompt.submit` *before* the resume answers `4001 permission_denied` ("session
not in memory") — that is what an operator scripting the console sees, and it is
not the judge's path.

Two state rows make the resume work, both written by the apply:

- `gateway.local_policy.v1:<id>` — the receipt. The tenant's
  `session_local_recovery.owned_receipt` refuses another home's profile
  (`profile_mismatch`), so the receipt carries this machine's `profile_id` and a
  `legacy_session_id` binding the HQ demo's constant id, plus the
  `gateway.local_legacy.v1:<id>` lineage row `legacy_lineage_root` requires.
- the receipt's frozen `config_json`. A receipt stores the whole config it was
  minted under; the HQ template's copy routed inference at
  `http://127.0.0.1:8011/v1` (the HQ meter), so a resumed turn on this machine
  failed with `APIConnectionError … base_url=http://127.0.0.1:8011/v1`. The
  apply re-points that snapshot at Near AI (`https://cloud-api.near.ai/v1`)
  and sets its provider to `near-e2ee`, dropping the retired `custom_providers`
  row; it carries no turn or session limit (the demo sets none).
  `apply_demo_public.py --self-test` asserts no `8011` survives, that the
  snapshot's provider is the demo's (`near-e2ee`), and that the snapshot
  carries no cap.

`check_demo_public.py` always proves the judge's first action: it resumes the
seed as `judge`, submits a prompt and reads the marker back out of the
transcript.

## 8. Evidence for this card (2026-11-13)

| What | Where |
|---|---|
| DNS record | `create_dns.py` output: `same A demo.odile.fyi -> 203.0.113.87 (proxied=False)` |
| The Caddy block | At the time, `deploy/caddy/demo-tenant-site.caddy` sha256 `64fd9d64…` (3,213 B, no mutation or self-update matcher); `deploy/demo-host/evidence/odl-503-tenant-report-2026-11-13T1710.json` shows the installed copy and the live block both hash to the block as it stood then (`18b98297…`), one marker pair, `residue_lines: 0`, caddy `active`. The current block and hashes are in the table at the top |
| Signed-in screenshots | `deploy/demo-host/evidence/odl-503-login-1440.png`, `odl-503-login-390.png` (the committed and live page, t_9896a577's artwork build, 94a22b03…), `odl-503-signed-in-1440.png`, `odl-503-signed-in-390.png` (the pinned "Start here — Odile demo" transcript with the check's turn); the judge page: `odl-503-judge-1440.png`, `odl-503-judge-390.png` |
| The gate, measured | `odl-503-check-2026-11-13T2238.txt`: PASS 43/43 at the rebased head (base `87a0f75`) — the 302, the judge sign-in, the seed's reply, the write probes (422 / 422 / 401, control 200), the two Caddy hashes, `/verify` = `/attestation`; earlier `odl-503-check-2026-11-13T1709.txt` was PASS 43/43; `odl-503-deploy-2026-11-13T1706.txt`: PASS, installed == live == committed |
| The tenant's own report | `https://demo.odile.fyi/verify`, measurement `9f01725afd71968f74e6dec5…`, equal to `/attestation`'s |
| The provider row | `odl-503-tenant-report-2026-11-13T1710.json`: `Near AI` at `https://cloud-api.near.ai/v1`, key env `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` (superseded 2026-12-27 by ODL-1084: the config now names `model.provider: near-e2ee` and the `custom_providers` row is retired) |
| Fallback | `./deploy/demo-host/create_dns.py --target 203.0.113.139` (see §5: the HQ copy is retired) |

### Evidence for finding 1 (2026-11-14)

| What | Where |
|---|---|
| The served page | `curl -s https://demo.odile.fyi/verify` sha256 `c08c590e…`, 42,077 B; its first paragraph is `deploy/demo-host/verify-lede.html`; measurement `9f01725a…f137` equals `/attestation` (fetched `2026-11-13T10:28:34Z`) |
| The customer row is gone | `grep -c 'No one at Odile can log in'` on the served page = 0 |
| The customer page | `web/verify.html` unchanged, sha256 `0d16c494…`; the release renderer test shows its `/verify` still opens with the general row |
| The machine's template | `/usr/local/lib/odile/verify.html` sha256 `aa0bf368…`; `apply_demo_public.py --report` → `"demo_lede":true,"customer_lede":false,"rollback":true`; the release page kept at `…/verify.html.release`, sha256 `9622b4e7…` (the page the release installer wrote) |
| The boot unit | `systemctl start odile-demo-public` → `Result=success` at 02:31Z; journal `same /usr/local/lib/odile/verify.html (the demo lede)` … `demo converged`; the tree's `ExecStart=… --tune --keep-hash --write`. A concurrent deploy at 03:29Z wrote the pre-merge template back (`--tune --keep-hash`, no `--write`); t_ee5aac66 removes the unit and makes `odile-release-setup` converge once, after which a boot no longer rewrites the template and the deploy's `--write` is the only writer |
| The gate, before the merge | `deploy/demo-host/evidence/odl-503-followup-check-2026-11-14.txt`: PASS 44/44 |
| The gate, after merging main | `deploy/demo-host/evidence/odl-503-followup-check-2026-11-14T0405.txt`: 46 passed, 1 failed — the failure is the 25-turn cap t_ee5aac66 removes; every `/verify` line and the measurement pass |
| Screenshots | `odl-503-followup-verify-1440.png`, `-390.png` (viewport) and `-1440-full.png`, `-390-full.png`; at both widths `scrollWidth == clientWidth`, 0 `<img>`, body `rgb(234,223,196)`, lede `rgb(74,65,54)` |

### Evidence for the verifier command (2026-11-14)

| What | Where |
|---|---|
| The page's line | `https://demo.odile.fyi/verify` 200, sha256 `6c6fe7aa…`, 43,082 B at 20:15Z; its `<!--demo-check-->` section is `deploy/demo-host/verify-command.html` (sha256 `46c95b39…`) with the measurement it serves, `9f01725a…f137` = `/attestation` |
| The line in a judge's shell | `check_demo_public.py` extracts it and runs it from the published bundle: `expected PASS matches --expect …` / `PASS — the CPU signed this report and the launch measurement matches the pin.`, exit 0 |
| The plain form is the defect | `./odile-verify https://demo.odile.fyi` prints `a tenant run needs --expect <measurement>`, exit 2 — the pin's `source` is the HQ record |
| The pages that hand it over | `README.md` (a `/verify` pointer, no bare command) and the demo page; `/judge` is a 301 since ODL-901, so `web/judge.html` no longer ships |

### Evidence for the restored command (ODL-563, 2026-11-15)

| What | Where |
|---|---|
| The page's line | `https://demo.odile.fyi/verify` 200, 43,159 B, sha256 `3cdd7427…` (measured 20:28Z, after the forced re-cut below was repaired and the deploy re-converged; the report card is live, so its byte count moves with the report). Exactly one `<!--demo-check-->` / `<!--/demo-check-->` pair; the section is `deploy/demo-host/verify-command.html` with the measurement it serves, `9f01725a…f137` = `/attestation` |
| The lede | the deck row verbatim — `Every judge sees these sessions and files.` — `grep -c 'lands in the same workspace'` = 0 and `grep -c 'No one at Odile can log in'` = 0 |
| The check, before and after | public half before the deploy: 20 passed / 4 failed (no command section, the sign-in page's missing credit comment, the two DNS rows); after ODL-563: 23 passed / 2 failed — both were the DNS rows, which then compared the tree's redacted `203.0.113.87` to the live A record. The ODL-563 follow-up (t_48e59c67) gives the rows `--target`, whose default is that redacted `create_dns.TENANT_IP`: on the live zone `./deploy/demo-host/check_demo_public.py --target "$(dig +short demo.odile.fyi)"` is `PASS (25 passed, 0 failed)`, exit 0, and the same file without the flag is `FAIL (23 passed, 2 failed)` with both rows naming `expected 203.0.113.87`. The command row prints `ok` and the page's own line, run out of the published bundle, exits 0 |
| The second run | `deploy_demo_public.py` prints `same` for `/usr/local/lib/odile/verify.html (the demo lede)` and `(the demo command)` — including the 20:28Z run after the re-cut repair — plus the login page, the icons, the Caddyfile block, the config, the `.env` and `state.db`; the page's sha256 is unchanged. In the three run-window readings (19:00:31, 19:02:57, 19:04:15Z — before, between and after the two runs) the seeded session `local-931d9e32…` kept its 22 messages, `messages_sha256 870fa53c…` and both timestamps. A live count moves after the card — a check's turn appends to the seed by design (21:05Z read 28 messages, `c3746671…`) — so quote the run-window transcript, not a live read |
| The two other writers | 2026-11-15T01:09:17Z: `deploy_demo_icons.py` installs `/tmp/verify.html` over `/usr/local/lib/odile/verify.html`; `apply_demo_public.py --report` then reads `"demo_lede": true, "demo_command": false`. 20:12:29Z: `odile-recut-run2` runs `odile-release-setup.sh --force` and the release installer writes the release page (customer lede, no section) over the template; the deploy restores both (`write … (the demo lede)` / `(the demo command)`) and the next run prints `same` (§2) |
| The re-cut's side effect | the same re-cut set `/etc/odile` to 0750 root:odile-manifest; the machine's old listener (no `SupplementaryGroups=odile-manifest`) answered `/manifest` 503 until `deploy/image/odile-manifest.service` was installed and the unit restarted (loopback and `odl-fake01.odile.fyi` both 200, §6) |

### The published password's reach (2026-11-14)

| What | Where |
|---|---|
| The shell, the root and the key | The six-command block in §3, with its outputs: `id -un` → `tenant`, `sudo -n id -un` → `root`, the `0600` 348-byte `.env` owned by `tenant` with one `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` (`grep -c` → 1), the meter (`masked` at 01:4xZ, `not-found` after t_e237e261), `/var/lib/odile` (`odile-meter` at 01:4xZ, `root` at 17:54Z) and no `nft`; measured 2026-11-14 01:39–01:46Z, re-checked 15:05–15:35Z and re-measured 17:54:57Z through `tenant_console.py` with the published password. **Since t_ac8e31ef (2026-12-11) the profile `.env` carries no inference key** — three dashboard keys, 272 B — the key is root-only in the unit's `EnvironmentFile=/etc/odile/key.env`; §3 carries the re-measured block. From that date until the machine moved to release `2026.12.07-2` (2026-12-13, §12) the judge's inherited `env` still carried it (the shell's `env`, `grep -c` → 1); on the pin the same shell answers `0` while the gateway's `/proc/<pid>/environ` still carries it. **t_b981bed1 (2026-12-12)** measured those two surviving paths (the gateway's `/proc/<pid>/environ` at the same uid and `yama` `0`, and `sudo cat /etc/odile/key.env` through the judge's `NOPASSWD` sudo) and decided the scrub question: accept — the shipped release's Hermes strips the key from `shell.exec`'s child environment, which the 2026-12-13 move put on this machine, and the two paths above still reach it — `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md`. The threat note that carried these facts as prose is deleted history (t_9d7ee536, commit `1257777`); this row and the §3 block are their surviving record. |

**The freeze removal (t_69f1a5f3, 2026-11-14).** At that head the committed
block was `deploy/caddy/demo-tenant-site.caddy` sha256 `64fd9d64…` (3,213 B,
matchers `['apidocs']`); the current block and matcher list are in the table at
the top and §4. Rendered into the machine's own 6,962-byte Caddyfile it came
out at 6,228 B with the same block bytes, and `caddy validate` prints
`Valid configuration`. The check's write probes pass on the live deploy —
`PUT /api/config` 422, `POST /api/cron/jobs` 422, unauthenticated `PUT` and
`POST /api/hermes/update` 401, control read 200, and a judge's
`DELETE /api/sessions/<id>` 200 followed by 404. Until the next deploy the same
run still fails its three byte assertions, because the machine serves the
pre-freeze-removal block (`18b98297…`) and the installed `apply_demo_public.py`
predates `caddy.matchers`: `41 passed, 3 failed`, and the three are named in the
`== the Caddy block` section.

### The sign-in page's tab (t_6b25f6e5, 2026-11-15)

Finding 9 of the brand record: the demo's front door showed the retired ring as
a `data:image/svg+xml` favicon while every `web/` page carried the painted
head. At this head the page carries ODL-504's head — the three links and the
credit comment, no `data:` favicon — and the three files sit beside it in
`/srv/odile-demo`, answered by the block's `@tabicons` handle. The two blobs:
block `4ee4e9c8…` (4,641 B), `login.html` `af9baa05…` (167,682 B after t_56e20a53's
comment re-cut; `077f47d5…`, 167,642 B, at this card's head).
`caddy validate` on the rendered block prints `Valid configuration`;
`tests/test_demo_tenant_caddy.py` starts that block over a scratch root and
measures each path 200 with the committed bytes, `image/x-icon` / `image/png`,
the one-year immutable cache, a HEAD with no body, and no request that reaches
a file outside the root. Not deployed by this card: the deploy is the demo
deploy card's, and the live proof is its post-deploy `check_demo_public.py`
(the `== the tab icon` section of §4).

**The judge's data (t_ee5aac66, 2026-11-14).** A deploy now changes no
session and deletes none: a session created before the deploy (2 messages) and
a past session (31 messages) kept their row, flags and message digest
byte-for-byte; the seed was absent before the deploy and was written once
(`local-931d9e32…`, pinned, two messages) — and a re-created seed lifts the
delete's `gateway.retired_session.v1.<id>` tombstone, or its first turn
answers `4001 not_found` (measured). The config and `.env` were byte-unchanged
across the deploy. The old boot unit is removed (`systemctl status
odile-demo-public` → `Unit … could not be found`, no `odile-demo-*` unit or
timer). `odile-release-setup.service` converges once: two `systemctl start`s
after the new script was installed printed `already ran … marker backfilled`
and `already converged`, and `webapp.public_url`, the provider block, `.env` and the
setup log stayed byte-identical. A judge renamed, archived and deleted sessions
over the same socket the Webapp uses (all three on a Webapp-created session,
which carries a receipt; a receipt-less row answers 503 — §4). `check_demo_public.py --password-file …
--sessions` is PASS 53/53. Evidence: `docs/ops/evidence/t_ee5aac66/`.

Round 2 (2026-11-14, the check's session cleanup and the release-setup
retry): `docs/ops/evidence/t_ee5aac66/session-cleanup-and-retry.md` — the
check is PASS 59/59 with `17 before, 17 after, 8 session(s) opened`, every id
gone, the deploy deletes its three console sessions (`18` before / `18`
after), and the forced retry runs the installer.

Round 3 (2026-11-14, the merged head `main 0a4b726`):
`docs/ops/evidence/t_ee5aac66/round3-merged-head.md`. The branch's resolved
tree is the verifier's proven `daf788d9…` tree; the gate is green; a subject
created before the deploy kept its row, 2 messages and digest `cbd5b17d…`
across the deploy and a `systemctl start odile-release-setup.service` (whose
journal says `already converged … nothing to do`, `Result=success`); the
config, `.env`, `/verify` template and setup log were byte-unchanged; the unit
is not found and there is no demo timer; the check is PASS 57/57 with `76
before, 76 after, 8 opened all gone` (the two meter rows main removed are no
longer counted); rename/delete/archive were re-measured.

Round 3b (2026-11-14, after t_9d7ee536 and Round 9 merged — `main 8d395d7`):
`docs/ops/evidence/t_ee5aac66/round3b-merged-head.md`. The rebase took main's
HQ retirement and the seed path move (`deploy/demo-host/seed/`) and kept this
card's shape; the gate is `Ran 1595 tests — OK` (the HQ tests are gone) with
the linters green; a new subject kept its row, 2 messages and digest
`aeb3d3c1…` across the deploy (reconnect 36s) and a `systemctl start
odile-release-setup.service` (`already converged … nothing to do`,
`Result=success`), with the config, `.env`, `/verify` template and setup log
byte-unchanged; the unit is not found and there is no demo timer; the check is
PASS 57/57 with `86 before, 86 after, 8 opened all gone` (a first run failed
only on the dashboard sign-in rate limit, 400, and passed 57/57 after the
documented wait); rename/delete/archive were re-measured.

**The customer row after ODL-929's release cut (ODL-932, 2026-11-23).** The
release page's customer row is the sibling grant row main landed at bd97247,
`No one at Odile can log in unless you grant it.` — `templates/verify.html:111`,
the embedded `VERIFY_TEMPLATE` in `installer/odile_install.py` and its
`release/` copy — and ODL-929's cut did not move it. The three demo programs name that sentence once
(`CUSTOMER_SENTENCE`: `apply_demo_public.py:139`, `check_demo_public.py:87`,
`deploy_demo_public.py:159`), and `tests/test_demo_public.py`'s
`CustomerRowTests` pins the shipped page's tenant block to the same constant,
proves `--report`'s `customer_lede` flips with the file it reads, and sweeps
the demo's copy-bearing files with whitespace flattened. That sweep is the
point: §"The `/verify` lede is demo-only — the choice" used to quote the
retired A1 row **wrapped across two lines**, so the card's line-based grep
returned nothing while the row was still here. The deploy from this branch
installed the updated apply (installed sha256 = tree's `eb3164b1…`), left the
demo lede and command `same`, and the live
`check_demo_public.py --target "$(dig +short demo.odile.fyi)"` is
`PASS (26 passed, 0 failed)`; `apply --report` on the machine reads
`"demo_lede":true,"demo_command":true,"customer_lede":false,"rollback":true`,
the served `/verify` opens with `deploy/demo-host/verify-lede.html` (sha256
`6d581e13…`, `grep -c 'No one at Odile can log in'` = 0), and the rollback copy
`verify.html.release` (sha256 `548bc270…`) line 111 carries the grant row.
Evidence: `docs/evidence/a2-demo-lede.md`; transcripts in
`docs/ops/evidence/t_96eff57f/`.

**Resolved — the rollback copy is the tree's release page (t_0dff2799,
2026-11-24).** The demo deploy now ships the release page itself
(`templates/verify.html` → `/usr/local/lib/odile-demo-public/verify.html`,
the bytes the signed installer embeds), and `apply_demo_public.py` compares the
template's body under its two demo injections with it (§2, §"The `/verify` lede
is demo-only"). The 2026-11-24 deploy re-cut both files: `write
/usr/local/lib/odile/verify.html (re-cut from the release page 1f5314db…)` and
`write /usr/local/lib/odile-demo-public/verify.html.release (the release page
1f5314db…)`. The rollback copy's sha256 is `1f5314db…` — the tree's page, the
installer's own `VERIFY_TEMPLATE_SHA256` — with zero `before you set your
sign-in` and one `before you sign in`. A second deploy prints
`same … (the release page 1f5314db…)` for both. Installing the rollback copy
with §2's command served the release page rendered by `verify/verify.py` with
this machine's own measurement (`83bd3fce…`) and the customer row, and the next
`--report` read `"demo_lede":true,"demo_command":true,"customer_lede":false,
"rollback":true,"rollback_is_release_page":true`. Evidence:
`docs/evidence/a2-demo-release-page.md`.

Review round 1 (2026-11-24) found one ordering defect in the new mechanism: the
release step ran **first**, and a lede edit made the lede step write its
pre-injection page — the release body with the old lede and
`<!--demo-check-->` — over `verify.html.release`, so `--report` read
`rollback_is_release_page:false` while the deploy still printed PASS until the
next run healed it. The three steps are now one function,
`ensure_verify_page`, in the order lede → command → release, and both demo
steps store the page's release body rather than the page. `apply --self-test`'s
`a lede change keeps the rollback copy the release page` exercises the whole
three-step path with a changed lede; it fails on the round-1 program (the copy
came back `4b065ef0…`, the demo template, carrying `<!--demo-check-->`) and
passes at this head. On the demo host the converged deploy prints `same` on all
three steps, the copy is `1f5314db…`, and `--report` reads
`"rollback_is_release_page":true`.

## 9. The boot image is a footgun — read before any power action

A Servury **power action boots whatever custom image is staged** in the
boot-image slot (`next_start: custom`), not necessarily the release the machine
ran before. On 2026-11-13 this machine had `f7bc0ceb…` (an odlukitest UKI, built by card
t_c1e0f336) staged; a restart for an unrelated Caddy outage booted it, the guest configured
odlukitest's address, and — because the seal no longer matched — the initramfs
re-keyed the LUKS volume and shredded the first-boot bootstrap key. The tenant's
own UKI then asked for the disk passphrase, which Odile does not hold.

Check before every restart:

```sh
curl -sS -H "X-Reseller-Key: $(...) " \
  'https://servury.com/api/reseller.php?action=boot-image&id=0badc0de'
```

`next_start` must be `custom` with
`image.url=https://odile.fyi/releases/m1/odile-tenant.efi` and
`sha256=5cb318083d2ce0…`, or `release` for the vendor image. To put the
tenant's own image back (the route measured on 2026-11-13, download ready in
10 s):

```sh
POST ?action=boot-image&id=0badc0de
{"url": "https://odile.fyi/releases/m1/odile-tenant.efi",
 "sha256": "5cb318083d2ce0555132a008b0d5dfb7613e6bd0a3fb19d0ae29adac8b1b6a5e"}
```

then `POST ?action=power {"action":"restart"}` and read `?action=serial` until
`bb-sealed-unlock: root_crypt opened with the SNP-derived key` and the
`odile-release-setup … · odl-fake01 · instance 0badc0de` header. The guest's
identity comes from the UKI's own command line; the wrong UKI shows
`odlukitest`/`.117` there.

If the seal is broken, the only two openings are the passphrase (the user's, in
the panel console — Odile holds no copy) or a disk rebuilt from
`/srv/odile-releases/m1/odile-tenant-sealed.raw`.

## 10. After a reinstall or a full first boot

`odile-release-setup.service` converges once (t_ee5aac66), so a boot no longer
re-runs the installer. A boot that ends `rc≠0` (for example after a restore)
leaves the machine with the **tenant's own Caddy block only** —
`demo.odile.fyi` then has no site, Caddy's TLS handshake for it fails with
`tlsv1 alert internal error`, and the Webapp is reachable on
`https://odl-fake01.odile.fyi` instead. There is no boot re-assert to repair
it; run the deploy against the machine's own name:

```sh
./deploy/demo-host/deploy_demo_public.py --base https://odl-fake01.odile.fyi \
  --access-user tenant --access-password-file <published> \
  --judge-password-file <published>
```

A machine that has just finished its first boot is behind the **first-visit**
gate (`/login` 401 for every account). Its token is the one in the boot UKI's
command line — recover it with
`objcopy -O binary --only-section=.cmdline <uki>.efi /tmp/c; tr -d '\0' </tmp/c`
and open `/first-visit?t=<token>`; setting the sign-in with the published
password lets the deploy in as `tenant`. The deploy then writes the `judge`
account, the demo block and the seed (when the row is absent), and the demo is
back without a reboot (measured 2026-11-13: deploy PASS in 48 s).

### A reinstall burns the seed token — reset it first

The same command line carries `odile.token=`, the **single-use** setup token
this instance's image was built with. A Servury reinstall replaces the disk and
comes back on the vendor release, so the burn lands on the next boot of the
tenant's own image — re-staged and booted as §9 describes, with no
`/etc/odile/seed.json` and the same spent token. The exchange answers `410 used`:
`odile-firstboot` prints `fail-closed: seed token used`, the release-setup run
installs nothing, logs `=== rc=1` and still writes its done marker — so every
later boot prints `already converged` (§6's `--force` is the only re-run) — and
the machine lands in exactly the state above: tenant Caddy block only, nothing
installed. `token rotate` is not the fix: a fresh plaintext never reaches a
command line already sealed into the image.

Reset **before** the reinstall and that boot installs cleanly, with no marker to
clear. Reset afterwards and the failed boot's marker is already written: remove
it (`rm -f /var/lib/odile/release-setup.done`, then `--force`) as §6 says, or the
machine keeps answering `already converged` with nothing installed.

Before a reinstall of instance `0badc0de`, un-end that instance's rows in the
seed ledger. The recipe, the hash-vs-instance choice and the rest of the traps
(the copy is `.backup`, not `cp`; do the reset and the reinstall in one window)
are [`seed.md`](seed.md) §6a; on this machine the instance-wide form is:

```sh
sudo sqlite3 /var/lib/odile/waitlist.db \
  ".backup '/root/.odile/waitlist.db.bak-$(date -u +%Y%m%dT%H%M%SZ)'"
sudo -u odile sqlite3 /var/lib/odile/waitlist.db \
  "update seed_tokens set used_at = NULL,
     expires_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+30 days')
   where instance_id = '0badc0de';"
```

It re-arms only this tenant's own seed — the rows stay bound to tenant **and**
instance — and with it that seed's secrets (the NEAR key, the mail relay) for
whoever holds the image.

## 11. The transport: the Webapp console for the RPC, the serial console for root

**One rule: a `sudo` goes over the machine's serial console; everything else
goes over its Webapp socket.** No flag is needed — `--root-transport serial` is
the default on both programs and `tenant_console.run()` makes the split — so
the deploy and the check are run exactly as §2 and §4 print them.

Why the Webapp is not the root transport. On 2026-12-08 the machine's
`odile-agent.service` was hand-set to `NoNewPrivileges=true` — Security's
stop-gap after the published `judge` login was found to be root
(`docs/security/VERDICT-demo-root-2026-12-09.md`) — and inside that unit the
tenant's NOPASSWD sudo does not work: a `sudo` through `shell.exec` answers

```
sudo: The "no new privileges" flag is set, which prevents sudo from running as root.
```

Measured 2026-12-10, when this broke both programs: `deploy_demo_public.py`
died at its first root step and `check_demo_public.py` at `tenant_session_ids`.
The CoS repaired that day's damage over the serial console, which is how the
config, page and renderer were restored.

**The demo's final posture is the installer's shipped unit, with
`NoNewPrivileges=no`** (`docs/security/VERDICT-demo-nnp-2026-12-10.md`): Savio
accepted that every visitor is root on this secret-free demo (t_2893ebd0,
option A: keep), the unit's header says it "deliberately keeps NO
NoNewPrivileges and NO filesystem sandbox" because the agent's own terminal
needs `sudo apt install` (D12), and the flag cannot be scoped to `shell.exec` —
it is inherited by every child of the gateway. The unit that answers `yes` is
therefore not in the demo's posture: `systemctl show odile-agent -p DropInPaths`
names a test drop-in (`20-no-new-privileges.conf`) while a proof holds one, and
the proof removes it. Measured 2026-12-10: the live unit is byte-identical to
the installer's template rendered for this machine (sha256 `b588509f…`), and at
21:02:38Z `systemctl show odile-agent -p NoNewPrivileges` answered `no`. The
transport below does not depend on the flag: it sends a `sudo` to the serial
console either way, and the DoD was measured on 2026-12-10 with a temporary
drop-in that put `NoNewPrivileges=true` back (`systemctl show` → yes, the
Webapp's `sudo -n true` → the sentence above) for the length of a `--dry-run`
and two checks, then removed.

Why the serial console works. The getty on `ttyS0` auto-logs-in as `tenant` —
the same account, the same NOPASSWD sudo, and **no** `NoNewPrivileges`, because
a login session is not inside the unit's sandbox. Servury's panel serves that
port as an xterm over a WebSocket carrying the raw bytes:

```
POST /manage/<id>/console/?action=console_ticket   -> {vmid, ticket}
wss://servury.com/console/<relay>/<vmid>/serial?ticket=<ticket>
```

`deploy/demo-host/serial_console.py` is that client. It asks the panel for one
ticket per session, runs one command at a time as the getty's `tenant`, and
brings back the shell's own exit code with stdout and stderr in separate
windows (a serial line has neither, so the program builds both with nonce'd
markers around the command). The pty's echo is off for the session and back on
when it closes.

**What it needs at HQ** (nothing on the machine, no standing credential on it):

| Piece | Where | Why |
|---|---|---|
| Panel session | `/root/.odile/servury_panel.cookie` — a browser's `Cookie` header pasted verbatim, one line, mode 0600 — else the jar beside it, `/root/.odile/servury_panel.cookies` | the console ticket is a panel POST; `opener_for()` prefers the header, and the login is captcha-gated, so renewing it is a browser step (below), never `--login` |
| The 32-character credential | `/root/.odile/servury_panel_credential` | what the browser login below fills in; on its own it is not a session |
| This machine's Servury id | `/root/.odile/demo-servury-server-id`, one id per line | the panel addresses a machine by id, and the id is a live value the tree does not carry |

**Renewing the session is a browser step, and `--login` cannot do it** (measured
2026-12-12, re-measured 2026-12-13). The login page carries an AnCaptcha widget
— an "I'm not a robot" checkbox, which opens a puzzle — so the credential alone
does not authenticate: `tools/servury_panel.py --login` posts the credential
form with no captcha answer, the panel renders the form again, and the tool prints

```
panel: login refused — the answer is not the dashboard
```

The tool exits 1. It also **unlinks the jar before it tries** (`main()`: "a
stale jar may belong to another account"), so a refused login leaves the jar's
session gone: with the pasted header present the jar file stays deleted —
measured 2026-12-13T03:20Z: `rc=1`, and `/root/.odile/servury_panel.cookies`
was gone while the header file was untouched. On a jar-only machine the same run
rewrites the path, and it holds the panel's anonymous `PHPSESSID` alone (183
bytes, no `remember_token`). `--whoami` does not unlink it, and never drops a
cookie: with the header present it leaves the jar untouched (a run in the same
minute left the jar's mtime alone), and on a jar-only machine it rewrites the
same set. On an expired session it answers `panel: user ? balance ?` — the panel
served `/settings/` its login page.

What works (2026-12-12, and again 2026-12-13 from a session that had died): a
headful Chrome under its own `Xvfb` display with `--no-sandbox`, a private
`--user-data-dir` and `--remote-debugging-port=<a free port>` (`:99`/9222 on
2026-12-12, `:98`/9334 on 2026-12-13 because a sibling run held the first pair),
driven by playwright's `connect_over_cdp`; open
`https://servury.com/login/`, fill `input[name=credential]` from the credential
file, **tick "Remember me for 30 days"** (without it the export carries only
`PHPSESSID` and dies with the PHP session — the 02:29Z export answered a login
page by 03:19Z; with it the cookies were `PHPSESSID`, `remember_token` and
`remember_user`, and two separate processes used the session afterwards), solve
the widget, submit, and then write `ctx.cookies()` to **both** files, mode 0600:
the `name=value; …` line to `/root/.odile/servury_panel.cookie` and a
Mozilla-format jar to `/root/.odile/servury_panel.cookies`. Measured after:
`--whoami` named the account, and the first command below answered `tenant` and
`sudo-code=0`, rc 0.

The widget picks one of three challenges per render and randomises every id and
class suffix (`anC_xm`, `anC_zh`, …), so select by text and by `[id^=anC]`, never
by a fixed id. Measured 2026-12-12 and 2026-12-13: "Find the pair" is a 3 × 3
grid whose answer is the two cells that are pixel-identical — the JPEG bytes
differ, so hash the decoded pixels, not the files; "Rotate the picture" is eight
45° states of one picture, so screenshot each state and pick the upright one;
"Drag the slider" is a photo div and a small piece div, both
`background-image: url("data:image/…")`, whose hole is the piece's minimum-seam
position (the knob moves the piece about twice the mouse delta — re-measure after
each drag). `Done` is a `label`; the modal closes when the answer is accepted,
and the form's `Login` button submits.

The panel's **interactive** console needs no switch — it opens when the page's
button is pressed, which is the ticket this transport asks for. The panel's
`console_log` switch (`tools/servury_panel.py --console --server <id> --action
on`) is a different thing: it records the serial *log* read-only and applies at
the next restart. `serial_console.py` does not touch it.

`tools/servury_panel.py` audits every panel write to `/root/.odile/servury-panel.log`,
so a ticket is one more line there — `POST …/console/?action=console_ticket`.

**Reading it, by hand.** One session, two commands, the same transport the
programs use:

```sh
./deploy/demo-host/serial_console.py --run 'id -un; sudo -n true; echo sudo-code=$?'
./deploy/demo-host/serial_console.py --console-server <id> \
    --run 'sudo systemctl status odile-agent --no-pager | head -5'
```

The first answers `tenant` and `sudo-code=0`; on the Webapp console the same
`sudo` answers the NNP sentence above **while a test drop-in holds the flag**
(with the shipped unit it answers `sudo-code=0` too — the serial console is the
transport that works either way).

**The failure shapes, and what each one means.**

| Output | Meaning |
|---|---|
| `error: no Servury server id: … write … to /root/.odile/demo-servury-server-id` | the id file is missing or names two machines; write one id |
| `error: no panel session: … is missing` | the jar `/root/.odile/servury_panel.cookies` and the credential are **both** missing — that is the pair `serial_console.ticket()` tests, and it does not consult the header file, so a machine holding only `/root/.odile/servury_panel.cookie` still prints this; renew the session as above and write the credential back |
| `no csrf_token on …/console/: the panel session has expired` | the panel answered a login page, so the header (and the jar) are dead; renew the session as above — the message names the header file, and `--login` cannot renew it (the login page is captcha-gated) |
| `the panel refused a console ticket: …` | the console is off for this machine, or the id is another account's |
| `the serial console is at a login: prompt, not an auto-logged-in shell` | the getty's autologin is gone (an image change); the write steps then need the panel console by hand until it is back |
| `no __ODILE_Z_…__ within 300s on the serial console` | the command is still running or the line is wedged; open the panel console and press Enter (or Ctrl-C) |

**Two things a reader of the code needs to know.** The upload staging moved out
of `/tmp`: `odile-agent` runs with `PrivateTmp=yes`, so the Webapp's `/tmp` is a
tmpfs the serial session cannot see — the bytes are staged in
`/home/tenant/.odile-stage` and root installs them from there. And the dry run's
scratch tree is `/home/tenant/odile-demo-public-dryrun` for the same reason.

`--root-transport webapp` keeps the old one-transport behaviour for a machine
whose unit allows escalation (the demo's final posture, and a bench's); it is
the only mode in which a `sudo` runs through `shell.exec`.

**The same split covers the other two writers.** `deploy/demo-host/deploy_demo_icons.py`
and `check_demo_host.sh --tenant` open the serial transport once before their
first write and close it in a `finally`, so a `sudo` in either runs where the
two programs above run theirs — on every machine, including one whose unit
allows escalation. Both take `--console-server <id>` (the check also reads
`CONSOLE_SERVER` from the environment) for the run where the id file is
missing, and need the same two HQ pieces named above; a missing panel session
or id stops them with exit 2 before they touch the machine.

**A session the gateway reaped is replaced, not reused.** Hermes evicts an idle
runtime (LRU / idle TTL), and a `shell.exec` on the evicted id then answers
`4001 session not found or not owned by this transport` — measured 2026-12-10 on
`--persistence`, whose first command followed the seed's own model turn by
minutes: `shell.exec -> 4001 not_found`. `tenant_console.shell()` opens a fresh
session and sends the command once more; a second 4001 is raised. The new id
goes through the console's `on_session` hook, which is the same list the CLI,
the deploy and the check delete in their `finally`, so the replacement cannot
survive as an empty row in the judge's sidebar.

**A probe leaves no session behind.** Every Webapp console session is a row in
the judge's sidebar, so `tenant_console.py`'s CLI, `deploy_demo_public.py`,
`check_demo_public.py`, `deploy_demo_icons.py` and
`check_demo_host.sh --tenant` each delete theirs in a `finally` —
`tenant_console.delete_session()`, Hermes's fenced `DELETE` plus a `GET` that
must answer 404 (the icons deploy through `console_scope()`'s
`close_sessions()`; the host check by id with the tenant's own `hermes sessions
delete` and the `--report`'s `exists:false`) — and nothing else about a probe
survives. The serial transport opens no Hermes session at all: it is a login
session on the machine's own port, so a root-only probe adds no row.
Measured 2026-12-10 after the runs above: `GET /api/sessions` as `judge`
answered two rows — the seeded session (`local-931d9e32…`) and the 2026-12-08
incident session (`local-2dac175e…`) — and no empty row from the deploy, the
check, `--persistence` or any probe.

## 12. Moving the demo's stack to a release (t_3bfd72c0)

The demo machine is not re-imaged for a release. It moves in place, because its
`state.db` (the seeded session and every judge's own sessions) and its
`/etc/odile/key.env` are the state a rebuild would take with it. Measured
2026-12-13: 2026.11.2 / Hermes v0.23.0 at commit `2bd378ed1b8d6bf2192cb26e0a55ff3091e6bd19`
→ 2026.12.07-2 / Hermes v1.0.0 at commit `3b7b27ab49e5fe24a79a0445bafbac07777e903a`.
Transcript: `deploy/demo-host/evidence/t_3bfd72c0-stack-move-2026-12-13.txt`.

**Free the disk first, or the build dies.** The root filesystem had 335 MB free
and the Webapp build stages ~1 GB under `<checkout>/.build`; the first run ended
`Error: ENOSPC … copyfile '…/atomic-text-write.ts' -> '…/.build/webapp-workspace/…'`.
The trees that are safe to remove are the uv cache (`~/.hermes/cache/uv`, 309 MB),
`<checkout>/.build` and `~/.npm` (179 MB); the old dependency environment
(`~/.hermes/installs/<id>/environments/*`, ~430 MB) goes once the gateway is
stopped, because `pm install` builds a new one. Do not drop `tools/ffmpeg` or
`tools/chromium-*`: pm owns the first and the second is the browser tool.

**The two halves of the move.**

1. **Hermes, its dependency environment and the Webapp bundle** — Odile's pinned
   Hermes install script, at the release's own sha256 and commit, run as the
   tenant under a transient unit (a console disconnect must not kill it). Both
   shipped installers short-circuit on an existing checkout (`same`), so this is
   the only in-place path:

   ```sh
   sudo systemd-run --unit=odl-stackmove --description="demo stack move" \
       bash /home/tenant/odl-stackmove/move.sh
   # inside: systemctl stop odile-agent; prune the old env; then, as the tenant,
   # env HOME=… HERMES_HOME=… HERMES_REPO_URL=https://github.com/Odile-AI/hermes-agent.git \
   # bash install.sh --branch odile/v1.0.0 --commit 3b7b27ab49e5fe24a79a0445bafbac07777e903a \
   #      --non-interactive --skip-browser --skip-computer-use
   ```

   It starts nothing: read `install.log`, confirm `hermes --version` names the
   pin and `apps/desktop/dist-webapp/hermes-build.json`'s `sourceHash`/`outputHash`
   equal the manifest's `hermes.webapp` rows, then `systemctl start odile-agent`.
   A `hermes --version` that names the pin while `~/hermes-agent/.git` is still
   detached at the old commit means the run failed late — check `install.log`, do
   not start the gateway on half a move.

2. **The rest of the release** — the pull-based updater on the machine, which
   writes the installer, the skills bundle and `/etc/odile/{manifest,release}.json`,
   verifies each against the signed manifest and snapshots the tree it replaces:

   ```sh
   sudo python3 /home/tenant/odl-stackmove/odile_update.py check --user tenant \
       --release-url https://odile.fyi/releases/release-2026.12.07-2/release.json
   sudo python3 /home/tenant/odl-stackmove/odile_update.py apply --yes --user tenant \
       --release-url https://odile.fyi/releases/release-2026.12.07-2/release.json
   ```

   The plan must show `installer`, `skills` and `records`, and **no** `hermes`
   or `webapp` row: those two moving is the sign that half one was skipped. The
   tool never rewrites the backup program — it warns and names the drift; place
   this checkout's `scripts/backup.py` (the manifest's own `backup_sha256`) at
   `/usr/local/lib/odile/backup.py` and the next `check` prints
   `plan same: this machine already matches the release` with exit 10.

   **`backup.py` is not one file.** Since v3.13 (release `2026.12.09-1`) it
   imports three siblings from the directory it is installed into —
   `repo_key.py` (the machine's key file, read by every restic call),
   `recovery_key.py` and `tls_cert.py` (the heartbeat's `facts.tls`). The
   installer writes them (`ensure_modules_source`,
   `installer/odile_install.py`); a warm move does not re-run the installer, so
   a machine moved this way has a `backup.py` that dies
   `ModuleNotFoundError: repo_key` on every `run`/`verify`. A `--tenant` run of
   `check_demo_host.sh` uploads all three beside the program and installs the
   absent ones at `/usr/local/lib/odile/` 0755 root (the transcript says
   `installed …`); a module already on the machine is never rewritten — the
   check prints `kept` with both shas and the machine's copy wins. Placing them
   by hand is the same four files from this tree.

   **`--release-url` is not optional yet.** HQ's `https://odile.fyi/release.json`
   is a copy in the deployed tree and was still serving 2026.11.28-3 on
   2026-12-13, while the tree's `release/` was 2026.12.07-2. The release
   document and its artifacts were staged byte-identically under
   `https://odile.fyi/releases/release-2026.12.07-2/` (each fetched back and
   hashed); repointing `/release.json` is a separate decision. `/release.json`
   and `/srv/odile-releases/` carry no secret — the whole release is public by
   design.

**The demo is then re-asserted and checked, not repaired.** The stack move
changes none of the demo's own pieces (config blocks, the three-key `.env`, the
demo Caddy block, the `/verify` lede, the login page, the tab icons, the seeded
session): the deploy's tenant dry run prints `same` for all of them. Run the
deploy anyway, then the two gates, from HQ:

```sh
./deploy/demo-host/deploy_demo_public.py --target "$(dig +short demo.odile.fyi)" \
    --judge-password-file … --root-transport webapp
./deploy/demo-host/check_demo_public.py --target "$(dig +short demo.odile.fyi)" \
    --password-file … --root-transport webapp
DEMO_PASSWORD_FILE=… ./deploy/demo-host/check_demo_host.sh --tenant
```

`--root-transport webapp` works on this machine because its unit allows
escalation; the serial transport is the one that works either way (§11).

**What the move buys in the judge's shell, and what it does not.** After it,
`env | grep -c '^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY='` answers `0` in the
judge's `shell.exec`, while `/proc/<gateway>/environ` and
`sudo cat /etc/odile/key.env` still carry it and the dashboard username and
scrypt verifier still appear in `env` (the pin's blocklist names
`…_SECRET`/`…_PASSWORD`, not those). The judge is still root and the key is
still in the gateway's exec environment — t_b981bed1's named revisit.

### The measured move, 2026-12-13

`deploy/demo-host/evidence/` is local-only (`*evidence/*` in
`tests/test_public_tree_shape.py`), so the full transcript stays there as
`t_3bfd72c0-stack-move-2026-12-13.txt` and this is the part that belongs to
the tree.

| Fact | Before (2026.11.2) | After (2026.12.07-2) |
|---|---|---|
| `hermes --version` | `Hermes Agent v0.23.0 (2026.9.24) · stable · local 2bd378ed1b8d` | `Hermes Agent v1.0.0+21.g3b7b27a (2026.9.24) · upstream 4162ecf1 · local 3b7b27ab` |
| `~/.hermes/hermes-agent` HEAD | commit `2bd378ed1b8d6bf2192cb26e0a55ff3091e6bd19` | commit `3b7b27ab49e5fe24a79a0445bafbac07777e903a` |
| judge `shell.exec`: `env \| grep -c '^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY='` | `1` | `0` |
| judge `shell.exec`: `…BASIC_AUTH_` names | `2` (USERNAME, PASSWORD_HASH) | `2` (unchanged — the pin does not void them) |
| `/proc/<gateway>/environ` | `1` | `1` (the unit's `EnvironmentFile=` is unchanged) |
| `/etc/odile/key.env` | `1`, sha256 `1526d366…` | `1`, sha256 `1526d366…` (not rotated) |
| `/etc/odile/release.json` | absent | release `2026.12.07-2`, `generated_at 2026-12-11T03:00:00Z` |
| `/etc/odile/manifest.json` | `92d3f747…`, commit `2bd378ed1b8d` | `3ac63a17…` (= the tree's `release/manifest.json`), commit `3b7b27ab49e5` |

The Webapp bundle is the release's by the release's own hashes: the machine's
`apps/desktop/dist-webapp/hermes-build.json` carries
`sourceHash 676a6912f90d59eb…` / `outputHash f1d1a2fc99466dbb…` / node
`26.12.1`, which are `hermes.webapp.{source_sha256,output_sha256,node}` in the
manifest. `odile-update check` against the release document printed
`signature OK`, `boot kernel … matches this machine`, and a plan of
`installer replace`, `skills replace (8 changed, 0 added, 4 left in place)` and
`records write` — with **no** `hermes` or `webapp` row, i.e. half one was
already done. `apply --yes` printed `applied release 2026.12.07-2`; the next
`check` printed `plan same: this machine already matches the release` (exit 10).

The state the move had to keep, kept: the seeded session
`local-931d9e32…` (82 messages), the judge's own rows (5 session rows in all,
including the 2026-12-08 incident row), and `/etc/odile/key.env`'s bytes. Both
live gates ran after the deploy and before handoff: `check_demo_public.py`
PASS 74/74 with real turns answered, `check_demo_host.sh --tenant` PASS
(116 passed, 0 failed, restart leg 349896 → 352178 with the same cookie).

Two failures on the way, both disk, both re-run rather than worked around: the
first `install.sh` run ended `ENOSPC … copyfile '…/atomic-text-write.ts' ->
'…/.build/webapp-workspace/…'` (335 MB free against a ~1 GB staging tree), the
second `~/.npm`/`.build` prune let the same script finish. Nothing in either
failure was worked around by editing the script, the pin or the release.

### The 1-vCPU Nano rebuild (ODL-1078, 24 December 2026)

The old 2-vCPU Core lapsed on 2026-12-22; Savio's 2026-12-24 answer
rebuilt the demo on the paid 1-vCPU Blackbox Nano (invoice abb16fdc) `13474647` (`odl-69f886`,
2 GB / 25 GB, term to 2027-11-27) and repointed `demo.odile.fyi`.

1. **The pair, from the shipped release `2026.12.24-2`.** Build the production
   image for one vCPU: sealed initrd with Servury's real `snpreport` from the
   2026.11.1 release (`initrd` `2785f2bd…`), disk `eb144b9ea1381f71.raw`
   (`eb144b9e…`), signed UKI `9f83a6832e5308dc.efi` (`9f83a683…`; measurement
   `264853f3…` with `sev-snp-measure --vcpus 1`), line sha256
   `7d0b3f9e…`, `seal_id=ef2dfa9baeb938f9`, the tenant's fresh seed token and
   `odile.seed_url=https://test.odile.fyi/seed`,
   `odile.public_url=https://odl-69f886.test.odile.fyi`. `uki.sh --vcpus 1
   --sign --pin` places the pin in the disk. Publish both through
   `deploy_releases.py --publish-disk` and `tools/publish_uki.py`, and publish
   the release bundle (`--publish-release release`) so
   `https://odile.fyi/releases/release-2026.12.24-2/` serves it.
2. **Arm the seed first, then the three writes.** `seed.py token issue` refuses
   `key_left_hq` on a tenant whose key left HQ, so re-issue the instance's key
   and token with the documented remedy `odilectl provision odl-69f886
   --config /root/.odile/config.test.yaml --apply` (reuse path: nothing
   ordered, old key revoked, new key in the handoff). Trim
   `/root/.odile/servury_uki_server_id` to invoice abb16fdc's server `13474647`, run
   `tools/servury_panel.py --recycle` with the pair, the line and the boot key
   (`odl-69f886-rw.pub`), then restore the fence file byte-for-byte.
3. **The first boot.** On a Nano the seal re-provision takes about 100 s
   (`bb-sealed-unlock` → `bb-sealed-provision` re-key → `sealed` → `shredded
   the first-boot bootstrap key`); `odile-firstboot` prints `installed
   odl-69f886 (invoice abb16fdc, instance `13474647`) · first-visit 200 · record 2026.12.24-2`
   and `odile-release-setup` ends `=== rc=0` in 4 m 56 s. The boot's own report
   measurement is `208b3c8d…` (`vcpus` 1) while the pin's `sev-snp-measure
   --vcpus 1` value is `264853f3…`; the installer prints `installing with the
   boot's own measurement`.
4. **The deploy.** The production image has no `ttyS0` autologin, so the
   serial root transport stops at `odl-69f886 login:` — use `--root-transport
   webapp` (the shipped unit has `NoNewPrivileges=no`). A freshly seeded tenant
   carries the bench account's sign-in hash, so the first-visit page is the
   seeded sign-in, not a setup form: as root over the machine's boot key, set
   `/home/tenant/.hermes/.env`'s `HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH` to
   the published demo password (`first_visit.hash_password`), restart
   `odile-agent`, then run `deploy_demo_public.py --root-transport webapp
   --base https://odl-69f886.test.odile.fyi --access-user tenant
   --access-password-file … --judge-password-file … --target 203.0.113.87`
   (the redacted target stands for the live address). The deploy writes the
   `judge` account, the demo block, the seed and the five-minute refresh
   timer; its `verify_public` step reads the machine's own name
   `odl-69f886.test.odile.fyi`. A `--dry-run` on a fresh machine fails
   `missing /usr/local/lib/odile-demo-public/login.html` because the dry run
   stages under `/home/tenant/odile-demo-public-dryrun` while `apply_demo_public.py`
   reads the live `LIB` path; the real run works.
5. **The pin and the verifier.** Add `releases["2026.12.24-2"]` to
   `odile-verify.pin` (`vcpu_counts [1]`, the Servury 2026.11.1 artifacts,
   `release_json_sha256` `3a0c3757…`; `docs/runbooks/verify.md` §The 1-vCPU
   Nano plan) and redeploy HQ so `https://odile.fyi/odile-verify.tar.gz`
   carries it; then `./odile-verify https://demo.odile.fyi --expect 208b3c8d…`
   prints PASS on every row and `check_demo_public.py --root-transport webapp
   --target 203.0.113.87 --password-file …` is `PASS (74 passed, 0 failed)`.
6. **Fit, measured.** `free -m`: 1840 total, 908 used, 932 available (gateway
   RSS 466 MB). `df -m /`: 7,444 total, 5,236 used, 1,809 free (75 %); the
   root is the shipped 8 GiB image on the 25 GB disk. `/home/tenant/.hermes`
   3.6 G, `/usr/local/lib/odile` 54 M, `state.db` 647 KB (3 sessions, 10
   messages after the check). Nothing on a row blocks on the Nano.
7. **The seed's title and the re-run (round 1 rework).** The first deploy's
   own verify had one `FAIL`: the seeded row `local-931d9e32…` was titled
   `Seed-…` (the first check turn's answer) instead of `Start here — Odile
   demo`. Hermes ranks title provenance `derived` < `llm` < `user`;
   `apply_demo_public.insert_seed` wrote an unknown `seed`, which ranks below
   `llm`, so the first turn's auto-titler replaced the title. The seed now
   writes `title_source` `user` (highest authority; the LLM titler refuses a
   row at or above its rank), pinned by
   `tests/test_demo_public_sessions.SeedTests`. The live row was converged as
   root in `/home/tenant/.hermes/state.db` (title `Start here — Odile demo`,
   `title_source` `user`, messages kept), the deploy re-run printed
   `demo public: PASS` with 0 `FAIL`, the seed kept its title after a turn,
   and `check_demo_public.py` printed `PASS (74 passed, 0 failed)` again. The
   Caddy block's comment was re-cut to `odl-69f886` (5,311 B, sha256
   `dc5f432e…`); the deploy installed it and `check_demo_public.py` proved
   installed == live == committed.
8. **The landing is the dashboard (ODL-1081, 2026-12-25, release `2026.12.25-1`).**
   Savio, 2026-12-25: "Land on the dashboard." The sign-in landing had been
   the ODL-1076 chat entry ("Untitled chat" + "Message Odile", `/`), with the
   dashboard only at `/#/sessions`; `check_demo_public.py` had never asserted
   the landing. The fork commit `bd3e2cac` on `odile/v1.0.6` makes `/` and the
   empty hash boot the workspace entry, the tenant pin + signed release were
   re-cut (`2026.12.25-1`, carrying `webapp.tar.gz`), and the demo tenant was
   moved in place (installer, Hermes checkout, Webapp, records; the Webapp
   staged into Caddy's `/assets` root and re-branded). `/` now shows the
   Hermes dashboard with the sidebar and the pinned `Start here — Odile demo`
   at 1440, and the workspace dashboard at 390; a fresh load of
   `#/<session-id>` still boots the slim chat entry and "New chat" is one
   click. `check_demo_public.py` asserts the landing (1440: the sidebar's
   Chats row and the seeded session on screen; 390: the dashboard, no chat
   entry) and prints `PASS (76 passed, 0 failed)`; `deploy_demo_public.py`
   printed `demo public: PASS`; `./odile-verify https://demo.odile.fyi
   --expect 208b3c8d…` prints PASS; `/attestation` still reports `2026.12.24-2`
   (the booted image) with measurement `208b3c8d…`. The dashboard first route
   was re-measured at pin `bd3e2cac` and the Product Lead re-cut P1 criterion 1
   to the dashboard baseline on 2026-12-25T18:07Z (limits 60 / 3,500,000 B /
   1,200,000 B / 12,000 ms / 15,500 ms) and criterion-2's reply long-task
   budget to 300 ms on 2026-12-26T17:00Z (measured worst 294 ms); ODL-1088 owns
   re-tightening both (evidence: `docs/ops/evidence/ODL-1081/README.md`;
   numbers in `install.md` §12.6).

### The demo tenant is Odile's own, in the bench state DB (ODL-1114)

`odl-69f886` is an operator-owned tenant, not a person's account:

- its state row is in the **bench** state database
  `/var/lib/odile-test/waitlist.db`, because the machine's measured
  `odile.seed_url` is `https://test.odile.fyi/seed` (ODL-1078);
- `tenant_state.role=demo`, `tenants.email=help@odile.fyi`, and no `accounts`
  row joins the slug: `odilectl tenant adopt odl-69f886 --role demo --owner
  help@odile.fyi --reason … --apply` retired the bench canary account 16 in
  one transaction and left the machine, its DNS record, its NEAR key and
  `machine_pool` untouched;
- the machine's own name `odl-69f886.test.odile.fyi` is intentional: it is the
  measured `bb.host`. It answers `/verify`, `/manifest` and `/first-visit`;
  `/login` answers 302 to `/first-visit`; the Webapp path refuses the Host
  (`/api/health` → 400 `Invalid Host header`);
- production holds no row for invoice abb16fdc's server `13474647`. Its previous demo tenant (the lapsed
  Core box) is recorded `state=destroyed` with every machine column cleared and
  the released machine kept in `detail.released`; its production NEAR key is
  revoked and its heartbeat key is dropped. The old demo's backup repository on
  the storage box is left as it is (no purge, no `purge_after`).

When an app-layer release moves the Webapp build, re-stage Caddy's `/assets`
root from the moved dist: `sudo node /usr/local/lib/odile/odile-webapp-stage.mjs
--dist /home/tenant/.hermes/hermes-agent/apps/desktop/dist-webapp --root
/usr/local/lib/odile/webapp` (as root, detached under `systemd-run` for the
~2,000 files). `odile-update` replaces the Hermes checkout and the Webapp
between moves but does not run `install-stack.sh`'s staging, so the gateway's
HTML names an `index-*.js` Caddy answers 404 and the signed-in landing is blank
until the root matches the build — ODL-1105's move to `2026.12.29-1` left that
drift and ODL-1114 re-staged it. After the staging run, `deploy_demo_public.py`
uploads the current apply and restarts; `check_demo_public.py` is the proof.

**Never run `odilectl destroy odl-69f886`.** Since ODL-1112 the console reads
the role first and refuses an operator-owned tenant with exit 4
(`odilectl destroy odl-69f886 …` → `is an operator-owned tenant (role='demo')`),
touching neither the provider, DNS, the key, the state nor the pool. Passing
`--operator-tenant` would override the refusal, release invoice abb16fdc's server
`13474647` and write
it `machine_pool.available` — the next provisioning run would draw and recycle
the public demo. Do not pass it. The legacy bench accounts 1, 3 and 19 are
unchanged by this repair (ODL-1114; evidence
`docs/ops/evidence/ODL-1114/README.md`).
