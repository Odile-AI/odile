# The host as adversary: what SEVered says Odile's threat model must name

**Seat:** Security · **Unit:** S4 (failure study) · **Date:** 2026-11-30
**Subject:** the host row in `docs/MVP-V0.1.md` §2 and §6.8, the approved
sentence in `docs/CLAIMS.md` §4.8, the seal's threat statement in
`docs/runbooks/image.md` §9 item 6, and the report served at
<https://odile.fyi/attestation>.
**Primary source:** M. Morbitzer, M. Huber, J. Horsch, S. Wessel, *SEVered:
Subverting AMD's Virtual Machine Encryption*, EuroSec '18,
<https://arxiv.org/abs/1805.09604> (PDF, 614 KB, 6 pages, fetched 2026-11-30).
For the mechanism that closes the attack: AMD, *SEV Secure Nested Paging
Firmware ABI Specification* 56860 rev. 1.58, §5.1 and §5.3,
<https://www.amd.com/content/dam/amd/en/documents/developer/56860.pdf>.

## What the paper proves

SEV encrypts guest memory page by page and has **no integrity protection of the
mapping**. The guest owns its GVA→GPA translation; the hypervisor owns the
second-level translation from GPA to host physical address (HPA). The paper's
attack does not break the cipher:

1. **Page tracking.** The hypervisor clears the present bit of host page-table
   entries, so each guest access faults; it records the GPA before restoring the
   bit. Repeated requests for one resource narrow the candidate set, with
   set-intersection against requests for a different resource to remove noise.
2. **Page remapping.** The hypervisor rewrites the HPT entries for the
   candidate GPAs so they point at the physical pages it wants to read, and
   flushes the TLB.
3. **Data request.** The guest's own service — Apache, nginx, OpenSSH — reads
   "its" resource and returns plaintext to the attacker. The guest is the
   decryption oracle; the host never needs the key.

Measured on an EPYC 7251 with SEV enabled: the full 2 GB of a guest extracted,
at 79.4 KB/s through the web servers and 41.6 KB/s through SSH, with the top
set converging in under 23 s even at the highest noise level. The paper is
explicit that **SEV-ES does not help**: the attack needs no encrypted register
state. Its countermeasure section asks for "integrity and freshness protection
of guest-pages" — a hash of the page content combined with the guest-assigned
GPA, plus a nonce so an old page cannot be replayed into that GPA.

## What SNP closes, and by what

SNP is that countermeasure in hardware. Its Reverse Map Table "maps system
physical addresses (sPAs) to guest physical addresses (gPAs) … The RMP,
combined with all guests' nested page tables, creates a global one-to-one
mapping between sPAs and gPAs. That is, the RMP ensures that a page cannot be
mapped into multiple guests at once, and it cannot be mapped multiple times into
a single guest at once" (56860 rev. 1.58 §5.1). §5.3 gives each page an
RMP-tracked state, `PAGE_VALIDATED` among them.

The consequence for the host row is precise: **"the host cannot read guest
memory" is true because of the RMP, not because of the cipher.** Encryption
alone was exactly the property SEVered defeated. A host row that says
"ciphertext" without naming the RMP is one boot configuration away from being
false — for example a guest that fell back to plain SEV.

## What Odile's documents say today

| Document | The sentence | Names the host? | Names its page-table power? |
|---|---|---|---|
| `docs/MVP-V0.1.md` §2 | Servury "(host)": can "see ciphertext, traffic volume, boot console; stop or delete; corrupt ciphertext"; **cannot** "read memory or disk, log in" | yes | no |
| `docs/MVP-V0.1.md` §6.8 | host memory = "ciphertext"; "No — console only, can watch" | yes | no |
| `docs/CLAIMS.md` §4.8 | "Memory is encrypted by the CPU. The hosting provider sees ciphertext." | yes | no |
| `docs/runbooks/image.md` §9.6 | "the seal protects against the host and an offline disk, which is the alpha.0 threat model" | yes | no |

The probe counts zero occurrences of `remap`, `page table`, `second-level`,
`nested pag`, `RMP` or `PVALIDATE` across those four documents. So the answer
to the unit's question is: **the host is named, as a party with console, disk
and availability powers — it is not named as the owner of the second-level page
table, and no document says what stops a remap.**

## The verification step Odile lacks

1. **No guest-side check of mapping integrity.** Nothing in `installer/`,
   `tools/` or the runbook runs `PVALIDATE` or reads RMP state. The tenant
   proves a *launch* measurement at first visit; it never proves that the pages
   it reads afterwards are still the pages it validated.
2. **The `guest` label is a literal, not a reading.** `"guest": "sev-snp"`
   appears five times in the writers — `attest.py:104`, `:155`, `:237`, `:261`
   and `app.py:3009` — including the `available: false` fallback, so the JSON
   can say `sev-snp` with no report at all. This is principle 18's pattern (a
   server-written label beside unsigned bytes), now inside the JSON's own
   fields rather than in a timestamp.
3. **The policy check exists, but not where the reader looks.**
   `tools/snp_report.py` expects the guest policy to be exactly `0x30000`
   (SMT allowed, reserved bit set, DEBUG and MIGRATE_MA clear), and verifies the
   VCEK chain, TCB floor and signature. The served JSON carries no parsed
   policy, guest SVN, VMPL or TCB: a reader gets `report_b64` and must parse it
   themselves. The served report **does** parse as SNP: version 5, policy
   `0x30000`, VMPL 0, ECDSA P-384, committed TCB `04…1dd5` — the fact is true
   today; what is missing is a consumer-side check that keeps it true across a
   non-SNP boot.

## The smallest change that would clear the gap

- Add to the host row, in the "cannot" column: **remap a validated page** —
  SNP's RMP binds each GPA one-to-one, so the host's memory powers are to
  fault, to deny and to choose the initial image (which the measurement makes
  detectable).
- Parse the label: derive `guest` from the report (version 5 plus the SNP
  policy word) and never emit `sev-snp` when `available` is false.
- One `odile-diag` line that prints report version, policy and TCB from the
  guest's own `/dev/sev-guest`, so "SNP is on" is a reading, not a constant.

## The guest-side party: an in-process plugin (2026-12-07)

Adopting Hermes Mini at `/m/` puts a **third party inside the guest** — one the
host row above says nothing about, because it is not the host and not Odile. The
plugin runs `in_process` in the tenant's gateway, as the tenant user, and can
read `state.db`, `.env`, the provider key and the VAPID key, open sockets, and
kill the gateway. That is the tenant's own access, not a new privilege: it adds
no operator key, no HQ login and no escrow. What it adds is code Odile did not
write running where the tenant's secrets live.

> **Retired 2026-12-10 (ODL-1040, `DECISION-odile-mobile` §12):** no tenant
> ships the plugin any more (`/m…` is a `302 /`), so the residual below is the
> record of an adopted risk, not a live one. The five conditions that survive
> for ODL-1041's push half are named in `docs/security/hermes-mini.md`'s dated
> header.

The boundary sentence: **the plugin is tenant-user-equivalent inside the guest,
never at HQ.** Its evidence, egress map, conditions and the supply-chain pin are
`docs/security/hermes-mini.md` (ODL-1027). The residual — third-party in-process
code with the tenant user's own access — is **Savio's** (`DECISION-odile-mobile.md`
§7), and the pin is the contract: an upstream release changes the tree, and the
diff from the pinned SHA is the next audit.

## Residual risk

Until the label is parsed, `/attestation`'s `guest` field is an assertion by
the writer: a tenant booted without SNP would still be described as `sev-snp`,
and the page gives a reader no field to catch it. **Owner:** Security.
**Revisit:** the M2 factory cut, or the next image change, whichever is first.

## Evidence

- `docs/ops/evidence/2026-11-30-security/s4_probe_host_model.py` and its
  output `s4_probe_host_model.txt` — document counts, host lines, the parsed
  report, the five literal labels, and the four verdict lines.
- `curl -fsS https://odile.fyi/attestation` — the report parsed in the probe
  output (version 5, policy `0x30000`, TCB `0400000000001dd5`).
- `grep -n '"guest"' attest.py app.py` — the five literals.
