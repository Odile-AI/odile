# Terms of Service and Privacy Policy — legal review and rewrite

**Jurisdiction:** Hong Kong law is the home law assumed; EU/UK GDPR, US federal/state law and Canadian PIPEDA are analysed where customers or vendors sit there. **Facts assumed:** one dedicated AMD SEV-SNP confidential VM per person with a Hermes agent inside; the user holds the only app-layer sign-in; Odile holds no standing key, root password, disk passphrase or escrow; alpha.0 is private, invitation-based and free (14 days and a ten-dollar inference key per tester, no cap on testers); payments return at V0.0.5; HQ and the machine are in Montreal, Canada; the encrypted backup is in Helsinki, Finland; inference runs at NEAR AI (Jasnah, Inc., United States); the contracting entity, its incorporation and the customer mix are **open questions** until Savio answers them on a card.

**Question.** What does the law require of Odile’s public Terms of Service and Privacy Policy, what may Odile say about the machine, and what exact wording should replace the two published pages?

**Prepared by:** General Counsel (research memo), 2 December 2026. **Card:** `t_0ed157f0` / branch `odl/legal-tos`. **Status:** draft for the Chief of Staff, the Product Lead and verifier review; not published, not signed.

---

## 1. Question

Savio asked the Chief of Staff for a thorough legal review of Odile’s public Terms of Service and Privacy Policy, then a rewrite, answering: why the documents are needed; how comparable projects prepare them; which instruments apply to Odile by jurisdiction; who is controller and processor; every gap in the current pages; the exact replacement wording; the open questions only Savio can answer; and what would change the answer.

## 2. Facts assumed

These are the facts the memo relies on. Each is taken from the repository or a dated card, not from memory. If one is wrong, the analysis changes at the place named.

### 2.1 The machine and the access model

- Odile sells one dedicated AMD SEV-SNP confidential virtual machine per person, with a Hermes agent inside it; one machine per person, nothing shared (`docs/MVP-V0.1.md` §0, §2; `docs/CLAIMS.md` §1 *The machine*).
- The disk is encrypted with LUKS2; a keyslot key is sealed to the measured boot; there is no passphrase to type; after a reboot the machine starts itself (`docs/CLAIMS.md` §1 *Access*, *Confidential computing*; `web/privacy.html`'s LUKS keyslot row; `docs/MVP-V0.1.md` §2).
- Odile holds no operator key, no root password, no disk passphrase and no escrow. The user’s password is the only app-layer sign-in; support access is a time-boxed grant the user starts (`docs/CLAIMS.md` §1 *Access*; `docs/product/DECISION-one-recovery-code.md` §1–§3).
- One recovery code resets both the account password and the machine sign-in; a recovery file holds the backup password and the certificate fingerprint (`docs/product/DECISION-one-recovery-code.md` §2–§3; `docs/CLAIMS.md` §1 *Access*).
- Odile can stop or delete a machine, change DNS and set a boot image: availability and impersonation powers, not confidentiality (`docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §3 gap 3).

### 2.2 Alpha.0: free, invitation-based, 14 days, ten-dollar key

- Alpha.0 is a private, invitation-based alpha with **no payments**. Odile pays for the machines and the inference (`docs/MVP-V0.1.md` §0, §8; `docs/product/PRFAQ-ALPHA0.md` §“What they pay today”).
- Each tester gets **14 days** and a **ten-dollar inference key**; there is **no cap on the number of testers** — invitation codes are generated at will (Savio, 20 November 2026, card `t_ad1783c4`; `docs/MVP-V0.1.md` §8).
- A redeemed account and its machine run until the account holder deletes the account from the account page, or Savio deletes it from the console. An unredeemed code expires 14 days after issue. Either delete keeps the encrypted backup **30 days**, then deletes it, and returns the machine to the recycle pool; `trial_ends_at` stops nothing (Savio, 1 December 2026, ODL-976/ODL-982; `docs/backlog.yaml` A7; `docs/CLAIMS.md` v3.11g).
- Payments return at **V0.0.5**; no price is current. The v5 $49/month row is history, not a bill (`docs/MVP-V0.1.md` §0, §8).

### 2.3 What HQ holds and what the machine holds

- **HQ holds:** email; scrypt verifier of the account password; scrypt verifier of the recovery code; confirmation-token hash; trial dates; provision state; server id; IPv4; key label and prefix; Stripe customer/subscription ids when paid; machine record (`tenants.*`); email-change rows; event log; admin log; invitation codes; support grants; `tenant_state` and events; recycle pool; NEAR AI key metadata (never the raw key); heartbeat public key and signed heartbeats; upgrade bookings; health alerts; one first-party session cookie and its signing key (`web/privacy.html` inventory; `tests/test_legal.py`; `app.py` schema).
- **The machine holds:** the Hermes home, the Odile sign-in hash, the machine’s NEAR AI key in `/etc/odile/key.env`, backup status, support log, journal, recovery file, LUKS keyslot (`web/privacy.html` onboard table).
- **What leaves the machine:** nightly encrypted backup to a Hetzner Storage Box in Helsinki, Finland (EU); prompts to NEAR AI’s confidential cloud inside a hardware enclave; signed heartbeats to `odile.fyi`; mail through `mail.odile.fyi`; a diagnostic bundle when the user sends it. Odile cannot read the backup: the password is generated on the machine and held only by the user (`docs/CLAIMS.md` §1 *Money and place* note; `web/privacy.html` leaves table; `docs/evidence/a3-bx11-drill.md`).

### 2.4 NEAR AI and the processing location

- NEAR AI is **Jasnah, Inc. d/b/a NEAR AI**, a Delaware corporation (`https://near.ai/terms-of-service`, last updated 29 October 2026).
- Its Cloud Terms of Service §10.2 says: “NEAR AI will not use Customer Data to train any generative AI models.” Its DPA is dated 15 October 2026; its privacy policy page read on 2 December 2026 says last updated **1 December 2026** (the earlier 12 October 2026 text is no longer the page served) (`https://near.ai/privacy-policy`).
- NEAR AI publishes a subprocessor list with global/US locations and says inference may run in third-party environments, but does **not** publish the serving region for a given request (`https://trust.near.ai/subprocessors`; `https://near.ai/terms-of-service` §4.5, §7). The privacy page therefore says the region is not published; the memo treats that as a transfer-disclosure gap, not a fact Odile can fill in.

### 2.5 The site and the cookie

- The site sets one first-party `HttpOnly` cookie, `odile_account`, `SameSite=Lax`, `Path=/account`, `Max-Age` 30 days; no third-party requests, no trackers, no JavaScript on the legal pages (`app.py` `SESSION_COOKIE`/`cookie_header`; `tests/test_legal.py` `NoScriptTests`).
- The privacy page must keep the verbatim row “No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page.” and the phrase “the only cookie this site sets” (`tests/test_legal.py::AccessModelTests::test_the_privacy_page_states_the_cookie_rule`).

### 2.6 The pages and the claims deck

- The privacy page is sentence-mapped: every sentence in its visible prose must appear in `docs/CLAIMS.md`, or be the one UI sentence “Back to the list” (`tests/test_claims.py::PrivacyTests::test_every_privacy_sentence_maps_to_the_deck`). Tables are checked against the live schema instead (`tests/test_legal.py`).
- The terms page is not sentence-mapped, but it is scanned by the claims lint, which forbids a list of phrases (`docs/CLAIMS.md` §2; `tools/claims_lint.py`), and it must carry “Backed up nightly. Rebuildable in under an hour — without a key.” verbatim (`tests/test_claims.py::ClaimsDeckTests::test_the_v310_landing_is_verbatim_on_its_surfaces`).
- The current pages keep these section ids and order: privacy `short, hq, onboard, leaves, never, retention, access, logs`; terms `yours, use, egress, suspension, cancel, uptime, changes` (`tests/test_web_pages.py::KeyboardContractTests`). New subsections are allowed; the ids may not be renamed.

### 2.7 The in-worktree first pass

While this memo was being prepared, the worktree received an uncommitted first-pass rewrite of both pages, a v3.12 change-log row and a new §1 “Privacy notice” block in `docs/CLAIMS.md` from another seat (file mtimes 12:20–12:26 UTC, 2 December 2026). The audit in §5.5 anchors on the **committed** pages at `0c1b778` — the pages Savio asked for — and §5.5.2 reviews the first pass. The drafts in `docs/legal/2026-12-02-terms-draft.md` and `docs/legal/2026-12-02-privacy-draft.md` are the authoritative text and supersede both. **Applied 2 December 2026, with one deviation:** the pages published to the test bench render the open entity brackets as “Odile, operated from Hong Kong” and the representative sentences as “until we appoint a representative”, because the legal name, registered address and representatives are open questions for Savio (§8). The bracketed form in the drafts is the public-alpha target; the deviation is recorded here so the memo and the pages do not disagree.

## 3. Jurisdiction

**Home law: Hong Kong.** Odile is described in the repository as operated from Hong Kong; Hong Kong is the assumed home jurisdiction. The contracting entity is not yet named, so the memo uses “Odile” as a placeholder and states where incorporation would change the answer.

**Why Hong Kong governs the contract (recommended).** The service is operated from Hong Kong; Hong Kong law is a neutral, predictable common-law system; the Electronic Transactions Ordinance (Cap. 553) recognises electronic contracts and records; the Control of Exemption Clauses Ordinance (Cap. 71) supplies the reasonableness test for exemption clauses; and the courts of Hong Kong are a workable forum. The terms draft chooses Hong Kong law and Hong Kong courts, with a consumer carve-out for the consumer’s home court where mandatory law gives that right.

**Where other law reaches Odile.**

- **EU/UK GDPR** applies where Odile offers goods or services to data subjects in the EU/UK, or monitors their behaviour (GDPR Art 3(2); UK GDPR Art 3(2)). Alpha.0 is invitation-based, but an invitation to an EU or UK tester is an offer of a service; once one is invited, the GDPR applies to that tester’s account data. The privacy notice therefore carries the Art 13 information now, not at public alpha.
- **ePrivacy/PECR** applies to the cookie on an EU/UK user’s device; the account session is “strictly necessary” for the service the user requested, so no banner is required.
- **EU Consumer Rights Directive 2011/83/EU** does not apply while the service is free; it applies at V0.0.5 to distance contracts with EU consumers.
- **US FTC Act §5** applies to unfair or deceptive acts or practices affecting US commerce; the privacy page and the terms are public representations. **ROSCA** and state automatic-renewal laws apply at V0.0.5 if Odile sells auto-renewing subscriptions to US consumers. The FTC’s 2024 “click-to-cancel” Negative Option Rule was vacated; the 1973 prenotification rule was restored on 12 February 2026.
- **CCPA/CPRA** applies only if Odile meets the statutory thresholds; it likely does not at alpha.0.
- **PIPEDA** applies to personal information collected, used or disclosed in the course of commercial activity with a real and substantial connection to Canada. The machine, HQ and the hosting provider are in Montreal; the backup is in Finland. If Odile has an establishment in Quebec, Quebec’s Law 25 may apply instead of PIPEDA to activities in Quebec; that is **unsettled** until the entity and establishment are known.
- **EU AI Act Art 50** applies from 2 August 2026 to AI systems interacting with natural persons in the EU; Odile’s agent is such a system.
- **DMCA §512** is a US safe harbour, not a duty; it applies only if Odile registers a designated agent and qualifies as a service provider.
- **Stripe’s merchant terms** apply at V0.0.5; they require a privacy policy, terms, refund/cancellation policy and accurate business information on the website.

**Open entity facts.** The incorporation, the contracting entity, its registered address, the governing law and the customer mix are open questions for Savio (§8). The drafts use bracketed placeholders where the entity must be named; they are not publishable until those brackets are filled.

## 4. Sources

Every legal proposition below carries an instrument, an article or section, the version in force, the date checked and a link. All links were checked on **2 December 2026**. A blog post or a summary is a lead, not a source; the table cites the instrument or the regulator’s page.

### 4.1 Primary law and regulator guidance

| # | Instrument | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| 1 | Personal Data (Privacy) Ordinance (Cap. 486), Hong Kong | DPP1(3) (Schedule 1), DPP5, ss.18, 19, 22, 23, 26 | Current version 1 October 2022 | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap486 |
| 2 | PDPO Cap. 486, s.33 (cross-border transfer) | s.33 | “Not yet in operation” | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap486!en/s33 |
| 3 | PCPD, *Guidance on Data Breach Handling and Data Breach Notifications* | Whole guidance | Revised June 2023 | 2026-12-02 | https://www.pcpd.org.hk/english/resources_centre/publications/files/guidance_note_dbn_e.pdf |
| 4 | PCPD, *Guidance on Personal Data Protection in Cross-border Data Transfer* and *Recommended Model Contractual Clauses* | Whole guidance | December 2014; model clauses May 2022 | 2026-12-02 | https://www.pcpd.org.hk/english/data_privacy_law/cross-border_data/cross-border_data_transfer.html |
| 5 | Electronic Transactions Ordinance (Cap. 553), Hong Kong | ss.5–6 (electronic records and signatures) | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap553 |
| 6 | Control of Exemption Clauses Ordinance (Cap. 71), Hong Kong | ss.3, 4, 7 (negligence, contract, consumer contracts) | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap71 |
| 7 | Supply of Services (Implied Terms) Ordinance (Cap. 457), Hong Kong | ss.4–6 (reasonable care and skill, time, consideration) | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap457 |
| 8 | Trade Descriptions Ordinance (Cap. 362), Hong Kong | s.13 (false trade description), Part V (consumer protection) | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap362 |
| 9 | Age of Majority (Related Provisions) Ordinance (Cap. 410), Hong Kong | s.2 and Schedule | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap410 |
| 10 | Contracts (Rights of Third Parties) Ordinance (Cap. 623), Hong Kong | ss.3–4 (third-party rights; opt-out) | Current version | 2026-12-02 | https://www.elegislation.gov.hk/hk/cap623 |
| 11 | Regulation (EU) 2016/679 (GDPR) | Arts 3(2), 6, 12–14, 15–22, 27, 28, 30, 32, 33–34, 44–49, 77, 83 | In force 25 May 2018 | 2026-12-02 | https://eur-lex.europa.eu/eli/reg/2016/679/oj |
| 12 | Commission adequacy decisions (Canada; UK; US DPF) | Art 45 GDPR; Decision 2002/2/EC (Canada); Commission adequacy page | Canada decision of 20 December 2001, confirmed by the Commission’s 15 January 2024 review | 2026-12-02 | https://commission.europa.eu/law/law-topic/data-protection/international-dimension-data-protection/adequacy-decisions_en |
| 13 | UK GDPR, Art 27 (representatives) | Art 27; Art 4(17) | As amended by the Data (Use and Access) Act 2025; Art 27(4) amendment in force 30 September 2026 | 2026-12-02 | https://www.legislation.gov.uk/eur/2016/679/article/27 |
| 14 | Data Protection Act 2018 (UK) | Whole Act; adequacy regulations | Current to 18 November 2026 | 2026-12-02 | https://www.legislation.gov.uk/ukpga/2018/12/contents |
| 15 | ICO, *Adequacy regulations* | Canada: partial adequacy, PIPEDA organisations only | Updated 5 November 2026 | 2026-12-02 | https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/international-transfers/adequacy-regulations/is-the-restricted-transfer-covered-by-adequacy-regulations |
| 16 | Directive 2002/58/EC (ePrivacy) | Art 5(3) | As amended by Directive 2009/136/EC | 2026-12-02 | https://eur-lex.europa.eu/eli/dir/2002/58/oj |
| 17 | EDPB, *Guidelines 2/2023 on the Technical Scope of Art. 5(3) ePrivacy Directive* | Whole guidelines | Version 2.0, adopted October 2024 | 2026-12-02 | https://www.edpb.europa.eu/system/files/2024-10/edpb_guidelines_202302_technical_scope_art_53_eprivacydirective_v2_en_0.pdf |
| 18 | Privacy and Electronic Communications (EC Directive) Regulations 2003 (UK) | reg. 6 (storing information on terminal equipment) | Current version | 2026-12-02 | https://www.legislation.gov.uk/uksi/2003/2426/regulation/6 |
| 19 | Directive 2011/83/EU (Consumer Rights) | Arts 6, 8, 9, 14, 16(a), 16(m) | Applies to contracts concluded after 13 June 2014 | 2026-12-02 | https://eur-lex.europa.eu/eli/dir/2011/83/oj |
| 20 | Regulation (EU) 2024/1689 (AI Act) | Arts 50, 113 | Art 50 applies from 2 August 2026 | 2026-12-02 | https://eur-lex.europa.eu/eli/reg/2024/1689/oj |
| 21 | Federal Trade Commission Act (US) | §5, 15 U.S.C. §45 | Current | 2026-12-02 | https://www.ftc.gov/legal-library/browse/statutes/federal-trade-commission-act |
| 22 | Restore Online Shoppers’ Confidence Act (ROSCA) | 15 U.S.C. §§8401–8404 | Current | 2026-12-02 | https://www.law.cornell.edu/uscode/text/15/8403 |
| 23 | FTC, *Revision of the Negative Option Rule* | 16 CFR Part 425; 91 FR 6507 | Effective 12 February 2026 (restores the 1973 prenotification rule) | 2026-12-02 | https://www.federalregister.gov/d/2026-02866 |
| 24 | *Custom Communications, Inc. v. FTC*, No. 24-3137 (8th Cir. 8 July 2025) | Opinion | Vacated the 2024 Negative Option Rule | 2026-12-02 | https://ecf.ca8.uscourts.gov/opndir/25/07/243137P.pdf |
| 25 | California Consumer Privacy Act, as amended by CPRA | Cal. Civ. Code §1798.140(d) (business threshold) | Current; 2025 threshold $26,625,000 | 2026-12-02 | https://leginfo.legislature.ca.gov/faces/codes_displayText.xhtml?division=3.&lawCode=CIV&part=4&title=1.81.5. |
| 26 | CPPA, *Updated Monetary Thresholds in CCPA* | §1798.140(d)(1)(A) | $26,625,000 from 1 January 2025 | 2026-12-02 | https://www.cppa.ca.gov/regulations/cpi_adjustment.html |
| 27 | Digital Millennium Copyright Act, 17 U.S.C. §512 | §512(a)–(c), (j) | Current | 2026-12-02 | https://www.law.cornell.edu/uscode/text/17/512 |
| 28 | U.S. Copyright Office, DMCA Designated Agent Directory | 37 CFR §201.38; fee $6 per designation | Current | 2026-12-02 | https://www.copyright.gov/dmca-directory/ |
| 29 | Personal Information Protection and Electronic Documents Act (PIPEDA), S.C. 2000, c.5 | Sch. 1 Principles 1–10; s.10.1 (breach) | Current to 12 November 2026 | 2026-12-02 | https://laws-lois.justice.gc.ca/eng/acts/p-8.6/ |
| 30 | Office of the Privacy Commissioner of Canada, *PIPEDA fair information principles* | Principles 1–10 | Current | 2026-12-02 | https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/p_principle/ |
| 31 | Office of the Privacy Commissioner of Canada, *Mandatory reporting of breaches* | s.10.1 PIPEDA; Breach of Security Safeguards Regulations | Current | 2026-12-02 | https://www.priv.gc.ca/en/privacy-topics/privacy-for-businesses/privacy-breaches-at-your-business/gd_pb_201810/ |
| 32 | Quebec, *Act respecting the protection of personal information in the private sector* (Law 25) | Whole Act | Current | 2026-12-02 | https://www.legisquebec.gouv.qc.ca/en/document/cs/P-39.1 |
| 33 | Stripe Services Agreement | General Terms; §4 (privacy and data use) | Last modified 28 September 2026 | 2026-12-02 | https://stripe.com/legal/ssa |
| 34 | Stripe, *Website checklist* | Whole page | Current | 2026-12-02 | https://docs.stripe.com/get-started/checklist/website |
| 35 | Stripe Data Processing Agreement | Whole DPA | Current | 2026-12-02 | https://stripe.com/legal/dpa |

### 4.2 Vendor terms and notices

| # | Document | Version / date | Checked | Link |
|---|---|---|---|---|
| 36 | NEAR AI Cloud Terms of Service | Last updated 29 October 2026; §10.2, §13, §14 | 2026-12-02 | https://near.ai/terms-of-service |
| 37 | NEAR AI Data Processing Agreement for Customers | Last updated 15 October 2026 | 2026-12-02 | https://near.ai/near-ai-data-processing-agreement-for-customers |
| 38 | NEAR AI Privacy Policy | Last updated 1 December 2026 (the page served; the 12 October 2026 text is earlier) | 2026-12-02 | https://near.ai/privacy-policy |
| 39 | NEAR AI Trust Center — Subprocessors | Current list; global/US locations | 2026-12-02 | https://trust.near.ai/subprocessors |
| 40 | Hetzner Online GmbH, Terms and Conditions | Current | 2026-12-02 | https://www.hetzner.com/legal/terms-and-conditions/ |
| 41 | Hetzner Online GmbH, Data Privacy Policy | Status 14 September 2026 | 2026-12-02 | https://www.hetzner.com/legal/privacy-policy/ |
| 42 | Hetzner Online GmbH, Data Processing Agreement | Version 1.1, 10 February 2025 | 2026-12-02 | https://www.hetzner.com/AV/DPA_en.pdf |
| 43 | Hetzner Online GmbH, Approved Subcontractors (Appendix 3) | Version 1.3, 8 August 2024 | 2026-12-02 | https://www.hetzner.com/AV/subcontractors.pdf |

### 4.3 Comparable published documents

| # | Project | Document set | Date checked | Link |
|---|---|---|---|---|
| 44 | Hetzner | T&Cs, product-specific terms, system policies, privacy policy, DPA (Art 28) with annexes, withdrawal form | 2026-12-02 | https://www.hetzner.com/legal/terms-and-conditions/ · https://www.hetzner.com/legal/privacy-policy/ · https://www.hetzner.com/AV/DPA_en.pdf |
| 45 | DigitalOcean | TOS (FAQ + numbered clauses), DPA with schedules and SCC/UK addendum, AUP, privacy policy (13 October 2026), service terms, prior versions | 2026-12-02 | https://www.digitalocean.com/legal/terms-of-service-agreement · https://www.digitalocean.com/legal/privacy-policy · https://www.digitalocean.com/legal/data-processing-agreement |
| 46 | Fly.io | TOS (29 April 2026), privacy statement (24 October 2026), DPA on the security page | 2026-12-02 | https://fly.io/legal/terms-of-service/ · https://fly.io/legal/privacy-policy/ |
| 47 | Vercel | TOS (last updated 19 October 2026), privacy notice, DPA, service terms, API terms | 2026-12-02 | https://vercel.com/legal/terms · https://vercel.com/legal/privacy-policy · https://vercel.com/legal/dpa |
| 48 | Tailscale | TOS (25 August 2026), privacy policy (25 August 2026), DPA (25 August 2026), AUP, SLA, Art 27 representatives named | 2026-12-02 | https://tailscale.com/terms · https://tailscale.com/privacy-policy · https://tailscale.com/legal/dpa |
| 49 | Mullvad | Short TOS (20 January 2026), privacy policy (10 July 2025), no-logs policy, cookie policy | 2026-12-02 | https://mullvad.net/en/help/terms-service · https://mullvad.net/en/help/privacy-policy |
| 50 | Proton | TOS (5 November 2026), privacy policy, DPA (10 February 2026), subprocessors, transparency report | 2026-12-02 | https://proton.me/legal/terms · https://proton.me/legal/dpa |
| 51 | NEAR AI | Cloud ToS (29 October 2026), AUP, privacy policy (1 December 2026), cookie policy, DPA (15 October 2026), trust center with subprocessors | 2026-12-02 | https://near.ai/terms-of-service · https://near.ai/privacy-policy · https://near.ai/near-ai-data-processing-agreement-for-customers · https://trust.near.ai/subprocessors |

## 5. Analysis

### 5.1 A. Why a Terms of Service and a Privacy Policy are needed — and which parts are law

The two documents do different jobs, and one cannot substitute for the other:

- **The Terms of Service is the contract.** It forms the bargain, sets the standard of service, allocates risk and says what happens when things go wrong. Its legal force comes from contract law (offer, acceptance, consideration, intention), not from a statute that says “publish terms”.
- **The Privacy Policy is a notice.** It tells the data subject what Odile does with personal data, why, for how long, to whom it goes and how to exercise rights. A privacy notice is required by data-protection law; it is not usually a contract, and a sentence in it does not create a contractual promise unless the terms say so.

The table separates the **compliance floor** (what a regulator or a court can enforce) from the **commercial choice** (what Odile should do anyway). The drafts implement both.

| Topic | What the law requires | What is commercially advisable | Where it goes |
|---|---|---|---|
| **Contract formation and enforceability** | A contract needs offer, acceptance, consideration and intention; electronic records and signatures are recognised in Hong Kong (Cap. 553). The acceptor must have a reasonable opportunity to read the terms. | A clear acceptance step (checkbox), a version/date, a defined contracting party, and a copy the user can keep. | Terms cl. 1.1, 1.7; register/claim checkbox |
| **Acceptable use and upstream flow-down** | If Odile’s host or inference provider can terminate Odile for the user’s conduct, Odile must pass the restriction to the user or carry the risk itself. | An AUP that mirrors Servury’s and NEAR AI’s restrictions, with suspension and cure rules. | Terms §2; vendor contracts |
| **Liability and warranty limits** | Hong Kong allows exclusion of many implied terms, but the Control of Exemption Clauses Ordinance (Cap. 71) requires reasonableness in consumer contracts and prohibits excluding liability for death/personal injury caused by negligence. | A cap, a consequential-loss exclusion, carve-outs, and a “keep your own copy” data warning. | Terms §§9–11 |
| **IP and user content** | Copyright in user content stays with the user unless assigned; Odile needs a licence to host, back up and display it. | A narrow, purpose-limited licence; user ownership stated; feedback licence. | Terms §8 |
| **Suspension and termination** | Consumer law requires fair notice and not to deprive the consumer of paid service without cause; the contract should say what happens to data. | Grounds, notice, cure, data retention, recycle-pool disclosure, termination for convenience with notice. | Terms §§4–5 |
| **Consumer protection** | Hong Kong: Trade Descriptions Ordinance (Cap. 362), Supply of Services (Implied Terms) Ordinance (Cap. 457), Cap. 71. EU/UK: CRD 2011/83/EU at V0.0.5 (14-day withdrawal, pre-contract information). | Plain language, no misleading “month to month” while free, statutory-rights carve-out, withdrawal route. | Terms §§5, 9–12 |
| **Payment processor requirements** | Stripe’s SSA and card-network rules require a privacy policy, terms, refund/cancellation policy, business identity and accurate descriptor at V0.0.5. | Put the price, renewal, cancellation and refund route on the page before the first charge. | Terms §5; privacy notice |
| **Privacy-law duty to inform** | PDPO DPP5 (openness) and DPP1(3) (purpose limitation); GDPR Arts 12–14; PIPEDA Principle 8. | A layered notice: short version, full inventory, rights, transfers, contact. | Privacy notice |
| **Data-subject rights** | PDPO ss.18–26 (access, correction, erasure); GDPR Arts 15–22; PIPEDA Principles 9–10. | A named contact, a response clock, an identity check, a complaint route. | Privacy §§6, 8 |
| **Breach notification** | GDPR Arts 33–34 (72 hours to regulator; individuals where high risk); PIPEDA s.10.1 (report to OPC and notify where real risk of significant harm); Hong Kong has no mandatory breach notification, but the PCPD recommends it. | A written incident response, a 72-hour/“as soon as feasible” clock, and a notice sentence. | Privacy §8; internal runbook |
| **Cookies** | ePrivacy Art 5(3)/PECR reg. 6: consent unless strictly necessary. The `odile_account` session cookie is strictly necessary for the account page. | Disclose the cookie, its name, purpose and 30-day life; no banner. | Privacy §8 |
| **AI transparency** | EU AI Act Art 50(1) from 2 August 2026: tell people they are interacting with an AI system; Art 50(2) machine-readable marking of generated content (method unsettled). | Say the agent is an AI, output can be wrong, and the model runs at NEAR AI. | Terms §8; privacy §8 |
| **Copyright safe harbour** | DMCA §512 is available only to a qualifying service provider that has designated an agent and follows the notice/takedown process. | Register an agent at public alpha; publish a copyright contact. | Terms §13; memo §8 |
| **Sale/share and automated decisions** | CCPA/CPRA if thresholds are met; GDPR Art 22. | State “we do not sell or share” and “no automated decision with legal effect” now. | Privacy §6, §8 |

**The short answer to “why both?”** The Terms is required to make the deal enforceable and to allocate risk; the Privacy Policy is required to make the processing lawful and transparent. The Terms cannot cure a defective privacy notice, and the Privacy Policy cannot create a liability cap.

### 5.2 B. How comparable projects prepare these documents

The published artefacts show a common document set, not a single “terms page”:

| Project | Document set and structure | Tone and acceptance | Versioning | What Odile should copy | What Odile should not copy |
|---|---|---|---|---|---|
| **Hetzner** | T&Cs with product-specific terms (cloud, dedicated, storage), system policies, privacy policy, Art 28 DPA with annexes (TOMs, subprocessors), withdrawal form. Numbered clauses; German law; 30-day termination; liability limits. | Formal, comprehensive, product-specific. Contract concluded by order + acceptance; DPA accepted by checkbox in the account. | Dated versions; DPA version 1.1 (10 Feb 2025); subprocessor appendix v1.3. | Separate DPA + TOMs + subprocessor annex; product-specific terms; withdrawal form; “EU location” statement. | German-law termination and liability wording without a Hong Kong reasonableness check; a DPA generated only in the account (Odile needs a public copy). |
| **DigitalOcean** | TOS with an FAQ introduction then numbered clauses; DPA with Schedules 1–4 (processing details, TOMs, SCCs, UK addendum); AUP; privacy policy (13 Oct 2026); service terms; prior versions. | Plain-language FAQ then formal clauses; 18+; arbitration/class waiver; liability cap. | “Last Updated” date; prior versions page. | FAQ-style opening; DPA schedules; prior-versions page; 18+; controller/processor map. | US arbitration/class waiver for Hong Kong/EU consumers; a long list of affiliates before Odile has an entity. |
| **Fly.io** | TOS (29 Apr 2026), privacy statement (24 Oct 2026), DPA on the security page. Short numbered TOS; privacy statement by data category. | Direct, developer-friendly; acceptance by account/click/use. | Effective dates. | Short TOS + separate privacy statement; controller/processor distinction in the privacy statement; DPF only if certified. | DPF claims (Odile is a Hong Kong entity and is not eligible); “at-will” style termination without a data plan. |
| **Vercel** | TOS (19 Oct 2026), privacy notice, DPA, service terms, API terms. Numbered TOS; privacy notice with jurisdiction-specific sections; DPA for Enterprise/Pro. | Formal, modular; acceptance by use. | `lastUpdated`; change notice. | Modular documents; jurisdiction-specific privacy sections; DPA schedules; service terms. | Enterprise-only DPA (Odile needs a public DPA at public alpha); broad “System Data” rights that would surprise a privacy buyer. |
| **Tailscale** | TOS (25 Aug 2026), privacy policy (25 Aug 2026), DPA (25 Aug 2026), AUP, SLA, special terms; Art 27 EU and UK representatives named. | Formal but readable; arbitration notice with a Quebec carve-out; free and paid terms in one document. | “Last updated”; dated DPA. | Art 27 representatives named in the notice; AUP + SLA + DPA as separate documents; consumer carve-outs. | Arbitration/class waiver; a US-style notice that assumes a US entity. |
| **Mullvad** | Short TOS (20 Jan 2026), privacy policy (10 Jul 2025), no-logs policy, cookie policy. Very short, plain, account-number only. | Spare, declarative; acceptance by use/payment. | “Last updated”; one-month notice of material changes. | The short, declarative voice; a one-page “what we hold” table; 14-day refund clarity. | Minimalism that omits liability, IP, AUP and transfers — Odile sells a root machine, so it needs more. |
| **Proton** | TOS (5 Nov 2026), privacy policy, DPA (10 Feb 2026), subprocessors, transparency report. Formal numbered TOS; Swiss entity; age 13 with parental consent. | Formal, consumer-friendly; acceptance by use. | “Last modified”; DPA date. | Swiss/HK-style entity statement; DPA + subprocessor list; transparency report idea. | Age 13 (Odile’s inference provider requires 18); consumer terms that assume an EU establishment. |
| **NEAR AI** | Cloud ToS (29 Oct 2026), AUP, privacy policy (1 Dec 2026), cookie policy, DPA (15 Oct 2026), trust center with subprocessors, ISO/SOC evidence. Numbered ToS; §10.2 no-training; §13 DPA; §14 CVMs; 18+. | Formal, US-style; acceptance by click/use; arbitration? (check §21 before relying). | “Last updated”; earlier versions; trust center. | The no-training clause; CVM section; DPA + subprocessor list; trust center; 18+; version history. | US governing law/arbitration for Odile’s consumer contracts; broad third-party route disclaimers that could confuse a buyer. |

**The preparation process the artefacts imply.** A serious provider does six things before publishing:

1. **Data map / record of processing (ROPA).** The DPA schedules and the privacy tables name the categories of data, the data subjects, the purposes, the recipients, the retention and the TOMs (DigitalOcean DPA Schedules 1–4; Vercel DPA Schedules 1–2; Tailscale DPA Schedule C; NEAR AI DPA Schedule A; Hetzner DPA Appendices 1–3). Odile’s `web/privacy.html` inventory is already a de facto ROPA; the draft keeps it as the appendix and adds the purposes/retention columns.
2. **Controller/processor analysis.** Every serious privacy notice says which hat the provider wears (Fly.io: “for the data in your applications, fly.io acts as a processor; for account and billing information, fly.io is the controller”; Tailscale: same distinction; Vercel: controller for account data, processor for Customer Data). Odile must do the same, especially because it cannot read the machine.
3. **Transfer analysis.** The DPA names the SCCs/UK addendum and the subprocessor locations (DigitalOcean DPA §4 and Schedule 4; NEAR AI DPA §7; Hetzner DPA Appendix 3). Odile must name Canada (adequacy, PIPEDA-limited), Finland (EEA), the US (NEAR AI, SCCs) and Hong Kong (no adequacy; SCCs/derogation).
4. **DPIA.** A DPIA is required for large-scale systematic monitoring or high-risk processing (GDPR Art 35). A dedicated root VM with an AI agent and encrypted backups is a candidate, especially for EU testers; the DPIA can be short at alpha.0 but should exist before public alpha. The DPA assistance clause (NEAR AI DPA §3.4; DigitalOcean DPA §7) is the vendor side of it.
5. **Layered notice.** The best notices have a short version, a full notice and a schema/data appendix (Mullvad’s one-page policy; DigitalOcean’s FAQ + full policy; Tailscale’s contents list). Odile’s privacy page already has the short version and the inventory; the draft adds the legal bases, rights, transfers and contact.
6. **Counsel review and version control.** Every comparable page carries a “last updated” date and, in several cases, prior versions (DigitalOcean, NEAR AI, Vercel). The document is reviewed by counsel and re-issued on a change; the change log is the evidence. Odile should adopt the same discipline even before it has in-house counsel.

**What to copy, in one sentence:** the document set (terms, AUP, DPA, subprocessor list, privacy notice, SCCs/UK addendum), the controller/processor map, the DPA schedules, the version/date discipline, the 18+ floor, the no-training clause, and the Art 27 representative.

**What not to copy:** US arbitration/class waivers for Hong Kong/EU consumers; DPF certification claims if Odile is not eligible; “at-will” termination without a data plan; broad rights to read or use customer content (they contradict the access model); cookie banners and analytics (Odile has none); absolute “no refunds” (the CRD overrides it at V0.0.5); and a multi-affiliate structure before the entity exists.

### 5.3 C. What applies to Odile, by jurisdiction

The labels are the answer the card asked for: **APPLIES**, **APPLIES AT V0.0.5**, **DOES NOT APPLY YET**, **UNSETTLED**. “Applies if” means the instrument is in force but its reach depends on a fact (an EU tester, a US customer, a payment). The conservative reading is stated where the law is open.

| Instrument | Status | Why | What it requires of Odile |
|---|---|---|---|
| **Hong Kong PDPO (Cap. 486)** — DPP1(3), DPP5, ss.18, 19, 22, 23, 26 | **APPLIES** | Odile is a Hong Kong-operated data user; account data, IP addresses, heartbeat metadata and support mail are personal data. DPP1(3) limits use to the purpose of collection or a directly related purpose; DPP5 requires openness; ss.18–26 give access, correction and erasure rights. | A privacy notice; purpose limitation; accuracy and retention; security (DPP4); access/correction within 40 days; erasure when no longer required; a complaint route to the PCPD. |
| **PDPO s.33 (cross-border transfer)** | **DOES NOT APPLY YET** | The section is enacted but “Not yet in operation” on the e-Legislation page. | No statutory restriction; the PCPD’s 2014 guidance and 2022 model clauses are the practical standard. Disclose transfers anyway. |
| **PDPO breach notification** | **APPLIES AS GUIDANCE, NOT STATUTE** | The PDPO has no mandatory breach-notification provision. The PCPD’s June 2023 guidance recommends notification to the PCPD and affected individuals as soon as practicable where there is a real risk of harm. | An incident response plan; notify the PCPD and individuals where appropriate; keep records. |
| **Electronic Transactions Ordinance (Cap. 553)** | **APPLIES** | Electronic records and signatures have legal effect; a click-wrap acceptance is enforceable if the terms are reasonably brought to the user’s attention. | A clear acceptance step; a durable copy; a defined contracting party. |
| **Control of Exemption Clauses Ordinance (Cap. 71)** | **APPLIES** | It controls exclusion/limitation of liability for negligence and in consumer contracts, and requires reasonableness. | A liability cap that is reasonable; no exclusion of death/personal injury from negligence; consumer statutory rights carve-out. |
| **Supply of Services (Implied Terms) Ordinance (Cap. 457)** | **APPLIES** | It implies terms of reasonable care and skill, fitness and timeliness into service contracts. | Do not disclaim the implied terms absolutely; say what is excluded and why it is reasonable. |
| **Trade Descriptions Ordinance (Cap. 362)** | **APPLIES** | False or misleading trade descriptions in the course of trade are prohibited. | Every public claim must be true and substantiated; the claims deck is the control. |
| **Age of Majority (Cap. 410)** | **APPLIES** | A person reaches majority at 18 in Hong Kong. | An 18+ eligibility clause; no minors. |
| **EU GDPR** — Arts 3(2), 6, 12–14, 27, 28, 30, 32, 33–34, 44–49 | **APPLIES IF AN EU DATA SUBJECT IS OFFERED THE SERVICE** | Art 3(2) reaches a non-EU controller that offers goods or services to data subjects in the Union, “irrespective of whether connected to a payment” (Recital 23). An invitation to an EU tester is an offer. | Art 13 notice; legal basis; Art 27 representative (unless the narrow occasional/low-risk exemption applies); Art 28 processor contracts; Art 30 record; Art 32 security; Art 33/34 breach; Chapter V transfer mechanism. |
| **EU representative (Art 27)** | **APPLIES IF ART 3(2) APPLIES** | The exemption is for occasional, low-risk processing without large-scale special-category data (Art 27(2)(a)). Odile’s processing is regular and core to the service, so the exemption is unlikely to fit. | Appoint a representative in an EU Member State where the data subjects are; name it in the notice; mandate it in writing. |
| **UK GDPR and Art 27** | **APPLIES IF A UK DATA SUBJECT IS OFFERED THE SERVICE** | The UK GDPR has the same Art 3(2) trigger; Art 27 requires a UK representative. The Data (Use and Access) Act 2025 did not remove the duty; Art 27(4) was amended on 30 September 2026 only to rename the regulator. | A UK representative; UK-specific notice; PECR cookie compliance; ICO fee if liable. |
| **ePrivacy Directive Art 5(3) / PECR reg. 6** | **APPLIES** | Storing information on a user’s terminal equipment requires consent unless strictly necessary for the service the user requested. The `odile_account` cookie is the login session for the account page. | Disclose the cookie; rely on the strictly-necessary exemption; no banner; no analytics. |
| **EU Consumer Rights Directive 2011/83/EU** | **DOES NOT APPLY YET (free alpha); APPLIES AT V0.0.5** | It applies to distance contracts between a trader and a consumer for a price. Alpha.0 is free, so it is outside the price element; at V0.0.5 it applies. | Pre-contract information (Art 6); 14-day withdrawal (Art 9); refund (Art 14); the service/digital-content exceptions (Art 16(a)/(m)); a withdrawal form. |
| **US FTC Act §5** | **APPLIES (if US customers)** | Unfair or deceptive acts or practices in or affecting commerce are prohibited; a published privacy policy and terms are representations. | Do what the pages say; do not overclaim; keep the claims deck and the pages aligned; a data-security programme. |
| **ROSCA and state automatic-renewal laws** | **DOES NOT APPLY YET; APPLIES AT V0.0.5 if Odile sells auto-renewing subscriptions to US consumers** | ROSCA applies to negative-option features sold online (15 U.S.C. §8403). The FTC’s 2024 Negative Option Rule was vacated on 8 July 2025; the 1973 prenotification rule was restored on 12 February 2026. State ARLs (e.g. California) still apply. | Clear disclosure, express informed consent, a simple cancellation mechanism; state-specific renewal notices. |
| **CCPA/CPRA** | **DOES NOT APPLY YET** | A “business” must exceed one of the thresholds: $26,625,000 gross revenue, 100,000 consumers/households, or 50% of revenue from selling/sharing. Odile is far below at alpha.0. | If thresholds are met: notice at collection, rights, “do not sell/share”, service-provider terms. The draft already says “we do not sell or share”. |
| **Canada PIPEDA** | **APPLIES** | The machine, HQ and hosting provider are in Montreal; the backup is in Finland; Odile carries on commercial activity with a real and substantial connection to Canada. PIPEDA’s 10 principles apply. | Identify purposes; consent; limit collection/use/retention; safeguards; openness; access/correction; breach reporting to the OPC and notification where real risk of significant harm. |
| **Quebec Law 25** | **UNSETTLED** | If Odile has an establishment in Quebec (the HQ is in Montreal), Law 25 may apply to activities in Quebec instead of PIPEDA; it has its own confidentiality, privacy-policy and transfer requirements. | If applicable: a Quebec privacy policy, a person in charge, transfer assessments, breach notification. Confirm the entity/establishment. |
| **EU AI Act Art 50** | **APPLIES FROM 2 AUGUST 2026 (if EU users)** | Art 50(1) requires providers of AI systems interacting directly with natural persons to inform them they are interacting with an AI system, unless obvious; Art 50(2) requires machine-readable marking of generated content. Art 113 brings Art 50 into application on 2 August 2026. | Say the agent is an AI system; disclose synthetic output; implement a marking method (standards still settling); keep the NEAR AI model attestation. |
| **DMCA §512** | **DOES NOT APPLY YET; conditional at public alpha** | The safe harbour requires a qualifying service provider and a designated agent registered with the Copyright Office. Odile does not yet host public user content or have an agent. | If Odile registers: publish the agent, follow notice/takedown/counter-notice, repeat-infringer policy. Fee $6. |
| **Stripe merchant obligations** | **APPLIES AT V0.0.5** | The Stripe Services Agreement and card-network rules require a privacy policy, terms, refund/cancellation policy, business identity and accurate descriptor; the DPA governs personal data. | Put the links on the site before activation; disclose recurring charges; comply with SCA/3DS where applicable; keep the descriptor recognisable. |
| **Hong Kong direct marketing (PDPO Part VIA)** | **DOES NOT APPLY YET** | Odile sends service email, not direct marketing. If it adds marketing, Part VIA requires consent and an unsubscribe route. | If added: separate consent, opt-out, records. |
| **Canada CASL** | **APPLIES TO COMMERCIAL ELECTRONIC MESSAGES TO CANADA** | Invitation and ready emails are commercial electronic messages; transactional messages are exempt. | Consent, sender identification, unsubscribe mechanism, records. The registration consent can cover the service messages; check before a marketing send. |

**The unsettled points, stated plainly.**

- **CRD classification.** A dedicated VM with an AI agent is a service, not “digital content” in the narrow sense. Art 16(a) (service fully performed with the consumer’s consent) is the safer route; Art 16(m) (digital content) may also apply to generated files. The draft uses the conservative service rule and says the consumer pays proportionately if the service starts during the 14 days.
- **AI Act Art 50(2).** The Commission’s marking standards and codes are still developing. The draft discloses AI interaction and synthetic output; the technical marking method is a product decision, not a sentence.
- **Quebec Law 25.** It turns on establishment; the entity answer decides it.
- **PDPO s.33.** If commenced, the transfer analysis changes: consent/white-list/due diligence. The PCPD’s model clauses are the ready instrument.

### 5.4 D. Controller and processor — who answers the data subject

The distinction decides who signs the DPA, who answers an access request and who is liable for a transfer. The table is the recommended allocation; the privacy draft states it in plain language.

| Data | Controller | Processor / subprocessor | Why |
|---|---|---|---|
| **Account data** — email, password verifier, recovery-code verifier, trial dates, provision state, server id, IPv4, key label/prefix, Stripe ids | **Odile** | Servury (hosting), Cloudflare (DNS), Stripe (payments, at V0.0.5) | Odile decides why and how the account is created, billed and deleted. |
| **Machine contents** — Hermes home, files, sessions, prompts stored on the machine, skills, cron | **The user** | **Odile** (hosting/backup), Servury (host), Hetzner (backup storage) | The user is root, chooses the content and can read it; Odile provides the machine and cannot read it without a grant. |
| **Nightly backup** — encrypted repository | **The user** | **Odile** (processor), Hetzner (subprocessor) | Odile stores ciphertext it cannot read; the user holds the password. |
| **Prompts sent to NEAR AI** | **The user** | **Odile** (processor/intermediary), NEAR AI (subprocessor) | The machine calls NEAR AI directly; Odile selects the provider and holds the key, but does not carry the prompt through its servers. |
| **Heartbeats** — uptime, disk, spend, versions, last backup, upgrade booking | **Odile** | Servury (transport), Cloudflare (DNS) | Odile uses the heartbeat to run and display the machine. |
| **Support and diagnostic bundle** — message, logs, versions, disk usage, service state | **Odile** for the support record; **the user** for the content in the bundle | Odile mail (MTA) | The user chooses to send it; Odile reads it to answer. |
| **Service email** — invite, confirm, ready, brief, reset | **Odile** | Odile’s own MTA at `mail.odile.fyi` | Odile decides the message and the recipient. |
| **Payment data** — card, charge, subscription | **Odile** | **Stripe** (processor; also an independent controller for fraud, risk and its own purposes) | Stripe holds the card; Odile holds the customer/subscription id and status. |

**What Odile needs from each vendor.**

| Vendor | Instrument needed | What it must cover | Status / gap |
|---|---|---|---|
| **NEAR AI (Jasnah, Inc.)** | Executed or incorporated DPA (Art 28), EU SCCs and UK addendum, no-training term, subprocessor list, security/TOMs, breach notice, audit, deletion/return, processing location | §10.2 no-training; §13 DPA; §7 transfers; §14 CVM; trust-center subprocessors | ToS/DPA published; Odile must actually accept/execute the DPA and record it. Serving region not published — disclose as a gap. |
| **Servury** | Hosting agreement, DPA (if it processes personal data), subprocessor list, SCCs/adequacy, AUP flow-down, security, breach, deletion, DNS/boot-image terms | Host sees ciphertext and console; can stop/delete; sets boot image; machine location | Legal name and DPA not in the repo; obtain before public alpha. |
| **Hetzner** | Art 28 DPA, TOMs, subprocessor list, EU location | Backup storage in Helsinki; SFTP; deletion | Public DPA v1.1 and subprocessor appendix v1.3 exist; accept in the account. |
| **Stripe** | Stripe Services Agreement + DPA (with SCCs/DPF), merchant website requirements | Card data, subscription, refunds, SCA | At V0.0.5; put the links and policies on the site before activation. |
| **Cloudflare** | DPA/SCCs if DNS queries are personal data; DNS-only configuration | DNS for `odile.fyi`; global anycast | DNS-only in the repo; disclose as a recipient; obtain the DPA if it processes IP addresses for Odile. |

**What the privacy policy must disclose about international transfers.** The notice must name the destination, the recipient, the mechanism and how to obtain a copy of the safeguard (GDPR Arts 13(1)(f), 44–49; UK GDPR equivalents; PIPEDA Principle 8). The draft says:

- account data is held in Canada (EU/UK adequacy for Canada is **partial**: only recipients subject to PIPEDA);
- the backup is in Finland (EEA);
- inference runs at NEAR AI in the United States, and NEAR AI does not publish the serving region;
- NEAR AI’s DPA includes the EU and UK SCCs;
- where data leaves Hong Kong or the EEA, Odile uses a lawful mechanism (SCCs/UK addendum, adequacy, or a derogation).

**Hong Kong’s s.33.** Because s.33 is not in operation, there is no statutory cross-border transfer restriction. The PCPD’s guidance and model clauses are still the practical standard; the draft discloses the transfers and says a lawful mechanism is used.

### 5.5 E. Audit of the current pages

#### 5.5.1 The committed pages at `0c1b778` (the pages Savio asked for)

The table quotes the exact sentence or names the absence. “Driver” is the fact or gap that drives the rating. The draft fix is in `docs/legal/2026-12-02-terms-draft.md` or `docs/legal/2026-12-02-privacy-draft.md`.

| # | Area | Current sentence or absence | Risk | Driver | Draft fix |
|---|---|---|---|---|---|
| 1 | **Contracting party** | Terms has no definition of “Odile” and no legal name, incorporation or address; it opens “One machine, one owner, month to month.” | **High** | A contract with an unnamed party is hard to enforce and fails consumer pre-contract information; Stripe needs a business identity. | Terms cl. 1.1 names the entity, incorporation and registered office (bracketed until Savio answers). |
| 2 | **Acceptance** | The terms page never says how the terms are accepted. The register/claim page has a checkbox (“I agree to the terms and the privacy policy.”) but the terms do not describe it. | **Medium** | Click-wrap is enforceable only if the terms are reasonably brought to the user’s attention; the page and the form must agree. | Terms cl. 1.7: ticking the box, creating an account, or using the service after a change. |
| 3 | **Eligibility and age** | No age, capacity, one-account, email-control or sanctions clause. | **High** | A minor cannot be bound; NEAR AI requires 18; sanctions/export control is a vendor flow-down. | Terms cl. 1.5: 18+, capacity, one account, controlled email, no sanctions. |
| 4 | **Definitions** | No definitions of machine, account, content, backup, recovery code, support grant, service. | **Medium** | Ambiguity in a contract is read against the drafter; consumer terms must be plain. | Terms §1 and a short definitions block; privacy §1. |
| 5 | **Free alpha vs paid terms** | “One machine, one owner, month to month”; “An expired or unpaid machine is suspended”; “A suspended machine can be resumed while the subscription is open.” | **High** | Alpha.0 is free and has no subscription; the page describes a paid monthly service that does not exist. | Terms cl. 1.3–1.4: free alpha, 14 days, ten-dollar key, no price, payments at V0.0.5. |
| 6 | **Trial and its end** | No 14-day trial, no ten-dollar key, no statement of what happens at the end. | **High** | The tester is told the trial end on the account page but the contract is silent; consumer expectations and the Savio 2026-12-01 answer are not reflected. | Terms cl. 1.4: trial dates; redeemed account runs until deletion; unredeemed code expires 14 days; trial end does not stop the machine. |
| 7 | **Suspension** | “An expired or unpaid machine is suspended”; “Repeated abuse ends the subscription, and the machine is deleted”; “We can stop it.” No notice, cure, grounds or data consequence. | **High** | Consumer fairness and the vendor’s own termination rights require a procedure; “we can stop it” alone is not a suspension clause. | Terms §4: grounds, notice, cure, immediate suspension, effect, termination, data. |
| 8 | **Deletion** | “Cancel by email to help@odile.fyi. The machine is stopped, then deleted.” | **High** | The account page now deletes the account; the machine returns to the recycle pool, not terminated; the backup is kept 30 days (Savio 2026-12-01). The page is wrong on the product. | Terms §§4–5: account deletion, recycle pool, 30-day backup. |
| 9 | **Cancellation and refunds** | Only “Cancel by email…”. No refund, no withdrawal, no paid-period rule. | **High** | At V0.0.5 the CRD gives EU/UK consumers 14 days; Stripe requires a refund/cancellation policy. | Terms §5: free alpha; paid monthly; cancel anytime; CRD withdrawal and pro-rata. |
| 10 | **Availability** | “Runs around the clock. Uptime is published on the status page.” No SLA, maintenance, exclusions or credit. | **Medium** | An absolute “runs around the clock” is a warranty; the alpha has no SLA. | Terms §6: around the clock, status page, no SLA/credit in alpha, maintenance notice, exclusions. |
| 11 | **Backups** | “Backed up nightly. Rebuildable in under an hour — without a key.” No scope, RPO/RTO, retention, encryption or user-held password. | **High** | The row is a reliability claim; a reader needs to know the last day may be lost, the backup is encrypted, and only the recovery file opens it. | Terms §6: backup detail, RPO nightly, RTO target, 30-day retention, keep your own copy. |
| 12 | **Warranty disclaimer** | “The machine is provided as it is. Keep a copy of anything you cannot lose.” | **High** | “As it is” is not a full disclaimer; Hong Kong Cap. 71 requires reasonableness; consumer statutory rights cannot be excluded. | Terms §9: as is/as available, implied warranties disclaimed to the extent allowed, consumer carve-out. |
| 13 | **Liability cap** | No cap, no consequential-loss exclusion, no carve-outs. | **High** | Unlimited liability for a root machine with data loss is the largest uninsured exposure. | Terms §10: cap at fees paid in 12 months; HK$1,000 for the free alpha; carve-outs. |
| 14 | **Indemnity** | No user indemnity. | **Medium** | The user is root and can infringe IP, spam or attack; Odile needs a claim-back. | Terms §11: user indemnity, Odile negligence carve-out, consumer reasonableness. |
| 15 | **User content and IP** | No ownership, licence, feedback or AI-output clause. | **High** | Odile hosts, backs up and displays user content; without a licence it may infringe; without an ownership clause the user’s rights are unclear. | Terms §8: user owns content; narrow licence; Odile owns service/IP; feedback; AI output. |
| 16 | **Acceptable use and enforcement** | A list of prohibited uses, but no upstream flow-down to Servury or NEAR AI, no enforcement procedure, no “high-risk use” warning. | **High** | The host/inference provider can terminate Odile for the user’s conduct; the user must carry the same restrictions. | Terms §2: list, upstream, responsibility, enforcement, high-risk warning. |
| 17 | **Changes procedure** | “We email you before a change that matters.” No notice period, no right to terminate, no deemed acceptance. | **Medium** | A unilateral change clause needs notice and a right to exit, especially for consumers. | Terms §7: 14 days’ notice (30 for price), email + page, right to delete before effect. |
| 18 | **Governing law and forum** | No governing law, jurisdiction or dispute clause. | **High** | Without it, a court applies its own conflicts rules; consumer forum rights are uncertain. | Terms §12: Hong Kong law and courts; consumer home-court carve-out; 30-day escalation. |
| 19 | **General boilerplate** | No entire agreement, severability, assignment, notices, force majeure, third-party-rights exclusion, survival. | **Medium** | These clauses decide what survives termination and whether a third party can enforce a term. | Terms §13. |
| 20 | **AI transparency** | No statement that the agent is an AI, that output can be wrong, or that NEAR AI processes prompts. | **Medium** | EU AI Act Art 50 from 2 Aug 2026; FTC Act §5; the buyer’s trust. | Terms §8; privacy §8. |
| 21 | **Third-party providers** | No Servury/Hetzner/NEAR AI/Stripe/Cloudflare clause. | **Medium** | The service depends on them; their failure is not Odile’s warranty, and their terms flow down. | Terms §6, §13; privacy §8. |
| 22 | **DMCA / copyright** | No designated agent, no takedown contact, no repeat-infringer policy. | **Low/Medium** | US safe harbour is unavailable without registration; risk rises at public alpha. | Terms §13; memo §8 (register at public alpha). |
| 23 | **Payment terms at V0.0.5** | No price, billing period, renewal, auto-renewal, cancellation, tax or descriptor. | **High at V0.0.5** | Stripe/card rules, ROSCA/state ARLs, CRD. | Terms §5; memo §8 (price decision). |
| 24 | **Privacy controller identity** | Privacy lede: “At HQ we hold your email, the record of your machine, a boot key with no private half, a hash of your password and a hash of your recovery code.” No “controller”, legal name or address. | **High** | GDPR Art 13(1)(a); PDPO DPP5; PIPEDA Principle 8. | Privacy §1, §8: controller name/address/contact. |
| 25 | **Privacy version/date** | No “last updated” or version. | **High** | Accountability and change control; a reader cannot tell which notice applies. | Privacy header: Version 1.0, 2 December 2026. |
| 26 | **Legal bases** | No legal-bases section. | **High** | GDPR Art 6/13(1)(c); UK GDPR; PIPEDA consent. | Privacy §6: contract, legal obligation, legitimate interests, consent. |
| 27 | **Rights** | No access/correction/erasure/restriction/portability/objection/consent-withdrawal/complaint section. | **High** | PDPO ss.18–26; GDPR Arts 15–22, 77; PIPEDA Principles 9–10. | Privacy §6: rights, 40 days/one month, identity check, complaint route. |
| 28 | **Retention** | Rows say “until you ask us to delete it”, “with the machine record”, “permanently”; no overall schedule or storage-limitation statement. | **High** | PDPO DPP2; GDPR Art 5(1)(e); PIPEDA Principle 5. | Privacy §6: retention schedule, 30-day backup, 4-week mail logs, 10-minute rate limit, permanent logs. |
| 29 | **Subprocessors** | No list of Servury, Hetzner, NEAR AI, Stripe or Cloudflare. | **High** | GDPR Art 28(2)/13(1)(e); UK GDPR; PIPEDA transfer/accountability. | Privacy §8: provider table and locations. |
| 30 | **International transfers** | The machine is “in Montreal, Canada”; the backup is Finland; no mechanism or destination for NEAR AI. | **High** | GDPR Chapter V; UK GDPR; PIPEDA; PDPO s.33 (not in force). | Privacy §8: Canada adequacy (partial), Finland EEA, NEAR AI US/SCCs, lawful mechanism. |
| 31 | **Cookies** | The cookie row is present (“One first-party cookie…”) but no name, duration, path or “strictly necessary” explanation. | **Medium** | ePrivacy Art 5(3)/PECR reg. 6; transparency. | Privacy §8: `odile_account`, HttpOnly, 30 days, /account, strictly necessary, no banner. |
| 32 | **Children** | No age floor or children’s clause. | **High** | GDPR Art 8; UK GDPR; PDPO; NEAR AI 18+. | Privacy §6: 18+, no knowing collection, deletion on notice. |
| 33 | **Security** | The access model is described, but there is no security-measures summary or breach notice. | **Medium** | GDPR Art 32/33–34; PDPO DPP4; PIPEDA Principle 7. | Privacy §8: LUKS2, scrypt, HttpOnly cookie, breach notice. |
| 34 | **AI transparency** | No statement that the agent is AI, that output can be wrong, or that NEAR AI does not train on prompts. | **Medium** | AI Act Art 50; FTC Act §5; buyer trust. | Privacy §4, §8; terms §8. |
| 35 | **DPO / representative** | No EU/UK representative, no DPO/contact. | **High if EU/UK** | GDPR Art 27; UK GDPR Art 27; Arts 13(1)(a). | Privacy §8: representative placeholders; privacy contact. |
| 36 | **Sale/share** | No “we do not sell or share” statement. | **Medium** | CCPA/CPRA if thresholds met; GDPR transparency. | Privacy §8: no sale/share for cross-context behavioural advertising. |
| 37 | **Automated decisions** | No statement. | **Medium** | GDPR Art 22; CCPA profiling. | Privacy §6: no automated decision with legal/significant effect. |
| 38 | **Breach notification** | No statement. | **Medium** | GDPR Arts 33–34; PIPEDA s.10.1; PCPD guidance. | Privacy §8: notify when the law requires. |
| 39 | **Complaint route** | No regulator named. | **High** | GDPR Art 77; PDPO; PIPEDA; consumer expectations. | Privacy §6: PCPD, ICO, EU authority, OPC. |
| 40 | **Payment record at Stripe** | “We store your email address, your payment record at Stripe, and the metadata needed to run your machine.” | **Medium** | Alpha.0 has no payment; the sentence implies a live payment relationship. | Privacy §2: “when payments begin”; terms §5. |
| 41 | **HQ data location** | The page says the machine is in Montreal; it does not say where HQ/account data is held. | **Medium** | GDPR Art 13(1)(f); PIPEDA openness. | Privacy §8: account data in Canada. |
| 42 | **NEAR AI processing location** | No statement; the leaves table says only “NEAR AI’s confidential cloud”. | **High** | GDPR Chapter V; UK GDPR; the user cannot tell where prompts go. | Privacy §4: US company; serving region not published; SCCs. |

#### 5.5.2 The uncommitted first pass in this worktree

The first pass closes many of the table’s gaps. It also introduces defects that must not be published:

| # | First-pass text | Problem | Risk | Fix in the draft |
|---|---|---|---|---|
| 1 | Terms: “The disk key is sealed to the measured boot, and no one at Odile holds it.” | The claims test holds the exact clause “The disk key is sealed to the measured boot” from public pages until a fresh-boot tenant proves the disk custody (`docs/CLAIMS.md` §1a; `tests/test_claims.py::test_a_held_row_is_not_on_a_public_page`). The first pass failed that test. | **High** (claims gate) | Terms §1.2 says “The disk is encrypted with LUKS2. There is no passphrase to type. After a reboot, it starts itself. The seal is the key.” No held clause. |
| 2 | Terms: “Odile operates the service at odile.fyi… Odile is operated from Hong Kong.” | Still no legal entity, incorporation or registered address; “operated from” is not a contracting party. | **High** | Terms cl. 1.1 uses `[legal name]`, `[Hong Kong]`, `[registered address]`. |
| 3 | Terms: “Each tester receives 14 days and a prepaid inference key.” | Does not say the key is ten dollars; the signed envelope is a ten-dollar key. | **Medium** | Terms cl. 1.3 says “a ten-dollar inference key”. |
| 4 | Terms: “A redeemed account runs until you delete it or Odile ends the alpha.” | Does not say the trial end does not stop the machine, or that an unredeemed code expires in 14 days. | **Medium** | Terms cl. 1.4 states both. |
| 5 | Terms: “Repeated abuse, or a breach that is not fixed, ends the subscription…” | Alpha.0 has no subscription. | **Medium** | Terms §4 says “account and machine”. |
| 6 | Terms: “Odile may end the alpha, or stop offering the service, on notice…” | No notice period; a consumer may be left without time to export. | **Medium** | Terms §4: at least 30 days’ notice. |
| 7 | Terms: “Odile's total liability… is limited to the amount you paid… During the free alpha, that amount is zero; where the law does not allow a zero cap, it is HK$1,000.” | A zero cap is likely unreasonable/unenforceable for a consumer; the fallback is buried. | **High** | Terms §10: HK$1,000 for the free alpha; fees paid in the prior 12 months when paid; reasonableness statement. |
| 8 | Terms: “The current service is a private, invitation-based alpha. Odile pays… Payments begin in a later version…” | Does not name V0.0.5 (internal version) or state that the price will be shown before charging; “later version” is vague but acceptable. | **Low** | Terms cl. 1.3 says “V0.0.5 (a later version)” and “we will state the price and terms before charging”. |
| 9 | Privacy: “The controller is Odile, operated from Hong Kong.” | No legal name/address; a controller must be identifiable. | **High** | Privacy §8 uses `[legal name]`, `[registered address]`. |
| 10 | Privacy: “If you are in the EEA or the UK, you can contact us at the same address until we appoint a representative.” | Admits the Art 27 representative is not appointed; if Art 3(2) applies, that is a breach now. | **High** | Privacy §8 names the representatives (placeholders) and the memo recommends appointing now. |
| 11 | Privacy: “We answer within 40 days.” | PDPO access/correction is 40 days; GDPR is one month (extendable by two). One clock for all rights is wrong. | **Medium** | Privacy §6 states both clocks. |
| 12 | Privacy: “Canada is the subject of an EU adequacy decision.” | Canada’s adequacy is **partial**: only recipients subject to PIPEDA. The sentence overstates it. | **Medium** | Privacy §8 says “for organisations subject to PIPEDA”. |
| 13 | Privacy: “Odile does not hold your disk key, your password, your prompts or your files.” | True of plaintext, but Odile holds a scrypt verifier of the password and the recovery code; the sentence can be read as “no password data at all”. | **Medium** | Privacy §2 says “Odile does not hold your disk key, your password, your prompts or your files” and then the D-2 sentence explains the hash. |
| 14 | Privacy: “The service is for people aged 18 and over.” | Good, but no deletion-on-notice sentence. | **Low** | Privacy §6 adds “If you believe a child has given us personal data, email help@ and we will delete it.” |
| 15 | Privacy: “We share personal data only with these providers…” | The table names “Servury (Avalanche Systems Inc.)”; the legal name is not verified in the repo. | **Medium** | Privacy §8 says “Servury” and the memo asks for its legal name/DPA. |

**The test result at the time of writing.** `tests.test_legal`, `tests.test_claims` and `tests.test_web_pages` passed except `test_a_held_row_is_not_on_a_public_page`, which failed on the first pass’s disk-key sentence. The worktree patch in `web/terms.html` replaces that sentence with the approved LUKS2/no-passphrase/seal wording; the draft carries the same fix.

### 5.6 F. Recommendation and the exact words

**Adopt a four-document set at public alpha, and a two-document set now.**

- **Now (alpha.0):** the Terms of Service (`docs/legal/2026-12-02-terms-draft.md`) and the Privacy Policy (`docs/legal/2026-12-02-privacy-draft.md`). The AUP is §2 of the Terms; the DPA and subprocessor list are published on request at `help@odile.fyi`, with a public DPA page at public alpha.
- **At V0.0.5:** add a standalone DPA (with EU SCCs and the UK addendum), a public subprocessor list, a refund/cancellation policy page, and a Stripe-compliant checkout disclosure.

**The exact words where wording matters.**

1. **Contracting party** (Terms cl. 1.1):
   > “Odile is the trading name of [Odile’s legal name], a company incorporated in [Hong Kong] with its registered office at [registered address] (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”
2. **Acceptance** (Terms cl. 1.7):
   > “By ticking the box and creating an account, or by using the service after a change to these terms, you agree to these terms and to the privacy policy. If you do not agree, do not create an account and do not use the service. These terms take effect when you create an account or first use the service, whichever is earlier.”
3. **Free alpha / trial** (Terms cl. 1.3–1.4):
   > “Alpha.0 is a private, invitation-based alpha. Odile pays for the machine and for inference. Each tester receives 14 days and a ten-dollar inference key. There is no price and nothing is charged during the alpha. Payments begin at V0.0.5, a later version, and we will state the price and terms before charging.”
   > “The trial starts when you register and ends on the date shown on your account page. In alpha.0 the end of the trial does not by itself stop the machine: a redeemed account and its machine run until you delete the account or Odile deletes it. An unredeemed invitation code expires 14 days after it is issued.”
4. **Deletion and backup** (Terms §4; Privacy §6):
   > “When your account is deleted, the machine returns to the recycle pool and the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it.”
5. **Access model** (Terms cl. 1.10; Privacy §7) — use the approved rows verbatim:
   > “No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase.”
   > “No one at Odile can log in unless you grant it: no standing key, no root password, no disk passphrase.”
   > “Support access exists only when you grant it, for as long as you grant it.”
   > “A grant is a handover, not a peek.”
   > “We can stop it.”
6. **Reliability** (Terms §6) — must stay verbatim:
   > “Backed up nightly. Rebuildable in under an hour — without a key.”
7. **Liability cap** (Terms §10):
   > “Odile’s total liability under these terms is limited to the amount you paid Odile for the service in the 12 months before the event giving rise to the claim. During the free alpha, that amount is HK$1,000. Nothing in these terms limits liability for death or personal injury caused by Odile’s negligence, for fraud or fraudulent misrepresentation, for gross negligence, or for anything else the law does not allow to be limited.”
8. **Governing law** (Terms §12):
   > “These terms are governed by the laws of Hong Kong. The courts of Hong Kong have exclusive jurisdiction, except that a consumer may bring a claim in the courts of the place where the consumer lives if the law there gives that right.”
9. **Controller** (Privacy §1, §8):
   > “Odile is the controller of your account data. This page explains what we hold, why, where it goes, and what you can ask us to do with it.”
   > “The controller is [Odile’s legal name], [registered address], Hong Kong.”
10. **Legal bases** (Privacy §6):
    > “We process your account data to perform our contract with you. We process it to comply with law. We process it for our legitimate interests in running, securing and improving the service. Where we rely on consent, you can withdraw it at any time.”
11. **Rights** (Privacy §6):
    > “You can ask us for a copy of your personal data. You can ask us to correct it, delete it, restrict its use, object to its use, or port it. You can ask us to stop using your data for direct marketing at any time. You can complain to the Privacy Commissioner for Personal Data in Hong Kong, or to the regulator where you live.”
12. **Transfers** (Privacy §8):
    > “Your account data is held in Canada; the backup is in Finland; inference runs at NEAR AI. Canada is the subject of an EU adequacy decision for organisations subject to PIPEDA; Finland is in the EEA. NEAR AI’s data processing agreement includes the EU and UK standard contractual clauses. Where data leaves Hong Kong or the EEA, we use a lawful transfer mechanism.”
13. **AI notice** (Privacy §4, §8; Terms §8):
    > “The agent on your machine is an AI system. Its output can be wrong, incomplete or out of date. NEAR AI processes your prompts in a hardware enclave and does not use them to train models.”
14. **Representatives** (Privacy §8):
    > “Our European Union representative is [name, address, email]. Our United Kingdom representative is [name, address, email].”
15. **Cookie** (Privacy §8):
    > “No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page. The cookie is named `odile_account`. It is HttpOnly, SameSite=Lax, lasts 30 days, and is sent with every request to the site. The account cookie is strictly necessary, so the site shows no cookie banner. We set no advertising or analytics cookie.”

**The privacy page must be sentence-mapped.** Every prose sentence in the draft is listed verbatim in the proposed `docs/CLAIMS.md` block in Appendix A. The Product Lead owns `docs/CLAIMS.md`; the block must be published, with the version row, **before** the page is applied, or `tests/test_claims.py::PrivacyTests` will fail. The block is also reproduced in `docs/legal/2026-12-02-privacy-draft.md` Appendix B.

**The terms page must pass the claims lint.** The draft avoids every forbidden phrase in `docs/CLAIMS.md` §2 and every held clause in §1a. It keeps “Backed up nightly. Rebuildable in under an hour — without a key.” verbatim. Run `python3 tools/claims_lint.py --root .` after applying.

**Dated obligations.** The card should carry these dates; prose deadlines get missed.

| Date | Obligation | Owner |
|---|---|---|
| **2026-12-31** | Fill the entity/address/governing-law brackets; decide the age floor and the representative question. | Savio |
| **2027-01-15** | Execute/record the NEAR AI DPA (or click-accept the DPA in the account) and obtain its SCC/UK addendum confirmation. | Chief of Staff |
| **2027-01-15** | Obtain Servury’s legal name, hosting agreement, DPA and subprocessor list; obtain Hetzner’s DPA acceptance. | Chief of Staff |
| **2027-01-31** | Appoint the EU and UK Art 27 representatives (if EU/UK testers are invited). | Savio |
| **2027-01-31** | Register a DMCA designated agent if Odile will host public user content at public alpha ($6). | Chief of Staff |
| **V0.0.5 launch minus 30 days** | Publish the price, renewal, cancellation and refund terms; Stripe website checklist; CRD withdrawal form. | Savio / Product Lead |
| **Every 12 months** | Review the notice and terms; re-check adequacy (Canada/UK), the AI Act marking guidance, the FTC negative-option rule and the CCPA thresholds. | General Counsel |
| **Within 72 hours** | GDPR Art 33 regulator notification after a personal-data breach (and without undue delay to individuals where high risk). | Chief of Staff |
| **As soon as feasible** | PIPEDA breach report to the OPC and individual notice where real risk of significant harm. | Chief of Staff |
| **30 days after deletion** | Delete the encrypted backup. | Builder / ops |

### 5.7 G. Open questions for Savio

Each question has two options and a recommendation. The first is the one that unblocks the drafts.

1. **Contracting entity, legal name and registered address.**
   - **Option A:** incorporate a Hong Kong company now and use it as the contracting party.
   - **Option B:** use an existing entity in another jurisdiction (e.g. Canada) and change the governing-law analysis.
   - **Recommendation:** **A** — Hong Kong is the home law, the ETO and Cap. 71 are familiar, and a Hong Kong entity matches the “operated from Hong Kong” statement. If an entity already exists, use it; do not publish a trading name alone.
2. **Governing law and forum.**
   - **Option A:** Hong Kong law and Hong Kong courts, with a consumer home-court carve-out.
   - **Option B:** the law of the customer’s residence for consumers, or arbitration.
   - **Recommendation:** **A**. Arbitration/class waiver is a poor fit for Hong Kong and EU consumers; the carve-out preserves mandatory consumer rights.
3. **Age floor.**
   - **Option A:** 18+.
   - **Option B:** 16+ with parental consent (GDPR Art 8 allows 13–16 by Member State).
   - **Recommendation:** **A** — NEAR AI requires 18, Hong Kong majority is 18, and a root machine with an AI agent is not a children’s product.
4. **EU/UK representative now or at public alpha.**
   - **Option A:** appoint now (EDPO or a similar service) if any EU/UK tester is invited.
   - **Option B:** appoint at public alpha and keep alpha invitations outside the EU/UK.
   - **Recommendation:** **A** if an EU/UK tester is invited; otherwise **B**. The first pass’s “until we appoint a representative” is an admission of a gap if Art 3(2) applies.
5. **Price and renewal model at V0.0.5.**
   - **Option A:** monthly, auto-renewing, cancel anytime, no cancellation fee, 14-day CRD withdrawal.
   - **Option B:** prepaid fixed term (e.g. 31 days) with no auto-renewal.
   - **Recommendation:** **A** for consumer simplicity; it triggers ROSCA/state ARL and CRD work, which the draft already anticipates. **B** is simpler but worse for retention.
6. **DPA for business customers.**
   - **Option A:** publish a standard DPA with SCCs/UK addendum and a subprocessor list at public alpha.
   - **Option B:** provide a DPA on request only.
   - **Recommendation:** **A** — a public DPA is a sales asset and the privacy page already promises one on request.
7. **DMCA designated agent.**
   - **Option A:** register now ($6) and publish the agent.
   - **Option B:** register at public alpha when user content may be public.
   - **Recommendation:** **A** if any user can publish a public site from the machine; otherwise **B**.
8. **Retention of event/admin logs.**
   - **Option A:** keep permanently (current page).
   - **Option B:** keep 7 years, then delete, with a legal-hold exception.
   - **Recommendation:** **B** — “permanently” is hard to defend under storage limitation; 7 years covers tax/contract limitation periods.
9. **Cloudflare configuration.**
   - **Option A:** DNS-only (current).
   - **Option B:** proxy/CDN.
   - **Recommendation:** **A** — fewer recipients, fewer logs, fewer transfer issues; disclose DNS-only.
10. **Data export.**
    - **Option A:** offer a self-service export at public alpha.
    - **Option B:** export on request by email.
    - **Recommendation:** **A**; it supports portability and reduces support load.
11. **DPO.**
    - **Option A:** no statutory DPO; name a privacy contact.
    - **Option B:** appoint a voluntary DPO.
    - **Recommendation:** **A** at alpha; revisit at public alpha if EU processing becomes large-scale.
12. **Merchant of record.**
    - **Option A:** Odile contracts directly with the customer.
    - **Option B:** a reseller/merchant of record handles EU/UK sales.
    - **Recommendation:** **A** for alpha; **B** only if tax/consumer registrations become heavy.

### 5.8 H. What would change the answer

- **The entity or its jurisdiction.** A Canadian or EU entity changes the contracting party, the governing law, the representative analysis and the tax/consumer registrations.
- **The customer mix.** If no EU/UK tester is invited before public alpha, Art 27 and the CRD can wait; if US consumers are sold auto-renewing subscriptions, ROSCA/state ARLs apply; if California thresholds are met, the CCPA notice and “do not sell/share” become mandatory.
- **Payments and price at V0.0.5.** The renewal model (auto-renew vs prepaid), the price, the refund policy and the trial conversion decide the Stripe, ROSCA, CRD and state-ARL work.
- **NEAR AI’s processing location and DPA execution.** If NEAR AI publishes a serving region, the transfer disclosure can name it. If Odile does not execute the DPA, the Art 28 chain breaks.
- **Servury’s legal name and DPA.** If Servury is not subject to PIPEDA, Canada’s adequacy does not cover the transfer; SCCs are needed.
- **PDPO s.33 commencement.** If s.33 is brought into force, the cross-border analysis changes to consent/white-list/due diligence.
- **EU/UK adequacy for Canada.** If Canada’s adequacy is withdrawn or narrowed, SCCs/UK addendum are needed for the Canadian host and HQ.
- **AI Act Art 50 guidance.** The machine-readable marking standard for generated text may become clearer; the notice must then name the method.
- **FTC negative-option rule.** If the FTC re-promulgates a click-to-cancel rule, the cancellation flow must change.
- **CCPA thresholds.** If Odile grows past $26,625,000 or 100,000 consumers, the CCPA/CPRA notice and rights become mandatory.
- **Quebec Law 25.** If Odile has a Quebec establishment, Law 25 may replace PIPEDA for Quebec activities.
- **A change to the access model.** An operator key, escrow, Webapp password or standing support key would falsify the privacy page’s core rows; the deck and the page must move together.
- **A data breach or a regulator complaint.** The breach clock, the notification wording and the retention of evidence change.

## 6. Risk

**Overall risk: HIGH if the committed pages are published as they stand; MEDIUM after the drafts, with residual high items that only Savio can close.**

The drivers, in order:

1. **No contracting party.** The committed terms do not name a legal entity, address or governing law. A consumer or a court cannot enforce a contract against “Odile” the brand. **High.**
2. **No liability cap or warranty disclaimer.** The committed terms say only “as it is”. A root machine with data loss and no cap is an uninsured exposure. **High.**
3. **The free/paid mismatch.** “Month to month”, “unpaid machine”, “subscription” describe a paid service that does not exist in alpha.0. **High** (misleading, consumer/FTC).
4. **The privacy notice has no controller, legal bases, rights, retention schedule, subprocessors or transfer mechanism.** A GDPR/PDPO regulator or a data subject can act on each. **High.**
5. **The trial and deletion story is missing or wrong.** The tester is told a trial end date but the terms do not say what happens; the terms say the machine is deleted when the account page now recycles it. **High** (consumer expectation/product mismatch).
6. **No EU/UK representative.** If an EU/UK tester is invited, Art 27 is breached now. **High.**
7. **No executed DPA with NEAR AI or Servury.** The Art 28 chain is documentary, not just a link. **High** until the DPAs are recorded.
8. **The disk-custody held clause.** The first pass published a held sentence; the claims gate caught it. **Medium** (fixed).
9. **Retention “permanently”.** Hard to defend under storage limitation; low immediate risk, medium at scale.
10. **No DMCA agent.** Low at alpha, medium at public alpha if users publish content.

**Why not “low”.** The product’s defining promise is a legal statement (“the user is the only keyholder”). If the contract and the notice do not name the entity, the data uses, the transfers and the limits, the promise is a marketing sentence, not an enforceable allocation of risk. The drafts close the gap; the open entity/representative/DPA items keep residual risk at medium-high.

## 7. Recommendation

1. **Adopt the drafts.** Use `docs/legal/2026-12-02-terms-draft.md` for `web/terms.html` and `docs/legal/2026-12-02-privacy-draft.md` for `web/privacy.html`. Keep the required section ids and order; keep the privacy inventory complete; keep the verbatim access, cookie, retention and heartbeat rows.
2. **Fill the entity brackets before publishing.** Terms cl. 1.1, Privacy §1/§8. The drafts are not publishable with `[legal name]` visible.
3. **Publish the CLAIMS block first.** The Product Lead adds the Appendix A block to `docs/CLAIMS.md` and moves the header to v3.12; then the privacy page is applied. Otherwise the sentence mapping fails.
4. **Run the gates.** `python3 tools/claims_lint.py --root .`, `python3 -m unittest tests.test_legal tests.test_claims tests.test_web_pages`, then `make check`.
5. **Record the vendor DPAs.** NEAR AI, Servury, Hetzner, Stripe and Cloudflare; store the executed/incorporated copies with the dates.
6. **Appoint the representatives** if any EU/UK tester is invited; name them in the notice.
7. **Register the DMCA agent** at public alpha if users can publish.
8. **Put the dated obligations on the card** (§5.6 table), not in prose.
9. **Do not publish a cookie banner.** The session cookie is strictly necessary; a banner would be a false signal and a third-party request risk.
10. **Do not add analytics, pixels or embedded fonts.** The CSP and the “no trackers” row are a legal representation.

### 7.1 Post-audit corrections (2 December 2026, 12:55 UTC)

An independent audit of the applied pages found four internal contradictions and six over-absolute sentences. All but the entity and the EU/UK representative are fixed in the branch:

1. **Privacy is part of the agreement.** The notice said it was “not a contract” while the Terms made it something the user “agree[s] to” and part of the “entire agreement.” The notice now says it is part of the agreement, and the Terms keep the same precedence order.
2. **The password caveat.** “No one at Odile can log in unless you grant it” is true of standing credentials, but HQ sees the plaintext at registration and account sign-in. Both pages now say: “A person who kept the plaintext at registration could sign in with it until you change the machine’s sign-in.”
3. **The image power is not a disk key.** “These are availability and image-choice powers, not a way to read the disk” became “not a standing key to the disk,” which is true even though a changed image breaks the seal.
4. **Deletion is recycle, not destruction.** “The machine is deleted” became “the account is deleted; the machine returns to the recycle pool,” matching the next sentence and ODL-982.
5. **Copyright removal is a request.** Odile cannot read the machine’s files, so it now “will ask the account holder to remove it or disable access, or suspend the machine,” instead of promising to remove the material itself. “Odile may remove content” became “may ask you to remove content.”
6. **The backup password has one exception.** “Only you hold its password” now adds “except a support grant you make while the recovery file remains on the machine.”
7. **One password, one recovery code.** The inventory cell said “both passwords”; it now says “the password and the recovery code are scrypt hashes.”
8. **The controller sentence is qualified.** “Odile hosts it and cannot read it” now adds “without a support grant.”

Still open and unchanged on the page: the legal entity and registered address (§5.7 question 1; human card `t_36aa3431`), the EU/UK representatives (§5.7 question 4; the page says “until we appoint a representative”), the DPA chain and the 7-year retention.

### 7.2 Verifier round 1 (2 December 2026, 13:20 UTC)

The verifier's first review found three musts and two nits. The branch answers them at `2bc5d07`:

- **Held wording.** The privacy page no longer says the disk key is sealed to the measured boot; it says “The disk is encrypted with LUKS2.” The terms page no longer says a changed image breaks the seal and rebuilds the machine; it says “A different image runs as a different machine; check the measurement before you sign in.” “Not a standing key to the disk” is cut.
- **Cancellation.** The terms no longer choose a monthly auto-renewal, a no-cancellation-fee promise or a pro-rata refund. They state the decided facts: the price, billing period, renewal terms and cancellation route are stated before payment; the user can cancel at any time; a period already started is not refunded except where the law requires.
- **Brand.** The privacy subheads are an `h3` at 18px/600/1.4; `BRAND.md` gains the document-page h3 row and a 2026-12-02 change-log row; the Designer's review is `docs/brand/REVIEW-t_0ed157f0.md` with `Brand: pass`. The terms page keeps the `<p><strong>` pattern at 18px, so the pair agrees on size.
- **Nits.** The duplicate “No one at Odile can log in…” sentence is removed from “Your machine is yours”; the seven bare terms sections now carry `aria-labelledby`, and the page-shape test names the seven regions.
- **Gate.** `tests.test_legal tests.test_claims tests.test_web_pages` pass at the fixed head; `make check` is run on `3eccf66` before the handoff. The earlier full run at `d801430` was green (3,278 tests, 21 skipped), but the held-wording and h3 cuts came after it.

## 8. Open questions for Savio

The short list; the full two-option table is §5.7.

1. **Contracting entity, legal name, registered address, incorporation jurisdiction** — the first question; nothing can be published until it is answered.
2. **Governing law and forum** — Hong Kong law and courts (recommended) or another.
3. **Age floor** — 18 (recommended) or 16 with parental consent.
4. **EU/UK representative** — now (if EU/UK testers) or at public alpha.
5. **Price/renewal model at V0.0.5** — monthly auto-renew (recommended) or prepaid term.
6. **DPA** — publish a standard DPA (recommended) or on request.
7. **DMCA agent** — now or at public alpha.
8. **Log retention** — 7 years (recommended) or permanent.
9. **Cloudflare** — DNS-only (recommended) or proxy.
10. **Data export** — self-service (recommended) or on request.
11. **DPO** — privacy contact (recommended) or voluntary DPO.
12. **Merchant of record** — direct (recommended) or reseller.

## Appendix A — Proposed `docs/CLAIMS.md` section and version row

The Product Lead owns `docs/CLAIMS.md`. This appendix is the drafting record of the block; the applied block is §1 *Privacy notice* at the branch head, and §7.2 records the differences from this draft. Do not apply this appendix again. It lists every prose sentence in the privacy draft. The tables are not sentences and are checked by `tests/test_legal.py` against the schema.

**Header change:** `# Odile — claims deck (v3.12, …)` and `**Last reviewed:** 2 December 2026`.

**New subsection after §1’s reductions table, before §1a:**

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
- "The backup is encrypted on the machine, and only you hold its password, except a support grant you make while the recovery file remains on the machine."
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
- "The disk is encrypted with LUKS2."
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

**Version row for §6 change log (as landed at v3.12):**

```markdown
| 2026-12-02 | v3.12: **the privacy notice is rewritten as a legal notice; the terms are rewritten as a contract.** Savio asked the Chief of Staff to research why a terms of service and a privacy policy are needed, how comparable projects prepare them, and what applies to Odile, then to review and update both pages. The General Counsel's memo is `docs/legal/2026-12-02-terms-and-privacy.md`. `web/privacy.html` gains the controller and contact, the legal bases, the rights and the complaint route, the subprocessors and their locations, the transfer mechanism, the security summary, the age floor, the AI notice and the change procedure, while keeping every inventory column, the access rows, the cookie row and the retention row verbatim; the schema inventory remains the appendix. `web/terms.html` is rewritten as a complete contract: identity and acceptance, eligibility, the free alpha and what happens at its end, acceptable use with the host's flow-down, egress, suspension and deletion, cancellation and refunds, availability and backups, changes, IP and AI output, disclaimers, liability, indemnity, governing law and general terms. The new privacy sentences are entered in §1 *Privacy notice*; the deck's version moves to v3.12. No approved access row is retired or widened; the page adds the password exception, scopes the inventory's completeness sentence to the HQ database, and cuts the held image and disk-seal wording to held-free text. No price or reliability row changes. Card `t_0ed157f0`; by the Chief of Staff on the General Counsel's draft; Product Lead review; verifier review. | Product lead |
```

## Appendix B — Source-reading log (what was actually read)

- **HK:** e-Legislation Cap. 486 current version and s.33 (“Not yet in operation”); PCPD breach guidance (June 2023); PCPD cross-border guidance page. The Cap. 553, 71, 457, 362, 410 and 623 pages were checked by chapter title and section headings; the e-Legislation fetcher returned the chapter pages without the full provision text, so the memo cites the chapter and the known section, not a quotation from a secondary summary.
- **EU/UK:** EUR-Lex GDPR, ePrivacy, CRD and AI Act pages; Commission adequacy page; UK legislation.gov.uk Art 27 and DPA 2018; ICO adequacy guidance (updated 5 November 2026).
- **US:** FTC Act page; 15 U.S.C. §8403; 91 FR 6507; Eighth Circuit opinion; 17 U.S.C. §512; Copyright Office DMCA directory and fee FAQ; CCPA statute and CPPA threshold page.
- **Canada:** PIPEDA statute page (current to 12 November 2026); OPC principles and breach guidance.
- **Vendors:** NEAR AI ToS §10.2 (quoted), §13, §14; DPA; privacy page (last updated 1 December 2026); trust-center subprocessors. Hetzner T&Cs, privacy policy (14 September 2026), DPA v1.1, subprocessor appendix v1.3. DigitalOcean TOS/privacy/DPA (21 August 2026 / 13 October 2026 / 14 October 2026). Fly.io TOS/privacy (29 April 2026 / 24 October 2026). Vercel TOS (19 October 2026), privacy, DPA. Tailscale TOS/privacy/DPA (25 August 2026). Mullvad TOS/privacy (20 January 2026 / 10 July 2025). Proton TOS/DPA (5 November 2026 / 10 February 2026). Stripe SSA (28 September 2026), DPA and website checklist.

## Appendix C — The exact current-page quotes used in the audit

For the reader who wants to check the audit without trusting it:

- Terms, lede: “One machine, one owner, month to month.”
- Terms, suspension: “An expired or unpaid machine is suspended.” / “A suspended machine can be resumed while the subscription is open.” / “Repeated abuse ends the subscription, and the machine is deleted.” / “We can stop it.”
- Terms, cancellation: “Cancel by email to help@odile.fyi. The machine is stopped, then deleted.”
- Terms, uptime: “Runs around the clock. Uptime is published on the status page.” / “Backed up nightly. Rebuildable in under an hour — without a key.”
- Terms, changes: “We email you before a change that matters.” / “The machine is provided as it is. Keep a copy of anything you cannot lose.”
- Privacy, lede: “At HQ we hold your email, the record of your machine, a boot key with no private half, a hash of your password and a hash of your recovery code.”
- Privacy, HQ: “We store your email address, your payment record at Stripe, and the metadata needed to run your machine.”
- Privacy, retention: “The machine record stays after the machine is destroyed; the event log is append-only and holds no credential.” / “When your account is deleted, the encrypted backup is kept 30 days, then deleted. Odile can delete it, not read it.”
- Privacy, access: the seven rows in `tests/test_legal.py::ACCESS_ROWS`.
- Privacy, cookie: “No trackers, no third-party requests. One first-party cookie keeps you signed in to your account page.”; “the only cookie this site sets”.
- Privacy, heartbeat: “A heartbeat is a signed note from your machine: that it is up, its disk, uptime, spend and versions, the last backup, the last brief, and an upgrade's release and booked window. It carries no prompt and no file.”

*research memo, not legal advice; a licensed lawyer signs before external reliance.*
