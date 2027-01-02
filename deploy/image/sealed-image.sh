#!/bin/bash
# sealed-image.sh — build the sealed bench disk: a Debian 13 tenant root
# inside a LUKS2 container, a separate boot partition holding the sealed
# volume-key blob, and the command line the UKI will measure (ODL-454).
#
# One definition, three artefacts (the same pattern as the ODL-380 bench):
#   * the root filesystem is still installed by deploy/image/install-stack.sh,
#     twice, so the sealed image has the same tenant stack and the same
#     idempotency evidence as the plain bench image;
#   * the 64-byte LUKS passphrase V is random, is formatted as the disk's only
#     keyslot, is sealed to the exact command line in boot/cmdline, and the
#     plaintext is shredded — no human and no operator holds it;
#   * the throwaway boot key is an Ed25519 key generated here, whose *private
#     half is shredded before the build touches the disk*. Only the public key
#     goes on the command line (bb.key, as Servury's own initramfs expects), so
#     the image has zero usable user keys.
#
# The UKI itself is built by deploy/image/uki.sh from boot/{vmlinuz,initrd.img,
# cmdline,uname,os-release}; sealed-initrd.sh produces the first two. This
# script produces the disk and the sealed blob.
#
# --rootfs-cache DIR (ODL-1129): the debootstrapped + install-stack.sh tree is
# built once per release and stored on disk under a key of the release id, the
# release document's sha256 and every image input copied into the rootfs. A hit
# restores the cached tree into the fresh LUKS volume (rsync, preserving
# ownership, modes, symlinks, hard links and setuid bits) and skips debootstrap
# and both install-stack.sh runs. The per-machine state — the cmdline, boot
# key, seal_id, sealed blob and the UKI — is still written every build, after
# the cached tree is in place. The cache directory is 0700 root and must be on
# disk, never tmpfs. --cache-only runs just that hit/miss stage into --rootfs
# (no disk, no LUKS): it warms the cache and is the loop-free test seam.
#
#   ./deploy/image/sealed-image.sh --dry-run
#   sudo ./deploy/image/sealed-image.sh --out deploy/image/out-sealed
#   sudo ./deploy/image/sealed-image.sh --out deploy/image/out-sealed \
#       --cmdline-file deploy/image/out-sealed/boot/cmdline   # rebuild from the pin
#
# Outputs under --out:
#   odile-tenant-sealed.raw        the disk (GPT: bios-boot, boot, LUKS root)
#   boot/cmdline                   the measured line, seal_id included
#   boot/thrownaway-key.pub        the only user key, public half
#   boot/luks-vol.key.sealed       the blob that goes on /dev/sda2
#   sealed/seal.txt                key id, blob hash, pin-relevant facts
#
# --cmdline-file reuses an exact measured line instead of generating a new
# throwaway key. That is how a disk is rebuilt to match an already-built UKI:
# the public key in the line is the only key the image ever had, and the blob
# is sealed to the same bytes the UKI embeds. It is also the per-tenant path:
# the panel gives the command line, the disk is sealed to it.
#
# Exit codes: 0 ok, 1 build failed, 2 bad input or a missing prerequisite,
# 3 image built but the host was damaged by the chroot mounts.
set -euo pipefail
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

# Before the option loop consumes them: the namespace re-exec below replays
# the exact command line this script was called with.
ORIG_ARGS=("$@")

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=$HERE/out-sealed
SIZE=8G
SUITE=trixie
# The disk's packages and the release installer's OS_PACKAGE_PINS are one set:
# the first boot installs the nine pins from
# https://snapshot.debian.org/archive/debian/<OS_SNAPSHOT> and, given any other
# version, says "refusing to fall back" and ends === rc=1. deb.debian.org moves
# with every point release, so a disk built from it carries newer curl/openssl
# than the pins (measured 2026-11-21, t_30da4de3: curl 8.14.1-2+deb13u7 and
# openssl 3.5.9-1+deb13u1 against pins +deb13u5 and 3.5.7-1~deb13u2; the
# downgrade could not be solved). The default mirror is therefore that snapshot,
# and its date is read from the installer rather than repeated here: a bump of
# OS_SNAPSHOT moves the build with it. --mirror overrides it deliberately.
release_snapshot() {
    local date
    date=$(sed -n 's/^OS_SNAPSHOT = "\([0-9]\{8\}T[0-9]\{6\}Z\)"$/\1/p' \
        "$REPO/installer/odile_install.py" 2>/dev/null | head -n 1)
    [ -n "$date" ] || return 1
    printf 'https://snapshot.debian.org/archive/debian/%s\n' "$date"
}
DEFAULT_MIRROR=$(release_snapshot) || DEFAULT_MIRROR=""
MIRROR=""
PASSWORD=${ODILE_BENCH_PASSWORD:-odile-bench-not-a-secret}
SEAL_ID=${ODILE_SEAL_ID:-odl454-bench-v1}
GUEST_NAME=${ODILE_GUEST_NAME:-odile-bench}
IID=${ODILE_BENCH_IID:-45445445-0000-4000-8000-000000000454}
# The network half of the measured line. A Blackbox needs the static form
# (`<ip>::<gw>:<mask>:<host>:<iface>:off`); the bench uses QEMU's DHCP.
IP_TOKEN=${ODILE_IP_TOKEN:-ip=dhcp}
# The release the measured line names is derived from the release this disk
# bakes (release/release.json), never from an independent default: the line is
# what the machine repeats in its boot record, its tenant row and /verify, so a
# default that trails the disk is a claim the machine cannot keep (ODL-974
# follow-up). The value is read after the option loop; an ODILE_BB_RELEASE that
# disagrees is refused rather than silently preferred.
BB_RELEASE=""
GUEST_SMOKE=1
DRY_RUN=0
FORCE=0
CMDLINE_IN=""
# ODL-332: the image a real tenant boots. It differs from the bench in three
# places only — a bootstrap key beside the blob (the build host has no AMD PSP,
# so the disk cannot be chip-sealed here; the first boot seals it), Servury's
# real snpreport installed in the root for that seal, and the tenant network
# resolver instead of QEMU's — and one thing is removed: the baked QEMU
# 10.0.2.15/24 unit, so the kernel `ip=` line and the panel's line decide.
PRODUCTION=0
# ODL-454 follow-up: the bench rehearsal of a real first boot. The disk carries
# the build-time bootstrap key and no blob (exactly the state a Blackbox sees,
# because a build host has no AMD PSP to seal to), and the seal unit runs with
# the bench stand-in so the first boot re-keys the volume, seals the guest key
# and shreds the bootstrap key. Production has its own switch; this one is for
# the bench, where the "chip" is the stand-in from sealed-initrd.sh.
FIRSTBOOT_SEAL=${ODILE_FIRSTBOOT_SEAL:-0}
TENANT_DNS=${ODILE_TENANT_DNS:-1.1.1.1 9.9.9.9}
TENANT_IP=${ODILE_TENANT_IP:-10.0.2.15}
MNT=${ODILE_SEALED_ROOTFS:-/var/tmp/odile-sealed-rootfs}
# ODL-1129: the release-keyed rootfs cache (see the header). Empty means no
# cache: every build debootstraps as before.
ROOTFS_CACHE=${ODILE_ROOTFS_CACHE:-}
CACHE_ONLY=0
CACHE_KEY=""
# The disk's package set is the debootstrap --include list (one definition,
# used by the cache key and by build_rootfs).
INCLUDE=ca-certificates,cryptsetup-bin,curl,dbus,git,iproute2,libatomic1,libstdc++6,openssl,passwd,procps,python3,systemd-sysv,systemd-timesyncd,udev,util-linux,xz-utils,sudo,openssh-server
# The host-wide per-device loop lock (ODL-1012 follow-up). Named here because
# the dry run's plan names it; the claim below explains the lock.
LOOPLOCK_DIR=${ODILE_LOOP_LOCK_DIR:-/var/lock}
LOOPLOCK_FD=""
# How long the build waits for a loop device a concurrent build or `make check`
# holds; the suite's own claim waits 900 s, so a transient hold is not a failure.
LOOP_WAIT=${ODILE_LOOP_CLAIM_WAIT:-900}

usage() {
    cat <<'EOF'
usage: sealed-image.sh [--out DIR] [--size SIZE] [--suite SUITE] [--mirror URL]
                       [--rootfs DIR] [--rootfs-cache DIR] [--cache-only]
                       [--password PW] [--seal-id TOKEN]
                       [--cmdline-file FILE] [--production] [--first-boot-seal]
                       [--no-guest-smoke] [--force] [--dry-run]

  --out DIR       output directory (default: deploy/image/out-sealed)
  --size SIZE     raw image size (default: 8G)
  --suite SUITE   Debian suite (default: trixie)
  --mirror URL    Debian mirror (default: the release installer's Debian
                  snapshot, https://snapshot.debian.org/archive/debian/
                  <OS_SNAPSHOT>; deb.debian.org moves with each point release
                  and a disk built from it fails the first boot's OS pins)
  --rootfs DIR    chroot build tree, outside the repo (default:
                  /var/tmp/odile-sealed-rootfs, $ODILE_SEALED_ROOTFS)
  --rootfs-cache DIR
                  on-disk cache of the debootstrapped + install-stack rootfs,
                  keyed by the release id + release/release.json sha256 + the
                  image inputs copied into the tree; a hit copies it into the
                  fresh LUKS volume and skips debootstrap and install-stack.sh.
                  Default: $ODILE_ROOTFS_CACHE (empty: no cache)
  --cache-only    with --rootfs-cache: populate or restore the rootfs cache
                  into --rootfs and exit (no disk, no LUKS, no boot files)
  --password PW   bench Webapp password baked as a scrypt hash
  --seal-id TOK   the per-tenant token placed in the measured command line
                  (default: odl454-bench-v1); cannot be combined with
                  --cmdline-file
  --cmdline-file F use the exact measured line in FILE (one line); the boot
                 key is the public key already in bb.key=, not a new one
  --production   the real-tenant image: write the bootstrap key that lets the
                 first boot open the disk (the build host has no AMD PSP, so
                 the disk cannot be sealed to the tenant's chip here), install
                 the seal-provision unit, drop the QEMU network unit and use
                 --production's resolver. The disk is re-keyed on its first boot.
  --first-boot-seal
                 the bench rehearsal of that first boot: the same bootstrap
                 key and no blob, and the seal unit runs with the bench
                 stand-in in place of Servury's snpreport. Not a tenant image.
  --no-guest-smoke do not enable the boot-time smoke unit
  --force         overwrite an existing raw image and build tree
  --dry-run       print the plan and change nothing
EOF
    printf '\n  the default mirror now: %s\n' \
        "${DEFAULT_MIRROR:-<unreadable: no OS_SNAPSHOT in $REPO/installer/odile_install.py>}"
}

say() { printf '%-12s %s\n' "$1" "$2"; }

# The mirror decides which package versions the disk carries at first boot, so
# the run names it. An override is allowed, but the warning is said out loud:
# the first boot's OS pins are the pinned snapshot's, not the live archive's.
say_mirror() {
    if [ "$MIRROR" = "$DEFAULT_MIRROR" ]; then
        say mirror "$MIRROR (the release installer's snapshot)"
    else
        say mirror "$MIRROR (not the release installer's snapshot; the first boot's OS pins may fail)"
    fi
}

while [ $# -gt 0 ]; do
    case "$1" in
        --out) OUT=$2; shift 2 ;;
        --size) SIZE=$2; shift 2 ;;
        --suite) SUITE=$2; shift 2 ;;
        --mirror) MIRROR=$2; shift 2 ;;
        --rootfs) MNT=$2; shift 2 ;;
        --rootfs-cache) ROOTFS_CACHE=$2; shift 2 ;;
        --cache-only) CACHE_ONLY=1; shift ;;
        --password) PASSWORD=$2; shift 2 ;;
        --seal-id) SEAL_ID=$2; SEAL_ID_SET=1; shift 2 ;;
        --cmdline-file) CMDLINE_IN=$2; shift 2 ;;
        --production) PRODUCTION=1; shift ;;
        --first-boot-seal) FIRSTBOOT_SEAL=1; shift ;;
        --no-guest-smoke) GUEST_SMOKE=0; shift ;;
        --force) FORCE=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "sealed-image: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [ -z "$MIRROR" ]; then
    [ -n "$DEFAULT_MIRROR" ] || {
        echo "sealed-image: no OS_SNAPSHOT in $REPO/installer/odile_install.py; pass --mirror URL" >&2
        exit 2
    }
    MIRROR=$DEFAULT_MIRROR
fi

# The release id this disk bakes, from the signed document the image carries
# next to the installer (release/release.json). `bb.release=` is a claim the
# machine repeats — its boot record, `tenants.release`/`tenant_state.release`
# and /verify all take it — so it is generated here from the release the disk
# actually installs, and the two cannot drift (ODL-974 follow-up). The build
# verifies the document's signature and that it names this installer's bytes
# before the copy; this read names the line.
RELEASE=$REPO/release
RELEASE_JSON=$RELEASE/release.json
[ -s "$RELEASE_JSON" ] || {
    echo "sealed-image: release/release.json is missing (the release the disk bakes)" >&2
    exit 2
}
RELEASE_ID=$(/usr/bin/python3 -c \
    'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["release"])' \
    "$RELEASE_JSON" 2>/dev/null) || {
    echo "sealed-image: cannot read the release id in $RELEASE_JSON" >&2
    exit 2
}
case "$RELEASE_ID" in
    [0-9][0-9][0-9][0-9].[0-9][0-9]*) ;;
    *) echo "sealed-image: $RELEASE_JSON names release '$RELEASE_ID', not a release id" >&2; exit 2 ;;
esac
if [ -n "${ODILE_BB_RELEASE:-}" ] && [ "$ODILE_BB_RELEASE" != "$RELEASE_ID" ]; then
    echo "sealed-image: ODILE_BB_RELEASE=$ODILE_BB_RELEASE, but release/release.json is" \
         "$RELEASE_ID; the measured line must name the release the disk bakes" >&2
    exit 2
fi
BB_RELEASE=$RELEASE_ID

# --- the release-keyed rootfs cache (ODL-1129) ------------------------------
#
# The cache key binds the release id, release/release.json's sha256, every
# artifact the release document names, and the bytes and mode of every image
# input whose content lands in the rootfs (the copy lists below). A change to
# any of them misses the old entry and builds a new one.
CACHE_INPUT_FILES=(
    deploy/image/install-stack.sh
    deploy/image/bench-heartbeat.sh
    deploy/image/bench.py
    deploy/image/smoke.sh
    deploy/image/odile-firstboot.py
    deploy/image/bench-attest.py
    deploy/image/odile-webapp-brand.py
    deploy/image/config.yaml
    deploy/image/tenant.service
    deploy/image/odile-bench-smoke.service
    deploy/image/odile-bench-proxy.service
    deploy/image/odile-bench-proxy.socket
    deploy/image/odile-bench-proxy-firstvisit.service
    deploy/image/odile-bench-proxy-firstvisit.socket
    deploy/image/odile-bench-proxy-verify.service
    deploy/image/odile-bench-proxy-verify.socket
    deploy/image/odile-verify.service
    deploy/image/odile-bench-attest.service
    deploy/image/odile-attest-boot.service
    deploy/image/odile-access-report.service
    deploy/image/odile-bench-proxy-manifest.service
    deploy/image/odile-bench-proxy-manifest.socket
    deploy/image/odile-firstboot.service
    deploy/image/odile-first-visit.service
    deploy/image/odile-restore.service
    deploy/image/odile-webapp-brand.service
    deploy/image/odile-webapp-brand.path
    deploy/image/odile-webapp-brand.conf
    deploy/image/webapp-brand.js
    deploy/image/webapp-chrome.css
    deploy/image/webapp-chrome.js
    deploy/image/odile-access-report-user.conf
    deploy/image/odile-manifest.py
    deploy/image/odile-manifest.service
    deploy/image/bb-sealed-provision
    deploy/image/odile-seal-provision.service
    deploy/image/odile-release-setup.sh
    deploy/image/odile-release-setup.service
    deploy/image/timesyncd.conf
    installer/first_visit.py
    web/first-visit.html
    templates/verify.html
    verify/verify.py
    installer/access_report.sh
    scripts/verify_and_unlock.sh
    scripts/backup.py
    scripts/recovery_key.py
    scripts/repo_key.py
    scripts/tls_cert.py
    attest.py
    installer/odile-signing-key.pub
    installer/odile-signing-key.prev.pub
    release/odile_install.py
    release/odile_install.py.sig
    release/manifest.json
    release/manifest.json.sig
    release/release.json
    release/release.json.sig
    scripts/manifest.py
    spike/sealed-unlock/initramfs/bb-sealed-unlock
    spike/sealed-unlock/initramfs/check-sealed-boot.sh
)

rootfs_cache_key() {
    local p mode digest
    {
        printf 'release=%s\n' "$RELEASE_ID"
        printf 'release_document_sha256=%s\n' "$(sha256sum "$RELEASE_JSON" | cut -d' ' -f1)"
        printf 'suite=%s\n' "$SUITE"
        printf 'mirror=%s\n' "$MIRROR"
        printf 'include=%s\n' "$INCLUDE"
        printf 'production=%s\n' "$PRODUCTION"
        printf 'first_boot_seal=%s\n' "$FIRSTBOOT_SEAL"
        printf 'guest_smoke=%s\n' "$GUEST_SMOKE"
        printf 'guest_name=%s\n' "$GUEST_NAME"
        printf 'tenant_dns=%s\n' "$TENANT_DNS"
        printf 'tenant_ip=%s\n' "$TENANT_IP"
        printf 'password_sha256=%s\n' "$(printf '%s' "$PASSWORD" | sha256sum | cut -d' ' -f1)"
        printf 'env_tenant_user=%s\n' "${ODILE_TENANT_USER:-}"
        printf 'env_hermes_version=%s\n' "${ODILE_HERMES_VERSION:-}"
        printf 'env_hermes_commit=%s\n' "${ODILE_HERMES_COMMIT:-}"
        printf 'env_hermes_branch=%s\n' "${ODILE_HERMES_BRANCH:-}"
        printf 'env_installer_url=%s\n' "${ODILE_INSTALLER_URL:-}"
        /usr/bin/python3 - "$RELEASE_JSON" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1], encoding="utf-8"))
for name, entry in sorted((doc.get("artifacts") or {}).items()):
    if isinstance(entry, dict):
        print("release_artifact %s sha256=%s size=%s"
              % (name, entry.get("sha256", ""), entry.get("size", "")))
manifest = doc.get("manifest")
if isinstance(manifest, dict):
    print("release_manifest sha256=%s" % (manifest.get("sha256", ""),))
PY
        for p in "${CACHE_INPUT_FILES[@]}"; do
            if [ -f "$REPO/$p" ]; then
                mode=$(stat -c %a "$REPO/$p")
                digest=$(sha256sum "$REPO/$p" | cut -d' ' -f1)
                printf 'input %s %s %s\n' "$p" "$mode" "$digest"
            elif [ -L "$REPO/$p" ]; then
                printf 'input %s symlink %s\n' "$p" "$(readlink "$REPO/$p")"
            else
                printf 'input %s absent\n' "$p"
            fi
        done
    } | sha256sum | cut -d' ' -f1
}

cache_entry_dir() {
    printf '%s/%s' "$ROOTFS_CACHE" "$CACHE_KEY"
}

cache_available() {
    [ -n "$ROOTFS_CACHE" ] || return 1
    [ -f "$(cache_entry_dir)/complete" ] && [ -d "$(cache_entry_dir)/rootfs" ]
}

prepare_rootfs_cache() {
    [ -n "$ROOTFS_CACHE" ] || return 0
    # Refuse tmpfs before creating anything: the cache is a multi-GB tree on
    # disk, never the host's /tmp.
    local probe="$ROOTFS_CACHE" fstype owner
    while [ ! -e "$probe" ]; do
        probe=$(dirname "$probe")
    done
    fstype=$(stat -f -c %T "$probe" 2>/dev/null || echo unknown)
    case "$fstype" in
        tmpfs|ramfs)
            echo "sealed-image: rootfs cache $ROOTFS_CACHE is on $fstype; the cache must live on disk" >&2
            exit 2 ;;
    esac
    if [ -e "$ROOTFS_CACHE" ] && [ ! -d "$ROOTFS_CACHE" ]; then
        echo "sealed-image: rootfs cache $ROOTFS_CACHE exists and is not a directory" >&2
        exit 2
    fi
    install -d -m 0700 "$ROOTFS_CACHE"
    owner=$(stat -c %u "$ROOTFS_CACHE")
    [ "$owner" = 0 ] || {
        echo "sealed-image: rootfs cache $ROOTFS_CACHE is not root-owned (uid $owner)" >&2
        exit 2
    }
    chmod 0700 "$ROOTFS_CACHE"
}

restore_cached_rootfs() {
    local src=$1 dest=$2
    # -a preserves ownership (numeric), modes, setuid/setgid, symlinks, device
    # nodes and times; -H hard links. --numeric-ids keeps the image's uids.
    rsync -aHa --numeric-ids "$src/" "$dest/"
}

store_cached_rootfs() {
    local src=$1 entry tmp
    [ -n "$ROOTFS_CACHE" ] || return 0
    entry=$(cache_entry_dir)
    if [ -e "$entry" ]; then
        say cache "another build stored $CACHE_KEY first; keeping it"
        return 0
    fi
    tmp="$ROOTFS_CACHE/.tmp-$CACHE_KEY-$$"
    rm -rf "$tmp"
    install -d -m 0700 "$tmp"
    rsync -aHa --numeric-ids "$src/" "$tmp/rootfs/"
    {
        printf 'key=%s\n' "$CACHE_KEY"
        printf 'release=%s\n' "$RELEASE_ID"
        printf 'release_document_sha256=%s\n' "$(sha256sum "$RELEASE_JSON" | cut -d' ' -f1)"
        printf 'created_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    } > "$tmp/manifest.txt"
    : > "$tmp/complete"
    if mv -T "$tmp" "$entry" 2>/dev/null; then
        say cache "stored $CACHE_KEY ($entry)"
    else
        rm -rf "$tmp"
        say cache "another build stored $CACHE_KEY first; keeping it"
    fi
}

detach_chroot_mounts() {
    local MNT=$1 mount_point
    local -a targets=()
    mapfile -t targets < <(mounts_under "$MNT")
    for mount_point in "${targets[@]}"; do
        [ "$mount_point" = "$MNT" ] && continue
        umount "$mount_point" 2>/dev/null || umount -l "$mount_point" 2>/dev/null || true
    done
    command -v udevadm >/dev/null 2>&1 && udevadm settle --timeout=15 >/dev/null 2>&1 || true
}

# Build the cacheable rootfs into $1: debootstrap, the image copies, the
# release verification, and install-stack.sh twice under chroot. No per-machine
# state (seal_id, boot key, authorized_keys) and no out-specific binaries: those
# are written by write_per_build_overlay after the cache branch.
build_rootfs() {
    local MNT=$1
    local f pair src rest dst mode
    local -a KEYRING=() chroot_env install_args second_args
    [ -x "$HERE/install-stack.sh" ] || { echo "sealed-image: install-stack.sh is not executable" >&2; exit 2; }
    for tool in debootstrap chroot mount umount; do
        command -v "$tool" >/dev/null 2>&1 || { echo "sealed-image: missing $tool" >&2; exit 2; }
    done
    if [ -f /usr/share/keyrings/debian-archive-keyring.gpg ]; then
        KEYRING=(--keyring=/usr/share/keyrings/debian-archive-keyring.gpg)
    fi
    say_mirror
    say debootstrap "$SUITE ($INCLUDE)"
    debootstrap --variant=minbase --arch=amd64 --components=main \
        "${KEYRING[@]}" --include="$INCLUDE" "$SUITE" "$MNT" "$MIRROR"

    install -d "$MNT/usr/local/lib/odile-image"
    for f in install-stack.sh bench-heartbeat.sh bench.py smoke.sh odile-firstboot.py bench-attest.py odile-webapp-brand.py; do
        install -m 0755 "$HERE/$f" "$MNT/usr/local/lib/odile-image/$f"
    done
    for f in config.yaml tenant.service odile-bench-smoke.service \
             odile-bench-proxy.service odile-bench-proxy.socket \
             odile-bench-proxy-firstvisit.service odile-bench-proxy-firstvisit.socket \
             odile-bench-proxy-verify.service odile-bench-proxy-verify.socket \
             odile-verify.service \
             odile-bench-attest.service odile-attest-boot.service odile-access-report.service \
             odile-bench-proxy-manifest.service odile-bench-proxy-manifest.socket \
             odile-firstboot.service odile-first-visit.service odile-restore.service \
             odile-webapp-brand.service odile-webapp-brand.path \
             odile-webapp-brand.conf webapp-brand.js \
             webapp-chrome.css webapp-chrome.js \
             odile-access-report-user.conf; do
        install -m 0644 "$HERE/$f" "$MNT/usr/local/lib/odile-image/$f"
    done
    # The first-visit page and service (ODL-457), the /verify page and the two
    # programs that write and read its report (ODL-473), and the boot-report
    # transformer (ODL-397). They are installed only into the image root; the
    # first boot installs them to /usr/local/lib/odile/ with the seed, so a
    # machine that never seeds never exposes a page. Absent on a tree where the
    # card has not merged: the image still builds, the first boot skips it.
    for pair in "installer/first_visit.py:first_visit.py:0755" \
                "web/first-visit.html:first-visit.html:0644" \
                "templates/verify.html:verify.html:0644" \
                "verify/verify.py:verify.py:0755" \
                "installer/access_report.sh:access_report.sh:0755" \
                "scripts/verify_and_unlock.sh:verify_and_unlock.sh:0755" \
                "scripts/backup.py:backup.py:0755" \
                "scripts/recovery_key.py:recovery_key.py:0755" \
                "scripts/repo_key.py:repo_key.py:0755" \
                "scripts/tls_cert.py:tls_cert.py:0755" \
                "attest.py:attest.py:0755"; do
        src=${pair%%:*}; rest=${pair#*:}; dst=${rest%%:*}; mode=${rest##*:}
        if [ -f "$REPO/$src" ]; then
            install -m "$mode" "$REPO/$src" "$MNT/usr/local/lib/odile-image/$dst"
            say first-visit "$src -> /usr/local/lib/odile-image/$dst"
        else
            say first-visit "$src absent (the first boot will not install a page)"
        fi
    done
    # The seed response is signed by the seed key, which the release key certifies
    # (ODL-514). The image bakes the release public key, and the key being retired
    # beside it for one release, so a certificate cut by either verifies.
    install -d "$MNT/etc/odile"
    install -m 0644 "$REPO/installer/odile-signing-key.pub" "$MNT/etc/odile/odile-signing-key.pub"
    say signing-key "$(sha256sum "$MNT/etc/odile/odile-signing-key.pub" | cut -d' ' -f1)"
    if [ -f "$REPO/installer/odile-signing-key.prev.pub" ]; then
        install -m 0644 "$REPO/installer/odile-signing-key.prev.pub" \
            "$MNT/etc/odile/odile-signing-key.prev.pub"
        say signing-key "previous key $(sha256sum "$MNT/etc/odile/odile-signing-key.prev.pub" | cut -d' ' -f1)"
    fi

    # The release the image carries (ODL-472): the exact installer, the signed
    # manifest pair, the signed release document and the listener, copied from
    # release/ so the first boot has the release's own bytes to place at
    # /usr/local/bin/odile-install.sh and /etc/odile/manifest.json. Four relations
    # are proved before the copy: the manifest's signature verifies with the
    # published key, the manifest names this installer's bytes, the release
    # document's signature verifies and it names the same installer bytes, and the
    # installer's own detached signature verifies. Without them the image would
    # ship a manifest, or a release id, that describes another program.
    RELEASE=$REPO/release
    for name in odile_install.py odile_install.py.sig manifest.json manifest.json.sig \
                release.json release.json.sig; do
        [ -s "$RELEASE/$name" ] || { echo "sealed-image: release/$name is missing (ODL-472)" >&2; exit 2; }
    done
    "$REPO/scripts/manifest.py" verify --manifest "$RELEASE/manifest.json" \
        --signature "$RELEASE/manifest.json.sig" \
        --pubkey "$REPO/installer/odile-signing-key.pub" >/dev/null || {
        echo "sealed-image: the release manifest pair does not verify" >&2; exit 2; }
    RELEASE_INSTALLER_SHA=$(sha256sum "$RELEASE/odile_install.py" | cut -d' ' -f1)
    MANIFEST_INSTALLER_SHA=$(/usr/bin/python3 -c \
        'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["installer_sha256"])' \
        "$RELEASE/manifest.json")
    [ "$RELEASE_INSTALLER_SHA" = "$MANIFEST_INSTALLER_SHA" ] || {
        echo "sealed-image: the release manifest names installer $MANIFEST_INSTALLER_SHA," \
             "not the release's $RELEASE_INSTALLER_SHA" >&2; exit 2; }
    openssl dgst -verify "$REPO/installer/odile-signing-key.pub" \
        -signature <(base64 -d "$RELEASE/odile_install.py.sig") \
        "$RELEASE/odile_install.py" >/dev/null || {
        echo "sealed-image: the release installer's signature does not verify" >&2; exit 2; }
    openssl dgst -verify "$REPO/installer/odile-signing-key.pub" \
        -signature <(base64 -d "$RELEASE/release.json.sig") \
        "$RELEASE/release.json" >/dev/null || {
        echo "sealed-image: the release document's signature does not verify" >&2; exit 2; }
    RELEASE_DOC_ID=$(/usr/bin/python3 -c \
        'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["release"])' \
        "$RELEASE/release.json" 2>/dev/null) || {
        echo "sealed-image: cannot read the release id in $RELEASE/release.json" >&2; exit 2; }
    RELEASE_DOC_INSTALLER=$(/usr/bin/python3 -c \
        'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["artifacts"]["installer"]["sha256"])' \
        "$RELEASE/release.json" 2>/dev/null) || RELEASE_DOC_INSTALLER=""
    [ "$RELEASE_DOC_ID" = "$RELEASE_ID" ] || {
        echo "sealed-image: release/release.json names release '$RELEASE_DOC_ID', not $RELEASE_ID" >&2
        exit 2; }
    [ "$RELEASE_DOC_INSTALLER" = "$RELEASE_INSTALLER_SHA" ] || {
        echo "sealed-image: release/release.json names installer $RELEASE_DOC_INSTALLER," \
             "not the release's $RELEASE_INSTALLER_SHA" >&2; exit 2; }
    install -d "$MNT/usr/local/lib/odile-image"
    install -m 0755 "$RELEASE/odile_install.py" "$MNT/usr/local/lib/odile-image/odile_install.py"
    install -m 0644 "$RELEASE/odile_install.py.sig" "$MNT/usr/local/lib/odile-image/odile_install.py.sig"
    install -m 0644 "$RELEASE/manifest.json" "$MNT/usr/local/lib/odile-image/manifest.json"
    install -m 0644 "$RELEASE/manifest.json.sig" "$MNT/usr/local/lib/odile-image/manifest.json.sig"
    install -m 0644 "$RELEASE/release.json" "$MNT/usr/local/lib/odile-image/release.json"
    install -m 0644 "$RELEASE/release.json.sig" "$MNT/usr/local/lib/odile-image/release.json.sig"
    install -m 0755 "$REPO/scripts/manifest.py" "$MNT/usr/local/lib/odile-image/manifest.py"
    install -m 0755 "$HERE/odile-manifest.py" "$MNT/usr/local/lib/odile-image/odile-manifest.py"
    install -m 0644 "$HERE/odile-manifest.service" "$MNT/usr/local/lib/odile-image/odile-manifest.service"
    say release "$RELEASE_ID, installer $(printf '%s' "$RELEASE_INSTALLER_SHA" | cut -c1-12)…, manifest $(sha256sum "$RELEASE/manifest.json" | cut -c1-12)…, listener manifest.py, unit odile-manifest.service"
    # The booted system's own copy of the pieces that explain the seal.
    install -m 0755 "$HERE/../../spike/sealed-unlock/initramfs/bb-sealed-unlock" \
        "$MNT/usr/local/lib/odile-image/bb-sealed-unlock"
    install -m 0755 "$HERE/../../spike/sealed-unlock/initramfs/check-sealed-boot.sh" \
        "$MNT/usr/local/sbin/check-sealed-boot.sh"
    # ODL-332: the booted system's own seal. bb-sealed-provision is the spike's
    # script (proved against Servury's real snpreport on an SNP guest); the binary
    # it calls is Servury's release snpreport, installed only when the initrd was
    # built in production mode. The unit is enabled always: without the binary its
    # ConditionPathExists is false and it never runs, so a bench image is unchanged.
    install -m 0755 "$HERE/bb-sealed-provision" "$MNT/usr/local/lib/odile-image/bb-sealed-provision"
    install -m 0644 "$HERE/odile-seal-provision.service" \
        "$MNT/etc/systemd/system/odile-seal-provision.service"
    # ODL-332: the production image's second install half. The image's installer
    # brings the page up; the release installer (placed by the first boot) then
    # converges Caddy/ACME, /verify and the manifest. The unit is enabled only in
    # production and conditions on the marker this block writes.
    if [ "$PRODUCTION" = 1 ]; then
        install -m 0755 "$HERE/odile-release-setup.sh" \
            "$MNT/usr/local/lib/odile-image/odile-release-setup.sh"
        install -m 0644 "$HERE/odile-release-setup.service" \
            "$MNT/etc/systemd/system/odile-release-setup.service"
        install -d "$MNT/etc/odile"
        printf 'production image; the tenant install runs the release installer\n' \
            > "$MNT/etc/odile/production"
        chroot "$MNT" systemctl enable odile-release-setup.service >/dev/null
        say unit "odile-release-setup.service (release installer: Caddy, /verify, manifest)"
    fi
    # The NTP client (ODL-1084 follow-up): systemd-timesyncd from the pinned
    # snapshot, with explicit servers.
    install -d "$MNT/etc/systemd"
    install -m 0644 "$HERE/timesyncd.conf" "$MNT/etc/systemd/timesyncd.conf"

    if [ "$PRODUCTION" != 1 ]; then
        install -d "$MNT/etc/systemd/system/serial-getty@ttyS0.service.d"
        cat > "$MNT/etc/systemd/system/serial-getty@ttyS0.service.d/autologin.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin tenant --keep-baud 115200,38400,9600 %I $TERM
EOF
        say console "ttyS0 autologin tenant (bench drill shell)"
    else
        say console "ttyS0 login: prompt (production: no autologin)"
    fi
    mount --bind /proc "$MNT/proc"
    mount --rbind /dev "$MNT/dev"
    mount --make-rslave "$MNT/dev"
    mount --rbind /sys "$MNT/sys"
    mount --make-rslave "$MNT/sys"
    cp /etc/resolv.conf "$MNT/etc/resolv.conf"

    install -m 0644 "$HERE/odile-firstboot.service" "$MNT/etc/systemd/system/odile-firstboot.service"
    say unit "odile-firstboot.service (oneshot, before the tenant gateway)"
    for unit in systemd-networkd.service systemd-network-generator.service \
                systemd-timesyncd.service serial-getty@ttyS0.service \
                odile-firstboot.service odile-seal-provision.service; do
        chroot "$MNT" systemctl enable "$unit" >/dev/null
    done

    say chroot "install-stack.sh ($([ "$GUEST_SMOKE" = 1 ] && echo 'with guest smoke' || echo 'no guest smoke'))"
    chroot_env=(env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root TERM=dumb)
    install_args=(--password "$PASSWORD")
    second_args=(--password "$PASSWORD")
    # The guest smoke and its bench proxy sockets are the QEMU stand-ins; a
    # production image has Caddy and the real boot report, so it takes neither.
    if [ "$GUEST_SMOKE" = 1 ] && [ "$PRODUCTION" != 1 ]; then
        install_args+=(--guest-smoke)
        second_args+=(--guest-smoke)
    fi
    "${chroot_env[@]}" chroot "$MNT" /usr/local/lib/odile-image/install-stack.sh "${install_args[@]}"
    say idempotent "second install-stack run (must print same)"
    "${chroot_env[@]}" chroot "$MNT" /usr/local/lib/odile-image/install-stack.sh "${second_args[@]}"
    detach_chroot_mounts "$MNT"
}

# Everything written per build (or per machine) after the cached rootfs is in
# place: the line's seal_id and boot key, the machine's authorized key, the
# network/hostname files and the out-specific snpreport binaries. None of this
# is cached.
write_per_build_overlay() {
    local MNT=$1
    {
        printf '/dev/mapper/root_crypt / ext4 defaults 0 1\n'
    } > "$MNT/etc/fstab"
    printf 'root_crypt /dev/sda3 none luks\n' > "$MNT/etc/crypttab"
    printf '%s\n' "$GUEST_NAME" > "$MNT/etc/hostname"
    printf '127.0.0.1 localhost %s tenant.odile.test\n%s %s tenant.odile.test\n' \
        "$GUEST_NAME" "$TENANT_IP" "$GUEST_NAME" > "$MNT/etc/hosts"
    if [ "$PRODUCTION" = 1 ]; then
        : > "$MNT/etc/resolv.conf"
        for ns in $TENANT_DNS; do printf 'nameserver %s\n' "$ns" >> "$MNT/etc/resolv.conf"; done
    else
        printf 'nameserver 10.0.2.3\n' > "$MNT/etc/resolv.conf"
    fi
    if [ "$PRODUCTION" = 1 ]; then
        say net "no baked network unit; the measured ip= line configures the interface"
    else
        install -d "$MNT/etc/systemd/network"
        cat > "$MNT/etc/systemd/network/20-odile.network" <<'EOF'
[Match]
Name=en*

[Network]
Address=10.0.2.15/24
Gateway=10.0.2.2
DNS=10.0.2.3
EOF
    fi
    install -d "$MNT/etc/odile"
    printf '%s\n' "$SEAL_ID" > "$MNT/etc/odile/seal-id"
    install -m 0644 "$BOOT/thrownaway-key.pub" "$MNT/etc/odile/boot-key.pub"
    install -d -m 0700 "$MNT/root/.ssh"
    install -m 0600 "$BOOT/thrownaway-key.pub" "$MNT/root/.ssh/authorized_keys"
    install -m 0755 "$SNP" "$MNT/usr/local/lib/odile-image/bench-snpreport"
    if [ -f "$OUT/real-snpreport" ] && [ "$FIRSTBOOT_SEAL" = 0 ]; then
        install -m 0755 "$OUT/real-snpreport" "$MNT/usr/local/lib/odile-image/snpreport"
        say snpreport "Servury's release binary -> /usr/local/lib/odile-image/snpreport (first-boot seal)"
    elif [ "$FIRSTBOOT_SEAL" = 1 ]; then
        install -m 0755 "$SNP" "$MNT/usr/local/lib/odile-image/snpreport"
        say snpreport "the bench stand-in -> /usr/local/lib/odile-image/snpreport (first-boot re-key)"
    else
        say snpreport "no $OUT/real-snpreport (bench build; the first-boot seal unit stays inert)"
    fi
}

if [ -n "$ROOTFS_CACHE" ]; then
    CACHE_KEY=$(rootfs_cache_key)
fi

RAW=$OUT/odile-tenant-sealed.raw
BOOT=$OUT/boot
SEALD=$OUT/sealed
SNP=$OUT/bench-snpreport
CMDLINE_FILE=$BOOT/cmdline
if [ "$PRODUCTION" = 1 ] && [ "$FIRSTBOOT_SEAL" = 1 ]; then
    echo "sealed-image: --production and --first-boot-seal are mutually exclusive" >&2
    exit 2
fi
if [ -n "$CMDLINE_IN" ] && [ "${SEAL_ID_SET:-0}" = 1 ]; then
    echo "sealed-image: --seal-id and --cmdline-file are mutually exclusive" >&2
    exit 2
fi
if [ -n "$CMDLINE_IN" ]; then
    [ -s "$CMDLINE_IN" ] || { echo "sealed-image: no command line at $CMDLINE_IN" >&2; exit 2; }
    # Read it before anything writes boot/cmdline: a rebuild-from-pin call
    # passes the very file this script is about to rewrite.
    GIVEN_CMDLINE=$(head -n 1 "$CMDLINE_IN")
    case " $GIVEN_CMDLINE " in
        *" root=/dev/mapper/root_crypt "*) ;;
        *) echo "sealed-image: $CMDLINE_IN does not start the root on /dev/mapper/root_crypt" >&2; exit 2 ;;
    esac
    case " $GIVEN_CMDLINE " in
        *" seal_id="*) ;;
        *) echo "sealed-image: $CMDLINE_IN has no seal_id= token" >&2; exit 2 ;;
    esac
    case " $GIVEN_CMDLINE " in
        *" bb.key="*) ;;
        *) echo "sealed-image: $CMDLINE_IN has no bb.key= token" >&2; exit 2 ;;
    esac
    # The release installer's boot check (ODL-396) reads the boot report's
    # command line and requires exactly one bb.ip4=; it records the machine's
    # address in /etc/odile/boot-record.json and exits 5 without it. Servury's
    # own line carries bb.ip4/bb.gw4/bb.ip6/bb.gw6/bb.dns, so a composed line
    # must too: a line without them installs the seed, then dies at the boot
    # check with no Caddy and no /verify (measured on ODL-332 round 4).
    IP4S=$(printf '%s\n' "$GIVEN_CMDLINE" | tr ' ' '\n' | sed -n 's/^bb\.ip4=//p' | wc -l)
    [ "$IP4S" -eq 1 ] || {
        echo "sealed-image: $CMDLINE_IN carries $IP4S bb.ip4= token(s); the installer's boot check requires exactly one" >&2
        exit 2
    }
fi
if [ "$DRY_RUN" = 1 ]; then
    if [ -n "$CMDLINE_IN" ]; then
        say would "reuse the measured line in $CMDLINE_IN and the public key already in bb.key= (no keygen)"
    else
        say would "generate a throwaway Ed25519 key, shred its private half, put only the public key in boot/cmdline"
    fi
    say_mirror
    say release "$RELEASE_ID (the measured line's bb.release, from release/release.json)"
    if [ -n "$ROOTFS_CACHE" ]; then
        if cache_available; then
            say cache "key=$CACHE_KEY hit $ROOTFS_CACHE"
            say would "rootfs cache hit: copy the cached tree into the fresh volume, skip debootstrap and install-stack.sh"
        else
            say cache "key=$CACHE_KEY miss $ROOTFS_CACHE"
            say would "rootfs cache miss: debootstrap $SUITE, run install-stack.sh twice, then store the tree under $CACHE_KEY"
        fi
    fi
    say would "truncate $SIZE $RAW and write GPT: bios-boot, 512 MiB ext4 boot, LUKS2 root"
    say would "claim one loop device under the host lock $LOOPLOCK_DIR/odile-loop-<name>.lock and hold it until the disk is built"
    if [ -n "$ROOTFS_CACHE" ] && cache_available; then
        say would "cryptsetup luksFormat the root with a random 64-byte V, then restore the cached rootfs into it (debootstrap skipped)"
    else
        say would "cryptsetup luksFormat the root with a random 64-byte V, then debootstrap $SUITE from that mirror"
    fi
    say clock "systemd-timesyncd (NTP: time.cloudflare.com, 0/1.debian.pool.ntp.org)"
    if [ -n "$ROOTFS_CACHE" ] && cache_available; then
        say would "skip install-stack.sh twice: the cached rootfs already ran them"
    else
        say would "run install-stack.sh twice under chroot ($([ "$GUEST_SMOKE" = 1 ] && echo 'with guest smoke' || echo 'no guest smoke'))"
    fi
    if [ "$PRODUCTION" = 1 ]; then
        say would "serial console: ttyS0 login: prompt (production: no autologin)"
    else
        say would "serial console: ttyS0 autologin tenant (bench drill shell)"
    fi
    say would "install odile-firstboot.service (boot: odile.token -> /seed -> install-stack.sh --seed -> first-visit page)"
    say would "copy the release installer, its signed manifest pair, the release document, the listener and odile-manifest.service from release/ (ODL-472)"
    say would "seal V to boot/cmdline and write /odile/luks-vol.key.sealed on the boot partition"
    say would "prove the sealed key opens the LUKS container before committing"
    if [ "$PRODUCTION" = 1 ]; then
        say would "write the first-boot bootstrap key /odile/luks-bootstrap.key beside the blob (production: the disk seals to the chip on its first boot)"
        say would "install odile-seal-provision.service and Servury's real snpreport, drop the QEMU network unit, resolver: $TENANT_DNS"
    fi
    if [ "$FIRSTBOOT_SEAL" = 1 ]; then
        say would "write the first-boot bootstrap key /odile/luks-bootstrap.key and no blob (bench rehearsal: the hook opens with the build key, the booted system re-keys the volume)"
        say would "install odile-seal-provision.service with the bench stand-in as its snpreport (the first boot re-keys the volume)"
    fi
    say would "write $SEALD/seal.txt"
    exit 0
fi

if [ "$CACHE_ONLY" = 1 ]; then
    [ -n "$ROOTFS_CACHE" ] || {
        echo "sealed-image: --cache-only needs --rootfs-cache DIR" >&2
        exit 2
    }
    command -v rsync >/dev/null 2>&1 || { echo "sealed-image: missing rsync" >&2; exit 2; }
else
    [ -s "$BOOT/vmlinuz" ] && [ -s "$BOOT/initrd.img" ] || {
        echo "sealed-image: $BOOT/{vmlinuz,initrd.img} missing (run sealed-initrd.sh first)" >&2
        exit 2
    }
    [ -x "$SNP" ] || {
        echo "sealed-image: $SNP missing (run sealed-initrd.sh first)" >&2
        exit 2
    }
    for tool in sfdisk losetup flock mkfs.ext4 mount chroot cryptsetup blkid \
                ssh-keygen base64 shred rsync; do
        command -v "$tool" >/dev/null 2>&1 || { echo "sealed-image: missing $tool" >&2; exit 2; }
    done
fi
[ "$(id -u)" -eq 0 ] || { echo "sealed-image: must run as root (loop mounts and chroot)" >&2; exit 2; }

# The host's / is a shared mount (the systemd default). A mount made under a
# shared parent propagates into every other mount namespace on the box, and an
# unmount in ours leaves the peer copies holding the dm device open: measured
# 2026-11-10, `cryptsetup close` answered "still in use" for 60 s, the build
# exited 3, and the mount table of the build's own namespace was empty (the
# holders were other processes' namespaces).
#
# Running `mount --make-rprivate /` in the host namespace is NOT the fix: it
# makes the *host* tree private. Measured 2026-11-10 on this box — the demo
# host's home mount read `private` after the build and its reconcile failed
# until `mount --make-shared` on that mount; a second report had a
# build bind-mounting the host devtmpfs and then `rm -rf`ing it. The build
# therefore re-execs itself inside a private mount namespace before its first
# mount. Everything below — loop partitions, the mapper root, the /proc, /dev
# and /sys bind mounts — lives and dies in that namespace; the host tree is
# never touched.
if [ "${ODILE_SEALED_IN_NS:-0}" != 1 ]; then
    command -v unshare >/dev/null 2>&1 || {
        echo "sealed-image: unshare is missing (util-linux); the build needs a private mount namespace" >&2
        exit 2
    }
    ODILE_SEALED_IN_NS=1 exec unshare -m --propagation private "$0" "${ORIG_ARGS[@]}"
fi
say ns "private mount namespace (unshare -m --propagation private)"
# Belt to the namespace brace: already private here, repeated so a caller that
# reuses the namespace still gets no propagation.
mount --make-rprivate / 2>/dev/null || true

LOOP=""
MAPPER=""
BOOT_MNT=""
HOST_DAMAGE=0
VOLKEY=""
KEYOUT=""
# Every mount point at or under $1, deepest first, straight from
# /proc/self/mounts. `findmnt -R "$MNT"` is not usable here: once the top
# mount is gone it reports nothing even though children are still mounted, and
# the `rm -rf` then recurses through a live /dev or /sys bind and deletes the
# *host's* device nodes (measured 2026-11-10: seven builds, /dev/loop* lost
# each time, the mapper unable to close, and exit 3 masking the damage).
mounts_under() {
    awk -v m="$1" '{ p=$2; gsub(/\\040/, " ", p); if (p == m || index(p, m "/") == 1) print p }' \
        /proc/self/mounts |
        awk '{ print gsub(/\//, "/") " " $0 }' | sort -rn | cut -d' ' -f2-
}

host_nodes_ok() {
    # A device node, not merely a file: a shell redirect recreates a missing
    # /dev/null as an ordinary file, which passes `-e` and hides the damage.
    if ! grep -q '^cgroup2 /sys/fs/cgroup ' /proc/mounts; then
        echo "sealed-image: HOST DAMAGE: /sys/fs/cgroup is not a cgroup2 mount" >&2
        HOST_DAMAGE=1
    fi
    for node in /dev/null /dev/tty /dev/urandom /dev/loop-control; do
        [ -c "$node" ] || { echo "sealed-image: HOST DAMAGE: $node is missing or not a device node" >&2; HOST_DAMAGE=1; }
    done
}

# The build's own `cryptsetup … luksOpen` children, one pid per line.
#
# `luksOpen` creates its dm device at the *end* of the call, so a
# `cryptsetup status` answering "no device" while that child is still running
# means "not yet", not "never" (t_7c129987). The child is a direct child of
# this shell (`/proc/<pid>/task/<pid>/children` is the record — the build sets
# PATH=/usr/sbin:/usr/bin:/sbin:/bin, so a wrapper on PATH cannot intercept the
# call, and a marker line would mean running a copy of the script instead of the
# shipped bytes).
own_luks_open_pids() {
    local pid word cryptsetup_seen luksopen_seen
    local -a kids
    # `$$`, not `$BASHPID`: the caller is `$(own_luks_open_pids)`, and in a
    # command-substitution subshell BASHPID is the subshell's own pid — the
    # child of *this* shell is what we are looking for.
    read -r -a kids < "/proc/$$/task/$$/children" || true
    for pid in "${kids[@]}"; do
        cryptsetup_seen=0
        luksopen_seen=0
        while IFS= read -r -d '' word; do
            case $word in
                cryptsetup|*/cryptsetup) cryptsetup_seen=1 ;;
                luksOpen) luksopen_seen=1 ;;
            esac
        done < "/proc/$pid/cmdline" 2>/dev/null
        if [ "$cryptsetup_seen" = 1 ] && [ "$luksopen_seen" = 1 ]; then
            printf '%s\n' "$pid"
        fi
    done
}

cleanup() {
    set +e
    # Unmount everything under MNT, deepest first: /dev/pts, /dev/shm,
    # /sys/fs/cgroup and friends are separate mounts inside the rbind copies,
    # and the parent cannot go until they do. Lazy unmount is the last resort
    # only: a lazy mount leaves the mapper open and `cryptsetup close` then
    # fails for a minute and blames a leak.
    for _pass in 1 2 3; do
        mapfile -t _targets < <(mounts_under "$MNT")
        [ "${#_targets[@]}" -eq 0 ] && break
        for _target in "${_targets[@]}"; do
            umount "$_target" 2>/dev/null || umount -l "$_target" 2>/dev/null
        done
        sleep 1
    done
    command -v udevadm >/dev/null 2>&1 && udevadm settle --timeout=15 >/dev/null 2>&1
    sync
    sleep 2
    host_nodes_ok
    leftover=$(mounts_under "$MNT" | head -n 1)
    if [ -n "$leftover" ]; then
        echo "sealed-image: $MNT still has a mount at $leftover; leaving the tree in place" >&2
        HOST_DAMAGE=1
        leftover=1
    fi
    # A close immediately after umount can race the kernel's release: measured
    # 2026-11-10, one build left dm-1 and its loop open while exiting 0. Retry,
    # then say so instead of leaking a mapper into the next run.
    # A device node or a /dev/mapper symlink survives the close; ask the
    # mapper and the loop whether they are actually still attached.
    if [ -n "$MAPPER" ]; then
        # One `cryptsetup status` failure is not "no mapping": a `luksOpen` in
        # flight creates the dm device at the end of the call. Measured
        # 2026-12-13 (t_7c129987), a SIGTERM that landed inside `luksOpen`
        # before the device existed took this block's first-probe `break`,
        # `losetup -d` answered 0 under LO_FLAGS_AUTOCLEAR and left the loop
        # bound, and the orphaned `luksOpen` then created
        # /dev/mapper/odile-sealed-<pid> after the build had exited: a mapper
        # and its loop survived the build. So wait (bounded) for the mapping to
        # exist or for this build's own `luksOpen` child to exit, which is the
        # moment the question is decided.
        local _mapper_child="" _mapper_until _mapper_wait _mapper_said
        _mapper_wait=${ODILE_SEALED_MAPPER_WAIT:-30}
        _mapper_until=$((SECONDS + _mapper_wait))
        _mapper_said=""
        while [ "$SECONDS" -lt "$_mapper_until" ]; do
            cryptsetup status "${MAPPER##*/}" >/dev/null 2>&1 && break
            _mapper_child=$(own_luks_open_pids)
            [ -n "$_mapper_child" ] || break
            if [ -z "$_mapper_said" ]; then
                # Said once, and only when there is really a `luksOpen` in
                # flight: the wait can last seconds, and a silent pause reads
                # like a hang. `mapper-wait` is also the line the regression
                # test waits for.
                _mapper_said=1
                say mapper-wait "${MAPPER##*/} has no device yet; waiting up to ${_mapper_wait}s for this build's own luksOpen to create it or exit"
            fi
            sleep 0.2
        done
        if [ -n "$_mapper_child" ] &&
           ! cryptsetup status "${MAPPER##*/}" >/dev/null 2>&1; then
            # The cap expired with the child still running. Nobody will reap it
            # once this shell is gone, and the mapping it is about to create is
            # the leak itself: stop it. SIGKILL, not SIGTERM — a stopped process
            # does not act on SIGTERM until it is continued, and nothing here is
            # going to continue it.
            while IFS= read -r _pid; do
                if [ -n "$_pid" ]; then
                    kill -KILL "$_pid" 2>/dev/null
                fi
            done <<< "$_mapper_child"
            sleep 0.2
        fi
        # Wait for the mapper to disappear, not merely for `close` to return:
        # status can still answer for a moment after the device is gone.
        for _ in $(seq 1 60); do
            cryptsetup status "${MAPPER##*/}" >/dev/null 2>&1 || break
            cryptsetup close "${MAPPER##*/}" >/dev/null 2>&1
            sleep 1
        done
        cryptsetup status "${MAPPER##*/}" >/dev/null 2>&1 && {
            echo "sealed-image: LEAK: ${MAPPER##*/} is still open" >&2
            HOST_DAMAGE=1
        }
    fi
    if [ -n "$BOOT_MNT" ] && mountpoint -q "$BOOT_MNT" 2>/dev/null; then
        umount "$BOOT_MNT" 2>/dev/null
    fi
    [ -n "$BOOT_MNT" ] && rmdir "$BOOT_MNT" 2>/dev/null
    if [ -n "$LOOP" ]; then
        for _ in $(seq 1 60); do
            losetup "$LOOP" >/dev/null 2>&1 || break
            losetup -d "$LOOP" >/dev/null 2>&1
            sleep 1
        done
        if losetup "$LOOP" >/dev/null 2>&1; then
            echo "sealed-image: note: $LOOP still attached; it releases with this process" >&2
        fi
        # The claim's flock is the ownership token: detach first, then release
        # it, so a sibling build cannot take the device mid-detach.
        if [ -n "$LOOPLOCK_FD" ]; then
            flock -u "$LOOPLOCK_FD" 2>/dev/null || true
            exec {LOOPLOCK_FD}>&-
            LOOPLOCK_FD=""
        fi
    fi
    # Never `rm -rf` through a live mount: that is what deleted the host's
    # /dev/loop* nodes on every build before 2026-11-10. $leftover is 1 only
    # when the table above was non-empty.
    if [ "${leftover:-}" = 1 ]; then
        :
    else
        rm -rf "$MNT"
        host_nodes_ok
    fi
    [ -n "$VOLKEY" ] && shred -u "$VOLKEY" 2>/dev/null
    [ -n "$KEYOUT" ] && shred -u "$KEYOUT" 2>/dev/null
    if [ "$HOST_DAMAGE" = 1 ]; then
        exit 3
    fi
}

# The rootfs cache is validated before anything is written to --out in either
# mode: the tmpfs refusal and the --cache-only hit/miss branch touch only
# --rootfs-cache and --rootfs, never the raw disk, the boot key or cmdline.
if [ -n "$ROOTFS_CACHE" ]; then
    prepare_rootfs_cache
fi

# --cache-only (ODL-1129): the same hit/miss branch into a plain directory, no
# disk, no LUKS, no boot files. Warms the cache on the build host and is the
# loop-free test seam. Nothing under --out is created or checked here.
if [ "$CACHE_ONLY" = 1 ]; then
    # The cleanup trap is installed after the non-empty guard: a refusal that
    # tells the caller to pass --force must not let cleanup `rm -rf` the
    # directory it refused to discard.
    if [ -d "$MNT" ] && [ -n "$(ls -A "$MNT" 2>/dev/null)" ]; then
        if [ "$FORCE" = 1 ]; then
            rm -rf "$MNT"
        else
            echo "sealed-image: $MNT is not empty; pass --force to discard it" >&2
            exit 2
        fi
    fi
    trap cleanup EXIT
    mkdir -p "$MNT"
    if cache_available; then
        say cache "key=$CACHE_KEY hit $ROOTFS_CACHE"
        say cache "hit: restoring $(cache_entry_dir)/rootfs into $MNT; skip debootstrap and install-stack.sh"
        restore_cached_rootfs "$(cache_entry_dir)/rootfs" "$MNT"
    else
        say cache "key=$CACHE_KEY miss $ROOTFS_CACHE"
        say cache "miss: debootstrap + install-stack.sh twice, then store under $CACHE_KEY"
        build_rootfs "$MNT"
        store_cached_rootfs "$MNT"
    fi
    say cache-only "rootfs ready at $MNT"
    trap - EXIT
    exit 0
fi

if [ -e "$RAW" ] && [ "$FORCE" != 1 ]; then
    echo "sealed-image: $RAW exists; pass --force to rebuild it" >&2
    exit 2
fi
mkdir -p "$OUT" "$BOOT" "$SEALD"

# 0. The boot key. Either generated and shredded here, or — with
#    --cmdline-file — the public half already named by the measured line.
KEY=$BOOT/thrownaway-key
rm -f "$KEY" "$KEY.pub"
if [ -n "$CMDLINE_IN" ]; then
    BB_KEY=$(printf '%s\n' "$GIVEN_CMDLINE" | tr ' ' '\n' | sed -n 's/^bb.key=//p')
    printf '%s\n' "$BB_KEY" | base64 -d > "$KEY.pub" 2>/dev/null || {
        echo "sealed-image: bb.key= in $CMDLINE_IN is not base64" >&2; exit 2; }
    PUBFP=$(ssh-keygen -lf "$KEY.pub" 2>/dev/null | awk '{print $2}') || {
        echo "sealed-image: bb.key= in $CMDLINE_IN is not an SSH public key" >&2; exit 2; }
    CMDLINE=$GIVEN_CMDLINE
    SEAL_ID=$(printf '%s\n' "$CMDLINE" | tr ' ' '\n' | sed -n 's/^seal_id=//p')
    say key "$PUBFP (reused from the measured line; zero usable user keys)"
else
    say keygen "throwaway Ed25519 boot key (private half shredded)"
    ssh-keygen -q -t ed25519 -N '' -C 'odile-bench throwaway boot key' -f "$KEY"
    PUBFP=$(ssh-keygen -lf "$KEY.pub" | awk '{print $2}')
    BB_KEY=$(base64 -w0 < "$KEY.pub")
    shred -u "$KEY"
    [ ! -e "$KEY" ] || { echo "sealed-image: the throwaway private key survived shred" >&2; exit 1; }
    say key "$PUBFP (private half shredded; zero usable user keys)"
    # The measured line. Every token here is inside the UKI's .cmdline and is
    # the only per-tenant input the bench stand-in derives its key from.
    CMDLINE="root=/dev/mapper/root_crypt ro console=tty0 console=ttyS0,115200 consoleblank=0 systemd.show_status=1 $IP_TOKEN bb.release=$BB_RELEASE bb.host=$GUEST_NAME bb.iid=$IID bb.key=$BB_KEY seal_id=$SEAL_ID"
    # The first-boot channel (ODL-456): the instance id is already bb.iid; the
    # one-time setup token and the seed endpoint are measured alongside it when
    # the caller supplies them. A real tenant's line is composed at provision
    # and the disk sealed to it (--cmdline-file); the bench passes them here.
    if [ -n "${ODILE_SEED_TOKEN:-}" ]; then
        printf '%s' "$ODILE_SEED_TOKEN" | grep -Eq '^[0-9a-f]{64}$' || {
            echo "sealed-image: ODILE_SEED_TOKEN must be 64 lowercase hex" >&2; exit 2; }
        CMDLINE="$CMDLINE odile.token=$ODILE_SEED_TOKEN"
    fi
    if [ -n "${ODILE_SEED_URL:-}" ]; then
        printf '%s' "$ODILE_SEED_URL" | grep -Eq '^https?://[^ ]+$' || {
            echo "sealed-image: ODILE_SEED_URL is not an http(s) URL" >&2; exit 2; }
        CMDLINE="$CMDLINE odile.seed_url=$ODILE_SEED_URL"
    fi
fi
printf '%s\n' "$CMDLINE" > "$CMDLINE_FILE"
say cmdline "seal_id=$SEAL_ID, bb.host=$GUEST_NAME, bb.key=$PUBFP, bb.release=$BB_RELEASE"

# 1. The disk: a 1 MiB BIOS-boot placeholder keeps the kernel's /dev/sda2 and
#    /dev/sda3 names identical to a Blackbox, so the hook's defaults are the
#    paths the boot actually uses.
say create "$RAW ($SIZE)"
rm -f "$RAW"
truncate -s "$SIZE" "$RAW"
sfdisk --quiet "$RAW" <<'EOF'
label: gpt
start=2048, size=2048, type=21686148-6449-6E6F-744E-656564454649, name="bios-boot"
start=4096, size=1048576, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="odile-boot"
start=1052672, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="odile-root"
EOF

# Same order as the --cache-only branch: the non-empty refusal exits before
# the cleanup trap exists, so it leaves --rootfs untouched.
if [ -d "$MNT" ] && [ -n "$(ls -A "$MNT" 2>/dev/null)" ]; then
    if [ "$FORCE" = 1 ]; then
        rm -rf "$MNT"
    else
        echo "sealed-image: $MNT is not empty; pass --force to discard it" >&2
        exit 2
    fi
fi
trap cleanup EXIT

LOOP=""
# One device, claimed under a host-wide per-device flock.
#
# `losetup -Pf --show` reserves nothing: the kernel answers a free number, and
# any process may detach it or bind that number before the attach. Measured
# 2026-12-09T04:27Z: a concurrent `make check` re-key test detached loop0 by
# path while this build was formatting `${LOOP}p3` (`Cannot format device
# /dev/loop0p3`), and a pinned /dev/loop100 then answered `cannot attach
# /dev/loop100` (04:47:15Z) because a killed run still held it. The lock file
# is the suite's own (`/var/lock/odile-loop-<name>.lock`,
# tests/test_sealed_image.py), so the suite skips a device this build holds and
# this build skips one the suite holds. A bound device with no owner whose
# backing file is gone is a leaked loop: it is detached and reused.
[ -d "$LOOPLOCK_DIR" ] || {
    echo "sealed-image: no loop lock directory at $LOOPLOCK_DIR" >&2
    exit 2
}
# `exec {fd}>` against a read-only directory fails, and every device would then
# look "held" — measured 2026-12-09T07:19Z inside odile-bench-register.service:
# /var/lock is a symlink to /run/lock, ProtectSystem=strict mounted it read-only,
# and the build answered "no free loop device after 900s" with ~200 idle devices.
_probe=$LOOPLOCK_DIR/.odile-loop-write-test.$$
( : > "$_probe" ) 2>/dev/null || {
    echo "sealed-image: the loop lock directory $LOOPLOCK_DIR is not writable;" \
         "the unit's ReadWritePaths= must name /run/lock" >&2
    exit 2
}
rm -f "$_probe"
loop_backing() {
    cat "/sys/block/$(basename "$1")/loop/backing_file" 2>/dev/null || true
}
claim_loop() {
    local device name descriptor backing
    for device in /dev/loop[0-9] /dev/loop[0-9][0-9] /dev/loop[0-9][0-9][0-9]; do
        [ -b "$device" ] || continue
        name=${device##*/}
        descriptor=""
        exec {descriptor}>"$LOOPLOCK_DIR/odile-loop-$name.lock" || continue
        if ! flock -n "$descriptor"; then
            exec {descriptor}>&-
            continue
        fi
        backing=$(loop_backing "$device")
        if [ -n "$backing" ] && [ ! -e "${backing% (deleted)}" ]; then
            say leak "$device was bound to $backing, which is gone; detaching it"
            losetup -d "$device" 2>/dev/null || true
            backing=$(loop_backing "$device")
        fi
        if [ -z "$backing" ] && losetup -P "$device" "$RAW"; then
            LOOP=$device
            LOOPLOCK_FD=$descriptor
            return 0
        fi
        exec {descriptor}>&-
    done
    return 1
}
if ! claim_loop; then
    # A concurrent build or `make check` may hold every device for its whole
    # run (the suite's own claim waits up to 900 s for one). Failing at once
    # would refuse the draw for a transient hold; the unit's TimeoutStartSec is
    # an hour, so wait bounded, then name the reason.
    say wait "no free loop device; waiting up to ${LOOP_WAIT}s for one under $LOOPLOCK_DIR"
    deadline=$((SECONDS + LOOP_WAIT))
    until claim_loop; do
        [ "$SECONDS" -ge "$deadline" ] && {
            echo "sealed-image: no free loop device after ${LOOP_WAIT}s: every /dev/loop* is bound or held" >&2
            exit 2
        }
        sleep 1
    done
fi
say loop "$LOOP"
for _ in $(seq 1 40); do
    [ -b "${LOOP}p3" ] && break
    sleep 0.25
done
[ -b "${LOOP}p3" ] || { echo "sealed-image: ${LOOP}p3 never appeared" >&2; exit 1; }

mkfs.ext4 -q -L odile-boot "${LOOP}p2"
BOOT_MNT=$(mktemp -d /var/tmp/odile-boot.XXXXXX)
mount "${LOOP}p2" "$BOOT_MNT"
say boot-part "${LOOP}p2 -> $BOOT_MNT"

VOLKEY=$(mktemp /var/tmp/odile-volkey.XXXXXX)
head -c 64 /dev/urandom > "$VOLKEY"
chmod 600 "$VOLKEY"
say luks "luksFormat ${LOOP}p3 (LUKS2, V is the only keyslot)"
cryptsetup --batch-mode --type luks2 --key-file "$VOLKEY" --label odile-root luksFormat "${LOOP}p3"
# The trap has to know the mapper it is about to create *before* the command
# that creates it. Measured 2026-12-10 (t_a7a1bac5): a SIGTERM that lands while
# `luksOpen` runs is handled at the next command boundary — which is before the
# assignment that used to sit below — so cleanup saw MAPPER empty, never closed
# the mapping `luksOpen` had just made, and the dm device then held ${LOOP}p3
# open: `losetup -d` answered 0 (LO_FLAGS_AUTOCLEAR) and left the loop bound,
# and the build's own "it releases with this process" was false. Two runs of
# LoopClaimTests left a loop and a mapper on the host that way.
MAPPER=/dev/mapper/odile-sealed-$$
cryptsetup --key-file "$VOLKEY" luksOpen "${LOOP}p3" "odile-sealed-$$"
mkfs.ext4 -q -L odile-root "$MAPPER"
mkdir -p "$MNT"
mount "$MAPPER" "$MNT"
say mount "$MAPPER -> $MNT"

# The rootfs: a cache hit restores the release's tree into this fresh LUKS
# volume; a miss builds it (debootstrap + install-stack.sh twice) and stores
# it under the key. The per-machine state is written after either path.
if [ -n "$ROOTFS_CACHE" ]; then
    if cache_available; then
        say cache "key=$CACHE_KEY hit $ROOTFS_CACHE"
        say cache "hit: restoring $(cache_entry_dir)/rootfs into $MNT; skip debootstrap and install-stack.sh"
        restore_cached_rootfs "$(cache_entry_dir)/rootfs" "$MNT"
    else
        say cache "key=$CACHE_KEY miss $ROOTFS_CACHE"
        say cache "miss: debootstrap + install-stack.sh twice, then store under $CACHE_KEY"
        build_rootfs "$MNT"
        store_cached_rootfs "$MNT"
    fi
else
    build_rootfs "$MNT"
fi
write_per_build_overlay "$MNT"

# 2. Seal V to the command line and write the blob on the boot partition.
KEY_ID=$("$SNP" --cmdline-file "$CMDLINE_FILE" --key-id)
BLOB=$BOOT/luks-vol.key.sealed
"$SNP" --cmdline-file "$CMDLINE_FILE" --seal "$VOLKEY" "$BLOB"
mkdir -p "$BOOT_MNT/odile"
if [ "$FIRSTBOOT_SEAL" = 1 ]; then
    # The rehearsal of a real first boot: the disk carries the build-time
    # bootstrap key and NO blob, which is the state a Blackbox sees (a build
    # host cannot seal to a chip that is not there). The hook opens with the
    # bootstrap key and says `opened-bootstrap`; the booted system's
    # bb-sealed-provision re-keys the volume and seals V to this "chip".
    install -m 0600 "$VOLKEY" "$BOOT_MNT/odile/luks-bootstrap.key"
    say bootstrap "/odile/luks-bootstrap.key (first boot only; the first boot re-keys the volume)"
else
    install -m 0600 "$BLOB" "$BOOT_MNT/odile/luks-vol.key.sealed"
    printf '0\n' > "$BOOT_MNT/odile/luks-vol.keyslot"
    chmod 600 "$BOOT_MNT/odile/luks-vol.keyslot"
fi

# 3. The round trip, before the disk is committed: unseal the blob with the
#    command line, and ask LUKS whether those bytes open the container.
KEYOUT=$(mktemp /var/tmp/odile-keyout.XXXXXX)
chmod 600 "$KEYOUT"
"$SNP" --cmdline-file "$CMDLINE_FILE" --unseal "$BLOB" "$KEYOUT"
cmp -s "$VOLKEY" "$KEYOUT" || { echo "sealed-image: the unsealed key is not V" >&2; exit 1; }
cryptsetup luksOpen --test-passphrase --key-file "$KEYOUT" "${LOOP}p3" || {
    echo "sealed-image: the sealed key does not open the LUKS container" >&2
    exit 1
}
say verify "seal -> unseal -> luksOpen --test-passphrase on ${LOOP}p3"
# ODL-332: the first boot of a real tenant has no chip-sealed blob yet (this
# host has no AMD PSP). The as-built volume key goes on the boot partition
# beside the blob; the hook uses it only when the blob is absent or does not
# unseal, and the booted system's odile-seal-provision replaces it with a
# chip-derived one: the volume is re-keyed (a new master key on the guest,
# which removes this keyslot and the build-time volume key with it), V is
# sealed to the chip and this file is shredded. It is not a standing
# credential: it is dead after the first boot, and the disk it opens is the
# fresh, publicly downloadable image.
if [ "$PRODUCTION" = 1 ]; then
    install -m 0600 "$VOLKEY" "$BOOT_MNT/odile/luks-bootstrap.key"
    say bootstrap "/odile/luks-bootstrap.key (first boot only; the first boot re-keys the volume)"
fi
shred -u "$KEYOUT"
KEYOUT=""
shred -u "$VOLKEY"
VOLKEY=""

sync
cleanup
trap - EXIT
LOOP=""
MAPPER=""
BOOT_MNT=""
rm -rf "$MNT"

# The pin names the disk by hash; 8 GiB of zeros and a small root read fast.
DISK_SHA=$(sha256sum "$RAW" | cut -d' ' -f1)
{
    printf 'seal_id=%s\n' "$SEAL_ID"
    printf 'cmdline=%s\n' "$CMDLINE"
    printf 'cmdline_sha256=%s\n' "$(sha256sum "$CMDLINE_FILE" | cut -d' ' -f1)"
    printf 'key_id=%s\n' "$KEY_ID"
    printf 'blob_sha256=%s\n' "$(sha256sum "$BLOB" | cut -d' ' -f1)"
    printf 'keyslot=0\n'
    printf 'boot_key=%s\n' "$PUBFP"
    printf 'boot_key_pub=%s\n' "$(cat "$BOOT/thrownaway-key.pub")"
    printf 'private_half=shredded\n'
    printf 'production=%s\n' "$([ "$PRODUCTION" = 1 ] && echo yes || echo no)"
    if [ "$PRODUCTION" = 1 ]; then
        printf 'bootstrap_key=/odile/luks-bootstrap.key\n'
        printf 'first_boot_seal=odile-seal-provision.service (reencrypts the volume with a guest key, removes the build keyslot, seals V, shreds the bootstrap key)\n'
        printf 'resolver=%s\n' "$TENANT_DNS"
    fi
    if [ "$FIRSTBOOT_SEAL" = 1 ]; then
        printf 'bootstrap_key=/odile/luks-bootstrap.key\n'
        printf 'first_boot_seal=odile-seal-provision.service (bench stand-in; reencrypts the volume with a guest key, removes the build keyslot, seals V, shreds the bootstrap key)\n'
    fi
    printf 'disk=%s\n' "$RAW"
    printf 'disk_sha256=%s\n' "$DISK_SHA"
} > "$SEALD/seal.txt"

say sealed "$BLOB ($(stat -c %s "$BLOB") bytes)"
if [ "$PRODUCTION" = 1 ]; then
    # A production image's UKI step is also its pin step (ODL-947): uki.sh
    # writes the pin and places it inside this disk, so no fourth command can be
    # forgotten between them. The disk is opened with its bootstrap key, so the
    # step needs root.
    say next "sudo ./deploy/image/uki.sh --in $(printf '%q' "$OUT") --sign --pin $(printf '%q' "$OUT/tenant-image.pin")"
    say next "  (the pin is written and placed inside the disk; a production build without it is refused)"
else
    say next "./deploy/image/uki.sh --in $(printf '%q' "$OUT") --sign"
fi
