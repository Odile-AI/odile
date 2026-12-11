# The handoff audit's blind file list

**Seat:** Security · **Unit:** S5 (application) · **Date:** 2026-12-09
**Subject:** the live test tenant at `https://<slug>.odile.fyi` (its slug is
HQ-only) and the handoff audit program embedded in the installer
(`scripts/audit.py`).
**Primary source:** OpenSSH, `sshd_config(5)`, `AuthorizedKeysFile` and
`AuthorizedKeysCommand` —
<https://man.openbsd.org/sshd_config#AuthorizedKeysFile> (read 2026-12-09).

## The re-run on the live tenant

`https://<slug>.odile.fyi/verify` answered 200 at 2026-12-09T06:31:49Z,
`audit as of 2026-12-09T06:30:18Z`: release `2026.11.2`, 2 vCPU, measurement
`83bd3fce…`, and seventeen PASS rows — report, measurement, release, boot key,
authorized keys, host key, root password, password auth, panel root reset,
accounts, logins (121, every one the boot key), LUKS (one keyslot, slot 2),
boot and unlock, seal policy, sign-in hash, support access, manifest signature —
plus the `app layer` NOTE
("not hardware-measured"). The `authorized keys` row reads: *1 line(s) over
1 file(s), every one the measured boot key; 0 usable user keys.*

The report at `/attestation` answered 200 at 06:30:05Z (version 5, 1184
bytes), and the tenant's measurement equals the page's. The public verifier,
fetched from `https://odile.fyi/odile-verify.tar.gz` and run from HQ against
the tenant, passed every row: VCEK fetched from AMD KDS for chip
`8303a3758f02c9f5…`, VCEK → ASK → ARK against the pinned ARK, CPU binding,
ECDSA P-384 signature over the 672-byte report, policy `0x30000`, TCB
`bl=4 tee=0 snp=31 ucode=213`, release `2026.11.2` pinned, and `--expect`
matching `83bd3fce…`.

So the tenant's access report is green today. The residual risk is in what the
audit did **not** read.

## The blind spot

`Machine.authorized_files()` enumerates, for every account with a home,
exactly two names: `~/.ssh/authorized_keys` and `~/.ssh/authorized_keys2`
(`scripts/audit.py:174-191`). That is OpenSSH's **default**
`AuthorizedKeysFile` value, and the docstring says so. It is not the effective
configuration.

`sshd_config(5)` says `AuthorizedKeysFile` may include wildcards and tokens,
may name an absolute path or a path relative to the home directory, and may
list multiple files separated by whitespace; `AuthorizedKeysCommand` is tried
after those files. `sshd -T` prints both (`authorizedkeysfile`,
`authorizedkeyscommand`). A drop-in under `/etc/ssh/sshd_config.d/` that sets
`AuthorizedKeysFile /etc/ssh/authorized_keys/%u` — or adds an
`AuthorizedKeysCommand` — gives sshd a key path the audit never opens, while
the `authorized keys` row still prints PASS with "every one the measured boot
key". The same blind list feeds `check_operator_key` and
`check_support_grant`.

This is the ODL-208 class one layer up: that follow-up added
`authorized_keys2` because the first version read only `authorized_keys`;
the fix named the default pair again instead of the configured list.

**Proof.** The audit's own fixture, with one change — the effective sshd
config carries `AuthorizedKeysFile /etc/ssh/authorized_keys/%u` and a planted
key sits at `/etc/ssh/authorized_keys/tenant` — prints:

```
authorized keys  PASS  2 line(s) over 2 file(s), every one the measured boot key; 0 usable user keys
PASS — 10 checks: the measured boot key and nothing else in authorized_keys …
RESULT: authorized-keys row = PASS; overall = PASS
VERDICT: GAP PROVEN — the audit never opened the path sshd will read.
```

The full transcript is `docs/ops/evidence/2026-12-09-security/authorizedkeysfile-gap.txt`.
The clean self-test still passes 11/11 (`audit-self-test.txt`), because no
fixture plants a custom `AuthorizedKeysFile` or an `AuthorizedKeysCommand`.

## Residual risk

**Risk:** the handoff audit's `authorized keys`, `operator key` and `support
grant` rows cover the default per-user file pair only; a configured
`AuthorizedKeysFile` (tokens, wildcards, absolute paths) or an
`AuthorizedKeysCommand` can open a key the audit never reads, and the report
still says PASS. Today the live tenant's row is true — its sshd config carries
no custom path; the risk is that the audit would not detect one.
**Owner:** Builder for `scripts/audit.py` (read `sshd -T`'s
`authorizedkeysfile`, expand every token per account, and treat a non-`none`
`authorizedkeyscommand` as a finding), then re-embed in
`installer/odile_install.py` and re-sign the pair.
**Security verification:** add a `custom-authorizedkeysfile` plant and a
`authorizedkeyscommand` plant to `self_test()`; both must fail `authorized
keys` and nothing else.
**Review date:** 2026-12-19 (before the M2 factory cut; if the installer is
re-cut first, the re-embed is the same card).

Until the fix lands, the audit's sentence should be read as
"the default `~/.ssh/authorized_keys{,2}` pair and nothing else" — not "every
key sshd accepts".

## Evidence

- `docs/ops/evidence/2026-12-09-security/verify-page.txt` — the tenant page,
  fetched 2026-12-09T06:31:49Z, including the sixteen rows and the
  `audit as of` stamp.
- `docs/ops/evidence/2026-12-09-security/attestation.json` — the served report
  summary, `fetched_at` 2026-12-09T06:30:05Z, measurement `83bd3fce…`.
- `docs/ops/evidence/2026-12-09-security/odile-verify.txt` — the public
  verifier's PASS transcript (VCEK chain, signature, policy, TCB, release,
  `--expect`).
- `docs/ops/evidence/2026-12-09-security/authorizedkeysfile-gap.txt` — the
  fixture proof above.
- `docs/ops/evidence/2026-12-09-security/audit-self-test.txt` — 11 ok, 0
  failed; no custom-path plant exists.
- `docs/ops/evidence/2026-12-09-security/manifest.json` — the tenant's signed
  manifest (`generated_at 2026-11-15T06:15:00Z`, `audit_sha256 539e205f…`);
  the tree at this cut is `scripts/audit.py` `6d3f7be0…`, so the tenant runs
  the 15 November audit build. The page's `authorized keys` command column for
  that build names the same default pair only:
  `cat /root/.ssh/authorized_keys /root/.ssh/authorized_keys2 /home/*/.ssh/authorized_keys /home/*/.ssh/authorized_keys2`.
