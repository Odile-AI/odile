# Terms of Service — exact proposed wording

> **Superseded at `7c177088` (2 December 2026).** This file is the proposed
> wording, kept as the drafting record. The applied text is `web/terms.html`;
> clause 5.2's monthly / no-fee model and clause 5.3's pro-rata refund were
> replaced by §5 of the applied page, and the differences are recorded in
> `docs/legal/2026-12-02-terms-and-privacy.md` §7.2. Do not apply this draft
> again.

**How to use this file.** Replace the body of `web/terms.html` (everything inside `<main id="main">` after the `<h1>`) with the sections below, keeping the existing `<h1>Terms</h1>`, the brand link, the `.lede`/`.note` classes, the seven required section ids in this order — `yours`, `use`, `egress`, `suspension`, `cancel`, `uptime`, `changes` — and adding the later sections **with** `aria-labelledby="<the section id>"` (the applied page's pattern). Do not add any `http(s)://` link, script or third-party request. Placeholders in square brackets are the open questions for Savio; they must be filled before publication.

---

## Version block

```html
<p class="lede">These terms are the agreement between you and Odile for your machine.</p>
<p class="note">Version 1.0 · 2 December 2026 · See also the <a href="/privacy">privacy policy</a>.</p>
```

---

## `id="yours"` — 1. Your machine and your account

1.1 **Who we are.** Odile is the trading name of [Odile’s legal name], a company incorporated in [Hong Kong] with its registered office at [registered address] (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.

1.2 **What you get.** We provide one dedicated virtual machine on the internet with a Hermes agent inside it, a workspace you reach through a browser, a nightly encrypted backup, and support by grant. The machine is an AMD SEV-SNP confidential virtual machine. The disk is encrypted with LUKS2. There is no passphrase to type. After a reboot, it starts itself. The seal is the key.

1.3 **Alpha.0 is free.** The current service is a private, invitation-based alpha. Odile pays for the machine and for inference. Each tester receives 14 days and a ten-dollar inference key. There is no price and nothing is charged during the alpha. Payments begin at V0.0.5, a later version, and we will state the price and terms before charging.

1.4 **The trial.** The trial starts when you register and ends on the date shown on your account page. In alpha.0 the end of the trial does not by itself stop the machine: a redeemed account and its machine run until you delete the account or Odile deletes it. An unredeemed invitation code expires 14 days after it is issued. Odile may issue as many invitation codes as it chooses.

1.5 **Eligibility.** You must be at least 18 years old and able to form a binding contract. You must create one account for yourself, give us an email address you control and keep it current, and not use the service if you are subject to sanctions or export-control restrictions that prohibit it. One person, one account, one machine.

1.6 **Your account and your recovery.** You are responsible for everything done through your account and for keeping your password, recovery code and recovery file safe. Your Odile password opens your machine and your account page. You chose it when you registered. It is the only app-layer gate: no 2FA in alpha.0. One recovery code resets both: your account password at the account page and your machine’s sign-in on the machine. There is no emailed reset. If you lose your recovery code there is no other way back: you start a new account, and a backup is the only way to bring the files. Your recovery code works at both places until you replace it; using it does not spend it. Tell us at help@odile.fyi if you believe someone else has used your account.

1.7 **Accepting these terms.** By ticking the box and creating an account, or by using the service after a change to these terms, you agree to these terms and to the privacy policy. If you do not agree, do not create an account and do not use the service. These terms take effect when you create an account or first use the service, whichever is earlier.

1.8 **Term.** These terms begin when you accept them and continue until you delete your account, we terminate the agreement, or the alpha ends.

1.9 **Your machine is yours.** You are root on the machine. The agent runs as the `odile` user with sudo and can read every file on the machine. Anything you install, change or store on the machine is yours, subject to section 8. One machine per person. Nothing is shared.

1.10 **Who can get in.** No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase. No one at Odile can log in unless you grant it: no standing key, no root password, no disk passphrase. Support access exists only when you grant it, for as long as you grant it. A grant is a handover, not a peek. We can stop it. A support grant is a time-boxed door into the running machine. It ends for new logins when it expires or you revoke it. The grant log is written on the machine; a root shell can edit it.

1.11 **The end of the alpha.** We may end alpha.0 or stop offering the service on at least 30 days’ notice to the email address on your account. When an account is deleted, the machine returns to the recycle pool and the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it.

---

## `id="use"` — 2. Acceptable use

2.1 **One machine, one owner.** Use the machine for your own lawful work. Do not use it to carry other people’s traffic or to break other people’s machines.

2.2 **Prohibited uses.** You must not use the service, or allow anyone else to use it, to:

- mine cryptocurrency;
- send spam, unsolicited bulk mail, or mail to a mailing list you do not own or have permission to use;
- run a proxy, VPN resale service, public file host or content delivery network;
- scan, flood, probe or attack another machine without authorisation;
- store or serve illegal content, including child sexual abuse material;
- phish, defraud, impersonate odile.fyi or another person, or misrepresent an AI-generated output as human-created where the law requires disclosure;
- distribute malware or knowingly infringe another person’s copyright, trade mark or other rights;
- break export-control or sanctions law, or use the service in a country or by a person subject to sanctions;
- use the service for a high-risk activity where a failure could cause death, personal injury, or a major environmental or financial loss, unless you have tested it yourself and accepted that risk; or
- do anything else that breaks the law or these terms.

2.3 **Upstream rules.** These restrictions include the rules Odile must pass through from the company that hosts the machine and from the inference provider. You must comply with those rules as they apply to your use. Odile may update this list; the current list is on this page.

2.4 **Responsibility and enforcement.** You are responsible for the content on your machine and for every action taken through it. Odile may remove content, throttle the machine or suspend it to enforce these terms.

2.5 **No resale.** You may not sell, resell, sublicense or redistribute the service, or make it available to another person as a service, except as these terms allow.

---

## `id="egress"` — 3. Egress and fair use

3.1 **No egress meter.** There is no egress meter. Fair use is the limit.

3.2 **Fair use.** A machine that saturates its link for hours, or carries traffic for other people, is outside these terms.

3.3 **Enforcement.** Odile may throttle or suspend a machine that breaks this section. A suspended machine is stopped; its disk stays.

---

## `id="suspension"` — 4. Suspension, deletion and ending the agreement

4.1 **When we may suspend.** Odile may suspend a machine, with notice where it can reasonably give it, if you break these terms, if the machine is used for something illegal or abusive, if the host requires it, if the machine threatens the security or stability of the service, or if a payment is overdue after payments begin.

4.2 **Notice and cure.** Where the breach can be fixed, Odile will normally give you a chance to fix it. Odile may suspend immediately, without notice, for illegal content, an attack on another system, spam, cryptocurrency mining, or a security risk.

4.3 **Effect of suspension.** A suspended machine is stopped; its disk stays. A suspended machine can be resumed while the agreement is open.

4.4 **Termination.** Repeated abuse, or a breach that is not fixed, ends the agreement and the machine is deleted. When the machine is deleted, the encrypted backup is kept for 30 days, then deleted, and the machine returns to the recycle pool.

4.5 **You may end the agreement.** You may end the agreement at any time by deleting your account from the account page or by emailing help@odile.fyi. The account is deleted when the delete completes.

4.6 **We may end the agreement.** Odile may end the alpha, or stop offering the service, on at least 30 days’ notice to the email address on your account. At V0.0.5, if Odile ends the agreement other than for your breach, Odile will refund the unused part of any prepaid period.

4.7 **Survival.** Sections 5, 8, 9, 10, 11, 12 and 13 survive termination.

---

## `id="cancel"` — 5. Cancellation, refunds and withdrawal

5.1 **The alpha is free.** There is nothing to cancel and nothing to refund. You can delete your account at any time from the account page, or by emailing help@odile.fyi.

5.2 **When payments begin.** At V0.0.5 the service will be monthly, and the price, billing period, renewal terms and cancellation route will be stated before you pay. You will be able to cancel at any time, and the machine will run to the end of the period you have paid for. Odile will not charge a cancellation fee. Except where the law requires a refund, a period already started is not refunded.

5.3 **Consumers in the European Union and the United Kingdom.** When the service is paid for, a consumer who buys at a distance has 14 days to withdraw from the contract without giving a reason, unless the service has been fully performed with the consumer’s prior express consent and acknowledgement that the right is lost. To withdraw, email help@odile.fyi before the 14 days end. If you asked us to start during the withdrawal period and the service is only partly performed, you will pay a proportionate amount for what was supplied; Odile will refund the rest within 14 days of your notice. Nothing in these terms removes a statutory right you have as a consumer.

5.4 **Effect of cancellation.** When your account is deleted, the machine is stopped and then returns to the recycle pool; the encrypted backup is kept 30 days, then deleted.

5.5 **Payment errors.** If you are charged in error, email help@odile.fyi and we will correct it. If you raise a chargeback, we may suspend the machine while the dispute is open.

---

## `id="uptime"` — 6. Availability, backups and support

6.1 **Availability.** The machine runs around the clock. Uptime is published on the status page. The alpha has no service-level agreement and no uptime credit. Odile may take the service down for maintenance and will give notice of planned maintenance where it can.

6.2 **Backups.** Backed up nightly. Rebuildable in under an hour — without a key.

6.3 **What the backup is.** The backup is encrypted on the machine. The backup password is generated on the machine and only you hold it. The recovery file holds the backup password and the certificate fingerprint. Keep a copy of anything you cannot lose. A backup is a safety net, not a substitute for your own copy. The last day may be lost. When your account is deleted, the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it.

6.4 **Support.** Support and abuse mail goes to help@odile.fyi and is read by a person; the target is an answer within 24 hours. Support access to the machine exists only when you grant it, for as long as you grant it.

6.5 **Exclusions.** Odile is not responsible for a failure of the host, the network, the inference provider, or an event outside its reasonable control.

---

## `id="changes"` — 7. Changes to these terms

7.1 **Changes.** Odile may change these terms. Odile will email the address on your account before a change that matters, at least 14 days before it takes effect (and at least 30 days before a price increase), and will put the new version and its date on this page.

7.2 **Your right to exit.** If you do not agree to a change that materially reduces what you get, you may delete your account before it takes effect. If you keep using the service after the change takes effect, the new terms apply.

7.3 **Changes required by law.** A change required by law may take effect immediately.

---

## `id="content"` — 8. Your content, our content and AI output

8.1 **You own your content.** You own everything you put on the machine and everything the agent creates for you on it. Odile does not claim ownership of it.

8.2 **The licence you give us.** You give Odile the limited permission it needs to host the machine, run the agent, make the nightly backup, send a heartbeat, and provide support when you grant it. That permission ends when the content is deleted, except for the 30-day backup window.

8.3 **Our content.** Odile owns the service, the software it provides, the Odile name, the brand and this page. You may not copy, resell or redistribute the service except as these terms allow.

8.4 **Feedback.** If you send feedback, Odile may use it without restriction or payment.

8.5 **AI output.** The agent is an AI system. Its output can be wrong, incomplete or out of date. Check anything that matters before you rely on it. You are responsible for the prompts you send and for the output you use. NEAR AI processes your prompts under its own terms, which say it does not use them to train models.

8.6 **Third-party rights.** You must have the rights needed to put content on the machine. Do not put another person’s confidential information or personal data on the machine unless you are allowed to.

---

## `id="warranty"` — 9. Disclaimers

9.1 **As is.** The service is provided “as is” and “as available”.

9.2 **Implied terms.** To the fullest extent the law allows, Odile disclaims all warranties, express or implied, including fitness for a particular purpose, merchantability, non-infringement, and uninterrupted or error-free operation. The alpha is a test service: features may change, break or be withdrawn.

9.3 **No guarantee of data.** Odile does not warrant that the machine will never lose data, that the backup will always be available, or that the host, the network or the inference provider will never fail.

9.4 **Consumer rights.** Nothing in this section removes a warranty or right that Hong Kong law does not allow Odile to exclude, including the statutory rights of a consumer under the Supply of Services (Implied Terms) Ordinance (Cap. 457) and the Control of Exemption Clauses Ordinance (Cap. 71).

---

## `id="liability"` — 10. Limitation of liability

10.1 **No indirect loss.** To the fullest extent the law allows, Odile is not liable for indirect, incidental, special, consequential or punitive loss, or for loss of profit, revenue, goodwill, data, or savings, however caused, even if Odile was told the loss was possible.

10.2 **Cap.** Odile’s total liability under these terms is limited to the amount you paid Odile for the service in the 12 months before the event giving rise to the claim. During the free alpha, that amount is HK$1,000.

10.3 **Carve-outs.** Nothing in these terms limits Odile’s liability for death or personal injury caused by Odile’s negligence, for fraud or fraudulent misrepresentation, for gross negligence, or for anything else the law does not allow to be limited.

10.4 **Consumer reasonableness.** If you deal as a consumer, the limit must be reasonable under the Control of Exemption Clauses Ordinance (Cap. 71), and the statutory rights of a consumer prevail over any inconsistent term.

10.5 **Data loss.** You are responsible for keeping a copy of anything you cannot lose. The backup is a safety net, not a substitute for your own copy.

---

## `id="indemnity"` — 11. Indemnity

11.1 **Your indemnity.** You will indemnify Odile against a claim, loss or cost (including reasonable legal fees) that Odile suffers because of your content, your use of the machine, your breach of these terms, or your breach of another person’s rights or of the law.

11.2 **Carve-out.** This indemnity does not apply to the extent the claim is caused by Odile’s own negligence or breach.

11.3 **Consumer reasonableness.** It is subject to the reasonableness requirement in the Control of Exemption Clauses Ordinance (Cap. 71).

---

## `id="law"` — 12. Governing law and disputes

12.1 **Governing law.** These terms are governed by the laws of Hong Kong.

12.2 **Forum.** The courts of Hong Kong have exclusive jurisdiction, except that a consumer may bring a claim in the courts of the place where the consumer lives if the law there gives that right.

12.3 **Escalation.** Before starting a claim, email help@odile.fyi with the facts and the outcome you want. Odile will try to resolve the dispute within 30 days.

12.4 **Urgent relief.** Nothing in this section prevents either party from applying for urgent injunctive relief.

12.5 **Language.** These terms are in English. The English version prevails over a translation.

---

## `id="general"` — 13. General

13.1 **Entire agreement.** These terms, the privacy policy and any price or order page that applies to you are the entire agreement between you and Odile. If they conflict, the order of precedence is: these terms, the privacy policy, then the price or order page.

13.2 **Severability.** If a provision is found invalid, the rest remains in force.

13.3 **Assignment.** Odile may assign these terms to an affiliate or to a successor of the service; you may not assign them without Odile’s consent.

13.4 **No waiver.** A failure to enforce a term is not a waiver.

13.5 **Force majeure.** Odile is not liable for a delay caused by an event outside its reasonable control, including a host, network, power or inference-provider failure.

13.6 **Notices.** Notices to you go to the email address on your account. Notices to Odile go to help@odile.fyi.

13.7 **Third-party rights.** A person who is not a party to these terms has no right to enforce any term of them under the Contracts (Rights of Third Parties) Ordinance (Cap. 623).

13.8 **No partnership.** Nothing in these terms creates a partnership, agency or employment relationship.

13.9 **Survival.** The clauses that by their nature should survive termination do so, including sections 5, 8, 9, 10, 11, 12 and 13.

13.10 **Contact.** Questions about these terms: help@odile.fyi. Odile is operated from Hong Kong.

---

## Applying this draft

1. Replace the `<main>` content after `<h1>Terms</h1>` with these sections; keep the `<h1>`, the brand link, the `.lede`/`.note` classes and the seven required ids.
2. Add `aria-labelledby="<the section id>"` to the new sections (`content`, `warranty`, `liability`, `indemnity`, `copyright`, `law`, `general`); the applied page does, and `tests/test_web_pages.py` checks every region.
3. Do **not** add any `https?://` string, `<script>`, iframe or third-party request.
4. Keep “Backed up nightly. Rebuildable in under an hour — without a key.” byte-for-byte.
5. Run `python3 tools/claims_lint.py --root .` and `python3 -m unittest tests.test_legal tests.test_claims tests.test_web_pages`.
6. Fill the square brackets in cl. 1.1 before publication.
