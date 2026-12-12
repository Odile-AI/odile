# The demo's `NoNewPrivileges` posture — Security's verdict

**Card:** t_40c0f658 · **Date:** 2026-12-10 · **Seat:** Security
**Machine under audit:** `demo.odile.fyi` — the tenant `odl-7971a8` (its
Servury id is the HQ-only value in `/root/.odile/demo-servury-server-id`) ·
**Base:** `main` at commit `59fdde2d` (rebased onto it on 2026-12-11, docs-only +
one `leak-allow.tsv` row), worktree `wt/t_40c0f658` (this branch carries the
three docs below plus that one allowlist row, and nothing else)
**Supersedes:** the 2026-12-08 stop-gap that hand-set `NoNewPrivileges=true` on
the machine's `odile-agent.service` (named as this seat's response in
`docs/runbooks/demo-public.md` §11, recorded by no verdict until now).

**One sentence.** The demo's final posture is the installer's shipped unit with
`NoNewPrivileges=no`: Savio's 2026-12-09 option A keeps `tenant`'s NOPASSWD
sudo and declares the demo secret-free (t_2893ebd0), the product needs sudo
inside the agent's own terminal (D12), and the flag cannot be narrowed to the
Webapp's `shell.exec` — so `yes` breaks the accepted access model without
changing it, and the installer's unit is the only posture consistent with both.

## Verdict, per claim

| # | Claim | Verdict | Evidence | Smallest change that would clear a block |
|---|---|---|---|---|
| N1 | The demo's unit is the installer's shipped unit, byte for byte | **pass** | the live `/etc/systemd/system/odile-agent.service` (1109 B) is identical to `AGENT_UNIT_TEMPLATE` rendered for this machine: both sha256 `b588509fe6003d1061b5ed324a5e744ac9593a03a7096e73cf1d30621f976275` (§8) | — |
| N2 | The shipped unit sets no `NoNewPrivileges`, and neither does the live unit | **pass** | `systemctl show odile-agent -p NoNewPrivileges` → `no` at 21:02:38Z (the machine's own journal); the unit's only non-comment hardening is `PrivateTmp=true`; the template's header states the drop and the installer's own self-check asserts it (`installer/odile_install.py:20110`, "the agent unit deliberately drops NoNewPrivileges") | — |
| N3 | `tenant` keeps `(ALL) NOPASSWD: ALL` | **pass** | `sudo -n -l` → `(ALL) NOPASSWD: ALL`; `sudo -n cat /etc/sudoers.d/odile` → `tenant ALL=(ALL) NOPASSWD:ALL` (§8) | — |
| N4 | With the flag set, a `sudo` through the Webapp's `shell.exec` fails with the kernel sentence; with it off, the same judge is root; the serial console works either way | **pass** | measured 2026-12-10 on the judge path: 21:14Z with a sibling card's temporary drop-in (t_01b6dfce) → `tenant`, the sentence, code 1; 21:26Z after its removal → `sudo -n id -un` = `root`, code 0; serial `sudo -n true` → 0 throughout; `setpriv --no-new-privs sudo -n true` → the same sentence, `NoNewPrivs: 1` (§8) | — |
| N5 | The flag applies to the unit's whole process tree — the agent's own terminal included — and cannot be scoped to `shell.exec` | **pass** | `gateway/session_shell.py::_run` runs `subprocess.run(command, shell=True, …)` in the gateway process; a child of an NNP process inherits the bit (measured); Hermes's only per-session backend hook, `TERMINAL_ENV`, is refused by `shell.exec` when non-local (`unsupported_terminal_backend`) (§3) | — |
| N6 | D12 still needs sudo in the agent's own terminal, so the flag cannot simply stay | **pass** | `docs/MVP-V0.1.md` §12 D12 ("Agent has sudo inside its VM"); the unit header says the flag "would make `sudo apt install` inside the agent's terminal fail"; the installer's own morning-brief job ends `sudo -n /usr/bin/python3 ~/.hermes/scripts/send_brief.py` (`installer/odile_install.py:12631-12634`) and runs inside that tree | — |
| N7 | The demo holds no other tenant's secret and no shared fallback key | **pass** | the machine's key is `sk-6ab…` (§8); the HQ seed fallback is `sk-006…` (`docs/security/VERDICT-demo-root-2026-12-09.md` row 4; re-read at HQ, §8); `seed.json` carries the fleet placeholder `odile-relay-pending-ODL-232`, not a secret (F5 of the 2026-12-09 verdict, re-confirmed) | — |
| N8 | What a visitor reads with root, and what it reads without root, is what §4 lists | **pass** | measured at 21:05–21:16Z (§4, §8): root reads the six machine secrets; **any** judge reads the demo's live inference key and the dashboard session secret from `~/.hermes/.env` (0600 `tenant:tenant`) with no sudo at all | — |
| N9 | One LUKS keyslot; no operator key in the measured command line | **pass** | `/dev/sda3` is `crypto_LUKS`; `luksDump` lists one keyslot (`2: luks2`), no tokens; `/proc/cmdline` carries the throwaway public boot key (`bb.key`) and the spent single-use seed token, no operator key | — |
| N10 | `/attestation` answers with the machine's own measured boot | **pass** | `./odile-verify https://demo.odile.fyi` → every row PASS (VCEK from AMD KDS, chain, signature, policy `0x30000`, report v5, release `2026.11.2` pinned); measurement `83bd3fce…` equals the `measurement` in the machine's `/etc/odile/tenant-image.pin` (§8) | — |
| N11 | No public sentence changes; the claims lint is clean | **pass** | `./tools/claims_lint.py` → `OK (28 file(s), 13 forbidden phrases)`; this card edits a runbook and two verdict notes, no page, email or installer copy; the demo rows it restates are `docs/CLAIMS.md` §1 *The demo machine* | — |

No claim blocks. The one line this card escalates is in §9.

## 1. The question, and the two answers the machine gave in three days

- **2026-12-08.** After the published `judge` login was found to hold root
  (`docs/security/VERDICT-demo-root-2026-12-09.md`), the machine's unit was
  hand-set to `NoNewPrivileges=true`. Inside that unit the tenant's NOPASSWD
  sudo stops working (`sudo: The "no new privileges" flag is set…`), which broke
  `deploy_demo_public.py` and `check_demo_public.py` on 2026-12-10 (t_e295e9b1).
- **2026-12-10T09:46Z.** A sibling card rewrote the unit to the installer's
  shipped copy, which keeps no `NoNewPrivileges`; today the machine runs that
  copy, byte for byte.

Both postures appear in `docs/runbooks/demo-public.md` §11, and the section
still described the second as the state the machine happened to be found in.
This note replaces that with the posture, and says what the evidence supports.

## 2. The decision

**The demo's final posture is the installer's shipped unit:
`NoNewPrivileges=no`.** Three facts decide it:

1. **The access model is Savio's, and it is already decided.** On 2026-12-09 he
   answered option A on `t_2893ebd0`: keep `(ALL) NOPASSWD: ALL` and declare
   the demo secret-free. `NoNewPrivileges=yes` makes that sudo fail inside the
   only shell the judge has, so it does not implement option A — it suspends it.
   The published judge password is the demo's access control; the flag was never
   it.
2. **The product needs the sudo the flag removes.** D12 ("Agent has sudo inside
   its VM") is why the shipped unit keeps the flag off, and the installer's own
   self-check asserts the unit drops it. A tenant's morning brief ends in
   `sudo -n /usr/bin/python3 ~/.hermes/scripts/send_brief.py`, run inside the
   gateway's tree; under `NoNewPrivileges=yes` that job can never send. The demo
   exists to show the shipped stack (D24), so a demo-only flag would make the
   demo prove something the product does not ship.
3. **The flag cannot be narrowed, so the choice is per-unit.** `NoNewPrivileges`
   is a process attribute inherited by every child; `shell.exec` and the agent's
   own terminal are children of the same gateway (§3). There is no drop-in, no
   Hermes setting and no second-unit split that gives the Webapp shell the bit
   and the agent's terminal sudo, short of a code change in Hermes or the
   installer.

The machine already runs this posture, so the decision changes no unit and needs
no reboot. Savio's one line is requested in §9 because the residual risk is his
by `docs/AGENT-ORG.md` §2.

## 3. The mechanism, measured: the flag is per-process, not per-path

`NoNewPrivileges=` (systemd.exec) sets the no-new-privileges bit on the unit's
main process, and the kernel gives the bit to every child: a process under it
can never gain privileges through `execve()`, which is exactly how a setuid-root
sudo would.

- **`shell.exec` runs inside the gateway.** On the machine's own pinned Hermes
  (commit `2bd378ed…`), `gateway/session_shell.py::_run` calls
  `subprocess.run(command, shell=True, …)` from the gateway process; the
  command is a child of the gateway, so it inherits the unit's bit. The agent's
  terminal tool is another set of children of the same process. One attribute,
  one tree.
- **The only per-session hook refuses.** `shell.exec` reads the session's
  frozen terminal policy and refuses anything but a local backend
  (`unsupported_terminal_backend` when `TERMINAL_ENV` is docker/ssh/…), so a
  sandboxed terminal cannot be used to give the Webapp shell a different NNP
  state.
- **Inheritance measured on this machine, with no unit change.** As `tenant` on
  the serial console (a login session, outside the unit), one second apart:

  ```
  $ sudo -n true                                  → code 0
  $ setpriv --no-new-privs sudo -n true           → code 1, the sentence
  $ setpriv --no-new-privs sh -c 'sudo -n true'   → code 1, the sentence
  $ setpriv --no-new-privs sh -c 'grep NoNewPrivs /proc/self/status'
    NoNewPrivs: 1
  ```

  Same user, same machine, same sudoers rule; only the bit differs. That is the
  whole mechanism: dropping it on one `sudo` is not possible without dropping it
  on everything the gateway spawns.
- **What a selective posture would cost.** Either Hermes spawns the shell
  through a wrapper that sets the bit (`setpriv --no-new-privs`, a code change
  in `session_shell.py` and its tests), or the Webapp shell becomes a second
  service with its own unit (a second gateway and its own sessions), or the
  agent's `apt` moves to a root-owned helper/socket (an installer and packaging
  change). None is a drop-in; none is justified by a secret-free demo whose
  visitors are root by decision.

## 4. What the demo holds today, and who can read it

Measured 2026-12-10 21:02–22:55Z on the machine (modes and sizes; no value is
quoted here). "Judge" is the Webapp `shell.exec` user `tenant` — the account the
published password lands in, no sudo needed.

| Secret | Path | Mode / owner | Root | Judge |
|---|---|---|---|---|
| Restic repository password (605 B) | `/etc/odile/recovery.txt` | 0600 root:root | yes | no |
| Read-write SFTP key for the demo's own backup (432 B) | `/etc/odile/backup-ssh/id_ed25519` | 0600 root:root | yes | no |
| NEAR AI inference key, demo-dedicated `sk-6ab…` (76 B) | `/etc/odile/key.env` | 0600 root:root | yes | no file access — but the same key is in the profile `.env` (next row) |
| The same key + seed fields (939 B) | `/etc/odile/seed.json` | 0600 root:root | yes | no |
| Heartbeat signing key (119 B) | `/etc/odile/heartbeat/heartbeat.key` | 0600 root:root | yes | no |
| Recovery-code hash and first-visit state (576 B) | `/etc/odile/first-visit.json` | 0600 root:root | yes | no |
| Dashboard basic-auth username, scrypt hash, session secret; **the live inference key** | `/home/tenant/.hermes/.env` | 0600 tenant:tenant | yes | **yes** |
| Throwaway boot public key (no private half) | `/root/.ssh/authorized_keys` | 0600 root:root | yes | no |

- **F1 — the inference key is readable without root.** `~/.hermes/.env` carries
  `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=` with the same value as the
  root-only `key.env`, and any judge reads it with `grep` and no sudo
  (measured). It is the demo's own key, `sk-6ab…` (the replacement for
  `sk-fed…`), capped at the provider's per-key `$0.50` limit — lowered from
  `$10` on 2026-12-09
  (`docs/ops/evidence/2026-12-09-demo-key-spend-limit/`) — and the demo row
  already says the shell "can spend against Odile's shared balance. It is not a
  tenant secret." So this is inside option A — but it means one visitor can burn
  the demo's inference cap directly against NEAR and the demo's chat then stops.
  A follow-up card is filed to decide whether the `.env` copy stays
  (`t_ac8e31ef`, P60; not a blocker, and not this card's scope to change).

  **F1 closed 2026-12-11 (t_ac8e31ef).** The profile `.env` no longer carries
  the key: `apply_demo_public.py` writes the installer's own three-key dashboard
  allowlist (0600 `tenant:tenant`, 272 B) and `/etc/odile/key.env` (0600
  `root:root`) is the one store, read by `odile-agent.service` through
  `EnvironmentFile=`. Measured after the deploy and restart, from the judge's
  shell: `grep -c` in `~/.hermes/.env` → `0`, `cat /etc/odile/key.env` →
  `Permission denied`, and a real turn answered on the same key. **The exposure
  is unchanged in kind**: `shell.exec` is a child of the gateway, so the judge's
  own `env` still carries `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` (`env | grep
  -c` → `1`) — the key is no longer on disk twice and the unit's
  `EnvironmentFile=` is now authoritative (a `.env` line would be preferred by
  Hermes's `get_env_prefer_dotenv`, so rotating `key.env` alone would have kept
  spending the old key). The key was **not** rotated by this card; its sha256 is
  unchanged (`1526d366…`), and §6's `$0.50`-cap row still describes the residual.
  A Hermes-side scrub of the shell's inherited environment is a separate change.

  **The scrub question answered 2026-12-12 (t_b981bed1): accept.** The Hermes
  change the follow-up contemplated already exists at the release pin —
  `2026.12.07-2` pins Hermes commit `3b7b27ab`, whose `_is_hermes_internal_secret`
  strips every `HERMES_CUSTOM_*_API_KEY` from `shell.exec`'s child environment —
  and this machine's build (`2bd378ed1b`, release `2026.11.2`) predates the
  rule, so its `env` carries the key. The scrub is still demonstrably running on
  this machine, and it is name-based: of the three
  `HERMES_DASHBOARD_BASIC_AUTH_*` names the same 272-byte profile `.env`
  carries, the one the demo's static blocklist names is dropped (`…_SECRET` →
  `0`) while `…_USERNAME` and `…_PASSWORD_HASH` survive with the file's own
  values (`1` each; the hash equals the `.env` line) — the unit's
  `Environment=` and the gateway's `/proc/<pid>/environ` carry none of the
  three. At the pin the same probe drops the inference key and `…_SECRET` and
  still keeps `…_USERNAME` and `…_PASSWORD_HASH`. The scrub would still leave
  two paths to the same value: `/proc/<gateway>/environ` (same uid `tenant`,
  `kernel.yama.ptrace_scope` = `0`) and `sudo cat /etc/odile/key.env` (the
  judge's `tenant` is `NOPASSWD: ALL`, measured `sudo -n id -un` → `root`; the
  value read through `sudo` hashes equal to the value in `env`). The key is the
  demo's own `sk-6ab…`, and the provider's per-key limit is the ceiling: the
  12:00:00Z usage snapshot reads `spent_nano 412156152` of `500000000`. So a
  child-environment scrub changes which command prints the key, not who may
  read it; the demo's published-password root shell is the boundary, and option
  A keeps it. Decision record:
  `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md`; the demo's
  upgrade to the pin (where `env` is clean of the key) is a builder follow-up,
  and the deck's v3.8 "a judge can no longer read the key" clause is a Product
  Lead correction.
- **Dead copies remain on disk**, as the 2026-12-09 verdict recorded: the old
  SFTP key and heartbeat key as `.pre-20261209` files. The box denies the SFTP
  key, HQ no longer verifies the heartbeat key, and both have no live use.
- **No other tenant's secret.** The demo's key is `sk-6ab…` (read from the
  machine's `.env`, §8) while the HQ seed fallback is `sk-006…` (read at HQ
  from both seed configurations, §8; six characters each), and
  `seed.json` carries the fleet's shared placeholder
  `odile-relay-pending-ODL-232` once — F5 of the 2026-12-09 verdict, unchanged.
  `/etc/sudoers.d/odile` is the only sudoers file besides the stock README.

**The machine's handoff shape** (checked because this is an access card):
`getent passwd` has no `judge` account; the only login-class entries are
`root` and `tenant` (plus the stock `sync`). `judge` is the Webapp basic-auth
user, and its shell runs as `tenant`. Root has no password in use: `passwd -S
root` → `root L …` (locked), `sshd -T` → `passwordauthentication no`,
`permitrootlogin without-password`, `authorizedkeysfile .ssh/authorized_keys
.ssh/authorized_keys2`, `authorizedkeyscommand none`; the only key file is the
one-line throwaway boot key above (`/root/.ssh/authorized_keys`, 111 B), and
`tenant` has no `.ssh` directory. `/dev/sda3` has one LUKS2 keyslot (`2`) and no
tokens. `/proc/cmdline` carries `bb.key=` (the throwaway public key) and
`odile.token=` (the single-use seed token, spent at first boot), no operator
key.

## 5. What `NoNewPrivileges=yes` actually closed — and what it did not

- **It closed the path the 2026-12-08 visitor used:** `sudo -n -l` → root, from
  the published login, with no password. Measured as closed while the flag was
  set (N4).
- **It did not make the demo non-root, and was never asked to.** The judge's
  account *is* `tenant`, which is NOPASSWD sudo by Savio's decision; the flag
  only removed the one binary that exercises it inside the unit. The serial
  getty (`ttyS0`, auto-login `tenant`) sits outside the unit and still runs sudo
  as root — that is the transport our own tools now use, and it is also why the
  flag never was the demo's access boundary.
- **It cost the product's own behaviour:** the agent's `sudo apt install` (D12),
  the morning-brief delivery job, and both demo deploy/check programs. A control
  that breaks the accepted model is a divergence, not a control.

## 6. Residual risk

| Risk | Who accepts | Revisit |
|---|---|---|
| Every visitor is root on the demo through the published password; a root visitor reads the demo's six secrets and can rewrite or delete the demo's own backup | **accepted** — Savio, 2026-12-09, `t_2893ebd0` option A; restated by this verdict | if the demo ever holds a secret that is not its own, or stops being declared secret-free |
| Any judge reads the demo's `$0.50`-capped inference key and can burn the cap out of band — from the inherited `shell.exec` environment (`env`), from `/proc/<gateway>/environ` (same uid, `yama` `0`, no sudo), or with `sudo cat /etc/odile/key.env` (the judge's `tenant` is `NOPASSWD: ALL`, no root password) | Security (this audit), inside option A's "secret-free" (option A: Savio, 2026-12-09, `t_2893ebd0`). `t_ac8e31ef` removed the `.env` copy; `t_b981bed1` measured the three paths and accepted them (`docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md`) | when the demo's inference must survive a hostile visitor — the fix is the access model (no judge root, no key in the gateway's exec environment), not a child-environment scrub |
| Dead `.pre-20261209` key copies remain on disk | Security (this audit, as the 2026-12-09 verdict) | at the next rebuild |
| A test left a `20-no-new-privileges.conf` drop-in and forgot to remove it, so the machine silently carries `yes` | the card that owns the test | every such proof ends with `systemctl show … -p NoNewPrivileges` → `no` and `DropInPaths` naming no NNP drop-in |

## 7. What this supersedes

- **`docs/runbooks/demo-public.md` §11** now names the final posture instead of
  "the state the machine was found in": the installer's unit, `no`, with the
  flag appearing only as a temporary test drop-in.
- **`docs/security/VERDICT-demo-root-2026-12-09.md`** gains a dated amendment
  (§10) recording that the 2026-12-08 flag was a stop-gap, superseded by its
  own §7 option A, and not part of the access model.
- **Nothing else changes.** No unit, no sudoers rule, no page, no claims row.

## 8. Evidence — the commands and their output

Run at HQ in the card's worktree (`wt/t_40c0f658`; the branch was rebased onto
`main` at commit `59fdde2d` on 2026-12-11, docs-only plus the allowlist row,
and no command or output below changed) unless a line names the machine; the
machine lines carry their UTC times.

```
$ ./deploy/demo-host/serial_console.py --run 'sudo -n true; echo plain_sudo=$?; \
    setpriv --no-new-privs sudo -n true; echo nnp_sudo=$?; \
    setpriv --no-new-privs sh -c "sudo -n true"; echo child_nnp_sudo=$?'
plain_sudo=0
nnp_sudo=1
child_nnp_sudo=1
stderr: sudo: The "no new privileges" flag is set, which prevents sudo from running as root.
```

```
$ ./deploy/demo-host/tenant_console.py --user judge --password-file … \
    --run 'id -un; sudo -n true; echo sudo-code=$?'
tenant
sudo-code=1
stderr: sudo: The "no new privileges" flag is set, which prevents sudo from running as root.
session deleted: local-dc41b1aa…            (GET 404 proof in the program)
```

The same probe after the sibling card removed its drop-in — the judge's own
shell is root again, which is option A as decided (2026-12-10 21:26Z):

```
$ ./deploy/demo-host/serial_console.py --run 'ls /etc/systemd/system/odile-agent.service.d/; \
    systemctl show odile-agent -p NoNewPrivileges'
10-odile-webapp-brand.conf
NoNewPrivileges=no
$ ./deploy/demo-host/tenant_console.py --user judge --password-file … \
    --run 'id -un; sudo -n true; echo sudo-code=$?; sudo -n id -un'
tenant
sudo-code=0
root
session deleted: local-fee31346…
```

```
$ ./deploy/demo-host/serial_console.py --run 'systemctl show odile-agent -p NoNewPrivileges; \
    sudo -n -l; sudo -n cat /etc/sudoers.d/odile'
NoNewPrivileges=no
(ALL) NOPASSWD: ALL
tenant ALL=(ALL) NOPASSWD:ALL
stderr: sudo: unable to resolve host odl-7971a8: Name or service not known
        (cosmetic; the machine's hostname does not resolve locally)
```

The unit identity (live unit copied back as base64 and decoded at HQ):

```
$ sha256sum /var/tmp/odile-t_40c0f658-live-unit.service
b588509fe6003d1061b5ed324a5e744ac9593a03a7096e73cf1d30621f976275
# python3: AGENT_UNIT_TEMPLATE.format(...) for this machine, sha256
b588509fe6003d1061b5ed324a5e744ac9593a03a7096e73cf1d30621f976275
# identical: True  (1109 bytes both)
```

What the judge reads with no sudo, and the root-only files:

```
$ ./deploy/demo-host/tenant_console.py --user judge --password-file … --run \
  'id -un; ls -l ~/.hermes/.env; grep -c "^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=" ~/.hermes/.env; \
   sed -n "s/^HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=//p" ~/.hermes/.env | cut -c1-6'
tenant
-rw------- 1 tenant tenant 348 Dec  9 05:46 /home/tenant/.hermes/.env
1
sk-6ab

$ sudo -n stat -c "%a %U:%G %s %n" /etc/odile/recovery.txt /etc/odile/key.env \
    /etc/odile/seed.json /etc/odile/backup-ssh/id_ed25519 /etc/odile/heartbeat/heartbeat.key
600 root:root 605 /etc/odile/recovery.txt
600 root:root  76 /etc/odile/key.env
600 root:root 939 /etc/odile/seed.json
600 root:root 432 /etc/odile/backup-ssh/id_ed25519
600 root:root 119 /etc/odile/heartbeat/heartbeat.key
```

The HQ seed-fallback key's prefix (six characters; no value is quoted). Both
seed configurations carry the fallback — `seed-config.json` and its `.test`
twin:

```
$ /usr/bin/python3 -c 'import json; print(json.load(open("/root/.odile/seed-config.json"))["near_api_key"][:6])'
sk-006
# seed-config.test.json: the same six characters
```

The handoff shape, the keyslot and the command line:

```
$ sudo -n sshd -T | grep -iE '^(passwordauthentication|permitrootlogin|authorizedkeysfile|authorizedkeyscommand) '
permitrootlogin without-password
passwordauthentication no
authorizedkeyscommand none
authorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2
$ sudo -n passwd -S root
root L 2026-11-15 0 99999 7 -1
$ sudo -n wc -l /root/.ssh/authorized_keys; sudo -n cut -c1-40 /root/.ssh/authorized_keys
1 /root/.ssh/authorized_keys
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFXN
$ ls -la /home/tenant/.ssh/
ls: cannot access '/home/tenant/.ssh/': No such file or directory
$ getent passwd | awk -F: '$7 !~ /(nologin|false)$/ {print $1, $7}'; getent passwd | grep -c '^judge:'
root /bin/bash
sync /bin/sync
tenant /bin/bash
0
$ sudo -n cryptsetup luksDump /dev/sda3 | grep -E '^Keyslots|luks2|^Tokens'
Keyslots:
  2: luks2
Tokens:
$ tr '\0' ' ' </proc/cmdline        (bb.key is the throwaway public key; odile.token is spent)
```

The measured boot:

```
$ ./odile-verify https://demo.odile.fyi
vcek        PASS  fetched the report's own VCEK from AMD KDS for chip 8303a3758f02c9f5…
chain       PASS  VCEK -> ASK -> ARK verifies
signature   PASS  ECDSA P-384 over the 672-byte report verifies with the VCEK
policy      PASS  policy 0x30000: SMT allowed, DEBUG clear, migration agent not permitted
report      PASS  version 5, 1184 bytes, VMPL 0, ECDSA P-384 / SHA-384
release     PASS  2026.11.2 is pinned (3 artifacts, vcpu_counts [2, 4, 6])
# measurement 83bd3fce… == /etc/odile/tenant-image.pin's "measurement" (line 42)
```

The claims lint:

```
$ ./tools/claims_lint.py
claims lint: OK (28 file(s), 13 forbidden phrases)
```

## 9. The one-line decision, escalated to Savio

> The demo's final `NoNewPrivileges` posture is the installer's unit —
> `NoNewPrivileges=no` — under your 2026-12-09 option A (keep NOPASSWD sudo,
> demo declared secret-free); the 2026-12-08 `yes` is retired, and the only
> added residual is that a judge can read the demo's own `$0.50`-capped inference
> key from `~/.hermes/.env` without root. Confirm, or tell me to restore `yes`.

The machine needs no change either way. This seat does not set the flag again
without that line.
