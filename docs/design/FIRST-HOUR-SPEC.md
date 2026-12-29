# The first hour — design spec and comp

**Card:** ODL-1001 (H1) · **Status:** comp for build cards ODL-1002 and ODL-1003 ·
**Comp:** `docs/design/first-hour/` · **Measured:** 4 December 2026, Chromium
1208 at `device_scale_factor` 1 · **Review:** the verifier; `Brand: pass` on
the build cards names this pack.

The comp is the build's parent. A builder implements a state by opening its
file in `states/`, not by reading this prose. Every value here is either a
`file:line` in the comp (`docs/design/first-hour/build.py`) or a measured value
in `probe.json`; the two are the contract.

This wave answers Savio's 03:52 walk of the live registration flow on
`test.odile.fyi` (11 findings, relayed by the chief-of-staff), and the Product
Lead's three mechanism calls recorded on `t_95d40a00`/`t_20f63b09`: a
six-character invitation code, a confirm GET that spends the token, and a landing that is the
machine when it is ready and the account's building state otherwise.

## 1. What was measured, and how

- **Frames:** every state at 1440×900 and 390×844, `device_scale_factor` 1.
  320×640 is measured for overflow only (the sheet's reflow width).
- **Probe:** `probe.py` → `probe.json`. Per state and width: `scrollWidth −
  clientWidth`, the h1's computed size and box, the one filled control's box
  and `y`, the record and report-card boxes, every standalone control's target
  size, the h1 count, script count, alerts, and the tab order at 390. Contrast
  is sampled off the render: every glyph is made transparent, the page is shot,
  and the modal pixel behind each role's own box is read against the role's
  computed colour.
- **Vision:** `vision.py` → `vision/raw.json`, Qwen3-VL-30B-A3B-Instruct only
  (the Private TEE model). It is a describer, not a ranker: its defect list was
  read as a signal and every geometric claim in it was checked against
  `probe.json`. No Frontier model saw a tenant or account surface.
- **Copy:** `probe.json`'s `copy_missing` census. Every visible sentence is
  resolved against the tree's own sources — `docs/CLAIMS.md`, `BRAND.md`, the
  shipped pages and templates, `app.py`, `installer/first_visit.py` and
  `verify/verify.py` — plus Savio's own 2026-12-04 sentences. The corpus never
  escapes the tree, so a worktree and a clean clone answer the same question.
  `copy_missing` is `{}` for all 33 states.

## 2. References — six registration flows, measured

Method: each page measured at 1440×900 and 390×844 (computed h1 and body/label
sizes, fields visible, what artifact is on the first screen, how proof is
carried), then a second pass typed `not-an-email`, left the field, and read
whether anything was painted before submit. No account was created and no form
was submitted; "named" means the page's own copy or button names the next step.
Two artefacts sit behind the columns: `references.json` records the screen as it
loads, and `flow.json` records the form the flow reaches (Basecamp's chooser
loads with 0 fields and reveals 7 after the first step; PostHog loads with 1
field — the region is a button — and shows 2). **Fields** counts the form the
flow reaches; **H1**, **Body** and **Validation** are read from both passes.

| Product | H1 (1440 / 390) | Body / label | Fields, form reached | Validation appears | Steps to value (observed / named) | Confirm behaviour | Artifact on the first screen | Proof carried by |
|---|---|---|---|---|---|---|---|---|
| **Linear** `/signup` | 18 / 18 px | 13 px legal | 0 → 1 email after *Continue with email* | **Live**: the Continue button is disabled until the address parses; no text | 2 / 3 | Emailed code or link (not exercised) | None; a centred card | Google + SAML SSO buttons |
| **Vercel** `/signup` | 32 / 24 px | 13 px label; 14 px strip | 0 → 1 email after *Continue with Email* | **On submit**: invalid value, blur, no message, no `aria-invalid`, border unchanged | 2 / 3 | Emailed code (named by the next screen, not exercised) | None | A measured strip: “80% faster from design to live”; a customer line |
| **Fastmail** `/signup` | 35.9 / 28.4 px | 19.9 px lede; 14 px labels | 4 (name, address, domain, password) | **On submit**; 14 px hints under each field | 1 / 1 (paid plan) | None: account + plan, no email confirm | None | “30 days free, no credit card” |
| **Basecamp** `/signup` | 49.8 / 27.5 px | 13.4 px labels | **7** (5 plan radios, name, email) | **On submit** | 1 / 2 | None observed (password account) | None | Live “people are working in Basecamp right now” count + customer logos |
| **Resend** `/signup` | 28 / 28 px | 12 px legal | 3 (email, password, checkbox) | **As typed** for the password checklist (“At least 12 characters — not satisfied”); email on submit | 1 / 2 | Emailed link (not exercised) | A full-bleed background image | No proof; the terms line only |
| **PostHog** `/signup` | 20 / 20 px | 14 px | 2 (email, plus one text field) | **On submit** | 1 / 3 | Emailed link (not exercised) | None | A data-region choice before any value |

Measured frames and the raw readings: `docs/brand/shots/first-hour/references/`
(HQ-only), `references.json` and `flow.json` beside them.

**What the table says.** Every best-in-class flow is smaller than ours: h1
18–49.8 px against Odile's 40–65.6 px, labels 13–14 px against 18 px. Two of
six paint something before submit (Linear's disabled button, Resend's live
checklist); four paint nothing. None shows the product. The calm is carried by **what is absent** —
no plan grid, no logo wall, no region picker — not by a smaller type scale.

**The rule (ODL-1022).** Every invited surface names the two references it was
checked against before build, and a surface with no named pair is not ready. The
pair lives in the comp, not in this prose: `build.py` `PAIRS` refuses to write a
state without one, each state carries its two as `<meta name="reference">` in
its own head, and `probe.json` `references.<state>` carries the measured pair
(`summary.reference_missing: []`). §4's last column prints it per state; a new
state or a new direction page is added to `PAIRS` in the same change.

## 3. Two directions, and the choice

**Direction A — the letter.** One 560 px column everywhere. The account page
names the machine in the lede, the trial in a note, the report as an inline
link; there is no panel. Everything is one reading order. Comp:
`directions/a-account-ready.html`, `a-register-empty.html`.

**Direction B — the record.** The same 560 px letter column for every form, but
the account's state block sits beside a `--card` record of the machine at
≥980 (452 + 48 + 260 = 760 px), and the record stacks under the action at 390.
The report card on `/verify` is the same object in its `--panel` form. Comp:
`directions/b-account-ready.html`, `b-register-empty.html`; the chosen pack is
`states/`.

**Decision: B.** It copies **Vercel's** one-job-per-screen discipline (the
email step is its own screen, the screen has one action) and **Resend's**
hint-under-the-field idea in its static form; it rejects **Basecamp's**
seven-field plan-and-account screen and **PostHog's** region decision before
any value. B is chosen because A leaves the account page as a letter with no
object: the machine's address, its state, its trial and its report are the
product, and at 1440 B puts all four on the first screen (record box at
[816, 93, 260, 272]) while the action ends at 368 px. A's first screen carries
the same words at 12.5 px inline mono and no artifact — the “poster” failure
`docs/ops/VISUAL-WAVE.md` names. At 390 the two directions are the same stack
(action first, record after); B costs nothing on the phone.

The register page is identical in both directions: one thing, one action.

The direction's pair (Vercel, Resend) is the frame. Each surface's own pair is
§4's last column — a state borrows from the two rows that name its job, not from
the direction's two.

## 4. The screens

Thirty-three comps. `probe.json` `states.<name>.<width>` carries each one's
geometry; the filled control is the only ink-filled object on the screen. The
last column is the pair each state was checked against (§2) — the same two tags
its own file carries in `<head>`, and the pair `probe.json` `references.<name>`
records.

| State | File | h1 | One action | 390: action ends / scroll | 1440: action ends / scroll | References (§2) |
|---|---|---|---|---|---|---|
| Register, empty | `register-empty` | Register an account | Create account (filled) | 635 / 792 | 648 / 821 | Vercel · Resend |
| Register, focus | `register-focus` | Register an account | Create account | 635 / 792 | 648 / 821 | Vercel · Resend |
| Register, typed invalid | `register-invalid` | Register an account | Create account | 635 / 792 | 648 / 821 | Vercel · Resend |
| Register, typed valid | `register-valid` | Register an account | Create account | 635 / 792 | 648 / 821 | Vercel · Resend |
| Register, bad code | `register-error-code` | Register an account | Create account | 672 / 829 | 663 / 836 | Vercel · Resend |
| Register, bad email | `register-error-email` | Register an account | Create account | 649 / 806 | 663 / 836 | Vercel · Resend |
| Register, short password | `register-error-password` | Register an account | Create account | 649 / 806 | 663 / 836 | Vercel · Resend |
| Register, mismatch | `register-error-password2` | Register an account | Create account | 649 / 806 | 663 / 836 | Vercel · Resend |
| Register, no consent | `register-error-consent` | Register an account | Create account | 672 / 829 | 685 / 858 | Vercel · Resend |
| Register, rate-limited | `register-refused-rate` | Register an account | Create account | 696 / 853 | 687 / 860 | Vercel · Resend |
| Check your email | `register-done` | Check your email. | sign in here (quiet) | — / 475 | — / 467 | Vercel · Linear |
| Confirm, first open lands | `confirm-landing` | Building. | Send the email again (secondary) | 363 / 712 | 397 / 570 | Basecamp · Resend |
| Confirm, already confirmed | `confirm-used` | This email is already confirmed. | Sign in to your account (quiet) | — / 383 | — / 460 | Linear · Vercel |
| Confirm, already confirmed, ready | `confirm-used-ready` | This email is already confirmed. | Open your machine (quiet) | — / 383 | — / 460 | Linear · Vercel |
| Confirm, expired (410) | `confirm-expired` | That confirmation link has expired. | Register again (quiet) | — / 383 | — / 460 | Linear · Vercel |
| Confirm, invalid (404) | `confirm-invalid` | That confirmation link is not valid. | Register again (quiet) | — / 383 | — / 460 | Linear · Vercel |
| Account, confirm | `account-confirm` | Check your email. | Send the email again (secondary) | 375 / 724 | 447 / 620 | Vercel · Linear |
| Account, building | `account-building` | Building. | Send the email again (secondary) | 363 / 712 | 397 / 570 | Basecamp · Resend |
| Account, failed | `account-failed` | The machine could not be built. | Try again (filled) | 390 / 573 | 492 / 706 | Vercel · Basecamp |
| Account, ready | `account-ready` | Your machine is ready. | Open your machine (filled) | 267 / 1945 | 368 / 1670 | Vercel · Basecamp |
| Signed-in 404 | `account-404` | That page is not here. | Go to your account (filled) | 296 / 453 | 301 / 474 | Vercel · Linear |
| Sign in, empty | `signin-empty` | Open your account. | Sign in (filled) | 419 / 676 | 453 / 726 | Vercel · Linear |
| Sign in, wrong password | `signin-wrong` | Open your account. | Sign in (filled) | 458 / 715 | 492 / 765 | Vercel · Linear |
| Forgot, form | `forgot-form` | Reset your account password | Set the password (filled) | 750 / 1110 | 729 / 1054 | Fastmail · Resend |
| Forgot, done | `forgot-done` | Your account password is changed. | Go to your account (quiet) | — / 542 | — / 589 | Linear · Vercel |
| First visit, sign in | `first-visit-signin` | Sign in | Sign in (filled) | 346 / 450 | 356 / 476 | Vercel · Linear |
| First visit, wrong password | `first-visit-wrong` | Sign in | Sign in (filled) | 407 / 511 | 394 / 514 | Vercel · Linear |
| First visit, recovery code only | `first-visit-recovery` | Save your recovery code | Open your workspace (primary, gated on the saved tick) | 573 / 621 | 589 / 653 | Resend · Vercel |
| `/verify` PASS | `verify-pass` | Verify | Open the first-visit page (quiet) | — / 2551 | — / 1785 | Vercel · Basecamp |
| `/verify` FAIL | `verify-fail` | Verify | Write to help@odile.fyi (quiet) | — / 2464 | — / 1756 | Vercel · Basecamp |
| Invitation email | `email-invite` | Your Odile machine | the register URL (link) | — / 1330 | — / 1143 | Vercel · Linear |
| Confirmation email | `email-confirm` | Confirm your email address | the confirm URL (link) | — / 566 | — / 564 | Vercel · Linear |
| Ready email | `email-ready` | Your machine is waiting. | the first-visit URL (link) | — / 645 | — / 590 | Vercel · Linear |

No state overflows at 320, 390 or 1440 (`probe.json` `summary.overflow: []`),
no standalone control is under 44×44 (`targets_under_44: []`), and no state
paints more than one **actionable** ink-filled control: `filled_control_over_one`
is empty since v3.13 deleted the download the recovery page painted beside its
gated exit. The one `contrast_below_4_5` entry is that page's disabled exit —
the label sampled as paper on the `.38` composite (`#9B9280`, 2.33:1) because
the unticked frame has no enabled primary to sample; WCAG 1.4.3 exempts
inactive controls, and the ticked frame paints the same label on ink at 13.33:1.
The recovery page paints one control: **Open your workspace**, greyed at `.38`
until the saved tick and filled once it is set. The filled control is the next
action (D6-A).

## 5. The shell

- **Two shells, unchanged.** Register, check-your-email, confirm, account,
  sign-in, forgot and the signed-in 404 take the **document** shell: a 24 px
  Cormorant wordmark (`build.py` `.brand`), the page-title h1
  `clamp(2.5rem,5vw,4.1rem)` and the `1.34rem`/600 h2 for the account's own
  sections. `/verify` and the first-visit pages take the **report** shell: the
  same words at a 32 px wordmark. The page never mixes them (`BRAND.md`
  §Typography, *Two section-title roles*).
- **Header:** the wordmark alone, one link home, no nav, 32 px below to the
  h1 (`.top` keeps a 32 px bottom margin; with the wordmark's −12 px vertical
  margin the gap to the h1 renders 25.7 px, 24.6 px on the report shell). No
  second brand mark.
- **Skip link:** first in the tab order on every state; 2 px ink ring at 3 px
  offset when focused (`probe.json` `checks.tab_order`).
- **Containers:** document pages 720 px max with a 560 px text/form column;
  the account and `/verify` 760 px; inset 24 px above 560 and 18 px at ≤560.
  No new container and no sixth breakpoint; the account grid switches at 980,
  the sheet's two-column product breakpoint.
- **Footer:** the register form carries four links (`odile.fyi`, Questions,
  Privacy, Terms); the other document states carry three (`odile.fyi`,
  Questions, Privacy); the forgot form's fourth is the quiet `Sign in`; the
  report shell (`/verify`, both first-visit pages) and the three emails carry
  none. 16 px soft, each a 44 px target, separated from the page by 48 px and a
  1 px `--line`. The register page keeps it; Savio's "one thing" refers to the
  form, and the footer is below the action.

## 6. The state block

- **The h1 is the state, not a section title.** `Building.`, `Your machine is
  ready.`, `Check your email.`, `That page is not here.` No kicker, eyebrow or
  status pill above it; `BRAND.md` §Do/Don't forbids an eyebrow.
- **One lede, then the action.** The lede is one or two sentences at 18 px
  `--soft` (7.55:1); it never repeats the h1. A third paragraph is a note, 16
  px, and sits after the action unless it is the instruction that makes the
  action safe (the building state's “You can close this page…”).
- **One filled control.** Measured `filledCount ≤ 1` on all 33 states. The
  filled control is the next action; every other control is a secondary
  (outline) or a quiet link (10 px caps, 1 px underline, 44 px).
- **No dead end.** Every state carries a control: the failed build retries, the
  404 goes to the account, the expired link goes to register, `/verify` FAIL
  writes to help, the recovery page opens the workspace.
- **The account's settings** sit below the state — 64 px down above 560, 48 px
  at ≤560 (`build.py:143`, `:214`) — each in its own
  section with a 1 px `--line` above and a 21.44 px/600 h2. The reset section
  carries the two recovery-code reset links alone; the email and delete
  sections carry their notes and a form with a **secondary** button.
  Destructive (delete) is never the filled control and is last.

## 7. The record — the one panel

- **One panel per screen**, `--card` `#F2E9D4`, no border, no shadow, radius
  0, padding 24 (16 at ≤560). It names the machine, never the person.
- **Rows:** `Machine` (the address, 12.5 px mono/1.55, ink on card 14.61:1),
  `Trial ends` (18 px text ink, 14.61:1), `Report` (a 44 px quiet link) when
  the machine answers. Row padding 12 px top and bottom, 1 px `--line`
  between; labels 16 px `--soft` (8.27:1 on card) with a 4 px gap to the
  value. No status colour, no pill, no icon.
- **Placement:** at ≥980 the record is the right 260 px of a 760 px
  `1fr 48px 260px` grid, top-aligned with the h1; at <980 it follows the
  action with 32 px above.
- **Presence:** the record appears only where the page holds a machine state —
  `account-confirm`, `account-building`, `account-ready` and `confirm-landing`
  (the building state again). It is absent from `account-failed` (the trial
  date is a 16 px note there), the signed-in 404 and all four confirm answers
  (`confirm-used`, `confirm-used-ready`, `confirm-expired`, `confirm-invalid`):
  a dead link has no machine to name.
- **What it never carries:** the password, the measurement, a fabricated UI, a
  second action. The report is a link, not a copy of `/verify`.

## 8. Register — one thing, one action

- **H1** `Register an account` (sentence case, `BRAND.md:1266`). No lede, no
  pre-submit promise, no money notice; Savio's 03:52 walk cut all three. The
  confirmation promise lives on the next screen.
- **Fields:** invitation code, email, password, confirm, consent, plus the
  honeypot. Labels 18 px/600; the password carries a **persistent** 16 px hint
  “At least 16 characters.” under its label (the static equivalent of Resend's
  live checklist), tied by `aria-describedby`; the invitation-code hint stays.
- **Fields paint as typed, without a POST.** `:user-invalid` paints the
  `--error` underline and `:user-valid` the ink underline; the form keeps
  `novalidate` so the browser never blocks submit with a native bubble.
  Measured in Chromium on the comp: after an invalid value and a blur
  `matches(':user-invalid')` is true and the border computes `rgb(110, 42, 42)`
  (`#6E2A2A`); after a valid value it computes `rgb(28, 24, 19)`; the consent
  label's ring computes 2 px solid ink at 3 px when its input has focus
  (`probe.json` `checks.user_invalid`). No
  script at this cut: the comp's CSP is `default-src 'none'` and it carries
  none. A live checklist is a separate call, not this comp's.
- **Server answers keep their shape:** 422 with the field's `.err` 8 px under
  the field (`aria-invalid`, `aria-describedby`), one sentence; the rate limit
  is a form-level `.err` (`id=notice`, `role=alert`) 16 px above the button,
  one alert on the state. The nine refusals: unknown/revoked/used/expired code
  (one sentence, and a blank code falls to the same sentence), invalid email,
  short password, mismatch, missing consent, rate limit.
- **The button** is 340 px at ≥561 and full width at ≤560; at 390 it ends at
  635 px, above the 844 px fold, with the five fields above it.
- **The invitation code is six characters, shown as one block** (`ABCDEF`; the
  comp's `ABCD-EF` is a typed value and the normaliser accepts the hyphen;
  Product Lead, 2026-12-04T05:05Z, `t_20f63b09` comment 5852; display change,
  Savio, 2026-12-04T13:22Z). The
  call measured 4 characters at 20 bits (68.4 % at 100 rotating IPs inside 14
  days, ~100 % at 1,000), 6 at 30 bits (0.11 % at 100, 1.1 % at 1,000) and 8 at
  40 bits (≈0.01 % at 1,000 with ten codes). The console's stored prefix must
  shrink with the code: at 6 characters `INVITATION_PREFIX` is **2** (four
  characters, 20 bits, stay hidden); at 8 it is 4. The 1,024-value prefix
  ceiling is the named alpha.1 trigger. Single use, the 14-day expiry and the
  `/register` rate limit are unchanged. If the Product Lead's re-record lands
  at 8 instead, the comp shows `ABCDEFGH` and the rest of this bullet stands.
- **What the page loses:** D-15's two-sentence lede, the machine-ordering note,
  the “works once, for 24 hours” line, and the “Nothing to pay” notice. The
  trust moment moves to the first visit and `/verify`; the register page is a
  form. Recorded for the Product Lead with this card.

## 9. Check your email — Savio's order

1. `Confirmation email sent to <email>.` — the email is the first thing,
   in bold, so a typo is visible before the reader hunts for it.
2. `Follow the link within 24 hours to confirm your email address.` — the
   number is `app.CONFIRM_TTL_HOURS` (`app.py:123`, 24), rendered rather than
   typed, and the comp's `CONFIRM_TTL_HOURS` is the same 24.
3. `After confirming, sign in here.` — “sign in here” is the only control.

No resend, no “we emailed you a link”, no notice. The h1 is `Check your email.`
The page is 475 px tall at 390, no action button, one quiet link.

## 10. Confirm — the GET spends the token

The Product Lead's call: the confirmation GET spends the token. The comp has no
button and no waiting state; the spec says why in one line: a second screen
whose only job is to ask for a click the link already made is a step that can
fail, and the cost — a scanner's prefetch confirms the email — is named and
accepted.

| Answer | Status | Screen | One action |
|---|---|---|---|
| First open, machine not ready | 303 → `/account` | the account's **building** state (`confirm-landing`, identical to `account-building`) | Send the email again |
| First open, machine already ready | 303 → the machine's `/login` | the machine's sign-in (`first-visit-signin`) | Sign in |
| Second open, confirmed | 200 | `This email is already confirmed.` (`confirm-used`) | Sign in to your account |
| Second open, confirmed and ready | 200 | the same h1 (`confirm-used-ready`) | Open your machine |
| Expired | 410 | `That confirmation link has expired.` (`confirm-expired`) | Register again |
| Invalid / unknown token | 404 | `That confirmation link is not valid.` (`confirm-invalid`) | Register again |

Every answer is the h1 (`BRAND.md` §Account and machine pages, “the h1 is the
state”), so there is no second line to colour: the old `.status-line` put an
instruction over a finished page and painted “already confirmed” in `--error`.
One quiet action on each answer, no filled control, no form; the dead links
keep the same shape.

## 11. Building — the post-confirm destination

Every tester lands here first, because no machine is ready at the first open.
It must be worth landing on:

- h1 `Building.`; lede “Your machine is being built. Its first boot prepares
  the encrypted disk, which is the slow part.” (two sentences); note “You can
  close this page. We email you when the machine is ready.”; then the record
  (address + trial) and one secondary action, “Send the email again”.
- At 390 the action ends at 363 px and the record at 395–554; at 1440 the
  action ends at 397 and the record sits beside the state. No spinner, no
  progress bar, no fake percentage: the account page is a state, not a clock.
- The trial date is shown in every signed-in state, from the account row, in
  the brand's date form (`4 December 2026`).

## 12. Account ready and its sections

- h1 `Your machine is ready.`; lede `Check the report before you sign in; it
  says PASS or FAIL.`; the filled **Open your machine** (to the machine's
  `/first-visit`, where the tester signs in), the secondary **Send the email
  again**, the D-17 line “Your Odile password opens your machine too.”, and the
  record's `Check the report` link.
- The record's report row is the only report link on the page; the lede uses
  the same D-7 reduction as the ready email, so the page and the mail agree.
- The sections, in order: **Reset your password** (the `/forgot` link and the
  machine's reset link, no form), **Change your email** (two fields), **Delete
  your account** (D-16's lost-code block and the two-field confirm). Each
  button is a secondary; each form is 560 px wide; the sections begin 64 px
  below the grid at 1440 (grid bottom 462 → `.settings` 526) and 48 px at 390
  (667 → 715), and are separated by 48 px and a hairline.
- At 1440 the state and record are one screen (record [816, 93, 260, 272]);
  the first settings control is at 592 px, below the fold by design. At 390
  the state, the action (223–267), the D-17 line, the record (410–666), the
  settings block at 715 and the first settings control at 781.

## 13. Sign in and forgot

- Sign in: h1 `Open your account.`, one lede, two fields, one filled **Sign
  in**, then two quiet links (forgot, register). A wrong password is a
  form-level line — “That email and password do not match.” — 16 px under the
  password field and above the button, `role=alert`, `id=notice`, one alert;
  the email keeps its value; the button does not move more than its line
  (39 px at 390: 375 → 414 px).
- Forgot: the D-13 lede, four fields, one filled **Set the password**, then
  the code note and D-16's notice. Done: h1 “Your account password is
  changed.”, the D-13 tail, one quiet link to the machine reset and one to the
  account. No dead end, no second filled control.

## 14. `/verify` — PASS and FAIL

- Report shell, 760 px column, h1 `Verify`, lede “No one at Odile can log in
  unless you grant it.” (the access row; 7.55:1).
- **The report card** is `--panel` `#DDD0AE`, padding 24, no border-radius.
  Its state line takes the **status-figure** role: mono
  `clamp(2rem,4.5vw,3.1rem)`, 400, 1.0, −.02em, tabular. PASS is ink
  (11.52:1), FAIL is `--error` (6.76:1); the word is always present, so colour
  is never the only signal.
- PASS carries: “PASS means the machine booted the image whose fingerprint is
  the Measurement line in the recovery kit attached to your ready email. Check
  the report before you sign in; it says PASS or FAIL.” and the one quiet action
  **Open the first-visit page**. FAIL carries:
  “Do not sign in. Write to help@odile.fyi with the measurement; the machine is
  rebuilt before the first visit.” and the one quiet action **Write to
  help@odile.fyi**. No filled control on either: `/verify` is a check, not a
  gate.
- The measurement is 12.5 px mono, 96 hex, `overflow-wrap:anywhere` inside its
  cell; at 390 the table's `th` is 34 % and the value wraps, `scrollWidth ==
  clientWidth` (probe `overflow: 0`). `fetched_at`, the report format and the
  `/attestation` link follow. The access report and the three gaps keep their
  shipped words, at 12.5 px mono in a `--panel` `pre` and 18 px prose.
- The demo plate band and the hosted fallback carry the same card; the tenant
  page stays paper-only (`BRAND.md` §Art direction).

## 15. First visit — sign in, then the one showing

- **Sign in:** report shell, h1 `Sign in`, one password field with the hint
  “The password you chose when you registered.”, one filled **Sign in**, and
  the quiet link “Forgot it? Use your recovery code.” to `/first-visit/reset`.
  No lede, no `Sign-in name` row, no no-2FA note. A wrong password is a
  form-level line (`id=notice`, `role=alert`) above the button. No token in the
  URL.
- **Wrong password:** “That password does not match this machine's sign-in.” as
  a form-level line above the button (`role=alert`, `id=notice`), the button at
  407 px at 390 — still above the fold.
- **The recovery code page (v3.13: no file):** h1 `Save your recovery code`; no
  lede; one artefact labelled `Your recovery code` in the 10 px caps oxblood
  label role; the code in the mono code role
  (`clamp(1.05rem,4.2vw,1.35rem)`/1.5/.06em on `--panel`, 11.52:1,
  `user-select:all`, wraps anywhere); then D-6's row (“One recovery code is the
  way back…”) verbatim, and it is the page's one explanation — “This is the only
  time the code is shown.” is deleted with the lede. There is no download and no
  file label; the region is named after the code alone
  (`aria-labelledby="recovery"`).
- **The saved tick gates the exit (D6-A).** The control is one primary button,
  visible and disabled, enabled on the tick. The comp carries no script
  (`§18`), so the attribute is not flipped at run time: the one form to `/`
  holds two buttons and CSS swaps them on `#saved:checked`. Before the tick the
  disabled one is drawn (opacity .38, `cursor:not-allowed`, `disabled`,
  `aria-disabled="true"`, `aria-describedby="saved-label"`) and the enabled one
  is `display:none`; on the tick the disabled one goes and the enabled one is
  `inline-flex`. Measured at 390 and 1440: before, the visible button is
  354×44 (340×44 at 1440) at opacity .38, `disabled=true`; after, the visible
  button is the same box at opacity 1, `disabled=false`, and a click is a GET to
  `/`. `visibility:hidden` is gone; the quiet link is gone. `.actions-gate`
  puts the control 8 px under the saved row, so the reason is within 8 px.
  It is the only control on the page, so it is the one dark control in either
  frame; there is no download to take or yield the fill.
- The checkbox is drawn, not native: an 18×18 `--paper` box with a 1 px
  `--edge` border, a 10×10 ink mark when checked, and a 2 px ink ring on the
  label at 3 px offset when the input is focused. Its text span carries
  `id="saved-label"` so the disabled exit names its reason.

## 16. The three emails

- **Form:** one 560 px column, body 17 px/1.55 system serif, 66 ch, left
  aligned, plain text first. The comp renders the message as the reader meets
  it at 390 and 1440 (soft-wrapped); no HTML card, no image, no pixel.
- **Invitation:** the register URL is the one action; the body is
  `templates/emails/invite.txt` with the code filled — the six-character code,
  shown as one block (`ABCDEF`) — including “Bring one real thing…” and the
  alpha footer. From/Subject are the table's. The code is a printed value, not
  a second action.
- **Confirmation:** the one named exception to the footer rule. The body is
  exactly the link and the ignore sentence:
  `Hello,` / `Open this link to confirm your email:` / `{{CONFIRM}}` /
  `If you did not register, ignore this message.` / `— Odile`. No
  “the machine is built and starts itself” (that half moved to the landing),
  no footer, no expiry. The exact bytes are ODL-1003's (`t_a2ac426c`).
- **Ready:** unchanged: the machine URL, the report URL, the measurement, the
  tokenless first-visit link, D-7's check line, the reset page, the guide, the
  sign-off and the alpha footer. Five printed addresses, one action.

## 17. Forms, focus and states

- **Rhythm:** label 18/600 with 8 px to its field; fields 44 px of content
  plus the 1 px underline (45 px measured), 16.8 px
  text, bottom border 1 px `--edge`, padding 9 px 2 px 11 px; 16 px between
  fields; 24 px from the last field to the button; the error 8 px under its
  field (16 px gap − 8). The persistent hint sits 8 px under its label, 16 px
  `--soft`.
- **Focus:** 2 px solid ink at 3 px offset on every control; inputs also show
  it on `:focus` and take an ink bottom border. `:focus-visible` only for
  links and buttons, so a pointer click does not paint a ring. The walk at 390
  runs to the wrap, not to a fixed stop count (`probe.py` follows focus until
  it returns to the skip link, cap 40): `register-empty` is 14 stops — skip
  link → wordmark → code → email → password → confirm → consent → terms →
  privacy → Create account → the four footer links (`odile.fyi`, Questions,
  Privacy, Terms) — and `account-ready` is 16: the skip link and wordmark, the
  state's three controls, the settings block's eight (the two reset links, the
  email form's three, the delete form's three), then the three footer links.
  Every stop paints the 2 px ink ring; the consent row's and the first-visit
  saved-code row's ring is on the label because the native box is the visually
  hidden input, and the report card's scrollable `<pre>` — a region the
  browser makes tabbable — takes the same ring (`pre:focus-visible`,
  `build.py:168`; `probe.json` `checks.tab_order`,
  `checks.user_invalid.consent_ring`).
- **Hover/active:** primary fill `--ink-hover` `#2A241C`, no transform, no
  shadow; secondary `rgba(28,24,19,.05)` fill and ink border; quiet underline
  goes to ink at 1 px.
- **Disabled:** opacity .38, `cursor:not-allowed`, a visible reason within
  8 px; never the only signal. (No comp state uses it; the demo preview does.)
- **Checkbox:** the drawn box above; the label row is the 44 px target; the
  ring is on the label.
- **Form-level vs field error:** a field error is `.err` 8 px under its field,
  `id=<field>-err`, `aria-describedby` joined to the hint; a form-level error
  is `id=notice`, 16 px above the action, `role=alert`, and never shares the
  field's `aria-describedby`. One alert per state (`probe.json` alerts ≤ 1).

## 18. Script-free at this cut

Every state in this comp is a server-rendered form: `probe.json`
`summary.scripts: [0]`, zero `http(s)` resources, no cookie set by the comp.
The only pre-submit feedback is CSS (`:user-invalid`, `:user-valid`) plus the
persistent hint; the server's 422/401/410/404 answers carry the sentences. The
form keeps `novalidate` so a native bubble never replaces the brand's line.
The `<details>` element is not used; nothing hides behind a click. A public
page may carry first-party script from 2026-12-29 (`BRAND.md` §Interaction);
this comp stays script-free, and every task in the flow completes with script
disabled.

## 19. Motion

No transition is needed for this flow. The one permitted motion is the 180 ms
colour change on a control (`--motion-base`); under
`prefers-reduced-motion: reduce` it is `0s` and scroll behaviour is `auto`
(measured: `checks.reduced_transition: "0s"`, `reduced_scroll: "auto"`). No
spinner, no progress rule on the account page: the state is the feedback.

## 20. Accessibility record

| Role | Colour | Background | Ratio |
|---|---|---|---|
| h1, record value, machine, field label, quiet label, primary label | ink `#1C1813` / paper label on ink | paper `#EADFC4` / ink | 13.33 |
| lede, note, trial, footer link, consent label | soft `#4A4136` | paper | 7.55 |
| record label | soft | card `#F2E9D4` | 8.27 |
| record value, machine value | ink | card | 14.61 |
| PASS state line | ink | panel `#DDD0AE` | 11.52 |
| FAIL state line | error `#6E2A2A` | panel | 6.76 |
| error line (field or form) | error | paper | 7.82 |
| recovery code | ink | panel | 11.52 |

`probe.json` `summary.contrast_below_4_5: []` — every role on every state is
at or above 4.5:1, measured off the composited pixel, not the token.
`targets_under_44: []`; one h1 per state; every form field has a label; every
state is keyboard reachable; the skip link is first; the CSS states are
measured (`checks.user_invalid`: `:user-invalid` true with an `#6E2A2A`
underline, `:user-valid` true with ink, the consent label's 2 px ink ring); no
meaning is carried by colour alone (PASS/FAIL, error words, “Building.” are all
words).

## 21. What the builder must not do

- Add a second filled control, a status pill, a spinner, a progress bar or a
  fake machine window.
- Add a kicker or eyebrow above the h1.
- Put a lede, note or money notice back on `/register`; the page is one thing.
- Reintroduce the confirm button or a “waiting” screen.
- Put the confirm footer back, or the “machine is built and starts itself”
  sentence in the confirmation email.
- Use a cookie, a third-party request, inline or third-party script, or a
  live validation checklist on these pages.
- Set the record as a white card, a bordered box, or a table with a coloured
  state cell.
- Put the machine address in a paragraph when the record is present; it is a
  mono value in the record.
- Re-word D-13, D-15, D-16 or D-17; use the sentences as shipped.
- Move the primary action below the fold with decoration. (The form pages'
  action follows their own fields; the measured ends are in §4.)

## 22. Evidence and re-run

```sh
/usr/bin/python3 docs/design/first-hour/build.py
/usr/bin/python3 docs/design/first-hour/probe.py > docs/design/first-hour/probe.json
/usr/bin/python3 docs/design/first-hour/shoot.py     # 1440/390 frames, HQ-only
/usr/bin/python3 docs/design/first-hour/vision.py <png> …   # Qwen3-VL only
```

- `probe.json` — geometry, contrast, tab order, reduced motion, copy census.
- `vision/raw.json` — the Qwen pass on ten frames (eight at the first cut; the
  two confirm answers were added after review round 1).
- `docs/brand/shots/first-hour/states/` — 66 viewport frames plus full-page
  frames at 1440 and 390 (HQ-only; PNGs are not committed because the leak
  scanner reads binary as text).
- `docs/brand/shots/first-hour/references/` — the six reference frames,
  `references.json`, `flow.json`.

## 23. Recorded reductions and open items

- **D-15 leaves `/register`.** Savio's one-thing register carries no lede, so
  the register page no longer carries D-15's sentence. The row still lives on
  the first-visit page and the invitation; the Product Lead records the surface
  change on `t_20f63b09`. No `docs/CLAIMS.md` row moved.
- **Two new labels:** “Open the first-visit page” and “Write to help@odile.fyi”
  on `/verify`; both are labels, not claims. The `confirm-used-ready` action
  “Open your machine” reuses the shipped account label.
- **The invitation code** is illustrative: the invitation comp fills `ABCDEF`
  (the one block a reader gets) and the register's typed error value is
  `ABCD-EF`, which the normaliser also accepts; the mechanism call is six
  characters shown as one block and belongs to ODL-1002's
  code path. Its `code_prefix` must be 2 characters, or the console stores the
  whole code in plaintext.
- **The confirm GET spends the token**; a mail scanner's prefetch confirms the
  email. Named and accepted by the Product Lead; the spec does not hide it.
- **The scanner sentence in `BRAND.md` §Confirmation** is inverted by this
  change; the sheet's edit is in this card (§Email).
- **Qwen's defect list** is a describer's; every geometric claim in it was
  checked. The real fixes it prompted: 16 px between a stacked primary and
  secondary at 390 (was 8), and the `/verify` column to 760 px.
