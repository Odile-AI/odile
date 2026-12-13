# MATRIX — the first-boot ceremony's failure modes

**Status:** one-page application · 13 December 2026 · Architect · for Builder, Security, Verifier
**Unit:** A5 — for verify, encrypt, unlock and install: partial failure, retry, idempotency, rollback and signal. Name the missing signal.
**Source:** Google SRE Book — *Monitoring Distributed Systems* (ch. 6),
*Handling Overload* (ch. 21), *Addressing Cascading Failures* (ch. 22) —
<https://sre.google/sre-book/table-of-contents/> (read 2026-12-13).
**Artifacts read:** `docs/runbooks/ceremony.md` (the pre-strict record),
`scripts/verify_and_unlock.sh`, `installer/odile_install.py`,
`deploy/image/odile-firstboot.py`, `odilectl/state.py`, `odilectl/health.py`.

The ceremony is the recorded Model A path, superseded on 2026-11-10 but still
cited. The strict bar replaced its four movements with the image's zero-touch
boot — and, as §2 measures, kept the same missing signal under a new name.

## 1. The four movements

| Movement | Partial failure | Retry | Idempotent? | Rollback | Signal |
|---|---|---|---|---|---|
| **verify** — `verify_and_unlock.sh --mode verify` | A check fails after the report is fetched: exit 1 (attestation, boot key, address, measurement) or 5 (wire key changed). `known_hosts` is written only after all five checks; no SSH command opens. | Same command. Exit 1 is permanent until the release, key or expected number changes; 4 is transport (retry); 5 is the stop sign (compare fingerprints); 2 is usage. | Yes. A second PASS reports `known_hosts … already carries this key`; the self-test's `idempotent known_hosts` case asserts one line. | None needed: read-only on the machine; delete a bad release directory and re-download. | PASS/FAIL rows and the exit code on the operator's terminal; `boot-record.json` with `--record` stays on the laptop. Nothing reaches HQ. |
| **encrypt** — `--mode encrypt` | Passphrase typed, argon2id and the in-place rewrite under way, and the SSH session drops: the operator sees neither the vendor's completion nor a boot. | **Not** `--mode encrypt`. The runbook's recovery is `--mode unlock` (§2, last sentence) — the retry crosses mode. The wrapper has no "already encrypted" branch; it `exec`s the vendor command, whose own behaviour is not in this tree. | No. A one-shot mutation of the block device, with no completion mark a second run can read. | None in place. The only rollback is rebuild + restore, and the first nightly backup has not run yet. | The next boot's passphrase prompt — the only proof the disk is encrypted. No file, event or heartbeat records this movement. |
| **unlock** — `--mode unlock` | Passphrase accepted, boot fails after it (device error, moved measurement); SSH never returns. A wrong passphrase repeats the vendor prompt. | Same command; the passphrase retry is the prompt's own loop. Every invocation re-runs the five checks, so transport (4) retries verify too. | Yes while the disk waits: no state is written before the passphrase, so a second `unlock` presents the same prompt. | None needed: read-only until the passphrase is accepted. | `Disk unlocked.` and a returning SSH banner. After handoff a stopped heartbeat moves the row to `waiting_for_owner`; during the ceremony, nothing. |
| **install** — `odile_install.py` | Any of the nine flow steps fails (exit 1), or SSH drops; the tmux re-exec keeps it running when a terminal exists. A moved measurement exits 5 before the token is spent; a bad signature exits 3 before the first change. | Same command. Every converged step prints `same` (34 branches); the signed seed is cached at `/etc/odile/seed.json` (0600), so a re-run does not spend the setup token twice. | By construction: "Every step compares and reports `same` when it is already converged, so the second run changes nothing and spends nothing" (module docstring); the boot record is idempotent by the same facts. | No per-step rollback: a half-installed machine is completed by re-running. The only way back is rebuild + restore. | The 5-minute heartbeat, and under the strict bar the boot record that moves `first_boot → first_visit`; `manifest.json`, `seed.json` and `boot-record.json` on the machine. Step failures stay in the tmux pane. |

## 2. The missing signal

Four movements, five columns, **one end fact**. The old ceremony's
`provisioned → installed` edge was written by the post-install heartbeat. The
strict bar's `provisioning → first_boot` edge is written when the order is
recorded (`StateStore.await_boot`: "the order exists; the machine now runs its
zero-touch first boot"), and `first_boot → first_visit` only when the boot
record arrives. Every failure between those two writes has the same observable:
none.

Measured 2026-12-13, importing the live constants rather than reading the
prose:

```
polled: ('first_visit', 'ready', 'waiting_for_owner')
states with a machine: ['first_boot', 'first_visit', 'ready',
                        'waiting_for_owner', 'suspended']
blind (machine-bearing, unpolled, not an intended stop): ['first_boot']
first_boot transitions: ('first_visit', 'destroyed')
```

`first_boot` is the only state in the machine that names a machine, is polled
by nothing, and is not an intended stop. The code says why: `POLLED_STATES` in
`odilectl/health.py` excludes it with "it is still booting and has no reason to
answer yet" — a sentence that is true forever if the install never finishes.

The failure fact exists and has no reader. A refused first boot writes
`ok: false` and the reason into `/var/lib/odile/firstboot.json` and prints one
line to the serial console (`odile-firstboot.py`, `except Refusal`), then exits
0. Nothing posts it: `report_record` runs only after the install. The strict
image installs no sshd before the install, `/health` does not exist yet, and
`first_boot` is unpolled. So "stuck at verify", "stuck at unseal", "installer
failed at step 6" and "machine never booted" are one row: `first_boot`, silent.

That is the missing signal, named precisely: **a reader for the first boot's
failure fact**. The heartbeat cannot be it — the heartbeat is the symptom of a
boot that already finished. SRE's rule applies literally: "Where protocol
response codes are insufficient to express all failure conditions, secondary
(internal) protocols may be necessary to track partial failure modes"
(*Monitoring Distributed Systems*).

## 3. What carries it, smallest first

1. **A first-boot age alarm.** One query over `tenant_state`: every row in
   `first_boot` whose `updated_at` (the order) is older than the order's boot +
   install budget. One alert kind, no new protocol, and it makes the state a
   measured one instead of an assumption.
2. **A refusal beat.** The image posts the same one line it writes to
   `firstboot.json` — slug, instance, phase, `ok: false`, reason — to the seed
   service that already carries the boot record. That is the secondary protocol;
   the boot record stays the completion fact.
3. **A per-movement record for the pre-strict ceremony.** The wrapper writes
   one line beside `boot-record.json` and posts it after each movement. The
   encrypt row needs it most: it is the only movement with no artifact at all,
   and its retry is a different command.

## 4. What the strict bar already solved

Idempotency and retry are better than the ceremony's: `/var/lib/odile/firstboot.json`
carries `installed: true` so the next boot skips the install, the boot record
writes the same row from the same facts, and the installer's `same` branches
survive a dropped session. What it did not add is the reader. The window kept
its shape and changed its name.
