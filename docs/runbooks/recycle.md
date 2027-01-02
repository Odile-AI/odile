# Recycle a freed machine — the three writes

**What this covers.** A machine that comes back from a previous owner (or a
bench box that has to be rebuilt to a published pair). The measured cost is
**three writes, not one call**: a reinstall, a boot image, then a disk image —
and the first boot is the machine's own step. The reinstall has an API verb and
no image parameters; the disk image has **no** API verb at all.

Measured on `<server:ukitest>` (`168020b4`, Blackbox Core, account
`lkbxu6i9`) on 2026-11-19 for this card, on 2026-11-17 for the spike. The
spike is `docs/product/SPIKE-servury-reinstall.md`; this runbook is the
procedure that came out of it and the one open shape it left (§3).

**Never here:** HQ (`<server:hq>`) and any tenant. The destructive verb reads
`/root/.odile/servury_uki_server_id` strictly — it must name **exactly one**
id, and the tool refuses a list of two rather than guess. That was measured on
this host: the file named the bench and the live tenant, and the reinstall
refused until the file named one id (`--reinstall --server 168020b4` → "the
allow-list … names 2 ids … fenced to exactly one").

## 1. The fence

`tools/servury_panel.py --reinstall` (and `--recycle`, which uses it) is
fenced harder than the image writes, because it is the one write that replaces
a tenant's disk and its measured boot image without the user:

1. **One id, exact match.** The allow-list must name exactly one id and
   `--server` must equal it. No prefix, no case folding, and `--allow-server`
   is refused for this verb.
2. **`ERASE` is a constant.** The tool types it; it is not an argument. The
   tool also refuses to POST unless the page still carries the button labelled
   **"Erase and reinstall"**, so a vendor rename fails loudly instead of
   erasing the wrong form.
3. **The field, not the path, is the fence.** The form posts to
   `/manage/<id>/danger/`, whose path names no forbidden verb; the destroy form
   sits in the same block with `action=delete` and the literal `DELETE`.
   `post()` therefore refuses `action=reinstall` everywhere except the verb that
   owns it, and never permits `action=delete`.
4. **No defaults on the build-time fields.** `--os`, `--want-snp`,
   `--want-fde` and `--want-measured` are required. The vendor's rule is "what
   you do not send is off", so an omitted `--want-measured` would silently
   build an unmeasured machine.
5. **The key comes from a file.** `--ssh-key-file`, never argv (argv is
   world-readable). Whatever is in the box becomes the whole `authorized_keys`
   of the new install, so a machine recycled for tenant B is given tenant B's
   key here.
6. **The line comes first.** An audit line is written before the POST with the
   pre-write `os`, the three flags, the key's comment and the boot/disk pair
   the write is about to lose. Both image fields live on the machine's own
   storage and the reinstall clears them.
7. **Two flags.** `--apply` alone is a dry run; `--confirm` says the disk's
   contents are gone.
8. **The fence holds before the composite's first write.** `--recycle` runs
   rule 1 at the top, before it arms the console log — arming the console is a
   POST too, and a `--recycle` naming a widened allow-list must post nothing
   at all. (Measured 2026-11-19 with the file naming both the bench and the
   tenant: `--recycle --server 168020b4 --apply --confirm` → exit 2, no POST,
   no audit line — and the same for the tenant's own id, which a mistyped
   `--server` would have aimed at.)

## 2. The sequence

### 2.0 Build and publish the one UKI artefact

The target shape is **one UKI per release with an empty `.cmdline`**; the
per-machine line travels in the panel's command-line field (ADR-001 §4). The
published `f7bc0ceb…` (the UKI **t_c1e0f336** built) and `90e97a0f…` UKIs carry
a **baked** line, which is a different — and older — shape.

```sh
# from the shipped bytes: same kernel, same initramfs, same .uname/.osrel,
# only the .cmdline is absent
objcopy -O binary --only-section=.linux  <published>.efi linux.bin
objcopy -O binary --only-section=.initrd <published>.efi initrd.bin
objcopy -O binary --only-section=.uname  <published>.efi uname.bin
objcopy -O binary --only-section=.osrel  <published>.efi osrel.bin
/usr/bin/python3 /usr/lib/systemd/ukify build \
    --linux linux.bin --initrd initrd.bin --cmdline '' \
    --uname "$(cat uname.bin)" --os-release @osrel.bin \
    --secureboot-private-key /root/.odile/image-signing.key \
    --secureboot-certificate deploy/image/odile-image-signing.crt \
    --output odile-tenant-empty-cmdline.efi
sbverify --cert deploy/image/odile-image-signing.crt odile-tenant-empty-cmdline.efi
./tools/publish_uki.py --uki odile-tenant-empty-cmdline.efi
```

Two **unsigned** builds from the same inputs are byte-identical (`cmp` them if
you need the reproducibility check); the signature is the only thing that moves
the bytes, because sbsign stamps a signing time into the PKCS#7. The empty
`.cmdline` is absent from `ukify inspect` entirely, which is the check to look
for.

The per-machine line is the boot line the disk image expects — `root=`,
`console=`, `ip=`, `bb.host`, `bb.iid`, `bb.ip4`, `bb.gw4`, `bb.ip6`,
`bb.gw6`, `bb.dns`, `bb.key`, `seal_id`, `odile.token`, `odile.seed_url`,
`odile.public_url` — with `bb.key` the base64 of the key's
`ssh-ed25519 AAAA… comment` form and `odile.token` a fresh per-machine token
(§2.1). Keep it in a file and pass `--cmdline-file`.

### 2.1 Arm the seed token for the first boot

The reinstall wipes the disk, so the first boot re-presents the token from
the line. A baked line re-presents the **same** token, and if the ledger has
no row for it the boot stops `fail-closed: seed token unknown` (the
`404 unknown_token` row of `docs/runbooks/seed.md`; §6a's `UPDATE` is a no-op
on an absent row). The shape that scales is a **fresh token per machine**:

```sh
ODILE_DB=/var/lib/odile-test/waitlist.db /usr/bin/python3 seed/seed.py \
    token issue --tenant <slug> --instance <server-id> --ttl-hours 24
# add `--instance <id>` when the tenant row's server_id is not the machine
```

The plaintext is printed once and goes into the line; only its SHA-256 is
stored. Arm it **before** the disk write. Measured 2026-11-19: the row's
`used_at` was stamped by the first boot at 16:50:47Z, 24 seconds after the
disk write started.

### 2.2 The three writes, as one command

```sh
./tools/servury_panel.py --recycle --server <id> \
    --os debian13 --want-snp --want-fde --want-measured \
    --ssh-key-file /root/.odile/keys/odile-uki-test.pub \
    --boot-url https://odile.fyi/releases/uki/<digest>.efi --boot-sha256 <digest> \
    --cmdline-file line.txt \
    --disk-url https://odile.fyi/releases/disks/<digest>.raw --disk-sha256 <digest> \
    --format raw --apply --confirm --wait 420 --interval 10
```

It arms the console log first (the first boot's transcript cannot be recovered
after the fact), **after** the one-id fence (§1 rule 8), then reinstall → boot
image → disk image, in the vendor's order. The disk write **starts the machine
itself**. Without `--apply --confirm` the same command is a dry run and prints
every field it would post, including the pair it would lose.

The line comes from `--cmdline-file` only: `--recycle` refuses `--cmdline`
(exit 2, before the fence and the console), because argv is world-readable in
`ps` and the line carries the per-machine seed token.

**The disk write clears the boot-image field**, measured twice on this box on
2026-11-20 (`t_556631d6`; `t_6d956aee` earlier), so the command does not end at
the disk write's submission. It waits for the panel's own `Written <UTC>` stamp
in the Disk image section — the POST returns a minute or two before the image is
on the disk, so a read straight after it is a pre-write read — then reads
`?action=boot-image&id=<id>` back from the API with the account's key
(`--key-file`, default `/root/.odile/servury_reseller_key_lkbxu6i9`; the run
refuses before the reinstall without one, or with an empty file) and:

* when `next_start` is `custom` with the same URL, SHA-256 and line, writes
  nothing and restarts nothing — it prints `the field survived the write (no
  re-attach)`;
* otherwise it attaches the same pair and per-machine line again, reads the
  field back to prove it stuck, and presses **restart** — the disk write already
  started the machine, so only the next start has to be the requested UKI.

The run's last line names the pair the next start will use. A disk write that
reports no new `Written` stamp in `--wait` seconds fails (exit 1) as unfinished,
and a re-attach that does not read back as `custom` fails too: neither is
printed as success. A read-back that errors — a panel fetch failure, or a page
instead of the API's JSON — also exits 1 with a sentence, never a traceback.

If the wait for `Running` ends the command (the machine is still `reinstalling`
at `--wait`), the erase has already happened and the boot/disk fields are
cleared: re-run the same command. The second run's rule-(e) line legitimately
reads `boot=none disk=none` — the first run's line is the one that carries the
pair. Measured 2026-11-19: the next command came 4 m 08 s (248 s) after the
first attempt's erase, shorter than the 300 s default, so that run **did not
end by its own timeout** — it was interrupted after the erase had been
submitted. Its stdout was not kept, so its `--wait` is not on record; the
re-run carried `--wait 420` and reached `running` in 63 s.

Measured 2026-11-19 on `<server:ukitest>`: reinstall POST → `Running` 63 s;
boot-image attach (115 MB download + hash) 10 s; disk write submitted, the
machine stops, writes and starts. The spike measured 1 m 32 s and 6 s and
77 s for the same three steps on the same class of box; treat the ones digit
as "a minute or so", the order as the contract.

**The same read-back by hand, when the command was not the one that ran.**
Measured 2026-11-20 on the same box (`t_556631d6`): the reinstall reported
`Running` at 32 s, the attach printed its success, the disk write completed at
10:36:14Z — and `?action=boot-image` then answered `next_start: release` with
`image: null`. The machine had already started on the Servury release against
the new disk and sat at its unlock prompt (`Please unlock disk root_crypt`).
The recovery is the ordinary attach, with the same URL, SHA-256 and per-machine
line, then a restart:

```sh
./tools/servury_panel.py --set-boot-image --server <id> \
    --url https://odile.fyi/releases/uki/<digest>.efi --sha256 <digest> \
    --cmdline "$(cat line.txt)" --apply --confirm
./tools/servury_panel.py --power --server <id> --action restart
```

(that verb takes `--cmdline`, not `--cmdline-file`, unlike `--recycle`).
Read the boot image back from the API before the restart: the pair must be
`next_start: custom` with the line in `image.cmdline`. The console log is a
ring buffer: once the transcript passes ~64 KiB, `--console --action read` (and
`?action=serial`) return the newest ~64 KiB, so a fresh boot is recognisable by
the kernel's first line, not by an offset.

### 2.3 The first boot — the machine's own evidence

Poll the console until the boot prints its own measurement, then read the
machine:

```sh
./tools/servury_panel.py --console --server <id> --action read > console.txt
ssh -i /root/.odile/keys/odile-uki-test root@<address> \
    'cat /run/blackbox/attest.json; cat /etc/odile/boot-record.json; cat /proc/cmdline'
```

Three things must be true, and they are the evidence — not the panel's
"submitted":

* `/proc/cmdline` is **byte-identical** to the line you passed
  (`sha256(cmdline.strip())` equals the boot record's `cmdline_sha256`);
* the boot record's `measurement` equals `sev-snp-measure` over the **served**
  UKI bytes with the same line (§3);
* the seal was re-provisioned to the new chip: the console carries
  `bb-sealed-unlock: … the first-boot bootstrap key (the blob is not sealed to
  this chip yet)` and `bb-sealed-provision: sealed … ; shredded the
  first-boot bootstrap key`.

Note that root SSH on this image works only after
`odile-release-setup.service` has written the verify surface (the measured boot
key line in `/root/.ssh/authorized_keys`); a `Permission denied (publickey)`
a minute earlier is that step not having run yet, not a bad key.

### 2.4 The build-time pin warning — an unpinned boot release (ODL-1120, 30 December 2026)

`odilectl/recycle.py`'s `recycle()` builds the pair from the tree it runs from
and bakes that tree's `release/release.json` id into the measured line's
`bb.release=`. `odile-verify` selects `releases[<id>]` by the served
document's `release`, so a tenant built at a release `odile-verify.pin`'s
`releases` map does not carry fails its verify run at the `release` row —
`release not pinned: <id>` — until the entry is added
(`docs/runbooks/verify.md` §The 2026.12.29-1 release pin (30 December 2026)).
The first machine at a new release has to exist to be measured, so the recycle
does not refuse the build: after `build_pair`, `recycle()` calls
`unpinned_boot_release(config, release)` (pin path from
`config.path_value("release_pin", DEFAULT_PIN)`) and prints its line once
through `out(...)`:

* the pin names `release` in `releases` → no line;
* missing → one line naming the release id, `odile-verify.pin`'s `releases`
  and `release not pinned`, pointing at the runbook step above;
* unreadable pin → one line naming the path and that the entry cannot be
  checked.

The step it points at is the verify runbook's: add `releases["<id>"]` to
`odile-verify.pin` (key = the release id the machine reports, `artifacts` the
loose artifacts the UKI is built from, `vcpu_counts` the plans actually
measured, `release_json_sha256` = the pin's `provision_release_sha256`), then
the tenant's `./odile-verify --expect <measurement>` run passes; `--expect`
stays required for a tenant run.

### 2.5 The `/verify` wait bound — 1800 s (ODL-1121, 31 December 2026)

`odilectl.recycle._wait_verify` polls `https://<slug>.<zone>/verify` every
15 s (`VERIFY_INTERVAL_SECONDS`) and raises
`verify: <url> did not answer 200 within <bound>s` at the deadline. The bound
`VERIFY_TIMEOUT_SECONDS` is **1800 s (30 min)**, raised from 900 s on
31 December 2026 after a fresh bench draw outlived the old bound. Measured
that day for `fleet-rowan-45`:

* `_wait_verify` began at ~04:11:00Z, after the panel step returned at
  04:10:59Z;
* the guest booted at **04:12:12Z**;
* `/verify` answered **200 at 04:27:31Z** — **990 s** after the wait began —
  while the old 900 s bound had already raised at **04:26:05Z** (`verify:
  https://fleet-rowan-45.test.odile.fyi/verify did not answer 200 within
  900s`), 78 s before the installer ended;
* the guest installer ran **14m49s** (console: `elapsed 14m 49s`,
  `tenant: provisioned`) and ended at **04:28:48Z**.

The bound is the wait's own timer; the 420 s panel wait (§2.2) is separate.
A `/verify` 200 can arrive before the installer's last steps (on 2026-12-31
the backup repository key was written at 04:28:48Z, so a first-visit POST at
04:27:57Z answered 500 `The backup was not keyed. Try again.`) — that is the
installer still running, not the verify wait.

When the wait ends without ever receiving an HTTP answer, the raised
`RecycleError` carries `no_certificate=True` and the account's
`provision_reason` names it: `…; the CA did not issue a certificate for
<host> — the CA's certificate limit for this hostname may be used up`. The
account page keeps the ordinary failed/retry state. The recovery for a
hostname that has used Let's Encrypt's 5-per-7-days duplicate-certificate
limit is `odilectl reslug <slug> --reason TEXT --apply` — recorded in
`docs/runbooks/test-bench.md` §13 (ODL-1128). No ACME or CA behaviour is
worked around in code.

### 2.6 The release rootfs cache and the A record at draw (ODL-1129, 2 January 2027)

A second build at the same release no longer debootstraps or runs
`install-stack.sh` twice. `sealed-image.sh --rootfs-cache DIR` stores the
debootstrapped + installed tree under a release key and copies it into each
build's fresh LUKS volume.

* **Path.** `odilectl/recycle.py` `build_pair` passes `--rootfs-cache`:
  `config["rootfs_cache"]`, else `$ODILE_ROOTFS_CACHE`, else
  `/var/lib/odile/recycle/rootfs-cache` (the disk-backed scratch the claim and
  bench units bind at `/var/tmp/odile-build`). The cache must be on disk: a
  path whose filesystem is `tmpfs`/`ramfs` is refused with exit 2 before
  anything is created. The directory is created/forced 0700 root; an entry is
  `<cache>/<key>/{rootfs/,manifest.txt,complete}`. `--cache-only --rootfs DIR`
  runs the same hit/miss branch into a plain directory (no disk, no LUKS, no
  boot files) to warm or inspect the cache. A non-empty `--rootfs` is refused
  with exit 2 and left untouched unless `--force` is passed; the cleanup trap
  is installed only after that guard, so the refusal cannot delete it.
* **Key.** sha256 of the release id, `release/release.json`'s sha256, the
  artifact/manifest sha256 the release document names, the bytes and modes of
  every image input copied into the rootfs (`deploy/image` copy lists, repo
  pages and helpers, release files, the seal hook), and the flags that change
  the install (`--production`, `--first-boot-seal`, `--no-guest-smoke`,
  `--suite`, `--mirror`, the password hash, and the Hermes pins). The plan and
  every build print `key=<64-hex> hit|miss`; measured entry key at
  `2026.12.29-1` on 2 January 2027:
  `2bc02634865819d01c6af61fe5b11436f3501b85e1e1507e2fcda8e966af8e5d`.
* **What is cached, what is not.** The tree after the two `install-stack.sh`
  runs — but no per-machine state: `/etc/odile/seal-id`,
  `/etc/odile/boot-key.pub`, `/root/.ssh/authorized_keys`, `boot/cmdline`, the
  sealed blob and the UKI are written per build after the cached tree is in
  place, and the out-specific `snpreport` binaries plus the
  fstab/crypttab/hosts/network/resolver files are written per build too.
* **Invalidation.** Any change to an input above changes the key: the old
  entry is not read, a miss rebuilds the rootfs and stores a second entry, and
  the old entry is not deleted automatically. Delete one with
  `rm -rf /var/lib/odile/recycle/rootfs-cache/<old-key>` (or the whole
  `/var/lib/odile/recycle/rootfs-cache`); the next build misses and re-stores.
  The tests drive the key with a changed release id and a re-cut document
  under the same id (`tests/test_sealed_image.py::RootfsCacheTests`).
* **Measured before/after (2 January 2027, this host, release `2026.12.29-1`).**
  Baseline from
  `docs/ops/evidence/2026-12-31-fleet-rowan-45-test/README.md`: `golden-arrow-69`
  line composed 05:32:48Z → snpreport 05:43:05Z = **10m17s** (617 s), published
  05:43:40Z; `fleet-rowan-45` 03:54:23Z → 04:04:11Z = **9m48s** (588 s), published
  04:04:43Z; worker journal 13m08s CPU / 26m34s wall, 9.6 GB peak.
  `build_pair` in the card worktree: cold (cache miss, built and stored the
  4.3 GB cache) **13m29s** (808.93 s, beside another install-stack and a gate
  on the host); warm same line/release (cache hit) **5m01s** (301.2 s); warm
  second line/key **4m33s** (272.75 s) with a different cmdline, blob, disk
  and UKI and the same cache key. The ≤ 2 min target was **not** met on this
  host: the warm build's own timeline (second run) is 1m26s `sealed-initrd.sh`
  (rebuilt every build; outside this card's cache), 1m07s `sealed-image.sh`
  (the 278,109-file/4.3 GB tree copy through dm-crypt + overlay + seal), 1m23s
  `uki.sh` (downloads OVMF, builds and signs), and 27 s to stream-hash the
  8 GB disk. The rootfs cache removed ~8 min of debootstrap +
  install-stack; caching the initrd/kernel and OVMF under the same release key
  is the remaining lever (`sealed-initrd.sh`/`uki.sh`, outside this card).
* **The A record at draw.** `ensure_dns(config, slug=slug, ipv4=lease.ipv4 or
  the network fact)` now runs at the top of `recycle()`, right after the line
  is composed and before `build_pair`, and once: the call after the panel step
  is removed. The record exists while the pair builds (~15 minutes before the
  guest boots), so `wait_for_dns` is not a new wait.

## 3. The empty-`.cmdline` shape, measured

The spike left this shape unmeasured (§10). Measured 2026-11-19 on
`<server:ukitest>` with a UKI built as above from the published
`90e97a0f…` bytes (`06488116b8602db1.efi`, served), and the panel line:

```
$ sev-snp-measure --mode snp --ovmf OVMF.amdsev.fd \
    --kernel served-uki.efi --append "<the panel line>" \
    --vcpus 2 --vcpu-type EPYC-v4 --guest-features 0x1
4bd9312f1e377a52f567357c077e8926c380bbc9b73a3859585ceaf80c99df9150a05afb292821b78c259a83a898d787

machine /etc/odile/boot-record.json:
  "measurement": "4bd9312f…73d0a6c9…", "expected": "4bd9312f…",
  "cmdline_sha256": "068e5a1a…", "source": "/run/blackbox/attest.json", "vcpus": 2
```

What the numbers mean — and what they do **not** mean:

* The SEV-SNP launch measurement covers the **kernel blob as QEMU receives
  it** (here, the whole UKI PE), the **initrd field** (empty for a
  `-kernel <UKI>` launch; the UKI carries its own) and the **QEMU append** —
  not the UKI's internal `.cmdline`. A baked-line UKI measures with an empty
  append; the empty-`.cmdline` UKI measures with the panel line as the append.
  Both are verifiable; they are different numbers for the same kernel.
* `--append` is load-bearing on the measurement command. Dropping it yields a
  different value that is not what the machine booted.
* Do **not** run `sev-snp-measure` against the extracted `vmlinuz`/`initrd`
  for a `-kernel <UKI>` launch: that hashes a different kernel blob and gives a
  third number.
* `odile-release-setup` compares the image's pin with the boot's own
  measurement and, when they differ, prints `installing with the boot's own
  measurement` and continues with the boot's value. A recycled machine on
  another line therefore installs, but the pin in the image is not the record
  of that boot — the boot record is.
* A per-machine line that changes `bb.key` also changes the **measured boot
  key**, and the disk's baked `/etc/odile/boot-key.pub` names the key of
  whichever machine the disk was built for. Since 2026-11-20 (`t_556631d6`) the
  measured key wins: `odile-firstboot` rewrites `/etc/odile/boot-key.pub` from
  the line (idempotently — a converged boot writes nothing, and `--check` never
  writes), prints `refreshed /etc/odile/boot-key.pub from the measured line` on
  its one console line, and **posts** the boot record. The "mismatch" refusal
  stays for a line with **no** `bb.key=` at all: on a shared disk the file is
  the build's key, not this boot's. Measured on `<server:ukitest>` after a
  recycle with a per-machine line: `record 2026.11.1 pending key
  SHA256:l5JYOc… (hq first_visit) · refreshed …`, the local boot record
  `b22cd431…` equal to `sev-snp-measure` over the served UKI with the panel
  line, and `/etc/odile/boot-key.pub` byte-equal to the line's key
  (`docs/ops/evidence/2026-11-20-recycle-bootkey/EVIDENCE.md`). Before that
  fix the same boot printed `record skipped (the measured boot key and
  /etc/odile/boot-key.pub disagree)` and HQ never received the record; the
  local `/etc/odile/boot-record.json` was written either way.

## 3a. Handover to a new tenant — measured 2026-11-23 (ODL-348)

A recycle is also a **handover**: the machine that served tenant A comes back as
tenant B. The three writes are §2; the handover around them is this, in this
order (measured on `<server:ukitest>` for `odl-340a1e` → `odl-348b2c`, evidence
in `docs/evidence/a2-recycle.md`):

1. **Record A's facts** on the machine (a marker file and its SHA-256, the
   boot-key fingerprint from `/etc/odile/boot-key.pub`, the `/etc/odile/key.env`
   prefix, the LUKS UUID and keyslot) before anything is written.
2. **Rename the provider hostname to B's slug** — the reseller API's rename
   verb (`POST ?action=hostname&id=<id>`, body = the slug; there is no
   odilectl verb for it). `odilectl provision` reuses a machine by hostname, so
   B's slug must be the provider's name before provision runs. `restart_required:
   true` is the rename taking effect at the next boot, which the recycle is
   anyway.
3. **Free A without terminating.** Since ODL-982 `odilectl destroy` does not
   terminate a box either: it runs this same release and then adds the delete's
   own steps — the bundle and grant checks, the A-record delete, A's inference
   key revoke, and a `machine_pool` row that calls the box `available` for the
   next tenant. A handover is not "available" (B adopts this machine by name in
   step 4), so use the release on its own:

   ```sh
   odilectl release odl-<A> --reason 'handover to odl-<B>' --apply
   odilectl dns delete odl-<A> --apply
   ```

   `release` is a database write and nothing else: it reads no provider (so the
   rename in step 2 does not matter to it) and writes no pool row. It moves A's
   row to `destroyed` and clears every machine column in one
   transaction — `tenant_state` and `tenants` commit together, because both
   `server_id` columns are `UNIQUE` and a destroyed row that kept the id made
   B's first `provision --apply` die `sqlite3.IntegrityError: UNIQUE constraint
   failed: tenant_state.server_id`. The machine it let go is kept in the row's
   `detail.released`, so `reconcile` still reports it as a `zombie_vm` while it
   lives on and stops reporting it once B's live row records the same id; a
   second run and an already released row are success, and `--dry-run` prints
   the same plan without a write. `machine_pool` is the **delete** path's
   record, not this handover's: `odilectl destroy` writes one row (`server_id`,
   `ipv4`, `hostname`, `released_at`, `state=available`, `detail`) after the
   same `release`, while a bare `odilectl release` here keeps the machine in
   `detail.released` and writes no pool row. No `provision` reads that table yet
   (ODL-982's named no-go), so adopting a pooled machine is this runbook: step 2
   renames that provider machine to B's slug and step 4 provisions B onto it by
   hostname, and the destroy's row stays on record as `available`. `dns delete`
   resolves the record name through
   `tenant_domain` when the config sets it — on the bench it removes
   `odl-<A>.test.odile.fyi`, the record `provision --worker` wrote — and
   through `dns_zone` in production, where no `tenant_domain` is set.

   Measured 2026-12-02 on throwaway copies of the live state database (the live
   file untouched), one seeded row `odl-zz982a` on a fake machine `fake0001`:
   `release odl-zz982a --apply` printed `cleared: server_id, hostname, ipv4,
   plan_id, release, expires_at` and `web row: cleared (server_id, ipv4)` and
   wrote no `machine_pool` row, and a second run printed `odl-zz982a is
   destroyed with no machine; already released`. The delete on its own copy,
   `destroy odl-zz982a --skip-export --apply`, printed `machine: released
   fake0001, odl-zz982a, 203.0.113.87 (still running at the provider)` and
   `pool: machine_pool fake0001 available since …`; a second run printed
   `state: odl-zz982a was already destroyed and released` and said the machine
   was already in `machine_pool`, with nothing to write.
4. **Create B's rows** the way the claim path does (a `tenants` row with B's
   public key, a verified `accounts` row queued) and run `odilectl provision
   <B> --key <B.pub> --apply`. The reuse path prints `nothing ordered (the
   machine already exists)` and no `provider.create`. The bench worker
   (`odilectl.provision --worker --apply`) then writes the account row's machine
   id, address and key label/first characters and creates the DNS record.
5. **Mint B's token with `seed.bind`** (what provision calls), not `token
   issue`: `bind` writes `tenants.setup_token_hash` in the same transaction as
   the ledger row, so the row and the line agree. Put it in B's per-machine line
   with B's key (§2.0) and recycle (§2.2).
6. **The first boot lands on B's row**: the console prints
   `odile-firstboot: installed <B> (instance <id>) … (hq first_visit, first_boot
   -> first_visit) · refreshed /etc/odile/boot-key.pub from the measured line`,
   and `/etc/odile/boot-record.json` carries the new line's `cmdline_sha256`,
   the new boot-key fingerprint and the boot's measurement.

Measured 2026-11-23T21:01Z on a copy of the bench database (`sqlite3 .backup`,
so the live file is untouched): `odilectl release odl-348b2c --apply` reported
`first_visit -> destroyed`, cleared `server_id, hostname, ipv4, plan_id,
release, expires_at` on the state row and `server_id`/`ipv4` on the `tenants`
row, kept the machine as `detail.released.server_id=168020b4`, and a second run
answered `changed=false`; `odilectl reconcile` then named
`zombie_vm odl-348b2c (server_id=168020b4, released_at=2026-11-23T21:01:36Z)`,
and `odilectl provision odl-348b2c --apply` reopened the row and recorded the
same machine (`created: False`, `web_row: repointed`, `first_boot`). The same
two writes without `release` fail `UNIQUE constraint failed:
tenant_state.server_id` and then `UNIQUE constraint failed: tenants.server_id`.
For DNS, `odilectl dns delete odl-348b2c --dry-run --config
/root/.odile/config.test.yaml` printed `dns.deleted: name="odl-348b2c.test.odile.fyi"`
with the bench record's own id, and `getent hosts odl-348b2c.test.odile.fyi`
resolved to the bench machine's address while the apex name `odl-348b2c.odile.fyi`
did not resolve at all.

**Fixed 2026-11-23 (`t_b20e267f`), after this drill.** `odile-firstboot` now
re-derives the guest hostname from `bb.host` on every boot: `/etc/hostname` and
the image's own two `/etc/hosts` lines (the ones carrying `tenant.odile.test`)
are set to the measured slug, and — because the unit passes
`--kernel-hostname apply` — the running kernel name is set too, so `hostname`
and the next getty prompt agree. A converged boot writes nothing (`same` in
`/var/log/odile-firstboot.log`), and `--check` is read-only. The image was
re-cut from that tree and published: disk
`https://odile.fyi/releases/disks/1f0ec18099aaa464.raw`
(`1f0ec18099aaa4645ade7949d8ea9699f5795c74a572bca5a45c00dc4351b87f`), the
empty-`.cmdline` UKI re-signed and published as
`https://odile.fyi/releases/uki/7571cb22a591a5d4.efi`
(`7571cb22a591a5d4089c2904cf38befd650257e094ad7c64b9ec16a2f7a1c213`). On that
pair, a bench recycle of tenant A (`odl-340a1e`) then tenant B (`odl-348b2c`)
shows B's first boot write `odl-340a1e -> odl-348b2c` and its reboot read
`same` — `docs/evidence/a2-recycle.md` §16.

Two measured traps for the next operator:

* **Never change the per-machine line of a machine that has already first-booted
  and then reboot it.** The volume is sealed to a key derived from the measured
  line, so changing any field (a new token, `bb.release`, a key) changes the
  measurement and the blob no longer opens: the boot stops at
  `Please unlock disk root_crypt:`. Reboot with the line the machine sealed to,
  or recycle it.
* **The first `ssh` after a first boot can refuse for a few minutes.** The
  installer's verify surface writes `/root/.ssh/authorized_keys` (exactly the
  measured boot key) only once `odile-release-setup` has run the installer; the
  key the provider injected before the disk write was overwritten by the image.
  Retry until the boot key answers rather than diagnosing sshd.


## 4. Trim the fence, then restore it

The destructive verb needs the allow-list to name one id; the non-destructive
writes on this account legitimately reach two (the bench and the live tenant's
box — the second id is the tenant's, which is why this file is **copied** back
and never retyped: retyping it is how a live id reaches a published tree).

Before the run, record the resting file's digest, then save it and trim it to
the machine that may be erased:

```sh
cp -p /root/.odile/servury_uki_server_id allow-list.before
sha256sum /root/.odile/servury_uki_server_id      # (A) the resting digest — what the restore must reproduce
stat -c '%a %U:%G' /root/.odile/servury_uki_server_id      # 600 root:root
printf '%s\n' 168020b4 > /root/.odile/servury_uki_server_id
sha256sum /root/.odile/servury_uki_server_id      # (B) the trimmed digest — differs from (A)
cat /root/.odile/servury_uki_server_id
```

After the run, restore the file byte-for-byte from that copy and prove it: the
digest printed now must equal **(A)**, the resting digest recorded above,
and not the trimmed **(B)**:

```sh
cp -p allow-list.before /root/.odile/servury_uki_server_id
sha256sum /root/.odile/servury_uki_server_id      # must equal (A)
stat -c '%a %U:%G' /root/.odile/servury_uki_server_id      # 600 root:root
```

## 5. What is not automated

* Reading the first boot's evidence (§2.3) — one console read and one SSH
  command; the machine has no ttyS0 autologin since ODL-914.
* The ACME step: on 2026-11-19 the recycled box's
  `odile-release-setup` sat at `acme attempt 10: not issued yet
  ([SSL: TLSV1_ALERT_INTERNAL_ERROR])` for `odl-340a1e.test.odile.fyi`, and
  `odile-access-report.service` failed to start. Neither is the recycle: the
  machine booted, sealed, seeded and reported its own measurement. Both are
  named here so the next run does not chase them.
