# Odile — the components spec

**Status:** 2026-12-12 · **Owner:** Designer · **Card:** ODL-1048 · **Depends on:**
ODL-1046 (the twelve convention rows) · **Implementing card:** ODL-1049
(`web/odile.css`, one declaration, a `brand_lint` re-declaration rule) ·
**Re-measuring cards:** ODL-1050 (`/register`), ODL-1051 (`/first-visit`).

`BRAND.md` is the sheet: the palette, the type roles, the surface rules and the
change log. This file is the **one declaration** of the eight components the
sheet names — button, input (the field family), label and hint, error,
checkbox, link, table, empty state — in the values a builder copies, so
ODL-1049 does not have to ask a design question and no page keeps a private
copy. It also records the four decisions the sheet left open (the field
boundary, the password reveal, busy and disabled, the confirmation label) and
the owned-property list `tools/brand_lint.py` will refuse outside
`web/odile.css`.

Every number below was measured on the reference implementation in
`docs/evidence/design-quality-components-spec.md` §2: the canonical markup and
the stylesheet below, rendered in Chromium at `device_scale_factor` 1, 390×844
and 1440×900. Where a value is a token, the token is `BRAND.md` §Palette's; no
colour is new. Where the shipped pages disagree, §9 names the page and the
line, and the sheet's row is re-cut in the same commit.

## 1. The token block

`web/odile.css` carries one `:root`. A page declares no `:root` of its own:
the census over `web/*.html`, `templates/verify.html` and
`templates/status.html` finds **24 token names** over 18 files and 19 `:root`
blocks (`web/first-visit-preview.html` carries two). The table below has 25
rows: the 24 names the pages declare, plus `--placeholder-on-paper`, which no
page in the census declares or references — it is the sheet's token and the
canonical field uses it. Every page-declared name moves into the sheet from
the sixteen `web/` pages and `templates/verify.html`;
`templates/status.html` keeps its own `:root` (ODL-1049's DoD names it out of
the rule), so its tokens do not move.

| Token | Value | Used by |
|---|---|---|
| `--paper` | `#EADFC4` | page, field fill, button label |
| `--ink` | `#1C1813` | text, the filled control, the focus ring, the progress fill |
| `--soft` | `#4A4136` | hint, check text, disabled reason, table caption and column labels |
| `--card` | `#F2E9D4` | textarea fill |
| `--panel` | `#DDD0AE` | the report card (not a component here; kept in the union) |
| `--line` | `rgba(28,24,19,.18)` | table column rule, progress track |
| `--line-soft` | `rgba(28,24,19,.10)` | table row hairline |
| `--edge` | `rgba(28,24,19,.55)` | **the field boundary**, the secondary button border, the drawn checkbox, the quiet link's underline |
| `--error` | `#6E2A2A` | error text, the invalid field border |
| `--ink-hover` | `#2A241C` | the filled control's hover fill and border |
| `--placeholder` | `#5D5244` | placeholder on the marketing veil (kept in the union; the canonical field is on paper) |
| `--placeholder-on-paper` | `#5D5244` | placeholder in a field with a `--paper` fill |
| `--display` | `"Cormorant Garamond", "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif` | headings only; no component below uses it |
| `--serif` | the `--display` stack, under its shipped alias | pages that name it |
| `--text` | `"Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "DejaVu Serif", serif` | every component's type |
| `--mono` | `ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace` | the textarea |
| `--rail` | `1240px` | the home page's layout (kept in the union) |
| `--cap` | `1440px` | the home page's layout |
| `--inset` | `clamp(20px,4vw,56px)` | the home page's layout |
| `--page-inset` | `calc(var(--inset) + max(0px,(min(100vw,var(--cap)) - var(--rail))/2))` | the home page's layout |
| `--mast` | `64px` | the home page's layout |
| `--mat` | `16px` | the plate's mat |
| `--frame` | `4px` | the plate's frame |
| `--backdrop-base` | `#0B0806` | the waitlist page's backdrop |
| `--oxblood` | `#6E2A2A` | the second ink (same value as `--error`) |

A page may keep a layout token of its own only after ODL-1049's census names
it; the rule the lint holds is narrower and exact: **a page's `:root{` is a
fail**, because the token block is the sheet's. The one exception is
`templates/status.html`, which ODL-1049's DoD keeps out of the rule and which
therefore keeps its own `:root`.

## 2. The field boundary — decision

**The canonical field carries a visible boundary on all four sides.** The
underline-only field that twelve pages ship today is superseded.

```css
input[type=email],input[type=password],input[type=text],input[type=search],
input[type=number],select{
  display:block;width:100%;min-width:0;min-height:44px;padding:9px 2px 11px;
  background:var(--paper);color:var(--ink);
  border:1px solid var(--edge);border-radius:0;
  font:400 16.8px/1.4 var(--text);
}
```

- **No new colour.** The border is `--edge` (the sheet's control-boundary
  token); the fill is `--paper`; the label stays above; the focus ring is
  unchanged (2 px `--ink`, 3 px offset).
- **Measured, both viewports.** The rendered border pixel is
  `rgb(121,114,98)` — one device-pixel row, no anti-aliasing split — against
  the field interior `rgb(234,223,196)`: **3.61:1 at 390 and 3.61:1 at 1440**.
  The token composite over `--paper` is `#797263`, **3.60:1**. WCAG 1.4.11 asks
  3:1 for a control's boundary, so the boundary passes on the value itself;
  no exception is taken.
- **The shipped underline** is the same colour on one side only (row 1 fails
  on the sides, not the contrast): measured on `web/register.html` at both
  widths, `border-top/right/left: 0px none`, `border-bottom: 1px solid
  rgba(28,24,19,.55)`, 354 × 44.52 px at 390 and 560 × 44.52 px at 1440. §9
  names the pages that carry it.
- **Why the four sides and not the label.** A label above an underline names
  the field, but the underline is not where the control's edge is: a reader
  who arrives by keyboard sees a rule under a value and no box, and the 44 px
  target has no visible top. The four-sided border is the smallest change that
  makes the control's extent visible without focus, at the same colour the
  sheet already measured for the edge.
- **The waitlist page takes it too.** Its field is the same control; the
  `--paper` fill on the paper veil is the same pool. The border is painted over
  the field's own `--paper` background (`background-clip` is `border-box`), so
  the pixel is the same `rgb(121,114,98)` and the adjacent surface is the veil:
  **3.39:1 at 390** (veil `#E6D8BA`) and **3.46:1 at 1440** (veil `#E5DBC0`),
  measured from the render — both clear 1.4.11's 3:1 on the page too. (A
  composite of `--edge` over the veil would read 3.58/3.63, but that is not the
  pixel the element paints.) Against the field's own `--paper` interior the
  border is 3.61:1 at both widths. The page's three frozen optical gaps
  (6/22/34 px) and its 80 px wordmark are untouched. §9 re-cuts the sheet's
  "No box" sentence.

## 3. The password reveal — required; a first-party script

**Every password field carries a reveal — one control that shows what was typed
and hides it again** (`BRAND.md` §Brand review, row 2). Savio removed the
blanket script ban on 2026-12-29 (chat 06:00 UTC; `BRAND.md` §Interaction,
*Script is first-party, and the page stands without it*), and row 2's exception
is closed: the reveal is a first-party script, not a CSS-only trick. A CSS-only
reveal is not possible on a genuine password field in the engines measured:

| Probe (`docs/evidence/…/ts2-*.png`) | Declaration | Text region, y<44 (13,464 px), vs the masked field | The whole 306 × 45 crop vs it | Text region vs the same value in a text field |
|---|---|---|---|---|
| `ts2-pwi.png` | `input[type="password"]`, inline `-webkit-text-security: none !important` | **0** | 304 — every differing pixel at y=44, the 1 px crop offset (pw's last row is `rgb(234,223,196)` except 2 px; pwi's is `rgb(121,114,99)` across all 306) | 1,478 — still masked |
| `ts2-pwii.png` | `-webkit-text-security: inherit`, the parent set to `none` | **0** | **0** | 1,478 — still masked |
| `ts2-txtd.png` | `input[type="text"]`, author `-webkit-text-security: disc` | **0** | **0** | **0** — the mask, pixel-identical |
| `ts2-txt.png` | `input[type="text"]`, no author declaration (the control) | 1,478 | 1,782 (1,478 + the 304 border row) | — |

Each field is a 306 × 45 px crop (13,770 pixels; the text region is the 13,464
above the border row). The text region is the question — does the field show
its value? — and the answer is **0** changed pixels for every author
declaration on a password field: the computed `-webkit-text-security` reads
`disc` in each case, and the 304 that a whole-crop diff reports for the
`!important` form is the frame's one-pixel bottom-border offset, not a mask
glyph. The same value in a `type="text"` field moves 1,478 text-region pixels,
which is the reveal a reader would need.

The only CSS-reachable reveal is therefore a **`type="text"` field that masks
itself** with an author `-webkit-text-security: disc` and unmasks when a
checkbox is checked (pixel-identical mask, measured). It costs the field its
role: a screen reader announces a text field, `autocomplete="current-password"`
and `new-password` no longer reach a password manager, and the browser's own
caps-lock and reveal affordances go. On the one field a stranger types first,
that is a larger accessibility loss than the missing reveal.

**The exception is closed, not re-worded.** Its trigger — a granted script on
a password page — fired on 2026-12-29; the row-2 exception in `BRAND.md`
§Brand review and `docs/design/DESIGN-DEBT.md` §5 is closed. The four password
surfaces — `/register`, `/forgot`, `/account`, `/first-visit` — fail row 2
until the reveal lands, with no exception on file. The build is the named
follow-up card **t_97f7ac4d** (after the enforcement lift t_b35d441e).

### 3.1 The pinned control — markup, values, state and placement

**One text button per password field**, reusing the quiet / link button role
(`web/odile.css`'s `.quiet`) plus the single `.reveal` class. It is not an
icon, not a checkbox, not a filled or secondary button, and never a second
primary action: no box, no fill, border 0, radius 0. There is **no glyph** —
no eye, lock, shield, arrow or other icon, and no icon-only control (`BRAND.md`
§Iconography). The label is the control. It serves `BRAND.md` §Brand review
row 2: every password field carries a reveal.

**Markup** — the field keeps its own label, hint, ARIA and attributes; the
button sits **immediately after the field's error slot** (the error paragraph
when one shows, its empty placeholder/marker when none does), one control per
field, with `aria-controls` equal to the field's `id`:

```html
<label for="password">Password</label>
<p class="hint" id="password-hint">At least 16 characters.</p>
<input id="password" name="password" type="password" minlength="16" maxlength="1024"
       autocomplete="new-password" aria-describedby="password-hint" required>
<p class="err" id="password-err" role="alert">…</p>
<button type="button" class="quiet reveal" aria-controls="password" hidden>Show password</button>
```

The page carries the first-party script in `<head>`:
`<script src="/reveal.js" defer></script>`, and its CSP names
`script-src 'self'` (no `'unsafe-inline'`, no third-party origin); `web/reveal.js`
is served at `/reveal.js` by `app.py` and by `installer/first_visit.py`, the
tenant service whose page is embedded by `installer/embed_first_visit.py` into
`installer/odile_install.py`.

**CSS** — three rules join `web/odile.css` (the one declaration site). The
`.quiet` rule already there supplies the role's box, type, colour, underline
and focus ring; `.reveal` adds placement, shrink-to-label block layout (so it
never shares a line with a following inline-flex button, e.g. `/account`'s
secondary submit), the 8 px margins and `transition:none`; the hover/active
rule states the control's hover and active values directly:

```css
.reveal{display:flex;width:max-content;max-width:100%;margin:8px 0;transition:none}
.reveal[hidden]{display:none}
.quiet.reveal:hover,.quiet.reveal:active{background:transparent;color:var(--ink);border-color:var(--ink)}
```

`[hidden]` is the default state in the HTML: the button is in the document
`hidden`, and the script is the only thing that removes it. The second rule is
required because `.quiet`'s `display:inline-flex` outranks the browser's UA
`[hidden]` rule; without it a script-disabled page would paint a dead control.
The third is the reveal's own declaration of `BRAND.md` *Password reveal
Hover / active*: the base filled-button rule in `web/odile.css` reads
`button:not(:disabled):not(.quiet):not(.secondary):hover` and `:active`, so a
`<button class="quiet">` or `<button class="secondary">` is never filled by it
— `.quiet:hover` (underline `--ink`, no fill) and `.secondary:hover`
(`rgba(28,24,19,.05)` fill, border `--ink`) apply per `BRAND.md` §Component
states — and the scoped rule states the reveal's hover/active pair even if
that base selector is later widened.

**Values** — measured on the reference at 390×844 and 1440×900, Chromium 1208,
`device_scale_factor` 1 (`docs/evidence/design-quality-reveal-control.md`):

| Property | Value |
|---|---|
| Role | Quiet / link button (`.quiet`): transparent, no box, border 0, radius 0; not primary, not secondary |
| Element | `<button type="button" class="quiet reveal" aria-controls="<field id>" hidden>` |
| Visible label — masked | `SHOW PASSWORD` (DOM text `Show password`; the quiet role's `text-transform:uppercase`) |
| Accessible name — masked | `SHOW PASSWORD` (Chromium AX name; no `aria-label`) |
| Visible label — revealed | `HIDE PASSWORD` (DOM text `Hide password`) |
| Accessible name — revealed | `HIDE PASSWORD` (Chromium AX name) |
| Glyph | None — no eye, lock, shield, arrow or other icon; the label is the control |
| Colour | Label `--ink` on `--paper`, 13.33:1; underline 1 px `--edge` at `.22em` offset (token composite 3.60:1 on paper; rendered boundary 3.61:1 at both widths) |
| Type | `--text` 600 10 px / 1, uppercase, `.20em` (`2 px` at 10 px) |
| Size / target | 131.8 × 44 px at 390 and 1440 (`min-height:44px` only; width is the label, 131.8 px, `min-width:0`); ≥44 × 44 px |
| Gaps | Field → control 8 px when no error; field → error 8 px and error → control 8 px when one shows; control → the next control 8 px. `/first-visit` renders the button inside its `.field` block, so button → next field is 16 px there (the page's pre-existing `.field{margin:0 0 16px}` rhythm; ≥8 px, row 5 holds), while `/register` and `/account` measure 8 px |
| Focus-visible | 2 px `--ink` outline, 3 px offset — 13.33:1 on paper; measured 768 ring pixels `rgb(28,24,19)` at both widths, 0 unfocused; `:focus-visible` only |
| Hover / active | Hover: underline turns `--ink`, label stays `--ink`, no background, border, transform or shadow; active equals hover |
| Motion | `transition:none`; measured `transition-duration: 0s` and 0 animations in the normal and `prefers-reduced-motion: reduce` contexts; the state swaps immediately |
| State model | Label swap, no `aria-pressed`; the field `type` toggles between `password` and `text` |

**State semantics.**

- **Masked (default, and after Hide):** field `type="password"`; button DOM
  text `Show password`, visible label and accessible name `SHOW PASSWORD`.
- **Revealed:** field `type="text"`; button DOM text `Hide password`, visible
  label and accessible name `HIDE PASSWORD`.
- **No `aria-pressed`, no `aria-label`.** The label swap is the state; an
  `aria-pressed` toggle would announce a second, duplicate state. `aria-controls`
  names the field. The button keeps focus on itself while the label swaps and is
  activated by pointer, Enter or Space (`type="button"` never submits the form).
- **The field's role and attributes.** Its source markup stays
  `type="password"` — the rejected `type="text"` source is not used. Show
  changes the live `type` to `text` (the only reveal the engine supports, §3's
  table above) and Hide changes it back to `password`, so the field is a
  password field at rest and after Hide and a plain text field only while its
  value is on screen. `autocomplete` (`new-password` on `/register`, `/forgot`,
  first-visit setup and reset; `current-password` on first-visit sign-in and
  replace and both `/account` fields), `name`, `id`, `minlength`, `maxlength`,
  `aria-describedby`, `aria-invalid` and the value are never changed; the
  script never writes `-webkit-text-security`, clears the value or moves focus
  off the button.
- **The script** — `web/reveal.js`, the whole of it:

```js
(function () {
  var buttons = document.querySelectorAll('button.reveal[aria-controls]');
  for (var i = 0; i < buttons.length; i++) {
    (function (btn) {
      var field = document.getElementById(btn.getAttribute('aria-controls'));
      if (!field) return;
      function paint() {
        btn.textContent = field.type === 'text' ? 'Hide password' : 'Show password';
      }
      btn.addEventListener('click', function () {
        field.type = field.type === 'password' ? 'text' : 'password';
        paint();
      });
      paint();
      btn.hidden = false;
    })(buttons[i]);
  }
})();
```

- **Script disabled.** The button keeps `hidden` — `display:none`, 0 × 0 px,
  no `SHOW PASSWORD` in the visible text or the accessibility tree — and the
  form renders and submits exactly as before: the control is absent, not
  broken. No page carries inline script, an `on*` attribute, a cookie or a
  third-party request.

**Placement on the four surfaces** — one control per password field, after the
field's error slot (`aria-controls` equals the field's `id`; each first-visit
state renders alone, so `password` / `password2` are unique in the DOM at any
time):

| Surface | File | Field → control | Anchor after the `<input>` |
|---|---|---|---|
| `/register` | `web/register.html`, `form#register` | `#password`, `#password2` (2) | `{{PASSWORD_ERROR}}`, `{{PASSWORD2_ERROR}}` |
| `/forgot` | `web/forgot.html`, `form#forgot` | `#password`, `#password2` (2) | `{{PASSWORD_ERROR}}`, `{{PASSWORD2_ERROR}}` |
| `/account` — change email | `web/account.html`, `/account/email` form | `#current_password` (1 of 2) | `{{CURRENT_PASSWORD_ERROR}}` |
| `/account` — delete | `web/account.html`, `/account/delete` form | `#delete_password` (1 of 2) | `{{DELETE_PASSWORD_ERROR}}` |
| `/first-visit` — setup | `web/first-visit.html` | `#password`, `#password2` (2 of 6) | `<!--password-error-->`, `<!--password2-error-->` |
| `/first-visit` — sign-in | `web/first-visit.html` | `#password` (1 of 6) | `<!--signin-error-->` |
| `/first-visit` — reset | `web/first-visit.html` | `#password`, `#password2` (2 of 6) | `<!--password-error-->`, `<!--password2-error-->` |
| `/first-visit` — replace | `web/first-visit.html` | `#password` (1 of 6) | `<!--password-error-->` |

The tenant `/first-visit` page is served by `installer/first_visit.py` (its
own CSP header; it also serves `/reveal.js` and `/odile.css`) and embedded by
`installer/embed_first_visit.py` into `installer/odile_install.py`, so its
reveal ships with the installer re-cut, not `app.py`.

- The rejected pattern stays the record of what was measured and rejected:
  `<input type="text" class="masked" aria-describedby="…">` with
  `.masked{-webkit-text-security:disc}` and
  `.field:has(.reveal input:checked) .masked{-webkit-text-security:none}`,
  the reveal being the `.check` component below with the text
  `Show password`. It is **not** the spec: it drops the field's password role,
  its `autocomplete` hint, and the browser's own caps-lock and reveal
  affordances.

## 4. Busy and disabled

### 4.1 Busy: a page until script carries the state

A submit without script navigates. Nothing on the page can change at the
moment of the press, so the busy state is the page the server answers with,
and its `h1` is the state word. A first-party script may set `aria-busy` in
place instead (§Interaction): the same 2 px rule, the same single 1.2 s fill
and the same reduced-motion stop apply on the form or the region. No shipped
page carries script at this cut. The shipped page is the **visual reference**:
`web/first-visit.html:263` renders `<main id="main" class="main report">`
with the `h1`, the line and the 2 px rule, but it does not carry `aria-busy`
today. The block below is the **target** — the attribute is the one change
that page takes, and it is in §9's first-visit row:

```html
<main id="main" aria-busy="true">
  <h1>Restoring your data…</h1>
  <p class="lede">The snapshot is coming back over the network. This page
    refreshes every five seconds.</p>
  <div class="progress" aria-hidden="true"><span></span></div>
</main>
```

```css
.progress{position:relative;height:2px;margin:0 0 16px;max-width:60ch;
  background:var(--line);overflow:hidden}
.progress span{position:absolute;top:0;bottom:0;left:0;width:100%;
  background:var(--ink);transform-origin:left center;
  animation:progress 1200ms linear 1 forwards}
@keyframes progress{from{transform:scaleX(0)}to{transform:scaleX(1)}}
```

- **Used when** a POST's work outlives one round trip and the server answers a
  state page that re-requests itself: the restore is the shipped case.
- **The rule** is 2 px, `--line` track, `--ink` fill, filled once in 1.2 s
  linear, **never a loop**; `aria-hidden="true"` because the `h1` carries the
  state, not the bar. Measured: 354 × 2 px at 390, 672 × 2 px at 1440 (the
  60ch cap); under `prefers-reduced-motion: reduce` the animation is `none`
  and the fill is `scaleX(.5)` — measured.
- **No spinner, no skeleton, no percentage, no blank frame.** A wait with no
  page yet is a server that has not answered, not a design state.

**The form-level busy state** is the same rule on a form the server
re-renders while the write is in flight (a second write on the same page):

```html
<form method="post" action="…" aria-busy="true">
  …
  <div class="progress" aria-hidden="true"><span></span></div>
  <button type="submit" disabled aria-disabled="true"
          aria-describedby="busy-reason">Restore</button>
  <p class="disabled-reason" id="busy-reason">Restoring — this page refreshes
    until it finishes.</p>
</form>
```

The control keeps its 44 px height and its label, the rule sits above the
action, and the submit is `disabled` with its reason in the flow. No page
carries this variant at this cut; it is specified so the first one that needs
it has the values, and `docs/design/DESIGN-DEBT.md` §3 row 8 names ODL-1049
for the page-level form.

### 4.2 Disabled: opacity plus a visible reason

```css
button[disabled],button[aria-disabled=true]{opacity:.38;cursor:not-allowed}
.disabled-reason{margin:8px 0 0;font-size:.94rem;font-style:italic;
  line-height:1.4;color:var(--soft)}
```

- The reason is a real element in the flow, **8 px under the control**, tied by
  `aria-describedby` from the control. Measured: 354 × 21.06 px at 390 and
  560 × 21.06 at 1440, box top exactly 8.0 px below the button's bottom edge at
  both widths.
- **When:** a control that is visible and not yet usable. The reason says what
  is missing (`Save the code and the file first.`), never "disabled" and never
  a shade alone. WCAG 1.4.3 exempts the text, not the explanation.
- **No hover, no active, no focus ring** on a disabled control (it is not
  focusable), and the fill does not move.
- The shipped pages that show both halves: `web/first-visit.html` (the
  saved-code gate: `disabled`, `aria-disabled`, `aria-describedby`) and
  `web/first-visit-preview.html` (`.disabled-reason` at 8 px).

## 5. The confirmation field

- **The label is `Confirm password`** — in the label, in the hint that names
  it, in the error and in every sentence. `Repeat the password`, `Repeat it`
  and `Repeat the new password` are retired (`BRAND.md` §Lexicon, *Retired
  terms*).
- **The noun** is *the confirmation field* — "the confirmation field is empty",
  "the two passwords do not match". The field's `name`, `id` and the error's
  `id` may be `password2`; the visible copy never says "repeat", "again" or
  "second password".
- **The mismatch message is** `The two passwords do not match.` — 15.04 px
  italic `--error`, 56ch, `role="alert"`, `aria-invalid="true"` and
  `aria-describedby` on `#password2`, 8 px under the field (§6.4). It is the
  shipped sentence (`app.py`'s three refusals) and needs no new claim.
- **The two fields are `type="password"`**, `autocomplete="new-password"` on a
  registration or a reset and `current-password` on a sign-in; the hint
  `At least 16 characters.` belongs to the password field only, once, above
  it, tied by `aria-describedby`.

## 6. The eight components

Each entry gives the states, the declaration, the markup and the geometry. The
CSS is the text `web/odile.css` carries; the markup is the pattern a page
keeps. `…` means "the page's own content".

### 6.1 Button

**States:** default, hover, active, focus-visible, disabled (with reason),
busy (§4.1), landing variant, secondary, quiet.

```css
button,.button,.primary,.download{
  display:inline-flex;align-items:center;justify-content:center;
  min-height:44px;padding:0 24px;border:1px solid var(--ink);border-radius:0;
  background:var(--ink);color:var(--paper);width:340px;
  font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.28em;
  text-decoration:none;cursor:pointer;
  transition:background 180ms cubic-bezier(.2,0,0,1),
             border-color 180ms cubic-bezier(.2,0,0,1)}
button:not(:disabled):not(.quiet):not(.secondary):hover,.button:hover,
.primary:hover,.download:hover,
button:not(:disabled):not(.quiet):not(.secondary):active,.button:active{
  background:var(--ink-hover);border-color:var(--ink-hover);color:var(--paper)}
button:focus-visible,.button:focus-visible,.primary:focus-visible,
.download:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
button::selection,.button::selection,.primary::selection,.download::selection{
  background:var(--paper);color:var(--ink)}
.secondary{border:1px solid var(--edge);background:transparent;color:var(--ink);
  width:auto}
.secondary:hover{background:rgba(28,24,19,.05);border-color:var(--ink);
  color:var(--ink)}
@media (max-width:560px){button,.button,.primary,.download{width:100%}}
```

- **The label names the action** (`Create account`, `Sign in`, `Send the
  code`, `Restore`); `Submit`, `Go`, `Continue`, `OK` and `Send` are retired
  as a control's whole label (row 6).
- **One filled control per screen.** The secondary and the quiet link are the
  other two roles; a second filled button is a decision the user did not ask
  for (row 4).

```css
.btn{display:inline-flex;align-items:center;justify-content:center;
  min-height:52px;padding:0 32px;border:1px solid var(--ink);border-radius:0;
  background:var(--ink);color:var(--paper);
  font:600 12px/1 var(--text);text-transform:uppercase;letter-spacing:.28em;
  text-decoration:none;
  transition:background 180ms cubic-bezier(.2,0,0,1),
             border-color 180ms cubic-bezier(.2,0,0,1)}
.btn:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
.btn:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.ghost{display:inline-flex;align-items:center;gap:10px;min-height:52px;
  padding:0 28px;border:1px solid var(--ink);border-radius:0;
  background:transparent;color:var(--ink);
  font:600 12px/1 var(--text);text-transform:uppercase;letter-spacing:.28em;
  text-decoration:none;
  transition:background 180ms cubic-bezier(.2,0,0,1),color 180ms cubic-bezier(.2,0,0,1)}
.ghost:hover{background:var(--ink);color:var(--paper)}
.ghost:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
@media (max-width:560px){.btn{width:100%}}
```

- **The landing variant** stays the sheet's own two rows: 52 px min-height,
  `0 32px` padding, 12 px caps at 600, **`.28em`**, full width at ≤560; it is a
  page class (`.btn` filled, `.ghost` outlined, `0 28px` and a 10 px gap for
  its arrow) so the product page's 340 px block is not widened by a marketing
  rule. Both classes are in the lint's scope. The shipped `.btn` and `.ghost`
  track at `.22em`; the sheet's rows are `.28em`, so ODL-1049 drops the page's
  value and the label widens by 0.72 px per character at 12 px — the button is
  159 px of content in a 340 px column at 1440 and full width at ≤560, so
  nothing wraps. The page keeps its own margins (`margin-top:32px` on the
  ghost) in a separate rule, because a margin is layout, not the component.
- **Measured, 390:** 354 × 44 px (full width at ≤560); 1440: 340 × 44 px;
  padding `0 24px`, label 10 px/600, `letter-spacing: 2.8px` (`.28em` at
  10 px), border 1 px `--ink`, radius 0. Every state keeps the 44 px height:
  the label does not move and the border does not change width.
- **Rows:** 4 (one primary), 5 (44 px), 6 (the label), 8 (busy/disabled), 11
  (hover has a focus equivalent).

### 6.2 Input (the field family)

**States:** default, focus, filled, error, disabled, read-only, long value,
placeholder; textarea; select.

```css
input[type=email],input[type=password],input[type=text],input[type=search],
input[type=number],select{
  display:block;width:100%;min-width:0;min-height:44px;padding:9px 2px 11px;
  background:var(--paper);color:var(--ink);
  border:1px solid var(--edge);border-radius:0;
  font:400 16.8px/1.4 var(--text)}
textarea{
  display:block;width:100%;min-width:0;min-height:84px;padding:12px 14px;
  background:var(--card);color:var(--ink);
  border:1px solid var(--edge);border-radius:0;resize:vertical;
  font:400 12.5px/1.55 var(--mono);overflow-wrap:anywhere}
input::placeholder,textarea::placeholder{
  color:var(--placeholder-on-paper);font-style:italic;opacity:1}
input:focus,textarea:focus,select:focus{
  outline:2px solid var(--ink);outline-offset:3px;border-color:var(--ink)}
input[readonly]{color:var(--ink)}
input[aria-invalid=true],input:user-invalid,
textarea[aria-invalid=true],textarea:user-invalid{border-color:var(--error)}
input:user-valid,textarea:user-valid{border-color:var(--ink)}
```

- **Default** is §2's boundary: `--paper` fill, 1 px `--edge` on all four
  sides, 9/2/11 padding, 44 px min-height, radius 0. The rendered height is
  45.52 px (1 + 9 + 23.52 + 11 + 1); the label above it, 8 px away.
- **Focus** is the 2 px `--ink` ring at 3 px offset **and** the border turns
  `--ink`; the ring is never removed, and it shows on `:focus` for a field
  (not only `:focus-visible`), because a pointer user in a field is in it.
- **Filled** is default; the label does not disappear and the value is
  `--ink` 16.8 px/1.4.
- **Error** is the border in `--error` plus the message of §6.4, 8 px under
  the field; `aria-invalid="true"` and `aria-describedby` on the field,
  `role="alert"` on the message. `:user-invalid` paints the border as typed
  without a POST; `novalidate` keeps the platform bubble out of the way.
- **Disabled** is §4.2: opacity .38, `cursor:not-allowed`, the reason 8 px
  under the field.
- **Read-only** (`readonly`, not `disabled`): the value stays `--ink`, the
  field stays focusable and selectable, and no other value changes. It is the
  claim and ceremony pages' email field — the account's own address, read,
  not editable. A read-only field is not a disabled one and carries no reason.
- **Long value:** the field does not widen and the page does not scroll; a
  249-character value scrolls inside the field (the measured worst case), and
  a 96-hex measurement wraps inside its cell, never below 12 px to fit.
- **Placeholder** is italic `--placeholder-on-paper` (5.75:1 on paper),
  `opacity:1`; it is never the label.
- **Textarea** is the one `--card` fill in the form family: 12/14 padding,
  12.5 px/1.55 mono, 84 px min-height, `resize:vertical`,
  `overflow-wrap:anywhere`. A page's `rows="8"` is markup, not a new
  min-height.
- **Select** takes the field rule unchanged (no page carries one today; the
  rule exists so the first one is not a new decision).
- **Measured, 390:** 354 × 45.52 px; 1440: 560 × 45.52 px in the 560 px form
  column and 672 px in the 720 px document column; the textarea 354 / 560 ×
  181 px (`rows="8"`).
- **Rows:** 1 (boundary), 3 (error in place), 5 (44 px), 8 (disabled), 11
  (focus).

### 6.3 Label and hint

```css
label{display:block;margin:0 0 8px;font-weight:600;line-height:1.3;
  color:var(--ink)}
.hint{margin:0 0 8px;font-size:16px;line-height:1.5;color:var(--soft);
  max-width:60ch}
.label--caps{font:600 10px/1 var(--text);letter-spacing:.24em;
  text-transform:uppercase;color:var(--soft)}
```

- **The label is above the field, 8 px away, and it is real**: a `<label
  for>` (visually hidden is allowed; a placeholder is not a label). Measured
  label box 354 × 23.39 px at 390 and 560 × 23.39 at 1440, top 8.0 px above
  the field's top at both widths.
- **The hint** is 16 px/1.5 `--soft`, 60ch, 8 px above the field and tied by
  `aria-describedby`. It says the one thing the field cannot (`At least 16
  characters.`, `The password you chose when you registered.`) and is
  persistent — never a tooltip, never a placeholder.
- **The caps label** (`.label--caps`) is the sheet's *Label (caps)* role: 10 px
  caps, 600, `.24em`, `--soft`. The landing's waitlist field takes it above a
  44 px field (`BRAND.md` §The landing page), and so does the console's filter
  bar above each 44 px control (ODL-1056; `BRAND.md` §Component states, *Filter
  bar*).
- The field label and the caps label are the two roles; a page does not invent
  a third size.
- **Rows:** 1 (the label names the field above it), 3 (the hint is not the
  error's slot), 6 (the label names the action for a control).

### 6.4 Error

```css
.err{margin:8px 0 0;font:italic 400 .94rem/1.5 var(--text);
  color:var(--error);max-width:56ch;overflow-wrap:anywhere}
```

- **The field's own message** is `.err`, `id="<field>-err"`, `role="alert"`,
  and the field carries `aria-invalid="true"` and
  `aria-describedby="<field>-err"`. Measured: box top 8.0 px below the field's
  bottom border at both widths; 15.04 px italic, 56ch, 354 / 535.55 × 22.56 px.
  The shipped `.err{margin:-8px 0 0}` put the message's line box 8 px
  **above** the field's bottom edge, so the invalid underline ran under the
  sentence (row 3's measured fail); the positive 8 px is the fix.
- **The form-level error** (a rate limit, a refused write) is the page's
  `id="notice"` slot: the same `.94rem` italic `--error` line, `role="alert"`,
  16 px under the last field and directly above the action; the state keeps
  its form and its one action, so the retry is the same button. It never takes
  the field's `#error`/`aria-describedby`, and one state carries one alert.
- **Never** a red fill, a red primary button or an icon; colour is never the
  only signal (the sentence is the signal).
- **Rows:** 3 (error in place, ARIA triad), 6 (the message names the field),
  12 (the copy names the action, not the pointing device).

### 6.5 Checkbox

**States:** default, checked, focus, error, disabled.

```css
.check{display:flex;align-items:flex-start;gap:12px;min-height:44px;
  padding:8px 0;margin:8px 0;font-size:16px;line-height:1.5;font-weight:400;
  color:var(--soft);max-width:54ch;position:relative;cursor:pointer}
.check input{position:absolute;opacity:0;width:18px;height:18px;margin:0;
  cursor:pointer}
.check .box{flex:0 0 18px;width:18px;height:18px;margin-top:2px;
  border:1px solid var(--edge);background:var(--paper)}
.check input:checked + .box{border-color:var(--ink)}
.check input:checked + .box::after{content:"";display:block;width:10px;
  height:10px;margin:3px;background:var(--ink)}
.check:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.check-text{min-width:0}
.check-text .err{margin:8px 0 0}
```

```html
<label class="check">
  <input type="checkbox" id="consent" name="consent" value="yes"
         aria-describedby="consent-err">
  <span class="box" aria-hidden="true"></span>
  <span class="check-text">I agree to the <a href="/terms">terms</a> and the
    <a href="/privacy">privacy policy</a>.</span>
</label>
<p class="err" id="consent-err" role="alert">…</p>
```

- **The `label` is the row and the row is the target.** The whole
  `<label class="check">` toggles the box: measured 354 × 64 px at 390 (two
  lines) and 549.7 × 44 px at 1440 (one line), never under 44 px. The drawn
  box is 18 × 18 px, `--edge`, `--paper` fill; checked, a 1 px `--ink` border
  and a 10 × 10 px `--ink` square at 3 px. No native control is drawn.
- **`font-weight:400` is part of the rule**, not a default: `label` is 600 for
  a field label, and a `<label class="check">` would otherwise inherit it.
- **The error** is the checkbox's own `.err`, 8 px under the row, tied by
  `aria-describedby` on the input; it is never inside the label element (a
  `<p>` is not phrasing content).
- **The shipped markup is a `<div class="check">` with a nested `<label>`**
  (`web/register.html:160–167`), so the row itself toggles nothing and the
  label measured 385.2 × 20.8 px at 1440 (row 5's fail). ODL-1049 replaces it
  with the label form above.
- **Rows:** 5 (the row is the target), 3 (the error's place), 8 (disabled),
  11 (the ring on the row).

### 6.6 Link

```css
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--soft);
  text-decoration-thickness:1px;text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
a:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.quiet{display:inline-flex;align-items:center;gap:9px;min-height:44px;padding:0;
  border:0;background:transparent;color:var(--ink);
  font:600 10px/1 var(--text);letter-spacing:.20em;text-transform:uppercase;
  text-decoration:underline;text-decoration-thickness:1px;
  text-decoration-color:var(--edge);text-underline-offset:.22em;cursor:pointer}
.quiet:hover{text-decoration-color:var(--ink)}
.quiet:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
```

- **An inline prose link** is ink with a 1 px underline; hover thickens it to
  2 px and does not change the colour; visited stays `--ink`. **The exception
  to the 44 px target is the inline prose link**, and only it
  (`BRAND.md` §Accessibility tokens).
- **A standalone link is a target:** `display:inline-flex; align-items:center;
  min-height:44px` — the page's own `.foot a`, `.note a`, `p.way a` carry it,
  and that is why `min-height` on `a` is **not** in the owned list (§7).
- **The quiet / link button** (`.quiet`) is the third control role: no box,
  10 px caps 600 `.20em`, a 1 px `--edge` underline at `.22em` offset, 44 px
  tall. The shipped border-bottom variants (`home.html`'s `.quiet`, the
  `.judge a`/`.door a` classes) are the same role drawn with a border; the
  sheet's underline form is canonical, and the landing keeps its own
  `.door`/`.judge` rules because their 3 px offsets and caps are the page's.
- **Measured:** the quiet control 185.14 × 44 px at both widths; a footer link
  38.69 × 44 px.
- **Rows:** 5 (targets), 11 (hover and focus), 6 (the link text names where
  it goes).

### 6.7 Table

**States:** default (a table with a visible caption), stacked (its own column
narrower than 35 rem).

```css
.table-wrap{container:tablecol / inline-size}
.table{width:100%;border-collapse:collapse;margin:0 0 16px;font-size:16px;
  line-height:1.5}
.table caption{margin:0 0 8px;text-align:left;font-size:16px;line-height:1.6;
  color:var(--soft);max-width:60ch}
.table th{text-align:left;vertical-align:bottom;font-weight:600;
  font-size:.76rem;line-height:1.5;letter-spacing:.05em;text-transform:uppercase;
  color:var(--soft);padding:0 14px 7px 0;border-bottom:1px solid var(--line)}
.table td{vertical-align:top;padding:10px 14px 10px 0;
  border-bottom:1px solid var(--line-soft)}
.table td a:first-child{display:inline-flex;align-items:center;min-height:44px}
.table tr:last-child td{border-bottom:0}
@container tablecol (max-width:calc(35rem - 1px)){
  .table thead{position:absolute;width:1px;height:1px;padding:0;margin:-1px;
    overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
  .table tr{display:block;padding:13px 0;
    border-bottom:1px solid var(--line-soft)}
  .table tr:last-child{border-bottom:0}
  .table td{display:block;width:auto;padding:0 0 3px;border:0}
}
```

```html
<div class="table-wrap">
  <table class="table inventory">
    <caption>Machines owned by this account.</caption>
    <thead><tr><th scope="col">Name</th><th scope="col">Machine</th></tr></thead>
    <tbody><tr><td><a href="/machine">house</a></td><td>…</td></tr></tbody>
  </table>
</div>
```

- **The caption is visible at both widths** — it is the table's name and the
  stack keeps it. The header row leaves the visual flow at the stack, stays in
  the DOM, and every cell keeps its `scope`d header.
- **Column widths, column count and the stacked cell's label text are the
  page's**, under the page's own class: `.inventory td:first-child{width:38%}`
  and `.inventory td:nth-child(2)::before{content:"Machine · "}` stay in the
  page. The component owns the type, the hairlines and the stacking mechanics.
- **Measured:** 354 × 288.59 px stacked at 390 (caption 25.59 px), 672 ×
  188.83 px at 1440 (caption 610.78 × 25.59); the first cell's link is
  47.92 × 44 px at both widths; the column label is 12.16 px/600/0.608 px
  (`.05em`)/uppercase `--soft` with a 1 px `--line` rule; a cell is 16 px with
  a 1 px `--line-soft` hairline. Zero page overflow at 320, 390 and 1440.
- **The console's table stacks at its own container**: ODL-1034's six-column
  account table stacks at 42 rem (`table.accounts`, the console's class), not
  at this component's 35 rem — a container width is the page's layout, not an
  owned property (§7). The type, the hairlines and the stacking mechanics are
  the sheet's; `web/admin.html` reads `web/odile.css` like every other `web/`
  page (ODL-1056).
- **Rows:** 5 (the row link is 44 px), 10 (an empty table is the empty state
  below, not a bare header).

### 6.8 Empty state

```css
.empty{margin:0;font-size:17px;line-height:1.6;color:var(--ink);max-width:60ch}
```

```html
<p class="empty">No session yet.</p>
<div class="act"><a class="quiet" href="/">Open your workspace</a></div>
```

- **One sentence naming what is missing and one action.** No apology, no
  illustration unless it earns its place, never "No data", never three
  competing actions. The sentence is the *empty/loading* type role: 17 px/1.6
  `--ink`, 60ch (measured 354 × 27.19 px at 390, 648.95 × 27.19 at 1440).
- The action is one of the component roles — the quiet link here, a filled
  button when the empty state is the screen's whole job — 16 px under the
  sentence.
- **Rows:** 10 (the empty state names the next action), 4 (one primary).

## 7. The owned-property list

`tools/brand_lint.py` reads each page's `<style>` blocks and fails a page
outside `web/odile.css` that declares an owned property in an owned scope.
ODL-1049 transcribes this table as its `OWNED` constant; the matching rule is
one sentence, and it is exact:

> A rule fails when **one of its comma members' base simple selector** (the
> member with its pseudo-classes, pseudo-elements and attribute selectors
> removed) is a **base scope** below and the rule's body declares one of that
> scope's **properties**; or when **any simple-selector token** in a member is
> a **block head** below, whatever the body says. Row 31 is the one
> declaration-site check rather than a property check: a rule whose selector is
> `:root` fails, and ODL-1049 runs it as its own `:root{` grep.

| # | Scope (base simple selector) | Owned properties | The sheet's one declaration |
|---|---|---|---|
| 1 | `button`, `.button`, `.primary`, `.secondary`, `.quiet`, `.download`, `.btn`, `.ghost` | `letter-spacing` | `.28em` (`.20em` on `.quiet`) |
| 2 | same | `font`, `font-size`, `font-weight`, `font-family`, `line-height` | `600 10px/1 var(--text)` |
| 3 | same | `text-transform` | `uppercase` |
| 4 | same | `min-height` | `44px` |
| 5 | same | `padding`, `padding-*` | `0 24px` (`0 32px` landing) |
| 6 | same | `border`, `border-color`, `border-radius` | `1px solid var(--ink)`, radius `0` |
| 7 | same | `background`, `background-color` | `var(--ink)`; hover `var(--ink-hover)` |
| 8 | same | `color` | `var(--paper)`; secondary `var(--ink)` |
| 9 | same | `cursor`, `opacity` | `pointer`; disabled `not-allowed`, `.38` |
| 10 | same | `text-decoration`, `text-decoration-color`, `text-decoration-thickness`, `text-underline-offset` | the quiet role's `.22em` underline |
| 11 | same | `outline`, `outline-offset` | `2px solid var(--ink)`, `3px` |
| 12 | same | `display`, `align-items`, `justify-content` | `inline-flex` / `center` |
| 13 | same | `transition`, `white-space` | `180ms cubic-bezier(.2,0,0,1)` |
| 14 | `input`, `textarea`, `select` | `border`, `border-top`, `border-right`, `border-bottom`, `border-left`, `border-color`, `border-*-color` | `1px solid var(--edge)`; invalid `var(--error)`; focus `var(--ink)` |
| 15 | same | `border-radius` | `0` |
| 16 | same | `background`, `background-color` | `var(--paper)`; textarea `var(--card)` |
| 17 | same | `padding`, `padding-*` | `9px 2px 11px`; textarea `12px 14px` |
| 18 | same | `min-height`, `height` | `44px`; textarea `84px` |
| 19 | same | `font`, `font-size`, `font-weight`, `font-family`, `line-height` | `400 16.8px/1.4 var(--text)`; textarea `12.5px/1.55 var(--mono)` |
| 20 | same | `color`, `opacity` | `var(--ink)`; placeholder `var(--placeholder-on-paper)` |
| 21 | same | `outline`, `outline-offset` | `2px solid var(--ink)`, `3px` |
| 22 | same | `display`, `cursor`, `appearance`, `-webkit-appearance`, `resize`, `overflow-wrap`, `-webkit-text-security` | the field's block display, `vertical` resize, `anywhere` wrap |
| 23 | `label` | `font`, `font-size`, `font-weight`, `font-family`, `line-height`, `color`, `letter-spacing`, `text-transform`, `display` | `block`, `600`, 1.3, `var(--ink)`; caps `10px`, `.24em` |
| 24 | **block head** `.err` | any declaration | §6.4 |
| 25 | **block head** `.hint` | any declaration | §6.3 |
| 26 | **block head** `.check`, `.box`, `.check-text` | any declaration | §6.5 |
| 27 | **block head** `.disabled-reason` | any declaration | §4.2 |
| 28 | **block head** `.progress` | any declaration | §4.1 |
| 29 | **block head** `.table`, `.table--stack` | any declaration | §6.7 |
| 30 | **block head** `.empty` | any declaration | §6.8 |
| 31 | selector `:root` | every custom property | §1 |

**Deliberately not owned**, with the measured reason:

- **`width`, `max-width`, `min-width`** on a control: `.top button{width:auto}`
  (`web/account.html:49`) is the masthead's layout, and the 340 px / 100 %
  pair is the sheet's. Owning width would fail a page's own context rule.
- **`margin`** on `label`, `.check`, `.quiet`: the page's grid supplies the
  negative margin the waitlist band needs (`web/home.html:153`), and the
  component's 8 px is a default the page may complete.
- **`min-height`, `display`, `align-items`** on `a`: a standalone link's 44 px
  target is the page's decision (`.foot a`, `.note a`, `p.way a`); only the
  inline prose link is the exception, and the sheet cannot know which is which.
- **`color`, `text-decoration-color`, `text-underline-offset`** on `a`: the
  landing's nav (3 px offset, `--edge`), its footer, the demo door and
  `templates/status.html` each carry a documented variant.
- **everything on `a`**: `templates/status.html` is outside ODL-1049's touches
  and `web/roadmap.html` is generated; both carry the sheet's link rule, and
  owning a link property would make the lint red on a page no card in this
  lane edits. Recorded, not silent: the inline link's copy is reviewed, not
  linted.
- **`th`, `td`, `tr`, `table` bare**: the status page and the console's
  `table.accounts|.log|.codes` own their column mechanics; the table's
  component scope is the `.table` class.

**The rule's scope:** `web/*.html` plus `templates/verify.html`, read against
the one declaration site, `web/odile.css`. `templates/status.html` is the one
surface named out of the rule — a self-contained CSP page with one inlined face
and its own `<style>` — and no `docs/design/` glob is in it
(`docs/design/README.md` rule 3).

**What the probe measured** (`docs/evidence/design-quality-components-spec.md`
§4, at the ODL-1049 branch): **299 rules in 13 of the 18 files** — the eleven
`web/` component pages, `templates/verify.html`, and the console, which at that
head still carried its private copy. The five files it leaves alone are exactly
the five `docs/design/DESIGN-DEBT.md` marks *no component rules to
consolidate* — `web/faq.html`, `web/privacy.html`, `web/terms.html`,
`web/roadmap.html`, `templates/status.html` — so a page's own layout (`hero`,
`stack`, `foot`, the roadmap's mono skip link, the status report's rows) does
not trip it.

**ODL-1056 closed the console.** ODL-1034's rebuild left `web/admin.html` with
11 private component rules at ODL-1049's head; ODL-1056 (`t_9b1838f7`) moved
the page onto `web/odile.css`, dropped that copy, and deleted ODL-1049's
filename constant. No page is named out of the component rule now except
`templates/status.html`. `web/roadmap.html` needs no name either: generated by
`tools/roadmap_page.py`, it declares none of the signature declarations, and
the probe leaves it clean.

## 8. Geometry at 390 and 1440

Measured on the reference implementation, `device_scale_factor` 1.

| Component | 390×844 | 1440×900 |
|---|---|---|
| Page inset / column | 18 px, column 354 px | 24 px, form column 560 px, document column 672 px |
| Field | 354 × 45.52 px; border 1 px each side; padding 9/2/11 | 560 × 45.52 px (form), 672 × 45.52 (document) |
| Label → field | 8.0 px (label box 354 × 23.39) | 8.0 px (560 × 23.39) |
| Hint → field | 8.0 px (354 × 24) | 8.0 px (560 × 24) |
| Error → field | 8.0 px below; 354 × 22.56 | 8.0 px below; 535.55 × 22.56 |
| Textarea | 354 × 181 px (`rows="8"`) | 560 × 181 px |
| Checkbox row | 354 × 64 px (two lines), min 44 | 549.7 × 44 px; box 18 × 18 |
| Filled button | 354 × 44 (full width at ≤560) | 340 × 44 |
| Secondary button | 249.66 × 44 | 249.66 × 44 |
| Disabled button + reason | 354 × 44; reason 8.0 px below, 354 × 21.06 | 340 × 44; reason 560 × 21.06 |
| Progress rule | 354 × 2 | 672 × 2 |
| Table | 354 × 288.59 stacked; caption 25.59; row link 47.92 × 44 | 672 × 188.83; caption 610.78 × 25.59; row link 47.92 × 44 |
| Empty line | 354 × 27.19 | 648.95 × 27.19 |
| Quiet control | 185.14 × 44 | 185.14 × 44 |
| Footer link | 38.69 × 44 | 38.69 × 44 |
| Horizontal overflow | 390/390 | 1440/1440 |

Contrast, measured from the render: the field boundary 3.61:1 at both widths
(token 3.60); ink on paper 13.33:1; soft on paper 7.55:1; error on paper
7.82:1. Reduced motion: the progress rule's `animation-name` is `none` and its
transform is `scaleX(.5)`; every transition is `0s`.

## 9. What moves, and on which card

This card changes no `web/` byte. The list is the migration ODL-1049 (and, for
the measured pages, ODL-1050, ODL-1051 and ODL-1056) executes; a page keeps its
markup, its layout classes and its own words, and drops the declarations the
sheet now owns.

| Where | Today | After |
|---|---|---|
| The sixteen `web/` pages and `templates/verify.html` | a private `:root` on every one of them (18 blocks over 17 files; `first-visit-preview` has two) | one `:root` in `web/odile.css`; a page's `:root{` fails the lint. `templates/status.html` keeps its own (ODL-1049's DoD), so its tokens do not move |
| `web/register.html` (and the other ten `web/` pages) | `button,.button{…15px 24px 14px 26px…letter-spacing:.28em…}` — 11 `web/` pages and `templates/verify.html` carry the rule | the sheet's one button rule; the page keeps only its own widths and contexts |
| `web/register.html:160` | `<div class="check">` with a nested `<label>` (label 385.2 × 20.8 at 1440) | `<label class="check">` (row 44 px, the row is the target) |
| `web/index.html`, `web/home.html` | the field is an underline ("No box") | §2's four-sided boundary on the `--paper` fill; the page's 6/22/34 px gaps and 80 px wordmark stay |
| `web/admin.html` | its private copy | the sheet: ODL-1056 (`t_9b1838f7`) moved ODL-1034's rebuilt console onto `web/odile.css`, dropped its 11 private rules and deleted ODL-1049's filename constant; the page keeps only its layout |
| `web/roadmap.html` | its own `:focus-visible` ring and mono skip label | generated: the edit lands in `tools/roadmap_page.py`; the mono skip label is the sheet's one exception |
| `templates/verify.html`, `web/verify.html`, `web/verify-public.html` | the same component copies | the sheet; the page keeps its report shell |
| `templates/status.html` | its own link rule and report tables | untouched (outside the lane's pages; the owned list leaves it clean) |
| `web/first-visit.html` | `.consent`, `.progress`, the disabled gate; `main` at `:263` carries no `aria-busy` | `.check`, the sheet's `.progress`, the sheet's `.disabled-reason`, and `aria-busy="true"` on the state's `<main>` (§4.1's target markup); the embed and the release re-cut are ODL-1049's |
| `/register` (ODL-1050) | rows 1, 2, 3, 5, 8 fail at the seed head | re-measured against this spec; row 2's exception is closed (2026-12-29) and its reveal is the pinned control in §3, built by t_97f7ac4d |
| `/first-visit` (ODL-1051) | rows 1, 2, 6, 7, 8 fail | re-measured; the page is §4.1's visual reference and takes `aria-busy` (§9, first-visit row) |

`BRAND.md` §Component states carries the values once, re-cut in this commit;
§Brand review row 1's "the Text input default row still carries the shipped
underline" paragraph is resolved by §2, and row 2's reason is the measurement
in §3.

## 10. The twelve rows, component by component

| Row | Answered by |
|---|---|
| 1 field boundary visible | §2, §6.2 (the four-sided `--edge` boundary, 3.61:1) |
| 2 password reveal | §3 — the pinned control (§3.1: markup, values, state model, placement); the exception is closed and the build is t_97f7ac4d |
| 3 error in place | §6.4 (8 px under the field, the ARIA triad), §6.5 (the checkbox's own error) |
| 4 one primary action | §6.1 (one filled; secondary and quiet are the other roles), §6.8 |
| 5 targets ≥ 44 px | §6.1, §6.2, §6.5 (the row is the target), §6.6, §6.7 (the row link) |
| 6 label names its action; `Confirm password` | §5, §6.1, §6.3 |
| 7 every noun from §Lexicon | §5 ("the confirmation field", not "repeat") |
| 8 loading and disabled designed | §4.1, §4.2 |
| 9 destructive quiet | §6.1 (destructive is the secondary or the quiet role, never the fill) |
| 10 empty state names the next action | §6.8, §6.7 (an empty table uses it) |
| 11 nothing hover-only | §6.1, §6.2, §6.5, §6.6 (every hover has its `:focus-visible`) |
| 12 no "click" in copy | §5, §6.4 (the copy names the action: *follow*, *open*, *choose*) |

## 11. What this spec does not decide

- **The screen's own copy** — the field inventory, the hint sentences and the
  state words belong to the product spec and to `docs/CLAIMS.md`; the spec
  names the slots, not the sentences.
- **The landing's page classes** (`.btn`, `.ghost`, `.door`, `.nav`,
  `.foot`, `.wait-form`): the sheet's button and link roles are declared; the
  landing's compositions stay the page's.
- **The console** (`web/admin.html`, `/admin*`): ODL-1033/ODL-1034 own its
  comp, its 42 rem table and its chip; since ODL-1056 the page reads
  `web/odile.css`, so the component rule holds it like any other `web/` page.
- **The tenant page's embed and release cut**: ODL-1049's release mechanics,
  not a design decision.
