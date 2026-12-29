# ADR-011 — Hermes v1.0.0: one replay branch, one pin, and what Odile keeps

**Status:** Accepted · 10 December 2026 · Architect · card `t_ea583962`
**Re-cut:** 11 December 2026 · Architect · card `ODL-372` · §3.6 states the forward-only
rule (the newest v1.0.0+ head, never a pinned older checkout, never reverted) and dates
the v0.23.3 pin shape as an interim; ADR-008's header, §6, §8 and §10 are re-cut in the
same commit.
**Numbering:** this is ADR-011, not the card's working title "ADR-009-hermes-v1.0.0".
`ADR-009-machine-pool.md` already owns 009 and `ADR-010-odile-mobile.md` owns 010; a
second 009 would make the number stop naming one decision. The card's label is kept in
its title only.
**Answers:** which of Odile's 15 Hermes commits survive v1.0.0, which are obsolete, how
each of the 11 merge conflicts resolves, what the exact new pin is, what a tenant's
config and schema need, and how HQ, the image, the bench and a rollback work.
**Binds:** `installer/odile_install.py` (`HERMES_REPO_URL`, `HERMES_BRANCH`,
`HERMES_COMMIT`, `HERMES_VERSION_PREFIX`, `HERMES_INSTALL_SHA256`,
`TENANT_CONFIG_TEMPLATE`, the `--self-test` pin assertion), `deploy/image/install-stack.sh`
(`EXPECTED_VERSION`, `HERMES_BRANCH`, `HERMES_COMMIT`), `deploy/image/bench.py`,
`deploy/image/firstboot-fixture.py`, `release/odile_install.py` and `release/manifest.json`,
`deploy/hermes-gateway/` (`check-takeover.py`; `apply-patches.sh` and the three patch
files were deleted on 11 December 2026), the Hermes fork's release branches
(`odile/v1.0.0`, and `odile/v1.0.1`–`odile/v1.0.2` from 11 December 2026), and HQ's
checkout.
**Related:** ADR-008 (one gateway; §6's patch artifacts, I1/I2/I5/I6), ADR-009 (machine
pool), ADR-010 (one origin, `/` and `/m/`), `docs/architecture/PIN-POLICY.md`,
`docs/architecture/ADR-factory-backup.md` §5.2, `docs/runbooks/install.md` §4b and §12.6,
`docs/runbooks/image-bench.md`, `docs/CLAIMS.md` §3 gap 1, `docs/MVP-V0.1.md` §6.1.
**Decision owner:** Architect. **No escalation to Savio.** This moves a version pin,
replays code that already exists, and adds no provider, no network path, no trust
boundary, no standing credential on a tenant and no sentence stronger than
`docs/CLAIMS.md`. The only externally visible change is the string `v1.0.0` inside the
signed manifest's Hermes commit, which gap 1 already scopes as an app-layer pin.
**Evidence:** `docs/ops/evidence/2026-12-10-hermes-v1.0.0/` (git-excluded, on this host):
`pre-state.txt`, `update.log`, `board-live.txt`, `webapp-link.txt`, `cards/`,
`webapp-390.png`, `webapp-390-nav.png`, `webapp-1440.png`.

---

## 0. The short answer

Replay Odile's 15 commits onto v1.0.0 as **one merge commit** on a new branch
`odile/v1.0.0`, resolve the 11 conflicts by the table in §3.3, pin tenants to that
branch's head and keep HQ on the fork's newest release branch — the newest head, never a
pinned older checkout, never a revert (§3.6). **Fourteen of the fifteen commits survive;
one hunk inside one of them is obsolete** because v1.0.0's respawn guard already
supersedes a stale failure stamp (§3.4.1). Nothing Odile built is thrown away, and nothing
upstream is re-implemented: every conflict is either "take upstream, re-apply one hunk" or
"take upstream's file and put Odile's hunk in the function upstream moved it to".

**The finding behind the urgency.** HQ was running **vanilla** v1.0.0 from 05:49Z until
the interim restore at 09:29:13Z (§3.6); on that checkout:
`git rev-parse odile/v1.0.0-hq` was the v1.0.0 commit itself, zero commits on top, clean
tree, and `grep -c resume_after_restart cron/jobs.py` is `0`. All three tracked patches
under `deploy/hermes-gateway/patches/` failed `git apply --check` against it (3 of 3
conflict). So the upgrade did not "carry" Odile's behaviour into v1.0.0 — it dropped it,
and the artifact that was supposed to carry it no longer applies. A v1.0.0 HQ without the
artifacts has: a 402 billing wall requeued as a throttle without counting a failure
(D-944 dead), a cut cron occurrence never re-fired (ADR-008 I6 dead), a supervised start
that does not take over a stale console owner (ADR-008 I2 dead), a stranded person turn
that waits for `/discard` after every hard cut (boot sweep dead), and `/discard` copy
that still teaches the restart story.

---

## 1. The invariants at risk

Each sentence is falsifiable, and the ones marked **false today** are measurable right
now on this host.

1. **I1 — one gateway, unit-owned** (ADR-008 I1/I2). After a boot or a
   `systemctl --user restart`, at most one `gateway run` serves the home, it is the
   unit's `MainPID`, and a supervised start takes a provable foreign owner over instead
   of attaching and exiting. **False on HQ today**: the takeover is a fork commit, and
   v1.0.0 only has `_start_gateway_replace_existing_instance(pid, replace)` with a fixed
   10 s wait (`gateway/run_bootstrap.py:68`).
2. **I2 — the occurrence survives** (ADR-008 I6). A cron occurrence cut by a drain is
   re-fired once for the same `scheduled_instant` when the job declares
   `resume_after_restart`. **False on HQ today**: `resume_after_restart` appears zero
   times in v1.0.0's `cron/`, `gateway/` and `hermes_cli/`.
3. **I3 — a provider wall is counted, a throttle is not** (D-944). A `billing`-classified
   failure exits 1 so the dispatcher counts it and parks the card on the second
   consecutive death with the provider's own sentence; a `rate_limit` exits 75 and is
   requeued uncounted. **False on the v1.0.0 checkout**: `hermes_cli/turn_exit.py:8` still lists
   `billing`, and a probe of `turn_exit_code({'failed': True, 'failure_reason':
   'billing'}, kanban_worker=True)` returns 75 on the v1.0.0 tree.
4. **I4 — a stranded turn is settled at boot, on every lane, never replayed** (boot
   sweep), and **`/discard` means a turn fenced `unknown` inside a live owner**, not a
   turn lost to a restart. **False on the v1.0.0 checkout**: v1.0.0 settles only *unattended*
   admissions (`gateway/session_unattended_unknown.py:42-61`), and a person's unknown
   still pauses its queue until the user's `/discard`
   (`gateway/session_local_recovery.py:545-546`).
5. **I5 — one tenant, one origin, one agent** (ADR-010). `/` and `/m/` are two views of
   one gateway, one session store and one `state.db`; nothing a pin bump introduces may
   put a second session authority on the box. The new `dashboard.sessions` key is the
   one that can: a standalone `hermes serve` with no gateway answers by starting a
   sessions-only gateway (§3.5.1).
6. **I6 — the tenant's gate is the same gate.** `webapp.public_url` still names the
   machine and still answers `400 Invalid Host header` to any other Host; the `.env`
   basic-auth triple still opens the Webapp and `/api/sessions` still answers 401 to an
   anonymous request (`docs/CLAIMS.md` §4.11).
7. **I7 — one tree, one line.** The commit a tenant installs is an ancestor of the
   commit HQ runs, and HQ's head never moves behind it: `git merge-base --is-ancestor
   <the installer's HERMES_COMMIT> <HQ HEAD>` is true. HQ moving ahead of a shipped image
   is an upgrade; a tenant pin ahead of HQ, or HQ checked out behind either, is the drift
   two pins produce until a bench pass stops meaning anything.
8. **I8 — rollback is a re-pin, not a downgrade.** A tenant's `state.db` and `kanban.db`
   migrate forward on first open; going back means rebuilding the image from the previous
   pin and restoring, not running an older build over a newer store.

A change that breaks 1–8 is a different product. The rest of this document is the
mechanical answer to each.

---

## 2. What was measured

All commands ran on this host on 2026-12-10 against `/root/.hermes/hermes-agent` while
it was checked out at the v1.0.0 commit `2e0157dd93` (05:49Z–09:29:13Z, §3.6), and the
Odile tree at `main` commit `c7baf41d`. The interim restore did not change any value in
this table; it changed which tree HQ served at the time.

| Fact | Measured | Source |
|---|---|---|
| The fork's delta is 15 commits | `git log --oneline --no-merges caafe5389a..84548ee6ff` lists exactly 15; `git diff --stat` = 116 files, 2382 insertions, 418 deletions | fork checkout |
| The merge preview conflicts are the card's 11 | `git merge-tree --write-tree --name-only 2e0157dd93 84548ee6ff` exits 1 with tree `f3a1d1a16a7c03136a4963ff5601df6b2cb7fa99` and exactly those 11 paths; every other file auto-merges | fork checkout |
| HQ ran vanilla v1.0.0 in the measured window (05:49Z–09:29:13Z) | `git rev-parse odile/v1.0.0-hq` = `2e0157dd930767521e3f9ed1a7f61a7b59a0576d` = `git rev-parse 2e0157dd93`; `git rev-list --count 2e0157dd93..odile/v1.0.0-hq` = 0; `git status --porcelain` empty | HQ checkout |
| The three patch artifacts no longer apply | at the commit `544c1ca2`: `git apply --check deploy/hermes-gateway/patches/000{1,2,3}-*.patch` → all three conflict (the files were retired by `t_62997dfb`, §3.4.5) | Odile tree at v1.0.0 |
| The suite notices only half the loss | `HERMES_CHECKOUT=/root/.hermes/hermes-agent python3 -m unittest tests.test_gateway_drain_reclaim tests.test_cron_resume_after_restart`: 30 tests, `failures=5, errors=5, skipped=11`; the 10 `DrainHandoffTests` skip with `needs a Hermes checkout carrying the patch`, and the resume module is the one that fails | Odile tree at v1.0.0 |
| A billing wall is still exit 75 | `turn_exit.py:7-9` keeps `billing` in `TRANSIENT_PROVIDER_REASONS`; `turn_exit.py:34-38` returns `KANBAN_RATE_LIMIT_EXIT_CODE` (75, `kanban_db.py:311`) for a transient reason; probe returns 75 for a billing failure | v1.0.0 tree |
| A review handoff does not clear the stamp | `request_review`'s UPDATE (`kanban_db.py:3313-3325`) writes status/claim/pid only; its docstring still says "never touches block recurrence accounting"; probe: `last_failure_error` and `consecutive_failures=1` survive `request_review` | v1.0.0 tree |
| The respawn guard's reader rule is upstream's already | `check_respawn_guard` moved to `hermes_cli/kanban_db_respawn_guard.py:48`; `_blocker_evidence` (`:172-184`) returns the latest run's own error and `None` for any outcome outside `{'spawn_failed','timed_out','gave_up'}`, so a completed/review_requested/changes_requested run supersedes the stamp | v1.0.0 tree |
| No boot sweep on any person lane | `gateway/session_stranded_unknown.py` does not exist; `gateway/session_authority.py:1859-1862` runs `admissions.recover` then `settle_recovered_unattended` only; `gateway/session_unattended_unknown.py:23-34,42-61` filters `is_unattended` (cron/automation/webhook/kanban) | v1.0.0 tree |
| `dashboard.startup_orphan_sweep` is a different mechanism | it closes session *rows* whose source is `tui/desktop/subagent/unknown` (`tui_gateway/session_reaper.py:462,479-498`), is scheduled only from the TUI/WS entry points, and its own config comment says messaging sessions are never touched (`hermes_cli/config_defaults.py:1006-1017`) | v1.0.0 tree |
| `dashboard.sessions` is new and defaults to `gateway` | `hermes_cli/web_server_session_relay.py:42-63`: absent or null → `gateway`, except on an agent Hermes Cloud runs; `_relay_wanted` is false when the process has its own session authority | v1.0.0 tree |
| The gateway still serves the tenant Webapp | `hermes_cli/webapp_access.py:3`; `gateway/webapp_listener.py:95-125` still requires `webapp.public_url` when `webapp.enabled` and still refuses with a named reason | v1.0.0 tree |
| The sign-in env contract is unchanged | `HERMES_DASHBOARD_BASIC_AUTH_{USERNAME,PASSWORD,PASSWORD_HASH}` (plus `_SECRET`, `_TTL_SECONDS`) are read by `plugins/dashboard_auth/basic/__init__.py` and `hermes_cli/dashboard_password.py:13,29-30` | v1.0.0 tree |
| v1.0.0 adds a second gate nobody asked for | `dashboard.session_token_auth.enabled` defaults to `true` (`hermes_cli/config_defaults.py:1038`): a provisioned `HERMES_DASHBOARD_SESSION_TOKEN` authorizes the gated dashboard. Harmless when unset; a standing credential if set | v1.0.0 tree |
| Platform adapters are plugins now | `plugins/platforms/<name>/plugin.yaml` with `kind: platform` (e.g. `plugins/platforms/matrix/plugin.yaml`); valid kinds are `standalone\|backend\|exclusive\|platform\|model-provider` (`hermes_cli/plugins_manifest.py:28`) | v1.0.0 tree |
| The mobile plugin's contract still holds | `hermes-mini` is `kind: standalone`, `manifest_version: 2`, `requires_hermes: ">=0.23.0"`; all six hooks it provides are still registered (`hermes_cli/plugins.py`, `hermes_cli/plugins_activation.py`); `/dashboard-plugins/{plugin}/{path}` is still served (`hermes_cli/web_routers/dashboard_ui.py:405,412`); `plugins.enabled`/`disabled` still gate loading (`hermes_cli/plugins_discovery.py:116-133`) | both trees |
| The kanban schema moves by one additive column | `tasks.scheduled_until` (`hermes_cli/kanban_db.py:883`); added at connect under a savepoint (`hermes_cli/kanban_db_connect.py:915,1156-1169`), and the first add arms parks made before it existed. Tool names are byte-identical between the two trees | both trees |
| `state.db` moves 33 → 35, forward only | `persistence/sqlite/_schema_ddl.py:124` (35) vs the fork's 33; `_run_data_migrations` gates every step on `current_version < N` (`_schema.py:1211-1308`) and an unknown newer layout is never stamped down (`_schema.py:1176`) | both trees |
| The remote-VCS guard blocks four classes plus three flags | `approval/detection/remote_vcs.py:88-106`, applied at `approval/gate.py:878-903` (unattended, mode deny): `gh pr merge`, `gh release create\|delete\|edit`, `gh api` writes, `git push` to main/master, and `git push --all\|--mirror\|--branches`. `git push origin feature-branch` and a local `git merge` are **not** matched — measured by import: `detect_remote_writes('git push origin feature-branch') == []` | v1.0.0 tree |
| The served `install.sh` has moved off its pin | served twice today: 71,922 B, `834210f073bf44b46d7831cb909287a5582de9dcad322c76e8fd7a70339faa39`, byte-identical to `scripts/install.sh` in the v1.0.0 tree; the installer pins `c73dad4dcf7c…` (68,015 B at cut time) | `curl` + `sha256sum`; `docs/runbooks/install.md:549` |
| The 390 evidence is a compressed desktop shell | `webapp-390.png`: empty chat, two floating controls (menu left, panel right), one composer, **no bottom navigation**; `webapp-390-nav.png` is not a drawer-open shot (same empty chat with the model label); `webapp-1440.png`: three-column shell, `Chats · Agents · Connections · Hermes Market · Library · Routines`, a "What moved" card and a "Switch back to classic" action | the evidence PNGs |

---

## 3. The decision

### 3.1 One replay branch, merged — not rebased

The branch `odile/v1.0.0` was cut from `2e0157dd93` and `84548ee6ff` was **merged**
into it once. A merge gave one conflict-resolution pass over the 11 files and kept the
15 commits as history; a rebase would have taken the same 11 conflicts fifteen times with
a different base each round, and the fork's commits are interdependent (the boot sweep's
tests, then the copy that describes it, then the message wording).

`odile/main` does not move. `refs/heads/odile/main` on the `odile` remote stays at
`e89b13c77b17e260204b900a4cbba8fd446d6565` (read it with
`git ls-remote --heads odile \| grep odile/main`; the local branch of that name reads
`774a456f7a`, seven commits ahead, and is not the pin) as the rollback pin for every
image already built.

**The wip commit is split on replay.** `84548ee6ff` is a 700-line "wip:" commit that
carries three unrelated behaviours. Replaying it as one commit makes a revert of any one
of them a revert of all three. The replay is three commits, in this order, with the
files the fork changed assigned exactly once:

| Commit | Files | Behaviour |
|---|---|---|
| `cron: resume a drain-cut occurrence (resume_after_restart)` | `cron/jobs.py` | the §3.4.4 re-fire, unchanged |
| `gateway: supervised start takes the host over; drain hands cards back` | `gateway/run_bootstrap.py`, `gateway/run_shutdown.py`, `gateway/session_kanban.py`, `gateway/session_managed_worker.py`, `hermes_cli/gateway.py`, `hermes_cli/gateway_runtime_service.py` | ADR-008 §3.2/§3.3/§3.5: MainPID takeover, exit 78 park, the 5 s card hand-off and the pre-hard-drain cron/API window |
| `kanban: needs_split at the 80% budget checkpoint` | `agent/prompt_builder.py`, `agent/turn_iteration_prep.py`, `hermes_cli/kanban_db.py` (VALID_BLOCK_KINDS), `hermes_cli/kanban_parser.py`, `tools/kanban_tools_schemas.py` | the checkpoint + `kanban_block(kind="needs_split")` |

The commit order matters for one test: the drain hand-off's `_drain_work_counts` uses
`kanban_turn_count`, which the first gateway commit introduces.

### 3.2 The pin — exact values

This is the whole pin. Every row is exact: `HERMES_COMMIT` was read back from the branch
in the commit that wrote it (`t_6e5d4367`, merged 11 December 2026 as `59fdde2d`), because
inventing a value is the one thing the installer's own fence exists to catch.

| Constant | Old | New |
|---|---|---|
| `HERMES_REPO_URL` | `https://github.com/Odile-AI/hermes-agent.git` | unchanged |
| `HERMES_BRANCH` | `odile/main` | `odile/v1.0.0` |
| `HERMES_COMMIT` (installer, 40 hex) | `e89b13c77b17e260204b900a4cbba8fd446d6565` | `3b7b27ab49e5fe24a79a0445bafbac07777e903a` — the head of `odile/v1.0.0` the replay produced (`git rev-parse odile/v1.0.0`, pushed 2026-12-10), written in the same commit as the constant |
| `HERMES_VERSION_PREFIX` | `Hermes Agent v0.23.3` | `Hermes Agent v1.0.0` |
| `install-stack.sh EXPECTED_VERSION` | `Hermes Agent v0.23.3` | `Hermes Agent v1.0.0` |
| `install-stack.sh HERMES_BRANCH` / `HERMES_COMMIT` | `odile/main` / `e89b13c77b` | `odile/v1.0.0` / the same 40-hex head (the short form is fine here; `install.sh` accepts both) |
| `deploy/image/bench.py EXPECTED_VERSION` | `Hermes Agent v0.23.3` | `Hermes Agent v1.0.0` |
| `deploy/image/firstboot-fixture.py` `hermes_version` | `Hermes Agent v0.23.3` | `Hermes Agent v1.0.0` |
| `installer/odile_install.py` self-test fence (`:20185-20192`) | asserts branch `odile/main`, prefix `v0.23.3`, 40-hex commit | asserts branch `odile/v1.0.0`, prefix `v1.0.0`, the same 40-hex commit |
| `release/odile_install.py` + `release/manifest.json` `commit` | the old pin | regenerated from the new installer by the release cut, not hand-edited |
| `HERMES_INSTALL_SHA256` | `c73dad4dcf7c9ecadb98578e28cc763d23d7be3fa1b513545319038795493214` | **separate deliberate step** (card scope): the served script today is `834210f073bf44b46d7831cb909287a5582de9dcad322c76e8fd7a70339faa39`, 71,922 B, and identical to `scripts/install.sh` at v1.0.0 |

`HERMES_VERSION_PREFIX` stays a prefix on purpose: a branch head N commits past the tag
reports `Hermes Agent v1.0.0+N.g<sha>`, and both gates are prefix matches
(`install-stack.sh:194` is a `case … in "$EXPECTED_VERSION"*)`, the installer compares
`startswith`, `installer/odile_install.py:17848`).

**Why the commit is a cell and not a number.** `install.sh` refuses a `--commit` that is
not an ancestor of the branch it cloned, and the installer fences the three constants
together (`:20185-20192`). The head is whatever the replay produces; the fence is what
makes the row safe. The pin card `t_6e5d4367` filled it on 11 December 2026, the verifier
re-read it, and the value is quoted in the table above.

**The install.sh step is not optional bookkeeping.** The installer's classic path hashes
the fetched script and refuses before `bash` (`installer/odile_install.py:17788`), and the
served bytes no longer match the pin — so a from-scratch classic install fails today,
before any v1.0.0 work. It does not bite the image path: `install-stack.sh:201-207`
downloads the script and runs it with no hash gate, and `ensure_install` returns early
when the launcher and `.git` already exist (`:17842-17855`). The re-pin is deliberate:
fetch, `sha256sum`, diff against the previous script to see what changed, then write the
value.

### 3.3 The 11 conflicts, one row each

"Ours" is v1.0.0. "Theirs" is `odile/pre-v1.0.0-hq`. Every row names the test that
proves the resolution, and no row is "take one side and move on" without saying which
hunk survives.

| # | File | Resolution | Test |
|---|---|---|---|
| 1 | `apps/desktop/src/store/session-dot-state.ts` | **Ours**, plus theirs' comment sentence. Ours claims async delegation as its own `delegating` state (HADESK-249, pulsing violet); theirs claimed `background` and added a comment about a queue paused behind an `unknown` turn — which is still true in v1.0.0, because v1.0.0 still pauses on an unknown. Keep `claim(delegating, 'delegating')` and take theirs' comment text. | `apps/desktop` store suite (`session-dot-state.test.ts`): the `delegating` state is asserted by upstream's own test; no Odile assertion to add. |
| 2 | `cron/jobs.py` | **Both.** v1.0.0 added a keyword-only `silent` to `_record_run_outcome` (`:2388-2391`). Theirs captures `delivery_queued`/`consumed` before the mark and calls `_plan_resume`/`_settle_resume` around `_advance_after_run`. Keep theirs' block and pass `silent=silent` in the `_record_run_outcome` call, or a `[SILENT]` run stops being silent. | the re-cut `tests/cron/test_resume_after_restart.py` (lifted from `tests/test_cron_resume_after_restart.py`) plus v1.0.0's cron mark suites. |
| 3 | `gateway/run_bootstrap.py` | **Both.** Ours added `STOP_PATH_MODULES` + `preload_stop_path_modules()` (preload at boot so a stop after an in-place upgrade reads from memory, `#159067`). Theirs changed `_start_gateway_replace_existing_instance` to take `*, drain_wait_s: float = 10.0` and added the takeover helpers. Keep ours' module tuple verbatim and add theirs' parameter + helpers; the tuple stays because a stop path that imports late is exactly the failure a takeover's drain would hit. | `tests/gateway/test_stop_path_preload.py` (ours) and a lifted `tests/gateway/test_supervised_takeover.py` (theirs' drill, re-cut to v1.0.0's helper names). |
| 4 | `gateway/run_shutdown.py` | **Both, twice.** (a) `_drain_work_counts`: ours counts every managed turn and adds the restart-safe cron count; theirs subtracts kanban turns via `kanban_turn_count`. Combine: `managed = max(0, managed_turn_count(self) - kanban_turn_count(self))`, keep the restart-safe cron branch, return the five-tuple. (b) ours wraps the stop phases in `with disarm_after_teardown(...)` (`:2108`); theirs has a `try:` with the hand-out window before `_stop_begin_teardown`. Keep ours' `with` and nest theirs' `_settle_cron_before_the_hard_drain` call inside it, plus the single line that clears `_external_drain_hold` in `_stop_begin_teardown`. | `tests/gateway/test_cron_shutdown_drain.py`, `test_clean_shutdown_marker.py`, `test_cron_drain_floor.py` (ours) and the lifted drain-handoff test. |
| 5 | `hermes_cli/commands.py` | **Theirs' description and flags, ours' registry shape.** After the boot sweep, "Drop a turn lost when Hermes restarted" is false; the live-owner wording is true. Set the description to theirs' sentence, `gateway_only=True`, and drop `desktop="terminal"` — the command needs a live owner, and v1.0.0's own docs give the CLI form as `/discard <admission_id>`. | `tests/hermes_cli/test_commands.py` (registry + Slack parity) and `tests/hermes_cli/test_sessions_discard.py`. |
| 6 | `hermes_cli/commands_platforms.py` | **Ours' set, theirs' comment.** Three-way (`caafe5389a` base / `2e0157dd93` ours / `84548ee6ff` theirs): v1.0.0 **dropped** `topup`, `egress` and `heartbeat`, **renamed** `platform`→`platforms` and **added** `billing`; the fork's set is the base's, and it changed only the `discard` comment. Keep ours' set exactly (it already carries `discard`) and take theirs' comment line — a merge on the set re-adds three commands upstream retired and drops `billing`. | `tests/hermes_cli/test_commands.py` (it reads `_SLACK_VIA_HERMES_ONLY`). |
| 7 | `hermes_cli/kanban_db_dispatch.py` | **Ours verbatim.** v1.0.0 moved `check_respawn_guard` out to `hermes_cli/kanban_db_respawn_guard.py` and its `_blocker_evidence` reader is stronger than the fork's tuple. Do not re-apply the tuple here; the D-944 hunks land in `kanban_db.py` and `turn_exit.py` instead (§3.4.1). | `tests/hermes_cli/test_kanban_respawn_guard.py` (ours) + the new review-lifecycle test. |
| 8 | `website/docs/developer-guide/hosted-profile-owners.md` | **Ours' structure, theirs' subject.** Replace "Unknown work offers confirmed Discard" with theirs' "A turn fenced `unknown` inside the live owner offers confirmed Discard, never Retry". One sentence, same paragraph. | doc re-read; `rg -n "live owner" website/docs/developer-guide/hosted-profile-owners.md` finds exactly one. |
| 9 | `website/docs/reference/slash-commands.md` | **Ours' table, theirs' `/discard` row** and ours' `/status`, `/stop` rows untouched. Ours' rows are newer (the recap block, the `/stop` scope); theirs' `/discard` sentence is the one that becomes true after the sweep. | doc re-read; `rg -n "settled interrupted at the next start"` finds the row once. |
| 10 | `website/docs/user-guide/desktop.md` | **Ours, plus theirs' lost-turn paragraph.** Ours already says "the worker running a turn is lost mid-run"; add theirs' second half (an unclean restart settles its own turns, nothing waits, nothing to discard) and keep ours' queue-survives-restart sentence. | `rg -n "Turn lost during restart"` must return **zero** in this file after the copy sweep; the label becomes `Turn lost mid-run`. |
| 11 | `website/docs/user-guide/features/web-dashboard.md` | **Ours, plus theirs' parenthetical.** Ours' delete section is newer (mutation identity). Take "a managed worker lost mid-turn; an unclean restart settles its turns at the next start" into the `unknown_execution` sentence. | doc re-read; the `409 unknown_execution` paragraph names both cases once. |

Two rules bind every row. Docs and copy land **in the same commit as the code that
makes them true** (rows 5, 8–11 depend on the boot sweep and the drain hand-off), or the
branch carries a lying doc. And a resolution that changes a registry, an enum or a
default gets its upstream parity test re-cut in the same commit — rows 5 and 6 are the
two that go red otherwise.

### 3.4 What survives, what is obsolete, what is re-implemented

#### 3.4.1 D-944, billing-wall accounting (5 commits: `04ed82c09a`, `506dcf9028`, `945198beff`, `45e4d37767`, `edc8a222a8`) — keep, one hunk obsolete

| Hunk | v1.0.0 state | Disposition |
|---|---|---|
| `hermes_cli/turn_exit.py:6-9` — drop `billing` from `TRANSIENT_PROVIDER_REASONS` | absent | **keep**, verbatim. This one line is the whole counting fix |
| `hermes_cli/kanban_db.py::request_review` — clear `last_failure_error` and `consecutive_failures` (`:3313-3325`) | absent; docstring says the opposite (`:3231`) | **keep**; re-cut the docstring in the same commit |
| `hermes_cli/kanban_db.py::request_changes` — clear `last_failure_error`, keep the counter (`:3413-3424`) | absent | **keep**; re-cut the comment at `:3411-3412` |
| `kanban_db_dispatch.py::check_respawn_guard` — the four-outcome tuple | moved to `kanban_db_respawn_guard.py:48`, reader already supersedes the stamp (`:125-128`, `:169-184`) | **obsolete** — do not re-apply |
| comment/doc re-cuts in `cli_single_query.py:132-134,142,155-157,298-304`, `kanban_db.py:309-311`, `agent/kanban_turn_recovery.py:19-21,61-67`, `website/docs/reference/cli-commands.md:201-205`, `website/docs/user-guide/features/kanban.md:576-582` | all still carry the retired booking | **keep** as documentation, in the same commit as the code |
| tests: `tests/agent/test_kanban_turn_recovery.py:537,667`, `tests/gateway/test_kanban_result_exit.py:41`, `tests/hermes_cli/test_single_query_exit_contract.py:48` (+ new billing-counted test), `tests/gateway/fixtures/kanban_owner_probe.py:162-165`, `tests/gateway/test_session_kanban.py:59,73-75` | all assert the retired booking | **keep** — these go red the moment `turn_exit.py` changes; they land in the same commit |
| test `tests/hermes_cli/test_kanban_review_lifecycle_complete.py:731-783` | pins the *opposite* (request_review preserves the counter, `:753,:769`) | **mandatory re-cut**: handoff resets, bounce/reopen keep, a crash after `changes_requested` still trips at 2 |
| new `tests/hermes_cli/test_kanban_review_lifecycle.py` case (writer-side clearing) | absent | **keep** |

The reader-side rule is the one thing that gets *deleted*: v1.0.0's `_blocker_evidence`
already ignores a stamp an older run wrote, and it also covers `blocked`, which the
fork's tuple did not. The writer-side clearing stays load-bearing — measured: after a
`timed_out` run with no error of its own, the guard still answers `blocker_auth` until
`request_review` clears the stamp.

#### 3.4.2 The boot sweep (6 commits) — keep, re-implemented against v1.0.0's seam

v1.0.0 has the *unattended* half (`gateway/session_unattended_unknown.py`) and the
*viewer-close* half (`gateway/session_viewer_close.py:383-410`); it has nothing for a
person's stranded turn on an open session, on any lane. So:

| Commit | Disposition |
|---|---|
| `7cdd437d96` (adds `settle_stranded_local`) | **keep** — new `gateway/session_stranded_unknown.py`, modelled on `settle_recovered_unattended` |
| `e0bc9004ab` (every lane, lane notices) | **re-implement** — hook `gateway/session_authority.py:1843` right after `settle_recovered_unattended` (`:1862`); add the messaging/API constants beside `AUTOMATION_INTERRUPTED_NOTICE` (`agent/turn_failure_copy.py:69-72`); leave live-owner unknowns to `/discard` and `POST /v1/runs/{id}/resolve-unknown` |
| `e89b13c77b` (re-cut seven gateway tests + two probes) | **re-implement** — the probes and journeys still assert the opposite (`tests/gateway/fixtures/local_lineage_probe.py:93-94`, `local_recovery_probe.py:177-178`, `tests/gateway/test_local_session_orphan_end.py:146-164`, the three journey suites) |
| `63135eb608` (messaging-gated crash suites) | **re-implement** — `test_native_telegram_startup_recovery.py:76`, `test_native_reply_crash_recovery.py:101`, `test_reset_paused_queue_notice.py:84-113`, `test_native_pause_notice.py:75-166` all still assert unknown+pause |
| `98d13c79de` (no notice under a delivered reply) | **keep** — the hazard is real on v1.0.0 too: `gateway/run_startup.py:750-779` still delivers a crash-left reply |
| `7deab5b227` (the v0.23.3 fork head; identity match on the turn's own input) | **keep** — paging helpers exist (`persistence/conversation/messages.py:983-994`, `session_rules/turns.py:60`) |

The invariant the sweep must not break is *never replays*: terminal `interrupted`, a
`failed_turn` boundary in the same transaction, media released, input never requeued
(`persistence/sqlite/authority/_admission_owner.py:156-200`). And it must skip a session
with a stored viewer close, which owns its own resolution.

#### 3.4.3 `/discard` (3 commits: `346665fd03`, `45b354ddb1`, `aa7dc0e4e6`) — re-implement as copy, same commit as the sweep

v1.0.0 has `/discard` (`gateway/slash_commands_session.py:168-188,280-295`,
`hermes_cli/sessions_discard.py:66-72`) and its copy still teaches "a turn lost in a
restart". The contract change is: after the boot sweep, a restart leaves nothing to
discard, so `/discard` means a turn fenced `unknown` *inside the live owner*. That is a
copy sweep across `locales/en.yaml:484` + 16 translations, the slash registry (row 5),
`hermes_cli/gateway_chat_commands.py:233`, `hermes_cli/sessions_discard.py:68-72`,
`hermes_cli/gateway_chat_view.py:37-39`, `tui_gateway/hosted_room_peer_http.py:584-587`,
the desktop queue (`queue-panel.tsx:18-19,87`, `owner-queue-reconcile.ts:74`,
`pending-submissions.ts:115`, `session-dot-state.ts:236`, 9 locales) and the five docs.
No production logic changes: **if a hunk here would change behaviour, the sweep is
wrong**, not the copy.

#### 3.4.4 The wip commit (1) — keep, split three ways

`resume_after_restart`: re-arm the consumed occurrence after a failed drain-cut (max
three, coalesced on the previous mark's `(slot, of)` audit pair, skipped when the cut
delivery was queued, `resume_exhausted` at the cap), hooked into `mark_job_run` before
`_record_run_outcome`. v1.0.0 has none of it. `recover_consumed_fire` (`cron/jobs.py:2498`)
is the quota-hold path only and is not a substitute.

The other two bundles are ADR-008 §3.3/§3.5 (takeover, card hand-off, pre-hard-drain
cron/API window, `failed`-unit startability) and the 80% checkpoint with
`needs_split`. Both keep; the split is §3.1's table.

#### 3.4.5 The three patch artifacts — retired, and their tests become fail-not-skip

`deploy/hermes-gateway/patches/0001-supervised-takeover.patch`,
`0002-drain-and-reclaim.patch` and `0003-cron-resume-after-restart.patch` were the
v0.23.3-era copy of the same three behaviours the wip commit carries. They failed
`git apply --check` against v1.0.0 (3 of 3), and keeping them beside the branch's
commits was a second copy that had already rotted — by the time anyone noticed, HQ was
running without the behaviours and no test said so. `t_62997dfb` deleted the three
files on 11 December 2026 (amendment below).

Decision (taken 10 December, before the landing): in the landing that merges the branch,
**delete the three files and `apply-patches.sh`**, and re-cut their three driving tests
from "apply the patch to the live checkout" to "the live checkout is the branch HQ runs
and its commits carry the behaviour". The landing split in two on 11 December:
`t_62997dfb` deleted the three files and re-cut the tests; `apply-patches.sh` stayed a
no-op over the empty `patches/` until `t_6e5d4367` deleted it (amendment below):

| Odile test | Before (10 December) | After |
|---|---|---|
| `tests/test_gateway_unit_dropins.py` | `PatchArtifactTests` drives `apply-patches.sh` against temp trees; `LockHeldStartPathTests` runs the patched takeover and **skips** without the patch | the drop-in assertions stay; the takeover class asserts the branch's `drain_wait_s`/takeover symbols in the checkout |
| `tests/test_cron_resume_after_restart.py` | drives the live funnel and skips unless `checkout_carries_patch()` | drives the live funnel and **fails** when the checkout does not carry `resume_after_restart` |
| `tests/test_gateway_drain_reclaim.py` | same skip shape, via `0002` | same fail-not-skip shape, via the hand-off symbols |

The skip is the defect worth naming, and it was measured on this host before the re-cut
(`HERMES_CHECKOUT=/root/.hermes/hermes-agent`): `tests/test_gateway_drain_reclaim.py`
answers 10 `DrainHandoffTests` as `skipped 'needs a Hermes checkout carrying the patch'`
and reddens only its patch-application test, so the whole hand-off behaviour is *neutral*
on a checkout without the patch; `tests/test_cron_resume_after_restart.py`, which drives
the live funnel, answers 5 failures and 5 errors. One module shouts, the other shrugs.
A `skipUnless(the patch applied)` on the behaviour a patch adds means "the behaviour is
optional"; it is not — after this ADR the checkout is the pin, so a missing symbol is a
failure.

`check-takeover.py` stays, as the post-update verifier: its path table became a
symbol/commit check (takeover helpers present, `resume_after_restart` present, exit-78
path present) in `t_62997dfb`, and `apply-patches.sh` stayed a no-op until `t_6e5d4367`
deleted it on 11 December 2026. ADR-008 §10's rows for the patch files are retired with
them; §6's route is superseded, which the ADR-008 header now records.

**Amended 11 December 2026 (`t_62997dfb`, then `t_6e5d4367`).** The three patch files were deleted
on this branch and the three driving tests are re-cut as the table says (fail-not-skip; skip only when
the checkout is absent). `apply-patches.sh` was kept at that landing rather than deleted, because the
unblock card's proof ran it as the deploy step: over the then-empty `patches/` it printed `no
patches` and exited 0, and the tests pinned that exit code. `t_6e5d4367` deleted the script in the
pin card (merged `59fdde2d`, 13:19:24Z); this branch is the patch-half repair that unblocked the
merge gate. On the live checkout at that landing
(`v1.0.0-21-g3b7b27ab49e`) both replay commits were reachable from HEAD (`b83ebb22834` for the
takeover and the hand-off, `fc41600a53d` for the re-fire); the three old artifacts neither applied
nor reversed (3 of 3). They remain ancestors of today's `odile/v1.0.2` head.

### 3.5 Config and schema migration

#### 3.5.1 `dashboard.sessions` — write it, do not inherit it

v1.0.0's default is `gateway`, and on a tenant the key is *inert*, because the tenant's
only process is `odile-agent.service` = `hermes gateway run`, which serves the Webapp
itself and has its own session authority (`_relay_wanted` is false). It stops being
inert the moment someone runs `hermes serve` or `hermes webapp` on the machine: with no
gateway answering, that process starts a **sessions-only** gateway, and with
`dashboard.sessions: legacy` it runs the turn in its own process instead. Either way the
tenant gets a second owner of one `state.db`, which I5 forbids.

Decision: add `sessions: gateway` to the installer's `dashboard` block (a new managed
key, rendered by `TENANT_CONFIG_TEMPLATE`), so the behaviour is pinned and a future
upstream default flip or a `HERMES_HOSTING` value cannot move it.

The residual hazard, stated rather than hidden: gateway discovery looks only for
`hermes-gateway.service` (`hermes_cli/gateway_runtime_service.py:118`), and the
tenant's unit is `odile-agent.service` — so a `hermes serve` on a tenant whose gateway is
down spawns an unmanaged gateway. This predates v1.0.0; v1.0.0 adds one more trigger.
The bench check in §3.7 is `pgrep -c -f '[g]ateway run'` = 1 with the unit up and after
one `hermes serve` invocation.

#### 3.5.2 Webapp auth and host

No change is needed and none is allowed: the `.env` triple still wins over config, the
Webapp still requires `webapp.public_url`, and the gate still refuses another Host. Two
additions:
* never set `HERMES_DASHBOARD_SESSION_TOKEN` on a tenant — v1.0.0 ships
  `dashboard.session_token_auth.enabled: true`, and that token would be a standing
  credential, which the access model forbids;
* `dashboard.public_url` and `webapp.public_url` both keep naming the same host, and
  neither is a fallback for the other (the 13 November outage, `t_d95b8c13`).

#### 3.5.3 Platform plugins, and the mobile connector

v1.0.0 moved the messaging adapters out of core into `plugins/platforms/*` with
`kind: platform`; the tenant has no messaging platform, and `hermes-mini` is a
`standalone` plugin that registers one at runtime through `PluginContext.register_platform`
(`hermes_cli/plugins_context.py:670`). The plugin's contract survives: `manifest_version:
2` is accepted (`hermes_cli/plugins_manifest.py:169-201`), `standalone` is a valid kind
(`:28`), all six hooks it provides are still registered, `plugins.enabled`/`disabled`
still gate loading, and `/dashboard-plugins/{plugin}/{path}` is still served. What moves
is the image's plugin tree and the `plugins:` block, which the installer already writes
as `enabled: [hermes-mini]` / `disabled: []` from `webapp.mobile.enabled`.

So `/m/` keeps working with no plugin change. The bench proves it (§3.7), and the ADR
does **not** bump the plugin's `requires_hermes` (`>=0.23.0` already admits 1.0.0);
bumping it would be a version string that changes nothing.

#### 3.5.4 Kanban schema and tools

One additive column (`tasks.scheduled_until`), added by the connect path under a
savepoint, and idempotent on the second open. An existing tenant `kanban.db` migrates on
first connect with no manual step; two facts go in the handoff: the first add *arms
parks made before the column existed*, and the tool names are unchanged, so no skill or
prompt breaks. Odile's `needs_split` is the one enum addition, and it is a closed enum
write — validated at `hermes_cli/kanban_db.py:3110-3111`, so an older reader refuses
rather than executes.

#### 3.5.5 `state.db`

33 → 35, forward-only, with the tolerant-reader rule already implemented: migrations are
gated on `current_version < N`, and an unrecognised newer layout is never stamped down.
That makes an in-place downgrade *tolerable* but not *supported* — see I8 and §3.7's
rollback.

### 3.6 HQ — the newest v1.0.0+ head, never a pinned older checkout

**The rule (Savio, 2026-12-10T20:19:48Z).** "B, make sure everything HQ upgrades to
Hermes v1.0.0 and nothing reverts back. Also make sure nothing blocks / reverts Hermes
upgrades in the future; I've never set a rule to pin / revert Hermes versions."

HQ runs the newest v1.0.0+ head of the fork's release branch — `odile/v1.0.0` for the
v1.0.0 replay, and each later replay branch cut from it (`odile/v1.0.1`, merged at
09:00:19Z, and `odile/v1.0.2`, merged at 09:43:42Z, both on 11 December) — and stays
there. A tenant's pin may lag behind it (§3.2): that is the containment rule below, not
drift. No card pins HQ, no card reverts
it, and no card reproduces an older shape on the live checkout: not a `git checkout
--detach` of an older sha, not a checkout of `odile/main` or `odile/v1.0.0-hq`, and not
`apply-patches.sh` against `/root/.hermes/hermes-agent`. At this re-cut the checkout is on
`odile/v1.0.2` at the merge commit `e55807b4892a` (`Hermes Agent v1.0.2+23.ge55807b`), and
the next release moves it forward.

A move is complete only when the **process** and the **tree** agree: `hermes update` →
put the release branch back (`git switch` the branch, never a detach) → `python3
deploy/hermes-gateway/check-takeover.py` → one restart of the gateway and of `hermes
serve` → both `/api/health` reads name the same commit as `git rev-parse HEAD`. The
11 December landings are the measured example: the checkout moved to `odile/v1.0.1` at
09:06:11Z, and both health reads still named `3b7b27ab49e` — the v1.0.0 head — until the
restart landed at 09:22:29Z, after which both named `ff0b9f5a9412`. It moved to
`odile/v1.0.2` at 09:45:00Z; the gateway restarted at 09:50:12Z and `hermes serve` at
09:51:42Z, and both reads now name `e55807b4892a`, the same commit as `git rev-parse
HEAD`. The operator page is `docs/ops/OPERATING.md` § "Hermes upgrades — forward only" (git-excluded
on this host); the runtime gate that fails a detached older HEAD and a process/tree split
is ODL-1043, and the single command is ODL-1044. This ADR states the rule those cards
enforce; it does not replace them.

**This is not the tenant pin.** §3.2 pins the commit a tenant installs (`HERMES_COMMIT`)
and the image pin moved with `t_6e5d4367` on 11 December 2026; HQ follows the branch head
and is never pinned. I7 ties the two, and it is a containment rule, not an equality: the
tenant's commit is an ancestor of HQ's head, and HQ's head never moves behind it. HQ
upgrading ahead of a shipped image is the product working; a tenant pin ahead of HQ, or HQ
checked out behind either, is the drift two pins produce (§1 I7).

**The interim pin shape is history — 09:29:13Z to 20:24:47Z on 10 December 2026.**
Before the replay branch existed, HQ could not carry Odile's behaviours on v1.0.0:
vanilla v1.0.0 failed all three patch artifacts, and the clean fork-branch checkout
reddened the two `PatchArtifactTests`. The one deployed shape that satisfied both the
working tree and `HEAD` was the commit `7deab5b227` plus the three artifacts, so HQ ran
that shape while the replay was prepared. It was an interim decision, never standing
policy, and the branch is the shape now.

The table below is the interim's measurement and survives this re-cut because it is the
argument for the replay branch, not because it is a gate. Measured on 10 December, while
the replay was being prepared:

| HQ checkout | HEAD | working tree | `apply --reverse --check` | patch applies at `HEAD` | `check-takeover.py` | the two modules |
|---|---|---|---|---|---|---|
| vanilla v1.0.0 (05:49Z–09:29Z) | `2e0157dd93` | clean | no (3/3 conflict) | no | red | 10 red (5F+5E) |
| `odile/pre-v1.0.0-hq`, clean | `84548ee6ff` | clean | yes | no (3/3 conflict) | red | 2 red, both `PatchArtifactTests` |
| published pin + patches | `e89b13c77b` | the three patches | yes | yes | green | green |
| the pin shape (interim, 09:29:13Z–20:24:47Z) | `7deab5b227` | the three patches | yes | yes | green | green |

Row 2 is the trap, and it is why the interim had to be a working tree rather than a
commit. `checkout_carries_patch()` (`tests/test_gateway_drain_reclaim.py:67-77`) read the
**working tree** (`git apply --reverse --check`);
`PatchArtifactTests.test_the_patch_applies_to_the_measured_checkout` read **`HEAD`**
(`git show HEAD:<path>` into a temp tree, then `git apply --check`). Only a checkout whose
HEAD was pre-patch and whose working tree carried the patches satisfied both — and that was
not a trick: it was the deployed shape `apply-patches.sh` produced. Applying the three
artifacts to the commit `7deab5b227` reproduced `84548ee6ff`'s tree byte-for-byte on all
seven files (measured, per file: seven `same`), so the shape carried every one of the
fifteen commits' behaviours *and* satisfied the artifacts' contract.

The reflog is the record of what the shape cost. HQ moved between the two checkouts at
14:42:58Z, 15:13:24Z, 16:14:23Z and 16:35:18Z, and the 16:35:18Z move back to the pin
shape is the one this section's old present tense invited:

* **The move back to the pin shape cost a batch of worker runs.** A card read "HQ runs
  the pin shape" as standing policy and ran `git -C /root/.hermes/hermes-agent checkout
  --detach 7deab5b227` plus `deploy/hermes-gateway/apply-patches.sh --checkout
  /root/.hermes/hermes-agent`, with no gateway restart. The gateway kept v1.0.0 in memory
  while the tree stood at v0.23.3, and the board crashed worker runs from 17:31:42Z to
  18:24:02Z — 37 rows in `task_runs`, 40 by the incident card's count — 36 of them ending
  `Kanban owner refused: Kanban execution unknown; retained by owner`. HQ was recovered at
  20:24:47Z onto `odile/v1.0.0` at the commit `3b7b27ab49e`. The checkout was moved off
  the branch four times more while this section still spoke in the present tense —
  22:57:12Z and 00:33:07Z to the pin shape, 23:47:51Z and 00:47:14Z to vanilla v1.0.0 —
  before it was returned at 00:52:45Z; the 22:57:12Z move produced the
  `invalid_managed_worker_bootstrap` deaths that followed. Each move split the tree from
  the running process. That is the failure the rule above exists to stop, and why no gate
  row below checks out an older sha.
* **The upgrade's HQ half was a rollback with a success receipt.** The 09:17:48Z update
  completed (`update_receipts/update_20261210_091748_*.json`, outcome `success`) and
  checked HQ out at `2e0157dd93`; the restore at 09:29:13Z put it back on the pin shape.
  During the interim `hermes --version` read `v0.23.3+14.g7deab5b.dirty` and `hermes
  update --plan` read `Install: git (v0.23.3 @ 7deab5b2)`, while the gateway (pid
  1148651, started 09:10:42Z) served the commit `7deab5b2`; `hermes-serve` (pid 544116,
  started 07:02:40Z) was the one service the CLI still flagged restart-pending. A card
  that trusted the receipt without the reflog believed HQ was on v1.0.0 when the tree was
  not: a *success* receipt is not a version fact. The two refs stayed intact:
  `odile/v1.0.0-hq` @ `2e0157dd93`, `odile/pre-v1.0.0-hq` @ `84548ee6ff`.
* **`make check` was green on the interim tree**, which is why the shape looked correct
  and persisted; the green measured the patch shape, not the upgrade. The board-wide
  freeze the product lead measured at 07:56Z ended there, and the red was *attributed to
  this ADR and closed by that move*, not carried forward as a standing exception.
* **The behaviours rode the artifacts, not the commits.** I1–I6 held on the interim tree
  because the three patches were the deployed form of the same code the commits carry
  (§3.4.5), and they held in the *process* only after the restart: at the time of the
  move the running gateway was still v1.0.0 in memory, and a tree alone is not a process.
  That is the second half of the rule above — a checkout makes the tree right and a
  restart makes the process right — and both are named steps rather than an assumption.
* **The red was not re-cut away.** See §4's row: re-cutting the three patches against
  `2e0157dd93` was the product lead's 07:56Z ask, and it *would* have made the same
  deployed shape green on v1.0.0 — but it was the same three hunks a third time, and
  §3.4.5 deletes it. Their **green criterion was adopted and met**: `t_62997dfb` deleted
  the three patch files and re-cut the driving tests to fail-not-skip, and on the live
  checkout `tests.test_cron_resume_after_restart` and `tests.test_gateway_drain_reclaim`
  run green (the four affected modules: 51 tests, `OK`, skipped=4 — the opt-in gateway
  unit drill; measured at this re-cut).
* **The store was read, never downgraded.** The interim checkout did not touch `state.db`:
  HQ's store stayed at 35, the fork's `_run_data_migrations` gates every step on
  `current_version < N` (false at 35) and its stamp write is gated on
  `current_version < SCHEMA_VERSION` (`_schema.py:1292`), so a 35 store was read and left
  at 35 — the tolerant-reader rule §3.5.5 records, exercised on HQ rather than assumed.
  The same rule bounds the branch: a forward-only HQ never opens a store with an older
  build.

What the rule leaves for the implementation cards:

* **`hermes update` leaves the branch — measured, and still true.** The update started
  09:04:10Z autostashed the three artifacts (the autostash
  `hermes-update-autostash-20261210-090420`: the same seven files, 681 insertions; the
  read at the time is §1–2 of
  `docs/ops/evidence/2026-12-10-hermes-v1.0.0/adr-011-round3-measurements.txt`), and
  the update that completed the interrupted one at 09:17:48Z checked out `2e0157dd93` and
  rebuilt the TUI and webapp. HQ sat on vanilla v1.0.0 with a clean `git status` from
  09:17:58Z until the shape was restored at 09:29:13Z. **An update finishes by checking
  out a release commit and autostashing the working tree**, so the branch is put back
  afterwards: `git switch` the release branch (a fast-forward; a branch behind a new
  release gets a rebase card, never a detach), the checker, and one restart. `stash@{0}` is
  positional, so later updates reuse the name: cite the autostash by its message, never by
  its index. The order lives in the operator page, not in memory.
* **The patch artifacts retired in two halves.** `t_62997dfb` deleted
  `deploy/hermes-gateway/patches/` and re-cut the three driving tests to fail-not-skip
  (§3.4.5); `t_6e5d4367` deleted `apply-patches.sh` and re-pinned the image on
  11 December 2026 (`59fdde2d`), so both halves are retired. That patch-half landing
  fixed `check-takeover.py`'s v1.0.0 constant read: v1.0.0
  moved `GATEWAY_FATAL_CONFIG_EXIT_CODE` into `hermes_constants.py`, and the checker's AST
  read of `gateway/restart.py` answered `None`; since `t_62997dfb` it falls back to the
  moved module. Measured on 11 December: `python3 deploy/hermes-gateway/check-takeover.py`
  passes all 15 rows (`ok`, exit 0) against the live checkout at `e55807b4892a`, and
  against a detached worktree at the v1.0.0 head `3b7b27ab49e`. ODL-1044's wrapper is the
  single entry point.
* **The restart is owed until the two health reads agree with the tree.** A gate that
  reads only `git rev-parse HEAD` cannot see a process/tree split: the gateway and
  `hermes serve` each publish the commit they are running at `/api/health`, and both are
  read beside the tree's `HEAD` (ODL-1043's gate; ODL-1044's command restarts both).

### 3.7 Image, bench, canary, rollback

The tenant image pin is v1.0.0 at the commit `3b7b27ab49e` — `t_6e5d4367` re-pinned it on
11 December 2026 (`59fdde2d`) on that card's bench evidence, and the installer pin (§3.2)
moved in the same commit. HQ has moved ahead to v1.0.2 (§3.6); the containment rule lets
the image lag and forbids it leading. The next image pin moves on rows 3–6's evidence.

| Step | Command / check | Pass |
|---|---|---|
| 0. HQ's tree (§3.6) | `git -C /root/.hermes/hermes-agent rev-parse HEAD`; `git -C /root/.hermes/hermes-agent rev-parse --abbrev-ref HEAD`; `git -C /root/.hermes/hermes-agent rev-parse "$(git -C /root/.hermes/hermes-agent rev-parse --abbrev-ref HEAD)"`; `git -C /root/.hermes/hermes-agent status --porcelain`; the two `/api/health` `commit` fields; then `make check` | `HEAD` equals the tip of the branch it is on, that branch is a fork release branch (`odile/v1.0.x`, never `odile/main`), the checkout is not detached; the tree is clean; both health commits equal `HEAD`; `make check` green |
| 1. Branch green | the replayed branch's own suites: the eleven conflict files' modules, the boot-sweep suites, `tests/cron/test_resume_after_restart.py`, the drain/takeover suites | all green on the branch |
| 2. Pin the installer | §3.2's table + the `--self-test` fence + `make check` in the Odile tree | `installer/odile_install.py --self-test` prints the new pin and no warning names `v0.23.3` |
| 3. Rebuild the disk image | `deploy/image/mkdisk.sh` (or `Containerfile`), then `deploy/image/smoke.sh container`, then `deploy/image/bench.py` | `EXPECTED_VERSION` matches; the smoke suite passes; the bench's `hermes --version` line starts with `Hermes Agent v1.0.0` |
| 4. Boot the bench | `odlukitest` boot of the sealed image, then the tenant checks | §3.8's list: `/` renders, `/api/sessions` → 401, unknown Host → 400, `/m/` 302→ shell, `pgrep -c -f '[g]ateway run'` = 1, one `hermes serve` leaves it 1, the existing `.env` cookie still signs in |
| 5. Migration on a copy | open the image's pre-upgrade `state.db` and `kanban.db` copies with the new build | `schema_version` reads 35, `tasks.scheduled_until` exists, row counts unchanged, one card completes end-to-end |
| 6. Canary | one tenant rebuilt from the new image, then a real card, a real cron occurrence and a `systemctl restart` | the card counts a billing wall, the cut occurrence re-fires once with the same `scheduled_instant`, `/discard` is reachable, no second `gateway run` |
| 7. Rollback | re-point the image and the installer at `odile/main` @ `e89b13c77b17e260204b900a4cbba8fd446d6565`, rebuild, restore | the old image boots; a v1.0.0-written `state.db` copy still opens (tolerant reader) |

**Reversibility: two-way until the first tenant boots from the new image** — after that
it is a rebuild per tenant, because the store has moved forward (I8). The pin constants
are one commit to revert; the branch is a ref that can be deleted; the image is a file.

### 3.8 The mobile surface — does v1.0.0 keep `/m/` necessary?

Yes, and the evidence says so twice. v1.0.0's own Webapp at 390 px is a **compressed
desktop shell**: two floating controls over an empty chat and one composer, no bottom
navigation, no drawer chrome in the capture (`webapp-390.png`); the 1440 px shot is the
new three-column shell with a left rail, a middle list and a right pane
(`webapp-1440.png`). That is a desktop layout that fits, not a phone surface. ADR-010's
`/m/` remains the tenant's phone surface, and nothing in v1.0.0 changes its route table,
its flag or the plugin contract (§3.5.3).

So the mobile re-cut's input is:
* the plugin still installs and serves on v1.0.0 (`/m/` 302 → `/m/index.html`, the
  plugin shell at `/dashboard-plugins/hermes-mini*`), proved on the bench, not assumed;
* v1.0.0 at 390 px is a desktop shell — so "upstream now has mobile" is **not** a reason
  to retire `/m/` on this evidence;
* the current 390 evidence has a gap the re-cut must close: `webapp-390-nav.png` is not
  a drawer-open shot, so "navigation works at 390" is unproven. The re-cut card captures
  the drawer open, and compares it against `/m/`'s inbox before deciding;
* the v1.0.0 desktop reveals a vocabulary change the tenant's Webapp now shows
  (`Chats · Agents · Connections · Hermes Market · Library · Routines`, and a "What moved"
  card that names `Sessions→Chats`, `Profiles→Agents`, `Cron jobs→Routines`,
  `Gateways→Machines`). That is a design/copy question for the re-cut, not a migration
  question: no claim and no route moves.

### 3.9 How hard each decision is to reverse

| Decision | Door | Stops being cheap after |
|---|---|---|
| The pin (§3.2) | **two-way** until a tenant boots from the new image; then one rebuild per tenant | the first tenant booted from the rebuilt image (the stores have moved forward, I8) |
| The replay branch (§3.1) | **two-way** — a ref can be deleted and the merge redone; the three-way wip split is a squash away from being one commit | the first reviewer's round on a tree that cites the split |
| `dashboard.sessions: gateway` (§3.5.1) | **two-way** — one managed config key | never; it is a config line |
| The forward-only HQ rule (§3.6) | **two-way** on paper — a policy sentence and one `git checkout`; **one-way** in practice, because every revert it forbids has already cost a 40-run outage (§3.6) | the first upgrade that lands after HQ has moved ahead of a shipped image; pulling HQ back to the image's commit there is the drift I7 forbids |
| Retiring the patch files (§3.4.5) | **two-way** — git history keeps them; the two driving tests can be re-cut back | the first fleet update that relies on `check-takeover.py`'s new assertions |
| The ADR number (§ header) | **two-way** — a rename | the first citation of ADR-011 in another doc |

Nothing here is a one-way door in bookkeeping. The one-way door is the *shape*, not the
commit: every day the replay was not landed was a day HQ ran a pinned fork plus three
patch artifacts, every day it ran vanilla v1.0.0 (05:49Z–09:29:13Z) was a day the board
booked a billing wall as a throttle and lost a cut occurrence, and every move back to the
pin shape split the tree from the running process and cost a batch of worker runs (§3.6).
The forward-only rule is the cheapest door in the document — one sentence and one checkout
to enforce — and the alternative is measured.

---

## 4. Alternatives rejected

| Alternative | Why it loses |
|---|---|
| Rebase the 15 commits onto v1.0.0 | the same 11 conflicts, fifteen times, with an interdependent series (sweep → tests → copy) re-resolved in a different order each round; a merge is one pass and keeps the commits |
| Keep HQ on upstream v1.0.0 and re-cut the three patch files | rejected as the *shape*, and it is the product lead's 07:56Z ask. It would work mechanically — patches re-cut against `2e0157dd93`, applied to HQ's working tree, HEAD unpatched, is the same deployed shape row 4 of §3.6 measured green — but it is the same hunks a third time (the branch's commits, the v0.23.3 artifacts, and now a v1.0.0 copy) and §3.4.5 retired the artifacts within days, which is the drift that produced the incident. The ask's *criterion* is adopted instead: the replay card closes only on those two modules being green (§3.6) |
| Pin upstream v1.0.0 and apply a patch series at install | the installer would run `git apply` on a tenant, adding a failure mode inside the one path that must be boring; and `install.sh`'s own ancestry check already makes branch+commit the natural pin |
| Ship vanilla v1.0.0 and drop Odile's behaviours | drops D-944 (a 402 parks nothing and retries forever), ADR-008 I2/I6 (a supervised start attaches; a cut occurrence is lost) and the boot sweep (every hard cut strands a chat behind `/discard`). That is a product regression, not an upgrade |
| Do not split the wip commit | one 700-line commit with three unrelated behaviours; reverting the checkpoint reverts the takeover |
| `dashboard.sessions: legacy` on the tenant | a `hermes serve` would run turns in its own process beside the gateway — a second session authority on one `state.db`, the exact thing I5 forbids |
| Leave `dashboard.sessions` unset | the tenant inherits an upstream default that already changed once; the config is the only place that makes the answer ours |
| Write `sessions: gateway` and also keep `desktop="terminal"` on `/discard` | `/discard` needs a live owner; the desktop terminal is a CLI surface, and v1.0.0 documents the CLI form separately |
| Bump `hermes-mini`'s `requires_hermes` to `>=1.0.0` | the constraint already admits 1.0.0; the bump would be a version string that carries no evidence and would need a plugin re-cut |
| Retire `/m/` because v1.0.0 "has mobile" | the 390 evidence shows a squeezed desktop shell; retiring the only phone surface on that evidence is a claim without a measurement |
| Keep `odile/main` as the new pin and merely add commits | `odile/main` is the published rollback ref for every image already built; moving it makes a rollback ambiguous |
| Number this ADR-009 to match the card | two live ADR-009s; the number stops naming one decision |

---

## 5. Failure modes the replay must survive

* **A resolution that changes a default silently.** Row 6 (the Slack set) and row 5 (the
  command flags) have upstream parity tests that read the registry; taking a merge instead
  of "ours plus one line" leaves them green on a broken set. Both are named in §3.3.
* **A silent run stops being silent.** The `cron/jobs.py` merge must pass `silent=silent`;
  without it a `[SILENT]` monitor starts delivering its output after the replay.
* **A stop path reads a newer file than the process.** Dropping `STOP_PATH_MODULES` in
  row 3 would make a drain after an in-place upgrade import a module the running process
  cannot satisfy — the failure that preload exists to prevent, and a takeover makes it
  more likely because the drain now runs against a target that is serving.
* **The hand-out window outliving its leash.** The pre-hard-drain window is clamped under
  the shutdown watchdog (`HARD_STOP_RESERVE_S`), and v1.0.0's `disarm_after_teardown` must
  wrap it; a window that outlives the leash is a SIGKILL mid-write.
* **A sweep that replays.** The whole point is `interrupted`, never a re-run: the tail
  tool call can re-execute, and `resolve_unknown` is terminal in one transaction.
* **A doc that lands before its code.** Rows 5, 8–11 are false until the sweep and the
  hand-off are in the same commit.
* **A documented interim read as standing policy.** §3.6's interim shape was written in
  the present tense with a gate row, so the next card followed it literally:
  `git checkout --detach 7deab5b227` on the live checkout at 16:35:18Z, no restart, and
  worker runs crashed from 17:31:42Z to 18:24:02Z — 37 board rows, 40 by the incident
  card's count. A shape that is not policy is
  written in the past tense, dated with the window it was true (§3.6), and retired by a
  named card — otherwise the ADR is an executable instruction with no owner.
* **A checker that skips instead of failing.** Measured on vanilla v1.0.0:
  `tests/test_gateway_drain_reclaim.py` skips 10 `DrainHandoffTests` and reddens one
  patch-application test, so the hand-off is neutral while it is gone. §3.4.5 turns the
  three classes into failures, because after this ADR the checkout is the pin.
* **A canary that hides a second gateway.** The one-process check must be invoked from a
  script file, not `bash -c "pgrep -af 'gateway run'"`, or the checking shell matches
  itself and "exactly one" reads as two.
* **A rollback that assumes a downgrade.** The stores move forward; the rollback is a
  rebuild with the old pin, and the tolerant-reader check in §3.7 row 7 is the proof.
* **A v1.0.0 worker cannot save a conversation on the 35 store — the re-cut's first
  test.** Measured 09:26–09:30Z on the 09:17:48Z v1.0.0 checkout: two managed workers
  died mid-turn with "No reply: Hermes couldn't save this conversation", the update's
  drain then recorded `Gateway draining: update_paused`, and the dispatcher gave up at two
  attempts. The replay's **first** test is therefore a worker turn on the migrated store:
  the turn saves, is re-read, and `hermes sessions list` shows it — before any drain or
  cron test, because a build that cannot persist a turn makes every other replay test
  meaningless. Until that is green, the `state.db` write path under v1.0.0's schema is
  the suspect, not the drain hand-off.

---

## 6. DoD mapped to runnable checks

| DoD bullet | Check | Pass |
|---|---|---|
| The ADR names what survives and what is obsolete | `for sha in $(git -C /root/.hermes/hermes-agent log --format=%h caafe5389a..84548ee6ff); do grep -q "$sha" docs/architecture/ADR-011-hermes-v1.0.0.md \|\| echo "missing $sha"; done` | prints nothing — 15 shas, 14 keep, 1 hunk obsolete |
| Every conflict has a resolution and a test | `rg -c '^\| [0-9]+ \|' docs/architecture/ADR-011-hermes-v1.0.0.md` | 11 |
| The pin is exact | `rg -n "odile/v1\.0\.0\|Hermes Agent v1\.0\.0" installer/odile_install.py deploy/image/install-stack.sh deploy/image/bench.py deploy/image/firstboot-fixture.py` at the pin commit `59fdde2d`, where `t_6e5d4367` landed | every row of §3.2 present, no `v0.23.3` |
| HQ runs the newest v1.0.0+ head, never a pinned older checkout | `git -C /root/.hermes/hermes-agent rev-parse HEAD`; `git -C /root/.hermes/hermes-agent rev-parse --abbrev-ref HEAD`; `git -C /root/.hermes/hermes-agent rev-parse "$(git -C /root/.hermes/hermes-agent rev-parse --abbrev-ref HEAD)"`; `git status --porcelain`; `python3 -c 'import json;print(json.load(open("/root/.hermes/gateway_state.json"))["code_sha"])'` and `curl -s 127.0.0.1:9119/api/health` | `HEAD` equals the tip of the branch it is on, the branch is a fork release branch (`odile/v1.0.x`), the tree is clean, the gateway's `gateway_state.json` `code_sha` and serve's `/api/health` `commit` both equal `HEAD` (live `pid`, fresh `updated_at`); a detached older sha or a split is a fail |
| The tenant gate is unchanged | `curl -s -o /dev/null -w '%{http_code}' https://<slug>.odile.fyi/api/sessions` → 401; a foreign Host → 400; `/` → 200 | as stated |
| `/m/` survives | `curl -s -o /dev/null -w '%{http_code} %{redirect_url}' https://<slug>.odile.fyi/m` → 302; `/m/` → 302 to the shell; `/m/index.html` → 200 | as stated |
| No second gateway | `pgrep -c -f '[g]ateway run'` before and after one `hermes serve` | 1, then 1 |
| The canary's occurrence re-fires once | `hermes -p <profile> cron history <job>`: the cut row `failed`/`interrupted` plus a `completed` row with the same `scheduled_instant` | one pair |
| Rollback is measured, not assumed | open a v1.0.0-migrated `state.db` copy with the v0.23.3 build; `hermes sessions list` | exit 0, row count unchanged |

---

## 7. What the implementation cards may not re-decide

* **Branch, merge, one pass.** The branch was cut from `2e0157dd93` and merged once. No
  rebase, no history rewrite, no force-push, and `odile/main` does not move.
* **The obsolete hunk stays deleted.** The `check_respawn_guard` tuple does not come
  back; `kanban_db_respawn_guard.py` is not edited.
* **The patch files are retired; `apply-patches.sh` follows.** `t_62997dfb` deleted
  `deploy/hermes-gateway/patches/`, `check-takeover.py` now checks symbols, and the three
  driving tests fail rather than skip (§3.4.5); `t_6e5d4367` deleted the now-no-op
  `apply-patches.sh` on 11 December 2026. Re-cutting a patch file is the rejected
  alternative, not a fallback.
* **The pin is one commit.** Branch, commit, prefix, the bench fixture and the self-test
  fence move together; a partial move is refused by the fence.
* **`HERMES_INSTALL_SHA256` is its own step.** Fetch, hash, diff, then write.
* **Copy lands with its code.** No doc and no locale row describes the boot sweep before
  the sweep is in the same commit.
* **No new provider, path or credential.** The only env addition is
  `dashboard.sessions: gateway` in the tenant config; `HERMES_DASHBOARD_SESSION_TOKEN`
  stays unset.
* **HQ runs the newest head of the fork's release branch and is never pinned or
  reverted.** No card detaches HQ to an older sha, checks it out on `odile/main` or
  `odile/v1.0.0-hq`, or runs
  `apply-patches.sh` against the live tree (§3.6). The interim pin shape's `7deab5b227` is
  history; a card that reproduces it on the live checkout is the 10 December incident, and
  a measurement of an old shape belongs in a scratch clone.
* **HQ moves forward on every upgrade and never back.** The replay landing was the first
  move (20:24:47Z, §3.6); each later upgrade is `update → branch → checker → restart`, and
  its evidence is the two health `commit` fields beside `rev-parse HEAD`. The artifacts
  are retired (`t_62997dfb` deleted the patches; `t_6e5d4367` deleted the script), so the
  tree is never committed behaviour plus a patch that still applies (§3.4.5).
* **The image moved to v1.0.0 on the pin card's evidence.** `t_6e5d4367` (`59fdde2d`,
  11 December 2026) re-pinned the installer and the image at `3b7b27ab49e` after its bench
  boot; the rule stands: the pin moves on evidence, not on the branch being green.

---

## 8. Consequences and risks

* HQ ran without Odile's behaviours from 05:49Z to 09:29:13Z on vanilla v1.0.0 —
  measured, not suspected — and that is why every card's gate was red (§3.6). The interim
  pin shape closed it until HQ moved onto the replay branch at 20:24:47Z; the replay is
  the repair that made the artifacts unnecessary, and the forward-only rule (§3.6) is what
  keeps HQ from being returned to either shape.
* An interim written in the present tense is an instruction. §3.6's "HQ runs the pin
  shape" sentence was read as standing policy at 16:35:18Z, and the checkout was moved
  off the branch four times more — 22:57:12Z and 23:47:51Z on 10 December, 00:33:07Z and
  00:47:14Z on 11 December, returned at 00:52:45Z. Each move split the tree from the
  running gateway, and the 16:35 one cost a batch of worker runs — 37 board rows in 53
  minutes, 40 by the incident card's count. The re-cut writes the shape in the past tense,
  dates its window, and names the two cards that retire the artifacts (§3.6, §3.4.5).
* The fork is now a maintained downstream of every upstream release, not a one-off. The
  next bump will conflict again; the seam this ADR creates (`session_stranded_unknown.py`,
  the `resume_after_restart` block, the takeover helpers) is what a future bump has to
  re-cut, and §3.3's table is the template.
* `check-takeover.py`'s contract changed from "the patch applies" to "the commits carry
  it" in `t_62997dfb`. A card that forgets this leaves a checker that fails on a correct
  tree — the runbook-check-outlives-its-surface anti-pattern; `main`'s copy passes all 15
  rows at `e55807b4892a` and at the v1.0.0 head, because `t_62997dfb` taught the
  exit-contract row to read the module v1.0.0 moved the constant to (§3.6).
* A tenant that runs `hermes serve` can still spawn an unmanaged gateway when its unit is
  down (§3.5.1). Named, bounded (the unit restarts and the sessions-only gateway is
  replaced), and not made worse by this ADR beyond one more trigger.
* The claim surface does not move: the manifest's Hermes commit changes value, gap 1
  scopes it as an app-layer pin, and no `docs/CLAIMS.md` row names a version.
