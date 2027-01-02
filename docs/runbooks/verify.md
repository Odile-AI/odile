# Verify — odile-verify and what the report proves

**Status:** we can prove the boot report; we cannot prove liveness or the app layer.
**Owner:** security seat · **Review:** before the 14 November submission and at A9 (V0.0.1).

`odile-verify` is the command a stranger runs after cloning the repository. It
fetches the machine's `/attestation`, reads the report out of the signed bytes,
verifies the AMD certificate chain, and compares the launch measurement to the
pin.

It uses Python 3 and the `openssl` binary; there is no pip install and no state
written. It fetches the machine's `/attestation` and AMD's Key Distribution
Service for the report's own VCEK, using the raw 64-byte chip id and the
reported TCB; the certificate must chain to the ARK pinned in this repository.
The VCEK is per chip and per TCB, so the repository vendors AMD's ASK and ARK,
not a machine's certificate. `--no-kds` refuses the second fetch.

The pin is a release pin: `releases[<id>]` carries the artifact hashes and the
measurement parameters, while the v1 top-level record is the demo machine's
number. A tenant selects its own release entry from the served document and
passes its own number with `--expect`; the demo keeps its v1 record, so the
command below still passes with no argument.

```sh
git clone <repo> odile && cd odile
./odile-verify https://odile.fyi
```

## What it checks

| Row | The check | A FAIL means |
|---|---|---|
| `vcek` | The report's own VCEK was fetched from AMD's KDS for the report's raw chip id and reported TCB (a `--amd-dir` that binds the report, such as the synthetic fixtures, skips the fetch) | The key server was unreachable, answered a non-certificate, or does not know the chip/TCB; the run fails closed rather than verifying with another chip's certificate |
| `chain` | `openssl verify` walks VCEK → ASK → ARK with the fetched VCEK and the pinned ASK/ARK (or a whole `--amd-dir` chain), then compares the ARK SHA-256 to the fingerprint pinned in `tools/snp_report.py` | The signature is not rooted in AMD's Milan root, or the pinned root was replaced |
| `cpu binding` | The VCEK's AMD HWID extension equals the report's `chip_id`, and its TCB extensions equal `reported_tcb` | The certificate is for another chip or another TCB; refresh the fixtures, or the KDS returned the wrong key |
| `signature` | `openssl dgst -sha384` verifies the ECDSA P-384 signature over bytes `[0, 0x2A0)` with the VCEK | The report changed after the CPU signed it |
| `policy` | The guest policy is exactly `0x30000` | `DEBUG` (bit 19) lets the hypervisor read memory; `MIGRATE_MA` (bit 18) permits a transport-key migration. Either one voids the confidentiality claim |
| `tcb` | The **committed** SNP SPL is at least `0x1B` (AMD-SB-3020, Milan) | The firmware is rolled back below a known advisory floor. The committed value is checked, not the hypervisor-settable `reported_tcb` |
| `report` | Version is 2, 3 or 5; size is 1184; VMPL is 0; the signature algorithm is ECDSA P-384 / SHA-384 | Wrong structure, a report from a lower-privilege layer, or an unexpected algorithm |
| `served` | The JSON `measurement`, `report_size` and `report_version` agree with the signed bytes | The summary is lying about the report; trust the signed bytes, not the JSON |
| `release` | The release id (`--release`, the served document's `release`, or neither) selects a `releases[<id>]` entry, and a reported vCPU count is one of its `vcpu_counts` | The release is not in the pin, the entry is malformed, `--release` and the served document disagree, or the machine's plan was never measured for that entry |
| `expected` | The signed measurement equals `--expect` | A different boot image, a different release, or a different command line |
| `pin` | The signed measurement equals the v1 top-level record (the demo, and the fallback when no release is selected) | A different boot image, a different release, or a stale pin |

The verifier extracts the measurement from the report, not from the JSON
summary. A host that edits the summary is caught by `served`; a host that edits
the report is caught by `signature`.

## The tenant document

A tenant serves the boot report, not a report fetched on page view. Servury's
`bb-seed` writes `/run/blackbox/attest.json` (0644) before switch-root; a
oneshot at boot transforms it into `/var/lib/odile/attestation.json` in the
shape this verifier reads: `available`, `guest`, `measurement` from 0x90:0xC0
of the signed bytes, `report_version`, `report_size`, `fetched_at`,
`report_b64`, `note`, `release` and the measured `cmdline`. `fetched_at` is
the boot report's write time, so a reboot refreshes it and the measurement
stays the same unless the image or the command line changed. There is no timer
and no listener on a tenant: Caddy serves the file.

On a first-visit machine the per-slug Caddy block names these paths, then
falls through to the Webapp:

```
handle /attestation {
    header Cache-Control "no-store"
    header Content-Type "application/json"
    rewrite * /attestation.json
    root * /var/lib/odile
    file_server
}

handle /verify {
    header Cache-Control "no-store"
    reverse_proxy 127.0.0.1:<verify port>
}

handle /first-visit* {
    header Cache-Control "no-store"
    reverse_proxy 127.0.0.1:<first-visit port>
}

handle {
    reverse_proxy 127.0.0.1:<webapp port> {
        header_up Host {host}
        flush_interval -1
    }
}
```

`/attestation` is the only route that serves a file from `/var/lib/odile`: it
rewrites every request to `/attestation.json`, so the request path never
reaches `file_server`. `/verify` and `/first-visit*` are not file routes — they
proxy to two loopback programs: `/verify` is the machine's own page
(`odile-verify.service`, `verify/verify.py`, port 8098 and the reviewed
`templates/verify.html`), and `/first-visit*` covers the form, the retired
recovery route (410) and the reset form (`odile-first-visit.service`, port
8091). The verify
handler is spliced in only when the program and its template are installed; the
first-visit handler only when `/etc/odile/first-visit.json` exists. A classic
install has `/attestation` and the catch-all alone, never a proxy to a dead
port. Every other path falls through to the Webapp, so no other file under
`/var/lib/odile` is reachable over HTTP. A missing boot report, or a status
other than `ok`, serves `available: false` with an `error`; the verifier fails
closed on it.

This is the boot report, not a liveness proof. It does not measure the app
layer.

## The machine's own /verify page

`/verify` is served by `verify/verify.py` under `odile-verify.service`. The
unit runs as root because the handoff audit reads `/etc/shadow` and sshd's
journal; it binds 127.0.0.1:8098 and Caddy is the only public listener. It
writes nothing, holds no state and runs no timer, and every response is
`Cache-Control: no-store` with a `default-src 'none'` CSP: no JavaScript, no
font or image fetch, no third-party request. The page is the reviewed
`templates/verify.html`, embedded in the signed installer with the program, and
installed at `/usr/local/lib/odile/verify.{py,html}`.

On a fresh tenant the unit passes `--provisioned-file
/etc/odile/provisioned.json` (the installer's `VERIFY_UNIT_TEMPLATE` and
`deploy/image/odile-verify.service`), so `/` and `/verify` answer 503 with
`Retry-After: 15` until the installer writes that marker last, after
`ensure_repo_key` and `ensure_backup_repo` (ODL-1123). The flag is opt-in: a
host whose `odile-verify.service` unit omits it — the demo host's installed
unit — and a fixture `--root` serve the page with no gate.

The page reads, per request: `/var/lib/odile/attestation.json`, the installer's
`/etc/odile/boot-record.json`, `/proc/cmdline`, the SSH host key, `/etc/passwd`
and `/etc/shadow`, `/run/bb/sealed-unlock.state`, the tenant's `.hermes/.env`
(the scrypt hash's presence, never its value), the signed manifest pair, the
support-grant state and `cryptsetup luksDump` of the root container (the
container is the device `cryptsetup status root_crypt` names; the plaintext
mapper is refused, `docs/runbooks/support.md` §"The handover"). Every row
is tagged `checked from your laptop` or `read from the machine`; the audit and
the support program are the machine's own reviewed programs, so the page wraps
their verdicts instead of re-implementing them. CLAIMS §4.4's five things are
on it: the measurement, the seal policy (`policy 0x30000; seal_id …;
measurement …` from the report bytes and the measured command line), zero usable
user keys (the `boot key` and `authorized keys` rows), the sign-in hash (the
`sign-in hash` row) and no operator key.

On the machine:

```sh
systemctl status odile-verify.service      # active (running), User=root
journalctl -u odile-verify.service -n 20
curl -s -D - http://127.0.0.1:8098/verify -o /tmp/verify.html   # 200, no-store
python3 /usr/local/lib/odile/verify.py --root / --json | head    # the same rows
```

`--now <ISO>` pins the provenance line for a bench; production runs without it.
On a bench or a mounted machine root, pass `--root` and `--luks-dump` (the
program cannot read a mounted root's `/dev/mapper` name):

```sh
/usr/bin/python3 verify/verify.py --root /var/tmp/<bench>/root \
    --luks-dump /var/tmp/<bench>/dump.txt --now 2026-11-13T12:00:00Z
```

## The access report

The strict bar's report is still written at boot — the support bundle quotes it
— but it is no longer the tenant's `/verify` page. It shows five lines read
from the machine — usable user keys, the boot key, the seal, the sign-in hash,
the operator key — under the provenance line
`read from your machine, <UTC time>`.

The report is a file:

    /var/lib/odile/access-report.txt   0644 root:root

written by a boot oneshot. The unit is `odile-access-report.service`; it runs
as root, before the agent unit, and again when a sign-in is set:

```sh
systemctl status odile-access-report.service     # Result=success after a run
journalctl -u odile-access-report.service -n 20  # the wrapper's two lines and the report
cat /var/lib/odile/access-report.txt             # the support bundle's report
```

The unit runs a wrapper, `/usr/local/lib/odile/access_report.sh`. On the image
the tenant account is `tenant`, so the wrapper's `ODILE_ACCESS_USER=tenant`
(the image's unit sets it, and the drop-in
`/etc/systemd/system/odile-access-report.service.d/10-tenant-user.conf` keeps it
after the release installer rewrites the unit) makes it read the tenant's own
home. The wrapper prints the command it execs:

```
verify_and_unlock.sh --mode access --root / --user tenant --expect <number> \
    --out /var/lib/odile/access-report.txt
```

A tenant installed by `odile-install` on its own machine has no drop-in, and
the wrapper's default `--user odile` is that machine's user.

The pin is a **file's** measurement, in this order: `/etc/odile/tenant-image.pin`
(`uki_signed.measurement` — the signed UKI this image boots), then
`/etc/odile/boot-record.json` (the number the user passed to
`odile_install.py --expect`), then `/var/lib/odile/attestation.json` (the boot
report this machine produced), then `/etc/odile/odile-verify.pin`. The pin is
not the boot's own number: the UKI carries an empty command line and the
machine passes its own at launch (`--append`), so the launch measurement covers
the per-machine tokens and the vCPU count; a pin built by `uki.sh --vcpus 2`
can never equal a 1 vCPU tenant's launch. The wrapper therefore reads this
boot's own report as well (`/var/lib/odile/attestation.json`, written by
`odile-attest-boot`, which this unit is `After=` and `Wants=`), and chooses
`--expect` by a two-number rule:

- **the boot's number equals the pin's** — `--expect` is the pin, and the
  journal says `access-report: <file> pins <number>`;
- **the two disagree** (the ordinary case when the machine is launched at
  another vCPU count) — `--expect` is this boot's own number, and one line
  names both: `access-report: <file> pins <pin>, this boot is <boot>;
  reporting with the boot's own measurement`;
- **no boot report** (an image whose attest unit never ran) — the pin is the
  only number there is.

No 96-hex measurement in any of them exits 2 and writes nothing, so `/verify`
says the report has not been written rather than showing lines checked against
nothing.

A FAIL is still a report: the five lines and their FAIL are written, and the
file is replaced in one rename so a reader never sees half of it. `--out` keeps
stdout the report itself — the provenance line exists only in the file — so
`tail -n +2 FILE` equals a hand run's output byte for byte.

The first visit sets the sign-in hash, and the report written at boot still
describes the placeholder `.env`. The POST therefore restarts the unit after it
writes the hash:

```
systemctl restart --no-block odile-access-report.service
```

`restart`, not `start`: the unit is `RemainAfterExit=yes` and already active
after boot, so a `start` would be a no-op and the page would keep the
placeholder line. After the restart the file's timestamp moves and the sign-in
line names the hash that is now on disk.

Reading it back by hand, on the machine:

```sh
head -n 1 /var/lib/odile/access-report.txt   # read from your machine, 2026-11-…
tail -n +2 /var/lib/odile/access-report.txt   # the five lines and the summary
```

### The fail-closed cases

Both are tampering a root shell could do, and both must reach the page. On a
running machine, change one thing, restart the unit, reload `/verify`:

```sh
# 1. A usable user key: one authorized_keys line that is not the measured throwaway.
#    The classic installer creates only /root/.ssh, so make the tenant's own
#    directory first: the report reads every account's authorized_keys, and a
#    key in the tenant's file opens the machine as well as one in root's.
install -d -o odile -g odile -m 0700 /home/odile/.ssh
echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINotTheBootKeyOdileBench000000000000000000 odile' \
    >> /home/odile/.ssh/authorized_keys
systemctl restart odile-access-report.service
# the page: authorized keys  FAIL  1 line(s) that are not the measured boot key

# 2. No sign-in hash: remove the scrypt line the first visit wrote.
sed -i '/^HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=/d' /home/odile/.hermes/.env
systemctl restart odile-access-report.service
# the page: sign-in hash  FAIL  no scrypt hash in /home/odile/.hermes/.env
```

The unit's result is `Result=exit-code`: the reporter fails closed with status
1, so `systemctl status odile-access-report.service` says `failed` while
`/var/lib/odile/access-report.txt` holds the failing report. That is the report
talking, not a broken unit — a clean machine's run ends `Result=success`. The
bench proves the same two states on a booted image, not only in a unit test
(see the run log below).

A file that is present but is not what `--mode access --out` writes (wrong
line count, wrong tags, an unparseable timestamp, over 64 KiB) is never
silently replaced by the bench block: the page says the file is not in the
shape the reporter writes. Every value is escaped; the file is root-written,
but the page is public.

### The run log

Measured on the bench image built from this tree (QEMU TCG, the signed UKI,
the real seed service), 11 November 2026. The image's pin is `37ff12d6…` and
its seal_id is `odl454-bench-v1`. The cases ran on one installed disk,
chronologically: the installed boot at 12:53, the extra key at 13:06, the
deleted hash at 13:13, the first-visit boot at 13:35, the visit at 13:40. Each
boot read the disk the previous case left, so a FAIL in one transcript can be an
earlier case's state rather than the machine's own:

- The boot oneshot resolved the pin and printed the command it ran:
  `access-report: /etc/odile/tenant-image.pin pins 37ff…`, then
  `access-report: verify_and_unlock.sh --mode access --root / --user tenant
  --expect 37ff… --out /var/lib/odile/access-report.txt`. The file was 0644
  root:root. Its first line was `read from your machine, 2026-11-11T13:35:33Z`
  and its sign-in line was FAIL `no scrypt hash in /home/tenant/.hermes/.env` —
  the 13:13 case below had deleted that hash and this boot reused the same disk,
  so this is not an unvisited machine. The installed boot at 12:53 wrote
  `read from your machine, 2026-11-11T12:53:43Z` with `sign-in hash PASS scrypt
  hash present in /home/tenant/.hermes/.env`: an unvisited machine PASSes that
  line on the placeholder hash.
- The first visit's POST answered 200 (`Your sign-in is set`); the service
  logged `first-visit: sign-in set for 'tenant'` and `first-visit: the access
  report refresh requested`, and systemd started this unit again. The re-run
  wrote `read from your machine, 2026-11-11T13:40:20Z` with the sign-in line
  PASS. On a disk nobody has tampered with that refresh is the timestamp move
  alone — 13:35:33 to 13:40:20, the sign-in line already PASS on the
  placeholder — not a FAIL→PASS; on this disk it also replaced the hash the
  13:13 case had deleted. That restart is what makes the page describe the
  hash now on disk.
- One extra line in `/home/tenant/.ssh/authorized_keys` — one key that is not
  the measured throwaway — made the next run write
  `usable keys FAIL 1 authorized key(s) other than the measured throwaway in
  /home/tenant/.ssh/authorized_keys: SHA256:Sz5O5…`. The unit was `failed`
  (`Result=exit-code`) and the page still rendered the FAIL.
- Deleting the `HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH` line made the next
  run write `sign-in hash FAIL no scrypt hash in /home/tenant/.hermes/.env`.
  That deletion is the state the 13:35 first-visit boot above inherited.

The scan reads every account's `authorized_keys` and every private half under
`/root`, `/home/*`, `/etc/odile` and `/var/lib/odile`, so its cost grows with
the tenant's home. On the bench (TCG, after the Hermes tree is installed) a
cold run took 2m58s–3m28s and the re-run after the first visit, with the page
cache warm, took 47 s. The unit is `Type=oneshot` with no start timeout and
runs `Before=` the agent unit, so `/verify` reads either the old file or the
new one, never half of one. A real machine is not emulated; ODL-332 records
the boot transcript and the page there.

## Which release is checked

`odile-verify` picks one `releases[<id>]` entry in `odile-verify.pin`, in this
order:

- `--release <id>` names it explicitly;
- otherwise the served document's `release` field names it;
- otherwise the v1 top-level record is used — that is the demo's number, and
  `./odile-verify https://odile.fyi` keeps working with no argument.

A release id that is not a key of `releases` is a FAIL, never a fallback to the
newest entry: the pin entry is what says which bytes and parameters the number
belongs to, and "latest" is not a release the user checked. `--release` that
disagrees with the served document is also a FAIL — the machine says which
release it booted.

The demo is the source named by the pin's top-level `source`
(`https://odile.fyi/attestation`). Any other source is a tenant machine, and
its expected number is `--expect`, the value the user recomputed with
`sev-snp-measure` or `blackbox-verify`. A tenant run without `--expect` is a
usage error (exit 2), not a PASS on the AMD chain alone: the chain proves a
genuine CPU signed a report, not that it is the report the user expected.

## A tenant run, from a laptop

The demo's report names the HQ chip and a tenant's names another, so every live
run fetches that report's own VCEK from AMD's KDS and checks it against the ARK
pinned in `tools/snp_report.py`; the run prints a `vcek` row for the fetch. The
tenant release (`2026.11.2`, from the served document) selects its entry in
`odile-verify.pin`, and `--expect` is the Measurement line in the recovery kit
attached to the ready email (`templates/recovery-kit.md`). The commands are:

```sh
curl -fsSLO https://odile.fyi/odile-verify.tar.gz
echo '886eb975d19d1506c1b64c24b2bea040d64c606b40ae44028ce3adfce29d4f47  odile-verify.tar.gz' | sha256sum -c -
tar xzf odile-verify.tar.gz
cd odile-verify && ./odile-verify --expect <measurement from your recovery kit> https://<slug>.odile.fyi
```

On macOS, `shasum -a 256 -c -` reads the same hash line.

`sha256sum -c` prints `odile-verify.tar.gz: OK`; the tarball hash moves only
with the reviewed files inside it (the verifier, `tools/snp_report.py`, the pin
and AMD's ASK and ARK), never with the second the service built it. The number is
the one the machine's page prints and the Measurement line in the recovery kit
carries; it is per machine,
because the measured command line carries the machine's own key, hostname and
address.

The verifier fetches two URLs on the default live run: the machine's `/attestation`, and
the KDS object for the report's raw 64-byte chip id (128 hex characters) and
reported TCB. It does not fetch the pin, a log or the chain itself. If the KDS is
down the run is a FAIL with the reason on the `vcek` row — never a fallback to
another chip's certificate.

The chip id is the KDS's `hwid` path segment, not a digest of it: a
`sha256(chip_id)` URL is 64 hex characters and answers `400 Bad Request`.
`tests/test_verify.py` serves a saved tenant VCEK from a loopback KDS and
asserts the request path is the raw chip id and the reported TCB tuple.

### The tenant release pin

`releases["2026.11.2"]` is the release the tenant booted from 13 November 2026
until the 2-vCPU Blackbox Core lapsed on 22 December 2026; the HQ host that
served the demo booted it too. The live demo boots `2026.12.24-2` on the
1-vCPU Nano (§The 1-vCPU Nano plan).
It was copied from the release directory, not from prose:

```sh
REL=2026.11.2
curl -fsS "https://servury.com/downloads/blackbox/$REL/RELEASE.json" -o RELEASE.json
sha256sum RELEASE.json        # 0e5ca12f…e98f0 = the pin's release_json_sha256
sha256sum -c SHA256SUMS       # OVMF.amdsev.fd, vmlinuz, initrd.img, RELEASE.json: OK
```

The entry carries `vcpu_counts` `[2, 4, 6]` — the plan sizes it was measured at.
The 6-vCPU HQ host that served the demo booted the loose artifacts above and
measured `e99728ef…3fbc`; the 4-vCPU tenant boots a signed UKI built from this
release (`odile-tenant.efi` `5cb31808…` + the same `OVMF.amdsev.fd`) and
measures `9f01725a…f137`; the 2-vCPU Blackbox Core that served the demo until
it lapsed on 22 December 2026 booted a UKI built from the same pair
(`47be81ca…`) and measured `83bd3fce…`.
The entry's artifact hashes describe the loose release, so a tenant's number is
checked with `--expect`, not against those hashes; §2026.11.2 carries each
plan's measurement. The 2026.11.1 entry stays — rotation is additive, and a
tenant still on it must keep verifying. `provision_release` is the release a
build bakes — `release/release.json`'s `release`, which `tools/recut_release.py`
writes here at every cut, and which `deploy/image/sealed-image.sh` derives the
measured line's `bb.release=` from (ODL-398 reads it when it orders; the pool's
recycle refuses a build whose root bakes another release). This verifier never
reads it.

An entry is keyed by the release id the machine reports (`bb.release=`), which
after the Odile release namespace diverged from Servury's is the Odile id; the
tree's current release `2026.12.29-1` carries one (§The 2026.12.29-1 release
pin (30 December 2026)). A UKI built at a new release therefore needs its
`releases` entry before a tenant's `./odile-verify --expect` run passes, and
the recycle prints one warning line at build time when the pin lacks it
(`odilectl/recycle.py::unpinned_boot_release`, `docs/runbooks/recycle.md`
§2.4); `--expect` remains required for a tenant run.

## What it does not prove

The PASS line says exactly what happened: the CPU signed this report and the
launch measurement matches the pin. Everything else is outside it.

1. **The boot report, not a liveness proof.** On a tenant the report is the
   one `bb-seed` wrote at boot, and a oneshot copies it to the served path
   (ODL-397); on HQ a five-minute timer refreshes a fetched report. It is a
   genuine report from this machine; replaying it later still passes. It does
   not prove the machine is up at the moment you read the page, and it is not a
   challenge to a live process. The command prints this sentence on every run
   except `--print-pin`, where stdout carries only the pin document.
2. **The app layer is not hardware-measured.** Measured boot covers firmware,
   kernel, initramfs and command line. Hermes, the installer and the skills are
   pinned by a signed manifest and a published hash, but the CPU does not
   measure them (CLAIMS.md gap 1).
3. **The console passes through the host.** The report does not cover the
   serial or VNC console. Never type the passphrase or a secret there
   (CLAIMS.md gap 2).
4. **Odile keeps three powers.** Stop/delete, DNS, and a different boot image
   from the panel. A different image is detectable here because the measurement
   changes, but only if you check (CLAIMS.md gap 3).
5. **The pin is provenance, not innocence.** `odile-verify.pin` and this
   verifier live in the same repository: they prove which image the machine
   ran, not that the image is honest. Closing that gap needs a record outside
   the repository — a signed release, or a network anchor. The product trusts
   GitHub alone until after V1.0 (`docs/architecture/ADR-anchor.md`).
6. **The TCB check is a floor, not an audit.** It checks the committed SNP SPL
   against AMD-SB-3020. It does not enumerate every CVE, and it does not floor
   the microcode level.
7. **The release label and the command line are machine-reported.** A root
   shell can edit the served `release` and `cmdline` fields. The CPU signature
   covers the measurement, and `--expect` is what catches a swapped image; the
   label selects a pin entry, it does not prove the label. The per-machine
   record is a description of a verified boot, not a second signature.

## Trust anchors

| Anchor | Value | How to check it out of band |
|---|---|---|
| AMD Milan ARK | SHA-256 `69:d0:63:b4:53:44:d2:6a:2e:94:e1:f4:21:0d:e4:9e:f5:55:30:82:87:d4:c1:74:44:5c:95:63:9a:54:0b:cd` | Compare with AMD's published ARK for Milan; the constant is in `tools/snp_report.py` |
| AMD ASK and ARK | `tests/fixtures/amd/ask.pem`, `ark.pem` | `openssl verify -CAfile ark.pem -untrusted ask.pem <the KDS VCEK>`; the VCEK is per chip and is fetched, not vendored |
| AMD KDS (every live run) | `https://kdsintf.amd.com/vcek/v1/Milan/<raw chip id>?blSPL=…&teeSPL=…&snpSPL=…&ucodeSPL=…` | The returned VCEK must chain to the pinned ARK and name the report's chip and TCB; a proxy on the TLS path can substitute only a certificate that still passes both |
| Synthetic fixture chain | `tests/fixtures/verify/synthetic-amd/` | Test-only: the fixture's `trust` block names the ARK SHA-256, and only a local `--report` file may use it. The shipped pin keeps AMD's ARK |
| Measurement | `odile-verify.pin` | The signed report itself, plus a rebuild of the measured release |
| Verifier code | `odile-verify`, `tools/snp_report.py` | Read both files: standard library and `openssl` only |

The report and the certificates are public; there is no secret in the verifier,
the fixtures or the output. The repository ships no real VCEK and no live chip
id: the test fixtures carry an `ODILE-SYNTHETIC-` marker, and the synthetic
chain is a test-only root. The HTTPS request only carries the bytes: the proof is the CPU
signature, not TLS. A proxy that rewrites the JSON is caught by `served` and
`signature`. The KDS fetch is over TLS, but the certificate it returns is not
trusted because of TLS: it must chain to the ARK pinned in the repository and
name the report's chip and TCB, and the report signature must verify with it. A
substituted KDS answer fails one of those three checks.

## The pin file

`odile-verify.pin` is a release pin plus the demo machine's record. Schema 2 is
additive: the v1 top-level fields are the demo's number, byte for byte, and the
new `releases` map is keyed by release id. A v1 verifier still reads the file.

```json
{
  "schema": 2,
  "provision_release": "2026.11.1",
  "measurement": "e997…3fbc",
  "report_version": 5,
  "policy": "0x30000",
  "fetched_at": "2026-11-13T01:55:04Z",
  "pinned_at": "2026-11-13",
  "source": "https://odile.fyi/attestation",
  "commit": "9678eb3ae28d736a975d24ac685efa29a1cce6ae",
  "releases": {
    "2026.11.1": {
      "release_url": "https://servury.com/downloads/blackbox/2026.11.1/",
      "release_json_sha256": "aa37…9a65",
      "artifacts": {
        "OVMF.amdsev.fd": "8731…958b",
        "vmlinuz": "9675…14f2",
        "initrd.img": "8c2a…eaf7"
      },
      "measurement_parameters": {
        "vcpu_type": "EPYC-v4", "guest_features": "0x1",
        "policy": "0x30000", "vmm": "QEMU"
      },
      "vcpu_counts": [4],
      "inputs": {
        "kernel_version": "6.12.115+deb13.1-amd64",
        "kernel_package_sha256": "6aa1…3b2a",
        "debian_snapshot": "20261103T000000Z",
        "edk2": "edk2 edk2-stable202505 unknown"
      },
      "pinned_at": "2026-11-08",
      "evidence": "docs/runbooks/verify.md §Evidence at pin time"
    },
    "2026.11.2": {
      "release_url": "https://servury.com/downloads/blackbox/2026.11.2/",
      "release_json_sha256": "0e5c…e98f0",
      "artifacts": {
        "OVMF.amdsev.fd": "8731…958b",
        "vmlinuz": "9675…14f2",
        "initrd.img": "f045…5092"
      },
      "measurement_parameters": {
        "vcpu_type": "EPYC-v4", "guest_features": "0x1",
        "policy": "0x30000", "vmm": "QEMU"
      },
      "vcpu_counts": [2, 4, 6],
      "inputs": {
        "kernel_version": "6.12.115+deb13.1-amd64",
        "kernel_package_sha256": "6aa1…3b2a",
        "debian_snapshot": "20261103T000000Z",
        "edk2": "edk2 edk2-stable202505 unknown"
      },
      "pinned_at": "2026-11-13",
      "evidence": "docs/runbooks/verify.md §The tenant release pin"
    }
  }
}
```

`provision_release` and the `releases` keys answer two different questions. The
first names the release a build bakes — `release/release.json`'s `release`,
`2026.12.09-1` at this head — and `tools/recut_release.py` writes it here at
every cut so it cannot drift again (`t_ed25f572`). The map's keys name the
Servury image a tenant's boot was measured from (`2026.11.1`, `2026.11.2`), and
rotation there stays additive. The sample above is a 2026-11 file, from when the
two namespaces coincided.

`provision_release_sha256` is written beside the id and is the release's real
identity: the id **does not move on a re-cut** — `release/release.json` said
`2026.12.07-2` before and after the 19:53Z installer re-cut on 8 December and
after the 03:25Z manifest merge on 9 December, with a different installer and
manifest each time — so a pin naming only the id could compare equal across
three different builds. The field is the SHA-256 of `release/release.json` as
the cut wrote it; `make check` fails when it disagrees with the tree, and a
pool-drawn build refuses a document the pin does not name. A pin cut before the
field existed carries none, and then the id check stands alone.

The release entry says *which bytes and which parameters*; it deliberately
carries no measurement, because the number is a function of the machine's
command line. `vcpu_counts` lists only the plan sizes that were actually
measured: 2026.11.1 carries `[4]`; 2026.11.2 carries `[2, 4, 6]` for the
lapsed 2-vCPU Core that served the demo, the tenant's 4-vCPU Plus and the
6-vCPU plan the HQ host ran; `2026.12.24-2` carries `[1]` for the 1-vCPU Nano
the demo now runs (see §The 1-vCPU Nano plan); `2026.12.29-1` carries `[1]` for
the 1-vCPU Blackbox Nano a fresh bench tenant drew (see §The 2026.12.29-1
release pin (30 December 2026)). `provision_release` is the release a build bakes,
`release/release.json`'s `release`: `tools/recut_release.py` writes it here at
every cut and `make check` fails when the two differ, because a pool-drawn build
refuses a line whose release its root does not bake (ODL-398 reads it when it
orders); the verifier never uses it.

`commit` is the `main` HEAD the demo record was generated from; the pin lands
in the next commit, because a commit cannot contain its own hash. The card's
requirement — the repo commit that pinned it — is satisfied by that parent
commit plus the commit that carries this file.

On HQ, the `odile-attest-refresh` timer advances `fetched_at` every five
minutes while the measurement and the signature stay the same. On a tenant,
`fetched_at` is the boot report's write time and moves on a reboot. Do not pin
`fetched_at`; pin the measurement.

## The boot record

On a PASS with a pinned release selected, the command prints the per-machine
record from PIN-POLICY §4.3: `schema` `odile.boot-record.v1`, `release`, the
pin entry's `artifacts` and `measurement_parameters`, `vcpus` from the served
document (or from a single-element `vcpu_counts` when the document does not
report it), `cmdline_sha256` over the served command line with ` initrd=initrd`
stripped, `measurement`, `checked_at` and `verifier`.

```sh
./odile-verify --expect <measurement> --record boot-record.json https://<slug>.odile.fyi
./odile-verify --expect <measurement> --previous boot-record.json https://<slug>.odile.fyi
```

`--record` and `--previous` need the served document to carry `cmdline`: a
document without it fails closed (`served` FAIL) rather than writing a record
with an unknown command line. `attest.py` (on HQ) and the tenant's boot-report
transformer (ODL-397) are what put the measured command line into the document.

`--record` writes the record; `--previous` compares this boot with an earlier
one and names which of `release`, `cmdline_sha256` or `measurement` moved, or
says `same`. That is the sentence a bare FAIL cannot give:

| What moved | What it means |
|---|---|
| `release` | the machine booted a different pinned release — a release move |
| `measurement`, with `release` and `cmdline_sha256` unchanged | the pin entry's bytes or parameters changed under the same id — a changed pin, not a changed machine |
| `cmdline_sha256`, with `release` unchanged | the machine was rebuilt or re-addressed; the command line is per machine |
| nothing (`same`) | same image, same machine |

The record is the user's file, never committed. The installer writes its own
copy to `/etc/odile/boot-record.json` (ODL-396), so the app layer carries the
boot it was installed on.

## Refreshing the pin

Only after the machine's boot image has changed or a release has been promoted.
`--print-pin` writes only the pin document to stdout; the check transcript goes
to stderr. It **merges**: the fresh demo record replaces `measurement`,
`report_version`, `policy`, `fetched_at`, `pinned_at`, `source` and `commit`,
and `schema`, `provision_release`, `provision_release_sha256` and every
`releases` entry are kept. The
redirect below would otherwise delete the release map.

```sh
./odile-verify --print-pin https://odile.fyi > odile-verify.pin
./odile-verify --print-pin https://odile.fyi > /tmp/pin.again
diff odile-verify.pin /tmp/pin.again      # only fetched_at/pinned_at/commit may move
git diff -- odile-verify.pin
./odile-verify https://odile.fyi          # PASS against the new pin
make check
```

The change is a security review item: the diff must show exactly one new
measurement and a new `fetched_at`/`commit`, and no change to the `releases`
map. A release entry is generated from the release directory after the
measurement has been run twice and `blackbox-verify` agrees — `sha256sum -c
SHA256SUMS`, then the `RELEASE.json` hashes copied from the file, never retyped
from prose.

## Refreshing the AMD certificates

The machine is a Milan guest. The VCEK is per chip and per TCB, so a firmware
update, a host move or a rebuild on another chip needs no fixture refresh: the
verifier fetches the report's own VCEK from the KDS on every run that does not
carry a local `--amd-dir` chain that binds the report. The repository
vendors AMD's Milan ASK and ARK, which change only when AMD rotates its roots.
The test fixtures are synthetic and are regenerated by
`tools/make_synthetic_report.py`, not fetched from AMD.

The chip id is one 64-byte value, and the KDS takes it in hex, not hashed:

| Where the chip id appears | Form | Length |
|---|---|---|
| the report, bytes `[0x1A0, 0x1E0)` | raw bytes | 64 bytes |
| AMD's KDS `hwid` path segment | those bytes in hex | 128 hex characters |
| the VCEK's HWID extension, OID `1.3.6.1.4.1.3704.1.4` | the same 64 bytes | 64 bytes |

`sha256(chip_id)` is 64 hex characters; it is neither a KDS input nor what the
extension carries, and a URL built from it answers `400 Bad Request`. The
ceremony wrapper passes the raw chip id for the same reason (`fetch_amd_certs`
in `scripts/verify_and_unlock.sh`).

```sh
# 1. Read the chip id — the KDS path segment — and the reported TCB.
curl -fsS https://odile.fyi/attestation -o /tmp/attestation.json
python3 - <<'PY'
import base64, json
r = base64.b64decode(json.load(open("/tmp/attestation.json"))["report_b64"])
chip, tcb = r[0x1A0:0x1E0], r[0x180:0x188]
assert len(chip) == 64, "the chip id is 64 bytes at 0x1A0"
print("chip_id", chip.hex())
print("tcb", "blSPL=%d teeSPL=%d snpSPL=%d ucodeSPL=%d" % (tcb[0], tcb[1], tcb[6], tcb[7]))
PY

# 2. Fetch AMD's Milan chain (ASK + ARK) and split it.
curl -fsS https://kdsintf.amd.com/vcek/v1/Milan/cert_chain -o /tmp/milan.pem
python3 - <<'PY'
import re
text = open("/tmp/milan.pem", encoding="utf-8").read()
certs = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----\n", text, re.S)
assert len(certs) == 2, "expected ASK then ARK"
open("tests/fixtures/amd/ask.pem", "w", encoding="utf-8").write(certs[0])
open("tests/fixtures/amd/ark.pem", "w", encoding="utf-8").write(certs[1])
PY

# 3. Fetch the VCEK for that chip id and TCB (both printed in step 1), to
#    inspect it. It is not vendored: the verifier fetches it per run.
curl -fsS "https://kdsintf.amd.com/vcek/v1/Milan/<chip_id>?blSPL=<a>&teeSPL=<b>&snpSPL=<c>&ucodeSPL=<d>" \
  -o /tmp/vcek.der

# 4. Verify the chain, then run the gate. The chain alone does not name a chip:
#    a VCEK from another chip verifies against ASK and ARK. `make check` runs
#    `cpu binding`, which is what catches the mismatch.
openssl x509 -inform DER -in /tmp/vcek.der -out /tmp/vcek.pem
openssl verify -CAfile tests/fixtures/amd/ark.pem \
  -untrusted tests/fixtures/amd/ask.pem /tmp/vcek.pem
make check

# 5. The synthetic test fixtures are generated, not fetched. A re-run rotates
#    their P-384 chain and rewrites the four documents; no AMD access needed.
/usr/bin/python3 tools/make_synthetic_report.py
```

Three pitfalls, all observed on this box on 7 and 10 November 2026:

- The key server rate-limits and sometimes answers `400 Bad Request` instead of
  `429`; retry the same URL after a second. A TCB value the KDS cannot encode
  (`blSPL=200`, `ucodeSPL=999`) returns `400` persistently — re-read
  `reported_tcb` rather than guessing. The KDS does not check the tuple against
  the chip: it signs the values you ask for (`blSPL=99` returns a certificate
  whose extension says 99), so a wrong but representable tuple returns `200`
  and step 4's `cpu binding` is what rejects it.
- The `hwid` segment is the chip id itself: 128 hex characters, never 64. A
  64-hex digest answers `400`; a well-formed chip id AMD does not know answers
  `404`. Both mean the segment is wrong, not that the key server is busy.
- `openssl x509 -text` prints the custom AMD extensions as escaped text. Use
  `openssl asn1parse -in vcek.pem -i` when checking the HWID and TCB by hand;
  the OIDs are `1.3.6.1.4.1.3704.1.4` (HWID) and `1.3.6.1.4.1.3704.1.3.{1,2,3,8}`
  (blSPL, teeSPL, snpSPL, ucodeSPL).

## Evidence at pin time

### 2026.11.1 (7–9 November 2026)

- `fetched_at` `2026-11-06T13:33:07Z`, from `https://odile.fyi/attestation`.
- Measurement `519c7c9aae54bf139cacd783e1b69bd98b01e79b9e8b52feb41aadb7a483f481227a8a3b64ea2b885234ca56e09c9ee8`.
  Independently recomputed on 7 November 2026 with `sev-snp-measure` from the
  published 2026.11.1 artifacts — `OVMF.amdsev.fd` `8731846c…958b`, `vmlinuz`
  `96758c40…14f2`, `initrd.img` `8c2aff57…eaf7`, all matching `RELEASE.json` —
  and this machine's `/proc/cmdline` (with the trailing `initrd=initrd`
  removed), 4 vCPU, `EPYC-v4`, guest features `0x1`. The stripped command line
  is 1144 bytes.
- Release directory re-fetched on 9 November 2026 from
  `https://servury.com/downloads/blackbox/2026.11.1/`: `sha256sum -c
  SHA256SUMS` → `OVMF.amdsev.fd: OK`, `vmlinuz: OK`, `initrd.img: OK`,
  `RELEASE.json: OK` (4/4). `RELEASE.json` itself hashes to
  `aa37e4ad…9a65`, which is the pin entry's `release_json_sha256`. The
  `SHA256SUMS` file is unsigned (`5ba79632…72dd`), so TLS to `servury.com`
  plus the 2026.09 rebuild remain the release's trust anchor; the pin records
  the hashes so a later swap is visible.
- Policy `0x30000`; committed TCB SNP SPL `29`, above AMD-SB-3020's `27`.
- ARK fingerprint `69:d0:63:b4:…:9a:54:0b:cd`.
- The launch measurement is the digest of firmware, kernel, initramfs and the
  command line; the command line is part of the measured image, so the SSH key
  in `/proc/cmdline` is covered by the same proof.

### 2026.11.2 (13 November 2026)

- The demo record was refreshed at `fetched_at` `2026-11-13T01:55:04Z` from
  `https://odile.fyi/attestation`; measurement
  `e99728efbbf23ae517bde68b7667448aa98ed8905e48cddae037ff1742cd10f3116f98b3ece36aad2e4c8b9e72643fbc`.
  It was recomputed with `sev-snp-measure` from the published 2026.11.2
  artifacts — `OVMF.amdsev.fd` `8731846c…958b`, `vmlinuz` `96758c40…14f2`,
  `initrd.img` `f045406e…5092`, all matching `SHA256SUMS` and `RELEASE.json` —
  and the live command line (1144 bytes after the ` initrd=initrd` strip),
  6 vCPU, `EPYC-v4`, guest features `0x1`, VMM `QEMU`: the recompute is
  `e99728ef…3fbc`, the signed measurement.
- The release directory was re-fetched on 13 November 2026 from
  `https://servury.com/downloads/blackbox/2026.11.2/`: `sha256sum -c
  SHA256SUMS` → `OVMF.amdsev.fd: OK`, `vmlinuz: OK`, `initrd.img: OK`,
  `RELEASE.json: OK` (4/4). `RELEASE.json` itself hashes to
  `0e5ca12f…e98f0`, the pin entry's `release_json_sha256`.
- `vcpu_counts` `[2, 4, 6]`: the 4-vCPU tenant's signed UKI
  (`odile-tenant.efi` `5cb31808…` + `OVMF.amdsev.fd` `8731846c…`, 4 vCPU,
  `EPYC-v4`, guest features `0x1`) measures `9f01725a…f137`; the 6-vCPU HQ
  host's loose release measured `e99728ef…3fbc`; the 2-vCPU plan is the
  subsection below. All were measured against these artifacts.
- Policy `0x30000`; committed TCB SNP SPL `29` on the demo and `28` on the
  tenant, both above AMD-SB-3020's `27`; the tenant's reported (hypervisor-set)
  SNP SPL is `23`, which is why the floor is checked on `committed_tcb`.
- ARK fingerprint `69:d0:63:b4:…:9a:54:0b:cd`; the tenant's VCEK was fetched
  from AMD's KDS for chip `3fa18b…` and TCB `bl=4 tee=0 snp=23 ucode=213`.

### The 2-vCPU plan (20 November 2026)

The demo moved to a Blackbox Core (2 vCPU, server `4b0f450a`), and its boot
image was rebuilt for that plan: UKI sha256
`47be81ca41c24a9f49a6f8e462fd0add6383f956d37dc1add2c114478d235717`, built from
the 2026.11.2 `.linux`/`.initrd` with `--vcpus 2`. The count is an input to the
SNP measurement, so this is a third measured plan, not a wider list:

```sh
$ sev-snp-measure --mode snp --ovmf OVMF.amdsev.fd \
    --kernel /srv/odile-releases/uki/47be81ca41c24a9f.efi \
    --vcpus 2 --vcpu-type EPYC-v4 --guest-features 0x1
83bd3fce9e3d924d00bf1e515491b946aa2d5edbf415519280379b880d0bf5fa129cd5bd84470feda1c2a6d68cbce071
```

`OVMF.amdsev.fd` is the release's `8731846c…958b`. Until the Core lapsed on
22 December 2026, the live `https://demo.odile.fyi/attestation` reported
`release` `2026.11.2`, `vcpus` `2` and that same measurement, and
`./odile-verify https://demo.odile.fyi --expect 83bd3fce…` passed the `release`
row at `vcpu_counts [2, 4, 6]`. The live demo now serves `2026.12.24-2` on the
1-vCPU Nano (§The 1-vCPU Nano plan). The UKI carries
its own command line, so `sev-snp-measure` is run without `--append`; a
`--append` of the served command line measures a different (wrong) number.

### The 1-vCPU Nano plan (24 December 2026)

The public demo moved from the lapsed 2-vCPU Blackbox Core to the paid 1-vCPU
Blackbox Nano (invoice abb16fdc) `13474647` (`odl-69f886`; the public tree's redacted tenant
address is `203.0.113.87`), 2 GB RAM / 25 GB disk, on release
`2026.12.24-2`. The shipped production image was rebuilt from the tree at that
release for one vCPU: disk `eb144b9ea1381f71.raw` (sha256
`eb144b9ea1381f711d6fe5236fb5b61acbe8e4319a5a21f4dc2b4dfe472df6f0`) and signed
UKI `9f83a6832e5308dc.efi` (sha256
`9f83a6832e5308dc445fec7d8d55fdab826b3a7d32a1d9e6c59a20100a6bb261`), built from
the Servury 2026.11.1 artifacts (`OVMF.amdsev.fd` `8731846c…958b`, `vmlinuz`
`96758c40…14f2`, stock `initrd.img` `8c2aff57…eaf7`) with the sealed-initrd
hook (`initrd.img` `2785f2bd…32ee`) and the per-machine line
`sha256 7d0b3f9e3768f036466c245d72bdb1d1962a8b03902f4cee848a4782e87d809f`
(`seal_id=ef2dfa9baeb938f9`, `bb.host=odl-69f886`, `bb.iid` set to invoice abb16fdc's server `13474647`,
`bb.release=2026.12.24-2`). The count is an input to the SNP measurement, so
this is a fourth measured plan, not a wider list:

```sh
$ sev-snp-measure --mode snp --ovmf OVMF.amdsev.fd \
    --kernel /srv/odile-releases/uki/9f83a6832e5308dc.efi \
    --vcpus 1 --vcpu-type EPYC-v4 --guest-features 0x1
264853f33cc7dcbe07e26a6064d7e3dff6d04bfa1d412b79c12440f0f5cedd4cbe8c2c76dc12d8b5871a58b5397de4e2
```

The UKI carries the per-machine command line, so `sev-snp-measure` runs without
`--append`; the same command is in the image pin's `measurements.txt`
(`command_uki`, signed UKI, identical on two runs). The machine's own boot
measurement is different, as measured on `t_6e5d4367`: its `/attestation` and
`/etc/odile/boot-record.json` report `208b3c8d1e6d2409a54347b951ce09b18ff2d8e609388f5589b24eaf1a90b86a87a59827de1be2d49a3303cdb5976a66`
with `release` `2026.12.24-2` and `vcpus` 1, and `odile-release-setup` printed
`installing with the boot's own measurement` (pin `264853f3…`, boot
`208b3c8d…`). `odile-verify.pin` therefore carries
`releases["2026.12.24-2"]` with `vcpu_counts [1]` — the release the served
document names — and the demo's own command passes every row:

```sh
$ ./odile-verify https://demo.odile.fyi --expect \
    208b3c8d1e6d2409a54347b951ce09b18ff2d8e609388f5589b24eaf1a90b86a87a59827de1be2d49a3303cdb5976a66
...
release     PASS  2026.12.24-2 is pinned (3 artifacts, vcpu_counts [1])
expected    PASS  matches --expect 208b3c8d1e6d2409a54347b951ce09b18ff2d8e609388f5589b24eaf1a90b86a87a59827de1be2d49a3303cdb5976a66
PASS — the CPU signed this report and the launch measurement matches the pin.
```

The entry's key is the release id the machine reports (`bb.release`), which
after the Odile release namespace diverged from Servury's is the Odile id
`2026.12.24-2`; its `artifacts` are the Servury 2026.11.1 bytes the image is
built from, and its `measurement_parameters` and `inputs` are the 2026.11.1
entry's (kernel `6.12.115+deb13.1-amd64`, Debian snapshot `20261108T144109Z`).
`vcpu_counts [1]` is the only plan measured for this release. The 2-vCPU
`83bd3fce…` plan stays the record of the lapsed Core.

### The 2026.12.29-1 release pin (30 December 2026)

The tree provisions `release/release.json`'s `2026.12.29-1` (re-cut
`2026-12-31T07:16:00Z`, ODL-1123; `847fa01b6a7207b500ef0f73d09ef10ffb1fad669c7ff32b6fe0f60f1b22314c`),
so a fresh tenant built by the pool recycle bakes `bb.release=2026.12.29-1`
into its measured line (`deploy/image/sealed-image.sh`) and its served document
names `release: 2026.12.29-1`. On the fresh bench tenant `smart-spring-33`
(Blackbox Nano 1 vCPU) measured 2026-12-30, every report
row passed and the release row failed: `release FAIL release not pinned:
2026.12.29-1` — `odile-verify` selects `releases[<id>]` by the served
document's `release` and a missing key is a FAIL, never a fallback
(`docs/ops/evidence/2026-12-30-first-visit-pairs-fix/README.md` §8). The pin
now carries `releases["2026.12.29-1"]`: the key is the release id the machine
reports (the Odile id, the `2026.12.24-2` precedent), `release_url`
`https://odile.fyi/releases/release-2026.12.29-1/`, `release_json_sha256`
`847fa01b6a7207b500ef0f73d09ef10ffb1fad669c7ff32b6fe0f60f1b22314c` (= the
pin's `provision_release_sha256` = `release/release.json` at this tree),
`artifacts` the Servury 2026.11.1 loose artifacts the UKI is built from
(`OVMF.amdsev.fd` `8731846c…958b`, `vmlinuz` `96758c40…14f2`, `initrd.img`
`8c2aff57…eaf7`), `measurement_parameters` EPYC-v4 / `0x1` / `0x30000` /
QEMU, `vcpu_counts [1]` (the Blackbox Nano plan it was measured on), `inputs` the
2026.11.1 rows (kernel `6.12.115+deb13.1-amd64`, Debian snapshot
`20261108T144109Z` — the tree's `OS_SNAPSHOT`, `edk2 edk2-stable202505
unknown`), `pinned_at` `2026-12-30` and `evidence` this section. The three
existing entries are byte-identical.

The bench tenant measured
`47301cdc576a2586d87346fcb7087daa28d5cad4c1842e643227fe74a81606fc7f30c7a4e9ff72ae6e256dfa08785a55`.
The live bench leg could not be re-run on this card: the bench's Nano machine
is held by the ODL-1117 cold-walk tenant and the only pooled machine is a
Blackbox Core, never
drawn for a person. The verifier itself, against the signed tenant fixture
with only the unsigned `release` and `vcpus` fields changed (loopback KDS),
prints the PASS rows the entry is for:

```sh
$ ./odile-verify --report <fixture with release 2026.12.29-1, vcpus 1> \
    --expect 9f01725a…f137 --kds-base http://127.0.0.1:<port>
...
release     PASS  2026.12.29-1 is pinned (3 artifacts, vcpu_counts [1])
expected    PASS  matches --expect 9f01725a…f137
PASS — the CPU signed this report and the launch measurement matches the pin.
$ echo $?
0
```

The same document reporting `vcpus` 2 fails the release row —
`release FAIL the pin entry was measured at vcpu_counts [1]; the machine
reports 2 vCPUs` — exit 1.

**The rule for the next release.** A UKI built at a new release reports its
own `bb.release` (from `release/release.json` the build root bakes) and needs
its `releases` entry before a tenant's run passes; a missing entry is
`release not pinned: <id>`, never a fallback to the newest entry.
`odilectl/recycle.py::unpinned_boot_release` prints one warning line through
`out(...)` after `build_pair` when the pin has no entry for the release it
just built — naming the release id, `odile-verify.pin`'s `releases` and
`release not pinned` — or when the pin cannot be read (one line naming the
path and that the entry cannot be checked); `docs/runbooks/recycle.md` §2.4
names the step it points at. `--expect` remains required for a tenant run: the
measurement is per machine (the measured line carries the machine's own
`bb.key`, hostname and address), so a tenant run without it is a usage error
(exit 2), not a PASS on the AMD chain alone.

### The audit behind the pin (13 November 2026)

Run by the security seat between 03:30Z and 03:56Z on the machine whose report
the pin records, from the release directory fetched to
`/var/tmp/odile-502-release/2026.11.2`. Transcripts:
`docs/ops/evidence/ODL-502/pin-time.txt` and `surfaces.txt`.

- **Two tools, one number.** `blackbox-verify` — fetched from the unversioned
  path, sha256 `8c937f02…0f97`, the copy `docs/CLAIMS.md` §4.4 audits — run in
  stdin mode on `/run/blackbox/attest.json` with `--release ./2026.11.2
  --vcpus 6` prints `PASS: this VM is a genuine SEV-SNP guest running the
  measured release` and binds `REPORT_DATA` to host key `SHA256:chXx…`. The
  independent recompute and the vendor verifier agree, so the pin is not one
  tool checking itself.
- **The shipped initramfs is the published source.** Every program that reads
  the passphrase or serves the report — `bb-shell`, `unlock.sh`,
  `fde-encrypt.sh`, `servury-handoff`, `servury-boot-follow` and the `bb-*` /
  `dropbear` init-premount and init-bottom scripts — is byte-identical (`cmp`)
  to `blackbox-images-2026.11.2.tar.gz` (`21bd5c8b…c2742`). `snpreport` is
  compiled from `src/snpreport.c` and was not rebuilt: this is provenance for
  the scripts, not reproducibility for the binary.
- **Every input moves the number.** One bit flipped in `OVMF.amdsev.fd`,
  `vmlinuz`, `initrd.img` or the command line yields four different digests
  (`382d0840…`, `75255288…`, `ede1ae19…`, `716df384…`); the control is
  `e99728ef…`. The pin would be decorative if any of them left it unchanged.
- **Only the initramfs moved.** `OVMF.amdsev.fd` `8731846c…` and `vmlinuz`
  `96758c40…` are byte-identical to the pinned 2026.11.1 entry; `initrd.img`
  moved `8c2aff57…` → `f045406e…`. The rotation is "same firmware and kernel,
  new initramfs", and the boot record names it.
- **The manifest is still unsigned.** `.asc` and `.sig` for `SHA256SUMS` and
  `RELEASE.json` answer `404` with an HTML body (60,081 bytes), so the release
  root remains TLS to `servury.com` plus the 2026.09 rebuild (PIN-POLICY §3,
  §8). The pin records the hashes so a later swap is visible; it cannot prove
  they came from Servury.
- **What this audit does not prove.** The initrd's compiled `/bin/snpreport`,
  the source tree's own reproducibility (the tarball is Servury's, not our
  rebuild), and the app layer (CLAIMS gap 1). It proves the published bytes are
  the bytes this machine booted, not that they are honest.

## Failure transcripts worth keeping

```sh
# Wrong pin (96 zero hex characters)
./odile-verify --expect "$(printf '00%.0s' $(seq 48))" https://odile.fyi   # FAIL, exit 1

# A report changed after the CPU signed it
python3 - <<'PY'
import base64, json
d = json.load(open("tests/fixtures/verify/synthetic-report.json"))
raw = bytearray(base64.b64decode(d["report_b64"])); raw[0x90] ^= 1
d["report_b64"] = base64.b64encode(bytes(raw)).decode()
# Next to the fixture so its `trust` block still resolves.
json.dump(d, open("tests/fixtures/verify/synthetic-tampered.json", "w"))
PY
./odile-verify --report tests/fixtures/verify/synthetic-tampered.json
# signature FAIL, exit 1
rm tests/fixtures/verify/synthetic-tampered.json

# A document from a release the pin does not carry
./odile-verify --report /tmp/unknown-release.json --expect <measurement>
#   release     FAIL  release not pinned: 2026.12.9
# FAIL, exit 1 — never a fallback to the newest pinned release

# A tenant run with no --expect: the chain alone is not a boot check
./odile-verify --report tests/fixtures/verify/synthetic-tenant.json
# odile-verify: error: a tenant run needs --expect <measurement>; ...
# exit 2

# A tenant report changed after the CPU signed it (the KDS-fetched VCEK)
python3 - <<'PY'
import base64, json
d = json.load(open("tests/fixtures/verify/synthetic-tenant.json"))
raw = bytearray(base64.b64decode(d["report_b64"])); raw[0x90] ^= 1
d["report_b64"] = base64.b64encode(bytes(raw)).decode()
json.dump(d, open("tests/fixtures/verify/synthetic-tenant-tampered.json", "w"))
PY
./odile-verify --report tests/fixtures/verify/synthetic-tenant-tampered.json \
  --expect 9f01725a…f137                          # signature FAIL, exit 1
rm tests/fixtures/verify/synthetic-tenant-tampered.json

# A KDS that does not answer: fail closed on the vcek row, no fallback
./odile-verify --report tests/fixtures/verify/synthetic-tenant.json \
  --expect 9f01725a…f137 --kds-base http://127.0.0.1:9
# vcek        FAIL  AMD KDS is unreachable at http://127.0.0.1:9/...
# exit 1
```

## Run log, 7 November 2026

```
$ ./odile-verify https://odile.fyi
  source           https://odile.fyi/attestation
  fetched_at       2026-11-06T13:33:07Z
  measurement      519c7c9aae54bf139cacd783e1b69bd98b01e79b9e8b52feb41aadb7a483f481227a8a3b64ea2b885234ca56e09c9ee8
  chain       PASS  VCEK -> ASK -> ARK verifies; ARK SHA-256 69:d0:63:b4:…:9a:54:0b:cd
  cpu binding PASS  the VCEK names this chip and TCB (bl=4 tee=0 snp=23 ucode=213)
  signature   PASS  ECDSA P-384 over the 672-byte report verifies with the VCEK
  policy      PASS  policy 0x30000: SMT allowed, DEBUG clear, migration agent not permitted
  tcb         PASS  committed bl=4 tee=0 snp=29 ucode=213; SNP SPL 29 >= 27 (AMD-SB-3020)
  report      PASS  version 5, 1184 bytes, VMPL 0, ECDSA P-384 / SHA-384
  served      PASS  the JSON summary agrees with the signed bytes
  pin         PASS  matches odile-verify.pin (fetched_at 2026-11-06T13:33:07Z, commit 92af143…)
PASS — the CPU signed this report and the launch measurement matches the pin.
$ echo $?
0
```

```
$ ./odile-verify --expect <96 zeros> https://odile.fyi
  expected    FAIL  is 519c7c9a…9ee8, --expect says 0000…0000
FAIL — the report did not verify against the chain and the pin.
$ echo $?
1
```

```
$ ./odile-verify --report /tmp/tampered.json      # one bit flipped at 0x90
  signature   FAIL  the report signature does not verify with the VCEK
  served      FAIL  the JSON measurement is not the signed measurement
FAIL — the report did not verify against the chain and the pin.
$ echo $?
1
```

## Run log, 9 November 2026 (v2)

A saved document whose summary carries `release` and `cmdline` — the shape
`attest.py` writes and ODL-397 serves — selects the release entry from the
document, and `--expect` is the user's recomputed number:

```
$ ./odile-verify --report /tmp/v2-attestation.json --expect 519c…9ee8 --record /tmp/boot-record.json
  served      PASS  the JSON summary agrees with the signed bytes
  release     PASS  2026.11.1 is pinned (3 artifacts, vcpu_counts [4])
  expected    PASS  matches --expect 519c7c9a…9ee8
  record           written to /tmp/boot-record.json
PASS — the CPU signed this report and the launch measurement matches the pin.
$ echo $?
0

$ ./odile-verify --report /tmp/v2-attestation.json --expect 519c…9ee8 --previous /tmp/boot-record.json
  previous         same
```

The record `/tmp/boot-record.json` carries `schema` `odile.boot-record.v1`,
`release` `2026.11.1`, the entry's three artifact hashes and
`measurement_parameters`, `vcpus` `4`, `cmdline_sha256`, the measurement,
`checked_at` and `verifier`. A previous boot on the same machine prints
`same`; a moved `release`, `cmdline_sha256` or `measurement` prints the field
that moved.

`env -i PATH=/usr/bin:/bin ./odile-verify https://odile.fyi` exits 0, so the
command needs no environment beyond Python 3 and `openssl`. `make check` on
this branch: 590 tree tests and 20 meter tests, shellcheck, claims lint and
brand lint all green.

## Run log, 13 November 2026 (the demo and the tenant)

The demo still passes with no argument, against the refreshed demo record:

```
$ ./odile-verify https://odile.fyi
  source           https://odile.fyi/attestation
  fetched_at       2026-11-13T01:55:04Z
  measurement      e99728efbbf23ae517bde68b7667448aa98ed8905e48cddae037ff1742cd10f3116f98b3ece36aad2e4c8b9e72643fbc
  chain       PASS  VCEK -> ASK -> ARK verifies; ARK SHA-256 69:d0:63:b4:…:9a:54:0b:cd
  cpu binding PASS  the VCEK names this chip and TCB (bl=4 tee=0 snp=23 ucode=213)
  signature   PASS  ECDSA P-384 over the 672-byte report verifies with the VCEK
  policy      PASS  policy 0x30000: SMT allowed, DEBUG clear, migration agent not permitted
  tcb         PASS  committed bl=4 tee=0 snp=29 ucode=213; SNP SPL 29 >= 27 (AMD-SB-3020)
  report      PASS  version 5, 1184 bytes, VMPL 0, ECDSA P-384 / SHA-384
  served      PASS  the JSON summary agrees with the signed bytes
  release     PASS  2026.11.2 is pinned (3 artifacts, vcpu_counts [4, 6])
  pin         PASS  matches odile-verify.pin (fetched_at 2026-11-13T01:55:04Z, pinned from 9678eb3ae28d736a975d24ac685efa29a1cce6ae)
PASS — the CPU signed this report and the launch measurement matches the pin.
$ echo $?
0
```

The live tenant is another chip, so the run fetches its own VCEK. This is the
`odl-fake01` report the server has served since its last boot; the verifier
fetched the VCEK for chip `3fa18b…` and TCB `bl=4 tee=0 snp=23 ucode=213`
from `https://kdsintf.amd.com`, and the certificate chained to the same pinned
ARK:

```
$ ./odile-verify --expect 9f01725afd71968f74e6dec5f7768b9dfaf52a46cbcfe8a49e106b5cff94028080a47c3d7f56dd7c5c49e6781517f137 \
    https://odl-fake01.odile.fyi
  source           https://odl-fake01.odile.fyi/attestation
  fetched_at       2026-11-13T01:13:51Z
  measurement      9f01725afd71968f74e6dec5f7768b9dfaf52a46cbcfe8a49e106b5cff94028080a47c3d7f56dd7c5c49e6781517f137
  kds              https://kdsintf.amd.com/vcek/v1/Milan/<chip-id>?blSPL=4&teeSPL=0&snpSPL=23&ucodeSPL=213
  vcek        PASS  fetched the report's own VCEK from AMD KDS for chip <chip-id> TCB bl=4 tee=0 snp=23 ucode=213 (sha256 <per-fetch digest>); the chain is checked against the pinned ARK
  chain       PASS  VCEK -> ASK -> ARK verifies; ARK SHA-256 69:d0:63:b4:…:9a:54:0b:cd
  cpu binding PASS  the VCEK names this chip and TCB (bl=4 tee=0 snp=23 ucode=213)
  signature   PASS  ECDSA P-384 over the 672-byte report verifies with the VCEK
  policy      PASS  policy 0x30000: SMT allowed, DEBUG clear, migration agent not permitted
  tcb         PASS  committed bl=4 tee=0 snp=28 ucode=213; SNP SPL 28 >= 27 (AMD-SB-3020)
  report      PASS  version 5, 1184 bytes, VMPL 0, ECDSA P-384 / SHA-384
  served      PASS  the JSON summary agrees with the signed bytes
  release     PASS  2026.11.2 is pinned (3 artifacts, vcpu_counts [4, 6])
  expected    PASS  matches --expect 9f01725a…f137
PASS — the CPU signed this report and the launch measurement matches the pin.
$ echo $?
0
```

The KDS's VCEK is re-signed per request (the serial and validity move, the
key does not), so the `vcek` sha256 is a per-fetch identifier, not a pin. The
stable values are the chip id, the TCB, and the measurement.

A byte changed at `0x90` after the CPU signed it fails the signature even with
the tenant's own VCEK; the run exits 1:

```
$ ./odile-verify --report /tmp/tenant-tampered.json --expect 9f01725a…f137
  measurement      9e01725afd71968f74e6dec5f7768b9dfaf52a46cbcfe8a49e106b5cff94028080a47c3d7f56dd7c5c49e6781517f137
  vcek        PASS  fetched the report's own VCEK from AMD KDS …
  signature   FAIL  the report signature does not verify with the VCEK
  served      FAIL  the JSON measurement is not the signed measurement
  expected    FAIL  is 9e01725a…f137, --expect says 9f01725a…f137
FAIL — the report did not verify against the chain and the pin.
$ echo $?
1
```

The independent reimplementation agrees without `odile-verify`'s report
parser: `sev-snp-measure` over the published `odile-tenant.efi` (`5cb31808…`)
and `OVMF.amdsev.fd` (`8731846c…`) at 4 vCPU, `EPYC-v4`, guest features `0x1`
prints `9f01725a…f137`; the same `openssl` chain walk over the KDS VCEK
prints `Verify OK`. Both commands are in the card's evidence.

## The NEAR testnet anchor is removed

ODL-323 wrote the demo machine's measurement to a disposable NEAR testnet
contract and linked the transaction from `/verify`. ODL-421 removed it on
9 November 2026: the contract and its CLI and wasm, the public record,
`tests/test_anchor.py`, `docs/runbooks/near-anchor.md`, the `/verify` section
and its explorer link are gone, and no network record replaced them. The reason
is in `docs/architecture/ADR-anchor.md`: the pin in the repository is the trust
root until after V1.0.

The disposable key at `/root/.odile/near-anchor-testnet.pem` was deleted after
the page stopped linking the account. It was outside git and worth nothing, so
deleting the file is the whole cleanup; the abandoned testnet account holds no
value and needs no transaction.

## Residual risks

| Risk | Owner | Review |
|---|---|---|
| A genuine report can be replayed; `odile-verify` does not challenge the machine with a nonce | security | not scheduled; re-reviewed at A9 (V0.0.1) |
| The pin lives in the same repository as the verifier; a compromised repo can pin a different image | Savio | after V1.0, if a customer asks (`docs/architecture/ADR-anchor.md`) |
| The vendored roots are AMD's Milan ASK/ARK; a root rotation needs a reviewed refresh | security | on every release or AMD root change |
| A live run needs AMD's KDS and TLS to `kdsintf.amd.com`; the KDS can be slow or down, and the VCEK is re-signed per request | security | every release; `--no-kds` is the offline fallback for a directory that carries a VCEK (the synthetic fixtures) |
| The synthetic test fixtures carry an `ODILE-SYNTHETIC-` chip id and a test-only root; the scanner skips that marker and reports any other chip id | security | when `tools/make_synthetic_report.py` changes |
| The KDS answer is trusted only after the pinned-ARK chain, the VCEK's chip/TCB binding and the report signature all pass | security | every release |
| The TCB floor covers SNP SPL only; microcode is not floored | security | when AMD publishes a new advisory |
| `openssl` and the Python interpreter are trusted binaries | security | base image review |
| The served `release` and `cmdline` are machine-reported; a root shell can edit them | security | every release |

### Release 2026.12.25-1 — the dashboard first route (ODL-1081, card `t_641a959e`)

Cut 25 December 2026 at 09:30:00Z on fork head commit
`bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a` (branch `odile/v1.0.6`, parent
`8c27bbbb313d81e103d155748a7186166a96909c`): `/` and the empty hash boot the
workspace entry — the Hermes dashboard with the sidebar, Chats and the pinned
`Start here — Odile demo` — and a single-segment session id keeps the ODL-1076
chat entry (`apps/desktop/src/lib/first-route.ts`,
`apps/desktop/scripts/preload-main-bundle.mjs`; 2 vitest files, 9 tests).
Fresh-root sim 28/28 at the pin (run 1 installed from the pinned install.sh
72,258 B `4ce214a9…`; run 2 launcher line `Hermes Agent v1.0.6+45.gbd3e2ca
(2026.9.24) · upstream 774a456f · local bd3e2cac (+12850 carried commits)`).
Artifacts: installer `af4a7ce3f089a8ecee5467f2c5271da037b7f00e497b96d3792853f4645910d6`
(1,905,009 B), manifest `176a1d1e2baca278e1297b9376014eebb9758e4fcf3b013c809558c2cf44584d`
(51,748 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f`
(875,921 B), `webapp.tar.gz` `cb8c71fbe757d05395172a8e7e422eed853ec0b81f324c879993258c56eee36b`
(18,399,617 B — the optional bundle artifact, because the Hermes commit moves
the Webapp build), `release.json` `3a1e4abfb55a7da49db2fd290ab876f4c1238f91c7e98fde298d012af24bb1c0`
(2,298 B), pin `2d5625244cf208a7d778ce63a2787daea695338f312b9e86ca83be5e484f1886`
(3,775 B). The verifier bundle is `d72e995744190879773f6ed4e14f9592c2eab99efc03b96e42bf96525b0606fd`
(20,742 B); §4.4's line above checks it. The live demo tenant was moved in place
with `odile_update.py apply` from
`https://odile.fyi/releases/release-2026.12.25-1/release.json` (installer,
Hermes checkout, Webapp, records), the Webapp staged into Caddy's `/assets`
root and re-branded, and `deploy_demo_public.py` re-asserted the surface.
`/attestation` still reports the boot release `2026.12.24-2` and measurement
`208b3c8d…`; `./odile-verify https://demo.odile.fyi --expect 208b3c8d…` prints
PASS. The Product Lead re-cut P1 criterion 1 on 2026-12-25T18:07Z for the
dashboard first route (43 unique `/assets/*`, 3,494,341 B transfer, `html_entry`
gzip -9 770,317 B, composer 11,836 ms warm at 4× CPU / 15,349 ms cold Fast-3G
on the merged build; the installer plain build is 246 / 2,214,678 B / 7,431 ms
/ 20,439 ms; `docs/runbooks/install.md` §12.6) and criterion-2's reply
long-task budget to 300 ms on 2026-12-26T17:00Z (measured worst 294 ms prose /
278 ms fence): `docs/benchmarks/p1-first-route.json` is re-measured at pin
`bd3e2cac` with limits 60 / 3,500,000 B / 1,200,000 B / 12,000 ms / 15,500 ms
/ 300 ms, and ODL-1088 owns re-tightening both.

### Release 2026.12.26-1 — the vision guard pin (ODL-931413f9, card `t_931413f9`)

Cut 26 December 2026 at 21:12:00Z on fork head commit
`eb1bc390c3882b63c3059910f2ef18a4f9c8c024` (branch `odile/v1.0.6`, parent
`bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a`): `agent/auxiliary_client.py`'s
vision branch raises `AuxiliaryClientUnavailable` for an explicit provider that
yields no client instead of walking the auto vision backends (openrouter, nous,
deepinfra); a configured `auxiliary.vision.fallback_chain` is honoured and
`provider: auto` keeps the auto walk (`tests/agent/test_auxiliary_vision_no_auto_fallback.py`,
5 passed; V1b `tests/test_vision_no_auto_fallback.py` red at the pre-guard pin
`8c27bbbb…`, green here). Fresh-root sim 28/28 at the pin (run 2 launcher line
`Hermes Agent v1.0.6+46.geb1bc39 (2026.9.24) · upstream 774a456f · local
eb1bc390 (+12851 carried commits)`). The Webapp build is byte-identical to
2026.12.25-1 (`a03caef6…` source / `9f643136…` plain output), so no
`webapp.tar.gz` is carried. Artifacts: installer
`a7b9bfb0ad5074a05c7963a6cf94dc1b0bf62d3d03e66a67290c726c4cd72247` (1,905,328 B),
manifest `b809ec3157111b977a6b5fc6ce1f2e689be3138ca466600268b7374a12757cee`
(51,748 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f`
(875,921 B), `release.json` `756945f3c47ae69e80d8a73263381ef34d4adba4d4630f47abfb5a75d16f5522`
(1,941 B), pin `2cfff1e8deb06ce39e2a65a8d92f2152b97b8f3140676e5efc826e55f2ca2e8e`
(3,775 B). The verifier bundle is
`1db4713ae6efa429f27ab414ede48dcc1dcf66bd3231a504feccfd5102a94f3e` (20,741 B);
§4.4's line above checks it. Committed, not deployed: the live demo tenant
stays on `2026.12.25-1` until ODL-1084 cuts and moves the tenant onto the
guarded pin with the `near-e2ee` plugin.

### Release 2026.12.26-4 — slim dashboard first route under the phone budget (ODL-1088, card `t_a76e05e7`)

The tenant Hermes pin on `odile/v1.0.6` advances from fork head commit
`667e05b4a643a190d175a24a9d6bffb1c129accf` (the card's brand round, release
`2026.12.26-3`) to fork head commit `d654ed7cc60942cda64b76f2de542096498b9bdb`,
which adds the session-resume fix (the chat entry's lazy MarkdownRow component
is stored as a state value, not passed bare to the state setter) on top of the
brand round's eight Must fixes on the slim dashboard first route: the Odile
wordmark and one h1, 44 px targets, 'Ask Odile' as both visible hint and
accessible name, a full-width phone drawer with its own close control, Escape
and a focus trap, every nav row routed to the workspace entry's own path, the
phone handoff hidden at <=1023, the unused vendor font preloads dropped, and
`sessionIdFromHash` stripping leading slashes so a pinned session row resumes
its seed. The dashboard is still the first screen (sidebar, Chats, the pinned
`Start here — Odile demo` session), the signed-in landing at 1440 and 390
passes `check_demo_public.py` (76 passed, 0 failed), and the pinned session
row opens the 28-message seed (32 rendered transcript rows). Fresh-root sim
28/28 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent
v1.0.6+49.gd654ed7 (2026.9.24) · upstream 774a456f · local d654ed7c (+12854
carried commits)`). The Webapp build moves (source `b89ab442…`, plain output
`e438467a…`), so `webapp.tar.gz` is carried:
`36d1d11ca7a85f5d63e9b91f1c341de2ae725e37cb96b872dd9c8d0d13756aca`
(18,406,090 B). Artifacts: installer
`986fe25e882f4161a4bdfeabe0fc5f8c5e07707eb4017473f0616ebeb396faa2`
(1,906,615 B), manifest
`c0366210106e420cb2b1afd451ad4c9cde4a885175654a6393bfec8ffddd6239`
(51,748 B), `skills.tar.gz`
`3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B),
`release.json` `385950d089f214608181a2e51480192467b852757349a2269ed2eb75fcf5f794`
(2,761 B), pin `72a920d9034b0cc3f8c5dd514b192d4ee7137912f69f1885ff7b65b4e58e3278`
(3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures
verifying. The verifier bundle is
`91a9b987acc6be09015b4f74c2fd3250cd84d23fcd9eb5f43a94d8953ddae31e` (20,741 B);
§4.4's line above checks it. The tenant-served merged image build at the pin
measures 6 unique `/assets/*`, 169,393 B transfer, `html_entry` gzip -9
101,888 B, composer p50 463 ms warm at 4× CPU / 1,108 ms cold Fast-3G,
first-message reply main-thread task 65 ms worst prose / 64 ms worst fence; the
P1 limits are restored to 60 assets / 1,200,000 B transfer / 1,200,000 B entry
gzip-9 / 1,000 ms warm / 5,000 ms cold / 200 ms reply long task, superseding
the Product Lead's 2026-12-25 and 2026-12-26 re-cuts.

### Release 2026.12.27-1 — the tenant on `near-e2ee` (ODL-1084, card `t_1e18f105`)

Cut 27 December 2026 at 18:32:00Z. The Hermes commit pin is unchanged at
commit `d654ed7cc60942cda64b76f2de542096498b9bdb` (branch `odile/v1.0.6`). The
signed installer embeds
`plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` with
sha256 pins, writes them to
`$HERMES_HOME/plugins/model-providers/near-e2ee/` and installs
`nearai-inference-sdk==0.5.0` into the Hermes dependency venv named by
`installs/<key>/facts.json`; the tenant config names `model.provider: near-e2ee`
with the pinned model, carries no `custom_providers` plaintext route, pins all
19 auxiliary tasks to `near-e2ee` with `transient_retries: 0` and no
`auxiliary.*.base_url`; the plugin manifest declares `python_runtime: external`
so Hermes's plugin manager leaves the installer-managed SDK alone.
`HERMES_INSTALL_SHA256` re-pins to the live install script's sha256
3ed57075cda8a8301b3f39347852db0dbaad6fdd9c2f3c92c8719fd7b93cb084 (74,213 B;
output rendering only). Fresh-root sim 28/28 (run 2 `tenant: same`, 0 writes).
Artifacts: installer
`c9cfeb0940bf89923ee4a74b6fdef3e67ac65b3637f38b2c3691e4cb54f4bb40`
(1,963,642 B), manifest
`362368bcd59a93fa4e82c1cc18c628f742ffac3e9de55cc23938c0446ae999d2`
(52,787 B), `skills.tar.gz`
`3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B),
`webapp.tar.gz` `36d1d11ca7a85f5d63e9b91f1c341de2ae725e37cb96b872dd9c8d0d13756aca`
(18,406,090 B, unchanged), `release.json`
`68b2c3fda387475eb16ee9ae6063860398445854e0764457f3b81f733263d179` (3,059 B),
pin `0dbdcb893827eca822db4e7d4e4fa84408468aa89f4c7c5eb2946555276ef5bb`
(3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures
verifying. The verifier bundle is
`b89f643b05bb87f1e9841ab653ee41c8d57d5d425dc450bcb910de1308e0e86d` (20,745 B);
§4.4's line above checks it. Bench probe on the fresh-root tenant
(`docs/ops/evidence/ODL-1084/README.md`): a streaming chat turn answered
`bench-e2ee-ok` with outer request keys exactly `encrypted_request` / `model` /
`stream` and a `provider_tee` receipt; the auxiliary vision lane resolved
`near-e2ee` (`NearE2eeClient`) and its image request was E2EE with a
`provider_tee` receipt; a non-allowlisted model and an audio transcription
request were refused with zero HTTP requests; the fresh tenant signs in with
the unchanged 302/401/200 gate.

**Re-cut, 27 December 2026 (`t_151ba55a`, the ODL-1084 follow-up).** The same release id `2026.12.27-1` was re-cut at `2026-12-27T20:35:44Z` for the tenant clock guard: the image carries `systemd-timesyncd` from the pinned Debian 13 snapshot (`deploy/image/timesyncd.conf`; NTP `time.cloudflare.com`, `0.debian.pool.ntp.org`, `1.debian.pool.ntp.org`; unit enabled) and the signed installer checks the clock before the smoke turn against SNTP, or the seed origin's HTTP `Date` when NTP is unreachable, refusing outside -0.25 s to +3.0 s naming the clock and stepping a root install to +0.5 s ahead when behind or outside tolerance (`docs/runbooks/install.md` §4c). The fresh-root sim (`installer/sim_tenant.py --root /var/tmp/odile-t_151ba55a/sim --user odile151 --port 9197 --seed-port 8095 --reset --apply`) passed 30/30 (run 2 `tenant: same`, 0 writes) and its smoke turn logged `signature_kind=provider_tee`; a 3.86 s-behind process clock failed the near-e2ee SDK check with `gpu.jwt_verification_failed: not_yet_valid`, the installer stepped it to +0.5 s ahead and the smoke turn then verified, while the unprivileged installer refused a +120 s reference naming the clock (119.61 s behind). Artifacts now: installer `ce5ff90b2ed99d64af010421d9ae39afe3c4edaf065b7fc5452f57fb1b858fda` (1,975,976 B), manifest `74bfcad036438cc2fd718a5e1ef17c48ccf4bca9456bfee8e8021a1505adea4e` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `release.json` `ef15919633d635d2a50ad13a064b2c91dfff43e9478458bade07da0864f6b757` (3,329 B), pin `bd567d9c7550a8fb7c450af8a141ff25d52f3ebad710ac0858b9c60414ad5a4f` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is now `7170a06e1b421c04592ea0ecacd3de6f9cfeced5b3c4b8221defd33308ba8275` (20,741 B); §4.4's line above checks it. No approved sentence moved; `web/` is untouched.

**Re-cut, 28 December 2026 (`t_10376590`).** The same release id `2026.12.27-1` was re-cut at `2026-12-28T06:55:44Z` for the fresh-tenant `/first-visit` 500: the signed installer runs `backup.py init` after `/etc/odile/repo-key`, the first-visit unit writes `/var/cache/odile`, and `scripts/backup.py`'s rekey names a missing repository (exit 3). Artifacts now: installer `c859b28500f5090f36d6d99570c44d5775f4f99c6cdb1adb04746f7027733c5e` (1,983,640 B), manifest `a0c6cc110a4ba7531041b455c371241f37e49db6196e36fd4ebd1d9f13eb4af5` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `release.json` `07f87c9b1fe3a09a7ed4e2f69f5856ecced1153892a9551227a0afc830785814` (2,402 B), pin `e9e5cec2eaecbc9db948c90e932fae26fd75936abe0eb8f6bf59ded3a8acac30` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is now `cbc8e1bec2be102f69d8537fdc4f773c0b054dae8c95e7e07b44afb9b9365e88` (20,746 B); §4.4's line above checks it. No approved sentence moved; `web/` is untouched.

**Release `2026.12.29-1` — all NEAR E2EE chat models, the picker closed to the set (ODL-1105, card `t_454c9d18`).**
Cut 29 December 2026 at 07:10:00Z on fork head commit `397119fc446731dd373fb509db932a5ddfdfc4c1` (branch `odile/v1.0.6`, parent commit `d654ed7cc60942cda64b76f2de542096498b9bdb`): `ProviderProfile` gains `fixed_catalog: bool = False`; `near-e2ee` declares it true when the installed class carries the field. `GET /api/model/options?include_unconfigured=1` now answers **1 row** (`near-e2ee`, `fixed_catalog: true`, 11 models), the model picker and the model-visibility dialog hide "Add provider" / "Add custom model…" and the typed-id row, and `POST /api/model/set` (main and auxiliary) and `switch_model` refuse another provider or any id outside the provider's resolved model list. The `near-e2ee` plugin's label is "NEAR AI (E2EE)"; its 11-id measured seed plus catalog-derived eligibility (`fetch_models` over NEAR's public `/v1/model/list?limit=100`, predicate `vllm` + `attestationSupported` + `isReady is not False` + text out/in with input ⊆ {text, image} + non-empty `supportedFeatures`, canonical id; `None` on failure; in-memory last-known-good, no new disk file) is the allowed set, and `_validate_model` refuses an ineligible id before the SDK is constructed. `templates/config.yaml` gains the eighth managed block `nous: guest: false`. Fresh-root sim 30/30 at the pin (run 2 `tenant: same`, 0 writes; launcher line `Hermes Agent v1.0.6+50.g397119f (2026.9.24) · upstream 774a456f · local 397119fc (+12855 carried commits)`). Artifacts: installer `709d320af81e7948263101beb0ca87039e262f24859e1499095d9887fded83be` (1,993,907 B), manifest `56d3d34d6be9991e6cbd64cb270de7aeadfd9750135ef2d74a15232a5b755184` (52,787 B; rows differ from `2026.12.27-1` in `generated_at`, `installer_sha256`, `hermes.commit`, `hermes.install_script_sha256`, the Webapp source/output hashes and `httpcore2`/`httpx2` 2.18.4 / `regex` 2026.12.31), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B), `release.json` `2e2528c4df65ba9c222fb7773ef601897d9a102e4fb836f0b9a68df53303e8d0` (2,647 B), pin `8ebc23e07d0cdde6a38e3d4d33e75b340e35fb2c84e7098450d8232bc1f329ab` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `2003fdb5b40b46a7d2ed95a53929fc51b4aefa866b1add6aec623a8c614163ae` (20,739 B); §4.4's line above checks it. The demo tenant was moved in place (`odile-update apply --yes`: hermes checkout `d654ed7c…` → `397119fc…`, webapp `e438467a…` → `c53526f3…`, records write); `/etc/odile/release.json` now names `2026.12.29-1`, the signed installer re-run wrote the new plugin tree and `nous: guest: false`, `GET https://demo.odile.fyi/api/model/options?include_unconfigured=1` answers 1 row / 11 models, `/attestation` still reports the boot release `2026.12.24-2` and measurement `208b3c8d…`, and `./odile-verify https://demo.odile.fyi --expect 208b3c8d…` prints PASS. `docs/benchmarks/p1-first-route.json` is re-measured at the pin: 6 unique `/assets/*`, 157,313 B transfer, `html_entry` gzip -9 101,880 B, composer p50 512 ms warm / 1,110 ms cold, reply worst 92 ms prose / 57 ms fence. No approved sentence moved; `web/` is untouched.

**Re-cut, 29 December 2026 (ODL-1115, card `t_97f7ac4d`).** Release `2026.12.29-1` was re-cut at `2026-12-29T22:27:27Z` for the password reveal on `/register`, `/forgot`, `/account` and `/first-visit`: one quiet text button per password field, the first-party `/reveal.js` served by `app.py` and `installer/first_visit.py`, the `.quiet.reveal:hover,.quiet.reveal:active` override in `web/odile.css` keeping the quiet control unfilled on hover and active against the base button hover rule, and each password page's CSP gains `script-src 'self'` while script-free pages keep none. Artifacts now: installer `ad5e49815c1b562b3fc5e5d423fc50ebc3563c1ee6514c690da24c4395188f56` (2,000,149 B), manifest `e5f9ca807395d2902b3cea24106b91d3770ac37b531e9a91d8d4635001f0673a` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release.json` `8e1a86a8e63335f24ffc16366094031e2ee02e640c26c9d419a0331393331c75` (2,237 B), pin `a40ec4e1f1d07b8e8ae19e8bab1470ed530a326ea6aa4e8dddb33ebb56df5976` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `93471c491addb37dd0fc4dd9e4bbee87c3a3cb9bd9ec522db7796402fcd32090` (20,746 B); §4.4's line above checks it. No approved sentence moved.

**Re-cut, 29 December 2026 (ODL-1115 follow-up, card `t_fd8b4275`).** Release `2026.12.29-1` was re-cut at `2026-12-29T23:31:54Z` for the hover-selector repair on the ODL-1115 password reveal: the base filled-button hover/active rule in `web/odile.css` now skips `button.quiet` and `button.secondary` (`button:not(:disabled):not(.quiet):not(.secondary):hover` and `:active`), so the quiet reveal and the account page's secondary controls keep their own `BRAND.md` §Component states hover rows (quiet: underline `--ink`, no fill; secondary: `rgba(28,24,19,.05)` fill, border `--ink`, label `--ink`) and the `.quiet.reveal:hover,.quiet.reveal:active` declaration stays as the reveal's own rule. Artifacts now: installer `36a75b3f44f184b43f763b3607ab9bb7b1476756950f140bd5b255813653ce2c` (2,000,550 B), manifest `1b0eada0c292b1a2d10514bf09d90addcdb6cf29fb03f2b9b676ff29f5858b37` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release.json` `3dde5e9cb962ebbbe60d4af6d494b453b119947bde9f26ea5ed2e784dc407ffb` (2,295 B), pin `e96ab9d2acee14fa4bf1d3912a8c62333c214d041026863b741fccdd45afb64e` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `075940f6d590c732d9c5959159fe0fe8f5fdce0f402a77aa5b5d331660640760` (20,741 B); §4.4's line above checks it. No approved sentence moved.

**Re-cut, 30 December 2026 (ODL-1119, card `t_72c03d71`).** Release `2026.12.29-1` was re-cut at `2026-12-30T12:53:17Z` for two fixes: a fresh tenant whose seed carries no backup pair now fails loudly at install (`installer/odile_install.py`'s `ensure_backup_repo` raises `SystemExit` naming the missing SFTP key path and that the seed carries no backup pair when the repository is `sftp:` and the transport key is absent; the dry run still prints `would init` and a rebuild still skips), and `scripts/backup.py`'s `command_rekey` classifies a restic probe failure as `WrongPassword` (exit 12, `no key opens the repository`) only when restic exited 12 or the combined stderr+stdout carries `wrong password` or `no key found`, otherwise as `Missing` (exit 3) naming the repository and the failure's last output line, so `/first-visit` answers 500 `The backup was not keyed. Try again.` on an unreachable repository and still answers 500 `That recovery code does not open this backup.` for a genuine wrong key. `installer/embed_backup.py` re-embedded `scripts/backup.py` (sha256 `209a7700dfd6b0e2b2171caea843f1629f9be3d259cc12d5078f40f486a2e526`, 71,591 B). Artifacts now: installer `5ee1e47f15d60826140e77fddf97db14dd418731c60868e9750f47f0f518b6ad` (2,002,328 B), manifest `cc5d8a47ef780a22eeed88d25df568b4daf26ca8319a8f8b3447a1f25eff64f2` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release.json` `f09ee822ad400e4af01715658bd41e2f804d5675da3f88149dbafcd0310919dc` (2,928 B), pin `fde3974014b18332da08b01001f1815bbd4168730dfe7c4dfbd2a7f9d565006f` (3,775 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `80d5d74cdd3e17ed496007ff8c6d1e13ffad401129af22e47075182c443ae8e9` (20,744 B); §4.4's line above checks it. No approved sentence moved.

**Pin addition, 30 December 2026 (ODL-1120, card `t_a5e47033`).** `odile-verify.pin` gains `releases["2026.12.29-1"]` (§The 2026.12.29-1 release pin (30 December 2026)) — the release the tree currently provisions (`release/release.json` `f09ee822…`), with the Servury 2026.11.1 loose artifacts the UKI is built from, `vcpu_counts [1]`, `inputs` the 2026.11.1 rows and `release_json_sha256` `f09ee822ad400e4af01715658bd41e2f804d5675da3f88149dbafcd0310919dc`; the three existing entries are byte-identical and `odile-verify`, `tools/snp_report.py` and the pin policy are unchanged. `odilectl/recycle.py::unpinned_boot_release` warns once at build time when the pin's `releases` lacks the release just built. The pin is one of the five reviewed files in the archive, so the verifier bundle is now `593132be624545546ccd2d744fab03f3a313db155e457c92a1fc3533ef489172` (20,773 B); §4.4's line above checks it. No approved sentence moved; the live bench leg was not run because the bench's Nano machine is held by the ODL-1117 cold-walk tenant.

**Re-cut, 31 December 2026 (ODL-1123, card `t_c66f2f51`).** Release `2026.12.29-1` was re-cut at `2026-12-31T07:16:00Z` for the fresh-tenant install window measured on `fleet-rowan-45` (`/verify` 200 at 04:27:31Z, `/first-visit` POST at 04:27:57Z 500 `The backup was not keyed. Try again.`, installer wrote `/etc/odile/repo-key` and ran `backup.py init` 47 s later, `tenant: provisioned` at 04:28:48Z): `installer/odile_install.py` writes `/etc/odile/provisioned.json` after `ensure_repo_key` and `ensure_backup_repo`, `installer/first_visit.py` gates GET and POST `/first-visit` on that marker beside `repo-key` and answers a retryable 503 still-finishing page with a `Try again` control, and `verify/verify.py` answers 503 on `/verify` and `/` until the marker exists (the gate is opt-in via `--provisioned-file`; the tenant `odile-verify.service` unit in `VERIFY_UNIT_TEMPLATE` and `deploy/image/odile-verify.service` passes `/etc/odile/provisioned.json`, so a fresh tenant stays 503 while a host whose unit omits the flag — the demo host — keeps 200) so the recycle wait and the account queue's readiness probe cannot record `provision_state = ready` before the installer ends. `installer/embed_first_visit.py` re-embedded `installer/first_visit.py` (sha256 `80e83f56e9e07e9322c90fec98fb55dc199992e155f1fb67d21199f2a86cf297`, 139,811 B) and `installer/embed_verify.py` re-embedded `verify/verify.py` (sha256 `ec73e7bb9f3a6e51a1fd8e1adfd0e5b63bd4412bf85f0c0ea62c7e0a550eae27`, 69,107 B); the pin's `releases["2026.12.29-1"].release_json_sha256` follows the new document. Artifacts now: installer `ea98b8c8bf79b13e374ffbc08c350027131d8f6a29d482b6c6eb5029884f3baa` (2,012,338 B; `--self-test` PASS; `--verify-signature` OK), manifest `3e8d5fd717694c9b252085aa0a6d5186f195deaff12c3a9c7a0437355ea0eb63` (52,787 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `847fa01b6a7207b500ef0f73d09ef10ffb1fad669c7ff32b6fe0f60f1b22314c` (2,916 B) and pin `939a4c285e861133795564496b1d3592d5638a7a0f5f73aa3019518dc5440df1` (4,878 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `151242f3b59ebc6f87ce75755197046f920c8c101424dc4a5c2e0fecbdd9c661` (20,821 B); §4.4's line above checks it. No approved sentence moved; `web/` and `templates/` are untouched.

**Re-cut, 2 January 2027 (ODL-1131, card `t_31671142`).** Release `2026.12.29-1` was re-cut at `2027-01-02T18:45:00Z` for the `nearai-inference-sdk==0.6.0` move of the `near-e2ee` model-provider plugin: the plugin's `SDK_VERSION` gate is `"0.6.0"`, `plugin.yaml` declares `nearai-inference-sdk==0.6.0`, the signed installer's `NEAR_SDK_VERSION` is `"0.6.0"` and `NEAR_E2EE_PLUGIN_FILES` re-embeds `plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` byte-for-byte with sha256 pins, `deploy/image/install-stack.sh` installs 0.6.0, and the SDK is still constructed with `signing_algo="ed25519"` and no `pq` extra. Fresh-root sim 30/30 at the pin (run 2 `tenant: same`, 0 writes); the fresh-root manifest names `nearai-inference-sdk==0.6.0` in `hermes.python_packages`; a real streaming turn through `near-e2ee` returned a `provider_tee` receipt with outer request keys exactly `encrypted_request` / `model` / `stream` and a refusal emitted no assistant text. Artifacts now: installer `a3706251412f29a9858c0e44ce6af0a1c795c72ea7a2b309067636ac5e9efa5d` (2,012,328 B; `--self-test` PASS; `--verify-signature` OK; one-byte edit `b6cbba08364825f75489c32f1a424d008dee7a293032cccae9986b062e73972b` at 2,012,329 B prints `signature: BAD`, exit 3), manifest `00bfb6d44dcd30498c9088434efc712c4c77d6a13c99557ddc1ffda40090ef1b` (52,785 B), `skills.tar.gz` `3baac82a9c1c079db302e3acc92b859dc8781ebb7b1337324699a7ace230e63f` (875,921 B, unchanged), `webapp.tar.gz` `5fb7337ccca01156262c4fe990012b7d748e707784974e3f0070a2033c518499` (18,404,194 B, unchanged), `release/release.json` `885f31f9180e4a255ca31990fda0f1a212e0e14ad695f1cb4ca5eeb9960c2669` (2,567 B) and pin `c4acdab532f286a43310613992eeb8cc36428373cfc7fb1ea8f124223102c9c4` (4,878 B); `tools/recut_release.py --check` is rc=0 with the four signatures verifying. The verifier bundle is `886eb975d19d1506c1b64c24b2bea040d64c606b40ae44028ce3adfce29d4f47` (20,820 B); §4.4's line above checks it. No approved sentence moved; `web/` and `templates/` are untouched.
