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
   was added afterwards. Measured in the judge's shell: the inference key
   survives the scrub (`1`), a static-blocklist key does not
   (`OPENROUTER_API_KEY` → `0`) — the scrub runs, it does not know this name.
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
   per-key `spendLimit` is `500000000` nano-USD and the usage snapshot written
   at 2026-12-12T09:30:01Z reads `spent_nano 398407008`, `last_used_at
   2026-12-12T09:16:00Z`. The worst case is one visitor finishes the remaining
   ~$0.10 and the demo's inference stops until a top-up — availability, not
   confidentiality. The key is the demo's own `sk-6ab…`; the seed fallback is
   `sk-006…` (verdict §4), so burning it reaches no tenant.

A scrub today would buy one thing: `env | grep` in the judge's shell would
answer `0` after the demo is upgraded to the pin. The key would remain one
command away through `/proc/<gateway>/environ` and one `sudo` away through the
file the unit reads. That is optics, not a boundary.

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

The spend snapshot (`odile-keys-usage.service`, `/var/lib/odile/keys-usage.json`,
written 2026-12-12T09:30:01Z) for the demo's key:

```
label            odile-…-demo-20261209
prefix           sk-6ab****
is_active        true
last_used_at     2026-12-12T09:16:00Z
spend_limit_nano 500000000
spent_nano       398407008
```

## 3. The A/B that decides the Hermes question

The card asks whether Hermes should scrub. Hermes does, at the pin. Both trees
are in the fork (HQ checkout `odile/v1.0.2`, worktrees at the two commits); the
functions are the real ones, imported and called, not read:

| Hermes commit | Which release uses it | `_sanitize_subprocess_env({KEY, OPENROUTER_API_KEY, HERMES_DASHBOARD_BASIC_AUTH_SECRET, HERMES_DASHBOARD_BASIC_AUTH_USERNAME, PATH})` keeps |
|---|---|---|
| `2bd378ed1b` | the demo (`2bd378ed1b`, manifest 2026-11-15) | `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`, `HERMES_DASHBOARD_BASIC_AUTH_USERNAME`, `PATH` |
| commit `3b7b27ab` | the shipped release (`2026.12.07-2`) | `PATH` and the Hermes profile plumbing only |

```
$ # 2bd378ed1b (the demo's build)
demo-build survivors: ['HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY',
                       'HERMES_DASHBOARD_BASIC_AUTH_USERNAME', 'PATH']
$ # 3b7b27ab (release 2026.12.07-2's pin)
pin survivors: ['HERMES_DELEGATED_CHILD_CONTEXT', 'HERMES_REAL_HOME',
                'HERMES_SCRATCH_DIR', 'PATH', 'TEMP', 'TMP', 'TMPDIR']
```

At the pin, `terminal_backends/local_env_policy.py` returns `True` from
`_is_hermes_internal_secret` for `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` and
`HERMES_CUSTOM_OTHER_API_KEY`, `False` for `OPENROUTER_API_KEY` and the
dashboard names (those are caught by the static blocklist). At the demo's
`2bd378ed1b` the same call covers `AUXILIARY_*` and `GATEWAY_RELAY_*` only —
which is exactly what the judge's shell shows.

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
sentence. `check_demo_public.py` still passes at this head — 74/74, with real
turns answered (`deploy-249acf10`, `seed-bce64a85`, 2026-12-12 09:5xZ) —
because the profile `.env` carries no key and the provider row names the one
key; the check never asserted the judge's shell was clean.

## 7. Residuals, named

| Residual | Who accepts | Revisit |
|---|---|---|
| Any judge reads the demo's `$0.50`-capped inference key — inherited `env`, `/proc/<gateway>/environ`, or `sudo cat /etc/odile/key.env` — and can burn the cap out of band | Security (this audit), inside option A's "secret-free" (option A: Savio, 2026-12-09, `t_2893ebd0`) | when the demo's inference must survive a hostile visitor: remove the judge's root and keep the key out of the gateway's exec environment (an access-model change) |
| The demo runs release `2026.11.2` / Hermes `2bd378ed1b` while the release is `2026.12.07-2` (Hermes commit `3b7b27ab`): its `shell.exec` carries the key in `env` (and leaves the dashboard username and scrypt verifier in it), where the shipped build strips all three | builder follow-up (this card files it) | at the demo's next upgrade or rebuild |
| `docs/CLAIMS.md`'s v3.8 change-log row still says "a judge can no longer read the key" — true of the meter's `0600 root` file in 2026-11-10, false of this head | Product Lead follow-up (this card files it; a dated correction, no new claim) | now |

## 8. Files this card touches

- `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md` — this record.
- `docs/security/VERDICT-demo-nnp-2026-12-10.md` — §4's F1 closure gains the
  answer; §6's row names the three measured paths.
- `docs/runbooks/demo-public.md` — §3's second fact names the other two paths
  and the build difference.
