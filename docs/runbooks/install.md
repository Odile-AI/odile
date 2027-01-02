# The installer — one signed command, run by the user

ODL-203. `installer/odile_install.py` turns a freshly booted Debian VM into a
working Odile tenant. The **user** runs it as root; Odile never logs in, holds no
operator key and never sees the sign-in password.

The tenant install is one extraction: the scrypt hash, the `.env` allowlist, the
managed-block config merge, the atomic writes, the Hermes install, the Webapp
build and the service handling live in the installer. The demo tenant
(`odl-fake01`) runs this same signed installer, so the demo and a customer
tenant cannot drift in the parts that matter.

What the installer cannot prove is the machine's own legs — the measured command
line, the initramfs encrypt/unlock, DNS/ACME against the real host and the
issued certificate. Those are ODL-332; the simulation stops at the loopback gate
(§9).

## 1. Committed files

| File | Role |
|---|---|
| `installer/odile_install.py` | the installer: one printable, standard-library program (it carries the tenant backup, first-visit and verify sources, the tenant templates and the tenant bundle) |
| `installer/odile_install.py.sig` | detached Ed25519 signature, base64; made with the **CI-held** release key by the release workflow's `make release-sign` (§7) |
| `installer/embed_backup.py` | refreshes the embedded tenant backup copy and its pinned SHA-256; the only supported way to change it (ODL-215 follow-up) |
| `installer/embed_support.py` | refreshes the embedded support programs (`odile-support`, `odile-diag`) and their pinned SHA-256; the only supported way to change them (ODL-474) |
| `installer/odile-signing-key.pub` | the **release** public key: it signs this installer, the manifest, `release.json` and the seed certificate; the same PEM travels in the recovery kit and is published at <https://odile.fyi/odile-signing-key.pub> |
| `installer/odile-signing-key.prev.pub` | the release key being retired, shipped for one release; the seed certificate may be verified against it during a rotation (ODL-514) |
| `deploy/seed/seed-key.pub` | the **seed** public key: the key that signs tenant seeds, certified by the release key |
| `deploy/seed/seed-key.crt` | the release key's 64-byte Ed25519 signature over `seed-key.pub` (ODL-514) |
| `installer/embed_tenant.py` | refreshes the embedded standing context and first-run skills, with their pinned SHA-256; the only supported way to change them |
| `installer/sim_tenant.py` | the machine-free tenant simulation and its assertions (§6) |
| `templates/config.yaml` | the tenant config template the installer embeds byte-for-byte; `--self-test` fails if the two differ |
| `templates/skin.yaml` | the Odile Webapp skin the installer embeds and writes to the tenant |
| `templates/webapp-brand.js` | the Webapp brand script the installer embeds and links from the built shell |
| `docs/runbooks/install.md` | this page |

The recovery kit is a JSON file the user receives with the machine:

```json
{
  "slug": "odl-7f3a2c",
  "instance_id": "srv-…",
  "setup_token": "<64 lowercase hex, single use, 24 h>",
  "signing_public_key": "-----BEGIN PUBLIC KEY-----\n…",
  "signing_key_sha256": "<64 lowercase hex: sha256sum of odile-signing-key.pub>"
}
```

`setup_token` is the seed exchange credential (ODL-204,
[`seed.md`](seed.md)); `signing_public_key` is the trust anchor for both the
installer and the seed response — the release key, whose certificate over the
seed key is what the seed response carries. (The plain-text kit the user
receives also prints the seed public key and that certificate; the JSON above
is the installer's input.) `signing_key_sha256` names the exact file that key
must be: the installer prints the digest of the key it is using and exits 3
before the seed exchange when the kit names a different one. Nothing in the kit
is a password or a private key.

## 2. Modes

| Command | What it does | Changes anything? |
|---|---|---|
| `./installer/odile_install.py --self-test` | tests the pure functions: scrypt format, `.env` allowlist, config merge, the embedded tenant bundle's pins, Caddy splice, gate shape, the key file's contract, seed validation, signature, signing-key fingerprint, the boot decision and its record, heap sizing, readiness | no |
| `--verify-signature --pubkey <pem>` | prints the key's file SHA-256 and `SHA256:` fingerprint, then checks this file against a detached signature | no |
| `--print-source` / `--manifest` | prints the whole program or the static manifest (JSON) for audit | no |
| `--dry-run --recovery-kit <json>` | prints the plan; verifies nothing, writes nothing, starts nothing | no |
| `--recovery-kit <json>` (as root) | the tenant install (§3) | yes |
| `--root <dir> --user <u> --port <p>` | the machine-free simulation, as an unprivileged user (§6) | only under `<dir>` |

Tenant defaults: user `odile`, Webapp `127.0.0.1:9120`,
`public_url https://<slug>.<the seed endpoint's host>` — `https://<slug>.odile.fyi`
in production, `<slug>.test.odile.fyi` when the seed is
`https://test.odile.fyi/seed`. `--public-url` names a site the environment's
shape does not (a moved name, §12.4).

The tenant install also takes the boot assertion: `--expect <96-hex>` (the
measurement the verifier printed), optionally `--release <id>` to assert the
release id, and `--boot-report PATH` when the report is not at the tenant
default `/run/blackbox/attest.json`. §3a is the contract. The nightly backup
posts its signed heartbeat to the environment that issued the seed
(`<seed origin>/heartbeat`; production is `https://odile.fyi/heartbeat`, the
receiver's route in `backup.md` §2); `--heartbeat-url` names another receiver.

`--dry-run` prints the exact `name=version` pins the package step would install
and the dated snapshot they come from (§6.1); `--manifest` prints the same table,
the snapshot and this file's sha256, so a release and an installed machine can be
compared field by field.

## 3. The tenant ritual

The user runs, on the fresh machine, as root:

```sh
# 1. put the three files and the kit on the machine (scp, or the installer image)
# 2. check the signature before running anything
./odile_install.py --verify-signature --pubkey odile-signing-key.pub
# 3. the out-of-band check: is that the key Odile published?
curl -s https://odile.fyi/odile-signing-key.pub | sha256sum

# 3. the install; --expect is the 96-hex number the verifier printed
./odile_install.py --recovery-kit recovery-kit.json --expect <96-hex>
```

1. **Signature first, against a key you checked.** The installer prints
   `signing key  sha256 <hex> · SHA256:<base64>` before the `signature` result.
   `<hex>` must equal the `sha256sum` above and the `signing_key_sha256` in the
   recovery kit; `<base64>` is the same key in the spelling the manifest and
   update tools print. Only then does the installer check its own bytes against
   the kit's public key, before the first state change. A one-byte edit fails
   (§7); a kit naming a different key stops it with exit 3, before the seed
   exchange — a bundle and key swapped together would otherwise verify.
2. **Boot check.** It reads the boot report `bb-seed` copied at switch-root
   (`/run/blackbox/attest.json`), compares its signed measurement with
   `--expect`, and stops before the seed exchange on any disagreement (§3a).
   It prints the release, the measurement and the boot-key fingerprint.
3. **Seed exchange.** It POSTs `{token, instance_id}` to
   <https://odile.fyi/seed> and verifies the response through the seed
   certificate: the release key whose digest it printed (the kit's
   `signing_public_key`) certifies the seed key the body carries, and that seed
   key signs the body (§8). It caches the seed at `/etc/odile/seed.json` (0600)
   plus `/etc/odile/seed.sig`. A re-run uses the cache and sends nothing;
   rotating the token is an `odilectl` job (ODL-204).
4. **Odile sign-in.** The password is the one *you chose at registration*: the
   signed seed carries its scrypt verifier (`sign_in_hash`), and the installer
   writes it into `.env` before the Webapp's first boot — so the basic-auth
   gate accepts that password with no page visited, and the first visit is a
   login. The best time to change it is **before the first sign-in**: changing
   it at the account page afterwards re-keys the account, not this machine.
   A classic install with no seed still asks for *your Odile sign-in* here —
   16+ characters, or blank to generate 32 and print it once — and hashes it on
   the machine with scrypt (`scrypt$n$r$p$salt$dk`, the dashboard provider's own
   format); only the hash reaches `.env`, and nobody can sign in until the page
   writes the owner's hash. Either way, Odile sees your password when you
   register and when you sign in at the account page and keeps only a hash of
   it. Your machine is built with a copy of that hash; after that, changing one
   does not change the other.
5. **Install.** OS packages at their exact Debian 13 pins from one dated
   snapshot (git, Caddy, Node, restic, tmux, curl, openssl, Python and the
   libraries Chromium links against; the OS installs no browser — §6.1), the
   pinned Hermes commit `397119fc44` (v1.0.6, from
   Odile's published fork, branch `odile/v1.0.6`; §7) as
   `odile`, the Webapp bundle, the skills,
   the machine's own NEAR AI key from the seed (`/etc/odile/key.env`), the units,
   the nightly backup program and its timer (ODL-215 follow-up), the
   per-slug Caddy site. The Hermes step first fetches
   `install.sh`, checks its sha256 against `HERMES_INSTALL_SHA256` and refuses
   before `bash` on a mismatch (§4b); only then does the commit pin apply.
6. **Lock the doors.** `passwd -l root`, `PasswordAuthentication no` in
   `/etc/ssh/sshd_config.d/99-odile.conf`, `odile` with no password and
   NOPASSWD sudo (D12, so `sudo apt install` inside the agent's terminal works).
7. **DNS and ACME.** It waits for `<slug>.odile.fyi` to resolve and retries
   ACME until a certificate is issued (15 minutes each), then prints the
   certificate's SHA-256 fingerprint.
8. **The machine's key file.** `/etc/odile/repo-key` (0600 root) is the
   machine's one key store: one JSON object, `current` is the password restic
   opens today, written atomically by `scripts/repo_key.py`. A fresh tenant gets
   the install-time random 32-character key here (`ensure_repo_key`), so its
   first nightly run is not suppressed; the user's first code-bearing moment
   re-keys it to `P`, derived on the machine from the recovery code (ADR-backup
   §5, §7.2). Nothing is downloaded and nothing is copied off the machine: the
   first-visit page shows the **code** once, with the `I have saved the code`
   checkbox, and the certificate fingerprint is reported over the signed
   heartbeat to the account page (`facts.tls`), never into a file. The installer
   prints the key-file line (`write /etc/odile/repo-key (the machine's key,
   0600)`, or `same`) and exits normally: there is no confirmation phrase, no
   exit 4 and no `--i-have-copied-it` flag — all three retired with the file in
   v3.13.

   **On a rebuild the user's code writes this file, not the installer.** A seed
   that carries the previous instance id (`backup.previous_instance`) is a
   rebuilt machine: `ensure_repo_key` writes nothing (a freshly minted key
   would not open the old repository), `/first-visit` asks for the recovery code
   **before** the sign-in, and the typed code derives `P`, proves it with
   `restic snapshots` and writes this machine's key file — then starts
   `odile-restore.service`. That unit stops
   the nightly timer and the agent, restores the seed's `backup_snapshot` (or
   `latest` when the seed names none) through `backup.py restore <id>
   --target / --include <home>`, writes the seed's `sign_in_hash` back over the
   restored `.env`, starts the agent, takes one fresh snapshot and starts the
   timer again. The page shows the restored snapshot's first 12 hex characters
   and its time before it offers the sign-in, and `/etc/odile` is never in the
   restore. A rebuilt machine's first visit is the `odile-restore.service`
   program; see `docs/runbooks/backup.md` §2.2 for the user's side.
9. **Smoke.** The sign-in gate (302/401/200), one chat turn that runs a shell
   command and writes a file, and one cron job that runs. The cron job is
   `odile-smoke`, every 5 minutes, no agent, delivering locally. A 401 in the
   chat row is an ordering between the boot's own gateway and
   `/etc/odile/key.env`, not an expired key — §10 has the one command that
   tells them apart.

**What a 200 from `/verify` means for a fresh tenant (ODL-1123).** `/verify` is
served once Caddy has a certificate, which can precede the installer's last
steps: on the 2026-12-31 bench tenant `fleet-rowan-45` `/verify` answered 200
at 04:27:31Z, the `/first-visit` POST at 04:27:57Z answered 500 `The backup was
not keyed. Try again.` 47 s before the installer wrote `/etc/odile/repo-key`
and ran `backup.py init`, and `tenant: provisioned` came at 04:28:48Z. The
gate that moved is the `/verify` page: on a fresh tenant it answers **503**
(and `/first-visit` GET/POST answer a retryable 503 still-finishing page with
a `Try again` link) until the installer writes `/etc/odile/provisioned.json`
last, after `ensure_repo_key` and `ensure_backup_repo`. The gate is opt-in via
`verify.py --provisioned-file`: the tenant's `odile-verify.service` unit (the
installer's `VERIFY_UNIT_TEMPLATE` and the image's
`deploy/image/odile-verify.service`) passes `/etc/odile/provisioned.json`, so
a fresh tenant is gated from before the marker exists; a host whose unit
carries no flag (the demo host's installed unit, and a fixture `--root`)
serves the page with no gate. A 200 from `/verify` on a tenant therefore means
the installer ended (`tenant: provisioned`), not merely that Caddy has a
certificate; the recycle wait and the account queue's readiness probe require
it, so `provision_state = ready` is recorded only after the installer ends.

### 3a. The boot check (ODL-396)

PIN-POLICY §5 puts one assertion at install time: the machine the installer is
about to write a secret to is the boot the user verified. The installer reads
the file Servury's `bb-seed` copies at switch-root — never `/dev/sev-guest`:

```json
{"version": 1, "release": "2026.11.1", "status": "ok",
 "hostkey": "ssh-ed25519 …", "fingerprint": "SHA256:…",
 "report_b64": "<base64 of the 1184-byte SEV-SNP report>",
 "cmdline": "… bb.release=2026.11.1 bb.ip4=… bb.key=… …"}
```

It runs **after** `--verify-signature` and **before** the seed exchange. On a
mismatch it exits **5** with `no seed was exchanged and no secret was written`;
the setup token stays unspent and `/etc/odile/seed.json` is not created. On a
tenant with no boot record, `--expect` is required: without it the installer
exits **2** (`no --expect and no boot record`) instead of installing
unasserted. `--boot-report` defaults to `/run/blackbox/attest.json` and must be
readable by root.

The checks, in order:

| Check | Failure |
|---|---|
| `status == "ok"` | exit 5 |
| `report_b64` decodes to 1184 bytes and the report version is 5 | exit 5 |
| the measurement at `0x90:0xC0` equals `--expect` (96 hex) | exit 5 |
| the command line is non-empty and carries exactly one `bb.key=` and one `bb.ip4=` | exit 5 |
| when the kit carries `boot_key_fingerprint`, the decoded `bb.key` has that SHA-256 fingerprint | exit 5 |
| `--release ID`, when given, equals the report's `release` | exit 5 |

`bb.key` is base64 of the OpenSSH public key (a kernel command line cannot
carry spaces); the fingerprint is `ssh-keygen -lf`'s `SHA256:…` over the key
blob. A normal key line's trailing comment (and an `authorized_keys` options
prefix) is not part of the blob and does not change the fingerprint. The
success line is printed before the seed exchange:

```
signature    OK (sha256 …)
boot         release 2026.11.1 · /run/blackbox/attest.json
             measurement <96 hex>
             boot key    SHA256:…
write        /etc/odile/boot-record.json (boot record, release 2026.11.1, 4 vCPU, installer …)
fetch        seed from https://odile.fyi/seed (instance …)
```

On success it writes `/etc/odile/boot-record.json` (0644 root) — the
installer's copy of PIN-POLICY §4.3:

```json
{
  "schema": "odile.boot-record.v1",
  "release": "2026.11.1",
  "measurement": "<96 hex>",
  "cmdline_sha256": "<sha256 of the cmdline with ' initrd=initrd' stripped>",
  "vcpus": 4,
  "checked_at": "2026-11-09T…Z",
  "expected": "<the 96 hex this run was checked against>",
  "installer_sha256": "<this file's sha256>",
  "source": "/run/blackbox/attest.json",
  "artifacts": null
}
```

`artifacts` is null because the pin entry carries the artifact hashes and
measurement parameters; this record is per machine. It is not a secret, and a
root shell can edit it (PIN-POLICY §8).

**A re-run after a release move.** Without `--expect`, the installer uses the
record: the same measurement prints `same boot record …` and writes nothing. A
different measurement exits **5** and says to re-run the verifier and pass the
new `--expect`; passing it replaces the record. The same is true when only the
recorded `cmdline_sha256` or `release` moved. In the simulation a missing
report is not an error: `--root` with no report prints
`skip boot check (simulation)` and continues, so the old harness still runs.

The long steps run under `tmux` when the session is a TTY, so a dropped SSH
session does not abort the install; `--no-tmux` runs inline, and a re-run
rejoins whatever is missing. Every step compares before writing, so a second run
prints `same` and restarts nothing (the smoke turn is not repeated unless
`--force-smoke` is passed; that turn costs money).

## 4. What it writes

| Path | Mode | Owner | Content |
|---|---|---|---|
| `/home/odile` | 0750 | odile | the agent's home; workspace and README |
| `/home/odile/AGENTS.md` | 0644 | odile | the standing tenant context; the gateway's `WorkingDirectory` is `$HOME`, the one place Hermes reads it |
| `/home/odile/.hermes` | 0700 | odile | Hermes home, config, `.env`, skills, scripts |
| `/home/odile/workspace` | 0755 | odile | the user's files; survives a restart |
| `/home/odile/.hermes/skills/<name>/SKILL.md` | 0644 | odile | every embedded skill, starting with `odile-first-run`; a skill that leaves the bundle is removed on the next run |
| `/home/odile/.hermes/.odile-managed-skills.json` | 0644 | odile | the skill names this installer wrote, so a retired skill is removed without touching one the user added |
| `/home/odile/.hermes/config.yaml` | 0644 | odile | eight managed blocks: model, agent, dashboard, webapp, onboarding, auxiliary, plugins, nous (`guest: false`: the free Nous identity is never set up); `model.provider` is `near-e2ee` (the in-process plugin below) and every auxiliary task pins the same provider; `dashboard.public_url` and `webapp.public_url` name the host Hermes's Host check accepts (t_d95b8c13); `auxiliary.vision.model` pins a vision model in NEAR AI's Private TEE tier, chosen because its answer is not eaten by a reasoning phase (ODL-341-F1); Hermes's own keys are preserved; `display.skin: odile` (§4a) |
| `/home/odile/.hermes/plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` | 0644 | odile | the embedded in-process `near-e2ee` Hermes model-provider plugin, each file sha256-pinned in the installer; an edit on the machine is refused before anything is written |
| `$HERMES_HOME/installs/<key>/environments/<gen>/venv` | root | root | the Hermes dependency venv `facts.json` selects; the pinned `nearai-inference-sdk==0.6.0` is installed there with the pinned `uv` (`plugin.yaml` declares `python_runtime: external`, so Hermes's plugin manager leaves it alone; a re-run reads `same`) |
| `/home/odile/.hermes/skins/odile.yaml` | 0644 | odile | the Odile skin: paper and ink, no accent hue, serif headings (§4a) |
| `<dist-webapp>/odile-brand.js` and the `<script>` tag in `index.html` | 0644 | odile | the four strings a skin cannot reach: title, wordmark, accessible name, About credit (§4a) |
| `/home/odile/.hermes/.env` | 0600 | odile | exactly three keys: the dashboard username, the scrypt hash, the cookie secret |
| `/etc/odile` | 0750 | root:odile-manifest | the directory below; the `odile-manifest` group is the manifest listener's traverse, and that listener is the only non-root reader |
| `/etc/odile/seed.json`, `seed.sig` | 0600 | root | the cached seed and its signature |
| `/etc/odile/boot-record.json` | 0644 | root | the boot the app layer was installed on: release, measurement, cmdline hash, vCPUs, the checked `expected` number, installer sha256 and source (§3a) |
| `/etc/odile/apt-pins.list` | 0644 | root | the only apt source the package step reads: `snapshot.debian.org/archive/debian/<stamp> trixie main` (§6.1) |
| `/etc/odile/key.env` | 0600 | root | the machine's own NEAR AI key, one line `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=<key>`; `odile-agent.service` carries `EnvironmentFile=` for it |
| `/etc/odile/repo-key` | 0600 | root | the machine's one key store: `{"version", "current", "pending", "written"}`, written atomically by `scripts/repo_key.py`; `current` is the install-time random key until the user's first code-bearing moment re-keys it to `P`, derived from the recovery code (ADR-backup §5) |
| `/etc/odile/{support-key.pub,backup-repo.txt}` | 0644 | root | the seed's public material |
| `/etc/odile/backup-ssh/{id_ed25519,known_hosts}` | 0600 | root | the seed's SFTP transport key (the read-write sub-account) and the box's pinned host-key lines, both from the seed; the machine generates no key of its own (ODL-924/933). The directory is 0700 |
| `/usr/local/lib/odile/backup.py` | 0755 | root | the reviewed tenant backup (ODL-215), pinned by SHA-256; reads `/etc/odile/backup-repo.txt` and the key through `/etc/odile/repo-key` at run time (the legacy recovery file only while a machine has not migrated) |
| `/etc/systemd/system/odile-backup-tenant.service` | 0644 | root | the nightly oneshot: one restic snapshot, retention, the status record, and the signed heartbeat |
| `/etc/systemd/system/odile-backup-tenant.timer` | 0644 | root | daily in the 02:00–06:00 UTC window at the slug's own minute (`OnCalendar=*-*-* <HH:MM>:00`, `HH:MM = 02:00 + int(sha256(slug)[:2], 16) % 240`), `RandomizedDelaySec=0`, `Persistent=true`; enabled and started by the tenant install |
| `/usr/local/bin/odile-install.sh` | 0755 | root | this program's exact bytes, placed right after the signature check and before the boot record, so `--manifest`, `scripts/manifest.py` and CLAIMS §4.6 hash a file that exists (ODL-332 follow-up) |
| `/etc/systemd/system/odile-agent.service` | 0644 | root | gateway + Webapp, `User=odile`, no sandbox (sudo) |
| `/etc/sudoers.d/odile` | 0440 | root | `odile ALL=(ALL) NOPASSWD:ALL`, checked with `visudo -c` |
| `/etc/ssh/sshd_config.d/99-odile.conf` | 0644 | root | key-only SSH, checked with `sshd -t` |
| `/etc/caddy/Caddyfile` | 0644 | root | one block between `# BEGIN odile-<slug>` and `# END odile-<slug>`; validate, timestamped backup, restart, rollback |

No operator SSH key, no root password, no disk passphrase and no sign-in
password are written anywhere except the hash in `.env`. The seed carries the
machine's own NEAR AI key, and the installer writes it to `/etc/odile/key.env`
(0600 root); `odile-agent.service` reads that file through `EnvironmentFile=`, so
the key is in the gateway's process environment at exec, and the profile `.env`
carries no inference key. Inference goes through the in-process `near-e2ee`
Hermes model-provider plugin: `model.provider: near-e2ee` and
`model.base_url: https://cloud-api.near.ai/v1` (the endpoint the plugin dials),
every auxiliary task pinned to `near-e2ee` with no `auxiliary.*.base_url`, and
no `custom_providers` row (the installer drops the retired `custom_providers`
block from a pre-E1 config on its re-run). The plugin reads the key from the
gateway's environment and accepts a reply only after its `provider_tee` receipt
verifies. There is no local proxy and no local monthly cap.

### The tenant bundle

`$HOME/AGENTS.md` and the first-run skills travel inside the signed installer,
pinned by SHA-256 (`--self-test` fails on a one-byte edit). `AGENTS.md` sends a
fresh agent to `odile-first-run` when memory has no `onboarded_at`; the skill
holds the five questions, the brief file and the schedule. The `onboarding`
block keeps Hermes's own first-run chat (scripted greeting and name card) from
opening before Odile's, and `profile_build: "off"` stops the first-message
profile-build offer.

`installer/embed_tenant.py` refreshes the embedded copies from
`templates/tenant-agents.md` and `skills/*/SKILL.md`; adding a skill means
adding its directory and re-running the embed. A skill that leaves the bundle
is removed on the next installer run, using the manifest the installer wrote;
a skill the user added is never in that manifest and is left alone. The examples
that run against a fresh scratch root are in `installer/sim_tenant.py` (§6).

## 4a. The Webapp skin (ODL-240)

The Webapp is Hermes's desktop UI; on a tenant it is a product surface, not an
admin panel. The installer applies Odile's skin and one same-origin brand
script, so nobody edits a file on the machine by hand.

| Source | Written to | Role |
|---|---|---|
| `templates/skin.yaml` | `/home/odile/.hermes/skins/odile.yaml` (0644) | a Hermes skin: paper and ink, no accent hue, serif headings, the developer status bar hidden |
| `templates/config.yaml` | `/home/odile/.hermes/config.yaml` | the `display.skin: odile` block, merged beside the eight managed blocks; every other display key is kept |
| `templates/webapp-brand.js` | `<dist-webapp>/odile-brand.js` plus a `<script>` tag in `index.html` | the strings a skin cannot reach: the page title, the empty-state wordmark and its accessible name, the rotating composer prompt, and the About credit line |
| `deploy/image/odile-webapp-brand.py` | `/usr/local/lib/odile/odile-webapp-brand.py` (0755) | the re-assert: the same splice and the same three tab links, from the same bytes, whenever the bundle changes |
| `deploy/image/webapp-brand.js` | `/usr/local/lib/odile/webapp-brand.js` (0644) | the bytes the re-assert copies into the bundle, byte-identical to the template |
| `deploy/image/odile-webapp-brand.path` + `.service` | `/etc/systemd/system/` | a path unit on the built shell starts the oneshot; the boot is not the trigger |
| `deploy/image/odile-webapp-brand.conf` | `/etc/systemd/system/odile-agent.service.d/10-odile-webapp-brand.conf` | the backstop: the same helper runs as an `ExecStartPre` on every gateway start |

**Why the script.** Hermes v0.23.0 hard-codes `<title>Hermes</title>`,
`HERMES AGENT` in the empty state, the rotating composer prompt ("Give Hermes
a task", from the bundle's own list) and the About hero into the bundle; a skin
themes the palette, not strings. The script is parse-blocking and same-origin
(no third-party request). It rewrites the composer prompt both at scan time and
on the attribute mutation the composer makes when it remounts, so the first
screen a stranger sees names Odile. It also writes the first-visit appearance key
(`hermes-desktop-theme-v2: odile`) only when the browser has no saved
appearance, so a first visit paints the Odile skin rather than the bundle
default; a later choice in Appearance wins and is never overwritten. Until the
gateway resolves the skin, an `!important` stylesheet holds paper and ink over
the bundle's blue accent and removes itself when the real theme is written. The
skin also settles the vendor's hard-coded emerald success icon to ink, so the
only saturated colour on the surface is the error red. The script guards the
vendor skin's `fontUrl` so no font host is contacted.

**After a rebuild.** `hermes update` and `hermes webapp --build-only` rebuild
`apps/desktop/dist-webapp` from the vendor package, which drops both the asset
and the tag: measured on `demo.odile.fyi` at 2026-11-14 01:26Z, the tab read
`Hermes` and the empty state `HERMES AGENT` while `display.skin: odile` still
held the palette. The image therefore ships the re-assert as part of the
machine, and the trigger is the bundle changing, not a boot
(`odile-webapp-brand.path` watches `index.html` and `odile-brand.js`; the
`ExecStartPre` drop-in covers the update flow that rebuilds and then restarts
the gateway). Both run `odile-webapp-brand.py`, which uses the installer's
bytes and tag format, is idempotent by content (`same` on a second run) and
keeps the owner of the shell it patches. The same run puts the tab back
(ODL-505): the vendor's three icon links return after a rebuild, so the helper
copies `favicon.ico` and `apple-touch-icon.png` from the installer's icon root
(`/usr/local/lib/odile/icons`) into the bundle as `odile-favicon.ico` and
`odile-apple-touch-icon.png` and repoints the links — the vendor's own
`apple-touch-icon.png` stays where it is. A machine whose icon root is missing
(installed before ODL-505) keeps the build's links and prints `wait`; the brand
splice still runs. The build also converges the image itself, so a fresh
machine never serves the vendor's name even once.

```sh
$ journalctl -u odile-webapp-brand.service -n 5
  write        Webapp brand (index.html linked, odile-brand.js vf46b92de7db1, icons odile-favicon.ico odile-apple-touch-icon.png)
  same         Webapp brand (odile-brand.js vf46b92de7db1, index.html linked, 2 icon files)
$ grep -c 'odile-brand.js' \
      /home/odile/.hermes/hermes-agent/apps/desktop/dist-webapp/index.html
1
$ grep -c 'href="./odile-' \
      /home/odile/.hermes/hermes-agent/apps/desktop/dist-webapp/index.html
3
```

A converged home prints `same` for all three installer steps; a bundle that is
missing is `wait` (the path unit fires when the build creates it), and a shell
without `<head>` or `</html>` is left alone until the build finishes it.

**What is not themed, and why** (ODL-240: list it, leave it):

- **`GET /login`** — the gateway's server-rendered sign-in page: vendor amber
  `#ffac02`, "Nous Research", "Hermes Agent dashboard", and the horse favicon.
  v0.23.0 exposes no template or config seam for it, and replacing it would
  fork the auth page rather than skin it. It is the one screen before the
  product that still looks like the vendor's admin panel, and the one surface
  that still shows the vendor's tab icon; every screen after sign-in is
  Odile's. (The demo host's own sign-in page is Odile's page and links the
  same three icon paths as `/verify`, served first-party; a tenant's `/login`
  is the gateway's, not ours — ODL-505.)
- **The About hero, the model/effort labels and the About brand mark** —
  vendor copy and a vendor mark, kept. The About hero's "Powered by Hermes" is
  the credit the tab used to carry: ODL-505 points the shell's three icon links
  at Odile's own files, so the About hero is where the vendor is now named.
- **The first-run usage-stats consent banner** — "Share usage stats? Counts
  only. Never your messages or files." with "Share with Nous". Vendor copy and
  a vendor consent choice, kept: it is how the open-source core asks before it
  sends anonymous counts. Its colours are the skin's.

**Verify on the machine** (as the user; the launcher path is the pinned
install):

```sh
$ sudo -u odile env HOME=/home/odile HERMES_HOME=/home/odile/.hermes \
      /home/odile/.hermes/hermes-agent/.hermes/bin/hermes skin list
  odile            user     Paper and ink — Odile's quiet Webapp skin
$ sudo -u odile env HOME=/home/odile HERMES_HOME=/home/odile/.hermes \
      /home/odile/.hermes/hermes-agent/.hermes/bin/hermes config get display.skin
odile
$ grep -n 'odile-brand.js' \
      /home/odile/.hermes/hermes-agent/apps/desktop/dist-webapp/index.html
    <script src="./odile-brand.js?v=…"></script>
$ grep -n 'rel="\(icon\|apple-touch-icon\|shortcut icon\)"' \
      /home/odile/.hermes/hermes-agent/apps/desktop/dist-webapp/index.html
    <link rel="icon" sizes="16x16 32x32 48x48" href="./odile-favicon.ico" />
    <link rel="apple-touch-icon" sizes="180x180" href="./odile-apple-touch-icon.png" />
    <link rel="shortcut icon" href="./odile-favicon.ico" />
$ ls -l /usr/local/lib/odile/icons/    # the tenant page server's own set
-rw-r--r-- 1 root root  11790 … favicon.ico
-rw-r--r-- 1 root root   2302 … icon-32.png
-rw-r--r-- 1 root root  69759 … icon-192.png
-rw-r--r-- 1 root root 410903 … icon-512.png
-rw-r--r-- 1 root root  47543 … apple-touch-icon.png
$ curl -sI https://<slug>.odile.fyi/favicon.ico | head -4
HTTP/2 200
content-type: image/x-icon
cache-control: public, max-age=31536000, immutable
```

Open the Webapp: the tab reads `Odile`, the empty state reads `Odile`, and
Settings → About shows `Hermes`, `Version <x.y.z>` and `Powered by Hermes`.
`--manifest` carries the skin and brand hashes so an audit can tie the running
files to the signed installer.

**Known limits.** The skin engine clips `customCSS` to 32 KiB, so the embedded
Cormorant face used on the landing page cannot travel inside the skin. The
heading stack is the system serif — `"Iowan Old Style", "Palatino Linotype",
Palatino, Georgia, "DejaVu Serif", serif` — the closest available face, and no
font host is contacted. Dark mode is not in alpha.0: the desktop converter
synthesises `darkColors` from the skin's `colors`, so the resolved theme is
paper in both modes and the app stays light.

## 4b. The Hermes install script (ODL-399)

The pinned commit is not the first thing that runs. `install.sh` is fetched from
`https://hermes-agent.nousresearch.com/install.sh` and executed with `bash` as
the tenant **before** the commit pin applies, so a changed script could do
anything on the machine and then check out the reviewed tree. It is the one
third-party program the installer executes.

`HERMES_INSTALL_SHA256` covers it. `ensure_install` fetches the bytes, hashes
them, and refuses before the script is written or `bash` starts when the hash
differs:

```
error: the fetched Hermes install script does not match its pinned hash
       fetched  <sha256> (<bytes> bytes)
       pinned   ac3ed76f7c61759dd2b7f3a1f50b1d1886e1b7337278738ee83f9c42a6d739c4
       https://hermes-agent.nousresearch.com/install.sh changed, or the response was rewritten in transit.
       refusing to execute it; nothing was installed
```

A matching fetch prints the hash it checked (`install.sh 78579 bytes, sha256
ac3ed76f… matches the pin`) and then runs the script with `--branch odile/v1.0.6
--commit 397119fc`. The commit is on Odile's published fork, not the vendor
repository: `github.com/Odile-AI/hermes-agent` has no object `397119fc44` in
`NousResearch/hermes-agent` (that repository answers 422 for it) and
`install.sh` refuses a pin that is not an ancestor of the branch it cloned, so
`HERMES_REPO_URL`, `HERMES_BRANCH` and `HERMES_COMMIT` are one pin, passed to
the child as `HERMES_REPO_URL` (`as_user` builds its env from scratch) and
asserted together by `--self-test`. The pin is recorded by the installer itself: `--manifest` prints
`hermes_install_sha256`, and `scripts/manifest.py build` records the same value
at `hermes.install_script_sha256` by asking the installer on the machine for
its `--manifest`. There is no second constant to drift; a manifest built from
a root whose installer pins a different script differs at that line and fails
`manifest.py diff` (and the signed manifest's signature).

**A bump is a deliberate edit**, not a floating dependency:

```sh
$ curl -fsS -o /tmp/install.sh https://hermes-agent.nousresearch.com/install.sh
$ sha256sum /tmp/install.sh
ac3ed76f7c61759dd2b7f3a1f50b1d1886e1b7337278738ee83f9c42a6d739c4  /tmp/install.sh
$ wc -c /tmp/install.sh
78579 /tmp/install.sh
# edit HERMES_INSTALL_SHA256 (and its "Measured …" comment) in
# installer/odile_install.py, then re-sign in the SAME commit (§7): the
# release key is CI-held, so the release workflow runs this step
$ make release-sign FILE=installer/odile_install.py KEY=<file-key>   # or SIGNER=<ci-signer>
# the self-test checks the shipped signature, so it follows the re-sign:
$ ./installer/odile_install.py --self-test
ok   this installer's shipped signature verifies
ok   the Hermes install-script pin is 64 lowercase hex
ok   a mismatched install script is refused before bash runs
ok   a matching install script reaches bash and installs
self-test: PASS
$ ./installer/odile_install.py --verify-signature --pubkey installer/odile-signing-key.pub
signature: OK (sha256 …)
```

The new installer bytes, the new signature and the rebuilt release manifest
are committed together. `--self-test` includes the shipped-signature check, so
a bump that is not re-signed fails before anything reaches a release.

**The 2026-11-13 bump (ODL-497).** The vendor replaced the script and every
fresh install started refusing it. The new file is 67,104 bytes, `50348fcc…`;
against the 2026-11-09 file (66,864 bytes, `abf33860…`) the whole diff is one
hunk — the pinned uv archive is extracted with `tar -o -xzf`
(`--no-same-owner`) instead of `tar -xzf`, plus a three-line comment saying why
(1 line removed, 4 added; nothing else in the file changes). Release tarballs
record the builder's uid (1001); as root, plain `tar` restores it and hands the
`uv` that root runs to that local account, and `-o` stops that. No new command,
URL, `eval` or privilege — the flag narrows what the extractor does as root.
The constant and its `Measured …` comment moved together and the installer was
re-signed in the same commit: `afdd50b6…` at that head, which also carries
ODL-462's `/verify` page; the cut was `2026.11.13-2` (§12.6). ODL-496 then
re-embedded the tenant bundle on the merged head and re-cut `2026.11.13-3`
(installer `04ca5137…`, 603,247 bytes; §12.6) — the pin itself is unchanged.
The ODL-215 follow-up's backup placement moves the installer and cuts
`2026.11.13-4` (installer `8ab356cf…`, 654,180 bytes; §12.6), which `main` then
re-signed in place as `b8f803c6…` when `75a21aa` removed the live addresses.
ODL-504 carried the website icon onto `/verify` and the first-visit page,
re-embedded both pages on that merged pair and re-cut `2026.11.13-6` (installer
`ef559548…`, 654,258 bytes; §12.6); `-5` belongs to ODL-514, which took and
deployed it. ODL-514 then merged that head and cut `2026.11.13-7` (installer
`6881403b…`, 664,147 bytes; §12.6).

**The 2026-11-14 bump (ODL-497's follow-up).** The vendor replaced the script
a second time and every fresh install started refusing it at the pin. The new
file is 68,015 bytes, `c73dad4d…`; against the 2026-11-13 file (67,104 bytes,
`50348fcc…`) the whole diff is three hunks of git-location hygiene. A new
`drop_git_location_env` unsets an inherited `GIT_DIR`, `GIT_WORK_TREE`,
`GIT_COMMON_DIR`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`,
`GIT_ALTERNATE_OBJECT_DIRECTORIES` and `GIT_NAMESPACE` before
`stage_repository` and `stage_complete` read the checkout, so a dotfiles alias
or a git hook cannot retarget the rerun's stash/reset at the user's other
repository. The broken-`.git` probe in `stage_repository` now also treats a
`.git` symlink as present and runs `git -C "$INSTALL_DIR"` with
`GIT_CEILING_DIRECTORIES` set to the parent of `INSTALL_DIR`, so a `.git` git
cannot read cannot walk up into a git-managed `$HOME` (#146032). No new
command, URL, `eval` or privilege — the change narrows what git acts on, the
same shape as ODL-497's `tar -o`. The constant and its `Measured …` comment
moved together and the installer was re-signed in the same commit: `fd405391…`
(616,445 bytes). The re-cut from a fresh root whose own run fetched this
script and matched the pin is `2026.11.14-3` (§12.6).

t_9c2d31f1 then dropped the retired demo-reset note from `web/verify.html`
(the demo moved to the tenant at ODL-503 and `docs/CLAIMS.md` v3.8b says there
is no nightly reset), re-embedded the page on that merged installer and cut
`2026.11.14-4` (installer `fc723909…`, 616,368 bytes; §12.6). t_781fc5cb's
v3.9f demo-lede re-embed then cut `2026.11.14-6` (installer `49f90a3c…`,
616,403 bytes; §12.6), which `./deploy.sh` published. ODL-521 then cut `-7`
on its branch (installer `ae2c839d…`, 617,862 bytes; §12.6) and merged it.
ODL-505 then re-embedded both pages again on the one-root tree and re-cut
`2026.11.14-8` at the merged head (§12.6). ODL-474's v3.10 landing, ported
onto that tree and merged with this head, re-embeds every surface and cuts
`2026.11.15-2`, then re-cuts `2026.11.15-4` at the head that merges ODL-522's
`-3` (§12.6). t_afb081be then re-embeds the support program and cuts
`2026.11.15-6` (§12.6). On `main`'s `2026.11.22-2` (ODL-469's brief-email cut),
t_ab95ec2a re-embeds the first-person help skill and cuts `2026.11.22-3`
(§12.6). t_509f85e4 then re-embeds §5's first-person fix at the merged head
and cuts `2026.11.22-4` (§12.6).

The order is proved on a machine with no network: `--self-test` points
`ensure_install` at a local `file://` script and asserts that a mismatched one
is refused with no marker left by `bash`, while a matching one reaches `bash`
and installs. The transcript below was re-measured on 2026-11-14 against the
68,015-byte script the installer now pins; one byte appended:

```sh
$ cp /var/tmp/odile-t_19642a84-vendor-install.sh /var/tmp/odile-t_19642a84-tamper/install.sh
$ printf 'x' >> /var/tmp/odile-t_19642a84-tamper/install.sh
$ sha256sum /var/tmp/odile-t_19642a84-tamper/install.sh
7d615f0b3580bc935ef4e6d459f379ec4359cbc8d2edfe15539516299d8ffcce  /var/tmp/odile-t_19642a84-tamper/install.sh
$ /usr/bin/python3 - <<'PY'
import dataclasses, importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("odile_install", "installer/odile_install.py")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module          # dataclasses resolve the module by name
spec.loader.exec_module(module)
layout = module.Layout.scratch(root=Path("/var/tmp/odile-19642a84-tamper"), user="odile",
                               webapp_port=9190, meter_port=9191, public_url="http://t.test")
layout.home.mkdir(parents=True, exist_ok=True)
module.ensure_install(dataclasses.replace(
    layout, installer_url=Path("/var/tmp/odile-t_19642a84-tamper/install.sh").as_uri()), False)
PY
install      Hermes as odile into /var/tmp/odile-19642a84-tamper/home/odile/.hermes (pinned e89b13c77b, browser/cua skipped)
error: the fetched Hermes install script does not match its pinned hash
       fetched  7d615f0b3580bc935ef4e6d459f379ec4359cbc8d2edfe15539516299d8ffcce (68016 bytes)
       pinned   c73dad4dcf7c9ecadb98578e28cc763d23d7be3fa1b513545319038795493214
       file:///var/tmp/odile-t_19642a84-tamper/install.sh changed, or the response was rewritten in transit.
       refusing to execute it; nothing was installed
$ echo $?
1
```

`/var/tmp/odile-19642a84-tamper` holds only the empty `home/odile` the snippet
made: no temp script, no launcher, and no `bash` process. The user named in the
layout need not exist — the refusal is that early. The shape is ODL-399's
2026-11-09 one; only the fetched hash, byte count and pin move.

### 4c. The clock (ODL-1084 follow-up, card `t_151ba55a`)

The near-e2ee provider verifies NVIDIA's NRAS overall-attestation JWT with
`nearai-inference-sdk==0.6.0`; that call uses PyJWT's default leeway of **0**,
so a freshly issued token fails `nbf > now` (and `iat > now`) as
`gpu.jwt_verification_failed: not_yet_valid` whenever the tenant clock is
behind the server. ODL-1084 measured the live demo tenant 3.86 s behind HQ,
which surfaced as `APIConnectionError` retries and a failed public check; the
installer's own smoke turn would hit the same failure.

Two things carry the clock. **The tenant image runs `systemd-timesyncd`**:
`deploy/image/timesyncd.conf` names `time.cloudflare.com`,
`0.debian.pool.ntp.org` and `1.debian.pool.ntp.org`, the package comes from
the pinned Debian 13 snapshot, and `sealed-image.sh` enables the unit — so
`timedatectl` on a booted tenant reports `NTP service: active` and
`System clock synchronized: yes` (`image.md` §1). **The signed installer
checks the clock before the smoke turn** (`ensure_clock`, step 3a in the
program's docstring):

- reference: SNTP v3 to `time.cloudflare.com`, then `pool.ntp.org` (UDP 123);
  when neither answers, the `Date` header of the seed origin's `/health`
  (`https://odile.fyi/health` on a tenant, the scratch seed service in the
  simulation). `--clock-reference URL` names an HTTP reference explicitly.
- tolerance: **−0.25 s … +3.0 s** of the reference (`local - reference`).
  Outside it the installer fails closed before the smoke turn, naming the
  clock, both timestamps, the offset and the window, and exits 1.
- a root install does not merely refuse: when the clock is behind, less than
  0.25 s ahead, or more than 3.0 s ahead, it **steps the clock to 0.5 s
  ahead** of the reference (`time.clock_settime(CLOCK_REALTIME, …)`, root).
  An HTTP `Date` header is truncated to the second, so that step first clears
  the whole reference second and lands 0.5–1.5 s ahead; an SNTP reference
  lands 0.5 s ahead. A second run reads `ok           clock …` and changes
  nothing.
- an unprivileged run (the scratch simulation) cannot step the clock: inside
  the tolerance it prints `ok           clock … (not stepped: [Errno 1] …)`;
  outside it it refuses with the clock named.

The check runs after the seed exchange (so the reference host is known) and
before `ensure_packages`, the service restarts and the smoke turn, so no paid
turn runs against a clock that fails the JWT check.

## 5. Re-runs

```sh
$ ./odile_install.py --recovery-kit recovery-kit.json
same         /usr/local/bin/odile-install.sh
boot         release 2026.11.1 · /run/blackbox/attest.json
             measurement 519c7c9a…9ee8
             boot key    SHA256:zaZC…kC0
same         boot record /etc/odile/boot-record.json (release 2026.11.1)
same         seed cache /etc/odile/seed.json (signed, instance …)
same         /etc/odile/key.env
…
same         /home/odile/.hermes/config.yaml (6 managed blocks, sha256 …)
same         /home/odile/.hermes/skins/odile.yaml (skin odile)
same         /home/odile/.hermes/config.yaml (display.skin odile)
same         Webapp brand (odile-brand.js v…, index.html linked, 2 icon files)
same         /home/odile/.hermes/.env (mode 0600, 3 allowlisted keys, allowlist ok)
…
tenant: same
```

A re-run without `--expect` reads `/etc/odile/boot-record.json`; a moved
measurement stops with exit 5 instead of reusing the old number. After a
release move, run the verifier again and pass its new number (§3a).

`--dry-run` is safe on a machine with nothing on it (it needs no user, no key
and no network) and is the first command to run when something looks wrong.
`--force-smoke` re-runs the paid chat turn; without it a converged machine does
not spend money.

## 6. The machine-free proof

Three commands, no tenant machine:

```sh
/usr/bin/python3 installer/odile_install.py --self-test
/usr/bin/python3 installer/odile_install.py --dry-run --recovery-kit <kit>
/usr/bin/python3 installer/sim_tenant.py              # first time
/usr/bin/python3 installer/sim_tenant.py --reset --apply   # start over (prints what it deletes first)
```

The harness is a fresh-run proof: it issues one setup token, and at the end it
stops the scratch services and reports. A second pass therefore starts with
`--reset --apply`; a plain re-run against a converged scratch root reuses the
installer's cached seed (so the freshly issued token is never consumed) and its
replay assertion is not meaningful.

The simulation creates an unprivileged user (`odiletest`) and a scratch root
under `/var/tmp/odile-sim`, runs a scratch seed service with a real NEAR key
read at run time from `/root/.hermes/.env`, and runs the installer **as that
user** with `--root` twice. It then asserts, independently of the installer's
own smoke output:

- run 1 installs (`tenant: provisioned`), run 2 prints `tenant: same` and no
  line beginning `create|write|build|install|start|restart|rewrite|chmod|enable`;
- `<root>/usr/local/bin/odile-install.sh` is byte-identical to the running
  `installer/odile_install.py`, mode 0755, and run 2 reads `same` for it — the
  path `--manifest` and CLAIMS §4.6 hash (ODL-332 follow-up);
- run 1 fetched `install.sh` over HTTPS, and its log names the size and hash it
  checked before `bash` (`install.sh 68015 bytes, sha256 c73dad4d… matches the
  pin`, §4b);
- the sign-in gate is 302/401/200, probed over HTTP by the harness through
  the installer's `login_table` (`deploy/demo_site.gate_ok`'s shape); the
  review's own curl probe on the scratch port is the independent cross-check;
- the chat turn's shell command and file write happened, and the cron job ran;
- the per-user key is at `/etc/odile/key.env` (0600), the gateway's process
  environment holds it, and the profile `.env` carries no inference key;
- the setup token is refused with `410 used` on replay, and a backdated token
  with `410 expired`;
- the machine's key file is `/etc/odile/repo-key` (0600): `current` holds the
  install key, `pending` is `null`, the JSON carries no `Backup password:` and
  no `Tenant:` line, and a second `ensure_repo_key` is `same`;
- a rebuild's seed (`previous_instance` and no key file) mints nothing, and once
  the code has written the file a later installer run keeps it.

The boot check is on the same code path: a scratch run with no report prints
`skip boot check (simulation)` and continues (so the harness above still runs);
a run with `--boot-report <fixture> --expect <96-hex>` asserts the report and
writes `/etc/odile/boot-record.json`, and a second run reads `same boot record`.
A mismatching `--expect` exits 5 before the seed cache or exchange.

Measured 2026-11-23 on HQ (this box) from the `2026.11.23-1` cut (t_fe2aee5c),
`simulation: PASS`:

```
$ /usr/bin/python3 installer/sim_tenant.py --reset --apply
reset        root /var/tmp/odile-sim and user odiletest
create       user odiletest (home /var/tmp/odile-sim/home/odiletest, no sudo)
seed         /root/.odile/installer-sim/seed.db · tenant odl-sim-203 · instance srv-odl-sim-203
listening    seed 127.0.0.1:8082
run          1: exit 0 in 4m 25s; log /var/tmp/odile-sim/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
== sign-in gate (independent of the installer's own smoke)
ok   GET / without a session -> 302 to /login: 302
ok   GET /api/sessions without a session -> 401: 401
ok   POST /auth/password-login, wrong password -> 401: 401
ok   POST /auth/password-login, the Odile password -> 200: 200
ok   the sign-in sets four session cookies (__Host- over HTTPS, bare over HTTP): 4 cookie(s), 0 __Host-
ok   GET / with the session cookie -> 200 Webapp shell: 200 shell=True
ok   GET /api/sessions with the session cookie -> 200: 200
ok   the gate is 302/401/200 (deploy/demo-host/check_demo_host.sh shape): 302/401/200
ok   the gate has the 302/401/200 shape: 302/401/200 shell=True
ok   the config declares the public host the Webapp reads: webapp http://odile-sim.test:9140 · dashboard yes
== the guest export program (ODL-218 follow-up)
export       /var/tmp/odile-sim/usr/local/bin/odile-export mode 0o755 sha256 864604ae…
ok   the installer places /usr/local/bin/odile-export
ok   the placed odile-export is 0755: 0o755
ok   the placed odile-export is byte-identical to `odilectl export <slug> --script`: 3897 vs 3897 bytes
ok   one shell command + one file write: …/workspace/smoke.txt = ['odile-smoke-ok', 'odiletest']
ok   one cron job ran: …/workspace/cron-proof.log = 2026-11-23T00:38:24Z odile-cron-ok
ok   the per-user key is at /etc/odile/key.env, 0600: /var/tmp/odile-sim/etc/odile/key.env mode 0o600
ok   the gateway's process environment holds the key (the unit's EnvironmentFile): /proc/360607/environ
ok   the profile .env carries no inference key
ok   the recovery file carries the backup password
ok   the recovery file carries the fingerprint placeholder
ok   the recovery file is browser-only (no scp, shred or root@)
ok   the recovery file names the agent as the way to see it again
== seed exchange refusals
ok   a replayed token is refused: 410 {'error': 'token already used', 'reason': 'used'}
ok   an expired token is refused: 410 {'error': 'token expired', 'reason': 'expired'}
run          2: exit 0 in 0m 2s; log /var/tmp/odile-sim/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)
simulation: PASS (29 passed, 0 failed)
```

ODL-471 re-cut the recovery-file copy, so the four recovery lines in that
record read `ok the recovery file carries the backup password`,
`ok the recovery file carries the fingerprint placeholder`,
`ok the recovery file is browser-only (no scp, shred or root@)` and
`ok the recovery file names the agent as the way to see it again`. **v3.13
replaces those four rows with two:** `sim_tenant.py` now asserts `ok the
machine's key is at /etc/odile/repo-key, 0600` (`current` holds the install
key, `pending` is `null`) and `ok no recovery file is written anywhere on the
machine` (`/etc/odile/recovery.txt` absent), so the count moves with them and
the block above is the 2026-11-23 record, not this head's output. The run above
is 29 checks: the meter is out of the installer (t_e237e261), the guest export
program has its own leg (ODL-218 follow-up), and the gate row names the file
that asserts the table, `deploy/demo-host/check_demo_host.sh`, not the
`deploy_demo_site.py` the printed label used to name (t_fe2aee5c). The
2026-11-08 transcript this block replaces showed the meter rows and 21 checks.
`--self-test` proves the shipped copy on a machine with no services, and the
full simulation is re-run by ODL-332 on a tenant.

Run 1's 4m25s here was a warm Hermes runtime; a colder run took 14m47s when
the runtime had to be downloaded. The installer's own steps are the demo host's
plus the tenant legs; neither the simulation nor its timing is a claim about a
tenant VM's wall time (ODL-332).

### The installer's own copy (ODL-332 follow-up)

Measured 2026-11-11 on HQ, the same harness, against installer sha256
`ad04d570…`:

```
$ mkdir -p /root/.odile/installer-sim /var/tmp/odile-472-sim-merged-ledger
$ unshare -m bash -c 'mount --bind /var/tmp/odile-472-sim-merged-ledger /root/.odile/installer-sim && exec /usr/bin/python3 installer/sim_tenant.py --root /var/tmp/odile-472-sim-merged --user odile472m --port 9340 --meter-port 9341 --seed-port 9342 --reset --apply'
…
run          1: exit 0 in 3m 19s; log /var/tmp/odile-472-sim-merged/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
…
run          2: exit 0 in 0m 1s; log /var/tmp/odile-472-sim-merged/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)
simulation: PASS (22 passed, 0 failed)
```

The private mount is the harness note `update.md` §5 carries: the seed
ledger path is hardcoded and a concurrent card's `--reset` deletes it mid-run.

Run 1's log places the copy before the boot step; run 2 reads `same` for it:

```
$ sed -n '4,6p' /var/tmp/odile-472-sim-merged/evidence/run1.log
signature    OK (sha256 ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b)
write        /var/tmp/odile-472-sim-merged/usr/local/bin/odile-install.sh (this program, sha256 ad04d570217f…)
skip         boot check (simulation)
$ sed -n '5p' /var/tmp/odile-472-sim-merged/evidence/run2.log
same         /var/tmp/odile-472-sim-merged/usr/local/bin/odile-install.sh
```

A pass with a boot report writes the record after the copy, and the record
carries that same hash — measured with the previous installer this section
replaced (`04b3993b…`):

```
$ … --boot-report /var/tmp/odile-sim/attest-fixture.json --expect 519c7c9a…9ee8
same         /var/tmp/odile-sim/usr/local/bin/odile-install.sh
boot         release 2026.11.1 · /var/tmp/odile-sim/attest-fixture.json
write        /var/tmp/odile-sim/etc/odile/boot-record.json (boot record, release 2026.11.1, 6 vCPU, installer 04b3993b211d…)
```

A second pass over the same record prints `same boot record … (release
2026.11.1)`, so the boot half is idempotent too.

The two values CLAIMS §4.6 compares, and the manifest's own row, agree:

```
$ sha256sum /var/tmp/odile-472-sim-merged/usr/local/bin/odile-install.sh installer/odile_install.py
ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b  /var/tmp/odile-472-sim-merged/usr/local/bin/odile-install.sh
ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b  installer/odile_install.py
$ /usr/bin/python3 scripts/manifest.py build --root /var/tmp/odile-472-sim-merged --user odile472m \
    --generated-at 2026-11-11T16:45:00Z --out /tmp/sim-manifest.json
manifest     /tmp/sim-manifest.json (sha256 568a0a40d79350ffc2eec898509b8baafd397c41107df1b486396479e2ef63cd, 48 skills, 9 packages, audit null)
$ /usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["installer_sha256"])' /tmp/sim-manifest.json
ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b
```

The scratch root is a simulation, so the copy there is owned by `odile472m`;
`Layout.tenant` maps the same absolute path and uid/gid 0, which is what a
tenant install writes. The manifest's own sha256 moves with its `generated_at`;
its `installer_sha256` row does not. `audit_sha256` stays null: ODL-208's
`scripts/audit.py` does not exist yet (a separate card), so this change does
not invent an audit row.

### The first run is Odile's, not Hermes's

The installer writes the standing context and the embedded skills before the
gateway starts, and the config carries `onboarding.run: false` and
`onboarding.profile_build: "off"`. Measured on a fresh scratch root
(`/var/tmp/odile-sim-387`, 2026-11-08), run 1 printed:

```
write        …/home/odiletest387/AGENTS.md (templates/tenant-agents.md, sha256 78710f841071…)
create       …/home/odiletest387/.hermes/skills/odile-first-run (mode 0o700)
write        …/home/odiletest387/.hermes/skills/odile-first-run/SKILL.md (skills/odile-first-run/SKILL.md, sha256 0ca5d154b315…)
write        …/home/odiletest387/.hermes/.odile-managed-skills.json (the embedded skill names)
```

and run 2 printed `same` for each, then `tenant: same`. A bundle reduced by
one skill removed that skill on the next run (`remove … (no longer in the
bundle)`); the restored bundle put it back. A skill the user added is not in
the manifest and is left alone. The one-byte pin proof is in §7.

The Webapp's first load showed `Sessions / No sessions yet` and opened no
onboarding chat; `state.db` held no `onboarding_run` key in any session. The
first message (`Hi`) loaded `odile-first-run` and answered with the greeting
and question 1, not a Hermes introduction:

> I'm Odile, the agent on this machine. Your own computer, with me inside it. No
> one at Odile can log in unless you grant it. I run as `odile` with sudo, so I
> can read every file on the machine. Built on Hermes. Five short questions,
> then I'll get to work. What should I call you?

To reproduce the browser leg, map the simulation's public host to loopback
(`127.0.0.1 odile-sim.test` in `/etc/hosts`) and open
`http://odile-sim.test:9150/`, signing in with the simulation password. The
same check without a browser is a `Host: odile-sim.test:9150` header plus the
session cookie from `/auth/password-login`; then read the state:

```
$ cd /var/tmp/odile-sim-387/home/odiletest387/.hermes
$ /usr/bin/python3 - <<'EOF'
import sqlite3
rows = list(sqlite3.connect("state.db").execute("select id, model_config from sessions"))
print(len(rows), sum(1 for _, cfg in rows if "onboarding_run" in (cfg or "")))
EOF
```


### 6.1 The OS package pins

`ensure_packages` installs every package as `name=version` from one dated
Debian snapshot; there is no bare `apt-get install` left in the installer.

| What | Value |
|---|---|
| suite | Debian 13 `trixie` (13.7, published 2026-09-12) |
| snapshot | `20261108T144109Z` — <https://snapshot.debian.org/archive/debian/20261108T144109Z> |
| required | `caddy=2.6.2-12+deb13u1` `curl=8.14.1-2+deb13u5` `git=1:2.47.3-0+deb13u1` `nodejs=20.19.2+dfsg-1+deb13u2` `npm=9.2.0~ds1-3` `openssl=3.5.7-1~deb13u2` `python3=3.13.5-1` `restic=0.18.0-1+b4` `tmux=3.5a-3` |
| browser libraries | `libasound2t64=1.2.14-1+deb13u1` `libatk-bridge2.0-0t64=2.56.2-1+deb13u2` `libatk1.0-0t64=2.56.2-1+deb13u2` `libatspi2.0-0t64=2.56.2-1+deb13u2` `libcairo2=1.18.4-1+b1` `libcups2t64=2.4.10-3+deb13u2` `libdbus-1-3=1.16.2-2` `libgbm1=25.0.7-2+deb13u1` `libglib2.0-0t64=2.84.4-3~deb13u5` `libnspr4=2:4.36-1` `libnss3=2:3.110-1+deb13u4` `libpango-1.0-0=1.56.3-1` `libx11-6=2:1.8.12-1` `libxcb1=1.17.0-2+b1` `libxcomposite1=1:0.4.6-1` `libxdamage1=1:1.1.6-1+b2` `libxext6=2:1.3.4-1+b3` `libxfixes3=1:6.0.0-2+b4` `libxkbcommon0=1.7.0-2` `libxrandr2=2:1.5.4-1+b3` `fonts-dejavu-core=2.37-8` |

The OS ships no browser (Savio, 2026-12-10). `OS_OPTIONAL_PINS` is `{}`, so
`apt_package_specs(optional=True)` equals the required set above and a first
boot installs no Debian `chromium`; the optional mechanism and
`ensure_packages`' best-effort skip path stay for a future pin. Hermes's own PM
Chromium is the only browser a tenant gets: it is downloaded lazily on the first
`browser_exec` (`security.allow_lazy_installs` stays true and the installer sets
no `browser.executable_path`), and the store it lands in is named for the PM
lock's revision — `chromium-1254` at the v1.0.6 pin (`1254+158.0.8127.88`); the
card that asked for this change measured `chromium-1248`, which was the lock
before the Hermes pin moved to v1.0.0 on 11 December.

**The libraries are the OS's half of that bargain, and measurement is what put
them there.** The retired `chromium` package was not unused: it was the only
thing installing what the PM build links against. On a bare Debian 13 root at
the pinned snapshot, `ldd` on the pinned `chrome` binary reports 20 `not found`
libraries, and 0 once that package is installed (both measured, §6.1 below). So
`BROWSER_LIBRARY_PINS` — the same 20 trixie names Hermes's own Dockerfile
declares ("the shared libraries the pinned Chromium links against … the libs
must be declared here") plus `fonts-dejavu-core`, which the retired package also
brought — is merged into `OS_PACKAGE_PINS` as required. Thirty packages, no
browser binary. A machine installed before this change keeps the Debian package
it already has until it is rebuilt or upgraded; purging it is a separate
cleanup.

The step writes `/etc/odile/apt-pins.list` and runs apt with
`-o Dir::Etc::sourcelist=<that file> -o Dir::Etc::sourceparts=- -o
Dir::State::lists=/var/cache/odile-apt/lists`. The tenant's own
`/etc/apt/sources.list` is never edited, and the whole transaction — every
dependency too — resolves inside the snapshot. A package already at its pin
reads `same`; a package at another version is converged with
`--allow-downgrades`, because a tenant's manifest must record the pins, not the
image's drift.

The installer's own record of the table. The snapshot and suite are unchanged
since the reviewed ODL-214 head; the required pin table is not: it grew from
the original nine to thirty at the head below, when the browser libraries
(`BROWSER_LIBRARY_PINS`, above) became required and the optional browser left
(t_2c7dbd1a). `installer_sha256` is computed from
`INSTALLER_PATH` (`__file__`), so `--manifest` always agrees with `sha256sum`
on the installer you ran — and it moves on every re-sign, so the excerpt below
is measured at this tree's head, which merges `main`'s `-9` cut (the ODL-947
follow-up on the seeded first boot, installer 1,630,197 bytes; the installer's
diff against `-8` is `ensure_env`/`first_visit_owner_visited` — the seeded first
boot writes the seed's verifier before the state says `signin_set_at` — and
`tools/recut_release.py` re-signed the pair), carries this card's
access-report re-cut as `2026.11.25-1` (installer 1,633,588 bytes;
`installer/embed_verify.py` re-pinned `installer/access_report.sh` at
`7c5629c2…` for the boot's own measurement rule, §7, and
`tools/recut_release.py` re-signed the pair) and this card's `/verify`-pace and
done-page cut as `2026.11.25-2` over `2026.11.25-1` (installer 1,640,715 bytes;
`installer/embed_verify.py` re-pinned `verify/verify.py` at `a1ac889e…` and
`installer/embed_first_visit.py` re-pinned `installer/first_visit.py` at
`5dd8c97a…` and `web/first-visit.html` at `d69f6abb…` over the merged head, and
`tools/recut_release.py` re-signed the pair), and carries ODL-950's
upgrade-consent re-cut as `2026.11.25-4` over `2026.11.25-2` (installer
1,640,996 bytes; `installer/embed_first_visit.py` re-pinned
`scripts/heartbeat.py` at `51981cec…` for the `facts.upgrade` consent fact,
§7, and `tools/recut_release.py` re-signed the pair), and ODL-933's BX11
backup re-cut as `2026.11.26-1` over `2026.11.25-4` (installer 1,661,100
bytes; `installer/embed_backup.py` re-pinned `scripts/backup.py` at
`6d15f06d…` for the `sftp:` transport, the slug timer and the cap, and
`tools/recut_release.py` re-signed the pair), and t_2c7dbd1a's cut as
`2026.12.13-1`, re-cut on the merged tree and re-cut in place when the
installer's own step-5 summary still named a best-effort Chromium, over the
`2026.12.09-1` line that `main` re-cut as `b3a70f9b…` (installer 1,876,890
bytes; `OS_OPTIONAL_PINS` is `{}`, so no Debian browser is installed, and the
PM Chromium's 21 library pins are required instead, above), and ODL-1051's
first-visit convention pass, the fifth cut of `2026.12.13-1` on the tree that
merges `main` `81b85710…` (installer 1,881,267 bytes;
`installer/embed_first_visit.py` and `installer/embed_verify.py` re-pinned
`installer/first_visit.py`, `web/first-visit.html`, `templates/verify.html` and
`verify/verify.py`, and `tools/recut_release.py` re-derived and re-signed the
chain after `main`'s fourth cut of the same id moved the document and the pin
and no installer byte; §12.6), and ODL-1055's recovery-grammar rename, the sixth cut of `2026.12.13-1` (installer 1,881,259 bytes; `installer/embed_first_visit.py` re-pinned `installer/first_visit.py` and `scripts/heartbeat.py` after the restore unit's line and the heartbeat's own narration moved to `previous machine`, the two protocol allow-list entries retired, and `tools/recut_release.py` re-derived and re-signed the chain; §12.6), and
must be re-cut whenever
`installer/odile_install.py` is re-signed.
`backup_sha256` is the pin embedded for `scripts/backup.py`; at this head the
two agree:

```sh
$ sha256sum installer/odile_install.py scripts/backup.py
a3706251412f29a9858c0e44ce6af0a1c795c72ea7a2b309067636ac5e9efa5d  installer/odile_install.py
209a7700dfd6b0e2b2171caea843f1629f9be3d259cc12d5078f40f486a2e526  scripts/backup.py
$ ./installer/odile_install.py --manifest
  "installer_sha256": "a3706251412f29a9858c0e44ce6af0a1c795c72ea7a2b309067636ac5e9efa5d",
  "backup_sha256": "209a7700dfd6b0e2b2171caea843f1629f9be3d259cc12d5078f40f486a2e526",
  "os_snapshot": "20261108T144109Z",
  "os_snapshot_url": "https://snapshot.debian.org/archive/debian/20261108T144109Z",
  "os_suite": "trixie",
  "os_packages": {
    "caddy": "2.6.2-12+deb13u1",
    "curl": "8.14.1-2+deb13u5",
    "fonts-dejavu-core": "2.37-8",
    "git": "1:2.47.3-0+deb13u1",
    "libasound2t64": "1.2.14-1+deb13u1",
    "libatk-bridge2.0-0t64": "2.56.2-1+deb13u2",
    "libatk1.0-0t64": "2.56.2-1+deb13u2",
    "libatspi2.0-0t64": "2.56.2-1+deb13u2",
    "libcairo2": "1.18.4-1+b1",
    "libcups2t64": "2.4.10-3+deb13u2",
    "libdbus-1-3": "1.16.2-2",
    "libgbm1": "25.0.7-2+deb13u1",
    "libglib2.0-0t64": "2.84.4-3~deb13u5",
    "libnspr4": "2:4.36-1",
    "libnss3": "2:3.110-1+deb13u4",
    "libpango-1.0-0": "1.56.3-1",
    "libx11-6": "2:1.8.12-1",
    "libxcb1": "1.17.0-2+b1",
    "libxcomposite1": "1:0.4.6-1",
    "libxdamage1": "1:1.1.6-1+b2",
    "libxext6": "2:1.3.4-1+b3",
    "libxfixes3": "1:6.0.0-2+b4",
    "libxkbcommon0": "1.7.0-2",
    "libxrandr2": "2:1.5.4-1+b3",
    "nodejs": "20.19.2+dfsg-1+deb13u2",
    "npm": "9.2.0~ds1-3",
    "openssl": "3.5.7-1~deb13u2",
    "python3": "3.13.5-1",
    "restic": "0.18.0-1+b4",
    "tmux": "3.5a-3"
  },
  "os_optional_packages": {},
```

Thirty names, no browser package: `BROWSER_LIBRARY_PINS` is the twenty-library
set plus `fonts-dejavu-core`, and `os_optional_packages` is `{}`.

The proof, on a bare Debian 13 root — no tenant, no kit, no key. It is
debootstrapped from the snapshot the pins name, so the base matches the pins;
`/tmp/chrome` is the pinned PM build's binary, copied in to prove the libraries
it links against are the ones the OS installs:

```sh
$ debootstrap --variant=minbase --arch=amd64 \
      --include=ca-certificates,python3-minimal trixie \
      /var/tmp/odile-t_2c7dbd1a/pin-root \
      http://snapshot.debian.org/archive/debian/20261108T144109Z
…
# the image the installer runs on has the full python3; a minbase chroot needs
# it for the harness (the installer itself imports getpass):
$ chroot /var/tmp/odile-t_2c7dbd1a/pin-root apt-get update -qq
$ chroot /var/tmp/odile-t_2c7dbd1a/pin-root apt-get install -y -qq --no-install-recommends python3
$ cp installer/odile_install.py /var/tmp/odile-t_2c7dbd1a/pin-root/tmp/
$ cp /var/tmp/odile-t_2c7dbd1a/pin_harness.py /var/tmp/odile-t_2c7dbd1a/pin-root/tmp/
$ cp ~/.hermes/tools/chromium-1254/chrome-linux64/chrome /var/tmp/odile-t_2c7dbd1a/pin-root/tmp/chrome
$ cat > /var/tmp/odile-t_2c7dbd1a/pin-root/tmp/pin_harness.py <<'PY'
"""Drive odile_install.ensure_packages on a bare Debian 13 chroot.

The card's package-layer proof (t_2c7dbd1a): a root that has never had a
browser must come out of `ensure_packages` with no Debian chromium and no
`/usr/bin/chromium`, because the OS ships no browser and Hermes's PM Chromium
is the only one.
"""
import importlib.util
import os
import subprocess
import sys

spec = importlib.util.spec_from_file_location("odile_install", "/tmp/odile_install.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["odile_install"] = mod
spec.loader.exec_module(mod)
layout = mod.Layout.tenant(user="odile", webapp_port=9120,
                           public_url="https://odl-test.odile.fyi")

print("OS_OPTIONAL_PINS:", mod.OS_OPTIONAL_PINS)
print("apt_package_specs(optional=True) == apt_package_specs():",
      mod.apt_package_specs(optional=True) == mod.apt_package_specs())

mode = sys.argv[1] if len(sys.argv) > 1 else "install"
if mode == "badpin":
    mod.OS_PACKAGE_PINS["tmux"] = "0.0.0-not-a-version"
    mod.ensure_packages(layout, dry=False)
    print("UNREACHABLE: a bad pin did not stop the install")
    sys.exit(9)

changed = mod.ensure_packages(layout, dry=False)
print("ensure_packages changed:", changed)
ok = True
for name, pin in mod.OS_PACKAGE_PINS.items():
    out = subprocess.run(["dpkg-query", "-W", "-f=${Version}", name],
                         capture_output=True, text=True).stdout.strip()
    same = out == pin
    ok = ok and same
    print(f"{'ok  ' if same else 'MISMATCH'} {name} {out} (pin {pin})")
print("packages.os == pins:", ok)

# The browser: none, by design.
dpkg = subprocess.run(["dpkg-query", "-W", "-f=${Status}", "chromium"],
                      capture_output=True, text=True)
print("dpkg chromium status rc:", dpkg.returncode, repr(dpkg.stdout))
print("dpkg -l chromium is empty:", "install ok installed" not in dpkg.stdout)
print("/usr/bin/chromium present:", os.path.exists("/usr/bin/chromium"))
print("/usr/bin/chromium-browser present:", os.path.exists("/usr/bin/chromium-browser"))
# The browser is Hermes's PM build; the OS carries the libraries it links
# against. `/tmp/chrome` is the pinned build's binary, copied in by the caller.
if os.path.exists("/tmp/chrome"):
    ldd = subprocess.run(["ldd", "/tmp/chrome"], capture_output=True, text=True)
    missing = [line.strip() for line in ldd.stdout.splitlines() if "not found" in line]
    print("PM chrome ldd missing libraries:", len(missing))
    for line in missing[:5]:
        print("  ", line)
print("browser library pins:", len(mod.BROWSER_LIBRARY_PINS))
# A second run is `same`: the empty optional set changes nothing either.
second = mod.ensure_packages(layout, dry=False)
print("second run changed:", second)
sys.exit(0 if ok else 1)
PY
$ chroot /var/tmp/odile-t_2c7dbd1a/pin-root /usr/bin/python3 /tmp/pin_harness.py install
OS_OPTIONAL_PINS: {}
apt_package_specs(optional=True) == apt_package_specs(): True
install      OS packages (30 pinned to Debian 13 trixie, snapshot 20261108T144109Z)
             caddy=2.6.2-12+deb13u1 curl=8.14.1-2+deb13u5 git=1:2.47.3-0+deb13u1
             nodejs=20.19.2+dfsg-1+deb13u2 npm=9.2.0~ds1-3 restic=0.18.0-1+b4
             tmux=3.5a-3 libasound2t64=1.2.14-1+deb13u1
             libatk-bridge2.0-0t64=2.56.2-1+deb13u2 libatk1.0-0t64=2.56.2-1+deb13u2
             libatspi2.0-0t64=2.56.2-1+deb13u2 libcairo2=1.18.4-1+b1
             libcups2t64=2.4.10-3+deb13u2 libdbus-1-3=1.16.2-2 libgbm1=25.0.7-2+deb13u1
             libglib2.0-0t64=2.84.4-3~deb13u5 libnspr4=2:4.36-1
             libnss3=2:3.110-1+deb13u4 libpango-1.0-0=1.56.3-1 libx11-6=2:1.8.12-1
             libxcb1=1.17.0-2+b1 libxcomposite1=1:0.4.6-1 libxdamage1=1:1.1.6-1+b2
             libxext6=2:1.3.4-1+b3 libxfixes3=1:6.0.0-2+b4 libxkbcommon0=1.7.0-2
             libxrandr2=2:1.5.4-1+b3 fonts-dejavu-core=2.37-8
create       /var/cache/odile-apt/lists (mode 0o755)
write        /etc/odile/apt-pins.list (snapshot 20261108T144109Z)
ensure_packages changed: True
ok   caddy 2.6.2-12+deb13u1 (pin 2.6.2-12+deb13u1)
ok   curl 8.14.1-2+deb13u5 (pin 8.14.1-2+deb13u5)
ok   git 1:2.47.3-0+deb13u1 (pin 1:2.47.3-0+deb13u1)
ok   nodejs 20.19.2+dfsg-1+deb13u2 (pin 20.19.2+dfsg-1+deb13u2)
ok   npm 9.2.0~ds1-3 (pin 9.2.0~ds1-3)
ok   openssl 3.5.7-1~deb13u2 (pin 3.5.7-1~deb13u2)
ok   python3 3.13.5-1 (pin 3.13.5-1)
ok   restic 0.18.0-1+b4 (pin 0.18.0-1+b4)
ok   tmux 3.5a-3 (pin 3.5a-3)
ok   libasound2t64 1.2.14-1+deb13u1 (pin 1.2.14-1+deb13u1)
ok   libatk-bridge2.0-0t64 2.56.2-1+deb13u2 (pin 2.56.2-1+deb13u2)
ok   libatk1.0-0t64 2.56.2-1+deb13u2 (pin 2.56.2-1+deb13u2)
ok   libatspi2.0-0t64 2.56.2-1+deb13u2 (pin 2.56.2-1+deb13u2)
ok   libcairo2 1.18.4-1+b1 (pin 1.18.4-1+b1)
ok   libcups2t64 2.4.10-3+deb13u2 (pin 2.4.10-3+deb13u2)
ok   libdbus-1-3 1.16.2-2 (pin 1.16.2-2)
ok   libgbm1 25.0.7-2+deb13u1 (pin 25.0.7-2+deb13u1)
ok   libglib2.0-0t64 2.84.4-3~deb13u5 (pin 2.84.4-3~deb13u5)
ok   libnspr4 2:4.36-1 (pin 2:4.36-1)
ok   libnss3 2:3.110-1+deb13u4 (pin 2:3.110-1+deb13u4)
ok   libpango-1.0-0 1.56.3-1 (pin 1.56.3-1)
ok   libx11-6 2:1.8.12-1 (pin 2:1.8.12-1)
ok   libxcb1 1.17.0-2+b1 (pin 1.17.0-2+b1)
ok   libxcomposite1 1:0.4.6-1 (pin 1:0.4.6-1)
ok   libxdamage1 1:1.1.6-1+b2 (pin 1:1.1.6-1+b2)
ok   libxext6 2:1.3.4-1+b3 (pin 2:1.3.4-1+b3)
ok   libxfixes3 1:6.0.0-2+b4 (pin 1:6.0.0-2+b4)
ok   libxkbcommon0 1.7.0-2 (pin 1.7.0-2)
ok   libxrandr2 2:1.5.4-1+b3 (pin 2:1.5.4-1+b3)
ok   fonts-dejavu-core 2.37-8 (pin 2.37-8)
packages.os == pins: True
dpkg chromium status rc: 1 ''
dpkg -l chromium is empty: True
/usr/bin/chromium present: False
/usr/bin/chromium-browser present: False
PM chrome ldd missing libraries: 0
browser library pins: 21
same         OS packages (30 pinned to Debian 13 trixie, snapshot 20261108T144109Z)
second run changed: False
```

Two of the runtime pins were already at the pin in the chroot (`openssl` came in
with `ca-certificates`, `python3` with the harness prep); the twenty browser
libraries and the font arrived through the snapshot-scoped transaction. Every one
of the 30 reads `ok` at its exact version, `dpkg-query` answers `1` with an empty
status for `chromium`, neither `/usr/bin/chromium` nor `/usr/bin/chromium-browser`
exists, and `ldd` on the PM build's binary reports **0** missing libraries — that
last line is what says Hermes's browser still runs without the OS owning a
browser. A second run reads `same OS packages (30 pinned to Debian 13 trixie,
snapshot 20261108T144109Z)` and `ensure_packages changed: False`.

The same root without those pins, and then with the retired package installed:

```sh
$ chroot … /usr/bin/python3 -c '…'   # the 21 library pins removed from OS_PACKAGE_PINS
PM chrome ldd missing libraries: 20
$ chroot … apt-get -o Dir::Etc::sourcelist=/etc/odile/apt-pins.list … \
      install -y --no-install-recommends chromium=150.0.7871.181-1~deb13u1
$ chroot … ldd /tmp/chrome | grep -c 'not found'
0
```

One pin that does not exist stops the install before apt changes anything:

```sh
$ chroot /var/tmp/odile-t_2c7dbd1a/pin-root /usr/bin/python3 /tmp/pin_harness.py badpin
install      OS packages (30 pinned to Debian 13 trixie, snapshot 20261108T144109Z)
             tmux=0.0.0-not-a-version
             converging tmux 3.5a-3 -> 0.0.0-not-a-version
same         /etc/odile/apt-pins.list
error: the pinned OS packages are not in the snapshot 20261108T144109Z:
       tmux=0.0.0-not-a-version
       E: Version '0.0.0-not-a-version' for 'tmux' was not found
       refusing to fall back to the latest version
$ echo $?
1
```

**Upgrade path.** A new pin is a new installer release, never an `apt upgrade`
on the tenant: edit `OS_PACKAGE_PINS` and `OS_SNAPSHOT` together (every version
must exist in that snapshot), run the chroot proof above, re-sign (§7) and
release. The release record is `--manifest` (`os_snapshot`, `os_packages`) plus
`installer_sha256`; a tenant's `./scripts/manifest.py build` must show the same
`installer_sha256` and a `packages.os` equal to `os_packages`. Changing a
version without the snapshot — or the snapshot without the versions — fails the
proof above.

## 7. The signature

Verify (this is also step 2 of the ritual):

```sh
$ ./installer/odile_install.py --verify-signature --pubkey installer/odile-signing-key.pub
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: OK (sha256 c5b824e1023e200873b16b5f96c6beeb0142b0004f0dce9595a865e086d04b6a)
```

The first value is `sha256sum` of the exact PEM file the run used — here the
shipped `installer/odile-signing-key.pub`; the second is the same key's
`SHA256:` fingerprint (SHA-256 over the SPKI DER, the spelling
`scripts/manifest.py` and `odile-update` print). Compare the digest with the
published file:

```sh
$ curl -s https://odile.fyi/odile-signing-key.pub | sha256sum
13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2  -
```

A recovery kit that carries `signing_key_sha256` must name that digest, or the
installer exits 3 before the seed exchange and writes nothing.

A one-byte edit anywhere — including a change made after a valid signature was
issued — fails against the same detached signature:

```sh
$ cp installer/odile_install.py /tmp/edited.py
$ printf 'x' >> /tmp/edited.py
$ sha256sum /tmp/edited.py
cf443e82e4d47356110f5ede372bb91fb75cf7f49823404e5ddcc3ea4558d726  /tmp/edited.py
$ /usr/bin/python3 /tmp/edited.py --verify-signature \
      --pubkey installer/odile-signing-key.pub --signature installer/odile_install.py.sig
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: BAD (sha256 cf443e82e4d47356110f5ede372bb91fb75cf7f49823404e5ddcc3ea4558d726)
$ echo $?
3
```

Re-measured 2026-11-28 from the installer at this head (ODL-938's follow-up
re-cut, `2026.11.28-3` — the restore unit's sandbox and the first boot's
restore block — over t_d8979175's pin move, `2026.11.28-1`):
`--verify-signature` prints `signature: OK (sha256 c5b824e1…)`; a one-byte
edit reads `cf443e82…` (1,723,935 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-17 at the seventh cut of `2026.12.13-1` (ODL-1064;
the installer the site serves): `--verify-signature` prints
`signature: OK (sha256 5a7478da…)`; a one-byte edit reads `03c405b6…`
(1,892,014 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-17 at the `2026.12.17-1` cut (t_903e49b1, the
installer the site serves): `--verify-signature` prints
`signature: OK (sha256 3e3e3e71…)`; a one-byte edit reads `822636de…`
(1,892,420 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-21 at the `2026.12.17-1` v1.0.6 re-pin cut (ODL-1068,
card `t_f06b3577`): `--verify-signature` prints
`signature: OK (sha256 3969a3cf…)`; a one-byte edit reads `b4780608…`
(1,892,369 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-21 at the `2026.12.17-1` ODL-989 follow-up re-cut
(card `t_3753748e`): `--verify-signature` prints
`signature: OK (sha256 c77caed1…)`; a one-byte edit reads `08bbdb58…`
(1,893,958 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-21 at the `2026.12.17-1` ODL-987 pin cut (card
`t_4ba1cd0f`, fork head `d5b7476554`): `--verify-signature` prints
`signature: OK (sha256 6f56cc43…)`; a one-byte edit reads `b08a092f…`
(1,894,327 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-21 at the `2026.12.17-1` ODL-1071 guidance-ledger re-cut
(card `t_253aa98e`): `--verify-signature` prints
`signature: OK (sha256 7279e968…)`; a one-byte edit reads `9430409a…`
(1,900,669 bytes) and `signature: BAD`, exit 3.
Re-measured on 2026-12-22 at the `2026.12.22-1` ODL-1074 stream-render pin cut
(card `t_dcb770ac`): `--verify-signature` prints
`signature: OK (sha256 b0e32cb1…)`; a one-byte edit reads `a65fc894…`
(1,900,860 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-23 at the `2026.12.23-1` ODL-1075 first-route pin cut
(card `t_0253db2d`): `--verify-signature` prints
`signature: OK (sha256 abe9dab1…)`; a one-byte edit reads `d7f4af4d…`
(1,900,997 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-23 at the `2026.12.23-2` ODL-1076 chat-entry pin cut
(card `t_cef4a6e1`): `--verify-signature` prints
`signature: OK (sha256 b2f26a9f…)`; a one-byte edit reads `008d8359…`
(1,901,337 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-23 at the `2026.12.23-3` ODL-1076 chat-entry brand
pin cut (card `t_cef4a6e1`): `--verify-signature` prints
`signature: OK (sha256 0c3a1de1…)`; a one-byte edit reads `84be2fb1…`
(1,901,621 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-23 at the `2026.12.23-4` ODL-1076 chat-entry round-2
pin cut (card `t_cef4a6e1`): `--verify-signature` prints
`signature: OK (sha256 f16908e9…)`; a one-byte edit reads `60fbc766…`
(1,901,905 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-24 at the `2026.12.24-1` ODL-1076 follow-up
Webapp-palette pin cut (card `t_e40573eb`): `--verify-signature` prints
`signature: OK (sha256 bb41a680…)`; a one-byte edit reads `c2885ba8…`
(1,904,698 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-24 at the `2026.12.24-2` ODL-1076 follow-up
brand-round-2 re-cut (card `t_e40573eb`): `--verify-signature` prints
`signature: OK (sha256 d892b6b1…)`; a one-byte edit reads `9adbebe9…`
(1,904,698 bytes) and `signature: BAD`, exit 3.

Re-measured on 2026-12-25 at the `2026.12.25-1` ODL-1081 dashboard pin cut
(card `t_641a959e`): `--verify-signature` prints `signature: OK (sha256
af4a7ce3…)`; a one-byte edit reads `8fda7115…` (1,905,010 bytes) and prints
`signature: BAD`.

Re-measured on 2026-12-26 at the `2026.12.26-1` ODL-931413f9 vision-guard pin
cut (card `t_931413f9`): `--verify-signature` prints `signature: OK (sha256
a7b9bfb0…)`; a one-byte edit reads `aaa8425c…` (1,905,329 bytes) and prints
`signature: BAD`, exit 3.

Re-measured on 2026-12-27 at the `2026.12.26-4` ODL-1088 pin cut (card
`t_a76e05e7`): `--verify-signature` prints `signature: OK (sha256
986fe25e…)`. (The card's earlier cuts `2026.12.26-2` at fork `16673eab25`,
`590ea683…`, and `2026.12.26-3` at fork `667e05b4a6`, `773c5ea2…`, are history;
a one-byte edit of the `2026.12.26-3` installer read `8824e4e9…`
(1,906,342 bytes) and printed `signature: BAD`, exit 3.)

Re-measured on 2026-12-27 at the `2026.12.27-1` ODL-1084 `near-e2ee` tenant
cut (card `t_1e18f105`): `--verify-signature` prints `signature: OK (sha256
c9cfeb0940bf89923ee4a74b6fdef3e67ac65b3637f38b2c3691e4cb54f4bb40)`; a one-byte
edit reads `62b95a13e57806f8937f41eb21a2ae535df89b95d16a31873c884b57732b5776`
(1,963,643 bytes) and prints `signature: BAD`, exit 3.

Re-measured on 2026-12-27 at the `t_151ba55a` clock-guard re-cut of
`2026.12.27-1` (the ODL-1084 follow-up, card `t_151ba55a`):
`--verify-signature` prints `signature: OK (sha256
ce5ff90b2ed99d64af010421d9ae39afe3c4edaf065b7fc5452f57fb1b858fda)`; a one-byte
edit reads `edd2e63add1e574cecb6938ae87ef5c32193c0af74a3bfa9a251fc260f45f0b5`
(1,975,977 bytes) and prints `signature: BAD`, exit 3.

Recorded on 2026-11-14 and re-measured on 2026-11-26 from the installer at this
head (ODL-933's BX11 backup re-cut, `2026.11.26-1`, over ODL-950's re-cut,
`2026.11.25-4`, which re-pinned `scripts/heartbeat.py`
for the upgrade consent fact over `2026.11.25-2`, the ODL-947 follow-up's
`/verify`-pace cut that re-pinned `verify/verify.py`, `installer/first_visit.py`
and `web/first-visit.html`, on
top of the access-report re-cut `2026.11.25-1` and `2026.11.23-9`;
over ODL-926's one-code re-cut, `2026.11.23-8`;
over ODL-925's follow-up re-cut, `2026.11.23-6`;
over t_fc412bd9's tenant
`/verify` header-margin cut, `2026.11.23-5`; over ODL-929's
verify-page and installed-help cut, `2026.11.23-4`; over ODL-925's B-once
re-cut, `2026.11.23-3`; over the same card's brand-round cut,
`2026.11.23-2`; over t_fe2aee5c's gate-label fix, `2026.11.23-1`; over
`2026.11.22-7`, t_69a749f0's docstring fix on `main`'s `1ec389e`; over
`2026.11.22-6`, t_e7e5ac73's vision-pin cut after review
corrected the tier note, over `2026.11.22-5`, that card's pre-review cut, over
`2026.11.22-4`, t_509f85e4's support-grant help cut
after §5's first-person fix; over `2026.11.22-3`, t_ab95ec2a's
first-person §3 cut, over `2026.11.22-2`, ODL-469's brief-email cut, whose
`2026.11.22-1` was that card's pre-rebase cut, superseded before any deploy; over
`2026.11.21-6`, t_df24b754's symlinked-root
cut, over `main`'s `2026.11.21-5`, t_d55b0e47's `/verify`-unit cut, and through
its parent merge `4d88408` `2026.11.21-4`, t_87943990's
boot-key walk cut, whose `2026.11.21-2` is t_bf6092d7's gateway start-input cut
and whose `2026.11.21-1` is t_9574a1c8's help-routing cut; `2026.11.20-4` is
t_e3540242's dry-run-fixture cut) that
carries the handoff audit
(ODL-208's `/usr/local/bin/odile-audit`, re-cut by the follow-up that reads
`authorized_keys2` and scans `/root` for the boot key's private half) beside
the strict-bar help surface (ODL-470's five answers, whose bill answer states
alpha.0's no-price line since `2026.11.20-1`: t_080f8a83 re-cut
`skills/odile-help/SKILL.md` moment 4 to "The private alpha has no price: Odile
pays for the machine and the inference." and dropped the v5 `$49` line with the
held `$12` allowance, re-embedded as `09c301f2…` and shipped in the rebuilt
skills artifact), ODL-457's first-visit
service and page, ODL-471's recovery-file download, ODL-472's `/manifest`
routes and first-boot placement, ODL-473's `/verify` report, the tenant
template's `reasoning_effort` at `6dfb682`, the ODL-471 follow-up's refused
page, the shell scale on the two embedded pages, ODL-462's v3.9 claims
landing (the re-cut `/verify` gap 2 and gap 3 blocks), t_e237e261's meter-free
installer (no embedded meter, unit or user; the seed's per-user NEAR key is
written to `/etc/odile/key.env`), ODL-497's Hermes
install-script re-pin (now `c73dad4d…` after the 2026-11-14 follow-up, §4b),
ODL-496's re-cut of the tenant's
standing rules (`$HOME/AGENTS.md`, the A5 reboot answer), the ODL-215
follow-up's backup placement (`scripts/backup.py` at
`/usr/local/lib/odile/backup.py` plus the two `odile-backup-tenant` units),
ODL-504's re-embed of `/verify` and the first-visit page with the website
icon links on the merged head that also carries `main`'s re-signed `-4` pair
(`75a21aa`), ODL-505's icon set and page server (the five reviewed files
inside the installer, the five tenant routes, the Webapp's three tab links and
the re-assert helper) ported onto the one-root tree and re-cut there,
t_9c2d31f1's re-embedded `/verify` page, t_781fc5cb's demo-lede `/verify` page
(`bf4dda17…`), ODL-474's v3.10 landing (the five held access sentences on the
pages, the skill and the support email; the support program placed at
`/usr/local/sbin/odile-support` with `odile-diag` beside it), ODL-522's
per-machine session secret (the first boot mints a fresh one; the page keeps it
and refuses an `.env` with none), ODL-514's seed-certificate
chain (the release key certifies the
seed key; the first boot and the installer both walk it), t_ae833f3f's
re-cut of the two embedded tenant pages and the skin onto BRAND.md's type
roles (`/verify` and the first-visit form on the text serif, the display face
only on the wordmark and h1/h2/h3; `templates/skin.yaml` names the display
face on headings), the simulation's
page server started with the layout's own icon root (§12.6), t_afb081be's
re-embed of the support program with the session wrapper's signal-window fix,
t_d95b8c13's tenant-config wording (the Webapp reads `webapp.public_url`;
`dashboard.public_url` is not its fallback) and the `login_table` row that
asserts the four `__Host-` cookies, t_2efbd6e3's guest export placement
(`odilectl/offboard.py`'s `EXPORT_PROGRAM` at `/usr/local/bin/odile-export`,
0755), the ODL-340 follow-up's one site name (`render_caddy_site`,
`ensure_caddy_site`, `wait_for_dns`, `wait_for_acme` and
`certificate_fingerprint` all read `layout.fqdn`, so `--public-url` names
Caddy, the DNS and ACME waits and the certificate the recovery file pins) and
its seed-derived environment (`<slug>.<seed host>` for a tenant and
`<seed origin>/heartbeat` for the nightly unit; a production seed keeps
`<slug>.odile.fyi` and `https://odile.fyi/heartbeat`), t_3cd62ef9's two-URL
`/verify` note (the verifier fetches `/attestation` and that report's own VCEK
from AMD's KDS), this card's round 2 (the machine-free `--dry-run
--recovery-kit <kit>` plan reads the kit before it resolves the layout, so its
site line, the Webapp's `public_url` and the DNS/ACME wait name the kit's
machine rather than the `<slug>` placeholder — `--public-url` then `--slug`
still win), the self-test's whole-bundle hash (`8ea15e2`), t_7d51ffba's skip
link on both embedded pages (`<a class="skip" href="#main">` before
`<main id="main">`, hidden at `left:-9999px` until `:focus-visible`), and this
card's dry-run fixture carrying the scrub's own same-length stand-in
(`deadbeef`) in place of the box id, this card's gateway-key ordering
(`/etc/odile/key.env` is a start input, a moved unit is restarted rather than
started, and the running gateway's own `/proc/<MainPID>/environ` is read), and
t_9574a1c8's installed help (the frontmatter description and the load line name
a cost, a bill and a subscription question; moment 4's words are pinned above
them), t_87943990's find-based audit walk (the `/verify` page's boot-key row
enumerates with `find(1)` and reads each candidate's first 48 bytes with
`head(1)`, and the page starts the audit beside its other sources), this card's
follow-up that makes `find` follow a private root that is itself a symlink
(`-H`, so the fast path's candidate set is the Python fallback's; t_df24b754),
and t_d55b0e47's `/verify` unit (its sandbox keeps cryptsetup's lock writable —
`ReadWritePaths=/run` beside `ProtectSystem=strict` — so the LUKS row reads
PASS on a machine whose header is readable), and ODL-469's brief bundle
(`scripts/send_brief.py` and `templates/brief.txt` embedded and pinned, the
first written 0755 and the second 0644, and `/etc/odile/mail-ca.pem` written
from the seed's `mail_relay.tls_ca`; the `Morning brief` prompt ends with the
installed sender),
t_ab95ec2a's first-person help skill (the `odile-help` §3 answer says "ask me";
the deck and the two desk surfaces keep "the agent"), t_509f85e4's §5 fix (the
support-grant answer says "my memory and past prompts"; A10 and the three desk
surfaces keep "the agent's memory"),
t_69a749f0's docstring (the pure helpers live here; the demo host's live
deployer is `deploy/demo-host/apply_demo_public.py`, and the
`deploy_demo_host.py` the paragraph used to name is on no ref),
t_fe2aee5c's gate label (the printed install result line, `gate_ok`'s
docstring and the self-test comment name
`deploy/demo-host/check_demo_host.sh`, the file that asserts the 302/401/200
table; the `deploy_demo_site.py` they used to name is on no ref),
t_fc412bd9's tenant `/verify` header (the ≤560 `.top` margin rises from 24 to
32 px so the 32 px mark clears its 16 px floor at 390, 320 and 1440;
`installer/embed_verify.py` re-pinned `templates/verify.html` — program
`4dec0ddf…`, template `1f5314db…`, ODL-929's page with this one CSS line),
ODL-925's follow-up (the first-run close drops the unlock clause for the deck's
A11 row; `installer/embed_tenant.py` re-pins `skills/odile-first-run/SKILL.md`
at `d95b5061…`), ODL-926's one-code re-cut (the reset and recovery pages no
longer show or spend the code, `/first-visit/replace` mints a new one and
retires the old in the same state write, and `scripts/heartbeat.py` travels
beside the service so the new hash is pushed to HQ and retried by its timer,
its 200 re-read under the service's lock so a replace in flight is never
undone; first-visit page `801a1303…`, service `e69d80d7…`, heartbeat
`2459ca264d7c…`), the ODL-947 follow-up (the seeded first boot writes the
seed's verifier before the state says `signin_set_at`; `installer.ensure_env`
writes the verifier when the `.env` does not hold it, keeps a hash the owner's
own visit recorded, and stamps only after the write), the access-report rule
(the wrapper takes this boot's own measurement when the pin disagrees), the
`/verify` pace and done-page copy (one kept audit answer under `--serve`,
`verify/verify.py` `a1ac889e…`; the done page names the action,
`installer/first_visit.py` `5dd8c97a…` and `web/first-visit.html` `d69f6abb…`),
ODL-950's heartbeat re-pin for `facts.upgrade` (`scripts/heartbeat.py`
`51981cec…`), and ODL-933's backup re-pin (`scripts/backup.py` `6d15f06d…`),
and the installer diff against ODL-929's head is those pins, the
one CSS line, `ensure_env`/`first_visit_owner_visited` and the
`access_report.sh` re-pin, and then ODL-937's rebuild-first-visit re-cut
(`installer/first_visit.py` and `web/first-visit.html` re-embedded with the
paste/restore states, the recovery-file template carrying the repository, host
key and read-only key, and `scripts/backup.py` re-pinned with `snapshot-info`
and restic exit 12; the sealed-password rebuild path removed from the installer,
`seed/seed.py`, `odilectl/provision.py`, the seed deployment, the first boot and
the bench), and then the brand confirmation round on the same cut (the restored
heading's machine values move into the page's mono `.stamp` under the sentence,
`h1` and `.stamp` take `overflow-wrap:anywhere` for 320 px and 200 % text, the
paste box takes the sheet's `12px 14px`/`12.5px/1.55` textarea values, the
restoring state gains the 2 px progress rule and its meta refresh moves into
`<head>` behind a `{{REFRESH}}` slot, and both GETs serve the status page while
`status=restoring`; `installer/embed_first_visit.py` re-embeds and
`tools/recut_release.py` re-signs the pair),
sha256 `891eb7db1cdf1c6a900f286bf7c1c4181d008f4914b60648799c67a9502c0e76`
(1,720,943 bytes, `--verify-signature` OK, re-cut as `2026.11.27-1`), and then
`t_d8979175`'s Hermes-pin cut is
`e455be425a0c6bf51e7f4ef691455950e3f4d067255e02c84e9c8e5291fdac6d`
(1,722,796 bytes, `--verify-signature` OK, re-cut as `2026.11.28-1`, §12.6), and
then this card's re-cut is
`c5b824e1023e200873b16b5f96c6beeb0142b0004f0dce9595a865e086d04b6a`
(1,723,934 bytes, `--verify-signature` OK, re-cut as `2026.11.28-3`, §12.6); the
edited copy above is 1,720,944 bytes and reads `54515936…` for the
`2026.11.27-1` bytes, 1,722,797 bytes / `5668b5e8…` for the `2026.11.28-1`
ones and 1,723,935 bytes / `cf443e82…` for the `2026.11.28-3` ones. The BAD line prints the edited copy's own sha256 — the `sha256sum` above — so the hex moves
whenever the installer's bytes do; `signature: BAD` and exit 3 are the
invariant. The edited copy is a different `INSTALLER_PATH`, so this runs the
*whole* installer and it still checks its own bytes. A tenant run does the same
check before the first state change; a bad signature exits 3 with nothing
written.

Re-signing runs in the **release workflow** (ODL-517): the release key is
CI-held and never lives on HQ, so the release job invokes the same target the
Makefile uses. `KEY=` is the file form (a hand-run or a test; a `KEY=` that
resolves under `/root` is refused); `SIGNER=` is the CI form ODL-515 adds for
the backend on `t_54b8f354` (Security recommends Cloud KMS Ed25519 via OIDC,
key non-exportable). `make release-sign` prints the file's `sha256sum` before
it writes the signature, and verifies the result against
`installer/odile-signing-key.pub` (override with `PUBKEY=`):

```sh
$ ./installer/embed_tenant.py       # only when the tenant bundle changed
$ make release-sign FILE=installer/odile_install.py KEY=<file-key>   # or SIGNER=<ci-signer>
<sha256 of the installer>  installer/odile_install.py
<base64 signature>
write        installer/odile_install.py.sig (base64, 64 bytes)
verify       OK against installer/odile-signing-key.pub (sha256 …)
$ ./installer/odile_install.py --verify-signature --pubkey installer/odile-signing-key.pub
```

The same job cuts the seed certificate (`make seed-cert`) and the measurement
pin (`make pin-sign`, ODL-515); the order and the key move are in
[`seed.md`](seed.md) §3a, and ODL-517 runs it.

The embedded tenant files are pinned by SHA-256 inside the installer; `--self-test`
checks each pin and, in a checkout, that the embedded copy equals its source.
`--manifest` lists every target, source and hash. `--self-test` also verifies
this file against the `.sig` beside it, so an edit that is not re-signed —
including a bump of `HERMES_INSTALL_SHA256` (§4b) — fails the self-test in the
same working tree, before a release is built.

`make check` runs `--self-test` as its `self-test` step, so the gate now
requires the re-embed and re-sign in the same commit: an edit to the installer or
the tenant bundle that leaves the shipped pair stale fails the run with the
self-test's own `FAIL` line. `make prereqs` names `openssl`,
which the signature check shells out to.

Re-measured on 2027-01-02 at the `2026.12.29-1` ODL-1131
`nearai-inference-sdk` 0.6.0 re-cut (card `t_31671142`): `--verify-signature`
prints `signature: OK (sha256 a3706251…)`; a one-byte edit reads `b6cbba08…`
(2,012,329 bytes) and `signature: BAD`, exit 3.

## 8. The seed exchange

The installer is a client of ODL-204; the contract, the lone ledger and the
token rotation live in [`seed.md`](seed.md). Before the exchange the kit's
`signing_key_sha256` must match the digest the installer printed for the key it
used (§3, §7). The installer refuses a seed that is missing a field, carries a
password/passphrase/private-key field, names a different instance or slug, or
whose signature does not verify — before it parses any field or writes any file.

Two keys sign, and the seed body walks one chain. The kit's
`signing_public_key` is the **release** key: it signs this installer. The seed
body is signed by the **seed** key, and carries that key's public half
(`signing_key`), the SHA-256 of those bytes (`signing_key_sha256`) and the
release key's signature over them (`signing_key_cert`). The installer verifies
the certificate against the release key — in the kit, beside this installer, or
in `installer/odile-signing-key.prev.pub` for the release that ships the key
being retired — then verifies the body against the certified seed key, and
prints which release key certified it:

```
seed key     sha256 <64 hex> certified by …/odile-signing-key.pub
```

A seed with no `signing_key_sha256` was issued before ODL-514: it is verified
against the release key directly, so an installed machine keeps working. A
certificate signed by a third key is refused with the reason on one line, and
the installer writes nothing.

## 9. What the simulation cannot prove (ODL-332)

- the measured command line that carries the boot key (a throwaway public key
  under the strict bar, not a user key);
- the real `/run/blackbox/attest.json` that Servury's `bb-seed` writes at
  switch-root: ODL-396 exercises the reader, the decision and the record
  against a byte-identical copy of HQ's report and fixtures; the first
  tenant-machine boot transcript is ODL-332;
- the sealed hook opening the pre-sealed disk with no passphrase at all;
- DNS for a real `<slug>.odile.fyi` and Cloudflare's answer;
- ACME against Let's Encrypt and the issued certificate's fingerprint;
- the real `systemd`, `sshd`, `visudo` and Caddy restart paths (the simulation
  writes the same files and skips the daemons);
- the tenant VM's own resources (vCPU, RAM) and the Webapp build's wall time on
  it;
- the real `time.clock_settime` as root: the unprivileged simulation cannot
  set the host clock, so the refusal branch runs as-is, while the step branch
  is exercised with an injected setter in the installer's `--self-test` and a
  process-clock shim in the card's evidence (`docs/evidence/t_151ba55a/`).
  The call itself is the same `set_system_clock()` a root tenant install makes.

The boot-related legs are observed on the real machine (2026-11-09 and again
on 2026-11-11): the measured command line with exactly one `bb.key`, the
initramfs host key that survives a restart, and the no-operator-login probe.
The custom measured UKI removes the encrypt/unlock/install steps that used to
wait on the owner's boot key; DNS/ACME and the issued certificate wait on the
panel's image step. §12 has the measured state and the exact next commands.

Everything else — the seed, the signature, the scrypt hash, the config merge,
the Hermes install and Webapp build, the sign-in gate, the smoke —
runs on the installer's real code path in the simulation.

## 10. Notes and known gates

- **Port open is not readiness.** uvicorn binds `127.0.0.1:9120` seconds before
  the dashboard answers and returns `503` in between; the installer waits for
  the first non-5xx from `/`, not for the socket.
- **The Webapp build is the memory peak.** `vite` transforms ~16k modules and
  peaks near 2.4 GB. On a small or busy host V8's default heap gets node
  OOM-killed (measured on HQ); the installer caps the old-space heap at 60% of
  RAM, clamped to [1536, 3072] MB, via `NODE_OPTIONS` for the build only.
- **DNS/ACME** each get 15 minutes of retries; a failure there exits non-zero
  after everything else has converged, and a re-run resumes.
- **Smoke costs money.** One chat turn against NEAR AI, about a tenth of a
  cent at the pinned model's prices; `--force-smoke` spends it again.
- **A `401` in the smoke's chat row is this ordering, not an expired key.** On
  a first boot the image's own `odile-agent.service` is already running when the
  installer writes `/etc/odile/key.env`. The unit carries
  `EnvironmentFile=/etc/odile/key.env`, so a gateway that exec'd before that
  file existed keeps an environment without
  `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` and answers
  `Provider said: HTTP 401: Invalid or expired API key` (measured on the demo
  tenant's first boot, t_bf6092d7: the file held the key, sha256
  `50daee29…`; the same value with Hermes's own body answered 200 from HQ; and
  `systemctl restart odile-agent` made the smoke pass). Before chasing NEAR,
  ask the process, not the file:
  ```sh
  $ systemctl show -p MainPID --value odile-agent
  1234
  $ sudo tr '\0' '\n' < /proc/1234/environ | grep -c HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY
  0
  ```
  `0` is the ordering; `1` means the running gateway has the key and the
  credential itself should be checked (its `sha256sum`, then the same body from
  HQ). The installer now reads that environment itself: a run that wrote the key
  file restarts the gateway and prints
  `restart odile-agent (new /etc/odile/key.env)`; a run that finds the running
  process without the key — an interrupted first run left every file in place —
  prints `restart odile-agent (the running gateway has no
  HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY)`; and a converged machine prints
  `same odile-agent active` and restarts nothing. A unit systemd still reports
  as `activating` is restarted rather than started, because `systemctl start` is
  a no-op on the process that is already coming up.
- **The package step is snapshot-bound.** Every package comes from
  `snapshot.debian.org`, which is slower than the CDN: the first install pays
  a minute or two for the index and the debs. If the snapshot or a pin is
  unreachable the install stops with `refusing to fall back to the latest
  version` idempotently — nothing else in the install depends on it, and a
  re-run resumes.

## 11. Audit

```sh
./installer/odile_install.py --manifest        # hashes (incl. the Hermes install-script pin), pinned commit, OS package pins + snapshot, managed keys, allowlist, tenant files
./installer/odile_install.py --print-source     # the whole program, including the tenant bundle
sha256sum installer/odile_install.py           # matches --manifest
sha256sum /usr/local/bin/odile-install.sh      # on a tenant: == --manifest installer_sha256
```

The program is standard-library Python 3.13+; its only external commands are
the ones the install needs (`apt-get`, `useradd`, `systemctl`, `visudo`, `sshd`,
`caddy`, `openssl`, `tmux`, `sudo`).

## 12. The first tenant — the strict run (ODL-332)

The ceremony is deleted (Product Lead ruling 2026-11-10). A tenant does not see
a terminal, a passphrase or a boot key: the machine boots a custom measured
UKI, the disk it opens is the pre-sealed image the panel wrote, the first page
is the sign-in, and `/verify` is the machine's own access report. This section
is the live run; the measured state and the transcripts are in
[`docs/evidence/m1-tenant.md`](../evidence/m1-tenant.md).

The one human action is the panel step (§12.3). Everything before it is a
builder command with a transcript; everything after it is the image.

### 12.1 Preconditions measured on 2026-11-11

| # | Precondition | State on 2026-11-11 |
|---|---|---|
| 1 | the machine is the test tenant, active to 2026-12-10 | yes — `0badc0de` / `odl-fake01` / `203.0.113.87`, plan 113, SEV-SNP, measured boot, FDE requested |
| 2 | a live seed service behind `POST https://odile.fyi/seed` | yes — unit `odile-seed` active; `GET /seed` → 405 |
| 3 | an A record `<slug>.odile.fyi` | yes — `odl-fake01.odile.fyi → 203.0.113.87`, DNS-only |
| 4 | the spine is at `first_boot`, no ceremony state | yes — `tenant_state.first_boot`; `waiting_for_ceremony`, `installing` and `active` are retired (ODL-460) |
| 5 | the signed measured UKI and the pre-sealed disk | **yes, round 8 at 10:28Z, saved 14:42:53Z and booted 14:43:54Z** — UKI `5cb31808…`, disk `c1278242…`, measurement `9f01725a…`, 4-vCPU pin, published 10:29Z; the earlier builds and the defect each exposed are in `docs/evidence/m1-tenant.md` §9–§9.8 and `docs/evidence/m1-image.md` |
| 6 | a fresh setup token bound to `0badc0de` | **yes** — ledger `67de1ba9…`, live until 2026-11-13T10:23Z; its plaintext is the `odile.token=` of the sealed line |
| 7 | the owner's boot key, a passphrase, any operator key | **none** — the image's `bb.key` is a throwaway public key whose private half is shredded |
| 8 | a signed installer a stranger can obtain (independent of the image) | **yes** — on 2026-11-11 the served release `2026.11.11-5` shipped the strict-bar installer `fde7a48f…`, its `.sig`, the published key and a skills tarball carrying `odile-recipes` (§12.6); the repository's cut is `2026.11.28-3` (`c5b824e1…` installer, 1,723,934 bytes, `59e1cba9…` manifest, `717fc590…` release document, §12.6; over `2026.11.28-1`, t_d8979175's Hermes-pin cut, `e455be42…` installer, 1,722,796 bytes, `c5960905…` manifest; over `2026.11.27-1`, ODL-937's rebuilt-machine cut, `891eb7db…` installer, 1,720,943 bytes, `2f113ceb…` manifest, `eb6dceb9…` release document; over `2026.11.26-1`, ODL-933's BX11 backup cut, `18bdf333…` installer, 1,661,100 bytes, `3bd2d35f…` manifest; over `2026.11.25-4`, ODL-950's upgrade-consent cut, `b3678523…` installer, 1,640,996 bytes, `48ca0c7e…` manifest; over `2026.11.25-2`, the ODL-947 follow-up's `/verify`-pace cut, `7b8b34e3…` installer, 1,640,715 bytes, `4046d8f0…` manifest; over `2026.11.25-1`, the ODL-947 follow-up's access-report re-cut, `ebbe5b5a…` installer, 1,633,588 bytes, `a77ab004…` manifest; over `2026.11.23-9`, the ODL-947 follow-up on the seeded first boot, `7501b590…` installer, 1,630,197 bytes, `fcefd9c4…` manifest; over `2026.11.23-8`, ODL-926's one-code re-cut, `ba8268d2…` installer, 1,628,513 bytes, `c574552f…` manifest; over `2026.11.23-6`, ODL-925's follow-up cut, `f8bde596…` installer, 1,576,241 bytes, `9d6e3b9e…` manifest; over `2026.11.23-5`, t_fc412bd9's tenant `/verify` header-margin cut, `580f2ad3…` installer, 1,576,209 bytes, `e97266f0…` manifest; over `2026.11.23-4`, ODL-929's verify-page and installed-help re-cut, `84860db3…` installer, 1,576,209 bytes, `7a217601…` manifest; over `2026.11.23-3`, ODL-925's brand-round cut, `36add6da…` installer, 1,576,201 bytes, `508f9d2f…` manifest; over `2026.11.23-2`, ODL-925's B-once cut, `36f1ecaf…` installer, 1,573,463 bytes, `e26f5fc6…` manifest; over `2026.11.23-1`, `48d5b48a…` installer, 1,563,412 bytes, `a263d35b…` manifest — t_fe2aee5c's gate-label cut; over `2026.11.22-7`, `430d31a7…` installer, 1,563,383 bytes, `80ccb90b…` manifest — t_69a749f0's docstring cut; over `2026.11.22-6`, `5d9e9e76…` installer, 1,563,199 bytes, `7c138f5a…` manifest — t_e7e5ac73's vision-pin cut; over `2026.11.22-5`, `915d760a…` installer, 1,562,324 bytes, `a99cc9a4…` manifest — that card's pre-review cut, superseded before any merge; over `2026.11.22-4`, `f6761770…` installer, 1,557,720 bytes, `3e7c99a4…` manifest — t_509f85e4's support-grant help cut; over `2026.11.22-3`, `85282fd2…` installer, 1,557,729 bytes, `2c39128b…` manifest — t_ab95ec2a's first-person §3 cut; over `2026.11.22-2`, `87340eee…` installer, 1,557,751 bytes, `566996e7…` manifest — ODL-469's brief-email cut; over `2026.11.22-1`, `b12e9273…` installer, 1,556,716 bytes, `600bdcb7…` manifest — that card's pre-rebase cut; over `2026.11.21-6`, `b61d0713…` installer, 1,527,550 bytes, `3a5d4b89…` manifest — t_df24b754's symlinked-root cut; over `2026.11.21-5`, `9b585209…` installer, 1,527,037 bytes, `3912ce1b…` manifest — t_d55b0e47's `/verify`-unit cut on `main` `2e15b33`; over `2026.11.21-4`, `934fe8f6…`, 1,525,933 bytes, `36fcbdc1…` manifest — t_87943990's boot-key walk cut; over `2026.11.21-2`, `1536ea2f…`, 1,517,026 bytes, `2f227d34…` manifest — t_bf6092d7's gateway start-input cut; over `2026.11.21-1`, `86e87a86…`, 1,512,746 bytes), this card's symlinked-root cut on `main` `2e15b33` (whose own `2026.11.21-5` is t_d55b0e47's `/verify`-unit cut), whose `2026.11.21-4` is t_87943990's boot-key walk cut, whose own `2026.11.21-2` is t_bf6092d7's gateway start-input re-cut on the head that merges t_9574a1c8's `2026.11.21-1` help-routing cut, cut from `main` `ab3930e` whose own `2026.11.20-4` is t_e3540242's dry-run-fixture cut (`e58f31af…` installer, 1,512,539 bytes, `d1fa29c3…` manifest), cut from `main` `f54dc6e` whose own `2026.11.20-3` is t_7d51ffba's skip-link cut (`d869402e…` installer, 1,512,539 bytes, `364341fd…` manifest) that merged `main`'s `4d75a02`, whose own `2026.11.20-2` (`2159bb2a…` installer, 1,511,659 bytes, `306b8de6…` manifest — t_e23f3288's merged `/verify` grant verdict) re-cut `2026.11.20-1` (`d48f73aa…` installer, 1,503,831 bytes, `1aca6446…` manifest — t_080f8a83's installed-help re-cut) on the head that merges `2026.11.19-5` (`1d946c44…` installer, 1,503,889 bytes, `7031d4a0…` manifest), t_4fcd465f's round-4 `/verify` type re-cut on the head that merges `2026.11.19-4` (ODL-579's recovery-code cut, `6d2c3161…` installer, 1,448,387 bytes, `653b3ed5…` manifest), which re-cut `2026.11.19-3` (`00a84542…` installer, 1,436,019 bytes, `49850448…` manifest) on the head that merges `2026.11.19-1` (`e4a3554b…` installer, 1,428,062 bytes, `65c56be3…` manifest; the `/verify` page's two-URL note) with the ODL-340 follow-up's one site name and seed-derived environment — `2026.11.15-4` was re-cut at the head that merges `main`'s `-3` (ODL-522's per-machine session secret, `e0cec88a…` installer, 1,357,306 bytes, `4f0e3ef9…` manifest) and carries this card's `-2` landing (the five v3.10 access sentences on ODL-505's `-8` and t_ae833f3f's `2026.11.15-1`), then re-embedded every surface; `-6` re-embeds only the support program with t_afb081be's session signal-window fix, `-9` adds t_2efbd6e3's guest export placement, `2026.11.19-1` re-embeds the `/verify` page with the verifier's two-URL note, `2026.11.19-3` is the ODL-340 follow-up's merged head, `2026.11.19-4` is ODL-579's recovery-code cut (`2026.11.19-2` was this branch's pre-review cut, superseded before any deploy), and `2026.11.19-5` is this card's round-4 re-cut on the head that merges `-4` — and the served URL serves `2026.11.15-9` (`2cdf0801…` installer, 1,424,179 bytes, manifest `4664da84…` — measured 2026-11-16T01:44Z; still `2026.11.15-9` at 2026-11-19T11:38Z, and `2026.11.19-1` at 2026-11-19T13:01Z, again at 2026-11-19T21:18Z, still at 2026-11-20T06:56Z, and `2026.11.19-5` at 2026-11-20T16:36Z, still at 2026-11-20T20:14Z, still at 2026-11-21T09:11Z, and still at 2026-11-21T11:15Z, and still at 2026-11-21T17:03Z, and still at 2026-11-22T01:25Z, and still at 2026-11-22T06:34Z, and still at 2026-11-22T08:49Z, and still at 2026-11-22T12:38Z, and still at 2026-11-22T15:22Z, and still at 2026-11-22T20:26Z, and still at 2026-11-23T00:43Z) until a `./deploy.sh` from a `main` that carries these merges; that live cut carries the `c73dad4d…` vendor pin, and an image a build of this tree makes carries the `2026.11.28-3` pair in its `release/` directory, so the machine's `/manifest` and `/usr/local/bin/odile-install.sh` agree with each other. The live tenant's image is still `2026.11.11-8` (`4aee80c5…`, `1ed9dcad…`) until it is re-provisioned |

### 12.2 The builder's half (everything before the panel)

```sh
# 1. a fresh token, bound to the Servury server_id the image's line will carry
/usr/bin/python3 /opt/odile/seed/seed.py token rotate --tenant odl-fake01 --instance 0badc0de

# 1b. the per-tenant measured line. It must carry every field Servury's own
#     release line carries: the release installer's boot check requires exactly
#     one bb.ip4= and exits 5 without it (measured, round 4), and the disk is
#     sealed to these exact bytes. Values: the stock serial's bb.* fields for
#     this machine, a throwaway public key, a fresh random seal id, the token
#     from step 1. The panel's command line stays empty (the UKI carries this).
cat > "$OUT/boot/cmdline" <<'EOF'
root=/dev/mapper/root_crypt ro console=tty0 console=ttyS0,115200 consoleblank=0 systemd.show_status=1 ip=203.0.113.87::203.0.113.1:255.255.255.0:odl-fake01:ens18:off bb.release=2026.11.2 bb.host=odl-fake01 bb.iid=0badc0de bb.ip4=203.0.113.87/24 bb.gw4=203.0.113.1 bb.ip6=2001:0db8:0:263::1/64 bb.gw6=2001:0db8::1 bb.dns=1.1.1.1,9.9.9.9,2606:4700:4700::1111,2620:fe::fe bb.key=<base64 of the throwaway public key> seal_id=<16 hex> odile.token=<token from step 1> odile.seed_url=https://odile.fyi/seed
EOF
# `sealed-image.sh --cmdline-file` refuses a line without exactly one
# bb.ip4=, so the defect the tenant found cannot ship again.

# 2. the initramfs with Servury's real snpreport and the hook
./deploy/image/sealed-initrd.sh --out "$OUT" --snpreport "$OUT/snpreport"

# 3. the disk, from the merged recipe, sealed to the per-tenant line
./deploy/image/sealed-image.sh --out "$OUT" --production --rootfs "$OUT/rootfs" \
    --cmdline-file "$OUT/boot/cmdline" --force

# 4. the signed UKI and the pin
./deploy/image/uki.sh --in "$OUT" --sign --pin "$OUT/tenant-image.pin"

# 5. the pin inside the disk: /verify must check the measurement the user was
#    given, and odile-release-setup refuses to run without it
./deploy/image/place-pin.sh --disk "$OUT/odile-tenant-sealed.raw" \
    --pin "$OUT/tenant-image.pin"

# 6. publish both at an http(s) URL with their SHA-256 (the panel's two fields)
install -d -m 0755 /srv/odile-releases/m1
install -m 0644 "$OUT/odile-tenant-sealed.raw" /srv/odile-releases/m1/
install -m 0755 "$OUT/odile-tenant.efi" /srv/odile-releases/m1/
```

`OUT` is outside the repo (the image is a build artefact). `--production`
writes the bootstrap key `/odile/luks-bootstrap.key` on the boot partition,
drops the QEMU network unit, installs `odile-seal-provision.service` and
**takes no bench stand-in**: no guest smoke, no bench proxy sockets and no
`odile-bench-attest.service`, which would overwrite Servury's real
`/run/blackbox/attest.json` with a value derived from the command line. The
published disk was inspected read-only: the pin is at
`/etc/odile/tenant-image.pin` and the enabled Odile units are exactly the six
production ones. `docs/evidence/m1-image.md` §3 records the two defects the
first production build exposed and the fix.

`uki.sh` writes a new random `seal_id` and a new boot key per build, and
`sbsign` is not deterministic, so **every rebuild changes the measurement and
the two hashes together**. Publish the pair from the same build that produced
the pin; never mix a hash from one build with a file from another.

The line in `boot/cmdline` carries `bb.iid=0badc0de`, `bb.host=odl-fake01`,
the network parameters of the provider record, a throwaway `bb.key`, a random
`seal_id`, the fresh `odile.token` and `odile.seed_url=https://odile.fyi/seed`.
It is the only per-tenant input of the sealed design. Never reuse the stock
guest UUID `01494715…` for `bb.iid`: the seed token is bound to the API
`server_id` (`0badc0de`), and a first-boot POST with any other id is refused
`403 wrong_instance` (measured in ODL-456).

### 12.3 The panel step (the one human action)

Manage → **Boot image** and Manage → **Disk image**. Both take an http(s) URL
and a SHA-256; the node checks the hashes, stops the machine, snapshots and
discards the old disk, writes the image with `qemu-img convert`, and starts the
machine. The command-line field stays empty when the per-tenant line is inside
the UKI's `.cmdline` section (Servury's measured-boot guide §7). §4 of
[`docs/evidence/m1-tenant.md`](../evidence/m1-tenant.md) carries every round's
pair and names the current one (round 8, card `t_d41b2384`, saved 14:42:53Z;
§9.8 is the boot it produced). The served pair is now round 9 —
[`docs/evidence/m1-image.md`](../evidence/m1-image.md) §8, built from `main`
with the first-boot re-key — while the live tenant still boots round 8 until
the panel is given both fields.

A reinstall always comes back on the Servury release, because it replaces the
disk. That is the rollback: **Back to the Servury release** plus a reinstall
returns a stock machine, and the strict run starts again from §12.2.

### 12.4 What the first boot does

1. the initramfs hook `bb-sealed-unlock` reads the sealed blob on `/dev/sda2`,
   derives the volume key inside the guest, opens `root_crypt`, and shreds the
   plaintext key;
2. `odile-firstboot.service` exchanges `odile.token` for the signed seed at
   `odile.seed_url`, verifies the Ed25519 signature, caches the pair 0600, and
   runs the release installer; the machine's `/usr/local/bin/odile-install.sh`
   and its `/manifest` pair are the release's own bytes (ODL-472);
3. the first-visit page answers on loopback; Caddy serves
   `https://<slug>.odile.fyi` with a certificate whose SHA-256 the machine
   reports over its signed heartbeat (`facts.tls`) for the account page, and
   the done page shows the recovery code and the saved-code checkbox — no file,
   no download;
4. a second boot prints `same`, spends nothing and touches no token.

The one console line is the contract: `odile-firstboot: installed … ·
first-visit 200 · Ns`, or a single `fail-closed: <reason>` line with the
machine still reachable (`deploy/image/FIRSTBOOT.md` §2).

**The trusted public host, and the two ends the 13 November boot paid for —
measured
2026-11-13 on `odl-fake01` (t_d95b8c13).** The re-flashed machine's first boot
ended `=== rc=1`: `systemctl start odile-access-report` failed, the installer
aborted inside `ensure_systemd_services` before its agent restart, and the
Webapp kept the listener the boot had started with, so every public Host
answered `400 Invalid Host header` (`/login`, `/api/health`,
`POST /auth/password-login`) while `/verify` stayed 200. The next boot's install
converged and then ended `=== rc=4`, which is the installer's recovery-file
confirmation refusing a machine with no TTY
(`main()`: `if not confirm_recovery(args): return 4`).

What the tree does now, and what `--self-test` asserts:

1. `ensure_systemd_services` starts `odile-agent` even when the access report
   fails — a stale `/verify` is not a dead page — and restarts it when any file
   the gateway reads at start changed (the config's public URLs, the `.env`, the
   unit, the skin), not only when a unit file did. A rewritten
   `webapp.public_url` reaches the running process only by a restart.
2. The boot half passes the name the machine was built for: the command line's
   `odile.public_url=` (`ODILE_RELEASE_PUBLIC_URL` overrides it on an operator
   re-run; production falls back to `https://<slug>.odile.fyi`), so a converged
   install ends `=== rc=0` and a machine whose owner moved its public name keeps
   it. It no longer passes `--i-have-copied-it`: v3.13 retired the recovery
   file, its confirmation phrase and the exit-4 gate with it. It also
   passes `odile.seed_url=` through, so the installer's heartbeat receiver and
   default site name come from the environment that issued the seed (ODL-340
   follow-up).
3. The tenant config names the machine in both blocks: `webapp.public_url`,
   which Hermes v0.23.0's Webapp listener reads to set its own
   `listener_public_url` and checks every Host and Origin against, and
   `dashboard.public_url`, the dashboard surface's own name. The dashboard key
   is **not** a fallback for the Webapp: measured 2026-11-15 on the pin's own
   scratch root, removing `webapp.public_url` while keeping
   `dashboard.public_url` still answered `400 Invalid Host header`, and the
   pin's `tests/gateway/test_webapp_public_url.py` says the Webapp uses "its
   own public URL, `webapp.public_url`, and never `dashboard.public_url`".
   The fix that matters is `webapp.public_url` plus the restart in item 1;
   `--self-test` fails if the rendered template stops naming either key.

**A second environment needs no disk writes.** A tenant is
`<slug>.<the seed endpoint's host>` and its heartbeat is
`<seed origin>/heartbeat`; `odile.public_url=` in the measured command line
names a site that is neither. So a bench tenant built from this tree serves
`<slug>.test.odile.fyi` from the installer's own Caddy block, obtains its own
certificate and posts its heartbeat to the bench — with no `test-site.caddy`,
no `odile-release-setup.service.d/public-url.conf` and no `public_url` patch in
its disk (ODL-340 wrote all three; its follow-up removes the need). The boot
record is unchanged: `odile-firstboot` posts it to `odile.seed_url`, which is
already the environment that issued the seed.

The scratch proof is `installer/sim_tenant.py`: its `assert_login` speaks the
public FQDN as the Host and Origin, prints the 302/401/200 gate and a row for
the four session cookies `login_table` parses (bare names over the sim's HTTP;
the tenant's HTTPS gets the same four with the `__Host-` prefix), and also
asserts the written config carries that host in both blocks. The live proof is
§12.4.1 below.

#### 12.4.1 The live tenant's 13 November tail, and the recovery

Measured from the serial console and the tenant's own log
(`/var/log/odile-release-setup.log` behind the Webapp console,
`deploy/demo-host/tenant_console.py`):

```
=== odile-release-setup 2026-11-13T01:13:53Z · odl-fake01 · instance 0badc0de
...
same         odile-access-report enabled at boot
start        odile-access-report
RuntimeError: systemctl start odile-access-report failed (1): Job for
odile-access-report.service failed because the control process exited with
error code.
=== rc=1
```

The next run (2026-11-13T10:29:14Z) converged — `restart odile-agent (changed)`,
`listening 127.0.0.1:9130`, the ACME certificate, the smoke block all `ok` —
and ended `=== rc=4` at `write /etc/odile/recovery.txt`. `/login?next=%2F`
returned 200 from that restart on, which is why the card's title is "one boot
away from 400", not "400 today".

The recovery, measured from HQ and from the tenant's own console on
2026-11-15 (the fixed installer `2bbc70c7…` and its signature `e88576ef…`
placed at `/usr/local/bin/odile-install.sh` and
`/usr/local/lib/odile-image/odile_install.py.sig`; the setup script run as a
transient unit with `ODILE_RELEASE_FORCE=1` and
`ODILE_RELEASE_PUBLIC_URL=https://demo.odile.fyi`):

```
write        /home/tenant/.hermes/config.yaml (6 managed blocks; keys Hermes added are kept)
...
restart      odile-agent (changed)
elapsed      0m 13s
tenant: provisioned
{"changed": true, "elapsed_s": 13, "installer_sha256": "2bbc70c7…", "mode": "tenant", "ok": true, "slug": "odl-fake01"}
=== rc=0
```

and the machine's config now carries both names (`grep -A3 '^dashboard:'` and
`grep public_url ~/.hermes/config.yaml`, both `https://demo.odile.fyi`). From
HQ immediately after: `GET https://demo.odile.fyi/login?next=%2F` 200,
`GET /verify` 200, `GET /api/health` 200, `POST /auth/password-login` 200 with
four `__Host-` cookies (`{"ok":true,"next":"/"}`). The machine's own name
`odl-fake01.odile.fyi` still answers 400 by design (`demo-public.md` §Host
check): `webapp.public_url` is the demo host.

**The live machine's Hermes is not the pin.** The recovery run printed the
installer's own `warning: expected a Hermes Agent v0.23.0 install; the Webapp
gate and config schema were reviewed against it`, and `/api/health` on the
machine reports `{"version":"0.23.1","commit":"3b421578…"}`: something outside
this card updated that checkout after the image was built, while
`/etc/odile/manifest.json` still records the pin `2bd378ed`. The pin is what
`installer/sim_tenant.py` installs on a fresh root and asserts the FQDN sign-in
against; the live 200s exercise v0.23.1, and both versions read
`webapp.public_url` for the Webapp's Host check.

**The boot half on the machine is the deployer's, not the recovery run's.** The
recovery above ran the fixed script (`deploy/image/odile-release-setup.sh`)
as a transient unit. The bytes it ran are that script's `6a98879` revision,
sha256 `348794a3…`, unchanged from `763e78b`; `d43db54` later reflowed one
header comment, so the branch head hashes `6c3edc45…` — `git diff
6a98879..HEAD -- deploy/image/odile-release-setup.sh` moves comment lines and
no command. The file that unit executes is
owned by `deploy/demo-host/deploy_demo_public.py` (`RELEASE_SETUP_REMOTE`,
`:92-93`), which re-placed `main`'s copy over it. Measured on the tenant
2026-11-15T22:37:32Z:

```
$ date -u +%FT%TZ; sha256sum /usr/local/lib/odile-image/odile-release-setup.sh; stat -c "%s %y" /usr/local/lib/odile-image/odile-release-setup.sh; sudo -n systemctl cat odile-release-setup.service | grep ExecStart; sudo -n cat /var/lib/odile/release-setup.done; grep -n "i-have-copied-it\|ODILE_RELEASE_PUBLIC_URL\|public-url" /usr/local/lib/odile-image/odile-release-setup.sh
2026-11-15T22:37:32Z
036ac2b87ebace27bce2a41ba88b5b0ffb7ffdd8cd3480dd57eacf21ffdf9c81  /usr/local/lib/odile-image/odile-release-setup.sh
8438 2026-11-15 20:15:54.184000000 +0000
ExecStart=/usr/local/lib/odile-image/odile-release-setup.sh
ran 2026-11-15T20:12:42Z · odl-fake01 · instance 0badc0de · rc=0
155:        --public-url "https://$HOST.odile.fyi" --json 2>&1
```

So a *forced* re-run today would pass `main`'s slug URL and no recovery
confirmation, and would rewrite both config blocks to `odl-fake01.odile.fyi`
(400 on the demo host). The next boot is a no-op instead, because
`/var/lib/odile/release-setup.done` carries the recovery's own record. The
fixed boot half reaches the machine with the first deploy from a `main` that
carries this branch; until then, do not force the unit.

**The zero-touch image needs neither `scp` nor a passphrase.** On a tenant
image built from `release/` (ODL-456/ODL-472) the first boot places the
release's exact installer at `/usr/local/bin/odile-install.sh` (0755 root), the
signed pair at `/etc/odile/manifest.json`/`.sig`, and the loopback listener,
before it exchanges the seed or runs anything. A tenant therefore satisfies
CLAIMS §4.6 by reading the file, with no copy step:

```sh
sha256sum /usr/local/bin/odile-install.sh        # == the manifest's installer_sha256
curl -sD- https://<slug>.odile.fyi/manifest      # the signed release manifest, no-store
```

The image refuses to build unless the manifest names the installer it carries
and both signatures verify (`sealed-image.sh`); the first boot refuses to place
a pair the published key does not verify.

### 12.5 What the machine has proved on 2026-11-11 (before the panel)

- **The measured command line, freshly.** A 2026-11-11 boot prints exactly one
  `bb.key`, decoding to the owner's key, with `bb.release=2026.11.2` and
  `bb.iid=01494715-44ac-45d0-a107-4f7ed600676e`. The 2026-11-09 baseline
  (`2026.11.1`, `SHA256:DGAw…`, `7448afca…`) is gone.
- **One host key.** `SHA256:fFic3fm3N0kx5c8MC4SaJugl7pRusjaR70Gdr/G2WgM` is the
  value `tenant_state.initramfs_host_key` records, and a restart does not
  change it (2026.11.2 seals it to the guest on `/dev/sda2`).
- **No operator login.** `ssh -F /dev/null -o BatchMode=yes` from HQ exits 255
  (`Permission denied (publickey)`).
- **The disk is untouched.** The boot banner is "this disk is not encrypted
  yet" and nothing serves 80/443, so the panel's Disk image field is what puts
  the sealed disk and its boot chain there.
- **The provider's `fde_enabled` and `measured_release` are not the boot's
  state.** They read `true` / `2026.11.1` while the boot says the disk is
  unencrypted and `bb.release=2026.11.2`; read the serial, not the field.

### 12.6 The published release is the signed installer

Re-cut on 2026-11-11 as release `2026.11.11-5` from a fresh scratch root the
merged installer made (`docs/runbooks/update.md` §5), and published by
`./scripts/deploy.sh` from the branch that carries it. The bundle is cut from that
branch's signed pair, so the download a stranger gets is the installer the
signature covers — and the tarball carries `odile-recipes`. Measured over TLS
immediately after the deploy, and re-hashed at 2026-11-12T05:12Z, when the URL
served exactly these bytes:

```sh
$ curl -s https://odile.fyi/odile_install.py | sha256sum
fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6  -
$ sha256sum installer/odile_install.py
fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6  installer/odile_install.py
$ curl -s https://odile.fyi/release.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["artifacts"]["installer"])'
{'sha256': 'fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6', 'size': 553042, 'url': 'odile_install.py'}
$ curl -s https://odile.fyi/skills.tar.gz | tar -tzf - | grep odile-recipes
odile-recipes/SKILL.md
```

All nine names the route then served — `release.json`, `release.json.sig`,
`manifest.json`, `manifest.json.sig`, `odile_install.py`,
`odile_install.py.sig`, `odile-signing-key.pub`, `meter.py`,
`skills.tar.gz` — came back byte-identical to the `release/` of that
`2026.11.11-5` cut (`cmp` on each name), and its `release/odile_install.py` is
byte-identical to its `installer/odile_install.py`. The served manifest's
`installer_sha256` is that same digest. The tree has since cut `-8` (its own
pair, below); the URL is what a stranger downloads, and at that 2026-11-12T05:12Z
re-hash it was still `-5` (the live value is measured at the end of this section).

The installer is now the file the release names. On the fresh scratch root
this release's installer made (`installer/sim_tenant.py --reset --apply`,
22/22; run 2 reads `tenant: same` with no writes), the copy the install writes
for itself is the manifest's digest — the CLAIMS §4.6 command, as written:

```sh
$ sha256sum /var/tmp/odile-470-sim/usr/local/bin/odile-install.sh
fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6  /var/tmp/odile-470-sim/usr/local/bin/odile-install.sh
$ curl -s https://odile.fyi/manifest.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["installer_sha256"])'
fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6
```

The cut is reproducible: the manifest rebuilt from that root at the recorded
timestamp is `0bbc91a32c84…`, and `release` over it reproduces every one of the
nine published names byte for byte (`docs/runbooks/update.md` §5). The
published bundle is a function of the signed pair and the candidate root's app
layer, not of one particular scratch root.

The bundle also carries the signature and the key (`docs/runbooks/update.md`
§3), so the whole ritual — step 0 and step 1 of §12.2 — runs from the three
release URLs, with no repository:

```sh
$ curl -sO https://odile.fyi/odile_install.py
$ curl -sO https://odile.fyi/odile_install.py.sig
$ curl -sO https://odile.fyi/odile-signing-key.pub
$ sha256sum odile-signing-key.pub
13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2  odile-signing-key.pub
$ python3 odile_install.py --verify-signature --pubkey odile-signing-key.pub
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: OK (sha256 fde7a48fa2675d63b57a1e6bd6917c2fab83b1d7a9d18c34beb1854c3e9c3fa6)
```

The served `release.json` and `manifest.json` verify against the same key, and
the served manifest's `installer_sha256` is that same digest — the guide's
`--verify-signature` step now passes on bytes the release names, not on a repo
checkout that happens to be newer. Re-cutting is `docs/runbooks/update.md` §5
from a root the current installer made; **do not re-sign the installer** to
rebuild a bundle. A cut is stale the moment the installer moves: ODL-471 and
the tenant template's `reasoning_effort` (`6dfb682`) changed the bytes after
`2026.11.09-1`, ODL-332's follow-up (the self-copy at
`/usr/local/bin/odile-install.sh`) moved them again after `2026.11.11-1`,
ODL-473's `/verify` surface moved them again and cut `2026.11.11-3`,
ODL-472's `/manifest` routes and first-boot placement moved them again after
`2026.11.11-3`, and ODL-470's strict-bar help surface moved them again after
`2026.11.11-4` — `2026.11.11-5` is the cut from the head that carries every
strict-bar surface, and was what the URL served after the deploy from that
branch. The ODL-471 follow-up's refused page moved them once more after
`2026.11.11-5`, so the cut from that head is `2026.11.11-6`. The shell scale on
`/verify` and the first-visit page (ODL-243 S1b) moves them again; its first cut
on the branch was `2026.11.11-7`, taken before `main` moved and never served,
and the cut from the merged head is `2026.11.11-8`. Each cut is made from the
head that merges; the archive's installer hash is the checkout's at that moment.

The tree cut `2026.11.12-4` on that merged head: ODL-208's handoff audit,
fixed by its follow-up to read sshd's second `authorized_keys2` file and to
scan `/root`, `/home`, `/etc/odile` and `/var/lib/odile` for the boot key's
private half, moves the installer once more. The manifest is `2026.11.12-3`'s
root-built manifest with only `audit_sha256`, `installer_sha256` and
`generated_at` moved — the diff against the `-3` document is exactly those
three lines, so `-6`'s fresh-root run stays the last full rebuild.
`release/odile_install.py` is the checkout's
602,968-byte installer and `release/odile_install.py.sig` its detached
signature; `release.json` names installer `2405fd58…` (602,968 bytes) and
manifest `70887d8a…`, and both JSON signatures verify against
`installer/odile-signing-key.pub`. Measured 2026-11-13T04:51Z: the URL serves
this cut, `2026.11.12-4` (installer `2405fd58…`, 602,968 bytes; manifest
`70887d8a…`).

ODL-462 re-cuts `2026.11.12-5` on *its* merged head. Its v3.9 claims landing
re-cuts the gap 2 and gap 3 blocks of `web/verify.html`, and that page travels
inside the signed installer (`installer/embed_verify.py`), so the installer
moves from `2405fd58…` to `42ca1846…` (603,046 bytes). The manifest is the
`-4` document with only `installer_sha256` and `generated_at` moved — the
audit is still `539e205f…` and every skill row is unchanged, so the diff
against the `-4` document is exactly those two lines. `release/release.json`
names installer `42ca1846…` (603,046 bytes) and manifest
`6e6a6df3…`; `release/odile_install.py` is the checkout's installer,
`release/odile_install.py.sig` its detached signature, and both JSON
signatures verify against `installer/odile-signing-key.pub`. It is committed,
not deployed. Measured 2026-11-13T04:51Z: the URL still serves `2026.11.12-4`
(installer `2405fd58…`, 602,968 bytes; manifest `70887d8a…`); this cut
publishes when a `./scripts/deploy.sh` runs from a `main` that carries it. The release
id must not be reused; ODL-497 takes the next cut, `2026.11.13-2`, below.

ODL-497 re-pins the vendor script and re-cuts `2026.11.13-2` on the merged
head, which also carries ODL-462's v3.9 claims. The pin moves to the vendor's
2026-11-13 script (67,104 bytes, `50348fcc…`; the one change is `tar -o`,
§4b), and the merged installer — ODL-462's `/verify` page plus the new pin —
is `afdd50b6…` (603,253 bytes). The manifest is a full fresh-root build, not
a surgical rebuild: `sim_tenant.py --reset --apply` on `/var/tmp/odile-497b-rc`
ran 22/22, run 2 read `tenant: same` with no writes, and the build from that
root recorded the pinned commit `2bd378ed1b8d` beside
`hermes.install_script_sha256 50348fcc…` and installer digest — `b48549e8…`
(50,043 bytes, 48 skills). `release/release.json` names installer `afdd50b6…`
(603,253 bytes) and manifest `b48549e8…`; `release/odile_install.py` and its
`.sig` are the checkout's pair, and both JSON signatures verify against
`installer/odile-signing-key.pub`. A second cut into a scratch directory
reproduced all nine names byte for byte. It is committed, not deployed.
Measured 2026-11-13T05:48Z, the URL serves `2026.11.12-4` (installer
`2405fd58…`, 602,968 bytes; manifest `70887d8a…`), the deployed pair, one cut
behind `main`'s `2026.11.12-5` (installer `42ca1846…`, 603,046 bytes; manifest
`6e6a6df3…`); the next `./scripts/deploy.sh` from a `main` that carries this merge
publishes `2026.11.13-2`. ODL-496 takes the next cut, `2026.11.13-3`, below;
the ODL-215 follow-up then cuts `2026.11.13-4`.

ODL-496 re-cuts the tenant's own standing rules and cuts `2026.11.13-3` on the
merged head. `templates/tenant-agents.md` is installed as `$HOME/AGENTS.md`,
and its reboot answer was still the v3.7 row that v3.9 cut ("The machine waits
for its owner. Your key gets you in, and your passphrase unlocks the disk.");
it now quotes A5 and A4's no-passphrase sentence verbatim from
`docs/CLAIMS.md` — "After a reboot, it starts itself. The seal is the key." and
"There is no passphrase to type." The file travels inside the installer, so
`installer/embed_tenant.py` re-embedded it (`TENANT_AGENTS_SHA256 0df62439…`
→ `9c28c1fe…`), the installer was re-signed (`04ca5137…`, 603,247 bytes) and
the release re-cut from a fresh scratch root the merged installer made
(`sim_tenant.py --reset --apply` on `/var/tmp/odile-496-cand`, 22/22; run 2 read
`tenant: same` with no writes). The manifest is the `-13-2` document with only
`installer_sha256` and `generated_at` moved — `ade1a766…` (50,043 bytes, 48
skills, audit `539e205f…`); `manifest.py diff` against the committed `-13-2`
document prints that one line. `release/release.json` names installer
`04ca5137…` (603,247 bytes) and manifest `ade1a766…`; `release/odile_install.py`
and its `.sig` are the checkout's pair, and both JSON signatures verify against
`installer/odile-signing-key.pub`. On that fresh boot `$HOME/AGENTS.md` is
byte-identical to `templates/tenant-agents.md` (`cmp` exit 0), and the tenant
agent's answer to "How do I get back in after a reboot?" was "After a reboot,
it starts itself. The seal is the key. There is no passphrase to type." A
second fresh root installed from the release copies (`/var/tmp/odile-496-rel`)
ran 22/22, run 2 `tenant: same`. It is committed, not deployed. Measured
2026-11-13T07:57:53Z, the URL serves `2026.11.12-4` (installer `2405fd58…`,
602,968 bytes; manifest `70887d8a…`); the next `./scripts/deploy.sh` from a `main` that
carries this merge publishes `2026.11.13-3`. The release id must not be reused;
the ODL-215 follow-up takes the next cut, `2026.11.13-4`, below.

```sh
$ date -u +%Y-%m-%dT%H:%M:%SZ
2026-11-13T05:48:32Z
$ curl -fsSL https://odile.fyi/release.json | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["release"],d["generated_at"],d["manifest"]["sha256"],d["artifacts"]["installer"]["sha256"],d["artifacts"]["installer"]["size"])'
2026.11.12-4 2026-11-12T23:43:26Z 70887d8a3716e5229e1ac552a0aadfa602f0f232325a1f91e9d5ada2ec4ab04a 2405fd5830f4adb2a5af3de5a9a4577c6c66c00c002766f3b67f000e33826123 602968
$ curl -fsSL https://odile.fyi/odile_install.py | sha256sum
2405fd5830f4adb2a5af3de5a9a4577c6c66c00c002766f3b67f000e33826123  -
$ curl -fsSL https://odile.fyi/manifest.json | sha256sum
70887d8a3716e5229e1ac552a0aadfa602f0f232325a1f91e9d5ada2ec4ab04a  -
```

A first boot from this cut is proved by running the **release copies** through
the same harness on a second fresh root (`/var/tmp/odile-497b-rel`): 22/22,
run 2 `tenant: same`; its run 1 log prints `install.sh 67104 bytes, sha256
50348fcc95e9… matches the pin`, its Hermes stamp names `2bd378ed1b8d`, and the
log carries no pin refusal. `docs/runbooks/update.md` §5 carries the full cut
transcript.

This tree cuts `2026.11.13-4` on the merged head, which carries ODL-497's
vendor pin, ODL-496's tenant standing rules and the ODL-215 follow-up's backup
placement: the installer embeds `scripts/backup.py`, places it at
`/usr/local/lib/odile/backup.py` (0755 root), writes
`odile-backup-tenant.service` and `.timer`, enables the timer on a tenant, and
writes the heartbeat URL the receiver answers (`https://odile.fyi/heartbeat`).
The installer moves from `04ca5137…` (603,247 bytes) to `8ab356cf…` (654,180
bytes). The manifest is the `2026.11.13-3` document with only
`installer_sha256` and `generated_at` moved — `b5730dae…` (50,043 bytes, 48
skills, audit `539e205f…`); a plain `diff` against the committed `-3` document
prints exactly those two lines, so the app layer is the `-3` build's.
`75a21aa` then removed the three live addresses from the tree and re-signed the
same release in place: the `-4` pair `main` carries is installer `b8f803c6…`
(654,180 bytes) and manifest `70579326…`, and `release/release.json` names those
two. `release/odile_install.py` is the checkout's installer,
`release/odile_install.py.sig` its detached signature, and both JSON signatures
verify against `installer/odile-signing-key.pub`. A second cut into a scratch
directory reproduced all nine names byte for byte. It is committed, not
deployed. Measured 2026-11-13T12:10Z: the URL still serves `2026.11.12-4`
(installer `2405fd58…`, 602,968 bytes; manifest `70887d8a…`); this cut
publishes when a `./scripts/deploy.sh` runs from a `main` that carries it. The release
id must not be reused: ODL-514 took `2026.11.13-5` on its own branch and
ODL-504 re-cuts `2026.11.13-6` on top of this pair, below. A first boot
from this cut is proved on a fresh QEMU bench guest in
`docs/runbooks/backup.md` §2.1: the release installer placed the program and
both units, `systemctl is-enabled odile-backup-tenant.timer` printed `enabled`,
one unit run wrote `/var/lib/odile/backup.json`, and the production heartbeat
route accepted the post.

This tree re-cuts `2026.11.13-6` on the merged head that carries ODL-215's
backup placement, `main`'s re-signed `-4` pair and ODL-504's website icon.
ODL-504 puts the icon links on every page under `web/`, `/verify` and the
first-visit page included, and those two pages travel inside the signed
installer: `installer/embed_verify.py` and `installer/embed_first_visit.py`
re-embedded them (`VERIFY_PAGE_SHA256 8814faea…` → `0d16c494…`,
`FIRST_VISIT_PAGE_SHA256 f8718ea4…` → `4d7c4960…`) and the merged installer was
re-signed. It moves from `b8f803c6…` (654,180 bytes) to `ef559548…` (654,258
bytes). The manifest is the re-signed `-4` document with only
`installer_sha256` and `generated_at` moved — `881bc481…` (50,043 bytes, 48
skills, audit `539e205f…`); `scripts/manifest.py diff` against the committed
`-4` document prints exactly those two lines. `release/release.json` names
installer `ef559548…` (654,258 bytes) and manifest `881bc481…`;
`release/odile_install.py` is the checkout's installer,
`release/odile_install.py.sig` its detached signature, and both JSON signatures
verify against `installer/odile-signing-key.pub`. The cut came from a scratch
root the merged installer made (`sim_tenant.py --reset --apply` on
`/var/tmp/odile-504c-cand`, 22/22; run 2 read `tenant: same`), with the manifest
built at 2026-11-13T19:48:29Z. The vendor's `install.sh` moved after ODL-497's
pin (the URL served 68,015 bytes, `c73dad4d…`, at cut time), so that run fed the
installer the pinned 67,104-byte `50348fcc…` copy kept on HQ; the installer's
own pin check still ran and `hermes.install_script_sha256` is unchanged. It is
committed, not deployed. Measured 2026-11-13T19:52Z, the URL serves ODL-514's
`2026.11.13-5` (installer `6bcb82eb…`, 664,069 bytes; manifest `f4a7ddfd…`), so
the next `./scripts/deploy.sh` from a `main` that carries this merge publishes `-6`. The
branch's first cut of this head was `2026.11.13-5` (`e943d11a…`) before `main`
moved; ODL-514 took and deployed that id, so it must not be reused and the next
cut after `-6` is `-7` or later. ODL-514 took and deployed `-7`; the next cut
after it is `-8` or later, and this card cuts `2026.11.14-3` below because
`-8` and `-9` are carried by open branches and `2026.11.14-2` was taken and
deployed by t_9c2d31f1's HQ `/verify` cut.

**The `2026.11.13-7` cut (ODL-514's rework).** This tree merges `main`'s `-6`
head into the seed-key split and cuts `-7`. The installer moves from
`ef559548…` (654,258 bytes) to `6881403b…` (664,147 bytes) because it now walks
the seed certificate: the release key certifies the seed key a seed carries, and
the body is verified against that certified key (pre-ODL-514 seeds with no
certificate still verify against the release key). The first boot in the image
walks the same chain (`deploy/image/odile-firstboot.py`), and the image bakes
the retired key's public half beside the current one for the release that moves
between them. The manifest is the `-6` document with only `installer_sha256` and
`generated_at` moved — `e23ce99a…` (50,043 bytes, 48 skills, audit
`539e205f…`); `diff` against the committed `-6` document prints exactly those
two lines. `release/release.json` names installer `6881403b…` (664,147 bytes)
and manifest `e23ce99a…`; `release/odile_install.py` is the checkout's
installer and `release/odile_install.py.sig` its detached signature; both JSON
signatures verify against `installer/odile-signing-key.pub`. The seed
certificate `deploy/seed/seed-key.crt` and the seed public key
`deploy/seed/seed-key.pub` are unchanged and still verify against that key. The
cut was made at 2026-11-14T01:41:33Z. It is deployed: measured
2026-11-14T02:21:43Z, `https://odile.fyi/release.json` serves `2026.11.13-7`
and `https://odile.fyi/odile_install.py` hashes to `6881403b…`; the deploy
from this head (which contains `main` `37372d4`) printed the guard line and
restarted `odile-seed` on the new credential path.

**The `2026.11.14-1` cut (t_e237e261, the meter removal).** The installer no
longer carries or installs an inference meter: its embedded meter, unit, user
and `--meter-port` are gone; the seed's per-user NEAR key is written to
`/etc/odile/key.env` (0600 root) and `odile-agent.service` reads it through
`EnvironmentFile=`; the tenant config is `provider: custom` at
`https://cloud-api.near.ai/v1` with one `custom_providers` row named `Near AI`.
The installer moves from `6881403b…` (664,147 bytes) to `f211738c…` (616,222
bytes); the manifest is the `-7` document with `meter_sha256` removed,
`installer_sha256` and `generated_at` moved and the `odile-home` skill hash
replaced (the one skill the installer writes changed); the skills tarball is
`-7`'s bytes with that one canonical file replaced (`09be3cd1…`, 851,865
bytes), and `release/release.json` no longer lists a meter artifact
(`8f14c641…`, manifest `381de4e6…`). Both JSON signatures verify against
`installer/odile-signing-key.pub`. The cut is surgical because the upstream
Hermes `install.sh` moved today (68,015 bytes, `c73dad4d…`, against the pinned
50,348 bytes, `50348fcc…`), so no root was rebuilt; only the installer hash and
the canonical `odile-home` skill moved. It is **committed, not deployed**:
`https://odile.fyi/release.json` still serves `2026.11.13-7` until the next
`./scripts/deploy.sh` from a `main` that carries this merge.

**The `2026.11.14-3` cut (the second vendor re-pin).** This tree merges
`main`'s meter-free `0a4b726` head (`2026.11.14-1`, t_e237e261) into the pin
change and cuts `2026.11.14-3`. `-1` was a surgical cut that left the old pin
in place because the upstream script had moved, so a fresh install still
refused; this cut rebuilds from a fresh root and moves the pin. The installer's
pin moves from `50348fcc…` (67,104 bytes) to `c73dad4d…` (68,015 bytes);
against the 2026-11-13 script the whole diff is git-location hygiene —
`drop_git_location_env` in `stage_repository`/`stage_complete` and a
`GIT_CEILING_DIRECTORIES` fence on the broken-`.git` probe (#146032; §4b) —
with no new command, URL, `eval` or privilege. The re-signed installer is
`fd405391…` (616,445 bytes: t_e237e261's meter-free installer plus the pin).
The manifest is a full fresh-root build: `sim_tenant.py --reset --apply` on
`/var/tmp/odile-t_19642a84-rc2` fetched `install.sh 68015 bytes, sha256
c73dad4d… matches the pin`, ran 24/24 (the meter-free harness replaced the
meter assertion with three per-user-key checks), and run 2 read `tenant: same`
with no writes. `scripts/manifest.py diff` against the committed `-1` document
prints exactly two lines — `hermes.install_script_sha256` and
`installer_sha256`; the document is `d0f35d7b…` (49,957 bytes, 48 skills,
audit `539e205f…`). `release/release.json` names installer `fd405391…`
(616,445 bytes) and manifest `d0f35d7b…`; `release/odile_install.py` and its
`.sig` are the checkout's pair, and both JSON signatures verify against
`installer/odile-signing-key.pub`. A second cut into a scratch directory
reproduced all eight names byte for byte. It is committed, not deployed.
Measured 2026-11-14T07:58Z, the URL serves `2026.11.14-2` (t_9c2d31f1's HQ
`/verify` cut, installer `bac5e058…`, 616,145 bytes; manifest `0bcc735d…`),
which still pins `50348fcc…`; the next `./scripts/deploy.sh` from a `main` that
carries this merge publishes `2026.11.14-3` — except that `-4` below superseded
it before any deploy. The id is the next free one:
`-7` and `-2` are deployed, `-8` and `-9` are carried by open branches, and
this cut's `generated_at` (2026-11-14T07:57:20Z) is later than every live cut,
so `odile-update` orders it after them.

**The `2026.11.14-4` cut (t_9c2d31f1's `/verify` re-embed on the vendor
re-pin).** HQ's `/verify` page still published the retired demo-reset note; the
demo moved to the tenant at ODL-503 and `docs/CLAIMS.md` v3.8b says "There is
no nightly reset", so `web/verify.html` drops the note. The page travels inside
the signed installer, so this branch re-embedded it on the merged head that
carries `-3` (`installer/embed_verify.py`; page pin `8b1a3198…`, the same page
`-2` carried) — the merged installer is `fc723909…` (616,368 bytes: `-3`'s
vendor pin plus the page block). The manifest is `-3`'s document with only
`installer_sha256` and `generated_at` moved — `fcf0bc61…`; `diff` against the
committed `-3` document prints exactly those two lines, so the vendor pin
`c73dad4d…`, the skills artifact and the meter-free rows are unchanged.
`release/release.json` names installer `fc723909…` (616,368 bytes) and manifest
`fcf0bc61…`; `release/odile_install.py` is the checkout's installer and
`release/odile_install.py.sig` its detached signature; both JSON signatures
verify against `installer/odile-signing-key.pub`. The cut was made at
2026-11-14T09:32:15Z. It is deployed: measured 2026-11-14T09:48Z,
`https://odile.fyi/release.json` serves `2026.11.14-4`,
`https://odile.fyi/odile_install.py` hashes to `fc723909…` (616,368 bytes), and
HQ's `/verify` carries no "resets daily".

**The `2026.11.14-6` cut (t_781fc5cb's demo-lede re-embed).** HQ's `/verify`
demo block still said the demo was "not a tenant machine" after ODL-503 moved
the demo onto Odile's tenant machine. `web/verify.html` now quotes the v3.8b
row verbatim ("This is Odile's tenant machine: one shared workspace on our
measured AMD SEV-SNP machine. Odile holds this machine's boot key and can log
in.") and its two back links go to `https://demo.odile.fyi/login` — Savio's
2026-11-14 entry surface; `/judge` retires to a 301 on ODL-901. The page
travels inside the signed installer, so this branch re-embedded it
(`installer/embed_verify.py`; page pin `bf4dda17…`) on the head that carries
`-4`'s self-test fix (`6b42f8ef…`). The merged installer is `49f90a3c…`
(616,403 bytes). The manifest is `-4`'s document with `installer_sha256` moved
and `generated_at` set to 2026-11-14T15:12:51Z — `f6dea119…`;
`scripts/manifest.py diff` against main's document prints only
`installer_sha256` (the tool ignores `generated_at` by design), so the vendor
pin `c73dad4d…`, the skills artifact and the meter-free rows are unchanged.
`release/release.json` names installer `49f90a3c…` (616,403 bytes) and manifest
`f6dea119…`; `release/odile_install.py` is the checkout's installer and
`release/odile_install.py.sig` its detached signature; both JSON signatures
verify against `installer/odile-signing-key.pub`. The cut was made at
2026-11-14T15:12:51Z. It is committed, not deployed: measured
2026-11-14T16:40Z, `https://odile.fyi/release.json` still serves
`2026.11.14-4` (installer `6b42f8ef…`, 616,370 bytes, manifest
`65ac178c…`) and `https://odile.fyi/verify` still carries the old sentence; the next
`./deploy.sh` from a `main` that carries this merge publishes `-6`. `-5` is
carried by the ODL-505 icon branch (`legacy/wt505`), so `-6` is the next free
id.

**The `2026.11.14-7` cut (ODL-521, the image's sign-in).** This tree merges
`main`'s `-6` demo-lede cut into ODL-521's sign-in slice and cuts `-7` on the
merged head. The installer carries both: the published image's `.env` holds a
discarded scrypt hash behind `# odile-signin-placeholder: 1`, the first boot
leaves it alone, and `ensure_env(first_visit=True)` rewrites the hash on every
boot until the first-visit page records `signin_set_at`. The merged installer
is `ae2c839d…` (617,862 bytes); `installer/embed_verify.py`'s new page pin
`bf4dda17…` and the sign-in rule travel in the same bytes. The manifest is the
`-6` document with only `installer_sha256` moved — `4caad797…`; its
`generated_at` stays `2026-11-14T15:12:51Z`, the `-6` cut's value. The vendor
pin `c73dad4d…`, the skills artifact `09be3cd1…`
(851,865 bytes, the canonical `<home>/workspace` cut) and the meter-free rows
are unchanged. `release/release.json` names installer `ae2c839d…` and manifest
`4caad797…` (`822ce724…`). Both JSON signatures verify against
`installer/odile-signing-key.pub`, and `tools/recut_release.py --check` prints
`ok` for the installer, its release copy, the manifest, the release document
and the pin's hook (`949adeb2…`). The branch's pre-merge cut was
`2026.11.14-5` (installer `10a38b68…`), superseded here because `-6` landed on
`main` first. It is **committed, not deployed**: measured 2026-11-14T20:20Z,
`https://odile.fyi/release.json` serves `2026.11.14-6` (installer `49f90a3c…`,
616,403 bytes; manifest `f6dea119…`), byte-identical to
`/opt/odile/release/release.json` (mtime 2026-11-14T17:20:27Z); the next
`./deploy.sh` from a `main` that carries this merge publishes `-7`.
**The `2026.11.14-8` cut (ODL-505, ported onto the one-root tree and re-cut at the merged head).** The
repository moved to the one-root public tree while this card was in review, so
`wt/t_0017a22c` was ported onto that tree's `main`: the diff of the legacy
branch against legacy `main` `52141b9`, with `install.md` re-applied on the
scrubbed base (the branch copy carried a real demo-host address the public tree
does not) and the `docs/ops` evidence kept on disk only. The five reviewed icon
files travel inside the signed installer, base64 and each pinned by its
sha256 (`8f5f9976…`, `28bedf61…`, `623f75f5…`, `35df8e7b…`, `dd5386a9…`), and
`ensure_first_visit` writes them to `/usr/local/lib/odile/icons` (0644 root,
`same` on a re-run); the page server answers the five site paths with
`image/x-icon` or `image/png` and the year-long immutable cache, HEAD with no
body, a missing file as a 404 and no path outside its five-entry table. Caddy
splices the five exact routes only on a machine that has the page server. The
Webapp's tab is Odile's too: `ensure_webapp_brand` copies `odile-favicon.ico`
and `odile-apple-touch-icon.png` into the built bundle and repoints the shell's
three tab links, strip-then-write, so a second run prints `same`; the vendor's
`apple-touch-icon.png` is untouched, and `deploy/image/odile-webapp-brand.py`
carries all three splices (name, ODL-500 chrome, tab), so a rebuild is repaired
on the next run.

The first cut on this head was `730278bb…` at `547b4fc`; after it, `main` took
ODL-521's `-7` (`ae2c839d…`, the image's sign-in) and ODL-503-chrome
(`7ef4175`), so the branch merged `main` at `7ef4175` — 12 conflicts: the
runbook, the four signatures, the manifest and the release document by design;
the chrome add/adds resolved to `main`'s newer files; this card's tab tests
unioned into `main`'s test file — and the pair was re-cut on the merged head.
This is a fresh-root cut: both embedded pages were re-cut on this head —
`web/verify.html` is t_781fc5cb's demo lede (`bf4dda17…`) and
`web/first-visit.html` is ODL-504's page (`4d7c4960…`) — and the root is
`/var/tmp/odile-505-port/root`, provisioned by this installer with
`--first-visit --first-visit-port 9371`: run 1 exited 0 in 3m39s
(`tenant: provisioned`, installer `0c53a722…`) after `install.sh 68015 bytes,
sha256 c73dad4d… matches the pin`. Run 2 rewrote only ODL-521's placeholder
sign-in hash — `rewrite …/.env (the sign-in hash is a placeholder until first
visit)`, by design until the page records `signin_set_at` — while everything
this cut owns read `same` (the five icons, `first_visit.py`,
`first-visit.html`, `verify.html`, and `Webapp brand (…, 2 icon files)`).
After the first-visit page set the sign-in (POST 200, `signin_set_at`
2026-11-14T22:48:47Z), a further run read `tenant: same` with 0 write lines,
so the installer is idempotent on both sides of the visit.

The root holds `usr/local/lib/odile/{first_visit.py, first-visit.html,
verify.html, icons/…}` and `/usr/local/bin/odile-audit`, and the page server it
started answers the five icon paths 200 with their types, the immutable cache
and a body equal to `web/<name>`; HEAD is 200 with `Content-Length` and no
body, and `/nope.png` is 404 `no-store`. `scripts/manifest.py build --root
/var/tmp/odile-505-port/root --user odile505p --audit
…/usr/local/bin/odile-audit` produced `3a532eff…` (49,957 bytes, 48 skills, 9
packages, audit `539e205f…`); `scripts/manifest.py diff` against `main`'s `-7`
document prints exactly one changed row, `installer_sha256` (`ae2c839d…` →
`0c53a722…`; the tool ignores `generated_at` by design), so the vendor pin
`c73dad4d…`, the skills artifact and the meter-free rows are unchanged. The
installer is `0c53a722…` (1,356,516 bytes: this card's icon set, routes,
`--icons` and tab splice, ODL-521's first-visit sign-in rule and ODL-503's
chrome in the same bytes); `release/odile_install.py` is the same bytes;
`release/release.json` names installer `0c53a722…` and manifest `3a532eff…`
(`3703a3dc…`), and all four signatures verify against
`installer/odile-signing-key.pub`. The id is `-8`: `-5` was cut twice (this
card on the replaced tree at 14:49Z and odl/ODL-521 here at 15:21Z), `-6` is
t_781fc5cb's and on `main`, and `-7` is odl/ODL-521's — on `main`; it became the live cut after this
measurement (§12.1); the live cut at this cut's own measurement (2026-11-14T22:50Z) was
`2026.11.14-6` (`49f90a3c…`, 616,403 bytes, manifest `f6dea119…`), and the
next deploy publishes this cut. After the cut, `main` took t_99262fa2's type
re-cut (merged `d9ff00f`); the branch merged it at `573641b` — `BRAND.md`'s
change log was the only conflict, both 2026-11-14 rows kept, and
`deploy/demo-host/login.html` auto-merged to the sibling's type roles plus
this card's three icon links. No embedded page or tenant-bundle file is in
that diff, so the installer is unchanged at `0c53a722…` and the pair above
is the cut; the URL served `2026.11.14-7` at 2026-11-15T01:07Z. `make check`
is green at the merged head: 1,457 tests, `--self-test` PASS, secret
scan PASS (307 files, 8,665,478 bytes), claims lint 19 files / 13
phrases, brand lint 18 surfaces / 21 colours. It is committed, not deployed.

**The `2026.11.15-1` cut (t_ae833f3f, the tenant pages' type, merged onto `-8`).**
ODL-503 moved public prose onto the platform text serif but left the two tenant
pages and the skin on Cormorant: they ship byte-embedded in the signed
installer, so that card deferred them. This cut re-embeds `web/verify.html`
(page pin `00552a5c…`, 44,882 bytes) and `web/first-visit.html` (`810a596d…`,
41,485 bytes) with the roles BRAND.md §Typography names — 18 px / 1.6 prose,
16 px / 1.6 notes, Cormorant only on the wordmark and h1/h2/h3 — and re-cuts
`templates/skin.yaml` so its headings name the display face while body prose
stays the bundle's UI sans (4,978 bytes, sha `51c30f46…`, byte-identical to the
`SKIN_YAML` the self-test compares). `main` moved to `fcc87b2` (`-8`, ODL-505's
icon set and page server) while the branch was in review, so the branch merged
it first: `installer/odile_install.py` auto-merged keeping both sides, the
`install.md` conflict's three hunks were resolved by hand with both sides kept
and the numbers re-derived, and `installer/embed_verify.py` +
`installer/embed_first_visit.py` ran on the merged installer — the five icon
files, the five tenant routes, the Webapp's three tab links and
`installer/first_visit.py` (`16f820b4…`) are `-8`'s, unchanged. The merged
installer is `13863f6c…` (1,356,641 bytes); `--self-test` PASS and
`--verify-signature` OK; a one-byte edit reads `b462ab8b…` (1,356,642 bytes)
and `signature: BAD`, exit 3. `release/manifest.json` is the `-8` document
(the fresh-root build from ODL-505's install, `generated_at`
2026-11-14T22:50:20Z) with only `installer_sha256` moved — `4d0d5a2f…`:
`scripts/manifest.py diff` prints that one line, and the vendor pin
`c73dad4d…`, the skills artifact `09be3cd1…` and the meter-free rows are
unchanged. `release/release.json` names release `2026.11.15-1` at
`2026-11-15T02:50:19Z`, installer `13863f6c…` and manifest `4d0d5a2f…`
(`cb90d62e…`). `tools/recut_release.py --check` prints `ok` for the installer,
its release copy, both JSON documents and the pin's hook. The id was free at
cut time: `2026.11.15-1` was carried by this branch only and the live cut was
`2026.11.14-8`. It is committed, not deployed: measured 2026-11-15T02:52Z,
`https://odile.fyi/release.json` serves `2026.11.14-8` (installer `0c53a722…`,
1,356,516 bytes; manifest `3a532eff…`), and the next `./deploy.sh` from a
`main` that carries this merge publishes `2026.11.15-1`.

**The `2026.11.15-2` cut (ODL-474's v3.10 landing, on the ODL-505 and
t_ae833f3f head).** The v3.10 landing was built on the legacy history
(`4896ddb`, base `52141b9`); the Chief of Staff ported it as `05887d6` onto
the public `main` `55ec2c1`, and this branch merged `main`'s `7ef4175` head
(ODL-503's Webapp chrome, `-7`, the demo verifier-command port, the v3.9f
`/verify` page), then the type-role re-cut `d9ff00f`, the README rows
`ae77466`, ODL-505's `-8` (`fcc87b2`: the five icons, the five tenant routes
and the icon-aware first-visit page server) and finally t_ae833f3f's
`2026.11.15-1` branch (`d927239`: the two embedded tenant pages and the skin
re-cut onto BRAND.md's type roles; its own record is the paragraph above).
All five embed tools re-ran on the merged sources: the tenant bundle
(`odile-help` source `b726ca8c…`), the backup (`d9c4278a…`), the support
program (`0460f6ea…`), the first-visit page (`810a596d…`, 41,485 bytes) with
its five icons (`8f5f9976…`, `28bedf61…`, `623f75f5…`, `35df8e7b…`,
`dd5386a9…`), and the `/verify` page (`00552a5c…`, 44,882 bytes). The
installer is `7900e62d…` (1,413,180 bytes), up from `main`'s `-8` installer
`0c53a722…` (1,356,516 bytes): ODL-521's sign-in rule, ODL-505's icons and
routes, t_ae833f3f's page type, and this card's support block and v3.10 skill
are all in the bytes. The manifest was built from
`/var/tmp/odile-474-r6b-root`, the fresh scratch root this installer itself
made: `sim_tenant.py --reset --apply` ran 24/24, run 1 exited 0 in 4m14s,
run 2 read `tenant: same` with 0 writes, and run 1 printed `install.sh 68015
bytes, sha256 c73dad4d… matches the pin`. That root carries
`/usr/local/sbin/odile-support` (0755, 51,565 bytes, `0460f6ea…`) and
`/usr/local/bin/odile-diag` linking to it, so the A10 answer's two commands
exist on a fresh tenant; the installer's own `ensure_verify_surface` then wrote
the `/verify` page and the three programs (`c85b4c37…`, `7cff6f47…`,
`539e205f…`) on the same root before the manifest was built. The manifest is
`270f462a…` (49,957 bytes, 48 skills, audit `539e205f…`);
`scripts/manifest.py diff` against `-1`'s document prints exactly
`installer_sha256` and the `odile-help` row (`b5184e2f…` → `960f61ae…`) — the
tool ignores `generated_at`, which is 2026-11-15T03:45:00Z. The skills tarball
is `9d82653f…` (851,945 bytes). `release/release.json` (`33b7b1c8…`) names
installer `7900e62d…` and manifest `270f462a…`; `release/odile_install.py` is
the checkout's installer and `release/odile_install.py.sig` its detached
signature, and both JSON signatures verify against
`installer/odile-signing-key.pub`; `tools/recut_release.py --check` prints
`ok` for the installer, its release copy and both documents. A second cut into
`/var/tmp/odl474-r6/again2` reproduced all eight names byte for byte. It is
committed, not deployed: measured 2026-11-15T03:44Z,
`https://odile.fyi/release.json` serves the deployed `2026.11.14-8`
(installer `0c53a722…`, 1,356,516 bytes; manifest `3a532eff…`), and the next
`./deploy.sh` from a `main` that carries this merge publishes `-2`. The
release id must not be reused: `-8` is `main`'s ODL-505 cut and
`2026.11.15-1` is on this branch's ancestry (t_ae833f3f's cut, generated
2026-11-15T02:50:19Z), so `-2` was the next free id at
2026-11-15T03:45:00Z, later than every cut by `generated_at`.

**The `2026.11.15-3` cut (ODL-522, the session secret is the machine's, re-cut
at the merged head).** While this card was in review `main` took ODL-505's
`-8` and t_ae833f3f's `-1`, so the branch merged `main` `842006b` — the
installer/release conflicts resolved by taking `main`'s side whole, then
`installer/embed_first_visit.py` re-embedded the merged
`installer/first_visit.py` (`d1c761f0…`: ODL-505's five icons, t_ae833f3f's
page re-cut and this card's `SECRET_KEY` + `write_env_hash` refusal), the
installer was re-signed and `tools/recut_release.py` re-cut the chain after
demoting the conflicting id. The installer is `e0cec88a…` (1,357,306 bytes);
`release/odile_install.py` is the same bytes; `release/manifest.json` is the
merged head's fresh-root document with `installer_sha256` re-derived
(`4f0e3ef9…`); `release/release.json` is `d132f7c7…` and names the `-3` cut.
The id is `2026.11.15-3`: `-8` is ODL-505's, `-1` is `main`'s type re-cut and
`2026.11.15-2` is port/odl-474's open cut; the live cut at this cut's
measurement (2026-11-15T02:52Z) was `2026.11.14-8`. `--self-test` PASSes and
`--verify-signature` prints OK; the image build at `a651208` carries the
earlier `bd3c8963…` pair (image.md §13.9 records that image's boot), and the
per-machine secret is unchanged by this re-cut. It is committed, not deployed.

**The `2026.11.15-4` cut (ODL-474's v3.10 landing, re-cut at the ODL-522
head).** While this card was in review for the round-6 docstring fix, `main`
moved again: `ef0bc27` merged ODL-522 (`-3`, installer `e0cec88a…`) and
changed an installer input this card embeds (`installer/first_visit.py`
`d1c761f0…`, the per-machine session secret). The branch merged `main`
`ef0bc27` — the installer/release conflicts resolved by taking `main`'s side
whole — then all five embed tools re-ran on the merged sources and the
installer was re-signed and re-cut. **The `2026.11.15-4` cut, in full.** The
branch merged `main` `ef0bc27` — `installer/odile_install.py` auto-merged
keeping both sides (ODL-522's `SECRET_KEY` + `write_env_hash` refusal and this
card's support block and v3.10 skill), the installer/release conflicts resolved
by taking `main`'s side whole — then all five embed tools re-ran on the merged
sources: the tenant bundle (`odile-help` source `b726ca8c…`), the backup
(`d9c4278a…`), the support program (`0460f6ea…`), the first-visit page
(`810a596d…`, 41,485 bytes) with its five icons (`8f5f9976…`, `28bedf61…`,
`623f75f5…`, `35df8e7b…`, `dd5386a9…`), and the `/verify` page (`00552a5c…`,
44,882 bytes). The installer is `4e41122e…` (1,413,845 bytes); `--self-test`
PASS and `--verify-signature` OK; a one-byte edit reads `e52aa955…`
(1,413,846 bytes) and `signature: BAD`, exit 3. The manifest was built from
`/var/tmp/odile-474-r7-root`, the fresh scratch root this installer itself
made: `sim_tenant.py --reset --apply` ran 24/24 (run 1 exited 0 in 7m50s under
a loaded host; run 2 read `tenant: same` with 0 writes); the root carries
`/usr/local/sbin/odile-support` (0755, 51,565 bytes, `0460f6ea…`) and
`/usr/local/bin/odile-diag` linking to it. The installer's own
`ensure_verify_surface` then wrote the `/verify` page and the three programs
(`c85b4c37…`, `7cff6f47…`, `539e205f…`) on the same root before the manifest
was built. The manifest is `e933b541…` (49,957 bytes, 48 skills, audit
`539e205f…`); `scripts/manifest.py diff` against `-3`'s document prints
exactly `installer_sha256` and the `odile-help` row (`b5184e2f…` →
`960f61ae…`). The skills tarball is `9d82653f…` (851,945 bytes).
`release/release.json` (`6921e884…`) names release `2026.11.15-4` at
`2026-11-15T06:20:00Z`, installer `4e41122e…` and manifest `e933b541…`;
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents; a second cut into `/var/tmp/odile-474-r7/again`
reproduced all eight names byte for byte. It is committed, not deployed:
measured 2026-11-15T06:12Z, `https://odile.fyi/release.json` serves the
deployed `2026.11.14-8` (installer `0c53a722…`, 1,356,516 bytes; manifest
`3a532eff…`), and the next `./deploy.sh` from a `main` that carries this merge
publishes `-4`. The id ledger: `-8` is ODL-505's, `2026.11.15-1` is
t_ae833f3f's type re-cut, `-2` was this branch's earlier open cut (demoted,
not reused), and `-3` is ODL-522's; `-4` is later than every cut by
`generated_at`.

**The `2026.11.15-6` cut (t_afb081be's support re-embed).** The support
program's session wrapper wrote `event=start` before it installed its
SIGTERM/SIGHUP/SIGINT handlers, so a signal that landed while the shell was
being forked killed it with no `event=end` (reproduced in a loaded `make check`
and again on a load gate on `main` at 08:36Z, where the log held only the start
line). The fix blocks the three signals before the start line, installs the
handlers, starts the shell and only then unblocks, with the child's mask
restored before exec. `installer/embed_support.py` re-embedded the program
(`f0411894…`, 53,769 bytes) and the installer was re-signed; the release was
re-cut surgically — `release/manifest.json` is `-4`'s fresh-root document
whose only move is `installer_sha256` (`4e41122e…` → `e8a33d47…`), so no root
rebuild is claimed, and the skills artifact and the `539e205f…` audit row are
unchanged. Installer `e8a33d47…` (1,416,049 bytes), manifest `92d3f747…`
(49,957 bytes), `--self-test` PASS, `--verify-signature` OK,
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents; `release/release.json` (`5f15ee0f…`) names
`2026.11.15-6` at `2026-11-15T09:15:00Z`. It is committed, not deployed:
measured 2026-11-15T09:15Z, the URL served the deployed `2026.11.14-8`
(installer `0c53a722…`, 1,356,516 bytes; manifest `3a532eff…`). The id
ledger: `-8` is ODL-505's, `2026.11.15-1` is
t_ae833f3f's, `-4` is ODL-474's, `-5` is t_ab95ec2a's open cut, and `-6` is
later than every cut by `generated_at`.

**The `2026.11.15-8` cut (t_d95b8c13's boot-install fix, before the merge with
t_2efbd6e3).** The branch cut `2026.11.15-8` at `6a98879` (the boot release
install left the tenant one boot away from `400 Invalid Host header`).
The installer moved from `e8a33d47…` (1,416,049 bytes) to `3cbbaae2…`
(1,419,888 bytes): a `dashboard:` managed block whose `public_url` is the same
host as `webapp.public_url` — declared beside the key the Webapp actually
reads, with the template comment stating the measured truth that the dashboard
key is not its fallback; an `ensure_systemd_services` that starts the agent
even when the optional `odile-access-report` oneshot fails, and restarts it
when any file the gateway reads at start changed; `--self-test` assertions for
both blocks and for the five-block upgrade; a `login_table` row that asserts
the four session cookies the sign-in sets (`__Host-` over HTTPS, bare over the
simulation's HTTP); and the boot half's `--i-have-copied-it` and
`ODILE_RELEASE_PUBLIC_URL`. `release/manifest.json` is `-6`'s fresh-root
document whose only move is `installer_sha256` (`e8a33d47…` → `3cbbaae2…`), so
no root rebuild is claimed; the skills artifact (`9d82653f…`, 851,945 bytes)
and the `539e205f…` audit row are unchanged. Manifest `33f00dc5…` (49,957
bytes), `--self-test` PASS, `--verify-signature` OK,
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents; `release/release.json` (`26596bee…`) names
`2026.11.15-8` at `2026-11-15T22:45:00Z`. It is committed, not deployed:
measured 2026-11-15T22:41Z, the URL served the deployed `2026.11.14-8`
(installer `0c53a722…`, 1,356,516 bytes; manifest `3a532eff…`). The id ledger:
`-7` is t_ab95ec2a's open cut, `-6` is
t_afb081be's, and `-8` is later than every cut by `generated_at`; an earlier
revision of this cut (20:00Z) was never merged or deployed. The live tenant
carries that earlier installer pair (`2bbc70c7…` / `e88576ef…`) at
`/usr/local/bin/odile-install.sh` and
`/usr/local/lib/odile-image/odile_install.py.sig`; its 2026-11-15T20:12Z
release setup ended `=== rc=0` (§12.4.1).

**The `2026.11.15-9` cut (t_2efbd6e3's guest export placement).** The
installer now carries `odilectl/offboard.py`'s `EXPORT_PROGRAM` — the bytes
`odilectl export <slug> --script` prints — and `ensure_export_program` places
them at `/usr/local/bin/odile-export` (0755 root) on every install, so a fresh
tenant has the command without the hand placement the ODL-218 drill used.
`installer/embed_export.py` embedded the program (`864604ae…`, 3,897 bytes);
`--self-test` pins it, checks it against `odilectl/offboard.py` in a checkout
and fails on a one-byte edit (a copy with one byte flipped reads `d4cd03a0…`
and prints `FAIL the embedded odile-export matches its pinned hash` plus
`FAIL this installer's shipped signature verifies`, exit 1). The scratch root
`/var/tmp/odile-218f-sim`, run by `sim_tenant.py --reset --apply` (27 checks,
run 1 exit 0 in 4m15s, run 2 `tenant: same` in 0m1s with 0 writes), carries
`/usr/local/bin/odile-export` 0755 whose SHA-256 is
`864604aefc785d3a7e0f8dd7f7c5523fdcacc538ec21c47ccea1cf74036cdf96`, equal to
`odilectl export odl-sim-203 --script | sha256sum`. The release was re-cut
surgically — `release/manifest.json` is `-6`'s fresh-root document whose only
move is `installer_sha256` (`e8a33d47…` → `2cdf0801…`), so no root rebuild is
claimed, and the skills artifact (`9d82653f…`, 851,945 bytes) and the
`539e205f…` audit row are unchanged. Installer `2cdf0801…` (1,424,179 bytes),
manifest `4664da84…` (49,957 bytes), `--self-test` PASS,
`--verify-signature` OK, `tools/recut_release.py --check` prints `ok` for the
installer, its release copy and both documents; `release/release.json`
(`5bee6fd3…`) names `2026.11.15-9` at `2026-11-15T23:59:00Z` (re-cut from
22:25Z after t_d95b8c13 re-cut `-8` at 22:45Z). It was committed, not
deployed at its cut; the URL has since served it — measured 2026-11-16T01:44Z,
`2026.11.15-9` (`2cdf0801…`, 1,424,179 bytes; manifest `4664da84…`). The id
ledger: `-7` is t_ab95ec2a's open cut
(10:45Z), `-8` is t_d95b8c13's (re-cut at 22:45Z, `6a98879`), and `-9` is
later than every cut by `generated_at` as of its 2026-11-15T23:59:00Z cut.

**The `2026.11.16-1` cut (the merged head: t_d95b8c13 and t_2efbd6e3).** The
merge of `main`'s `-9` (`2cdf0801…`) with this card's branch produced one
installer, `37860cc9…` (1,428,018 bytes): `-9`'s guest export placement and
this card's dashboard/restart/login-table changes are both present, and
`--self-test` exercises both. `release/manifest.json` is `-9`'s fresh-root
document whose only move is `installer_sha256` (`2cdf0801…` → `37860cc9…`), so
no root rebuild is claimed; the skills artifact (`9d82653f…`, 851,945 bytes)
and the `539e205f…` audit row are unchanged. Manifest `6bc8f558…` (49,957
bytes), `--self-test` PASS, `--verify-signature` OK,
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents; `release/release.json` (`33b4e772…`) names
`2026.11.16-1` at `2026-11-16T01:40:00Z`. It is committed, not deployed:
measured 2026-11-16T01:44Z the URL serves `2026.11.15-9` (`2cdf0801…`,
1,424,179 bytes; manifest `4664da84…`, release `5bee6fd3…`). The id ledger:
`-7` is t_ab95ec2a's open cut (10:45Z), `-8` is this card's pre-merge cut
(22:45Z, superseded by this merged head), `-9` is t_2efbd6e3's (23:59Z), and
`2026.11.16-1` is later than every cut by `generated_at`.

**The `2026.11.19-1` cut (ODL-906-F3 follow-up, `t_3cd62ef9`: the `/verify`
page's fetch count).** `web/verify.html` (and its byte-identical public copy,
`web/verify-public.html`) replaced "It fetches one URL: `/attestation`" with
"It fetches two URLs: `/attestation`, and that report's own VCEK from AMD's
KDS" — the sentence the shipped verifier has outgrown since the demo chip's
vendored VCEK (`tests/fixtures/amd/vcek.pem`) was deleted for its silicon id.
`installer/embed_verify.py` re-embedded the page, `tools/recut_release.py`
re-derived and re-signed the pair (`--check` prints `ok` for the installer, its
release copy and both documents), `--self-test` prints `self-test: PASS`, and
`--verify-signature` prints `signature: OK`: installer `e4a3554b…` (1,428,062
bytes), manifest `65c56be3…` (49,957 bytes; its only move against `-1` is
`installer_sha256`), release.json `e22b8ef6…` naming `2026.11.19-1` at
`2026-11-19T05:00:00Z`. No root rebuild is claimed: the manifest is
`2026.11.16-1`'s fresh-root document and the skills artifact (`9d82653f…`,
851,945 bytes) and the `539e205f…` audit row are unchanged. The verifier
bundle itself did not move (20,560 bytes, sha256 `815dbc26…08d4c`): the page
is not one of its members. It is committed, not deployed: measured
2026-11-19T04:37Z the URL still serves `2026.11.15-9` (`2cdf0801…`,
1,424,179 bytes; release.json `5bee6fd3…`). The id ledger: the newest cut by
`generated_at` before this one is `2026.11.18-1` (t_4fcd465f,
`2026-11-18T18:30:00Z`, an unmerged branch), and this tree's base is
`2026.11.16-1` (`2026-11-16T01:40:00Z`).

**The `2026.11.19-2` cut (the ODL-340 follow-up merged with `-1`).** The
merge of `2026.11.19-1` (`e4a3554b…`, the `/verify` page's two-URL note) with
the ODL-340 follow-up produced one installer, `36babff5…` (1,433,661 bytes):
`-1`'s re-embedded page and this card's one site name
(`render_caddy_site`, `ensure_caddy_site`, `wait_for_dns`, `wait_for_acme` and
`certificate_fingerprint` all read `layout.fqdn`, so `--public-url` names the
Caddy site, the DNS and ACME waits and the certificate the recovery file pins)
and its seed-derived environment (`<slug>.<seed endpoint's host>` for a tenant,
`<seed origin>/heartbeat` for the nightly unit; production keeps
`<slug>.odile.fyi` and `https://odile.fyi/heartbeat`) are both present, and
`--self-test` exercises both. The boot half
(`deploy/image/odile-release-setup.sh`) passes the measured
`odile.public_url=` as `--public-url` (`ODILE_RELEASE_PUBLIC_URL` still wins on
an operator re-run) and `odile.seed_url=` through, so a second environment
needs no systemd drop-in. `release/manifest.json` is `2026.11.16-1`'s
fresh-root document whose only moves are `installer_sha256`, so no root
rebuild is claimed; the skills artifact (`9d82653f…`, 851,945 bytes) and the
`539e205f…` audit row are unchanged. Manifest `be75fb66…` (49,957 bytes),
`--self-test` PASS, `--verify-signature` OK,
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents; `release/release.json` (`6f2c8a95…`) names
`2026.11.19-2` at `2026-11-19T11:40:00Z`. It is committed, not deployed:
measured 2026-11-19T11:38Z the URL serves `2026.11.15-9` (`2cdf0801…`,
1,424,179 bytes; manifest `4664da84…`). The id ledger: `-9` is t_2efbd6e3's
(23:59Z), `2026.11.16-1` is t_d95b8c13/t_2efbd6e3's merged-head cut (01:40Z),
`2026.11.19-1` is t_3cd62ef9's `/verify` cut (05:00Z), and `2026.11.19-2` is
later than every cut by `generated_at`.

**The `2026.11.19-3` cut (the ODL-340 follow-up, review round 1's two fixes).**
`-2` above was cut on the pre-review tree at `2026-11-19T11:40:00Z` and
superseded before any deploy. Round 1 (artifact lens) found two defects in the
shipped surface: `docs/runbooks/image.md` §2 quoted `-2`'s predecessor
(`fa51daa1…`/`f73b5d4e…`, a build no reader can obtain) as "this tree's
`release/`", and `dry_run` resolved the layout before it read the recovery
kit, so the documented machine-free command `--dry-run --recovery-kit <kit>`
printed the literal `<slug>.odile.fyi` for the new site line, the Webapp's
`public_url` and the DNS/ACME wait. `dry_run` now loads the kit first and
calls `resolve_layout(args, slug=…)`, and `--self-test` pins both
environments: `site odl-dry.odile.fyi` on a production seed,
`site odl-dry.test.odile.fyi` and `heartbeat https://test.odile.fyi/heartbeat`
on the bench's, `--public-url` then `--slug` still winning. The installer
therefore moved: sha256 `00a84542…` (1,436,019 bytes), manifest `49850448…`
(49,957 bytes; its only move is `installer_sha256`), `release/release.json`
(`8cc6ae53…`) naming `2026.11.19-3` at `2026-11-19T13:10:00Z`. No root rebuild
is claimed: the skills artifact (`9d82653f…`, 851,945 bytes) and the
`539e205f…` audit row are unchanged, `--self-test` prints `self-test: PASS`,
`--verify-signature` prints `signature: OK`, and
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy and both documents. `deploy/image/odile-firstboot.py`'s docstring now
also states what the installer derives when `odile.public_url=` is absent. It
is committed, not deployed: measured 2026-11-19T13:01Z the URL serves
`2026.11.19-1` (`e4a3554b…`, 1,428,062 bytes; manifest `65c56be3…`). The id
ledger: `-1` is t_3cd62ef9's `/verify` cut (05:00Z), `-2` is this card's
pre-review cut (11:40Z, never deployed), `2026.11.19-3` is later than every
cut by `generated_at`, and the bench image of §2 of `image.md` boots this cut.

**The `2026.11.19-4` cut (ODL-579, the machine's recovery-code card).** This
card re-embeds `installer/first_visit.py` and `web/first-visit.html` — the
service and page that make the recovery code single-use at both use sites and
rotate it on every use, mint the one-time `?d=` download token, and rotate
`HERMES_DASHBOARD_BASIC_AUTH_SECRET` on every sign-in reset — so the installer
moves from `00a84542…` (1,436,019 bytes) to `6d2c3161…` (1,448,387 bytes). The
manifest is the `-3` document with only `installer_sha256` moved:
`653b3ed5…` (49,957 bytes; `diff` against the committed `-3` document prints
that one line). `release/release.json` (`e3e7a2fc…`) names the pair at
`2026-11-19T15:45:00Z`. No root rebuild is claimed: the skills artifact
(`9d82653f…`, 851,945 bytes) and the `539e205f…` audit row are unchanged,
`--self-test` prints `self-test: PASS`, `--verify-signature` prints
`signature: OK (sha256 6d2c3161…)`, and `tools/recut_release.py --check`
prints `ok` for the installer, its release copy and both documents (its one
`warn` is the pre-existing `backup` row the manifest predates). It is
committed, not deployed: measured 2026-11-19T19:37Z the URL serves
`2026.11.19-1` (`e4a3554b…`, 1,428,062 bytes; manifest `65c56be3…`). The id
ledger: `-1` is t_3cd62ef9's `/verify` cut (05:00Z), `-2` is this card's
pre-review cut (11:40Z, never deployed), `-3` is the ODL-340 follow-up's
(13:10Z), and `2026.11.19-4` is later than every cut by `generated_at`
(15:45Z). §2 of `image.md` remains the `-3` bench measurement; a build of
this tree carries the `-4` pair.

**The `2026.11.19-5` cut (t_4fcd465f's round-4 `/verify` on the merged head).**
The head merges `2026.11.19-4` (ODL-579's recovery-code cut, `6d2c3161…`), so
the installer carries that cut's first-visit service and page and this card's
`/verify` surface. `installer/embed_first_visit.py` and
`installer/embed_verify.py` re-embedded both; `tools/recut_release.py`
re-derived and re-signed the pair (`--check` prints `ok` for the installer, its
release copy, the `backup` row and both documents), `--self-test` prints
`self-test: PASS`, and `--verify-signature` prints `signature: OK
(sha256 1d946c44…)`. The installer is `1d946c44…` (1,503,889 bytes) and the
manifest `7031d4a0…` (50,044 bytes); against the committed `-4` document its
diff is two lines — `installer_sha256` and the `backup_sha256` row the `-4`
document predated, which the cut now writes, so `--check`'s old `warn` for that
row is `ok` here. `release/release.json` (`fa5b11fc…`) names `2026.11.19-5` at
`2026-11-19T21:20:00Z`. No root rebuild is claimed: the skills artifact
(`9d82653f…`, 851,945 bytes) and the `539e205f…` audit row are unchanged. What
moved since `-4` is the tenant page's type roles: `templates/verify.html`
declares `--text` and `--serif` in `:root`, sets body prose at 18 px/1.6 on the
text face and notes and the foot at 16 px/1.6, and keeps Cormorant Garamond for
`.brand`, `h1` and `h2`; `tests/test_verify.py` pins the roles. It is
committed, not deployed: measured 2026-11-19T21:18Z the URL serves
`2026.11.19-1` (`e4a3554b…`, 1,428,062 bytes; manifest `65c56be3…`). The id
ledger: `-1` is t_3cd62ef9's `/verify` cut (05:00Z), `2026.11.19-2` was this
branch's pre-review cut (11:40Z, never deployed), `-3` is the ODL-340
follow-up's (13:10Z), `-4` is ODL-579's recovery-code cut (15:45Z), and
`2026.11.19-5` is later than every cut by `generated_at` (21:20Z). This
branch's round-3 cut also used the id `2026.11.19-4` (installer `6959f3fe…`,
1,491,364 bytes, at 20:16Z) before `main` took that id; it was superseded by
the merge and never deployed. §2 of `image.md` remains the `-3` bench
measurement; a build of this tree carries the `-5` pair.

**The `2026.11.20-1` cut (t_080f8a83, the installed help's bill answer).**
`skills/odile-help/SKILL.md` moment 4 ("A bill or a charge") answered a bill
question with the v5 line — "$49 a month, founding price, month-to-month. The
$12 inference allowance is included and hard-capped" — long after `t_02310cbf`
(`ddcde16`) had re-cut `web/claim.html`, `templates/emails/support.md` and
`docs/FAQ.md` moment 4. This card re-cuts the skill to the same shape: "The
private alpha has no price: Odile pays for the machine and the inference.
Stripe holds the card; we hold the customer id, the subscription id and whether
it is paid. Reply to help@odile.fyi for anything on the charge; it is read by a
person, and the target is an answer within 24 hours." The held `$12` allowance
leaves with the price (a figure, not a plan, to state while it is free), and
the "Never promise a refund, a credit or a discount…" instruction stays under
the moment. The skill travels inside the installer (`TENANT_SKILLS`) **and** in
the release's skills artifact, so both halves moved: `installer/embed_tenant.py`
re-embedded it (`09c301f2…`, 6,071 bytes) and the cut rebuilt `skills.tar.gz`
(`ccff7327b9f5…`, 851,913 bytes) from a fresh scratch root the signed installer
made. The installer moved from `1d946c44…` (1,503,889 bytes) to `d48f73aa…`
(1,503,831 bytes). The manifest is a fresh-root build from that same root
(`scripts/manifest.py build --root /var/tmp/odile-080f8a83-cand --user
odile080f --audit scripts/audit.py` at `2026-11-20T07:01:51Z`), not a surgical
edit, so the `odile-help` skills row moves with the artifact it names
(`960f61ae…` → `928bbff0…`); against the committed `-5` document the diff is
two lines — `installer_sha256` and that row — and `manifest.json` is
`1aca6446…` (50,044 bytes). `release/release.json` (`c3bdefaf…`) names
`2026.11.20-1` at `2026-11-20T07:01:51Z`. `--self-test` prints `self-test:
PASS` on both the checkout's installer and `release/odile_install.py`,
`--verify-signature` prints `signature: OK (sha256 d48f73aa…)`, and
`tools/recut_release.py --check` prints `ok` for the installer, its release
copy, the backup row and both documents. The fresh root ran 29/29 with run 2
reading `tenant: same` and no writes; its installed
`home/odile080f/.hermes/skills/odile-help/SKILL.md` is the pinned `09c301f2…`,
and the tenant's agent answered "what does Odile cost per month?" with the
no-price reply, no figure in it. It is committed, not deployed: measured
2026-11-20T06:56Z the URL serves `2026.11.19-1` (`e4a3554b…`, 1,428,062 bytes;
manifest `65c56be3…`). The id ledger: `-1` is t_3cd62ef9's `/verify` cut
(05:00Z), `-2` was t_4fcd465f's pre-review cut (11:40Z, never deployed), `-3` is
the ODL-340 follow-up's (13:10Z), `-4` is ODL-579's recovery-code cut (15:45Z),
`-5` is t_4fcd465f's round-4 `/verify` cut (21:20Z), and `2026.11.20-1` is
later than every cut before it by `generated_at` (07:01Z). §2 of `image.md`
remains the `-3` bench measurement; a build of this tree carries the `-3` pair
of 2026-11-20, cut below.

**The `2026.11.20-2` cut (t_e23f3288's round 7, the merged `/verify` grant cut).**
This branch merges `main` `88b5751`; the merge's only product surfaces are the
scoped tenant row and the reporter's grant verdict. `installer/embed_first_visit.py`
and `installer/embed_verify.py` re-embedded from the merged tree (`first_visit.py`
`21c84e64…`, `verify.py` `70d8f469…`, `verify.html` `543f42ea…`,
`verify_and_unlock.sh` `332eccdf…`), `tools/recut_release.py` re-signed the pair,
and the installer is `2159bb2a…` (1,511,659 bytes) with `manifest.json`
`306b8de6…` (50,044 bytes). `release/release.json` (`15cb66b4…`) names
`2026.11.20-2` at `2026-11-20T16:34:05Z`. The id is `-2` because both this
branch and `main` had cut a `2026.11.20-1` (this branch's at 00:45Z, `main`'s at
07:01Z, `d48f73aa…`); one merged tree carries one cut id per artifact. The
skills artifact is unchanged (`ccff7327…`, 851,913 bytes) and the `odile-help`
row still names it. `--self-test` prints `self-test: PASS` on both the
checkout's installer and `release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 2159bb2a…)` on both; a one-byte edit prints
`signature: BAD (sha256 f8411ae1…)` and exits 3; and
`tools/recut_release.py --check` prints ten `ok` lines. It is committed, not
deployed: measured 2026-11-20T16:36Z the URL serves `2026.11.19-5`
(`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`).

**The `2026.11.20-3` cut (this card: the skip link on the two embedded pages).**
This branch merges `main` `4d75a02`, whose `2026.11.20-2` is t_e23f3288's
`/verify` grant cut above. The merge's only product surfaces are the three skip
hunks that `main`'s pages had not carried: `web/first-visit.html` and the
tenant `/verify` page (`templates/verify.html`, rendered by `verify/verify.py`)
now open with `<a class="skip" href="#main">Skip to content</a>` before a
`<main id="main">`. The link is at `left:-9999px` until `:focus-visible`, when
it paints the sheet's 2 px `--ink` ring at a 3 px offset and follows `main`'s
24 px inset at 1440 and 18 px at 390. BRAND.md §Accessibility tokens, Keyboard
row, requires it: these pages carry more than one landmark (`main` plus the
named section; `main` plus four named regions on the tenant `/verify`), and the
first Tab stop was the `Odile` wordmark.
`installer/embed_first_visit.py` and `installer/embed_verify.py` re-embedded
from the merged tree (`first_visit.py` `21c84e64…`, `verify.py` `70d8f469…`,
`verify.html` `548bc270…`, 42,968 bytes, the first-visit page `6758b591…`,
44,512 bytes, `verify_and_unlock.sh` `332eccdf…`); `tools/recut_release.py`
re-derived and re-signed the pair, and the installer is `d869402e…` (1,512,539
bytes) with `manifest.json` `364341fd…` (50,044 bytes).
`release/release.json` (`a09c7836…`) names `2026.11.20-3` at
`2026-11-20T20:12:55Z`. The id is `-3` because `main`'s `-2` cut (16:34:05Z)
landed after this branch's earlier one; one merged tree carries one cut id per
artifact. The skills artifact is unchanged (`ccff7327…`, 851,913 bytes) and the
`odile-help` row still names it; the handoff audit is still `539e205f…`.
`--self-test` prints `self-test: PASS` on both the checkout's installer and
`release/odile_install.py`; `--verify-signature` prints `signature: OK (sha256
d869402e…)` on both; a one-byte edit prints `signature: BAD (sha256
0aa97d28…)` and exits 3; and `tools/recut_release.py --check` prints ten `ok`
lines. The pages keep their one `h1` and their landmark set: the skip link is
an anchor outside `main`, so nothing is added or removed, and
`tests/test_first_visit.py` and `tests/test_verify.py` walk the rendered
document order (first tab stop, `href` equals the page's own `main` id) and pin
the rule's declarations. `web/verify-public.html`, the copy HQ serves at
`/verify`, stays byte-identical to `web/verify.html` (`db1975ee…`, 45,366
bytes). It is committed, not deployed: measured 2026-11-20T20:14Z the URL
serves `2026.11.19-5` (`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`).
The id ledger: `-1` is t_080f8a83's installed-help cut (07:01Z), `-2` is
t_e23f3288's `/verify` grant cut (16:34Z), and `2026.11.20-3` is later than
every cut before it by `generated_at` (20:12Z). A build of this tree carries
the `-3` pair of 2026-11-20.

**The `2026.11.20-4` cut (t_e3540242: the frozen pair's dry-run fixture).**
This branch is cut from `main` `f54dc6e`, whose `-3` is the skip-link cut
above. The installer's own `--self-test` writes a dry-run kit before it exercises
`--dry-run --recovery-kit <kit>`, and that fixture named the live Servury box id
(`json.dumps({"slug": "odl-dry", "instance_id": …})`, added by `4fd9731`,
ODL-340's round 2). `installer/` and `release/` are `FROZEN` in
`tools/build_public_tree.py` — the installer pins a SHA-256 for every file it
embeds and `release/` carries detached signatures — so the public build never
scrubbed it, and the forbid list's `servury-box-id` class found it in a built
tree at both frozen paths (`forbidden-value`, line 15353 at `e399191` and
15538 at this head, digest `3e5275784e44`). The fixture now carries the scrub's
own same-length stand-in, `deadbeef`, so the frozen bytes are clean at the
source: `make leak FORBID_FILE=docs/ops/leak-forbid.txt` in the HQ checkout (a
branch worktree has no `docs/ops` copy, so there a bare `make leak` prints
`forbid list: absent` and runs no forbid class) finds nothing there, and a built
tree scanned with the same `--forbid-file` PASSes with the two `forbidden-value`
rows for these two paths deleted from its own allowlist as well, so nothing is
waived.
`release/odile_install.py` is the checkout's byte-identical copy (`cmp` exit 0)
at `e58f31af…` (1,512,539 bytes — the stand-in is the same length, so the size
is `-3`'s), and
`tools/recut_release.py` re-derived and re-signed the pair: `manifest.json` is
`d1fa29c3…` (50,044 bytes) and against the committed `-3` document its diff is
two lines, `installer_sha256` and `generated_at`. `release/release.json`
(`783deb94…`) names `2026.11.20-4` at `2026-11-20T23:12:39Z`. No root rebuild
is claimed: the skills artifact (`ccff7327…`, 851,913 bytes), the `odile-help`
row, the `539e205f…` handoff audit and the `d9c4278a…` backup row are
unchanged. `--self-test` prints `self-test: PASS` on both the checkout's
installer and `release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 e58f31af…)` on both; a one-byte edit prints
`signature: BAD (sha256 d05974c4…)` and exits 3; and
`tools/recut_release.py --check` prints ten `ok` lines. The two allowlist rows
for these paths stay, reworded to what they now cover: `origin/main`'s history
still carries the blob that named the id (`4fd9731`), so CI's `history-secrets`
job needs the row, while the tree no longer does. The id ledger: `-1` is
t_080f8a83's installed-help cut (07:01Z), `-2` is t_e23f3288's `/verify` grant
cut (16:34Z), `-3` is t_7d51ffba's skip-link cut (20:12Z), and `2026.11.20-4`
is later than every cut before it by `generated_at` (23:12Z). It is committed,
not deployed: measured 2026-11-20T23:16:57Z the URL serves `2026.11.19-5`
(`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). §2 of `image.md` remains
the `-3` bench measurement; a build of this tree carries the `-4` pair.

**The `2026.11.21-1` cut (t_9574a1c8: the installed help is selected for a
money question).** This branch is cut on `main`'s `ab3930e` — whose `-4` is
t_e3540242's dry-run-fixture cut above — and rebased onto `dbbebfb`, its
merge-base with `main` (the merge of `odl/public-repo-drift`). Round 2 named a
cost and a bill in the selector; a
fresh-root ask "how much is the subscription?" still answered with the Nous
Portal tiers and four `$` figures, because neither selector named a subscription
and the bundled `hermes-agent` skill won the word. This round's
`installer/embed_tenant.py`
re-embeds `skills/odile-help/SKILL.md` at `ace83094…` (6,278 bytes), so the
installer moves from `e58f31af…` (1,512,539 bytes) to `86e87a86…` (1,512,746
bytes). No figure is re-quoted and `docs/CLAIMS.md` gains no row — a
money/support fact. The change is a selector — the frontmatter `description`
the system-prompt skill index shows is now `Odile price, bill, subscription?
odile.fyi/faq · odile-diag.` at 60 characters, and the load line names what
Odile or a subscription costs and a charged card; moment 4 is headed "A bill, a
charge or a subscription" — plus the round-2 pin on moment 4's words: "Answer
in these words; do not paraphrase:" above the unchanged blockquote, "Never
quote a figure: a number that is not in the words above is one I invented."
below it, so a paraphrase cannot drop "we hold the customer id, the subscription
id and whether it is paid". The moves from `ab3930e` to `dbbebfb` touch 49
files — most of them the operating-record documents `odl/public-repo-drift`
withdrew, plus the HQ merge tool's own test module removed and
`tests/test_public_tree_shape.py` added, the commit-message gate,
`deploy/demo-host/` and `tests/test_seed.py` (+32) — and none is
`installer/odile_install.py` or under `templates/`, `web/`, `scripts/`,
`support/`, `odilectl/` or `skills/`, so the only embedded byte this cut moves
is its own skill and the pair was cut once. The manifest and the skills
artifact are a fresh-root cut, not a surgical edit: `scripts/manifest.py
build --root /var/tmp/odile-t9574a1c8-sim --user odilet9574a --audit
scripts/audit.py --generated-at 2026-11-21T11:13:47Z` from the root this
installer made (`installer/sim_tenant.py --reset --apply`, 29/29; run 2 read
`tenant: same` with 0 writes), so `manifest.json` is `95aca3ac…` (50,044
bytes) and against the `-4` document its diff is two lines —
`installer_sha256` and the `odile-help` skills row (`928bbff0…` →
`3800d71f…`). A second fresh root (`odilet9574b`) of the same installer
reproduced the manifest byte for byte (`cmp` exit 0), so the cut is a function
of the signed pair, not of one root. `skills.tar.gz` is `a813f1de…` (852,004
bytes) and `release/release.json` (`705f9e6b…`, 799 bytes) names
`2026.11.21-1` at `2026-11-21T11:13:47Z`. On the first root the installed help
answered all three unprimed asks — "what does Odile cost per month?", "why was
I charged on my card?", "how much is the subscription?" — one session each, in
the tenant's own chat, with the moment's words: no `$`, no figure, no connector
punt; the third answer (the subscription one) then carried the model's own tail
("Long version: https://odile.fyi/faq"), so that tail is the model's, not the
skill's. That chat is the surface this change carries, because its full-toolset
prompt's skill index carries the row
`odile-help: Odile price, bill, subscription? odile.fyi/faq · odile-diag.` The
prompt's hash and length are not quoted here, because they belong to the
machine, not to the cut: the prompt embeds the home, cwd and scratch paths and
carries the `AGENTS.md` project block only when the chat starts in the home
directory. Measured on this cut's own root (`/var/tmp/odile-t9574a1c8-r4`, user
`odilet9574r4`), the full-toolset prompt was 15,506 characters and the two
`-t terminal` prompts 8,631 and 8,621; the verifier's round-3 probe root gave
13,544 and 8,643. What reproduces on any root is the mechanism: `select prompt
from system_prompts` finds the index row in the full-toolset prompt and no
skills index at all in the `-t terminal` prompt, so the frontmatter description
cannot be read in the smoke-flag mode and `odile-help` is never selected
there. Measured on a fresh root at this cut, one session each: "what does
Odile cost per month?" quoted the FAQ's retired `$49` figure, the `$33.66`
per-tenant cost and the `$12`/`$10` allowances; "why was I charged on my card?"
punted to a missing bank/email connection; "how much is the subscription?"
returned the bundled `hermes-agent` skill's Nous Portal tiers (`$0`, `$20`,
`$100`, `$200`). The earlier run on the cut's own root — the one that returned
the moment's words 3/3 — carried two tails of its own, "This machine is up and
answering…" and the first-run greeting ("What should I call you?"), which
belong to this mode, not to the tenant chat, so the mode is not a stable
surface for the selector.
No `AGENTS.md` router line is added for it: it would re-embed and re-sign the
installer to make a diagnostic prompt carry a selector, so this round is
documentation only and none of the four release bytes above moves.
`--self-test` prints `self-test: PASS` on
both the checkout's installer and `release/odile_install.py`;
`--verify-signature` prints `signature: OK (sha256 86e87a86…)` on both; a
one-byte edit prints `signature: BAD (sha256 8d3eb381…)` and exits 3; and
`tools/recut_release.py --check` prints ten `ok` lines. It is committed, not
deployed: measured 2026-11-21T11:15:01Z the URL serves `2026.11.19-5`
(`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-1` is
t_080f8a83's installed-help cut (07:01Z), `-2` is t_e23f3288's `/verify` grant
cut (16:34Z), `-3` is t_7d51ffba's skip-link cut (20:12Z), `-4` is
t_e3540242's dry-run-fixture cut (23:12Z), and `2026.11.21-1` is later than
every cut before it by `generated_at` (2026-11-21T11:13Z). §2 of `image.md`
remains the `-3` bench measurement; a build of this tree carries the
`2026.11.21-1` pair.

**The `2026.11.21-6` cut (t_df24b754: a private root that is itself a
symlink).** This branch merges `main`'s `2e15b33` (t_d55b0e47's `/verify`-unit
cut, `2026.11.21-5`; through its parent merge `4d88408` the tree also carries
`2026.11.21-4`, t_87943990's boot-key walk cut), so both fixes are in one
installer (its `VERIFY_UNIT_TEMPLATE` carries `ReadWritePaths=/run`, which
`--self-test` asserts, and the embedded audit below). Its product surface is the
boot-key row's
candidate set, not a new row. `scripts/audit.py` now runs `find(1)` with `-H`,
so a private root that is itself a symlink to a directory is walked, exactly as
the Python fallback (`os.scandir`) always walked it: without the flag `find`
printed nothing for such a root, which is a well-formed empty stream, and the
row read PASS over a planted key (measured on t_87943990, whose review filed
this card). Odile's installer creates all four roots as real directories
(`ensure_dirs`), so no shipped or demo shape was affected, and on a real-dir tree
the flag costs nothing: on a fixed 20,000-file tree each shape read the same
20,000 files and 20,000 heads, 0.354–0.395 s without `-H` and 0.369–0.423 s with
it (four draws each, interleaved). On the demo host (2 vCPU, SEV-SNP, through
the tenant console) this cut's `scripts/audit.py` (`6d3f7be0…`, 56,113 bytes)
over the machine's own roots answered in 1,936 / 1,967 / 1,989 ms (rc 0, the same
10,103-byte report as the installed `fd66f284…` build's 1,943 / 1,966 / 1,972 ms,
byte-identical apart from the report's `read from your machine` timestamp line),
while `/verify` on loopback `http://127.0.0.1:8098/verify` answered 1,901 /
1,964 / 2,008 s (51,156 bytes, `Cache-Control: no-store`) — inside the ~2 s the
`-4` cut achieved. The row's proof is unchanged — the same four roots, the same
200..65536-byte window, the same `.pub`/`authorized_keys*`/`known_hosts*`
exclusions, the same 48-byte `PRIVATE KEY` marker and the same
`ssh-keygen -y`/`.pub`-sibling identification — and the Python walk remains the
fallback when find cannot answer. A nested symlink to a directory is followed by
neither path, and a nested symlink to a file is a candidate on both, as the
docstring now says. `tests.test_audit`'s `WalkCostTest` pins it: a symlinked
root holding the planted key FAILs `boot key` on the fast path with
`_scan_candidates` not returning `None` (60 tests, `OK`).
`tools/recut_release.py` re-derived and re-signed the pair over `main`'s
`2026.11.21-5`: the installer is `b61d0713…` (1,527,550 bytes) and
`manifest.json` `3a5d4b89…` (50,044 bytes); against `-5`'s document the `diff`
is two lines, `audit_sha256` and `installer_sha256`, so this is a surgical
re-cut and not a root rebuild — the skills artifact (`a813f1de…`, 852,004
bytes), the `odile-help` row, the `d9c4278a…` backup row and t_d55b0e47's
`ReadWritePaths=/run` unit are `main`'s. `release/release.json` (`27304e06…`,
1,924 bytes) names `2026.11.21-6` at `2026-11-22T01:24:27Z`. `--self-test`
prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 b61d0713…)` on both; a one-byte edit prints
`signature: BAD (sha256 36092d18…)` and exits 3; and
`tools/recut_release.py --check` prints eleven `ok` lines. Measured
2026-11-22T01:25Z the URL serves `2026.11.19-5` (`1d946c44…`, 1,503,889 bytes;
manifest `7031d4a0…`), and a deploy from a `main` that carries this cut is what
moves it. The id ledger: `-5` is t_d55b0e47's `/verify`-unit cut (23:25Z) and
`-6` is later than every cut before it by `generated_at` (01:24Z).

**The `2026.11.22-6` cut (t_e7e5ac73 / ODL-341-F1: a tenant's image is described
by a vision model in the Private TEE tier, chosen for its answer).** The head
merges `main`'s `cd6734f`. This card's first cut took `-4`'s id while the card
waited for its gate and was re-cut as `-5` once `main` took `-4`; review then
found the tier note false — the pin and the block are unchanged, only the prose
moved. The config template gains a seventh managed block,
`auxiliary.vision.model` = `Qwen/Qwen3-VL-30B-A3B-Instruct`, and `MANAGED_KEYS`
owns `auxiliary`, so a re-run writes the pin and appends the block to a config
this program wrote before it existed. The model is **not** the only vision model
in the tier: `https://near.ai/pricing`'s Privacy column lists Qwen3.8-27B and its
abliterated variant, GLM-5.3-Flash and DeepSeek-V4.1-Flash-1017 as well. It is
the one whose answer is not eaten by a reasoning phase — on a real render asking
for every heading and button label it answered 7/7 headings + 3/3 labels in 4/4
runs at 0.56–2.49 s, where GLM-5.3-Flash needed ≥1,200 output tokens (5–7 s) and
Qwen3.8-27B returned no content in any run. The installer's comment,
`templates/config.yaml`'s header, the §4 row above and `release.json`'s notes all
say that now, and a Frontier-tier pin would take the image out of the enclave.
`merge_block` compares dotted key paths — with bare keys,
`auxiliary.compression.model` sits at the same indentation as
`auxiliary.vision.model` and the first version of the card deleted it on every
re-run (reproduced against `main`'s function in `docs/evidence/a2-vision-model.md`
§4). `--self-test` prints PASS with `ok the template pins the Private TEE vision
model`, `ok an existing tenant gains the vision pin and keeps compression` and
`ok a Frontier-tier vision pin is replaced and compression kept`, and a fresh
scratch tenant root made by `sim_tenant.py` in a private mount namespace ran
29/29 on this cut's installer (run 1 exited 0 in 3m 51s, its log naming installer
`5d9e9e76…`; run 2 read `tenant: same` with 0 write lines). Drifting that root's
pin back to `anthropic/claude-haiku-4-5` beside a `compression.model` Hermes owns,
one re-run wrote `(7 managed blocks; keys Hermes added are kept)` with the pin
back and `model: "vendor/compress-1"` intact; the next run printed `same …
(7 managed blocks, sha256 36bcafa039fe…)` and `tenant: same`. That root's own
`state.db` records the call as
`Qwen/Qwen3-VL-30B-A3B-Instruct|vision|1|1277|16|712` for a 1,440×900 screenshot
of the landing page (160,807 bytes) — 1,293 prompt tokens, 4.479 s from the
tool-call message to its result. `tools/recut_release.py` re-derived and re-signed
the pair; `--check` prints eleven `ok` lines. The installer is `5d9e9e76…`
(1,563,199 bytes) and the manifest `7c138f5a…` (50,044 bytes); the diff against
`-5`'s manifest is one line, `installer_sha256` — the `6d3f7be0…` audit row, the
`d9c4278a…` backup row, the 48 skill rows and `skills.tar.gz` (`27d98728…`,
852,651 bytes) are unchanged, so no fresh-root rebuild is claimed.
`--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 5d9e9e76…)`; a one-byte edit reads `93b849bb…`
(1,563,200 bytes) and `signature: BAD`, exit 3. `release/release.json`
(`c1bd54a3…`, 1,867 bytes) names `2026.11.22-6` at `2026-11-22T17:45:00Z`. It is
committed, not deployed: measured 2026-11-22T17:41Z the URL serves the deployed
`2026.11.19-5` (`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id
ledger: `-4` is t_509f85e4's support-grant help cut (15:30Z), `-5` was this
card's pre-review cut (16:35Z, superseded before any merge), and `-6` is later
than every cut by `generated_at` (17:45Z); no other ref carries `-6`.

**The `2026.11.26-1` cut (ODL-933: the tenant backup over the BX11, over
`2026.11.25-4`).** `scripts/backup.py` travels inside the installer byte for
byte (`6d15f06d…`, 49,844 bytes) and now asks restic for two SFTP connections
(`-o sftp.connections=2`, five runs share the box's published ten), puts
`-p 22` in `sftp.command` because the colon form carries no port and refuses a
port in that form by name, reads the repository before the upload and again
after the prune against `BACKUP_TENANT_CAP_BYTES` (default 2,000,000,000) and
writes `status: over_cap` with its size, and renders the timer from the slug
(`02:00 UTC + int(sha256(slug)[:2], 16) % 240`, `RandomizedDelaySec=0`,
`Persistent=true`). The backup service carries
`ConditionPathExists=/etc/odile/recovery.txt` and `ExecStart … --sftp-connections
2`; `ensure_recovery` mints no password on a rebuild until the paste exists;
the installer writes `/etc/odile/backup-repo.txt`,
`/etc/odile/backup-ssh/id_ed25519` (0600) and its `known_hosts` from the seed,
and no `backup-s3.env`. `installer/embed_backup.py` re-pins that program over
`-4`'s bytes; no skill, page, template or other embedded program changed, so
the manifest's diff against `-4`'s is `installer_sha256` and `backup_sha256`
only (the `6d3f7be0…` audit row, the 48 skill rows and the
`skills_bundle_sha256` are `-4`'s). The installer is `18bdf333…` (1,661,100 bytes) and the manifest
`3bd2d35f…` (50,044 bytes); `--self-test` prints `self-test: PASS`;
`--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 18bdf333…)`; a one-byte edit reads `4701ab21…`
(1,661,101 bytes) and `signature: BAD`, exit 3. `release/release.json`
(`28f93b67…`, 2,038 bytes) names `2026.11.26-1` at `2026-11-26T12:18:06Z`. It is
committed, not deployed: measured 2026-11-26T20:10Z the URL serves the deployed
`2026.11.23-4` (`84860db3…`, 1,576,209 bytes; manifest `7a217601…`). The id
ledger: `-4` is ODL-950's upgrade-consent cut on `main`, and `2026.11.26-1` is
this card's cut over it, later than every cut before it by `generated_at`
(12:18Z); no other ref carries `2026.11.26-1`.

**The `2026.11.28-1` cut (`t_d8979175`: the Hermes pin moves past the
stranded-turn fix, over `2026.11.27-1`).** The installer installs Hermes from
Odile's published fork, `github.com/Odile-AI/hermes-agent`, branch `odile/main`,
at `e89b13c77b` — a v0.23.3 lineage — and asserts `Hermes Agent v0.23.3` at
run time. The vendor repository has no such object and `install.sh` refuses a
`--commit` that is not an ancestor of the branch it cloned (`commit … is not on
branch …`), so the repository, its branch and the commit are one pin:
`HERMES_REPO_URL`, `HERMES_BRANCH` and `HERMES_COMMIT` in the installer, passed
to the child as `HERMES_REPO_URL` (`as_user` builds its environment from
scratch) and asserted together in `--self-test`. The image builder
(`deploy/image/install-stack.sh`) carries the same three, because it runs the
vendor installer itself. At that commit a hard cut's stranded local turn settles
`terminal/interrupted` at boot through the same fenced resolution a person's
`Discard` uses, with exactly one failed-turn boundary and never replayed, and a
resumed `prompt.submit` on the stranded session is admitted and answered
(`docs/ops/evidence/t_2f179540/EVIDENCE.md`). The manifest is a full fresh-root
build: `installer/sim_tenant.py --reset --apply` on
`/var/tmp/t_d8979175-cand` (29/29; run 2 reads `tenant: same`; the root's
checkout is `e89b13c77b` fetched from the fork, which is the pin working end to
end), `scripts/manifest.py build … --generated-at 2026-11-28T09:45:00Z`
(rebuilt at the same stamp, byte-identical), then `update/odile_update.py
release … --out-dir release`. The release was cut twice over that manifest. The
first cut took `--with-webapp` and wrote a 1,916-byte `release.json`
(`ee5a072e…`) naming three artefacts — installer, skills and `webapp.tar.gz`
(`2e7bdb49…`, 16,340,556 bytes) — because the Hermes commit moved and `apply`
refuses a bundle-changing move without that artifact. That shape cannot live in
this tree: committing the 16 MB bundle turns `make check`'s leak scan red (256
findings), and leaving it untracked makes `tests/test_flow.py`'s served-names
test refuse a release document naming a file no checkout of the branch carries
(both measured on this card). The re-cut ran without `--with-webapp` and wrote
the shipped 1,816-byte `561aab66…`, naming installer and skills only; the image
ships the bundle. `scripts/manifest.py` gained the
pnpm reader this pin needs: the checkout carries `pnpm-lock.yaml` and no
`package-lock.json` (upstream moved the JS workspaces from npm to pnpm), so the
lockfile row and `node_packages` are read from whichever lockfile the checkout
carries, and an entry shape the reader does not know is refused rather than
skipped. The manifest's diff against `2026.11.27-1`'s is the hermes block, the
bundle hash and seven skill rows: `commit`, `pnpm-lock.yaml` replacing
`package-lock.json` with a new `uv.lock`, ten node rows gone and three moved
(`electron`, `follow-redirects`, `joi`), three Python rows gone and two moved
(`oauthlib`, `opentelemetry-api`), both webapp hashes, and the
`skills/*/SKILL.md` rows the host's copy moved since the last cut; no template,
first-visit page, backup program, audit or meter changed. The installer is
`e455be42…` (1,722,796 bytes), the manifest `c5960905…` (49,954 bytes,
`skills_bundle_sha256` `b9bb5d9a…`) and `release.json` `561aab66…` (1,816
bytes) naming `2026.11.28-1` at `2026-11-28T09:45:00Z`. The skills tarball is
`db8203b9…` (855,727 bytes). The bundle carries installer and skills only, so
a Hermes-commit move on a live tenant is a reinstall (the image ships the
bundle). `--self-test` prints `self-test:
PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 e455be42…)`; a one-byte edit reads `5668b5e8…`
(1,722,797 bytes) and `signature: BAD`, exit 3; `tools/recut_release.py
--check` verifies all four signatures and the pin's `hook_sha256`. It is
committed, not deployed: measured 2026-11-28T09:35Z the URL serves the deployed
`2026.11.27-1` (`891eb7db…`, 1,720,943 bytes; manifest `2f113ceb…`). The id
ledger: `2026.11.27-1` was the newest cut and the newest live one, and
`2026.11.28-1` is this card's, later than every cut before it by
`generated_at` (09:45Z).

**The `2026.11.28-3` cut (ODL-938's follow-up: the restore unit's sandbox and
the first boot's restore block, over `2026.11.28-1`).** `odile-restore.service`'s
own template moves so a rebuilt machine's paste can finish:
`ProtectHome=read-only` does not yield to `ReadWritePaths=/home` (measured on
the gate host with a transient unit: /home stayed `EROFS` with the path named),
so restic's `restore --target / --include /home/tenant`, which restores the path
chain's parent, ended `lchown /home: read-only file system` after copying every
file and the unit exited 1 with the data already complete on disk. The template
now carries `ProtectHome=false` and
`ReadWritePaths={home} /home {etc} {var} /var/cache/odile`; `ensure_dirs`
creates `/var/cache/odile` (a missing `ReadWritePaths=` path is
`226/NAMESPACE` at unit start) and restic's cache lands under it. The image's
own copy, `deploy/image/odile-restore.service`, carries the same directives, and
`install-stack.sh` creates the cache directory; the same commit's image files
also give `odile-firstboot.py`'s state write the seed's `restore` block (the
measured rebuild's state had none, so the page served the sign-in and minted a
fresh recovery password), and `install-stack.sh` step 8 merges a missing block
into an existing state (an existing block wins). This cut is taken over
`2026.11.28-1` at the head that merges it, so the installer also carries
t_d8979175's Hermes pin; no embedded skill, page, template or program changed,
so the manifest's diff against `-1`'s is `installer_sha256` and `generated_at`
only (the `6d3f7be0…` audit row, the `98e663e8…` backup row, the 48 skill rows
and the `b9bb5d9a…` `skills_bundle_sha256` are `-1`'s). The installer is
`c5b824e1…` (1,723,934 bytes) and the manifest `59e1cba9…` (49,954 bytes);
`--self-test` prints `self-test: PASS`;
`--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 c5b824e1…)`; a one-byte edit reads `cf443e82…`
(1,723,935 bytes) and `signature: BAD`, exit 3; `tools/recut_release.py --check`
verifies all four signatures. `release/release.json` (`717fc590…`, 2,048 bytes)
names `2026.11.28-3` at `2026-11-28T16:05:00Z`. It is committed, not deployed:
measured 2026-11-28T15:47Z the URL serves the deployed `2026.11.27-1`
(`891eb7db…`, 1,720,943 bytes; manifest `2f113ceb…`). The id ledger:
`2026.11.27-1` is ODL-937's cut on `main`, `2026.11.28-1` is t_d8979175's cut
over it, `2026.11.28-2` was this branch's pre-rebase cut (05:40Z, superseded
before any merge), and this card's `2026.11.28-3` is later than every cut
before it by `generated_at` (16:05Z); no other ref carries it.

**The `2026.12.07-2` cut (ODL-1018: the first-visit page says one thing and
asks one action, over `2026.12.04-5`).** `web/first-visit.html`
(`d2f3900a…`, 89,794 bytes) is re-embedded, not edited here: the page prints
no `Sign-in name` row and posts no name, the sign-in state drops the lede and
the no-2FA note for one hint and one quiet link to `/first-visit/reset`, the
recovery page is headed `Save these two things` and labels both artefacts, and
`Open your workspace` is one primary button, visible and disabled until the
saved tick; on the tick the download yields its fill
(`body:has(#saved:checked) .download`). The fixed sign-in name stays in the
tenant `.env`; the page renders none. `2026.12.04-5` is ODL-1020's cut, which
landed on `main` first (merge commit `bbdb5500`, 2026-12-07T16:58:29Z) and embedded the
workspace brand script, so this cut is that installer plus the re-embedded
page: the manifest's diff against `2026.12.04-5`'s `8ff93294…` is
`installer_sha256` only, and the `6d3f7be0…` audit row, the `98e663e8…` backup
row, the 48 skill rows and the `b9bb5d9a…` `skills_bundle_sha256` stay. The
installer is `993ce0e6…` (1,823,527 bytes) and the manifest `14b1ca87…`
(49,954 bytes). `--self-test` prints `self-test: PASS`;
`tools/recut_release.py --check` verifies all four signatures.
`release/release.json` (`91b90d80…`, 2,120 bytes) names `2026.12.07-2` at
`2026-12-07T17:27:00Z`. It is committed, not deployed. The id ledger:
`2026.12.07-1` was this branch's pre-merge cut over `2026.12.04-3`, superseded
by this one and keeping its id; ODL-1020 landed first with `2026.12.04-4` and
`2026.12.04-5` (16:58:29Z), its `-5` the newest cut before this one at 14:11Z;
no other ref carries `2026.12.07-2`.

**The `2026.12.07-3` cut (ODL-1023: the measurement's reference value is the
`Measurement:` line in the recovery kit attached to the ready email, over
`2026.12.07-2`).** `installer/embed_first_visit.py` re-embeds
`installer/first_visit.py` (`6def188a…`, 124,931 bytes) and
`installer/embed_verify.py` re-embeds `verify/verify.py` (`c0f283c4…`, 63,583
bytes) and `templates/verify.html` (`24dcb128…`, 81,252 bytes):
`VERIFY_PASS_SENTENCE`, `PASS_SENTENCE` and the verifier's `pin` row now say
the fingerprint is the Measurement line in the recovery kit attached to the
ready email, and the page's three-powers item carries the same referent. The
re-embed prints `web/first-visit.html` (`d2f3900a…`, 89,794 bytes),
`scripts/heartbeat.py` and the five icon files byte-identically, so the
manifest's diff against `2026.12.07-2`'s is `installer_sha256` only: the
`6d3f7be0…` audit row, the `98e663e8…` backup row, the 48 skill rows and the
`b9bb5d9a…` `skills_bundle_sha256` stay. The installer is `5fa2b6b6…`
(1,823,755 bytes) and the manifest `ce66608e…` (49,954 bytes). `--self-test`
prints `self-test: PASS`; `tools/recut_release.py --check` verifies all four
signatures. `release/release.json` (`11b9bdd1…`, 2,349 bytes) names
`2026.12.07-3` at `2026-12-08T01:31:00Z`. It is committed, not deployed. The
id ledger: `2026.12.07-2` is ODL-1018's cut (`993ce0e6…`, 1,823,527 bytes,
17:27Z), newest before this one; no other ref carries `2026.12.07-3`.

**The `2026.12.08-1` cut (ODL-1019: one sign-in, over `2026.12.07-2`).**
`installer/embed_first_visit.py` re-embedded `installer/first_visit.py`
(`4d3f5460…`, 136,167 bytes): the POST that verifies the password asks the
tenant gateway for its own session over loopback (`POST /auth/password-login`
on the Webapp's own port, carrying the browser's `Host` and
`X-Forwarded-Proto`), relays every `Set-Cookie` the gateway answers and sends
the browser to `/` with a 303 when the recovery code was issued on an earlier
visit; `GET /login` answers 302 to `/first-visit`. The page bytes did not move
(`web/first-visit.html`, `d2f3900a…`, 89,794 bytes), so the manifest's diff
against `2026.12.07-2`'s `ce66608e…` is `installer_sha256` only: the
`6d3f7be0…` audit row, the `98e663e8…` backup row, the 48 skill rows and the
`b9bb5d9a…` `skills_bundle_sha256` stay. The installer is `42a96bef…`
(1,838,103 bytes) and the manifest `edc8804f…` (49,954 bytes). This row was
missing when the cut merged (`main` carried the pair without it); it is
recorded here by the next release-cutting card, ODL-1023.
`release/release.json` (`eac394a2…`, 2,338 bytes) names `2026.12.08-1` at
`2026-12-08T02:00:00Z`. It is committed, not deployed. The id ledger:
`2026.12.07-2` is ODL-1018's cut (`993ce0e6…`, 1,823,527 bytes, 17:27Z),
newest on `main` before this one; `2026.12.07-3` is ODL-1023's pre-merge cut on
its own branch, and no other ref carries `2026.12.08-1`.

**The `2026.12.08-2` cut (ODL-1023 on the merged head: the measurement's
reference value is the `Measurement:` line in the recovery kit attached to the
ready email, over `2026.12.08-1`).** This tree merges `main`'s `2026.12.08-1`
(ODL-1019's one-sign-in cut) into ODL-1023's branch. The release conflict was
resolved by regenerating, never by keeping either side's pair: the installer's
base is `main`'s file (it carries ODL-1019's source and its
`FIRST_VISIT_UNIT_TEMPLATE` change — `--webapp-host`/`--webapp-port`;
`tests.test_first_visit`'s unit assertion fails on the branch's older template,
so the branch copy is not kept), and both embed tools were then re-run from the
merged tree: `installer/embed_first_visit.py` re-embeds
`installer/first_visit.py` (`6e4671bf…`, 136,245 bytes — ODL-1019's relay and
this card's `VERIFY_PASS_SENTENCE` in one program) and
`installer/embed_verify.py` re-embeds `verify/verify.py` (`c0f283c4…`, 63,583
bytes) and `templates/verify.html` (`24dcb128…`, 81,252 bytes): the PASS lede,
the verifier's `pin` row and the page's three-powers item now say the
fingerprint is the Measurement line in the recovery kit attached to the ready
email. `web/first-visit.html` (`d2f3900a…`, 89,794 bytes),
`scripts/heartbeat.py` and the five icon files are re-embedded
byte-identically, so the manifest's diff against `2026.12.08-1`'s `edc8804f…`
is `installer_sha256` only: the `6d3f7be0…` audit row, the `98e663e8…` backup
row, the 48 skill rows and the `b9bb5d9a…` `skills_bundle_sha256` stay. The
installer is `696f4655…` (1,838,331 bytes) and the manifest `76ee03db…`
(49,954 bytes). `--self-test` prints `self-test: PASS` (the shipped-signature
check is one of its items, so it reads PASS only after the re-sign);
`tools/recut_release.py --check` verifies all four signatures.
`release/release.json` (`9686e932…`, 2,208 bytes) names `2026.12.08-2` at
`2026-12-08T04:45:00Z`. It is committed, not deployed. The id ledger:
`2026.12.08-1` is ODL-1019's cut (`42a96bef…`, 1,838,103 bytes, 02:00Z),
landed on `main` first and newest before this one; `2026.12.07-3` was this
branch's pre-merge cut and is superseded here, keeping its id; no other ref
carries `2026.12.08-2`.

**The `2026.12.09-1` cut (t_6b4d8cc5: v3.13 — the recovery file retires, over
`2026.12.07-2`).** This tree merges `main` `b71dd1d3` (the head at cut time),
through this branch's own merges of `main` `59fdde2d` (ADR-011: the v1.0.0 pin
and the manifest rebuilt from a fresh scratch tenant), `c1db23d7` (the `hq_gate`
overlay and the loop-claim fix) and the merge `d7f99189` (the re-landed
loop-claim fix),
and through `main`'s merges since `eec446ba`: the merge `c69263fd` (the demo
icons), the release cut at commit `f260dac4` (`t_1b8fe0a4`'s `/verify` pair
guard and its merged cut), the merge `d9f60167` (ODL-1033's console), the
merge `dc09cef6` (ODL-1047's lexicon lint), the merge `1fc89786` (the cut
rule), the merge `31a515b9` (the armed leak scan), the merge `81c1dcd0` (the
demo's inference key), the merge `df1071e5` (the roll-back guard), the merges
`5afc4508`, `2f15643c` and `c10544e9` (the design-quality cards), the merge
`2137ffb5` (ODL-1034's console), the merge `f77e69e4` (the dry-run
upload-target check) and the merge `b71dd1d3` (ODL-1044's HQ upgrade command),
none of which moved a release or embedded byte, so this pair is still the
tree's. ODL-1040's
retirement of the vendored Hermes Mini renderer is in the tree too
(`deploy/image/hermes-mini/` and `installer/embed_mobile.py` are gone, `/m` is
a `302 /`, and the installer removes a stale plugin tree), ODL-1042's demo
session lifecycle, the pool's `reap()` rename-back and the receiver's Odile
release-id refusal; the 11 December merge `2bf4b4fd` (deploy/demo-host's
serial-console transport, `odile-start-here.service`, the `hq_gate` prune and
ADR-011's three `docs/architecture/` files) moved no embedded or release
source; and this tree also carries ODL-367's
installer self-test (`self_test_user` at all ten `Layout.scratch` sites, so the
gate's `odile`-only container passes), ODL-1036's qualified retention row
(one row with v3.13's `/forgot` caveat on the kit, the FAQ and the privacy
page) and its follow-up's qualifier in both deleted-account clauses,
ODL-1030's plugin-row fix, and `t_ed25f572`'s release pin with the writer that
maintains it. The cut therefore also rewrites `odile-verify.pin`:
`provision_release` `2026.12.09-1`, `provision_release_sha256` `83f3a036…`,
every other byte untouched. The release pair was regenerated by the
cut order, never by keeping either merge side's bytes:
`installer/embed_first_visit.py` re-embeds
`installer/first_visit.py` (`d3a50f8d…`, 129,262 bytes) and
`web/first-visit.html` (`4a0e054d…`, 87,181 bytes) and
`scripts/heartbeat.py` (`ee5d1230…`, 35,834 bytes, now carrying `t_66c7ca3d`'s
one release-id grammar) — all four moments that
mint or rotate a code derive the backup key and write `/etc/odile/repo-key`
(0600) before the code is shown, the done page is one artefact headed `Save
your recovery code`, `GET /first-visit/recovery` answers 410 with the sign-in
state instead of a plain line, and the page's dead `.download` rules are gone;
`installer/embed_verify.py` re-embeds `templates/verify.html` (`04022610…`,
81,244 bytes) whose three-powers item puts the certificate fingerprint on the
account page, fed by the machine's signed heartbeat (`facts.tls`),
`installer/access_report.sh` and `scripts/audit.py` (`6d3f7be0…`, unchanged);
`installer/embed_tenant.py` re-embeds `skills/odile-help/SKILL.md`
(`25961941…`, 6,183 bytes) with the v3.13 answers; and
`installer/embed_backup.py` re-embeds `scripts/backup.py` (`a9640860…`), whose
`rekey`/`--key-file`/`repo_key.choose` path the installer's units now gate on
`ConditionPathExists=/etc/odile/repo-key`. The manifest is `main`'s fresh-root build re-derived at this cut: its `hermes`
block names commit `3b7b27ab49`, the install-script hash `834210f0…` (71,922
bytes), the checkout's `pnpm-lock.yaml` and `uv.lock`, the v1.0.0 Webapp row and
the 48 skill rows, and `release/skills.tar.gz` is the fresh root's (`a84a5e83…`,
858,110 bytes, `skills_bundle_sha256` `16677094…`); this cut's diff against
`main`'s `3ac63a17…` is `installer_sha256` and the backup row (`98e663e8…` →
`a9640860…`), and the `6d3f7be0…` audit row stays. The
installer is `e596e693…` (1,873,713 bytes) and the manifest `1878e611…`
(51,894 bytes); the plugin row is gone from the manifest, and
`tools/recut_release.py` deletes a stale `plugins`/`plugins_upstream` row on
every cut. `--self-test` prints `self-test: PASS`;
`tools/recut_release.py --check` verifies all four signatures.
`release/release.json` (`83f3a036…`, 4,555 bytes) names `2026.12.09-1` at
`2026-12-09T03:07:00Z`, and its notes' supersede parenthetical names the
measured `2026.12.07-2` build (`0212eb2c…`, 1,859,318 bytes,
`2026-12-11T03:00:00Z`) and ODL-1040's cut (`f747b06d…`, 1,856,823 bytes)
under that same id. It is committed, not deployed. The id ledger:
`2026.12.08-1` is ODL-1019's cut (`42a96bef…`, 1,838,103 bytes) and
`2026.12.08-2` is ODL-1023's (`696f4655…`, 1,838,331 bytes), both landed on
`main`; this branch's pre-merge pair (`fb8c85a3…`, 3,900,549 bytes) reused
`2026.12.07-2`'s id and is superseded here, keeping that id; `main`'s own
ODL-1040 cut (`f747b06d…`, 1,856,823 bytes) is under `2026.12.07-2`, which
this cut supersedes, and no other ref carries a second `2026.12.09-1`, so the
pin's `provision_release_sha256` (`83f3a036…`) is the identity.

This ninth cut of `2026.12.09-1` is the reset's best-effort rekey (ADR-backup
§7.2): `_reset_signin` writes the new sign-in whether or not the migration
rekey proves, puts the key file back byte-for-byte on a failure so the legacy
file stays the machine's key, and skips the rekey when the key file already
carries the derived `P` with no legacy file present. It merges `main` through
commit `19ce1421`, and `main`'s later heads through commit `6d636cd9` — the
gate's merge tree — move no byte under `release/`, `installer/`, `scripts/`,
`web/`, `app.py`, `templates/`, `skills/` or `odile-verify.pin`; their
changes are `BRAND.md`, `docs/design/COMPONENTS-SPEC.md`, `docs/CLAIMS.md`,
`tests/`, `tools/` and the demo-host checker pair
(`deploy/demo-host/check_demo_host.sh`, `deploy/demo-host/deploy_demo_icons.py`).

**The tenth cut of `2026.12.09-1` (v3.13 on the tree that merges `main` `8a00b759`).** `main`
landed ODL-1049's one component source (`web/odile.css`, linked from fifteen pages, with a
`brand_lint` rule that no page re-declares a component rule), ODL-1052's direction comp,
ODL-1059's v1.5 word and the `LoopClaimTests` regression pin while this branch was in the
merge queue, so the merge conflicted on sixteen paths. The merged pages keep v3.13's no-file
structure on the sheet-linked markup — the `/odile.css` link and the shared `consent check`
class, and no `download` or `recovery-file` rule on any of the three surfaces that carried
one — and `installer/embed_first_visit.py` now embeds the sheet beside the service, the page
and the heartbeat: `web/odile.css` (`531d4939…`, 9,894 bytes), `web/first-visit.html`
(`d973ee06…`, 81,155 bytes), `installer/first_visit.py` (`d40cee4b…`, 131,231 bytes) and
`templates/verify.html` (`1a884458…`, 76,732 bytes) after the dead `.download` rule left it,
with `scripts/backup.py` (`a9640860…`) and `scripts/heartbeat.py` (`ee5d1230…`) unchanged.
The installer is `56d5aabd…` (1,876,931 bytes), the manifest `7ced4207…` (51,894 bytes,
`main`'s fresh-root build re-derived) and `release/release.json` `c3cb7098…` (5,062 bytes),
which names `2026.12.09-1` at `2026-12-09T03:07:00Z`. `--self-test` prints `self-test: PASS`
and `tools/recut_release.py --check` is rc=0 with four signatures. The change-log keeps
`main`'s `v3.13k`/`v3.13l` rows and renumbers this branch's six to `v3.13m`–`v3.13r`.
**The fifth cut of `2026.12.13-1` (ODL-1051's first-visit convention pass on the tree that merges `main` `81b85710…`, after `main`'s fourth cut of the same id).** `main` minted `2026.12.13-1` for `t_2c7dbd1a` (the OS ships no browser and pins the twenty library packages Hermes's PM Chromium links against) and then re-stamped the same id as its fourth cut (`t_5e28a4a5`: a release id orders releases and `generated_at` orders cuts of one id; that cut moved the document to `2026-12-13T20:39:01Z` and the pin, and no embedded byte), so the merge conflicted on the whole release chain and on the three bundle-hash records. The page is resolved on v3.13's blocks with the card's convention work re-applied: the reset form's recovery-code hint (`#code-hint`, which the field points at) and the same hint under the done page's code, the wrong-password line inside its field 8 px under the input (the page's own `.form-err` rule removed, so the shared sheet's `.err` governs), the `≤560` gate's 8 px reason rhythm, and the tenant `/verify` program's `style-src 'self'` so the sheet its page links loads, with that page's report-table link at 44 px. `installer/embed_first_visit.py` and `installer/embed_verify.py` wrote `installer/first_visit.py` (`275e8316…`, 131,479 bytes), `web/first-visit.html` (`336de790…`, 81,541 bytes), `web/odile.css` (`531d4939…`, 9,894 bytes), `templates/verify.html` (`5e145151…`, 77,026 bytes) and `verify/verify.py` (`2ff5a730…`, 66,415 bytes), with `scripts/backup.py` (`4a37a5c3…`), `scripts/heartbeat.py` (`72fcdb1f…`) and `support/odile_support.py` (`d5a4d914…`) unchanged, and `tools/recut_release.py` re-derived and re-signed the chain: installer `d981024d…` (1,881,267 bytes), manifest `de1c42c1…` (51,894 bytes) and `release/release.json` `d132b57f…` (6,672 bytes, `2026.12.13-1` at `2026-12-14T00:35:13Z`), which `odile-verify.pin` names. `--self-test` prints `self-test: PASS`; `tools/recut_release.py --check` is rc=0 with four signatures. This cut supersedes `main`'s fourth cut of the same id (document `012f3a2f…`, 4,638 bytes) and this card's own second cut (`9ee3d9df…`, 5,078 bytes), and its stamp is later than both, so a tenant on either takes it without `--allow-downgrade`. `main`'s later heads through commit `8f9c8f14` — the gate's merge tree — move no byte under `release/`, `installer/`, `web/`, `templates/`, `verify/`, `scripts/`, `support/`, `app.py` or `odile-verify.pin`; their eight changed paths are two `deploy/image/` scripts, three `docs/architecture/ADR-*` records, `odilectl/restore.py`, `seed/seed.py` and one comment line in `tests/test_first_visit.py`. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 B and §4.4's command block checks `e4f147e7…`; the change-log keeps `main`'s rows through `v3.13v` and numbers this card's row `v3.13w`. No palette, typeface or approved sentence moved. Committed, not deployed.

**The sixth cut of `2026.12.13-1` (ODL-1055's recovery-grammar rename, on `main` commit `1ee10ccd…`).** The card was written to rename the recovery file's `Instance:` field label, and that label had already left with v3.13: the page writes no file, `RECOVERY_TEXT` and `RECOVERY_INSTANCE_RE` are gone, and the legacy reader takes the password, tenant and repository lines — so a file saved before this card still restores, which `tests/test_first_visit.py::LegacyReaderTests::test_both_label_spellings_parse_to_the_same_fields` proves by parsing an `Instance:` file and the same file with `Machine:` to identical fields. What moved is the grammar that still spoke the retired noun: the restore unit's status line reads `restore: this machine is not a rebuild (the seed names no previous machine)` (the seed's `previous_instance` state key keeps its name), `scripts/heartbeat.py` renames its own refusal and its `--instance-id` help to the machine id, and the two protocol entries ODL-1047 allow-listed in `tools/lexicon_lint.py` have both retired — the recovery label with v3.13, the restore line here — so the allow-list is the deck's three `docs/CLAIMS.md` sentences and `tests/test_lexicon.py` pins three entries with no dead one. `installer/embed_first_visit.py` re-pinned `installer/first_visit.py` (`7de770a3…`, 131,478 bytes) and `scripts/heartbeat.py` (`81f8b8c0…`, 35,826 bytes), with `web/first-visit.html` (`336de790…`), `web/odile.css` (`531d4939…`), `templates/verify.html` (`5e145151…`), `verify/verify.py` (`2ff5a730…`), `scripts/backup.py` (`4a37a5c3…`) and `support/odile_support.py` (`d5a4d914…`) unchanged, and `tools/recut_release.py` re-derived and re-signed the chain: installer `dddb64db…` (1,881,259 bytes), manifest `d5044ec5…` (51,894 bytes) and `release/release.json` `792a8c10…` (8,455 bytes, `2026.12.13-1` at `2026-12-14T03:34:21Z`), which `odile-verify.pin` names. `--self-test` prints `self-test: PASS`; `tools/recut_release.py --check` is rc=0 with four signatures. This cut supersedes `main`'s fifth cut of the same id (document `d132b57f…`, 6,672 bytes) and its stamp is later, so a tenant on it takes this document without `--allow-downgrade`. The pin is one of the five reviewed files in the archive, so the bundle is 20,620 B and §4.4's command block checks `b7604dde…`; the change-log keeps `main`'s rows through `v3.13w` and numbers this card's row `v3.13x`. No page, template, palette, typeface or approved sentence moved. Committed, not deployed.

**The `2026.12.13-1` cut (t_2c7dbd1a: the OS ships no browser and pins the libraries Hermes's browser needs; re-cut on the merged tree over the v3.13 follow-up's cut of `2026.12.09-1`).** Savio (2026-12-10) asked for Hermes's Chromium to stay the default and the OS to install no optional one, so `installer/odile_install.py` sets `OS_OPTIONAL_PINS = {}` and keeps only the mechanism: `ensure_packages` still converges an optional pin best-effort when one exists and still never falls back to "latest", `apt_package_specs(optional=True)` now equals `apt_package_specs()`, and the self-test check that read `the optional browser is pinned too` reads `no optional OS package is installed (the OS ships no browser)`. Measurement then corrected the card's premise: the Debian package was not unused — it was the only thing installing the shared libraries the pinned PM Chromium links against (on a bare Debian 13 root at this snapshot `ldd` on that binary reports 20 `not found` libraries, and 0 once the package is installed; §6.1 carries both runs). So the OS now pins `BROWSER_LIBRARY_PINS` — the same 20 trixie names Hermes's own Dockerfile declares for exactly this reason, plus `fonts-dejavu-core`, which the retired package also brought — inside `OS_PACKAGE_PINS` as required: 30 packages, no browser binary, and a second self-test check (`the PM Chromium's libraries are pinned and no browser package is`) guards the pair. Hermes drives its own PM Chromium, downloaded lazily on the first `browser_exec`; the installer sets no `browser.executable_path` and `security.allow_lazy_installs` stays true (`--skip-browser` is Hermes's own installer flag and stays). `--manifest`'s `os_optional_packages` is `{}` and its `os_packages` carries all 30, and at the cut `scripts/manifest.py` needed no change for that to be true (`diff` against the follow-up cut's `f85dc2b7…` prints one line, `installer_sha256`, `b3a70f9b…` → `a98bf382…`) — but its tenant read was still a nine-name list, so it now reads the installer's own `os_packages` with `dpkg-query` and keeps no package set of its own (round 2, `tests/test_manifest.py::InstallerPinAgreementTests`); that file is not hashed by the release document, so the signed chain still names this tree. The branch first cut this id on its own base (installer `72179e9a…`, 1,879,812 bytes); `main` then landed ODL-1056 and the v3.13 follow-up's re-cut of `2026.12.09-1` at commit `42bb3554` (installer `b3a70f9b…`, manifest `f85dc2b7…`, `release/release.json` `dbd5da2b…`, 5,792 bytes), so the branch was rebased onto that head and the cut re-ran on the merged tree: the installer is `a98bf382…` (1,879,857 bytes), carrying the follow-up's heartbeat pin (`72fcdb1f…`) and backup pin (`4a37a5c3…`) beside this card's table, the manifest `6ad625e0…` (51,894 bytes) and `release/release.json` `1c6007fe…` (3,274 bytes), which names `2026.12.13-1` at `2026-12-13T15:04:32Z` and is the document `odile-verify.pin` (`6692716d…`, 2,680 bytes) names. A fourth review round then found the installer's own step-5 summary — printed by `--print-source` — still calling the browser a best-effort package in the same file that installs none, so the installer moved again and `tools/recut_release.py` re-derived and re-signed the pair under the same id (round 4; the bytes and sizes above are that cut) and the signed notes' "no … script byte moved" sentence now names `scripts/manifest.py` as the one script that moved. `main` has advanced to commit `670b9f6b` since the cut without moving the release chain: `git diff --stat 42bb3554..670b9f6b` names six files, none of them the installer, manifest, release document or pin. `--self-test` prints `self-test: PASS`, `tools/recut_release.py --check` is rc=0 with four signatures, and the id ledger is empty for `2026.12.13-*`: no other ref carries it. A machine installed before this cut keeps the Debian package it already has until it is rebuilt or upgraded; purging it is a separate cleanup. Committed, not deployed.

**The `2026.12.04-1` cut (ODL-1003: the first visit's sign-in and recovery
code, the machine's `/verify`, and the three first-hour emails, over
`2026.11.28-3`).** The reviewed pages are re-embedded, not edited here:
`templates/verify.html` (`d45a5960…`, 81,210 bytes) and `web/first-visit.html`
(`8e9a6250…`, 89,204 bytes) are the Designer-approved bytes after the brand
rounds, and `installer/first_visit.py` (`da434c74…`, 124,853 bytes) carries
both pins after `installer/embed_first_visit.py` and
`installer/embed_verify.py`. The installer is `adf7b030…` (1,810,745 bytes),
byte-identical to the branch's pre-merge cut, because merging `main` into this
branch moved no embedded source. The manifest is `24e06b17…` (49,954 bytes) and
its diff against `2026.11.28-3`'s `59e1cba9…` is `installer_sha256` only: the
`6d3f7be0…` audit row, the `98e663e8…` backup row, the skill rows and the
`db8203b9…` skills bundle are `-3`'s, and `-3`'s restore-unit sandbox and
first-boot restore block are kept. `--self-test` prints `self-test: PASS`;
`--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 adf7b030…)`; `tools/recut_release.py --check` verifies
all four signatures. `release/release.json` (`54095f3e…`, 1,779 bytes) names
`2026.12.04-1` at `2026-12-04T17:47:00Z`. It is committed, not deployed. The id
ledger: `2026.11.28-3` was the newest cut, no ref carries a `2026.12.04-*` id,
and this card's `2026.12.04-1` is later than every cut before it by
`generated_at` (17:47Z); the `2026.11.28-3` row above keeps its id and its
bytes and is not reused.

**The `2026.12.04-3` cut (ODL-1007: the three tenant skills say “email”, not
“address”, over `2026.12.04-1`).** `installer/embed_tenant.py` re-embedded
`skills/odile-first-run/SKILL.md` (8,205 bytes), `skills/odile-help/SKILL.md`
(6,270 bytes) and `skills/odile-recipes/SKILL.md` (24,645 bytes): the first-run
ritual and the recipes now ask “Which email address?”, the seed line says the
seed carries no email, the help skill's one line ends “the email address”, and
the close keeps its guard — “in your inbox at the email address you gave, if
you gave one” — so it stays true when the user said no to email. The two
`{"to": "<address>"}` payloads stay byte-identical. The installer is
`748a582c…` (1,810,792 bytes) and the manifest `7050b05f…` (49,954 bytes); its
diff against `2026.12.04-1`'s `24e06b17…` is `installer_sha256` and three skill
rows — `odile-first-run` `9be74ed8…` → `98b05ddc…`, `odile-help` `562888b2…` →
`0aa49d3c…`, `odile-recipes` `042ee31b…` → `738cb640…` — while the `6d3f7be0…`
audit row, the `98e663e8…` backup row, the `b9bb5d9a…` `skills_bundle_sha256`
and the other 45 skill rows stay. `release/skills.tar.gz` is `a65d9f0a…`
(855,821 bytes) and carries the three new files byte-identically. `--self-test`
prints `self-test: PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub`
prints `signature: OK (sha256 748a582c…)`; `tools/recut_release.py --check`
verifies all four signatures. `release/release.json` (`0d1de911…`, 2,316 bytes)
names `2026.12.04-3` at `2026-12-04T23:45:00Z`, cut from the fresh scratch root
`/var/tmp/odile-ODL-1007-sim` the shipped installer made
(`installer/sim_tenant.py --reset --apply`, 29/29; run 2 `tenant: same`, 0
writes). It is committed, not deployed: measured 2026-12-04T23:42Z the URL
serves `2026.11.28-3` (`c5b824e1…`, 1,723,934 bytes; manifest `59e1cba9…`). The
id ledger: the card names `2026.12.4-1`, but ODL-1003 already took the day's
first cut as `2026.12.04-1`, and this branch's pre-review cut `2026.12.04-2` is
superseded before any merge by the guard's restoration, so this is the next free
suffix under the repository's zero-padded day, later than every cut before it by
`generated_at` (23:45Z); no other ref carries it. The vendor script at
`https://hermes-agent.nousresearch.com/install.sh` changed after the installer's
`c73dad4d…` pin was cut (measured 2026-12-04T23:40Z it served `8d965a52…`,
69,661 bytes), so the simulation answered that one URL with this host's copy of
the pinned 68,015-byte script; the shipped installer bytes and the pin are
unchanged, and the pin bump is a separate card.

**The `2026.12.04-4` cut (ODL-1020: the fresh workspace — Simple, one
sentence, no usage offer, over `2026.12.04-3`).** The installer now carries the
brand script's two workspace defaults and the tenant's answer to the
shared-metrics offer. `templates/webapp-brand.js` (`5dda5138…`, 18,163 bytes,
byte-identical to `deploy/image/webapp-brand.js` and to the embedded literal)
seeds `hermes.desktop.interfaceMode.v1 = 'simple'` once behind the local marker
`odile-webapp-interface-mode-seeded` (deliberately outside `hermes.desktop.*`,
which syncs to the machine store), so a later Advanced choice survives a
reload; the empty chat's wordmark line is hidden and its body is one sentence in
the sheet's chat-prose role — 16 px / 1.6 / 0 tracking / `--ink`, written in the
same `textContent` write as the sentence, with the intro hidden until that write
lands so the vendor copy never paints at 390 or 1440; the demo host
(`demo.odile.fyi`) stands down so its chrome keeps the 32 px wordmark and its
own lede. `ensure_telemetry` writes `telemetry.shared_metrics {enabled: false,
send: false, offer_version: 2}` into the tenant `config.yaml` only when the
section is absent, so a Settings opt-in is never overwritten. The installer is
`38aebb3d…` (1,821,531 bytes) and the manifest `4fd88271…` (49,954 bytes); the
manifest's diff against `-3`'s `7050b05f…` is `installer_sha256` only (the
`6d3f7be0…` audit row, the `98e663e8…` backup row, the 48 skill rows and the
`b9bb5d9a…` `skills_bundle_sha256` are `-3`'s). `--self-test` prints
`self-test: PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub`
prints `signature: OK (sha256 38aebb3d…)`; `tools/recut_release.py --check`
verifies all four signatures. `release/release.json` (`c59ca289…`, 2,906 bytes)
names `2026.12.04-4` at `2026-12-07T12:16:00Z`. It is committed, not deployed.
The id ledger: `2026.12.04-3` is ODL-1007's cut (installer `748a582c…`,
1,810,792 bytes) and keeps its id and its bytes; no other ref carries `-4`, and
it is later than every cut before it by `generated_at` (12:16Z on 2026-12-07).

**The `2026.12.04-5` cut (ODL-1020 round 4: the empty chat's sentence held
across the app's own New session, over `2026.12.04-4`).** The app's New session
does not remount the intro: it re-texts the same paragraph in place, so the
brand script's one-time `data-odile-intro` mark outlived the sentence it
certified and the paragraph reverted to the vendor's rotating line
(`Search the repo, edit files, run tests, open PRs…` at 1440,
`Ask a question, paste an error, or point me at a repo…` at 390) until a
reload. The script now compares the text on every scan
(`body.textContent !== INTRO_SENTENCE`), re-applies the chat-prose row and the
wordmark hide on every pass, and treats a `characterData`/`childList` change
inside the intro (a text-node write, not an element insertion) as a scan
trigger. `templates/webapp-brand.js` is `d13c8170…` (19,286 bytes,
byte-identical to `deploy/image/webapp-brand.js` and to the embedded literal).
The installer is `0f800605…` (1,822,937 bytes) and the manifest `8ff93294…`
(49,954 bytes); the manifest's diff against `-4`'s `4fd88271…` is
`installer_sha256` only (the `6d3f7be0…` audit row, the `98e663e8…` backup row,
the 48 skill rows and the `b9bb5d9a…` `skills_bundle_sha256` are `-4`'s).
`--self-test` prints `self-test: PASS` (it gained one row: the sentence is held
across the New session); `--verify-signature` prints
`signature: OK (sha256 0f800605…)`; `tools/recut_release.py --check` verifies
all four signatures. `release/release.json` (`593d7574…`, 3,584 bytes) names
`2026.12.04-5` at `2026-12-07T14:11:00Z`. It is committed, not deployed. The id
ledger: `2026.12.04-4` is this card's round-3 cut (installer `38aebb3d…`,
1,821,531 bytes), superseded before merge by this round and keeping its id and
its row; no other ref carries `-5`, and it is later than every cut before it by
`generated_at` (14:11Z on 2026-12-07).

**The `2026.11.27-1` cut (ODL-937: the rebuilt machine's first visit, over
`2026.11.26-1`).** A seed that carries `backup.previous_instance` now makes
`/first-visit` the recovery-file paste before the sign-in (ADR-004 §5.3,
ADR-backup §7.2): the paste is parsed by the installer's `RECOVERY_PASSWORD_RE`,
refused on its own `Tenant:`/`Repository:` lines before restic, and written into
`/etc/odile/recovery.txt` regenerated for this machine — the same password, the
new `Instance:` and certificate, the repository, the pinned host-key line with
its `SHA256:` fingerprint and the read-only key, whose two commands carry
`--no-lock`. `odile-restore.service` (a root oneshot admitted only by
`ConditionPathExists=/etc/odile/recovery.txt`) runs `first_visit.py --restore`:
stop the timer and the agent, `backup.py restore <seed backup_snapshot|latest>
--target / --include <home>`, write the seed's `sign_in_hash` back over the
restored `.env`, start the agent, take one fresh snapshot, start the timer; the
page shows the restored id (first 12 hex) and its time with a meta refresh and
no JavaScript. The sealed-password rebuild path is retired — `--backup-password-file`
and `/var/lib/odile/seed-rebuilds.json` have no writer or reader left in the
tracked tree — and `scripts/backup.py` gains `snapshot-info` and propagates
restic exit 12 from `restore` (`98e663e8…`, 55,638 bytes). `installer/first_visit.py`
is `122,305` bytes (page `8203fc99…`, 49,175 bytes) after
`installer/embed_first_visit.py`; `installer/embed_backup.py` re-pins the backup
program; no skill, template or other embedded program changed, so the manifest's
diff against `-1`'s is `installer_sha256` and `backup_sha256` only (the
`6d3f7be0…` audit row, the 48 skill rows and the `5bcfda72…`
`skills_bundle_sha256` are `-1`'s). The brand confirmation round re-embedded the
same two files (the mono `.stamp` under `Your data is back.`, `overflow-wrap` on
the heading, the sheet's textarea values, the 2 px progress rule, and the meta
refresh in `<head>`) and re-cut the pair: the installer is `891eb7db…`
(1,720,943 bytes) and the manifest `2f113ceb…` (50,044 bytes); `--self-test`
prints `self-test: PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub`
prints `signature: OK (sha256 891eb7db…)`; a one-byte edit reads `54515936…`
(1,720,944 bytes) and `signature: BAD`, exit 3. `release/release.json`
(`eb6dceb9…`, 2,294 bytes) names `2026.11.27-1` at `2026-11-27T12:20:00Z`. It is
committed, not deployed: measured 2026-11-27T13:49Z the URL serves the deployed
`2026.11.23-4` (`84860db3…`, 1,576,209 bytes; manifest `7a217601…`). The id
ledger: `2026.11.26-1` is ODL-933's cut on `main`, and `2026.11.27-1` is this
card's cut over it, later than every cut before it by `generated_at` (12:20Z); no
other ref carries `2026.11.27-1`.

**The `2026.11.25-4` cut (ODL-950: the upgrade consent fact over the existing
heartbeat, over `2026.11.25-2`).** `scripts/heartbeat.py` travels inside the
installer byte for byte (`51981cec…`, 34,356 bytes) and now validates one new
object, `facts.upgrade = {release, window, origin, request_id}`, against the
served release document, stores the beat and one `upgrade_windows` row in one
transaction, and answers with one added `upgrade` key; HQ books the window and
queues the owner's booking email once per row. `installer/embed_first_visit.py`
re-pins only that program over `-2`'s `installer/first_visit.py` (`5dd8c97a…`),
`web/first-visit.html` (`d69f6abb…`) and `verify/verify.py` (`a1ac889e…`);
`templates/verify.html` (`1f5314db…`), `installer/access_report.sh`
(`7c5629c2…`) and every skill row are unchanged, so the manifest's diff against
`-2`'s is `installer_sha256` only. The installer is `b3678523…` (1,640,996
bytes) and the manifest `48ca0c7e…` (50,044 bytes); `--self-test` prints
`self-test: PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub`
prints `signature: OK (sha256 b3678523…)`; a one-byte edit reads `e55392cc…`
(1,640,997 bytes) and `signature: BAD`, exit 3. `release/release.json`
(`4b2b1761…`, 1,554 bytes) names `2026.11.25-4` at `2026-11-26T10:06:00Z`. It is
committed, not deployed: measured 2026-11-26T10:05Z the URL serves the deployed
`2026.11.23-4` (`84860db3…`, 1,576,209 bytes; manifest `7a217601…`). The id
ledger: `-1` is the access-report re-cut, `-2` is main's `/verify`-pace cut over
it, `-3` was this branch's pre-merge cut (superseded before any merge), and `-4`
is this cut over `-2`, later than every cut by `generated_at`; no other ref
carries `2026.11.25-4`.

**The `2026.11.25-2` cut (the ODL-947 follow-up: `/verify`'s pace and the done
page's heading, over `2026.11.25-1`).** The machine's own `/verify` page ran
`odile-audit` on every request: 21.6 / 20.7 / 20.7 s on the 1 vCPU Nano the cut
was tested on (`odl-12bceb.test.odile.fyi`, release 2026.11.23-5).
`verify/verify.py` now keeps one audit answer for `--audit-ttl` seconds (20)
under `--serve`, serves a stale answer at once while one background thread reads
a new one, never keeps a failed answer, and prints `audit as of <UTC>` beside
the stamp whenever an earlier request read the audit it shows; the rows, the
verdicts and the per-row provenance are unchanged, and the same 21-row page
measured 0.159 / 0.138 / 0.143 s on that Nano. The first visit's done page says
"You are signed in." on the seeded login path and keeps "Your sign-in is set."
on the classic setup, with the recovery code, the one-time download and the
state write unchanged. `installer/embed_verify.py` re-pins `verify/verify.py`
(`a1ac889e…`, 57,492 bytes); `installer/embed_first_visit.py` re-pins
`installer/first_visit.py` (`5dd8c97a…`, 87,140 bytes) and
`web/first-visit.html` (`d69f6abb…`, 47,046 bytes); `templates/verify.html`
(`1f5314db…`) and `installer/access_report.sh` (`7c5629c2…`, `-1`'s) are
unchanged. The installer is `7b8b34e3…` (1,640,715 bytes) and the manifest
`4046d8f0…` (50,044 bytes); the manifest's diff against `-1`'s is
`installer_sha256` only. `--self-test` prints `self-test: PASS`;
`--verify-signature` prints `signature: OK (sha256 7b8b34e3…)`; a one-byte edit
reads `a473bf54…` (1,640,716 bytes) and `signature: BAD`, exit 3.
`release/release.json` (`7b5e94ca…`, 3,200 bytes) names `2026.11.25-2` at
`2026-11-26T03:08:00Z`. It is committed, not deployed: measured
2026-11-25T23:22Z the URL serves the deployed `2026.11.23-4` (`84860db3…`,
1,576,209 bytes; manifest `7a217601…`). The id ledger: `-1` is the access-report
re-cut (2026-11-26T00:35:02Z, over `-9`), and `-2` is this cut over `-1`, later
than every cut by `generated_at`; no other ref carries `2026.11.25-2`.
`2026.11.25-1` was also cut independently on `odl/ODL-947-firstboot-halves`
(2026-11-25T11:08Z), which merged as the same id at 00:35Z.

**The `2026.11.25-1` cut (ODL-947 follow-up: the access report is checked
against a number this boot can have).** `installer/embed_verify.py` re-pinned one
file, `installer/access_report.sh` (`7c5629c2…`, 5,322 bytes): the wrapper read
the image pin and passed it as the reporter's `--expect`, and a pin is a *file's*
measurement — the UKI is built with an empty command line and the machine passes
its own line at launch, so the launch measurement covers the per-machine tokens
and the vCPU count. Measured on ODL-947's cold walk: the pin was `d1aa68fb…` from
`uki.sh --vcpus 2` and the 1 vCPU machine's own report was `9f2bc74b…`, so the seal
row failed at every boot, `odile-access-report.service` ended `failed` and the
release setup still exited `rc=0` (console-final.txt:625,652,757). The wrapper now
compares the pin when this boot's own report agrees with it and otherwise reports
with the boot's measurement, naming both numbers on one line — the rule
`odile-release-setup.sh` already applied to the installer's `--expect`. The
installer's `--self-test` pins both halves and now also pins the boot report's
path into its fixture (its default is the guest's, and the host that runs the
self-test has one). `tools/recut_release.py` re-derived and re-signed the pair;
`--check` prints eleven `ok` lines (the pin line runs only where the HQ-only hook
source `spike/sealed-unlock/initramfs/bb-sealed-unlock` sits beside
`deploy/image/tenant-image.pin`, as it does on HQ, and then reads
`ok pin hook_sha256`). The installer is
`ebbe5b5a…` (1,633,588 bytes) and the manifest `a77ab004…` (50,044 bytes);
the manifest's diff against `-9`'s is `installer_sha256` only — every skill,
page, template and program row is `-9`'s, whose own diff against `-8`'s was the
same row — so no fresh-root rebuild is claimed. This cut merges `main`'s `-9`
(the ODL-947 follow-up on the seeded first boot), so the installer carries both
changes.
`--self-test` prints `self-test: PASS` on the checkout's installer;
`--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 ebbe5b5a…)`; a one-byte edit reads `50607324…`
(1,633,589 bytes) and `signature: BAD`, exit 3. `release/release.json`
(`42892a83…`, 1,882 bytes) names `2026.11.25-1` at `2026-11-26T00:35:02Z`. It is
committed, not deployed: the URL serves whatever the last `./deploy.sh` from a
`main` carrying this merge installed. The id ledger: `-9` is `main`'s ODL-947
follow-up on the seeded first boot (installer `7501b590…`, 1,630,197 bytes),
`-8` is `main`'s ODL-926 one-code cut (installer `ba8268d2…`, 1,628,513 bytes),
and `2026.11.25-1` is this cut over `-9` (2026-11-26T00:35Z), later than every
cut before it. `2026.11.25-2`, the `/verify`-pace follow-up above, is later
still, `2026.11.25-4` (ODL-950) is later than both, and `2026.11.26-1`
(ODL-933) is later than all three.

**The `2026.11.23-8` cut (ODL-926: one recovery code, over `main`'s `-6` and
t_fc412bd9's `-5`).** The card's guest half: the code no longer rotates on use
and never expires; `/first-visit/reset` accepts the same code twice and shows no
new one; `/first-visit/replace` mints a code from the same alphabet, shows it
once with the save-it checkbox and the recovery file, and retires the old hash in
the same state write; and `scripts/heartbeat.py` travels beside the service so
the new hash is pushed to HQ's `/tenant/recovery` signed with the machine's
existing heartbeat key, with a five-minute timer retrying until the account
acknowledges. The push takes the service's own `<state>.lock` for its read and,
after a 200, re-reads under that lock and writes only the two marker keys while
the pushed hash is still live, so a replace that lands while a POST is open stays
pending and is pushed by the next tick instead of being overwritten. Round 2's
must was exactly that race: the stale copy restored the retired hash, verified
the old code again and marked the new one as pushed.
`installer/embed_first_visit.py` re-pinned `web/first-visit.html`
(`801a1303…`, 47,050 bytes — the brand round cuts the sign-in page's false
"replace it" foot, gives consecutive notes the sheet's 16 px gap and cuts the
unlanded account-follow sentence), `installer/first_visit.py` (`e69d80d7…`,
86,172 bytes) and `scripts/heartbeat.py` (`2459ca264d7c…`, 34,075
bytes); the merge of `main` `8ad9145` also re-embeds `templates/verify.html`
(`1f5314db…`), the `odile-help` skill (`62fac689…`), the first-run skill
(`d95b5061…`, the `-6` change) and the skills tarball (`9a10a63e…`, 852,667
bytes), so the installer carries `-6`, `-5`, ODL-929's `-4` and this cut.
`tools/recut_release.py` re-derived and re-signed the pair; `--check` prints its
eleven `ok` lines in a card worktree and, on HQ, a twelfth `ok pin hook_sha256`
line (the cutter runs that block only where the HQ-only hook source
`spike/sealed-unlock/initramfs/bb-sealed-unlock` sits beside
`deploy/image/tenant-image.pin`); none of these checks prints a `warn`.
The installer is
`ba8268d2…` (1,628,513 bytes) and the manifest `c574552f…` (50,044
bytes); the manifest's diff against `-6`'s is `installer_sha256` only — the
`6d3f7be0…` audit row, the `d9c4278a…` backup row, the 48 skill rows and
`skills_bundle_sha256` are `-6`'s, so no fresh-root rebuild is claimed.
`--self-test` prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256
ba8268d2…)`; a one-byte edit reads `3d199940…` (1,628,514 bytes)
and `signature: BAD`, exit 3. `release/release.json` (`8debc19d…`,
2,186 bytes) names `2026.11.23-8` at `2026-11-24T06:12:52Z`. It is
committed, not deployed: measured 2026-11-24T06:12Z the URL serves the deployed
`2026.11.23-4` (`84860db3…`, 1,576,209 bytes; manifest `7a217601…`), and it
still did at 2026-11-26T19:52Z. The id ledger: `-5` is `main`'s t_fc412bd9 cut
(21:01:30Z, `580f2ad3…`/`e97266f0…`), `-6` is `main`'s ODL-925 follow-up cut
(installer `f8bde596…`, 1,576,241 bytes, manifest `9d6e3b9e…`), and `-7` was
cut twice before any merge — this follow-up's first cut (2026-11-24T01:15Z) and
ODL-947's (2026-11-25T05:40Z, below); no ref carries `-7` now. `-8` itself
has two forms: `odl/ODL-926` carried `2f2f541e…`/`62a70158…` at
2026-11-24T01:55Z, and this document is the 06:12:52Z re-cut
(`ba8268d2…`/`c574552f…`) that merged as `bdc63e6`. By `generated_at`, `-8` is
later than the cuts it re-cut (`-6`, `-5`, `-4`) but not the newest cut on the
board: the sweep of every `refs/heads` and `refs/remotes` at 2026-11-26T19:52Z
also carries `2026.11.23-9` (2026-11-25T09:20Z), `2026.11.25-1` (26 Nov
00:35Z), `2026.11.25-2` (03:08Z), `2026.11.25-4` (`main`, 10:06Z) and
`2026.11.26-1` (`odl/ODL-933`, 12:18:06Z), all later.

**The `2026.11.23-9` cut (the ODL-947 follow-up: the seeded first boot writes
the seed's verifier before the state says it is set).** Release `2026.11.23-5`'s
first boot wrote `/etc/odile/first-visit.json` with `signin_set_at` set on the
seed's mere presence, before the installer ran. `install-stack.sh`'s production
branch trusted that stamp, kept the image's placeholder `.env`, and the release
installer's `ensure_env` kept it too, so the first-visit page served a login
whose password nobody knew (A2's cold walk §2.6; the registration password was
refused, `POST /auth/password-login` 401). The pre-installer state now starts
unstamped; `install-stack.sh` writes the seed's verifier when the `.env` does
not hold it and stamps only after that write; `installer.ensure_env` does the
same on a run that finds a placeholder and keeps a hash the owner's own visit
recorded (`used_at`/`first_login_at`). The head merges `main`'s `bdc63e6`
(ODL-926's `-8`), and the installer re-embeds no surface, so the manifest's
diff against `-8` is `installer_sha256` alone — the `6d3f7be0…` audit row, the
`d9c4278a…` backup row, the 48 skill rows and `skills_bundle_sha256`
(`9a10a63e…`, 852,667 bytes) are `-8`'s, so no fresh-root rebuild is claimed.
The installer is `7501b590…` (1,630,197 bytes) and the manifest `fcefd9c4…`
(50,044 bytes); `--self-test` prints `self-test: PASS` on the checkout's
installer and on `release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 7501b590…)`; a
one-byte edit reads `22914d1f…` (1,630,198 bytes) and `signature: BAD`, exit 3;
`tools/recut_release.py --check` prints eleven `ok` lines. `release/release.json`
(`45fe6828…`, 2,840 bytes) names `2026.11.23-9` at `2026-11-25T09:20:00Z`. It is
committed, not deployed: measured 2026-11-25T09:20Z, the URL serves the
deployed `2026.11.23-4` (`84860db3…`, 1,576,209 bytes; manifest `7a217601…`).
The id ledger: `-5` is t_fc412bd9's `/verify` header-margin cut
(2026-11-23T21:01:30Z), `-6` is the ODL-925 follow-up's first-run-close cut
(2026-11-24T01:45:00Z), `-7` is this card's pre-merge cut on
`odl/ODL-947-signin` (2026-11-25T05:40:00Z), superseded before any merge, `-8`
is `main`'s ODL-926 one-code re-cut (2026-11-24T06:12:52Z), and `-9` is later
than every cut before it by `generated_at` (2026-11-25T09:20:00Z).

**The `2026.11.23-7` cut (this card's pre-merge cut, superseded before any
merge).** The ODL-947 follow-up's own signed pair before `main` took ODL-926's
`-8`: installer `44fad8b0…` (1,577,925 bytes) and manifest `f93f9b6c…`
(50,044 bytes; its diff against `-6` is `installer_sha256` alone), with
`release/release.json` `04a45212…` (1,384 bytes) naming `2026.11.23-7` at
`2026-11-25T05:40:00Z`, `signature: OK (sha256 44fad8b0…)` and a one-byte edit
`7d55f8b9…` (1,577,926 bytes) reading `signature: BAD`, exit 3. It was cut on a
head whose `main` was `e7c5d17`+`3d0ce58`; the merge with `bdc63e6` conflicts
in the signed pair and the runbook rows, so the merged head is re-cut as `-9`
and this id names no merged tree.

**The `2026.11.23-6` cut (the ODL-925 follow-up: the first-run close names no
unlock).** The tenant first-run skill's closing sentence said a job "runs when
you unlock" — false under the sealed boot, where the disk unlocks on the boot the
user verifies and the machine comes back by itself. It now carries the deck's
repeating-job row (A11) as a verbatim subset: "… and if it was due while the
machine was down, it runs when the machine comes back up." No new public
sentence. The skill travels inside the installer, so `installer/embed_tenant.py`
re-embeds it and `TENANT_SKILLS` pins its sha256 (`d95b5061…`, 8,167 bytes).
The skill and the tarball come from the fresh scratch root the first `-6`
record made (`sim_tenant.py --reset --apply` on `/var/tmp/odile-925sc/cand`,
run in a private mount namespace over a copied seed ledger, 29/29; run 1
exited 0 in 3m 36s, run 2 read `tenant: same` with 0 write lines), and that
root's installed `skills/odile-first-run/SKILL.md` is byte-identical to the
checkout's (`cmp` exit 0; both `d95b5061…`). At the merged head the skill
rides in the same installer as t_fc412bd9's `/verify` page, so the installer
is `f8bde596…` (1,576,241 bytes) and the manifest `9d6e3b9e…` (50,044 bytes);
the manifest's diff against `2026.11.23-4` is `installer_sha256`, the
`odile-first-run` tree row (`1c89d90b…` → `9be74ed8…`) and `generated_at`
— the `6d3f7be0…` audit row, the `d9c4278a…` backup row, the other 47 skill
rows and `skills_bundle_sha256` `5bcfda72…` (the `skills/.bundled_manifest`;
no skill was added or removed, so it is unchanged), and `skills.tar.gz` is
the fresh root's build (`9a10a63e…`, 852,667 bytes, carrying the new skill).
`--self-test` prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 f8bde596…)`; a
one-byte edit reads `e68f3485…` (1,576,242 bytes) and `signature: BAD`, exit 3;
`tools/recut_release.py --check` prints eleven `ok` lines. The id
`2026.11.23-6` keeps the record the first re-cut wrote: the manifest's own
`generated_at` is still `2026-11-23T22:45:00Z` (that root's build), and
`release/release.json` (`756fdb5b…`, 1,394 bytes) names `2026.11.23-6` at
`2026-11-24T01:45:00Z`. It is committed, not deployed: measured
2026-11-24T01:41Z, the URL serves the deployed `2026.11.23-4` (`84860db3…`,
1,576,209 bytes; manifest `7a217601…`). The id ledger: `-4` is ODL-929's
`/verify`-page and installed-help cut (16:45Z); `-5` is t_fc412bd9's `/verify`
header-margin cut (21:01:30Z; installer `580f2ad3…`, 1,576,209 bytes, manifest
`e97266f0…`, `release.json` `4e803fdb…`, 1,748 bytes), merged to `main` at
01:09:40Z; and `2026.11.23-6` is later than every cut by `generated_at`
(01:45:00Z) and on no other ref (every `refs/heads` and `refs/remotes` swept
at the cut).

**The `2026.11.23-5` cut (t_fc412bd9: the tenant `/verify` header clears the
wordmark's 16 px floor, over ODL-929's B-once page).** The page's header
carries the 32 px wordmark alone, and its ≤560 `.top` margin of 24 px left the
mark's box 12.0 px above the h1 — 4 px under BRAND.md §Name and mark's 16 px
clear space. The rule is now 32 px (the sheet's 4 px scale; the 28 px a probe
proposed first is off-scale). The page travels byte for byte inside the
installer, so `installer/embed_verify.py` re-pinned `templates/verify.html`
(`1f5314db…`, 42,959 bytes — ODL-929's page plus this one CSS line;
`verify/verify.py` `4dec0ddf…` and the four other embedded programs unchanged)
on the head that merges ODL-929's `-4`, and the installer's diff against that
head is that pin and the one CSS line. `tools/recut_release.py` re-derived and
re-signed the pair; `--check` prints eleven `ok` lines (the pin line is absent
because the hook source `spike/sealed-unlock/initramfs/bb-sealed-unlock` is
HQ-only and not in this checkout; `deploy/image/tenant-image.pin` is not in the
diff against `main`). The installer is `580f2ad3…` (1,576,209 bytes) and the
manifest `e97266f0…` (50,044 bytes); the manifest's diff against `-4`'s is one
line, `installer_sha256` — the `6d3f7be0…` audit row, the `d9c4278a…` backup
row, the 48 skill rows and `skills_bundle_sha256` are `-4`'s, so no fresh-root
rebuild is claimed. `--self-test` prints `self-test: PASS` on the checkout's
installer and on `release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 580f2ad3…)`; a
one-byte edit reads `65886037…` (1,576,210 bytes) and `signature: BAD`, exit 3.
`release/release.json` (`4e803fdb…`, 1,748 bytes) names `2026.11.23-5` at
`2026-11-23T21:01:30Z`. It is committed, not deployed: measured
2026-11-23T16:02Z the URL serves the deployed `2026.11.23-1` (`48d5b48a…`,
1,563,412 bytes; manifest `a263d35b…`). The id ledger: `-2` and `-3` are
ODL-925's cuts (01:33Z and 03:58Z), `-4` is ODL-929's B-once page-and-help cut
(16:45Z, `84860db3…`/`7a217601…`), and `2026.11.23-5` is later than the cuts
before it by `generated_at` (21:01:30Z) and on no other ref; `main` carries
it from 01:09:40Z, and `2026.11.23-6` is later still.

**The `2026.11.23-4` cut (ODL-929: the guest `/verify` page and the installed
help are re-cut).** Recorded here when the follow-up re-quoted the pair. The
three-powers paragraph says the boot image is compared before you sign in; the
installed help's sign-in-lost answer is D-19, its lost-code tail is D-5 (a lost
code starts a new account), its grant answer opens with D-3, and the rebuild row
names only the disk. The installer re-embeds `templates/verify.html`
(`1ce729c8…`, 42,959 bytes) and `skills/odile-help/SKILL.md` (`62fac689…`,
6,264 bytes); the installer is `84860db3…` (1,576,209 bytes) and the manifest
`7a217601…` (50,044 bytes; its diff against `-3` is `installer_sha256` and the
odile-help tree row), and `skills.tar.gz` is `c5f507b5…` (852,668 bytes).
`release/release.json` (`7a9af3fa…`, 1,329 bytes) names `2026.11.23-4` at
`2026-11-23T16:45:00Z`.

**The `2026.11.23-3` cut (ODL-925's brand round: the first-visit page as
measured).** Same card, same source change; this cut carries the findings of
the Designer's first brand pass. The page and service are re-embedded again:
the rate limit and a refused write render the state's own page with one
`role="alert"` notice (`#notice`) above the button instead of a text/plain
body; a stale `?t=` picks its block by the state — a set sign-in is "already
set" (with the reset link once a recovery code exists, and one filled link to
the tokenless `/first-visit` before it) and a machine with no sign-in points at
the tokenless page too; the classic setup footer drops D-1's registration
clause; the sign-in field names no `#password-hint`; and
`.primary::selection,.download::selection` paints paper-on-ink. The ready email
says D-7 once, followed by D-10. The embedded copies are
`installer/first_visit.py` `753417a0…` (78,550 bytes) and
`web/first-visit.html` `1a9e8615…` (45,743 bytes), pinned by
`FIRST_VISIT_SHA256` and `FIRST_VISIT_PAGE_SHA256`. The installer is
`36add6da…` (1,576,201 bytes) and the manifest `508f9d2f…` (50,044 bytes); the
manifest's diff against `2026.11.23-2` is `installer_sha256` and
`generated_at` alone — the `6d3f7be0…` audit row, the `d9c4278a…` backup row,
the 48 skill rows and `skills.tar.gz` `27d98728…` (852,651 bytes) are
unchanged, so no fresh-root manifest rebuild is claimed. `--self-test` prints
`self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 36add6da…)`; a
one-byte edit reads `e614121c…` (1,576,202 bytes) and `signature: BAD`, exit 3;
`tools/recut_release.py --check` prints eleven `ok` lines.
`release/release.json` (`c18fd043…`, 1,523 bytes) names `2026.11.23-3` at
`2026-11-23T03:58:00Z`. It is committed, not deployed. The id ledger: `-2` is
this card's B-once cut (01:33:33Z), and `2026.11.23-3` is later than every cut
by `generated_at` (03:58:00Z) and on no other ref.

**The `2026.11.23-2` cut (ODL-925: B-once — the first visit is a login).**
The first-visit page and the service it runs are re-embedded: `GET
/first-visit` is a sign-in form (one password field, no token, title `Sign in
— Odile`) when the `.env` already holds a usable sign-in, and the classic setup
page only when it does not; `?t=` answers 410 ("already set") for any value; the
state gains `first_login_at` beside `signin_set_at` in the one write; and the
page's footer carries D-1 and drops the A-era first-visit footer's two
retired clauses. The installer writes the seed's `sign_in_hash` into the
tenant `.env` before the Webapp's first boot, and the image's installer stamps
the seeded state, so the basic-auth gate accepts the registration password with
no page visited. The embedded copies are `installer/first_visit.py` `7ddf42c3…`
(76,304 bytes) and `web/first-visit.html` `98208a4c…` (45,248 bytes), pinned by
`FIRST_VISIT_SHA256` and `FIRST_VISIT_PAGE_SHA256`. The installer is
`36f1ecaf…` (1,573,463 bytes) and the manifest `e26f5fc6…` (50,044 bytes); the
manifest's diff against `2026.11.23-1` is `installer_sha256` and
`generated_at` alone — the `6d3f7be0…` audit row, the `d9c4278a…` backup row,
the 48 skill rows and `skills.tar.gz` `27d98728…` (852,651 bytes) are
unchanged, so no fresh-root manifest rebuild is claimed. `--self-test` prints
`self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 36f1ecaf…)`; a
one-byte edit reads `f55bdb52…` (1,573,464 bytes) and `signature: BAD`, exit 3;
`tools/recut_release.py --check` prints eleven `ok` lines.
`release/release.json` (`6744ffaa…`, 1,144 bytes) names `2026.11.23-2` at
`2026-11-23T01:33:33Z`. It is committed, not deployed: measured
2026-11-23T01:27Z the URL serves the deployed `2026.11.19-5` (`1d946c44…`,
1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-1` is t_fe2aee5c's
gate-label cut (00:40Z), and `2026.11.23-2` is later than every cut by
`generated_at` (01:33:33Z) and on no other ref.

**The `2026.11.23-1` cut (t_fe2aee5c: the gate row names the file that runs
it).** `gate_ok`'s docstring, the row every install prints and a self-test
comment said the gate had "the same shape as deploy_demo_site.gate_ok" and was
"reused from deploy_demo_site.py". That path is on no ref either — not a
deletion, an absence:

```sh
$ git ls-files | grep deploy_demo_site; echo $?
1
$ git log --all --oneline -- deploy/demo-host/deploy_demo_site.py; echo $?
0
$ ls deploy/demo-host/deploy_demo_site.py
ls: cannot access 'deploy/demo-host/deploy_demo_site.py': No such file or directory
$ grep -rn "def gate_ok" --include=*.py deploy installer | sed -E 's/:[0-9]+:/:/'
installer/odile_install.py:def gate_ok(anonymous_html: int, anonymous_api: int, authenticated: int) -> bool:
```

The table is asserted on this tree by `deploy/demo-host/check_demo_host.sh`:
`expect "GET / without credentials" "302"` (line 1279),
`expect "GET /api/sessions without credentials" "401"` (1320) and
`expect "GET / with the session cookie" "200"` (1349); the deploy's
`apply_demo_public.py` reads the same codes back in its restart leg. So the
docstring now says "as `deploy/demo-host/check_demo_host.sh` asserts it", the
row an install prints reads `the gate is 302/401/200
(deploy/demo-host/check_demo_host.sh shape)`, and `installer/sim_tenant.py`'s
docstring follows. One docstring, two comments and one printed string: no
managed config block, tenant file, skill or pin moved, so the re-cut leaves
`-7`'s manifest identical except for `installer_sha256` (the `6d3f7be0…` audit
row, the `d9c4278a…` backup row, the 48 skill rows and `skills.tar.gz`
`27d98728…` are unchanged) and no fresh-root manifest rebuild is claimed. The
installer is `48d5b48a…` (1,563,412 bytes) and the manifest `a263d35b…`
(50,044 bytes). `--self-test` prints `self-test: PASS` on the checkout's
installer and on `release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 48d5b48a…)`; a
one-byte edit reads `c98364d5…` (1,563,413 bytes) and `signature: BAD`, exit 3;
`tools/recut_release.py --check` prints eleven `ok` lines.
`release/release.json` (`3bf023b1…`, 1,436 bytes) names `2026.11.23-1` at
`2026-11-23T00:40:00Z`. A fresh scratch root this installer made ran 29/29
(run 1 exit 0 in 4m 25s; run 2 `tenant: same`, 0 write lines) — the simulation
transcript above is that run, and its gate row prints the new name. It is
committed, not deployed: measured 2026-11-23T00:43Z the URL serves the deployed
`2026.11.19-5` (`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id
ledger: `-7` is t_69a749f0's docstring cut (2026-11-22T20:32Z), and
`2026.11.23-1` is later than every cut by `generated_at` (00:40Z) and on no
other ref.

**The `2026.11.22-7` cut (t_69a749f0: the docstring names a deployer that
exists).** The shipped installer's module docstring said the tenant install's
pure helpers "are the same ones `deploy/demo-host/deploy_demo_host.py` calls, so
the demo host and a tenant cannot drift apart". That path exists on no ref of
this repository — not a deletion, an absence:

```sh
$ git ls-files | grep deploy_demo_host; echo $?
1
$ git log --all --oneline -- deploy/demo-host/deploy_demo_host.py; echo $?
0
$ ls -1 deploy/demo-host/*.py
deploy/demo-host/apply_demo_icons.py
deploy/demo-host/apply_demo_public.py
deploy/demo-host/check_demo_public.py
deploy/demo-host/create_dns.py
deploy/demo-host/deploy_demo_icons.py
deploy/demo-host/deploy_demo_public.py
deploy/demo-host/tenant_console.py
```

The docstring now names the demo host's live deployer — `apply_demo_public.py`,
which runs as root on the tenant — and says which helpers are really shared:
`hash_password`/`verify_password` (the provider's scrypt format, `2**14, 8, 1,
32, 16` in both files) and `write_atomic` have independent copies there, while
the three-key `.env` allowlist (`TENANT_ENV_KEYS`, `count_env_violations`) and
the managed-block config merge (`merge_config`, `merge_block`, `MANAGED_KEYS`)
exist only in the installer. Measured with `grep -rn 'def merge_config'` and
`'def count_env_violations'` over `installer/` and `deploy/`: one hit each,
both in `installer/odile_install.py`. Docstring bytes only: no managed config
block, tenant file, skill or install-script pin moved.
`tools/recut_release.py` re-derived and re-signed the pair; `--check` prints
eleven `ok` lines. The installer is `430d31a7…` (1,563,383 bytes) and the
manifest `80ccb90b…` (50,044 bytes); the diff against `-6`'s manifest is one
line, `installer_sha256` — the `6d3f7be0…` audit row, the `d9c4278a…` backup
row, the 48 skill rows and `skills.tar.gz` (`27d98728…`, 852,651 bytes) are
unchanged, so no fresh-root rebuild is claimed.
`--self-test` prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature --pubkey
installer/odile-signing-key.pub` prints `signature: OK (sha256 430d31a7…)`; a
one-byte edit reads `fd890e30…` (1,563,384 bytes) and `signature: BAD`, exit 3.
`release/release.json` (`76fb23a7…`, 1,378 bytes) names `2026.11.22-7` at
`2026-11-22T20:32:00Z`. It is committed, not deployed: measured
2026-11-22T20:26Z the URL serves the deployed `2026.11.19-5` (`1d946c44…`,
1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-6` is t_e7e5ac73's
vision-pin cut (17:45Z), and `-7` is later than every cut by `generated_at`
(20:32Z); no other ref carries `-7`.

**The `2026.11.22-3` cut (t_ab95ec2a, the person the help skill speaks in,
rebuilt on `main`'s `-2`).** ODL-474's brand follow-up: `skills/odile-help/SKILL.md`
is the surface the agent *speaks from*, so §3's blockquote and the briefing
paragraph under it say "you ask me to restore", "ask me to show you the file"
and "I can show it again" — BRAND.md §Voice ("the agent is *I*") and the
skill's own rule at line 13. Every word and fact is the deck's: `docs/CLAIMS.md`
§5 and A9 are unchanged, and `docs/FAQ.md`, `web/faq.html` and
`templates/emails/support.md` keep the deck's "the agent", because there the
reader is a third party. `tests/test_help_answers.py` pins both forms and
proves the spoken literal is the deck's answer with only the pronouns reversed;
it fails at `main`'s skill with the defect text and passes here.
While this card sat in review the branch fell 652 commits behind `main`;
rebuilt on `main`'s `5fc113c` (newest cut `2026.11.22-2`, ODL-469's brief
email), `main`'s installer and eight release names were taken whole,
`installer/embed_support.py` re-ran byte-identical (`f0411894…`, 53,769 bytes),
the tenant bundle re-embedded with this card's skill (source `cec38dc2…`,
6,256 bytes) and the installer was re-signed. The installer moves from
`87340eee…` (1,557,751 bytes) to `85282fd2…` (1,557,729 bytes); the diff
against `main`'s installer is four lines — the `odile-help` pin and the three
pronouns. `--self-test` PASSes and `--verify-signature` prints OK; a one-byte
edit reads `0815e953…` (1,557,730 bytes) and `signature: BAD`, exit 3.
The manifest was built from `/var/tmp/odile-ab95ec2a/r4/root`, the fresh
scratch root this installer itself made in a private mount namespace so no
concurrent simulation could unlink the shared seed ledger: `sim_tenant.py
--reset --apply` ran 29/29 (run 1 exited 0 in 3m 34s, run 2 read `tenant: same`
with 0 write lines), and the skill that root installs is byte-identical to the
checkout (`cmp` exit 0, `cec38dc2…`). `scripts/manifest.py build --root
/var/tmp/odile-ab95ec2a/r4/root --user odl474r4 --audit scripts/audit.py`
records the audit row (`6d3f7be0…`, byte-equal to the installed `odile-audit`),
and `scripts/manifest.py diff` against `-2`'s document prints
`installer_sha256` and three skill rows — `odile-first-run` `ea37ad3c…` →
`1c89d90b…`, `odile-help` `3800d71f…` → `f7f907a8…` and `odile-recipes`
`7824a794…` → `042ee31b…` — because `-1`/`-2` were surgical re-cuts that left
the skill rows at `2026.11.21-6`'s bytes while ODL-469 changed two of the three
skills. The document is `2c39128b…` (50,044 bytes, 48 skills, audit
`6d3f7be0…`) at `2026-11-22T12:45:00Z`; the skills tarball is `57c5f793…`
(852,657 bytes), and its `odile-help/SKILL.md` carries the first-person form
(`cec38dc2…`).
`release/release.json` (`3b19de25…`, 1,271 bytes) names release `2026.11.22-3`,
installer `85282fd2…` and manifest `2c39128b…`; `release/odile_install.py` is the
checkout's installer and `release/odile_install.py.sig` its detached signature;
both JSON signatures verify against `installer/odile-signing-key.pub`, and
`tools/recut_release.py --check` prints eleven `ok` lines. A second cut into
`/var/tmp/odile-ab95ec2a/r4/again` reproduced all eight names byte for byte,
and the manifest rebuilt from the same root at the same timestamp is
byte-identical. It is committed, not deployed: measured 2026-11-22T12:38Z,
`https://odile.fyi/release.json` serves the deployed `2026.11.19-5` (installer
`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`), and the next
`./scripts/deploy.sh` from a `main` that carries this merge publishes `-3`. The
id ledger: `-2` is ODL-469's brief-email cut (08:47Z) and `-3` is later than
every cut by `generated_at` (12:45Z) and was carried by no other ref.
While this card was in review `main` moved again to `a5e5d7b` (t_7378e496's
brief-delivery fix); that merge moves no `installer/`, `release/` or `skills/`
byte (`git diff 5fc113c..a5e5d7b -- installer/ release/ skills/` is empty), the
merged tree's installer is still `85282fd2…` and its `release/release.json`
still names `2026.11.22-3`, and `git merge-tree --write-tree main
odl/t_ab95ec2a` exits 0. A later `main` that carries this merge therefore still
ships the `-3` pair; re-check `git diff <cut-base>..main -- installer/ release/`
before merging.

**The `2026.11.22-4` cut (t_509f85e4, the support-grant answer's person).**
ODL-474's second brand follow-up: §5 is the other answer the agent says aloud,
and it still called the agent "the agent". `skills/odile-help/SKILL.md` now says
"my memory and past prompts"; A10's row and `docs/CLAIMS.md` §5, `docs/FAQ.md`,
`web/faq.html` and `templates/emails/support.md` keep "the agent's memory",
because the reader there is a stranger — the deck is unchanged.
`tests/test_help_answers.py` pins the deck's A10 text on all three desk
surfaces, the spoken form on the skill, and proves the spoken paragraph is the
deck's facts with only the possessive reversed (`third_person()` now maps `my`
as well as `me`/`I`); it fails at `main`'s skill with the defect text and
passes here. `installer/embed_tenant.py` re-embedded the tenant bundle (source
`040d8de0…`, 6,247 bytes) and the installer was re-signed: `f6761770…`
(1,557,720 bytes), nine bytes under `-3`'s `85282fd2…` (1,557,729) — the
pronoun and its line wrap, nothing else. `--self-test` prints `self-test:
PASS`; `--verify-signature --pubkey installer/odile-signing-key.pub` prints
`signature: OK (sha256 f6761770…)`; a one-byte edit reads `dfa3dfbc…`
(1,557,721 bytes) and `signature: BAD`, exit 3. The manifest was built from
`/var/tmp/odile-509f85e4/root`, the fresh scratch root this installer itself
made in a private mount namespace (the shared seed ledger bind-mounted from a
copy): `sim_tenant.py --reset --apply` ran 29/29 (run 1 exited 0 in 4m 43s,
run 2 read `tenant: same` with 0 write lines), and the skill that root installs
is byte-identical to the checkout (`cmp` exit 0, `040d8de0…`).
`scripts/manifest.py build --root … --user odl509r1 --audit scripts/audit.py`
records the audit row (`6d3f7be0…`, unchanged); the document is `3e7c99a4…`
(50,044 bytes, 48 skills) at `2026-11-22T15:30:00Z`, and `scripts/manifest.py
diff` against `-3` prints two lines — `installer_sha256` and the `odile-help`
skill row (`f7f907a8…` → `aa64ace9…`). A rebuild from the same root at the
same timestamp is byte-identical to it. `release/release.json` (`2319d51a…`,
1,121 bytes) names release `2026.11.22-4`, installer `f6761770…` and manifest
`3e7c99a4…`; `release/odile_install.py` is the checkout's installer and
`release/odile_install.py.sig` its detached signature; both JSON signatures
verify against `installer/odile-signing-key.pub`; the skills tarball is
`27d98728…` (852,651 bytes), and its `odile-help/SKILL.md` carries the spoken
form. `tools/recut_release.py --check` prints eleven `ok` lines, and a second
cut into `/var/tmp/odile-509f85e4/again` reproduced all eight names byte for
byte. It is committed, not deployed: measured 2026-11-22T15:22Z,
`https://odile.fyi/release.json` serves the deployed `2026.11.19-5` (installer
`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`), and the next
`./scripts/deploy.sh` from a `main` that carries this merge publishes `-4`. The
id ledger: `-3` is t_ab95ec2a's first-person cut (12:45Z) and `-4` is later
than every cut by `generated_at` (15:30Z).

**The `2026.11.22-2` cut (ODL-469: the brief email is wired into the tenant,
re-embedded on `main`'s late-sentence follow-up).** This branch is rebased onto
`main`'s `ff1c6b0` (t_55813b46's merge, 2026-11-22T08:26Z), which changed
`scripts/send_brief.py` to `581a9b88…` after this card's first base; the
installer's embedded copy and pins are regenerated from that checkout, so a
fresh tenant gets `main`'s sender. For the merge gate the branch is rebased
again onto `main`'s `9ec0873` (through `60e195e`); no installer byte moved in
that rebase, and `tests/test_keys.py`'s seed fixture gained the `tls_ca` the
new contract requires. Its product surface is the same as the
`2026.11.22-1` cut below — the two pinned tenant files (0755 / 0644), the
seed's `mail_relay.tls_ca` cached at `/etc/odile/mail-ca.pem`, the ritual's
address question, and the `Morning brief` prompt's final sender command — and
the only difference is `main`'s sender: the late sentence now follows the
dispatch's own local day, and `on_time` records `late_seconds`.
`tools/recut_release.py` re-derived and re-signed the pair over `main`'s
`2026.11.21-6`: the installer is `87340eee…` (1,557,751 bytes) and
`manifest.json` `566996e7…` (50,044 bytes); against `-1`'s document the `diff`
is one line, `installer_sha256` (the manifest's size is unchanged), so this is
a surgical re-cut and not a root rebuild — the skills artifact (`a813f1de…`,
852,004 bytes), the manifest's skill rows, the `6d3f7be0…` audit row, the
`d9c4278a…` backup row and the `ReadWritePaths=/run` unit are `main`'s.
`release/release.json` (`530f589c…`, 1,202 bytes) names `2026.11.22-2` at
`2026-11-22T08:47:59Z`; its note says the manifest's two Odile skill rows and
`skills.tar.gz` stay `-6`'s until the next fresh-root cut. `--self-test`
prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 87340eee…)` on both; a one-byte edit prints
`signature: BAD (sha256 8e387623…)` and exits 3; and
`tools/recut_release.py --check` prints eleven `ok` lines. Measured
2026-11-22T08:49Z the URL serves `2026.11.19-5` (`1d946c44…`, 1,503,889 bytes;
manifest `7031d4a0…`), and a deploy from a `main` that carries this cut is what
moves it. The id ledger: `-1` was this card's pre-rebase cut (04:50Z,
superseded before any deploy) and `2026.11.22-2` is later than every cut before
it by `generated_at` (08:47Z). §2 of `image.md` remains the `-3` bench
measurement; a build of this tree carries the `2026.11.22-2` pair.

**The `2026.11.22-1` cut (ODL-469: the brief email is wired into the
tenant).** This branch is rebased onto `main`'s `b000999`, whose newest cut is
`2026.11.21-6` (t_df24b754's symlinked-root cut above), so the brief bundle and
the seed's relay CA are in one installer. Its product surface is the tenant
path: `installer/embed_tenant.py` pins `scripts/send_brief.py` →
`$HERMES_HOME/scripts/send_brief.py` (0755) and `templates/brief.txt` →
`$HERMES_HOME/brief.txt` (0644) beside `AGENTS.md` and the three skills, the installer
writes both and caches the seed's `mail_relay.tls_ca` at
`/etc/odile/mail-ca.pem` (0644), `--self-test` compares the two bundled files
with the checkout, `seed/seed.py` adds `mail_relay.tls_ca` to the signed seed (a
config without it, or with a non-PEM in it, refuses to start), and the
`Morning brief` prompt ends with `sudo -n /usr/bin/python3
~/.hermes/scripts/send_brief.py` in the cron template, both skills and the
installer's embedded copies. On a fresh simulation root the installed files are
the checkout's bytes at those two modes (`e58aa602…`, `715bf2a2…`), the second
run reads `tenant: same` (29/29), the ritual writes `~/.hermes/brief.json`, and
the job it creates fired on its slot (`kind on_time`, 2.3 s late) and sent one
message whose receipt passes SPF, DKIM and DMARC (Gmail filed that one to Spam;
the placement is its own card). `tools/recut_release.py` re-derived and
re-signed the pair over `main`'s `2026.11.21-6`: the installer is `b12e9273…`
(1,556,716 bytes) and `manifest.json` `600bdcb7…` (50,044 bytes); against `-6`'s
document the `diff` is one line, `installer_sha256`, so this is a surgical re-cut
and not a root rebuild — the skills artifact (`a813f1de…`, 852,004 bytes), the
manifest's skill rows, the `6d3f7be0…` audit row, the `d9c4278a…` backup row and
the `ReadWritePaths=/run` unit are `main`'s. `release/release.json` (`4a831485…`,
1,125 bytes) names `2026.11.22-1` at `2026-11-22T04:50:00Z`; its note says the
manifest's two Odile skill rows and `skills.tar.gz` stay `-6`'s until the next
fresh-root cut. `--self-test` prints `self-test: PASS` on the checkout's
installer and on `release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 b12e9273…)` on both; a one-byte edit prints
`signature: BAD (sha256 61f4b0c6…)` and exits 3; and
`tools/recut_release.py --check` prints eleven `ok` lines. Measured
2026-11-22T06:34Z the URL serves `2026.11.19-5` (`1d946c44…`, 1,503,889 bytes;
manifest `7031d4a0…`), and a deploy from a `main` that carries this cut is what
moves it. The id ledger: `-6` is t_df24b754's symlinked-root cut (01:24Z) and
`2026.11.22-1` is later than every cut before it by `generated_at` (04:50Z).
§2 of `image.md` remains the `-3` bench measurement; a build of this tree
carries the `2026.11.22-1` pair.

**The `2026.11.21-5` cut (t_d55b0e47: the `/verify` unit's sandbox keeps
cryptsetup's lock writable).** This branch is rebased onto `main` `4d88408`
(t_84e94f4b's disk-snapshot merge, which moves no installer byte and whose
newest cut is still `2026.11.21-4`, t_87943990's boot-key walk cut above; its
`2026.11.21-2` is t_bf6092d7's gateway start-input cut), so both fixes are in
one installer (`git grep -c gateway_start_inputs installer/odile_install.py` =
2, and the `/run` assertion below). The tenant `/verify` page's LUKS row read
FAIL on every machine that runs the unit the image and the installer write: the
program runs `cryptsetup status root_crypt` and then `cryptsetup luksDump
<device>`, cryptsetup takes its read lock in `/run/cryptsetup`, and the unit's
`ProtectSystem=strict` mounts `/run` read-only. Measured on the demo host on
2026-11-21, under the unit's own four properties (`NoNewPrivileges=true`,
`PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=read-only`, no
`ReadWritePaths=`): `systemd-run … /usr/sbin/cryptsetup luksDump /dev/sda3`
printed `Failed to acquire read lock on device /dev/sda3.` and `Device /dev/sda3
is not a valid LUKS device.` (exit 5), while the same command outside the
sandbox prints the header — one keyslot, slot 2, no tokens — and the page
rendered `LUKS FAIL cannot read the root container's LUKS header`. It is not a
regression of the move to `odile-verify`: `deploy/image/odile-first-visit.service`
carries the same four properties (`ReadWritePaths=__TENANT_HOME__ /etc/odile`,
no `/run`), so the old 8091 surface read FAIL too. Both copies now carry
`ReadWritePaths=/run` — `deploy/image/odile-verify.service` (the image's copy,
which `install-stack.sh` installs) and the installer's `VERIFY_UNIT_TEMPLATE` —
and `--self-test` asserts it beside the existing `ProtectSystem=strict` check.
`/run`, not `/run/cryptsetup`, because a `ReadWritePaths=` path missing at start
fails the unit (measured: `systemd-run --property=ProtectSystem=strict
--property=ReadWritePaths=/run/odile-no-such-dir /bin/true` → exit 226) and a
machine with no LUKS container has no `/run/cryptsetup` at boot. Under the same
four properties plus `ReadWritePaths=/run` the same `systemd-run` prints the
header and exits 0.
`tools/recut_release.py` re-derived and re-signed the pair from this head: the
installer is `9b585209…` (1,527,037 bytes) and `manifest.json` is `3912ce1b…`
(50,044 bytes); against `main`'s `2026.11.21-4` document its `diff` is one
line, `installer_sha256`, so this is a surgical re-cut and not a root rebuild —
the skills artifact (`a813f1de…`, 852,004 bytes), the `odile-help` row, the
`fd66f284…` handoff audit, the `d9c4278a…` backup row and t_87943990's
find-based boot-key walk are `main`'s, unchanged. `release/release.json`
(`81bab52c…`, 2,198 bytes) names `2026.11.21-5` at `2026-11-21T23:25:00Z`.
`--self-test` prints `self-test: PASS` on both the checkout's installer and
`release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 9b585209…)` on both; a one-byte edit prints
`signature: BAD (sha256 df5283aa…)` and exits 3; and
`tools/recut_release.py --check` prints eleven `ok` lines.
The demo host proved it from this installer's own unit file: this cut's pair was
put at `/usr/local/bin/odile-install.sh` and
`/usr/local/lib/odile-image/odile_install.py.sig` (sha256 `9b585209…` and
`172cfbdf…` on the machine), the done marker removed, and
`odile-release-setup.sh --force` run in a transient unit. The run ended `rc=0`
in 9 s with `"installer_sha256": "9b585209…", "ok": true`; the log's
`odile-verify` block is `restart odile-verify (changed)` and
`listening verify 127.0.0.1:8098`. `/etc/systemd/system/odile-verify.service`
is byte-identical to this installer's `VERIFY_UNIT_TEMPLATE` rendered for that
machine (`cmp`, 1,444 bytes, sha256 `dbe252cd…`; the pre-fix render was 962
bytes, `5ef7f147…`), `systemctl show -p ReadWritePaths` prints `/run`, and the
unit is `active`, `Result=success`, `ExecMainStatus=0`. The run's `smoke` row is
`false` because the chat/shell/file/cron smoke was already recorded at
2026-11-21T20:00:38Z and the forced run prints `same chat/shell/file/cron smoke
recorded` rather than spend another paid turn. On `http://127.0.0.1:8098/verify`,
read over the tenant console, the page had 21 rows with the LUKS row `PASS one
keyslot (slot 2), no token: one volume key, no second way in`, `seal policy`
`0x30000` PASS and `sign-in hash` PASS; after the deploy re-injected the demo
lede and its `--expect` section the public page still had 21 rows (16 PASS, 3
CHECK, 2 NOTE) and the same three verdicts, and `check_demo_public.py --target
<the address demo.odile.fyi resolves to>` passed 73/0, `check_demo_host.sh
--tenant` 113/0. One interaction the next operator must know: the forced run
rewrites `/home/tenant/.hermes/config.yaml` and `.env`, so `webapp.public_url`
goes back to the machine's slug and a sign-in on the demo name answers 400
until `deploy_demo_public.py` re-sets it (measured: `tenant_console.py --base
https://<the machine's own name>` answered while the demo name answered 400;
after the deploy the demo name answered 200 with the judge session). The `.env`'s
sign-in hash row read PASS before and after. It is committed, not deployed:
measured 2026-11-21T23:22Z the URL serves `2026.11.19-5` (`1d946c44…`,
1,503,889 bytes; manifest `7031d4a0…`) until a deploy from a `main` that carries
this cut. The id ledger: `-1` to `-4` are the 2026.11.20 cuts listed above,
`2026.11.21-1` is t_9574a1c8's help-routing cut (11:13Z), `2026.11.21-2` is
t_bf6092d7's gateway start-input cut (16:45Z), `2026.11.21-3` was this card's
first `/verify`-unit cut (19:05Z, superseded by this round), `2026.11.21-4` is
t_87943990's boot-key walk cut (22:10Z), and `2026.11.21-5` is later than every
cut before it by `generated_at` (23:25Z). §2 of `image.md` remains the `-3`
bench measurement; a build of this tree carries the `2026.11.21-5` pair.

**The `2026.11.21-4` cut (t_87943990: the handoff audit's boot-key walk).**
This branch merges `main`'s `1a7c7d8`, whose `2026.11.21-2` is t_bf6092d7's
gateway start-input cut; its product surface is the `/verify` page's cost, not a
new row. `scripts/audit.py` now enumerates the boot-key candidates with
`find(1)` — same four roots, same 200..65536-byte window, same
`.pub`/`authorized_keys*`/`known_hosts*` exclusions — and reads each candidate's
first 48 bytes with `head(1)` from a `tee`'d path list, so the read overlaps the
walk; symlinks are enumerated too and followed on their target in Python, and the
old `os.scandir` walk remains the fallback when find, tee, xargs or head cannot
answer or the stream does not line up. The row's proof is unchanged: the same
`PRIVATE KEY` marker in the first 48 bytes, the same `ssh-keygen -y` (or `.pub`
sibling) identification, the same FAIL text. `WALK_TIMEOUT` now bounds the
`communicate` read and kills the process group, so a `find` hung on an
unresponsive mount cannot hold the page, and the dead `_private_candidates`
helper is gone. `verify/verify.py` starts the audit before it reads its other
sources, so the page pays the walk once instead of the walk plus the rest.
On the demo tenant (2 vCPU, SEV-SNP) this took loopback
`http://127.0.0.1:8098/verify` from 6.2 s to 2.037 / 1.981 / 1.948 s (three
fetches after the cut's forced release-setup). The boot-key scan is
1.77–1.83 s of that and the audit alone 1.91–1.96 s, both measured over the
tenant console: 151,550 candidate files have their first 48 bytes opened
(`head` alone is 1.5 s of the 1.8), so the page sits on the card's 2 s line
rather than under it on this guest. The scan is 1.8 s against the 6.3 s
Python walk, and the remaining ~0.2 s is the rest of the page, overlapped;
the audit's 10 rows are unchanged.
`tools/recut_release.py` re-derived and re-signed the pair over `main`'s
`2026.11.21-2`: the installer is `934fe8f6…` (1,525,933 bytes) and
`manifest.json` `36fcbdc1…` (50,044 bytes); against `-2`'s document the `diff`
is two lines, `installer_sha256` and `audit_sha256` (the row is now re-derived
from the installer the cut ships, so the signed document names the audit program
a stranger runs), so this is a surgical re-cut and not a root rebuild — the
skills artifact (`a813f1de…`, 852,004 bytes), the `odile-help` row, the
`d9c4278a…` backup row and t_bf6092d7's gateway start-input fix are `main`'s.
`release/release.json` (`daa46803…`, 1,716 bytes) names `2026.11.21-4` at
`2026-11-21T22:10:00Z`; `2026.11.21-3` was t_d55b0e47's first `/verify`-unit
cut, and that branch re-cut as `-5` above.
`--self-test` prints `self-test: PASS` on the checkout's installer and on
`release/odile_install.py`; `--verify-signature` prints
`signature: OK (sha256 934fe8f6…)` on both; a one-byte edit prints
`signature: BAD (sha256 2a220f54…)` and exits 3; and
`tools/recut_release.py --check` prints eleven `ok` lines. The served URL still
served `2026.11.19-5` at 2026-11-21T22:09Z, and a deploy from a `main` that
carries this cut is what moves it.

**The `2026.11.21-2` cut (t_bf6092d7: the gateway's key-file ordering).** This
branch merges `main`'s `617208e`, whose `2026.11.21-1` is t_9574a1c8's
help-routing cut above; the merge's only product surface is the installer's
service convergence, because both sides' embedded bundles land cleanly
(`installer/embed_tenant.py` re-embeds `skills/odile-help/SKILL.md` at
`ace83094…`, 6,278 bytes, main's bytes beside this card's tenant pages). On a
first boot the image's own `odile-agent.service` is already running when the
installer writes `/etc/odile/key.env`, so the gateway that exec'd before that
file existed keeps an environment without
`HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` and the smoke's chat row answers
`Provider said: HTTP 401: Invalid or expired API key` for a key that answers
200 from HQ (measured on the demo tenant's first boot, t_bf6092d7). The
installer now treats `/etc/odile/key.env` as a gateway start input
(`gateway_start_inputs`), restarts a unit whose inputs moved rather than
starting it (systemd can still report that unit `activating`, and `systemctl
start` is a no-op on the process already coming up), and reads the running
gateway's own `/proc/<MainPID>/environ` — the PID from `systemctl show -p
MainPID` — so a pass that finds every file `same` still restarts a gateway that
never read the key; the run prints which input moved or which variable the
process lacks, and a converged machine prints `same odile-agent active`.
`tests/test_installer_copy.py`'s `GatewayKeyOrderTest` pins the four states
and 4/4 fail against `main`'s installer bytes (`86e87a86…`), the
`AttributeError` naming the absent `gateway_start_inputs`.
`tools/recut_release.py` re-derived and re-signed the pair from the merged
tree: the installer is `1536ea2f…` (1,517,026 bytes) and `manifest.json`
`2f227d34…` (50,044 bytes); against `main`'s `2026.11.21-1` document its
`diff` is one line, `installer_sha256`, so this is a surgical re-cut and not a
root rebuild — the skills artifact (`a813f1de…`, 852,004 bytes), the
`odile-help` row (`3800d71f…`), the `539e205f…` handoff audit and the
`d9c4278a…` backup row are `main`'s, unchanged.
`release/release.json` (`2915f480…`, 1,997 bytes) names `2026.11.21-2` at
`2026-11-21T16:45:00Z`; the `2026.11.20-5` cut this branch carried into the
first four rounds (06:33Z) was superseded before any deploy, because `main` cut
`-4` and then `2026.11.21-1` while the branch waited, and one merged tree
carries one cut id per artifact. `--self-test` prints `self-test: PASS` on both
the checkout's installer and `release/odile_install.py`; `--verify-signature`
prints `signature: OK (sha256 1536ea2f…)` on both; a one-byte edit prints
`signature: BAD (sha256 6b91ee5e…)` and exits 3; and
`tools/recut_release.py --check` prints ten `ok` lines. The ordering is proved
on this host's real systemd at this head: with `main`'s bytes the stand-in
gateway keeps its MainPID and `/proc/<MainPID>/environ` carries no key
(verdict: the smoke would answer 401), while this pair prints
`restart odile-agent (the running gateway has no
HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY)`, moves MainPID to a process whose
environment carries the key with the file's own sha256 (`d16e833b…`), and a
second pass prints `same odile-agent active` with MainPID unchanged. A clean
simulator install at this head prints 29/29 with the smoke's chat row
`one chat turn straight to NEAR AI: exit 0, answer '<the user's name>'` beside
`"smoke": true` and `"installer_sha256": "1536ea2f…"`, and its second run
prints `tenant: same` with 0 writes. §10's note tells a `401` in that row apart
from an expired key: ask the process, not the file. It is committed, not
deployed: measured 2026-11-21T17:03Z the URL serves `2026.11.19-5`
(`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-1` to
`-4` are the 2026.11.20 cuts listed above, `2026.11.20-5` was this branch's
pre-review cut, `2026.11.21-1` is t_9574a1c8's help-routing cut (11:13Z), and
`2026.11.21-2` is later than every cut before it by `generated_at`
(2026-11-21T16:45Z). §2 of `image.md` remains the `-3` bench measurement; a
build of this tree carries the `2026.11.21-2` pair.


The clock starts at the build's `uki.sh --sign` and stops when
`https://<slug>.odile.fyi/login` answers 200 over TLS. The gate is 30 minutes.
Round 8 is the measured stop: the panel was saved at 14:42:53Z, the guest's
kernel booted at 14:43:54Z, the first-visit page answered at 14:44:45Z and the
release half finished at 14:46:43Z — **112 s from the save to the page, 2m50s
to the release done**. Every DoD line of the strict run now passes on the live
machine (`/manifest`, the done page's recovery download and the two drills
included); [`docs/evidence/m1-tenant.md`](../evidence/m1-tenant.md) §9.8 and
§10 carry the transcript and the leg table. The machine's own path from kernel
to the first-visit page is 17–26 s on every installed boot; the
panel-to-restart latency is the rest. The simulation's 3m22s (warm) and 14m47s
(cold runtime) are not a tenant measurement.

**The `2026.12.13-1` re-cut at a later stamp (t_5e28a4a5: the release document goes forward
in time, and the updater's order rule is written down).** `main`'s record went backwards at the
v3.13 merge: the release the demo tenant's disk installed — cut from `main` at commit `1d46cab3` on 11
December — bakes `2026.12.07-2` at `2026-12-11T03:00:00Z` (installer `0212eb2c…`, 1,859,318 bytes), so the
v3.13 release `2026.12.09-1` at `2026-12-09T03:07:00Z` was older *by its stamp* than the release
its own signed notes say it supersedes, and `odile_update.py check` refused it with exit 5 on
every tenant at `2026.12.07-2`; the demo tenant was moved with `--allow-downgrade` (demo-public.md
§12). The rule from this cut on: **a release id orders releases, and `generated_at` orders cuts of
one id.** A later id with an earlier stamp is a re-cut of a tree that branched from an older base,
not a downgrade; an earlier id — or an earlier cut of the same id — is still refused with exit 5
unless `apply --allow-downgrade` (update.md §3). The rule is pinned against the measured pair by
`tests/test_update_release.py` (`Ordering`, `OrderingCheckTests`) and by `odile_update.py
self-test`, and the copy of the release-id grammar the updater now compiles is compared with the
control plane's in `tests/test_release_pin.py`. `main` then cut `2026.12.13-1` for t_2c7dbd1a's
no-browser change before this branch could merge, so the merge took `main`'s derived files and
re-ran the cut on the merged tree: this is the fourth cut of `2026.12.13-1` after the card's own
base, its merged-tree re-cut and its round-4 installer move. It moves no embedded byte — the
installer `a98bf382…` (1,879,857 bytes), `release/odile_install.py`, `release/manifest.json`
(`6ad625e0…`, 51,894 bytes) and `release/skills.tar.gz` are `main`'s — and
`tools/recut_release.py --generated-at 2026-12-13T20:39:01Z --notes-file …` wrote the document's
two authored fields, re-derived the chain, re-signed the four files, wrote `odile-verify.pin` and
prints rc=0 on `--check`; `release/release.json` is `012f3a2f…` (4,638 bytes, `2026.12.13-1` at
`2026-12-13T20:39:01Z`) and the signed notes state the rule. No public sentence and no embedded
byte moved. Committed, not deployed: the default `https://odile.fyi/release.json` still serves
`2026.11.28-3`, repointing it is a separate decision, and publishing `main`'s cut to
`https://odile.fyi/releases/release-2026.12.13-1/` is the deploy.


**The `2026.12.17-1` cut (t_903e49b1: the tenant default model moves to `deepseek-ai/DeepSeek-V4.1-Flash-1214`).** Savio (2026-12-17 06:54Z) moved HQ's default model to the newer build; this card moves the tenant default: the installer's two no-model fallbacks, its self-test seed and `enriched` config literal, `deploy/image/config.yaml`, `deploy/image/firstboot-fixture.py`, `installer/sim_tenant.py`, `deploy/demo-host/apply_demo_public.py` (whose `tune_config`/`tune_providers` now pin `model.default` and the provider row's `model` to `NEAR_MODEL`, and whose `rendered_receipt` names the same id) and `tools/near_balance_watch.py` name the new id, and `release/manifest.json`'s `model` row moves with them. `VISION_MODEL` stays `Qwen/Qwen3-VL-30B-A3B-Instruct`, the provider stays `Near AI`, `base_url` stays `https://cloud-api.near.ai/v1`; no page, template or approved sentence moved. `tools/recut_release.py --generated-at 2026-12-17T07:35:00Z --notes-file …` re-derived and re-signed the chain under the new id `2026.12.17-1` (ordering after the live `2026.12.13-1`, and stamped later than its `2026-12-17T06:50:00Z`): installer `3e3e3e711ebbedeaed1adfc56bc5045389cddecd2c95734a9f3cdff37a1ff42f` (1,892,419 bytes), manifest `37bfd828a006ebe1664452f82beb5441feadbdd077d4390e72cb1d32bf3d0fe2` (51,882 bytes; its only moves against `2026.12.13-1` are the `model` row and `installer_sha256`), `skills.tar.gz` `a84a5e83b120404d69fa5f8db0e80b9a8d394fb6b440f5d0f4597650aba32631` (858,110 bytes, unchanged) and `release/release.json` `f7f8d50283d0edb2f85d33979a5f12edf16a8f70fcdd1739658eeff10060c08a` (1,858 bytes, `2026.12.17-1` at `2026-12-17T07:35:00Z`), which `odile-verify.pin` names; `--check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 bytes and §4.4's command block checks `c66ddf95…`; the change-log keeps `main`'s rows through `v3.13ac` and numbers this card's row `v3.13ae`.

**The `2026.12.17-1` v1.0.6 re-pin cut (ODL-1068, card `t_f06b3577`).** The tenant re-pins forward per ADR-011 §3.7 from `odile/v1.0.0` at commit `3b7b27ab49e5fe24a79a0445bafbac07777e903a` to `odile/v1.0.6` at commit `09716b874caaa10f7c19e42c14f2e35a94cb0248`, the fork branch head equal to HQ's head that carries commit `8da050eebb` (the small WebAssembly code highlighter replacing the 19,527,313 B Shiki chunk). `installer/odile_install.py` names the branch, the commit, the `Hermes Agent v1.0.6` prefix and the unchanged 71,922-byte install-script pin `834210f073bf44b46d7831cb909287a5582de9dcad322c76e8fd7a70339faa39`; the deploy/image pin files, `deploy/recovery/recover.sh` and `templates/config.yaml` follow; the `--self-test` fence was re-cut. `installer/sim_tenant.py --reset --apply` on `/var/tmp/odile-sim` passed 28/28 (run 1 provisioned at the pin; run 2 printed `tenant: same` with 0 writes), and `scripts/manifest.py build` recorded the fresh root: commit `09716b874caaa10f7c19e42c14f2e35a94cb0248`, the install-script pin, `pnpm-lock.yaml` `815861b4…` and `uv.lock` `d62b333e…`, the v1.0.6 Webapp row (`4530bb8b…` source / `a16ed9ce…` output) and 47 skill rows. `update/odile_update.py release --manifest release/manifest.json --release 2026.12.17-1 --boot-kernel 6.12.115+deb13.1-amd64 --out-dir release` plus `tools/recut_release.py --generated-at 2026-12-21T06:31:57Z` wrote and signed the chain under the same release id `2026.12.17-1`: installer `3969a3cf5c7fbed01e261ff8d6c130dcd7c96251a4c0e0acdbaa96ae81d75d76` (1,892,368 bytes), manifest `8190521012436b08a5101c1eb1f9c38002ecd3e4adb296a2735376b02881b800` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `1616ec152c76074dbbfa4c918dfe607e041bbf63fb735848cee72b7310a56468` (2,380 bytes, `2026.12.17-1` at `2026-12-21T06:31:57Z`) and `odile-verify.pin` `1f7e4a031eb6bd5b3663131f8252b5b47c4dc93397786e556dec15036be2643a` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. A first cut took `--with-webapp` and wrote an 18,232,835-byte `webapp.tar.gz`; that shape cannot live in this tree — the bundle's assets red `make check`'s leak scan (678 findings) and leaving it untracked reds `tests/test_flow.py`'s served-names test (both measured on this card, the same pair measured on 2026.11.28-1 above), so the cut was re-run without `--with-webapp` and ships installer, manifest and skills only; the image ships the bundle. The pin is one of the five reviewed files in the archive, so the bundle is 20,617 bytes and §4.4's command block checks `5fcb8ae11b89fb75d2c8161058c96bc6f1afe66fbeab6b4bbb9e0cf928130a66`; the change-log numbers this card's row `v3.13af`. No page, price, claim, approved sentence or public template sentence moved: no `web/` byte changed, and the one `templates/config.yaml` change is the `sessions: gateway` comment (`v1.0.0's default` → `v1.0.6's default`).

**The `2026.12.17-1` ODL-989 follow-up re-cut (card `t_3753748e`).** ODL-989's follow-up gives a brand-new tenant's own `/etc/caddy/Caddyfile` the demo's Caddy-first `/assets/*` route: `installer/odile_install.py`'s `CADDY_SITE_TEMPLATE` now carries `handle /assets/*` before the Webapp catch-all — `root * /usr/local/lib/odile/webapp`, a `file_server` with `precompressed br gzip`, and `header Cache-Control "public, max-age=31536000, immutable"` — over the tree `deploy/image/install-stack.sh` stages and precompresses, so a tenant installed from the release answers `/assets/*` from Caddy with the `.br` sidecars and never from the uvicorn worker behind the catch-all; a missing name, or a classic install with no staged tree, is Caddy's own 404 rather than the worker. The `--self-test` gained two checks (the block is in the rendered Caddyfile before the catch-all; the route adds no proxy), `tests/test_demo_tenant_caddy.py` pins the installer's rendered tenant block and runs the real Caddy on it (Brotli 200 with the immutable header and `Server: odile`, gzip fallback, identity, missing asset 404, classic install with no staged tree 404, none reaching the gateway stub), and `tests/test_installer_copy.py`'s splice test pins the order. No page, template, claim, price, provider or approved sentence moved. `tools/recut_release.py --generated-at 2026-12-21T11:25:00Z --notes-file …` re-derived and re-signed the chain under the same release id `2026.12.17-1` (a later stamp than the card `t_f06b3577` cut of `2026-12-21T06:31:57Z`): installer `c77caed1de4402eaddd41950096132987a58b1cc0249d346de3ce5e329a1ba5d` (1,893,957 bytes), manifest `b863963cb1345ab113b6ff5e364439f6e49a64068aa39cbccd1c16ad2346db36` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes, unchanged), `release/release.json` `c4659755dc22e939630f48cf61f12567e9c356ccc7721d546316c69523ff167a` (2,092 bytes, `2026.12.17-1` at `2026-12-21T11:25:00Z`) and `odile-verify.pin` `c37ea64f2d45c826eb88fc0e8e2a87dfe82fdda9c579a96ae1b8c45b4b1938c9` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 bytes and §4.4's command block checks `c048ae0dbc6ef8bfdc6fc3041d58e7f089c06485a3bca23182326894060f941c`; the change-log numbers this card's row `v3.13ag`.

**The `2026.12.17-1` ODL-987 pin cut (card `t_4ba1cd0f`, fork head `d5b7476554`).** The tenant Hermes pin advances on the same `odile/v1.0.6` branch from `09716b874caaa10f7c19e42c14f2e35a94cb0248` to the fork head `d5b7476554b388074bd440802ccfc9ac4303fbc5`, which carries three P1 frontend fork commits on top of the v1.0.6 replay: ODL-991's `2034225600` and `d5b7476554` (one boot config read, 30 s polls, per-key coalescing) and ODL-987's `ace5983666` (only the active locale's catalog chunk loads at boot; the eight non-English catalogs and their redesign overlays load on switch). `HERMES_INSTALL_SHA256` was re-measured by fetch-diff-update: the served `install.sh` is now 72,258 bytes, `4ce214a9ab9b862c1c950f2fa7fc5cb7d8da4e62fae82e3f775e82ce8ed0265c`, three hunks past the 71,922-byte copy carried by `scripts/install.sh` at the pin (install-log umask and symlink-refusal hardening, two reworded diagnostics; no new command, URL, `eval` or privilege). The installer, `deploy/image/install-stack.sh` and `deploy/image/bench.py` name the new pin; the `--self-test` fence re-ran clean. `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` passed 28/28 (run 1 provisioned at the pin, `Hermes Agent v1.0.6+29.gd5b7476 … local d5b74765 (+12834 carried commits)`; run 2 `tenant: same`, 0 writes; the root's checkout is `d5b7476554` fetched from Odile's fork). `scripts/manifest.py build --root /var/tmp/odile-sim --user odiletest --installer installer/odile_install.py --audit scripts/audit.py --generated-at 2026-12-21T12:45:00Z --out release/manifest.json` built the signed manifest (47 skill rows, `pnpm-lock.yaml` `815861b4…` and `uv.lock` `d62b333e…` unchanged, the Webapp row at `d5b7476554`), then `update/odile_update.py release … --release 2026.12.17-1 --boot-kernel 6.12.115+deb13.1-amd64 --out-dir release` and `tools/recut_release.py --generated-at 2026-12-21T12:45:00Z --notes-file …` wrote and re-signed the chain under the same id `2026.12.17-1`: installer `6f56cc43f8b47a6721cf123d6c4ac0215bb51684bda8f1b7059506f0ff935201` (1,894,326 bytes), manifest `62c1cf18e94aaeaa1d3bcbaefc226f1481a857ea8b366c3b2beabf0267923533` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `697e9c295eefceb6836a5f4609ded20cca227a3124d6a67bdc58700718f87e2b` (2,456 bytes, `2026.12.17-1` at `2026-12-21T12:45:00Z`) and `odile-verify.pin` `eecde2cbb0b8253b5ae50914a0069a76b1e05a5ebed7479e4941cec6fb7e8856` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The cut ships installer, manifest and skills only (no `webapp.tar.gz`), as the 2026.11.28-1 cut was: the image ships the bundle. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 bytes and §4.4's command block checks `969e2b7d…`; the change-log numbers this card's row `v3.13ah`. No page, price, claim, approved sentence or public template sentence moved: no `web/` byte changed and no `templates/` byte changed.

**The `2026.12.17-1` ODL-991 re-cut (card `t_c3bbdb2a`, fork head `d5b7476554`).** ODL-991's idle-request fix is already on the tenant pin: the fork head `d5b7476554b388074bd440802ccfc9ac4303fbc5` on `odile/v1.0.6` carries ODL-991's commits `2034225600` and `d5b7476554` (one merged `/api/config` read, 30 s visible-tab plugin and preference polls, per-key read-coalescing invalidation) beside ODL-987's `ace5983666`. This card merged after ODL-987's `2026-12-21T12:45:00Z` cut, so `tools/recut_release.py --generated-at 2026-12-21T13:29:00Z --notes-file …` re-derived and re-signed the chain on the merged tree under the same release id `2026.12.17-1` and the same pin: no embedded byte moved — the installer stays `6f56cc43f8b47a6721cf123d6c4ac0215bb51684bda8f1b7059506f0ff935201` (1,894,326 bytes, `--verify-signature` prints `signature: OK (sha256 6f56cc43…)`, a one-byte edit reads `b08a092f…` (1,894,327 bytes) and `signature: BAD`, exit 3), the manifest `62c1cf18e94aaeaa1d3bcbaefc226f1481a857ea8b366c3b2beabf0267923533` (51,748 bytes) and `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes). `release/release.json` is `6ccbcb5f368611bd6bb3b352a81ed2278e2b8a4acde16b70a26ca3fb64c249da` (1,828 bytes, `2026.12.17-1` at `2026-12-21T13:29:00Z`) and `odile-verify.pin` is `f02cd561a7c3971909d784e5e05ff8ccf6b458a44b64ebac649e9b9bbbad16aa` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The stamp is later than `2026-12-21T12:45:00Z`, so a tenant on that cut takes this one without `--allow-downgrade`. The pin is one of the five reviewed files in the archive, so the bundle is 20,620 bytes and §4.4's command block checks `ea68bb81…`; the change-log numbers this card's row `v3.13ai`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.17-1` ODL-1069/ODL-988 chat-entry pin cut (card `t_9a68740c`, fork head `8a5bf5b201`).** The tenant Hermes pin advances on `odile/v1.0.6` from `d5b7476554b388074bd440802ccfc9ac4303fbc5` to fork head `8a5bf5b201d200178305f45b807cd4d6a25e1743`, which carries ODL-1069/ODL-988's `8a5bf5b201` (its WIP parent `e520d67868` then the chat-entry commit): the empty chat route loads only the chat and its composer — first-route `index.html` JS+CSS gzip -9 falls from 2,038,858 B at `d5b7476554` (1,252,137 B at ODL-988 after3) to **1,183,803 B** (24 files, raw 4,288,946 B), static closure 384 files / 2,667,185 B gz, and the DoD-named chunks (`capabilities`, `katex`, `plugin-catalog`, `external-link`, `terminals`, `terminal-font`, `reveal-focus`, `code-editor`, `markdown-text`, `compact-markdown`) are absent from the static closure. On the merged build the Fast-3G first route makes 41 asset requests (<=60) with no forbidden chunk, and Capabilities (38 new assets, incl. `capabilities-*`, `plugin-catalog-*`, `code-editor-*`), Settings (24 new assets) and the terminal (16 new assets, incl. `terminals-*`, `reveal-focus-*`, `persistent-*`, `workspace-*`) each load their chunks once and never re-fetch on a second open. `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; the launcher line is `Hermes Agent v1.0.6+31.g8a5bf5b (2026.9.24) · upstream 774a456f · local 8a5bf5b2 (+12836 carried commits)`). `scripts/manifest.py build --root /var/tmp/odile-sim --user odiletest --installer installer/odile_install.py --audit scripts/audit.py --generated-at 2026-12-21T19:25:00Z --out release/manifest.json` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `8a5bf5b201…`, Webapp row at `8a5bf5b201`). `tools/recut_release.py --generated-at 2026-12-21T19:35:00Z --notes-file …` re-derived and re-signed the chain under the same release id `2026.12.17-1`: installer `3337592383ff8174a099b4bfa64d736145ca05e01e040e920197a1c80c9346d9` (1,894,518 bytes), manifest `f98e1513fc5b14a64702f04b8849a4ed4f3db27b11886d5daf6f9e9978c6c87c` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `e7d16278d74caeed03a80314418e629d39a14fe910f18a5b35e9d8a0fd679113` (1759 bytes, `2026.12.17-1` at `2026-12-21T19:35:00Z`) and `odile-verify.pin` `08229f87fe2144edbdbe3e094ee8191efb05e2623299bb15c86ac0708e25be3a` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,620 bytes and §4.4's command block checks `ccd736c5…`; the change-log numbers this card's row `v3.13aj`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.17-1` ODL-1071 guidance-ledger re-cut (card `t_253aa98e`, fork head `8a5bf5b201`).** A fresh tenant's first visit must open on the chat composer, not on Hermes' first-time splash ("Welcome to Hermes" / "Select your style", which covers the chat with the composer 0×0 until one click): `installer/odile_install.py`'s `ensure_ui_preferences` (called beside `ensure_telemetry`) seeds the machine-level guidance ledger `hermes.desktop.guidance.v1` = `{"renameSplash":"not_applicable","firstTimeSplash":"seen"}` create-only into `~/.hermes/ui-preferences.json` — mode 0644, owned by the tenant user. On a machine with no store it writes a valid document (`version` 1, non-empty `generation`, `revision` 1, the one `values` key); an existing store without the key gains only that key, keeps its generation and every other value, and bumps `revision` by one; a store that already carries the key (or cannot be read) prints `same` / is left alone and writes nothing; a dry run writes nothing. `tests/test_webapp_brand_reassert.py::UiPreferencesSeedTests` covers all five cases and `--self-test` pins the merge rules; `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` left `/var/tmp/odile-sim/home/odiletest/.hermes/ui-preferences.json` with that value (mode 0644, owner odiletest) and run 2 printed `tenant: same`, 0 writes; a no-click browser probe on a fresh sandbox seeded by the installer recorded `splash_visible: false`, `composerVisible: true`, no `Welcome to Hermes` / `Select your style` heading, `forbidden_assets: []`, and the 41 unique `/assets/*` of `browser-after15.json`. No page, template, claim, price, provider or approved sentence moved. The fresh-root manifest on `main` (`generated_at` `2026-12-21T19:25:00Z`, 47 skill rows, every row but `installer_sha256` unchanged) was re-cut in place: `tools/recut_release.py --generated-at 2026-12-21T21:48:00Z --notes-file …` re-derived `installer_sha256` and re-signed the chain under the same release id `2026.12.17-1`; no fresh-root manifest rebuild is claimed: installer `7279e968d19f8913e72b69c841b103927b4098a6b591a2b623661628c59bc13e` (1,900,668 bytes, `--verify-signature` prints `signature: OK (sha256 7279e968…)`, a one-byte edit reads `9430409a…` (1,900,669 bytes) and `signature: BAD`, exit 3), manifest `0a3948c7883f91b3d2c60341789242ced7be38e511083ec04108e4ab0f819454` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `1a1052a5a2d0cbc97cf2309ed5f09119c71dfa89caf47d4aef66d7be5d1dfb6b` (1,688 bytes, `2026.12.17-1` at `2026-12-21T21:48:00Z`) and `odile-verify.pin` `e28db7c65bf27c5bf83419905011200d09329f4ad923d77dc1131ebb5ef30bec` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 bytes and §4.4's command block checks `4533370ecccdf1e3d63150d64e7223385fffbd85e378cfb48fcec4ca8c3c9223`; the change-log numbers this card's row `v3.13ak`.

**The `2026.12.22-1` ODL-1074 stream-render pin cut (card `t_dcb770ac`, fork head `7506183515`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `8a5bf5b201d200178305f45b807cd4d6a25e1743` (ODL-1069) to fork head commit `75061835156173de56cc96e2a201cbae9a53c0ef`, which carries ODL-993/ODL-1070/ODL-1073's stream and route-switch render path cut: on the head's build a 2,000-token warm stream at 4x CPU (390x844) shows first paint under 1 s (380 ms on the quietest run, 916-981 ms on the inherited measurements), no stream or settle main-thread task over 200 ms (max 98-186 ms, 0 over) and no settle task over 100 ms (max 64 ms on that run); the Library route click-to-commit is 514-671 ms, and the session-row route is recorded as measured (1,321-1,696 ms at 4x CPU; best 1,049 ms on 21 December; residual per-render `clientWidth` read in `portal-row-indicator.ts:120` and `removeChild` ~241 ms) rather than a gate (Product Lead, 2026-12-22T18:00Z). Hermes vitest (28 files, 478 tests, plus `markdown-text.stream` 9) and `tsc --noEmit` are green for the touched files; the fix keeps code blocks readable while streaming. `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+34.g7506183 (2026.9.24) · upstream 774a456f · local 75061835 (+12839 carried commits)`). `scripts/manifest.py build --root /var/tmp/odile-sim --user odiletest --installer installer/odile_install.py --audit scripts/audit.py --generated-at 2026-12-22T19:00:00Z --out release/manifest.json` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `7506183515…`). `tools/recut_release.py --generated-at 2026-12-22T19:05:00Z --notes-file …` cut the new release id `2026.12.22-1`: installer `b0e32cb126876c378ea6b32a75bba1b84b170059bf742b5481eba98b54bc9d92` (1,900,859 bytes, `--verify-signature` prints `signature: OK (sha256 b0e32cb1…)`, a one-byte edit reads `a65fc894…` (1,900,860 bytes) and `signature: BAD`, exit 3), manifest `5dcc827067b719bcca35fcc427cd89abb22696edf73bff35b8af3f7f01871a6c` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `cb967caed60fda20857eb226a147ba99878f307972ffbc215c3e7f0f6b73aea5` (1,677 bytes, `2026.12.22-1` at `2026-12-22T19:05:00Z`) and `odile-verify.pin` `18b44649817fee19e89e07effd46d5e2be8a730328af5b3274824df2e9446312` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,622 bytes and §4.4's command block checks `10dab5e585713a6c90ede8494d7322565033d1d6c127e446d903cb5a8829cf7b`; the change-log numbers this card's row `v3.13al`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.23-1` ODL-1075 first-route pin cut (card `t_0253db2d`, fork head `40c307a8`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `75061835156173de56cc96e2a201cbae9a53c0ef` (ODL-1074) to fork head commit `40c307a8280fd9b027df99a63fea19d81ccad925`, which drops the ODL-1073 idle Library preload from `simplified-navigation-surface.tsx` — the no-click pristine first route is back to 41 unique `/assets/*` requests (from 52) with `external-link`, capabilities, KaTeX, plugin-catalog and terminal/editor chunks absent. `deploy/image/install-stack.sh`'s embedded merge helper also stops `index.html` modulepreloading the merged `odile-app` chunk: the tenant-served merged `html_entry` JS+CSS gzip -9 is 821,493 B on 6 files (from 2,300,796 B on 7) and the plain build is 1,184,517 B on 24 files. Hermes vitest for the touched files and `tsc --noEmit` show no error in a touched file. `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+35.g40c307a (2026.9.24) · upstream 774a456f · local 40c307a8 (+12840 carried commits)`). `scripts/manifest.py build --root /var/tmp/odile-sim --user odiletest --installer installer/odile_install.py --audit scripts/audit.py --generated-at 2026-12-23T06:31:00Z --out release/manifest.json` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `40c307a8…`). `tools/recut_release.py --generated-at 2026-12-23T06:35:00Z --notes-file …` cut release `2026.12.23-1`: installer `abe9dab15924c12467a157c69ab5248fc37437e2dca22a6dd739e3a2098b2474` (1,900,996 bytes, `--verify-signature` prints `signature: OK (sha256 abe9dab1…)`, a one-byte edit reads `d7f4af4d…` (1,900,997 bytes) and `signature: BAD`, exit 3), manifest `920dc5a70218b435c8596355b8cf4e203e9bedf0a33654f2a15dbbc1543854f5` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `e208a65139c73f8ce5a26b82a74b7903b6ce83c1b4fe69bb91cfae97caf54285` (1,685 bytes, `2026.12.23-1` at `2026-12-23T06:35:00Z`) and `odile-verify.pin` `3aaa22a60f93bb206ea91325e5ea22760bb608aa1e62171d28768966950bffd1` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,624 bytes and §4.4's command block checks `1f150ffbd4a97f180dcabd2176631c0de90b7de556d006e32fe2f9698f53150e`; the change-log numbers this card's row `v3.13am`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.23-2` ODL-1076 chat-only first-route pin cut (card `t_cef4a6e1`, fork head `6449d799`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `40c307a8280fd9b027df99a63fea19d81ccad925` (ODL-1075) to fork head commit `6449d7993644eb6244148b6dd273387bb7efe7ec` (Product Lead decision A, 2026-12-23 18:00Z): a Webapp chat route (`#/`, `#/<session-id>`) boots the chat-only entry — `src/chat-entry.tsx` and the slim gateway/session engine, chat route and composer without the workspace shell — while every other route and native Desktop keep the workspace entry; the reply renderer warms on the first composer interaction and the reply text waits for it; `deploy/image/install-stack.sh`'s embedded merge helper merges the chat entry's closure (rank `chat-entry` 0, `main` 1). On the tenant-served merge (Caddy `precompressed br gzip`, fresh seeded sandbox) the first route is 8 unique `/assets/*` and 462,599 B transfer (394,150 B Brotli-9 bodies) — down from 41 / 3,418,918 B — and `html_entry` JS+CSS gzip -9 is 103,170 B on 4 files (from 821,493 B on 6); the composer paints p50 479 ms warm at 4× CPU (from 8,102 ms) and 1,959 ms cold Fast-3G (from 14,564 ms); criteria 2 (prose 0 Shiki requests; fence 118,479 B highlighter gzip -9, reply max long task 73/0/0 ms), 3 (absent list 0 requested) and 5 (idle 0 requests/min) pass. Hermes vitest (3 files, 17 tests) and `tsc --noEmit` show no error in a touched file. `installer/sim_tenant.py --reset --apply --seed-port 8092` on `/var/tmp/odile-sim` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+41.g6449d79 (2026.9.24) · upstream 774a456f · local 6449d799 (+12846 carried commits)`). `scripts/manifest.py build --root /var/tmp/odile-sim --user odiletest --installer installer/odile_install.py --audit scripts/audit.py --generated-at 2026-12-23T19:55:00Z --out release/manifest.json` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `6449d799…`). `tools/recut_release.py --generated-at 2026-12-23T19:58:00Z --notes-file …` cut release `2026.12.23-2`: installer `b2f26a9fdeb4378dd20c27f789e29ec30fee6a94cef64e43635605c93fa3d343` (1,901,336 bytes, `--verify-signature` prints `signature: OK (sha256 b2f26a9f…)`, a one-byte edit reads `008d8359…` (1,901,337 bytes) and `signature: BAD`, exit 3), manifest `20422ffddeb4c6de5dc7e5577b89d01d533511562652c5a421b1f954da971fe0` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `5000e9c6251a06a2ea43db8e799fbd6de83d8df9aadc6b501b29e0aa831095cc` (1,803 bytes, `2026.12.23-2` at `2026-12-23T19:58:00Z`) and `odile-verify.pin` `610c7b12c9aeb9c2a2058d943fedf0c198387a28f43744fb2a413ba5b72e5874` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,620 bytes and §4.4's command block checks `b8f2c6a4fa6551c8c3951230b2d02981464c16ec5e166e03303467a53b10d041`; the change-log numbers this card's row `v3.13an`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.23-3` ODL-1076 chat-entry brand pin cut (card `t_cef4a6e1`, fork head `ce66263a`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `6449d7993644eb6244148b6dd273387bb7efe7ec` (ODL-1076's chat-only first route) to fork head commit `ce66263aec77cfb5292b2076a36ede4cfa918792`, the chat-entry brand pass after designer review round 1 (2 px ink focus rings and `:focus-visible` on every control, a wrapping 390/320 header with 44 px title/Workspace controls and the phone handoff hidden at ≤560 px, the composer boundary at `rgba(28,24,19,.55)` ≥3:1 on paper, the Message Odile aria-label and placeholder, an error banner above the composer with `id="odl-notice"` and a real Dismiss button, the fence reply pinned to the paper panel and ink tokens over the highlighter's inline palette, and sheet-level `::selection` pairs, the brand UI stack and italic placeholder). Measured on the tenant-served state (installer brand splice + `display.skin: odile`, Caddy `precompressed br gzip`, fresh seeded sandbox): the first route is 8 unique `/assets/*` and 432,887 B transfer (396,920 B Brotli-9 asset bodies plus `/odile-brand.js` and `/odile-favicon.ico`), `html_entry` JS+CSS gzip -9 is 103,552 B on 4 files (static closure 6 files / 115,453 B br); the composer paints p50 482 ms warm at 4× CPU (FCP p50 492 ms, boot max long task 78–121 ms) and 2,011 ms cold Fast-3G (FCP p50 2,016 ms); criteria 2 (prose 0 Shiki requests; fence 118,479 B highlighter gzip -9, reply max long task 0/0/53 ms), 3 (absent list 0 requested) and 5 (idle 0 requests/min) pass. Hermes vitest (3 files, 17 tests) and `tsc --noEmit` show no error in a touched file. `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+42.gce66263 (2026.9.24) · upstream 774a456f · local ce66263a (+12847 carried commits)`), `scripts/manifest.py build --generated-at 2026-12-23T21:15:00Z` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `ce66263a…`) and `tools/recut_release.py --generated-at 2026-12-23T21:17:00Z --notes-file …` cut release `2026.12.23-3`: installer `0c3a1de10cef743e18963fa414cb829d24f399a769402805ff5451d401d667c0` (1,901,620 bytes, `--verify-signature` prints `signature: OK (sha256 0c3a1de1…)`, a one-byte edit reads `84be2fb1…` (1,901,621 bytes) and `signature: BAD`, exit 3), manifest `d22e65f2f6b75ed81a38ab38799c02742eeb5ad598d8513b7890435a803077c4` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `55f59b2944bb85804b084fc1490fa656d6993af6649472a17f05561203df0757` (1,847 bytes, `2026.12.23-3` at `2026-12-23T21:17:00Z`) and `odile-verify.pin` `6f09b26079d472aaeab4316e81ab95290857c36ada3e8fc5b1f7c0b5e5c04b26` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,625 bytes and §4.4's command block checks `ad15669b05278a0b7a7049a87470c7de8da718d82dd2adc36bc3219792bc8f2d`; the change-log numbers this card's row `v3.13ao`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.23-4` ODL-1076 chat-entry error-banner wrap pin cut (card `t_cef4a6e1`, fork head `d473846d`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `ce66263aec77cfb5292b2076a36ede4cfa918792` to fork head commit `d473846d95b84eab082be494862cc9eb3a34dfba`: one declaration in the chat entry's stylesheet, `.odl-banner-error-text { overflow-wrap: anywhere; }`, so the real 59-character socket-ticket error path (`/api/webapp/socket-ticket?socket=gateway&profile=default`) wraps inside its column — at 390 the document and text are `390/390` and `278`, at 320 `320`/`208`, and at 195×422 (200 % of 390) the document is `scrollWidth==clientWidth==195` with the text `159/159` across six lines (`widest 155.6`) and the composer reachable by 21 px of vertical scroll, where before the fix the 233 px line overflowed a 159 px span and the page scrolled 56 px sideways. Measured on the tenant-served state (installer brand splice + `display.skin: odile`, Caddy `precompressed br gzip`, fresh seeded sandbox): the first route is 8 unique `/assets/*` and 432,887 B transfer (394,520 B Brotli-9 asset bodies), `html_entry` JS+CSS gzip -9 is 103,556 B on 4 files (static closure 6 files / 115,453 B br); the composer paints p50 495 ms warm at 4× CPU (FCP p50 504 ms, boot max long task 83–142 ms) and 1,976 ms cold Fast-3G (FCP p50 1,984 ms); criteria 2 (prose 0 Shiki requests; fence 118,479 B highlighter gzip -9, reply max long task 0/0/0 ms), 3 (absent list 0 requested) and 5 (idle 0 requests/min) pass. Hermes vitest (3 files, 17 tests) and `tsc --noEmit` show no error in a touched file. `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+43.gd473846 (2026.9.24) · upstream 774a456f · local d473846d (+12848 carried commits)`), `scripts/manifest.py build --generated-at 2026-12-23T22:18:00Z` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `d473846d…`, `hermes.webapp.output_sha256` `6df30a5b…`) and `tools/recut_release.py --generated-at 2026-12-23T22:20:00Z --notes-file …` cut release `2026.12.23-4`: installer `f16908e9d4d0d4b77c7c0d728f45672756abc4a8814d8e92900872447c2bc9db` (1,901,904 bytes, `--verify-signature` prints `signature: OK (sha256 f16908e9…)`, a one-byte edit reads `60fbc766…` (1,901,905 bytes) and `signature: BAD`, exit 3), manifest `7c9975af8c67f679c63cecf59b23f6f3d8e3cb10e76612c75cff9f744782d6a1` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `8da4553e89da20f63fdc5aaf90ae4e5c1bf3557550cc42da9d99ebc97b368c67` (1,734 bytes, `2026.12.23-4` at `2026-12-23T22:20:00Z`) and `odile-verify.pin` `2390e381ec85afbec38d09762a810540ee29969967739e80b83116ecd52f7d7f` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,623 bytes and §4.4's command block checks `f787651b12958c5d6d27dd5fe54ec2d77359bedfbd4ec5eba71690f72ac049e0`; the change-log numbers this card's row `v3.13ap`. No page, price, claim, approved sentence or public template sentence moved: no `web/` or `templates/` byte changed.

**The `2026.12.24-1` ODL-1076 follow-up Webapp-palette pin cut (card `t_e40573eb`, fork head `8c27bbbb`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit d473846d95b84eab082be494862cc9eb3a34dfba to fork head commit 8c27bbbb313d81e103d155748a7186166a96909c, whose `apps/desktop/src/chat-entry.css` `:root` defaults paint BRAND.md's core palette (`--paper` #EADFC4, `--card` #F2E9D4, `--ink` #1C1813, `--soft` #4A4136, `--error` #6E2A2A, `--edge` rgba(28,24,19,.55)) instead of the retired v0 paper; the same card repoints `templates/skin.yaml` (and its embedded installer copy) and `templates/webapp-brand.js` (and its image copy) to the same palette, declares the sheet tokens in the skin's `customCSS`, and has the brand splice rewrite the vendor shell's `theme-color` meta from `#0a0a0a` to #EADFC4. On the tenant-served Webapp (installer brand splice + `display.skin: odile`, Caddy assets) the chat first route and the workspace route `#/settings` both compute the sheet tokens and body `rgb(234,223,196)`; the composer boundary `rgba(28,24,19,.55)` composites #7C766A on card (`#F2E9D4`) = 3.73:1 and #797263 on paper = 3.60:1; the error text is `rgb(110,42,42)`; `::selection` is #EADFC4 on #1C1813 (inverted on the ink-filled Send); 390×844 and 1440×900 have no horizontal overflow; before/after screenshots are in `docs/evidence/t_e40573eb/shots/`. Hermes vitest (3 files, 17 tests: first-route, preload-main-bundle, markdown-text.stream) pass. `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin on `/var/tmp/odile-sim` (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+44.g8c27bbb (2026.9.24) · upstream 774a456f · local 8c27bbbb (+12849 carried commits)`), `scripts/manifest.py build --generated-at 2026-12-24T00:15:00Z` rebuilt the fresh-root manifest (47 skill rows, `hermes.commit` `8c27bbbb…`, `hermes.webapp.output_sha256` `f4e23b90…`, build sourceHash `642ca37a…`) and `tools/recut_release.py --generated-at 2026-12-24T00:18:00Z --notes-file …` cut release `2026.12.24-1`: installer `bb41a680963ce79d8fb26fae51cc67344cc09a6cc792e7340d7843ec37da08b7` (1,904,697 bytes, `--verify-signature` prints `signature: OK (sha256 bb41a680…)`, a one-byte edit reads `c2885ba8…` (1,904,698 bytes) and `signature: BAD`, exit 3), manifest `6276ef98fe4cc55b1b7ecd003cf4857ffc48da8567d01441e586b8a9944bf934` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `c2f26ea58bcd8d2fd207a446ade222b052b79f39d7ee4f01d3539dceae62a1e6` (2,201 bytes, `2026.12.24-1` at `2026-12-24T00:18:00Z`) and `odile-verify.pin` `9f91df1abeb7bca526e4844f4abe09808bb1309e01e81a3e1b55e8f92b29be3b` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,619 bytes and §4.4's command block checks `0578b1af942f333607d04f4cd26da27a9da8c3aaca7a01d56603cbd2ac55236b`; the change-log numbers this card's row `v3.13aq`. No page, price, claim, approved sentence or public template sentence moved; `web/` is untouched, and `templates/skin.yaml` / `templates/webapp-brand.js` changed palette values and comments only.

**The `2026.12.24-2` ODL-1076 follow-up brand-round-2 re-cut (card `t_e40573eb`, fork head commit `8c27bbbb`).** The designer brand round 1 left one Must and one Should: the tenant recipe skill `skills/odile-recipes/SKILL.md` §4 (CSV chart) still instructed the agent to paint the retired v0 paper `#F6F0E4`, and the comments in `deploy/image/webapp-chrome.css` and `deploy/demo-host/webapp-chrome.css` still said the skin seeded `--paper-v0`. The skill's chart background is now `#EADFC4` and its embedded installer copy is re-embedded byte for byte (`installer/odile_install.py` and `release/odile_install.py`, skill sha256 `4ed7acd7c18205c6a524326b4feeb75d330774cd5176470960f5335d0b7a9ba6`), and both chrome stylesheet copies carry the same comment naming the skin's core tokens (`--paper #EADFC4`, `::selection` `#EADFC4` on `#1C1813`) with no CSS rule or value change. No palette value moved from `2026.12.24-1`; the tenant Hermes pin stays on `odile/v1.0.6` at commit `8c27bbbb313d81e103d155748a7186166a96909c`. `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+44.g8c27bbb (2026.9.24) · upstream 774a456f · local 8c27bbbb (+12849 carried commits)`), `scripts/manifest.py build --generated-at 2026-12-24T01:52:23Z` rebuilt the fresh-root manifest (47 skill rows; changed rows vs 2026.12.24-1: `generated_at`, `installer_sha256`, `skills.odile-recipes`) and `tools/recut_release.py --generated-at 2026-12-24T01:52:41Z --notes-file …` cut release `2026.12.24-2`: installer `d892b6b10b544100a76efeb1cb494385579d321c1fbadca861ec2f3b9b951d79` (1,904,697 bytes, `--verify-signature` prints `signature: OK (sha256 d892b6b1…)`, a one-byte edit reads `9adbebe9…` (1,904,698 bytes) and `signature: BAD`, exit 3), manifest `595569c504d5a8ae9b75a667d7086a466543f2a440f6b1d2486945325edf06b1` (51,748 bytes), `skills.tar.gz` `4192c2a08bf49d7a826de97f23d0b46fdcf9dbef6b59bd22178f076df19bbb36` (875,921 bytes), `release/release.json` `3a0c37579e94801608a0fe45fc384f5c3044cdeb98ea24520a95e8158aa81c0e` (1,962 bytes, `2026.12.24-2` at `2026-12-24T01:52:41Z`) and `odile-verify.pin` `9a08a68140dca39621023198df6ba431143fe42ed0cfd2433243584c8cabb686` (2,680 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The pin is one of the five reviewed files in the archive, so the bundle is 20,621 bytes and §4.4's command block checks `7a541b30cb85df2df3979bace21a3d6bf666e53d379ab6092d0e048bbcc2625a`; the change-log numbers this card's row `v3.13ar`. No page, price, claim, approved sentence or public template sentence moved; `web/` is untouched, no CSS value changed from `2026.12.24-1`, and `templates/skin.yaml` / `templates/webapp-brand.js` bytes are unchanged from that cut.

**The `2026.12.25-1` ODL-1081 dashboard-first-route pin cut (card `t_641a959e`, fork head commit `bd3e2cac`).** The tenant Hermes pin advances on `odile/v1.0.6` from commit `8c27bbbb313d81e103d155748a7186166a96909c` to fork head commit `bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a`: the Webapp's first route is the Hermes dashboard (the workspace entry: the sidebar, Chats and the pinned `Start here — Odile demo`) instead of the ODL-1076 slim chat entry; `/` and the empty hash boot the workspace entry, a single-segment session id boots the chat entry, and `apps/desktop/scripts/preload-main-bundle.mjs` preloads the workspace main for the first route. Six fork files changed (45 insertions / 28 deletions); `vitest run src/lib/first-route.test.ts scripts/preload-main-bundle.test.mjs` passed 2 files / 9 tests. `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin: run 1 installed Hermes from the pinned `install.sh` (72,258 B, `4ce214a9…`; the vendor URL served 74,213 B `3ed57075…` on 2026-12-25 and was refused, so the pinned bytes were served for the sim), run 2 `tenant: same` with 0 writes and the launcher line `Hermes Agent v1.0.6+45.gbd3e2ca (2026.9.24) · upstream 774a456f · local bd3e2cac (+12850 carried commits)`. `scripts/manifest.py build --generated-at 2026-12-25T09:25:00Z` rebuilt the fresh-root manifest (47 skill rows; changed rows vs 2026.12.24-2: `generated_at`, `installer_sha256`, `hermes.commit`, `hermes.webapp.source_sha256` `a03caef6…`, `hermes.webapp.output_sha256` `9f643136…`) and `update/odile_update.py release … --with-webapp` plus `tools/recut_release.py --generated-at 2026-12-25T09:30:00Z` cut release `2026.12.25-1`: installer `af4a7ce3f089a8ecee5467f2c5271da037b7f00e497b96d3792853f4645910d6` (1,905,009 bytes; `--verify-signature` prints `signature: OK (sha256 af4a7ce3…)`, a one-byte edit reads `8fda7115…` (1,905,010 bytes) and prints `signature: BAD`), manifest `176a1d1e2baca278e1297b9376014eebb9758e4fcf3b013c809558c2cf44584d` (51,748 bytes), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 bytes — the 2026.12.24-2 tarball in `main` still carried the pre-fix skill bytes `1f50b00b…`, this cut re-built it to the manifest's `4ed7acd7…`), `webapp.tar.gz` `cb8c71fbe757d05395172a8e7e422eed853ec0b81f324c879993258c56eee36b` (18,399,617 bytes, the optional artifact: the commit moves the Webapp build, so `odile-update apply` can move a tenant in place), `release/release.json` `3a1e4abfb55a7da49db2fd290ab876f4c1238f91c7e98fde298d012af24bb1c0` (2,298 bytes, `2026.12.25-1` at `2026-12-25T09:30:00Z`) and `odile-verify.pin` `2d5625244cf208a7d778ce63a2787daea695338f312b9e86ca83be5e484f1886` (3,775 bytes); `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The bundle is 20,742 bytes and §4.4's command block checks `d72e995744190879773f6ed4e14f9592c2eab99efc03b96e42bf96525b0606fd`; the change-log row is `v3.13at`. `deploy/caddy/deploy_releases.py --publish-release release` installed the archive under `https://odile.fyi/releases/release-2026.12.25-1/`, and the live demo tenant was moved in place with `odile_update.py apply --yes --user tenant` (plan: installer replace `d892b6b1…` → `af4a7ce3…`, hermes checkout `8c27bbbb313d` → `bd3e2cacecf7`, webapp replace `d4ebaa269b4d` → `9f64313650ec`, records write), the staged Webapp refreshed (`odile-webapp-stage.mjs`: 917 files, changed 2,352), the brand re-asserted, `deploy_demo_public.py` re-run (PASS) and `check_demo_public.py` printed `PASS (76 passed, 0 failed)` including the two new landing rows. `docs/benchmarks/p1-first-route.json` was re-measured at the pin after the Product Lead re-cut P1 criterion 1 on 2026-12-25T18:07Z (`docs/product/DECISION-dashboard-first-route-budget.md`, P1 `open:` note): the dashboard baseline (merged image build: 43 unique `/assets/*`, 3,494,341 B transfer, `html_entry` gzip -9 770,317 B, composer p50 11,836 ms warm at 4× CPU / 15,349 ms cold Fast-3G; installer plain build: 246 assets / 2,214,678 B / 7,431 ms / 20,439 ms) carries limits 60 / 3,500,000 B / 1,200,000 B / 12,000 ms / 15,500 ms in `tools/perf_budget.py` and `tests/test_perf_budget.py`, and ODL-1088 owns re-tightening it to the old 60 / 1.2 MB / 1 s / 5 s target. Criterion 2 was re-measured in the same snapshot (prose 0 highlighter bytes / 0 `shiki*` requests; fence 117,640 B gzip -9) and the measured reply long tasks breach the old 200 ms budget (prose 167–294 ms, fence 152–278 ms; worst 294 ms), so the Product Lead re-cut that budget to 300 ms on 2026-12-26T17:00Z (`docs/product/DECISION-p1-reply-longtask-budget.md`; ODL-1088 owns the return to 200 ms), with the snapshot note and `docs/evidence/p1-first-route-budget.md` §10 recording the dated answer. No page, price, claim, approved sentence or public template sentence moved; `web/` is untouched.

**The `2026.12.26-1` ODL-931413f9 vision-guard pin cut (card `t_931413f9`, fork head commit `eb1bc390`).** The tenant Hermes pin advances on `odile/v1.0.6` from fork head commit `bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a` to fork head commit `eb1bc390c3882b63c3059910f2ef18a4f9c8c024`, which guards the vision auxiliary lane: an explicit vision provider that yields no client now raises `AuxiliaryClientUnavailable` instead of walking the auto vision backends (openrouter, nous, deepinfra), a configured `auxiliary.vision.fallback_chain` is honoured, and `provider: auto` keeps the auto walk (`agent/auxiliary_client.py::_resolve_call_client`; 2 fork files, 199 insertions / 5 deletions including the new `tests/agent/test_auxiliary_vision_no_auto_fallback.py`, 5 passed; V1b `tests/test_vision_no_auto_fallback.py` red at the pre-guard pin `8c27bbbb…` 3 of 4, green at the new pin 4 OK). `installer/sim_tenant.py --reset --apply --seed-port 8092` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+46.geb1bc39 (2026.9.24) · upstream 774a456f · local eb1bc390 (+12851 carried commits)`), the fresh-root manifest (`scripts/manifest.py build --generated-at 2026-12-26T21:08:00Z`) differs from 2026.12.25-1 only in `hermes.commit` and `installer_sha256` (47 skill rows; Webapp `source_sha256` `a03caef6…` and `output_sha256` `9f643136…` unchanged), and `update/odile_update.py release` plus `tools/recut_release.py --generated-at 2026-12-26T21:12:00Z` cut release `2026.12.26-1`: installer `a7b9bfb0ad5074a05c7963a6cf94dc1b0bf62d3d03e66a67290c726c4cd72247` (1,905,328 bytes; `--verify-signature` prints `signature: OK (sha256 a7b9bfb0…)`, a one-byte edit reads `aaa8425c…` (1,905,329 bytes) and prints `signature: BAD`, exit 3), manifest `b809ec3157111b977a6b5fc6ce1f2e689be3138ca466600268b7374a12757cee` (51,748 bytes), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 bytes), `release/release.json` `756945f3c47ae69e80d8a73263381ef34d4adba4d4630f47abfb5a75d16f5522` (1,941 bytes, `2026.12.26-1` at `2026-12-26T21:12:00Z`) and `odile-verify.pin` `2cfff1e8deb06ce39e2a65a8d92f2152b97b8f3140676e5efc826e55f2ca2e8e` (3,775 bytes); no `webapp.tar.gz` is carried because the Webapp build is byte-identical. `tools/recut_release.py --check` is rc=0 with the four signatures verifying and `installer/odile_install.py --self-test` prints `self-test: PASS`. The bundle is 20,741 bytes and §4.4's command block checks `1db4713ae6efa429f27ab414ede48dcc1dcf66bd3231a504feccfd5102a94f3e`; the change-log row is `v3.13au`. `docs/benchmarks/p1-first-route.json` names the new pin `eb1bc390` and release `2026.12.26-1` with the same Webapp build hashes and measured numbers (the guard commit touches no Webapp byte). Committed, not deployed: the live demo tenant stays on `2026.12.25-1` until ODL-1084 moves it onto the guarded pin. No page, price, claim, approved sentence or public template sentence moved; `web/` is untouched.

**The `2026.12.26-4` ODL-1088 slim-dashboard-first-route pin cut (card `t_a76e05e7`, fork head commit `d654ed7cc6`).** The tenant Hermes pin advances on `odile/v1.0.6` from fork head commit `667e05b4a643a190d175a24a9d6bffb1c129accf` (the card's brand round, release `2026.12.26-3`) to fork head commit `d654ed7cc60942cda64b76f2de542096498b9bdb`, which adds the session-resume fix on top of the brand round's eight Must fixes on the slim dashboard first route (`src/dashboard-entry.tsx`, `src/dashboard-entry/dashboard-app.tsx`, `dashboard-entry.css`: Odile wordmark and one h1, 44 px targets, 'Ask Odile' as both visible hint and accessible name, a full-width phone drawer with its own close control, Escape and a focus trap, every nav row routed to the workspace entry's own path, the phone handoff hidden at <=1023, the unused vendor font preloads dropped; `src/chat-entry/engine.ts` strips leading slashes in `sessionIdFromHash`; the chat entry's lazy MarkdownRow component is stored as a state value so resuming a session does not call it as a React updater). The first cut of this card was release `2026.12.26-2` at fork commit `16673eab25036d2ac24740c532082e381fe146dd`; the brand round (`667e05b4a6`, release `2026.12.26-3`) and this fix supersede it. Fresh-root sim `installer/sim_tenant.py --root /var/tmp/odile-ODL-1088/sim --user odile1088 --port 9188 --seed-port 8088 --reset --apply` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+49.gd654ed7 (2026.9.24) · upstream 774a456f · local d654ed7c (+12854 carried commits)`). Manifest rebuilt from that root at `2026-12-27T00:02:00Z` (47 skill rows, 9 package rows; changed rows vs `2026.12.26-3` only `generated_at`, `hermes.commit`, `hermes.webapp.source_sha256` `b89ab442…` and `hermes.webapp.output_sha256` `e438467a…`). Release `2026.12.26-4` cut with `update/odile_update.py release … --with-webapp` + `tools/recut_release.py --generated-at 2026-12-27T00:02:00Z`: installer `986fe25e882f4161a4bdfeabe0fc5f8c5e07707eb4017473f0616ebeb396faa2` (1,906,615 B; `--self-test` PASS, `--verify-signature` OK), manifest `c0366210106e420cb2b1afd451ad4c9cde4a885175654a6393bfec8ffddd6239` (51,748 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B), `webapp.tar.gz` `36d1d11ca7a85f5d63e9b91f1c341de2ae725e37cb96b872dd9c8d0d13756aca` (18,406,090 B, optional artifact because the Hermes commit moves the Webapp build), `release/release.json` `385950d089f214608181a2e51480192467b852757349a2269ed2eb75fcf5f794` (2,761 B, `2026.12.26-4` at `2026-12-27T00:02:00Z`), pin `72a920d9034b0cc3f8c5dd514b192d4ee7137912f69f1885ff7b65b4e58e3278` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The pin is one of the five reviewed files in the archive, so the bundle is sha256 `91a9b987acc6be09015b4f74c2fd3250cd84d23fcd9eb5f43a94d8953ddae31e` (20,741 B, `mtime=0`), named by §4.4 here, in `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/security/CLAIMS-VERDICT-strict.md` and `docs/runbooks/verify.md`, bound by `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree`. Tenant-served merged image build at the pin: 6 unique `/assets/*`, 169,393 B transfer, `html_entry` gzip -9 101,888 B, composer p50 463 ms warm at 4× CPU / 1,108 ms cold Fast-3G, first-message reply main-thread task 65 ms worst prose / 64 ms worst fence; P1 limits restored (60 / 1,200,000 B / 1,200,000 B / 1,000 ms / 5,000 ms / 200 ms). Published at `https://odile.fyi/releases/release-2026.12.26-4/`; the demo tenant moved in place (`odile-update apply`: installer `773c5ea2…` → `986fe25e…`, hermes `667e05b4…` → `d654ed7c…`, webapp `d97f5c41…` → `e438467a…`), Caddy `/assets` re-staged (920 files, 18 changed) and brand re-asserted (`same`); `check_demo_public.py` PASS (76 passed, 0 failed) including the dashboard landing rows at 1440 and 390, and the pinned session row opens the 28-message seed (32 rendered transcript rows). No approved sentence, page, price, access model or provider moved; `web/` untouched.

**The `2026.12.27-1` ODL-1084 `near-e2ee` tenant cut (card `t_1e18f105`).** The Hermes commit pin is unchanged at commit `d654ed7cc60942cda64b76f2de542096498b9bdb` (fork head on `odile/v1.0.6`); this cut moves the tenant's inference onto the in-process `near-e2ee` Hermes model-provider plugin (ADR-013). The signed installer embeds `plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` with sha256 pins, writes them to `$HERMES_HOME/plugins/model-providers/near-e2ee/`, and installs `nearai-inference-sdk==0.5.0` into the Hermes dependency venv named by `installs/<key>/facts.json`; `plugin.yaml` declares `python_runtime: external` so Hermes's plugin manager leaves the installer-managed SDK alone (measured on the pinned Hermes: without the flag PM workspace-solves the SDK against Hermes's `ruamel.yaml` pin, disables the provider and `hermes chat` exits `Unknown provider 'near-e2ee'`). The tenant template names `model.provider: near-e2ee` with the pinned model, removes the `custom_providers` Near AI plaintext route, pins all 19 auxiliary tasks to `near-e2ee` with `transient_retries: 0` and no `auxiliary.*.base_url`; `merge_config` drops `custom_providers` and any auxiliary `base_url` on a pre-E1 tenant re-run and converges to `same` (bounded caveat: the fast path returns `same` once every managed block contains the desired settings, so an E1-shaped config that already carries the desired blocks plus a stray `auxiliary.<task>.base_url` is not rewritten; the drifted shape drops it, and no writer produces that stray key today). `HERMES_INSTALL_SHA256` is re-pinned to the live vendor install script's sha256 3ed57075cda8a8301b3f39347852db0dbaad6fdd9c2f3c92c8719fd7b93cb084 (74,213 B; the 72,258-byte 2026-12-21 pin is refused by the live host; the diff is output rendering only, no new command, URL, eval or privilege). The smoke chat turn now runs with the same key environment the `odile-agent.service` unit reads from `EnvironmentFile=/etc/odile/key.env`, which the near-e2ee provider needs like the old custom key_env row. Fresh-root sim `installer/sim_tenant.py --root /var/tmp/odile-ODL-1084/sim --user odile1084 --port 9184 --seed-port 8084 --reset --apply` passed 28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+49.gd654ed7 (2026.9.24) · upstream 774a456f · local d654ed7c (+12854 carried commits)`); the fresh-root manifest (47 skill rows, 9 package rows) differs from 2026.12.26-4 only in `generated_at`, `installer_sha256`, `hermes.install_script_sha256` and `hermes.python_packages` (42 added including `nearai-inference-sdk==0.5.0`; 3 upgraded: `ruamel-yaml` 0.18.16 to 0.19.1, `httpcore2` and `httpx2` 2.15.1 to 2.18.2). Release `2026.12.27-1` cut at `2026-12-27T18:32:00Z` with `tools/recut_release.py`: installer sha256 c9cfeb0940bf89923ee4a74b6fdef3e67ac65b3637f38b2c3691e4cb54f4bb40 (1,963,642 B; `--self-test` PASS, `--verify-signature` OK; one-byte edit sha256 62b95a13e57806f8937f41eb21a2ae535df89b95d16a31873c884b57732b5776 at 1,963,643 B prints `signature: BAD`, exit 3), manifest sha256 362368bcd59a93fa4e82c1cc18c628f742ffac3e9de55cc23938c0446ae999d2 (52,787 B), `skills.tar.gz` sha256 3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f (875,921 B), `webapp.tar.gz` sha256 36d1d11ca7a85f5d63e9b91f1c341de2ae725e37cb96b872dd9c8d0d13756aca (18,406,090 B, unchanged), `release/release.json` sha256 68b2c3fda387475eb16ee9ae6063860398445854e0764457f3b81f733263d179 (3,059 B, `2026.12.27-1` at `2026-12-27T18:32:00Z`) and pin sha256 0dbdcb893827eca822db4e7d4e4fa84408468aa89f4c7c5eb2946555276ef5bb (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The pin is one of the five reviewed files in the archive, so the bundle is sha256 b89f643b05bb87f1e9841ab653ee41c8d57d5d425dc450bcb910de1308e0e86d (20,745 B, `mtime=0`), named by §4.4 in `docs/CLAIMS.md` (this card's `v3.13aw` row), `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/security/CLAIMS-VERDICT-strict.md` and `docs/runbooks/verify.md`, bound by `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree`. Bench probe on the fresh-root tenant (`docs/ops/evidence/ODL-1084/README.md`): a streaming chat turn answered `bench-e2ee-ok` with outer request keys exactly `encrypted_request` / `model` / `stream` and a `provider_tee` receipt; the auxiliary vision lane resolved `near-e2ee` (`NearE2eeClient`) and its image request was E2EE with a `provider_tee` receipt; `anthropic/claude-opus-4-8` was refused (`ValueError`) and `audio.transcriptions` was refused (`NearE2eeUnsupportedError`), each with zero HTTP requests; the fresh tenant signs in with the unchanged 302/401/200 gate. No approved sentence, page, price, access model, provider or public template sentence moved; `web/` is untouched.

**The `2026.12.27-1` clock-guard re-cut (card `t_151ba55a`, the ODL-1084
follow-up).** The same release id was re-cut at `2026-12-27T20:35:44Z` after
the tenant clock guard described in §4c (`ensure_clock` in the installer and
`systemd-timesyncd` in the image). The fresh-root sim
`/usr/bin/python3 -u installer/sim_tenant.py --root /var/tmp/odile-t_151ba55a/sim
--user odile151 --port 9197 --seed-port 8095 --reset --apply` passed 30/30
(run 1 provisioned, run 2 `tenant: same` with 0 write lines; the new clock
rows read `ok clock ... offset +0.00 s`). `scripts/manifest.py build --root
/var/tmp/odile-t_151ba55a/sim --user odile151 --installer
installer/odile_install.py --audit scripts/audit.py --generated-at
2026-12-27T20:35:44Z` rebuilt the manifest, and `scripts/manifest.py diff`
against the 18:32Z cut names exactly `installer_sha256` (its `generated_at`
moves with the stamp); `tools/recut_release.py --generated-at
2026-12-27T20:35:44Z --notes-file ...` wrote and re-signed the chain under the
same id: installer `ce5ff90b2ed99d64af010421d9ae39afe3c4edaf065b7fc5452f57fb1b858fda`
(1,975,976 bytes; `--self-test` PASS, `--verify-signature` OK; one-byte edit
`edd2e63add1e574cecb6938ae87ef5c32193c0af74a3bfa9a251fc260f45f0b5` at
1,975,977 bytes prints `signature: BAD`, exit 3), manifest
`74bfcad036438cc2fd718a5e1ef17c48ccf4bca9456bfee8e8021a1505adea4e` (52,787
bytes), `skills.tar.gz`
`3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921
bytes, unchanged), `release/release.json`
`ef15919633d635d2a50ad13a064b2c91dfff43e9478458bade07da0864f6b757` (3,329 bytes,
`2026.12.27-1` at `2026-12-27T20:35:44Z`) and `odile-verify.pin`
`bd567d9c7550a8fb7c450af8a141ff25d52f3ebad710ac0858b9c60414ad5a4f` (3,775
bytes); `tools/recut_release.py --check` is rc=0 with the four signatures
verifying. The pin is one of the five reviewed files in the archive, so the
bundle is `7170a06e1b421c04592ea0ecacd3de6f9cfeced5b3c4b8221defd33308ba8275`
(20,741 bytes) and §4.4's line checks it. The card's evidence
(`docs/evidence/t_151ba55a/`) also runs the same near-e2ee SDK check under a
process clock 3.86 s behind the reference: it fails
`gpu.jwt_verification_failed: not_yet_valid`, the installer steps the clock to
+0.5 s ahead, and its `--force-smoke` turn then verifies with
`signature_kind=provider_tee`; a reference 120 s ahead makes the unprivileged
installer refuse with the clock named. No approved sentence, page, price,
access model, provider or public template sentence moved; `web/` is untouched.

**The `2026.12.27-1` fresh-tenant first-visit re-cut (card `t_10376590`).** The
same release id was re-cut on 28 December 2026 at `2026-12-28T06:55:44Z`. A
fresh tenant's seed pair points at a storage-box sub-account directory that
holds no restic repository, and the first visit's `backup.py rekey` needs one:
the signed installer now runs `backup.py init` after writing
`/etc/odile/repo-key` (idempotent on a converged run; skipped for a rebuild
whose existing repository the typed code re-keys), the first-visit unit writes
`/var/cache/odile` so restic's cache directory exists under
`ProtectSystem=strict`, and `installer/first_visit.py` passes the backup
program's repo-file/key/known-hosts paths through. Artifacts at this cut:
installer `c859b28500f5090f36d6d99570c44d5775f4f99c6cdb1adb04746f7027733c5e`
(1,983,640 B), manifest
`a0c6cc110a4ba7531041b455c371241f37e49db6196e36fd4ebd1d9f13eb4af5` (52,787 B;
rows differ from the 20:35:44Z cut only in `installer_sha256` and
`backup_sha256`), `skills.tar.gz`
`3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f`
(875,921 B), `release/release.json`
`07f87c9b1fe3a09a7ed4e2f69f5856ecced1153892a9551227a0afc830785814` (2,402 B),
pin `e9e5cec2eaecbc9db948c90e932fae26fd75936abe0eb8f6bf59ded3a8acac30`
(3,775 B). The verifier bundle is
`cbc8e1bec2be102f69d8537fdc4f773c0b054dae8c95e7e07b44afb9b9365e88`
(20,746 bytes) and §4.4's line checks it. No approved sentence, page, price,
access model, provider or public template sentence moved; `web/` is untouched.

**The `2026.12.29-1` ODL-1105 NEAR AI (E2EE) model-set and fixed-catalog pin cut (card `t_454c9d18`, fork head commit `397119fc44`).** The tenant Hermes pin advances on `odile/v1.0.6` from fork head commit `d654ed7cc60942cda64b76f2de542096498b9bdb` to fork head commit `397119fc446731dd373fb509db932a5ddfdfc4c1`, which adds the generic `fixed_catalog: bool = False` provider-profile field and its gate (one picker row with `fixed_catalog: true` while the active provider is fixed-catalog; the model picker and model-visibility dialog hide "Add provider" / "Add custom model…" and the typed-id row; `/api/model/set` main and auxiliary and `switch_model` refuse any other provider or id outside the provider's resolved model list). The `near-e2ee` plugin's `display_name` is "NEAR AI (E2EE)", its `SEED_MODELS` is the 11 measured E2EE chat ids, `supports_model_listing=True`, `fetch_models` reads NEAR's public `/v1/model/list?limit=100` with the catalog predicate (vllm, attestationSupported, isReady not False, text out/in with input ⊆ {text, image}, non-empty supportedFeatures, canonical id; `None` on failure, no new disk file) and `_validate_model` accepts the seed or the last-known-good set and refuses an ineligible id before the SDK. `templates/config.yaml` gains the eighth managed block `nous: guest: false` (the free Nous identity is never set up), embedded byte-for-byte, `MANAGED_KEYS` names `nous` and the seven-key `E1_TENANT_KEYS` signature is unchanged; the embedded plugin pins are re-cut (`plugin.yaml` `598b4d1b…`, `__init__.py` `99ac2951…`, `README.md` `aa2bc8be…`) and `HERMES_INSTALL_SHA256` re-pins to the live vendor install script `ac3ed76f7c61759dd2b7f3a1f50b1d1886e1b7337278738ee83f9c42a6d739c4` (78,579 B). Fresh-root sim `installer/sim_tenant.py --root /var/tmp/odile-ODL-1105/sim --user odile1105 --port 9195 --seed-port 8095 --reset --apply` passed 30/30 (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+50.g397119f (2026.9.24) · upstream 774a456f · local 397119fc (+12855 carried commits)`); manifest rebuilt at `2026-12-29T07:10:00Z` (47 skill rows, 9 package rows; rows differ from `2026.12.27-1` in `generated_at`, `installer_sha256`, `hermes.commit`, `hermes.install_script_sha256`, the Webapp hashes and the Python packages `httpcore2`/`httpx2` 2.18.4 / `regex` 2026.12.31). Release `2026.12.29-1` cut with `tools/recut_release.py`: installer `709d320af81e7948263101beb0ca87039e262f24859e1499095d9887fded83be` (1,993,907 B; `--self-test` PASS, `--verify-signature` OK), manifest `56d3d34d6be9991e6cbd64cb270de7aeadfd9750135ef2d74a15232a5b755184` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B), `release/release.json` `2e2528c4df65ba9c222fb7773ef601897d9a102e4fb836f0b9a68df53303e8d0` (2,647 B), pin `8ebc23e07d0cdde6a38e3d4d33e75b340e35fb2c84e7098450d8232bc1f329ab` (3,775 B); `tools/recut_release.py --check` rc=0 with the four signatures verifying. The verifier bundle is `2003fdb5b40b46a7d2ed95a53929fc51b4aefa866b1add6aec623a8c614163ae` (20,739 bytes) and §4.4's line checks it. Published at `https://odile.fyi/releases/release-2026.12.29-1/`; the demo tenant moved in place (hermes checkout `d654ed7c…` → `397119fc…`, webapp `e438467a…` → `c53526f3…`, then the signed installer wrote the plugin/template/nous block), `GET https://demo.odile.fyi/api/model/options?include_unconfigured=1` → 1 row / 11 models, and `./odile-verify https://demo.odile.fyi --expect 208b3c8d…` PASS. No approved sentence, page, price, access model, provider or public template sentence moved; `web/` is untouched.

**The `2026.12.29-1` ODL-1115 password-reveal re-cut (card `t_97f7ac4d`).** Release `2026.12.29-1` was re-cut at `2026-12-29T22:27:27Z` under the same id: the four password surfaces (`/register`, `/forgot`, `/account`, `/first-visit`) carry one quiet text button per password field behind its error slot, the first-party `/reveal.js` is served by `app.py` and by `installer/first_visit.py`, the `.quiet.reveal:hover,.quiet.reveal:active` override in `web/odile.css` keeps the quiet control unfilled on hover and active against the base button hover rule, each password page's CSP gains `script-src 'self'` with `default-src 'none'` kept, and script-free pages keep no `script-src`. `installer/embed_first_visit.py` re-embedded `installer/first_visit.py` (sha256 `93294e41e9c7d20c78826778b28dd9a5bcfeb1c1eb0124e4e1367e02aea686b7`, 134,856 B), `web/first-visit.html` (sha256 `51e35529be52a1658158e07b9547f52f999f904dcd8552dd106ef66ffe0fa529`, 82,227 B), `web/odile.css` (sha256 `0ae1ea93769f28504dcd0cf7d10e7ac9f7f761c5d09adc7707bb75b0adc03420`, 10,482 B) and `web/reveal.js` (sha256 `05548c29e8d8f4d0c988673bd394bc416a9f7f633372e2829fb483844c127f89`, 597 B). Artifacts now: installer `ad5e49815c1b562b3fc5e5d423fc50ebc3563c1ee6514c690da24c4395188f56` (2,000,149 B; `--self-test` PASS, `--verify-signature` OK), manifest `e5f9ca807395d2902b3cea24106b91d3770ac37b531e9a91d8d4635001f0673a` (52,787 B; rows differ from the 07:10Z cut only in `installer_sha256`), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `8e1a86a8e63335f24ffc16366094031e2ee02e640c26c9d419a0331393331c75` (2,237 B), pin `a40ec4e1f1d07b8e8ae19e8bab1470ed530a326ea6aa4e8dddb33ebb56df5976` (3,775 B); `tools/recut_release.py --check` rc=0 with the four signatures verifying. The verifier bundle is `93471c491addb37dd0fc4dd9e4bbee87c3a3cb9bd9ec522db7796402fcd32090` (20,746 bytes) and §4.4's line checks it. No approved sentence, page, price, access model, provider or public template sentence moved.

**The `2026.12.29-1` ODL-1115 hover-selector re-cut (card `t_fd8b4275`).** Release `2026.12.29-1` was re-cut at `2026-12-29T23:31:54Z` under the same id: the base filled-button hover/active rule in `web/odile.css` now skips `button.quiet` and `button.secondary` (`button:not(:disabled):not(.quiet):not(.secondary):hover` and `:active`), so the quiet reveal and the account page's secondary controls take their own `BRAND.md` §Component states hover rows instead of the `--ink-hover` fill; the `.quiet.reveal:hover,.quiet.reveal:active` declaration stays as the reveal's own rule. `installer/embed_first_visit.py` re-embedded `web/odile.css` (sha256 `207cdc776e4c75a6a360f852f929751a2a2b96142b58ab6508ed67bf255cd0ec`, 10,883 B; `installer/first_visit.py` `93294e41e9c7d20c78826778b28dd9a5bcfeb1c1eb0124e4e1367e02aea686b7` 134,856 B, `web/first-visit.html` `51e35529be52a1658158e07b9547f52f999f904dcd8552dd106ef66ffe0fa529` 82,227 B and `web/reveal.js` `05548c29e8d8f4d0c988673bd394bc416a9f7f633372e2829fb483844c127f89` 597 B unchanged). Artifacts now: installer `36a75b3f44f184b43f763b3607ab9bb7b1476756950f140bd5b255813653ce2c` (2,000,550 B; `--self-test` PASS, `--verify-signature` OK), manifest `1b0eada0c292b1a2d10514bf09d90addcdb6cf29fb03f2b9b676ff29f5858b37` (52,787 B; rows differ from the 07:10Z cut only in `installer_sha256`), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `3dde5e9cb962ebbbe60d4af6d494b453b119947bde9f26ea5ed2e784dc407ffb` (2,295 B), pin `e96ab9d2acee14fa4bf1d3912a8c62333c214d041026863b741fccdd45afb64e` (3,775 B); `tools/recut_release.py --check` rc=0 with the four signatures verifying. The verifier bundle is `075940f6d590c732d9c5959159fe0fe8f5fdce0f402a77aa5b5d331660640760` (20,741 bytes) and §4.4's line checks it. No approved sentence, page, price, access model, provider or public template sentence moved.

**The `2026.12.29-1` ODL-1119 fresh-install refusal and rekey-classification re-cut (card `t_72c03d71`).** Release `2026.12.29-1` was re-cut at `2026-12-30T12:53:17Z` under the same id: `installer/odile_install.py`'s `ensure_backup_repo` refuses a fresh install loudly when the repository starts `sftp:` and the SFTP transport key `/etc/odile/backup-ssh/id_ed25519` is absent (SystemExit naming the key path and that the seed carries no backup pair; the dry run still prints `would init` and a rebuild still prints its skip), and `scripts/backup.py`'s `command_rekey` classifies a candidate `snapshots` probe failure the way `snapshot_info` does — `WrongPassword` (exit 12, `no key opens the repository`) only when restic exited 12 or the combined stderr+stdout carries `wrong password` or `no key found`, otherwise `Missing` (exit 3) naming the repository and the failure's last output line — so `/first-visit` shows `The backup was not keyed. Try again.` on an unreachable repository and still shows `That recovery code does not open this backup.` for a genuine wrong key. `installer/embed_backup.py` re-embedded `scripts/backup.py` (sha256 `209a7700dfd6b0e2b2171caea843f1629f9be3d259cc12d5078f40f486a2e526`, 71,591 B) and `tools/recut_release.py` re-derived and re-signed the chain. Artifacts now: installer `5ee1e47f15d60826140e77fddf97db14dd418731c60868e9750f47f0f518b6ad` (2,002,328 B; `--self-test` PASS, `--verify-signature` OK), manifest `cc5d8a47ef780a22eeed88d25df568b4daf26ca8319a8f8b3447a1f25eff64f2` (52,787 B; rows differ from the 23:31:54Z cut only in `installer_sha256` and `backup_sha256`), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `f09ee822ad400e4af01715658bd41e2f804d5675da3f88149dbafcd0310919dc` (2,928 B), pin `fde3974014b18332da08b01001f1815bbd4168730dfe7c4dfbd2a7f9d565006f` (3,775 B); `tools/recut_release.py --check` rc=0 with the four signatures verifying. The verifier bundle is `80d5d74cdd3e17ed496007ff8c6d1e13ffad401129af22e47075182c443ae8e9` (20,744 bytes) and §4.4's line checks it. No approved sentence, page, price, access model, provider or public template sentence moved; `web/` is untouched.

**The `2026.12.29-1` ODL-1123 fresh-tenant install-window re-cut (card `t_c66f2f51`).** Release `2026.12.29-1` was re-cut at `2026-12-31T07:16:00Z` under the same id: `installer/odile_install.py` writes `/etc/odile/provisioned.json` last (after `ensure_repo_key` and `ensure_backup_repo`), `installer/first_visit.py` gates GET and POST `/first-visit` on that marker beside `repo-key` and answers a retryable 503 still-finishing page with a `Try again` link and `Retry-After: 15` instead of a 500 `The backup was not keyed. Try again.`, and `verify/verify.py` answers 503 on `/verify` and `/` until the marker exists (the gate is opt-in via `--provisioned-file`; the tenant `odile-verify.service` unit in `VERIFY_UNIT_TEMPLATE` and `deploy/image/odile-verify.service` passes `/etc/odile/provisioned.json`, so a fresh tenant stays 503 until the installer ends while a host whose unit omits the flag — the demo host — keeps 200), so the recycle wait and the account queue's readiness probe cannot record `provision_state = ready` before the installer ends. `installer/embed_first_visit.py` re-embedded `installer/first_visit.py` (sha256 `80e83f56e9e07e9322c90fec98fb55dc199992e155f1fb67d21199f2a86cf297`, 139,811 B) and `installer/embed_verify.py` re-embedded `verify/verify.py` (sha256 `ec73e7bb9f3a6e51a1fd8e1adfd0e5b63bd4412bf85f0c0ea62c7e0a550eae27`, 69,107 B); the pin's `releases["2026.12.29-1"].release_json_sha256` follows the new document. Artifacts now: installer `ea98b8c8bf79b13e374ffbc08c350027131d8f6a29d482b6c6eb5029884f3baa` (2,012,338 B; `--self-test` PASS; `--verify-signature` OK), manifest `3e8d5fd717694c9b252085aa0a6d5186f195deaff12c3a9c7a0437355ea0eb63` (52,787 B; rows differ from the 12:53:17Z cut only in `installer_sha256`), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `847fa01b6a7207b500ef0f73d09ef10ffb1fad669c7ff32b6fe0f60f1b22314c` (2,916 B) and pin `939a4c285e861133795564496b1d3592d5638a7a0f5f73aa3019518dc5440df1` (4,878 B); `tools/recut_release.py --check` rc=0 with the four signatures verifying. The verifier bundle is `151242f3b59ebc6f87ce75755197046f920c8c101424dc4a5c2e0fecbdd9c661` (20,821 bytes) and §4.4's line checks it. The new tests are `tests/test_first_visit.py::StillFinishingTests::test_the_2026_12_31_window_answers_a_retryable_page_then_the_code` and `tests/test_recycle.py::VerifyPageReadinessTests::test_verify_answers_503_until_the_provisioned_marker_exists`. No approved sentence, price, access model, provider or public template sentence moved; `web/` and `templates/` are untouched.

**The `2026.12.29-1` ODL-1131 `nearai-inference-sdk` 0.6.0 re-cut (card `t_31671142`).** Release `2026.12.29-1` was re-cut at `2027-01-02T18:45:00Z` under the same id: the `near-e2ee` model-provider plugin moves to `nearai-inference-sdk==0.6.0` — the plugin's `SDK_VERSION` gate is `"0.6.0"`, `plugin.yaml` declares `nearai-inference-sdk==0.6.0`, the signed installer's `NEAR_SDK_VERSION` is `"0.6.0"` and `NEAR_E2EE_PLUGIN_FILES` re-embeds `plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` byte-for-byte with sha256 pins (`ce1aa328…`, `8f0ec288…`, `85bf2ea5…`), and `deploy/image/install-stack.sh`'s `ensure_near_sdk` installs 0.6.0; `signing_algo` stays `ed25519` and no `pq` extra is installed. The fresh-root sim `installer/sim_tenant.py --root /var/tmp/odile-ODL-1131/sim --user odile1131 --port 9186 --seed-port 8086 --reset --apply` passed 30/30 (run 2 `tenant: same`, 0 writes; launcher `Hermes Agent v1.0.6+50.g397119f (2026.9.24) · upstream 774a456f · local 397119fc (+12855 carried commits)`); the fresh-root manifest rebuilt at `2027-01-02T18:39:30Z` names `nearai-inference-sdk==0.6.0` in `hermes.python_packages` (rows differ from the 2026-12-31 cut in `generated_at`, `installer_sha256`, `nearai-inference-sdk` 0.5.0→0.6.0, `bitarray` 3.13.0→3.13.1 and `regex` 2026.12.31→2027.1.1). A real streaming turn through `near-e2ee` on 0.6.0 returned a `provider_tee` receipt with outer JSON keys exactly `encrypted_request` / `model` / `stream`, and a refused model returned no assistant text with zero HTTP requests (evidence: `docs/ops/evidence/ODL-1131/README.md`). Artifacts now: installer `a3706251412f29a9858c0e44ce6af0a1c795c72ea7a2b309067636ac5e9efa5d` (2,012,328 B; `--self-test` PASS; `--verify-signature` OK), manifest `00bfb6d44dcd30498c9088434efc712c4c77d6a13c99557ddc1ffda40090ef1b` (52,785 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `885f31f9180e4a255ca31990fda0f1a212e0e14ad695f1cb4ca5eeb9960c2669` (2,567 B) and pin `c4acdab532f286a43310613992eeb8cc36428373cfc7fb1ea8f124223102c9c4` (4,878 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `886eb975d19d1506c1b64c24b2bea040d64c606b40ae44028ce3adfce29d4f47` (20,820 bytes) and §4.4's line checks it. No approved sentence, price, access model, provider or `web/` or `templates/` byte moved.
