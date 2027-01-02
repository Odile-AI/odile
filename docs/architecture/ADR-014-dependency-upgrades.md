# ADR-014 — Dependency upgrades: the pin inventory, the rule per layer, and the automatic watch

**Status:** Accepted · 2 January 2027 · Architect · card ODL-1132 (`t_193b8c03`)
**Answers:** Savio's directive of 2 January 2027 — "Also set up for automatically
upgrading Odile's dependencies in general to benefit from latest features and
security patches." This ADR is the policy and the inventory; ODL-1133 implements
the watch and the Dependabot config without re-deciding either.
**Decision owner:** Architect (schemas, interfaces, module boundaries and this
policy). **No escalation to Savio:** the decision adds no trust boundary, no
product provider or network path, no standing credential on a tenant, no access
model change and no public sentence. The watcher reads public release metadata
over HTTPS from HQ and holds no tenant credential; Dependabot is already enabled
on the repository. Any later change that does add a provider, a trust boundary,
a standing credential or a stronger public sentence is not covered by this ADR
and goes to Savio; a public sentence goes to the Product Lead and, where not in
`docs/CLAIMS.md`, Savio.
**Related:** `docs/architecture/PIN-POLICY.md`; `docs/architecture/ADR-011-hermes-v1.0.0.md`
§3.6–§3.7; `docs/architecture/ADR-013` (`docs/architecture/ADR-e2ee-inference.md`)
§4.4; `docs/architecture/ADR-005` (`docs/architecture/ADR-upgrades-and-model.md`);
`docs/ops/OPERATING.md` § *Hermes upgrades — forward only*, § *Release cadence*;
`docs/runbooks/update.md` §1–§3, §7, §10; `docs/runbooks/install.md` §4b, §6.1;
`docs/AGENT-ORG.md` §3. Cards: ODL-1131 (SDK 0.6.0, merged 2027-01-02 at
`a656ebe6b8`), ODL-1133 (watch, depends on this), ODL-1134 (post-quantum
evaluation).
**Evidence:** `docs/ops/evidence/ODL-1132/README.md` (git-excluded, on this host):
the tree greps behind every row, the upstream reads with timestamps, the
inventory table pasted from here and the ADR sha256.

---

## 1. The invariants at risk

The product promises that a tenant runs only what a signed release names, that
pins have provenance a stranger can check, and that no one at HQ can change a
running tenant. Four sentences a test or a reviewer can falsify:

- **I1 — the signed release chain is the only shipping path.** Every shipped
  byte set is named by `release/release.json`, whose `manifest` names
  `release/manifest.json` and whose artifacts are hashed; the manifest names the
  installer and every package/skill hash; `odile-verify.pin`'s
  `provision_release_sha256` equals the document's SHA-256; the four detached
  signatures verify with `installer/odile-signing-key.pub`; and `make check`
  binds `docs/CLAIMS.md` §4.4's bundle hash to the tree
  (`tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree`).
  At this head `tools/recut_release.py --check` exits 0 with four signatures OK.
  A pin bump that changes a shipped byte without re-running the chain reds the
  gate or ships a mismatched signature.
- **I2 — every pin has a named site and a dated provenance.** The inventory in
  §2 is read from the tree at this head, not from memory; each row names the
  file(s) that carry the pin and what a bump must re-prove. No pinned layer is
  resolved from "latest" at tenant runtime.
- **I3 — no unattended in-place change on a tenant.** The dependency watch only
  files cards: it never edits a pin, installer, release or tenant file; never
  runs `hermes update` or `tools/recut_release.py`; never merges; never starts
  an updater on a machine. Nothing on HQ connects to a tenant. The only tenant
  change paths remain the signed release the machine pulls
  (`odile-update`, manual by default, timer only by explicit user consent) for
  the app layer, and rebuild-and-restore for the boot chain, OS packages,
  Python/npm environments and any lockfile-moving Hermes commit (`docs/runbooks/update.md`
  §2, §10).
- **I4 — gated layers stay gated.** The boot chain, UKI/kernel/firmware, OS
  pins, the tenant Hermes pin and its install-script hash, crypto and provider
  changes, signing keys and AMD trust roots never move on a watcher card alone.
  The named seat in §2 approves each bump; an agent never auto-merges, and this
  policy does not approve auto-merge for any class.

A change that breaks I1–I4 is a different product: it either lets unsigned bytes
reach a tenant, loses the record of what a tenant runs, or gives HQ a path it
promised not to have.

---

## 2. The inventory at this head

Every pinned dependency layer, checked against the tree at `main`
`7a4a0c4ee1` on 2 January 2027, after ODL-1131 and ODL-1129 merged (`git grep`
commands and raw output are in the evidence file; every hash and line ref below
is read at that head). `auto-filed` means the watch opens one card per newer release
and the normal builder → verifier → signed-release path ships it; `Dependabot`
means a GitHub Dependabot version-update PR; `gated` means a named seat approves
and the watch never files it. Approving seats per class: **auto-filed** →
Verifier at the merge, with Architect for a contract/schema/trust-boundary
change, Security for crypto/attestation/provider behaviour, Product Lead for a
public sentence and Savio before merge for any new provider/trust boundary;
**Dependabot** → Verifier (CI green, diff reviewed; never auto-merged; a new
action is gated, not a version update); **gated** → the seat named in the row.

| Layer | Pin value and pin site(s) at this head | Owner | Class / approving seat | What a bump must re-run |
|---|---|---|---|---|
| `nearai-inference-sdk` (app layer, Python, exact pin) | `nearai-inference-sdk==0.6.0` at `plugins/model-providers/near-e2ee/plugin.yaml:8`; `SDK_PACKAGE` / `SDK_VERSION = "0.6.0"` and the `_check_sdk_version` runtime gate at `plugins/model-providers/near-e2ee/__init__.py:37-38,104-116`; `NEAR_SDK_VERSION = "0.6.0"` / `NEAR_SDK_REQUIREMENT` (symbols, `installer/odile_install.py:447-448`); the `NEAR_E2EE_PLUGIN_FILES` tuple (`installer/odile_install.py:15237-16356`; the embedded copy's `SDK_VERSION` at `:15291`) carrying the three plugin files byte-for-byte with sha256 pins `ce1aa328…` (`plugin.yaml`), `8f0ec288…` (`__init__.py`), `85bf2ea5…` (`README.md`); literal `nearai-inference-sdk==0.6.0` at `deploy/image/install-stack.sh:271,294,296,297` (plus the bare `0.6.0` compares/messages at `:288-289,301-302,305`); prose in `plugins/model-providers/near-e2ee/README.md:5,29,33`; derived copies `release/odile_install.py` and `release/manifest.json:1327` (`nearai-inference-sdk==0.6.0`); test pins in `tests/test_near_e2ee_plugin.py`, `tests/test_installer_copy.py`, `tests/test_runtime_dependencies.py` | Builder (backend); Architect owns ADR-013's contract | **auto-filed** · Verifier (escalate: Architect on plugin/contract change, Security on crypto/attestation change, Savio on a new provider or trust boundary) | Edit all pin sites and the embedded plugin bytes/sha256; `tests/test_near_e2ee_plugin.py`, `tests/test_installer_copy.py`, `tests/test_runtime_dependencies.py`, `tests/test_clock_sync.py`; fresh-root sim `installer/sim_tenant.py --reset --apply` (run 2 must print `tenant: same`, 0 writes); rebuild `release/manifest.json` from the fresh root with `scripts/manifest.py build`; `tools/recut_release.py` then `--check` rc 0; update the `docs/CLAIMS.md` §4.4 bundle hash and change-log row (plus `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/security/CLAIMS-VERDICT-strict.md`, `docs/runbooks/verify.md`); a live streaming `provider_tee` turn when the crypto/attestation path changes (the ODL-1131 rule); re-cut `docs/architecture/ADR-e2ee-inference.md` §4.4's pin sentence if the contract text moves; `make check`. `HERMES_COMMIT` does not move. Existing tenants: `odile-update` never writes the Python venv, so a machine picks the new SDK up by an installer run or rebuild-and-restore, not by an in-place update (§3). |
| Hermes Agent — tenant pin (Odile fork) | repo `https://github.com/Odile-AI/hermes-agent.git`, branch `odile/v1.0.6`, commit `397119fc446731dd373fb509db932a5ddfdfc4c1`, prefix `Hermes Agent v1.0.6`, vendor install script `ac3ed76f7c61759dd2b7f3a1f50b1d1886e1b7337278738ee83f9c42a6d739c4` at `installer/odile_install.py:200-204,220`; same defaults at `deploy/image/install-stack.sh:69,77-79`; `PINNED_COMMIT_REF` and `EXPECTED_VERSION` at `deploy/image/bench.py:48,54`; `hermes_version` at `deploy/image/firstboot-fixture.py:147`; `release/manifest.json:6-11` (commit, `install_script_sha256`, `pnpm-lock.yaml` `815861b4…`, `uv.lock` `d62b333e…`), plus the resolved `node_packages`/`python_packages` records; derived copies `release/odile_install.py`; measurement snapshot `docs/benchmarks/p1-first-route.json:13` | Architect (ADR-011 replay and pin) + Builder | **gated** · Architect + Verifier; Security on a behaviour/trust change; Savio on a new provider/trust boundary | Fork replay/merge into a new `odile/v*` branch (ADR-011 §3.3); update every pin site above, re-embed the signed installer and re-sign (`installer/odile_install.py`, `.sig`, `release/`); re-measure and re-pin `HERMES_INSTALL_SHA256` against the served script; run `tests/test_runtime_dependencies.py`, `tests/test_perf_budget.py`, `tests/test_vision_no_auto_fallback.py`, `tests/test_recover_sh.py`, the image bench; fresh-root sim; rebuild manifest (commit, install-script hash, both lockfile hashes, node/Python packages, webapp hashes); `tools/recut_release.py` and `--check`; claims §4.4 hash row; re-cut ADR-011 §3.6/§3.7 and ADR-013 if the plugin contract moves; `make check`. The tenant pin moves only on a signed release re-cut. A bump whose lockfiles or installed Python pins move is refused by `odile-update` as a reinstall (§3). HQ's own checkout is separately forward-only via `tools/hq_upgrade.sh` and is not this pin. |
| Debian 13 OS packages and snapshot | `OS_SUITE = "trixie"`, `OS_SNAPSHOT = "20261108T144109Z"`, `OS_SNAPSHOT_BASE = "https://snapshot.debian.org/archive/debian"` at `installer/odile_install.py:310-312`; `BROWSER_LIBRARY_PINS` (21 entries, `:323-348`) and `OS_PACKAGE_PINS` (30 total: caddy `2.6.2-12+deb13u1`, curl `8.14.1-2+deb13u5`, git `1:2.47.3-0+deb13u1`, nodejs `20.19.2+dfsg-1+deb13u2`, npm `9.2.0~ds1-3`, openssl `3.5.7-1~deb13u2`, python3 `3.13.5-1`, restic `0.18.0-1+b4`, tmux `3.5a-3`, plus the browser libraries and `fonts-dejavu-core`) at `:349-362`; `OS_OPTIONAL_PINS = {}` at `:372`; `deploy/image/sealed-image.sh:78-79` (`release_snapshot`) reads `OS_SNAPSHOT` from the installer (no second copy); derived copy `release/odile_install.py`; `release/manifest.json` `packages.os` is a probe record, not the pin table | Architect (pin table/snapshot) + Builder | **gated** · Architect + Verifier; Security on a CVE or claim; Savio on an OS/trust claim | Bump versions and `OS_SNAPSHOT` in the same edit; verify every pinned version exists in that snapshot and re-run the chroot proof (`docs/runbooks/install.md` §6.1); `installer/odile_install.py --self-test`; fresh-root sim; manifest rebuild (tenant mode reads the installer's pin table); `tools/recut_release.py` and `--check`; claims §4.4 hash row; `make check`. Never an in-place tenant update: OS packages are rebuild-and-restore; a sealed-image rebuild moves `deploy/image/tenant-image.pin` through `uki.sh`, never by hand. |
| Servury measured boot release (`odile-verify.pin`) | schema 2; `provision_release = "2026.12.29-1"`, `provision_release_sha256 = "885f31f9180e4a255ca31990fda0f1a212e0e14ad695f1cb4ca5eeb9960c2669"` (equals `sha256(release/release.json)`; `odile-verify.pin` sha256 `c4acdab5…`); demo record `measurement e99728ef…`, `report_version 5`, `policy 0x30000`, `commit 9678eb3a…`; `releases` entries `2026.11.1`, `2026.11.2`, `2026.12.24-2`, `2026.12.29-1`, each with `release_json_sha256`, `artifacts` (`OVMF.amdsev.fd 8731846c…`, `vmlinuz 96758c40…`, `initrd.img 8c2aff57…` / `f045406e…`), `measurement_parameters` (`EPYC-v4`, `0x1`, `0x30000`, `QEMU`), `vcpu_counts`, `inputs` (`kernel_version 6.12.115+deb13.1-amd64`, `kernel_package_sha256 6aa130b0…`, `debian_snapshot` `20261103T000000Z` or `20261108T144109Z`, `edk2 edk2-stable202505 unknown`) at `odile-verify.pin`; `odile-verify` validates each entry; `docs/architecture/PIN-POLICY.md` §4.2, §6 | Architect + Security | **gated** · Architect + Security; Savio if `measurement_parameters` changes the confidentiality claim or a new provider/trust boundary | PIN-POLICY §6 rotation only: fetch and hash-check the release directory (`sha256sum -c`), compare `measurement_parameters` (a change is an Architect review, not a hash bump), measure one machine twice with `sev-snp-measure`, run `blackbox-verify`, **add** a release block and never edit an entry a tenant may still boot, never move `provision_release`/`provision_release_sha256` (the cut writes those), `./odile-verify https://odile.fyi` PASS, `make check`. Rebuild-and-restore; no watcher files this; `odilectl` flags `release_drift` rather than moving a tenant. |
| Servury build artifacts, UKI pin and image signing cert | `deploy/image/sealed-initrd.sh:46-52,87` (`RELEASE = "2026.11.1"`, `VMLINUZ_SHA256 96758c40…`, `INITRD_SHA256 8c2aff57…`, `SOURCE_SHA256 ef888e88…`, `SNP_REAL_SHA256 1e2a6c07…`); `deploy/image/uki.sh:42,56-58` (`OVMF_SHA256 8731846c…`, `SIGN_CERT deploy/image/odile-image-signing.crt`), `tools/uki_cycle.py:79` duplicate OVMF pin; `deploy/image/tenant-image.pin` (release `2026.11.1`, `hook_sha256 949adeb2…`, kernel/initrd/OVMF sha256, `uki_signed` measurement `5d2df17b…` / sha256 `0dd001df…`, `uki_unsigned` `2bb1908f…` / sha256 `98f26ec7…`, `signature.cert_sha256 aea9052c…`, fingerprint `5A:21:B4:7F:…:C0`); `deploy/image/odile-image-signing.crt` (CN=Odile image signing (bench) 2026, valid 2026-11-10 to 2036-11-07) | Architect (image inputs) + Builder builds; Security signs off | **gated** · Architect + Security | Rebuild from the pinned Servury release after `sha256sum -c`; update the hashes in `sealed-initrd.sh`/`uki.sh` from the verified release only; rebuild the sealed image and UKI; have `uki.sh` write `deploy/image/tenant-image.pin` from built artefacts (never hand-edit it); re-run the bench and `./odile-verify`; update the signing cert and its recorded `cert_sha256`/fingerprint together if the signing material rotates (Security + Savio); `make check`; rebuild-and-restore. No watcher. |
| Servury `blackbox-verify` audited binary | sha256 `8c937f02a94e83e7618a98b16a961a0f09b309cefa4100abc1f05e994df30f97` at `scripts/verify_and_unlock.sh:60,74`; embedded in `installer/odile_install.py:10814` and `release/odile_install.py:10814`; named at `docs/architecture/PIN-POLICY.md` §5.2 and `docs/CLAIMS.md` §4.4 | Security + Architect | **gated** · Security + Architect | Fetch and audit the replacement binary; confirm it matches the vendor release tarball; update the hash in `verify_and_unlock.sh` and both embedded copies; re-run the script self-test and `make check`; `tools/recut_release.py` and claims §4.4 hash row if shipped bytes move. No watcher. |
| AMD Milan ARK and KDS trust root | `ARK_SHA256 = "69d063b45344d26a2e94e1f4210de49ef555308287d4c174445c95639a540bcd"` at `tools/snp_report.py:73`; `KDS_BASE = "https://kdsintf.amd.com"`, `KDS_PRODUCT = "Milan"` at `:95-96`; `odile-verify` checks the VCEK → ASK → ARK chain against it; `scripts/verify_and_unlock.sh:61` and the embedded copy carry the KDS base; vendored chain `tests/fixtures/amd/{ark,ask}.pem` | Security + Architect | **gated** · Security + Architect; Savio if the trust root or verification claim changes | Replace the ARK DER only from AMD's published root; update `ARK_SHA256`, the vendored fixtures and any embedded copy; re-run `./odile-verify` (demo and a fixture report), `tests/test_verify.py` and `make check`; re-cut the release if a shipped byte moves. No watcher. |
| Odile release signing key (trust anchor) | `installer/odile-signing-key.pub` sha256 `13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2`; `PUBLISHED_KEY_SHA256 = "13e8c2ae…"` and `PUBLISHED_KEY_FINGERPRINT = "SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8"` at `installer/odile_install.py:18981-18982`; copies `release/odile-signing-key.pub`, `installer/odile-signing-key.prev.pub` (same bytes today); `--self-test` pins the shipped pair | Security | **gated** · Security + Savio (secret rotation) | Generate the new key on HQ; publish the new public key at `/odile-signing-key.pub`; update `installer/odile-signing-key.pub`, `release/odile-signing-key.pub`, `PUBLISHED_KEY_SHA256`/`PUBLISHED_KEY_FINGERPRINT`, keep the previous public key for rotation, update the recovery kit and install/verify copy; re-sign the whole release chain with `tools/recut_release.py`, fresh-root sim, manifest, claims §4.4 hash row, `make check`. Savio approves any secret rotation; no watcher. |
| Default model, vision model and E2EE model seed (provider-facing) | `deepseek-ai/DeepSeek-V4.1-Flash-1214` at `deploy/image/config.yaml:24`, `installer/odile_install.py:15309,16159,21181,21185,22771` (embedded template/fallbacks), `deploy/image/firstboot-fixture.py:144`, `deploy/demo-host/{apply_demo_public.py,check_demo_public.py}:277/99`, `release/manifest.json:1412`; `VISION_MODEL = "Qwen/Qwen3-VL-30B-A3B-Instruct"` at `installer/odile_install.py:467`; `SEED_MODELS` 11 exact ids and `BASE_URL = "https://cloud-api.near.ai/v1"` at `plugins/model-providers/near-e2ee/__init__.py` / installer embedded copy; placeholders in `templates/config.yaml` | Architect + Security (provider/attestation) | **gated** · Architect + Security; Product Lead if a public surface names it; Savio for a new provider | Update every site above and the manifest `model` row; prove the id is in the live E2EE catalog and passes the plugin's predicate; run a live attested `provider_tee` turn and the plugin model tests; fresh-root sim; manifest rebuild; `tools/recut_release.py` and `--check`; claims §4.4 hash row; `make check`. Not auto-filed: the live catalog moves independently and the seed is the offline floor. |
| GitHub Actions (`.github/workflows/check.yml`) | `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683` (comment `v4.2.2`) at lines 158, 215, 265, 306, 438; all jobs use `permissions: {contents: read}`, `persist-credentials: false` | Builder (infra) | **Dependabot** · Verifier (CI green; never auto-merged; a new action is gated) | `.github/dependabot.yml` (ODL-1133) opens a weekly version-update PR; CI runs the five jobs (`make check`, `fresh-check`, `demo-check`, `publish-lint`, `history-secrets`); Verifier reviews the SHA and its release comment, confirms no `permissions` widening, and merges. No manifest, re-cut or claims hash row (the workflow is repository CI, not a tenant artifact). |
| CI gate image and shellcheck binary | `ubuntu:26.04@sha256:065aa8626841f16057b78b027b464cd59c4fac36c204c72dcbf48d66f5fa8a96` at `.github/workflows/check.yml:125,182,241,282,411`; shellcheck `v0.11.0` tarball sha256 `8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198` at `:151-154,208-211`; `runs-on: ubuntu-24.04` is a GitHub label, not a pin | Architect (gate environment) + Builder | **gated** · Architect + Verifier (Dependabot has no ecosystem for an inline `container:` digest or a curl-pinned tool) | Update the digest in all five jobs and the shellcheck version/URL/sha256 in both jobs; run the workflow or `make check` to prove the host assumptions still hold (the pinned Ubuntu 26.04.1 toolchain is why the gate is green; see the workflow header); no manifest/re-cut/claims hash row; `make check`. If a new image changes what the gate proves, Architect reviews. |
| Odile signed release chain (the delivery mechanism, not an upstream dependency) | `release/release.json`: release `2026.12.29-1`, `generated_at 2027-01-02T18:45:00Z`, `boot.kernel 6.12.115+deb13.1-amd64`, artifacts installer `a3706251…` (2,012,328 B), skills `3baac82a…`, webapp `5fb7337c…`, manifest sha `00bfb6d4…`; `release/manifest.json`: `installer_sha256 a3706251…`, `audit_sha256 6d3f7be0…`, `backup_sha256 209a7700…`, `skills_bundle_sha256 0ba4840a…`; `release/odile_install.py` = installer byte copy; four `.sig` files; `odile-verify.pin` `provision_release`/`provision_release_sha256`; `docs/CLAIMS.md` §4.4 bundle hash rows | Architect + Builder; Verifier merges | **gated** · Verifier (gate) + Product Lead confirms a §4.4 row (never a public sentence) | Any bump that moves a shipped byte: fresh-root sim where the tenant root changed, rebuild `release/manifest.json`, `tools/recut_release.py` (re-derives `release/`, installer copy, `odile-verify.pin` provision fields and re-signs), `tools/recut_release.py --check` rc 0, update the `docs/CLAIMS.md` §4.4 bundle hash and change-log row plus the three companion rows, `make check`, evidence. Per-merge cadence: do not hold for a weekly freeze. No unattended in-place change on a tenant (§3). |

**Not pinned today — residual gaps, recorded so they are not mistaken for
pins.** `deploy/image/Containerfile:17` is `FROM debian:13` with no digest and
unversioned apt installs; it builds the bench container only, not a tenant
image. `deploy/image/install-stack.sh:83,222-227` fetches and executes the
vendor `install.sh` without checking `HERMES_INSTALL_SHA256` (the signed
installer path does check it; `install-stack.sh` is the image-build path).
`release/manifest.json`'s `packages.os` at this head is a scratch-build probe
record (`source: probe`, `mode: scratch`), not the installer's
`OS_PACKAGE_PINS`; tenant manifests are built in tenant mode and must equal the
pin table. `release/manifest.json`'s `node_packages`/`python_packages` are
resolved-install records tied to the Hermes commit and lockfiles, not separately
authored pins; transitive packages inside the SDK's declared ranges are
recorded there, not pinned individually. The embedded Odile programs
(`ATTEST_SHA256`, `HEARTBEAT_SHA256`, `BACKUP_SHA256`) are Odile's own bytes
re-derived by the release cut, not external dependencies.

### Measured upstream beside the pins (2 January 2027 UTC, re-read 20:03Z at `main` `7a4a0c4ee1`)

A measurement, not a list; raw commands and outputs with timestamps are in the
evidence file.

| Layer | Pin at this head | Latest upstream measured | When / source |
|---|---|---|---|
| `nearai-inference-sdk` | `0.6.0` (PyPI upload 2026-12-25T14:23:36Z; ODL-1131 merged 2027-01-02 at `a656ebe6b8`, release re-cut `2027-01-02T18:45:00Z`) | **`0.6.0`** (same PyPI upload; GitHub release `v0.6.0` 2026-12-25T14:30:46Z, tag commit `c78fad86…`) — the pin is current, no card owed; the watch is silent | PyPI JSON + GitHub releases, 2027-01-02T20:03:17Z; OSV PyPI query returned `{}` (no advisory) at 20:03:19Z |
| Hermes Agent tenant pin | `odile/v1.0.6` @ `397119fc4467` (`v1.0.6`) | upstream latest stable **`v1.1.3`** (published 2027-01-01T19:26:41Z; tag object `bf04ff27…` → commit `2973acab…`); fork head **`odile/v1.1.3`** @ `fc1ef895…` (2027-01-01T21:29:52Z, "Merge tag 'v1.1.3' into odile/v1.1.2"), which contains `v1.1.3`; HQ's checkout is on it | GitHub releases/tags + `git ls-remote`, 2027-01-02T20:03:17Z; existing watch is silent because the fork branch already contains the tag |
| Hermes vendor install script | `HERMES_INSTALL_SHA256 = ac3ed76f…` (78,579 B, 2026-12-29) | **served bytes changed**: `80750f93ed5cf7a78ebebb58626dae41cc443f75d63feceb2f0051d10d15873e` (78,928 B) | `https://hermes-agent.nousresearch.com/install.sh` fetched 2027-01-02T20:03:19Z; the signed installer refuses the mismatch before execution (`verify_install_script`), so new Hermes installs refuse until the Hermes pin is re-cut. ODL-1131 merged on 2027-01-02 without re-pinning it: a gated Hermes re-pin card is owed. |
| Debian OS pins | suite `trixie`, snapshot `20261108T144109Z`, 30 exact package versions (`OS_PACKAGE_PINS` includes the 21 browser-library/font pins) | pinned snapshot archive answers HTTP 200; package metadata for `curl` is reachable from snapshot.debian.org; no snapshot bump is proposed — OS pins move only by gated rebuild-and-restore | snapshot.debian.org, 2027-01-02T20:03:19Z |
| CI action | `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683` (`v4.2.2`) | latest release **`v7.0.1`** (published 2026-07-20T15:10:05Z; target `main`) | GitHub API, 2027-01-02T20:03:17Z; Dependabot is the path |
| CI gate image | `ubuntu:26.04@sha256:065aa8626841f16057b78b027b464cd59c4fac36c204c72dcbf48d66f5fa8a96` | current `ubuntu:26.04` digest **`sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd`** | Docker Hub registry, 2027-01-02T20:03:25Z; the tag is mutable and the pin has drifted; gated |
| CI shellcheck | `v0.11.0`, tarball sha256 `8c3be12b…` | latest **`v0.12.0`** (published 2026-12-03T04:47:02Z) | GitHub API, 2027-01-02T20:03:19Z; gated |
| Odile release chain | release `2026.12.29-1`; `release/release.json` sha256 `885f31f9…` = `odile-verify.pin.provision_release_sha256`; installer `a3706251…` (2,012,328 B) / manifest `00bfb6d4…` / skills `3baac82a…` / webapp `5fb7337c…` match the release document; four signatures verify | — (self; `tools/recut_release.py --check` rc 0 at 2027-01-02T20:04:57Z) | tree hashes + `recut_release.py --check` |

---

## 3. The release chain is the only path; no tenant is moved unattended

This is the rule the watch must not blur:

1. **The watch only files cards.** It edits `docs/backlog.yaml` (through the same
   backup + `board_sync.py check` / `seed --apply` / `release --milestone <M>
   --apply` / `status --write --apply` / `check` sequence the Hermes watch uses)
   and nothing else. It never edits a pin, the installer, `release/`, the pin
   file, a tenant, a cron on a tenant; it never runs `hermes update`,
   `tools/recut_release.py`, `odile-update`, or a merge.
2. **Every shipped byte change re-cuts the chain.** A `main` that moves a
   shipped byte runs the fresh-root sim (when the root changed), rebuilds the
   manifest, runs `tools/recut_release.py` (which re-derives `release/`, the
   installer copy, `odile-verify.pin`'s `provision_release_sha256` and re-signs),
   passes `--check`, updates the `docs/CLAIMS.md` §4.4 hash/change-log row, and
   passes `make check`. The claims gate and `tests/test_verify.py` red on drift.
3. **No unattended in-place change on a tenant.** Nothing on HQ connects to a
   machine. `odile-update` is pulled by the machine, manual by default (the
   timer only with the user's explicit consent), verifies both signatures and
   applies only the app layer — installer, skills, Webapp bundle, and a Hermes
   commit only when the checkout already carries it and lockfiles/installed
   Python pins are unchanged. The boot chain, OS packages, Python venv and npm
   tree are never written by an update: a release built for another kernel, or
   one whose lockfiles/Python pins move, is refused with exit 5 as a reinstall
   (`docs/runbooks/update.md` §2, §10). This policy invents no in-place updater
   and no agent auto-merge; a dependency bump ships through the signed release
   for new installs and future installer runs, and an existing tenant moves only
   through that pull or rebuild-and-restore as the layer allows.
4. **Gated layers do not move on a watcher card.** Boot chain/UKI/kernel/
   firmware, OS pins, the tenant Hermes pin (and its install-script hash and
   lockfiles), the ARK/KDS trust root, signing keys and provider/crypto changes
   are approved by the seat named in §2. A card that a watcher files still goes
   through the normal builder → verifier → signed-release path; no card in this
   policy is auto-merged.

---

## 4. The automatic mechanism for the app-layer pins

One watch, one existing watch, one card per version, silent when current.

### 4.1 Sources and schedule

| Watch | Scope and source | Schedule | Dedupe key | Output |
|---|---|---|---|---|
| **New app-layer watch** — `tools/dependency_watch.py` (ODL-1133), `chief-of-staff` profile, script/no-agent mode, workdir the HQ repository checkout, delivery `local`, no model | `nearai-inference-sdk`: pin read from the tree (`NEAR_SDK_VERSION` in `installer/odile_install.py`, cross-checked against `plugins/model-providers/near-e2ee/plugin.yaml` and `SDK_VERSION` in the plugin; disagreement or malformed parse exits non-zero with a named error and files nothing); newest **stable** release from PyPI JSON `https://pypi.org/pypi/nearai-inference-sdk/json` (`info.version` / `releases` upload dates, pre-releases ignored); release notes and breaking-change section from GitHub releases `https://api.github.com/repos/nearai/inference-sdk/releases` (quoted when available; an unavailable notes endpoint is named in the card, PyPI remains the version source); security advisories from OSV `POST https://api.osv.dev/v1/query` (`{"package":{"name":"nearai-inference-sdk","ecosystem":"PyPI"}}`) | `40 */3 * * *` UTC (every 3 hours at :40, 20 minutes after the Hermes watch so the two never edit/seed the checkout at once) | `(nearai-inference-sdk, <version>)` — literal line `Dedupe-Key: nearai-inference-sdk@<version>` in the card body and the exact `nearai-inference-sdk` + `<version>` pair in a title/body; a match on any non-archived board card (any status except `archived`) or backlog row means no new card | No stdout, no write, exit 0 when pin == newest stable and no advisory names a newer fixed version. One line naming an existing card and exit 0 when deduped. One card plan / one card when newer. |
| **Existing Hermes upstream watch** — cron `80b44d239aca`, name `Odile upstream Hermes watch`, `chief-of-staff` profile, prompt cron, workdir the HQ repository checkout, delivery `local` | `Hermes Agent` upstream stable release: polls `hermes update --check` against `NousResearch/hermes-agent` releases (current stable `v1.1.3`, 2027-01-01; the fork branch `odile/v1.1.3` @ `fc1ef895…` contains it today); the policy does **not** duplicate or replace it | `20 */3 * * *` UTC (existing) | `(hermes-agent, <tag>)` — the tag string `v<X.Y.Z>` in any non-archived card title/body; one replay card in flight (`Odile fork onto upstream` / `HQ v…`) also suppresses a new card | `[SILENT]` when up to date, newer than the selected release, the fork branch contains the tag, or a card names the tag; otherwise exactly one `HQ v<TAG> — replay the Odile fork onto upstream <TAG>` ops replay card (template: newest `HQ v…` row in `docs/backlog.yaml`). Never runs `hermes update`, never merges, never moves the tenant pin. |

Sources for the gated layers are recorded for a human check but are **not**
watcher inputs: Debian snapshot/security tracker for the OS pins
(`snapshot.debian.org`, `security-tracker.debian.org`), the Servury release
directory/`SHA256SUMS` for the boot chain (`docs/architecture/PIN-POLICY.md`),
the GitHub API for the CI action pins (handled by Dependabot), and the vendor
install URL's current bytes for `HERMES_INSTALL_SHA256` (re-measured on every
Hermes pin card, not auto-filed).

### 4.2 Major/minor bumps, advisories and priority

- **Major or minor bump — still one card.** The watcher files exactly one card
  for the newest stable version, quoting the upstream release notes' breaking-
  change/deprecation section verbatim in the card context and naming the bump
  kind (`patch`/`minor`/`major`). It never splits a release across cards and
  never files a second card for the same version. The builder assesses the
  quoted notes; if they describe an API, contract, trust-boundary, crypto or
  provider change, the card is no longer an auto-filed bump and stops for the
  Architect/Security (and Savio if a new provider/trust boundary) instead of
  shipping — the one card stays the record and is blocked with the reason in a
  comment, not replaced by a second card.
- **Security advisory — priority, not a separate path.** An advisory that names
  a fixed version newer than the pin produces the same single card for that
  version, with a `Security:` title prefix, a `Priority: security` line, the
  advisory id/URL and affected/fixed versions quoted, and board priority `100`
  (higher than every active milestone card; set with `hermes kanban --board
  odile edit <id> --priority 100` after `board_sync.py seed --apply`). If a
  release and an advisory land together it is still one card, at that priority.
  An advisory with no fixed version has no version card to file: the watcher
  prints one line naming the advisory, the affected pin and "no fixed version"
  and exits 0 without writing, for Security/CoS triage — no second queue and no
  separate card bot.
- **Silent when current.** When the read pin equals the newest stable upstream
  version and no advisory names a newer fixed version, the script writes nothing
  (no stdout, no backlog edit, no board write, no evidence file) and exits 0.
  The Hermes watch's `[SILENT]` is the same rule. A malformed pin read, a
  malformed PyPI/OSV response or a failed network read is a named error and a
  non-zero exit with no card written; the next scheduled tick retries.
- **Priority edit is idempotent and bounded.** The only card the watcher creates
  carries `status: todo`; `board_sync.py release --milestone <current> --apply`
  releases it to the normal dispatcher; it never bypasses the builder → verifier
  → merge → signed-release path.

### 4.3 Card template for the app-layer watch (ODL-1133 implements unchanged)

- **Milestone:** `current_milestone.id` from `./tools/product_pulse.py --json`
  at run time (today `H1`; never hard-coded). **Lane:** `backend`. **Size:** `M`
  for a minor or major bump, `S` for a patch bump. **Status:** `todo`;
  `depends_on: []`; `parallel_safe: false`; next free `ODL-NNNN` id; insert
  before the `post_v0_1:` line in `docs/backlog.yaml` matching the newest
  `nearai-inference-sdk` card's indentation.
- **Title:** `nearai-inference-sdk <version> — bump near-e2ee's exact pin from
  <pin> to <version>, re-embed and re-cut the signed release` (prefix
  `Security: ` on an advisory).
- **Body:** the standard `board_sync` field skeleton — Goal (`near-e2ee` runs
  `nearai-inference-sdk==<version>` on the unchanged E2EE v4 path; release date
  and commit/tag; one card per version), Context (the upstream release notes
  with breaking changes quoted; advisory id if any; the `Dedupe-Key:
  nearai-inference-sdk@<version>` line; the pin sites from §2 row 1; the
  no-auto-merge and no-tenant-push rules), Definition of done (pin sites,
  plugin gate, installer/embedded copy, tests, fresh-root sim, manifest naming
  the new version, signed re-cut, claims hash row, live `provider_tee` turn when
  the crypto path changes), Evidence (`docs/ops/evidence/ODL-<N>/README.md`:
  release-notes quote, pin greps, sim run, manifest row, `recut_release.py
  --check` rc 0, live turn receipt), Touches:
  `plugins/model-providers/near-e2ee/__init__.py`,
  `plugins/model-providers/near-e2ee/plugin.yaml`,
  `plugins/model-providers/near-e2ee/README.md`,
  `installer/odile_install.py`, `installer/odile_install.py.sig`, `release/`,
  `odile-verify.pin`, `deploy/image/install-stack.sh`,
  `tests/test_near_e2ee_plugin.py`, `tests/test_installer_copy.py`,
  `tests/test_clock_sync.py`, `docs/CLAIMS.md`,
  `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/runbooks/install.md`,
  `docs/runbooks/verify.md`, `docs/security/CLAIMS-VERDICT-strict.md`,
  `docs/architecture/ADR-e2ee-inference.md`,
  `docs/ops/evidence/ODL-<N>/README.md` (the ODL-1131 template).
- **One card per version:** a second run with the same version finds the first
  card by the dedupe key and produces nothing; a first run when a card already
  names the version produces nothing. Today the pin is `0.6.0` and the newest
  stable release is `0.6.0` (ODL-1131 merged 2 January 2027 at `a656ebe6b8`,
  release re-cut `2027-01-02T18:45:00Z`), so the watch is silent because the
  pin is current; the first newer stable release opens exactly one card.
- **Board sequence, same as the Hermes watch:** back up `docs/backlog.yaml`, edit
  the row, `./tools/board_sync.py check`, `seed --apply`, `release --milestone
  <M>` (dry run must name only the new card), `release --milestone <M> --apply`,
  `status --write --apply`, `check`; on a pre-existing problem restore the YAML
  bytes and stop without half-creating a card.

---

## 5. The GitHub side

- **`.github/dependabot.yml` is added for `github-actions` only (ODL-1133).**
  `version: 2`; one update entry: `package-ecosystem: "github-actions"`,
  `directory: "/"`, `target-branch: "main"`, `schedule: {interval: "weekly",
  day: "monday", time: "04:00", timezone: "UTC"}`,
  `open-pull-requests-limit: 5`, `commit-message: {prefix: "ci"}`. No
  auto-merge, no `groups` needed for one action. There is **no** Python
  ecosystem entry: the tree has no `requirements.txt`, `pyproject.toml`,
  `setup.py`, `setup.cfg` or `Pipfile`; the Python pin lives in `plugin.yaml`,
  the plugin's `SDK_VERSION` and the installer, which Dependabot cannot update.
  No `docker` ecosystem entry: the only `Containerfile` is the bench container
  with a floating `FROM debian:13`, not a shipped tenant pin; the inline
  `container:` digest in `check.yml` is not a Dependabot Docker ecosystem
  target. Security updates are already enabled on the repository and remain the
  fast path; the weekly schedule governs version updates only.
- **What the watcher does with an open Dependabot PR:** nothing. A Dependabot PR
  is the tracking artifact for a CI action bump; the watch does not file a card
  for the action, does not duplicate or close the PR, and never auto-merges.
  The PR is reviewed by the Verifier and gated by CI's five jobs; if the PR
  changes permissions or adds a new action rather than bumping an existing
  pinned SHA, it is a gated change (§2 CI actions).
- **What the watcher does with an existing card:** any non-archived card (any
  status except `archived`) or backlog row whose title/body carries the dedupe
  key or names the exact dependency and version suppresses a new card; the
  watcher prints one line naming the card and exits 0. A card that is `done`
  without the pin having moved is a failed handoff for the board/pulse, not a
  reason to file a duplicate. One replay card in flight suppresses the next
  Hermes tag until it lands (`one upgrade at a time`).

---

## 6. What is explicitly NOT automatic

- **Tenant boot chain / UKI / kernel / firmware / Servury release.** Gated by
  `PIN-POLICY.md` §6; Architect + Security; rebuild-and-restore; never a watcher
  card and never an in-place change. A `measurement_parameters` change is an
  Architect review; a change to the confidentiality claim is Savio's.
- **Debian OS packages and `OS_SNAPSHOT`.** Gated by Architect; rebuild-and-
  restore; never auto-filed; no automatic snapshot bump.
- **The tenant Hermes pin** (`HERMES_BRANCH`/`HERMES_COMMIT`/`HERMES_VERSION_PREFIX`/
  `HERMES_INSTALL_SHA256`, lockfile hashes, Python/npm records). The existing
  Hermes watch only files a replay card for an upstream stable release the fork
  lacks; moving the tenant pin is gated by Architect + Verifier and happens only
  on a signed release re-cut. A lockfile/Python-pin-moving bump is a reinstall,
  not an in-place update.
- **Crypto and provider changes.** A new provider or network path, an SDK
  major/crypto/attestation contract change, the AMD ARK/KDS trust root, the
  Odile signing key or image signing cert rotation, the default model/provider
  or E2EE model seed: Security + Architect; Savio for a new provider, a new
  trust boundary, a standing credential, the access model or a secret rotation.
- **Any change whose public sentence would move.** Product Lead for
  `docs/CLAIMS.md` text (and Savio when the sentence is outside the deck);
  Security verdict where a privacy/security/reliability sentence is affected.
  No approved sentence changes in this card; updating the §4.4 bundle hash row
  to the hash the tree builds is not a new sentence and follows the existing
  Product Lead confirmation under `docs/AGENT-ORG.md` §3 (D-002).
- **Agent auto-merge.** No class in this policy permits it. The Verifier and the
  merge gate remain the only merge path; a watcher-filed card is ordinary work
  on the board.
- **The vendor `install.sh` byte pin (`HERMES_INSTALL_SHA256`).** Part of the
  gated Hermes layer: re-measured on every Hermes pin card, not auto-filed. The
  live measurement today (served `80750f93…`, 78,928 B against the pinned
  `ac3ed76f…`, 78,579 B) is recorded in §2 and the evidence; it does not change
  this policy and the signed installer already fails closed on it.

---

## 7. Options rejected

- **An in-place updater that pushes dependency bumps to tenants.** Rejected:
  breaks I3 and the "user is the only keyholder" promise, changes the access
  model and would need Savio; the existing pull-based signed-release path and
  rebuild-and-restore already cover the layers. One-way, not reversible in a
  commit.
- **Watcher edits pins, runs `recut_release.py` or merges its own cards.**
  Rejected: a bug in a bot could sign a release or merge without a second
  reader; the Verifier seat and the signed release chain are the check. It
  also makes an unattended change to a tenant-facing artifact. Rejected.
- **A `requirements.txt` just so Dependabot can see the SDK pin.** Rejected:
  the pin is enforced in `plugin.yaml`, the plugin gate, the installer's
  embedded copy and `install-stack.sh`; a separate manifest would be a second
  source of truth that drifts and still would not run the fresh-root sim,
  manifest rebuild or re-cut. The script reads the real pin sites.
- **A second Hermes watcher or a card per advisory/per Dependabot PR.** Rejected:
  duplicates the existing cron `80b44d239aca`, doubles cards for one version and
  ignores the one-upgrade-at-a-time rule. One card per version, reusing the
  Hermes watch.
- **A Dependabot Python ecosystem or a Docker ecosystem for the bench
  Containerfile.** Rejected: no Python manifest exists, and the bench
  Containerfile is not a shipped pin; adding manifests to satisfy a bot would
  create pins that nothing enforces.

**Reversibility.** The policy and the watch are a two-way door: the schedule,
dedupe key and card template can change in one ADR revision and one cron edit,
and the watch holds no state beyond the board/backlog. The invariant itself
(I1–I4: the signed release chain and no unattended in-place tenant change) is
one-way; any proposal to relax it is a different decision for Savio, not a
revision of this ADR.

---

## 8. Consequences and residuals

- **The measurement found real drift, which is the point.** The live vendor
  `install.sh` has moved to `80750f93…` (78,928 B) while the signed installer
  pins `ac3ed76f…` (78,579 B) — new Hermes installs refuse until the gated
  Hermes pin re-cuts it; ODL-1131 merged on 2 January 2027 without re-pinning
  it, so a gated Hermes re-pin card is owed. `actions/checkout` is pinned at
  `v4.2.2` while `v7.0.1` is current; the `ubuntu:26.04` digest has drifted;
  shellcheck is at `v0.11.0` while `v0.12.0` is current. The first is gated;
  the rest are the Dependabot/gated rows above. None of them is fixed by this
  card (policy only).
- **The first watched layer is current today.** PyPI latest is `0.6.0`
  (2026-12-25T14:23:36Z) and the pin is `0.6.0` (ODL-1131 merged 2 January 2027
  at `a656ebe6b8`, release re-cut `2027-01-02T18:45:00Z`): the watch is silent
  because the pin is current, not because a card was already filed. The next
  newer stable release opens exactly one card and takes the normal
  builder → verifier → signed-release path.
- **Transitive packages are recorded, not separately watched.** A rebuild within
  the SDK's declared ranges can resolve a newer transitive package; the fresh
  manifest records it and the next cut ships it. Filing cards per transitive
  package would be noise and would not match the authored pin contract.
- **Residual gaps are visible, not hidden:** the unpinned bench `Containerfile`,
  the image-build `install-stack.sh` path that does not hash-check the vendor
  `install.sh`, and the scratch-mode manifest probe rows. They are recorded in
  §2; closing them is separate work, not a silent policy assumption.
- **No approved sentence changes.** This ADR adds no sentence to `docs/CLAIMS.md`
  and changes no public page, price, access-model or provider claim. The claims
  hash row moves only with a real re-cut as described in §3.

---

## 9. Verification this card ran

- `docs/ops/evidence/ODL-1132/README.md` carries the tree greps for every row,
  the PyPI/GitHub/Debian/snapshot/registry reads with their UTC timestamps, the
  inventory table pasted from §2, `tools/recut_release.py --check` rc 0, and the
  ADR's sha256.
- `make check` is run on the card branch before handoff; the evidence file records
  the tail and exit status.
- This card changes docs only (`docs/architecture/ADR-014-dependency-upgrades.md`
  and the git-excluded evidence file); no pin, release artifact, tenant or claim
  moves.
