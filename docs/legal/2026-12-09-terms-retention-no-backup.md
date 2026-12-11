# The terms' two deleted-account clauses and the no-backup state

**Jurisdiction:** Hong Kong law is the home law, because the terms choose Hong
Kong law and the courts of Hong Kong (`web/terms.html:190`) and Odile is
operated from Hong Kong (`web/terms.html:90`, `:199`). EU/UK GDPR, UK consumer
law and US federal/state exposure are analysed because customers or vendors may
sit there. The incorporation, the contracting entity and the customer mix are
**open questions** until Savio answers card `t_36aa3431`; they are not assumed
silently.

**Question.** Do the two deleted-account clauses in `web/terms.html` promise a
backup that a `no_backup` delete never had, and what exact words make them true
without moving any other terms wording?

**Prepared by:** General Counsel (research memo), 9 December 2026. **Card:**
`t_2abed10a`, the General Counsel follow-up named by ODL-1036 (`t_d0813734`).
**Status:** draft for the Designer's `Brand: pass`, the verifier and Savio's
approval before the changed page is deployed; not signed.

---

## 1. Question

`web/terms.html` carries the retention rule twice, at `:100` (The end of the
alpha) and `:132` (Suspension, deletion and ending the agreement), and both
statements promise that "the encrypted backup is kept for 30 days, then
deleted". A subscriber can delete an account before the first nightly backup
ever runs — measured on `odl-69f886` (installed 2026-12-07T05:52Z, deleted
2026-12-08T08:30Z, `last_backup_at: null`, the `no_backup` state). In that
state there is no "the encrypted backup" to keep. The question is whether the
two clauses are false, what the law requires, and whether the minimal qualifier
"if there is one" makes them true.

## 2. Facts assumed

These are the facts the memo relies on. Each is taken from the repository, a
card, or the measured bench record — not from memory. If one is wrong, the
analysis changes at the place named.

### 2.1 The machine and the access model

- Odile sells one dedicated AMD SEV-SNP confidential virtual machine per
  person, with a Hermes agent inside it; one machine per person, nothing shared
  (`docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §1 *The machine*).
- The user is the only keyholder. Odile holds no operator key, no escrow and no
  Webapp password; support access is a time-boxed grant the user starts
  (`AGENTS.md`; `docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §1 *Access*). The disk
  is LUKS2; the seal is the key; there is no passphrase to type
  (`web/terms.html:91`; `docs/CLAIMS.md` §1 *Confidential computing*).
- The backup is a nightly restic copy to an off-site Hetzner Storage Box in
  Helsinki, Finland, encrypted on the machine; its key is derived from the
  user's recovery code, and only the user holds that code, except a support
  grant the user makes, which can read the key the machine holds
  (`docs/CLAIMS.md` §1 *Money and place*, *Privacy notice*;
  `docs/product/DECISION-one-recovery-code.md` §5). The existing `/forgot`
  caveat is in the deck row: an operator who keeps a recovery code entered at a
  password reset can derive the backup key (`docs/CLAIMS.md:128`).
- Odile can stop or delete the machine, change DNS and set a boot image:
  availability and impersonation powers, not confidentiality
  (`docs/MVP-V0.1.md` §2; `docs/CLAIMS.md` §3 gap 3).

### 2.2 The measured no-backup delete

- `odl-69f886` was installed at 2026-12-07T05:52Z and deleted at
  2026-12-08T08:30Z; it never had a backup. The bench record is the source:
  `plan.json` action `backup.retain` carries `status: "no_backup"`, `repo:
  null`, `snapshot: null`, `last_backup_at: null`; the destroyed row carries
  `backup: {choice: keep30, days: 30, keep_until: 2027-01-07T08:30:00Z,
  purge_after: 2027-01-07T08:30:00Z, repo: null, snapshot: null}`
  (`docs/product/DECISION-delete-copy-no-backup.md` §"The measured state";
  ODL-1035, card `t_7cdab417`).
- The account page printed the retention sentence on both the delete form and
  the deleted page, before ODL-1036 qualified it (`app.py`'s
  `BACKUP_RETENTION_SENTENCE`; `docs/evidence/a6-retention-no-backup.md` §2).
  Any subscriber can reach that state by deleting before the first nightly run;
  the machine does not require a backup as a precondition of deletion.
- ODL-1036 replaced the row with the qualified form and landed it on the
  account page, `web/privacy.html:241`, `web/faq.html:140`,
  `templates/recovery-kit.md:90`, the deck's §1 and §5, and the first-hour comp.
  It left `web/terms.html` to this card because the terms are a binding
  document (`docs/CLAIMS.md:801`; ODL-1036 handoff, `t_d0813734`).

### 2.3 The two terms clauses and the approved row

The two clauses, verbatim, before this card:

> `web/terms.html:100` — "When an account is deleted, the machine returns to the
> recycle pool and the encrypted backup is kept for 30 days, then deleted.
> Odile can delete the backup; it cannot read it."

> `web/terms.html:132` — "When the account is deleted, the machine returns to
> the recycle pool and the encrypted backup is kept for 30 days, then deleted."

The approved row, verbatim (`docs/CLAIMS.md:128`, `:730`; v3.13a):

> "When your account is deleted, the encrypted backup, if there is one, is kept
> 30 days, then deleted. Odile can delete it, not read it — unless an operator
> keeps a recovery code you entered at a password reset, which derives the
> backup key."

The terms clauses are a paraphrase, not a verbatim deck row: they say "kept for
30 days" and "Odile can delete the backup; it cannot read it", and they do not
carry the `/forgot` caveat. The card's scope is the existence qualifier only;
the confidentiality half is the v3.13 carrier's copy (see §5.5).

### 2.4 The alpha, the entity and the pending v3.13 carrier

- Alpha.0 is a private, invitation-based alpha with no payments; a tester gets
  14 days and a ten-dollar inference key, and a redeemed account runs until the
  holder deletes it or Odile deletes it (`docs/MVP-V0.1.md` §8;
  `docs/CLAIMS.md` v3.12e; `web/terms.html:92-93`).
- The terms are Version 1.0, 2 December 2026 (`web/terms.html:86`). They choose
  Hong Kong law and the courts of Hong Kong (`web/terms.html:190`). The
  contracting entity, its incorporation and the customer mix are open; the human
  card is `t_36aa3431` and the prior memo is
  `docs/legal/2026-12-02-terms-and-privacy.md` §5.7.
- The v3.13 carrier `t_6b4d8cc5` is running. Its copy sheet re-cuts the
  terms' recovery-file sentences and adds the `/forgot` caveat to "Odile can
  delete it, not read it" (`docs/product/DECISION-one-recovery-code.md` §5;
  `docs/CLAIMS.md:390` says "Retired by v3.13, still published until
  `t_6b4d8cc5` lands"). This card does not duplicate that work; it must not
  conflict with it.

## 3. Jurisdiction

**Home law: Hong Kong.** The terms are governed by Hong Kong law and the courts
of Hong Kong (`web/terms.html:190`), and Odile is operated from Hong Kong
(`web/terms.html:90`, `:199`). The clause is a contract term and a public
statement about a service supplied from Hong Kong; Hong Kong contract law, the
Trade Descriptions Ordinance (Cap. 362) and the Personal Data (Privacy)
Ordinance (Cap. 486) are the primary frame.

**EU/UK GDPR and UK consumer law** are analysed because a customer may sit in
the EU or the UK and because the privacy notice is a GDPR-facing document. The
EU GDPR applies where Odile offers services to data subjects in the Union or
monitors their behaviour (Art. 3(2)); the UK GDPR applies on the equivalent
test. The UK Consumer Rights Act 2015 and the Digital Markets, Competition and
Consumers Act 2024 apply where the contracting entity is a trader and the user a
consumer in the UK.

**US federal/state exposure** is analysed because a customer or vendor may sit
in the United States. Section 5 of the Federal Trade Commission Act (15 U.S.C.
§45) applies to unfair or deceptive acts or practices in or affecting commerce,
including foreign commerce that causes reasonably foreseeable injury within the
United States or involves material conduct there (§45(a)(4)). State UDAP
statutes are analogues; no state-specific analysis is possible until the
customer mix is known.

**Canada** is where the machine and HQ sit; PIPEDA is engaged on the current
facts (commercial activity with a real and substantial connection), but the
entity question and the customer mix can change that.

**What this memo does not assume.** The contracting entity may not be a Hong
Kong company; the terms' choice of Hong Kong law may be re-cut when Savio
answers `t_36aa3431`; and the customer mix is unknown. The analysis below states
where those facts change the answer.

## 4. Sources

All links were checked on **2026-12-09**. The instrument, not a summary, is the
source; where a page is a regulator's explanation, it is marked **guidance**.

| # | Instrument | Article / section | Version in force | Checked | Link |
|---|---|---|---|---|---|
| 1 | Personal Data (Privacy) Ordinance (Cap. 486), Hong Kong | Sch. 1, DPP2 (accuracy and duration of retention), DPP2(2), DPP5 (information generally available); s.26 (erasure) | Current version 1 October 2022 | 2026-12-09 | <https://www.elegislation.gov.hk/hk/cap486> |
| 2 | Supply of Services (Implied Terms) Ordinance (Cap. 457), Hong Kong | s.5 (implied term as to care and skill) | Current version 7 April 2021 | 2026-12-09 | <https://www.elegislation.gov.hk/hk/cap457> |
| 3 | Trade Descriptions Ordinance (Cap. 362), Hong Kong | s.2 (definitions of "trade description" in relation to a service, "false trade description", "product", "trader", "transactional decision"); s.6A (applying a trade description to services); s.7A (offence) | Current version 23 August 2026 | 2026-12-09 | <https://www.elegislation.gov.hk/hk/cap362> |
| 4 | Misrepresentation Ordinance (Cap. 284), Hong Kong | ss.2-3 (rescission and damages for misrepresentation) | Current version | 2026-12-09 | <https://www.elegislation.gov.hk/hk/cap284> |
| 5 | Control of Exemption Clauses Ordinance (Cap. 71), Hong Kong | s.3 (reasonableness), s.8 (liability arising in contract; no substantial change of performance) | Current version | 2026-12-09 | <https://www.elegislation.gov.hk/hk/cap71> |
| 6 | Regulation (EU) 2016/679 (GDPR) | Arts 5(1)(d) (accuracy), 5(1)(e) (storage limitation), 13(2)(a) (retention period or criteria), 17(1)(a) (erasure) | In force 25 May 2018; OJ L 119, 4.5.2016 | 2026-12-09 | <https://eur-lex.europa.eu/eli/reg/2016/679/oj> |
| 7 | UK GDPR (Regulation (EU) 2016/679 as retained and amended) | Arts 5(1)(d), 5(1)(e), 13(2)(a), 17(1)(a) | Up to date with changes in force on or before 15 August 2026 | 2026-12-09 | <https://www.legislation.gov.uk/eur/2016/679/article/5> |
| 8 | Digital Markets, Competition and Consumers Act 2024 (UK) | ss.225-227 (prohibition; misleading actions; misleading omissions) | In force 6 April 2025 (S.I. 2025/272) | 2026-12-09 | <https://www.legislation.gov.uk/ukpga/2024/13/section/225> |
| 9 | Consumer Rights Act 2015 (UK) | ss.48-50 (services contracts; reasonable care and skill; information to be binding) | In force 1 October 2015 and 1 October 2016 | 2026-12-09 | <https://www.legislation.gov.uk/ukpga/2015/15/section/49> |
| 10 | Directive 2005/29/EC (Unfair Commercial Practices Directive) | Arts 6(1)(b) (misleading actions; main characteristics, availability) and 7 (misleading omissions) | OJ L 149, 11.6.2005 | 2026-12-09 | <https://eur-lex.europa.eu/eli/dir/2005/29/oj> |
| 11 | Federal Trade Commission Act, 15 U.S.C. §45 | §45(a)(1) (unfair or deceptive acts or practices), §45(a)(4) (foreign commerce) | Current through Public Law 119-120 (7 October 2026) | 2026-12-09 | <https://uscode.house.gov/us/usc/119-120/t15/s45> |
| 12 | FTC, *Policy Statement on Deception* (14 October 1983), appended to *Cliffdale Associates, Inc.*, 103 F.T.C. 110, 174 (1984) | Whole statement (representation/omission likely to mislead a reasonable consumer; materiality) | 14 October 1983 | 2026-12-09 | <https://search.ftc.gov/system/files/documents/public_statements/410531/831014deceptionstmt.pdf> |
| 13 | Personal Information Protection and Electronic Documents Act (PIPEDA), Canada | Sch. 1, Principles 4.5 (limiting use, disclosure and retention), 4.6 (accuracy), 4.8 (openness) | Current; OPC "PIPEDA requirements in brief" modified 2024-05-01 | 2026-12-09 | <https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/pipeda_brief/> |
| 14 | PCPD, *The Personal Data (Privacy) Ordinance* — **guidance** | DPP2 (accuracy and duration of retention) and s.26 | Page checked 2026-12-09 | 2026-12-09 | <https://www.pcpd.org.hk/english/data_privacy_law/ordinance_at_a_Glance/ordinance.html> |

Two source notes. First, the e-Legislation pages are the official text; the
HKLII copies were used only to read the same provisions when the official
viewer was slow, and every quotation below is from the official text as
rendered on 2026-12-09. Second, the UK GDPR page carries the UK's amendments
(the Data (Use and Access) Act 2025); the quoted words of Arts 5, 13 and 17 are
unchanged in the relevant places.

## 5. Analysis

### 5.1 What the two clauses say, and what the measured state shows

Both clauses use the definite article: "**the** encrypted backup is kept for 30
days". The definite article presupposes that a backup exists. In the measured
`no_backup` state there is no backup: `last_backup_at` is null, `repo` is null,
`snapshot` is null. The sentence is therefore false on its face, and the 30-day
promise has no object. A user who reads the terms before deleting may reasonably
believe that a backup exists and will be kept for 30 days, and may delete the
account in reliance on that belief.

The qualifier "**if there is one**" turns the retention promise into a
conditional one. When a backup exists, the clause says exactly what it said
before: the backup is kept for 30 days, then deleted; Odile can delete it; it
cannot read it. When no backup exists, the clause says nothing false: there is
nothing to keep. It is a condition, not a new sentence class, and it is the
deck's approved wording (`docs/CLAIMS.md:128`).

### 5.2 Hong Kong contract law

The terms are a contract. The clause is an express term, and a false statement
of fact in a contract can give rise to:

- **Breach of an express term.** If the clause promises that a backup is kept
  and no backup exists, the promise is not performed. The liability clause
  limits total liability to HK$1,000 during the free alpha and excludes
  "loss of ... data" (`web/terms.html:173-175`), but a limitation clause does
  not make the statement true; it only caps the consequence. Whether the
  limitation is reasonable against a consumer is a separate question under the
  Control of Exemption Clauses Ordinance (Cap. 71) s.3.
- **Misrepresentation.** A pre-contractual or contractual representation that a
  backup exists and is kept for 30 days, made to induce the contract, can found
  a claim for damages under the Misrepresentation Ordinance (Cap. 284) s.3, and
  for rescission under s.2, subject to the Ordinance's bars. The false
  statement is precisely the kind of representation the Ordinance addresses.
- **The implied term of reasonable care and skill.** Cap. 457 s.5 implies into
  a contract for the supply of a service, where the supplier is acting in the
  course of a business, a term that the supplier will carry out the service with
  reasonable care and skill. A public statement that a backup is kept when none
  exists is at least evidence that the service was not described with reasonable
  care; the stronger and simpler cause of action is the express term or
  misrepresentation.
- **Substantial change of performance.** Cap. 71 s.8(2)(b) prevents a party
  dealing as consumer (or on the other's written standard terms) from rendering
  a contractual performance substantially different from what was reasonably
  expected, except so far as the term is reasonable. The unqualified clause sets
  the expectation of a backup; the `no_backup` delete delivers none.

The qualifier removes the false statement. It does not change the 30-day period,
the deletion power or the read-confidentiality sentence. The terms' disclaimers
("the backup will always be available"; "the last day may be lost"; "a backup is
a safety net, not a substitute for your own copy", `web/terms.html:148`, `:168`)
qualify the reliability of a backup that exists; they do not cure a statement
that one exists when none does. That is the gap the measured state exposes.

### 5.3 The Trade Descriptions Ordinance (Cap. 362)

The TDO is the sharper Hong Kong instrument because it is criminal and its
standard is objective.

- **A trade description of a service.** Section 2 defines a "trade description",
  in relation to a service, as "an indication, direct or indirect, and by
  whatever means given, with respect to the service or any part of the service",
  including "(a) nature, scope, quantity (including the number of occasions on
  which, and the length of time for which, the service is supplied or to be
  supplied), standard, quality, value or grade; ... (d) availability". A
  statement about whether a backup is kept, and for how long, is an indication
  about the scope, length of time and availability of the service.
- **A false trade description.** Section 2 defines "false trade description" as
  "a trade description which is false to a material degree" or one which,
  "though not false, is misleading". The unqualified clause is false to a
  material degree in the `no_backup` state: a reasonable consumer deciding
  whether to delete would take the existence of a 30-day backup into account.
- **The offence.** Section 7A(1) provides that a trader who "(a) applies a false
  trade description to a service supplied or offered to be supplied to a
  consumer; or (b) supplies or offers to supply to a consumer a service to which
  a false trade description is applied, commits an offence." Section 6A treats a
  person as applying a trade description to a service if the person gives an
  indication of any kind with respect to the service, directly or indirectly.
  The terms page is such an indication; the service is offered to consumers.
- **"Trader", "product" and "transactional decision".** Section 2 defines
  "trader" as a person who, in relation to a commercial practice, is acting for
  purposes relating to the person's trade or business; "product" means any goods
  or service; and "transactional decision" includes a decision whether, how or
  on what terms to "retain or dispose of a product". A delete decision is a
  disposal decision. The free alpha does not take the offer outside the TDO:
  the question is whether Odile is acting in the course of business, not whether
  the user pays. If the alpha were a purely private test outside "trade", the
  TDO risk would be lower; the terms call it a "private, invitation-based
  alpha" (`web/terms.html:92`), so the point is arguable, but the safer reading
  is that Odile is a trader offering a service.
- **The fix.** The qualifier makes the trade description true in both states.
  It does not weaken the 30-day promise when a backup exists. It is the minimal
  correction.

The TDO offence is criminal and enforced by the Customs and Excise Department;
the probability of enforcement against a small private alpha is low, but the
standard is objective and the statement is public. The qualifier removes the
false description; it does not merely reduce the damages.

### 5.4 The Personal Data (Privacy) Ordinance (Cap. 486)

The PDPO supplies the privacy-facing frame. DPP2(1)(a) requires all practicable
steps to ensure that personal data is accurate having regard to the purpose for
which it is used; DPP2(2) requires all practicable steps to ensure that personal
data is not kept longer than is necessary for the fulfilment of the purpose.
DPP5 requires all practicable steps to ensure that a person can ascertain the
data user's policies and practices in relation to personal data, be informed of
the kind of personal data held, and be informed of the main purposes of use.
Section 26 requires erasure of personal data no longer required, subject to the
stated exceptions.

The backup contains the user's personal data. The public retention statement is
a statement about the data user's policy and practice; the privacy notice's
retention row is the DPP5-facing disclosure, and it already carries the
qualifier (`web/privacy.html:241`). The terms clause is the contract-facing
paraphrase and must not contradict the notice. Before this card, it did: the
terms said a backup is kept; the privacy notice said "if there is one". After
this card, both say the same thing.

The 30-day period is a storage-limitation period, not a period that the
qualifier extends. The qualifier does not change when a backup is deleted; it
only stops the terms from asserting that a backup exists. That is consistent
with DPP2(2) and s.26. The PCPD's own explanation of DPP2 and s.26 (source 14,
guidance) reads the same way: accuracy and duration of retention are one
principle, and s.26 is the erasure duty when the data is no longer required.

### 5.5 EU/UK GDPR

The binding GDPR duty is on the privacy notice, not on the contract text, but
the two must be consistent because both are public statements about the same
processing.

- **Art. 5(1)(d) (accuracy).** Personal data must be "accurate and, where
  necessary, kept up to date"; every reasonable step must be taken to ensure
  that inaccurate personal data, having regard to the purposes, is erased or
  rectified without delay. The retention statement is about the backup that
  holds the personal data. An unqualified "the backup is kept 30 days" is
  inaccurate in the `no_backup` state; the qualified row is accurate.
- **Art. 5(1)(e) (storage limitation).** Personal data must be "kept in a form
  which permits identification of data subjects for no longer than is necessary
  for the purposes for which the personal data are processed". The 30-day
  retention is the stated period; the qualifier does not extend it. The row now
  states the period and the condition on which it operates.
- **Art. 13(2)(a) (information to be provided).** The controller must provide
  "the period for which the personal data will be stored, or if that is not
  possible, the criteria used to determine that period". The qualified row gives
  the period (30 days) and the condition (if there is one). The unqualified row
  gave a period for a backup that might not exist; that is not false as a
  period, but it is incomplete as a description of the state.
- **Art. 17(1)(a) (erasure).** The data subject has the right to erasure
  without undue delay where the personal data are no longer necessary. The
  30-day backup window is a limited retention after deletion; the qualifier does
  not enlarge it.

The UK GDPR is the same text as retained and amended; the UK page (source 7)
is up to date with changes in force on or before 15 August 2026, and the quoted
words of Arts 5, 13 and 17 are unchanged. The EU and UK analysis is therefore
the same for this clause.

**The `/forgot` caveat.** The deck's v3.13a row adds "— unless an operator
keeps a recovery code you entered at a password reset, which derives the backup
key" (`docs/CLAIMS.md:128`). The terms clause currently says "it cannot read
it" without that caveat. That is a confidentiality statement, not the existence
qualifier, and it is outside this card's scope. The v3.13 carrier `t_6b4d8cc5`
owns the terms' recovery-file sentences and the caveat
(`docs/product/DECISION-one-recovery-code.md` §5; `docs/CLAIMS.md:390`). The
carrier's copy sheet names the sentence "Odile can delete it, not read it"; the
terms clause is the variant "Odile can delete the backup; it cannot read it".
The carrier's census must catch the variant, or the caveat will miss the terms.
This memo flags the variant for the carrier; it does not re-cut it here, because
the card's DoD says no other terms wording moves and the Designer's pass is per
card.

### 5.6 UK consumer law

If the contracting entity is a trader and the user a consumer in the UK, two
statutes bear on the clause.

- **Consumer Rights Act 2015, s.49.** "Every contract to supply a service is to
  be treated as including a term that the trader must perform the service with
  reasonable care and skill." Section 48 applies the services chapter to a
  contract for a trader to supply a service to a consumer; it does not require a
  price, so the free alpha is not excluded on that ground (Scotland excludes a
  gratuitous contract; the governing law is Hong Kong, so that point is not
  reached on the current terms).
- **Consumer Rights Act 2015, s.50.** "Every contract to supply a service is to
  be treated as including as a term of the contract anything that is said or
  written to the consumer, by or on behalf of the trader, about the trader or
  the service, if — (a) it is taken into account by the consumer when deciding
  to enter into the contract, or (b) it is taken into account by the consumer
  when making any decision about the service after entering into the contract."
  A statement about whether a backup is kept, and for how long, is information
  about the service; a delete decision is a decision about the service after
  entering the contract. If the statement is false, the term is breached. The
  qualifier makes the term true.
- **Digital Markets, Competition and Consumers Act 2024, ss.225-227.** From
  6 April 2025, a commercial practice is unfair if it is a misleading action or
  a misleading omission (among other things). Section 226(1)(a) covers "the
  provision of false or misleading information relating to a product, a trader
  or any other matter relevant to a transactional decision"; s.226(2) covers
  information which, although true, is presented in a misleading way. Section
  227(1)(a) covers an omission of material information; s.227(2) defines
  material information as information the average consumer needs to take an
  informed transactional decision. The terms page is a commercial practice; the
  unqualified clause is false or misleading information about the service; the
  qualifier fixes it.

The UK analysis is conditional on the entity and the customer mix. If the
contracting entity is a Hong Kong company and the user is in the UK, the CRA and
the DMCCA may still apply to the trader-consumer relationship; the terms' choice
of Hong Kong law does not by itself disapply the consumer's local mandatory
rights, and the terms already preserve a consumer's right to sue where the
consumer lives (`web/terms.html:190`).

### 5.7 EU consumer law

The Unfair Commercial Practices Directive 2005/29/EC, Art. 6(1)(b), treats a
commercial practice as misleading if it contains false information, or otherwise
deceives the average consumer, in relation to "the main characteristics of the
product, such as its availability, benefits, risks, execution, ... method and
date of ... provision ...". Art. 7 covers misleading omissions of material
information. A statement that a backup is kept for 30 days is an indication
about the availability and provision of the service; the unqualified clause is
false in the `no_backup` state. The qualifier makes it true. The free alpha does
not take the offer outside the Directive if Odile is a trader and the user a
consumer; the entity and customer mix are the open facts.

### 5.8 US federal and state exposure

- **FTC Act §5(a)(1).** "Unfair methods of competition in or affecting commerce,
  and unfair or deceptive acts or practices in or affecting commerce, are hereby
  declared unlawful." Section 45(a)(4) extends the deception provision to
  foreign commerce that causes or is likely to cause reasonably foreseeable
  injury within the United States, or involves material conduct occurring there.
  A US customer is enough on the current facts.
- **The deception standard.** The FTC's *Policy Statement on Deception* (source
  12) asks whether there is a representation, omission or practice that is
  likely to mislead the consumer acting reasonably in the circumstances, and
  whether it is material. Express claims are presumed material. The statement
  says "failure to perform services promised under a warranty or by contract"
  can be deceptive. A public statement that a backup is kept when none exists is
  a representation about the service, likely to mislead a reasonable consumer
  deciding whether to delete, and material to that decision. The qualifier makes
  it true.
- **State law.** California's UCL (Bus. & Prof. Code §17200) and CLRA, and the
  other states' UDAP statutes, are analogues; they are not analysed separately
  until the customer mix is known. The same fact — a false backup-retention
  statement — is the kind of representation they reach.

The free alpha and the absence of a US entity do not by themselves remove the
exposure; §45(a)(4) is designed for foreign commerce with a US effect. The
qualifier is the minimal fix.

### 5.9 Canada (the machine and HQ)

PIPEDA applies to private-sector organisations that collect, use or disclose
personal information in the course of commercial activity with a real and
substantial connection to Canada. The machine and HQ are in Montreal; the
backup is in Finland. Schedule 1, Principle 4.5 requires limiting use,
disclosure and retention to the purposes; Principle 4.6 requires accuracy;
Principle 4.8 requires openness about policies and practices. The qualified row
is accurate and states the retention period; the unqualified row asserted a
backup that might not exist. The same correction serves PIPEDA. The entity
question can change whether PIPEDA applies to the contracting party; the current
facts engage it.

### 5.10 Binding law, guidance, and the gap

**Binding:** the TDO s.7A (HK, criminal), Cap. 284 s.3 (HK, damages), Cap. 457
s.5 and Cap. 71 s.8 (HK, contract), PDPO DPP2/DPP5/s.26 (HK, privacy), GDPR
Arts 5/13/17 (EU and UK), DMCCA ss.225-227 and CRA ss.48-50 (UK), FTC Act §45
(US), PIPEDA Schedule 1 (Canada).

**Guidance:** the PCPD's explanation of DPP2 and s.26 (source 14) and the FTC's
*Policy Statement on Deception* (source 12). They explain the binding text and
do not add a different rule.

**The gap:** the law does not prescribe the words "if there is one". It requires
the statement to be true and not misleading. The minimal ways to make it true
are (a) the qualifier, (b) deleting the sentence, or (c) saying "a backup may
be kept". The card chooses (a), which preserves the 30-day promise when a
backup exists and changes no other wording. That is the correct choice: it is
the smallest true form and the deck's approved wording. The exact phrase is
**advisable** for consistency with `docs/CLAIMS.md`; the truth requirement is
**binding**.

## 6. Risk

**The change in this card: low.** The driver is that the qualifier makes the
sentence true in both states without changing the 30-day period, the deletion
power or any other terms wording. It is a one-condition addition to a sentence
that is already a paraphrase of an approved deck row. No access-model, price or
public-claim change.

**Before the change: medium.** The driver is the measured `no_backup` state,
which any subscriber can reach at hour 2. The unqualified clause is false on a
binding page, in a document that a user reads before deciding to delete. The
consequences are a potential misrepresentation or breach-of-contract claim
(damages capped at HK$1,000 during the free alpha, but data loss is the real
loss), a potential TDO offence (criminal, low enforcement probability at this
scale, objective standard), and consumer-law exposure in the UK/EU/US. The free
alpha and the small cohort keep the probability low; the public, binding nature
of the page keeps the impact medium.

**After this card, before `t_6b4d8cc5` lands: medium residual on the terms page
as a whole, low on this clause.** The residual drivers are (a) the absolute "it
cannot read it" without the `/forgot` caveat, and (b) the recovery-file
sentences at `web/terms.html:94` and `:148` that v3.13 retired; both are the
v3.13 carrier's, and both are known and dated (`docs/CLAIMS.md:390`). If the
carrier slips, the page carries a stale confidentiality sentence beside the
corrected retention sentence. The carrier must catch the terms variant "Odile
can delete the backup; it cannot read it", not only the copy sheet's exact "Odile
can delete it, not read it". This memo flags it; the carrier owns it.

**If the entity is not a Hong Kong company or the customer mix is EU/UK/US:
medium before the fix, low after.** The consumer-law exposure is real but the
qualifier is the same fix in every regime. The TDO's criminal standard is the
highest-impact item; the cap and the small cohort keep it at medium.

## 7. Recommendation

**Adopt the two sentences verbatim.** They are the minimal qualified form and
the deck's approved wording; no other terms wording should move in this card.

1. `web/terms.html:100`:
   > "When an account is deleted, the machine returns to the recycle pool and the
   > encrypted backup, if there is one, is kept for 30 days, then deleted. Odile
   > can delete the backup; it cannot read it."

2. `web/terms.html:132`:
   > "When the account is deleted, the machine returns to the recycle pool and
   > the encrypted backup, if there is one, is kept for 30 days, then deleted."

**Do not** change "kept for 30 days" to "kept 30 days" (the deck row's "kept 30
days" is the paraphrase source; the terms' "for" is existing wording and moving
it would be a second edit); **do not** add the `/forgot` caveat in this card
(the v3.13 carrier owns it; the card's DoD says no other wording moves); **do
not** touch the "nightly encrypted backup" feature sentence at
`web/terms.html:91` (it describes the service, not a guaranteed backup at the
moment of deletion; the "last day may be lost" sentence already qualifies it).

**Escalation.** Under `docs/AGENT-ORG.md` §3, the final text of a binding
document needs Savio before publication. The two sentences are the exact text
for that approval; the human card is the vehicle, and the changed page must not
be deployed until Savio answers. The merge to `main` is not the deploy; the
`deploy.sh` step is the publication.

**Carrier note.** The v3.13 carrier `t_6b4d8cc5` should be told that the terms
clause is the variant "Odile can delete the backup; it cannot read it", so its
census catches it and adds the `/forgot` caveat. The exact copy sheet row is
`docs/product/DECISION-one-recovery-code.md` §5 ("Odile can delete it, not read
it" → "…not read it — unless an operator keeps a recovery code you entered at a
password reset, which derives the backup key").

## 8. What would change the answer

- **The first backup runs before any delete.** If the product guaranteed a
  backup before the account could be deleted, the `no_backup` state would be
  unreachable and the qualifier unnecessary (though still true). The measured
  state shows a holder can delete at hour 2; keep the qualifier.
- **The retention period changes.** If the 30 days becomes 7 or 90, both
  clauses, the deck row and the privacy page move together; the qualifier is
  unaffected.
- **The backup is deleted earlier than 30 days in some states.** If the
  product deletes a backup before 30 days (e.g., on a rebuild), the clause needs
  a second condition; the current product keeps 30 days. Check the offboard and
  purge paths before changing the sentence.
- **The contracting entity or governing law changes.** If the entity is not a
  Hong Kong company, or the law/forum moves, the TDO and Cap. 284/457/71
  analysis may be replaced by the entity's home law; the GDPR/UK/US analysis
  becomes primary for those customers. This is the open question on
  `t_36aa3431`.
- **The customer mix includes California consumers.** The CCPA/CPRA retention
  disclosure is a separate notice duty; the privacy notice would need a
  business-purpose retention statement. The terms clause is not the CCPA notice,
  but the two should not contradict.
- **The `/forgot` caveat is removed.** If HQ no longer sees the recovery code
  at a reset, the absolute "it cannot read it" becomes true and the v3.13 caveat
  can be dropped. Until then, keep the caveat and make the carrier catch the
  variant.
- **`t_6b4d8cc5` lands.** The terms' recovery-file sentences and the `/forgot`
  caveat move; re-read the final page and re-check that the retention clause
  still reads with the qualifier and the caveat together.

## 9. Open questions for Savio

1. **Which legal entity contracts with the tester, and is Hong Kong law and
   forum the choice?** Card `t_36aa3431`; prior memo
   `docs/legal/2026-12-02-terms-and-privacy.md` §5.7 question 1. This decides
   whether the HK analysis is the primary frame or a fallback.
2. **What is the customer mix — Hong Kong, EU/UK, US, Canada?** It decides
   which consumer/privacy regimes are primary, whether an EU/UK representative
   or DPA is needed, and whether state UDAP/CCPA analysis is required. Prior
   memo §5.7; card `t_36aa3431`.
3. **Do you approve the two sentences in §7 for deployment?** They are the
   exact final text; the changed page must not be deployed until you answer.
4. **Is the alpha "in trade" for the TDO/DMCCA/UCPD?** The terms call it a
   private, invitation-based alpha; the answer affects the risk rating (not the
   wording). If it is a purely private test outside trade, the TDO/DMCCA/UCPD
   exposure is lower; the contract and misrepresentation analysis remains.
5. **Should the terms carry the `/forgot` caveat before `t_6b4d8cc5` lands, or
   wait for the carrier?** Recommendation: wait; the carrier owns the sentence
   and the copy sheet, and a second edit would collide.

---

*research memo, not legal advice; a licensed lawyer signs before external
reliance.*
