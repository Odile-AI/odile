#!/bin/sh
# Apply (or revert) the tracked gateway patches on a Hermes checkout.
#
# ADR-008 §6: the behaviour change *was* a patch to the Hermes checkout, following the
# t_0284f0cf practice — edit the checkout, save the diff as a tracked artifact, and re-apply it
# after a `hermes update` if its autostash conflicts. The patches touched disjoint files, so name
# order was the order (0001 first; 0002 could land before or after it).
#
# Retired 11 December 2026 (t_62997dfb, ADR-011 §3.4.5): the three behaviours ride the fork
# branch `odile/v1.0.0`'s commits (b83ebb22834, fc41600a53d), and `patches/` is empty. This
# script stays as the §6 deploy step because over an empty `patches/` it prints `no patches` and
# exits 0, so the post-update sequence is safe to run; the pin card t_6e5d4367 deletes it.
#
# Every patch is checked with `git apply --check` before anything is written, and a patch that is
# already applied is reported, not re-applied — running this twice is a no-op. `--dry-run` prints
# what would happen and writes nothing.
#
#   ./deploy/hermes-gateway/apply-patches.sh                  # apply, in name order
#   ./deploy/hermes-gateway/apply-patches.sh --dry-run        # say what would change
#   ./deploy/hermes-gateway/apply-patches.sh --reverse        # revert (newest first is not needed:
#                                                             #  the files are disjoint)
#   HERMES_CHECKOUT=/path ./deploy/hermes-gateway/apply-patches.sh
#
# Then restart the unit so the serving gateway runs the patched start path:
#   systemctl --user restart hermes-gateway
#   python3 deploy/hermes-gateway/check-takeover.py
#
# Exit 0 when every patch is applied (or reverted) and 1 when one neither applies nor reverses
# cleanly — an update that moved the code under the patch.
set -eu

unset CDPATH
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
checkout=${HERMES_CHECKOUT:-/root/.hermes/hermes-agent}
reverse=0
dry_run=0

usage() {
    cat <<'EOF'
usage: apply-patches.sh [--reverse] [--dry-run] [--checkout PATH]

  (no flag)      apply patches/*.patch in name order (already-applied ones are reported)
  --reverse      revert them
  --dry-run, -n  print what would change; write nothing
  --checkout     Hermes checkout to patch (default: $HERMES_CHECKOUT or /root/.hermes/hermes-agent)

Exit 0 when every patch is applied (or reverted), 1 when one neither applies nor reverses cleanly.
EOF
}

while [ $# -gt 0 ]; do
    case $1 in
        --reverse) reverse=1 ;;
        --dry-run|-n) dry_run=1 ;;
        --checkout) shift; checkout=${1:?--checkout needs a path} ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

if [ ! -d "$checkout" ]; then
    echo "no Hermes checkout at $checkout (set HERMES_CHECKOUT); nothing to patch" >&2
    exit 1
fi

rc=0
found=0
for patch in "$here"/patches/*.patch; do
    [ -f "$patch" ] || continue
    found=1
    name=$(basename "$patch")
    if [ "$reverse" -eq 1 ]; then
        if git -C "$checkout" apply --reverse --check "$patch" 2>/dev/null; then
            if [ "$dry_run" -eq 1 ]; then
                echo "would revert  $name"
            else
                git -C "$checkout" apply --reverse "$patch"
                echo "reverted      $name"
            fi
        elif git -C "$checkout" apply --check "$patch" 2>/dev/null; then
            echo "already reverted  $name"
        else
            echo "FAILED        $name neither reverses nor applies cleanly (checkout moved?)" >&2
            rc=1
        fi
    else
        if git -C "$checkout" apply --check "$patch" 2>/dev/null; then
            if [ "$dry_run" -eq 1 ]; then
                echo "would apply   $name"
            else
                git -C "$checkout" apply "$patch"
                echo "applied       $name"
            fi
        elif git -C "$checkout" apply --reverse --check "$patch" 2>/dev/null; then
            echo "already applied  $name"
        else
            echo "FAILED        $name neither applies nor reverses cleanly (an update moved the code?)" >&2
            rc=1
        fi
    fi
done

if [ "$found" -eq 0 ]; then
    echo "no patches in $here/patches"
fi

if [ "$rc" -eq 0 ] && [ "$dry_run" -eq 0 ]; then
    echo
    echo "Next: systemctl --user restart hermes-gateway"
    echo "      python3 $here/check-takeover.py"
fi
exit "$rc"
