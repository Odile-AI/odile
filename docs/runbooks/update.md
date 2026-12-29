# The pull-based app-layer update

ODL-219. `update/odile_update.py` is `odile-update`: the guest's update command.
It fetches a signed release document from HQ, verifies its Ed25519 signature and
the app-layer manifest the release names, and applies **only** the app layer —
the installer, the skills, the Webapp bundle and, when a release
moves it, the Hermes commit. The guest initiates; nothing on HQ connects to the
machine.

The boot chain is pinned. Firmware, kernel, initramfs and the command line are
not app layer: a release built for another kernel release is refused, because
those change by rebuild-and-restore. The OS packages and the Python/npm
environment are pinned the same way: a release that needs different pins is a
reinstall, not an in-place update.

This card proves the machine-free half on HQ: a release is cut and signed, it
applies to a scratch root, a tampered release or manifest is refused, the
applied tree rebuilds the release's manifest byte for byte, and rollback
restores the previous version byte for byte. Installing the command, the key and
the HTTPS route on a real tenant, and the live update there, are ODL-332.

## 0. HQ: upgrading Hermes on the box itself — one command (ODL-1044)

**Savio's answer, and the only one:** say *"upgrade HQ to vX"* in the Odile
room. From the Odile checkout on HQ, the command is

```sh
tools/hq_upgrade.sh --release vX
```

and the dry run that starts nothing is

```sh
tools/hq_upgrade.sh --check
```

Do **not** click Upgrade in Hermes Desktop and do **not** run `hermes update` on
HQ. The stable updater checks out the release tag, autostashes local changes,
restarts services mid-update and leaves HQ on a bare upstream tree without the
Odile branch — the 2026-12-10 postmortem's four rollbacks and 40 crashed runs.
The wrapper never runs `hermes update`, never checks out a release tag, never
leaves a detached HEAD, never passes `--force`, and never calls a switch to an
older branch an upgrade. The rule it enforces is `docs/ops/OPERATING.md`
§ *Hermes upgrades — forward only* (the page is HQ-only/git-excluded, like
every `docs/ops/` file): HQ runs the newest `odile/v*` fork branch, and only a
branch that already contains the release can be landed.

### What the wrapper does

1. **Board gate.** `tools/restart_window.py --for update` must prove zero live
   runs. A live board refuses an upgrade; a dry run only reports it.
2. **Update gate.** A live `hermes update` marker, checkout lock or pull claim
   refuses. A stale one is cleared only when `ps -p <pid>` proves its pid dead (or
   the checkout flock is free), and the log keeps its bytes before and its
   absence after. An owed `source-completion-pending` tail is reported by
   `--check` and finished/cleared by `--release` before any restart.
3. **Checkout gate.** Clean tree, on the newest `odile/v*` branch. A dirty tree or
   an older fork branch refuses. A detached HEAD refuses too, with one recovery:
   when `--release` names a tag HQ is detached at and a local `odile/v*` branch
   already contains that tag — the state `hermes update` leaves, a release tag
   checked out detached — the wrapper switches back onto the newest branch
   before the landing (`--check` reports the recovery and switches nothing). A
   release no local branch contains is still `staged, rebase needed`: a rebase
   card's job.
4. **Containment.** `git merge-base --is-ancestor <release> <branch>`. If false,
   the wrapper clones the checkout into `/var/tmp/odile-hq-<tag>`, attempts the
   merge there, records `STAGE-REPORT.txt` (merge rc and the conflict list) and
   exits 3; the merge is left in progress for the rebase card. HQ stays where it
   was, on the branch.
5. **The rerun lands.** The rebase card resolves the conflict *in the stage*,
   commits the merge, runs `make check` and the image bench, and pushes the
   branch. The rerun is the same one line. When the running branch does not
   contain the release but a tree that holds it exists, the wrapper moves HQ onto
   it — the completed stage first, then an existing local `odile/v*` branch, then
   a branch on the fork remote (every remote is fetched once; nothing is pushed).
   It fetches that tree into a local `odile/<tag>` branch and switches to it (or
   `git merge --ff-only` when HQ's branch is already named for the release),
   then runs the landing below. It never checks the release tag out, so HQ is
   never detached and never on a bare upstream tree; and it never moves
   backwards: a landing whose tree sits below a newer local fork branch is
   refused. A stage that is complete but has uncommitted work is not landed —
   the rebase card must commit it — and `--check` calls a completed stage
   `ready to land`, still switching nothing.
6. **Landing**, only when the branch contains the release: `hermes pm install`
   and `hermes webapp --build-only` (a release can move `uv.lock` and the
   bundle), the `deploy/hermes-gateway/check-takeover.py` checker on the tree
   *before* the restart, then the gateway restarted from a transient unit outside
   the gateway cgroup, `$HERMES_HOME/gateway_state.json` polling until its
   `code_sha` (a live `pid`, `gateway_state` running/degraded, fresh
   `updated_at`) reports `git rev-parse HEAD`, then **serve last** and
   `9119/api/health` the same way, then `hermes resume`, and finally the canary
   `hermes -z "Reply with exactly: OK"`.
7. **Proof.** Exit 0 means the gateway's `gateway_state.json` `code_sha` and
   serve's `9119/api/health` both report the branch HEAD, and the worker
   answered `OK`. Every run writes `/var/log/odile/hq-upgrade-<UTC>.log`, and
   the CoS room gets one Matrix line: `HQ upgrade landed: …` or
   `HQ upgrade FAILED: …`.

### From an agent or cron session (ODL-1091)

`tools/hq_upgrade.sh --release vX` is safe to invoke unchanged from any seat or
cron session, including one running inside `hermes-gateway.service`'s cgroup.
When the caller is inside that cgroup the wrapper does not land in the caller:
before it pauses dispatch it re-execs the whole landing in a transient user unit
(`odile-hq-upgrade-<stamp>-land`) outside the cgroup with `systemd-run --user`,
passing the caller's environment (`--setenv`), working directory and the same
`/var/log/odile/hq-upgrade-<stamp>.log`, and waits for the unit's exit code. If
the caller is killed (the gateway restart, a SIGTERM, a cron session torn down)
the landing keeps running to `resume dispatch` and its health check; the log is
written by the unit itself, not through the caller's pipe. If the transient unit
cannot be started the wrapper refuses with exit 2 before it writes
`/root/.hermes/ESTOP` — the board is never paused by a landing that cannot
outlive its caller. `--check` never detaches (it restarts nothing and writes no
sentinel). Outside the gateway cgroup the wrapper runs in place, as before.

The ODL-1090 landing used a hand-written driver in a transient unit
(`/var/tmp/odile-1090-land/driver.sh`, log
`/var/log/odile/odile-1090-land-driver.log`) to get the wrapper outside the
gateway cgroup; that driver is retired. The wrapper now does that itself, and
nothing in the procedure changes: the invocation is still
`tools/hq_upgrade.sh --release vX` from the checkout (or `--check` first).

### No exit path leaves dispatch paused

Every landing arms an outside watchdog before `pause_board`
(`odile-hq-upgrade-<stamp>-estop-watch`, a transient user unit of its own,
`--estop-watch`). The landing's exit/signal trap resumes dispatch on any exit
after the pause that did not reach `resume_board` (normal return, a failure,
SIGTERM/SIGINT/SIGHUP) and sends the `INTERRUPTED` Matrix line. If the landing
process disappears without reaching that trap (SIGKILL, a killed unit), the
watchdog notices the landing's pid is gone, runs `hermes -p default resume`,
and names the stale `/root/.hermes/ESTOP` in the CoS room (and in
`/var/log/odile/.hq-upgrade-estop-watch.log`); while a landing is still alive
with the sentinel set, the watchdog names the hold at 15 minutes. The watchdog
is armed before the sentinel is written; if it cannot be started the landing
refuses with exit 2 and dispatch is not paused.

### The CoS runbook

1. `tools/hq_upgrade.sh --check` (add `--release vX` if the release is known).
   Read the exit code before doing anything else.
2. **Exit 0** — nothing to do: the box is healthy and on its HEAD, and either
   no newer release exists or the branch already contains the one named. Land it
   only when Savio asked for it.
3. **Exit 3** — `staged, rebase needed`. The stage path is printed. File (or
   reuse) the rebase card it names: the card resolves the conflicts in the stage,
   commits the merge, runs `make check` and the image bench, and pushes the
   branch. HQ has not moved. Rerun the *same* command — `tools/hq_upgrade.sh
   --release vX` — once the stage holds the merge (or the branch is on the fork):
   that rerun fetches the tree onto a local `odile/vX` branch, switches HQ to it
   and runs the landing. No `git fetch`/`git checkout` by hand.
4. **Exit 2** — refused by a gate; the line above it names which (live board,
   live lock, `--force`, detached HEAD, dirty tree, older branch). Fix the cause;
   do not force.
5. **Exit 4** — the proof failed. The log and the Matrix `FAILED` line say
   whether it was a listener, the canary or the environment. The box is left on
   the branch (never on the release tag); quote the log and the one line, and do
   not re-drive it by hand.

Never run `hermes update` to "finish" a wrapper run, never `--force`, and never
a second upgrade in the same window. `--check` is safe at any hour; a landing
needs the zero-live-run gate, so it belongs in the quiet window.

## 1. Committed files

| File | Role |
|---|---|
| `update/odile_update.py` | fetch, verify, plan, snapshot, apply, rollback; cut a release on HQ; `self-test` |
| `docs/runbooks/update.md` | this page |
| `release/` | the signed release served from HQ: the document, its signatures, the manifest and the artifacts (not secret; replaced per release) |
| `/root/.odile/installer-signing.pem` | the HQ private key, mode 0600, never in git |
| `installer/odile-signing-key.pub` | the published public key; the recovery kit carries the same bytes |

The trust anchor is the public key the recovery kit carries, installed at
`/etc/odile/odile-signing-key.pub`. One key for one operator identity: the same
key signs the installer, the seed responses and, through `scripts/manifest.py`,
the manifest inside every release.

## 2. What an update is, and what it is not

| Layer | Changed in place? | How |
|---|---|---|
| installer, skills, Webapp bundle | yes | signed artifacts, hashed against the signed manifest |
| Hermes commit | yes, when the checkout already carries the commit and the environment does not move | `git checkout --detach`; lockfiles and the installed Python pins must equal the release's |
| firmware, kernel, initramfs, command line | no | rebuild-and-restore; a release for another kernel is refused |
| OS packages, Python venv, npm tree | no | recorded by the manifest but never written; a Hermes-commit change whose lockfiles or Python pins move is refused as a reinstall |

The chain is: one Ed25519 signature over the exact bytes of `release.json`;
`release.json` names the sha256 and URLs of `manifest.json`; the manifest has
its own signature with the same key; every artifact is hashed against the
release document, and the installer hash must also equal the manifest's
`installer_sha256`. Skill hashes are compared per skill after rendering, in the
canonical form `scripts/manifest.py` defines, so the same release verifies on
machines with different users and homes.

Nothing in the release is a secret. The seed's model name is recorded; its
NEAR key is not.

## 3. The release document

`release.json` is JSON, sorted keys, one signature beside it as
`release.json.sig`:

```json
{
  "schema": 1,
  "product": "odile",
  "release": "2026.11.08-2",
  "generated_at": "2026-11-08T15:10:00Z",
  "boot": {"kernel": "6.12.115+deb13.1-amd64"},
  "manifest": {
    "url": "manifest.json",
    "sha256": "44f3a943…",
    "signature_url": "manifest.json.sig"
  },
  "artifacts": {
    "installer": {"url": "odile_install.py", "sha256": "a666f7c8…", "size": 153069},
    "skills":    {"url": "skills.tar.gz",    "sha256": "193cc19d…", "size": 839373}
  },
  "notes": "one line of human text, optional"
}
```

| Field | Meaning |
|---|---|
| `release` | an id the operator chooses; **it orders releases** — a later id applies over an earlier one, whatever the stamps say (§ *The order a release moves in*) |
| `generated_at` | the cut's ISO-8601 UTC stamp; it orders two cuts of the same id, and a stamp that contradicts the id is a re-cut of a tree branched from an older base |
| `boot.kernel` | the kernel release the release was built for; `uname -r` on the image |
| `manifest` | URL, sha256 and signature URL of the app-layer manifest |
| `artifacts` | one URL and sha256 per artifact; relative URLs resolve against the release URL |
| `notes` | one line a user can read before applying |

Artifact names are fixed and map to fixed destinations; a release cannot name
an arbitrary path. `webapp` is an optional third artifact (needed when the
Hermes commit or the bundle moves). Unknown artifact names are refused.

### The order a release moves in

**A release id orders releases; `generated_at` orders cuts of one id.** The id
is the name the signed notes and the fleet quote ("supersedes `2026.12.07-2`"),
and a re-cut keeps it: `2026.12.07-2` was cut three times on 7–9 December with
different installer and manifest bytes. So the updater compares the two ids —
as `(year, month, day, series)` numbers, never as text, because
`2026.12.10-1` is later than `2026.12.9-1` and `…-10` later than `…-2`. A
**later id applies over an earlier one even when the later document carries the
earlier stamp**, which happens whenever a tree that branched before another cut
is merged after it; the stamp then orders nothing. The comparison against the
**recorded** document, never the guest's clock, is what makes a wrong clock
harmless.

Refused with `exit 5` unless `apply --allow-downgrade` is passed:

- an **earlier id** than the recorded one, whatever its stamp — `2026.12.07-2`
  over an installed `2026.12.09-1`, even though `2026.12.07-2`'s stamp is two
  days later;
- an **earlier cut of the same id** — same name, older stamp;
- a record whose `release` does not parse as a release id: the machine was
  installed before the grammar existed, so only the stamp can order it, and an
  older stamp is still refused.

`--allow-downgrade` is the operator's exception, and it is the only way to move
a machine backwards: `apply` takes it (`apply --dry-run` honours it, so the plan
a dry run prints is the plan the apply would carry out), `check` has no such
flag and always refuses an older release, and the timer's `apply --yes` passes
none. Use it for a document that is worse than the one installed and cannot be
replaced yet; a fleet-wide move backwards is a new cut with the authoring fixed,
not a flag on every machine.

The rule exists because the stamp alone moved backwards on 13 December 2026: the
release the demo tenant had installed, `2026.12.07-2` at `2026-12-11T03:00:00Z`,
carried a *later* stamp than the v3.13 release `2026.12.09-1` at
`2026-12-09T03:07:00Z` whose own signed notes say it supersedes it, so every
tenant at `2026.12.07-2` was refused the v3.13 release as a downgrade
(t_5e28a4a5; the measured pair is pinned in
`tests/test_update_release.py` and in `odile_update.py self-test`). A cut that
has to move the document's stamp or notes does it through
`tools/recut_release.py --generated-at … --notes-file …`, never by editing a
signed byte (§5).

**The bundle beside the document.** The release directory is what a stranger
downloads, and it is self-contained: the installer, its detached signature and
the published key travel with the release document, so `--verify-signature`
passes from the bundle alone (ODL-332 follow-up, 2026-11-09):

| File | Role |
|---|---|
| `release.json`, `release.json.sig` | the release document and its Ed25519 signature |
| `manifest.json`, `manifest.json.sig` | the app-layer manifest and its signature |
| `odile_install.py` | the exact installer this release names (`artifacts.installer.sha256`) |
| `odile_install.py.sig` | that installer's detached signature, byte-identical to `installer/odile_install.py.sig` |
| `odile-signing-key.pub` | the published key, byte-identical to `installer/odile-signing-key.pub`; the same bytes the `/odile-signing-key.pub` route serves |
| `skills.tar.gz` | the other artifact |
| `webapp.tar.gz` | optional; present only in a release that moves the bundle |

The first three names are the three files of the tenant ritual
(`docs/runbooks/install.md` §3). `app.py` serves the eight fixed names, so the
signature is a URL next to the installer it signs, not a repo-only file.

**A manifest built now names the tenant backup program.** `manifest.json`
carries a top-level `backup_sha256` — the sha256 of
`/usr/local/lib/odile/backup.py`, the program the nightly unit runs. It is the
value the installer's own `--manifest` prints, and the installer's `--self-test`
checks that pin against `scripts/backup.py`, so a stranger can compare the two
records and see that the installer a release ships writes the program the
release names (t_e0475dba). The cuts made before the row existed carry no such
key: the served `2026.11.19-1` and `main`'s `2026.11.19-3`/`-4` — a re-cut
of `-3`'s pair — do not. `main`'s `2026.11.19-5` and the cut this card lands on
top of it, `2026.11.20-2`, carry it (`d9c4278a…`, the same `scripts/backup.py`
the installer pins), because `tools/recut_release.py` re-derives the row from
the installer it ships. The row is optional in the
schema: a document cut before it existed still verifies,
and `check`/`apply` warn rather than refuse; a row that is present has to be a
64-hex digest.

The row is checked against the installer a bundle ships, not only against the
candidate root: `odile-update release` refuses (exit 2) a manifest whose
`backup_sha256` is not the `backup_sha256` that installer's own `--manifest`
pins, because the bundle would name one program and carry an installer that
writes another (§5, t_f6dd9b65). `apply` never writes the program, so a machine
whose file drifted from the row is reported by `check`/`apply` and not refused
(§6).

## 4. The commands

| Command | What it does | Writes? |
|---|---|---|
| `odile-update status` | the recorded release, the installed app layer, the key, the snapshot | no |
| `odile-update check` | fetch, verify, compare, print the plan; exit 10 when already current | no |
| `odile-update apply` | the plan, a snapshot, the writes, the post-check | yes; asks first |
| `odile-update apply --yes` | the same, no question (the timer's form) | yes |
| `odile-update apply --dry-run` | the plan only; refuses an older release exactly as `check` does | no |
| `odile-update rollback --yes` | restore the snapshot and verify the restore | yes |
| `odile-update release …` | cut and sign a release from a candidate root (HQ only) | yes |
| `odile-update self-test` | the pure functions and one whole release, in a temporary directory | no |

Exit codes: `0` success; `2` a bad input or prerequisite; `3` a signature does
not verify; `4` the release is internally inconsistent; `5` refused for this
machine (boot chain, downgrade, missing commit, moved environment); `6` the
post-update check failed and the snapshot was restored; `7` nothing to roll back
to. `check` exits `10` when the machine is already at the release.

`apply` without `--yes` on a terminal asks `Apply release <id>? [y/N]`; without
a terminal it refuses (`exit 2`) rather than guess. That is the manual default
for alpha.0.

## 5. Cutting a release on HQ

A release is cut from a **release-candidate root**: an installed root that
carries the app layer the release should install. `manifest.py build` records
it, then `release` verifies the manifest against that same root, exports the
skills in canonical form, hashes every artifact, writes the release document
and signs it with the HQ key. A manifest from a different tree is refused.

This is the transcript from the card's evidence run. The machine is a copy of
the scratch install ODL-214 made (root B), moved to `/var/tmp/odl219-a`; the
copy rebuilds root B's recorded manifest `de184be3…` at the same timestamp, so
its app layer is the one ODL-214 reviewed.

```sh
$ cp -a /var/tmp/odl214-b /var/tmp/odl219-a                      # 1m12s
$ sed -i 's#/var/tmp/odl214-b#/var/tmp/odl219-a#g' \
    /var/tmp/odl219-a/home/odl214b/.hermes/skills/odile-home/SKILL.md \
    /var/tmp/odl219-a/etc/systemd/system/odile-meter.service \
    /var/tmp/odl219-a/etc/systemd/system/odile-agent.service

$ ./scripts/manifest.py build --root /var/tmp/odl219-a \
    --generated-at 2026-11-08T14:00:01Z --out copy-vs-root-b.json
manifest     copy-vs-root-b.json (sha256 de184be3e0fd4e07dceaee9421a7a7583e8ad8535251d0ee626b5a9d0d543dc8, 45 skills, 9 packages, audit null)

$ ./scripts/manifest.py build --root /var/tmp/odl219-a \
    --generated-at 2026-11-08T15:00:00Z --out v1.json
manifest     v1.json (sha256 34ee40a73970ed2491da60bd43dab53d69973b7f70e511fe8bfd9c43c7ab67cf, 45 skills, 9 packages, audit null)
```

The first build is byte-identical to the manifest ODL-214 recorded for root B
(`de184be3…`), which is the point: the copy is that install's app layer, at a
new path, with the three files that named the old root naming the right one
(the `odile-home` skill and the two unit files). The second build is the same
tree at the card's timestamp; that is the version the update starts from.

The candidate gains a new meter and one changed skill, and the v2 manifest
names exactly those two app-layer rows:

```sh
$ sed -i 's#odile-meter/0\.1#odile-meter/0.1.1#g' /var/tmp/odl219-a/usr/local/lib/odile/meter.py
$ printf '\n- Updated in release 2026.11.08-2: the release document is signed and the update verifies it.\n' >> /var/tmp/odl219-a/home/odl214b/.hermes/skills/note-taking/obsidian/SKILL.md
$ ./scripts/manifest.py build --root /var/tmp/odl219-a \
    --generated-at 2026-11-08T15:10:00Z --out v2.json
manifest     v2.json (sha256 44f3a943c82c85127a29314d188684b9d613b3b557cb6188dad83948348d8109, 45 skills, 9 packages, audit null)

$ ./scripts/manifest.py diff v1.json v2.json
-  "meter_sha256": "3db4effbfe8c31b5528d5d012ac2c0186c7d8b94c58dff51e5651b2f6e2f78cb",
+  "meter_sha256": "dd3fbfdce4eb8ba517252b7d9a5dd1050162f51a3443daa6c391cfcafa32f3f2",
-    "note-taking/obsidian": "b94764d4470516f8a3a33d48485426a8866008949cf915f8198224b3885ad103",
+    "note-taking/obsidian": "efaa9e96c4b02304c7c3abebca403d9e3c47f8053909afc7aa9f81a017352f93",
```

Then one command cuts and signs the release:

```sh
$ ./update/odile_update.py release --root /var/tmp/odl219-a --user odl214b \
    --manifest v2.json --release 2026.11.08-2 --boot-kernel "$(uname -r)" \
    --generated-at 2026-11-08T15:10:00Z --out-dir serve/good \
    --key /root/.odile/installer-signing.pem \
    --notes "meter 0.1.1; the obsidian skill names the signed release"
artifact     meter     meter.py (33911 bytes, sha256 dd3fbfdce4eb…)
artifact     installer odile_install.py (153069 bytes, sha256 a666f7c85631…)
artifact     skills    skills.tar.gz (839373 bytes, sha256 193cc19dff27…)
release      serve/good/release.json (release 2026.11.08-2, manifest sha256 44f3a943c82c…)
sign         serve/good/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         serve/good/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
```

The cut is reproducible: the skills tarball is written with sorted entries,
`mtime 0`, uid/gid 0 and canonical bytes, so a second cut of the same tree is
the same bytes, and Ed25519 signatures are deterministic too:

```sh
$ cmp serve/good/skills.tar.gz serve/good2/skills.tar.gz && echo identical
identical
$ cmp serve/good/release.json serve/good2/release.json && echo identical
identical
$ ./scripts/manifest.py verify --manifest serve/good/manifest.json \
    --signature serve/good/manifest.json.sig --pubkey installer/odile-signing-key.pub
signature: OK (sha256 44f3a943c82c85127a29314d188684b9d613b3b557cb6188dad83948348d8109, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
manifest     schema 1 · 45 skills · hermes 2bd378ed1b8d · deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated
```

**The cut writes the signed pair too.** Beside the seven names the schema
defines, `release` copies the installer's detached signature and the published
key into `--out-dir` and prints one line each, so the directory the command
leaves behind is the whole bundle of §3:

```sh
$ ./update/odile_update.py release … --out-dir release --key /root/.odile/installer-signing.pem
…
copy         release/odile_install.py.sig (installer/odile_install.py.sig → 90 bytes, sha256 a4b9319b6471…)
copy         release/odile-signing-key.pub (installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
```

The signature it copies is the one beside the installer the cut exports
(`layout.installer` + `.sig` on a tenant root, `installer/odile_install.py.sig`
for a scratch root) and the key is `installer/odile-signing-key.pub`. Before
writing anything the cut verifies that signature over the exported installer
bytes: a stale pair makes it exit `3` with no bundle, rather than shipping a
download that fails at the user's first command. A rebuild from a signed
installer therefore needs no `install` and no re-sign. (The transcript above is
the ODL-219 cut, from before the pair was part of the command; its manual
`install` step is gone.)

`tests/test_update_release.py` cuts into a temp directory and asserts the nine
names — the seven `CORE_RELEASE_FILES` requires, `webapp.tar.gz` when the cut
carries it, and the key — that the two copies are byte-identical to the
committed pair, that a bad signature refuses the cut, and (since t_f6dd9b65)
that a `backup_sha256` the shipped installer contradicts refuses it while a
drifted machine is reported by `check`. `tests/test_flow.py`
still fails when a committed `release/` lacks `odile_install.py.sig`
(`CORE_RELEASE_FILES`) or when the key copy differs from
`installer/odile-signing-key.pub`, so a bundle built by hand still has to pass
the same gate.

The files are served at `https://odile.fyi/release.json` and
`https://odile.fyi/release.json.sig`, with the manifest and artifacts beside
them. The directory is `release/` in the deployed tree: `app.py` maps the eight
fixed names in §3 to files in it, reads the file on every request and sends
`Cache-Control: no-store`, so a release is published by replacing the directory
and deploying — no service restart, and no stale bytes. A file with any other
name is not a URL. The guest verifies both signatures and every hash, so a
half-copied directory is refused on the machine, not trusted. The ODL-219
evidence run served a loopback copy with `python3 -m http.server`, which
exercises the same HTTP client path; the live route is measured in §12.

**The archive beside the root — a cut is not published until both routes serve
it.** The release directory is also served from `/srv/odile-releases/release-<id>/`
(Caddy's `file_server` at `https://odile.fyi/releases/release-<id>/`), and
`deploy/caddy/deploy_releases.py` publishes it:

```sh
./deploy/caddy/deploy_releases.py --dry-run --publish-release release
./deploy/caddy/deploy_releases.py --publish-release release
```

It refuses before the first write when a name of the §3 bundle is missing, a
signature does not verify or the id does not parse; it stages a sibling
directory, `cmp`s every name, swaps it in and removes the replaced directory,
then reads `release.json`, `manifest.json` and `odile_install.py` back over
HTTPS and prints the sha256 of both routes. A second run on unchanged bytes
prints `same` and moves nothing. **The id keeps its name across re-cuts, so the
archive is replaced, never frozen**: a cut is not published until
`https://odile.fyi/<name>` (`app.py` reading `<tree>/release`) and
`https://odile.fyi/releases/release-<id>/<name>` (Caddy over
`/srv/odile-releases`) serve the same bytes. Publish the archive before
`scripts/deploy.sh` repoints the root; the deploy ends with
`deploy/caddy/deploy_releases.py --check-release`, which reds when the root's
`release.json` and the archive of the id it names do not hash the same (and
likewise the manifest and installer), so a same-id re-cut that forgets the
archive fails the deploy.

### The re-cut that carries `odile-recipes` (ODL-234's follow-up)

ODL-234 embedded `odile-recipes` in the installer; `2026.11.09-1` predates
that embed, so a tenant installing from `https://odile.fyi` got
`odile-first-run` and `odile-help` but not the recipes skill. The first cut
(`2026.11.10-1`, installer `d8535f2b…`) was overtaken while it sat in review:
`main` changed the installer twice (ODL-471's recovery-file download and
`6dfb682`'s tenant template), so the release was re-cut on 2026-11-11 from a
scratch root the merged installer made, converged on the second run, with the
manifest rebuilt from that same root:

```sh
$ ./installer/sim_tenant.py --root /var/tmp/odile-093a49b5-cand --user odiletest093c \
    --port 9290 --meter-port 9291 --seed-port 9292 --reset --apply
…
run          1: exit 0 in 3m 40s; log /var/tmp/odile-093a49b5-cand/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
…
run          2: exit 0 in 0m 1s; log /var/tmp/odile-093a49b5-cand/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)

simulation: PASS (22 passed, 0 failed)
```

This run was made in a private mount namespace with a card-private seed ledger
(`unshare -m`, then a bind mount over `/root/.odile/installer-sim`): the
ledger path is hardcoded and a concurrent card's `sim_tenant.py --reset`
deletes it, which turns a clean run into `FAIL a replayed token is
refused: 404 unknown_token`.

```sh
$ ./scripts/manifest.py build --root /var/tmp/odile-093a49b5-cand --user odiletest093c \
    --installer /var/tmp/odile-093a49b5-cand/bootstrap/odile_install.py \
    --generated-at 2026-11-11T07:05:00Z --out …/release-manifest.json
manifest     … (sha256 0b846c021874…, 48 skills, 9 packages, audit null)

$ ./update/odile_update.py release --root /var/tmp/odile-093a49b5-cand --user odiletest093c \
    --manifest …/release-manifest.json --release 2026.11.11-1 --boot-kernel "$(uname -r)" \
    --generated-at 2026-11-11T07:05:00Z --out-dir release \
    --key /root/.odile/installer-signing.pem \
    --notes "the signed installer (78fc0a31) and meter (a4aab3cf) the tenant runs; the bundle carries the installer's signature, the published key and odile-recipes"
artifact     meter     meter.py (44642 bytes, sha256 a4aab3cf198e…)
artifact     installer odile_install.py (415378 bytes, sha256 78fc0a319546…)
artifact     skills    skills.tar.gz (851822 bytes, sha256 30e7c1d315b7…)
copy         release/odile_install.py.sig (installer/odile_install.py.sig → 90 bytes, sha256 8e61f6034469…)
copy         release/odile-signing-key.pub (installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
release      release/release.json (release 2026.11.11-1, manifest sha256 0b846c021874…)
sign         release/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         release/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
```

The bundle has 48 skills and the row this cut exists for is present:

```sh
$ tar -tzf release/skills.tar.gz | grep odile-recipes
odile-recipes/SKILL.md
```

No installer was re-signed: the artifact is the committed pair, and the cut
verified `installer/odile_install.py.sig` over the exported bytes before it
wrote anything. The cut writes every name `0644`; the committed copy of the
installer is `0755` (`chmod 0755 release/odile_install.py` after a cut) so the
directory can be run directly, as §12's `release/odile_install.py
--verify-signature` does. HTTP carries no mode: the ritual runs `python3
odile_install.py …` (`install.md` §12.2) and installs the copy `0755` on the
machine. The published bytes were then installed into a **second** fresh
scratch root — `sim_tenant.py` driven with the release copies of the installer,
its signature and the key — to prove the download a tenant gets is the one that
writes `$HOME/AGENTS.md` and the tenant skills:

```sh
$ /usr/bin/python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "installer")
import sim_tenant as sim
release = Path("release").resolve()
sim.INSTALLER = release / "odile_install.py"
sim.INSTALLER_SIG = release / "odile_install.py.sig"
sim.PUBKEY = release / "odile-signing-key.pub"
raise SystemExit(sim.main([
    "--root", "/var/tmp/odile-093a49b5-rel", "--user", "odiletest093d",
    "--port", "9300", "--meter-port", "9301", "--seed-port", "9302",
    "--reset", "--apply",
]))
PY
…
run          1: exit 0 in 3m 39s; log /var/tmp/odile-093a49b5-rel/evidence/run1.log
ok   the second run prints `tenant: same`
simulation: PASS (22 passed, 0 failed)

$ R=/var/tmp/odile-093a49b5-rel
$ sha256sum $R/bootstrap/odile_install.py release/odile_install.py
78fc0a319546e83492d15d4fd3785dd9630ce43e68392958a6fcdceb418145af  $R/bootstrap/odile_install.py
78fc0a319546e83492d15d4fd3785dd9630ce43e68392958a6fcdceb418145af  release/odile_install.py
$ ls -l $R/home/odiletest093d/AGENTS.md
-rw-r--r-- 1 odiletest093d odiletest093d 1876 … $R/home/odiletest093d/AGENTS.md
$ sha256sum $R/home/odiletest093d/AGENTS.md
0df62439ec050ed39525eab345252fedb97aac5401dd14ddd4701ff484eb76ea  $R/home/odiletest093d/AGENTS.md
$ for s in odile-first-run odile-help odile-recipes; do
    sha256sum $R/home/odiletest093d/.hermes/skills/$s/SKILL.md; done
0ca5d154b315…  …/odile-first-run/SKILL.md
fd1a4910a375…  …/odile-help/SKILL.md
e7e6cf85139a…  …/odile-recipes/SKILL.md
```

The three skill hashes are the checkout's `skills/*/SKILL.md` hashes, so the
download installs the same bytes this tree signs.

### The cut that carries the self-copy installer (2026-11-11)

ODL-332's follow-up made the installer write its own bytes to
`/usr/local/bin/odile-install.sh` before the boot record, so the installer
moved after `2026.11.11-1` and that release became stale by the rule above.
The cut for the merged head (`04b3993b…`, 418,745 bytes) is **`2026.11.11-2`**,
from a fresh scratch root `sim_tenant.py --reset --apply` converged — run 1
installs, run 2 prints `same`:

That cut was itself overtaken: ODL-473 embedded the `/verify` page, the boot
report wrapper and the strict-bar reporter in the installer, moving the bytes to
`671293ed…` (550,034 bytes). **`2026.11.11-3`** is ODL-473's cut that names
that pair; it is superseded by the merged cut below.

```sh
$ unshare -m bash -c 'mount --bind /var/tmp/odile-332-seed/ledger /root/.odile/installer-sim && exec /usr/bin/python3 installer/sim_tenant.py --root /var/tmp/odile-332-cand --user odiletest332 --port 9330 --meter-port 9331 --seed-port 9332 --reset --apply'
reset        root /var/tmp/odile-332-cand and user odiletest332
…
run          1: exit 0 in 3m 17s; log /var/tmp/odile-332-cand/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
…
run          2: exit 0 in 0m 1s; log /var/tmp/odile-332-cand/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)

simulation: PASS (22 passed, 0 failed)
```

The private mount over the seed ledger is the harness note the earlier re-cut
carries: the ledger path is hardcoded and a concurrent card's `--reset` deletes
it mid-run.

```sh
$ ./scripts/manifest.py build --root /var/tmp/odile-332-cand --user odiletest332 \
    --installer /var/tmp/odile-332-cand/bootstrap/odile_install.py \
    --generated-at 2026-11-11T09:39:35Z --out /var/tmp/odile-332-publish/cand-manifest.json
manifest     /var/tmp/odile-332-publish/cand-manifest.json (sha256 b2f4fb884cc79e2391f466690f1095de5a8db9b8ce1a7ab84107cbf7a705465f, 48 skills, 9 packages, audit null)

$ ./update/odile_update.py release --root /var/tmp/odile-332-cand --user odiletest332 \
    --manifest /var/tmp/odile-332-publish/cand-manifest.json \
    --release 2026.11.11-2 --boot-kernel "$(uname -r)" \
    --generated-at 2026-11-11T09:55:00Z --out-dir /var/tmp/odile-332-publish/recut-fresh \
    --key /root/.odile/installer-signing.pem \
    --notes "the self-copy installer (04b3993b) and meter (a4aab3cf) the tenant runs; /usr/local/bin/odile-install.sh is written by the install itself, so CLAIMS 4.6 hashes a file that exists; the bundle carries the installer's signature, the published key and odile-recipes"
artifact     meter     meter.py (44642 bytes, sha256 a4aab3cf198e…)
artifact     installer odile_install.py (418745 bytes, sha256 04b3993b211d…)
artifact     skills    skills.tar.gz (851822 bytes, sha256 30e7c1d315b7…)
copy         /var/tmp/odile-332-publish/recut-fresh/odile_install.py.sig (/root/.hermes/kanban/boards/odile/workspaces/t_a6726b86/installer/odile_install.py.sig → 90 bytes, sha256 d627772a40ac…)
copy         /var/tmp/odile-332-publish/recut-fresh/odile-signing-key.pub (/root/.hermes/kanban/boards/odile/workspaces/t_a6726b86/installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
release      /var/tmp/odile-332-publish/recut-fresh/release.json (release 2026.11.11-2, manifest sha256 b2f4fb884cc7…)
sign         /var/tmp/odile-332-publish/recut-fresh/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         /var/tmp/odile-332-publish/recut-fresh/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
```

The two `--generated-at` values are the release's own (`release.json`
`2026-11-11T09:55:00Z`, `manifest.json` `2026-11-11T09:39:35Z`), so the cut
reproduces: the manifest from that root is `b2f4fb88…` and every one of the
nine names is byte-identical to the committed `release/` directory:

```sh
$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    cmp "/var/tmp/odile-332-publish/recut-fresh/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz
```

No installer was re-signed: the artifact is the committed pair, and the cut
verified `installer/odile_install.py.sig` over the exported bytes before it
wrote anything. §12 measures the published result.

### The cut that carries the manifest placement (2026-11-11)

ODL-472 added the `/manifest` and `/manifest.sig` routes to the installer's
Caddy template and made the first boot place the release installer and the
signed pair, so the installer moved again after `2026.11.11-2` — ODL-473's
`/verify` surface moved it once more and cut `2026.11.11-3`. The cut for the
merged head (`ad04d570…`, 552,849 bytes) is **`2026.11.11-4`**, from a fresh
scratch root `sim_tenant.py --reset --apply` converged — run 1 installs, run 2
prints `tenant: same` with no writes:

```sh
$ mkdir -p /root/.odile/installer-sim /var/tmp/odile-472-sim-merged-ledger
$ unshare -m bash -c 'mount --bind /var/tmp/odile-472-sim-merged-ledger /root/.odile/installer-sim && exec /usr/bin/python3 installer/sim_tenant.py --root /var/tmp/odile-472-sim-merged --user odile472m --port 9340 --meter-port 9341 --seed-port 9342 --reset --apply'
run          1: exit 0 in 3m 17s; log /var/tmp/odile-472-sim-merged/evidence/run1.log
run          2: exit 0 in 0m 1s; log /var/tmp/odile-472-sim-merged/evidence/run2.log
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)
simulation: PASS (22 passed, 0 failed)
```

The private mount over the seed ledger is the harness note the earlier re-cut
carries: the ledger path is hardcoded and a concurrent card's `--reset` deletes
it mid-run. The `--installer` below names the copy the install writes for
itself at `/usr/local/bin/odile-install.sh`; the manifest's
`installer_sha256` is that file's hash, and the copy is byte-identical to
`release/odile_install.py`:

```sh
$ ./scripts/manifest.py build --root /var/tmp/odile-472-sim-merged --user odile472m \
    --installer /var/tmp/odile-472-sim-merged/usr/local/bin/odile-install.sh \
    --generated-at 2026-11-11T16:45:00Z --out /var/tmp/odile-472-cut4b/cand-manifest.json
manifest     /var/tmp/odile-472-cut4b/cand-manifest.json (sha256 568a0a40d79350ffc2eec898509b8baafd397c41107df1b486396479e2ef63cd, 48 skills, 9 packages, audit null)

$ ./update/odile_update.py release --root /var/tmp/odile-472-sim-merged --user odile472m \
    --manifest /var/tmp/odile-472-cut4b/cand-manifest.json \
    --release 2026.11.11-4 --boot-kernel 6.12.115+deb13.1-amd64 \
    --generated-at 2026-11-11T16:45:00Z --out-dir /var/tmp/odile-472-cut4b/fresh \
    --key /root/.odile/installer-signing.pem \
    --notes "the installer names the release it runs (self-copy), the Caddy block proxies /manifest when the signed pair is present, and the image places both (ODL-472)"
artifact     meter     meter.py (44642 bytes, sha256 a4aab3cf198e…)
artifact     installer odile_install.py (552849 bytes, sha256 ad04d570217f…)
artifact     skills    skills.tar.gz (851822 bytes, sha256 30e7c1d315b7…)
release      /var/tmp/odile-472-cut4b/fresh/release.json (release 2026.11.11-4, manifest sha256 568a0a40d793…)
```

The cut reproduces: the manifest from that root is `568a0a40d793…` and every one
of the nine names is byte-identical to the committed `release/` directory:

```sh
$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    cmp "/var/tmp/odile-472-cut4b/fresh/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz
```

No installer was re-signed for the cut: the artifact is the committed pair,
and the cut verified `installer/odile_install.py.sig` over the exported bytes
before it wrote anything. §12 measures the published result.

### The cut that re-pins the vendor install script (2026-11-13)

The vendor replaced `install.sh` after the pin was taken, so the installer that
named `abf33860…` could no longer install on a fresh machine: a 2026-11-13
`sim_tenant.py --reset --apply` stopped before `bash` with

```
error: the fetched Hermes install script does not match its pinned hash
       fetched  50348fcc95e934d2f92b493b40fa2a4f22d58237184ef88ed69ad395531f1ad4 (67104 bytes)
       pinned   abf338605dae6dd28d101673ac6aed7995c955745db46d47676bc591a7957209
       refusing to execute it; nothing was installed
```

ODL-497 read the new bytes and diffed them against the 66,864-byte script the
ODL-454 bench kept (the vendor host only serves the current file). The whole
diff is one flag and its comment: the pinned uv archive is now extracted with
`tar -o -xzf` (`--no-same-owner`) instead of `tar -xzf`, so the tarball's
builder uid 1001 cannot own the `uv` the install runs. No new command, URL,
`eval` or privilege — it narrows what the extractor does as root. The installer
moved to `HERMES_INSTALL_SHA256 = 50348fcc…` and was re-signed (a pin bump
edits the signed file, §5 above). `main` moved while the first cut was in
review: ODL-462's v3.9 claims landing re-cut the embedded `/verify` page and
published `2026.11.12-5`, so this branch merged `main` and re-cut on the merged
head. The merged installer carries both changes and is `afdd50b6…` (603,253
bytes); the cut is **`2026.11.13-2`** from a fresh scratch root that installer
made, converged:

```sh
$ unshare -m bash -c 'mount --bind /var/tmp/odile-497b-seed/ledger /root/.odile/installer-sim && exec /usr/bin/python3 installer/sim_tenant.py --root /var/tmp/odile-497b-rc --user odl497b --reset --apply'
reset        root /var/tmp/odile-497b-rc and user odl497b
create       user odl497b (home /var/tmp/odile-497b-rc/home/odl497b, no sudo)
seed         /root/.odile/installer-sim/seed.db · tenant odl-sim-203 · instance srv-odl-sim-203 · token 9922f7bc…
listening    seed 127.0.0.1:8082 (pid 290969)
run          1: exit 0 in 4m 30s; log /var/tmp/odile-497b-rc/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
…
run          2: exit 0 in 0m 1s; log /var/tmp/odile-497b-rc/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)

simulation: PASS (22 passed, 0 failed)
```

The private mount over the seed ledger is the harness note the earlier re-cuts
carry: the ledger path is hardcoded and a concurrent card's `--reset` deletes
it mid-run. Run 1's log names the script it checked:
`install.sh 67104 bytes, sha256 50348fcc95e9… matches the pin`.

```sh
$ sudo -u odl497b -H env HOME=/var/tmp/odile-497b-rc/home/odl497b /usr/bin/python3 - <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("odile_install", "/var/tmp/odile-497b-rc/bootstrap/odile_install.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["odile_install"] = mod
spec.loader.exec_module(mod)
layout = mod.Layout.scratch(root=Path("/var/tmp/odile-497b-rc"), user="odl497b",
                            webapp_port=9140, meter_port=9141,
                            public_url="http://odile-sim.test:9140")
print("changed:", mod.ensure_verify_surface(layout, False))
PY
write        /var/tmp/odile-497b-rc/usr/local/lib/odile/verify.html (the /verify page) sha256 8814faead212…
write        /var/tmp/odile-497b-rc/usr/local/lib/odile/access_report.sh (the boot report wrapper) sha256 c85b4c370b4e…
write        /var/tmp/odile-497b-rc/usr/local/lib/odile/verify_and_unlock.sh (the access reporter) sha256 3a5bd57ca1fe…
write        /var/tmp/odile-497b-rc/usr/local/bin/odile-audit (the handoff audit) sha256 539e205f7d26…
changed: True

$ ./scripts/manifest.py build --root /var/tmp/odile-497b-rc --user odl497b \
    --installer /var/tmp/odile-497b-rc/usr/local/bin/odile-install.sh \
    --generated-at 2026-11-13T05:42:00Z --out /var/tmp/odile-497b-cut/cand-manifest.json
manifest     /var/tmp/odile-497b-cut/cand-manifest.json (sha256 b48549e85318ac14ed3bcde32881a7893b92f13ce47f16c055905ad24fd3cd78, 48 skills, 9 packages, audit 539e205f7d26e1c0757a4cdabbcae444c98df10f6e68eff92b4c147604cf4e4e)

$ ./update/odile_update.py release --root /var/tmp/odile-497b-rc --user odl497b \
    --manifest /var/tmp/odile-497b-cut/cand-manifest.json \
    --release 2026.11.13-2 --boot-kernel 6.12.115+deb13.1-amd64 \
    --generated-at 2026-11-13T05:42:00Z --out-dir release \
    --key /root/.odile/installer-signing.pem \
    --notes "the Hermes install-script pin moves to the 2026-11-13 vendor script (67,104 bytes, sha256 50348fcc; the only change is tar -o --no-same-owner for the pinned uv archive) on the merged head that also carries ODL-462's v3.9 claims; installer afdd50b6, manifest built from a fresh scratch root (ODL-497)"
artifact     meter     meter.py (44642 bytes, sha256 a4aab3cf198e…)
artifact     installer odile_install.py (603253 bytes, sha256 afdd50b6b49a…)
artifact     skills    skills.tar.gz (851865 bytes, sha256 3badf0370fa7…)
copy         release/odile_install.py.sig (installer/odile_install.py.sig → 90 bytes, sha256 22ff70f90a27…)
copy         release/odile-signing-key.pub (installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
release      release/release.json (release 2026.11.13-2, manifest sha256 b48549e85318…)
sign         release/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         release/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
```

The plain simulation writes no first-visit state, so it never reaches
`ensure_verify_surface`; a tenant's first boot does — it writes
`/etc/odile/first-visit.json` before the installer runs — so the audit script
and the `/verify` surface are part of the app layer the release installs.
Calling the installer's own function on the same root records them; the build
against the plain root differs by exactly that one line (`audit_sha256`: null
vs `539e205f…`), so the cut names the authority a sceptic runs.

The manifest records the pinned commit unchanged beside the new pin
(`hermes.commit 2bd378ed1b8d`, `hermes.install_script_sha256 50348fcc…`) and
the installer the root runs. The cut reproduces: a second cut into a scratch
directory is byte-identical on all nine names, and `release.json` names
installer `afdd50b6…` (603,253 bytes) and manifest `b48549e8…`:

```sh
$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    cmp "/var/tmp/odile-497b-cut/fresh/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz

$ /usr/bin/python3 -c 'import json;d=json.load(open("release/release.json"));print(d["release"],d["generated_at"],d["artifacts"]["installer"]["sha256"],d["artifacts"]["installer"]["size"],d["manifest"]["sha256"])'
2026.11.13-2 2026-11-13T05:42:00Z afdd50b6b49a1c23683dc8e7bccbf5714b0af57a959c0e1c1491b2042d45e1a5 603253 b48549e85318ac14ed3bcde32881a7893b92f13ce47f16c055905ad24fd3cd78
```

The cut is committed, not deployed. Measured 2026-11-13T05:48Z, the URL serves
`2026.11.12-4` (installer `2405fd58…`, 602,968 bytes; manifest `70887d8a…`),
the deployed pair, one cut behind `main`'s `2026.11.12-5` (installer
`42ca1846…`, 603,046 bytes; manifest `6e6a6df3…`); the next `./scripts/deploy.sh` from
a `main` that carries that merge published `2026.11.13-2`. ODL-496 took
`2026.11.13-3`; the ODL-215 follow-up cut `2026.11.13-4` at its merged head,
which `main` re-signed in place when the live addresses left the tree, and
ODL-514 took and deployed `2026.11.13-5` from its own branch. ODL-504 re-cut
`2026.11.13-6` on top of the re-signed pair, and ODL-514 merged that head and
cut and deployed `2026.11.13-7` (`install.md` §12.6). The release id must not be
reused: `-8` and `-9` were carried by open branches and `2026.11.14-2` was
taken and deployed by t_9c2d31f1, so the next cut at this head took
`2026.11.14-3` (below); the tree has since cut `-4` through `-8` and
`2026.11.15-1` (below).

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
the same harness on a second fresh root (`sim_tenant.INSTALLER/.INSTALLER_SIG/
.PUBKEY` pointed at `release/`), which is what a download a stranger gets would
install: run 1 fetched the new script and matched the pin, run 2 read `same`;
the root's `bootstrap/` copy and its `/usr/local/bin/odile-install.sh` are the
release's bytes and the Hermes stamp names the pinned commit:

```sh
$ sha256sum /var/tmp/odile-497b-rel/bootstrap/odile_install.py release/odile_install.py
afdd50b6b49a1c23683dc8e7bccbf5714b0af57a959c0e1c1491b2042d45e1a5  /var/tmp/odile-497b-rel/bootstrap/odile_install.py
afdd50b6b49a1c23683dc8e7bccbf5714b0af57a959c0e1c1491b2042d45e1a5  release/odile_install.py
$ grep -n 'install.sh 67104\|pinned 2bd378ed' /var/tmp/odile-497b-rel/evidence/run1.log
24:install      Hermes as odl497brel into /var/tmp/odile-497b-rel/home/odl497brel/.hermes (pinned 2bd378ed1b8d, browser/cua skipped)
25:             install.sh 67104 bytes, sha256 50348fcc95e9… matches the pin
$ grep -c 'does not match its pinned hash' /var/tmp/odile-497b-rel/evidence/run1.log
0
$ /usr/bin/python3 -c 'import json;print(json.load(open("/var/tmp/odile-497b-rel/home/odl497brel/.hermes/gateway_state.json"))["code_sha"])'
2bd378ed1b8d6bf2192cb26e0a55ff3091e6bd19
```

### The second re-pin of the vendor install script (2026-11-14)

The vendor moved `install.sh` again after ODL-497's pin, so a fresh install
stopped before `bash` with

```
error: the fetched Hermes install script does not match its pinned hash
       fetched  c73dad4dcf7c9ecadb98578e28cc763d23d7be3fa1b513545319038795493214 (68015 bytes)
       pinned   50348fcc95e934d2f92b493b40fa2a4f22d58237184ef88ed69ad395531f1ad4
       refusing to execute it; nothing was installed
```

Read against the 67,104-byte script ODL-497 pinned (kept at
`/var/tmp/install-now.sh`), the whole diff is three hunks of git-location
hygiene: a new `drop_git_location_env` unsets an inherited `GIT_DIR` family
before `stage_repository` and `stage_complete` touch the checkout, and the
broken-`.git` probe is fenced with `GIT_CEILING_DIRECTORIES` so a `.git` git
cannot read cannot walk up into a git-managed `$HOME` (#146032). No new
command, URL, `eval` or privilege.

The baseline moved while the card was in flight: `main` became t_e237e261's
meter-free installer (`2026.11.14-1`, `f211738c…`, 616,222 bytes), and an
earlier `2026.11.14-2` (t_9c2d31f1's HQ `/verify` cut) was cut and deployed
with the old pin still in place. This branch merged `0a4b726`, re-applied the
pin to the meter-free installer and re-signed it in the same commit: the file
moves to `HERMES_INSTALL_SHA256 = c73dad4d…`, sha256 `fd405391…` (616,445
bytes), `--self-test` PASS and `--verify-signature` `OK`.

The fresh root was made by that merged installer, with the seed ledger on a
private mount so a concurrent card's `--reset` cannot delete it mid-run:

```sh
$ unshare -m bash -c 'mount --bind /var/tmp/odile-t_19642a84-seed/ledger /root/.odile/installer-sim && exec /usr/bin/python3 installer/sim_tenant.py --root /var/tmp/odile-t_19642a84-rc2 --user odl19642b --reset --apply'
reset        root /var/tmp/odile-t_19642a84-rc2 and user odl19642b
create       user odl19642b (home /var/tmp/odile-t_19642a84-rc2/home/odl19642b, no sudo)
seed         /root/.odile/installer-sim/seed.db · tenant odl-sim-203 · instance srv-odl-sim-203 · token c74804b5…
listening    seed 127.0.0.1:8082 (pid 3987161)
run          1: exit 0 in 4m 24s; log /var/tmp/odile-t_19642a84-rc2/evidence/run1.log
ok   the first run exits 0
ok   the first run provisioned
…
run          2: exit 0 in 0m 2s; log /var/tmp/odile-t_19642a84-rc2/evidence/run2.log
ok   the second run exits 0
ok   the second run prints `tenant: same`
ok   the second run changes nothing: 0 write line(s)

simulation: PASS (24 passed, 0 failed)
```

The meter-free harness has 24 assertions: the old 22's one meter row became
three per-user-key checks (`/etc/odile/key.env` 0600, the unit's
`EnvironmentFile` in the gateway environment, no inference key in the profile
`.env`). Run 1 is the one that proves the URL — it fetched it over HTTPS and
its log names the bytes it checked before `bash`, with no pin refusal anywhere
in the log:

```sh
$ grep -n 'install.sh\|does not match' /var/tmp/odile-t_19642a84-rc2/evidence/run1.log
26:             install.sh 68015 bytes, sha256 c73dad4dcf7c… matches the pin
$ grep -c 'does not match its pinned hash' /var/tmp/odile-t_19642a84-rc2/evidence/run1.log
0
```

The tenant's first boot also writes the `/verify` surface before the release
installer runs, so the same root gained the audit script and the two reporter
programs (`ensure_verify_surface` through the root's own bootstrap copy), and
the manifest build from that root records them:

```sh
$ ./scripts/manifest.py build --root /var/tmp/odile-t_19642a84-rc2 --user odl19642b \
    --installer /var/tmp/odile-t_19642a84-rc2/usr/local/bin/odile-install.sh \
    --generated-at 2026-11-14T07:57:20Z --out /var/tmp/odile-t_19642a84-cut3/manifest.json
manifest     /var/tmp/odile-t_19642a84-cut3/manifest.json (sha256 d0f35d7bbc824b08cb885d35f39e69fb38f3634457f6617786d31a7bb7f02b3f, 48 skills, 9 packages, audit 539e205f7d26e1c0757a4cdabbcae444c98df10f6e68eff92b4c147604cf4e4e)

$ ./scripts/manifest.py diff release/manifest.json /var/tmp/odile-t_19642a84-cut3/manifest.json
--- manifest-a
+++ manifest-b
@@ -3,7 +3,7 @@
   "hermes": {
     "commit": "2bd378ed1b8d6bf2192cb26e0a55ff3091e6bd19",
     "commit_source": "git",
-    "install_script_sha256": "50348fcc95e934d2f92b493b40fa2a4f22d58237184ef88ed69ad395531f1ad4",
+    "install_script_sha256": "c73dad4dcf7c9ecadb98578e28cc763d23d7be3fa1b513545319038795493214",
     "lockfiles": {
@@ -1338,7 +1338,7 @@
-  "installer_sha256": "f211738c5012b6350f1dccde95167fde756d5c003a4816ad175dc3792b1c583a",
+  "installer_sha256": "fd40539149616676b0024bdefbc30a22add9678a616fd3743a13229e9fcedb56",
```

The cut (the meter-free release has eight names, not nine):

```sh
$ ./update/odile_update.py release --root /var/tmp/odile-t_19642a84-rc2 --user odl19642b \
    --manifest /var/tmp/odile-t_19642a84-cut3/manifest.json \
    --release 2026.11.14-3 --boot-kernel 6.12.115+deb13.1-amd64 \
    --generated-at 2026-11-14T07:57:20Z --out-dir release \
    --key /root/.odile/installer-signing.pem \
    --notes "ODL-497 follow-up on the meter-free main (0a4b726): … installer fd405391 built from the merged head, manifest from a fresh scratch root whose own run fetched the vendor URL and matched the pin (24/24, run 2 tenant: same). The live 2026.11.14-2 (t_9c2d31f1) still pins 50348fcc."
artifact     installer odile_install.py (616445 bytes, sha256 fd4053914961…)
artifact     skills    skills.tar.gz (851865 bytes, sha256 09be3cd1bd05…)
copy         release/odile_install.py.sig (installer/odile_install.py.sig → 90 bytes, sha256 67adb75dfa02…)
copy         release/odile-signing-key.pub (installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
release      release/release.json (release 2026.11.14-3, manifest sha256 d0f35d7bbc82…)
sign         release/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         release/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
```

A second cut into a scratch directory is byte-identical on all eight names,
both JSON signatures verify against `installer/odile-signing-key.pub`, and
`./update/odile_update.py self-test` printed `self-test: 37/37 passed`:

```sh
$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub skills.tar.gz; do
    cmp "release/$f" "/var/tmp/odile-t_19642a84-cut5/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical skills.tar.gz
```

`release.json` names `2026.11.14-3` at `2026-11-14T07:57:20Z`, installer
`fd405391…` (616,445 bytes) and manifest `d0f35d7b…` (49,957 bytes). It is
committed, not deployed: measured 2026-11-14T07:58Z, the URL serves
`2026.11.14-2` (installer `bac5e058…`, 616,145 bytes; manifest `0bcc735d…`),
which still pins the old script, so the next `./scripts/deploy.sh` from a `main` that
carries this merge publishes the new cut.

### The cut that moves only the installer (2026-11-15)

`tools/recut_release.py` is the cutter for a change that moves the installer and
nothing else in the app layer: it re-derives the hashes from the tree and
re-signs them with the HQ key, so the manifest keeps the document a fresh root
produced and only `installer_sha256` moves — except `backup_sha256`, which
follows the installer's own `--manifest` pin when the embedded backup program
moved (t_e0475dba), so a re-cut after a backup-program edit cannot leave the old
program named. t_ae833f3f re-embedded the two
tenant pages and the skin onto BRAND.md's type roles, which is exactly that
shape, so no scratch root was rebuilt.

The release id is not invented by the tool: it reads `release/release.json`, so
the id and `generated_at` were set there first. The next free id was read from
the tree's own release document and its open refs as well as the live document,
not from the live document alone — `main` carried the committed, not-yet-live
`-8` when this cut was made, and `2026.11.15-1` was carried only by this branch:

```sh
$ date -u +%Y-%m-%dT%H:%M:%SZ
2026-11-15T02:50:19Z
$ curl -fsSL https://odile.fyi/release.json | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["release"],d["generated_at"])'
2026.11.14-8 2026-11-14T22:50:20Z
$ python3 -c 'import json;d=json.load(open("release/release.json"));print(d["release"],d["generated_at"])'
2026.11.14-8 2026-11-14T22:50:20Z
$ /usr/bin/python3 tools/recut_release.py
signed release/odile_install.py
signed release/manifest.json
signed release/release.json
signed installer/odile_install.py
installer 13863f6c04f22a798137933a7a75904693367d9147b375ee6579231421c7521e
manifest  4d0d5a2ffb711204c26a60c451c9ac9f84960c1ee85edf23325eded696d7b960
--- verify ---
  ok    installer 13863f6c04f22a79…
  ok    installer 13863f6c04f22a79…
  ok    installer size 1356641…
  ok    manifest 4d0d5a2ffb711204…
  ok    installer copy 13863f6c04f22a79…
  ok    signature installer/odile_install.py: signature: OK (sha256 13863f6c04f22a79…
  ok    signature release/odile_install.py: signature: OK (sha256 13863f6c04f22a79…
  ok    signature release/manifest.json: signature: OK (sha256 4d0d5a2ffb711204…
  ok    signature release/release.json: signature: OK (sha256 cb90d62e6356d65a…
```

The merged installer carries `main`'s `-8` icon set and `first_visit.py`
(`16f820b4…`) plus this card's two page pins and the skin
(`templates/skin.yaml`, 4,978 bytes, sha `51c30f46…`; the self-test compares
the embedded `SKIN_YAML` byte for byte). The document that moved is one line,
and the embedded installer still runs its own pins and its own signature:

```sh
$ git diff main -- release/manifest.json
-  "installer_sha256": "0c53a722240020464f7761940ef36158d61c2deb3bb92d05bf75fb22439e1983",
+  "installer_sha256": "13863f6c04f22a798137933a7a75904693367d9147b375ee6579231421c7521e",
$ ./installer/odile_install.py --self-test | tail -1
self-test: PASS
$ ./installer/odile_install.py --verify-signature --pubkey installer/odile-signing-key.pub | tail -1
signature: OK (sha256 13863f6c04f22a798137933a7a75904693367d9147b375ee6579231421c7521e)
```

`2026.11.15-1` is committed, not deployed: measured 2026-11-15T02:52Z,
`https://odile.fyi/release.json` serves `2026.11.14-8` (installer `0c53a722…`,
1,356,516 bytes; manifest `3a532eff…`), and the next `./scripts/deploy.sh` from
a `main` that carries this merge publishes it.

**The `2026.11.15-2` cut (ODL-474's v3.10 landing, on the ODL-505 and
t_ae833f3f head).** The v3.10 landing was built on the legacy history
(`4896ddb`) and ported as `05887d6` onto the public `main` `55ec2c1`; this
branch merged `main`'s `7ef4175` head (ODL-503's Webapp chrome, `-7`,
the demo verifier-command port and the v3.9f `/verify` page), the type re-cut
`d9ff00f`, the README rows `ae77466`, ODL-505's `-8` (`fcc87b2`: the icons,
the tenant routes and the icon-aware first-visit server) and t_ae833f3f's
`2026.11.15-1` branch (`d927239`: the two embedded tenant pages on the text
face), and re-embeds every surface before cutting. `install.md` §12.6 has the
full record: installer `7900e62d…` (1,413,180 bytes), manifest `270f462a…`
(49,957 bytes, 48 skills, audit `539e205f…`), skills `9d82653f…` (851,945
bytes), built from `/var/tmp/odile-474-r6b-root`, the fresh scratch root the
merged installer made (`sim_tenant.py --reset --apply`, 24/24; run 2
`tenant: same`, 0 writes; `install.sh` 68015 bytes, sha256 `c73dad4d…`
matches the pin), and a second cut byte-identical on all eight names. It is
committed, not deployed: measured 2026-11-15T03:44Z, the URL serves the
deployed `2026.11.14-8` (installer `0c53a722…`, 1,356,516 bytes; manifest
`3a532eff…`), which is ODL-505's cut. The id ledger: `-8` is `main`'s
ODL-505 cut; `2026.11.15-1` is t_ae833f3f's cut on this branch's ancestry
(generated 2026-11-15T02:50:19Z); `-2` was the next free id at
`2026-11-15T03:45:00Z`, later than every cut by `generated_at`. The
`2026.11.14-5`, `-7` and `2026.11.15-1` ids are still carried by open
branches (or this branch) and are not reused.

**The `2026.11.15-4` cut (ODL-474's v3.10 landing, re-cut at the ODL-522
head).** `main` moved to `ef0bc27` (`-3`, ODL-522's per-machine session
secret) while the ODL-474 review was open, so the branch merged it, took
`main`'s installer/release side for the conflicting bytes and re-ran all five
embed tools; `install.md` §12.6 has the full record. Installer `4e41122e…`
(1,413,845 bytes), manifest `e933b541…` (49,957 bytes, 48 skills, audit
`539e205f…`; its diff against `-3` is `installer_sha256` and the `odile-help`
row `b5184e2f…` → `960f61ae…`), skills `9d82653f…` (851,945 bytes), built from
the fresh scratch root `/var/tmp/odile-474-r7-root` (24/24; run 2 `tenant:
same`, 0 writes), and a second cut byte-identical on all eight names. It is
committed, not deployed: measured 2026-11-15T06:12Z, the URL serves the
deployed `2026.11.14-8` (installer `0c53a722…`, 1,356,516 bytes; manifest
`3a532eff…`). The id ledger: `-8` is ODL-505's, `2026.11.15-1` is
t_ae833f3f's, `-2` was this branch's earlier open cut (demoted), `-3` is
ODL-522's; `-4` is later than every cut by `generated_at`.

**The `2026.11.15-6` cut (t_afb081be's support re-embed).** The support
program's session wrapper now blocks SIGTERM/SIGHUP/SIGINT before it writes
`event=start`, installs the handlers, starts the shell and only then unblocks,
so a signal that lands while the shell is being forked still writes
`event=end` (rc=143, signal=SIGTERM) instead of leaving only the start line.
`installer/embed_support.py` re-embedded the program and the installer was
re-signed; `install.md` §12.6 has the full record. Installer `e8a33d47…`
(1,416,049 bytes), manifest `92d3f747…` (49,957 bytes; its only move against
`-4` is `installer_sha256`, so it is a surgical re-cut and not a root
rebuild), skills `9d82653f…` unchanged, `--self-test` PASS,
`--verify-signature` OK and `tools/recut_release.py --check` green. It is
committed, not deployed: measured 2026-11-15T09:15Z, the URL serves the
deployed `2026.11.14-8` (installer `0c53a722…`, 1,356,516 bytes; manifest
`3a532eff…`). The id ledger: `-8` is ODL-505's, `2026.11.15-1` is
t_ae833f3f's, `-4` is ODL-474's, `-5` is t_ab95ec2a's open cut; `-6` is
later than every cut by `generated_at`.

**The `2026.11.15-8` cut (t_d95b8c13's boot-install fix, pre-merge).** The tenant
template's public-host comment now states the truth the pin measures — the
Webapp listener reads `webapp.public_url`, and `dashboard.public_url` is not
its fallback — and `login_table` asserts the four session cookies the sign-in sets
(`__Host-` over HTTPS, bare over the simulation's HTTP), so the scratch proof
prints them instead of only using them.
`installer/embed_tenant.py` was not needed (the config template is embedded
verbatim and `--self-test` compares it to `templates/config.yaml`); the
installer was re-signed; `install.md` §12.4 and §12.4.1 carry the live record.
Installer `3cbbaae2…` (1,419,888 bytes), manifest `33f00dc5…` (49,957 bytes;
its only move against `-6` is `installer_sha256`, so it is a surgical re-cut and
not a root rebuild), skills `9d82653f…` unchanged, `--self-test` PASS,
`--verify-signature` OK and `tools/recut_release.py --check` green. It is
committed, not deployed: measured 2026-11-15T22:41Z, the URL serves the
deployed `2026.11.14-8` (installer `0c53a722…`, 1,356,516 bytes; manifest
`3a532eff…`). The id ledger: `-8` on this date is this branch's cut
(`generated_at` 2026-11-15T22:45:00Z, later than every cut); `-7` is
t_ab95ec2a's open cut and `-6` is t_afb081be's. The branch's earlier revision
of this cut (20:00Z) was never merged or deployed, and this re-cut supersedes it
with a later `generated_at`, so no guest can read it as a downgrade.

**The `2026.11.15-9` cut (t_2efbd6e3's guest export placement).** The
installer embeds `odilectl/offboard.py`'s `EXPORT_PROGRAM` — the bytes
`odilectl export <slug> --script` prints — and places it at
`/usr/local/bin/odile-export` (0755 root) on every install, so a fresh tenant
has the command without a hand placement; `install.md` §12.6 has the full
record. Installer `2cdf0801…` (1,424,179 bytes), manifest `4664da84…`
(49,957 bytes; its only move against `-6` is `installer_sha256`, so it is a
surgical re-cut and not a root rebuild), skills `9d82653f…` unchanged,
`--self-test` PASS, `--verify-signature` OK and `tools/recut_release.py
--check` green. The document was re-cut at `2026-11-15T23:59:00Z`
(`release/release.json` `5bee6fd3…`) after t_d95b8c13 re-cut `-8` at 22:45Z
(`6a98879`), so this ledger is true at this cut. It was committed, not
deployed at its cut; the URL has since served it — measured 2026-11-16T01:44Z,
`2026.11.15-9` (`2cdf0801…`, 1,424,179 bytes; manifest `4664da84…`). The id ledger: `-7` is t_ab95ec2a's
open cut, `-8` is t_d95b8c13's (re-cut at 22:45Z); `-9` is later than every
cut by `generated_at`.

**The `2026.11.16-1` cut (the merged head: t_d95b8c13 and t_2efbd6e3).**
The merge carries both signed changes: `odilectl export <slug> --script`'s
program at `/usr/local/bin/odile-export` (0755 root, `install.md` §12.6) and
the boot-install fix (the tenant template's public-host wording, the
`login_table` cookie assertion, the agent restart when a file the gateway
reads at start changed, and the boot half's `--i-have-copied-it` and
`ODILE_RELEASE_PUBLIC_URL`; §12.4/§12.4.1). Installer `37860cc9…` (1,428,018
bytes), manifest `6bc8f558…` (49,957 bytes; its only move against `-9` is
`installer_sha256`, so it is a surgical re-cut and not a root rebuild),
skills `9d82653f…` unchanged, `--self-test` PASS, `--verify-signature` OK and
`tools/recut_release.py --check` green. The document was re-cut at
`2026-11-16T01:40:00Z` (`release/release.json` `33b4e772…`) after `main`'s
`-9` at 23:59Z, so this ledger is true at this cut. It is committed, not
deployed: measured 2026-11-16T01:44Z the URL serves `2026.11.15-9`
(`2cdf0801…`, 1,424,179 bytes; manifest `4664da84…`). The id ledger: `-7` is
t_ab95ec2a's open cut, `-8` is t_d95b8c13's pre-merge cut (22:45Z, superseded
by this merged head), `-9` is t_2efbd6e3's (23:59Z); `2026.11.16-1` is later
than every cut by `generated_at`.

**The `2026.11.19-1` cut (ODL-906-F3 follow-up, `t_3cd62ef9`).** One signed
change over `-1`: the embedded `/verify` page's "Check it yourself" note now
says the verifier fetches two URLs — `/attestation` and that report's own VCEK
from AMD's KDS — because the demo chip's vendored VCEK is deleted and the
default run fetches the report's own certificate. `installer/embed_verify.py`
re-embedded the page and `tools/recut_release.py` re-signed the pair:
installer `e4a3554b…` (1,428,062 bytes), manifest `65c56be3…` (49,957 bytes;
its only move against `-1` is `installer_sha256`), release.json `e22b8ef6…` at
`2026-11-19T05:00:00Z`. The verifier bundle is unchanged (`815dbc26…`, 20,560
bytes), the skills artifact (`9d82653f…`) and the audit row (`539e205f…`) are
unchanged, `--self-test` PASS and `--verify-signature` OK. `install.md` §12.6
has the full record; it is committed, not deployed (the URL still serves
`2026.11.15-9`, `2cdf0801…`, measured 2026-11-19T04:37Z).


**The `2026.11.22-3` cut (t_ab95ec2a, the person the help skill speaks in,
rebuilt on `main`'s `-2`).** The `odile-help` skill's machine-dies answer is
the one answer the agent says aloud, so §3 speaks in the first person — "you
ask me to restore", "ask me to show you the file", "I can show it again" —
while `docs/CLAIMS.md` and the two desk surfaces (`docs/FAQ.md`,
`templates/emails/support.md`) keep the deck's "the agent". The branch was 652
commits behind `main`; rebuilt on `main`'s `5fc113c`, it took `main`'s
installer and eight release names whole, re-ran `installer/embed_support.py`
byte-identical, re-embedded the tenant bundle with this card's skill and
re-signed. `install.md` §12.6 has the full record: installer `85282fd2…`
(1,557,729 bytes), manifest `2c39128b…` (50,044 bytes, 48 skills, audit
`6d3f7be0…`; its diff against `-2` is `installer_sha256` and the three Odile
skill rows, which `-1`/`-2`'s surgical re-cuts had left at `2026.11.21-6`'s
bytes), skills `57c5f793…` (852,657 bytes), built from the fresh scratch root
`/var/tmp/odile-ab95ec2a/r4/root` (29/29; run 2 `tenant: same`, 0 writes; the
skill it installs is byte-identical to the checkout), and a second cut
byte-identical on all eight names. It is committed, not deployed: measured
2026-11-22T12:38Z, the URL serves the deployed `2026.11.19-5` (installer
`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-2` is
ODL-469's brief-email cut (08:47Z); `-3` is later than every cut by
`generated_at` (12:45Z). `main` then moved to `a5e5d7b` (t_7378e496's
brief-delivery fix), which moves no `installer/`, `release/` or `skills/` byte,
so the merged tree still carries the `-3` pair.

**The `2026.11.22-4` cut (t_509f85e4, the support-grant answer's person).**
The `odile-help` skill's §5 reply is said aloud, so it now says "my memory and
past prompts" where A10's row and the three desk surfaces (`docs/CLAIMS.md` §5,
`docs/FAQ.md`, `web/faq.html`, `templates/emails/support.md`) keep "the
agent's memory"; the deck is unchanged. The branch is cut from `main`'s
`06773fe` (the `-3` merge), `installer/embed_tenant.py` re-embedded the bundle
and the installer was re-signed. `install.md` §12.6 has the full record:
installer `f6761770…` (1,557,720 bytes), manifest `3e7c99a4…` (50,044 bytes,
48 skills, audit `6d3f7be0…`; its diff against `-3` is `installer_sha256` and
the `odile-help` row), skills `27d98728…` (852,651 bytes), built from the
fresh scratch root `/var/tmp/odile-509f85e4/root` (29/29; run 2 `tenant: same`,
0 writes; the skill it installs is byte-identical to the checkout), and a
second cut byte-identical on all eight names. It is committed, not deployed:
measured 2026-11-22T15:22Z, the URL serves the deployed `2026.11.19-5`
(`1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`). The id ledger: `-3` is
t_ab95ec2a's first-person cut (12:45Z); `-4` was later than every cut when it
was cut by `generated_at` (15:30Z), and `-5`/`-6` (t_e7e5ac73) follow it.

**The `2026.11.22-6` cut (t_e7e5ac73 / ODL-341-F1, a tenant's image rides a
Private TEE vision model).** The tenant config gains a seventh managed block,
`auxiliary.vision.model` = `Qwen/Qwen3-VL-30B-A3B-Instruct`, so `vision_analyze`
stops riding `model.default` (the text model, which returns an empty description
at this budget) and the image is described inside an enclave. The model is chosen
for its answer, not its uniqueness: `https://near.ai/pricing`'s Privacy column
lists Qwen3.8-27B and its abliterated variant, GLM-5.3-Flash and
DeepSeek-V4.1-Flash-1017 too, but on a real render asking for every heading and
button label Qwen3-VL answered 7/7 + 3/3 in 4/4 runs at 0.56–2.49 s where
GLM-5.3-Flash needed ≥1,200 output tokens (5–7 s) and Qwen3.8-27B returned no
content. `merge_block` compares dotted key paths, so a re-run replaces the pin
and keeps `auxiliary.compression.*`. Review corrected the first version's "the
only vision model in the tier" wording in the installer's comment, the template
header, `install.md` §4 and `release.json`'s notes — which is why this cut is
`-6` and not `-5`. `install.md` §12.6 has the full record: installer
`5d9e9e76…` (1,563,199 bytes), manifest `7c138f5a…` (50,044 bytes, 48 skills,
audit `6d3f7be0…`; its diff against `-5` is `installer_sha256` alone), skills
`27d98728…` (852,651 bytes, unchanged), `release.json` `c1bd54a3…` (1,867 bytes)
naming `2026.11.22-6` at `2026-11-22T17:45:00Z`, `--verify-signature` OK on the
checkout's installer (`signature: OK (sha256 5d9e9e76…)`), a one-byte edit
`93b849bb…` (1,563,200 bytes) and `signature: BAD`, exit 3, and
`tools/recut_release.py --check` eleven `ok` lines. A fresh scratch root made by
this installer ran 29/29 (run 1 exited 0 in 3m 51s; run 2 `tenant: same`, 0
writes), and its own `state.db` records
`Qwen/Qwen3-VL-30B-A3B-Instruct|vision|1|1277|16|712` for a 1,440×900
landing-page screenshot — 1,293 prompt tokens, 4.479 s from the tool-call message
to its result. It is committed, not deployed: measured 2026-11-22T17:41Z, the URL
serves the deployed `2026.11.19-5` (installer `1d946c44…`, 1,503,889 bytes;
manifest `7031d4a0…`). The id ledger: `-4` is t_509f85e4's support-grant help cut
(15:30Z), `-5` was this card's pre-review cut (16:35Z), and `-6` is later than
every cut by `generated_at` (17:45Z).

**The `2026.11.23-7` cut (this card's pre-merge cut, superseded before any
merge).** The ODL-947 follow-up's own pair: release `2026.11.23-5`
stamped `signin_set_at` on the seed's mere presence, before the installer ran,
so the first boot kept the image's placeholder `.env` and the first visit served
a login nobody could pass. The pre-installer state now starts unstamped,
`install-stack.sh` writes the seed's verifier when the `.env` does not hold it
and stamps after the write, and `installer.ensure_env` writes it when a run
finds a placeholder and keeps a hash the owner's own visit recorded. `install.md`
§12.6 has the full record: installer `44fad8b0…` (1,577,925 bytes), manifest
`f93f9b6c…` (50,044 bytes; its diff against `-6` is `installer_sha256` alone),
skills `9a10a63e…` (852,667 bytes, unchanged, so no fresh-root rebuild is
claimed), `release.json` `04a45212…` (1,384 bytes) naming `2026.11.23-7` at
`2026-11-25T05:40:00Z`, `--verify-signature` OK on the checkout's installer
(`signature: OK (sha256 44fad8b0…)`), a one-byte edit `7d55f8b9…` (1,577,926
bytes) and `signature: BAD`, exit 3, and `tools/recut_release.py --check`
eleven `ok` lines. Committed, not deployed: measured 2026-11-25T05:37Z, the URL
serves the deployed `2026.11.23-4` (installer `84860db3…`, 1,576,209 bytes;
manifest `7a217601…`). The id ledger: `-4` is ODL-929's `/verify`-page and
installed-help cut (16:45Z); `-5` is t_fc412bd9's `/verify` header-margin cut
(2026-11-23T21:01:30Z); `-6` is the ODL-925 follow-up's first-run-close cut
(2026-11-24T01:45:00Z); and `2026.11.23-7` is later than every cut by
`generated_at` (2026-11-25T05:40:00Z). It was cut on a head whose `main` was
`3d0ce58`; `main` then took ODL-926's `-8`, whose merge conflicts in the signed
pair and the runbook rows, so the merged head is re-cut as `-9` and this id
names no merged tree.

**The `2026.11.23-9` cut (the ODL-947 follow-up on the merged head: the
seeded first boot writes the seed's verifier before the state says it is
set).** Release `2026.11.23-5` stamped `signin_set_at` on the seed's mere
presence, before the installer ran, so the first boot kept the image's
placeholder `.env` and the first visit served a login nobody could pass. The
pre-installer state now starts unstamped, `install-stack.sh` writes the seed's
verifier when the `.env` does not hold it and stamps after the write, and
`installer.ensure_env` writes it when a run finds a placeholder and keeps a hash
the owner's own visit recorded. The head merges `main`'s `bdc63e6` (ODL-926's
`-8`), and the installer re-embeds no surface. `install.md` §12.6 has the full
record: installer `7501b590…` (1,630,197 bytes), manifest `fcefd9c4…` (50,044
bytes; its diff against `-8` is `installer_sha256` alone), skills `9a10a63e…`
(852,667 bytes, unchanged, so no fresh-root rebuild is claimed), `release.json`
`45fe6828…` (2,840 bytes) naming `2026.11.23-9` at `2026-11-25T09:20:00Z`,
`--verify-signature` OK on the checkout's installer (`signature: OK (sha256
7501b590…)`), a one-byte edit `22914d1f…` (1,630,198 bytes) and `signature:
BAD`, exit 3, and `tools/recut_release.py --check` eleven `ok` lines.
Committed, not deployed: measured 2026-11-25T09:20Z, the URL serves the
deployed `2026.11.23-4` (installer `84860db3…`, 1,576,209 bytes; manifest
`7a217601…`). The id says `-9` is later than every cut by `generated_at`
(2026-11-25T09:20:00Z).

**The `2026.11.23-8` cut (ODL-926: the one recovery code is stable,
replaceable from the machine and mirrored at HQ; merged with `main`'s `-6`).**
A use no longer spends or rotates the code; a signed-in replace mints a new one
and shows it once, and a five-minute timer pushes its scrypt hash to the account
over `POST /tenant/recovery`, signed with the machine's heartbeat key and
retried until the account acknowledges. The installer re-embeds the two
first-visit surfaces and, new, `scripts/heartbeat.py` (page `801a1303…`,
47,050 bytes; service `e69d80d7…`, 86,172 bytes; heartbeat `2459ca26…`, 34,075
bytes), and its push re-reads the state under the service's lock after a 200,
so a replace that lands while a POST is open stays pending instead of being
overwritten. `install.md` §12.6 has the full record: installer `ba8268d2…`
(1,628,513 bytes), manifest `c574552f…` (50,044 bytes; its diff against `-6` is
`installer_sha256` alone), skills `9a10a63e…` (852,667 bytes, `-6`'s),
`release.json` `8debc19d…` (2,186 bytes) naming `2026.11.23-8` at
`2026-11-24T06:12:52Z`, `--verify-signature` OK on the checkout's installer
(`signature: OK (sha256 ba8268d2…)`), a one-byte edit `3d199940…` (1,628,514
bytes) and `signature: BAD`, exit 3, and `tools/recut_release.py --check` with
eleven `ok` lines in a card worktree and a twelfth `ok pin hook_sha256` line on
HQ, never a `warn` for those rows. It is committed, not deployed: measured
2026-11-25T11:29Z and again 2026-11-26T19:52Z, the URL serves the deployed
`2026.11.23-4` (installer `84860db3…`, 1,576,209 bytes; manifest `7a217601…`).
The id ledger: `-4` is ODL-929's page-and-help re-cut (16:45Z); `-5` is
t_fc412bd9's `/verify` header cut on `main` (21:01:30Z; installer `580f2ad3…`,
manifest `e97266f0…`, `release.json` `4e803fdb…`, 1,748 bytes); `-6` is ODL-925's
first-run-close follow-up, merged to `main` (installer `f8bde596…`, 1,576,241
bytes, manifest `9d6e3b9e…`); `-7` was cut twice before any merge (this
follow-up at 2026-11-24T01:15Z, ODL-947 at 2026-11-25T05:40Z) and no ref carries
it now; `-8` itself was first cut at 2026-11-24T01:55Z
(`2f2f541e…`/`62a70158…`) on `odl/ODL-926` and re-cut at 06:12:52Z as the pair
above, which merged as `bdc63e6`. By `generated_at` it is later than `-6`, `-5`
and `-4` but not the board's newest cuts: the sweep of every `refs/heads` and
`refs/remotes` at 2026-11-26T19:52Z also carries `2026.11.23-9`
(2026-11-25T09:20Z), `2026.11.25-1` (26 Nov 00:35Z), `2026.11.25-2` (03:08Z),
`2026.11.25-4` (`main`, 10:06Z) and `2026.11.26-1` (`odl/ODL-933`, 12:18:06Z),
all later.

**The `2026.11.23-6` cut (the ODL-925 follow-up: the first-run close names no
unlock).** The tenant first-run skill's closing sentence said a job "runs when
you unlock" — false under the sealed boot, where the disk unlocks on the boot the
user verifies and the machine comes back by itself. It now carries the deck's
repeating-job row (A11) as a verbatim subset: "… and if it was due while the
machine was down, it runs when the machine comes back up." No new public
sentence. The skill travels inside the signed installer, so it is re-embedded
(`TENANT_SKILLS` pins `d95b5061…`, 8,167 bytes), and it was cut from a fresh
scratch root that installer made (29/29; run 2 `tenant: same`, 0 writes). At the
merged head the skill rides in the same installer as t_fc412bd9's `/verify` page.
`install.md` §12.6 has the full record: installer `f8bde596…` (1,576,241
bytes), manifest `9d6e3b9e…` (50,044 bytes; its diff against `-4` is
`installer_sha256`, the `odile-first-run` tree row and `generated_at`), skills
`9a10a63e…` (852,667 bytes, rebuilt from the root), `release.json`
`756fdb5b…` (1,394 bytes) naming `2026.11.23-6` at
`2026-11-24T01:45:00Z` (the installer/manifest/skills pair is the merged head's;
only the release document moved and was re-signed, so no fresh-root re-run),
`--verify-signature` OK on the checkout's installer (`signature: OK (sha256
f8bde596…)`), a one-byte edit `e68f3485…` (1,576,242 bytes) and `signature:
BAD`, exit 3, and `tools/recut_release.py --check` eleven `ok` lines. Committed,
not deployed: measured 2026-11-24T01:41Z, the URL serves the deployed
`2026.11.23-4` (installer `84860db3…`, 1,576,209 bytes; manifest `7a217601…`).
The id ledger: `-4` is ODL-929's `/verify`-page and installed-help cut (16:45Z);
`-5` is t_fc412bd9's `/verify` header-margin cut (21:01:30Z; installer
`580f2ad3…`, manifest `e97266f0…`, `release.json` `4e803fdb…`, 1,748 bytes),
merged to `main` at 01:09:40Z; and `2026.11.23-6` is later than every cut by
`generated_at` (01:45:00Z).

**The `2026.11.23-4` cut (ODL-929: the guest `/verify` page and the installed
help are re-cut).** Recorded here when the follow-up re-quoted the pair: the
installer re-embeds `templates/verify.html` (`1ce729c8…`, 42,959 bytes) and
`skills/odile-help/SKILL.md` (`62fac689…`, 6,264 bytes), so the installer is
`84860db3…` (1,576,209 bytes), the manifest `7a217601…` (50,044 bytes; its diff
against `-3` is `installer_sha256` and the odile-help tree row), `skills.tar.gz`
`c5f507b5…` (852,668 bytes), and `release.json` (`7a9af3fa…`, 1,329 bytes) names
`2026.11.23-4` at `2026-11-23T16:45:00Z`.

**The `2026.11.23-3` cut (ODL-925's brand round: the first-visit page as
measured).** Same card; the re-cut carries the Designer's first brand pass.
The rate limit and a refused write answer the page with one `role="alert"`
notice instead of a text/plain body, a stale `?t=` picks its answer by the
state, the classic setup footer drops D-1's registration clause, the sign-in
field names no missing hint, the filled controls' selection paints, and the
ready email says D-7 once followed by D-10; no managed config block, tenant
file or skill moved. `install.md` §12.6 has the full record: installer
`36add6da…` (1,576,201 bytes), manifest `508f9d2f…` (50,044 bytes; its diff
against `-2` is `installer_sha256` and `generated_at` alone), skills
`27d98728…` (852,651 bytes, unchanged), `release.json` `c18fd043…` (1,523
bytes) naming `2026.11.23-3` at `2026-11-23T03:58:00Z`, `--verify-signature`
OK on the checkout's installer (`signature: OK (sha256 36add6da…)`), a
one-byte edit `e614121c…` (1,576,202 bytes) and `signature: BAD`, exit 3, and
`tools/recut_release.py --check` with eleven `ok` lines. Committed, not
deployed: the id ledger puts this card's `-2` at 01:33:33Z, and
`2026.11.23-3` is later than every cut by `generated_at` (03:58:00Z) and on no
other ref.

**The `2026.11.23-2` cut (ODL-925: B-once — the first visit is a login).**
The first-visit page and service are re-embedded as a tokenless sign-in page
(`?t=` answers 410), the installer writes the seed's `sign_in_hash` into the
tenant `.env` before the Webapp's first boot, and the image's installer stamps
the seeded state; no managed config block, tenant file or skill moved.
`install.md` §12.6 has the full record: installer `36f1ecaf…` (1,573,463
bytes), manifest `e26f5fc6…` (50,044 bytes; its diff against `-1` is
`installer_sha256` and `generated_at` alone), skills `27d98728…` (852,651
bytes, unchanged), `release.json` `6744ffaa…` (1,144 bytes) naming
`2026.11.23-2` at `2026-11-23T01:33:33Z`, `--verify-signature` OK on the
checkout's installer (`signature: OK (sha256 36f1ecaf…)`), a one-byte edit
`f55bdb52…` (1,573,464 bytes) and `signature: BAD`, exit 3, and
`tools/recut_release.py --check` with eleven `ok` lines. Committed, not
deployed: measured 2026-11-23T01:27Z the URL serves the deployed
`2026.11.19-5`; the id ledger puts t_fe2aee5c's `-1` at 00:40Z, and
`2026.11.23-2` is later than every cut by `generated_at` (01:33:33Z) and on no
other ref.

**The `2026.11.23-1` cut (t_fe2aee5c, the gate row names the file that runs
it).** The installer's `gate_ok` docstring, the row an install prints and a
self-test comment named `deploy/demo-host/deploy_demo_site.py`, which is on no
ref (`git ls-files` and `git log --all` both empty, and no `gate_ok` exists
under `deploy/`). They now name `deploy/demo-host/check_demo_host.sh`, which
asserts the 302 on `/`, the 401 on `/api/sessions` and the 200 with a session.
`install.md` §12.6 has the full record: installer `48d5b48a…` (1,563,412
bytes), manifest `a263d35b…` (50,044 bytes, 48 skills, audit `6d3f7be0…`; its
diff against `-7` is `installer_sha256` alone), skills `27d98728…` (852,651
bytes, unchanged), `release.json` `3bf023b1…` (1,436 bytes) naming
`2026.11.23-1` at `2026-11-23T00:40:00Z`, `--verify-signature` OK on the
checkout's installer (`signature: OK (sha256 48d5b48a…)`), a one-byte edit
`c98364d5…` (1,563,413 bytes) and `signature: BAD`, exit 3, and
`tools/recut_release.py --check` eleven `ok` lines. It is committed, not
deployed: measured 2026-11-23T00:43Z, the URL serves the deployed
`2026.11.19-5` (installer `1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`).
The id ledger: `-7` is t_69a749f0's docstring cut (2026-11-22T20:32Z), and
`2026.11.23-1` is later than every cut by `generated_at` (00:40Z).

**The `2026.11.22-7` cut (t_69a749f0, the installer's docstring names the
deployer that runs).** The module docstring said the tenant install's pure
helpers "are the same ones `deploy/demo-host/deploy_demo_host.py` calls"; that
path is on no ref (`git ls-files` and `git log --all` both empty). It now names
the demo host's live deployer, `deploy/demo-host/apply_demo_public.py`, and says
which helpers are really shared: the scrypt password format and the atomic write
have independent copies there, while the `.env` allowlist and the managed-block
config merge exist only in the installer. `install.md` §12.6 has the full
record: installer `430d31a7…` (1,563,383 bytes), manifest `80ccb90b…` (50,044
bytes, 48 skills, audit `6d3f7be0…`; its diff against `-6` is `installer_sha256`
alone), skills `27d98728…` (852,651 bytes, unchanged), `release.json`
`76fb23a7…` (1,378 bytes) naming `2026.11.22-7` at `2026-11-22T20:32:00Z`,
`--verify-signature` OK on the checkout's installer (`signature: OK (sha256
430d31a7…)`), a one-byte edit `fd890e30…` (1,563,384 bytes) and `signature:
BAD`, exit 3, and `tools/recut_release.py --check` eleven `ok` lines. It is
committed, not deployed: measured 2026-11-22T20:26Z, the URL serves the deployed
`2026.11.19-5` (installer `1d946c44…`, 1,503,889 bytes; manifest `7031d4a0…`).
The id ledger: `-6` is t_e7e5ac73's vision-pin cut (17:45Z), and `-7` is later
than every cut by `generated_at` (20:32Z).

### The manifest names the tenant backup program (2026-11-19)

The installer's own `--manifest` has named `backup_sha256` since ODL-215, and
`--self-test` checks that pin against `scripts/backup.py`; the release manifest
did not, so a release could ship an installer whose embedded backup program the
release document never named. `scripts/manifest.py build` now records the row:
the bytes of `<root>/usr/local/lib/odile/backup.py`, or — on a scratch root
that predates the installer writing that file — the installer's own
`--manifest` pin, which is the bytes that installer would write. A tenant root
without the file is a refusal. `release.json`'s shape does not change: it names
the manifest by sha256, and the manifest is the carrier.

Measured on the ODL-215 follow-up's surviving scratch root. The card's
`/var/tmp/odile-215b-rc` was removed at that card's handoff;
`/var/tmp/odile-215-installer-backup-cand` carries the same program,
`2f465af2…`:

```sh
$ /usr/bin/python3 scripts/manifest.py build --root /var/tmp/odile-215-installer-backup-cand \
    --user odile472m --generated-at 2026-11-19T00:00:00Z --out /var/tmp/odile-215fu/manifest-a.json
manifest     /var/tmp/odile-215fu/manifest-a.json (sha256 bd4add187417afd2fb749ccffdcd1da8256c10b9af7a44690a0f2e5fc6d979be, 48 skills, 9 packages, audit 539e205f7d26e1c0757a4cdabbcae444c98df10f6e68eff92b4c147604cf4e4e)
$ /usr/bin/python3 -c 'import json;print(json.load(open("/var/tmp/odile-215fu/manifest-a.json"))["backup_sha256"])'
2f465af25388dbaa3b19855fef33d32232d2aa646b59db8efdba35ad1e8cbda1
$ sha256sum /var/tmp/odile-215-installer-backup-cand/usr/local/lib/odile/backup.py
2f465af25388dbaa3b19855fef33d32232d2aa646b59db8efdba35ad1e8cbda1  /var/tmp/odile-215-installer-backup-cand/usr/local/lib/odile/backup.py
$ /usr/bin/python3 /var/tmp/odile-215-installer-backup-cand/bootstrap/odile_install.py \
    --manifest | /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["backup_sha256"])'
2f465af25388dbaa3b19855fef33d32232d2aa646b59db8efdba35ad1e8cbda1
```

A single byte appended to that root's program moves the row and nothing else:

```sh
$ printf 'x' >> /var/tmp/odile-215-installer-backup-cand/usr/local/lib/odile/backup.py
$ sha256sum …/usr/local/lib/odile/backup.py
e75153eb7206bf126b3a1b80938b3b26acebfde7960a95ecd0696c55aa20dac1  …
$ /usr/bin/python3 scripts/manifest.py build --root … --user odile472m \
    --generated-at 2026-11-19T00:00:00Z --out /var/tmp/odile-215fu/manifest-b.json
manifest     /var/tmp/odile-215fu/manifest-b.json (sha256 262727ac7448db1a0c8949553456d2d48494966b35a3dce5dd8b169592095541, 48 skills, 9 packages, audit 539e205f…)
$ /usr/bin/python3 scripts/manifest.py diff /var/tmp/odile-215fu/manifest-a.json /var/tmp/odile-215fu/manifest-b.json
-  "backup_sha256": "2f465af25388dbaa3b19855fef33d32232d2aa646b59db8efdba35ad1e8cbda1",
+  "backup_sha256": "e75153eb7206bf126b3a1b80938b3b26acebfde7960a95ecd0696c55aa20dac1",
$ install -m 0755 /var/tmp/odile-215fu/backup.py.orig …/usr/local/lib/odile/backup.py
$ /usr/bin/python3 scripts/manifest.py build --root … --user odile472m \
    --generated-at 2026-11-19T00:00:00Z --out /var/tmp/odile-215fu/manifest-c.json
manifest     /var/tmp/odile-215fu/manifest-c.json (sha256 bd4add187417afd2…, …)
$ cmp /var/tmp/odile-215fu/manifest-a.json /var/tmp/odile-215fu/manifest-c.json && echo identical
identical
```

The guest's rule, and why the row is optional: the published `2026.11.19-1`
manifest was cut before the row existed, so `check` and `apply` accept a
manifest without it and print

```
warning: the manifest at <url> names no backup_sha256; it predates the tenant backup program's row, so this release does not pin the program the nightly unit runs (a later cut carries it)
```

while a row that is present and not a sha256 exits 4 (`manifest backup_sha256
is neither absent nor a sha256`). `odile_update.py release` refuses a manifest
whose row disagrees with the candidate root's program (exit 2, `the manifest's
backup_sha256 is not this root's tenant backup program`), and
`tools/recut_release.py` re-derives the row from the installer it ships, so a
surgical re-cut after a backup-program edit cannot leave the old pin behind.

No re-cut is needed for this change, and it moves no installer bytes: the branch
carries no `installer/` or `release/` change at all. The head that merges it
into `main` carries a later pair, cut before the row existed: `2026.11.19-3`
(`00a84542…` installer, 1,436,019 bytes; `49850448…` manifest, its
`release.json` at `2026-11-19T13:10:00Z`), a surgical re-cut whose only move
over `-1` was `installer_sha256` — so it names no backup program either, and
`install.md` §12.6 records that same pair. The URL still serves `2026.11.19-1`
(measured 2026-11-19T17:32:57Z), so the live release warns until the next cut.
The next full cut (a manifest rebuilt from a root) and the next surgical
`tools/recut_release.py` both carry the row — measured on the merge tree, a
re-cut of `-3`'s pair in a mirror moved the manifest by exactly that line, to
the installer's own pin:

```sh
$ diff <(/usr/bin/python3 -m json.tool release/manifest.json) \
       <(/usr/bin/python3 -m json.tool /var/tmp/odile-215fu/recut-mirror-merge/release/manifest.json)
2a3
>     "backup_sha256": "d9c4278a0660650e7edc6b50847d96cdbb71ca7709c52402257e94a291a98955",
```

and `--check` on the re-cut pair prints `ok backup d9c4278a0660650e…` (rc 0),
where on `-3` itself it prints `the manifest predates the row; the installer
pins d9c4278a0660650e…` and still exits 0.

#### The cut compares the row with the installer it ships (2026-11-20)

The row can agree with the candidate root and still be wrong for the bundle:
`manifest.py build` records the *installed* file, and an installer-only update
replaces `/usr/local/bin/odile-install.sh` without running it, so a candidate
root can carry the old program under a new installer — exactly the state
`apply_change` leaves. `release` used to check the row only against that file
and accepted the pair; `tools/recut_release.py --check` already failed it on the
surgical path. The cut now reads the installer's own `--manifest` pin and
refuses the disagreement (t_f6dd9b65): the bundle would name the program the old
installer wrote and ship one that writes another, so a fresh install from it
would contradict its own manifest. A refusal, not a warning, for the same reason
the row-vs-root check refuses: both facts are present, and one of them is wrong
about the bytes being shipped. The repair is to run the installer on the
candidate root (or place the program it pins) and rebuild, or to let the
surgical re-cut re-derive the row.

Measured on a scratch root built from the test fixture, with the committed
installer copied over it and the fixture's program left in place:

```sh
$ sha256sum /var/tmp/odile-t_f6dd9b65/state/machine/usr/local/lib/odile/backup.py \
            /var/tmp/odile-t_f6dd9b65/state/machine/bootstrap/odile_install.py scripts/backup.py
bdf81070d22e71486f317948352a404b77e9848cc9354d7cff64f49195932e55  …/usr/local/lib/odile/backup.py
1d946c4463a83cac6c1ea5e74b2c50b7694c22aa70ecb442b9c57fd5554b39de  …/bootstrap/odile_install.py
d9c4278a0660650e7edc6b50847d96cdbb71ca7709c52402257e94a291a98955  scripts/backup.py
$ /usr/bin/python3 scripts/manifest.py build --root …/state/machine --user tester \
    --model deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated --packages-json … \
    --generated-at 2026-11-20T00:00:00Z --out …/manifest-drifted.json
manifest     …/manifest-drifted.json (sha256 89d8e0656f21b13d3ac2bebaca6928414deeb3f61a21755a257a7b96236a68eb, 2 skills, 9 packages, audit null)
$ /usr/bin/python3 update/odile_update.py release --root …/state/machine --user tester \
    --manifest …/manifest-drifted.json --release 2026.11.20-1 --boot-kernel "$(uname -r)" \
    --out-dir …/bundle-refused --generated-at 2026-11-20T00:10:00Z --key /root/.odile/installer-signing.pem
error: the manifest's backup_sha256 bdf81070d22e is not the program the installer it ships pins (d9c4278a0660): the root's installed program is the old bytes, the installer writes the new ones — run …/state/machine/bootstrap/odile_install.py on this root, or re-cut the row from the installer
$ echo $?
2
$ ls …/bundle-refused
ls: cannot access '…/bundle-refused': No such file or directory
```

The repair is the program the installer pins, and the same cut then succeeds:

```sh
$ install -m 0755 scripts/backup.py …/state/machine/usr/local/lib/odile/backup.py
$ sha256sum …/state/machine/usr/local/lib/odile/backup.py
d9c4278a0660650e7edc6b50847d96cdbb71ca7709c52402257e94a291a98955  …/usr/local/lib/odile/backup.py
$ /usr/bin/python3 scripts/manifest.py build --root …/state/machine --user tester \
    --model deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated --packages-json … \
    --generated-at 2026-11-20T00:00:00Z --out …/manifest-coherent.json
manifest     …/manifest-coherent.json (sha256 4d8b358e21d85decaed7be7bccdc588addbb828dfe6a78e71052be9674cf91ed, 2 skills, 9 packages, audit null)
$ /usr/bin/python3 update/odile_update.py release --root …/state/machine --user tester \
    --manifest …/manifest-coherent.json --release 2026.11.20-2 --boot-kernel "$(uname -r)" \
    --out-dir …/bundle --generated-at 2026-11-20T00:20:00Z --key /root/.odile/installer-signing.pem
artifact     installer odile_install.py (1503889 bytes, sha256 1d946c4463a8…)
artifact     skills    skills.tar.gz (304 bytes, sha256 662e488c46ac…)
copy         …/bundle/odile_install.py.sig (…/installer/odile_install.py.sig → 90 bytes, sha256 cccd46f2091c…)
copy         …/bundle/odile-signing-key.pub (…/installer/odile-signing-key.pub → 113 bytes, sha256 13e8c2aee826…)
release      …/bundle/release.json (release 2026.11.20-2, manifest sha256 4d8b358e21d8…)
sign         …/bundle/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         …/bundle/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ echo $?
0
```

The signing key in that transcript is the HQ release key
(`/root/.odile/installer-signing.pem`), the one the published release uses; the
installer pair is the committed one. A manifest with no row at all still cuts,
with a warning, so a pre-row manifest can be shipped unchanged:

```
warning: the manifest names no backup_sha256; this release does not pin the program the nightly unit runs (rebuild it from this root to carry the row)
```

and an installer that cannot answer `--manifest` (a fixture, or one older than
the pin) prints `… does not answer --manifest with a backup_sha256; the
manifest's row <12> is not cross-checked against the installer this bundle
ships` — the row is not refused against something that cannot state a pin.

This change moves no installer or release bytes either: the branch carries no
`installer/` or `release/` file, so no re-cut is needed. The rule takes effect
at the next full cut and in `odile-update release` from this commit on.

## 6. The guest: check, apply, rollback

The machine's v1 tree is its identity: `manifest.py build` is
`34ee40a7…` at `15:00:00Z`. The commands below set `R` and `U` once; the
guest fetches the release over HTTP, verifies both signatures and every
artifact, and prints the plan; nothing is written:

```sh
$ R=/var/tmp/odl219-a
$ U=http://127.0.0.1:9180
$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/good/release.json"
release      2026.11.08-2 (generated 2026-11-08T15:10:00Z)
notes        meter 0.1.1; the obsidian skill names the signed release
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 45 skills · hermes 2bd378ed1b8d · meter dd3fbfdce4eb · installer a666f7c85631
plan         meter     replace   3db4effbfe8c → dd3fbfdce4eb
plan         skills    replace   1 changed, 0 added, 0 left in place
plan         records   write     manifest.json and release.json
available    unrecorded → 2026.11.08-2
```

Four refusals, each with its exit code, leave the tree untouched:

```sh
$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/bad-signature/release.json"
error: the signature on http://127.0.0.1:9180/bad-signature/release.json is not valid for this key
exit=3

$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/bad-manifest/release.json"
error: the signature on http://127.0.0.1:9180/bad-manifest/manifest.json is not valid for this key
exit=3

$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/bad-artifact/release.json"
error: the meter artifact does not match its signed sha256
exit=4

$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/wrong-kernel/release.json"
error: release 2026.11.08-2 was built for kernel 0.0.0-not-this-kernel, this machine runs 6.12.115+deb13.1-amd64: a boot-chain change is rebuild-and-restore
exit=5

$ ./scripts/manifest.py build --root "$R" \
    --generated-at 2026-11-08T15:00:00Z --out v1-after-refusals.json
manifest     v1-after-refusals.json (sha256 34ee40a73970ed2491da60bd43dab53d69973b7f70e511fe8bfd9c43c7ab67cf, …)
$ cmp v1.json v1-after-refusals.json && echo identical
identical
```

`bad-manifest` is the hard case: the manifest bytes are changed **and** the
release is re-signed to name them. The release signature verifies; the
manifest's own signature does not, and the update stops at exit 3.

The apply writes the two changed components and the release records, then
checks the whole app layer against the manifest before it reports success:

```sh
$ ./update/odile_update.py apply --root "$R" --user odl214b --yes \
    --release-url "$U/good/release.json"
release      2026.11.08-2 (generated 2026-11-08T15:10:00Z)
notes        meter 0.1.1; the obsidian skill names the signed release
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 45 skills · hermes 2bd378ed1b8d · meter dd3fbfdce4eb · installer a666f7c85631
plan         meter     replace   3db4effbfe8c → dd3fbfdce4eb
plan         skills    replace   1 changed, 0 added, 0 left in place
plan         records   write     manifest.json and release.json
snapshot     /var/tmp/odl219-a/var/lib/odile/odile-update/snapshot (release none, hermes 2bd378ed1b8d)
write        /var/tmp/odl219-a/usr/local/lib/odile/meter.py
write        /var/tmp/odl219-a/home/odl214b/.hermes/skills/note-taking/obsidian
write        /var/tmp/odl219-a/home/odl214b/.hermes/skills/.bundled_manifest
record       /var/tmp/odl219-a/etc/odile/manifest.json and release.json
scratch      no systemd units started; restart the simulation by hand if it is running
applied      release 2026.11.08-2
rollback     odile-update rollback --yes

$ ./scripts/manifest.py build --root "$R" \
    --generated-at 2026-11-08T15:10:00Z --out after-apply.json
manifest     after-apply.json (sha256 44f3a943c82c85127a29314d188684b9d613b3b557cb6188dad83948348d8109, …)
$ cmp v2.json after-apply.json && echo identical
identical
```

The applied machine builds the release's manifest byte for byte — including the
timestamp, because the release manifest records the candidate's `generated_at`.
That is a stronger statement than "the two files changed": the whole app layer,
45 skill hashes and 104 Python pins included, is the signed release.

A second run is a no-op, and an older release is refused:

```sh
$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/good/release.json"
current      already at release 2026.11.08-2          # exit 10
$ ./update/odile_update.py apply --root "$R" --user odl214b --yes \
    --release-url "$U/good/release.json"
already at release 2026.11.08-2                       # exit 0
$ ./update/odile_update.py check --root "$R" --user odl214b \
    --release-url "$U/old-release/release.json"
error: release 2026.11.08-1 (2026-11-08T14:00:00Z) is older than the installed 2026.11.08-2 (2026-11-08T15:10:00Z); pass --allow-downgrade to apply
                                                      # exit 5
```

Rollback restores the snapshot taken before the first write, and the restore is
checked by rebuilding the old manifest:

```sh
$ ./update/odile_update.py rollback --root "$R" --user odl214b --yes
scratch      no systemd units started; restart the simulation by hand if it is running
rolled back  /var/tmp/odl219-a/var/lib/odile/odile-update/snapshot

$ ./scripts/manifest.py build --root "$R" \
    --generated-at 2026-11-08T15:00:00Z --out after-rollback.json
manifest     after-rollback.json (sha256 34ee40a73970ed2491da60bd43dab53d69973b7f70e511fe8bfd9c43c7ab67cf, …)
$ cmp v1.json after-rollback.json && echo identical
identical
$ ./update/odile_update.py rollback --root "$R" --user odl214b --yes
same         the tree already matches /var/tmp/odl219-a/var/lib/odile/odile-update/snapshot
```

The guest initiates. The release server's log for the run ends with the
requests the update made; nothing on HQ opened a connection to the machine:

```sh
$ grep ' /good/' http.log | tail -8
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/skills.tar.gz HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/release.json HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/release.json.sig HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/manifest.json HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/manifest.json.sig HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/odile_install.py HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/meter.py HTTP/1.1" 200 -
127.0.0.1 - - [08/Nov/2026 15:58:40] "GET /good/skills.tar.gz HTTP/1.1" 200 -
```

### A drifted backup program is reported, not refused (2026-11-20)

`verify_installed` compares the release with the tree it names — installer,
skills, bundle manifest, commit, Webapp, the recorded pair — and `apply` rolls
back on any disagreement. The tenant backup program is deliberately outside that
list. `apply` writes the installer, the skills and the Webapp and never
`/usr/local/lib/odile/backup.py`; a refusal would roll back an update that is
otherwise correct and the machine could never converge, because the only thing
that rewrites the file is the installer. So the row is checked where an operator
can act on it: `check` and `apply` print the plan through one routine, and that
routine names the machine's bytes against the release's row while the update
proceeds (exit 0).

Measured on the `t_f6dd9b65` root (§12), release `2026.11.20-2` whose row is
`d9c4278a0660`, after one line appended to the machine's program:

```sh
$ printf '# drifted\n' >> …/state/machine/usr/local/lib/odile/backup.py
$ sha256sum …/state/machine/usr/local/lib/odile/backup.py
ce58882afed59ebd77b9c17ca3e45b8c536e228eabe0298f9beb7d499a9171ac  …/usr/local/lib/odile/backup.py
$ ./update/odile_update.py check --root …/state/machine --user tester \
    --release-url http://127.0.0.1:9271/release.json --pubkey installer/odile-signing-key.pub
warning      backup ce58882afed5 on this machine is not the manifest's d9c4278a0660: the program drifted from the release, which does not rewrite it
release      2026.11.20-2 (generated 2026-11-20T00:20:00Z)
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 2 skills · hermes 088faa6d64d6 · installer 1d946c4463a8 · backup d9c4278a0660
plan         records   write     manifest.json and release.json
available    unrecorded → 2026.11.20-2
$ echo $?
0
```

The row keeps being reported after the update lands and the plan empties — the
previous behaviour printed `same` while the drifted program stayed, which is the
gap this closes:

```sh
$ ./update/odile_update.py apply --yes --root …/state/machine --user tester \
    --release-url http://127.0.0.1:9271/release.json --pubkey installer/odile-signing-key.pub
…
record       …/state/machine/etc/odile/manifest.json and release.json
applied      release 2026.11.20-2
$ ./update/odile_update.py check --root …/state/machine --user tester \
    --release-url http://127.0.0.1:9271/release.json --pubkey installer/odile-signing-key.pub
warning      backup ce58882afed5 on this machine is not the manifest's d9c4278a0660: the program drifted from the release, which does not rewrite it
…
plan         same: this machine already matches the release
current      already at release 2026.11.20-2
$ echo $?
10
```

A machine with no program at all is named the same way, and the repair — the
program the installer pins — removes the row:

```sh
$ ./update/odile_update.py check --root … --user tester --release-url … --pubkey …
warning      no …/state/machine/usr/local/lib/odile/backup.py; the manifest names backup d9c4278a0660 and the nightly unit has no program to run
…
$ install -m 0755 scripts/backup.py …/state/machine/usr/local/lib/odile/backup.py
$ ./update/odile_update.py check --root … --user tester --release-url … --pubkey …
release      2026.11.20-2 (generated 2026-11-20T00:20:00Z)
…
plan         same: this machine already matches the release
current      already at release 2026.11.20-2
$ echo $?
10
```

`status` is unchanged: it prints the recorded release and the installed
manifest's summary without comparing either to the machine, so `check` is the
command that answers "is this machine the release". The
self-test holds both ends of the rule (`backup drift: a machine at the row
reports none`, `backup drift: a drifted program is named with both hashes`), and
`tests/test_update_release.py` drives the real command line over a served
release for the same two states.

## 7. What the update writes

| Path | Mode | Owner | Content |
|---|---|---|---|
| `/usr/local/bin/odile-install.sh` (tenant) / `<root>/bootstrap/odile_install.py` (scratch) | unchanged | unchanged | the release's installer |
| `~/.hermes/skills/<name>/…` | from the artifact | the skills directory's owner | rendered skills, only those that changed |
| `~/.hermes/skills/.bundled_manifest` | 0644 | the skills directory's owner | the release's bundle manifest |
| `~/.hermes/hermes-agent/apps/desktop/dist-webapp/` | from the artifact | unchanged | the Webapp bundle, only when it moves |
| `/etc/odile/manifest.json`, `.sig` | 0644 | `/etc/odile`'s owner | the verified release manifest, exactly as signed |
| `/etc/odile/release.json`, `.sig` | 0644 | `/etc/odile`'s owner | the verified release document, exactly as signed |
| `/var/lib/odile/odile-update/snapshot/` | 0755 (directory; files 0644) | root | `snapshot.json` and the previous bytes |
| `/var/lib/odile/odile-update.log` | 0644 | root | one line per apply, failure, rollback; no secret |

`/usr/local/lib/odile/backup.py` is **not** in the list: the update never writes
the tenant backup program, so its bytes are whatever the installer last wrote.
That is why a drift from the release's `backup_sha256` is reported by
`check`/`apply` (§6) rather than refused — refusing could never repair it, and
running the installer is the repair.

A first update on a fresh machine has no `/etc/odile/release.json`; the
snapshot records `previous_release: none` and rollback removes the records it
wrote. One snapshot is kept: each apply replaces it, so `rollback` is one step,
not a history.

On a tenant, only a changed Hermes commit or Webapp bundle restarts
`odile-agent`; the installer and skill writes restart nothing. A restart failure
fails the update, which restores the snapshot and restarts every unit whose bytes
moved — `odile-agent` for the Hermes checkout or the Webapp bundle — once each,
so a rollback never leaves a unit running the version it rolled away from. In a
scratch root no systemd unit is touched; the simulation's processes are started
by its own harness.

## 8. The daily timer (opt-in)

The default in alpha.0 is manual: the user runs `sudo odile-update`. A user who
consents to a daily check gets a timer; the installer asks, and ODL-332 installs
it. The unit is deliberately a thin wrapper around `apply --yes`, whose plan is
printed to the journal:

```ini
# /etc/systemd/system/odile-update.service
[Unit]
Description=Odile app-layer update (signed release, one rollback step)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/odile-update apply --yes
```

```ini
# /etc/systemd/system/odile-update.timer
[Unit]
Description=Odile daily app-layer update check

[Timer]
OnCalendar=daily
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
```

`systemctl enable --now odile-update.timer` turns it on;
`systemctl disable --now odile-update.timer` turns it off. A release is
refused for this machine (boot chain, moved environment, downgrade) before
anything is written, so a timer that runs on a machine the release was not cut
for is a journal line, not a broken machine.

## 9. The tenant wiring (ODL-332)

ODL-332 owns the machine half. It needs to:

- install this file at `/usr/local/bin/odile-update` (mode 0755) and put the
  published key at `/etc/odile/odile-signing-key.pub` (0644);
- fetch `https://odile.fyi/release.json`; HQ already serves the directory from
  the deployed tree (§5), so this is a key and a URL, not a new route;
- cut the release for the **tenant image's** kernel, not HQ's; `--boot-kernel`
  is required for that reason;
- install the timer only if the user consents, and record the answer in the
  install transcript;
- after the first update, run `manifest.py build --root / --user odile` and
  keep the result as the machine's own record (the release manifest is the
  release's record; §10).

## 10. Boundaries and known gates

- **The boot chain is pinned.** A release names one kernel release. Kernel,
  initramfs, cmdline and OS-release changes are rebuild-and-restore; the update
  refuses them with exit 5 rather than half-applying.
- **A Hermes commit change is narrow by design.** The checkout must already
  carry the commit, be clean, and the release's `uv.lock`, its JS workspace
  lock (`package-lock.json` or, on the pnpm workspaces, `pnpm-lock.yaml`) and
  installed Python pins must equal the machine's. A release that moves the
  environment is a reinstall. A commit change also needs a `webapp` artifact;
  the update does not build on the tenant (a failed build mid-update would serve
  neither version). `2026.11.28-1` is the first commit-moving cut with no
  `webapp` artifact — no checkout of the branch carries the 16 MB bundle — so it
  is install-only: `apply` on a tenant whose Webapp build differs refuses with
  `the release changes the Webapp bundle but carries no webapp artifact`
  (exit 4), and moving a live tenant to it is a re-image (install.md §12.6).
- **The release manifest is cut on HQ** (`mode: scratch`, `packages.source:
  probe`). Those two fields, and `packages.os`, are the release's provenance,
  not the tenant's dpkg. The machine's own record is `manifest.py build` on the
  tenant; ODL-214 §8 defines which fields to compare.
- **A skill the release drops is left in place.** The update replaces the
  skills the release names and reports how many installed skills it did not
  touch. Pruning is a later decision, not a surprise.
- **One snapshot.** Rollback is one step. Two failed applies in a row keep the
  latest snapshot, which is the state before the latest apply.
- **`audit_sha256` is null** until ODL-208 installs the handoff audit; a
  release does not carry that artifact yet, and an unknown artifact name is
  refused.
- **The public key is served** at `https://odile.fyi/odile-signing-key.pub`
  (measured 200 from HQ); the key the update *uses* is the recovery kit's copy,
  installed locally at `/etc/odile/odile-signing-key.pub`.
- **The installed installer's name differs by mode.** A tenant resolves
  `/usr/local/bin/odile-install.sh` first (CLAIMS.md §4.6); a scratch root
  resolves `bootstrap/odile_install.py`. The release names the artifact, not
  the destination.
- **`backup_sha256` is a release fact, not a post-check.** `apply` never writes
  the tenant backup program, so a machine whose `/usr/local/lib/odile/backup.py`
  drifted from the row is a warning on `check`/`apply`, not exit 6 and not a
  rollback (§6). The gate is on the other side: `release` refuses to cut a
  manifest whose row is not the pin of the installer the bundle ships, so a
  published bundle cannot name one program and carry an installer that writes
  another.

## 11. The self-test

`./update/odile_update.py self-test` builds a machine, a candidate root, a
signed release and a rollback in one temporary directory. Forty-two checks:
the canonical round trip and a cross-check against `scripts/manifest.py`'s
canonicaliser and hasher; the tenant backup program's row (the fixture root's
program is the hash the manifest records, a manifest without the row still
validates, and a malformed row is refused); the machine's program against the
release row (a machine at the row reports no drift, a drifted one is named with
both hashes); a release that plans, applies,
verifies and rolls back; a second apply that writes nothing; a rollback that
moved the Hermes commit or the Webapp bundle restarts `odile-agent`, a rollback
that moved only the installer or the skills restarts nothing, and a no-op
rollback restarts nothing; a dry run of an older release is refused with exit 5
and `--allow-downgrade` still prints the plan; two post-check tampering cases; a
changed release, a changed manifest under a re-signed release, a changed
artifact, another kernel, a commit the checkout lacks, and two schema refusals.
The ordering rule is two of its legs: a later id with an earlier stamp is not a
downgrade (the measured `2026.12.09-1` over `2026.12.07-2` pair), and an earlier
id is a downgrade whatever its stamp. It prints `self-test: 44/44 passed` and
exits 0. `make check` compiles the file
but does not run this self-test; the installer's `--self-test` is a gate step
([`install.md`](install.md) §7), this one is not.

## 12. Evidence

The commands and output above were run in the card's worktree,
`<checkout>/.worktrees/t_2c30a476`, on 2026-11-08. The raw transcript is
`/root/.hermes/profiles/builder/cache/scratch/odl219-evidence/transcript.log`
(the script that writes it is `run_evidence.sh` beside it); the release
directory, the five tampered variants, the manifests and the served copies are
in the same directory. The machine is `/var/tmp/odl219-a`; the release was
served by `python3 -m http.server 9180` from that directory.

The 2026-11-20 transcripts in §5 and §6 are a later run: the machine is
`/var/tmp/odile-t_f6dd9b65/state/machine`, a root built from `_self_test_root`
with the committed installer and `scripts/backup.py` copied in, the release is
`/var/tmp/odile-t_f6dd9b65/bundle` signed with the HQ release key, and it was
served by `python3 -m http.server 9271` from that directory.
`tests/test_update_release.py` drives the same two states through the real
command line (refused cut, reported drift) and `self-test` holds the pure
functions.

| DoD line | Observed |
|---|---|
| a signed update applies in a scratch root | `apply --yes` exit 0; the machine rebuilds the release manifest `44f3a943…` byte for byte (`cmp v2.json after-apply.json` → identical) |
| a tampered manifest is refused | manifest bytes changed and the release re-signed to name them → `signature … is not valid for this key`, exit 3; the tree still rebuilds `34ee40a7…` |
| rollback restores the previous version | `rollback --yes` exit 0; the machine rebuilds `34ee40a7…` byte for byte (`cmp v1.json after-rollback.json` → identical); a second rollback says `same` |
| no operator SSH; the guest initiates | the guest ran every command; the release server's log shows the guest's GETs; no inbound connection to the machine |

The transcript was made at commit `761e25e` (the branch's first commit); later
commits on the branch only change this page. `make check` on the branch: 522
tests OK (skipped=1), meter 12 OK, claims lint 14 files/14 phrases, brand lint
11 surfaces/17 colours; `self-test: 32/32 passed`.

### The live route

The follow-up card (`t_7963fa74`) put release `2026.11.08-2` in the deployed
tree at commit `657ef3f`, byte for byte against this card's evidence directory,
and measured the route over TLS:

```sh
$ curl -sS -D- https://odile.fyi/release.json
HTTP/2 200
cache-control: no-store
content-type: application/json
content-length: 904

$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    meter.py odile_install.py skills.tar.gz; do
    curl -sS -o "/tmp/served/$f" "https://odile.fyi/$f"
    cmp "/tmp/served/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical meter.py
identical odile_install.py
identical skills.tar.gz

$ ./update/odile_update.py check --root /var/tmp/odl219-a --user odl214b \
    --release-url https://odile.fyi/release.json
release      2026.11.08-2 (generated 2026-11-08T15:10:00Z)
notes        meter 0.1.1; the obsidian skill names the signed release
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 45 skills · hermes 2bd378ed1b8d · meter dd3fbfdce4eb · installer a666f7c85631
plan         meter     replace   3db4effbfe8c → dd3fbfdce4eb
plan         skills    replace   1 changed, 0 added, 0 left in place
plan         records   write     manifest.json and release.json
available    unrecorded → 2026.11.08-2
                                                      # exit 0
```

The deploy left the waitlist surfaces untouched (`/`, `/faq`, `/verify`,
`/attestation`, `/odile-signing-key.pub` all 200); `/release`, `/release/`,
`/release/meter.py`, `/app.py` and `/release.json/` are 404. The response body
is the file itself, and `make check` stayed green: 556 tests OK (skipped=1),
meter 12 OK, claims 14 files/14 phrases, brand 11 surfaces/17 colours.

### The follow-up: a rollback restarts the agent; a dry run refuses an older release

Two tenant-side gaps the scratch run could not see were closed by the follow-up
card on branch `odl/ODL-219-followup`. A rollback after an apply that moved the
Hermes commit or the Webapp bundle restored the files but restarted only
`odile-meter`, leaving `odile-agent` running the release it had just rolled away
from; and `apply --dry-run` printed a plan for an older release and exited 0,
while `check` and `apply` refused it with exit 5.

The evidence was run on 2026-11-09 against `/var/tmp/odl219-verify`, a copy of
`/var/tmp/odl219-a` that rebuilds `34ee40a7…`, with the evidence release
directory served on loopback: `R=/var/tmp/odl219-verify`,
`U=http://127.0.0.1:9319` from `python3 -m http.server 9319` in
`/root/.hermes/profiles/builder/cache/scratch/odl219-evidence`. The probe
`/root/.hermes/profiles/builder/cache/scratch/odl219fu-evidence/restart_probe.py`
replaces `restart_units` with a recorder, because a scratch root only prints
the scratch line; everything else is the real module.

```sh
$ ./update/odile_update.py apply --yes --root "$R" --user odl214b \
    --release-url "$U/good/release.json"          # exit 0; machine at 2026.11.08-2

$ ./update/odile_update.py apply --dry-run --root "$R" --user odl214b \
    --release-url "$U/old-release/release.json"
error: release 2026.11.08-1 (2026-11-08T14:00:00Z) is older than the installed 2026.11.08-2 (2026-11-08T15:10:00Z); pass --allow-downgrade to apply
                                                      # exit 5
$ ./scripts/manifest.py build --root "$R" \
    --generated-at 2026-11-08T15:10:00Z --out after-dryrun.json
manifest     after-dryrun.json (sha256 44f3a943…, …)  # the dry run wrote nothing

$ git -C "$R/home/odl214b/.hermes/hermes-agent" checkout --detach 9d1f128176
    # stand in for the release that moved Hermes: the snapshot records 2bd378ed
$ /usr/bin/python3 restart_probe.py
restart_units  ['odile-meter', 'odile-agent']
changed        True
$ /usr/bin/python3 restart_probe.py                # a second, no-op rollback
changed        False
units          []
$ ./scripts/manifest.py build --root "$R" \
    --generated-at 2026-11-08T15:00:00Z --out after-rollback.json
manifest     after-rollback.json (sha256 34ee40a7…, …)
$ cmp v1.json after-rollback.json && echo identical
identical
```

The probe records the units instead of starting them; on a tenant the same list
reaches `systemctl restart`, so a failed restart fails the update and the
rollback restarts the restored units rather than leaving one on the new bytes.
The self-test covers the Webapp-bundle half of the same rule: it snapshots the
bundle, replaces `hermes-build.json`, and asserts that the restore asks for
`odile-agent` and puts the bytes back. `make check` on the branch: 604 tests OK
(skipped=1), meter 20 OK, claims lint 15 files/14 phrases, brand lint 11
surfaces/17 colours; `self-test: 38/38 passed`.

### The rebuilt release: the download is the signed installer

ODL-332's run (`docs/runbooks/install.md` §12.4) found the published bundle
stale: the release served for `odile_install.py` was `a666f7c8…`, the ODL-203
head, while `installer/odile_install.py.sig` verifies only `8ca566d1…`, and
the bundle carried no `.sig` beside the installer. On 2026-11-09 the bundle was
rebuilt as **`2026.11.09-1`** from a root the current installer made and the
release was cut from it. **No installer was re-signed**: the artifact is the
committed pair, the signature travelled beside it (§3), and the manifest was
rebuilt against the same root.

The root is `/var/tmp/odile-sim-399`, an existing scratch install converged by
the signed installer, then re-run to prove the idempotent path. The label row
that run printed has been re-cut since (t_fe2aee5c, 2026-11-23), so the same
second run on the current cut's own scratch root is recorded here — the shape is
unchanged and the row now names the file that asserts it:

```sh
$ sudo -u odiletest -H env HOME=/var/tmp/odile-sim/home/odiletest \
    /usr/bin/python3 /var/tmp/odile-sim/bootstrap/odile_install.py \
    --root /var/tmp/odile-sim --user odiletest --port 9140 \
    --public-url http://odile-sim.test:9140 --seed-url http://127.0.0.1:8082/seed \
    --recovery-kit …/recovery-kit.json --signin-password … --backup-password … \
    --i-have-copied-it --no-tmux
odile installer 0.1.0 — simulation · sha256 48d5b48a…
             user odiletest · webapp 127.0.0.1:9140
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature    OK (sha256 48d5b48ade2ca4b7ec94208a61ad4aec3c6bab68658a031ad21b3b7630197b20)
same         /var/tmp/odile-sim/usr/local/bin/odile-install.sh
skip         boot check (simulation)
…
same         Hermes install /var/tmp/odile-sim/home/odiletest/.hermes/hermes-agent
             Hermes Agent v0.23.0 (2026.9.24) · stable · local 2bd378ed1b8d
…
== smoke
ok   GET / without a session -> 302 to /login: 302
ok   GET /api/sessions without a session -> 401: 401
ok   POST /auth/password-login, wrong password -> 401: 401
ok   POST /auth/password-login, the Odile password -> 200: 200
ok   the sign-in sets four session cookies (__Host- over HTTPS, bare over HTTP): 4 cookie(s), 0 __Host-
ok   GET / with the session cookie -> 200 Webapp shell: 200 shell=True
ok   GET /api/sessions with the session cookie -> 200: 200
ok   the gate is 302/401/200 (deploy/demo-host/check_demo_host.sh shape): 302/401/200
same         chat/shell/file/cron smoke recorded at 2026-11-23T00:38:25Z
same         /var/tmp/odile-sim/etc/odile/recovery.txt (backup password, certificate placeholder)
confirm      recovery file copied off the machine (--i-have-copied-it)
elapsed      0m 1s
tenant: same
```

```sh
$ ./scripts/manifest.py build --root /var/tmp/odile-sim-399 --user odiletest399 \
    --installer /var/tmp/odile-sim-399/bootstrap/odile_install.py \
    --generated-at 2026-11-09T21:50:00Z --out /root/.hermes/profiles/builder/cache/scratch/odl332-manifest.json
manifest     … (sha256 c3bb40b1a750…, 47 skills, 9 packages, audit null)
$ ./update/odile_update.py release --root /var/tmp/odile-sim-399 --user odiletest399 \
    --manifest …/odl332-manifest.json --release 2026.11.09-1 --boot-kernel "$(uname -r)" \
    --generated-at 2026-11-09T21:50:00Z --out-dir release \
    --key /root/.odile/installer-signing.pem --notes "the signed installer (8ca566d1) and meter (a4aab3cf) the tenant runs; the bundle carries the installer's signature and the published key"
artifact     meter     meter.py (44642 bytes, sha256 a4aab3cf198e…)
artifact     installer odile_install.py (285071 bytes, sha256 8ca566d16ddf…)
artifact     skills    skills.tar.gz (844098 bytes, sha256 1aa08b45fb4d…)
release      release/release.json (release 2026.11.09-1, manifest sha256 c3bb40b1a750…)
sign         release/manifest.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
sign         release/release.json.sig (key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ install -m 644 installer/odile_install.py.sig release/odile_install.py.sig
$ install -m 644 installer/odile-signing-key.pub release/odile-signing-key.pub
```

Those two `install` lines were the manual step §5 used to describe. Since the
cutter writes the pair itself, re-cutting this root at the same
`--generated-at` reproduces the published directory — both copies included —
with no manual step; §5 carries the command and the two `copy` lines.

Published by `./scripts/deploy.sh` from the branch, then measured over TLS:

```sh
$ curl -s https://odile.fyi/odile_install.py | sha256sum
8ca566d16ddfa0ca7d8f08c516cd955d8db02b10a32245702757fb1be4337bbe  -
$ sha256sum installer/odile_install.py
8ca566d16ddfa0ca7d8f08c516cd955d8db02b10a32245702757fb1be4337bbe  installer/odile_install.py

$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    curl -sS -o "/tmp/served/$f" "https://odile.fyi/$f"
    cmp "/tmp/served/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz

$ cd /tmp/served && python3 odile_install.py --verify-signature --pubkey odile-signing-key.pub
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: OK (sha256 8ca566d16ddfa0ca7d8f08c516cd955d8db02b10a32245702757fb1be4337bbe)
                                                      # exit 0 — the ritual's step 1, from the bundle alone

$ ./scripts/manifest.py verify --manifest /tmp/served/release.json \
    --signature /tmp/served/release.json.sig --pubkey /tmp/served/odile-signing-key.pub
signature: OK (sha256 22e1c6ade897…, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ ./scripts/manifest.py verify --manifest /tmp/served/manifest.json \
    --signature /tmp/served/manifest.json.sig --pubkey /tmp/served/odile-signing-key.pub
signature: OK (sha256 c3bb40b1a750ef63a4d290c0756a2231329e6b150cc99c1d0e1d707f96559a8f, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
manifest     schema 1 · 47 skills · hermes 2bd378ed1b8d · deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated
```

The guest's own client agrees: `check` against the live URL verifies both
signatures, finds `boot.kernel 6.12.115+deb13.1-amd64` matching, and plans
only the records write on the root the release was cut from (`unrecorded →
2026.11.09-1`, exit 0). `/release`, `/release/`, `/release/odile_install.py.sig`
and `/app.py` stay 404: the nine names are a map, not a directory. The
waitlist surfaces were unchanged (`/`, `/faq`, `/verify`, `/attestation`,
`/odile-signing-key.pub`, `/health` all 200) and `make check` is green from a
clean clone.

### The re-cut that carries `odile-recipes` (2026-11-11)

`2026.11.09-1` was cut from a root made before ODL-234 embedded
`odile-recipes`, so the published tarball had no such skill. §5 records the
re-cut; this is the served result of **`2026.11.11-1`**, published by
`./scripts/deploy.sh` from the branch and measured over TLS immediately after the
deploy:

```sh
$ curl -sS -D- https://odile.fyi/release.json
HTTP/2 200
cache-control: no-store
content-type: application/json
content-length: 999

$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    curl -sS -o "/tmp/served/$f" "https://odile.fyi/$f"
    cmp "/tmp/served/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz

$ curl -s https://odile.fyi/odile_install.py | sha256sum
78fc0a319546e83492d15d4fd3785dd9630ce43e68392958a6fcdceb418145af  -
$ curl -s https://odile.fyi/manifest.json | sha256sum
0b846c021874fc9974d15e040f228907dd9e03aaeed9d4dc7cd3e1630f282e6f  -
$ curl -s https://odile.fyi/release.json | sha256sum
649e7d4494de8416e3779b016c6e3af058ccb4fff1a06aa6b48953c23598e0ac  -
$ curl -s https://odile.fyi/skills.tar.gz | sha256sum
30e7c1d315b7b89855f21a82b5836fb8cdee8b674394e6283bcdb9877a1e0e48  -
$ curl -s https://odile.fyi/skills.tar.gz | tar -tzf - | grep odile-recipes
odile-recipes/SKILL.md

$ cd /tmp/served && python3 odile_install.py --verify-signature --pubkey odile-signing-key.pub
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: OK (sha256 78fc0a319546e83492d15d4fd3785dd9630ce43e68392958a6fcdceb418145af)

$ ./scripts/manifest.py verify --manifest /tmp/served/release.json \
    --signature /tmp/served/release.json.sig --pubkey /tmp/served/odile-signing-key.pub
signature: OK (sha256 649e7d4494de…, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ ./scripts/manifest.py verify --manifest /tmp/served/manifest.json \
    --signature /tmp/served/manifest.json.sig --pubkey /tmp/served/odile-signing-key.pub
signature: OK (sha256 0b846c021874fc9974d15e040f228907dd9e03aaeed9d4dc7cd3e1630f282e6f, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
manifest     schema 1 · 48 skills · hermes 2bd378ed1b8d · deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated

$ ./update/odile_update.py check --root /var/tmp/odile-093a49b5-cand --user odiletest093c \
    --release-url https://odile.fyi/release.json --pubkey release/odile-signing-key.pub
release      2026.11.11-1 (generated 2026-11-11T07:05:00Z)
notes        the signed installer (78fc0a31) and meter (a4aab3cf) the tenant runs; the bundle carries the installer's signature, the published key and odile-recipes
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 48 skills · hermes 2bd378ed1b8d · meter a4aab3cf198e · installer 78fc0a319546
plan         records   write     manifest.json and release.json
available    unrecorded → 2026.11.11-1
                                                      # exit 0
```

`/release`, `/release/`, `/release/meter.py`, `/release.json/` and `/app.py` are
404; `/`, `/faq`, `/verify`, `/attestation`, `/odile-signing-key.pub` and
`/health` are 200. The deploy also carried `main`'s 2026-11-11 tree into
`/opt/odile` (`web/first-visit.html`, the `/verify` re-cut, the tenant
template), which is what `./scripts/deploy.sh` from a branch off `main` publishes. A
later deploy from `main` replaces `/opt/odile/release` with `main`'s older
release directory, so re-measure this block before trusting it.

### The self-copy installer, published (2026-11-11)

The `2026.11.11-2` cut in §5 was published by `./scripts/deploy.sh` from the branch
that carries it (`main` after the ODL-332 follow-up merge carries the same
`release/`), and measured over TLS immediately after the deploy:

```sh
$ curl -sS -D- https://odile.fyi/release.json
HTTP/2 200 
alt-svc: h3=":443"; ma=2592000
cache-control: no-store
content-security-policy: default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; font-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'
content-type: application/json
date: Wed, 11 Nov 2026 10:52:13 GMT
permissions-policy: camera=(), microphone=(), geolocation=(), interest-cohort=()
referrer-policy: no-referrer
server: odile
strict-transport-security: max-age=31536000; includeSubDomains
x-content-type-options: nosniff
x-frame-options: DENY
content-length: 1109
```

```sh
$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    curl -sS -o "/var/tmp/odile-332-publish/served/$f" "https://odile.fyi/$f"
    cmp "/var/tmp/odile-332-publish/served/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz
```

```sh
$ curl -s https://odile.fyi/odile_install.py | sha256sum
04b3993b211dfe0d2a7c40fd50206f5032e8afd148022604abf934237b891277  -
$ curl -s https://odile.fyi/manifest.json | sha256sum
b2f4fb884cc79e2391f466690f1095de5a8db9b8ce1a7ab84107cbf7a705465f  -
$ curl -s https://odile.fyi/release.json | sha256sum
b60d36e7ff030ae896f1ef31d210597ef0d8276e6a421f5f43588970d50c316d  -
$ curl -s https://odile.fyi/skills.tar.gz | sha256sum
30e7c1d315b7b89855f21a82b5836fb8cdee8b674394e6283bcdb9877a1e0e48  -
$ curl -s https://odile.fyi/skills.tar.gz | tar -tzf - | grep odile-recipes
odile-recipes/SKILL.md

$ cd /var/tmp/odile-332-publish/served && python3 odile_install.py --verify-signature --pubkey odile-signing-key.pub
signing key  sha256 13e8c2aee8263f550033448c8193a82b89498f533f52943e09c14d22e5b036e2 · SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8
signature: OK (sha256 04b3993b211dfe0d2a7c40fd50206f5032e8afd148022604abf934237b891277)

$ ./scripts/manifest.py verify --manifest /var/tmp/odile-332-publish/served/release.json \
    --signature /var/tmp/odile-332-publish/served/release.json.sig \
    --pubkey /var/tmp/odile-332-publish/served/odile-signing-key.pub
signature: OK (sha256 b60d36e7ff030ae896f1ef31d210597ef0d8276e6a421f5f43588970d50c316d, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ ./scripts/manifest.py verify --manifest /var/tmp/odile-332-publish/served/manifest.json \
    --signature /var/tmp/odile-332-publish/served/manifest.json.sig \
    --pubkey /var/tmp/odile-332-publish/served/odile-signing-key.pub
signature: OK (sha256 b2f4fb884cc79e2391f466690f1095de5a8db9b8ce1a7ab84107cbf7a705465f, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
manifest     schema 1 · 48 skills · hermes 2bd378ed1b8d · deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated

$ ./update/odile_update.py check --root /var/tmp/odile-332-cand --user odiletest332 \
    --release-url https://odile.fyi/release.json --pubkey release/odile-signing-key.pub
release      2026.11.11-2 (generated 2026-11-11T09:55:00Z)
notes        the self-copy installer (04b3993b) and meter (a4aab3cf) the tenant runs; /usr/local/bin/odile-install.sh is written by the install itself, so CLAIMS 4.6 hashes a file that exists; the bundle carries the installer's signature, the published key and odile-recipes
signature    OK (release.json and manifest.json; key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
boot         kernel 6.12.115+deb13.1-amd64 matches this machine
manifest     schema 1 · 48 skills · hermes 2bd378ed1b8d · meter a4aab3cf198e · installer 04b3993b211d
plan         records   write     manifest.json and release.json
available    unrecorded → 2026.11.11-2
                                                      # exit 0
```

The guest client accepts the live release and plans only the records write on
the root the release was cut from. `/release`, `/release/`,
`/release/meter.py`, `/release.json/` and `/app.py` are 404; `/`, `/faq`,
`/verify`, `/attestation`, `/odile-signing-key.pub` and `/health` are 200. The
installer the tenant copies is the published one: on that root
`sha256sum /var/tmp/odile-332-cand/usr/local/bin/odile-install.sh` is
`04b3993b…`, the manifest's `installer_sha256` (`install.md` §12.4). Because
`main` already carries `2026.11.11-2`, a later `./scripts/deploy.sh` from `main`
re-publishes the same bytes rather than reverting them; a new installer edit
still makes this block stale and needs the §5 cut again.

### The manifest placement, published (2026-11-11)

The `2026.11.11-4` cut in §5 was published by `./scripts/deploy.sh` from the branch
that carries it, and measured over TLS immediately after the deploy:

```sh
$ curl -s https://odile.fyi/release.json | python3 -c 'import json,sys; d=json.load(sys.stdin); print("release", d["release"]); print("installer", d["artifacts"]["installer"])'
release 2026.11.11-4
installer {'sha256': 'ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b', 'size': 552849, 'url': 'odile_install.py'}

$ for f in release.json release.json.sig manifest.json manifest.json.sig \
    odile_install.py odile_install.py.sig odile-signing-key.pub meter.py skills.tar.gz; do
    curl -fsS -o "/var/tmp/odile-472-served/$f" "https://odile.fyi/$f"
    cmp "/var/tmp/odile-472-served/$f" "release/$f" && echo "identical $f"
  done
identical release.json
identical release.json.sig
identical manifest.json
identical manifest.json.sig
identical odile_install.py
identical odile_install.py.sig
identical odile-signing-key.pub
identical meter.py
identical skills.tar.gz

$ curl -s https://odile.fyi/odile_install.py | sha256sum
ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b  -
$ curl -s https://odile.fyi/manifest.json | sha256sum
568a0a40d79350ffc2eec898509b8baafd397c41107df1b486396479e2ef63cd  -
$ ./scripts/manifest.py verify --manifest /var/tmp/odile-472-served/release.json \
    --signature /var/tmp/odile-472-served/release.json.sig \
    --pubkey /var/tmp/odile-472-served/odile-signing-key.pub
signature: OK (sha256 f791ecc77a6c4194358c2b99e45ac2eb2f323d00be3ac6c604658005b7caf3c1, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
$ ./scripts/manifest.py verify --manifest /var/tmp/odile-472-served/manifest.json \
    --signature /var/tmp/odile-472-served/manifest.json.sig \
    --pubkey /var/tmp/odile-472-served/odile-signing-key.pub
signature: OK (sha256 568a0a40d79350ffc2eec898509b8baafd397c41107df1b486396479e2ef63cd, key SHA256:ZyFEbkw2oetDml63XaHTix0kUrR2kAVGZaaeDAHvXu8)
manifest     schema 1 · 48 skills · hermes 2bd378ed1b8d · deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated
$ cd /var/tmp/odile-472-served && python3 odile_install.py --verify-signature --pubkey odile-signing-key.pub
signature: OK (sha256 ad04d570217f1c7e59870b6d533403fab1ee24335e8eca04c27f32952742b05b)
```

The tenant half — `/usr/local/bin/odile-install.sh` byte-identical to the
bundle, the signed pair at `/etc/odile/manifest.json`, and `/manifest`
answering those bytes while a tampered pair answers nothing — is proved on the
bench image (`deploy/image/FIRSTBOOT.md` §5: `installed`, `same`, and
`fail-closed: manifest signature does not verify` with the port closed) and on
a real tenant by ODL-332. `main` carries `2026.11.11-4` after this branch
merges, so a later `./scripts/deploy.sh` from `main` re-publishes the same bytes; a new
installer edit still makes this block stale and needs the §5 cut again.

The deploy above was re-run twice: a concurrent branch's `./scripts/deploy.sh` from
`main` (which still carried `2026.11.11-2`) reverted `/opt/odile/release` to
the older directory minutes after the first publish, and again after the
roadmap merge. The numbers here are the fresh download after the final deploy
from this branch rebased on the roadmap head (`db104cf`, 2026-11-11T13:06:30Z),
which carries both `/roadmap` and this release. Until this branch merges, a
deploy from a `main` that predates it reverts the bundle again; measure after
the merge before trusting the URL.
