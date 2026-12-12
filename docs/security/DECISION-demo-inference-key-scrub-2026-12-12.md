# DECISION — the demo's inference key: accept the inherited environment; the shipped stack already scrubs, the demo's build predates it

**Status:** decision record · 12 December 2026 · Security seat · card `t_b981bed1`
(from `t_ac8e31ef`, the card that removed the profile `.env` copy).
**Changes:** `docs/security/VERDICT-demo-nnp-2026-12-10.md` §4's F1 closure and
§6's residual row; `docs/runbooks/demo-public.md` §3's second fact and §8's
index row. **No approved sentence changes** — `docs/CLAIMS.md` is untouched. The deck's v3.8
change-log row still carries a present-tense clause this card makes false; it is
a dated record and its correction is the Product Lead's (a follow-up card, §7).
**Implements:** no code change. The Hermes change the card contemplated already
exists at the release pin; it reaches the demo with the demo's next upgrade or
rebuild (a follow-up card, §7).

---

## 1. Decision

**Accept. The demo keeps the inherited value.** Five facts, each measured below:

1. **The shipped stack already scrubs it.** Release `2026.12.07-2`
   (`release/manifest.json`, generated 2026-12-11T03:00Z) pins Hermes
   `3b7b27ab49e5fe24a79a0445bafbac07777e903a`. In that tree `shell.exec` builds
   its child environment with `build_subprocess_env()` →
   `_sanitize_subprocess_env()`, and `_is_hermes_internal_secret()` drops every
   `HERMES_CUSTOM_*_API_KEY` name. A Hermes-side scrub is not a change to write:
   it is the shipped behaviour.
2. **The demo's build predates the rule.** Its `/etc/odile/manifest.json`
   records `hermes.commit 2bd378ed1b8d…` (generated 2026-11-15T06:15Z; release
   `2026.11.2` in HQ's tenant row). That build's `_is_hermes_internal_secret`
   covers only `AUXILIARY_*` and `GATEWAY_RELAY_*`; the custom-provider family
   was added afterwards. The scrub itself runs in the judge's shell, and its
   rule is the name: of the three `HERMES_DASHBOARD_BASIC_AUTH_*` names the
   same 272-byte profile `.env` carries, the one the demo's static blocklist
   names is dropped (`…_SECRET` → `0`) while its two siblings survive with the
   file's own values (`…_USERNAME` → `1`, `…_PASSWORD_HASH` → `1`, the hash
   equal to the `.env` line) — §2 measures it. The inference key survives only
   because this build has never heard of the `HERMES_CUSTOM_*_API_KEY` family.
3. **Even the shipped scrub leaves the key readable by every judge.** Two
   measured paths are untouched by any child-environment scrub:
   `/proc/<gateway>/environ` — same uid `tenant`, and this machine's
   `kernel.yama.ptrace_scope` is `0`, so one `tr` reads it with no sudo — and
   `sudo cat /etc/odile/key.env`, because the judge's `tenant` is
   `NOPASSWD: ALL` (`sudo -n id -un` → `root`). A Hermes-side `os.environ.pop`
   would not even close the first: `/proc/pid/environ` is the exec-time block,
   and an `unsetenv` in the process leaves it in place (measured on HQ, kernel
   6.12; §4).
4. **The demo's access model is the boundary, and it is Savio's.** The demo is
   secret-free by decision — option A, 2026-12-09 (`t_2893ebd0`), restated by
   the 2026-12-10 verdict — and the approved demo row says so: "The demo shell
   runs as the same user as the profile, so it can spend against Odile's shared
   balance. It is not a tenant secret." A key that every visitor can read is
   what the published-password root shell means; a child-environment scrub
   changes which command prints it, not who may read it.
5. **The exposure is capped and it is the demo's own key.** The provider's
   per-key `spendLimit` is `500000000` nano-USD and the usage snapshot fetched
   at 2026-12-12T12:00:00Z reads `spent_nano 412156152`, `last_used_at
   2026-12-12T11:49:26Z`. The worst case is one visitor finishes the remaining
   ~$0.09 and the demo's inference stops until a top-up — availability, not
   confidentiality. The key is the demo's own `sk-6ab…`; the seed fallback is
   `sk-006…` (verdict §4), so burning it reaches no tenant.

A scrub today would buy one thing: `env | grep` for the inference key in the
judge's shell would answer `0` after the demo is upgraded to the pin — not a
clean `env` (the dashboard username and the scrypt verifier survive there,
§3). The key would remain one command away through `/proc/<gateway>/environ`
and one `sudo` away through the file the unit reads. That is optics, not a
boundary.

## 2. What was measured on the machine

`demo.odile.fyi`, 2026-12-12 09:3xZ, through the tenant's own Webapp transport
(`tenant_console.py --user judge` — the published login, no root of ours).
`KEY=HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`:

```
$ id -un; sudo -n id -un
tenant
root
$ env | grep -c "^$KEY="                                  # the card's fact
1
$ tr '\0' '\n' < /proc/221622/environ | grep -c "^$KEY="   # no sudo, same uid
1
$ cat /proc/sys/kernel/yama/ptrace_scope
0
$ sudo -n sha256sum /etc/odile/key.env | cut -c1-12       # not rotated by this card
1526d366d299
$ env | sed -n "s/^$KEY=//p" | sha256sum | cut -c1-12
c3c31402aebe
$ sudo -n sed -n "s/^$KEY=//p" /etc/odile/key.env | sha256sum | cut -c1-12
c3c31402aebe                                              # the same bytes
$ systemctl show -p EnvironmentFiles --value odile-agent
/etc/odile/key.env (ignore_errors=no)
$ hermes --version
Hermes Agent v0.23.0 (2026.9.24) · stable · local 2bd378ed1b8d
```

Read as three paths to one value: the judge's inherited environment, the
gateway's own `/proc` entry (same uid), and the root-only store via the judge's
passwordless sudo. The third is the store the unit's `EnvironmentFile=` loads;
the second is the exec-time copy of it; the first is `shell.exec` handing that
copy to every command.

The control that proves the scrub runs — and that its rule is the name, not
the value — is the profile `.env`'s dashboard allowlist, the only file on this
machine that assigns those names values. Same shell, same transport, 2026-12-12
12:0xZ:

```sh
$ stat -c '%s %U:%G %a' ~/.hermes/.env
272 tenant:tenant 600
$ grep -o '^HERMES_DASHBOARD_BASIC_AUTH_[A-Z_]*' ~/.hermes/.env | sort
HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH
HERMES_DASHBOARD_BASIC_AUTH_SECRET
HERMES_DASHBOARD_BASIC_AUTH_USERNAME
$ env | grep -o '^HERMES_DASHBOARD_BASIC_AUTH_[A-Z_]*' | sort
HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH
HERMES_DASHBOARD_BASIC_AUTH_USERNAME
$ env | grep -c '^HERMES_DASHBOARD_BASIC_AUTH_SECRET='      # in the file, not in the child
0
$ env | sed -n 's/^HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=//p' | sha256sum | cut -c1-12
109dc8895ecd
$ sed -n 's/^HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=//p' ~/.hermes/.env | sha256sum | cut -c1-12
109dc8895ecd
$ env | sed -n 's/^HERMES_DASHBOARD_BASIC_AUTH_USERNAME=//p'; sed -n 's/^HERMES_DASHBOARD_BASIC_AUTH_USERNAME=//p' ~/.hermes/.env
judge
judge
$ tr '\0' '\n' < /proc/221622/environ | grep -c '^HERMES_DASHBOARD_BASIC_AUTH_'
0
$ systemctl show -p Environment --value odile-agent
HOME=/home/tenant HERMES_HOME=/home/tenant/.hermes PATH=…
```

Read the zero and the ones as one sentence: the unit's `Environment=` and the
gateway's exec block (`/proc/221622/environ`) carry **none** of the three
names, so the two that reach the child with the file's own values can only come
from Hermes loading `~/.hermes/.env` into its live `os.environ`
(`hermes_cli/env_loader.py`'s `_load_dotenv_with_fallback` assigns every
parsed line at `2bd378ed1b`; `_SPAWN_CREDENTIAL_KEYS` carves out only
`HERMES_DASHBOARD_SESSION_TOKEN`). The third line was in that same load and is
gone from the child: the scrub dropped the one name this build knows and kept
the three it does not (the two siblings and the inference key). A synthetic
`OPENROUTER_API_KEY` would say nothing here — the machine never holds that
name; this file is the input the scrub actually sees.

The spend snapshot (`odile-keys-usage.service`, `/var/lib/odile/keys-usage.json`,
fetched 2026-12-12T12:00:00Z) for the demo's key:

```
label            odile-…-demo-20261209
prefix           sk-6ab****
is_active        true
last_used_at     2026-12-12T11:49:26Z
spend_limit_nano 500000000
spent_nano       412156152
```

## 3. The A/B that decides the Hermes question

The card asks whether Hermes should scrub. Hermes does, at the pin — for the
inference key. Both commits are in the fork; the probe checked each one out
(`git -C /root/.hermes/hermes-agent worktree add --detach
/var/tmp/odile-t_b981bed1-hermes-<demo|pin> <commit>`, an empty `HERMES_HOME`)
and imported and called the real factory `shell.exec` uses
(`gateway/session_shell.py:65` at the demo commit, `:67` at the pin →
`build_subprocess_env(strip_launch_profile=True)`), not read it:

| Hermes commit | Which release uses it | `build_subprocess_env({KEY, OPENROUTER_API_KEY, HERMES_DASHBOARD_BASIC_AUTH_SECRET, HERMES_DASHBOARD_BASIC_AUTH_USERNAME, HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH, PATH}, strip_launch_profile=True)` keeps |
|---|---|---|
| `2bd378ed1b` | the demo (`2bd378ed1b`, manifest 2026-11-15) | the inference key, `…_USERNAME`, `…_PASSWORD_HASH`, `PATH` |
| commit `3b7b27ab` | the shipped release (`2026.12.07-2`) | `…_USERNAME`, `…_PASSWORD_HASH`, `PATH` and the Hermes plumbing — the inference key, `OPENROUTER_API_KEY` and `…_SECRET` are dropped |

```
$ # 2bd378ed1b (the demo's build)
demo survivors: ['HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY',
                 'HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH',
                 'HERMES_DASHBOARD_BASIC_AUTH_USERNAME',
                 'HERMES_DELEGATED_CHILD_CONTEXT', 'HERMES_REAL_HOME',
                 'HERMES_SCRATCH_DIR', 'PATH', 'TEMP', 'TMP', 'TMPDIR']
$ # 3b7b27ab (release 2026.12.07-2's pin)
pin survivors: ['HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH',
                'HERMES_DASHBOARD_BASIC_AUTH_USERNAME',
                'HERMES_DELEGATED_CHILD_CONTEXT', 'HERMES_REAL_HOME',
                'HERMES_SCRATCH_DIR', 'PATH', 'TEMP', 'TMP', 'TMPDIR']
```

At the pin, `terminal_backends/local_env_policy.py` returns `True` from
`_is_hermes_internal_secret` for `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` and
`HERMES_CUSTOM_OTHER_API_KEY`, `False` for `OPENROUTER_API_KEY` and the
dashboard names (those go through the static blocklist, which names
`HERMES_DASHBOARD_BASIC_AUTH_SECRET` and `…_PASSWORD` — not `…_PASSWORD_HASH`
or `…_USERNAME`). At the demo's `2bd378ed1b` the same call covers `AUXILIARY_*`
and `GATEWAY_RELAY_*` only — which is exactly what the judge's shell shows.

**Two names survive on both builds**: the dashboard username and the scrypt
verifier. The pin buys exactly one thing in `env`: the inference key leaves it.
The first version of this table called `_sanitize_subprocess_env` alone and
reported the pin as keeping `PATH` and plumbing only; the factory `shell.exec`
actually calls keeps the two dashboard names, and this table is the re-run at
that factory.

## 4. Why not the scrub, as a card today

- **It would not close the other two paths**, and one of them is the demo's own
  design (a judge is root). §1.3.
- **Its cost is a demo upgrade, not a code change** — and an upgrade of a
  machine whose Hermes moves from commit `2bd378ed1b` to commit `3b7b27ab` is a
  stack move (webapp, skills, unit, release) with its own verification, not a
  one-line scrub. It is worth doing for its own reasons; under option A it buys
  no security property.
- **A Hermes-side pop is not even enough on its own.** The provider client
  resolves the key at call time from `os.environ` (the card's constraint), and
  `/proc/pid/environ` keeps the exec-time value after an `unsetenv`:
  `FOO=secret` → `os.environ.pop("FOO")` → `/proc/self/environ` still shows
  `FOO=secret` (measured on HQ, kernel 6.12). The key would have to stay out of
  the gateway's exec environment altogether — a unit/launcher change plus a
  credential source in Hermes — and the file would still be one `sudo` away.
- **Prefer removal to mitigation** is not satisfied by a scrub here: the removal
  is the access model (no root for the judge, no key in the gateway's exec
  environment). That is Savio's decision, not a Hermes patch.

## 5. The rule that must keep holding

Inside option A, the demo's key may be readable; it must be (a) **its own** key
and (b) **capped** at the provider. Both hold at this head: `sk-6ab…` is the
demo-dedicated key minted 2026-12-09 (the seed fallback is `sk-006…`), and the
per-key limit is `500000000` nano-USD with `spendLimit` enforced by the provider.
Craft #23 is the failure mode this guards: a demo key that is also another
machine's key is a tenant-wide leak, not a demo leak. A future "rotate the demo
key" must keep checking both halves.

## 6. What this does not change

No rotation (`/etc/odile/key.env`'s sha256 is `1526d366…` before and after this
card), no move of the key, no unit change, no access-model change, no approved
sentence. `check_demo_public.py` still passes — 74/74, real turns answered
(`deploy-249acf10`, `seed-bce64a85` at 2026-12-12 09:5xZ; `deploy-afb65847`,
`seed-35ceed55` at 12:3xZ, the rework's own run) — because the profile `.env`
carries no key and the provider row names the one key; the check never asserted
the judge's shell was clean.

## 7. Residuals, named

| Residual | Who accepts | Revisit |
|---|---|---|
| Any judge reads the demo's `$0.50`-capped inference key — inherited `env`, `/proc/<gateway>/environ`, or `sudo cat /etc/odile/key.env` — and can burn the cap out of band | Security (this audit), inside option A's "secret-free" (option A: Savio, 2026-12-09, `t_2893ebd0`) | when the demo's inference must survive a hostile visitor: remove the judge's root and keep the key out of the gateway's exec environment (an access-model change) |
| The demo runs release `2026.11.2` / Hermes `2bd378ed1b` while the release is `2026.12.07-2` (Hermes commit `3b7b27ab`): its `shell.exec` carries the inference key in `env`, where the shipped build drops it (and the dashboard `…_SECRET`); both builds still leave the dashboard username and the scrypt verifier in `env` | builder follow-up (this card files it) | at the demo's next upgrade or rebuild |
| `docs/CLAIMS.md`'s v3.8 change-log row still says "a judge can no longer read the key" — true of the meter's `0600 root` file in 2026-11-10, false of this head | Product Lead follow-up (this card files it; a dated correction, no new claim) | now |

## 8. Files this card touches

- `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md` — this record.
- `docs/security/VERDICT-demo-nnp-2026-12-10.md` — §4's F1 closure gains the
  answer; §6's row names the three measured paths.
- `docs/runbooks/demo-public.md` — §3's second fact names the other two paths
  and the build difference.
