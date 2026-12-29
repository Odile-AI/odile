#!/usr/bin/env bash
# The one command for a Hermes upgrade on HQ (ODL-1044).
#
#   tools/hq_upgrade.sh --check                      # is the box healthy, is there a release?
#   tools/hq_upgrade.sh --check --release v1.0.3     # dry run: is the branch ready to land it?
#   tools/hq_upgrade.sh --release v1.0.3             # stage, land, restart, verify
#
# What it refuses, and why:
#   * a live board (`tools/restart_window.py --for update` non-zero);
#   * a live `hermes update` marker/lock/claim (a pid that `ps -p` proves alive);
#   * `--force` — the wrapper never passes it anywhere, and never receives it;
#   * a checkout that is not the newest `odile/v*` fork branch, a detached HEAD
#     (except a release tag a local `odile/v*` branch already contains: that is
#     `hermes update`'s landing, and the wrapper switches back onto the branch),
#     or a dirty tree.
#
# What it never does: run `hermes update`, check out the release tag, detach
# HEAD, or call a switch to an older branch an upgrade. If the fork branch does
# not contain the release (`git merge-base --is-ancestor` false) it stages the
# merge in a scratch clone under /var/tmp, leaves HQ where it is, and exits 3
# with `staged, rebase needed` plus the name of the rebase card to file.
#
# The rerun lands. When the release is not contained in the running branch but a
# tree that holds it exists — the completed stage for that tag, a local
# `odile/v*` branch, or a branch on a fork remote (fetched, never pushed) — the
# wrapper fetches it into a local `odile/<tag>` branch and switches HQ onto it
# (a `--ff-only` when the branch is already named for the release), then runs the
# landing below. It never checks the release tag out, so HQ is never detached and
# never on a bare upstream tree; and it moves only forward: a landing whose tree
# sits below a newer local fork branch is refused, not called an upgrade.
#
# The landing order is the postmortem's (docs/ops/POSTMORTEM-2026-12-10-hermes-v1.0.0.md
# section 6), because a restart certifies whatever tree it finds:
#   gate -> checker on the tree -> pm install + webapp build -> the owed tail
#   cleared -> gateway restart (transient unit outside the gateway cgroup) ->
#   gateway_state.json code_sha == HEAD -> serve restart last -> 9119 health ==
#   HEAD -> resume the board -> `hermes -z` canary.
# The gateway's booted commit is read from its own runtime record
# ($HERMES_HOME/gateway_state.json: code_sha, a live pid, gateway_state running
# or degraded, a fresh updated_at), never from the retired Webapp listener.
# Exit 0 means the gateway record and serve report the branch HEAD and a fresh
# worker answered `OK`; anything else is 2 (refused), 3 (staged, rebase needed) or 4 (landed or
# checked and the proof failed).
#
# Every run writes /var/log/odile/hq-upgrade-<UTC>.log and the CoS gets one
# Matrix line (success or failure). Nothing here reads a secret.
#
# A landing started from a process inside the gateway's cgroup (an agent seat, a
# cron pulse, a worker shell) would be killed by the gateway restart it triggers:
# before pausing it re-execs itself in a transient user unit outside that cgroup
# and the caller only waits for it (ODL-1091). When the transient unit cannot be
# started it refuses before writing `/root/.hermes/ESTOP`. A landing that pauses
# dispatch arms an outside watchdog (`--estop-watch`, a separate transient unit)
# that clears, or names within 15 minutes, an ESTOP left behind by a landing
# that could not finish; the landing's own EXIT/signal trap resumes as well.
#
# The fixture knobs (HQ_UPGRADE_*) exist so tests/test_hq_upgrade.py can drive
# every branch in a temporary git repo without touching the live install.

set -uo pipefail

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
SELF=$SCRIPT_DIR/$(basename -- "$0")

CHECKOUT=${HQ_UPGRADE_CHECKOUT:-/root/.hermes/hermes-agent}
HERMES_HOME=${HQ_UPGRADE_HERMES_HOME:-/root/.hermes}
# The detached unit starts with a bare environment, so name the home the
# wrapper uses to the hermes CLI subprocesses explicitly.
export HERMES_HOME
HERMES_BIN=${HQ_UPGRADE_HERMES_BIN:-$CHECKOUT/.hermes/bin/hermes}
GATEWAY_STATE=${HQ_UPGRADE_GATEWAY_STATE:-$HERMES_HOME/gateway_state.json}
SERVE_URL=${HQ_UPGRADE_SERVE_URL:-http://127.0.0.1:9119/api/health}
LOG_DIR=${HQ_UPGRADE_LOG_DIR:-/var/log/odile}
STAGE_ROOT=${HQ_UPGRADE_STAGE_ROOT:-/var/tmp}
RUNNER=${HQ_UPGRADE_RUNNER:-systemd-run}
PYTHON=${HQ_UPGRADE_PYTHON:-/usr/bin/python3}
RESTART_WINDOW=${HQ_UPGRADE_RESTART_WINDOW:-$SCRIPT_DIR/restart_window.py}
BOARD_SYNC=${HQ_UPGRADE_BOARD_SYNC:-$SCRIPT_DIR/board_sync.py}
CHECKER=${HQ_UPGRADE_CHECKER:-$SCRIPT_DIR/../deploy/hermes-gateway/check-takeover.py}
REMOTE=${HQ_UPGRADE_REMOTE:-origin}
GATEWAY_UNIT=${HQ_UPGRADE_GATEWAY_UNIT:-hermes-gateway.service}
SERVE_UNIT=${HQ_UPGRADE_SERVE_UNIT:-hermes-serve.service}
MATRIX_TARGET=${HQ_UPGRADE_MATRIX_TARGET-}
MATRIX_TARGET_GIVEN=${HQ_UPGRADE_MATRIX_TARGET+x}
MATRIX_PROFILE=${HQ_UPGRADE_MATRIX_PROFILE:-chief-of-staff}
GATEWAY_TIMEOUT=${HQ_UPGRADE_GATEWAY_TIMEOUT:-300}
SERVE_TIMEOUT=${HQ_UPGRADE_SERVE_TIMEOUT:-120}
CANARY_TIMEOUT=${HQ_UPGRADE_CANARY_TIMEOUT:-300}
POLL=${HQ_UPGRADE_POLL_INTERVAL:-2}
PM_TIMEOUT=${HQ_UPGRADE_PM_TIMEOUT:-1800}
BUILD_TIMEOUT=${HQ_UPGRADE_BUILD_TIMEOUT:-1200}
DISPATCHER_TIMEOUT=${HQ_UPGRADE_DISPATCHER_TIMEOUT:-90}
FETCH_TIMEOUT=${HQ_UPGRADE_FETCH_TIMEOUT:-90}
REBASE_CARD=${HQ_UPGRADE_REBASE_CARD:-}
GATEWAY_LOG=${HQ_UPGRADE_GATEWAY_LOG:-$HERMES_HOME/logs/gateway.log}
CGROUP_FILE=${HQ_UPGRADE_CGROUP_FILE:-/proc/self/cgroup}
DETACHED=${HQ_UPGRADE_DETACHED:-0}
ESTOP_FILE=${HQ_UPGRADE_ESTOP_FILE:-$HERMES_HOME/ESTOP}
WATCHDOG_POLL=${HQ_UPGRADE_WATCHDOG_POLL:-5}
WATCHDOG_ALERT_AFTER=${HQ_UPGRADE_WATCHDOG_ALERT_AFTER:-900}
WATCHDOG_CAP=${HQ_UPGRADE_WATCHDOG_CAP:-3600}
CANARY_PROMPT='Reply with exactly: OK'

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
LOG=$LOG_DIR/hq-upgrade-$STAMP.log

release=""
check=0
tail_present=0
head=""
branch=""
recovered=""
landing_paused=0
landing_resumed=0
LANDING_FILE=""
estop_watch_mode=0
estop_watch_args=()
ORIGINAL_ARGS=("$@")

# `hermes update` and a worker shell can export a git environment that points
# somewhere else; the checkout is named explicitly, so drop it.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_COMMON_DIR 2>/dev/null || true
export GIT_TERMINAL_PROMPT=0

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }
say() { printf '%s\n' "$*"; }
git_() { git -C "$CHECKOUT" "$@"; }

# --------------------------------------------------------------------------- detach and watchdog (ODL-1091)

# True when this process shares the gateway unit's cgroup: an agent seat, a
# cron pulse or a worker shell. A landing started there would be killed by the
# gateway restart it triggers, so it must run in a transient unit outside it.
in_gateway_cgroup() {
    local line
    [ -r "$CGROUP_FILE" ] || return 1
    while IFS= read -r line; do
        case $line in
            *"/$GATEWAY_UNIT"|*"/$GATEWAY_UNIT/"*) return 0 ;;
        esac
    done <"$CGROUP_FILE"
    return 1
}

# The caller's environment, passed explicitly to a transient unit: systemd-run
# --user does not inherit it, and the HQ_UPGRADE_* fixture knobs must reach the
# detached landing and the watchdog.
env_setenv_args() {
    local name
    while IFS= read -r name; do
        case $name in
            HQ_UPGRADE_*|PATH|HOME|LANG|LC_ALL|LC_CTYPE|USER|LOGNAME|SHELL|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|TMPDIR|HERMES_KANBAN_DB|HERMES_KANBAN_HOME|HERMES_KANBAN_BOARD)
                printf '%s\n' "--setenv=$name=${!name}" ;;
        esac
    done < <(compgen -e)
}

# Run one command with the user manager's bus named the way the rest of this
# script names it, so a cron/agent shell without them still detaches.
runner_env() {
    XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)} \
    DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus} "$@"
}

watch_note() {
    local line
    line="$(now) estop-watch: $*"
    printf '%s\n' "$line"
    printf '%s\n' "$line" >>"$LOG_DIR/.hq-upgrade-estop-watch.log" 2>/dev/null || true
}

# The outside watchdog: a transient unit (not the landing's, not the gateway's)
# that clears, or names within 15 minutes, an ESTOP left behind by a landing
# that could not finish. It polls the landing's pid file; while the landing is
# alive past the alert threshold it names the hold, and when the landing is
# gone with the sentinel still present it resumes dispatch and says so.
estop_watch() {
    local landing_file=${1:-} landing_unit=${2:-} landing_log=${3:-}
    local estop=$ESTOP_FILE started now pid elapsed alerted=0
    if [ -z "$landing_file" ]; then
        watch_note "no landing file given"
        return 2
    fi
    started=$(date +%s)
    watch_note "watching $landing_unit (landing file $landing_file, log $landing_log)"
    while :; do
        if [ ! -e "$landing_file" ]; then
            break
        fi
        pid=$(tr -dc '0-9' <"$landing_file" 2>/dev/null | head -c 32)
        if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
            watch_note "landing pid $pid is gone"
            break
        fi
        now=$(date +%s)
        elapsed=$(( now - started ))
        if [ "$alerted" -eq 0 ] && [ "$elapsed" -ge "$WATCHDOG_ALERT_AFTER" ] && [ -e "$estop" ]; then
            watch_note "landing $landing_unit still holds $estop after ${elapsed}s"
            matrix_line "HQ upgrade landing $landing_unit is still holding $estop set after ${elapsed}s — dispatch is paused (log: $landing_log)"
            alerted=1
        fi
        if [ "$now" -ge "$(( started + WATCHDOG_CAP ))" ]; then
            # Still alive at the cap: it has been named (above); do not lift the
            # pause under a live landing — the landing's own exit trap resumes.
            watch_note "watchdog cap reached while $landing_unit is still alive; leaving $estop to the landing"
            return 0
        fi
        sleep "$WATCHDOG_POLL"
    done
    if [ -e "$estop" ]; then
        watch_note "landing $landing_unit ended with $estop still set; resuming dispatch"
        "$HERMES_BIN" -p default resume >/dev/null 2>&1 || watch_note "resume exited $?"
        matrix_line "HQ upgrade watchdog: landing $landing_unit is gone and $estop was still set; dispatch resumed by the watchdog (log: $landing_log)"
    fi
    rm -f -- "$landing_file" 2>/dev/null || true
    return 0
}

# Started before pause_board in every landing; a failure refuses the landing
# before ESTOP is written, because a paused board with no outside watcher is
# the 2026-12-25 failure again.
arm_estop_watchdog() {
    local landing_file=$1 landing_unit=$2 watch_unit="odile-hq-upgrade-$STAMP-estop-watch"
    local -a setenv
    printf '%s\n' "$$" >"$landing_file" || { say "watchdog: cannot write $landing_file"; return 1; }
    mapfile -t setenv < <(env_setenv_args)
    setenv+=("--setenv=HQ_UPGRADE_WATCHDOG_LANDING_FILE=$landing_file")
    setenv+=("--setenv=HQ_UPGRADE_WATCHDOG_LANDING_UNIT=$landing_unit")
    setenv+=("--setenv=HQ_UPGRADE_WATCHDOG_LOG=$LOG")
    say "== estop watchdog: $watch_unit outside the landing cgroup ($(now))"
    if ! runner_env "$RUNNER" --user --unit="$watch_unit" --collect \
        --property="WorkingDirectory=$PWD" "${setenv[@]}" \
        /bin/bash "$SELF" --estop-watch "$landing_file" "$landing_unit" "$LOG"; then
        say "watchdog: $RUNNER could not start $watch_unit"
        rm -f -- "$landing_file"
        return 1
    fi
    return 0
}

# Any exit after pause_board (return, error, SIGTERM/SIGINT/SIGHUP) resumes
# dispatch: no exit path of the landing is allowed to leave ESTOP set.
# shellcheck disable=SC2329  # invoked by trap
landing_exit_trap() {
    local rc=$?
    trap - EXIT INT TERM HUP
    if [ "${landing_paused:-0}" -eq 1 ] && [ "${landing_resumed:-0}" -eq 0 ]; then
        say "== landing exited with rc=$rc while dispatch was paused; resuming"
        resume_board
        matrix_line "HQ upgrade INTERRUPTED: the landing exited with rc=$rc while dispatch was paused; dispatch resumed by the wrapper's exit hook. Log: $LOG"
    fi
    if [ -n "${HQ_UPGRADE_RESULT_FILE:-}" ]; then
        printf '%s\n' "$rc" >"$HQ_UPGRADE_RESULT_FILE" 2>/dev/null || true
    fi
    if [ -n "${tee_pid:-}" ]; then
        exec 1>&- 2>&-
        wait "$tee_pid" 2>/dev/null || true
    fi
    rm -f -- "${LANDING_FILE:-}" 2>/dev/null || true
    exit "$rc"
}

# shellcheck disable=SC2329  # invoked by trap
landing_signal_trap() {
    local sig=$1
    say "== landing received SIG$sig ($(now))"
    case $sig in
        INT) exit 130 ;;
        HUP) exit 129 ;;
        *) exit 143 ;;
    esac
}

# A --release started inside the gateway cgroup re-execs itself here: the whole
# landing runs in a transient user unit outside that cgroup, appends to the same
# log, and the caller waits for its exit code. If the caller dies (a gateway
# restart, a SIGTERM) the unit keeps running; if the unit cannot be started the
# wrapper refuses here, before anything pauses dispatch.
detach_landing() {
    local unit="odile-hq-upgrade-$STAMP-land"
    local result="$LOG_DIR/hq-upgrade-$STAMP.rc"
    local offset new_size rc msg
    local -a setenv
    offset=$(stat -c %s "$LOG" 2>/dev/null || printf '0')
    mapfile -t setenv < <(env_setenv_args)
    setenv+=("--setenv=HQ_UPGRADE_DETACHED=1")
    setenv+=("--setenv=HQ_UPGRADE_LOG_FILE=$LOG")
    setenv+=("--setenv=HQ_UPGRADE_LANDING_UNIT=$unit")
    setenv+=("--setenv=HQ_UPGRADE_RESULT_FILE=$result")
    say "start $(now) pid=$$ mode=land release=${release:-auto}"
    say "== detach: caller is inside $GATEWAY_UNIT's cgroup; landing re-execs in transient user unit $unit before pausing ($(now))"
    runner_env "$RUNNER" --user --unit="$unit" --collect --wait \
        --property="WorkingDirectory=$PWD" "${setenv[@]}" \
        /bin/bash "$SELF" "${ORIGINAL_ARGS[@]}"
    rc=$?
    if [ -s "$result" ]; then
        rc=$(tr -dc '0-9' <"$result" | head -c 3)
        rm -f -- "$result"
        new_size=$(stat -c %s "$LOG" 2>/dev/null || printf '0')
        if [ "$new_size" -gt "$offset" ]; then
            tail -c +$((offset + 1)) "$LOG"
        fi
        say "log: $LOG"
        return "$rc"
    fi
    new_size=$(stat -c %s "$LOG" 2>/dev/null || printf '0')
    if [ "$new_size" -gt "$offset" ]; then
        tail -c +$((offset + 1)) "$LOG"
        msg="FAILED: detached landing $unit ended without an exit status (rc=$rc); the outside watchdog clears a stale $ESTOP_FILE"
        say "$msg"
        printf '%s\n' "$msg" >>"$LOG"
        say "log: $LOG"
        return 4
    fi
    msg="REFUSE detach: $RUNNER could not start transient unit $unit (rc=$rc); dispatch was not paused and $ESTOP_FILE was not set"
    say "$msg"
    printf '%s\n' "$msg" >>"$LOG"
    say "log: $LOG"
    return 2
}

usage() {
    cat <<'EOF'
usage: tools/hq_upgrade.sh --check [--release <tag>]
       tools/hq_upgrade.sh --release <tag> [--check]

  --release <tag>   the upstream release tag to land (e.g. v1.0.3)
  --check           dry run: verify the live install, stage nothing, restart nothing
  --force           refused; kept only so the refusal names itself
EOF
    exit "$1"
}

while [ $# -gt 0 ]; do
    case $1 in
        --release)
            [ $# -ge 2 ] || { say "hq_upgrade: --release needs a tag"; usage 2; }
            release=$2
            shift 2
            ;;
        --release=*)
            release=${1#*=}
            shift
            ;;
        --check)
            check=1
            shift
            ;;
        --force)
            say "REFUSE --force: the wrapper never forces an update, a lock or a checkout"
            say "hq_upgrade: --force is refused (docs/runbooks/update.md)"
            exit 2
            ;;
        --estop-watch)
            # Internal: the outside watchdog is a separate transient unit started
            # by arm_estop_watchdog; it is not a user-facing mode.
            estop_watch_mode=1
            shift
            estop_watch_args=("$@")
            break
            ;;
        -h|--help)
            usage 0
            ;;
        *)
            say "hq_upgrade: unknown argument: $1"
            usage 2
            ;;
    esac
done

if [ "$estop_watch_mode" -eq 0 ] && [ "$check" -eq 0 ] && [ -z "$release" ]; then
    say "hq_upgrade: --release <tag> is required unless --check is given"
    usage 2
fi

# --------------------------------------------------------------------------- preflight

git_head() { git_ rev-parse --verify --quiet HEAD 2>/dev/null; }

preflight() {
    [ -d "$CHECKOUT" ] || { say "REFUSE checkout: $CHECKOUT is not a directory"; return 2; }
    [ -x "$HERMES_BIN" ] || { say "REFUSE hermes: $HERMES_BIN is not executable"; return 2; }
    git_ rev-parse --is-inside-work-tree >/dev/null 2>&1 ||
        { say "REFUSE checkout: $CHECKOUT is not a git worktree"; return 2; }
    head=$(git_head) && [ -n "$head" ] ||
        { say "REFUSE checkout: $CHECKOUT has no HEAD"; return 2; }
    recovered=""
    branch=$(git_ symbolic-ref --quiet --short HEAD 2>/dev/null) && [ -n "$branch" ] || branch=""
    if [ -z "$branch" ]; then
        # `hermes update` finishes by checking out the release tag detached. When a
        # local fork branch already contains that release, that branch is where HQ
        # belongs: switching back onto it is the forward move, not a downgrade.
        # Any other detached HEAD is refused — a release no local branch contains
        # is a rebase card's job, and a detach at a fork tip is a finding.
        local tag_sha=""
        if [ -n "$release" ]; then
            tag_sha=$(git_ rev-parse --verify --quiet "refs/tags/$release^{commit}" 2>/dev/null) || tag_sha=""
        fi
        if [ -n "$tag_sha" ] && [ "$head" = "$tag_sha" ]; then
            recovered=$(branch_containing "$tag_sha") || recovered=""
        fi
        if [ -z "$recovered" ]; then
            say "REFUSE detached HEAD $head: HQ runs the fork branch, never a commit"
            return 2
        fi
        local newest
        newest=$(newest_local_branch)
        if [ "$recovered" != "$newest" ]; then
            say "REFUSE detached HEAD $head: $recovered contains $release but the newest fork branch is $newest — switching back would be a downgrade"
            return 2
        fi
        branch=$recovered
        say "detached release HEAD $head is contained in $branch"
    fi
    case $branch in
        odile/*) ;;
        *) say "REFUSE branch $branch: HQ runs an odile/v* fork branch"; return 2 ;;
    esac
    local dirty
    dirty=$(git_ status --porcelain)
    if [ -n "$dirty" ]; then
        say "REFUSE dirty checkout: $CHECKOUT"
        printf '%s\n' "$dirty"
        return 2
    fi
    say "checkout: $branch $head clean"
}

newest_local_branch() {
    git_ for-each-ref --sort=-v:refname --format='%(refname:short)' 'refs/heads/odile/v*' | head -n 1
}

# The newest local odile/v* branch whose history already contains $1, if any.
branch_containing() {
    local commit=$1 ref
    while IFS= read -r ref; do
        [ -n "$ref" ] || continue
        git_ merge-base --is-ancestor "$commit" "$ref" 2>/dev/null && {
            printf '%s\n' "${ref#refs/heads/}"
            return 0
        }
    done < <(git_ for-each-ref --sort=-v:refname --format='%(refname)' 'refs/heads/odile/v*')
    return 1
}

# Run after the release tree is resolved: with a landing there is one switch to
# the branch that contains the release, and the branch it lands on must be the
# newest. A switch onto an older branch is a downgrade, not an upgrade.
newest_gate() {
    local newest
    newest=$(newest_local_branch)
    if [ -z "$newest" ]; then
        say "REFUSE branch $branch: no odile/v* fork branch to compare it with"
        return 2
    fi
    if [ "$branch" != "$newest" ]; then
        say "REFUSE branch $branch: the newest fork branch is $newest — a switch to an older branch is a downgrade, not an upgrade"
        return 2
    fi
    return 0
}

# `sort -V` orders the two names; true when $2 is not behind $1.
branch_not_older() {
    local newest=$1 candidate=$2
    [ -z "$newest" ] && return 0
    [ "$newest" = "$candidate" ] && return 0
    [ "$(printf '%s\n%s\n' "$newest" "$candidate" | sort -V | tail -n 1)" = "$candidate" ]
}

# The tree a landing moves HQ onto must not sit below a fork branch HQ already
# has: that would be a switch to an older branch, which is a downgrade.
forward_gate() {
    local newest
    newest=$(newest_local_branch)
    if ! branch_not_older "$newest" "$land_branch"; then
        say "REFUSE upgrade: $newest is newer than $land_branch, so landing $release would move HQ backwards"
        return 2
    fi
    return 0
}

# --------------------------------------------------------------------------- gates

board_gate() {
    local mode=$1
    if [ ! -f "$RESTART_WINDOW" ]; then
        say "REFUSE board: $RESTART_WINDOW is missing, so zero live runs cannot be proven"
        return 2
    fi
    say "== board gate: restart_window.py --for update ($(now))"
    local out rc
    out=$("$PYTHON" "$RESTART_WINDOW" --for update 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        if [ "$mode" = check ]; then
            # A dry run starts nothing, so a live board is a fact to report, not
            # a refusal: the CoS checks during the day and lands in the window.
            say "board: live (restart_window exited $rc) — a landing would refuse now; this is a dry run"
            return 0
        fi
        say "REFUSE live board: restart_window.py --for update exited $rc (an update needs zero live runs)"
        return 2
    fi
    say "board gate: zero live runs"
}

# Every `hermes update` artifact, by the names hermes_cli/update_lock.py and
# hermes_cli/_early_recovery.py give them (the same set tools/hq_gate.py reads).
update_artifacts() {
    local common candidate
    local -a paths=(
        "$HERMES_HOME/.hermes-update-in-progress"
        "$CHECKOUT/hermes-update.lock"
        "$CHECKOUT/.hermes-update.lock"
    )
    common=$(git_ rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || common=""
    if [ -n "$common" ]; then
        paths+=(
            "$common/hermes-update.lock"
            "$common/.hermes-update.lock"
            "$common/hermes-update-pull"
            "$common/hermes-update-pull.claim"
        )
    fi
    for candidate in "${paths[@]}"; do
        [ -e "$candidate" ] && printf '%s\n' "$candidate"
    done
}

pending_tails() {
    local candidate
    for candidate in "$HERMES_HOME"/installs/*/source-completion-pending; do
        [ -e "$candidate" ] && printf '%s\n' "$candidate"
    done
}

holder_pid() {
    local file=$1 line
    [ -r "$file" ] || return 1
    while IFS= read -r line; do
        line=${line%$'\r'}
        case $line in
            ''|'#'*) continue ;;
        esac
        if [[ $line =~ ^pid=([0-9]+)$ ]]; then
            printf '%s\n' "${BASH_REMATCH[1]}"
            return 0
        fi
        if [[ $line =~ ^([0-9]+)$ ]]; then
            printf '%s\n' "${BASH_REMATCH[1]}"
            return 0
        fi
    done <"$file"
    return 1
}

hold_note() {
    # The before/after record DoD bullet 3 requires: the bytes, then absence.
    local file=$1
    say "before: $file $(sha256sum "$file" 2>/dev/null | cut -d' ' -f1)"
    sed -n '1,6p' "$file" 2>/dev/null | sed 's/^/  | /'
}

lock_gate() {
    local path pid locked=1 stale=()
    while IFS= read -r path; do
        [ -n "$path" ] || continue
        if pid=$(holder_pid "$path"); then
            if ps -p "$pid" >/dev/null 2>&1; then
                say "REFUSE live update artifact: $path holds pid $pid"
                locked=0
            else
                say "stale update artifact: $path (ps -p $pid proves the pid dead)"
                stale+=("$path")
            fi
        elif [ "$(basename -- "$path")" = "hermes-update-pull" ]; then
            # The interrupted-pull marker is not a lock: it is the recovery's own
            # record (`pre`, `git`), and clearing it would tell the next launch the
            # tree it half-moved is fine. It has no pid; only hermes repairs it.
            say "REFUSE owed pull recovery: $path has no pid; run \`hermes --version\` (the launcher repairs the pull), then rerun"
            locked=0
        elif (exec 9<"$path"; flock -n 9) 2>/dev/null; then
            say "stale update artifact: $path (no pid; the flock is free)"
            stale+=("$path")
        else
            say "REFUSE live update artifact: $path is flock-held by a running updater"
            locked=0
        fi
    done < <(update_artifacts)
    [ "$locked" -eq 1 ] || return 2
    if [ "${#stale[@]}" -eq 0 ]; then
        say "update gate: no marker, lock or claim"
        return 0
    fi
    if [ "$check" -eq 1 ]; then
        for path in "${stale[@]}"; do
            say "would clear: $path (stale; --release clears it)"
        done
        return 0
    fi
    for path in "${stale[@]}"; do
        hold_note "$path"
        rm -f -- "$path" || { say "REFUSE could not clear $path"; return 2; }
        say "after: $path absent"
    done
    say "update gate: stale artifacts cleared"
}

pending_gate() {
    local path
    tail_present=0
    while IFS= read -r path; do
        [ -n "$path" ] || continue
        tail_present=1
        say "pending update tail: $path (owed; --release runs pm install and clears it)"
    done < <(pending_tails)
    return 0
}

# --------------------------------------------------------------------------- release

resolve_release() {
    tag_sha=$(git_ rev-parse --verify --quiet "refs/tags/$release^{commit}") || tag_sha=""
    if [ -z "$tag_sha" ]; then
        say "== fetch release $release from $REMOTE ($(now))"
        if ! git_ fetch --quiet "$REMOTE" "refs/tags/$release:refs/tags/$release" 2>&1; then
            say "REFUSE release: $release is not a tag on $REMOTE"
            return 2
        fi
        tag_sha=$(git_ rev-parse --verify --quiet "refs/tags/$release^{commit}") || tag_sha=""
        if [ -z "$tag_sha" ]; then
            say "REFUSE release: $release did not resolve to a commit after fetch"
            return 2
        fi
    fi
    say "release: $release -> $tag_sha"
}

contained() {
    git_ merge-base --is-ancestor "$tag_sha" "$branch" 2>/dev/null
}

rebase_card_title() {
    if [ -n "$REBASE_CARD" ]; then
        printf '%s\n' "$REBASE_CARD"
    else
        printf 'Merge upstream %s into %s\n' "$release" "$branch"
    fi
}

staged_line() {
    say "staged, rebase needed: $release ($tag_sha) is not contained in $branch ($head)"
    say "HQ stays on $branch at $head; it was never checked out on the bare release"
    say "rebase card: $(rebase_card_title)"
    say "  the card merges the release into $branch, runs the tests and the image bench,"
    say "  and commits the merge in the stage;"
    say "  then rerun: tools/hq_upgrade.sh --release $release"
    say "  (the rerun fetches that tree onto odile/$release and moves HQ onto it)"
}

stage_dir_for() {
    printf '%s\n' "${HQ_UPGRADE_STAGE_DIR:-$STAGE_ROOT/odile-hq-$release}"
}

target_branch_for() {
    printf 'odile/%s\n' "$release"
}

# The stage is the wrapper's own artifact and the place the rebase card resolves
# the merge, so it is the first source a rerun lands. It counts only when it was
# made for this tag from this branch, is not mid-merge, and its HEAD contains the
# release: a half-merged or unrebased stage is still "rebase needed".
stage_is_complete() {
    local dir=$1
    [ -d "$dir/.git" ] || return 1
    [ "$(sed -n '1p' "$dir/.hq-upgrade-stage" 2>/dev/null)" = "tag=$release" ] || return 1
    [ "$(sed -n '2p' "$dir/.hq-upgrade-stage" 2>/dev/null)" = "branch=$branch" ] || return 1
    git -C "$dir" rev-parse --verify --quiet MERGE_HEAD >/dev/null 2>&1 && return 1
    git -C "$dir" merge-base --is-ancestor "$tag_sha" HEAD 2>/dev/null
}

# Untracked scaffolding (.hq-upgrade-stage, STAGE-REPORT.txt) is the wrapper's
# own; anything tracked and uncommitted is the rebase card's work in flight, and
# landing HEAD would silently drop it.
stage_is_dirty() {
    local dir=$1
    [ -n "$(git -C "$dir" status --porcelain --untracked-files=no 2>/dev/null)" ]
}

# The newest (by version) local fork branch that already contains the release,
# other than the one HQ is on. Read-only.
local_branch_with_release() {
    local ref
    while IFS= read -r ref; do
        [ -n "$ref" ] || continue
        [ "$ref" = "refs/heads/$branch" ] && continue
        git_ merge-base --is-ancestor "$tag_sha" "$ref" 2>/dev/null && {
            printf '%s\n' "${ref#refs/heads/}"
            return 0
        }
    done < <(git_ for-each-ref --sort=-v:refname --format='%(refname)' 'refs/heads/odile/v*')
    return 1
}

# The same, over the remote-tracking refs a fetch has already recorded.
remote_branch_with_release() {
    local ref
    while IFS= read -r ref; do
        [ -n "$ref" ] || continue
        case $ref in */HEAD) continue ;; esac
        git_ merge-base --is-ancestor "$tag_sha" "$ref" 2>/dev/null && {
            printf '%s\n' "$ref"
            return 0
        }
    done < <(git_ for-each-ref --sort=-v:refname --format='%(refname)' 'refs/remotes/*/odile/v*')
    return 1
}

# A fork branch can be pushed by the rebase card and otherwise never seen on HQ:
# refresh every configured remote once, quietly, when no local source holds the
# release. Failing to reach a remote is not fatal — the stage and the local
# branches still stand, and the run stages as before.
remotes_refreshed=0
refresh_remotes() {
    [ "$remotes_refreshed" -eq 1 ] && return 0
    remotes_refreshed=1
    local remote
    for remote in $(git_ remote); do
        say "== fetch $remote looking for the fork branch ($(now))"
        if ! timeout "$FETCH_TIMEOUT" git -C "$CHECKOUT" fetch --quiet --no-tags "$remote" 2>&1; then
            say "fetch: $remote did not answer; the local refs stand"
        fi
    done
    return 0
}

# Where does a tree that contains the release already exist? Sets land_mode,
# land_source, land_branch, land_ref and land_why, and prints the reason when it
# finds a stage it must not land. Read-only: a dry run calls it too.
land_blocked=""
find_landable() {
    local dir ref remote name
    land_mode=""; land_source=""; land_branch=""; land_ref=""; land_why=""; land_blocked=""
    dir=$(stage_dir_for)
    if stage_is_complete "$dir"; then
        if stage_is_dirty "$dir"; then
            land_blocked="the stage at $dir already contains $release but has uncommitted work; the rebase card must commit it"
            return 1
        fi
        land_mode=stage
        land_source=$dir
        land_branch=$(target_branch_for)
        land_why="the completed stage at $dir"
        return 0
    fi
    if name=$(local_branch_with_release); then
        land_mode=local
        land_source=$name
        land_branch=$name
        land_why="the local fork branch $name"
        return 0
    fi
    refresh_remotes
    if ref=$(remote_branch_with_release); then
        remote=${ref#refs/remotes/}
        remote=${remote%%/*}
        name=${ref#refs/remotes/"$remote"/}
        land_mode=remote
        land_source=$remote
        land_ref=refs/heads/$name
        land_branch=$name
        land_why="the fork branch $ref"
        return 0
    fi
    return 1
}

ready_to_land() {
    say "ready to land: $release ($tag_sha) is in $land_why"
    if [ "$land_branch" = "$branch" ]; then
        say "  --release $release would fast-forward $branch to it, restart the gateway then serve, and answer the canary"
    else
        say "  --release $release would switch $branch $head -> $land_branch, restart the gateway then serve, and answer the canary"
    fi
}

# Move HQ onto the tree find_landable named. Only ever a local odile/<name>
# branch: never the release tag, never a detached HEAD, and never backwards.
move_onto_release() {
    local target=$land_branch other src
    forward_gate || return $?
    say "== move HQ onto $land_why ($(now))"
    if [ "$land_mode" = stage ] || [ "$land_mode" = remote ]; then
        src=${land_ref:-refs/heads/stage/$release}
        if [ "$target" = "$branch" ]; then
            # Named for the release already, but behind the merge: fast-forward.
            say "== fast-forward $branch to the merge for $release ($(now))"
            if ! git_ fetch --quiet --no-tags "$land_source" "$src" 2>&1; then
                say "FAIL switch: could not fetch $land_source"
                return 2
            fi
            if ! git_ merge --ff-only --quiet FETCH_HEAD 2>&1; then
                say "REFUSE switch: $branch does not fast-forward to the merge for $release"
                return 2
            fi
            head=$(git_head)
            say "switch: $branch fast-forwarded to $head, which contains $release"
            return 0
        fi
        if ! git_ fetch --quiet --no-tags "$land_source" "$src:refs/heads/$target" 2>&1; then
            say "switch: $src did not fast-forward $target"
            if other=$(local_branch_with_release); then
                target=$other
                say "switch: using the local branch $target, which also contains $release"
            else
                say "REFUSE switch: $target is not a descendant of $src, and no local branch holds $release"
                return 2
            fi
        fi
    fi
    say "== switch $branch $head -> $target ($(now))"
    if ! git_ checkout --quiet "$target" 2>&1; then
        say "REFUSE switch: git checkout $target failed; the tree did not stay clean"
        return 2
    fi
    branch=$target
    head=$(git_head)
    if ! git_ merge-base --is-ancestor "$tag_sha" HEAD 2>/dev/null; then
        say "REFUSE switch: $branch at $head does not contain $release"
        return 2
    fi
    say "switch: HQ is on $branch $head, which contains $release"
    return 0
}

# A scratch clone, never the live checkout: the merge is attempted where a
# conflict costs nothing, and the stage is left for the rebase card to resolve.
stage_release() {
    local dir=$1
    local -a conflict_list=()
    local rc=0 reused=0
    if [ -d "$dir/.git" ] && [ "$(sed -n '1p' "$dir/.hq-upgrade-stage" 2>/dev/null)" = "tag=$release" ] \
        && [ "$(sed -n '2p' "$dir/.hq-upgrade-stage" 2>/dev/null)" = "branch=$branch" ]; then
        say "stage: reusing $dir"
        reused=1
    else
        rm -rf -- "$dir"
        say "== stage: cloning $CHECKOUT into $dir ($(now))"
        if ! git clone --quiet --shared --no-checkout "$CHECKOUT" "$dir" 2>&1; then
            say "stage: clone failed (shared objects), retrying a plain local clone"
            rm -rf -- "$dir"
            git clone --quiet --no-checkout "$CHECKOUT" "$dir" 2>&1 || {
                say "FAIL stage: could not clone $CHECKOUT"
                return 4
            }
        fi
        printf 'tag=%s\nbranch=%s\nbase=%s\n' "$release" "$branch" "$head" >"$dir/.hq-upgrade-stage"
        if ! git -C "$dir" checkout --quiet -B "stage/$release" "$branch" 2>&1; then
            say "FAIL stage: could not check out $branch in $dir"
            return 4
        fi
        say "== stage: merge $release into stage/$release ($(now))"
        git -C "$dir" -c user.name='Odile HQ upgrade' -c user.email='hq-upgrade@odile.fyi' \
            merge --no-ff --no-edit "$release" 2>&1
        rc=$?
    fi
    if [ "$reused" -eq 1 ]; then
        if git -C "$dir" merge-base --is-ancestor "$release" HEAD 2>/dev/null; then
            rc=0
            say "stage: the existing stage already contains $release"
        elif git -C "$dir" rev-parse --verify --quiet MERGE_HEAD >/dev/null 2>&1; then
            rc=1
            say "stage: the existing merge is still in progress; left for the rebase card"
        else
            rc=1
            say "stage: the existing stage is neither merged nor mid-merge; left as it is"
        fi
    fi
    while IFS= read -r line; do
        [ -n "$line" ] && conflict_list+=("$line")
    done < <(git -C "$dir" diff --name-only --diff-filter=U 2>/dev/null)
    {
        printf 'release=%s\nbranch=%s\nbase=%s\nmerge_rc=%s\n' "$release" "$branch" "$head" "$rc"
        printf 'conflicts=%s\n' "${#conflict_list[@]}"
        printf '%s\n' "${conflict_list[@]}"
    } >"$dir/STAGE-REPORT.txt"
    if [ "$rc" -ne 0 ] && [ "${#conflict_list[@]}" -eq 0 ]; then
        say "FAIL stage: merge exited $rc and named no conflict (see $dir)"
        return 4
    fi
    if [ "${#conflict_list[@]}" -gt 0 ]; then
        say "stage: ${#conflict_list[@]} conflict(s), left for the rebase card:"
        printf '  %s\n' "${conflict_list[@]}"
    else
        say "stage: clean merge at $(git -C "$dir" rev-parse HEAD)"
    fi
    say "stage: report $dir/STAGE-REPORT.txt"
}

# --------------------------------------------------------------------------- live state

health_commit() {
    local body
    body=$(curl -s --max-time 3 "$1" 2>/dev/null) || return 1
    [ -n "$body" ] || return 1
    printf '%s' "$body" | "$PYTHON" -c 'import json,sys
try:
    print(json.load(sys.stdin).get("commit") or "")
except Exception:
    raise SystemExit(1)' 2>/dev/null
}

# The gateway's own runtime record: `code_sha` is the identity the running
# process booted with, `pid` its process, `gateway_state` its state and
# `updated_at` the housekeeping heartbeat (re-stamped every 60 s). Prints the
# code_sha only when the record is healthy — running/degraded, a live pid, a
# heartbeat no older than 120 s and a 40-hex code_sha — and exits 1 otherwise.
gateway_state_sha() {
    "$PYTHON" - "$GATEWAY_STATE" <<'PY' 2>/dev/null
import datetime as dt
import json
import os
import re
import sys

path = sys.argv[1]
try:
    with open(path, encoding="utf-8") as handle:
        record = json.load(handle)
except (OSError, ValueError):
    raise SystemExit(1)
if not isinstance(record, dict):
    raise SystemExit(1)
if record.get("gateway_state") not in ("running", "degraded"):
    raise SystemExit(1)
pid = record.get("pid")
if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
    raise SystemExit(1)
try:
    os.kill(pid, 0)
except ProcessLookupError:
    raise SystemExit(1)
except PermissionError:
    pass
sha = record.get("code_sha")
if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
    raise SystemExit(1)
stamp = record.get("updated_at")
if not isinstance(stamp, str) or not stamp.strip():
    raise SystemExit(1)
text = stamp.strip()
if text.endswith("Z"):
    text = text[:-1] + "+00:00"
try:
    when = dt.datetime.fromisoformat(text)
except ValueError:
    raise SystemExit(1)
if when.tzinfo is None:
    when = when.replace(tzinfo=dt.timezone.utc)
if (dt.datetime.now(dt.timezone.utc) - when).total_seconds() > 120:
    raise SystemExit(1)
print(sha)
PY
}

wait_gateway_state() {
    local timeout=$1 seen deadline
    deadline=$(( $(date +%s) + timeout ))
    seen=""
    while :; do
        seen=$(gateway_state_sha) || seen=""
        if [ "$seen" = "$head" ]; then
            say "gateway: gateway_state.json code_sha $seen"
            return 0
        fi
        if [ "$(date +%s)" -ge "$deadline" ]; then
            say "FAIL gateway: gateway_state.json code_sha '${seen:-unreadable}', the checkout is $head (record $GATEWAY_STATE is missing, stale, not running or its pid is dead)"
            return 1
        fi
        sleep "$POLL"
    done
}

wait_health() {
    local label=$1 url=$2 timeout=$3 seen deadline
    deadline=$(( $(date +%s) + timeout ))
    seen=""
    while :; do
        seen=$(health_commit "$url") || seen=""
        if [ "$seen" = "$head" ]; then
            say "$label: /api/health reports $seen"
            return 0
        fi
        if [ "$(date +%s)" -ge "$deadline" ]; then
            say "FAIL $label: /api/health reports '${seen:-unreadable}', the checkout is $head"
            return 1
        fi
        sleep "$POLL"
    done
}

canary_ok() {
    local out last usage session
    usage=$(mktemp "${TMPDIR:-/tmp}/hq-upgrade-canary.XXXXXX" 2>/dev/null) || usage=""
    if [ -n "$usage" ]; then
        out=$(timeout "$CANARY_TIMEOUT" "$HERMES_BIN" -z "$CANARY_PROMPT" --usage-file "$usage" 2>&1)
        # `-z` is a real one-shot turn: it stores a session in HERMES_HOME. The
        # usage report names it (`session_id`), so delete the probe row and
        # leave no Untitled one-shot chat in a picker that lists that source.
        # Best effort: a failed delete is not the canary's verdict.
        session=$(sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$usage" 2>/dev/null | head -n 1)
        if [ -n "$session" ]; then
            timeout 60 "$HERMES_BIN" sessions delete "$session" --yes >/dev/null 2>&1 || true
        fi
        rm -f -- "$usage"
    else
        out=$(timeout "$CANARY_TIMEOUT" "$HERMES_BIN" -z "$CANARY_PROMPT" 2>&1)
    fi
    last=$(printf '%s\n' "$out" | sed '/^$/d' | tail -n 1)
    if [ "$last" = "OK" ]; then
        say "canary: OK"
        return 0
    fi
    say "FAIL canary: hermes -z answered '${last:-nothing}'"
    return 1
}

verify_live() {
    local ok=1 gw sv
    gw=$(gateway_state_sha) || gw=""
    if [ "$gw" = "$head" ]; then
        say "gateway: gateway_state.json code_sha $gw"
    else
        say "FAIL gateway: gateway_state.json code_sha '${gw:-unreadable}', the checkout is $head (record $GATEWAY_STATE is missing, stale, not running or its pid is dead)"
        ok=0
    fi
    sv=$(health_commit "$SERVE_URL") || sv=""
    if [ "$sv" = "$head" ]; then
        say "serve 9119: /api/health reports $sv"
    else
        say "FAIL serve 9119: /api/health reports '${sv:-unreadable}', the checkout is $head"
        ok=0
    fi
    if [ "$ok" -eq 1 ]; then
        canary_ok || ok=0
    fi
    [ "$ok" -eq 1 ]
}

release_query() {
    local out rc tag
    say "== release check: hermes update --check ($(now))"
    out=$(timeout 180 "$HERMES_BIN" update --check 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL release: hermes update --check exited $rc"
        return 4
    fi
    if printf '%s' "$out" | grep -q "No newer release"; then
        say "No newer release"
        return 0
    fi
    if printf '%s' "$out" | grep -q "Up to date with the latest release"; then
        say "Up to date with the latest release"
        return 0
    fi
    tag=$(printf '%s\n' "$out" | grep -oE 'v[0-9]+(\.[0-9]+)+' | head -n 1)
    if [ -z "$tag" ]; then
        say "FAIL release: the updater named no release tag"
        return 4
    fi
    release=$tag
    resolve_release || return 2
    if contained; then
        say "release $tag is contained in $branch: ready to land"
        return 0
    fi
    if find_landable; then
        forward_gate || return $?
        ready_to_land
        return 0
    fi
    staged_line
    [ -n "$land_blocked" ] && say "stage: $land_blocked"
    return 3
}

# --------------------------------------------------------------------------- landing

# The CoS room is named by the host's own profile_routes (`- name: odile-room`),
# not by a literal in this file: a room id is a high-entropy token to the
# secret scanner, and the route is the one place the room is configured. An
# explicit HQ_UPGRADE_MATRIX_TARGET wins (the tests use it); an explicitly empty
# one disables the line.
resolve_matrix_target() {
    [ -n "$MATRIX_TARGET_GIVEN" ] && return 0
    [ -f "$HERMES_HOME/config.yaml" ] || return 0
    MATRIX_TARGET=$("$PYTHON" - "$HERMES_HOME/config.yaml" <<'PY'
import re
import sys

try:
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
except OSError:
    raise SystemExit(0)
route = re.search(r"- name:\s*odile-room\b((?:(?!- name:).)*)", text, re.S)
if route:
    chat = re.search(r"chat_id:\s*['\"]?([^'\"\s]+)", route.group(1))
    if chat:
        print("matrix:" + chat.group(1))
PY
)
}

matrix_line() {
    local text=$1 rc
    resolve_matrix_target
    if [ -z "$MATRIX_TARGET" ]; then
        say "matrix: (no target; set HQ_UPGRADE_MATRIX_TARGET or a profile_routes odile-room) $text"
        return 0
    fi
    "$HERMES_BIN" -p "$MATRIX_PROFILE" send -t "$MATRIX_TARGET" "$text" >/dev/null 2>&1
    rc=$?
    if [ "$rc" -eq 0 ]; then
        say "matrix: sent one line"
    else
        say "matrix: send exited $rc (the log is still on disk)"
    fi
    return 0
}

pause_board() {
    say "== pause dispatch ($(now))"
    local out rc
    out=$("$HERMES_BIN" -p default pause 2>&1)
    rc=$?
    printf '%s\n' "$out"
    [ "$rc" -eq 0 ] || say "warn: pause exited $rc; the board gate already proved zero live runs"
    return 0
}

resume_board() {
    landing_resumed=1
    say "== resume dispatch ($(now))"
    local out rc
    out=$("$HERMES_BIN" -p default resume 2>&1)
    rc=$?
    printf '%s\n' "$out"
    [ "$rc" -eq 0 ] || say "warn: resume exited $rc"
    if [ -f "$BOARD_SYNC" ]; then
        out=$("$PYTHON" "$BOARD_SYNC" recover --apply 2>&1)
        rc=$?
        printf '%s\n' "$out"
        [ "$rc" -eq 0 ] || say "warn: board_sync recover exited $rc"
    else
        say "board_sync recover: skipped (not at $BOARD_SYNC)"
    fi
    return 0
}

env_sync() {
    local out rc
    say "== hermes pm install ($(now))"
    out=$(timeout "$PM_TIMEOUT" "$HERMES_BIN" pm install 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL env: hermes pm install exited $rc"
        return 1
    fi
    say "== hermes webapp --build-only ($(now))"
    out=$(timeout "$BUILD_TIMEOUT" "$HERMES_BIN" webapp --build-only 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL env: hermes webapp --build-only exited $rc"
        return 1
    fi
    return 0
}

finish_tails() {
    local path out rc
    for path in "$HERMES_HOME"/installs/*/source-completion-pending; do
        [ -e "$path" ] || continue
        say "== owed update tail: $path"
        hold_note "$path"
        rm -f -- "$path" || { say "FAIL tail: could not clear $path"; return 1; }
        say "after: $path absent"
    done
    say "== hermes --version"
    out=$("$HERMES_BIN" --version 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL env: hermes --version exited $rc on the landed tree"
        return 1
    fi
    say "== hermes pm status"
    out=$("$HERMES_BIN" pm status 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL env: hermes pm status exited $rc on the landed tree"
        return 1
    fi
    return 0
}

restart_unit() {
    local scope=$1 unit=$2 command=$3
    local -a args
    if [ "$scope" = user ]; then
        args=(--user)
    else
        args=()
    fi
    args+=(--unit="$unit" --collect --wait --pipe --description="Odile HQ upgrade: $unit")
    say "== restart $unit from a transient unit outside its cgroup ($(now))"
    XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)} \
    DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus} \
        "$RUNNER" "${args[@]}" /bin/bash -c "$command"
    return $?
}

dispatcher_tail() {
    local started line deadline
    [ -f "$GATEWAY_LOG" ] || { say "dispatcher: no gateway log at $GATEWAY_LOG"; return 0; }
    started=$(date -u '+%Y-%m-%d %H:%M:%S')
    deadline=$(( $(date +%s) + DISPATCHER_TIMEOUT ))
    while :; do
        line=$(awk -v since="$started" '$0 >= since' "$GATEWAY_LOG" 2>/dev/null |
            grep 'kanban dispatcher' | tail -n 1)
        if [ -n "$line" ]; then
            say "dispatcher: $line"
            return 0
        fi
        [ "$(date +%s)" -ge "$deadline" ] && break
        sleep "$POLL"
    done
    say "dispatcher: no spawning pass yet (the lead pass after the restart is the canary)"
    return 0
}

fail_land() {
    local why=$1
    say "FAILED: $why"
    resume_board
    matrix_line "HQ upgrade FAILED: $why. HQ is on $branch at $head. Log: $LOG"
    return 4
}

# A stage that could not even be built is the same failure class as a landing
# that did not verify: one line to the CoS, and the exit code says it failed.
# It resumes dispatch for the same reason fail_land does: a stage can start while
# dispatch is held (a pause inherited from an earlier failed run, or one lifted
# only after the board gate), and a failure must never leave the box paused — on
# 2026-12-13 a failed v1.0.3 stage left the board held for 43 minutes and no
# card's `make acceptance` could run. `hermes resume` on a running board is a
# no-op, so this is safe when nothing was paused.
fail_stage() {
    local why=$1
    say "FAILED: $why"
    resume_board
    matrix_line "HQ upgrade FAILED: $why. HQ is on $branch at $head. Log: $LOG"
    return 4
}

# The checker runs on the tree before the restart: a restart certifies whatever
# tree it finds (docs/ops/OPERATING.md, Hermes upgrades — forward only).
tree_checker() {
    [ -f "$CHECKER" ] || { say "checker: absent ($CHECKER); a checkout before the landing"; return 0; }
    local out rc
    say "== tree checker: $CHECKER ($(now))"
    out=$(timeout 600 "$PYTHON" "$CHECKER" --checkout "$CHECKOUT" 2>&1)
    rc=$?
    printf '%s\n' "$out"
    if [ "$rc" -ne 0 ]; then
        say "FAIL checker: the landed tree does not carry ADR-008's single-owner start path"
        return 1
    fi
    return 0
}

land() {
    say "== land $release ($tag_sha) on $branch $head ($(now))"
    landing_paused=0
    landing_resumed=0
    LANDING_FILE=$LOG_DIR/.hq-upgrade-$STAMP.landing
    LANDING_UNIT=${HQ_UPGRADE_LANDING_UNIT:-local-$$}
    trap 'landing_exit_trap' EXIT
    trap 'landing_signal_trap INT' INT
    trap 'landing_signal_trap TERM' TERM
    trap 'landing_signal_trap HUP' HUP
    if ! arm_estop_watchdog "$LANDING_FILE" "$LANDING_UNIT"; then
        say "REFUSE watchdog: cannot schedule the outside ESTOP watchdog; dispatch was not paused and $ESTOP_FILE was not set"
        return 2
    fi
    pause_board
    landing_paused=1
    if ! tree_checker; then
        fail_land "the tree checker refused the landed tree"
        return 4
    fi
    if ! env_sync; then
        fail_land "the environment did not sync (pm install / webapp build)"
        return 4
    fi
    if ! finish_tails; then
        fail_land "the update tail or the CLI is not clean on the landed tree"
        return 4
    fi

    local gw sv
    gw=$(gateway_state_sha) || gw=""
    if [ "$gw" != "$head" ]; then
        if ! restart_unit user "odile-hq-upgrade-$STAMP-gw" "systemctl --user restart $GATEWAY_UNIT"; then
            fail_land "the gateway restart unit failed"
            return 4
        fi
        if ! wait_gateway_state "$GATEWAY_TIMEOUT"; then
            fail_land "the gateway did not report $head after its restart"
            return 4
        fi
    else
        say "gateway: gateway_state.json code_sha $head; already reports it, no restart"
    fi

    sv=$(health_commit "$SERVE_URL") || sv=""
    if [ "$sv" != "$head" ]; then
        if ! restart_unit system "odile-hq-upgrade-$STAMP-serve" "systemctl restart $SERVE_UNIT"; then
            fail_land "the serve restart unit failed"
            return 4
        fi
        if ! wait_health "serve 9119" "$SERVE_URL" "$SERVE_TIMEOUT"; then
            fail_land "serve did not report $head after its restart"
            return 4
        fi
    else
        say "serve 9119: already reports $head; no restart (it is restarted last, always)"
    fi

    resume_board
    if ! verify_live; then
        fail_land "the live verification did not hold after both restarts"
        return 4
    fi
    dispatcher_tail
    matrix_line "HQ upgrade landed: $release on $branch $head; gateway (gateway_state.json code_sha) and serve 9119 report it; canary OK. Log: $LOG"
    say "landed: $release on $branch $head; gateway_state.json code_sha and serve 9119 report it; canary OK"
    return 0
}

# --------------------------------------------------------------------------- main

main() {
    say "start $(now) pid=$$ mode=$([ "$check" -eq 1 ] && printf 'check' || printf 'land') release=${release:-auto}"
    preflight || return $?
    if [ "$check" -eq 1 ]; then
        board_gate check || return $?
    else
        board_gate land || return $?
    fi
    lock_gate || return $?
    pending_gate

    if [ -n "$recovered" ]; then
        if [ "$check" -eq 1 ]; then
            say "recover: a dry run switches nothing; --release $release switches HQ onto $recovered"
        else
            say "== recover: switch $branch $head -> $recovered ($(now))"
            if ! git_ checkout --quiet "$recovered" 2>&1; then
                say "REFUSE recover: git checkout $recovered failed; the tree did not stay clean"
                return 2
            fi
            branch=$recovered
            head=$(git_head)
            say "recover: HQ is on $branch $head, which contains $release"
        fi
    fi

    landable=0
    land_mode=""; land_source=""; land_branch=""; land_ref=""; land_why=""; land_blocked=""
    if [ -n "$release" ]; then
        resolve_release || return $?
        containment=0
        contained || containment=$?
        if [ "$containment" -ne 0 ] && find_landable; then
            landable=1
            # Refused before any switch in both modes: a tree below a fork branch
            # HQ already has is a downgrade, not an upgrade.
            forward_gate || return $?
        fi
    else
        containment=1
    fi

    if [ "$check" -eq 1 ]; then
        # A dry run switches nothing, so it reports the branch as it is — unless a
        # landing would move it onto the release tree, which makes the older
        # branch the intended state, not a revert.
        if [ "$landable" -eq 0 ]; then
            newest_gate || return $?
        fi
        verify_live || { say "FAIL check: the live install does not name its checkout; run tools/hq_upgrade.sh --release <tag> once it is staged"; return 4; }
        if [ "$tail_present" -eq 1 ]; then
            say "FAIL check: an owed update tail is still present (--release finishes and clears it)"
            return 4
        fi
        if [ -z "$release" ]; then
            release_query
            return $?
        fi
        if [ "$containment" -ne 0 ]; then
            if [ "$landable" -eq 1 ]; then
                ready_to_land
                return 0
            fi
            staged_line
            [ -n "$land_blocked" ] && say "stage: $land_blocked"
            say "(dry run: nothing was staged; run --release to stage the merge)"
            return 3
        fi
        say "check: $release is contained in $branch; the live install is on $head; a fresh worker answers OK"
        return 0
    fi

    if [ "$landable" -eq 1 ]; then
        move_onto_release || return $?
        containment=0
    fi
    newest_gate || return $?

    if [ "$containment" -ne 0 ]; then
        stage_dir=$(stage_dir_for)
        if [ -n "$land_blocked" ]; then
            staged_line
            say "stage: $land_blocked"
            say "stage: $stage_dir"
            matrix_line "HQ upgrade STAGED, rebase needed: $release; $land_blocked. Log: $LOG"
            return 3
        fi
        stage_release "$stage_dir" || {
            fail_stage "the stage for $release did not complete ($stage_dir)"
            return 4
        }
        staged_line
        say "stage: $stage_dir"
        matrix_line "HQ upgrade STAGED, rebase needed: $release is not contained in $branch; stage $stage_dir. Log: $LOG"
        return 3
    fi
    land || return $?
}

if [ "$estop_watch_mode" -eq 1 ]; then
    estop_watch "${estop_watch_args[@]}"
    exit $?
fi

mkdir -p "$LOG_DIR" 2>/dev/null || { say "hq_upgrade: cannot create $LOG_DIR"; exit 4; }

if [ -n "${HQ_UPGRADE_LOG_FILE:-}" ]; then
    # Re-execed by detach_landing: the shared log is our output, written
    # directly so a dead caller's closed pipe cannot interrupt the landing.
    LOG=$HQ_UPGRADE_LOG_FILE
    mkdir -p -- "$(dirname -- "$LOG")" 2>/dev/null || true
    exec >>"$LOG" 2>&1
    main "$@"
    rc=$?
    if [ -n "${HQ_UPGRADE_RESULT_FILE:-}" ]; then
        printf '%s\n' "$rc" >"$HQ_UPGRADE_RESULT_FILE" 2>/dev/null || true
    fi
    say "log: $LOG"
    exit "$rc"
fi

if [ "$DETACHED" != 1 ] && [ "$check" -eq 0 ] && in_gateway_cgroup; then
    detach_landing
    exit $?
fi

exec > >(tee -a "$LOG") 2>&1
tee_pid=$!
main "$@"
rc=$?
say "log: $LOG"
if [ -n "${tee_pid:-}" ]; then
    exec 1>&- 2>&-
    wait "$tee_pid" 2>/dev/null || true
fi
exit "$rc"
