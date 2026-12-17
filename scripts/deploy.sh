#!/bin/sh
# Deploy this project directory to the runtime and restart the service.
#   ./scripts/deploy.sh        apply
#   ./scripts/deploy.sh -n     dry run
#   ./scripts/deploy.sh --allow-behind   deploy an old checkout (rollback only)
set -e
# The entry point lives in scripts/ — in this checkout and in the published
# tree, where tools/build_public_tree.py MOVEs the root entry point here.
# Resolve the repository root from the script's own path, not the caller's cwd:
# `dirname "$0"` alone is `scripts/`, and the rsync below would then copy the
# scripts directory over /opt/odile (measured 2026-11-14: 1305 file deletions
# planned, including app.py and every page under web/).
SCRIPT_DIR=$(unset CDPATH; cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR/.."
# A copy of this script outside scripts/ resolves one level too high (at the
# checkout root, `..` is /root). Refuse before any probe or write rather than
# rsync the wrong tree with --delete.
if [ ! -f app.py ]; then
  echo "deploy: refused: $(pwd) is not the repository root (no app.py; run scripts/deploy.sh from the checkout)" >&2
  exit 1
fi
# The HQ-only-tools rule ships beside the entry point. A checkout missing it
# would silently fall back to shipping a worktree's private tools, so refuse
# before the guard or any write rather than deploy without the rule.
HQ_TOOLS_SCRIPT=$SCRIPT_DIR/hq_tools.sh
if [ ! -x "$HQ_TOOLS_SCRIPT" ]; then
  echo "deploy: refused: $HQ_TOOLS_SCRIPT is missing (scripts/deploy.sh and scripts/hq_tools.sh ship together)" >&2
  exit 1
fi

DRY=0
ALLOW_BEHIND=0
for arg in "$@"; do
  case "$arg" in
    -n|--dry-run) DRY=1 ;;
    --allow-behind) ALLOW_BEHIND=1 ;;
    -h|--help)
      echo "usage: ./scripts/deploy.sh [-n|--dry-run] [--allow-behind]"
      echo "  -n, --dry-run    print the plan and write nothing; the main guard still runs"
      echo "  --allow-behind   deploy even though HEAD does not contain main (rollback only)"
      exit 0
      ;;
    *)
      echo "deploy: unknown argument: $arg (try --help)" >&2
      exit 2
      ;;
  esac
done

echo "→ source  $(pwd)"
echo "→ runtime /opt/odile"

# Production is main-only: /opt/odile must come from a tree that contains main,
# or a branch deploy silently removes every card merged after the branch forked.
# Measured 2026-11-11: two deploys from pre-merge trees left /opt/odile without
# app.py's /roadmap route and without tools/roadmap_page.py, and the page
# answered 404 until a main deploy. Refuse before the first write (the group
# check and the rsync both come later), name the commits that are missing, and
# keep --allow-behind for a deliberate rollback (docs/runbooks/deploy.md §6).
if ! command -v git >/dev/null 2>&1; then
  echo "deploy: refused: git is not installed, so the deployer cannot prove HEAD contains main" >&2
  exit 1
fi
if ! git rev-parse --git-dir >/dev/null 2>&1; then
  echo "deploy: refused: $(pwd) is not a git checkout; production deploys from main" >&2
  exit 1
fi
MAIN_REF=refs/heads/main
if ! git rev-parse --verify --quiet "$MAIN_REF" >/dev/null; then
  echo "deploy: refused: no local main branch in $(pwd); production deploys from main" >&2
  exit 1
fi
if ! git rev-parse --verify --quiet HEAD >/dev/null; then
  echo "deploy: refused: this checkout has no commit at HEAD; production deploys from main" >&2
  exit 1
fi
HEAD_SHA=$(git rev-parse --short HEAD)
MAIN_SHA=$(git rev-parse --short "$MAIN_REF")
if git merge-base --is-ancestor "$MAIN_REF" HEAD; then
  echo "→ guard   HEAD $HEAD_SHA contains main $MAIN_SHA"
elif [ "$ALLOW_BEHIND" -eq 1 ]; then
  echo "deploy: warning: HEAD $HEAD_SHA does not contain main $MAIN_SHA; deploying anyway (--allow-behind)" >&2
else
  MISSING_COUNT=$(git rev-list --count "HEAD..$MAIN_REF")
  MISSING=$(git log -n 10 --format='%h %s' "HEAD..$MAIN_REF" \
    | awk 'NR == 1 { printf "%s", $0; next } { printf ", %s", $0 }')
  if [ "$MISSING_COUNT" -gt 10 ]; then
    MISSING="$MISSING, (+$((MISSING_COUNT - 10)) more)"
  fi
  echo "deploy: refused: HEAD $HEAD_SHA does not contain main $MAIN_SHA; $MISSING_COUNT commit(s) missing: $MISSING; deploy from main or a checkout that contains it, or pass --allow-behind for a deliberate rollback (docs/runbooks/deploy.md §6)" >&2
  exit 1
fi

# scripts/deploy.sh installs the tree root:odile 0750 so odile.service keeps its group
# read and any other uid gets nothing. Without the group, `install -d` would
# fail after the rsync has already rewritten the tree; fail before any write.
getent group odile >/dev/null 2>&1 || {
  echo "deploy: group odile does not exist (installer/odile_install.py creates it)" >&2
  exit 1
}

# HQ-only paths (ODL-347-F1-F1). `tools/` is mixed: its tracked files ship with
# the tree, but every file `.git/info/exclude` hides is private machinery that
# exists only in the HQ checkout — `tools/roadmap_page.py` is the generator
# odile-roadmap.service executes, from HQ (`%h/odile/tools/roadmap_page.py`
# since 5446227). `docs/backlog.yaml` is the same kind of input, and the unit
# reads it from HQ too (`--backlog %h/odile/docs/backlog.yaml`). A card worktree
# carries its own copy of a hidden tool (the same exclude file hides it there
# too, so `git status` stays clean), but its checkout does not hold the backlog
# at all, so a plain `rsync --delete` both installed the stale copy and deleted
# the backlog.
# Measured 2026-11-23: ODL-949's deploy from .worktrees/t_a0e1fdb5 rsynced its
# pre-card generator (a2957af5…) over /opt/odile's fixed bytes (5f84c3e0…), and
# the next tick served the reverted page; ODL-347-F1-F1's own deploy from
# .worktrees/t_d0d4b865 deleted /opt/odile/docs/backlog.yaml and the roadmap
# unit exited 2 until it was restored. Rule: the deployed tree runs HQ's copy.
# `git rev-parse --git-common-dir` is shared by every worktree of this
# repository, so its parent is the HQ checkout whichever tree this deploy runs
# from; the hidden paths are excluded from the transfer and installed from there
# after it.
#
# `exclude` also prints every unit input /opt/odile already holds, so a checkout
# that hides nothing (a standalone clone) cannot delete the deployed copies with
# `rsync --delete`. It reports failure, and this assignment aborts the deploy
# before the rsync, rather than falling back to an empty exclusion list.
HQ_ROOT=$(unset CDPATH; cd -- "$(git rev-parse --path-format=absolute --git-common-dir)/.." && pwd)
HQ_TOOLS=$("$HQ_TOOLS_SCRIPT" exclude /opt/odile "$HQ_ROOT")

# The seed service runs /opt/odile/seed/seed.py; its hash before this deploy
# lets the deployer restart it only when the module it runs actually changed.
PREV_SEED=$(sha256sum /opt/odile/seed/seed.py 2>/dev/null | cut -d' ' -f1 || true)

# docs/growth is a host-only workspace (queue, log, research, assets) written by
# the growth cron jobs. It is not in git, so --delete must not remove it.
# .worktrees holds transient git worktree copies; never ship or delete them.
# Neither entry point ships. The tracked one is scripts/deploy.sh; this host
# also keeps a root-level copy of it (listed in .git/info/exclude). The paths
# are anchored to the transfer root, so a deploy from either layout leaves both
# out of /opt/odile and --delete cannot remove the copy that is not the rsync
# source.
set -- \
  --exclude '.git' \
  --exclude '.worktrees' \
  --exclude 'build' \
  --exclude '/deploy.sh' \
  --exclude '/scripts/deploy.sh' \
  --exclude 'docs/growth' \
  --exclude 'IDEA.md' \
  --exclude 'PROJECT.md' \
  --include '/tests/' \
  --include '/tests/fixtures/' \
  --include '/tests/fixtures/amd/' \
  --include '/tests/fixtures/amd/***' \
  --exclude '/tests/**' \
  --exclude '__pycache__'
# Every HQ-only path is excluded by its root-anchored path: the deployed tree
# keeps the copy it already has, and the install below replaces it with HQ's.
# `--delete` does not remove an excluded path, which is why the install, not
# the rsync, is what converges the file.
for tool in $HQ_TOOLS; do
  set -- "$@" --exclude "/$tool"
done
if [ "$DRY" -eq 1 ]; then
  set -- --dry-run --itemize-changes "$@"
fi
rsync -a --delete "$@" ./ /opt/odile/

if [ "$DRY" -eq 1 ]; then
  if [ -n "$HQ_TOOLS" ]; then
    echo "would keep /opt/odile's copies of the HQ-only paths and install HQ's from $HQ_ROOT (tools/ and docs/backlog.yaml); a worktree's copy never lands:"
    "$HQ_TOOLS_SCRIPT" install --dry-run "$HQ_ROOT" /opt/odile
  else
    echo "hq-tools: no HQ-only paths at $HQ_ROOT and /opt/odile holds none; nothing to exclude or install"
  fi
  echo "would install odile-attest-refresh.service and .timer, plus the"
  echo "odile.service drop-in that writes the report through the atomic wrapper"
  echo "would install /opt/odile as root:odile 0750 (an unprivileged uid cannot read it)"
  echo "would enable odile-attest-refresh.timer and refresh the report once"
  echo "would install, enable and probe the seed service and its /seed route:"
  /usr/bin/python3 deploy/seed/deploy_seed.py --dry-run --previous-seed-sha "$PREV_SEED"
  echo "would install odile-claim.service and odile-claim.timer"
  echo "would create /root/.odile/hetzner and /root/.odile/keys (0700 root) for the worker"
  echo "would enable and start odile-claim.timer"
  echo "would install odile-keys-usage.service and odile-keys-usage.timer"
  echo "would enable and start the provider credit read (odile-keys-usage.timer, every five minutes)"
  echo "would install, enable and run odile-roadmap.service and odile-roadmap.timer"
  echo "(every fifteen minutes; the page is written to /var/lib/odile/roadmap.html)"
  echo "would record the checkout's short sha at /var/lib/odile/roadmap-source"
  echo "would install odile-purge.service and odile-purge.timer (daily, Persistent=true)"
  echo "would enable and start odile-purge.timer (one due run now: the rows whose purge_after has passed)"
  echo "would install odile-mailer.service and odile-mailer.timer (every minute, Persistent=true)"
  echo "would enable and start odile-mailer.timer, and run one mailer tick over both outboxes"
  echo "would install /etc/sudoers.d/odile-delete (one program, one verb) and the odile.service delete-verb drop-in"
  echo "dry run only — nothing installed, service untouched"
  exit 0
fi

# The deployed tree is the roadmap (docs/backlog.yaml), the claims deck and the
# deploy scripts, not the product: no unprivileged uid may read it. `rsync -a`
# rewrites the destination root's mode from the checkout on every run
# (measured: 0750 back to 0755 on a redeploy), so this runs after the rsync,
# not once at install. odile.service runs as odile:odile and reads through the
# group; the mode is asserted here so a changed rsync flag fails the deploy
# loudly instead of silently reopening the tree.
install -d -o root -g odile -m 0750 /opt/odile
TREE=$(stat -c '%a %U:%G' /opt/odile)
if [ "$TREE" != "750 root:odile" ]; then
  echo "deploy: /opt/odile is $TREE, expected 750 root:odile" >&2
  exit 1
fi

# Converge the HQ-only paths (ODL-347-F1-F1). The rsync excluded them, so a
# worktree's stale copy never landed and a source tree without them could not
# have deleted them; this install is what makes /opt/odile's tools/ and
# docs/backlog.yaml the HQ checkout's. Idempotent: a converged host prints
# `same` and writes nothing.
"$HQ_TOOLS_SCRIPT" install "$HQ_ROOT" /opt/odile

install -m 644 odile.service /etc/systemd/system/odile.service
install -d -m 755 /etc/systemd/system/odile.service.d
install -m 644 deploy/attest-refresh/odile-service-atomic.conf \
  /etc/systemd/system/odile.service.d/attest-atomic.conf
install -m 644 deploy/attest-refresh/odile-attest-refresh.service \
  /etc/systemd/system/odile-attest-refresh.service
install -m 644 deploy/attest-refresh/odile-attest-refresh.timer \
  /etc/systemd/system/odile-attest-refresh.timer
install -m 644 deploy/claim-worker/odile-claim.service \
  /etc/systemd/system/odile-claim.service
install -m 644 deploy/claim-worker/odile-claim.timer \
  /etc/systemd/system/odile-claim.timer
# The console's provider credit read (ODL-963). Root, because the read needs
# the rotating management credential; its snapshot at /var/lib/odile is 0644
# for the web service. No path needs creating: /var/lib/odile is the web
# service's and /root/.odile exists before any config lives there.
install -m 644 deploy/keys-usage/odile-keys-usage.service \
  /etc/systemd/system/odile-keys-usage.service
install -m 644 deploy/keys-usage/odile-keys-usage.timer \
  /etc/systemd/system/odile-keys-usage.timer
# The claim path mints the tenant's backup pair (ODL-924) and writes the store
# of record (/root/.odile/hetzner/odile-<slug>.env) and the pair's keys
# (/root/.odile/keys/<slug>/). The unit's ReadWritePaths names both trees; a
# ReadWritePaths= path that does not exist is a 226/NAMESPACE start failure, so
# create them before the timer can run the worker. /var/lib/odile is the web
# service's and already exists.
install -d -o root -g root -m 0700 /root/.odile/hetzner /root/.odile/keys
# ADR-009: the claim worker can recycle a freed machine. Its build scratch is
# disk-backed (the pair is 9.5 GB; a tmpfs cannot hold it) and the published
# pair lands under /srv/odile-releases. The unit binds
# /var/lib/odile/recycle over /var/tmp/odile-build and names both in
# ReadWritePaths, so both must exist before the first start (226/NAMESPACE).
install -d -o root -g root -m 0700 /var/lib/odile/recycle
install -d -o root -g root -m 0755 /srv/odile-releases
install -m 644 deploy/roadmap/odile-roadmap.service \
  /etc/systemd/system/odile-roadmap.service
install -m 644 deploy/roadmap/odile-roadmap.timer \
  /etc/systemd/system/odile-roadmap.timer
# The 30-day backup purge (ODL-964; re-cut by ODL-982). The timer is the whole
# of the "keep30" choice — `docs/CLAIMS.md` §1 *Money and place*'s 30-day row:
# every destroyed row left with a purge_after by the account page, the console
# or a hand-run destroy is deleted by ODL-935's exit, once a day, and a failed
# row is retried by the next run. Root, because the exit reads /root/.odile.
install -m 644 deploy/purge/odile-purge.service \
  /etc/systemd/system/odile-purge.service
install -m 644 deploy/purge/odile-purge.timer \
  /etc/systemd/system/odile-purge.timer
# The outbox mailer (ODL-983). The account emails were queued as files and
# nothing submitted them; one root oneshot now drains both outboxes every minute
# through the host's own sendmail, so OpenDKIM signs each message. It reads no
# credential and writes only under /var/lib/odile and the bench state.
install -m 644 deploy/mailer/odile-mailer.service \
  /etc/systemd/system/odile-mailer.service
install -m 644 deploy/mailer/odile-mailer.timer \
  /etc/systemd/system/odile-mailer.timer
# The console's one root verb (ODL-964). odile.service runs as uid odile; the
# provider, Cloudflare and NEAR AI credentials are 0600 root under /root/.odile,
# so `POST /admin/delete` runs the same `odilectl destroy` a human runs through
# one sudoers rule (no shell, one verb) and one drop-in that moves exactly the
# three sandbox knobs a setuid child needs. visudo parses it before it lands:
# a malformed rule would otherwise leave a host that cannot sudo at all.
install -m 644 deploy/console/odile-service-delete.conf \
  /etc/systemd/system/odile.service.d/delete-verb.conf
install -m 440 deploy/console/odile-delete.sudoers /etc/sudoers.d/odile-delete
if ! visudo -cf /etc/sudoers.d/odile-delete >/dev/null; then
  echo "deploy: /etc/sudoers.d/odile-delete did not parse; removing it" >&2
  rm -f /etc/sudoers.d/odile-delete
  exit 1
fi
systemctl daemon-reload
# The web service owns the queue file: it creates /var/lib/odile/waitlist.db on
# boot, and the claim worker (root) relies on that ownership for the WAL it
# writes beside it. Restart odile before the timer can run the worker.
systemctl restart odile
systemctl enable --now odile-attest-refresh.timer
systemctl start odile-attest-refresh.service

# The seed service and its /seed route (ODL-204, carried by ODL-332's
# follow-up). Idempotent: a converged host prints `same` and writes nothing.
# A missing or world-readable credential stops the deploy here, loudly.
/usr/bin/python3 deploy/seed/deploy_seed.py --previous-seed-sha "$PREV_SEED"

# The claim worker (ODL-220 follow-up). The timer is what makes a paid claim
# become a machine without a human; enable it after the web service has the
# queue file and start one run so the deploy itself proves the wiring.
systemctl enable --now odile-claim.timer
systemctl start odile-claim.service

# The provider credit read (ODL-963). The timer is what keeps the console's
# snapshot fresh; one run now proves the credential, the join and the write.
systemctl enable --now odile-keys-usage.timer
systemctl start odile-keys-usage.service

# The backup purge (ODL-964). Daily at 05:10Z; one due run now proves the verb,
# the config and the row selection — normally "nothing due", and a row whose
# purge_after has passed is deleted here or by the next 05:10 run.
systemctl enable --now odile-purge.timer
systemctl start odile-purge.service

# The outbox mailer (ODL-983). The timer is the whole of "the confirmation and
# ready emails need no operator"; one tick now proves the unit, sendmail and
# both outboxes, and prints the line the deploy's record carries. A host with
# no bench prints `absent (skipped)` for the second outbox, which is expected.
systemctl enable --now odile-mailer.timer
systemctl start odile-mailer.service
journalctl -u odile-mailer.service --no-pager -n 3 -o cat || true

# The roadmap page (ODL-490). /opt/odile carries no .git — the rsync excludes
# it — so the footer's source sha is recorded here, from the checkout this
# deploy ran from, and the generator reads it. The page is generated state:
# app.py serves the file, or one line of 503 until the first run writes it.
git rev-parse --short HEAD > /var/lib/odile/roadmap-source
chmod 644 /var/lib/odile/roadmap-source
systemctl enable --now odile-roadmap.timer
systemctl start odile-roadmap.service
sleep 1
systemctl is-active odile
systemctl is-active odile-attest-refresh.timer
systemctl is-active odile-claim.timer
systemctl is-active odile-keys-usage.timer
systemctl is-active odile-purge.timer
systemctl is-active odile-mailer.timer
systemctl is-active odile-roadmap.timer
curl -s -o /dev/null -w "page %{http_code}\n" https://odile.fyi/
curl -s -o /dev/null -w "verify %{http_code}\n" https://odile.fyi/verify
curl -s -o /dev/null -w "roadmap %{http_code}\n" https://odile.fyi/roadmap

# The cut is not published until both routes serve it (docs/runbooks/update.md
# §5): the root route is app.py reading <tree>/release and the archive route is
# Caddy over /srv/odile-releases/release-<id>/. Publish the archive with
# deploy/caddy/deploy_releases.py --publish-release release before this deploy;
# a same-id re-cut that forgot it fails here instead of leaving two live
# documents under one id.
/usr/bin/python3 deploy/caddy/deploy_releases.py --check-release
