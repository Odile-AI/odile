# Privacy Policy — exact proposed wording

> **Superseded at `2bc5d07d` (2 December 2026).** This file is the proposed
> wording, kept as the drafting record. The applied text is `web/privacy.html`;
> the differences are recorded in `docs/legal/2026-12-02-terms-and-privacy.md`
> §7.2. Do not apply this draft again.

**How to use this file.** Replace the body of `web/privacy.html` (everything inside `<main id="main">` after the `<h1>`) with the sections below. Keep the `<h1>Privacy</h1>`, the brand link, the existing section ids and order — `short`, `hq`, `onboard`, `leaves`, `never`, `retention`, `access`, `logs` — and add only `<h3>` subsections inside them. Give every section `aria-labelledby="<its id>"`, as the applied page does. Do **not** add any `http(s)://` link, `<script>`, iframe or third-party request. The inventory tables under `hq`, `onboard` and `leaves` are reproduced at the end as the schema appendix; they must be applied in full, because `tests/test_legal.py` checks every `table.column` in every store against a `table.inventory`.

Every sentence of prose below was listed in the memo's Appendix A; the applied block is `docs/CLAIMS.md` §1 *Privacy notice* (v3.12), and `tests/test_claims.py::PrivacyTests` maps the page to it.

---

## Header

```html
<p class="lede">Odile is the controller of your account data. This page explains what we hold, why, where it goes, and what you can ask us to do with it.</p>
<p class="note">Version 1.0, 2 December 2026. See also the <a href="/terms">terms of service</a>.</p>
```

---

## `id="short"` — 1. The short version

- No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase.
- There is no passphrase to type.
- Support access exists only when you grant it, for as long as you grant it.
- We can stop it.
- No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page.
- We hold your account data and the operational records needed to run your machine; we do not hold your disk key, your password, your prompts or your files.
- You can ask us for a copy, correction, deletion, restriction, portability or objection, and you can complain to a regulator.

---

## `id="hq"` — 2. What we hold at HQ

Odile is the controller of your account data.

We hold your account data and the records needed to build, run, back up and delete your machine.

We get your account data from you, and from Stripe when payments begin.

You must give us the account data to create an account; without it, we cannot provide the service.

We do not hold your disk key, your password, your prompts or your files.

You are the controller of what is on your machine; Odile hosts it and cannot read it.

**The short list.**

| What | Why | Kept |
|---|---|---|
| Your email address and the day it arrived | to write to you and identify the account | until you ask us to delete it |
| Your password and your recovery code, each as a scrypt hash | to sign you in and to reset the account password; neither hash is the password or the code | with the account |
| The record of your machine: its name, address, plan, release, expiry and state | to build, run, suspend and delete the machine | after the machine is destroyed |
| The invitation code you used, as a hash and its first eight characters | to hand out one invitation at a time and to see which account each code created | permanently |
| The machine’s heartbeat: a signed note that it is up, with disk, spend, versions and the last backup | to watch the machine and to show its state on the account page | while the machine exists |
| Support grants: who was let in, why, and until when | to record every grant session | with the machine record |
| The event log and the admin log | to keep the machine’s history and the record of every console action; both are append-only | permanently |
| Your payment record at Stripe, when payments begin | to take the monthly payment and to show whether the subscription is open | while the subscription is open |
| One first-party cookie after you confirm | to keep you signed in to your account page | in your browser for 30 days |

### Every field, by store

This table names every field we hold at HQ, by its store and column.

<!-- Apply the full `hq` inventory table from Appendix B here, unchanged. -->

Odile sees your password when you register and when you sign in at the account page and keeps only a hash of it. Your machine is built with a copy of that hash; after that, changing one does not change the other.

---

## `id="onboard"` — 3. What lives on your machine

It is a Debian machine and you are root.

The disk is encrypted with LUKS2.

Your Odile password opens your machine and your account page. You chose it when you registered. The sign-in is yours; HQ holds a hash of your password, never the password.

<!-- Apply the full `onboard` inventory table from Appendix B here, unchanged. -->

The agent runs as `odile` with sudo; it can read every file on the machine.

The machine is in Montreal, Canada.

---

## `id="leaves"` — 4. What leaves the machine

<!-- Apply the full `leaves` inventory table from Appendix B here, unchanged. -->

Your prompts go from your machine to the enclave. They do not pass through Odile’s servers.

Memory is encrypted by the CPU.

For the prompts your machine sends to NEAR AI, Odile acts as your processor and NEAR AI is its subprocessor.

NEAR AI processes your prompts under its own terms, which say it does not use them to train models.

NEAR AI is a US company; it does not publish the region where inference runs.

The backup is encrypted on the machine, and only you hold its password.

The backup is in Finland.

---

## `id="never"` — 5. What we never hold

- There is no passphrase to type.
- Odile does not hold your disk key, your password, your prompts or your files.
- Odile does not hold a standing key to your machine.
- Odile cannot read the encrypted backup.

---

## `id="retention"` — 6. Retention, deletion and your rights

### Retention

- The waitlist keeps the address, the day it arrived and the link in the confirmation; deleting the address leaves the count.
- The machine record stays after the machine is destroyed; the event log is append-only and holds no credential.
- When your account is deleted, the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it.
- We keep your account data while your account is open.
- We keep mail logs for four weeks, and the signup rate limit in memory for ten minutes.
- We keep the event log, the admin log and the invitation record after the account is deleted; they hold no password or key.
- We delete or anonymise other data when the purpose ends.

### Your rights

- You can ask us for a copy of your personal data.
- You can ask us to correct it, delete it, restrict its use, object to its use, or port it.
- You can ask us to stop using your data for direct marketing at any time.
- You can withdraw consent at any time where we rely on consent.
- You can complain to the Privacy Commissioner for Personal Data in Hong Kong, or to the regulator where you live.
- To exercise a right, email help@odile.fyi.
- We answer within 40 days for a Hong Kong data access or correction request, and within one month for a request under the EU or UK GDPR.
- We may need to verify your identity first.
- If we refuse, we will tell you why and how to complain.

### Legal bases

- We process your account data to perform our contract with you.
- We process it to comply with law.
- We process it for our legitimate interests in running, securing and improving the service.
- Where we rely on consent, you can withdraw it at any time.

### Automated decisions

We do not use automated decision-making that produces legal or similarly significant effects about you.

### Children

The service is for people aged 18 and over.

We do not knowingly collect personal data from children.

If you believe a child has given us personal data, email help@odile.fyi and we will delete it.

---

## `id="access"` — 7. The access model

- No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase.
- No one at Odile can log in unless you grant it: no standing key, no root password, no disk passphrase.
- The boot key in the command line is a public key with no private half. It is plumbing, not a credential.
- There is no passphrase to type.
- Support access exists only when you grant it, for as long as you grant it.
- A grant is a handover, not a peek.
- We can stop it.

---

## `id="logs"` — 8. Logs, cookies, sharing, transfers, security and contact

### Logs and diagnostics

- Our web server keeps no access log; mail logs keep addresses, times and delivery status for four weeks.
- The signup rate limit keeps a short hash of the IP address in memory for ten minutes; it never touches disk.
- A heartbeat is a signed note from your machine: that it is up, its disk, uptime, spend and versions, the last backup, the last brief, and an upgrade’s release and booked window. It carries no prompt and no file.
- The grant log is written on the machine; a root shell can edit it.
- `odile-diag` bundles logs, versions, disk usage and service state. No password, no key, no prompt history, no file contents.

### Cookies

No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page.

The cookie is named `odile_account`. It is HttpOnly, SameSite=Lax, lasts 30 days, and is sent with every request to the site.

The account cookie is strictly necessary, so the site shows no cookie banner.

We set no advertising or analytics cookie.

### Sharing and subprocessors

| Provider | What it does | Where |
|---|---|---|
| Servury | hosts the machine | Montreal, Canada |
| Hetzner | stores the nightly backup | Helsinki, Finland |
| NEAR AI (Jasnah, Inc.) | runs inference in a hardware enclave | United States; serving region not published |
| Stripe | processes payments when payments begin | United States and Ireland |
| Cloudflare | answers DNS for odile.fyi | global anycast |
| Odile mail | sends service email | Montreal, Canada |

We share personal data only with these providers, with a regulator or court when the law requires it, and with a successor if the service is sold.

We do not sell your personal data or share it for cross-border behavioural advertising.

### International transfers

Your account data is held in Canada; the backup is in Finland; inference runs at NEAR AI.

Canada is the subject of an EU adequacy decision for organisations subject to PIPEDA; Finland is in the EEA.

NEAR AI’s data processing agreement includes the EU and UK standard contractual clauses.

Where data leaves Hong Kong or the EEA, we use a lawful transfer mechanism.

### Security

The disk is encrypted with LUKS2 and the key is sealed to the measured boot.

Passwords and recovery codes are stored as scrypt hashes.

The account cookie is HttpOnly and signed with a key held on the server.

No method of transmission or storage is completely secure.

If a breach affects your personal data, we will tell you and the regulator when the law requires it.

### AI

The agent on your machine is an AI system.

Its output can be wrong, incomplete or out of date.

NEAR AI processes your prompts in a hardware enclave and does not use them to train models.

### Changes

We will email you before a change that matters to this page.

The new version and its date will appear here.

### Contact

The controller is [Odile’s legal name], [registered address], Hong Kong.

Our privacy contact is help@odile.fyi.

Our European Union representative is [name, address, email].

Our United Kingdom representative is [name, address, email].

If you need a data processing agreement, email help@odile.fyi.

We have not appointed a data protection officer; the privacy contact handles data protection questions.

This page is a notice, not a contract; the terms of service govern the service.

---

## Appendix A — Proposed `docs/CLAIMS.md` section (verbatim)

The Product Lead owns `docs/CLAIMS.md`. Add this block after §1’s reductions table, before §1a, and move the header to `v3.12` with `**Last reviewed:** 2 December 2026`. The sentences are exactly the prose above; the tables are checked by `tests/test_legal.py`, not by the sentence mapping.

```markdown
### Privacy notice — the 2026-12-02 legal text

These are the sentences the rewritten privacy page carries (the notice’s prose,
not its tables). They are approved as a block on 2 December 2026: the General
Counsel drafted them, the Product Lead owns this deck, and the verifier reviews
the page against them. They restate the rows above, add the controller and
contact, the legal bases, the rights, the subprocessors, the transfers, the
security, the age floor and the change procedure. They do not widen an access
row or a reliability row.

- "Odile is the controller of your account data."
- "This page explains what we hold, why, where it goes, and what you can ask us to do with it."
- "Version 1.0, 2 December 2026."
- "See also the terms of service."
- "We hold your account data and the records needed to build, run, back up and delete your machine."
- "We get your account data from you, and from Stripe when payments begin."
- "You must give us the account data to create an account; without it, we cannot provide the service."
- "We do not hold your disk key, your password, your prompts or your files."
- "You are the controller of what is on your machine; Odile hosts it and cannot read it."
- "This table names every field we hold at HQ, by its store and column."
- "Odile sees your password when you register and when you sign in at the account page and keeps only a hash of it. Your machine is built with a copy of that hash; after that, changing one does not change the other."
- "It is a Debian machine and you are root."
- "The disk is encrypted with LUKS2."
- "Your Odile password opens your machine and your account page. You chose it when you registered. The sign-in is yours; HQ holds a hash of your password, never the password."
- "The agent runs as odile with sudo; it can read every file on the machine."
- "The machine is in Montreal, Canada."
- "Your prompts go from your machine to the enclave. They do not pass through Odile's servers."
- "Memory is encrypted by the CPU."
- "For the prompts your machine sends to NEAR AI, Odile acts as your processor and NEAR AI is its subprocessor."
- "NEAR AI processes your prompts under its own terms, which say it does not use them to train models."
- "NEAR AI is a US company; it does not publish the region where inference runs."
- "The backup is encrypted on the machine, and only you hold its password."
- "The backup is in Finland."
- "The waitlist keeps the address, the day it arrived and the link in the confirmation; deleting the address leaves the count."
- "The machine record stays after the machine is destroyed; the event log is append-only and holds no credential."
- "When your account is deleted, the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it."
- "We keep your account data while your account is open."
- "We keep mail logs for four weeks, and the signup rate limit in memory for ten minutes."
- "We keep the event log, the admin log and the invitation record after the account is deleted; they hold no password or key."
- "We delete or anonymise other data when the purpose ends."
- "You can ask us for a copy of your personal data."
- "You can ask us to correct it, delete it, restrict its use, object to its use, or port it."
- "You can ask us to stop using your data for direct marketing at any time."
- "You can withdraw consent at any time where we rely on consent."
- "You can complain to the Privacy Commissioner for Personal Data in Hong Kong, or to the regulator where you live."
- "To exercise a right, email help@odile.fyi."
- "We answer within 40 days for a Hong Kong data access or correction request, and within one month for a request under the EU or UK GDPR."
- "We may need to verify your identity first."
- "If we refuse, we will tell you why and how to complain."
- "We process your account data to perform our contract with you."
- "We process it to comply with law."
- "We process it for our legitimate interests in running, securing and improving the service."
- "Where we rely on consent, you can withdraw it at any time."
- "We do not use automated decision-making that produces legal or similarly significant effects about you."
- "The service is for people aged 18 and over."
- "We do not knowingly collect personal data from children."
- "If you believe a child has given us personal data, email help@odile.fyi and we will delete it."
- "Our web server keeps no access log; mail logs keep addresses, times and delivery status for four weeks."
- "The signup rate limit keeps a short hash of the IP address in memory for ten minutes; it never touches disk."
- "A heartbeat is a signed note from your machine: that it is up, its disk, uptime, spend and versions, the last backup, the last brief, and an upgrade's release and booked window. It carries no prompt and no file."
- "The grant log is written on the machine; a root shell can edit it."
- "odile-diag bundles logs, versions, disk usage and service state. No password, no key, no prompt history, no file contents."
- "No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page."
- "The cookie is named odile_account. It is HttpOnly, SameSite=Lax, lasts 30 days, and is sent with every request to the site."
- "The account cookie is strictly necessary, so the site shows no cookie banner."
- "We set no advertising or analytics cookie."
- "We share personal data only with these providers, with a regulator or court when the law requires it, and with a successor if the service is sold."
- "We do not sell your personal data or share it for cross-border behavioural advertising."
- "Your account data is held in Canada; the backup is in Finland; inference runs at NEAR AI."
- "Canada is the subject of an EU adequacy decision for organisations subject to PIPEDA; Finland is in the EEA."
- "NEAR AI's data processing agreement includes the EU and UK standard contractual clauses."
- "Where data leaves Hong Kong or the EEA, we use a lawful transfer mechanism."
- "The disk is encrypted with LUKS2 and the key is sealed to the measured boot."
- "Passwords and recovery codes are stored as scrypt hashes."
- "The account cookie is HttpOnly and signed with a key held on the server."
- "No method of transmission or storage is completely secure."
- "If a breach affects your personal data, we will tell you and the regulator when the law requires it."
- "The agent on your machine is an AI system."
- "Its output can be wrong, incomplete or out of date."
- "NEAR AI processes your prompts in a hardware enclave and does not use them to train models."
- "We will email you before a change that matters to this page."
- "The new version and its date will appear here."
- "The controller is [Odile's legal name], [registered address], Hong Kong."
- "Our privacy contact is help@odile.fyi."
- "Our European Union representative is [name, address, email]."
- "Our United Kingdom representative is [name, address, email]."
- "If you need a data processing agreement, email help@odile.fyi."
- "We have not appointed a data protection officer; the privacy contact handles data protection questions."
- "This page is a notice, not a contract; the terms of service govern the service."
```

**Version row for §6:**

```markdown
| 2026-12-02 | v3.12: **the privacy notice is rewritten as a legal notice; the terms are rewritten as a contract.** Savio asked the Chief of Staff for a legal review of why the pages are needed, how comparable projects prepare them and what applies to Odile, then a rewrite. The General Counsel's memo is `docs/legal/2026-12-02-terms-and-privacy.md`; the exact wording is in `docs/legal/2026-12-02-terms-draft.md` and `docs/legal/2026-12-02-privacy-draft.md`. `web/privacy.html` gains the controller and contact, the legal bases, the rights and the complaint route, the subprocessors and their locations, the transfer mechanism, the security summary, the age floor, the AI notice and the change procedure, while keeping every inventory column, the access rows, the cookie row and the retention row verbatim; the schema inventory remains the appendix. `web/terms.html` is rewritten as a complete contract: identity and acceptance, eligibility, the free alpha and what happens at its end, acceptable use with the host's flow-down, egress, suspension and deletion, cancellation and refunds, availability and backups, changes, IP and AI output, disclaimers, liability, indemnity, governing law and general terms. The new privacy sentences are entered in §1 *Privacy notice*; the deck's version moves to v3.12. No access-model sentence, price, or reliability row changes. Card `t_0ed157f0`; by the Chief of Staff on the General Counsel's draft; Product Lead review; verifier review. | Product lead |
```

---

## Appendix B — Schema inventory (apply unchanged)

The three tables below are the current `web/privacy.html` inventory. They must be applied with `class="inventory"` (and the `hq` / `onboard` / `leaves` class) so `tests/test_legal.py` can read every `table.column`. Do not drop a row, a column or a `<code>` token.

### B.1 `hq` — every field held at HQ

```html
<div class="scroll"><table class="inventory hq">
  <caption>Every field is named by its store and column.</caption>
  <thead><tr><th scope="col">What</th><th scope="col">Why</th><th scope="col">Kept</th></tr></thead>
  <tbody>
    <tr><td>Your email address, and the day it arrived<span class="fields"><code>waitlist.id</code> <code>waitlist.email</code> <code>waitlist.created_at</code> <code>waitlist.source</code> <code>waitlist.unsubscribed</code></span></td><td>to write to you and identify the account</td><td>until you ask us to delete it</td></tr>
    <tr><td>Your account: the address, the scrypt verifier of the password you chose, the scrypt verifier of your machine’s recovery code, the confirmation, the 14-day trial and the one machine it builds<span class="fields"><code>accounts.id</code> <code>accounts.slug</code> <code>accounts.email</code> <code>accounts.password_hash</code> <code>accounts.recovery_hash</code> <code>accounts.confirm_token_hash</code> <code>accounts.confirm_expires_at</code> <code>accounts.email_verified_at</code> <code>accounts.session_epoch</code> <code>accounts.trial_started_at</code> <code>accounts.trial_ends_at</code> <code>accounts.provision_state</code> <code>accounts.provision_queued_at</code> <code>accounts.provision_started_at</code> <code>accounts.provision_finished_at</code> <code>accounts.provision_reason</code> <code>accounts.server_id</code> <code>accounts.ipv4</code> <code>accounts.key_label</code> <code>accounts.key_prefix</code> <code>accounts.created_at</code></span></td><td>to sign you in, to build your machine once, to reset the account password with your recovery code, and to end the trial on its date; both passwords are scrypt hashes, never a password, and the recovery code’s hash opens nothing on its own</td><td>with the machine record</td></tr>
    <tr><td>The change of an account’s address, while both inboxes confirm it<span class="fields"><code>email_changes.id</code> <code>email_changes.account_id</code> <code>email_changes.new_email</code> <code>email_changes.old_token_hash</code> <code>email_changes.new_token_hash</code> <code>email_changes.old_confirmed_at</code> <code>email_changes.new_confirmed_at</code> <code>email_changes.expires_at</code> <code>email_changes.completed_at</code> <code>email_changes.created_at</code></span></td><td>to hold the address being moved to and one hash of each inbox’s confirmation link until both confirm, then to record when the address changed; the address on the account itself does not move until both do</td><td>with the account</td></tr>
    <tr><td>The account session: one first-party cookie after you confirm, and the 0600 key that signs it<span class="fields"><code>/var/lib/odile/account-session.key</code></span></td><td>to keep you signed in to your account page; the cookie is HttpOnly, carries the account’s session epoch, expires after 30 days and is the only cookie this site sets</td><td>the cookie in your browser until it expires; the key on disk until it is rotated</td></tr>
    <tr><td>The signup rate limit<span class="fields">a short sha256 of the IP address, in memory, ten minutes</span></td><td>to stop a bot filling the list</td><td>not on disk; gone when the process restarts</td></tr>
    <tr><td>The link in your confirmation<span class="fields"><code>waitlist.token</code></span></td><td>to reopen your confirmation page</td><td>with the address</td></tr>
    <tr><td>The record of your machine: its name, address, plan, the release it reports installed, expiry and state<span class="fields"><code>tenants.id</code> <code>tenants.slug</code> <code>tenants.email</code> <code>tenants.state</code> <code>tenants.server_id</code> <code>tenants.ipv4</code> <code>tenants.plan</code> <code>tenants.release</code> <code>tenants.expires_at</code> <code>tenants.claimed_at</code> <code>tenants.installed_at</code> <code>tenants.last_heartbeat</code> <code>tenants.created_at</code></span></td><td>to build, bill, suspend and delete the machine</td><td>after the machine is destroyed</td></tr>
    <tr><td>Your boot public key and the setup-token hash<span class="fields"><code>tenants.ssh_public_key</code> <code>tenants.setup_token_hash</code></span></td><td>the only key; the installer’s one use</td><td>with the machine record</td></tr>
    <tr><td>The claim token, as a hash<span class="fields"><code>claims.id</code> <code>claims.tenant_id</code> <code>claims.token_hash</code> <code>claims.created_at</code> <code>claims.expires_at</code> <code>claims.used_at</code></span></td><td>to open the claim page once</td><td>with the machine record</td></tr>
    <tr><td>The setup token, as a hash<span class="fields"><code>seed_tokens.id</code> <code>seed_tokens.tenant_id</code> <code>seed_tokens.token_hash</code> <code>seed_tokens.instance_id</code> <code>seed_tokens.created_at</code> <code>seed_tokens.expires_at</code> <code>seed_tokens.used_at</code></span></td><td>to seed the installer once, on one machine</td><td>with the machine record</td></tr>
    <tr><td>The event log: signup, invite, claim, provision, install, activation, churn<span class="fields"><code>events.id</code> <code>events.tenant_id</code> <code>events.waitlist_id</code> <code>events.kind</code> <code>events.detail</code> <code>events.created_at</code></span></td><td>the funnel and the machine’s history; append-only</td><td>permanently</td></tr>
    <tr><td>The admin log: who did what in the console, to which account, and when<span class="fields"><code>admin_log.id</code> <code>admin_log.account_id</code> <code>admin_log.actor</code> <code>admin_log.action</code> <code>admin_log.previous_email</code> <code>admin_log.new_email</code> <code>admin_log.detail</code> <code>admin_log.created_at</code></span></td><td>the record of every console action; append-only. <code>account_id</code> is null once the account is gone, <code>previous_email</code> and <code>new_email</code> are null for an action that moves no address, and <code>detail</code> carries the JSON that names the account’s address (and any choice the action took), so the line survives its account. A previous address also stays the account’s name for the reset</td><td>permanently</td></tr>
    <tr><td>The invitation codes: each code’s hash and first eight characters, when it was minted and when it expires, who minted it, when it was revoked and by whom, and the account a redeemed code created<span class="fields"><code>invitation_codes.id</code> <code>invitation_codes.code_hash</code> <code>invitation_codes.code_prefix</code> <code>invitation_codes.generated_at</code> <code>invitation_codes.expires_at</code> <code>invitation_codes.days</code> <code>invitation_codes.created_by</code> <code>invitation_codes.revoked_at</code> <code>invitation_codes.revoked_by</code> <code>invitation_codes.redeemed_by_account_id</code> <code>invitation_codes.redeemed_at</code> <code>invitation_codes.detail</code></span></td><td>to hand out one invitation at a time, to see which codes are outstanding and which account each redeemed code created, and to revoke one; only the hash and the first eight characters are stored, never the code itself, and <code>detail</code> may carry the redeemer’s address, so a redeemed code still names who it let in once the account is gone (the mint’s number of days and expiry are in the admin log’s line for the mint)</td><td>permanently</td></tr>
    <tr><td>Support grants<span class="fields"><code>grants.id</code> <code>grants.tenant_id</code> <code>grants.reason</code> <code>grants.created_at</code> <code>grants.expires_at</code> <code>grants.revoked_at</code></span></td><td>who was let in, why, and until when</td><td>with the machine record</td></tr>
    <tr><td>The control-plane record of the same machine<span class="fields"><code>tenant_state.slug</code> <code>tenant_state.state</code> <code>tenant_state.server_id</code> <code>tenant_state.hostname</code> <code>tenant_state.ipv4</code> <code>tenant_state.plan_id</code> <code>tenant_state.release</code> <code>tenant_state.expires_at</code> <code>tenant_state.initramfs_host_key</code> <code>tenant_state.last_heartbeat</code> <code>tenant_state.detail</code> <code>tenant_state.created_at</code> <code>tenant_state.updated_at</code></span></td><td>the ledger the provisioner and the health checks read</td><td>with the machine record</td></tr>
    <tr><td>The machine’s state transitions<span class="fields"><code>tenant_state_events.id</code> <code>tenant_state_events.slug</code> <code>tenant_state_events.kind</code> <code>tenant_state_events.from_state</code> <code>tenant_state_events.to_state</code> <code>tenant_state_events.detail</code> <code>tenant_state_events.created_at</code></span></td><td>the machine’s history; append-only</td><td>permanently</td></tr>
    <tr><td>The recycle pool: each machine that a delete released instead of terminating — its provider id, address and name, when it was released, and whether it is ready for the next tenant<span class="fields"><code>machine_pool.server_id</code> <code>machine_pool.ipv4</code> <code>machine_pool.hostname</code> <code>machine_pool.released_at</code> <code>machine_pool.state</code> <code>machine_pool.detail</code></span></td><td>to hand a prepaid machine to the next tenant instead of spending its term</td><td>until the next provision adopts it, or it is wiped and terminated</td></tr>
    <tr><td>The record of your machine’s NEAR AI key: its label, its first characters, its spend limit and whether it is live<span class="fields"><code>tenant_keys.key_id</code> <code>tenant_keys.slug</code> <code>tenant_keys.label</code> <code>tenant_keys.key_prefix</code> <code>tenant_keys.workspace_id</code> <code>tenant_keys.instance_id</code> <code>tenant_keys.spend_limit_nano</code> <code>tenant_keys.state</code> <code>tenant_keys.issued_at</code> <code>tenant_keys.revoked_at</code> <code>tenant_keys.detail</code></span></td><td>to revoke the right key when the machine is destroyed; the key itself is never in this record</td><td>with the machine record</td></tr>
    <tr><td>The provider’s credit snapshot, read every five minutes for the console: each key’s label, its prefix, the credit it has spent and the org’s remaining balance<span class="fields"><code>/var/lib/odile/keys-usage.json</code></span></td><td>to show, without opening the provider, what each key has used and what is left; no raw key and no prompt is in the file</td><td>overwritten by the next read; the last one stays on disk</td></tr>
    <tr><td>The raw key, in a 0600 file bound to the setup token’s hash<span class="fields"><code>/var/lib/odile/seed-keys.json</code></span></td><td>to hand the key to the machine once, at first boot; the setup token works for 24 hours, and the entry is removed when it is spent or the machine is destroyed</td><td>from the mint to the first boot, or until the machine is destroyed</td></tr>
    <tr><td>The heartbeat key, as a public key<span class="fields"><code>heartbeat_keys.slug</code> <code>heartbeat_keys.public_key</code> <code>heartbeat_keys.registered_at</code></span></td><td>to check each heartbeat’s signature</td><td>while the machine exists</td></tr>
    <tr><td>The signed heartbeats<span class="fields"><code>heartbeats.id</code> <code>heartbeats.slug</code> <code>heartbeats.at</code> <code>heartbeats.received_at</code> <code>heartbeats.body</code> <code>heartbeats.signature</code></span></td><td>that the machine is up; disk, spend, versions, the last backup and an upgrade’s release and booked window</td><td>while the machine exists</td></tr>
    <tr><td>The upgrade booking: the machine’s chosen release and window, the request id that makes a retry the same booking, and the stage HQ has reached<span class="fields"><code>upgrade_windows.id</code> <code>upgrade_windows.slug</code> <code>upgrade_windows.request_id</code> <code>upgrade_windows.release</code> <code>upgrade_windows.window</code> <code>upgrade_windows.origin</code> <code>upgrade_windows.state</code> <code>upgrade_windows.heartbeat_id</code> <code>upgrade_windows.created_at</code> <code>upgrade_windows.updated_at</code></span></td><td>to replace the machine in the window it booked, and to send that booking’s email once</td><td>while the machine exists</td></tr>
    <tr><td>Health alerts<span class="fields"><code>health_alerts.id</code> <code>health_alerts.slug</code> <code>health_alerts.kind</code> <code>health_alerts.tenant</code> <code>health_alerts.symptom</code> <code>health_alerts.first_command</code> <code>health_alerts.detail</code> <code>health_alerts.first_seen_at</code> <code>health_alerts.last_seen_at</code> <code>health_alerts.resolved_at</code> <code>health_alerts.deliveries</code></span></td><td>a failure, and who was told</td><td>while the machine exists</td></tr>
    <tr><td>Stripe<span class="fields">customer id, subscription id, subscription status</span></td><td>the card and the charge stay at Stripe</td><td>while the subscription is open</td></tr>
    <tr><td>Support and abuse mail<span class="fields">the message, the sender’s address, the time</span></td><td>to answer you</td><td>in the help mailbox until it is dealt with</td></tr>
  </tbody>
</table></div>
```

### B.2 `onboard` — what lives on the machine

```html
<div class="scroll"><table class="inventory onboard">
  <thead><tr><th scope="col">What</th><th scope="col">Why</th><th scope="col">Kept</th></tr></thead>
  <tbody>
    <tr><td>The Hermes home: memory, sessions, prompts, files, skills and cron<span class="fields">/home/odile/.hermes</span></td><td>the agent’s work</td><td>on your disk, until you delete it</td></tr>
    <tr><td>The Odile sign-in<span class="fields"><code>HERMES_DASHBOARD_BASIC_AUTH_USERNAME</code> <code>HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH</code> <code>HERMES_DASHBOARD_BASIC_AUTH_SECRET</code></span></td><td>to open the workspace; a scrypt hash and a session secret, never the password</td><td>on the machine, until you change it</td></tr>
    <tr><td>Your machine’s NEAR AI key<span class="fields"><code>/etc/odile/key.env</code></span></td><td>the only inference credential; one key per user, read by the agent at start</td><td>root-only on your disk</td></tr>
    <tr><td>The backup status file<span class="fields">/var/lib/odile/backup.json</span></td><td>the last successful backup, reported in the heartbeat</td><td>on your disk</td></tr>
    <tr><td>The support log<span class="fields">/var/log/odile-support.log</span></td><td>every grant session; a root shell can edit it</td><td>on your disk</td></tr>
    <tr><td>The service journal<span class="fields">systemd journal</span></td><td>boot messages and service state</td><td>on your disk</td></tr>
    <tr><td>The recovery file<span class="fields">backup password and certificate fingerprint</span></td><td>to restore, and to pin the certificate</td><td>kept on your machine, root only; a copy is downloaded to you on your first visit</td></tr>
    <tr><td>The LUKS keyslot<span class="fields">one keyslot, sealed to the measured boot</span></td><td>to unlock the disk</td><td>on your disk</td></tr>
  </tbody>
</table></div>
```

### B.3 `leaves` — what leaves the machine

```html
<div class="scroll"><table class="inventory leaves">
  <thead><tr><th scope="col">What</th><th scope="col">Where</th><th scope="col">In clear</th></tr></thead>
  <tbody>
    <tr><td>The nightly backup</td><td>an SFTP storage box in the European Union (Finland), operated by Hetzner</td><td>no; the repository password is generated on the machine and only you hold it</td></tr>
    <tr><td>Your prompts</td><td>NEAR AI’s confidential cloud, inside a hardware enclave</td><td>no outside the enclave</td></tr>
    <tr><td>The heartbeat</td><td>odile.fyi, signed by the machine</td><td>state, disk, spend, versions, the last backup and an upgrade’s release and booked window</td></tr>
    <tr><td>Mail</td><td>our own mail server at mail.odile.fyi</td><td>the message, never the disk</td></tr>
    <tr><td>The diag bundle, when you send it</td><td>help@odile.fyi</td><td>logs, versions, disk usage, service state; no passphrase, key, prompt or file contents</td></tr>
  </tbody>
</table></div>
```

---

## Applying this draft

1. Replace the `<main>` content after `<h1>Privacy</h1>` with the sections above; keep the `<h1>`, the brand link, the `.lede`/`.note` classes and the eight required ids.
2. Apply the three inventory tables from Appendix B unchanged, with `class="inventory hq"`, `class="inventory onboard"` and `class="inventory leaves"`; keep every `<code>` token.
3. Do not add any `https?://` string, `<script>`, iframe or third-party request.
4. Keep verbatim: the seven access rows, the cookie row, “the only cookie this site sets”, the 30-day retention row and the heartbeat row.
5. Publish the Appendix A block in `docs/CLAIMS.md` first (Product Lead), then run `python3 -m unittest tests.test_claims tests.test_legal tests.test_web_pages`.
6. Fill the controller and representative brackets before publication.
