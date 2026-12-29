# Design debt — the convention register

**Status:** 2026-12-12 · **Owner:** Designer · **Rows:** `BRAND.md` §Brand
review, *The twelve convention rows* (ODL-1046) · **Baseline:**
`docs/evidence/design-quality-conventions.md` · **Program:**
`docs/product/DECISION-design-quality.md`.

This is the register of what each public surface ships today against the twelve
convention rows, and the card that closes each row. It is a census plus one
measured baseline, not a wish list: a row's line here is *static* (read from the
page's own source, at the head the census names) until a closing card measures
the page and replaces the line with the value. A row closes when a measured
verdict replaces its entry — never when a card is cut, and never by a sentence
that says it is fixed.

## 1. The census

Run at the seed commit `25259b89` over `web/*.html`, `templates/verify.html` and
`templates/status.html` (18 files: the register's seventeen rows plus
`templates/status.html`). Four signatures, the ones that measure the component
the rows test:

```sh
grep -l 'letter-spacing:\.28em' web/*.html templates/verify.html   # the button rule
grep -l 'border-bottom:1px solid var(--edge)' web/*.html templates/verify.html  # the field rule
grep -l '\.err{' web/*.html templates/verify.html                  # a private error block
grep -l 'type="password"' web/*.html templates/verify.html         # a password field
grep -l 'aria-busy' web/*.html templates/verify.html               # a busy state
```

| Signature | Pages | What it means |
|---|---|---|
| Button rule (`letter-spacing:.28em`) | 12 of 17 | the filled/secondary control is copied into each page; there is no `web/odile.css` |
| Field rule (`border-bottom:1px solid var(--edge)`) | 13 of 17 | the field is an underline, never a boundary (row 1) |
| Private `.err` block | 11 of 17 | the error's type and colour are page-local (row 3's offset is page-local too) |
| Password field (`type="password"`) | 4 of 17 | register, forgot, account, first-visit |
| Reveal (`reveal`, `show password`) | 0 of 17 | no page has one (row 2) |
| Busy (`aria-busy`) | 0 of 17 | no page declares a busy state (row 8) |
| Disabled, with a visible reason | 2 of 17 | first-visit and first-visit-preview draw it; the other forms do not |

The register's seventeen rows are the sixteen `web/*.html` pages and
`templates/verify.html`. Sixteen of them are in scope — every page except the
console — and they carry **11 / 12 / 10**, the figures
`docs/ops/DESIGN-QUALITY-ANALYSIS.md` and the card body quote. The seventeenth
row is `web/admin.html`, the console: at the seed head it carried all three
component blocks, so the seventeen rows read **12 / 13 / 11**. ODL-1056 joined
the console to the sheet (§2.3), so on the tree that card leaves the seventeen
rows are one surface class and read **11 / 12 / 10**. A
`templates/status.html` row is carried as an eighteenth surface for
completeness; it carries none of the three, so it moves no count. The signature
text is the same in every reading.

## 2. The register — one row per surface

`Rows failing today` is the static verdict: the row numbers of §Brand review
that the page's own source settles as a fail. `render` marks a row only a
rendered page can decide; `/register` is the one page measured at this head and
its values are in §4.

| Page | Served at | Button | Field | `.err` | Password | Reveal | Busy | Rows failing today | Card |
|---|---|---|---|---|---|---|---|---|---|
| `web/register.html` | `/register` | no | no | no | yes | no | no | none rendered; 2 (open — reveal build t_97f7ac4d; exception closed 2026-12-29); 1, 3, 5, 8 closed by ODL-1049 (§2.1, measured at 390 and 1440); 6, 7, 12 closed at the landing tree (ODL-1047, commit `dc09cef6`); all twelve measured on this surface by ODL-1050 at commit `a5e69a30` (§2.2) | ODL-1050 measured the twelve rows at commit `a5e69a30` (§2.2) |
| `web/first-visit.html` | tenant `/first-visit` | no | no | no (every state is the sheet's) | yes | no | yes (the restoring state) | none at the reviewed head: rows 1, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 12 measured pass in all seventeen rendered states (the inventory's eighteen; ODL-1051, §2.4); row 2 is open — reveal build t_97f7ac4d (exception closed 2026-12-29) | ODL-1051 landed (§2.4) |
| `web/forgot.html` | `/forgot` | no | no | no | yes | no | no | 2 (open — reveal build t_97f7ac4d; exception closed 2026-12-29); 1, 3, 6, 8 closed by ODL-1049 (§2.1) | ODL-1049 landed |
| `web/account.html` | `/account` | no | no | no | yes | no | no | 2 (open — reveal build t_97f7ac4d; exception closed 2026-12-29); 1, 3, 5, 6, 8 closed by ODL-1049 (§2.1) | ODL-1049 landed |
| `web/claim.html` | `/claim` | no | no | no | no | — | no | none rendered; 1, 5, 8 closed by ODL-1049 (§2.1), because the row and the field are the sheet's | ODL-1049 landed |
| `web/admin.html` | `/admin` | no | no | no | no | — | no | none: rows 1, 3 and 8 closed by ODL-1056 (§2.3, measured at 390 and 1440); 9 passes (delete is a secondary) | ODL-1056 (§2.3) |
| `web/home.html` | `/` (bench, `ODILE_HOME=home`) | no | no | no | no | — | no | 1, 8 closed by ODL-1049 (§2.1); 7 closed at the landing tree (ODL-1047, commit `dc09cef6`) | ODL-1049 landed; row 7: ODL-1047, commit `dc09cef6` |
| `web/index.html` | `/` (waitlist) | no | no | no | no | — | no | 1, 3, 8 closed by ODL-1049 (§2.1); the 422's message measured **8.00 px** under the field at 320/390/1440 in round 2 (it was 24.00 at the reviewed head: the page's 16 px flex gap added to the sheet's 8 px error margin; the page now sets gap 8 px and zeroes the sheet's margins on its own children) | ODL-1049 landed |
| `web/first-visit-preview.html` | `/first-visit-preview` | no | no | no | no | — | — | 1 closed by ODL-1049 (§2.1); 8 passes: one disabled control with its reason | ODL-1049 landed |
| `web/ceremony.html` | `/ceremony` | no | no | no | no | — | — | none: the page's own button, field and `.err` copies left its source (ODL-1049) | ODL-1049 landed |
| `web/verify.html` | `/verify` | no | no | no | no | — | — | none rendered (report shell: no field, no form); the copies are the sheet's | ODL-1049 landed |
| `web/verify-public.html` | demo `/verify` | no | no | no | no | — | — | none rendered (report shell) | ODL-1049 landed |
| `templates/verify.html` | tenant `/verify` | no | no | no | no | — | — | none at the reviewed head: the twelve rows measured pass on the page `verify/verify.py` serves, once its own response header permitted the sheet the page links (ODL-1051, §2.4) | ODL-1049 landed it; ODL-1051 re-measured it (§2.4) |
| `web/faq.html` | `/faq` | no | no | no | no | — | — | none (document shell; the deck's `can log in` sentence is allowed) | later — no component rules to consolidate |
| `web/privacy.html` | `/privacy` | no | no | no | no | — | — | none (the two `instance` hits are column names, allowed by §Lexicon) | later — document shell |
| `web/terms.html` | `/terms` | no | no | no | no | — | — | none (document shell) | later — document shell |
| `web/roadmap.html` | `/roadmap` | no | no | no | no | — | — | none (generated by `tools/roadmap_page.py`; it declares no component rule) | later — the generator owns the bytes |
| `templates/status.html` | `/status` | no | no | no | no | — | — | none (report shell; it declares no component rule, and its `:root` is out of ODL-1049's rule by name) | later — report shell |

`later` is a decision, not a postponement: those five pages carry none of the
four signatures, so no component change can regress them. A card that adds a
field, a button or an error to one of them moves it onto a card's line here.

### Closure by ODL-1049 — 2026-12-12

ODL-1049 put the eight components in one file (`web/odile.css`), linked it from
every public and account page, and the installer carries the same bytes to the
tenant's two pages. The rows below are closed on the pages that link the sheet,
with the value measured after the cut; `/register` was rendered through
`app.render_register` at Chromium `device_scale_factor` 1, and the probe, the
frames and every number are `docs/evidence/design-quality-component-source.md`.

| Row | Verdict after the cut | Measured | Pages it covers |
|---|---|---|---|
| 1 field boundary | closed | the field's four borders are `1px` each side; the rendered top-border pixel is rgb(121,114,98) against the field's own fill rgb(234,223,196) = **3.61:1** at 390 and at 1440; box 354 × 45.52 at 390, 560 × 45.52 at 1440; the underline build measured `0/0/1/0` and the same colour on one side only | the fifteen migrated `web/*.html` pages and `templates/verify.html`; the console keeps its own until ODL-1034 |
| 3 error in place | closed | `.err` sits **+8.0 px** below the field's bottom border (the shipped rule put it at −8.0), 15.04 px italic `--error`, `role="alert"`, with `aria-invalid="true"` and `aria-describedby="password2-err"` on the field; `/claim`'s email slot, its consent slot and `/`'s 422 also measure **8.00 px** at 320/390/1440 (`docs/evidence/design-quality-component-source.md` §Round 2) | every page that renders a field error: register, forgot, account, claim, first-visit, index |
| 5 targets ≥ 44 px | closed | the consent row is a `<label class="check">` — 354 × 64 at 390 (two lines, so ≥ 44), the drawn box 18 × 18, and a click on the row toggles the input (`togglesOnRowClick: true`); the row was a `<div>` whose label measured 385.2 × 20.8 at 1440 | register, claim, first-visit (the pages that carry the row); ceremony declares no checkbox |
| 6 confirm label | closed | `web/account.html`, `web/forgot.html` and `web/first-visit.html` (twice) read **`Confirm password`**; register already did; the retired `Repeat it` / `Repeat the new password` strings are gone from every page and the lexicon lint is 0 findings | the four password pages |
| 8 busy and disabled | closed | the sheet carries `.progress` (2 px, `--line` track, `--ink` fill, 1200 ms, never a loop), `button[disabled]` at `.38` and `.disabled-reason` 8 px under the control; `web/first-visit.html`'s restoring `<main>` now carries `aria-busy="true"` from the renderer (every other state carries none) | first-visit (busy and disabled), first-visit-preview (disabled), and the one rule every submitting page reads |
| 11 nothing hover-only | closed | a keyboard walk at 390: the consent row paints `solid 2px rgb(28,24,19) 3px` on `:focus-visible` and the submit paints the same ring; every sheet `:hover` has its `:focus-visible` pair; `/` (two landmarks: `main` and a named `nav`) now opens with a skip link — first Tab stop, `href="#main"`, painted at left 18 px on focus (`docs/evidence/design-quality-component-source.md` §Round 2) | every page that links the sheet |

Round 2 (the designer's `Brand: fail` at commit `8a6fb2cc`) closed two gaps the first
cut left. The three pages that lay their form out as a flex column with a 16 px
`gap` (`web/claim.html`, `web/index.html`, `web/ceremony.html`) were adding that
gap to the sheet's 8 px `label`/`.err` margins, so `/claim`'s messages sat at
24.00 px and 32.00 px and `/`'s 422 at 24.00 px. Each page now sets `gap:8px`
and zeroes the sheet's margins on its own form children through the form's ID
(`#claim > *`, `#join > *` — the ID outweighs the sheet's class rules without a
page naming `.err` or `.check`, the lint's block heads). Measured at 320, 390
and 1440: label→field, field→error, error→row, row→button all **8.00 px**,
overflow 0. The stylesheet link also moved above each page's `<style>` (the
sheet is the base layer; the page's own unowned rules win), which restores the
landing's `a{color:inherit}` — "Check the machine" paints rgb(74,65,54) at 390
and 1440, as the page wrote it, where the reviewed head painted rgb(28,24,19).
A whole-tree paint diff at both widths leaves every other page byte-identical;
the only frame that moves is `/`'s form (the intended 8 px rhythm).

Row 7 closes with them: the four `Repeat` strings the seed census named are
`Confirm password` now, and `tools/lexicon_lint.py` reports 0 findings on the
tree. Row 2 keeps the documented exception (§5), narrowed by
`docs/design/COMPONENTS-SPEC.md` §3 to a measured engine limit.

### 2.3 Closure on the console — 2026-12-13 (ODL-1056)

`web/admin.html` now links `web/odile.css` before its own `<style>` and keeps
only its layout: the `:root` token block and the private button, field, label
and error rules left the page, and `tools/brand_lint.py` no longer names it, so
one rule holds the console like every other page
(`tests/test_brand.py::RedeclarationTests::test_the_console_is_held_by_the_same_rule_as_every_other_page`).
The page census on `'web/*.html'` moves from **1 / 1 / 1** to **0 / 0 / 0**, and
the surface is sixteen pages in both states. No other row in §2 moves.

Measured with the same probe before and after, at 1440×900 and 390×844, on
`/admin`, `/admin/invitations`, `/admin/log` and the account detail (the probe,
the frames and every number are
`docs/evidence/design-quality-admin-exemption/`):

| Row | Before | After |
|---|---|---|
| 1 field boundary | 1 px on all four sides, `--edge` over `--paper` = **3.60:1** (the sheet's rule already won over the page's dead underline) | the same pixels; the declaration is now the sheet's only |
| 3 error in place | the message sat **24.00 px** below its field — the page's `-8px` margin was dead behind the sheet's `+8px`; `role="alert"`, `aria-invalid="true"`, focus returned | **8.00 px** below the field, same italic `--error` type and the same ARIA pair |
| 5 targets ≥ 44 px | 0 targets under 44 px on the six views | 0 |
| 8 busy and disabled | the sheet's `button[disabled]` rule is the only one the page reads | unchanged |

The two label roles read separately, because the sheet paints two
(`COMPONENTS-SPEC.md` §6.3 and §7): the filter bar's caps label (BRAND.md
§Component states, *Filter bar*) and the plain label a form in the page column
uses.

| Role | Before | After |
|---|---|---|
| filter bar (`/admin`, `/admin/invitations`, `/admin/log`) | the page's own copy: 10 px caps / `.24em`, `--ink` **14.61:1** on `--card`, 12.00 px above its control; band **104.52 px** at 1440, **249.52 px** at 390 | the sheet's `.label--caps`: 10 px caps / `.24em`, `--soft` **8.27:1** on `--card` (**7.55:1** on `--paper`), **8.00 px** above its control; band **97.52 px** at 1440, **235.52 px** at 390, 235.52 px at 320 |
| a form in the page column (mint, re-point, delete) | the same 10 px caps copy at `--ink` | the sheet's plain label role: **18 px** `--ink` at 600, normal case; the mint's `padding-top` is `calc(1.125rem * 1.3 + 8px)`, so its button sits level with its field at a 16 px root (delta 0.00) and at a 32 px root (delta 0.00, band 134.31 px) |

The three views are unchanged in what they carry — the accounts list, the
account detail and the log render the same rows, forms and actions — with 0
horizontal overflow at 390, 1440, 320 and at a 32 px root, 0 scripts and 0
unscoped column headers.

The `Card` column names the card that re-measures the page and ships the shared
component into it; §3 is authoritative for *row* ownership, so a page whose rows
split across cards says so in its cell rather than picking one. `/register` is
that page: ODL-1050 re-measures the surface, and ODL-1047's cut (landed, below)
carried its two retired strings.

### Closure at the tree this branch lands on — 2026-12-12

ODL-1047 merged at commit `dc09cef6`, after this branch was cut. At the merge
tree this card lands as — built by `git merge-tree --write-tree main
odl/ODL-1046`, on main's commit `31a515b9` at cut — the retired copy that card
owns is gone: `web/register.html:157` reads `Confirm password`, `:179` reads
`Follow the link within {{CONFIRM_TTL}} hours to confirm your email address.`,
and `web/home.html:223` reads `Sign in`. Each line reproduces with `git show
<tree>:web/register.html` (resp. `web/home.html`), and the tree's own hash is
the one this card's acceptance stamp names. `/register` rows 6, 7 and 12 and
`home` row 7 are therefore **closed at the landing tree**, and their cells
above carry the seed-head verdict with the closure beside it.

This is a dated closure, not a re-measurement: §1's census and §4's baseline
stay at the seed-head commit `25259b89` until the cards that own those pages
measure them, which is §6.2's rule. On the landing tree the retired-term census
falls from seven strings in five pages to four in three: `forgot:155`,
`first-visit:280` and `:374`, `account:251`.

### Closure by ODL-1050 — 2026-12-13

`/register` is the first surface measured on all twelve rows. The after state is
`web/register.html` at commit `a5e69a30`, rendered through `app.render_register`, shot
at 390×844 and 1440×900 in the eight states ODL-1050 names — the empty form,
the filled form, the four field refusals, the rate limit in `id=notice`, and the
success state — with the keyboard path walked at both widths. The before tree
is commit `561ae8ca` (the card's parent merge). The probe, the frames and every
number are
`docs/evidence/design-quality-register.md` and the `probe-before.json` /
`probe-after.json` beside it; each value below is a box edge, a computed style
or a count read from that record at `device_scale_factor` 1.

| Row | Verdict | Measured at commit `a5e69a30` |
|---|---|---|
| 1 field boundary visible | pass | the field's four borders are `1px solid rgba(28,24,19,.55)`, composited on `--paper` to rgb(121,114,99) = **3.60:1** (3.602 unrounded; the probe's `contrast.field-boundary-bottom.ratio` reads 3.6); box 354 × 45.5 at 390 and 560 × 45.5 at 1440 |
| 2 password reveal | fail — exception §5 | 0 controls match the reveal selector and 2 fields are `type=password`; the reason (no-JS, Chromium's mask), owner (Designer) and re-open trigger were §5's row 2 — closed 2026-12-29 (the reveal is now required; open until t_97f7ac4d) |
| 3 error in place | pass | `role="alert"` on `#code-err`, `aria-invalid="true"` and `aria-describedby="code-help code-err"` on `#code`; the message's box top is **+8.0 px** under the field's bottom border at both widths. `#email-err`, `#password-err` and `#password2-err` measure the same +8.0; the 429 is the page's one `#notice` alert and leaves the form and its action whole |
| 4 one primary action | pass | 1 filled control (`Create account`, fill rgb(28,24,19), 354 × 44 at 390, 340 × 44 at 1440) in all seven form states; the success state carries 0 and names one action (`sign in here`, 108.4 × 21) |
| 5 targets ≥44 px | pass | fields 45.5, submit 44, footer links 44, wordmark 49.6 × 45.1, skip link 170.7 × 44; the consent row is 354 × 64 at 390 (two lines; 549.7 × 44 at 1440) and a pointer on the drawn 18 × 18 box resolves to the input (`inputHit` and `boxHit` both `{tag: INPUT, id: consent}`); the inline prose links (`terms` 46.9 × 19) are the sheet's one documented exception |
| 6 label names its action; confirm field | pass | `Invitation code`, `Email`, `Password`, `Confirm password`, `Create account`; 0 retired labels in the rendered DOM |
| 7 every noun from the lexicon | pass | census 0 hits for `log in`, `instance`, `click`, `repeat the password`, `repeat it` in the visible text of all eight states at both widths; `tools/lexicon_lint.py` 0 findings on 26 files |
| 8 loading and disabled designed | pass | the sheet carries both halves (`web/odile.css:180–188`: `.progress` 2 px, `--line` track, `--ink` fill, 1200 ms once, `scaleX(.5)` under reduced motion; `button[disabled]` at `.38` with `.disabled-reason` 8 px under the control). The page renders 0 `[aria-busy]`, 0 disabled controls and 0 `aria-disabled`: by `COMPONENTS-SPEC` §4.1 a submit in `web/` navigates, so the busy state is the page the server answers (the success state), and no control is drawn that cannot be used |
| 9 destructive actions quiet | pass | 0 destructive controls in every state; the only secondary is the prose link `sign in here` |
| 10 empty state names the next action | pass | no empty region on this surface; each refusal keeps the form and its one action, and the success state names one (`sign in here`) |
| 11 nothing hover-only | pass | 12 keyboard stops at 390 and at 1440, each painting `solid 2px rgb(28,24,19)` at 3 px offset; the consent stop paints the ring on the `.check` row (`rowHas: true`) because the hidden input's own UA ring is invisible under `opacity:0` |
| 12 no "click" in copy | pass | 0 `click` hits in the visible text of all eight states at both widths (the sentence is `Follow the link within 24 hours to confirm your email address.`, rendered from `CONFIRM_TTL_HOURS`) |

The copy this card owed is the code explainer, and it changed no row's verdict:
the hint now reads `The code from your invitation email. It works once; case does
not matter.` — where the code comes from and that it is spent once, with no length
typed (the mint owns that number) — and it moved from under the field to **8 px
above** it, between the label and the control (`COMPONENTS-SPEC` §6.3). Under the
field it measured 0.0 px from the code field and 8.0 px from the Email label, so
it read as the next field's note; it now measures label → hint 8.0, hint → field
8.0, field → error 8.0 at both widths. The success state's message is a
`role="status"` region as `/claim`, `/forgot` and `/` carry theirs (BRAND.md
§Component states, *Success*); its before value was 0 such regions.

One measured deviation is recorded rather than fixed: the form-level 429 sits at
the form's head (0 px under the form top, 16 px above the first label), where
`BRAND.md` §Component states' *Form-level error* row asks for 16 px under the
last field and directly above the action. The page-local `.form-err{margin:0 0
16px}` that puts it there is copied on `account`, `forgot`, `first-visit`,
`verify` and `verify-public`, so the fix is a sheet rule and not one page's
margin: owner Designer, re-open trigger the card that consolidates `.form-err`
into `web/odile.css`. ODL-1050's verdict records it as a Nit and ships it as is.

### Closure by ODL-1051 — 2026-12-13

ODL-1051 measured the tenant's first-visit page in every state the service can
render, at 390×844 and 1440×900, with the page, the sheet and the verify
template served by their own programs from the shipped bytes. The probe, the
frames and every number are `docs/evidence/design-quality-first-visit.md` and
its `probe.py`; the eighteen states are named there with their route, and the
setup state's reachability condition (an install with no `signin_set_at`) is
recorded rather than deleted. Seventeen render; `signed-in` is retained with no
route (the POST is a 303 to the Webapp) and `GET /first-visit/recovery` is the
retired file's 410, which is the state a kept bookmark meets.

| Row | Verdict after the cut | Measured |
|---|---|---|
| 1 field boundary | pass | every rendered field (input and textarea) has four 1 px borders in `--edge`; the border composites to rgb(121,114,98) on the field's `--paper` fill rgb(234,223,196) = **3.62:1** (the same pixel §2.1 measures at 3.61 on `/register`; the third decimal is the compositing step), box 354 × 45.52 at 390 and 560 × 45.52 at 1440 |
| 2 password reveal | fail — exception (§5) | 0 reveal controls in all seventeen rendered states; 1 or 2 password fields per state; the exception's reason, owner and trigger are §5's row and `COMPONENTS-SPEC.md` §3 |
| 3 error in place | pass | the wrong-password line is the field's own: it sits **+8.00 px** under the input (it was +16.00 at the reviewed head, the field's 16 px margin over the error's own), `role="alert"`, `aria-invalid="true"`, `aria-describedby="notice"`; the reset refusal sits +8.00 px under the code field, and the rate-limit line is the `id=notice` form-level slot (the `recovery-retired` 410's sentence is a form-level notice above the button, which row 3 does not govern) |
| 4 one primary action | pass | exactly one visible filled control in every state (the `done` and `replaced-done` gates render one disabled and one enabled button, one visible at a time) |
| 5 targets ≥ 44 px | pass | fields 45.52, buttons 44, the consent row 354 × 44 at 390 (549.7 × 44 at 1440), the quiet links 44, the wordmark 66.16 × 52.16, the skip link 44 when focused; the one inline prose link (`refused-unknown`) is the sheet's documented exception at 21 px |
| 6 confirm label | pass | `Confirm password` in the setup and reset states, in the rendered label; no `Repeat it` / `Repeat the password` / `Repeat the new password` in any state |
| 7 every noun from §Lexicon | pass | 0 retired terms in the page's voice; the one `log in` is the deck's `No one at Odile can log in unless you grant it.` on `/verify`, the boundary the row names |
| 8 busy and disabled | pass | the `restoring` state's `<main>` carries `aria-busy="true"` beside the sheet's 2 px progress bar (track `--line`, fill `--ink`); the gate carries one disabled control whose reason is the consent row it points at, **8.00 px** above the control's top (the sentence itself 20 px up, inside that row); every other state is the page the server answers a submit with |
| 9 destructive quiet | pass | 0 destructive controls |
| 10 empty state names the next action | pass | no empty region; each state names one action (`Sign in`, `Set it`, `Restore`, `Open your workspace`) |
| 11 nothing hover-only | pass | every keyboard stop paints the sheet's 2 px `--ink` ring at 3 px offset — 1 to 5 stops per state and width, including the skip link and the consent row, which paints its ring on `label.check`; 0 unringed |
| 12 no "click" in copy | pass | 0 hits for `click`, `tap`, `hit`, `press the button` |

The recovery-code moments gained one hint on both surfaces that carry it — the
reset form's field and the done page's code block —
`The recovery code you saved at your first visit. Upper and lower case both
work.` — a named node (`id="code-hint"`) the field points at with
`aria-describedby`, as the password fields point at theirs. The deck's noun is
unchanged and the deck's recovery row still ships verbatim (§2's row 7, and
`tests/test_first_visit.py` now asserts the sentence against
`docs/CLAIMS.md`).

**The `/verify` page's sheet was blocked by its own server.** The page links
`/odile.css` (ODL-1049) and its meta allows `style-src 'self'`, but the
response header `verify.py` sent named only `'unsafe-inline'`; two policies are
both enforced, so the intersection refused the sheet and the page rendered in
Times New Roman with 19 px links and no focus rings — rows 1 (n/a: no field),
5 and 11 failed at 390 and 1440. The header now names `'self'` beside
`'unsafe-inline'` and the report table's one link carries the sheet's 44 px
target; both were measured before and after (`docs/evidence/design-quality-first-visit.md`
§3). `verify/verify.py` and `templates/verify.html` are outside this card's
`touches` and are declared in its handoff.

## 3. What the rows cost, per row

| Row | Fails today on | Closes with |
|---|---|---|
| 1 field boundary visible | every page that renders a field: register, first-visit, forgot, account, claim, admin, home, index (8) | ODL-1048 writes the field's value; ODL-1049 ships it in `web/odile.css`; ODL-1050 and ODL-1051 re-measure the two pages they own |
| 2 password reveal | the four password pages: register, first-visit, forgot, account | the exception is closed (2026-12-29): the reveal is a first-party script (`BRAND.md` §Brand review row 2; `docs/design/COMPONENTS-SPEC.md` §3), built by the named follow-up t_97f7ac4d |
| 3 error in place | measured on `/register`: the message's line box starts 8 px above the field's bottom border (its glyphs 6 px above it), so the invalid underline runs under the sentence | ODL-1049 (the `.err` offset is a component property); ODL-1050 re-measures register |
| 4 one primary action | none measured; every page renders one filled control | ODL-1049 keeps the rule in one declaration |
| 5 targets ≥44 px | measured on `/register`: the consent row's two targets are an 18×18 box — a point at the centre of the drawn box resolves to the hidden input (`checkRows[0].boxHit` and `.inputHit` are both `{tag: INPUT, id: consent}`, so a pointer click on it toggles the box) — and a label 385.2×20.8 at 1440 (324×41.6 at 390), so neither clears 44 | ODL-1049 (the checkbox row's label carries the 44 px) |
| 6 confirm label | register (`Repeat the password`, closed at the landing tree by ODL-1047, commit `dc09cef6`), first-visit (`Repeat it`, twice), forgot (`Repeat it`), account (`Repeat the new password`) | ODL-1047 fixed register at commit `dc09cef6`; ODL-1051 fixes first-visit; ODL-1049 ships into `forgot.html` and `account.html` and carries both labels |
| 7 every noun from §Lexicon | seven strings in five pages — register (`Repeat the password` at `:157`, `Click` at `:179`), first-visit (`Repeat it` at `:280` and `:374`), forgot (`Repeat it` at `:155`), account (`Repeat the new password` at `:251`), home (`Log in` at `:223`); `web/home.html:294` is the deck's demo sentence and stays verbatim | ODL-1047's lint closes three of the seven and the rest by hand. As cut at commit `cde05420` its table is four terms — `log in`, `instance`, `click`, `repeat the password` (`\brepeat\s+the\s+password\b`, `tools/lexicon_lint.py:66`) — so it catches home's `Log in`, register's `Click` and register's `Repeat the password`, and it exits 0 on the tree that cut leaves. It sees none of the other four strings: `Repeat it` (three labels) and `Repeat the new password` (one) match no term. Those close by hand — ODL-1051 for first-visit's two, ODL-1049 for forgot's and account's — and the lint is widened, if at all, by the card that closes the last of them. **At the landing tree** (this card's merge tree, ODL-1047 commit `dc09cef6`) the three it owns are rewritten, so the census there is four strings in three pages: `forgot:155`, `first-visit:280` and `:374`, `account:251`. The seven-in-five figure is the seed head's. |
| 8 loading and disabled | every page whose form submits: register, first-visit, forgot, account, claim, admin, home, index (8); first-visit and first-visit-preview carry the disabled half | ODL-1048 pins the busy markup; ODL-1049 ships it; ODL-1051 re-measures first-visit |
| 9 destructive quiet | none: `/admin`'s delete is a secondary button | ODL-1049 keeps it |
| 10 empty state names the next action | none on the public pages; the Webapp's terminal empty state is the surface that carries it | ODL-1049 keeps the component; the Webapp's own cards own its states |
| 11 nothing hover-only | none: all 18 pages pair every `:hover` with a `:focus-visible`; `/register`'s 12 keyboard stops carry the 2 px ink ring at 3 px (the consent row paints it on `.check`, because the hidden input's own UA ring is invisible under `opacity:0`) | ODL-1049 keeps the pair |
| 12 no "click" in copy | register (`web/register.html:179`; closed at the landing tree by ODL-1047, commit `dc09cef6`, where the line reads `Follow the link within {{CONFIRM_TTL}} hours…`) | ODL-1047, commit `dc09cef6` |

## 4. The `/register` baseline

Measured, not asserted: `app.render_register` from commit `25259b89`, served from
the checkout's own `web/`, Chromium at `device_scale_factor` 1, in eleven
states at 390×844, 1440×900 and 320×640. The probe, the frames and every value
are `docs/evidence/design-quality-conventions/`; the page record is
`docs/evidence/design-quality-conventions.md`. At the seed head eight rows fail
and four pass:

| Row | Verdict | Measured |
|---|---|---|
| 1 field boundary | fail | `border-top/right/left: 0px none`; `border-bottom: 1px solid rgba(28,24,19,.55)` = rgb(121,114,99), 3.60:1 on paper; 354×44.5 at 390, 560×44.5 at 1440 |
| 2 reveal | fail — exception §5 | 0 controls match `[class*=reveal], [id*=reveal], [data-reveal], label[for*=show], input[name*=show], [aria-controls]`; 2 password fields |
| 3 error in place | fail | ARIA complete (`role="alert"` on `#password2-err`, `aria-invalid="true"`, `aria-describedby="password2-err"`), but the message's box top is −8.0 px from the field's bottom border (glyphs −6.0 px): the invalid underline runs under the sentence instead of 8 px above it |
| 4 one primary action | pass | 1 filled control in the form states (`Create account`, 354×44 at 390, 340×44 at 1440, fill rgb(28,24,19)); 0 in the six answer states, quiet links only |
| 5 targets ≥44 | fail | consent row: the drawn box is 18×18 and the label 385.2×20.8 at 1440 (324×41.6 at 390); fields 44.5, button 44, footer links 44, wordmark 49.6×45.1, skip link 170.7×44; inline prose links (`terms`, `privacy policy`, `sign in here`) are the sheet's documented exception |
| 6 label names its action | fail | `#password2`'s label is `Repeat the password`; `Create account` passes the verb half |
| 7 every noun from the lexicon | fail | `Repeat the password` (form state), `Click` (done state); 0 `log in`, 0 `instance` |
| 8 loading and disabled | fail | 0 `[aria-busy]`, 0 `[class*=busy]`, 0 `:disabled` rules, the submit never disables |
| 9 destructive quiet | pass | 0 destructive controls; the only secondary is the prose link `sign in here` |
| 10 empty state names the next action | pass | no empty region on this surface; the form names its one action, and each answer state names one (`Sign in to your account`, `Open your machine`, `Register again`) |
| 11 nothing hover-only | pass | 3 `:hover` rules, each with a `:focus-visible` counterpart; 12 keyboard stops, each with a 2 px solid rgb(28,24,19) ring at 3 px offset — except the consent stop, where the ring is painted on `.check` (`rowHas: true`) because the hidden input's own UA ring (`1px auto`) is invisible under `opacity:0` |
| 12 no "click" in copy | fail | `Click the link within to confirm your email address.` (`web/register.html:179`), 1 hit; 0 in the other ten states |

This table is the seed head's measurement. At the landing tree rows 6, 7 and 12
pass (§2's dated closure, ODL-1047 commit `dc09cef6`). ODL-1049's cut then moved
rows 1, 3, 5 and 8 on the same page — the four-sided boundary at 3.61:1, the
error at +8 px, the label row as the target, and the sheet's disabled/busy
rules (§2.1) — so the table stays the seed baseline, §2.1 is the after-value
ODL-1050 measures against, and §2.2 is ODL-1050's own measurement of the twelve.

No horizontal overflow at any of the three widths (`scrollWidth ==
clientWidth`: 320/320, 390/390, 1440/1440); body ink 13.33:1, error 7.82:1 on
paper; 0 scripts; two same-origin requests (`/register` and `/icon-32.png`), no
`Set-Cookie` header, `document.cookie` empty, `localStorage` and
`sessionStorage` length 0, 0 third-party requests. Each of those is a key in
`probe.json` (`storage`, `network`), not a sentence beside it.

## 5. Documented exceptions on this register

An exception is `row — reason — owner — re-open trigger` (`BRAND.md` §Brand
review). It does not turn a fail into a pass; it records the debt and who
re-opens it.

| Row | Surfaces | Reason | Owner | Re-open trigger |
|---|---|---|---|---|
| 2 | — (closed 2026-12-29) | Savio removed the blanket script ban (`BRAND.md` §Interaction: a public page may carry first-party script), so the trigger fired and the exception is closed; every password field carries a reveal, built as a first-party script — the named follow-up t_97f7ac4d (`BRAND.md` §Brand review row 2; `docs/design/COMPONENTS-SPEC.md` §3) | Designer | not re-opened as an exception; row 2 closes when the reveal build lands |
| 6 | — (closed) | ODL-1049 carried `Confirm password` into forgot, account and first-visit; see §2.1 | Designer | re-opens only if a page writes a second label for the confirmation field |
| 3, 5 | — (closed on the pages that link the sheet) | ODL-1049 measured `/register` after the cut (§2.1); round 2 measured `/claim`'s two error slots and `/`'s 422 at 8.00 px at 320/390/1440, and the sheet's one rule is what every migrated page renders; ODL-1050 and ODL-1051 re-measure the two pages they own | Designer | ODL-1050's or ODL-1051's verdict names a page that still fails |
| 8 | — (closed) | the busy state is the page the server answers with, and `first-visit`'s restoring state carries `aria-busy`; the disabled rule is the sheet's (ODL-1049, §2.1) | Designer | a submitting page ships a state with no designed busy or disabled half |

## 6. How an entry changes

1. A closing card measures the page and quotes the value in its own evidence.
2. The card replaces the page's `Rows failing today` cell with `none` for the
   rows it closed, or with the rows that still fail and their exception line.
3. A new page or a new field moves its surface onto the card that adds it.
4. `docs/evidence/design-quality-conventions.md` carries the baseline's probe
   and frames; this file carries the register. A number in one is a number in
   the other, or the difference is named.