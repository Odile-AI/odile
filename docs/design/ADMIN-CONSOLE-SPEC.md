# The admin console — design spec and comp

**Card:** ODL-1033 (A6) · **Status:** comp for the build card ODL-1034 ·
**Comp:** `docs/design/admin-console/` — `states/` (42 files), `directions/`
(3), `probe.json`, `vision/raw.json`, `references.json`, `shots/` ·
**Measured:** 9 December 2026, Chromium 1208 at `device_scale_factor` 1 ·
**Review:** the verifier; `Brand: pass` on this card names this pack and the
`BRAND.md` change-log row of 2026-12-09.

The comp is the build's parent. A builder implements a state by opening its
file in `states/`, not by reading this prose. Every value here is either a
`file:line` in `build.py` or a measured value in `probe.json`; the two are the
contract. Where this spec and
`docs/product/DECISION-admin-console-redesign.md` differ, the memo wins; where
this spec and `docs/product/ADMIN-FEATURE-AUDIT.md` differ on *scope*, the
audit wins (it adds nothing).

---

## 0. The decision in one page

The console is an operator's tool, not a document: three top-level views and
one account detail, server-rendered with **zero JavaScript**, CSP unchanged
(`default-src 'none'; style-src 'unsafe-inline'; …`), `noindex` on every path.

| Tab | GET path | The one job | Row link |
|---|---|---|---|
| **Accounts** | `/admin` | find an account, then open it | every row → `/admin/accounts/<id>` |
| **Invitations** | `/admin/invitations` | mint a code, read the list, revoke one | the revoke control is in its row |
| **Log** | `/admin/log` | read what was done, by whom, when | none (the account is text) |
| *(no tab)* | `/admin/accounts/<id>` | act on one account: re-point its email, delete it | — |

The tab labels are exactly **Accounts**, **Invitations**, **Log**, in that
order. The detail is a row's destination, never a tab. `<id>` is
`accounts.id` (an integer). The five POST paths are unchanged:
`/admin/repoint`, `/admin/delete`, `/admin/codes`, `/admin/codes/revoke`, and
`/account/signout`.

**Savio's 2026-12-09 column names are exact.** The Accounts table heads its
third column **Status**, its fourth **Email**, its fifth **NEAR AI API Key**.
The first cell stays the account's email; the Designer heads that column
**Account**. *The choice, recorded:* **Account**, because the account's
identity is its email and the word *Email* is already the confirmation
column's fixed label. The six data are unchanged (email, machine state,
confirmation state, key label and first characters, credit used and read
time, the NEAR AI console link) and the five actions survive (re-point,
delete, mint, revoke, sign out). No column and no action is dropped.

**No additions.** `docs/product/ADMIN-FEATURE-AUDIT.md`'s A6-now set is
empty; the comp adds no view, field or action. The operator jobs outside the
console (pool, heartbeat, support grants, upgrade windows, purge, suspend,
trial end, the tenant URL, the failure reason) stay outside it with the homes
and versions the audit names.

**The direction.** A — the app shell with one job per view — is chosen. B —
the memo's one page with a sticky jump nav and every job stacked — is built
and rejected. The measured reason is §13.

---

## 1. What was measured, and how

- **Frames.** Every state at 1440×900 and 390×844, `device_scale_factor` 1.
  320×640 is measured for overflow only. A 1440-wide viewport screenshot and
  a 390-wide one are in `shots/`; the full set is HQ's
  `docs/brand/shots/admin-console/`.
- **Probe.** `probe.py` → `probe.json`. Per state and width: `scrollWidth −
  clientWidth`, `scrollH`, h1 computed size/line-height/box, the tab links
  and their `aria-current`, the counts box, the filter form's method/action/
  params, the table box/row count/caption/`scope` count, the pager, the
  record box, every button's box and fill, every control's target size, every
  field's label/`aria-invalid`/`aria-describedby` and, when it has one, its
  error line's box and gap, the h1 count, script count,
  alerts, status roles, external URLs, and the tab order at 390 with each
  stop's focus ring. Contrast is sampled off the render: every glyph is made
  transparent, the page is shot, and the modal pixel behind each role's own
  box is read against the role's computed colour.
- **Vision.** `vision/raw.json`, Qwen3-VL-30B-A3B-Instruct only (the Private
  TEE model). It is a describer, not a ranker; its defect list was read as a
  signal and every geometric claim in it was checked against `probe.json`.
- **Copy.** `probe.json`'s `copy_missing` census. Every visible sentence is
  resolved against this spec, `docs/CLAIMS.md`, `BRAND.md`, `app.py`,
  `web/admin.html` and the email templates. The census never walks out of the
  tree, so a worktree and a clean clone answer the same question.
- **References.** `references.json`, measured at both widths on 2026-12-09
  where reachable; login-gated pages record the wall actually reached and the
  vendor's docs (§14).

**The result, measured:** 42 states. `probe.json` measures each of them at
1440/390/320 (126 geometry measurements) and `shots/` carries the 84
committed viewport frames (42 × 1440 and 390); the full-page set is HQ's.
`overflow` is empty (0 px at 320, 390 and 1440 in every state); every control
is at least 44×44 px at 390 and 320; no state has more than one filled
control; scripts are `0` in every state; every table has a caption and one
`scope="col"` per column; every state carries two references; the lowest
measured contrast on any role is **7.55:1** (`--soft` on paper); focus order
at 390 is the reading order and every stop paints the 2 px ink ring at 3 px
offset.

---

## 2. The shell — the first operator-app surface

The console is paper, not a gallery: no painting, no card behind the table, no
second frame. It is an *app shell* in the document shell's type roles (24 px
wordmark, page-title h1, `1.34rem`/600 section titles) and its own geometry:

| Surface | 1440×900 | 390×844 |
|---|---|---|
| Stage | 1180 px max, inset 24 px; content box 1132 px | inset 18 px; content 354 px |
| Masthead | one row: wordmark, tabs, Sign out; 56 px min-height, 1 px `--line` under | two rows: wordmark + Sign out, then the tabs on their own row; the same hairline under the tabs |
| Wordmark | Cormorant 24 px / 500 / −.03em / .88, 44 px target | same |
| Tabs | 16 px / 400; current is 600 + a 2 px `--ink` underline at the rule + `aria-current="page"`; each 44 px tall, at least 44 px wide | same, wrapping to more rows at 200 % text rather than shrinking |
| h1 | `clamp(2.5rem,5vw,4.1rem)` — 65.6 px / 500 / 1.02 / −.025em | 40 px (the clamp's floor) |
| Counts | 16 px `--soft`, 66ch, 24 px under the h1 | same |
| Footer | `Your account · odile.fyi · Log`, 16 px, 44 px links | same |

Measured on `accounts-eleven`: h1 box `[154,120,1132,67]` at 1440 and
`[18,138,354,41]` at 390; the filter bar `[154,244,1132,95]` /
`[18,237,354,231]`; the table `[154,363,1132,949]` /
`[18,491,354,2875]`; page height 1,620 / 3,759 px. The skip link is the first
tab stop on every view. Sign out is a secondary button, never the page's one
primary.

**One filled object per screen.** The list views have none (their action is
the row); Invitations' mint is the one filled control; the account detail's
Re-point is the one filled control; the delete is secondary. The signed-out
page and the 403 are the shipped pages (§9).

---

## 3. Type, colour, spacing

No palette or face is invented. The values are `BRAND.md`'s tokens:

- Display: Cormorant Garamond (embedded subset, copied from `web/admin.html`);
  text: the platform text serif; machine values: the system mono stack.
- `--paper #EADFC4`, `--ink #1C1813`, `--soft #4A4136`, `--card #F2E9D4`,
  `--panel #DDD0AE`, `--line rgba(28,24,19,.18)`, `--line-soft
  rgba(28,24,19,.10)`, `--edge rgba(28,24,19,.55)`, `--error #6E2A2A`,
  `--ink-hover #2A241C`.
- The 4 px scale: 4/8/12/16/24/32/48/64. Page section gap 32 (390) / 48
  (1440); panel padding 18 (390) / 24 (1440); field gap 16; label-to-field 8
  in both label roles.
- Type roles used: *Page title* (h1), *Section title* (h2, 21.44 px/600/1.2),
  *Product body* 18 px/1.6, *Product help* 16 px/1.6, *Empty/loading line*
  17 px, *Table label (text caps)* 12.16 px/600/.05em, *Mono body* 12.5 px/1.55,
  *Primary/Secondary button* 10 px caps/.28em, *Quiet button* 10 px caps/.20em.
  Body never below 14 px on the 390 card; the table's stacked cell labels are
  13 px, a label, not prose.
- **Two label roles, both from `web/odile.css`; the page declares neither.**
  The filter bar (`/admin`, `/admin/invitations`, `/admin/log`) takes the
  sheet's `.label--caps`: 10 px/600/`.24em`, uppercase, `--soft`, 8.00 px above
  its control, **8.27:1** on `--card` and **7.55:1** on `--paper`
  (`BRAND.md` §Component states, *Filter bar*); its band is 97.52 px at 1440 and
  235.52 px at 390. A form in the page column (mint, re-point, delete) takes
  the sheet's plain label — 18 px/600/`--ink`, normal case — as
  `COMPONENTS-SPEC.md` §6.3 gives a form in the page column.
- Numbers are tabular and mono; the times, machine ids, key prefixes and
  money are mono. A short machine value never wraps inside its token; the
  long email wraps inside its own cell with `overflow-wrap:anywhere`.

**Contrast, measured off the render (probe.json `contrast`):** the lowest of
any role in any state is 7.55:1 (`--soft` on paper — counts, notes, table
labels, the pending chip; the stacked cell label at 200 % text is the same
7.55:1). Ink on paper is 13.33:1; ink on `--card` 14.61:1 (the ok chip and the
record's values); `--error` on paper 7.82:1 (the bad chip, the field error on
the record); `--error` on `--card` 8.57:1 (the field error inside the mint
panel); the paper label on the ink button 13.33:1. No role is below 4.5:1;
the h1 is large text and clears 3:1 by the same measurement.

---

## 4. Components

### 4.1 Tab nav

Three real `<a>` links in one `<nav aria-label="Console views">`. The current
tab carries `aria-current="page"` **and** the 2 px ink underline; the word
itself is the label, so meaning never rests on colour. Each link is at least
44×44 px; the underline sits on the masthead's hairline. No tab is a button,
no tab needs JavaScript, and no fourth label exists.

### 4.2 Counts line

One sentence under the h1, `--soft`, 66ch. It is a reconciliation of the rows
the table renders, never a second query:

- Accounts, unfiltered: `11 accounts · 6 confirmed · 0 live machines`
  (the measured baseline). Filtered: `1 of 11 accounts · 1 confirmed · 1 live
  machine`. Singular and plural are correct: `1 account`, `1 machine`.
- Invitations: `18 codes · 1 outstanding · 10 redeemed · 4 revoked · 3
  expired`; filtered: `0 of 18 codes · 0 outstanding · 0 redeemed · 0 revoked
  · 0 expired`.
- Log: `22 lines · newest first`; filtered: `6 of 22 lines · newest first`.

### 4.3 Filter bar — a plain GET form

A `--card` band, 1 px `--line`, 16/24 px padding, labels above controls, one
secondary `Filter` button and a quiet `Clear` link when anything is set. The
form is script-free at this cut; its method is `get`; every control is 44 px.

| View | Parameter | Values | Default | Match |
|---|---|---|---|---|
| Accounts | `q` | free text | empty | case-insensitive, trimmed substring of the email **or** `accounts.slug` |
| Accounts | `state` | `all`, `unconfirmed`, `queued`, `building`, `failed`, `live`, `bound`, `not-bound` | `all` | the bucket `machine_state()` paints |
| Accounts | `sort` | `email`, `credit` | `email` | case-insensitive email; numeric used credit; no key sorts last both ways |
| Accounts | `dir` | `asc`, `desc` | `asc` | applies to `sort` |
| Accounts | `page` | integer ≥ 1 | `1` | 50 rows |
| Invitations | `state` | `all`, `outstanding`, `redeemed`, `revoked`, `expired` | `all` | `code_state()` |
| Invitations | `page` | integer ≥ 1 | `1` | 50 rows, newest minted first |
| Log | `action` | `all` + the distinct `admin_log.action` strings | `all` | exact |
| Log | `actor` | `all` + the distinct `admin_log.actor` strings | `all` | exact |
| Log | `page` | integer ≥ 1 | `1` | 50 rows, newest first |

Every sort link and pager link preserves the parameters it does not change
(`probe.json` `checks.filter_contract`: `state=live` survives both sort links
and `Clear` returns `/admin`). `page` past the last answers the last page,
not a 404. The URL is the view: Back from a detail returns the filtered list,
and every view is bookmarkable.

### 4.4 Data table

One `<table>` per list, `table-layout: fixed`, a **visible caption** above the
header row, one `<th scope="col">` per column. The caption says what the table
is and how it is sorted or filtered (`Sorted by account, A to Z.`, `Filtered
to live machines.`, `No search match.`). The header row uses the document
table label role; body cells are 16 px/1.5. The row's hairline is `--line`;
the last row has none.

The sortable headers are links with `aria-sort` on the current column and an
arrow glyph (`↑`/`↓`) beside the word, so the direction is text and glyph, not
colour. Their targets are 44 px.

At the table's own width (`@container tablecol (max-width: calc(42rem -
1px))` — 672 px at a 16 px root, 1344 px at a 32 px root) the table becomes
labelled records: the header row moves off-screen, each row is a block with
its own 13 px label before each value, and the row link grows. At 390 the six
data stack; at 1440 with 200 % text the table also stacks rather than
overflow. `probe.json` records 0 px overflow at 320, 390 and 1440 in every
state, including the two text-200 states.

### 4.5 State chips

A chip is a `<span>` with the state's word in 12.5 px mono inside a 1 px
border. The **word is the signal**; tone is supplementary:

- `ok` (ink text, `--edge` border, `--card` fill): `Confirmed`, `active to
  2027-01-08`, `outstanding`, `redeemed`.
- `bad` (`--error` text and border, paper fill): `order failed`, `build
  failed`, `expired`, `revoked`, `delete` (the Log's action chip).
- `pending` (`--soft` text, `--line` border, paper fill): `Unconfirmed`,
  `waiting for confirmation`, `queued`, `building`, `not bound`.

No chip is a control; no state is carried by colour alone.

### 4.6 Row link and row action

- **Accounts:** the first cell (the email) is the row's link to
  `/admin/accounts/<id>`; the last cell is the one per-row secondary action,
  `Open`, which is the account's NEAR AI console link (`target="_blank"
  rel="noopener"`, `aria-label="Open the NEAR AI console for <email>"`). Two
  links per row, both 44 px.
- **Invitations:** the last cell holds `Revoke` for an outstanding code; it
  is a quiet 44 px link to `/admin/invitations?confirm=<prefix>`. The confirm
  panel carries the one POST form and `Keep it`; a redeemed, revoked or
  expired row has no revoke control.
- **Log:** no row link; the Account cell is text, and a line whose account was
  deleted still prints the address the delete wrote.

### 4.7 Pager

`Previous · 1 2 3 4 · Next` inside `<nav aria-label="Account pages">` (or
`Invitation pages` / `Log pages`). The current page is 600 weight, underlined
and `aria-current="page"`; `Previous`/`Next` are spans (not links) at the
ends. Every target 44 px; wraps at 390 without overflow. 50 rows per page.

### 4.8 Empty state

One sentence, one action, nothing else, inside the table's own full-width row
so the caption and headers remain. The sentence names what is missing; the
action is the next thing the operator can do:

| View | Sentence | Action |
|---|---|---|
| Accounts, none | `No account has registered yet.` | `Invitations` → `/admin/invitations` |
| Accounts, no search match | `No account matches “zzz”.` | `Clear` → `/admin` |
| Accounts, no state match | `No account is live.` | `Show all` → `/admin` |
| Invitations, none | `No code has been minted yet.` | the mint form above is the action |
| Invitations, no state match | `No code is outstanding.` | `Show all` → `/admin/invitations` |
| Log, none | `No admin action has been logged yet.` | `Mint an invitation` → `/admin/invitations` |
| Log, no filter match | `No line is a delete.` | `Show all` → `/admin/log` |

Two of these sentences are rules the build renders when a filter answers
nothing, not states this pack shoots: `No account is live.` (accounts,
`state=live`, 0 rows) and `No line is a delete.` (log, `action=delete`, 0
rows). The comp's `accounts-filter-live` and `log-filtered` carry one row and
six rows; a 0-row answer follows the shipped empty pattern that
`accounts-no-match` and `invitations-no-match` shoot — one sentence, one
action, inside the table's full-width row, caption and headers kept.

### 4.9 Notices and errors

- A success or page-level notice is `role="status"`, one `p.ok` line (19.52 px
  italic) or a `.notice` block with a 2 px `--edge` left rule. It sits above
  the form it belongs to. `p.ok` is the paragraph role and `.chip.ok` the chip
  tone: two classes, two roles, so the success line's margin never lands on a
  chip.
- A field error is `.94rem` italic `--error` **8 px under its field**, inside
  the field's own column so the submit button stays level with the input and
  never beside the error (measured `err_gap` 8 at 1440 and 390 on
  `invitations-error-zero`; `probe.json`
  `states.invitations-error-zero.fields[0].err_gap`), with
  `aria-invalid="true"` and `aria-describedby` pointing at it; the field keeps
  the value and the invalid underline is `--error`. The error states put
  `autofocus` on the invalid field.
- A failed destroy is a page-level line above the delete button, not the
  field's line: `The provider refused the destroy: HTTP 409. The account was
  not deleted.`
- `Already deleted.` is the second delete's answer; no second log line.
- The 404 says `No account has that id.` with `It may have been deleted, or the
  id was never an account.` and one link back.

### 4.10 Forms and buttons

Primary (`--ink` fill, `--paper` label, 10 px caps, `.28em`, 44 px, 340 px
wide at ≥561, full width at ≤560); secondary (transparent, 1 px `--edge`);
quiet (no box, 10 px caps, `.20em`, 1 px `--edge` underline, 44 px). The
delete and revoke are never filled. A form's label is never a placeholder;
every field has a visible label and a 44 px min-height. No `letter-spacing`
on an input.

---

## 5. Accounts — `/admin`

- h1: `Accounts.`
- Counts: §4.2.
- Filter bar: `Search` (`q`, placeholder `Email or slug`), `Status`
  (`state`), `Filter` (secondary), `Clear` (quiet, when set).
- Table caption: the sort/filter sentence. Columns, exactly:
  **Account**, **Status**, **Email**, **NEAR AI API Key**, **Credit**,
  **Console**. The first cell is the row link. The Status cell is the machine
  id (mono) and the `machine_state()` word as a chip, joined by ` · `; the
  measured strings include `— · order failed`, `— · not bound`,
  `odl-8f2c1a · active to 2027-01-08`, `— · waiting for confirmation`,
  `— · queued`, `<id> · building`, `<id> · build failed`.
- Email cell: `Confirmed` / `Unconfirmed`.
- Key cell: `<label> · <first six characters>` in mono, or `—`.
- Credit cell: `spent $0.011749728 of $10 at 09:12Z`, or `unknown — last read
  09:12Z`; never `0` when the read is missing.
- Console cell: `Open`.
- Sort: Account and Credit headers; default email asc.
- Empty, no-match and state-match rows: §4.8. The legend under the table is
  the shipped sentence: `Machine state is the HQ record, not a live read from
  Servury. Active means the machine's first visit was recorded and the tenant
  record names it; not bound means the account says ready but the tenant record
  does not name its machine.` Under it: `Credit is the provider's own read of
  each key, taken every five minutes.`
- 390: the filter stacks; the table stacks (§4.4); the page never widens.
- 200 % text: `states/accounts-text200.html`; root 32 px; the page title is
  held at `clamp(1.75rem,6vw,2.5rem)` (56 px at 390, 80 px at 1440), the body
  doubles, the table stacks at both widths, and `scrollWidth − clientWidth`
  is 0 at 320/390/1440.

---

## 6. Invitations — `/admin/invitations`

- h1: `Invitations.`
- Counts: §4.2.
- Mint: one field, `Days until the code expires` (number, 1–30, blank 14,
  placeholder `14`), and the one filled `Mint a code`. Note: `One code per
  person, handed over by hand. A code works until its expiry, unless it is
  redeemed or revoked first.`
- The mint's answer is the one-time block: `The invitation, ready to send.`,
  the whole invitation in a `<pre class="invitation">` (`user-select:all`,
  `pre-wrap`, 17 px text face, 66ch), then `This is the only time the code is
  shown. It expires at 09:04:11 UTC on 22 December 2026.` It is the only place
  the plaintext is painted.
- Validation: `Use a whole number of days between 1 and 30.` under the field,
  in the field's own column (8 px; `invitations-error-zero` measures the same
  at both widths), `aria-invalid`, value kept; `0`, `31` and `abc` all produce
  it (`invitations-error-zero`, `-31`, `-nonnumeric`).
- The mint form carries `novalidate`, exactly as the shipped form does
  (`app.py:3135`), so native constraint validation never blocks `0`,
  `31` or `abc` before the server answers; it posts to
  `/admin/codes#invitations` with `days` as its only field. The view's own
  filter is the GET form `/admin/invitations` with `state`
  (`probe.json` `states.invitations-mixed.filter_form`).
- Filter: `State` (`all`, `outstanding`, `redeemed`, `revoked`, `expired`),
  `Filter`, `Clear`.
- Table caption: `Newest minted first. The prefix names a code; the plaintext
  is shown once, at the mint.` Columns: **Code**, **Minted**, **Expires**,
  **State**, **Redeemed by**, **Action**. The Code cell is the two-character
  prefix in mono; the times are the operator time (`09:04:11 UTC on 8 December
  2026`); State is a chip; Redeemed by is the address or `—`; Action is
  `Revoke` on an outstanding row only.
- Revoke confirmation: `GET /admin/invitations?confirm=<prefix>` renders one
  panel above the table — `Revoke the code AB? The code stops working now.`,
  the one POST form (`POST /admin/codes/revoke`, hidden `prefix`) with the
  secondary `Revoke the code`, and the quiet `Keep it` back to the list. The
  row's own action is empty while the panel is open. A successful revoke
  answers `The code AB is revoked.`; a redeemed/expired code answers its
  shipped sentence.
- Empty and no-match: §4.8.
- 390: the mint, the panel and the table stack; the table's long redeemed-by
  address wraps inside its cell; the six-character code is one block.

---

## 7. Log — `/admin/log`

- h1: `Log.`
- Counts: §4.2.
- Filter: `Action` (all + `delete`, `repoint`, `mint`, `revoke`), `Actor`
  (all + the distinct actors), `Filter`, `Clear`.
- Table caption: `Every console action, newest first.` Columns: **Time
  (UTC)**, **Actor**, **Action**, **Account**. Time and Actor are mono; Action
  is a chip; Account is text (no link), and a row whose account was deleted
  still prints the address the delete wrote (`deleted.tester@example.com` in
  the comp). Newest first; 50 lines per page.
- Empty: §4.8. `No admin action has been logged yet.` with `Mint an
  invitation`.
- 200 % text: `states/log-text200.html`; the table stacks, 0 px overflow.

---

## 8. Account detail — `/admin/accounts/<id>`

- h1: `Account.` The object's identity is the first line of the record: the
  email in 18 px `--ink` with `overflow-wrap:anywhere`, beside its `Confirmed`
  / `Unconfirmed` chip. *The choice, recorded:* the memo §2.1 row names the
  detail's subject as `the account's email`, and that is the record's identity
  line, not the h1 string. The h1 keeps the view-name family (`Accounts.`,
  `Invitations.`, `Log.`, `Account.`) and the email is the object's first line
  at 18 px ink, so the two agree on what the page is about without putting a
  254-character address in the largest type on the page.
- The record is the one `--card` panel, 760 px / full width at 390, a
  two-column `<dl>` (14 rem label column at ≥701; stacked at ≤700). Its rows:
  **Account** (the email + confirmation chip), **Status** (machine id ·
  state chip), **Email** (the confirmation chip; the row answers "is the
  address confirmed"), **NEAR AI API Key** (label · prefix + `Open`),
  **Credit** (`spent … of … at …` or `unknown — last read …`), **Slug**
  (mono), **Backup** (`Last backup 04:12:00 UTC on 7 December 2026` or `No
  backup recorded`).
- Re-point: h2 `Re-point the email`; the shipped note
  `After the hand identity check: …`; fields `The account's current email`
  and `The new email`; the one filled `Re-point the email`. Success renders
  `The email is changed. The confirmation goes to ada.new@example.com; the
  notice to ada@example.com. The machine is untouched.` above the form
  (`?repointed=1`). Field errors are the shipped four: `No account has that
  email.`, `That is already the account's email.`, `That email already has an
  account.`, `That doesn't look like an email address.`; 8 px under the field,
  `aria-invalid`, value kept (`detail-repoint-error`, `-success`).
- Delete: h2 `Delete the account`; the shipped delete note; the qualified
  retention sentence `When your account is deleted, the encrypted backup, if
  there is one, is kept 30 days, then deleted. Odile can delete it, not read
  it.`; the backup line (`Last backup …` / `No backup recorded`); one field
  `The account's email, typed exactly`; the secondary `Delete the account`.
  The field is **empty on GET** — the shipped `{{DELETE_EMAIL}}` slot — and a
  failed destroy re-renders the typed value (`detail-delete-error`, the page
  line above the button); `detail-long-email` types the 254-character address
  so the field's own scroll is visible. A prefilled field would turn the typed
  confirmation into one click, so the comp's base states leave it empty.
  There is **no** `backup_choice` field and no second radio: the one action is
  `keep30`. A failed destroy is the page-level line above the button; a second
  delete says `Already deleted.`
- Deleted id: h1 `No account has that id.`, `It may have been deleted, or the
  id was never an account.`, one link `Back to Accounts`.
- 254-character email: `detail-long-email` and `accounts-long-email` wrap the
  address inside its cell/identity; the typed-email field scrolls inside
  itself; 0 px page overflow at 320/390/1440.
- The four states: ready/live (`detail-ready`), failed (`detail-failed`, the
  status chip `— · order failed`), not bound (`detail-not-bound`,
  `<id> · not bound`), unconfirmed (`detail-unconfirmed`, `Unconfirmed` +
  `— · waiting for confirmation`).

---

## 9. The 403 and the signed-out redirect

- **403** (`forbidden-403`): the existing page, byte-for-byte from
  `app.py`'s `render_admin(allowed=False)` — h1 `Not here.`, `The console
  belongs to the admin account.`, one link `Go to your account`. It is not
  redesigned. A non-admin's `/admin/accounts/<id>` is 403 before the id is
  looked up, so the path is not an id oracle.
- **Signed-out** (`signedout-redirect`): a 303 to `/login?signed-out=1`; the
  comp is the page that 303 lands on, rendered from `app.py`'s
  `render_account` + `signin_body(action="/login", signed_out=True)` and
  otherwise unchanged — h1 `Open your account.`, the note `You are signed out
  of this browser.`, the lede, the two fields, the one filled `Sign in`. The
  plain `/signin` page is **not** the comp: it carries neither the note nor the
  `/login` action (app.py:3264-3272, 4508-4511). The customer sign-in is not
  redesigned.

---

## 10. Stacking, 200 % text and targets

- 560 px: page inset 18; masthead two rows; filter fields full width; the
  record's `<dl>` one column; form buttons full width.
- The table's own container query (42 rem) stacks the table at 390 and at
  1440/200 %; the caption and headers stay in the DOM (headers move
  off-screen, each cell carries its visible label).
- 200 % text: `html{font-size:32px}` in the two text-200 states. The page
  title is held at `clamp(1.75rem,6vw,2.5rem)` so a view name stays on one
  line at 390; body text doubles; the tabs wrap rather than shrink; the table
  stacks; 0 px overflow at 320/390/1440.
- Every target is ≥44×44 px at 390 and 320, measured over every `a`, `button`,
  `input` and `select` in every state (`probe.json`
  `summary.targets_under_44` is empty).
- `prefers-reduced-motion: reduce` sets every transition and animation to
  none and `scroll-behavior: auto`; the only transition is the button's 180 ms
  background.

---

## 11. Focus order

The skip link is first, then the reading order; no positive `tabindex`.

- **Accounts:** skip → Odile → Accounts → Invitations → Log → Sign out →
  Search → Status → Filter → Clear (when set) → the two sort headers → each
  row's email link and `Open` → Previous/pager/Next → footer.
- **Invitations:** skip → masthead → the days field → Mint a code → State →
  Filter → Clear → each outstanding `Revoke` (or the confirm panel's
  `Revoke the code` → `Keep it`) → footer.
- **Log:** skip → masthead → Action → Actor → Filter → Clear → footer.
- **Detail:** skip → masthead → the record's `Open` → current email → new
  email → Re-point → typed email → Delete → footer.
- **403 / signed-out:** the shipped pages' own order; the skip link is the
  shipped page's first stop (the console's 403 is the existing document
  shell).

`probe.json` `checks.tab_order` records each stop at 390, and
`summary.focus_not_ringed` is empty: every stop paints `2px solid
rgb(28,24,19)` at 3 px offset.

---

## 12. The states

Every listed state has a file in `states/`, a 1440×900 and a 390×844 render
in `shots/` (full set in HQ's `docs/brand/shots/admin-console/`), and one
entry in `probe.json` at 1440/390/320. The two references in the third column
are the `<meta name="reference">` pair each file carries.

| State | File | What it proves | References |
|---|---|---|---|
| Accounts, empty | `accounts-empty` | the empty sentence and its one action | Linear · Stripe |
| Accounts, one row | `accounts-one` | singular counts and one record | Stripe · Tailscale |
| Accounts, eleven rows | `accounts-eleven` | the measured baseline: 11 accounts · 6 confirmed · 0 live machines | Stripe · Tailscale |
| Accounts, two hundred rows | `accounts-200` | 50 per page, page 1 of 4, the pager | Stripe · Linear |
| Accounts, 254-character email | `accounts-long-email` | the longest legal address wraps, no page overflow | Tailscale · Stripe |
| Accounts, filter on | `accounts-filter-live` | the counts reconcile (`1 of 11`), `Clear` restores the URL | Linear · Tailscale |
| Accounts, search no match | `accounts-no-match` | the no-match sentence and `Clear` | Linear · Vercel |
| Accounts, sort desc | `accounts-sort-desc` | `aria-sort`, the arrow, the caption | Linear · Stripe |
| Accounts, order failed | `accounts-order-failed` | the row reads `— · order failed` | Vercel · Tailscale |
| Accounts, not bound | `accounts-not-bound` | the row reads `<id> · not bound` | Tailscale · Vercel |
| Accounts, live machine | `accounts-live` | `active to 2027-01-08` and 1 live machine | Tailscale · Vercel |
| Accounts, deleted (backup kept) | `accounts-deleted` | the post-delete notice on `/admin` | Stripe · GitHub |
| Accounts, deleted (no backup) | `accounts-deleted-no-backup` | the no-backup notice on `/admin` | Stripe · Tailscale |
| Accounts, 200 % text | `accounts-text200` | 32 px root, stacked table, 0 overflow | Stripe · Linear |
| Invitations, empty | `invitations-empty` | the empty sentence; the mint is the action | Linear · Stripe |
| Invitations, one outstanding | `invitations-one` | one code, its chip, its revoke | Linear · GitHub |
| Invitations, mixed | `invitations-mixed` | 18 codes, four states as chips | GitHub · Linear |
| Invitations, minted | `invitations-minted` | the one-time block, the code, the expiry | Stripe · Linear |
| Invitations, revoke confirm | `invitations-revoke-confirm` | the confirm panel, the one POST, `Keep it` | GitHub · Linear |
| Invitations, 0 days | `invitations-error-zero` | the days error, `aria-invalid`, value kept | Linear · Vercel |
| Invitations, 31 days | `invitations-error-31` | the same error for 31 | Linear · Vercel |
| Invitations, non-numeric | `invitations-error-nonnumeric` | the same error for `abc` | Linear · Vercel |
| Invitations, no match | `invitations-no-match` | `0 of 18 codes`, the no-match sentence | Linear · Vercel |
| Invitations, long redeemed-by | `invitations-long-redeemed` | the 254-character address wraps in the cell | Tailscale · GitHub |
| Log, empty | `log-empty` | the empty sentence and `Mint an invitation` | GitHub · Linear |
| Log, 22 rows | `log-22` | Time/Actor/Action/Account, newest first | GitHub · Stripe |
| Log, filtered | `log-filtered` | `6 of 22 lines`, action=delete | GitHub · Linear |
| Log, deleted account | `log-deleted-account` | the first line's account was deleted and still reads | GitHub · Stripe |
| Log, 200 % text | `log-text200` | 32 px root, stacked table, 0 overflow | GitHub · Linear |
| Detail, ready/live | `detail-ready` | the record, the two actions, the backup line | Stripe · Tailscale |
| Detail, failed order | `detail-failed` | `— · order failed`, no machine | Vercel · Tailscale |
| Detail, not bound | `detail-not-bound` | `<id> · not bound` | Tailscale · Vercel |
| Detail, unconfirmed | `detail-unconfirmed` | `Unconfirmed` + waiting | Stripe · Linear |
| Detail, delete (backup) | `detail-delete` | the empty typed-email field, the button, `Last backup …` | Stripe · GitHub |
| Detail, delete (no backup) | `detail-delete-no-backup` | `No backup recorded` | Stripe · Tailscale |
| Detail, destroy failed | `detail-delete-error` | the page-level destroy line above the button | Stripe · Vercel |
| Detail, re-point error | `detail-repoint-error` | the field error and the ARIA pair | Stripe · Linear |
| Detail, re-point success | `detail-repoint-success` | the success notice and the new identity | Stripe · Linear |
| Detail, deleted id | `detail-deleted` | `No account has that id.` and one way back | Stripe · Linear |
| Detail, 254-character email | `detail-long-email` | the identity wraps; the typed field scrolls | Tailscale · Stripe |
| 403 | `forbidden-403` | the shipped refusal, unchanged | GitHub · Linear |
| Signed out | `signedout-redirect` | the shipped sign-in the 303 lands on | Linear · Vercel |

Five detail frames — `detail-delete`, `detail-delete-no-backup`, `detail-delete-error`, `detail-repoint-error` and `detail-repoint-success` — are the same page scrolled to the section the state is about, so the 390×844 and 1440×900 frame shows that panel; the full-page frame is in HQ's set and `probe.json` measures the whole page.

---

## 13. Two directions, and the measured choice

**A — the bench (chosen).** The app shell of §2: three tabs, one job per URL,
a counts line, a GET filter bar, a table whose first cell is the row's link
and whose last cell is one secondary action, chips for state, and the two
object actions on the object's page. Comp: `directions/a-accounts.html`,
`directions/a-detail.html`; the chosen pack is `states/`.

**B — the index (rejected).** The memo's one page: a sticky jump nav
(`Accounts · Invitation codes · Log · Re-point · Delete`), every job stacked on
one URL, the two destructive forms at page level, and the three lists without
row links or a URL-carried filter. Comp: `directions/b-console.html`.

**The measured reason.** On the same 11-account fixture, A's Accounts view is
**1,620 px** at 1440 and **3,759 px** at 390, and its account detail
(`directions/a-detail`) is **1,567** / **1,880 px** (`probe.json`
`directions.a-detail`; the `detail-ready` state frame is 1,905 px because it
carries its own fixture row). B is **5,626 px** at 1440 and **11,967 px** at
390. In B the
accounts table begins at y=**2,742** while the delete form ends at y=**951** —
the operator scrolls 1,791 px back up after finding the row, and 4,437 px at
390 — and the row is not a link, so the object's address is retyped. A's
Accounts screen carries the counts, the filter, the 11 rows and the row's
destination on one URL; its detail carries the object. B also has no URL for a
filtered list, so Back and a bookmark cannot return the operator's view. A
costs three URLs and a detail; B costs the same five jobs in one 5,626 px page.

**The direction's pair.** A was checked against **Stripe** (the list → detail
pair and the object-scoped action) and **Linear** (the URL is the view, the
filter is one quiet control). B was checked against **GitHub** (an index of
settings) and rejected because the index is not the job.

---

## 14. References

Seven named sources, measured at 1440×900 and 390×844 where reachable on
2026-12-09. `references.json` carries the full row: URL, docs URL, what was
actually seen, what the docs show, and the borrow/reject pair. The login-gated
ones say so; none is presented as seen.

| Source | URL | Seen / docs (1440 / 390) | Borrow | Reject |
|---|---|---|---|---|
| **Stripe Dashboard** | https://dashboard.stripe.com/customers | gated — the login page at both widths; docs `https://docs.stripe.com/dashboard/basics` measured h1 32 px / body 16 px | the object list → detail pair, the row as the link, actions on the object | money columns, saved filters, thousands-of-rows density |
| **Linear** | https://linear.app/docs/custom-views | measured docs: h1 32 / body 15 px, 0 tables | the URL carries the view; one quiet filter | saved views, boards, the dense issue row |
| **Vercel** | https://vercel.com/docs/deployments | measured docs: h1 48 / body 16 px | the state word plus its timestamp per row; the detail holds the controls | redeploy, promote, the domain picker |
| **Tailscale admin** | https://console.tailscale.com/admin/machines | gated — the sign-in shell at both widths; the docs URL redirected and measured h1 33.8 / body 13 px | machine state and expiry as text; the state filter derives from the cell | roles, device approval, users, suspend |
| **Grafana Play** | https://play.grafana.org/ | measured public JS app: no h1 at load, body 16 px, 0 tables | a public console proves the quiet shell at both widths | charts and the panel grid (memo §9) |
| **Metabase** | https://metabase.com/demo | measured landing: h1 30.96 / body 20 px; the demo app opens behind its button | the column header row and a caption that says what the table is | the query builder and arbitrary columns |
| **GitHub org settings** | https://github.com/settings/organizations | gated — the login page at both widths; docs `https://docs.github.com/en/organizations/managing-organization-settings` measured h1 40 / body 24 px | the append-only log as Time/Actor/Action/Account | orgs, teams, roles, a settings tree |

---

## 15. Copy inventory

The comp's exact strings. Every one is UI microcopy inside the existing rows
or a shipped string; none is a new public claim.

**Titles and headings:** `Accounts.`, `Invitations.`, `Log.`, `Account.`, `No
account has that id.`, `Not here.`, `Open your account.`, `Re-point the
email`, `Delete the account`, `The console.`

**Counts (literal examples; the digits are the data):** `11 accounts · 6
confirmed · 0 live machines`, `1 account · 1 confirmed · 0 live machines`, `3
of 11 accounts · 2 confirmed · 1 live machine`, `18 codes · 1 outstanding ·
10 redeemed · 4 revoked · 3 expired`, `0 of 18 codes · 0 outstanding · 0
redeemed · 0 revoked · 0 expired`, `22 lines · newest first`, `6 of 22 lines ·
newest first`, `50 of 200 accounts · 33 confirmed · 6 live machines`, `0 of
11 accounts · 0 confirmed · 0 live machines`, `0 of 18 codes · 0 outstanding ·
0 redeemed · 0 revoked · 0 expired`, `1 code · 1 outstanding · 0 redeemed · 0
revoked · 0 expired`.

**Captions:** `Sorted by account, A to Z.`, `Sorted by account, Z to A.`,
`Sorted by credit used, low to high.`, `Sorted by credit used, high to low.`,
`Sorted by account, A to Z. 50 accounts on each page.`, `Filtered to live
machines.`, `Filtered to failed accounts.`, `Filtered to not-bound accounts.`,
`Accounts, by email.`, `Invitation codes, newest minted first.`, `The log,
newest first.`, `Newest minted first. The prefix names a code; the plaintext is
shown once, at the mint.`, `No lines yet.`, `Every console action, newest
first.`, `Filtered to deletes.`, `Newest first; the first line's account was
deleted.`, `Invitation codes, newest first.`, `Accounts, by id.`, `The last
fifty console actions, newest first.`

**Empty states:** `No account has registered yet.`, `No account matches
“zzz”.`, `No account is live.`, `No code has been minted yet.`, `No code is
outstanding.`, `No admin action has been logged yet.`, `No line is a delete.`

**Chips:** `Confirmed`, `Unconfirmed`, `waiting for confirmation`, `queued`,
`building`, `build failed`, `order failed`, `not bound`, `active to
2027-01-08`, `outstanding`, `redeemed`, `revoked`, `expired`, `delete`.

**Controls:** `Filter`, `Clear`, `Search`, `Status`, `All states`,
`Unconfirmed`, `Queued`, `Building`, `Failed`, `Live`, `Bound`, `Not bound`,
`State`, `All codes`, `Outstanding`, `Redeemed`, `Revoked`, `Expired`,
`Action`, `Actor`, `All actions`, `All actors`, `Mint a code`, `Days until
the code expires`, `Revoke`, `Revoke the code`, `Keep it`, `Open`, `Sign out`,
`Previous`, `Next`, `Invitations`, `Show all`, `Mint an invitation`, `Back to
Accounts`, `The account's current email`, `The new email`, `Re-point the
email`, `The account's email, typed exactly`, `Delete the account`, `Email`,
`NEAR AI API Key`, `Credit`, `Console`, `Time (UTC)`, `Code`, `Minted`,
`Expires`, `Redeemed by`, `Backup`, `Slug`.

**Notices and errors:** `Deleted. The machine is back in the recycle pool, its DNS name and NEAR AI key are gone, and the encrypted backup is deleted by the daily timer after 7 January 2027.`, `Deleted. The machine is back in the recycle pool, its DNS name and NEAR AI key are gone. No backup was recorded for this machine, so nothing is kept and there is nothing to restore.`, `The invitation, ready to send.`, `This is the only
time the code is shown.`, `It expires at 09:04:11 UTC on 22 December 2026.`,
`Use a whole number of days between 1 and 30.`, `The code AB is revoked.`,
`Revoke the code AB? The code stops working now.`, `You are signed out of this
browser.`, `The provider refused the
destroy: HTTP 409. The account was not deleted.`, `Already deleted.`, `The
email is changed. The confirmation goes to ada.new@example.com; the notice to
ada@example.com. The machine is untouched.`, `That email already has an
account.`, `It may have been deleted, or the id was never an account.`

**Shipped sentences the comp keeps:** the re-point note (`After the hand
identity check: …`), the delete note (`The delete releases the machine to the
recycle pool — it is not terminated — …`), the retention sentence (`When your
account is deleted, the encrypted backup, if there is one, is kept 30 days,
then deleted. Odile can delete it, not read it.`), the accounts legend
(`Machine state is the HQ record, not a live read from Servury. …`), the
credit note (`Credit is the provider's own read of each key, taken every five
minutes.`), and the invitation note (`One code per person, handed over by
hand. …`).

---

## 16. What does not change

- **No public page, claim, email or tenant surface.** `docs/CLAIMS.md`,
  `web/`, `templates/emails/` and the release tree are untouched. The console
  is admin-only and `noindex`; no public claim covers it.
- **First-party script only where it earns its place; no cookie or
  third-party request.** Every state has 0 `<script>` at this cut; the CSP
  string is the shipped one; the only external URL is the
  NEAR AI console link the operator clicks (`https://cloud.near.ai`), and
  `Referrer-Policy: no-referrer` keeps the query text out of its Referer.
  `probe.json` `summary.scripts` is `[0]`.
- **The admin gate.** `_admin_account()` runs before any id or query parsing
  on every `/admin*` path; a signed-in non-admin gets the same 403; a
  signed-out request gets the same 303 to `/login`.
- **The delete is one `keep30` action.** No `backup_choice` field, no second
  radio; the qualified retention sentence and the backup line are the comp's.
- **The audit's A6-now set is empty.** No pool, health, support grant,
  upgrade window, purge, suspend, trial end, tenant URL or failure reason is
  added.

---

## 17. Evidence and gates

- This spec; `build.py` (the generator); `states/` (42 files); `directions/`
  (3); `probe.json` (42 states × 3 widths + 3 directions × 2); `shoot.py`
  and `shots/` (the pair for every state); `references.json`; `vision/raw.json`
  (Qwen3-VL-30B-A3B-Instruct).
- `tools/brand_lint.py` passes; `tools/claims_lint.py` is clean; `make check`
  is green on the card's head.
- The `BRAND.md` change-log row of 2026-12-09 names this pack and the five
  surface rules the direction moves (app-shell container, tab-nav role,
  data-table row action, filter-bar role, chip role). No palette, face,
  artwork or public sentence moved.
- `Brand: pass` on this card names this comp pack and that row.
