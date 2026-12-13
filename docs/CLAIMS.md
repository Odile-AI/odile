# Odile — claims deck (v3.12, the strict bar: no user SSH key, no passphrase, sealed boot, one password written once at provision; one recovery code for both surfaces; one NEAR key per user, no meter)

**Rule:** no public sentence about privacy, security or reliability ships unless it is in this file. If a sentence is not here, it is not approved. `docs/MVP-V0.1.md` §7 is the rationale; this is the copy.

**Last reviewed:** 2 December 2026 · **Owner:** Savio · **Lint:** `tests/test_claims.py` (M0)

**Evidence verdict:** `docs/security/CLAIMS-VERDICT-strict.md` (ODL-466, evidence base `main` `8c2ad99`). Every access row carries its verdict there. A row marked **BLOCK** is approved here and **held from the public pages** until its card lands — the list is §1a, and the rule is the re-cut's §6: a row whose proof has not run is not published.

---

## 1. Approved sentences

Use these verbatim, or a subset that does not change the meaning. Anything stronger is a new claim and needs a new row.

### The machine

- "Odile gives you your own computer, on the internet, with an agent inside it."
- "Your own computer, with an agent inside it."
- "A real Linux machine, not a chat window."
- "One machine per person. Nothing is shared."
- "It keeps working when you close the tab."
- "Full agent with full privacy. Always-on agents running on confidential computers and powered by confidential models."
- "The waitlist hears first."

### The README opening (Savio's words, 19 November 2026)

Savio rewrote `README.md` on the public tree on 19 November 2026 (`2876eda`,
"Clean up"). A visitor reads these three first, so they are rows here.

- "Odile is a privacy-friendly AI agent that gets things done for you."
- "Every Odile agent runs on its own AMD SEV-SNP confidential virtual machine with encrypted memory and NEAR AI confidential model inference within hardware enclaves, enabling full confidentiality throughout agentic workflows."

The headline is his "Full agent with full privacy." — the v3.9d landing row
above, so it is not repeated here. The lede restates the 14 November lede with
a weaker adjective ("privacy-friendly" for "with privacy") and "for you" added:
the same row, naming no mechanism. The mechanism sentence is his, verbatim: "encrypted memory"
is §1 *Confidential computing*'s "Memory is encrypted by the CPU."; "NEAR AI
confidential model inference within hardware enclaves" is §1 *Inference*'s
"Inference runs on NEAR AI's confidential cloud, inside a hardware enclave."; and
"full confidentiality" is the v3.9d landing row's "full privacy". It claims no
access property, so the 14 November re-cut's reason (the host console, the
boot-image choice) does not bite. "Its own machine" is one VM per agent; the
demo's agent is Odile's, on Odile's tenant machine, and the demo rows below
scope that machine.

The 14 November rows this section carried (his headline, his lede, and the
mechanism sentence with its "outsider access" clause re-cut) are retired by the
19 November rewrite; the v3.10a change-log row keeps that record.

### Access — the core claim

- "No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase. The password you chose is the only sign-in."
- "No one at Odile can log in unless you grant it: no standing key, no root password, no disk passphrase."
- "The boot key in the command line is a public key with no private half. It is plumbing, not a credential."
- "The disk unlocks only on the boot you verify. Change the image, and it stays locked."
- "There is no passphrase to type. The disk key is sealed to the measured boot, and no one at Odile holds it."
- "After a reboot, it starts itself. The seal is the key."
- "Your Odile password opens your machine and your account page. You chose it when you registered. It is the only app-layer gate: no 2FA in alpha.0."
- "Odile sees your password when you register and when you sign in at the account page and keeps only a hash of it. Your machine is built with a copy of that hash; after that, changing one does not change the other."
- "The sign-in is yours; HQ holds a hash of your password, never the password."
- "One recovery code is the way back: it resets your sign-in and opens your backup. Your first visit shows it once; keep it off the machine. While the machine is still running, the agent can replace the code and show you the new one."
- "Your recovery code works at both places until you replace it; using it does not spend it."
- "Support access exists only when you grant it, for as long as you grant it."
- "A root shell, for 24 hours — only when you grant it."
- "We can stop it. We cannot read it."
- "A grant is a handover, not a peek."
- "On a tenant machine, Odile cannot read the disk, the prompts or the files; a support grant can."
- "A support grant is a time-boxed door into the running machine. It ends for new logins when it expires or you revoke it."
- "A repeating job — the morning brief, a watchdog — runs when the machine comes back up if it was due while it was down."
- "The status page counts uptime and names no tenant."

### The demo machine (the judge path, MH)

The demo runs on Odile's own tenant machine: Odile holds its boot key and can
log in, the judge password is published, and there is no nightly reset. These
rows exist so the judge-facing surfaces can say which machine they show, who
holds its key, and what survives — without borrowing a tenant-owned-key
sentence.

- "This is an Odile demo instance. Despite that it runs on confidential compute and inference, access is open to public. Everyone could see everything on this machine. Refrain from uploading personal and sensitive details."
- "This is Odile's tenant machine: one shared workspace on our measured AMD SEV-SNP machine. Odile holds this machine's boot key and can log in."
- "Every judge sees these sessions and files. There is no nightly reset: the machine keeps its state until Odile rebuilds it."
- "The demo password is public by design."
- "In this demo your prompts go from the browser to Odile's tenant machine and then to the NEAR AI enclave."
- "The demo shell runs as the same user as the profile, so it can spend against Odile's shared balance. It is not a tenant secret."
- "This demo comes back without you: no passphrase, no unlock step. The report refreshes every five minutes."

The sign-in page (Savio, 13 November 2026, card t_3d717ffc) carries the first
row above and nothing else: one **Sign in** button, the published `judge`
credential, no version credit. The tenant-machine, public-password and
shared-workspace rows are carried by the demo tenant's own `/verify`
(`deploy/demo-host/verify-lede.html`, served at `demo.odile.fyi/verify`), which
is their public home. The HQ app's `https://odile.fyi/verify` answers **302**
there (ODL-562): HQ's own guest is a different machine and has no tenant access
report. `web/verify.html`'s demo block, which quotes the tenant-machine row
verbatim, remains the HQ app's render; it is no longer served at
`odile.fyi/verify`, and HQ's own report is the JSON at
`https://odile.fyi/attestation`. `web/judge.html` carried the rows until
ODL-901 retired `/judge` to a 301 (Savio, 14 November 2026), and `README.md`
was simplified the same day to link the login page only. The no-nightly-reset
row stays approved here and has no public home until a card publishes it;
`deploy/demo-host/login.html` carries only the first row.

### First run and support

- "An invitation code registers exactly one Odile account and starts its fourteen-day trial. By default, an unused code expires fourteen days after it is generated; a used, revoked or expired code is refused before an account or a machine exists. A redeemed account and its machine keep running until you delete the account or Odile deletes it."
- "A machine is reserved for you. When you claim it, it is built and starts itself."
- "Claiming is a form and a confirmation. Then the machine builds itself: you check the report, sign in with the password you chose when you registered, and start."
- "Your Odile account holds your email and a hash of your password; that password opens your account page and, until you change it, your machine too."
- "Your password is the same at both places until you change it in one of them."
- "One recovery code resets both: your account password at the account page and your machine's sign-in on the machine. There is no emailed reset."
- "If you lose your recovery code there is no other way back: you start a new account, and the backup is lost with it."
- "The installer sends only the setup token and the instance id to odile.fyi to fetch the signed seed."
- "`odile-diag` bundles logs, versions, disk usage and service state. No password, no key, no prompt history, no file contents."
- "The agent runs as `odile` with sudo; it can read every file on the machine."
- "Invite and brief emails go out through our own mail server at mail.odile.fyi; it carries the message, never your disk."
- "The manifest is signed by Odile — provenance, not innocence."
- "Expiry and revoke block new logins. An open session keeps running until it exits or you kill it."
- "The grant log is written on the machine; a root shell can edit it."
- "A grant can read the mounted disk, every file, the agent's memory and past prompts, the sign-in hash, and the backup key the machine holds, derived from your recovery code."
- "It can add a LUKS keyslot or copy the volume key, so it can keep disk access after the grant."
- "Your slug is yours for the life of the tenant, so the URL stays the same."

### Money and place

- "The $12 inference allowance is included and hard-capped; at the cap the agent stops and tells you."
- "The machine is in Montreal, Canada. Backups are off-site."
- "When your account is deleted, the encrypted backup, if there is one, is kept 30 days, then deleted. Odile can delete it, not read it — unless an operator keeps a recovery code you entered at a password reset, which derives the backup key."

**Measured 28 November 2026 (ODL-938, card `t_7010af06`; published by
`t_66fcaa02`).** The place row's second sentence is true of the destination:
the nightly copy goes to a Hetzner Storage Box BX11 — id 709870, `hel1`
(Helsinki, Finland, the EU), a different provider, account and country from
the machine and from HQ — at `tenants/<slug>` over SFTP port 22, one
read-write and one read-only sub-account per tenant. The drill wrote the demo
tenant's own repository there (one snapshot, 515 files / 16,395,412 bytes;
repository 2,808,994 bytes), destroyed and rebuilt a machine from the signed
image, pasted the recovery file and restored that snapshot: `state.db` (19
sessions / 51 messages, integrity ok) and `cron/jobs.json` came back equal to
the T-0 dump, and the machine's own work was 6m08s. On the same box the
**nightly run** wrote a second snapshot: the machine's signed heartbeat
(received 2026-11-28T04:50:20Z, its Ed25519 signature verified against the
key registered 2026-11-18) reports `status: ok` at 03:03:38Z — the slug's
02:56 UTC slot — with snapshot `878f16ae…`, 16,401,722 bytes processed, and
the repository at 3,138,044 bytes. The privacy page's
destination cell is ADR-004 §4.4's sentence. The page does not imply the
bytes are in Canada: they are in Finland. `docs/evidence/a3-bx11-drill.md`
carries the measurements and the raw transcripts.

**Inference path and allowance (Savio, 13 November 2026; ODL-205 retired, card
t_7f339817; mechanism measured by ODL-567, 19 November 2026).** There is no
meter, no proxy and no per-request ledger in the path: one NEAR AI key per user
is deployed at provision, the machine calls `https://cloud-api.near.ai/v1`
directly with it from `/etc/odile/key.env` (0600 root), and `odile-agent` reads
it at start. The cap is the provider's per-key `spendLimit`, set at mint; the
$12-a-month allowance is credit on that key, topped up by Odile at the billing
anchor, and the "hard-capped" row above is that limit. At the limit the
provider refuses the request with `402 api_key_limit_exceeded`; at zero credit
it answers `402 no_limit_configured`. Either way inference stops, the machine
keeps running, and the agent reports the provider's message; a top-up is a
manual Stripe link in alpha.0. The check is post-charge, so the last admitted
request can cross the limit by up to its own cost — measured at a $0.05 limit
on 19 November 2026 (`2,180` nano-USD over;
`docs/product/SPIKE-near-key-api.md` §7). ODL-242 makes issue → top-up → zero
→ revoke real and proves the zero-balance message; until it lands the tenant
lifecycle is the model, not a measured behaviour.

**Held 17 November 2026 (card `t_ddcb00fc`): the allowance row is not
publishable.** `web/terms.html` lost its "The machine and the price" section on
14 November (`4b09cac`) and `web/faq.html` lost the inference-cost answer on
17 November (`c8fe39b`), so no web page carries the row; Savio is re-cutting the
machine-and-price details, and no replacement copy is invented here. Its proof
never ran either: ODL-242 (`t_8ec06788`) is still open — parked for A2's window
by the ODL-573 re-cut — so "at the cap the agent stops and tells you" is the
model, not a measured behaviour. §1a holds the row. It was live on the
installed help (`skills/odile-help/SKILL.md`), whose copy rides in the signed
installer (`installer/odile_install.py` and `release/odile_install.py`), until
`t_080f8a83` re-cut it — `a20566d`, merged at `6f4936b`: a re-embed and a
re-sign, release `2026.11.20-1` — and the help's bill answer now states
alpha.0's no-price line, so no public page, price home or installed surface in
the repo carries the v5 price or the held allowance. The *served* installer is
still the pre-re-cut build (`odile.fyi/odile_install.py`, `1d946c44…`,
1,503,889 B); `t_a5cd44ba` deploys from a clean `main` that carries the re-cut.
The support template's money copy left with `t_02310cbf` (`ddcde16`). The price is
not a deck row: it left the invite page (`web/claim.html`) and the support template
with `t_02310cbf` (`ddcde16`), and the ready email (`templates/emails/ready.txt`)
with ODL-581 (`238c22b`); `docs/MVP-V0.1.md` §0 now reads "Alpha.0 has no
price" and keeps the v5 $49/month in §8 marked **not current**. The ready
email's footer is
`Private alpha · Odile pays for the machine and the inference · no price`.
The alpha and ten-machine wording v3.9e retired on the site is gone from its
last home.

### Confidential computing

- "Memory is encrypted by the CPU. The hosting provider sees ciphertext."
- "The machine is an AMD SEV-SNP confidential VM. The report is served live at `/attestation`."
- "The boot is measured: firmware, kernel, initramfs and command line are hashed into a value the CPU signs."
- "The disk is encrypted with LUKS2. Its key is sealed to the measured boot."
- "Check the machine before you trust it: the verify page shows PASS or FAIL."
- "Each row is tagged: checked from your laptop, or read from the machine. A root shell can change the machine rows."

### Inference

- "Inference runs on NEAR AI's confidential cloud, inside a hardware enclave."
- "The model attestation report is available from NEAR AI's gateway, and your machine can fetch it."
- "Your prompts go from your machine to the enclave. They do not pass through Odile's servers."

### Data handling

- "No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page."
- "We store your email address, your payment record at Stripe, and the metadata needed to run your machine."
- "At HQ we hold your email, the record of your machine, a boot key with no private half, a hash of your password and a hash of your recovery code. Not the disk key. Not your password itself."
- "Your prompts are not used to train models, per our inference provider's terms." *(Conditional: publish only after NEAR AI confirms this in writing.)*

The inventory below is the exact item list the privacy page carries (ODL-243).
Each sentence names part of what the three rows above already cover, or a store
on the machine that the page's second table carries; none of them widens the
access model. The schema is the evidence: `tests/test_legal.py` fails when a
column in any store is missing from `web/privacy.html`.

- "The record of your machine is its slug, its provider id, its address, its plan, its expiry, the release the machine reports it installed (before the first boot report, the release it was ordered to boot), its state, its boot host key and the times it changed."
- "The waitlist keeps the email address, the day it arrived and the link in the confirmation; deleting the email address leaves the count."
- "The claim and setup tokens are kept as hashes; the token you were sent is not stored."
- "A heartbeat is a signed note from your machine: that it is up, its disk, uptime, spend and versions, the last backup, the last brief, and an upgrade's release and booked window. It carries no prompt and no file."
- "Your machine's NEAR AI key is one per user: the only inference credential on the machine, written at install and read by the agent."
- "A support grant is the reason, the start and the expiry at HQ, and a line in the log on your machine."
- "Stripe holds the card; Odile holds the customer id, the subscription id and whether it is paid."
- "The machine record stays after the machine is destroyed; the event log is append-only and holds no credential."
- "Our web server keeps no access log; mail logs keep email addresses, times and delivery status for four weeks."
- "The signup rate limit keeps a short hash of the IP address in memory for ten minutes; it never touches disk."
- "Support and abuse mail goes to help@odile.fyi and is read by a person; the target is an answer within 24 hours."

### Reliability

- "Runs around the clock. Uptime is published on the status page."
- "Backed up nightly. Rebuildable in under an hour — without a key."

### Reductions — the shorter form a surface may use

A reduction is one of the rows above, said for one surface; it is not a new
claim and no surface may coin a fourth wording. `docs/product/DECISION-one-recovery-code.md`
§4 carries the same table.

| Row | Where | Sentence |
|---|---|---|
| **D-12** | the account page's change form | "This changes your account password. Your machine's sign-in is unchanged; change it on the machine." (D-11) |
| **D-13** | `/forgot` | "Enter your email and your recovery code, then choose a new account password. This changes your account password only; your machine's sign-in is reset on the machine with the same code." (D-4) |
| **D-14** | the machine's reset page | "Enter the recovery code you saved at your first sign-in, then choose a new sign-in. This changes this machine's sign-in; your account password is reset at the account page with the same code." (D-4) |
| **D-15** | the register page | "One password opens your machine and your account page. Your first sign-in shows you a recovery code — keep it somewhere off the machine." (D-1, D-6) |
| **D-16** | the `/forgot` and account-page lost-code block, and the FAQ's support ladder | "Lost your code? There is no other way back: delete your account from your account page (or ask us to), then register again. The backup is lost with it." (D-5) |
| **D-17** | the account page's one line | "Your Odile password opens your machine too." (D-10) |
| **D-19** | the FAQ's answer 2, its support answer and §5's same answer | "A lost Odile sign-in is reset on the machine with your recovery code; HQ cannot reset your machine's sign-in." (D-4) |

### Privacy notice — the 2026-12-02 legal text

These are the sentences the rewritten privacy page carries (the notice's prose,
not its tables). They are approved as a block on 2 December 2026: the General
Counsel drafted them, the Product Lead owns this deck, and the verifier reviews
the page against them. They restate the rows above, add the controller and contact, the legal bases, the rights, the subprocessors, the transfers, the security, the AI and cookie notices, the age floor, the change procedure and the page's part in the agreement. They do not widen an access
row or a reliability row.

- "A person who kept the plaintext at registration could sign in with it until you change the machine's sign-in."
- "We hold your account data and the operational records needed to run your machine; we do not hold your disk key, your password, your prompts or your files."
- "You can ask us for a copy, correction, deletion, restriction, portability or objection, and you can complain to a regulator."
- "We keep mail logs for four weeks, and the signup rate limit in memory for ten minutes."
- "We keep the event log, the admin log and the invitation record after the account is deleted; they hold no password or key."
- "We delete or anonymise other data when the purpose ends."
- "If you believe a child has given us personal data, email help@odile.fyi and we will delete it."
- "The agent on your machine is an AI system."
- "Its output can be wrong, incomplete or out of date."
- "We get your account data from you, from your machine's heartbeat, and from Stripe when payments begin."
- "You must give us the account data to create an account; without it, we cannot provide the service."
- "We have not appointed a data protection officer; our privacy contact handles requests."
- "You are the controller of what is on your machine; Odile hosts it and cannot read it without a support grant."
- "For the prompts your machine sends to NEAR AI, Odile acts as your processor and NEAR AI is its subprocessor."
- "If you need a data processing agreement, email help@odile.fyi."
- "Odile is the controller of your account data."
- "This page explains what we hold, why, where it goes, and what you can ask us to do with it."
- "Version 1.0, 2 December 2026."
- "See also the terms of service."
- "We hold your account data and the records needed to build, run, back up and delete your machine."
- "We do not hold your disk key, your password, your prompts or your files."
- "This table names every field we hold at HQ, by its store and column."
- "NEAR AI processes your prompts in a hardware enclave under its own terms, which say it does not use them to train models."
- "NEAR AI is a US company; it does not publish the region where inference runs."
- "The backup is encrypted on the machine, and its key is derived from your recovery code; only you hold that code, except a support grant you make, which can read the key the machine holds."
- "The backup is in Finland."
- "Odile does not hold your disk key, your password, your prompts or your files."
- "Odile does not hold a standing key to your machine."
- "Odile cannot read the encrypted backup."
- "We keep your account data while your account is open."
- "You can ask us for a copy of your personal data."
- "You can ask us to correct it, delete it, restrict its use, object to its use, or port it."
- "You can ask us to stop using your data for direct marketing at any time."
- "You can complain to the Privacy Commissioner for Personal Data in Hong Kong, or to the regulator where you live."
- "To exercise a right, email help@odile.fyi."
- "We answer within 40 days for a Hong Kong data access or correction request, and within one month for a request under the EU or UK GDPR."
- "If we refuse, we will tell you why and how to complain."
- "We may need to verify your identity first."
- "We process your account data to perform our contract with you."
- "We process it to comply with law."
- "We process it for our legitimate interests in running, securing and improving the service."
- "Where we rely on consent, you can withdraw it at any time."
- "We do not use automated decision-making that produces legal or similarly significant effects about you."
- "The account cookie is strictly necessary, so the site shows no cookie banner."
- "We set no advertising or analytics cookie."
- "We share personal data only with these providers, with a regulator or court when the law requires it, and with a successor if the service is sold."
- "We do not sell your personal data or share it for cross-border behavioural advertising."
- "Your account data is held in Canada; the backup is in Finland; inference runs at NEAR AI."
- "Canada is the subject of an EU adequacy decision for organisations subject to PIPEDA; Finland is in the EEA."
- "NEAR AI's data processing agreement includes the EU and UK standard contractual clauses."
- "Where data leaves Hong Kong or the EEA, we use a lawful transfer mechanism."
- "The disk is encrypted with LUKS2."
- "Passwords and recovery codes are stored as scrypt hashes."
- "The account cookie is HttpOnly and signed with a key held on the server."
- "No method of transmission or storage is completely secure."
- "If a breach affects your personal data, we will tell you and the regulator when the law requires it."
- "The service is for people aged 18 and over."
- "We do not knowingly collect personal data from children."
- "We will email you before a change that matters to this page."
- "The new version and its date will appear here."
- "The controller is Odile, operated from Hong Kong."
- "Our privacy contact is help@odile.fyi."
- "If you are in the EEA or the UK, you can contact us at the same email address until we appoint a representative."
- "This page is part of the agreement between you and Odile; the terms of service govern the service."

## 1a. Held from the public pages — the row is approved, its proof or its landing has not run

`docs/product/CLAIMS-RECUT-STRICT.md` §6: the deck can carry a decided row
ahead of its proof; the landing card holds the page sentence until the drill.
ODL-466 (`docs/security/CLAIMS-VERDICT-strict.md`) is the verdict on each row.
A held row is published by the card named here, in a deck row that already
says what it will say. One row is held for a different reason: the allowance's
return to `web/terms.html` and `web/faq.html` waits on Savio's re-cut of the
machine-and-price details rather than on a card, while the money copy on
`web/claim.html` and the support template left with `t_02310cbf` (`ddcde16`),
the ready email's with ODL-581 (`238c22b`), and the installed help's with
`t_080f8a83` (`a20566d`, merged at `6f4936b`: a re-embed and a re-sign); its
cell says which half is which. ODL-217
(support grant) merged at `ebaf266` and
ODL-215 (backups and the restore drill) merged at `9f43829`, both on
13 November 2026;
**ODL-474 landed their sentences as v3.10 on 14 November 2026** — A9's backup
clause, the machine-dies answer, the reset/unlock answer's restore half, the
"Backed up nightly" row and A10's support-grant answer are published on
`web/faq.html`, `web/terms.html`, `web/claim.html` and the installed help
surface, and the installer now places `odile-support` and `odile-diag`.
**ODL-474's follow-up (`t_5f10dd14`) landed the retention row on 19 November
2026** — its then-current wording went on `web/privacy.html`'s retention list
and in `web/faq.html`'s "Where is the machine?" answer — and corrected the
privacy page's backup destination cell to "an SFTP storage box at HQ", because
ADR-004 §1 then measured the bytes on HQ's disk. **v3.11f re-cut that row on 30
November 2026** to A6's two choices (ODL-964, `7dee0ac`), and **v3.11g returned
it to 30 days on 1 December 2026** (Savio's answer to ODL-976, 06:52Z on
`t_e0eb0a1f`; card ODL-982): the two choices are A6's history, and both pages
carry the §1 *Money and place* row. **The place row's second sentence,
"Backups are off-site", landed on 28
November 2026 (`t_66fcaa02`)** after ODL-938's BX11 drill proved the destination with the
demo tenant's own repository on a Hetzner Storage Box in Finland: the box's
id, the repository and the drill's restore are in the §1 note and the
change-log row, and the privacy page's destination cell carries ADR-004
§4.4's sentence. The table below is what is still held.

**ODL-925 landed D-1's clause on 23 November 2026.** "It is the only
app-layer gate: no 2FA in alpha.0." is now on `web/first-visit.html`'s sign-in
footer (verbatim in D-1's sentence) and on `web/first-visit-preview.html`, the
two surfaces §1a's D-1 row named this card as the landing for; the row is
removed from the table below. D-3's wording and its §4.2/§2 variants landed
on 2 December 2026 (v3.12a): the homepage's trust strip carries the access row
verbatim, and the three held rows for the tail are removed from the table below.

| Held sentence or clause | Why it is held | Lands with |
|---|---|---|
| A3, the whole row | the seal wraps a keyslot key, not the volume key; the published image's key opens the tenant disk (§0.1) | `t_28dda3b7` |
| A4, "The disk key is sealed to the measured boot, and no one at Odile holds it." | the disk key is the build key (§0.1) | `t_28dda3b7` |
| D-8, "Not the disk key" | the disk key is recoverable from the published image (§0.1) | `t_28dda3b7` |
| §3 disk row, "its key is sealed to the measured boot" | a keyslot key is sealed, not the disk key (§0.1) | `t_28dda3b7` |
| §4.3, "No human keyslot; the seal." / "Odile never had a key or a passphrase." | Odile built the keyslot passphrase and published it on the image; the master key is the build key (§0.1) | `t_28dda3b7` |
| §4.8, "The host sees ciphertext" | the disk half: the host holds the bytes and the published image's key opens them (§0.1) | `t_28dda3b7` |
| gap 3, "A changed image or firmware breaks the seal; the machine is rebuilt." | a changed image carrying the recovered key reads the disk without the seal (§0.1) | `t_28dda3b7` |
| "Can Odile log in to my machine?", "We can stop or delete the machine, but we cannot read it." | the disk half (§0.1) | `t_28dda3b7` |
| "Can Servury read my disk?" | the disk half (§0.1) | `t_28dda3b7` |
| "We can stop it. We cannot read it." | the disk half (§0.1) | `t_28dda3b7` |
| "On a tenant machine, Odile cannot read the disk, the prompts or the files; a support grant can." | the disk half (§0.1) | `t_28dda3b7` |
| "Memory is encrypted by the CPU. The hosting provider sees ciphertext.", the second sentence | the disk half (§0.1) | `t_28dda3b7` |
| "Can you reset my sign-in or unlock my disk?", the "unlock my disk" half | the disk key is the build key (§0.1); the restore half landed with ODL-474 (v3.10) | `t_28dda3b7` |
| §1 Money and place, the whole allowance row, "The $12 inference allowance is included and hard-capped; at the cap the agent stops and tells you."; and §5 "What does inference cost?", the whole answer, which carries it verbatim | the price and the allowance are Savio's and he is re-cutting the machine-and-price details; the web pages that carried it are gone (`4b09cac` on 14 November, `c8fe39b` on 17 November), and its proof never ran — ODL-242 (`t_8ec06788`) is still open, parked for A2's window. It was live on the installed help (`skills/odile-help/SKILL.md`, embedded in `installer/odile_install.py` and the signed release copy `release/odile_install.py` — a re-cut there is a re-embed and a re-sign) until `t_080f8a83` re-cut it (`a20566d`, merged at `6f4936b`, release `2026.11.20-1`); after that cut the held sentence rides on no live surface in the repo, which is why the row stays held, not live. The support template's money copy left with `t_02310cbf` (`ddcde16`). | The allowance's return to `web/terms.html` and `web/faq.html` — **no card yet**; it waits on Savio's re-cut of the machine-and-price details, and the row returns verbatim or re-cut. The price homes are re-cut — the ready email with ODL-581 (`238c22b`), `web/claim.html` and `templates/emails/support.md` with `t_02310cbf` (`ddcde16`) — and the installed help's re-cut landed as `t_080f8a83` (`a20566d`, merged at `6f4936b`); the served installer (`odile.fyi/odile_install.py`, still `1d946c44…`, 1,503,889 B) reaches it when `t_a5cd44ba` deploys from a clean `main`. |

### Retired by v3.13, still published until `t_6b4d8cc5` lands

The rows above are the approved copy. The sentences in this table are **not
approved copy**: they are the user-facing words the pages, the kit, the emails
and the installed help still carry at this head, quoted so a reader can map a
published sentence to the row that replaces it. Code literals, dated records and
runbooks are not quoted here: the census (`docs/evidence/t_2ba7816a/CENSUS.md`)
names them as `CARRIER`, `CODE` or `RECORD`, and names `t_6b4d8cc5` against each
carrier file. `t_6b4d8cc5` retires every row below in one release cut — it
re-embeds the tenant page, the skill and the installer, re-signs the pair and
cuts the release — and no new surface may use them. The landing is one cut
because the machine's page still serves a download until the mechanism variable
lands; publishing the new words ahead of it would be a page that asks for
something the service does not accept.

| Sentence still published | Where | Replaced by |
|---|---|---|
| "A recovery code and a recovery file are the way back: the code resets your sign-in, the file opens your backup. Your first visit gives you both; keep them off the machine. While the machine is still running, the agent can replace the code and show you the new one." | `web/faq.html`, `web/first-visit.html`, `web/terms.html` (a variant), `templates/recovery-kit.md`, `skills/odile-help/SKILL.md` | the A9 row above |
| "You are responsible for everything done through your account and for keeping your password, recovery code and recovery file safe. The recovery code resets your sign-in; the recovery file opens your backup. Your first visit gives you both. Keep them off the machine. While the machine is running, the agent can replace the recovery code and show you the new one." | `web/terms.html` | the terms row above |
| "The recovery file holds the backup password and the certificate fingerprint." | `web/terms.html`, `docs/FAQ.md`, `templates/recovery-kit.md`, `templates/README.md`, `skills/odile-help/SKILL.md` | deleted; the account page shows the fingerprint |
| "Save these two things"; "Your recovery file"; `{{RECOVERY_FILE}}`; "I have saved the code and the file" | `web/first-visit.html` (`<!--done-->`, `<!--replaced-done-->`), `web/first-visit-preview.html` | "Save your recovery code"; the code alone; "I have saved the code"; D-6's note; no download, no file label |
| "Paste the recovery file you saved at your first sign-in. It opens your backup." with a `Recovery file` textarea (`name="recovery"`) | `web/first-visit.html` (`<!--restore-->`) | "Type the recovery code you saved at your first sign-in. It opens your backup." with one code field; a pasted file is refused by the code grammar |
| "Download your recovery file"; "Enter the recovery code you saved at your first visit. This file holds your backup password."; "Show the download"; "Your recovery file is ready."; "Download it now, before you close this page." | `web/first-visit.html` (`<!--recover-->`, `<!--recovery-done-->`), the `/first-visit/recovery` route | **deleted** with the routes |
| "The recovery file from your first visit is odile-recovery-{{slug}}.txt; it is a different file, and it holds the backup password." | `templates/recovery-kit.md:18-19` | "Your recovery code is the one thing to keep: it resets your sign-in and opens your backup. The first sign-in shows it once. This kit is the machine's facts, its keys and the measurement — it is not the key to the backup." |
| "The same code fetches your recovery file at {{url}}/first-visit/recovery." | `templates/recovery-kit.md:62` | deleted (the route retires) |
| "The recovery file opens your backup. Download your copy on the first visit and keep it off the machine: it is your only copy of the backup password. It holds the backup password and this machine's certificate fingerprint. The machine keeps its own copy while it is still running, so the agent can show you the file." | `templates/recovery-kit.md:73-77` | deleted; the fingerprint is on the account page |
| "…the URL and the recovery file's name stay the same. Ask the agent on the new machine to restore the backup with your recovery file." | `templates/recovery-kit.md:82-84` | "…the URL stays the same. On the rebuilt machine, type your recovery code; it opens the backup." |
| "The recovery kit, and the recovery file"; "Two different files"; "the recovery file (`/etc/odile/recovery.txt`)"; "carries the backup password and the certificate SHA-256"; "The file is the only copy of the backup password."; "While the machine is running the agent can show you the file:"; `sudo cat /etc/odile/recovery.txt` | `templates/README.md:40-58` | "The recovery kit, and the code" — the kit is the machine's facts; the code is the only secret; the machine holds the key in `/etc/odile/repo-key` (0600) |
| "We rebuild it; you ask the agent to restore last night's backup with your recovery file — the one you downloaded on your first visit. If the machine is still running and you lost your copy, ask the agent to show you the file. Target under an hour; your last day may be lost. The drill is practiced before you get a machine." | `web/faq.html`, `docs/FAQ.md`, `templates/emails/support.md`, `skills/odile-help/SKILL.md` | §5's machine-dies answer above |
| "We rebuild it; you ask the agent to restore last night's backup with the recovery file."; "If it is, the agent can show the recovery file again."; "Keep the recovery file; it restores last night's backup"; "We rebuild it; the recovery file restores last night's backup" | `docs/FAQ.md` (§3's short answer and Ask first, the step-5 rebuild, the never-goes table, the moment table) | §5's machine-dies answer above |
| "A grant can read the mounted disk, every file, the agent's memory and past prompts, the sign-in hash, and the backup password if the recovery file is still on the machine." | `web/faq.html`, `docs/FAQ.md`, `templates/emails/support.md`, `skills/odile-help/SKILL.md` | A10's grant row above |
| "Ask the agent to run `odile-diag` and email the bundle to help@odile.fyi. If that is not enough, ask it to run `odile-support grant --hours 24`; it prints the expiry and the revoke command, and every session is logged. A grant is a handover: it can read the mounted disk, every file, the agent's memory and past prompts, the sign-in hash, and the backup password if the recovery file is still on the machine. Expiry and revoke block new logins; an open session keeps running until it exits. A root shell can add a keyslot, copy the volume key, or leave a service behind, so ask the agent to check `authorized_keys`, `cryptsetup luksDump` and `crontab -l` after revoke. The grant log is written on the machine; a root shell can edit it." | §5's support answer in `web/faq.html`, `docs/FAQ.md`, `templates/emails/support.md` and `skills/odile-help/SKILL.md` | §5's support answer above |
| "The backup is encrypted on the machine, and only you hold its password, except a support grant you make while the recovery file remains on the machine."; "The backup is encrypted on the machine, and only you hold its password, except a support grant you make while the recovery file remains on the machine. The password is generated on the machine. The recovery file holds the backup password and the certificate fingerprint." | `web/terms.html`, `web/privacy.html` | the privacy row above |
| "The recovery file / backup password and certificate fingerprint / to restore, and to pin the certificate / kept on your machine, root only; a copy is downloaded to you on your first visit" | `web/privacy.html` (the inventory table) | "The backup key file `/etc/odile/repo-key` / to back up and restore; derived from your recovery code / root-only on your disk, until the machine is deleted" |
| "Your slug is yours for the life of the tenant, so the URL and the recovery file's name stay the same." | `templates/recovery-kit.md`, `docs/CLAIMS.md` §1 | the slug row above |
| "If you lose your recovery code there is no other way back: you start a new account, and a backup is the only way to bring the files." | `web/account.html`, `web/forgot.html`, `docs/FAQ.md`, `templates/recovery-kit.md`, `skills/odile-help/SKILL.md` | D-5 and D-16 above |
| "Lost your code? There is no other way back: delete your account from your account page (or ask us to), then register again. Your backup is the only way to bring the files." | `web/account.html`, `web/forgot.html` | D-16 above |
| "We can stop or delete the machine (availability, not confidentiality); we control DNS for your slug (pin the certificate fingerprint in your recovery file — the one your machine first served; a renewal changes it) and we can set a different boot image from the panel (detectable via the measurement — compare it to the Measurement line in the recovery kit attached to your ready email before you sign in). A changed image or firmware breaks the seal; the machine is rebuilt." | `web/faq.html`, `web/verify.html`, `web/verify-public.html`, `templates/verify.html` | §3 item 3 above |
| "The certificate fingerprint is in your recovery file (A9), not on `/verify`." | §4.4 above | "on your account page (A9), not on `/verify`" |
| "Neither has a copy at HQ; the recovery file stays on the machine." | `skills/odile-help/SKILL.md` | "Neither has a copy at HQ; the backup key is derived on the machine from the code." |
| "Afterwards you paste the recovery file you saved at your first sign-in, then sign in." | `templates/emails/upgrade-booked.txt` | "Afterwards you type the recovery code you saved at your first sign-in, then sign in." |

One decision in v3.9 is **not** a hold, and it is recorded here so the table
stays a list of sentences a card will publish:

- **"Claiming takes 3 minutes" is dropped, not held.** The claim page's timing
  was never clocked and BRAND forbids an unmeasured number (ODL-466 §2). The row
  and the page now say "Claiming is a form and a confirmation."

**Machine proofs for this cut, and what is pending.** D-1, D-2, D-9, D-10 and
D-11 are proved by the tenant's `/verify` sign-in-hash row and by
`accounts.password_hash` — a scrypt verifier the gate accepts only the typed
password against (§4.11; the comparison is two-sided, and the endpoint's `401`
is the anonymous status). D-3 is proved by `/verify`'s operator-key row. D-6 and D-20 are proved by the machine's reset page
(`/first-visit/reset`, ODL-579) and the stable-code copy ODL-926 writes. D-7 and
D-18 are proved by the claim and ceremony pages and the `/verify` report. D-5 is
the support path (§3.4) and has no machine row. **Pending:** D-4's account half
and D-8's "hash of your recovery code" need ODL-578's `/forgot`, the
`accounts.recovery_hash` column, the receiving endpoint and their transcript;
they are published because the model is decided and A5 lands before a tester can
use `/forgot`, and the proof joins the deck at ODL-578's merge.

The two status rows were re-cut, not held: ODL-467 removed owner-waiting from
the uptime sentence and from the status-page sentence, and the page's uptime
math no longer carries an owner-wait bucket. `templates/status.html` and
`web/terms.html` carry the decided text above; `status/status.py` counts
`ready` time only, and `app.py` serves the page at `/status`.

---

## 2. Forbidden

<!-- claims-lint:off -->

| Never say | Why | Say instead |
|---|---|---|
| "unhackable" | Nothing is | "Hardened; here is what it does and does not protect" |
| "zero-knowledge" | The host runs the console; Odile controls DNS and can stop the machine | "Operator-blind; host-blind at rest" |
| "anonymous" | Email + payment | "No name, no phone, no KYC" (only if true of the flow) |
| "trustless" | You trust AMD, NEAR, Servury and Odile's provisioning | "Verifiable" |
| "military-grade encryption" | Meaningless | "AES-256-XTS for disk, SEV-SNP for memory" |
| "provably private" | Only parts are proven | "Measured boot; live attestation; published evidence" |
| "we hold your keys" | False in alpha.0 | "There is no user key; the password you chose is the only sign-in." |
| "we can log in" | False by default | "No one at Odile holds a key to your machine" |
| "operator access" as a feature | It is the thing we removed | "User-only access" |
| "no one can access your machine" | The host console exists | "No one at Odile holds a key to your machine" |
| "we can't see your data" | We see metadata and can stop the machine | "We cannot read the disk or the prompts" |
| "your data never leaves the machine" | It goes to inference | "Prompts go only to the inference enclave" |
| "fully audited" | One external audit, scoped | "Audited for X; findings published" |

Lint list: `unhackable`, `zero-knowledge`, `zero knowledge`, `trustless`, `military-grade`, `provably private`, `we hold your keys`, `we can log in`, `operator access`, `no one can access`, `can't see your data`, `cannot see your data`, `never leaves`.

Retired from this list on 2026-11-14: `full privacy` — it was banned because no
row carried it. Savio made it his own landing sentence (v3.9d), so the row now
approves it verbatim and a generic ban would only flag the page the deck allows.

<!-- claims-lint:on -->

---

## 3. The three gaps we state before anyone asks

Put these in the FAQ and on `/verify`, in this order:

1. **"The app layer is not hardware-measured yet."** Measured boot covers firmware, kernel, initramfs and command line. Hermes, the installer and the skills are pinned by a signed manifest and a published hash, but the CPU does not measure them. The installer is signed, inspectable and audited at handoff for keys, passwords and keyslots; only a measured image can prove there is no hidden backdoor. The manifest records the machine as provisioned; anything you install afterwards is yours.
2. **"The console passes through the host."** Serial and VNC can be watched. Never type a secret there; the sign-in goes over TLS to the guest, after the report checks out.
3. **"Odile keeps three powers."** We can stop or delete the machine (availability, not confidentiality); we control DNS for your slug (pin the certificate fingerprint on your account page — the machine reports it, and a renewal changes it) and we can set a different boot image from the panel (detectable via the measurement — compare it to the Measurement line in the recovery kit attached to your ready email before you sign in). A changed image or firmware breaks the seal; the machine is rebuilt.

> **15 November 2026 — the boot-image mechanism is broader than the panel; no
> approved sentence changes.** The third power is unchanged: whoever holds the
> reseller key for the account chooses the image the node starts, the node
> checks the declared SHA-256 at every start, and the user's check — compare the
> measurement to the Measurement line in the recovery kit attached to your ready
> email before the sign-in — is what makes a swap detectable. What is broader is
> the route: the image is also set by
> `POST ?action=boot-image&id=…` with `{"url","sha256"}` (exercised
> 2026-11-12T20:08:03Z; `docs/architecture/ADR-image-vs-installer.md` §15.1),
> and that path appends nothing to any Odile log. The panel stays the route for
> an account with no reseller key, and the **disk** image is still panel-only
> (`?action=disk-image` → 404). The sentence is not re-cut here: it is true in
> substance, and its copies on `/verify` and in the installed help travel inside
> the signed installer (`installer/embed_verify.py`), so changing two words is a
> re-embed, a re-sign and a release cut. The next signed-installer release cut
> adds "or the API" to this row and every surface in one commit. Ruling by the
> Product Lead, card `t_bf99b807`; verifier review.

---

## 4. Evidence, with commands

Each claim has a check the user runs **on their own machine**, as root.

The access rows' evidence verdict is `docs/security/CLAIMS-VERDICT-strict.md`
(ODL-466), read against the first tenant (ODL-332, `docs/evidence/m1-tenant.md`).
A row it marks BLOCK is listed in §1a with the card that will prove it.

### 4.1 Zero usable user keys.

```sh
cat /root/.ssh/authorized_keys      # after boot
ssh-keygen -lf /root/.ssh/authorized_keys
```

`authorized_keys` shows the throwaway public key from the measured command line
(`/proc/cmdline`), and `ssh-keygen -lf` shows its fingerprint. Its private half
was never written, so no one can use it. There is no user key, no operator key,
no shared account.

### 4.2 No root password, no operator account

```sh
passwd -S root                     # L or NP, not P
sshd -T | grep -i '^passwordauthentication'   # no
getent passwd | grep -i odile      # only the agent's unprivileged user, if installed
```

Servury's panel has no guest agent and cannot reset root. There is no
operator account; the password you chose is the only sign-in, unless you grant
support (§4.7).

### 4.3 No human keyslot; the seal.

```sh
lsblk -f                                  # find the LUKS device
cryptsetup luksDump /dev/<luks-device> | sed -n '/Keyslots:/,/Tokens:/p'
```

`cryptsetup luksDump` shows no passphrase keyslot; the volume key is sealed to
the measured boot and unsealed by the initramfs hook on every boot. Odile never
had a key or a passphrase.

### 4.4 The boot was measured, and you checked it before you signed in.

The `/verify` page shows, per boot: the measurement, the seal policy, zero usable
user keys, the sign-in hash and no operator key, read from your own machine.
The raw report at `/attestation` carries the release id and the
command line that was measured. Compare the measurement to the Measurement line
in the recovery kit attached to your ready email. The certificate fingerprint is
on your account page (A9), not on `/verify`. The optional deeper check is the
verifier bundle, from your laptop:

```sh
curl -fsSLO https://odile.fyi/odile-verify.tar.gz
echo '9f894ee4370487f032a9f929c703dde021bd874276cf16301436c0e056313768  odile-verify.tar.gz' | sha256sum -c -
tar xzf odile-verify.tar.gz
cd odile-verify && ./odile-verify --expect <measurement from your recovery kit> https://<slug>.odile.fyi
```

It prints PASS or FAIL, and the hash line proves you got the tarball this
command names. On macOS, `shasum -a 256 -c -` reads the same hash line. A
tenant's report names another chip than the demo's, so the verifier fetches
that report's own VCEK from AMD's KDS and checks it against the pinned ARK; the
machine's release selects its entry in the pin. On PASS, open the URL and sign
in with the password you chose when you registered. The independent rebuild is
§4.5 (`sev-snp-measure` + `snpguest`).

### 4.5 This is a genuine SEV-SNP guest

```sh
curl -s https://<slug>.odile.fyi/attestation | jq '{measurement, report_version, fetched_at}'
```

Rebuild the expected digest from the published release. The tenant boots a UKI —
one signed file holding the kernel, the startup system and the command line — so
the measurement is over the UKI, not over a loose kernel and initrd:

```sh
curl -fsSLO https://odile.fyi/releases/m1/odile-tenant.efi
sha256sum odile-tenant.efi        # 5cb31808… — the UKI the Measurement line in your recovery kit was made from
curl -fsSLO https://servury.com/downloads/blackbox/2026.11.1/OVMF.amdsev.fd
sha256sum OVMF.amdsev.fd          # 8731846c… — Servury's published 2026.11.1 firmware
sev-snp-measure --mode snp --ovmf OVMF.amdsev.fd \
  --kernel odile-tenant.efi --vcpus 4 --vcpu-type EPYC-v4 --guest-features 0x1
# 9f01725a… — the Measurement line in the recovery kit attached to your ready email
```

It must equal `measurement` in the report. Verify the report signature with
`snpguest` against the AMD VCEK chain.

### 4.6 The installer and app manifest

```sh
curl -s https://<slug>.odile.fyi/manifest | jq
sha256sum /usr/local/bin/odile-install.sh   # compare with manifest.installer_sha256
```

The first boot places the exact release installer at
`/usr/local/bin/odile-install.sh` (0755, root) and the signed manifest at
`/etc/odile/manifest.json` with its `.sig`; `/manifest` serves the signed bytes,
so `sha256sum` equals `manifest.installer_sha256`.

The manifest lists the Hermes commit, package versions, skill hashes, installer hash and model pin. It is signed with Odile's Ed25519 key; the public key is in your recovery kit and at `https://odile.fyi/odile-signing-key.pub`. This is an operator signature, not a hardware measurement — see gap 1.

### 4.7 Support access is off

```sh
odile-support status               # "no grant"
grep -c odile-support /root/.ssh/authorized_keys   # 0
```

When you grant it:

```sh
odile-support grant --hours 24     # prints the expiry and the revoke command
odile-support revoke
```

The grant is logged in `/var/log/odile-support.log` and shown on `/verify`.

### 4.8 The host sees ciphertext

```sh
dmesg | grep -i "Memory Encryption"
# Memory Encryption Features active: AMD SEV SEV-ES SEV-SNP
```

### 4.9 No trackers

```sh
curl -sI https://odile.fyi/ | grep -i content-security-policy
# default-src 'none'; ...
```

### 4.10 The brief is signed and sent by Odile's own mail server

Open the brief in your inbox and choose **Show original**. The headers show the
message was signed by us and handed straight to your provider's MX:

```
Authentication-Results: mx.google.com;
  dkim=pass header.d=mail.odile.fyi; spf=pass smtp.mailfrom=mail.odile.fyi;
  dmarc=pass header.from=mail.odile.fyi
DKIM-Signature: v=1; a=rsa-sha256; ... d=mail.odile.fyi; s=odile; ...
Received: from mail.odile.fyi (mail.odile.fyi [2001:0db8:0:1c9::1]) by mx.google.com ...
```

Check the signing key and the server:

```sh
dig +short TXT odile._domainkey.mail.odile.fyi
dig +short MX mail.odile.fyi
```

`mail.odile.fyi` publishes an IPv4 and an IPv6 address
(`docs/runbooks/email.md` §3.2), and the relay prefers IPv6, falling back to
IPv4 when the destination publishes no IPv6 address or the IPv6 connection
fails. The sample above shows the IPv6 one; a copy carried over IPv4 shows that
address instead. Either way the `Received` line goes from `mail.odile.fyi` to
the recipient's MX; there is no third-party relay between them. Our mail server
is the only hop it adds, and it carries the message, not the disk.

### 4.11 The sign-in is yours; HQ holds a hash of your password, never the password

```sh
grep -o 'HERMES_DASHBOARD_BASIC_AUTH[A-Z_]*' "$HERMES_HOME/.env"
# HERMES_DASHBOARD_BASIC_AUTH_USERNAME, ..._PASSWORD_HASH, ..._SECRET
H=$(sed -n 's/^HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=//p' "$HERMES_HOME/.env")
echo "$H"        # scrypt$16384$8$1$... — a verifier, not the password
curl -s -o /dev/null -w '%{http_code}\n' https://<slug>.odile.fyi/api/sessions   # 401 — the anonymous status
```

The sessions endpoint answers `401` to every request that is not a signed-in
session: that is the anonymous status, not a verdict on what the request
carries. What proves the value in the file opens nothing by itself is the
comparison the gate makes: it recomputes scrypt from what you type, so a
password is accepted against its own hash and the stored verifier, typed as the
password, is refused. The `.env` holds a username, a scrypt verifier and a
session secret — never the password. HQ's `accounts.password_hash` is the same
verifier when the machine is built (D-11; after that the two change separately),
and HQ keeps no plaintext password: the sign-in is yours; HQ holds a hash of
your password, never the password.

---

## 5. Support answers

**"Can Odile log in to my machine?"** No. There is no user key and no private key for us to hold, no root password, no disk passphrase. We can stop or delete the machine, but we cannot read it.

**"What is the boot key?"** A public key in the measured command line whose private half was thrown away. It is plumbing, not a credential.

**"What is the Odile sign-in?"** The username and password that open your workspace. You chose it when you registered; the machine holds a hash of it. A lost sign-in is reset with your recovery code. HQ cannot reset your machine's sign-in.

**"Do I need the boot key?"** No. You never see it. The boot is sealed.

**"Can you reset my sign-in or unlock my disk?"** Not the machine's sign-in. There is no escrow and no passphrase. A lost Odile sign-in is reset on the machine with your recovery code; HQ cannot reset your machine's sign-in. Your account password is reset at the account page with the same code. If the disk will not open, the machine is rebuilt and you restore from your backup.

**"Can Servury read my disk?"** After your first boot, no. Memory is encrypted by the CPU and the disk is LUKS2; they see ciphertext. They run the console, so never type a secret there.

**"What happens after a reboot?"** It starts itself. The disk key is sealed to the measured boot, so no one unlocks it; a repeating job that was due runs once when it comes back up.

**"Can you fix something for me?"** Ask the agent to run `odile-diag` and email the bundle to help@odile.fyi. If that is not enough, ask it to run `odile-support grant --hours 24`; it prints the expiry and the revoke command, and every session is logged. A grant is a handover: it can read the mounted disk, every file, the agent's memory and past prompts, the sign-in hash, and the backup key the machine holds, derived from your recovery code. Expiry and revoke block new logins; an open session keeps running until it exits. A root shell can add a keyslot, copy the volume key, or leave a service behind, so ask the agent to check `authorized_keys`, `cryptsetup luksDump` and `crontab -l` after revoke. The grant log is written on the machine; a root shell can edit it.

**"What happens if the machine dies?"** We rebuild it; you type your recovery code on the rebuilt machine and it restores last night's backup. There is no file to find: the code is the only thing to keep. Target under an hour; your last day may be lost. The drill is practiced before you get a machine.

**"Can I install anything?"** Yes. It is a Debian machine and you are root.

**"Where does the model run?"** In NEAR AI's confidential cloud, in a hardware enclave. Your prompts go from your machine to the enclave. They do not pass through Odile's servers.

**"What does inference cost?"** The $12 inference allowance is included and hard-capped; at the cap the agent stops and tells you. *(Held 17 November 2026, card `t_ddcb00fc`: this answer is the §1 Money and place allowance row, held in §1a; the installed help's moment 4 is re-cut to alpha.0's no-price answer — card `t_080f8a83` (`a20566d`, merged at `6f4936b`, a re-embed and a re-sign) — and the support template's copy left with `t_02310cbf` (`ddcde16`); the answer returns with the row when Savio re-cuts the machine-and-price details.)*

**"Where is the machine?"** The machine is in Montreal, Canada. Backups are off-site. When your account is deleted, the encrypted backup, if there is one, is kept 30 days, then deleted. Odile can delete it, not read it — unless an operator keeps a recovery code you entered at a password reset, which derives the backup key.

**"What do you store?"** We store your email address, your payment record at Stripe, and the metadata needed to run your machine. At HQ we hold your email, the record of your machine, a boot key with no private half, a hash of your password and a hash of your recovery code. Not your password itself.

**"Do you track me?"** No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page.

**"Do you train on my data?"** No — per our inference provider's terms. (Do not publish until the written confirmation is on file.)

---

## 6. Change log

| Date | Change | By |
|---|---|---|
| 2026-11-05 | First version; claims aligned to V0.1 scope | Savio |
| 2026-11-05 | v2: user-only access; no operator key or escrow; support by grant; reboot waits for owner; three gaps replace two | Savio |
| 2026-11-05 | v3: M-1 review; support is a root-shell handover; grant cannot reach the initramfs after reboot; recovery file copied off and shredded; jobs run on unlock; claim fingerprint and second-copy gate; mail relay and agent privilege stated | Savio |
| 2026-11-05 | v3.1: add the Webapp-password gate and `odile-diag` bundle rows (ODL-094 R1-S6 decision) | Savio |
| 2026-11-06 | v3.2: add the /verify row-provenance row (ODL-095 R2-S1; owner direction) | Savio |
| 2026-11-06 | v3.3: self-hosted mail; the brief goes out through our own mail server; the relay row is replaced, and §4.10 carries the header/DNS check (D-002) | Product lead |
| 2026-11-07 | v3.4: Model A access re-cut — the **boot key** and **your Odile sign-in** enter the deck as named rows (§1 Access, §1 First run, §4.11), the Webapp-password row is re-cut to the sign-in, HQ's custody is stated, and the FAQ rows (alpha, cost, storage, tracking, the three boot/sign-in questions) are added. Sources: ODL-309 answer A (2026-11-06/07), `docs/product/RECUT-2026-11-07-model-a.md` §1–§2, `docs/MVP-V0.1.md` §0/§7. By ODL-237. | Product lead |
| 2026-11-07 | v3.4a: the grant row's "Webapp password hash" is aligned to "sign-in hash", and the FAQ's short version and meta description use the scoped no-login row (the read-through's accepted fix, applied to the page). ODL-237 review fix. | Product lead |
| 2026-11-08 | v3.5: demo-scope rows for the MH judge path (ODL-329): the demo machine, sharing and reset, the public password, the HQ inference path, the readable demo key, and the reboot/refresh. The tenant access row is scoped to "a tenant machine" so the demo cannot make it false. Wording is from `docs/product/REVIEW-UX-2026-11-07.md` §5 and §9. Approved on card t_cf01ae14 by the Product lead (2026-11-08) under `docs/AGENT-ORG.md` §3; a rejected row is deleted, never softened. Numbered v3.5 at the ODL-237 merge: two entries had claimed v3.4. | Product lead |
| 2026-11-08 | v3.6: the data inventory for the M4 legal pages (ODL-243) — machine record, waitlist, tokens-as-hashes, heartbeat, meter, grants, Stripe, retention and the two log rows — plus the 24-hour abuse-answer target. Every row restates the existing "what we store" rows; the access model is unchanged. `tests/test_legal.py` binds the list to the 13 tables, and `tests/test_claims.py` binds `web/privacy.html` to this section. Deck edit by the Product lead under `docs/AGENT-ORG.md` §3 (claims deck: Product lead + verifier review). | Product lead |
| 2026-11-08 | v3.6a: ODL-243 review fixes, wording only — the signup rate-limit datum is named as the **IP address** the code hashes (not "the address", which reads as the email elsewhere on the page), and the tenant no-read row is scoped "On a tenant machine" so the demo, whose key Odile holds, cannot make it false. No new claim; the access model and the demo rows are unchanged. Product lead under `docs/AGENT-ORG.md` §3, verifier review. | Product lead |
| 2026-11-09 | v3.6b: §4.4's command block only — the `curl` now names the unversioned verifier path Servury documents (the per-release path 404s for 2026.11.1), fails on a non-200 instead of saving the error page, and prints the audited sha256 `8c937f02a94e83e7618a98b16a961a0f09b309cefa4100abc1f05e994df30f97` for `sha256sum blackbox-verify` to compare; the fetched file is byte-identical to `blackbox-images/tools/blackbox-verify` in the 2026.11.1 source tarball (checked 9 November 2026). No approved sentence changed; if Servury republishes the verifier, this line moves with the hash in the same commit. ODL-402. | Product lead |
| 2026-11-10 | v3.7: the demo reset row is narrowed to the mechanism — the workspace returns to its starting files and the sessions are cleared — after ODL-391 measured that the 00:00 UTC reset never touches `cron/jobs.json`, `memories/` or `SOUL.md` while the demo's own seeded welcome already promised only the workspace (`docs/product/DECISION-demo-reset-scope.md`, card t_c1a51444). By the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-10 | v3.8: the demo inference row loses "it can read the demo's NEAR key and" — ODL-391 moved the key into `odile-demo-meter.service` (`/etc/odile-demo/meter.env`, 0600 root), so the demo shell can still spend against Odile's shared balance but a judge can no longer read the key (`/api/env/reveal` 404, `cat` Permission denied). The rest of the row is unchanged (no new sentence, no access-model change). §4.4's command block gains the macOS `shasum -a 256` substitution the recovery kit already carries (`templates/recovery-kit.md:46`), from the ODL-402 review note; no approved sentence changed by it. Card t_350b1643; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-13 | v3.8b: the demo moved to the tenant (ODL-503) — the demo-machine rows now name **Odile's tenant machine** (boot key held by Odile, no nightly reset) and the inference row no longer says the prompts pass through HQ; the judge page and README carry the same sentences and link the tenant's own /verify. Drafted by the Builder on card t_1840dfc2 from Savio's 2026-11-13 instruction ("this is Odile's tenant machine and Odile holds its boot key"); **approved verbatim by the Product lead on 2026-11-14 on card t_6b1ad2e7** under `docs/AGENT-ORG.md` §3. Measured at approval (2026-11-14 02:33–02:47Z): `demo.odile.fyi` resolves to the tenant `203.0.113.87`; `/verify` is `/attestation` at `9f01725a…f137` (SEV-SNP, report v5, 1184 B); the judge signs in with the published password, `/api/sessions` lists the shared sessions (64 at measurement, the seed among them) and the seed answers; the model route is Near AI direct (`https://cloud-api.near.ai/v1`, the one `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`, no meter token); `check_demo_public.py --password-file` passed 41/41 at approval (the check at `37372d4`). The HQ `web/verify.html` `<!--demo-->` lede still says "It is not a tenant machine" and is re-cut to this row on t_781fc5cb; the same page's "resets daily at 00:00 UTC" note is t_9c2d31f1. | Product lead |
| 2026-11-10 | v3.8a: the machine-record inventory row names **the release the machine was ordered to boot** — ODL-398 added `tenants.release` and `tenant_state.release`, and `web/privacy.html` already discloses the pinned release in the approved machine-record row; this closes the one-item gap the Designer's brand review found in §1's "exact item list the privacy page carries". No page change, no access-model change, no new sentence outside the row. Numbered v3.8a, not v3.9: v3.9 is the decided strict-bar access re-cut (`docs/product/CLAIMS-RECUT-STRICT.md`, ODL-461) that ODL-462 lands, and this deck's follow-up rows take the next sub-letter (v3.4a, v3.6a, v3.6b). ODL-398 follow-up, card t_01974e10; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-13 | v3.9: strict-bar access re-cut — no user SSH key, no passphrase, sealed boot on the custom measured image, sign-in at first visit, recovery code + recovery file. A1–A11, the audience rows and the remaining key/passphrase/waiting/installer rows in §1, §4 and §5 re-cut or deleted: A6 and "One machine, one key, one owner" and "We never see the private half of your key" are cut; the boot key is plumbing with no private half (A2); the sign-in is set at first visit and reset by the recovery code (A7); the recovery file is delivered in the browser (A9); the grant is a time-boxed door closed by expiry or revoke (A10); a repeating job catches up once after a reboot (A11). The installed help surface is ODL-470; the recovery-file delivery is ODL-471; the installer and manifest placement is ODL-472; the tenant's own `/verify` access report is ODL-473; the claim and ceremony notes are ODL-459's (`8f41da0`) and this landing re-checks them verbatim. **Verdict:** `docs/security/CLAIMS-VERDICT-strict.md` (ODL-466, evidence base `main` `8c2ad99`, tenant `odl-fake01`, live checks 2026-11-12) — A2/A5/A11, §4.1/§4.4(row)/§4.5/§4.6/§4.7/§4.9/§4.10, gap 1/2, the audience rows, the claim/first-run rows, the recovery-file inventory row and most §5 answers PASS; the disk-custody cluster (A3/A4/A8's disk clause, §4.3, §4.8, gap 3, "we cannot read it", "Not the disk key") is BLOCKED on `t_28dda3b7` (the first-boot re-key); the sign-in cluster (A1's "only sign-in is yours", A7's "only gate", §4.2) is BLOCKED on `t_adcdec31` (the image's public bench password); A10 and the grant answer land with ODL-217; the backup sentences await ODL-215/ODL-474; §4.11's first clause awaits `t_22951d32`. Every blocked row is approved here and held from the public pages in §1a. §4.4's optional laptop verifier command is cut (it prints FAIL on a tenant; `t_8a0ef011`); §4.5's command block is the UKI form that reproduces `9f01725a…`; "Claiming takes 3 minutes" is dropped as unmeasured and the row now says "Claiming is a form and a confirmation"; the recovery kit's slug-continuity sentence (t_81ddb0f7) gains a row. Because `/verify` travels inside the signed installer (`installer/embed_verify.py`), the landing also re-embeds the page, re-signs the pair and cuts release `2026.11.12-5` (installer `42ca1846…`, 603,046 B; manifest `6e6a6df3…`; `docs/runbooks/install.md` §12.6), so a tenant's own page stops teaching the v3.7 gap 2. Sources: Savio 2026-11-10; docs/product/DECISION-strict-no-cli.md; docs/product/REESTIMATE-2026-11-10.md; ODL-310. The decided text is `docs/product/CLAIMS-RECUT-STRICT.md` (ODL-461); access rows decided by the Product Lead under D-002 (Savio direction 2026-11-10: no human card); verifier review; security claims verdict ODL-466 on the evidence; landed by ODL-462 after ODL-332. | Product lead |
| 2026-11-13 | v3.9a: the two status rows re-cut for the sealed boot (ODL-467) — the reliability row drops "with owner-waiting counted separately" and the status-page row becomes "The status page counts uptime and names no tenant." The uptime math changes with them: `status/status.py` counts `ready` time only, a legacy `waiting_for_owner` segment is neither up nor down and gets no bucket, and the incidents list is `down` only. `templates/status.html` and `web/terms.html` carry the decided rows verbatim; `app.py` serves the page at `/status`; `odilectl/health.py` raises `down` for a stopped heartbeat and sends no unlock email. Evidence: `tests/test_status.py`, `tests/test_heartbeat.py`, `tests/test_flow.py`, `make check`. Decided under the ODL-467 card (the re-cut table in `docs/product/CLAIMS-RECUT-STRICT.md` §2 assigns both rows to it); verifier review. | Product lead |
| 2026-11-13 | v3.9b: the demo sign-in page's copy is Savio's boundary sentence, verbatim — "This is an Odile demo instance. Despite that it runs on confidential compute and inference, access is open to public. Everyone could see everything on this machine. Refrain from uploading personal and sensitive details." The page loses the demo-machine, reset and public-password lines and the Hermes version credit; one **Sign in** button posts the published `judge` credential. The three older demo rows stay in the deck because `web/judge.html` and `README.md` still carry them. Savio's instruction of 2026-11-13, card t_3d717ffc: a record of his sentence, not a new claim (Product lead approval requested on that card; verifier review). | Savio via t_3d717ffc |
| 2026-11-14 | v3.9c: **the meter is retired from the product record** (ODL-205; card t_7f339817, from Savio's 2026-11-13 instruction "Remove everything meter in our project codebase… simply deploy a new Near AI API key for each new individual user, even in production"). The data-inventory meter row is replaced by the machine's own NEAR AI key — one per user, written at install, read by the agent, the only inference credential; §1 Money and place records the path and the cost model: no meter, no proxy, no per-request ledger, the key's prepaid credit is the allowance, Odile tops up at the billing anchor, and at zero the provider refuses and the agent reports it. The public "hard-capped" money row is unchanged — the key's balance is what makes it true — and ODL-242 proves the zero-balance message. History is not rewritten: the ODL-391/ODL-501/ODL-503 meter-and-cap records stay in `docs/backlog.yaml` with a retirement note, and `docs/security/CLAIMS-VERDICT-strict.md` carries one dated note at its meter rows. Code: `f884184` (merged `0a4b726`). By the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-14 | v3.9d: the landing description is Savio's own sentence, verbatim — "Full agent with full privacy. Always-on agents running on confidential computers and powered by confidential models." It replaces the v3.8 landing sentence on `web/index.html` (the visible lede, `<meta name=description>` and `og:description`), and the machine section gains it as one row: `always-on` and `confidential models` are approved as written, the second being the plain form of §1 *Inference*'s NEAR AI enclave row. `full privacy` leaves §2's lint list for the same reason it was on it — no row carried it, and now one does. Savio's instruction, 2026-11-14 16:05Z. | Savio |
| 2026-11-14 | v3.9e: the public site drops V0.1, version labels and the ten-person count — Savio's instruction of 2026-11-14 ("remove all mentioning of V0.1 and/or versioning, ten testers, etc. We'll define such details later"). §1's ten-people row becomes "The waitlist hears first."; the Reliability row becomes "Runs around the clock. Uptime is published on the status page."; §5 loses the "Why only ten people?" answer. `web/index.html`, `web/faq.html`, `web/terms.html` (which also loses its whole "The machine and the price" section under Savio's separate decision), `web/claim.html` and `templates/status.html` carry no V0.1/alpha/ten-people wording; live-verified, `make check` OK. Commits `b0b7186`, `4b09cac`. | Chief of Staff |
| 2026-11-14 | v3.9f: the last public copy that contradicted the demo rows. `web/verify.html`'s `<!--demo-->` lede is re-cut to the v3.8b tenant row **verbatim** — "This is Odile's tenant machine: one shared workspace on our measured AMD SEV-SNP machine. Odile holds this machine's boot key and can log in." — and its two `/judge` links (header and foot) go to `https://demo.odile.fyi/login`, which Savio made the judge's entry surface on 2026-11-14; `/judge` retires to a 301 (ODL-901). The note under §1 now names the surfaces that carry the demo rows after `web/judge.html`: the tenant's own `/verify` and the `web/verify.html` demo block, with `README.md` simplified to a login link (`9083922`, 2026-11-14T15:24Z) and the login page carrying only the v3.9b boundary row. **No approved sentence changed.** The page is byte-embedded in the signed installer, so this cut re-embeds and re-signs it as `2026.11.14-6` (installer `49f90a3c…`, 616,403 B; manifest `f6dea119…`; `docs/runbooks/install.md` §12.6). Measured 2026-11-14T16:40Z: `https://odile.fyi/verify` answered 200 with the old sentence (live is still `-4`: installer `6b42f8ef…`, 616,370 bytes, manifest `65ac178c…`, the 15:16Z deploy), and `https://demo.odile.fyi/login` answered 200 with one **Sign in** button; the next deploy publishes `-6`. Card t_781fc5cb; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-14 | v3.10: decided 13 November 2026; landed 14 November 2026. The five M2 sentences land — A9's "the file opens your backup" clause, the §5 machine-dies answer, the §5 reset/unlock answer's restore half, "Backed up nightly. Rebuildable in under an hour — without a key.", and A10's §5 support-grant answer — verbatim, no new sentence. Surfaces: `web/faq.html` (the reset/unlock answer, the machine-dies answer and "Can you fix something for me?"), `web/terms.html` (A9 and the reliability row), `web/claim.html` (A10 back in "Who holds what"), `docs/FAQ.md` (moments 2, 3 and 5), `skills/odile-help/SKILL.md` (the machine-dies moment) and `templates/emails/support.md` (bodies 3 and 5); `web/first-visit.html`'s two done pages already carried A9's full row and were re-embedded byte-identically. The installer now places `odile-support` and `odile-diag` (ODL-217's deferred step), so the A10 answer's two commands exist on a fresh tenant; the skill is re-embedded, the installer re-signed, and the release cut from the converged tree is named in `docs/runbooks/install.md` §12.6. **Evidence:** ODL-215 (`9f43829`: the nightly backup and the restore drill, RTO 38m03s, the restore into a rebuilt guest) and ODL-217 (`ebaf266`: the grant expiry and revoke drill); `tests/test_claims.py`, `tests/test_help_answers.py` and `tests/test_first_visit.py`; claims lint and `make check`. The two backup rows §1a still holds are `t_5f10dd14`: the 30-day retention sentence belongs on `web/privacy.html` (outside this card's `touches`) and "Backups are off-site" on `web/faq.html` (outside the five passages this card's DoD names). By the Product lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-15 | v3.10a: **the README opening enters the deck.** Savio rewrote `README.md` on the public tree while `t_781fc5cb` ran (`2d8999d`, `a5c3428`); its headline, its lede and one closing clause were privacy sentences no row carried, and the lint sees a forbidden phrase, not an unapproved sentence. Two rows are recorded **verbatim** and are his — "A full agent, privately." and "Odile is an AI agent that gets things done with privacy." — both the short form of the v3.9d landing row, naming no mechanism. The third is his sentence with its last clause re-cut: "protecting your agent from outsider access at the hardware level" restates §2's "The host console exists" row and is false on three measured counts (the console passes through the host, §3 gap 2; Odile keeps stop, DNS and the boot-image choice, gap 3; the served image's disk key is still the published build key, `t_51ebf972`). The re-cut states two rows the deck already proves — "Memory is encrypted by the CPU." and "Inference runs on NEAR AI's confidential cloud, inside a hardware enclave." — and claims no access property. `README.md` carries it; `tests/test_claims.py::ReadmeTests` now maps the README's opening block to this deck, as the FAQ and the privacy page already are, so a hand rewrite fails the gate instead of a read-through. No new claim, no access-model change. Card `t_0d4ebfd8`; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. **Numbering:** v3.10a — ODL-474's v3.10 merges first, so this row takes the a-suffix and the header stays v3.10; the rows' content does not change. | Product lead |
| 2026-11-15 | v3.10b: **§4.4 carries the optional laptop verifier command.** The paragraph that deferred it until `t_8a0ef011` proved it is replaced by the decided text's §4.4 body, verbatim from `docs/product/CLAIMS-RECUT-STRICT.md`: the four-line block (`curl`, `sha256sum -c` over `d200329260d66ce4ec545b8d34e05b262c06111ee506449c6c44958937250b53`, `tar`, `--expect <measurement from your ready email>`), the KDS sentence and the §4.5 pointer. **Proof:** `t_8a0ef011`, merged at `37372d4` — the published bundle is 20,610 B and byte-identical to `app.verifier_bundle()` at `main` `0d62fae`; `./odile-verify --expect 9f01725a…f137 https://odl-fake01.odile.fyi` printed every row PASS and exited 0 (vcek from AMD's KDS, chain to the pinned ARK, policy 0x30000, committed SNP 28 ≥ 27, release 2026.11.2); the demo prints PASS with no argument; a byte changed at `0x90` fails the signature and exits 1. Re-run on card `t_91b95124` at 2026-11-15T09:51Z: the download hashes to `d2003292…0b53` (`sha256sum -c` OK) and the tenant run is PASS, exit 0. The v3.9 row's cut stays as history; this is the additive re-cut. **No public page sentence changed** — `web/verify.html`'s "Check it yourself" block is the demo-only `<!--demo-->` block (`./odile-verify https://odile.fyi`, no `--expect`) and stays as it is. §1a's §4.4 row is ODL-520's held table (`t_9ada4233`), whose decision 2 owns how the row reads now; this landing does not edit it and claims no page. Card `t_91b95124`; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-15 | v3.10c: **no approved sentence changed; the boot-image power has a second route.** The image is also set by `POST ?action=boot-image` (exercised 2026-11-12T20:08:03Z; `docs/architecture/ADR-image-vs-installer.md` §15.1), and that path appends nothing to any Odile log — on 12 November a production tenant carried a test UKI for about 45 minutes (19:19:08Z–20:04:49Z) and no record names the writer. The row keeps "from the panel": the power and the user's check are unchanged, and the sentence's copies ride inside the signed installer, so two words cost a re-embed, a re-sign and a release cut. §3 carries the dated note; the next such cut adds "or the API" to the row and every surface in one commit. Card `t_bf99b807`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-15 | v3.10d: **§4.4's verifier block gains the macOS hash line.** Stock macOS has no `sha256sum`, so the sentence after each block now says `shasum -a 256 -c -` reads the same hash line. The four command lines are unchanged byte-for-byte in all three homes — `docs/CLAIMS.md` §4.4, `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 (the decided text) and `docs/runbooks/verify.md` §"A tenant run, from a laptop" — and the deck and the decided text still agree word for word through the §4.5 pointer. **No approved sentence changed**: the added line is a platform note, not a claim, and asserts no privacy, security or reliability property; no public page changes (`web/verify.html`'s block is the demo-only `<!--demo-->` form and stays). The v3.8 row recorded the same substitution once before, and the v3.10b landing took the decided text verbatim, which carries the GNU form only. Numbered v3.10d because v3.10c landed first (`t_bf99b807`). Card `t_496b4812`; by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-16 | v3.10e: **odile.fyi/verify is the demo tenant's page, by redirect.** The HQ app (`ODILE_ROLE=demo`) answers **302** to `https://demo.odile.fyi/verify` for any Host other than `demo.odile.fyi`; the demo host still renders the page (the DNS-fallback shape), and `ODILE_ROLE=tenant` still renders the machine's own page on every Host. No approved sentence changed: the note under §The demo machine moves the demo rows' public home to `demo.odile.fyi/verify`, names `web/verify.html`'s demo block as the HQ app's render only, and points HQ's own report at `https://odile.fyi/attestation`. `web/verify.html`, the embedded installer page and `odile-verify.pin` are unchanged, so no re-embed or re-sign; `/attestation` keeps serving HQ's own JSON and the pin's source. **Measured after the deploy:** `curl -s -o /dev/null -w '%{http_code} %{redirect_url}' https://odile.fyi/verify` → `302 https://demo.odile.fyi/verify` (before: `200` with HQ's `e99728ef…fbc` under the v3.8b tenant row); `curl -sL https://odile.fyi/verify` → 200, 43,159 B, sha256 `3cdd7427…`, measurement `9f01725a…f137`, access report headed `read from your machine`, and the `./odile-verify https://demo.odile.fyi --expect 9f01725a…f137` command; `https://odile.fyi/attestation` still 200 with `available: true`, `e99728ef…fbc`, `fetched_at` `2026-11-16T00:55:21Z` and advancing. Numbered v3.10e because v3.10d landed first (`t_496b4812`). Card `t_627e01cd`; by the Product Lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-17 | v3.10f: **the money row is held, not retired.** `web/terms.html` lost "The machine and the price" on 14 November (`4b09cac`) and `web/faq.html` lost the inference-cost answer on 17 November (`c8fe39b`, Savio: "Delete that as well"), so no web page carries §1 Money and place's allowance row. The row stays approved and moves to §1a, and §5's "What does inference cost?" answer, which carries it verbatim, gets the same dated note: the price and the allowance are Savio's and he is re-cutting the machine-and-price details, and the row's proof never ran — ODL-242 (`t_8ec06788`) is still open, parked for A2's window. Held, not retired, because the sentence is his number and returns verbatim or re-cut; no replacement copy is invented. It was not fully off the public surface on that date: it was live on the installed help (`skills/odile-help/SKILL.md`, embedded in `installer/odile_install.py` and the signed release copy `release/odile_install.py`) and on the support template (`templates/emails/support.md`), which `t_02310cbf` was to re-cut (done at `ddcde16`); the embedded copies make the re-cut a re-embed and a re-sign — recorded as a trigger, not re-signed now (the v3.10c pattern). The price was not a deck row: it was stated on the invite page (`web/claim.html`) and in the ready email (`templates/emails/ready.txt`), both `t_02310cbf`'s to re-cut then; the ready email's left with ODL-581 (`238c22b`) and the invite page's with `t_02310cbf` (`ddcde16`); `docs/MVP-V0.1.md` §0 records alpha.0's no-price decision and keeps the v5 $49/month in §8 as not current. `docs/FAQ.md` moment 4 quoted Stripe custody and the pre-alpha.0 price line and named the allowance row as held. **No web page changed and no new claim:** the one copy change is the support reply in `docs/FAQ.md` moment 4, which stops quoting the held row and is re-cut when it returns. Card `t_ddcb00fc`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-19 | v3.10g: **the README opening follows Savio's 19 November rewrite.** He rewrote `README.md` on the public tree (`2876eda`, "Clean up") and replaced the 14 November headline, lede and mechanism sentence. The new headline is the v3.9d landing row verbatim; the new lede restates the 14 November lede with "privacy-friendly" for "with privacy" and "for you" added (a weaker adjective, naming no mechanism); the new mechanism sentence is his, verbatim, and restates §1 *Confidential computing*, §1 *Inference* and the landing row's "full privacy" without claiming an access property. Two rows replace the three in §The README opening. The same rewrite removes the demo `judge` credentials table and the "How NEAR fits in" section: the credentials are carried by the sign-in form (`deploy/demo-host/login.html`, as the runbook says), so no password is added anywhere new, and both demo NEAR rows stay approved (the tenant's seeded session still states the inference row verbatim and the prompt path); only their README home is gone. `tests/test_demo_verify_command.py::CopyTests` re-pins the README's NEAR sentence to the new row; `tests/test_claims.py::ReadmeTests` maps the opening as before. No access-model change, no new mechanism. Card `t_2b482267`; by the Product Lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-19 | v3.10h: **the 30-day retention row lands; the place row's off-site half stays held.** `web/privacy.html`'s retention list gains "The encrypted backup is kept 30 days after cancellation, then deleted. Odile can delete it, not read it.", and `web/faq.html`'s "Where is the machine?" answer carries it beside "The machine is in Montreal, Canada.". The privacy page's backup destination cell stops saying "an off-site SFTP storage box" and says "an SFTP storage box at HQ": ADR-004 §1 (merged `9140dd6`, 19 November 2026) measures the nightly repository on HQ's own disk, the same Servury provider and the same city as the machine, and the old cell was wrong twice — the bytes are there and the off-site box was never bought. **The place row's second sentence did not land:** "Backups are off-site" is not true at this head and waits on ADR-004 §8's R2 provisioning card and its destroy→rebuild→paste→restore drill, card `t_66fcaa02`, held in §1a. No approved sentence changed: the retention and Montreal sentences are §1 rows, and the corrected destination cell is the inventory's facts, not a new claim. **The deck's call on ADR-004 §9's rebuild-path caveat** — the row is "true on the storage path; conditional during a rebuild" (a rebuild reads the user's recovery file on HQ through `--backup-password-file`, and the interim R2 cutover retires that path) — **is to publish it at this head**: the row's proof (ODL-215) ran, the caveat is a path-scope note and not a missing proof, and §1a holds only "Backups are off-site", which is false in fact. The caveat stays in this row and in ADR-004 §9 until the cutover makes the row true on both paths. `tests/test_claims.py` drops the retention clause from its held tuple, makes the off-site check case-insensitive, and pins the landed row on both pages. Card `t_5f10dd14`, landed by Growth executing v3.10's own delegation of these two rows (that row names this card as their landing); the deck decision is the Product lead's under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-19 | v3.10i: **the deck's own bookkeeping about where the money copy lives is brought up to date; no approved sentence changed.** ODL-581 (`238c22b`) removed the price footer from the ready email (`templates/emails/ready.txt`), and `t_02310cbf` (`ddcde16`) re-cut the invite page (`web/claim.html`), the support template (`templates/emails/support.md`) and `docs/FAQ.md` moment 4 to the no-price answer. The §1 held note, the §1a intro, the §1a allowance row's reason and lands-with cells and the §5 dated note now say so, and the v3.10f row's present-tense clauses are re-cut to that row's date. The allowance row and its hold are unchanged: it stays in §1a until ODL-242 (`t_8ec06788`) proves the zero-balance message and Savio re-cuts the machine-and-price details. At this row's date the one repo-side surface still carrying the v5 price and the held allowance was the installed help (`skills/odile-help/SKILL.md`, embedded in `installer/odile_install.py` and `release/odile_install.py`); its re-cut was `t_080f8a83` — a re-embed and a re-sign, landed at `a20566d` (merged at `6f4936b`) and recorded in v3.10m. **No public sentence changed and no new claim.** Card `t_d0ae3149`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-19 | v3.10j: **§1a's §4.4 row is deleted; the sentence is not held.** v3.10b (15 November) replaced the paragraph that deferred §4.4's optional laptop verifier with the decided text's §4.4 body — the four-line block, the KDS sentence and the §4.5 pointer — so §1a's row, which still named `t_8a0ef011` as the card that would land it, described a hold that no longer exists. Its reason also named the demo's vendored certificate, which `t_3cd62ef9` deleted on 19 November because it published the demo chip's silicon id; the row was stale on both counts. **No public sentence changed:** the §4.4 body is unchanged and `web/verify.html`'s demo-only "Check it yourself" block is untouched. Card `t_47291445`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-19 | v3.10k: **G13 — the deck's five live version tags read alpha.0.** G13's rule (`docs/product/ROADMAP-ALPHA0.md` §4) and `docs/MVP-V0.1.md`'s "Names" paragraph make V0.0.1-alpha.0 the release the deck is current against, so five live statements are renamed and nothing else moves — no price, hold, landing card or verdict changes: §1 Access's A7 row, §5 "What is the Odile sign-in?", §1a's held A7 row, the §1 Money and place inference-path note's "manual Stripe link", and §2's forbidden-terms table, where the keys row's Why cell now reads "False in alpha.0" and its Say-instead stays "There is no user key; the only sign-in is yours.". The kit the tester receives (`templates/recovery-kit.md`) carries the A7 sentence verbatim with the same tag, and `tests/test_claims.py` and `tests/test_recovery_kit.py` pin the new text. **No re-embed and no re-sign:** `scripts/recovery_kit.py` renders the template on HQ, and neither `installer/odile_install.py` nor `release/odile_install.py` carries the sentence (measured 2026-11-19: `grep -c 'no 2FA in V0.1'` is 0 for both). **Held, not re-cut by this row:** this card's own change is the five tag replacements above and this row — `git diff 25202a6 2d68ffa -- docs/CLAIMS.md` is five tag-only replacements and this row (6 insertions, 5 deletions), no other hunk; every other move in this file since `25202a6`, including the `t_ddcb00fc` hold paragraph (moved by main's v3.10i, `t_d0ae3149`) and §1a's non-A7 moves (v3.10h, v3.10i and main's v3.10j, which deletes the §4.4 row), is a main row's, not this card's, and the only §1a line this card moves is the A7 held row above, tag only (this card's own tree at `2d68ffa`: 59 of 60 §1a lines identical to `25202a6`) — and `docs/FAQ.md`'s v3.9 A7 quote with `tests/test_help_answers.py`'s pin keeps V0.1 as marked history. **Numbering:** v3.10k — main's v3.10j (`t_47291445`) landed first, so this row takes the next free label. Card `t_317f6b87` (ODL-920); by the Product Lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-20 | v3.10l: **the allowance's mechanism note names the provider's per-key `spendLimit`; no approved sentence changed.** ODL-567's funded re-run (`docs/product/SPIKE-near-key-api.md` §7, 19 November 2026) measured the cap: a key minted with `{"spendLimit":{"amount":50000000,"currency":"USD"}}` answered 28 billed requests, then `402 api_key_limit_exceeded` with `Spent: $0.05000218, Limit: $0.05`; the request admitted while usage was under the limit was billed in full, so usage ended `2,180` nano-USD over — the check is post-charge, and the last admitted request can cross the limit by up to its own cost. §1's mechanism note now says the cap is that per-key `spendLimit`, set at mint, and names `402 no_limit_configured` at zero credit; the old balance-only model is dropped. The approved allowance row is unchanged and stays held (§1a, v3.10f). **Measured at `1736352`** for the three files' pre-cut sentences and at the commit that carries this row for the post-cut grep (`exit 1`), both checked against §7; this row takes the next free letter at its merges with `main`; it stands at v3.10l after main's v3.10j (`t_47291445`) and v3.10k (G13, `t_317f6b87`). No web page, no installer copy and no new public sentence. Card `t_a933243a`; by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-20 | v3.10m: **the deck's bookkeeping about the installed help follows `t_080f8a83`'s landing; no approved sentence changed.** `a20566d` (merged at `6f4936b`) re-cut the installed help's bill answer to alpha.0's no-price line and re-embedded and re-signed the installer, cutting release `2026.11.20-1` (installer `d48f73aa…`, 1,503,831 B). The installed help — the last tester-facing surface in the repo that carried the v5 price — now states none, and the §1 held note, the §1a intro, the §1a allowance row's reason and lands-with cells, the §5 dated note and `docs/FAQ.md` moment 4's note now name that cut; the v3.10i row's present-tense clause is re-cut to its own date. The allowance row and its hold are unchanged: it stays in §1a until ODL-242 (`t_8ec06788`) proves the zero-balance message and Savio re-cuts the machine-and-price details, and after `a20566d` the held sentence rides on no live surface in the repo, which is why the row stays held, not live. The **served** installer at `odile.fyi/odile_install.py` is still the pre-re-cut build (`1d946c44…`, 1,503,889 B; `/opt/odile` on release `2026.11.19-5`, `release.json` synced 06:46:41Z, before `a20566d` at 08:13:16Z); `t_a5cd44ba` deploys from a clean `main`, which carries the re-cut. **No public sentence changed and no new claim.** Card `t_439f8488`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-21 | v3.10n: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** The pin is one of the five reviewed files in the archive, so `t_a37c001d`'s 2-vCPU plan (release `2026.11.2`, `vcpu_counts [2, 4, 6]`) moved the tarball from 20,560 B to 20,562 B, and §4.4's command block now checks `99395155ae1d08e67f81e3a64096c918300992700d8fe8ccd3f8b16762073bde`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** at `main` `5d6eb1d` and again at this card's base `da5dce1`, `app.verifier_bundle()` is 20,562 B and hashes to that value; `curl -fsSL https://odile.fyi/odile-verify.tar.gz` returns the same 20,562 B and hash; the demo run prints `release PASS 2026.11.2 is pinned (3 artifacts, vcpu_counts [2, 4, 6])` and exits 0 (`t_a37c001d`'s evidence, 2026-11-20T07:40Z, re-run by its verifier); and `tests/test_verify.py::BundleTests.test_the_published_hash_is_the_bundle_in_this_tree` binds that same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`. The 19 November value it replaces is the one in that verdict's 19 November bundle paragraph; it is not re-quoted here. No public page, installer copy or release changed, so no re-embed and no re-sign. Card `t_b0cc9015`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-22 | v3.10o: **§4.10's sample `Received` line carries the relay's AAAA; no approved sentence changed.** t_7378e496 (`5add3da`, merged at `a5e5d7b`) set `smtp_address_preference = ipv6` in `deploy/postfix/main.cf`, and a brief delivered after it reaches Gmail's MX over the AAAA: the delivered receipt at HQ (`docs/evidence/t_7378e496/04-receipts/odl7378r9.eml`, `Received[1]`) names the AAAA, scrubbed in this deck to `2001:0db8:0:1c9::1` as `docs/runbooks/email.md` §3.2 does. The sample's bracketed address moves from the IPv4 address to the IPv6 one, and the paragraph after the block now says the relay prefers IPv6 and names the IPv4 fallback, so a reader whose provider publishes no IPv6 address sees the same claim on the IPv4 line. §4.10's assertions — signed by us, handed straight to the provider's MX, no third-party hop, spf/dkim/dmarc pass — and the `Authentication-Results` and `DKIM-Signature` lines are unchanged. Card `t_78c73053`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-22 | v3.11: **B-once and one recovery code for both surfaces** (Savio, 20 November 2026, cards `t_ab499d49` and `t_82979fce`; the model and the rows are `docs/product/DECISION-one-recovery-code.md` §4). The registration password is the machine's sign-in, written once at provision, so the deck retires the first-visit setup row and its clause that the operator had never seen the sign-in; the access row that claimed the operator could not log in at all is replaced by the no-standing-key row (D-3), with the sibling grant row unchanged; the reset row becomes one code for both surfaces (D-4), with its account half published and its proof pending ODL-578; the way-back row's tail, which had said the agent could show the same code again, becomes the agent's replacement of the code and its one showing of the new one (D-6); the code's stability (D-20), the disclosure that HQ sees the password and keeps only a hash (D-2), the account inventory (D-10, D-11), the claim page's third step (D-18), the no-other-way-back rule for a lost code (D-5), the after-verification clause without the setup step (D-7), and the data-handling inventory with both hashes (D-8) enter the deck; the §4.11 heading becomes D-9 and its check names the endpoint's 401 as the anonymous status and proves the stored verifier with the gate's two-sided scrypt comparison; the cookie row is re-cut to one first-party session cookie (ADR-006 §2 item 2); the say-this-not-that table no longer recommends the retired absolute; and the reductions D-12 to D-17 and D-19 are recorded in a table of their own. Surfaces: `web/privacy.html`, `web/faq.html`, `web/ceremony.html`, `web/claim.html`, `web/terms.html`, `web/verify.html`, `web/verify-public.html`, `docs/FAQ.md`, `templates/emails/support.md` and `docs/runbooks/ceremony.md`; the embedded verify page and the installed help are ODL-929's release cut, and no re-embed or re-sign happens here. Card `t_ba6ed872` (ODL-577); by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-23 | v3.11a: **D-1's clause lands; no approved sentence changed.** ODL-925 (B-once) publishes D-1 — "It is the only app-layer gate: no 2FA in alpha.0." — on `web/first-visit.html`, where the first visit is now a login with the password chosen at registration, and on `web/first-visit-preview.html`; the deck's §1a row for D-1 named this card as the landing and is removed from the held table, and the two pages' A9 tail is re-cut to D-6. No other held clause moves: D-3 and its §4.2/§2 variants wait for the pages that carry them. Card `t_59b53ca9`; by the builder as the landing bookkeeping of the row the deck already carries; verifier review. | Product lead |
| 2026-11-23 | v3.11b: **§4.4's closing sentence names the sign-in, not a setup step; no approved row changed.** The paragraph after the verifier block ended by telling the reader to set the sign-in after PASS — the step B-once retired: the password is chosen at registration and the first visit is a login (D-18, D-1). It now reads "On PASS, open the URL and sign in with the password you chose when you registered." — D-18's own clause, no new sentence; the sha256sum fence, every command in the block and every §1 row are unchanged. The flattened census (whitespace, not line-based) found it: the retired phrase wraps two source lines, so a line-based census and `git grep` both miss it. No public page carried the sentence (`git grep 'On PASS' web/ templates/` is empty). Card `t_01ef88d9`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-25 | v3.11c: **the machine record's release is the release the machine reports it installed; no other sentence changed.** ODL-947's follow-up (`t_54c1237c`, merged at `592f352`) makes the machine's own boot record move `tenants.release` and `tenant_state.release` to the release the boot report at `/run/blackbox/attest.json` measured, with the order's pin as the row's pre-first-boot value only; a later boot record moves it, never back. §1's inventory row now names the release the machine reports it installed, with the ordered release as its pre-boot value, and `web/privacy.html`'s machine-record cell names the same datum in the page's register; the field list, the retention and the reader are unchanged, so this is not an access-model change. Card `t_55e673de`; by the Product Lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-27 | v3.11d: **the heartbeat row names the upgrade booking.** ADR-005 §8 item 10 (`docs/architecture/ADR-upgrades-and-model.md`, merged `90a3152`): the approved *Data handling* row enumerates what a heartbeat carries, and `facts.upgrade` — the booking's release and window (ODL-950) — is one more. The §1 row keeps its two clauses and gains one noun phrase: "…the last backup, the last brief, and an upgrade's release and booked window." No other sentence changed, and no new sentence class enters the deck. The three homes move together: `web/privacy.html`'s prose list carries the row verbatim, and its heartbeats inventory row's purpose cell and its "what leaves the machine" row name the same booking ("an upgrade's release and booked window"); `tests/test_claims.py`'s sentence mapping binds the prose list to this deck and a new pin binds the two cells. Savio approved the sentence on parent card `t_7f88e278` (2026-11-27T03:15Z, option A); ADR-005 §8 item 10 had held `facts.upgrade` to the demo tenant until that approval, and the guest verb that sends it is ODL-951. Card `t_62dd6f8a` (ODL-955); by the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-11-28 | v3.11e: **the place row's second sentence lands — "Backups are off-site" is on the page, and the destination is measured.** `web/faq.html`'s "Where is the machine?" answer now carries the §1 row verbatim — "The machine is in Montreal, Canada. Backups are off-site." — beside the 30-day retention sentence `t_5f10dd14` landed; `web/privacy.html`'s "What leaves the machine" backup row names the destination with ADR-004 §4.4's sentence, "an SFTP storage box in the European Union (Finland), operated by Hetzner" (the ADR's wording, not new copy). **The proof the hold waited for:** ODL-938's BX11 drill (card `t_7010af06`, 2026-11-27T23:12Z–2026-11-28T02:05Z; `docs/evidence/a3-bx11-drill.md`) wrote the demo tenant's own `tenants/<slug>` repository to the Hetzner Storage Box BX11 (id 709870, `hel1`, Helsinki, FI; read-write `u728180-sub3` / read-only `u728180-sub4`, SFTP port 22): one snapshot `4fe10fb2…` of 515 files / 16,395,412 bytes, repository 2,808,994 bytes (622 blobs, 2 packs, 1 index, 1 snapshot, 1 key). The drill then destroyed and rebuilt a machine from the signed image, pasted the user's recovery file and restored that snapshot: `state.db` (19 sessions / 51 messages, `integrity_check` ok) and `cron/jobs.json` came back byte-equal to the T-0 dump, and the machine's own work was 6m08s (reinstall/boot 368 s), the restore half 1 s from the host (1m53s–2m31s on the slirp-bound bench) and a 1.0 GiB transfer at 16.3 MB/s up / 15.9 MB/s down. Then the box took the tenant's **nightly** snapshot: the machine's signed heartbeat (received 2026-11-28T04:50:20Z; the Ed25519 signature over the stored body verified against the key `heartbeat_keys` registered 2026-11-18) reports `status: ok` at 03:03:38Z — the slug's 02:56 UTC slot — against the tenant's own read-write sub-account (`u728180-sub3`, `tenants/odl-7971a8` over SFTP), snapshot `878f16ae…`, 16,401,722 bytes processed and the repository at 3,138,044 bytes. "Off-site" is true of the host, provider and country — Hetzner, not Servury, not HQ's box, not Canada — which is the property the row asserts, and the page does not imply the bytes are in Canada. The drill's two image-path defects (the rebuilt image never shows the paste page; `odile-restore.service`'s `ProtectHome=read-only` fails restic's `lchown /home`, so the page says "The restore did not finish" with the data already on disk) are `t_b4bcfe7c`'s, with the re-drill `t_b79f688c` behind it; they bound the page's restored state, not the destination and not the restore of the data. `tests/test_claims.py` drops "off-site" from its held tuple and pins the row verbatim on `web/faq.html` and the destination cell on `web/privacy.html`; `docs/CLAIMS.md` §1a loses the row, and ADR-004 §1 item 5/§4.4/§9/§12 and `docs/product/CLAIMS-RECUT-STRICT.md`'s "Still held" paragraph record the landing. `docs/security/CLAIMS-VERDICT-strict.md` keeps its 2026-11-12 BLOCK rows as the evidence base, not re-cut here (the retention row has carried the same caveat since `t_5f10dd14`). Card `t_66fcaa02`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-11-30 | v3.11f: **the retention row states A6's two choices; the 30-day wording is retired.** A6 exit criterion 3 (in `backlog.yaml`) and the answer recorded in `docs/product/ROADMAP-ALPHA0.md` G11 (2026-11-17, Product Lead) decide it: deleting an account offers two choices — delete its backup with it, or keep only the backup for seven more days and then delete it automatically. ODL-964 (merged `7dee0ac`) measured the console path: `web/admin.html`'s delete form has the two radios and names each consequence; `odilectl/destroy.py` writes `purge_after = now + 7 days` for the default `keep7`, or runs ODL-935's exit in the same run for `purge`; the daily `odile-purge.timer` runs `odilectl purge --due`, which deletes every destroyed row whose `purge_after` has passed (`odilectl/purge.py`). §1 *Money and place*, §5's "Where is the machine?" answer, `web/privacy.html`'s retention list, `web/faq.html`'s place answer and `templates/recovery-kit.md` now carry the row verbatim: "When your account is deleted, you choose: the encrypted backup is deleted with the account, or kept seven more days and then deleted. Odile can delete it, not read it." This is a row replacement, not a new sentence class, under `docs/AGENT-ORG.md` §3; `tests/test_claims.py` pins it on both pages and `tests/test_recovery_kit.py` pins the kit. Card `t_6d23b7ce`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-01 | v3.11g: **the retention row returns to 30 days; A6's two choices are retired.** Savio answered ODL-976 on 2026-12-01T06:52Z (comment on `t_e0eb0a1f`): a redeemed invitation runs until the account holder deletes the account from the account page, or Savio deletes it from the console; on either delete the encrypted backup is kept 30 days, then deleted, and the machine returns to the recycle pool rather than being terminated. §1 *Money and place*, §5's "Where is the machine?" answer, `web/privacy.html`'s retention list, `web/faq.html`'s place answer and `templates/recovery-kit.md` carry the row verbatim: "When your account is deleted, the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it." ODL-982's `odilectl destroy` offers only `keep30`, which writes `purge_after = now + 30 days` for the daily `odile-purge.timer`, the delete path releases the machine into the `machine_pool` table instead of terminating the prepaid box, and the account page now deletes the account. This is a row replacement, not a new sentence class, under `docs/AGENT-ORG.md` §3; `tests/test_claims.py` pins it on both pages and `tests/test_recovery_kit.py` pins the kit. Card `t_42e7f786` (ODL-982); the sentence is Savio's answer, landed by the builder; verifier review. | Savio (2026-12-01) |
| 2026-12-02 | v3.11h: **D-16's lost-code block names the account page's own delete; the instruction that sent a signed-in user to support is retired.** ODL-982 gave the account page `POST /account/delete` and the console a `keep30` delete (v3.11g), so the reduction of D-5 on `web/forgot.html` and `web/account.html` (every signed-in state), and the same sentence in `docs/FAQ.md`'s support ladder step 6, now read "Lost your code? There is no other way back: delete your account and machine from your account page (or ask us to), then register again. Your backup is the only way to bring the files." The no-other-way-back rule, the new account and the backup as the only data path are unchanged; what moves is who deletes — the account page, with support as the fallback for a user who cannot sign in. `tests/test_reset.py` re-pins the sentence on `/forgot` and on every signed-in account state, and `docs/product/DECISION-one-recovery-code.md` §4 carries the same reduction. No new claim, no access-model change. Card `t_6b5ea3fd`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-02 | v3.11i: **D-16's instruction names the account, not the machine: the machine is recycled, not deleted.** The Designer's Should 1 on `t_6b5ea3fd` (`docs/brand/REVIEW-t_6b5ea3fd.md`) measured the lost-code block 478.7 px above the account page's own delete note — "The machine goes back to the recycle pool instead of being destroyed, and its address and your NEAR AI key go with the account." — so the instruction told the reader to delete a machine the page says is recycled. The clause now reads "delete your account from your account page (or ask us to), then register again": it names the action the page's own control performs, and the delete section's heading ("Delete your account") and its note carry the machine. D-16 moves together on `web/account.html` (every signed-in state), `web/forgot.html`, `docs/FAQ.md`'s support ladder step 6 and `tests/test_reset.py`'s pin; `docs/product/DECISION-one-recovery-code.md` §3.4, §4 and §5 carry the same reduction. The no-other-way-back rule, the new account, the 30-day backup retention and the backup as the only data path are unchanged; what moves is the verb's object. No new claim, no access-model change. Card `t_5a06502a`; by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-02 | v3.12: **the privacy notice is rewritten as a legal notice; the terms are rewritten as a contract.** Savio asked the Chief of Staff to research why a terms of service and a privacy policy are needed, how comparable projects prepare them, and what applies to Odile, then to review and update both pages. The General Counsel's memo is `docs/legal/2026-12-02-terms-and-privacy.md`. `web/privacy.html` gains the controller and contact, the legal bases, the rights and the complaint route, the subprocessors and their locations, the transfer mechanism, the security summary, the age floor, the AI notice and the change procedure, while keeping every inventory column, the access rows, the cookie row and the retention row verbatim; the schema inventory remains the appendix. `web/terms.html` is rewritten as a complete contract: identity and acceptance, eligibility, the free alpha and what happens at its end, acceptable use with the host's flow-down, egress, suspension and deletion, cancellation and refunds, availability and backups, changes, IP and AI output, disclaimers, liability, indemnity, governing law and general terms. The new privacy sentences are entered in §1 *Privacy notice*; the deck's version moves to v3.12. No approved access row is retired or widened; the page adds the password exception, scopes the inventory's completeness sentence to the HQ database, and cuts the held image and disk-seal wording to held-free text. No price or reliability row changes. Card `t_0ed157f0`; by the Chief of Staff on the General Counsel's draft; Product Lead review; verifier review. | Product lead |
| 2026-12-02 | v3.12a: D-3 lands on the homepage — the trust strip carries the access row verbatim, and §1a's three held rows for the tail ("the tail is not on a page yet") are removed. No approved sentence changed. Card t_9478160a; built by the homepage card t_a7052e95; verifier review. | Product lead |
| 2026-12-02 | v3.12b: **the HQ inventory names the four stores outside the five schema modules; the completeness sentence stays scoped to the HQ database.** R17 asks for the exact data inventory; v3.12 scoped the sentence to the HQ database because the table carried only the five schema modules. ODL-995 (`t_d91fd4b0`) adds the four stores outside them to `web/privacy.html`'s HQ inventory, each with what it holds, why and how long it is kept: `/var/lib/odile/mail/dsn.jsonl` and the DSN Maildir it is read from (for each bounce or complaint, the recipient, the SMTP status, our queue id, the reporting server and the message it answers; a DMARC aggregate report lands in the same mailbox and is read and ignored, `scripts/mail_dsn.py:163-172`; the Maildir is read and never moved), the ready-email queue `/var/lib/odile/outbox/ready/` (the address, the message, its facts and the recovery kit, 0700 while it waits and 0600 per file), `/var/lib/odile/seed-backup-pairs.json` (each tenant's Hetzner sub-account pair — the repository URL, the two private keys and the pinned host-key line) and the pair's store of record `/root/.odile/hetzner/odile-<slug>.env` (the box id, the two sub-account ids and usernames, the repository URL and both private keys, 0600). `tests/test_legal.py`'s `PLANNED_ITEMS` names the four rows and a test pins the scoped sentence in both homes. **The sentence stays scoped:** the table still names no row for the confirmation and re-point queues (`/var/lib/odile/outbox/confirm/`, `app.py:1289`; `/var/lib/odile/outbox/repoint/`, `app.py:1324`), the alert outbox (`/var/lib/odile/outbox/alerts.jsonl`, `outbox/emails/`, `odilectl/health.py:2011-2015`), the console's admin address (`/var/lib/odile/admin-email`, `app.py:128`) or the mailer's sent archive (`/var/lib/odile/outbox/sent/`, ODL-983), so §1 *Privacy notice* and `web/privacy.html` keep "This table names every field in the HQ database, by its store and column." No other sentence changed; no access row, price or reliability row changes. Card `t_d91fd4b0` (ODL-995); by the Product Lead under `docs/AGENT-ORG.md` §3; Designer review; verifier review. | Product lead |
| 2026-12-03 | v3.12c: **the HQ inventory names the stores the v3.12b row left outside it — the five the card lists, the change-of-address queue ODL-962 writes beside them, the pre-mailer archive ODL-983's install moved aside, the pair's working keys and the backup box's usage readback — so the completeness sentence returns to every field we hold at HQ.** v3.12 scoped the sentence to the HQ database because the table carried only the five schema modules, and v3.12b kept it scoped for the stores its four rows did not reach. ODL-995's follow-up card `t_ad61c9ea` adds them to `web/privacy.html`'s HQ inventory, each with what it holds, why and how long it is kept: the confirmation queue `/var/lib/odile/outbox/confirm/` (the address a confirmation goes to, the message and its plaintext link; 0700 and 0600 until the mailer sends it, and the copy under `sent/` after), the re-point queue `/var/lib/odile/outbox/repoint/` (the previous address and the notice that the account moved; the file name carries a digest of the old address, so a second move adds a notice instead of replacing the first), the change-of-address queue `/var/lib/odile/outbox/change/` (ODL-962's two messages, each carrying the address being moved to and its own plaintext link; the mailer does not drain this directory yet), the alert outbox `/var/lib/odile/outbox/alerts.jsonl` and `outbox/emails/` (when, the kind, the machine, the channel, the recipient, the subject and the body, and one copy of each email; append-only, nothing prunes it), the console's admin address `/var/lib/odile/admin-email` (one address, 0600, read on every console request; no accounts row can mint an admin, and a missing file means no admin) and the mailer's sent archive `/var/lib/odile/outbox/sent/` (the message bytes and one receipt beside each: the time, the queue, the sha256, the sender, the recipients, the message id and whether the send succeeded; kept, nothing prunes it). The inventory also names the pre-mailer archive `/var/lib/odile/outbox/pre-mailer/ready/` — the ready emails that were in the queue when the mailer was installed (the address, the message, the facts and any recovery kit), parked there so the mailer would not send them; each file 0600, kept, nothing prunes it. The inventory also names the pair's working keys `/root/.odile/keys/<slug>/` — the read-write and read-only private halves that reach a tenant's backup repository, their public halves and the pinned host-key lines, minted at claim beside the store of record and read when the machine is rebuilt; 0700 and 0600, kept after the machine is gone, nothing prunes it — and the backup box's usage readback `/var/lib/odile/backup/usage.json` — one row for each tenant (the slug, the machine's state, its sub-account names, its last restic repository size and when and how it reported), the box's own totals and sub-account count and any sub-account with no tenant row; 0600, written by `odilectl backup-usage --apply` with the project-scoped Hetzner token at `/root/.odile/hetzner-api-token` (0600) and read by `odilectl health` for the 800 GiB warning and 950 GiB critical lines, rewritten by each `odilectl backup-usage --apply` run so the last one stays on disk. With every store named, §1 *Privacy notice* and `web/privacy.html` return to "This table names every field we hold at HQ, by its store and column." `tests/test_legal.py`'s `PLANNED_ITEMS` names the nine rows and `test_the_completeness_sentence_names_every_field_we_hold_at_hq` pins the returned sentence in both homes; the scoped sentence v3.12b pinned is retired. No other sentence changed; no access row, price or reliability row changes. Card `t_ad61c9ea`; by the Product Lead under `docs/AGENT-ORG.md` §3; Designer review; verifier review. | Product lead |
| 2026-12-04 | v3.12d: **the legal pages' bare “address” becomes “email address” where it means the mailbox.** Savio's 2026-12-04T13:22Z vocabulary question and the Product Lead's option A on `t_586bb3f5`: *email* is the account's identifier, *IP address* is the machine's IPv4, *its address* is its URL, and *email address* is the legal term. Three inventory rows — the waitlist, the mail-log line and the EEA contact — move to the full term so `web/privacy.html` stays a deck row verbatim; `web/terms.html`'s two bare “address”s move with them. The claim, the access model, the stores and every column name are unchanged; no other approved sentence moved. ODL-1006. | Product lead |
| 2026-12-07 | v3.12e: **the invitation gate enters the deck; growth's "one fourteen-day trial" is stated with the code's own expiry and the redeemed-account lifetime it must not contradict.** The row, verbatim: "An invitation code registers exactly one Odile account and starts its fourteen-day trial. By default, an unused code expires fourteen days after it is generated; a used, revoked or expired code is refused before an account or a machine exists. A redeemed account and its machine keep running until you delete the account or Odile deletes it." It is A7's objective and exit criteria 2–4 (Savio, 2026-11-17/20) in public words, and the lifetime clause is Savio's answer of 2026-12-01T06:52Z on `t_e0eb0a1f` (ODL-976): an unredeemed code still dies at 14 days; a redeemed account and its machine run until the holder deletes the account or Odile deletes it; `trial_ends_at` stops nothing. Evidence: `tests/test_register.py` `test_a_valid_code_registers_one_account_one_tenant_and_one_redemption`, `test_the_trial_is_fourteen_days_written_with_the_row`, `test_the_account_page_states_the_trial_end_from_the_row`, and the five refusals (`test_a_missing_code_is_refused_with_the_one_sentence_and_writes_nothing`, `test_an_unknown_code_is_refused_with_the_one_sentence_and_writes_nothing`, `test_a_revoked_code_is_refused_with_the_one_sentence_and_writes_nothing`, `test_an_expired_code_is_refused_with_the_one_sentence_and_writes_nothing`, `test_a_redeemed_code_is_refused_the_second_time_and_creates_nothing`); `tests/test_invitations.py` `test_a_redeemed_code_is_refused_the_second_time`, `test_an_expired_code_is_refused`, `test_a_days_value_outside_the_range_mints_nothing`, `test_a_blank_days_field_is_the_fourteen_day_default`, `test_the_code_the_invitation_carries_registers_first_try`; `docs/evidence/a7-gate.md` §1 (five refusals, table counts and maximum ids unmoved) and §2 (one code → one account, one tenant, the 14-day trial); `docs/evidence/h1-first-hour-verify.md` §8 item 2, resolved by ODL-1013 (`8a9f752`, merged `b4039dc`), so the invitation carries the code `/register` asks for; ODL-982 (`0290369`) and `web/terms.html`'s *The trial* paragraph for the lifetime clause, with `tests/test_servury_renew.py`'s `test_an_account_eight_days_past_its_trial_still_renews` and `tests/test_account.py::DeleteTests` pinning the page's "Your machine keeps running until you delete your account." No web page carries the row whole: `web/terms.html`'s *The trial* paragraph already carries its expiry clause and its lifetime clause; the one-account, fourteen-day-trial sentence and the refused-before-a-machine sentence have no page. Growth's queue §38 post is the row's public home, and the wording goes there verbatim. By the Product Lead under `docs/AGENT-ORG.md` §3 (card `t_48ff5a38`); Savio's input is his answer of record on `t_e0eb0a1f` and A7's approved scope; verifier review. | Product lead |
| 2026-12-07 | v3.12f: **the three-powers row, its §4.4/§4.5 homes and the §4 verification commands name the artefact that carries the reference measurement.** ODL-1017 removed the measurement from the ready email's body and attaches the rendered recovery kit to that message (`odilectl/claim.py`, `templates/recovery-kit.md`), so §3 row 3's tail, the 15 November note's rider, §4.4's comparison sentence and its `--expect` placeholder and §4.5's two comments now name the `Measurement:` line in that kit. The third power, the boot-image mechanism, the check and every other clause of the row are unchanged: this is a referent replacement, not a new sentence class, and no public claim widens. The same copy lands on every copy of the three-powers item (`web/faq.html`, `web/verify.html`, `web/verify-public.html`, `templates/verify.html` and the first-hour comp), on the machine's `/verify` page (the three constants in `app.py`, `installer/first_visit.py` and `verify/verify.py`, plus the verifier's pin row), on the claim page and the guide, and in `templates/recovery-kit.md`; the tenant page and the first-visit program are re-embedded, the installer re-signed and `release/` re-cut. Card ODL-1023 (`t_4411beb5`); by the Product Lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-08 | v3.13: **the recovery file retires; one recovery code is the only artefact, and a lost code loses the backup.** Savio, 2026-12-08T05:24Z: "Give up file and design recovery solely around one code per user account." The mechanism is ADR-004 v3.13 (`docs/architecture/ADR-backup.md` §5, §7, §8, §9; card `t_9645876b`): the code derives the repository key on the machine (`scripts/recovery_key.py`), the machine keeps it in `/etc/odile/repo-key` (`scripts/repo_key.py`), and no page writes, downloads or accepts a recovery file. The re-cut rows: A9 becomes "One recovery code is the way back: it resets your sign-in and opens your backup. Your first visit shows it once; keep it off the machine. While the machine is still running, the agent can replace the code and show you the new one."; D-5 gains the data consequence ("and the backup is lost with it") and D-16 follows it; the row that said the file holds the backup password and the certificate fingerprint is **deleted**, not re-cut; A10's grant row reads "the backup key the machine holds, derived from your recovery code"; the slug row loses "and the recovery file's name"; the privacy backup sentence reads "except a support grant you make, which can read the key the machine holds"; the three-powers pin clause reads "pin the certificate fingerprint on your account page — the machine reports it, and a renewal changes it" (the pin moves from the file to the account page, fed by the machine's signed heartbeat, `facts.tls`), and §4.4 says the fingerprint is on the account page, not on `/verify`; §5's machine-dies answer becomes "you type your recovery code on the rebuilt machine", with nothing to show; the retention row gains the `/forgot` caveat ADR-004 §9 names (a code an operator keeps from a reset derives the backup key). **Three properties weaken in fact and are not published stronger:** a lost code now loses the sign-in and the backup; the pin is fresher but weaker against a malicious operator and a first-beating stranger; and "HQ is gone" loses its user-side half — no read-only key, no file, no restore without a machine Odile rebuilt. This card (`t_2ba7816a`) re-cuts the deck and freezes the words for every surface in `docs/product/DECISION-one-recovery-code.md` §5's v3.13 sheet and in §1a's retired-sentence table; the bytes land in **one** release cut by the one build carrier `t_6b4d8cc5` — the tenant page, the verify template, the installed help, the kit, the emails, the HQ pages and the comps — because the machine's page still serves a download until the carrier's mechanism lands, and a page must not ask for what the service does not accept. The census (`docs/evidence/t_2ba7816a/CENSUS.md`) classifies every hit and names the carrier against it. By the Product lead under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-08 | v3.13a: **the retention row is true when the machine never had a backup.** The original sentence is Savio's answer of 2026-12-01T06:52Z on `t_e0eb0a1f` (v3.11g, landed by ODL-982) and it presupposed a backup; ODL-1035's measured `no_backup` delete (`odl-69f886`, card `t_7cdab417`: installed 2026-12-07T05:52Z, deleted 2026-12-08T08:30Z, `last_backup_at: null`) shows a holder can delete at hour 2 with no backup ever recorded, while the account page printed the sentence on both the delete form and the deleted page. The row is replaced — a Product-lead row replacement under `docs/AGENT-ORG.md` §3 (D-002), not a new sentence class — with the qualifier that weakens Savio's sentence only enough to be true in that state: "When your account is deleted, the encrypted backup, if there is one, is kept 30 days, then deleted. Odile can delete it, not read it." §1 *Money and place* and §5's "Where is the machine?" answer carry it with the existing `/forgot` caveat; `web/privacy.html`'s retention list, `web/faq.html`'s place answer and `templates/recovery-kit.md` carry the row verbatim; `app.py`'s `BACKUP_RETENTION_SENTENCE` (the account page's delete note and deleted page, and the console's delete form) is the one string, and the delete-action comment above it stops claiming the backup is always kept. The first-hour comp is re-rendered from `docs/design/first-hour/build.py` so its account-ready delete note carries the row (`states/account-ready.html`, `directions/b-account-ready.html`; `probe.json` re-cut, `copy_missing: {}`), and `docs/architecture/ADR-backup.md` §9 carries one dated note where it quotes the retention row. **The legal half is the General Counsel follow-up card `t_2abed10a`:** `web/terms.html`'s two deleted-account clauses (the end of the alpha; suspension and deletion) still promise the backup unconditionally, and that card re-cuts them with the same qualifier and records the General Counsel's note at the reviewed head. `tests/test_claims.py`, `tests/test_recovery_kit.py`, `tests/test_account.py` and `tests/test_admin.py` pin the qualified row. Card `t_d0813734` (ODL-1036); by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-09 | v3.13b: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** The pin is one of the five reviewed files in the archive, so `t_ed25f572`'s correction of `odile-verify.pin` — its `provision_release` named the Servury image id `2026.11.1` while `release/release.json` bakes `2026.12.07-2`, and the pool's recycle refused every drawn build whose line named the pin's value — moved the tarball from 20,562 B to 20,619 B, and §4.4's command block now checks `8f7351ef1ec216a7007fc6b6bf6ad7b68dc966d92cb2bbc000c6a6009a56bc17`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. The pin also gains `provision_release_sha256`, because the release id is not an identity: the CoS measured three different `2026.12.07-2` builds on 7–9 December (the 19:53Z installer re-cut and the 03:25Z manifest merge changed bytes and kept the id), so the cut now writes the document's hash beside the id and a rebuild that keeps the id and moves the bytes is a refusal, not a comparison that passes. The `releases` map did not move: its keys stay Servury image ids (`2026.11.1`, `2026.11.2`) and a tenant on an older image keeps verifying. **Proof:** `app.verifier_bundle()` is 20,619 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests.test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`, whose 9 December bundle paragraph records it. The 21 November value it replaces is the one in that verdict's 20 November bundle paragraph; it is not re-quoted here. No public page, installer copy or release changed, so no re-embed and no re-sign. Card `t_ed25f572`; the §4.4 line is the tarball hash the tree builds, not an approved sentence, so the deck's wording is unchanged — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-09 | v3.13c: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** `t_66c7ca3d` fixed the release-id grammar the installer's embedded heartbeat and `scripts/heartbeat.py` compile: both knew only the Servury image shape (`2026.11.1`) and dropped the release a recycled disk installed — `2026.12.07-2`, the id `release/release.json` bakes — so the guest's `collect` posted a heartbeat with no `facts.boot` at all. The installer was re-embedded from the corrected script and re-cut, and a re-cut moves `release/release.json`'s bytes under the same id (the id does not move), so `odile-verify.pin`'s `provision_release_sha256` follows it. The pin is one of the five reviewed files in the archive, so the tarball moves from 20,619 B to 20,620 B and §4.4's command block now checks `649b3db5f07d40d871e9efac793f1d08e832ee7f10556bc74f0c3fb66694ed97`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,620 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`, whose 9 December second-cut paragraph records it. The 9 December v3.13b value it replaces is not re-quoted here. No public page changed, no sentence changed, and the release id did not move; the installer, its `release/` copy and the pin carry the new bytes. Card `t_66c7ca3d`; the §4.4 line is the tarball hash the tree builds, not an approved sentence, so the deck's wording is unchanged — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-10 | v3.13d: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** `t_0dd89861` (ODL-1040, `DECISION-odile-mobile` §12) retires the vendored Hermes Mini renderer: `deploy/image/hermes-mini/` stops shipping, `installer/embed_mobile.py` is gone, `/m` and every path under it answer `302 /` with `Cache-Control: no-store`, and the installer removes the plugin tree, `webapp.mobile` and the retired narration pin from a machine that still carries them. The installer was re-cut (`tools/recut_release.py`), and a re-cut moves `release/release.json`'s bytes under the same id (the id does not move), so `odile-verify.pin`'s `provision_release_sha256` follows it. The pin is one of the five reviewed files in the archive, so the tarball moves from 20,620 B to 20,623 B and §4.4's command block now checks `fa47c70c326c983c11ce6e04b3bd632e3c6319efbe33a50015af5a48d4826f48`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,623 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`, whose 10 December bundle paragraph records it. The 9 December v3.13c value it replaces is not re-quoted here. No public page changed, no sentence changed, and the release id did not move; the installer, its `release/` copy and the pin carry the new bytes. Card `t_0dd89861`; the §4.4 line is the tarball hash the tree builds, not an approved sentence, so the deck's wording is unchanged — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-10 | v3.13e: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** `t_6e5d4367` (ADR-011) moves the Hermes pin from `odile/main` @ `e89b13c77b` (v0.23.3) to the replayed branch `odile/v1.0.0` at commit `3b7b27ab` (v1.0.0) in `installer/odile_install.py`, `deploy/image/install-stack.sh`, `deploy/image/bench.py` and `deploy/image/firstboot-fixture.py`, re-pins `HERMES_INSTALL_SHA256` to the served script's own bytes (71,922 B, `834210f0…`, byte-identical to `scripts/install.sh` in the pinned tree) and writes `dashboard.sessions: gateway`. The installer was re-cut and re-signed (`tools/recut_release.py`), and a re-cut moves `release/release.json`'s bytes under the same release id (the id does not move), so `odile-verify.pin`'s `provision_release_sha256` follows it. The pin is one of the five reviewed files in the archive, so the tarball moves from 20,623 B to 20,622 B and §4.4's command block then checked `197d8943c068e09188eb9f65abcbdfe8138413fb35d9a84f55605b8ed64f1398`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,622 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`, whose 10 December third-cut paragraph records it. No public page changed, no sentence changed, and the release id did not move; the installer, its `release/` copy and the pin carry the new bytes. Card `t_6e5d4367`; the §4.4 line is the tarball hash the tree builds, not an approved sentence; the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-11 | v3.13f: **the signed release manifest is rebuilt at the v1.0.0 pin from a fresh tenant, so the release names the Hermes commit and install-script hash it ships; no approved sentence changed.** `t_6e5d4367`'s first cut (v3.13e) moved the installer pin, but `release/manifest.json`'s signed `hermes` block still recorded `odile/main` @ `e89b13c77b` (v0.23.3) and the 68,015-byte install script's hash while the installer it names pinned `odile/v1.0.0` @ `3b7b27ab49` (v1.0.0) and `834210f0…` (71,922 B). The manifest is now a full fresh-root build: `installer/sim_tenant.py --reset --apply` on `/var/tmp/odile-sim` (29/29; run 2 `tenant: same`, 0 writes; the root's checkout is `3b7b27ab49` fetched from Odile's fork), `scripts/manifest.py build … --generated-at 2026-12-11T03:00:00Z`, then `update/odile_update.py release … --out-dir release` and `tools/recut_release.py`. The `hermes` block moves as one — the commit, the served install script's hash, `pnpm-lock.yaml` (the v1.0.0 checkout carries no `package-lock.json`), a new `uv.lock`, the v1.0.0 Webapp row and the fresh root's skill rows — and `release/skills.tar.gz` is the fresh root's (`a84a5e83…`, 858,110 B). The release id did not move (`2026.12.07-2`); the pin's `provision_release_sha256` follows the document, so the §4.4 tarball moves from 20,622 B to 20,618 B and its command block now checks `9ef60dfdecbbe6b47a78c1907a873cb2a6580fd52c74dc9c75e978b72153573e`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. **Proof:** `app.verifier_bundle()` is 20,618 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`, whose 11 December fourth-cut paragraph records it; the installer's own `--manifest` and `release/manifest.json` now agree on the commit and the install-script hash. No public page changed, no sentence changed; the installer, its `release/` copy, the manifest and the pin carry the new bytes. Card `t_6e5d4367`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-10 | v3.13g: **§4.4's `sha256sum -c` line names the bundle this tree builds; no approved sentence changed.** `t_1b8fe0a4` gave the image's installer a guard for the `/verify` pair it installs: `install-stack.sh` runs `verify.py --check-template verify.html` before either byte is copied and, on a sealed image, proves both files are the pair the release's own installer names (`verify_template_sha256`/`verify_program_sha256`). `verify/verify.py` gained the slot list and the mode, the installer was re-embedded (`installer/embed_verify.py`) and re-cut (`tools/recut_release.py`), and a re-cut moves `release/release.json`'s bytes under the same release id, so `odile-verify.pin`'s `provision_release_sha256` follows it. The pin is one of the five reviewed files in the archive, so the tarball moved to 20,620 B and §4.4's command block then checked `729744afdafb8fabcb0df4d5e6c30d0c7e00eb831882af57898150f0a787d6dc`; the block was byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. No public page changed and the release id did not move; the installer, its `release/` copy and the pin carried the new bytes. Card `t_1b8fe0a4`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-10 | v3.13h: **§4.4's `sha256sum -c` line names the bundle the merged tree builds; no approved sentence changed.** `t_1b8fe0a4` and ODL-1040 (`t_0dd89861`) each re-cut the same release chain, so merging `main` into this card's branch had to take the derived release files from one side and re-run `tools/recut_release.py` from the merged tree: installer `3bd59069e96f92e3228c7e346abeec0426ff5bc7cfae388583c0364d1220007d`, manifest `d0df12bc9ef4d017cba923aa15adde25154b99acd55fa6d2f5033b21a54ccd40`, release document `dc408c8049afe68f2dc65e4b43a82e0f0fdf1a96eb8907cf9ea9ecc69bcb4fb3`, four signatures OK, and the release id still `2026.12.07-2`. Both 10 December v3.13d rows above stay as history; the pin is one of the five reviewed files in the archive, so the merged bundle was 20,619 B and §4.4's command block then checked `4ed28383af1886308208f835fd065696b08902395393423c5e49fdf5418a9e45`. The merge itself changed no public page and no approved sentence, and the release id did not move. Card `t_1b8fe0a4`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-11 | v3.13i: **§4.4's `sha256sum -c` line names the bundle this merged tree builds; no approved sentence changed.** `main` landed the Hermes v1.0.0 rebase (`t_6e5d4367`, v3.13e/v3.13f above) before this card could merge, so the installer now carries both the v1.0.0 pin and this card's `/verify` guard in one file; the two rows above are this card's earlier cuts and stay as history. The derived release files were taken from `main` and `tools/recut_release.py` re-derived them from the merged tree: installer `0212eb2cd189a8ec0d059e553b3918b266a0b9d5bbf8bd9a0854b140dd45ec0c`, manifest `3ac63a17b55eb7615de74bf9e42ef5eebf301a77bfa5cb173c09ee51577d7fc0`, release document `b9dd16002e3223c93cc4faf3164fe9bf0efc9c…`, four signatures OK, and the release id still `2026.12.07-2`. The pin is one of the five reviewed files in the archive, so the merged bundle is 20,623 B and §4.4's command block now checks `28b1b121ce5fb990b3f12f76755404c21f769bffd026de5ca631cc4c19a9f839`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. **Proof:** `app.verifier_bundle()` is 20,623 B and hashes to that value at this card's head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md`. The merge touched no public page and no approved sentence, and the release id did not move. Card `t_1b8fe0a4`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — the Product lead confirms the row under `docs/AGENT-ORG.md` §3 (D-002); verifier review. | Product lead |
| 2026-12-12 | v3.13j: **the v3.8 row's "a judge can no longer read the key" clause stopped holding when the meter was retired and the key became the agent unit's `EnvironmentFile=`; the row stays as the dated record, and no approved §1 sentence changes.** v3.8 (10 November) recorded ODL-391's split, with the key in `/etc/odile-demo/meter.env` (0600 root) and two proofs that a judge could not read it (`/api/env/reveal` 404, `cat` Permission denied). The meter is retired (`t_e237e261`, v3.9c) and the machine's one key is `/etc/odile/key.env`, 0600 root:root, which `odile-agent.service` reads through `EnvironmentFile=`; the profile `.env` copy is gone (`t_ac8e31ef`, 11 December). `cat /etc/odile/key.env` still answers Permission denied, but at this head a judge reads the key three ways, measured on `demo.odile.fyi` on 12 December through the published `judge` login: the inherited `shell.exec` environment carries `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY` (the demo's build `2bd378ed1b`, release `2026.11.2`, predates the scrub rule); the gateway's `/proc/<pid>/environ` carries the same value under the same `tenant` uid with `kernel.yama.ptrace_scope` `0`; and `sudo cat /etc/odile/key.env` reads the store because the judge is `(ALL) NOPASSWD: ALL`. The shipped release `2026.12.07-2` (Hermes commit `3b7b27ab`) closes only the first path — its `shell.exec` child-environment scrub drops every `HERMES_CUSTOM_*_API_KEY` — so even an upgraded demo leaves `/proc` and the root-only store. The boundary is the approved demo row, unchanged: "The demo shell runs as the same user as the profile, so it can spend against Odile's shared balance. It is not a tenant secret." Evidence: card `t_b981bed1`; `docs/security/DECISION-demo-inference-key-scrub-2026-12-12.md` §§1–2; `docs/security/VERDICT-demo-nnp-2026-12-10.md` §6's residual row. No §1 row added or re-cut; no public page changed. By the Product lead under `docs/AGENT-ORG.md` §3; verifier review. | Product lead |
| 2026-12-10 | v3.13k: **§4.4's `sha256sum -c` line names the bundle the merged v3.13 cut builds; no approved sentence changed.** The v3.13 cut re-embedded the installer with the card's files (`installer/first_visit.py`, `scripts/repo_key.py`, `scripts/tls_cert.py`, `scripts/backup.py`, the first-visit page, `templates/verify.html`) on the tree that merges `main` through ODL-1040's retirement of the vendored Hermes Mini renderer, ODL-1042's demo-session lifecycle, the pool's `reap()` rename-back, the receiver's Odile release-id refusal and `t_66c7ca3d`'s release-id grammar, so the installer keeps the `-N` suffix the heartbeat accepts, and re-cut the signed pair to `release/release.json` `2026.12.09-1` (`74e21ef4…`, 3,615 B; installer `a8784c7c…`, 1,868,439 B; manifest `dfa24c17…`, 49,954 B); `odile-verify.pin` is one of the five reviewed files in the archive, so its rewritten `provision_release` moves the tarball from ODL-1040's 20,623 B to **20,620 B**, and §4.4's command block now checks `12d1b233e4ad3a870854775100e61ebc6ac485fbc59867d72c4c64b37e983fe3`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,620 B and hashes to that value at this head; `tests/test_verify.py::BundleTests.test_the_published_hash_is_the_bundle_in_this_tree` binds the same hash into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/security/CLAIMS-VERDICT-strict.md` (whose 10 December second-cut bundle paragraph records it) and §4.4's fence equality. The 20,623 B value it replaces is the one in the v3.13d row and in that verdict's `t_0dd89861` paragraph; the branch's pre-merge v3.13 cut was 20,624 B (the 9 December v3.13 paragraph) and v3.13b's was 20,619 B, and neither of those is re-quoted here. No public sentence moved with the re-pin — the v3.13 copy rows are v3.13's own — so no page was re-embedded for it and the cut above is the re-sign. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence, so the deck's wording is unchanged — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-11 | v3.13l: **§4.4's `sha256sum -c` line names the bundle the 11 December v3.13 re-cut builds; no approved sentence changed.** After the merge of `main` `2bf4b4fd` the cut re-ran on the merged tree and `installer/first_visit.py`'s own v3.13 text was corrected where it still described the retired artifact: the module docstring's done-page sentence, the rebuild paragraph (the typed code, `pending`, promotes into `/etc/odile/repo-key`), the code-grammar and fingerprint bullets (the pin is on the heartbeat's `facts.tls`, not in a file), the retired download's 410 bullet, `DEFAULT_RECOVERY`'s comment, the restore docstring's exit 12, its journal line, the `--restore` help and two `deploy/image/install-stack.sh` comments; the machine-free simulation (`installer/sim_tenant.py`) stopped passing the retired `--i-have-copied-it` gate and asserts the key file (0600, `current`=the install-time password, no `pending`) and no `recovery.txt`. The re-embed and re-sign then produced `release/release.json` `2026.12.09-1` (`2896ea04…`, 3,615 B; installer `ea528f3e…`, 1,868,418 B; manifest `4623ee14…`, 49,954 B); `odile-verify.pin` is one of the five reviewed files, so the tarball moves from 20,620 B to **20,619 B** and §4.4 checks `aa3035d09bc2d90698eb04e26ec7a58280c7aa358f55eb53172104dacea4b7a1`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,619 B and hashes to that value at this head; `tests/test_verify.py::BundleTests.test_the_published_hash_is_the_bundle_in_this_tree` binds it into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md`, `docs/security/CLAIMS-VERDICT-strict.md` (the 11 December third-cut paragraph) and §4.4's fence equality; `installer/odile_install.py --self-test` PASS and `tools/recut_release.py --check` rc=0. The 20,620 B value it replaces is the v3.13k row's; no public sentence moved (docstrings, comments, one journal line, one CLI help and a dev harness), so no page was re-embedded for it. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-11 | v3.13m: **§4.4's `sha256sum -c` line names the bundle the v3.13 cut builds on the tree that merges `main` `59fdde2dfc1437e65cfc0812c18e15f9555d01ec`; no approved sentence changed.** `main` moved past the branch's 12:15 stamp to `59fdde2dfc1437e65cfc0812c18e15f9555d01ec` (ADR-011: the Hermes pin to Odile's branch `odile/v1.0.0` at `3b7b27ab`, and the signed manifest rebuilt from a fresh scratch tenant at that pin), and the merge conflicted on the signed pair, the pin and the four §4.4 homes. The merge kept both histories — rows `v3.13k` and `v3.13l` (this branch) and `v3.13e` and `v3.13f` (`t_6e5d4367`) — took `main`'s fresh-root `release/manifest.json` and re-ran the cut order on the merged tree: the installer is `d323461d…` (1,868,563 B), the manifest `e9672f27…` (51,894 B) and `release/release.json` is `0ca6c051…` (3,863 B, `2026.12.09-1`), which `odile-verify.pin` names. The pin is one of the five reviewed files in the archive, so the tarball moves from 20,619 B to **20,621 B** and §4.4's command block checks `2cc368dfdb6cf1bb1526e633b426ae0e0938e0b25e1ef20628cad72240197f99`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4 and its other three lines are unchanged. **Proof:** `app.verifier_bundle()` is 20,621 B and hashes to that value at this head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds it into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md` (the 11 December sixth-cut paragraph) and §4.4's fence equality; `installer/odile_install.py --self-test` PASS and `tools/recut_release.py --check` rc=0. The 20,619 B value it replaces is the `v3.13l` row's; no public sentence moved with the merge (`main`'s v1.0.0 change is the installer pin and the manifest's own rows), so no page was re-embedded for it. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-12 | v3.13n: **§4.4's `sha256sum -c` line names the bundle the v3.13 cut builds on the tree that merges `main` `81c1dcd0`; no approved sentence changed.** The brand round 4 contract review found the release record naming documents that are not in the tree, so the cut re-ran on today's `main` after the signed notes' supersede parenthetical was corrected to the measured `2026.12.07-2` build (sha `0212eb2c`, 1,859,318 bytes, `2026-12-11T03:00:00Z`) and `docs/runbooks/install.md` §12.6 was rewritten from this tree's pair. `main`'s own `v3.13g`–`v3.13i` (`t_1b8fe0a4`) took those letters before this branch's earlier cuts, so the branch's three rows are renumbered `v3.13k`–`v3.13m` here and keep their history. Measured at this head: installer sha `9b710fb2` (1,870,913 B), manifest sha `ab57cdd5` (51,894 B) and `release/release.json` sha `05f52b2f` (3,941 B, `2026.12.09-1`), which `odile-verify.pin` names, with four signatures OK and `tools/recut_release.py --check` rc=0. The pin is one of the five reviewed files in the archive, so the tarball is 20,624 B and §4.4's command block checks `aa6ca0bb838573c9b865c7c86a42620ad9b0b79233cfd5e176a180d48fc7226b`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. **Proof:** `app.verifier_bundle()` is 20,624 B and hashes to that value at this head; `tests/test_verify.py::BundleTests.test_the_published_hash_is_the_bundle_in_this_tree` binds it into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md` (the 12 December seventh-cut paragraph) and §4.4's fence equality; `installer/odile_install.py --self-test` PASS. No public sentence moved; `main`'s later merges (`df1071e5`, `5afc4508`, `2f15643c`) moved no release or embedded byte. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-12 | v3.13o: **§4.4's `sha256sum -c` line names the bundle this tree builds on the merge of `main` `b71dd1d3`; no approved sentence changed.** The brand round 5 contract review found the record naming a cut that does not exist under the id it named: the signed notes and `docs/runbooks/install.md` §12.6 both called ODL-1040's cut (installer sha `f747b06d…`, 1,856,823 bytes) a `2026.12.09-1` cut, and `f747b06d…` is the installer at commit `9c727b00`, whose `release/release.json` bakes `2026.12.07-2` at `2026-12-07T17:27:00Z` (2,120 bytes); measured, no ref outside this branch carries a `release/release.json` naming `2026.12.09-1`, and `main`'s document is `2026.12.07-2` (`0212eb2c…`). Both records now name it as `main`'s own ODL-1040 cut under `2026.12.07-2`, which this cut supersedes, and §12.6's merge list names the merges the stamped tree carries (`81c1dcd0…`, `df1071e5…`, `5afc4508…`, `2f15643c…`, `c10544e9…`, `2137ffb5…`, `f77e69e4…`, `b71dd1d3…`); the `v3.13n` row's enumeration of what `main`'s design-quality merges touched is dropped, keeping its true conclusion. The cut re-ran on the merged tree and moved no embedded byte, so the installer keeps sha `9b710fb2` (1,870,913 B) and the manifest `ab57cdd5` (51,894 B); the corrected notes moved `release/release.json` to sha `30b5f48d` (3,930 B, `2026.12.09-1`), which `odile-verify.pin` names, with four signatures OK and `tools/recut_release.py --check` rc=0. The pin is one of the five reviewed files in the archive, so the tarball is 20,625 B and §4.4's command block checks `52549b5471c4cac0cbdfe8ef4e019718578b303df4764d996a7cb9fb5b241f51`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. **Proof:** `app.verifier_bundle()` is 20,625 B and hashes to that value at this head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds it into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md` (the 12 December eighth-cut paragraph) and §4.4's fence equality; `installer/odile_install.py --self-test` PASS. No public sentence moved. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review; verifier review. | Product lead |
| 2026-12-12 | v3.13p: **§4.4's `sha256sum -c` line names the bundle the v3.13 cut builds after the reset's rekey became best-effort; no approved sentence changed.** The verifier's contract review found `installer/first_visit.py`'s `_reset_signin` blocking the sign-in write on the migration rekey and answering 500 when it failed, while ADR-backup §7.2's Reset row makes it **best-effort** and "none on a v3.13 machine"; reproduced with the harness's stub forced to restic exit 12, the old password still signed in. The reset now continues to the sign-in write on a non-zero exit (logged to stderr, no new user-facing sentence), puts the key file back byte-for-byte so `repo_key.choose` keeps the legacy file as the machine's key, skips the rekey entirely when the key file's `current` is the derived `P` and no legacy file exists, and is covered by `tests.test_first_visit.ResetTests.test_a_failed_reset_rekey_does_not_block_the_sign_in_and_retries` and `test_a_v313_reset_never_calls_the_rekey`. The re-embed and re-cut produced installer sha `e596e693` (1,873,713 B), manifest `1878e611` (51,894 B) and `release/release.json` sha `83f3a036` (4,555 B, `2026.12.09-1`), which `odile-verify.pin` names, with four signatures OK and `tools/recut_release.py --check` rc=0; the embedded `first_visit.py` pin is `d3a50f8d` (129,262 B), and the signed notes' embedded-file sentence, its supersede parenthetical and its merge head now name this tree (`main` through `938eb8f9`; measured, its later heads move no release, installer, page, template or skill byte). The pin is one of the five reviewed files, so the tarball is 20,622 B and §4.4's command block checks `9f894ee4370487f032a9f929c703dde021bd874276cf16301436c0e056313768`; the block is byte-for-byte `docs/product/CLAIMS-RECUT-STRICT.md` §4.4. **Proof:** `app.verifier_bundle()` is 20,622 B and hashes to that value at this head; `tests/test_verify.py::BundleTests::test_the_published_hash_is_the_bundle_in_this_tree` binds it into `docs/runbooks/verify.md`, `docs/product/CLAIMS-RECUT-STRICT.md` and `docs/security/CLAIMS-VERDICT-strict.md` (the 12 December ninth-cut paragraph) and §4.4's fence equality; `installer/odile_install.py --self-test` PASS. No public sentence moved — the reset's answer is the existing `Your sign-in is changed.` — so no pixel pass is owed. Card `t_6b4d8cc5`; the §4.4 line is the tarball hash the tree builds, not an approved sentence — by the Product lead under `docs/AGENT-ORG.md` §3 (D-002); Designer review (round 6 still certifies every shipped surface); verifier review. | Product lead |
