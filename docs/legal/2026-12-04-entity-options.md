# The contracting entity under “no entity until late 2027” — options, risks, and the exact Terms sentence

**Jurisdiction:** Hong Kong law is the home law assumed; EU/UK GDPR and consumer law, Canadian federal and provincial law, and US federal/state exposure are analysed where customers, vendors or the future entity sit there. **Facts assumed:** Odile is a dedicated AMD SEV-SNP confidential VM with a Hermes agent inside; the user holds the only app-layer sign-in and the only disk credential; Odile holds no operator key, no root password, no disk passphrase and no escrow; support access is a time-boxed grant the user starts; Odile can stop or delete a machine, change DNS and set a boot image; inference runs at NEAR AI inside a TEE; mail leaves through Odile’s own MTA at `mail.odile.fyi`; alpha.0 is private, invitation-based and free (14 days and a ten-dollar inference key per tester, no cap on testers); payments return at V0.0.5; the HQ and the machine are in Montreal, Canada; the encrypted backup is in Helsinki, Finland; Savio is travelling and says he has no plans to start a legal entity before his return to Canada in late 2027; the contracting entity, its incorporation, Savio’s tax residence and the customer mix are **open questions**.

**Prepared by:** General Counsel (research memo), 4 December 2026. **Card:** `t_49570bcc` / branch `odl/ODL-365`. **Status:** recommendation for Savio on `t_36aa3431`; not published, not signed, and no public claim changed. **No outside counsel engaged; no legal spend incurred.**

---

## 1. Question

With no legal entity planned before Savio’s return to Canada in late 2027, what are the contracting options, their risks, and the General Counsel’s recommendation — and what exact controller and contracting-party sentence does each option require in the Terms and the Privacy notice?

## 2. Facts assumed

These are the facts the memo relies on. Each is taken from the repository or a dated card, not from memory. If one is wrong, the analysis changes at the place named.

### 2.1 Savio’s instruction

Savio wrote on `t_36aa3431` at 2026-12-04T03:05Z:

> “I’m currently traveling and has no plans of starting a legal entity at least until my return to Canada in late 2027. What are my options, what are their corresponding risks, and what is recommended per our General Counsel?”

The card `t_36aa3431` asks which legal entity contracts with the tester and owns the Terms, and whether Odile chooses Hong Kong law and the courts of Hong Kong. The card’s A/B/C are: **A** incorporate a Hong Kong limited company now; **B** use an existing entity; **C** keep “Odile, operated from Hong Kong” for the private alpha only and name an entity before the public alpha or the first payment. The Chief of Staff’s 2026-12-04 comment added **D**, a sole proprietorship in Savio’s own name. This memo keeps those letters, with one re-cut: its **C** is the card’s C with the private-alpha sentence naming Savio personally (not “Odile, operated from Hong Kong”) and the company deferred to late 2027.

### 2.2 The machine and the access model

- Odile sells one dedicated AMD SEV-SNP confidential virtual machine per person, with a Hermes agent inside it; one machine per person, nothing shared (`docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §1 *The machine*).
- The disk is encrypted with LUKS2; a keyslot key is sealed to the measured boot; there is no passphrase to type; after a reboot the machine starts itself (`docs/CLAIMS.md` §1 *Access*, *Confidential computing*; `docs/MVP-V0.1.md` §2).
- Odile holds no operator key, no root password, no disk passphrase and no escrow. The user’s password is the only app-layer sign-in; support access is a time-boxed grant the user starts (`docs/CLAIMS.md` §1 *Access*; `docs/product/DECISION-one-recovery-code.md` §1–§3).
- Odile can stop or delete a machine, change DNS and set a boot image: availability and impersonation powers, not confidentiality (`docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §3 gap 3).

### 2.3 Alpha.0 and payments

- Alpha.0 is a private, invitation-based alpha with **no payments**. Odile pays for the machines and the inference (`docs/MVP-V0.1.md` §0, §8; `docs/product/PRFAQ-ALPHA0.md` §“What they pay today”).
- Each tester gets **14 days** and a **ten-dollar inference key**; there is **no cap on the number of testers**; an unredeemed code expires 14 days after issue; a redeemed account runs until the account holder or Savio deletes it (Savio, 2026-11-20, card `t_ad1783c4`; Savio, 2026-12-01, card `t_e0eb0a1f` / ODL-976; `docs/MVP-V0.1.md` §8).
- Payments return at **V0.0.5**. No price is current; the v5 $49/month row is history, not a bill (`docs/MVP-V0.1.md` §0, §8). No target date is set for any version yet (`docs/MVP-V0.1.md` §9). A8’s old window is recorded as 11–24 January 2027 in the v5 history (`docs/MVP-V0.1.md` §8 note), not as a promise.

### 2.4 The existing documents

- The test bench’s Terms cl. 1.1 says: “Odile operates the service at odile.fyi. In these terms, ‘Odile’, ‘we’, ‘us’ and ‘our’ mean the operator of that service. ‘You’ means the person who creates the account. Odile is operated from Hong Kong.” (`web/terms.html` cl. 1.1.)
- The test bench’s Privacy §1 says: “The controller is Odile, operated from Hong Kong.” (`web/privacy.html`; `docs/CLAIMS.md` §1 *Privacy notice*.)
- The legal drafts replace those with brackets: “Odile is the trading name of [Odile’s legal name], a company incorporated in [Hong Kong] with its registered office at [registered address]…” and “The controller is [Odile’s legal name], [registered address], Hong Kong.” (`docs/legal/2026-12-02-terms-draft.md` cl. 1.1; `docs/legal/2026-12-02-privacy-draft.md` §1, §8.)
- The prior memo rates the unnamed entity as the one residual **high** item (`docs/legal/2026-12-02-terms-and-privacy.md` §5.7 question 1, §6 driver 1, §7 recommendation 2).

### 2.5 What is not known

- Whether Savio has an existing company anywhere. The repository names none. `B` is only available if one exists.
- Savio’s full legal name, service address, tax residence and actual place of business. “Operated from Hong Kong” is an assertion in the repository, not a proved fact; the HQ and machine are in Montreal and Savio is travelling.
- Whether the free alpha is “carrying on business” in Hong Kong for business-registration purposes, and whether the paid service will be carried on in Hong Kong, Canada or elsewhere.
- The customer mix: EU/UK, US, Canadian or Hong Kong testers.
- The price, currency and billing model at V0.0.5.
- Whether Stripe has already been approached; no merchant account is recorded in the repository.
- The Canadian province Savio will return to. Ontario is used for cost illustrations; Quebec changes the privacy and consumer analysis.

## 3. Jurisdiction

**Home law: Hong Kong, assumed.** The repository and the test bench describe Odile as operated from Hong Kong, and the existing Terms choose Hong Kong law and the courts of Hong Kong. Hong Kong is a common-law system; the Electronic Transactions Ordinance (Cap. 553) recognises electronic records and signatures [S59]; the Control of Exemption Clauses Ordinance (Cap. 71) supplies the reasonableness test for exemption clauses; the Supply of Services (Implied Terms) Ordinance (Cap. 457) implies reasonable care and skill; and Hong Kong courts are a workable forum.

**Why the assumption is fragile.** The HQ and the machine are in Montreal; the backup is in Helsinki; Savio is travelling; his return is to Canada. “Operated from Hong Kong” is a statement in the repository, not a tax or residency finding. If Odile is in fact carried on from Canada or from wherever Savio is travelling, a Hong Kong business registration may be refused, Hong Kong profits tax may not be the only tax, and the governing-law analysis moves. This is the first thing to fix.

**Where other law reaches Odile.**

- **EU/UK GDPR** applies where Odile offers goods or services to data subjects in the EU/UK, or monitors their behaviour, irrespective of a payment (GDPR Art 3(2); UK GDPR Art 3(2)). An invitation to an EU or UK tester is an offer of a service. The controller must be identifiable (GDPR Art 13(1)(a)); a controller may be a natural or legal person (Art 4(7)). If the controller is outside the EU/UK, an Article 27 representative is required unless the narrow exemption applies (Art 27).
- **EU Consumer Rights Directive 2011/83/EU** applies at V0.0.5 to distance contracts with EU consumers; the trader’s identity and geographical address are pre-contract information (Art 6(1)(b)–(c)); the consumer has 14 days to withdraw (Art 9); the consumer’s mandatory home-law protections cannot be lost by a choice of law (Rome I Art 6).
- **UK Consumer Contracts Regulations 2013 and Consumer Rights Act 2015** apply to a trader selling to UK consumers; the same identity, address, cancellation and statutory-rights points apply.
- **Canada: PIPEDA** applies to personal information collected, used or disclosed in the course of commercial activity with a real and substantial connection to Canada; **Quebec Law 25** applies if there is an establishment in Quebec. **Ontario’s Consumer Protection Act, 2002** and **Quebec’s Consumer Protection Act** impose distance-contract disclosure and cancellation rules; **CASL** applies to commercial electronic messages to Canada; **GST/HST** applies to taxable supplies in Canada above the small-supplier threshold.
- **US FTC Act §5** applies to unfair or deceptive acts or practices affecting US commerce; **ROSCA** and state automatic-renewal laws apply at V0.0.5 if Odile sells auto-renewing subscriptions to US consumers; **CCPA/CPRA** applies only if the statutory thresholds are met (unlikely at alpha).
- **Hong Kong PDPO (Cap. 486)** applies to a Hong Kong data user; DPP1(3) limits use to the purpose of collection or a directly related purpose; DPP5 requires openness; the data user must be identifiable. A natural person can be a data user.
- **Hong Kong consumer law** applies to a Hong Kong trader: Cap. 71 (exemption clauses), Cap. 457 (implied terms), Cap. 362 (trade descriptions).

**The entity is an open question.** The incorporation, the contracting entity, its registered address, Savio’s tax residence, the governing law and the customer mix are open questions for Savio (§9). This memo does not choose them; it analyses the routes and recommends one. Under the authority matrix, a choice of governing law or forum is Savio’s (`docs/AGENT-ORG.md` §3).

## 4. Sources

Every legal proposition below carries an instrument, an article or section, the version in force, the date checked and a link. All links were checked on **4 December 2026**. A blog post or a summary is a lead, not a source; the table cites the instrument or the official page. Provider pages used only for market cost are marked “indicative, not law”.

### 4.1 Primary law — Hong Kong

| # | Instrument | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| S1 | Business Registration Ordinance (Cap. 310) | ss. 2 (definition of “business”), 5(1)–(2) (application within one month), 7 (renewal), Schedule 1 (fees) | Current version, version date 23 May 2025 (e-Legislation) | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap310 |
| S2 | IRD, *“Business” Required to be Registered and Application for Business Registration* | “Within one month from its date of commencement”; non-resident proof; failure offence | Page current; IRD last review 7 September 2026 | 2026-12-04 | https://www.ird.gov.hk/eng/tax/bre_abr.htm |
| S3 | IRD, *Business Registration Fee and Levy Table* | 1-year certificate: HK$2,200 fee + HK$150 levy = HK$2,350; 3-year: HK$6,170 (from 1 April 2026) | Rates for certificates commencing 1 April 2026–31 March 2027 | 2026-12-04 | https://www.ird.gov.hk/eng/pdf/brfee_table.pdf |
| S4 | InvestHK, *Setting Up in Hong Kong* | Sole proprietorship “is not a separate legal entity”; limited company is a separate legal entity | Page current | 2026-12-04 | https://www.investhk.gov.hk/en/setting-up-in-hong-kong/ |
| S5 | Community Legal Information Centre (CLIC), *Business & Commerce* | Sole proprietorship: one owner, personally responsible for debts; business registration within one month | Page current | 2026-12-04 | https://www.clic.org.hk/en/topics/businessAndCommerce/all |
| S6 | Companies Ordinance (Cap. 622) | ss. 67 (incorporation), 474 (company secretary), 475(2) (sole director not secretary), 658 (registered office), 662 (annual return), 394/405 (audit), 447 (dormant) | Current version; s.474 current from 23 May 2025 | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap622 |
| S7 | Companies Registry, *FAQ — Annual Returns of Local Companies* | First annual return within 42 days after the first anniversary; every year thereafter | Page current | 2026-12-04 | https://cr.gov.hk/en/faq/companies-ordinance/co-annual-return-local.htm |
| S8 | Companies Registry, *FAQ — Documents relating to Directors / Company Secretary* | At least one natural-person director and one company secretary; s.475(2); secretary ordinarily resident in Hong Kong or corporate with a place of business there | Page current | 2026-12-04 | https://www.cr.gov.hk/en/faq/local-company/directors-secretary.htm |
| S9 | Companies Registry, *Major Fees under the Companies Ordinance* | Incorporation HK$1,545 electronic / HK$1,720 paper; annual return HK$105 on time; late fees HK$870–3,480 | Page current | 2026-12-04 | https://www.cr.gov.hk/en/services/fees.htm |
| S10 | Companies Registry, *FAQ — Accounts and Audit* | Audit required for all companies except dormant companies (s.447) | Page current | 2026-12-04 | https://cr.gov.hk/en/faq/companies-ordinance/co-account-audit.htm |
| S11 | Inland Revenue Ordinance (Cap. 112) | s.14 (profits tax), s.51(1) (return), s.51C (records 7 years), Schedule 8 (rates) | Current consolidation | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap112 |
| S12 | IRD, *Profits Tax* | Corporations 16.5%; unincorporated businesses 15%; two-tier 8.25%/7.5% on first HK$2m | Page current | 2026-12-04 | https://www.ird.gov.hk/eng/tax/bus_pft.htm |
| S13 | IRD, *FAQ on Two-tiered Profits Tax Rates* | 7.5% first HK$2m / 15% thereafter for unincorporated businesses; one election per connected group | Page current; last review 7 September 2026 | 2026-12-04 | https://www.ird.gov.hk/eng/faq/2tr.htm |
| S14 | IRD, *Filing of tax return on time* | BIR60 issued 4 May 2026; sole proprietor deadline 4 August 2026; e-filing +1 month | 2025/26 year of assessment | 2026-12-04 | https://www.ird.gov.hk/eng/tax/ind_rem.htm |
| S15 | IRD, *Completion and Filing of Tax Return — Individuals (BIR60)* | Sole proprietor: within 3 months from issue; non-sole-proprietor: 1 month; e-filing +1 month | Page current | 2026-12-04 | https://www.ird.gov.hk/eng/tax/ind_ctr.htm |
| S16 | IRD, *Block Extension Scheme for Lodgement of 2025/26 Tax Returns* | First profits tax return generally issued about 18 months after incorporation/commencement; first return may be filed within 3 months | 2025/26 circular | 2026-12-04 | https://www.ird.gov.hk/eng/pdf/bel26e.pdf |
| S17 | IRD, *A Brief Guide to Taxes Administered by the IRD 2025-2026* | Basis period; provisional tax; profits tax rates | October 2025 | 2026-12-04 | https://www.ird.gov.hk/eng/pdf/2026/BriefGuide20252026.pdf |
| S18 | IRD, *A Guide to Profits Tax for Unincorporated Businesses* (PAM 56) | BIR60 Part 5; first BIR60 normally about 18 months after commencement; records 7 years; no statutory audit requirement; accounts required | Page current | 2026-12-04 | https://www.ird.gov.hk/eng/pdf/pam56e.pdf |
| S19 | Control of Exemption Clauses Ordinance (Cap. 71) | ss. 3, 4, 7 (negligence, contract, consumer contracts; reasonableness) | Current consolidation | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap71 |
| S20 | Supply of Services (Implied Terms) Ordinance (Cap. 457) | ss. 4–6 (reasonable care and skill, time, consideration) | Current consolidation | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap457 |
| S21 | Trade Descriptions Ordinance (Cap. 362) | s.13 (false trade description); Part V (consumer protection) | Current consolidation | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap362 |
| S22 | Personal Data (Privacy) Ordinance (Cap. 486) | s.2 (data user), DPP1(3) (purpose limitation), DPP5 (openness) | Current version 1 October 2022 | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap486 |
| S56 | Companies Registry, *FAQs on e-Services — Electronic Company Incorporation and Business Registration* | Certificate of Incorporation and Business Registration Certificate normally issued within 1 hour after submission at the e-Services Portal | Page current | 2026-12-04 | https://www.cr.gov.hk/en/electronic/e-servicesportal/faq/business-registration.htm |
| S59 | Electronic Transactions Ordinance (Cap. 553) | ss. 5 (requirement for writing), 6 (electronic signatures, digital signatures) | Current version, version date 16 November 2026 (e-Legislation); s.5 as amended by 2 of 2024 | 2026-12-04 | https://www.elegislation.gov.hk/hk/cap553 |

### 4.2 Primary law — EU and UK

| # | Instrument | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| S23 | Regulation (EU) 2016/679 (GDPR) | Arts 3(2) (territorial scope), 4(7) (controller), 13(1)(a) (identity and contact), 27 (representative) | In force 25 May 2018 | 2026-12-04 | https://eur-lex.europa.eu/eli/reg/2016/679/oj |
| S24 | UK GDPR | Arts 3(2), 4(7), 13(1)(a), 27; as amended by the Data (Use and Access) Act 2025 | Current to 2026-12-04 | 2026-12-04 | https://www.legislation.gov.uk/eur/2016/679/contents |
| S25 | Directive 2011/83/EU (Consumer Rights) | Arts 3(1), 6(1)(b)–(c) (trader identity and address), 9 (14-day withdrawal), 14 (refund) | Applies to contracts concluded after 13 June 2014 | 2026-12-04 | https://eur-lex.europa.eu/eli/dir/2011/83/oj |
| S26 | Regulation (EC) 593/2008 (Rome I) | Art 6 (consumer contracts; mandatory home-law protections) | Applies from 17 December 2009 | 2026-12-04 | https://eur-lex.europa.eu/eli/reg/2008/593/oj |
| S27 | UK Consumer Contracts (Information, Cancellation and Additional Charges) Regulations 2013 | regs. 3 (application), 13 (pre-contract information), 19 (cancellation) | Current consolidation | 2026-12-04 | https://www.legislation.gov.uk/uksi/2013/3134/contents |
| S28 | UK Consumer Rights Act 2015 | ss. 9–11 (goods/services), 19–24 (remedies), 31 (liability) | Current consolidation | 2026-12-04 | https://www.legislation.gov.uk/ukpga/2015/15/contents |

### 4.3 Primary law — Canada

| # | Instrument | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| S29 | Canada Business Corporations Act, R.S.C. 1985, c. C-44 | s.19(1) (registered office in the province named in the articles); s.105(3) (at least 25% resident Canadian directors, or one if fewer than four) | Current to 3 September 2026 | 2026-12-04 | https://laws-lois.justice.gc.ca/eng/acts/c-44/ |
| S30 | Corporations Canada, *Federal incorporation* | Federal incorporation costs CAD 200 online | Page current | 2026-12-04 | https://ised-isde.canada.ca/site/corporations-canada/en/federal-incorporation |
| S31 | Corporations Canada, *Annual return — Business corporations* | CAD 12 online; within 60 days following the incorporation/amalgamation/continuation anniversary | Page current | 2026-12-04 | https://ised-isde.canada.ca/site/corporations-canada/en/annual-return-business-corporations |
| S32 | CRA, *When to file your corporation income tax return* | T2 within six months of the end of each tax year | Page current | 2026-12-04 | https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/corporations/corporation-income-tax-return/when-file-your-corporation-income-tax-return.html |
| S33 | CRA, *When to register for and start charging the GST/HST* | Small-supplier threshold CAD 30,000 over four consecutive quarters, or in one quarter; registration when exceeded | Page current | 2026-12-04 | https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/when-register-charge.html |
| S34 | Personal Information Protection and Electronic Documents Act (PIPEDA), S.C. 2000, c.5 | Schedule 1, Principles 1–10; s.10.1 (breach) | Current to 12 November 2026 | 2026-12-04 | https://laws-lois.justice.gc.ca/eng/acts/p-8.6/ |
| S58 | CRA, *T2 Corporation – Income Tax Guide – Before you start* | Keep records for six years from the end of the last tax year they relate to | Page current | 2026-12-04 | https://canada.ca/en/revenue-agency/services/forms-publications/publications/t4012/t2-corporation-income-tax-guide-before-you-start.html |
| S35 | Ontario *Consumer Protection Act, 2002*, S.O. 2002, c.30 | ss. 37–40 (internet agreements; disclosure, copy, cancellation) | Current consolidation; the 2023 Act is not in force | 2026-12-04 | https://www.ontario.ca/laws/statute/02c30 |
| S36 | Ontario Regulation 17/05, *General* | ss. 31–33 (internet agreement threshold CAD 50; supplier name, address and contacts; copy within 15 days) | Consolidation from 10 June 2026 | 2026-12-04 | https://www.ontario.ca/laws/regulation/050017 |
| S37 | Quebec *Consumer Protection Act*, CQLR c. P-40.1 | ss. 54.1–54.6 (distance contracts; merchant name, address, contacts; written contract) | Current consolidation | 2026-12-04 | https://www.legisquebec.gouv.qc.ca/en/document/cs/P-40.1 |
| S38 | Quebec *Act respecting the protection of personal information in the private sector* (Law 25), CQLR c. P-39.1 | Whole Act; confidentiality, privacy policy, transfer, breach | Current consolidation | 2026-12-04 | https://www.legisquebec.gouv.qc.ca/en/document/cs/P-39.1 |
| S39 | Ontario, *Register your business online* | Sole proprietorship registration CAD 60; valid five years | Page current | 2026-12-04 | https://www.ontario.ca/page/business/start/register-your-business-online |
| S40 | Ontario *Business Corporations Act*, R.S.O. 1990, c. B.16 | s.118 (director qualifications); residency requirement repealed by Bill 213 | Current consolidation to 1 October 2025 | 2026-12-04 | https://www.ontario.ca/laws/statute/90b16 |
| S41 | Ontario, *Better for People, Smarter for Business Act, 2020*, S.O. 2020, c.34 | Schedule 1, s.5 (repeals OBCA s.118(3) residency requirement) | In force 5 July 2021 | 2026-12-04 | https://www.ontario.ca/laws/statute/s20034 |
| S42 | CRTC, *Frequently Asked Questions about Canada’s Anti-Spam Legislation* | Consent, sender identification, unsubscribe for commercial electronic messages | Page current | 2026-12-04 | https://crtc.gc.ca/eng/com500/faq500.htm |

### 4.4 Payment processor and vendor terms

| # | Document | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| S43 | Stripe, *Set up your account* | “After activating a Stripe service on a live account, you can’t change the business origin country. To use a different supported country as your primary business location, create a new account.”; public business information | Page current | 2026-12-04 | https://docs.stripe.com/get-started/account/set-up |
| S44 | Stripe, *Global availability* | Hong Kong and Canada are supported countries/regions | Page current | 2026-12-04 | https://stripe.com/global |
| S45 | Stripe, *Copy customer and payment method data across Stripe accounts* | Customers and cards copied; subscriptions, plans, invoices, coupons and charges not copied; subscriptions recreated | Page current | 2026-12-04 | https://docs.stripe.com/get-started/data-migrations/pan-copy-self-serve |
| S46 | Stripe, *Multiple separate accounts* | “You can only associate each account with the tax ID and legal entity of one business”; separate legal entities need additional accounts | Page current | 2026-12-04 | https://docs.stripe.com/get-started/account/multiple-accounts |
| S47 | Stripe, *Pricing (Hong Kong)* | 3.4% + HK$2.35 per domestic card; +0.5% international; +2% currency conversion | Page current | 2026-12-04 | https://stripe.com/en-hk/pricing |
| S48 | Stripe, *Pricing (Canada)* | 2.9% + CAD 0.30 per domestic card | Page current | 2026-12-04 | https://stripe.com/en-ca/pricing |
| S49 | Stripe, *Website checklist* | Terms, privacy policy, refund/cancellation policy and accurate business information before activation | Page current | 2026-12-04 | https://docs.stripe.com/get-started/checklist/website |
| S50 | Stripe Services Agreement | Merchant obligations; accurate business information; prohibited businesses | Last modified 28 September 2026 | 2026-12-04 | https://stripe.com/legal/ssa |
| S57 | Stripe API Reference, *Accounts* | `business_type` enum includes `individual` (the sole-proprietor/individual account type) | Page current | 2026-12-04 | https://docs.stripe.com/api/accounts |

### 4.5 Market-cost sources (indicative, not law)

| # | Source | What it supports | Version / date | Checked | Link |
|---|---|---|---|---|---|
| S51 | HKICS, *Hong Kong company compliance outsourcing cost* | Company secretary HK$2,000–5,000/year; audit HK$5,000–15,000; bundled small-company compliance HK$7,000–18,000/year | Page current | 2026-12-04 | https://hkics.org.hk/compliance/compliance-outsourcing-cost |
| S52 | Sleek, *Cost of an Accountant in Hong Kong* | Small company no staff ~HK$12,650/year; audit and profits tax filing from HK$5,500; company secretary from HK$1,300 | Updated 16 November 2026 | 2026-12-04 | https://sleek.com/hk/resources/cost-of-an-accountant-in-hong-kong/ |
| S53 | IRD, *Business Registration — List of Current Charges* | Fee and levy table; certificate renewal | Page current; last review 7 September 2026 | 2026-12-04 | https://www.ird.gov.hk/eng/tax/bre_lcc.htm |
| S54 | Corporations Canada, *Services, fees and processing times* | Annual return CAD 12; incorporation CAD 200 | Page current | 2026-12-04 | https://ised-isde.canada.ca/site/corporations-canada/en/services-fees-and-processing-times |
| S55 | Ontario, *Notice — Corporations Information Act — Filing an Annual Return* | Annual return within six months after the end of the taxation year; no statutory fee | Notice effective 1 February 2025 | 2026-12-04 | https://forms.mgcs.gov.on.ca/dataset/6c1fdc85-c100-493d-93ca-d86ef2c6a260/resource/a1e78643-e06e-403f-9aec-f26c10b26712/download/on00229e.pdf |

### 4.6 Repository facts

| Fact | Source |
|---|---|
| The access model, the three residual powers, the SEV-SNP/LUKS2 design | `docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §1, §3 |
| Alpha.0 free, 14 days, ten-dollar key, no cap; payments at V0.0.5; no target date | `docs/MVP-V0.1.md` §0, §8, §9; `docs/product/PRFAQ-ALPHA0.md`; cards `t_ad1783c4`, `t_e0eb0a1f` |
| The current Terms cl. 1.1 and Privacy §1 controller line | `web/terms.html`; `web/privacy.html`; `docs/CLAIMS.md` §1 *Privacy notice* |
| The bracketed drafts | `docs/legal/2026-12-02-terms-draft.md`; `docs/legal/2026-12-02-privacy-draft.md` |
| The prior high rating and recommendation | `docs/legal/2026-12-02-terms-and-privacy.md` §5.7 Q1, §6 driver 1, §7 recommendation 2 |
| The question and the A/B/C options | card `t_36aa3431`; Savio’s comment 2026-12-04T03:05Z |
| The bench was live and had provisioned two confirmed accounts by 2026-11-23; the first formal A7 human walk is founder dogfood on 2026-12-04 | `docs/MVP-V0.1.md` §0 (23 November 2026 note); `docs/evidence/a7-first-human.md` §7 |

## 5. Analysis

### 5.1 The threshold point: “Odile” is not a legal person

A contract needs two parties with legal personality. A company is a separate legal person. A natural person is a legal person. A **trading name** is neither. A sole proprietorship has no separate legal personality: in the eyes of the law, the business and its owner are the same person, and contracts are entered into by the sole proprietor personally [S4][S5]. A business registration certificate does not create a legal person; it registers a business for tax and regulatory purposes [S1][S2][S4].

The current Terms clause does not name a party:

> “Odile operates the service at odile.fyi. In these terms, ‘Odile’, ‘we’, ‘us’ and ‘our’ mean the operator of that service. ‘You’ means the person who creates the account. Odile is operated from Hong Kong.” (`web/terms.html` cl. 1.1.)

“The operator of that service” is a description, not an identity. A court may be able to infer who operates the service from the facts, but a consumer, a payment processor or a regulator should not have to. The same defect is in the Privacy notice:

> “The controller is Odile, operated from Hong Kong.” (`web/privacy.html`.)

GDPR Art 13(1)(a) requires the identity and contact details of the controller; Art 4(7) defines a controller as a natural or legal person, public authority, agency or other body [S23]. A trading name is not enough. The PDPO’s DPP5 openness principle requires the data user to make its policies and practices known; the data user must be identifiable [S22].

**The answer is not necessarily a company.** It is a **named legal person**. Savio is a natural person. Naming him personally is legally sufficient for a sole trader; it is not an “entity” in the sense he wants to avoid. This is the pivot of the whole memo: there is no route in which “Odile” contracts and nobody is named. The choice is **Savio personally** or **a company** — now, or later.

### 5.2 The routes, and how they map to A/B/C/D

| Label | Route | What it is | Card requirement |
|---|---|---|---|
| **A** | Hong Kong limited company now | Incorporate a Hong Kong private company limited by shares; the company contracts; limited liability | (b) |
| **B** | Existing entity | Use an existing company, wherever incorporated; none is known in the repository | — |
| **C** | Defer to a Canadian entity; keep the alpha free | No company now; Savio contracts personally as “Savio trading as Odile”; incorporate in Canada on return; payments wait | (c) |
| **D** | Sole trader now | Register a Hong Kong sole proprietorship; Savio contracts personally; Stripe Hong Kong; payments can start | (a) |

C and D use the **same legal person**: Savio. The difference is registration, Stripe and tax, not legal personality. A sole trader is not an entity; it is the individual. This is why D can honour the words “no entity until late 2027” while still giving Stripe and a consumer a legal person to deal with.

### 5.3 Route A — incorporate a Hong Kong limited company now

**What it is.** A private company limited by shares incorporated under the Companies Ordinance (Cap. 622). The company is a separate legal person; the shareholder’s liability is limited to the shares (subject to the usual exceptions for fraud, misfeasance and statutory liability) [S4][S6].

**What it takes.**

- At least one director who is a natural person; a non-Hong Kong resident can be a director [S8].
- A company secretary: an individual who ordinarily resides in Hong Kong, or a body corporate with its registered office or a place of business in Hong Kong; a sole director cannot also be the secretary (s.475(2)) [S6][S8].
- A registered office in Hong Kong (s.658) [S6].
- Form NNC1, articles of association and Form IRBR1, filed with the Companies Registry; business registration is applied for at the same time [S6][S9].
- Government fees: HK$1,545 for electronic incorporation plus HK$2,350 for a one-year business registration certificate (HK$2,200 fee + HK$150 levy) = **HK$3,895**; paper filing is HK$1,720 plus the same BR total [S3][S9].
- A company secretary/registered-office package is an additional market cost: about HK$2,000–5,000/year for the secretary and HK$1,000–3,000/year for the address [S51][S52]. A small company’s all-in annual compliance (secretary, address, accounting, audit and tax filing, BR) is commonly quoted at **HK$7,000–18,000/year** [S51], or about **HK$12,650** at one provider’s published prices [S52].

**Annual obligations.**

- Annual return (Form NAR1) within **42 days after the anniversary of incorporation**; HK$105 on time; late fees rise to HK$870–3,480 [S7][S9].
- Audit of the financial statements every year; only a company formally declared dormant under s.447 is exempt [S10].
- Profits tax return (BIR51); the first return is generally issued about **18 months after incorporation**, and a first-time recipient may file within **3 months** of issue [S16].
- Business registration renewal every year; a one-year certificate from 1 April 2026 costs HK$2,350 [S3][S53].
- Profits tax at 8.25% on the first HK$2m and 16.5% thereafter [S12].
- Company secretary, registered office, significant controllers register and statutory records.

**Stripe.** A Hong Kong company can open a Stripe Hong Kong account; Stripe supports Hong Kong [S44]. The merchant country is fixed when a live service is activated; a later move to a Canadian company needs a new Stripe account [S43][S46]. The standard Hong Kong card rate is 3.4% + HK$2.35 for domestic cards, +0.5% for international cards, +2% for currency conversion [S47].

**Governing law and forum.** Hong Kong law and the courts of Hong Kong, with a consumer home-court carve-out. The company is incorporated in Hong Kong; Hong Kong law is the natural choice. A consumer’s mandatory home-law protections remain under Rome I Art 6 [S26].

**Consumer-law exposure.** The company is the trader; its assets are at risk, not Savio’s (subject to directors’ statutory liability and fraud). The same Hong Kong, EU/UK, Canadian and US consumer rules apply as for D; the difference is the liability shield [S19]–[S21], [S25]–[S28], [S35]–[S37].

**Reversibility.** A Hong Kong company can be wound up under the Companies Ordinance (Cap. 622) [S6], or kept as a subsidiary when a Canadian company is formed. Contracts can be novated to the Canadian company; customers must be told; Stripe needs a new account if the legal entity/tax ID changes [S43][S46]. Winding up and migration cost money and time; this is not a one-commit reversal.

**What it does to A8/V0.0.5.** Payments can start as soon as the company, its bank account and Stripe are verified — realistically **1–2 weeks** after the decision, assuming the company secretary and bank are ready. The certificate itself can be issued within about an hour online [S56]. A8 does not have to slip for lack of an entity.

**Does it honour “no entity until late 2027”?** No. It is an entity now. If Savio wants a company, A is the cleanest; if he does not, A is the wrong route.

### 5.4 Route B — use an existing entity

**What it is.** If Savio already owns a company in good standing — in Hong Kong, Canada or elsewhere — that company can be the contracting party, the controller and the Stripe merchant. The repository records none. The Chief of Staff’s comment says none is known. B is therefore conditional: it is the fastest and cheapest route **if** the entity exists, is active, has a bank account and can pass Stripe’s KYC.

**What it takes.**

- A certificate of good standing / status; the constitutional documents; the register of directors and shareholders.
- A board resolution authorising the service and the Terms; an update to the company’s business activities if needed.
- A bank account and Stripe account in the entity’s name; the merchant country is the entity’s country [S43][S44].
- A check that the entity is not dormant, dissolved, in liquidation or struck off; a dormant company may need to be reactivated and may have back filings.
- A check of existing liabilities, contracts and IP; the new service should not drag in old debts.
- The governing law and consumer analysis move to the entity’s jurisdiction. A Canadian entity means Canadian law, PIPEDA/Law 25 and GST/HST; a Hong Kong entity means Hong Kong law and profits tax.

**Risks.** An existing entity can carry old liabilities, tax arrears, dormant-status penalties or a bad Stripe history. Its jurisdiction may not match the “operated from Hong Kong” description. Its directors may not satisfy residency requirements if it is a federal Canadian company and Savio is not yet resident in Canada [S29]. B is only as good as the entity.

**What it does to A8/V0.0.5.** Payments can start as soon as the entity’s bank and Stripe are verified; no incorporation delay. If the entity is not in good standing, B is slower than A.

### 5.5 Route C — defer to a Canadian entity; keep the alpha free

**What it is.** No company now. The free alpha continues. The Terms and Privacy name **Savio personally**, trading as Odile. On his return to Canada in late 2027, he incorporates a Canadian federal or provincial company, and the contracts, customers and data migrate to it. Payments wait until the Canadian entity is ready — unless he uses D as a bridge (C→D).

**Is there a contract now?** Yes. The Terms are accepted at registration. The party is Savio. A sole proprietor may trade under a business name; the name does not create a legal entity [S4][S5]. The contract can say “Savio, an individual trading as Odile”; that is a named natural person, not a brand.

**Is a Hong Kong business registration required now?** The Business Registration Ordinance requires every person carrying on a business in Hong Kong to apply within one month of commencement [S1][S2]. “Business” includes “any form of trade, commerce, craftsmanship, profession, calling or other activity carried on for the purpose of gain (whether through a brick-and-mortar presence or the internet)” [S2]. A free, invitation-only alpha may not be “for the purpose of gain”. On the **permissive** reading (it is not), the business commences at the first paid charge and registration is due within one month of that charge. The **conservative** reading is that an invitation-only alpha run to build a paid service is itself carried on for the purpose of gain: registration is then due within one month of the alpha’s commencement, and failure to register is an offence (fine HK$5,000 and imprisonment for 1 year) [S2]. The earliest live-alpha evidence in the repository is the **2026-11-23** bench measurement — the bench open and two confirmed accounts provisioned (`docs/MVP-V0.1.md` §0) — so on that anchor the conservative deadline is **2026-12-23**. The first formal A7 human walk is later (founder dogfood on 2026-12-04, `docs/evidence/a7-first-human.md` §7), so if the IRD dates commencement from the first external tester the deadline moves later; 23 December is the earliest defensible date and therefore the prudent filing date. The IRD will not register a business that has not commenced, and non-residents must prove actual commencement [S2]. A one-year certificate costs HK$2,350 [S3]. A business registration is not an entity: it registers the business for tax and regulatory purposes and creates no legal person [S1][S4].

**Liability.** Unlimited personal liability. The free alpha’s monetary exposure is small, but a tester could claim data loss, misrepresentation or breach; the Terms’ cap (HK$1,000 for the free alpha in the draft) limits contract claims, not tort or statutory claims, and must be reasonable under Cap. 71 [S19]. The cap does not protect Savio’s personal assets if a court finds a claim outside the contract.

**Tax.** If the business is carried on in Hong Kong, profits tax is 7.5% on the first HK$2m and 15% thereafter [S12][S13]. A sole proprietor reports profits in Part 5 of the BIR60 [S18]. The first BIR60 is normally issued about 18 months after commencement if the IRD does not issue one annually; a sole proprietor has 3 months from issue (plus 1 month for e-filing) [S14]–[S18]. Records must be kept for 7 years [S11][S18]. There is no statutory audit requirement for a sole proprietorship, but annual accounts are required [S18].

If Savio is a Canadian tax resident while travelling, Canada may tax his worldwide income; a foreign tax credit may relieve double tax. That is a tax-adviser question, not answered here.

**Privacy.** The controller is Savio personally; the Privacy notice must name him and a contact address [S23]. If EU/UK data subjects are offered the service, an Article 27 representative is still required; the entity choice does not remove that duty [S23][S24]. The PDPO data user is Savio [S22].

**Stripe.** None while the alpha is free. If payments start before the Canadian entity, C must become C→D.

**Governing law and forum.** Hong Kong law and the courts of Hong Kong, with a consumer home-court carve-out. If Savio is in fact carrying on business in Canada, a Canadian court may apply mandatory consumer protections; the carve-out preserves them [S26].

**Consumer-law exposure.** The same consumer statutes apply, but against Savio personally. The pre-contract information must include the trader’s name and address: EU CRD Art 6(1)(b)–(c) [S25]; UK CPRs reg. 13 [S27]; Ontario CPA reg. 32 [S36]; Quebec CPA s.54.4 [S37]. “Odile, operated from Hong Kong” does not satisfy any of them.

**Reversibility.** Easy to stop; hard to migrate cleanly. When the Canadian company is formed, the contracts with testers are with Savio personally. The company can assume them by novation or assignment, but customers must be told, the Terms and Privacy must change, and any Stripe account must move (if D was used). The draft Terms §13.3 already lets Odile “assign these terms to an affiliate or to a successor of the service”; that covers a migration if the new company is an affiliate or successor, but it does not remove the need for customer notice and a Privacy/CLAIMS update. If the new company is not an affiliate or successor, add an express novation or assignment right before relying on it.

**What it does to A8/V0.0.5.** Payments wait until the Canadian entity is ready. If the alpha stays free, A8/V0.0.5 slip past late 2027; if the business needs revenue earlier, C must become C→D.

**Does it honour “no entity until late 2027”?** Yes, if “entity” means a company. No company is formed. It still names Savio personally, which is unavoidable: a contract needs a person.

### 5.6 Route D — contract personally as a sole trader now

**What it is.** Savio registers a Hong Kong sole proprietorship, contracts personally as “Savio trading as Odile”, and opens a Stripe Hong Kong account as an individual. Payments can start before any company exists.

**What it takes.**

- Apply for business registration within **one month of commencement** [S1][S2]. On the conservative reading, the alpha commenced with the live bench (2026-11-23), so a D started now must file by **2026-12-23**; the certificate is issued within about 30 minutes in person, or 2 working days online [S2].
- Fee: HK$2,350 for a one-year certificate (HK$2,200 fee + HK$150 levy) from 1 April 2026 [S3].
- A business address in Hong Kong; a virtual office is commonly used if Savio has no premises. A post-office box is not a service address for consumer-law purposes (EU CRD Art 6(1)(c); Ontario CPA reg. 32; Quebec CPA s.54.4) [S25][S36][S37].
- A bank account for Stripe payouts; Stripe KYC as an individual/sole proprietor [S43].
- Records for 7 years; annual accounts; BIR60 Part 5 [S11][S18].

**Liability.** Unlimited personal liability. The sole proprietor is personally liable for all business debts and obligations [S4][S5]. A contractual liability cap can limit contract claims, but it does not bind tort claims or statutory liabilities, and it must be reasonable in a consumer contract under Cap. 71 [S19]. Once money changes hands, the exposure is real.

**Tax.** Profits tax at 7.5% on the first HK$2m and 15% thereafter [S12][S13]. BIR60 Part 5; first BIR60 normally about 18 months after commencement; 3 months to file; records 7 years; no statutory audit [S14]–[S18]. If Savio becomes a Canadian tax resident, Canadian tax may also apply.

**Stripe.** Stripe Hong Kong supports an individual/sole proprietor account; the country is Hong Kong; the standard card rate is 3.4% + HK$2.35 domestic, +0.5% international, +2% conversion [S43][S44][S47][S57]. The merchant country is fixed at activation; a later company needs a new account [S43][S46].

**Governing law and forum.** Hong Kong law and the courts of Hong Kong, with a consumer home-court carve-out.

**Consumer-law exposure.** The same statutes; the trader is Savio personally. The Terms must give his name and business address; a trading name alone fails the pre-contract information rules [S25][S27][S36][S37].

**Reversibility.** Easy to cease the business; hard to migrate. When the Canadian (or Hong Kong) company is formed, the contracts, customers, subscriptions and card mandates must move. Stripe’s self-serve data copy moves customers and cards, but **not** subscriptions, plans, invoices or coupons; subscriptions must be recreated, and a new legal entity/tax ID needs a separate Stripe account [S45][S46]. Plan one to two days of engineering/ops plus customer notices, and keep the old account open for refunds and disputes.

**What it does to A8/V0.0.5.** Payments can start as soon as the business registration, bank and Stripe are verified — the fastest route to revenue without a company. A8 does not slip for lack of an entity.

**Does it honour “no entity until late 2027”?** Yes, in the sense that no company is formed. It does create a business registration, tax filings and personal liability. If Savio means “no legal formality at all”, D does not honour that.

### 5.7 Comparison table

| | **A — Hong Kong company now** | **B — existing entity** | **C — defer to Canadian entity; alpha free** | **D — sole trader now** |
|---|---|---|---|---|
| **Liability** | Limited to company assets; directors’ statutory duties and fraud exceptions | Limited to the entity’s assets, subject to its history | **Unlimited personal**; free alpha exposure small | **Unlimited personal**; exposure real once paid |
| **Setup cost** | HK$3,895 government (HK$1,545 CR + HK$2,350 BR) + secretary/address package | Depends on entity; usually no new incorporation | Nil now on the permissive reading; HK$2,350 if the conservative BR reading applies (file by 2026-12-23); Canadian entity later: CAD 200 federal or CAD 300 Ontario + bank/Stripe | HK$2,350 BR; optional virtual office; bank/Stripe |
| **Annual cost** | ~HK$7,000–18,000 (secretary, address, audit, tax, BR) [S51]; ~HK$12,650 at one provider [S52] | Entity’s existing filings; plus the new service’s accounting | HK$2,350/year while the alpha runs if the conservative BR reading applies; nil on the permissive reading; Canadian entity later ~CAD 3,000–8,000 (accounting, T2, annual return, GST/HST; indicative) | ~HK$5,000–10,000 (BR renewal, accounting/tax; no audit; indicative) |
| **Time to stand up** | Certificate in ~1 hour online [S56]; full setup 1–2 weeks (secretary, bank, Stripe) | As fast as the entity’s bank/Stripe verification | No setup now; Canadian entity days–weeks on return | BR in 30 minutes in person / 2 working days online; bank/Stripe 1–3 weeks |
| **Stripe merchant country** | Hong Kong | Entity’s country | Canada (when the entity is formed); none until then | Hong Kong |
| **Governing law / forum** | Hong Kong law / Hong Kong courts; consumer carve-out | Entity’s jurisdiction; may move the analysis | Hong Kong law now; Canadian law after the entity; consumer carve-out | Hong Kong law / Hong Kong courts; consumer carve-out |
| **Consumer-law exposure** | Company assets; same statutes | Entity’s assets; same statutes | **Savio personally**; same statutes | **Savio personally**; same statutes |
| **Reversibility** | Wind up or keep as subsidiary; novate contracts; new Stripe account on entity change | Depends on entity; can sell/wind up | Easy to stop; novation/assignment to the Canadian company; customer notices | Easy to cease; Stripe migration + contract novation |
| **A8 / V0.0.5** | Payments can start in 1–2 weeks; no slip for lack of entity | Payments can start when the entity is verified | Payments wait until the Canadian entity; V0.0.5 slips to late 2027/2028 | Payments can start; fastest route to revenue |

### 5.8 The exact Terms and Privacy sentences

The exact sentence depends on the legal person, not on the brand. The table gives the publishable form for each route. Brackets name exactly one fact and its source; no bracket is a generic “entity” placeholder.

| Route | Terms cl. 1.1 — contracting party | Privacy §1 — controller | Governing law / forum |
|---|---|---|---|
| **A — Hong Kong company** | “Odile is the trading name of [company name], a company incorporated in Hong Kong with its registered office at [registered address], Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.” | “The controller is [company name], [registered address], Hong Kong.” | Hong Kong law and courts; consumer home-court carve-out |
| **B — existing entity** | “Odile is the trading name of [existing entity’s legal name], a company incorporated in [jurisdiction] with its registered office at [registered address] (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.” | “The controller is [existing entity’s legal name], [registered address], [jurisdiction].” | The entity’s law and courts; consumer home-court carve-out |
| **C — defer; alpha free** | “Odile is the trading name of [Savio’s full legal name], an individual of [Hong Kong business address], Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.” | “The controller is [Savio’s full legal name], of [Hong Kong business address], Hong Kong, trading as Odile.” | Hong Kong law and courts; consumer home-court carve-out |
| **D — sole trader now** | “Odile is the trading name of [Savio’s full legal name], an individual trading as Odile under Hong Kong Business Registration No. [business registration number], with a business address at [Hong Kong business address], Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.” | “The controller is [Savio’s full legal name], trading as Odile, Business Registration No. [business registration number], [Hong Kong business address], Hong Kong.” | Hong Kong law and courts; consumer home-court carve-out |
| **C→Canada** | “Odile is the trading name of [company name], a company incorporated in [Ontario, Canada] with its registered office at [registered address] (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.” | “The controller is [company name], [registered address], Canada.” | The law of the province of incorporation and its courts; consumer home-court carve-out |

**The fields, named.**

| Field | Exactly what goes in it | Source |
|---|---|---|
| `[company name]` | The exact name on the certificate of incorporation, **including its legal ending** (“Limited” or “Ltd.” in Hong Kong; “Inc.” or “Corp.” in Canada); never add a suffix after the bracket | Certificate of Incorporation |
| `[registered address]` | The registered office address shown on the certificate / NAR1 | Certificate of Incorporation; Companies Registry |
| `[existing entity’s legal name]` | The exact name on the entity’s certificate of incorporation / status | Certificate of incorporation / good-standing certificate |
| `[Savio’s full legal name]` | The name on Savio’s passport or Hong Kong identity card; not a nickname or a handle | Passport / HKID |
| `[Hong Kong business address]` | The address at which Odile can be served and at which consumer pre-contract information can be given; not a post-office box | Lease / virtual-office agreement |
| `[business registration number]` | The number on the Business Registration Certificate | Business Registration Certificate |
| `[Ontario, Canada]` | The province of incorporation; substitute the actual province | Certificate of Incorporation |

**The sentence as it reads with the facts in the repo.** If “Savio” is the name he uses and Hong Kong is the service address, the C sentence is:

> “Odile is the trading name of Savio, an individual of Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”

> “The controller is Savio, of Hong Kong, trading as Odile.”

That form has **no brackets** and names a natural person. If Savio’s passport name or service address is different, substitute the exact field from the table; the sentence remains a named-person sentence. This is the form to publish if Savio confirms “Savio” and Hong Kong are correct. The bracketed form above is the form to fill if they are not.

**The current text and the replacement.** The test bench’s Terms cl. 1.1 and Privacy §1 must be replaced, not supplemented. The current sentences “Odile is operated from Hong Kong” and “The controller is Odile, operated from Hong Kong” are trading descriptions, not parties. They can stay as a description of where the service is operated, but not as the definition of the contracting party or the controller.

**The claims deck.** The Privacy page is sentence-mapped to `docs/CLAIMS.md`: every prose sentence on the page must appear in the deck, or the page fails `tests/test_claims.py::PrivacyTests`. The Product Lead owns `docs/CLAIMS.md`. The controller sentence in the deck (“The controller is Odile, operated from Hong Kong.”) must be replaced with the route’s sentence and the deck’s version moved **before** the page is applied. The Terms page is not sentence-mapped, but it is scanned by the claims lint; the new sentence must pass `python3 tools/claims_lint.py --root .`.

**What “publishable” means here.** The recommended route’s sentence is publishable once `[Savio’s full legal name]` and `[Hong Kong business address]` are filled. Both are named in the table above; neither is a generic entity placeholder. If either is unknown, the sentence is not publishable and the page should stay on the test bench. The same rule applies to the company name and registered address under A or C→Canada.

### 5.9 Consumer-law exposure, by route

| Regime | When it applies | What it requires | A / B | C / D |
|---|---|---|---|---|
| **Hong Kong Cap. 71, Cap. 457, Cap. 362** | A Hong Kong trader selling services | Reasonableness of exemption clauses; implied reasonable care and skill; no false trade description | Company assets; directors’ statutory liability | Savio personally |
| **EU CRD 2011/83/EU; Rome I Art 6** | Distance contracts with EU consumers at V0.0.5 | Trader name and geographical address; 14-day withdrawal; refund; mandatory home-law protections | Company assets | Savio personally |
| **UK CPRs 2013; Consumer Rights Act 2015** | Contracts with UK consumers | Pre-contract information; cancellation; statutory remedies | Company assets | Savio personally |
| **Ontario CPA 2002; O. Reg. 17/05** | Internet agreements with Ontario consumers over CAD 50 | Supplier name, business name, address and contacts; disclosure; copy within 15 days; cancellation rights | Company assets | Savio personally |
| **Quebec CPA** | Distance contracts with Quebec consumers | Merchant name, address, contacts; written contract; cancellation/chargeback rules | Company assets | Savio personally |
| **PIPEDA / Quebec Law 25** | Canadian personal information in commercial activity | Consent, openness, access/correction, safeguards, breach; Quebec privacy policy and transfer rules | Company as controller | Savio as controller |
| **CASL** | Commercial electronic messages to Canada | Consent, sender identification, unsubscribe | Company | Savio |
| **US FTC Act §5; ROSCA/state ARLs** | US customers; auto-renewing subscriptions at V0.0.5 | No deceptive acts; clear negative-option disclosure, consent and cancellation | Company assets | Savio personally |
| **GDPR / UK GDPR** | EU/UK data subjects offered the service | Controller identity; Art 13 notice; Art 27 representative; lawful transfer mechanism | Company as controller | Savio as controller |
| **PDPO** | Hong Kong data subjects | DPP1(3), DPP5, access/correction | Company as data user | Savio as data user |

**The common thread.** Every regime requires the trader or controller to be identifiable. A company gives a liability shield; a sole trader does not. A trading name gives neither. The choice of route changes who is sued and who is the controller, not whether the consumer or data-protection duties apply.

### 5.10 Tax, Stripe and the cost of changing entity later

**Tax in one table.**

| Route | Direct tax | Filing | Audit |
|---|---|---|---|
| **A — Hong Kong company** | Profits tax 8.25% first HK$2m / 16.5% thereafter [S12] | BIR51; first return ~18 months after incorporation; 3 months to file [S16] | Annual audit required unless dormant [S10] |
| **B — existing entity** | The entity’s tax | The entity’s filings | The entity’s rules |
| **C — Savio personally (free alpha)** | Hong Kong profits tax if carried on in HK: 7.5% first HK$2m / 15% thereafter [S12][S13]; Canadian tax if Canadian resident | BIR60 Part 5; first BIR60 ~18 months after commencement; 3 months [S14]–[S18] | No statutory audit; accounts required [S18] |
| **D — Hong Kong sole trader** | Same as C | Same as C | No statutory audit [S18] |
| **C→Canada** | Canadian federal/provincial corporate tax; GST/HST if over CAD 30,000 [S33] | T2 within 6 months of year-end [S32]; federal annual return CAD 12 within 60 days [S31]; Ontario annual return CAD 0 | No statutory audit for a private company unless the shareholders/articles require one; accounting and tax preparation still needed |

**Stripe in one table.**

| Route | Merchant country | Account type | Later change |
|---|---|---|---|
| **A** | Hong Kong [S44] | Company | A new legal entity/tax ID needs a separate account; copy customers/cards, recreate subscriptions [S45][S46] |
| **B** | Entity’s country | Company | Same |
| **C** | None until the Canadian entity | — | Canada account at incorporation |
| **D** | Hong Kong [S44] | Individual/sole proprietor | A company (HK or Canada) needs a new account; copy customers/cards, recreate subscriptions [S45][S46] |

**What a later entity change costs.** Stripe’s country is fixed at activation: “After activating a Stripe service on a live account, you can’t change the business origin country. To use a different supported country as your primary business location, create a new account.” [S43] A new legal entity or tax ID also needs a separate account: “You can only associate each account with the tax ID and legal entity of one business” [S46]. The self-serve data copy moves customers and saved cards (usually within 72 hours; customer IDs stay the same, payment-method IDs change), but **not** subscriptions, plans, invoices, coupons, charges or disputes [S45]. Subscriptions must be recreated with the same billing dates; the app must switch to the new account’s keys, webhooks and price IDs; the old account stays open for refunds and disputes [S45]. Add customer notices, Terms/Privacy/CLAIMS updates, contract novation and DPA novation. Plan **one to two days of engineering/ops plus customer communications**, and a careful billing-date cutover to avoid double charges or missed renewals. This is the price of starting under D and moving later.

**If D→A (Hong Kong sole trader to Hong Kong company).** Same country, but a new legal entity/tax ID still needs a separate Stripe account under Stripe’s multiple-account rule [S46]. The move is cheaper than D→Canada only in tax/legal advice; the Stripe migration is the same shape. Do not assume a same-country “business type” edit will preserve the account; confirm with Stripe before relying on it.

### 5.11 What each route does to A8/V0.0.5

- **A:** payments can start in 1–2 weeks; A8 does not slip for lack of an entity. The cost is a Hong Kong company to manage from Canada.
- **B:** payments can start when the existing entity is verified; fastest if the entity is clean.
- **C:** payments wait until the Canadian entity; A8/V0.0.5 slip to late 2027/2028. If the alpha stays free, the product can continue; revenue waits. On the conservative business-registration reading, the HK$2,350 registration is filed by **2026-12-23**.
- **D:** payments can start; fastest route to revenue without a company. The cost is unlimited personal liability and a later migration.
- **C→D:** payments start under D; the Canadian entity follows on return. This is the only route that both keeps “no company until late 2027” and lets A8 pay before then.

### 5.12 Dated obligations

The dates below use **assumed anchor dates** so the card can carry a calendar. If an anchor moves, every date keyed to it moves with it. The trigger is stated so the date can be recomputed.

**Anchor dates used:** alpha.0 live on the bench **2026-11-23** (`docs/MVP-V0.1.md` §0: two confirmed accounts provisioned); D/A business commencement or incorporation **2027-01-11** (the start of the old A8 window, used only as an illustration); C Canadian incorporation **2027-10-01** (to be ready before “late 2027”). These are not decisions; they are the dates a plan would use.

| Date | Obligation | Route | Trigger / source |
|---|---|---|---|
| **2026-12-16** | Savio answers the entity question on `t_36aa3431` (`A`, `B`, `C` or `C→D`) — the date that leaves a week to file the business registration before the conservative deadline below. (The earlier draft used 2026-12-31, which falls after that deadline.) | All | Decision date; drives every date below. |
| **2026-12-23** | Business registration application due on the **conservative** reading that the free invitation alpha is carried on for gain in Hong Kong (one month after the 2026-11-23 live-bench anchor); failure is an offence. | C / D | Cap. 310 s.5(2); IRD [S1][S2]. |
| **2027-01-11** | If D or A starts: first paid charge / incorporation; Stripe live account country locks at activation. | D / A | Stripe country lock is permanent after activation [S43]. |
| **2027-02-11** | Business registration application due on the **permissive** reading (no gain before the first paid charge; one month after an assumed 2027-01-11 first charge). | D | Cap. 310 s.5(2); IRD [S1][S2]. |
| **2027-05-03** | BIR60 for 2026/27 issued (first working day of May). | C / D | IRD [S14]. |
| **2027-08-03** | Sole proprietor BIR60 filing deadline (3 months from issue), if the return is issued in May 2027. | C / D | IRD [S14][S15]. |
| **2027-09-03** | Extended deadline if the BIR60 is filed electronically (+1 month). | C / D | IRD [S14]. |
| **2027-10-01** | Canadian entity incorporation target (if C). | C | Assumed anchor; not a statutory date. |
| **2027-12-22** | Renew the one-year business registration certificate filed on the conservative reading (2026-12-23) **by its expiry date**; diary the reminder for 2027-11-22 (30 days before). | C / D | Certificate from 2026-12-23; IRD renewal [S3][S53]. |
| **2028-01-10** | Renew the one-year business registration certificate issued from 2027-01-11 **by its expiry date**; diary the reminder for 2027-12-11 (30 days before). | D / A | Certificate from 2027-01-11; IRD renewal [S3][S53]. |
| **2028-01-11** | First anniversary of D/A; no annual return for a sole proprietorship. | D | — |
| **2028-02-22** | First annual return (NAR1) due for a Hong Kong company incorporated on 2027-01-11 (42 days after the first anniversary); HK$105. | A | Cap. 622 s.662; CR [S6][S7][S9]. |
| **2028-06-30** | T2 corporate return due for a Canadian company with a 31 December 2027 year-end (6 months). | C→Canada | CRA [S32]. |
| **2028-06-30** | Ontario annual return due for an Ontario company with a 31 December 2027 year-end (6 months; CAD 0). | C→Canada | Ontario, *Corporations Information Act* annual return notice [S55]. |
| **2028-07-11** | First Hong Kong profits tax return (BIR51) expected about 18 months after incorporation; file within 3 months. | A | IRD [S16]. |
| **2028-07-11** | First BIR60 expected about 18 months after commencement if the IRD has not issued one annually; file within 3 months. | C / D | IRD PAM 56 [S18]. |
| **2028-10-11** | First BIR51 filing deadline (3 months from issue), if issued on 2028-07-11. | A | IRD [S16]. |
| **2028-10-11** | First BIR60 filing deadline (3 months from issue), if issued on 2028-07-11. | C / D | IRD [S18]. |
| **2028-11-30** | First federal annual return due for a Canadian federal company incorporated on 2027-10-01 (60 days after the first anniversary); CAD 12. | C→Canada | Corporations Canada [S31]. |
| **On the demand note** | Profits tax / provisional profits tax payment for C/D; pay by the date shown. | C / D | IRD [S17][S18]. |
| **When CAD 30,000 is exceeded** | GST/HST registration (Canada) — in a single quarter or over four consecutive quarters. | C→Canada | CRA [S33]. |
| **Every 12 months** | Review the Terms, Privacy notice, adequacy (Canada/UK), AI Act guidance, FTC negative-option rule and CCPA thresholds. Next review: **2027-12-02**. | All | Prior memo §5.6; this memo. |
| **30 days after account deletion** | Delete the encrypted backup. | All | `docs/legal/2026-12-02-terms-and-privacy.md` §5.6. |
| **Within 72 hours** | GDPR Art 33 regulator notification after a personal-data breach. | All | GDPR Art 33 [S23]. |
| **As soon as feasible** | PIPEDA breach report to the OPC and individual notice where real risk of significant harm. | All | PIPEDA s.10.1 [S34]. |
| **7 years** | Keep accounting records (Hong Kong). | A / C / D | IRO s.51C [S11]; IRD [S18]. |
| **6 years** | Keep tax records (Canada). | C→Canada | CRA [S58]. |

**The Stripe lock is a date, not a renewal.** The merchant country is fixed on the date the live account is activated [S43]. There is no annual renewal. If the entity changes later, the date of the new Stripe account is the new lock; the old account stays open for refunds and disputes [S45].

## 6. Risk

### 6.1 Rating by route

| Route | Risk | Driver |
|---|---|---|
| **A — Hong Kong company now** | **Low legal / medium commercial** | The legal person is clean; the cost is annual audit/secretary/tax and a Hong Kong company managed from Canada. |
| **B — existing entity** | **Low if clean; high if not** | Old liabilities, dormant status, tax arrears or a bad Stripe history travel with the entity. |
| **C — defer; alpha free; name Savio personally** | **Medium-high until the business registration is filed (conservative reading); medium after** | A named natural person makes the contract enforceable and the controller identifiable; unlimited personal liability, but the free alpha’s exposure is small. If the sentence is applied, the entity item drops from **high** to **medium**. The conservative business-registration reading adds a **2026-12-23** filing deadline and an offence on failure (fine HK$5,000 and 1 year) [S2]; filing removes it. |
| **C with the current “Odile, operated from Hong Kong” text** | **High** | No contracting party and no identifiable controller; a consumer, Stripe or regulator cannot enforce or verify. |
| **D — sole trader now** | **Medium-high** | Unlimited personal liability once money flows; tax filings; Stripe migration later; but lawful and the fastest route to payments. |
| **C→D** | **Medium-high during D; medium after the Canadian entity** | The D risks apply until the migration; the migration adds billing/customer-notice risk. |

### 6.2 Overall

**Overall: MEDIUM-HIGH on the recommended C/C→D route until the business registration is filed by 2026-12-23 (conservative reading) and the C/C→D sentence is applied; MEDIUM after the filing; HIGH if the current “Odile, operated from Hong Kong” is left as the public-alpha or payment text.**

The drivers, in order:

1. **No legal person.** The current Terms and Privacy name a brand, not a party. **High.**
2. **Unlimited personal liability under C/D.** Once money changes hands, Savio’s personal assets are exposed; a contract cap does not bind tort or statutory claims. **Medium-high for D; medium for the free alpha under C.**
3. **Controller identity and the EU/UK representative.** A natural person can be a controller, but the notice must name him; an Article 27 representative is still required if EU/UK data subjects are offered the service. **High if EU/UK testers are invited.**
4. **Stripe migration.** A later entity change needs a new account, customer/card copy and recreated subscriptions; billing errors and customer confusion are real. **Medium.**
5. **Tax residence, place of business and business registration.** “Operated from Hong Kong” is unproved; a Canadian tax residency or a non-Hong Kong place of business changes the registration, tax and governing-law analysis. On the conservative reading, the free alpha is carried on for gain in Hong Kong from the live bench (2026-11-23), so the business registration is due by **2026-12-23**; failure to register is an offence (fine HK$5,000 and imprisonment for 1 year) [S2]. **Medium-high until Savio answers and the registration is filed (or counsel confirms the alpha is not a Hong Kong business).**
6. **Hong Kong company annual cost.** Audit, secretary, registered office and BR are real; a dormant company can reduce them, but dormancy has its own rules. **Medium for A.**
7. **The Canadian entity delay.** C pushes A8/V0.0.5 past late 2027; that is a commercial choice, not a legal defect. **Medium.**

**Why not “low”.** The product’s defining promise is a legal statement (“the user is the only keyholder”). If the contract and the notice do not name the person behind the promise, the promise is a marketing sentence, not an enforceable allocation of risk. Naming Savio personally closes that gap; it does not remove the personal-liability or tax consequences.

## 7. Recommendation

### 7.1 The recommendation

**C — defer to the Canadian entity and keep alpha.0 free — is the recommendation.** It honours “no entity until late 2027” in the sense Savio used it: no company, no incorporation and no Stripe merchant record. On the **permissive** reading of “carried on for the purpose of gain”, no business registration is needed while the alpha is free, and registration falls due one month after the first paid charge. On the **conservative** reading — that a free, invitation-only alpha run to build a paid service is itself carried on for gain in Hong Kong — registration is due within one month of the alpha’s commencement; on the 2026-11-23 live-bench anchor, **by 2026-12-23**, and failure to register is an offence (fine HK$5,000 and imprisonment for 1 year) [S2]. Because the one-year certificate costs HK$2,350 [S3], **file the business registration by 2026-12-23** unless the place-of-business analysis says the alpha is not carried on in Hong Kong. A business registration is not an entity and does not break “no entity until late 2027”. The cost is that payments wait until the Canadian entity is ready; A8/V0.0.5 slip to late 2027/2028. The benefit is that the free alpha’s legal exposure is small, and the Canadian entity is formed where Savio will actually be.

**If A8/V0.0.5 cannot slip, the named re-cut is C→D:** register a Hong Kong sole proprietorship at the first paid charge, contract personally as Savio trading as Odile, open a Stripe Hong Kong account as an individual, and migrate to the Canadian entity on return. D is not an entity; it is Savio personally. It is the only route that both keeps “no company until late 2027” and lets payments start before then.

**Do not publish “Odile, operated from Hong Kong” as the contracting party or the controller under either route.** It is a trading description, not a legal person. The exact sentences are in §7.2 (C) and §7.3 (D).

**If Savio wants a company now, choose A; if he already has a clean entity, choose B.** A is the cleanest company route; B is the fastest only if the entity exists and is in good standing.

### 7.2 The exact words for the recommended route (C)

**Terms cl. 1.1 — contracting party (publishable form; no brackets):**

> “Odile is the trading name of Savio, an individual of Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”

**Privacy §1 — controller (publishable form; no brackets):**

> “The controller is Savio, of Hong Kong, trading as Odile.”

**If the passport name or service address is different**, use the bracketed form:

> “Odile is the trading name of [Savio’s full legal name], an individual of [Hong Kong business address], Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”

> “The controller is [Savio’s full legal name], of [Hong Kong business address], Hong Kong, trading as Odile.”

**If the controller sentence is repeated in Privacy §8**, use the same sentence, not a paraphrase.

**Contact.** The controller sentence identifies the person; keep the existing “Our privacy contact is help@odile.fyi.” line, which supplies the contact details GDPR Art 13(1)(a) requires.

**Fields.** The no-bracket form is publishable if “Savio” is the name he uses and Hong Kong is the service address. If his passport name or service address differs, use the bracketed form: `[Savio’s full legal name]` is the name on his passport or Hong Kong identity card; `[Hong Kong business address]` is the address at which Odile can be served and at which consumer pre-contract information can be given (not a post-office box). Both are named in §5.8.

**Governing law.** Hong Kong law and the courts of Hong Kong, with the consumer home-court carve-out. The existing governing-law clause (draft §12) already chooses Hong Kong law; keep it. Savio must approve the choice under the authority matrix.

**Claims deck.** The Product Lead replaces “The controller is Odile, operated from Hong Kong.” in `docs/CLAIMS.md` §1 *Privacy notice* with the sentence above, and moves the deck version, **before** the page is applied. Otherwise `tests/test_claims.py::PrivacyTests` fails.

### 7.3 The exact words for the alternative if payments start first (D)

**Terms cl. 1.1 — contracting party (publishable form; no brackets):**

> “Odile is the trading name of Savio, an individual trading as Odile, of Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”

**Privacy §1 — controller (publishable form; no brackets):**

> “The controller is Savio, trading as Odile, of Hong Kong.”

**If the certificate number or business address is to be stated**, use the bracketed form:

> “Odile is the trading name of [Savio’s full legal name], an individual trading as Odile under Hong Kong Business Registration No. [business registration number], with a business address at [Hong Kong business address], Hong Kong (“Odile”, “we”, “us”, “our”). Odile operates the service at odile.fyi.”

> “The controller is [Savio’s full legal name], trading as Odile, Business Registration No. [business registration number], [Hong Kong business address], Hong Kong.”

**Fields.** The no-bracket form is publishable if “Savio” is the name he uses and Hong Kong is the service address. If the certificate number or business address is to be stated, use the bracketed form: `[business registration number]` is the number on the Business Registration Certificate; the other fields are as in §7.2.

**If D later becomes a Hong Kong company (A)** or a **Canadian company (C→Canada)**, replace the sentence with the company sentence in §5.8, update `docs/CLAIMS.md`, notify customers, novate the contracts, and migrate Stripe. Do not leave the sole-trader sentence on the page after the company starts contracting.

### 7.4 What to do before the first charge

1. **Choose the route** on `t_36aa3431`: C, C→D, A or B.
2. **Fill the sentence fields** — full legal name, service address, and (for D) the business registration number.
3. **Update the Privacy notice and `docs/CLAIMS.md`** with the controller sentence; run the claims tests.
4. **Update the Terms cl. 1.1** with the contracting-party sentence; run the claims lint.
5. **For D:** register the business within one month of commencement — **by 2026-12-23** on the conservative reading — and open the Stripe Hong Kong account as an individual; put the price, renewal, cancellation and refund terms on the page before the first charge [S49][S50].
6. **For C:** file the business registration by **2026-12-23** on the conservative reading (HK$2,350; it is not an entity); no Stripe; keep the alpha free; diary the Canadian incorporation and the migration.
7. **For A:** incorporate, appoint the company secretary and registered office, open the bank and Stripe accounts, and diary the NAR1/audit/BR dates.
8. **Record the choice** in the decision log and on the card so the dates are tracked.

### 7.5 What not to do

- **Do not publish a bracket.** `[Odile’s legal name]`, `[registered address]` or `[company name]` on a live page is not a party.
- **Do not call “Odile” the controller.** A trading name is not a controller.
- **Do not open Stripe before the legal person is settled.** The country lock is permanent, and a new legal entity needs a new account [S43][S46].
- **Do not assume a same-country business-type edit preserves the Stripe account.** A new legal entity/tax ID needs a separate account [S46].
- **Do not use a merchant-of-record as a substitute for a legal person.** A merchant of record can sell to the customer, but Odile still needs a payee person/entity and a contract with the merchant of record. It changes the consumer counterparty; it does not remove the need for a party.
- **Do not describe a sole trader as an “entity”.** It is Savio personally; say so.
- **Do not change the price, the access model or a public claim in this card.** This memo changes none.

## 8. What would change the answer

- **Savio’s actual place of business and tax residence.** If he is carrying on business in Canada, not Hong Kong, the Hong Kong business registration may be refused and the tax analysis moves to Canada. If he is a Canadian tax resident while travelling, Canada may tax worldwide income.
- **An existing entity.** If Savio owns a clean company, B becomes the fastest and cheapest route; if it is dormant or has liabilities, B becomes risky.
- **The Canadian province.** Ontario has no director-residency requirement for a provincial company [S40][S41]; a federal company needs at least one resident Canadian director if it has fewer than four directors [S29]. Quebec adds Law 25, the Quebec CPA and French-language rules [S37][S38].
- **The customer mix.** EU/UK testers trigger GDPR Art 27 and the CRD now; US consumers trigger ROSCA/state ARLs at V0.0.5; California thresholds could trigger CCPA/CPRA.
- **The payment date.** If A8/V0.0.5 can wait, C is clean. If it cannot, C→D is the bridge. If Savio will accept a company, A is faster than C→D and cleaner than D.
- **The price and currency at V0.0.5.** A HKD, USD or CAD price affects the Stripe account, tax registrations and consumer disclosures. No price is current.
- **A change to the access model, the price or a public claim.** An operator key, escrow, Webapp password or standing support key would falsify the privacy rows; the deck and the page must move together.
- **PDPO s.33 commencement.** If the cross-border transfer section is brought into force, the transfer analysis changes; the PCPD’s model clauses are the ready instrument.
- **EU/UK adequacy for Canada.** If Canada’s adequacy is withdrawn or narrowed, SCCs/UK addendum are needed for the Canadian host and HQ.
- **A change in Stripe’s country policy.** If Stripe permits a country change or an entity change without a new account, the migration cost falls. Today the published rule is a new account [S43][S46].
- **A change in the HK/Canada tax treaty or residency rules.** A tax adviser must confirm before the first payment.
- **A regulator complaint, data breach or dispute.** The breach clock, notification wording and evidence retention change.

## 9. Open questions for Savio

Each question has options and a recommendation. The first two are needed before any sentence can be published.

1. **Full legal name and service address for the Terms and Privacy.** What name goes on the contract (the name on your passport/HKID), and what Hong Kong address can be served? **Recommendation:** give both now, even under C; without them the sentence is not publishable.
2. **Are you carrying on business in Hong Kong now, or only when you return to Canada?** **Options:** (a) Hong Kong now; (b) Canada/wherever you are now; (c) not until the paid service. **Recommendation:** answer (a) or (b) explicitly; it decides whether the HK business registration and profits tax apply.
3. **Which Canadian province will you return to?** **Options:** Ontario (used for the cost table), British Columbia, Quebec, another. **Recommendation:** Ontario for a provincial company (no director-residency requirement) or a federal company with you as the resident Canadian director once you return; Quebec only if you will be established there.
4. **Can A8/V0.0.5 wait until late 2027?** **Options:** (a) yes — C; (b) no — C→D. **Recommendation:** C if the free alpha can continue; C→D if the paid alpha must start earlier.
5. **Do you have an existing entity anywhere?** **Options:** (a) none — ignore B; (b) a clean company — B; (c) a dormant/liability-laden company — fix or ignore. **Recommendation:** name it and its jurisdiction if it exists.
6. **Will you accept unlimited personal liability for a paid alpha under D, or do you require a company before the first charge?** **Options:** (a) accept D; (b) company first — A; (c) wait — C. **Recommendation:** accept D only for a small, invitation-only paid alpha with a contractual cap; otherwise A or C.
7. **Any EU/UK testers now?** **Options:** (a) yes — appoint an Article 27 representative and keep the CRD wording; (b) no — defer. **Recommendation:** (a) if any EU/UK tester is invited.
8. **What price and currency at V0.0.5?** **Options:** HKD, USD, CAD. **Recommendation:** decide with the Stripe country; the price is Savio’s, not this memo’s.
9. **Do you want a Hong Kong business registration now, even while free?** **Options:** (a) yes — HK$2,350/year, filed by **2026-12-23** on the conservative reading that a free alpha run to build a paid service is carried on for gain in Hong Kong; (b) only at the first paid charge, on the permissive reading that it is not. **Recommendation:** (a) if the alpha is carried on in Hong Kong — HK$2,350 against a fine of HK$5,000 and up to 1 year’s imprisonment for failure to register [S2][S3]; (b) only if counsel confirms the alpha is not a Hong Kong business. A business registration is not an entity and does not break “no entity until late 2027”.
10. **Do you want outside counsel to sign off the chosen sentence and the HK/Canada tax position?** **Options:** (a) yes — engage HK and/or Canadian counsel (legal spend; Savio approves); (b) no — rely on this research memo with the caveat. **Recommendation:** (a) before the first payment or incorporation; this memo is not a substitute for a licensed lawyer.

---

## Appendix A — the one-page answer

| If Savio wants… | Route | What he gets | What it costs |
|---|---|---|---|
| **No company until late 2027; alpha stays free** | **C** | A named natural person in the Terms/Privacy; no Stripe; no company; payments wait | Personal liability; HK$2,350/year if the conservative business-registration reading applies; no revenue until the Canadian entity |
| **No company, but payments before late 2027** | **C→D** | A Hong Kong sole proprietorship; Stripe Hong Kong; a named natural person; migration later | HK$2,350/year; profits tax; personal liability; Stripe migration |
| **A company now** | **A** | A Hong Kong limited company; limited liability; Stripe Hong Kong; payments can start | HK$3,895 setup; ~HK$7,000–18,000/year; audit/secretary/tax |
| **The fastest route with an existing company** | **B** | An existing entity contracts; no incorporation | Only as good as the entity |
| **A Canadian company on return** | **C** then C→Canada | Canadian limited liability; Canadian law/tax; Stripe Canada | CAD 200–300 setup; annual return/T2/GST-HST; payments wait |

**The one sentence that matters:** “Odile is the trading name of **Savio, an individual**, of Hong Kong” — or the company sentence, if a company is the party. “Odile, operated from Hong Kong” is not a party.

## Appendix B — the decision line

**C** — defer to the Canadian entity and keep alpha.0 free.

**or C→D** — the named re-cut: a Hong Kong sole trader from the first paid charge, then migrate to the Canadian entity on return.

**or A** — incorporate a Hong Kong company now. **or B** — name an existing entity.

---

*Research memo, not legal advice; a licensed lawyer signs before external reliance.*
