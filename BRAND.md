# Odile — brand sheet

A quiet, classical identity for a product whose promise is that nothing is seen.
A single word — or, once the page has a header, the one headline — set very
large on a pool of paper, with a seventeenth-century painting filling the rest of
the screen. No accent colour, no ornament, nothing that moves.

This sheet is the build contract. Every value below is copyable: a hex, a size
in pixels or rem, a weight, a duration, a measured contrast ratio. Where a rule
does not apply, the sheet says so and why. `docs/brand/REVIEW.md` is the
five-test review; `tools/brand_lint.py` enforces the palette, the surface rules
and the sheet's completeness.

## Contents

| Section | Answers |
|---|---|
| The name | Where the identity comes from, and the six rules it enforces |
| Name and mark | Wordmark, the website icon, clear space, minimum size, lockups |
| Palette | Every hex, its use, and every measured contrast pair |
| Accessibility tokens | Role tokens, focus, target size, measure, zoom, semantics |
| Typography | Every role, size, weight, line height, tracking and fallback |
| Spacing and layout | The 4 px scale, containers, breakpoints, rhythm |
| Component states | Button, input, password reveal, textarea, checkbox, link, skip link, focus, disabled, error, empty, loading |
| Iconography | The glyph set, the stroke, and the no-icon-family rule |
| Motion | Durations, easing, what moves, reduced motion |
| Art direction | The Ruysch, its grade, its crop, the veil, product artwork |
| The landing page | The home page's header, hero, sections and both door states; the waitlist page and its confirmation, with values |
| Voice | Rules, five before/after pairs, formats, lexicon |
| Email | Invite, confirmation, ready, the booking receipt and the brief, with subject lines and structure |
| Account and machine pages | The state block, the machine record, the first hour's forms, confirm, `/verify` and the recovery moment |
| Video | Title, caption and end cards at 1440 and 390 |
| Product surfaces | What each surface carries and what it never carries |
| Odile Mobile (the phone surface) | The phone's cut, what ODL-1041's layer keeps and what retired with the renderer |
| Interaction | One primary, destructive actions, overlays, keyboard |
| Brand review | The procedure and the verdict format |
| Change log | Every edit to this sheet |
| Do / Don't | Pairs, not adjectives |

## The name

Odile of Alsace was given a house on a hill about 690 and kept it until she
died. The gift is documented; the blindness, the restored sight and the spring
are legend, written down three centuries later. The brand is built on the gift
and lit by the legend, and never presents one as the other.

Her name carries both readings. The old German *ōt* is "heritage, possession" —
what is yours by right. The tenth-century life glosses her baptismal name
*Sol Dei*, the sun of God. The machine is both: yours, and the thing you see by.

Say it *oh-DEEL* (French). Never *oh-dyle*, never *ODL* in copy, never
"Odile.ai".

The story is the source, not the surface. One painted saint is in the system:
the website icon is a detail of Saint Ottilia's head from Lucas Cranach the
Elder's *Saints Christina and Ottilia* (Katharinenaltar, Dresden), and it lives
only in browser chrome, never on a page. No other saint is depicted on any
surface: no crozier, no Latin, no feast-day promotion, and no blindness used as
a metaphor. The ring is the O of the name and the wall in plan; the icon is her
face. The painting is the lit room; every other surface is a page.

These rules sit beside the palette, and are enforced like it:

- **A house, not a platform.** The agent keeps the house; the owner holds the
  only sign-in. Never "platform", "instance", "our servers" or "we'll set it up
  for you".
- **The seal is the key.** *Key* means the boot key in the measured command line
  — a public key with no private half — and the disk key sealed to the measured
  boot. The owner's credential is the sign-in; the way back is the recovery
  code. A setup token, an API token or a session is a token.
- **A boundary, not a shield.** Say where another's authority stops. Never
  "fortress", "vault", "impenetrable" or "unhackable".
- **Kept.** *Kept* is the word for durability; a backup is a copy, not a vault.
- **Readable is the patronage.** Contrast is measured against the composited
  surface, every public page gets a screen-reader read-through, and colour never
  carries meaning alone.
- **The agent says "I".** Never "we", never an emoji, never performed warmth.
  Silence is its default; it speaks when it has something to report or is asked.

The full note — sources, the split between documented, estimated and legend,
and the lexicon: `docs/brand/ST-ODILE.md`.

## Name and mark

### Wordmark

- **Text:** `Odile`, title case, one word. Never `ODILE`, `odile`, `Odile.`,
  `Odile™` or a typographic ligature.
- **Face:** Cormorant Garamond 500, roman (not italic).
- **Size:** `clamp(5rem, 7.1vw, 6.7rem)` on the waitlist page — 80.0 px at 390
  and 102.24 px at 1440. The floor is 5rem, not 4.6rem; the old floor rendered
  73.6 px and contradicted this sheet. On a product page the wordmark is the
  header mark, not the page's voice: `1.5rem` (24 px) on the document and form
  pages and `2rem` (32 px) on the report pages, the first-visit pages and the
  demo sign-in — the pairing is §Typography, *Two section-title roles*. The home
  page takes the document shell: its wordmark is the 24 px header masthead and
  its voice is the `<h1>` (§The landing page).
- **Line height:** .88. **Tracking:** −.03em. **Colour:** `--ink`. One line.
- **Clear space:** 0.5 × the rendered type size on all four sides — 12 px at
  24, 16 px at 32, 40 px at 390 and 51 px at 1440 on the waitlist page — measured to
  other elements, not to the viewport edge (the page inset may be smaller).
  Nothing enters it: no rule, image edge, caption, button or second line. The
  shipped pages hold it, measured from the wordmark's box to the h1's box: the
  24 px mark clears by 12.0 px at 390 and 20.0 px at 1440 on claim, ceremony,
  register and forgot, 21.7 / 31.7 px on privacy, faq and terms, and 24.0 px
  at both widths on account; the 32 px mark clears by 26.3 / 34.3 px on
  `/verify` and `/verify-public`, 20.0 px at 390, 320 and 1440 on `/roadmap`,
  `/status` and the tenant `/verify` page (`templates/verify.html`, whose ≤560
  header margin rose from 24 to 32 px in t_fc412bd9 and re-embedded it in
  `2026.11.23-5`, and which ODL-926 re-embedded again in `2026.11.23-8` with
  its first-visit page), 16.6 px on `/first-visit` and 37.6 px on
  `/first-visit-preview` at both widths. Claim, ceremony, register and forgot
  sit exactly at the 12 px floor at 390, and every other page clears its floor
  at both widths. (The inked text sits
  further from the h1 — 20.1 / 28.1 px on claim, 29.8 / 39.8 px on privacy,
  33.5 / 41.5 px on `/verify` — because the wordmark's line box is taller than
  its glyphs; the box is the figure this rule measures.)
- **Minimum size:** 24 px on a page — the product header. The waitlist page's
  floor is 80 px, and the video card's 390 rendition is 27.6 px, which is above the
  minimum and needs no exception (§Video). Nothing on a page sets the wordmark
  below 24 px.
- **Position:** on the waitlist page, top of the 520 px marketing column, 22 px
  above the description; it is the loudest thing on that page and the only
  thing at that size. On the home page it is the first box of the header — 10 px
  from the top at ≥981 and 8 px at ≤980 (the glyphs' 21.1 px line box is centred
  in a 44 px hit box). Its clear space is measured box to box: 12.0 px to the nav row,
  which is the header's second row at ≤980 (the `gap` is 12 px for that
  reason), 737.4 px to the nav at 1440 where the nav sits in the right-hand
  group, and 95.0 px above the h1 at 1440 and 105.0 px at 390. Superseded
  2026-12-02: the editorial home page's `88.0 / 182.7 px` and its 26.0 px
  reading were measured against a header whose nav followed the wordmark
  directly; v3's nav is right-aligned and the hero is a split.

### The website icon

- **Source:** `web/icon-source.jpg` — a 475×475 crop of Lucas Cranach the
  Elder, *Saints Christina and Ottilia*, 1506, reverse of the right wing of
  the Katharinenaltar, Dresden (Galerie Alte Meister), public domain, from the
  2210×4231 Wikimedia Commons reproduction. `web/icon-source.txt` records the
  URL, both hashes and the box; `web/icon-source-supplied.jpg` is the 480×480
  JPEG Savio supplied on 2026-11-13, byte-identical. The right-hand figure is
  Saint Ottilia — Odile — the name the house carries.
- **One rendition, every size.** The icon is the painting itself, warmed to the
  sheet's grade and rendered once at 512 px, then downsampled with LANCZOS to
  every size — 16, 32, 48, 180, 192 and 512. There is no second drawing and no
  per-size pass: the 16 px tab entry is the 512 px master downsampled, and
  `tests/test_web_icon.py` asserts exactly that. Savio, 2026-11-13: a separate
  16 px sign was tried and retired (Change log). The grade, measured on the
  master: mean HSV saturation 0.34 and hue 41° (the source crop is 0.20);
  R−B 12 / 29 / 56 across the luminance bands (deepest, 10–25 %, above the
  25th percentile); top-decile luminance 208. At 16 px the face averages 172
  luminance against 59 in the corners, the skin keeps a mean R−B of 64, and no
  eye-band cell falls below 140 — the eyes are a shadow about 20 levels under
  the cheek, not a black socket. The reduction gives up the craquelure, the
  halo's rays and the veil's folds; it keeps the warm face, the pale wimple and
  the dark ground. `docs/brand/ICON-PROOF.png` is the at-size proof.
- **Files:** `favicon.ico` (16/32/48, one rendition), `icon-32.png`,
  `icon-192.png` and `icon-512.png` (the same rendition), `apple-touch-icon.png`
  (180: the head on an opaque paper mount, 12 px of paper on every side).
  Served first-party with `cache-control: public, max-age=31536000, immutable`.
  On a tenant machine the same five files are carried inside the signed
  installer, written to the machine's own icon root and answered there by its
  page server at `/favicon.ico`, `/icon-32.png`, `/icon-192.png`,
  `/icon-512.png` and `/apple-touch-icon.png` — the paths `/verify` and the
  first-visit page link — with the same types and the same immutable cache, so
  neither page asks HQ for its tab. The public demo host is the one place where
  the three files its sign-in page links (`favicon.ico`, `icon-32.png`,
  `apple-touch-icon.png`, the same bytes) sit beside that page in
  `/srv/odile-demo` and the demo block answers those three paths itself with
  one static handle and the same cache; `/icon-192.png` and `/icon-512.png`
  stay the page server's for the Webapp shell. `tools/icon_build.py`
  regenerates every one from the source.
- **Use:** the browser icon only. It appears in `rel=icon` and
  `rel=apple-touch-icon` links, never as an `<img>`, never in a page body,
  never as a `data:` favicon, never in an email or a video card. The tab is
  Odile's on every surface this sheet paints: the pages under `web/`, a
  tenant's `/verify` and first-visit page, the demo host's own sign-in page,
  and the Hermes Webapp the owner lands on after signing in. The gateway's
  server-rendered `GET /login` is the one screen that still shows the vendor's
  tab icon, because v0.23.0 exposes no seam for it
  (`docs/runbooks/install.md`, *What is not themed*). The Website icon is the
  Webapp's tab too: the installer copies `odile-favicon.ico` and
  `odile-apple-touch-icon.png` into the built bundle and points the shell's
  three tab links at them, so the vendor's Nous mark is no longer what the tab
  shows. The vendor's `apple-touch-icon.png` stays in the bundle as a vendor
  file, and the About hero (`Powered by Hermes`) is the remaining vendor
  credit. Savio, 2026-11-13: "Could the favicon also apply on the Hermes agent
  web interface page after logging in (e.g. https://demo.odile.fyi/ logged
  in)? Currently it shows the Hermes favicon." The credit sits in the HTML
  comment beside the link on every page: "Lucas Cranach the Elder, Saints
  Christina and Ottilia (Katharinenaltar, Dresden). Public domain. Source:
  Wikimedia Commons."
- **Clear space:** the 16/32/48 tab canvas is edge-to-edge; the 180 touch
  icon carries a 12 px paper mount. Do not crop closer than the chin.
- **Minimum size:** 16 px. Never recoloured, outlined, rounded, given a
  second ring or animated; never flipped, never cropped to the eyes, never
  placed on a gradient.

### Lockups

- **There are none.** No wordmark + ring lockup, no monogram, no icon family,
  no `Odile — <tagline>`, no "by Odile" endorsement, no partner lockup.
- The only approved arrangement *as a unit* is the video end card: wordmark,
  claim and two addresses at fixed positions (§Video). That is a card layout,
  not a lockup. The waitlist page's wordmark above its description is not a
  lockup either; the description follows 22 px below and stands on its own.
- There are no logo files. No SVG wordmark, no PNG wordmark, no outlined
  wordmark: the wordmark is live text in Cormorant every time. The website
  icon is a raster set, not a vector mark.

## Palette

| Token | Hex | Use |
|---|---|---|
| `--paper` | `#EADFC4` | The light pool, the button text. Old paper: deeper and yellower than ivory, never `#FFF`. |
| `--ink` | `#1C1813` | Wordmark, field text, button fill. |
| `--soft` | `#4A4136` | Description, confirmation sub-line, secondary text. |
| `--oxblood` | `#6E2A2A` | The second ink: rules, numerals, small-caps labels, the plate's ground rule. The same value as `--error`; never a fill, never a button, never a status colour on its own. |
| `--edge` | `rgba(28,24,19,.55)` | The field underline and control boundaries. Composited `#797263` on paper, 3.60:1 — reads as an edge, not a rule. |
| `--ink-hover` | `#2A241C` | Hover for the one filled button and any ink surface. Never `#000`. |
| `--backdrop-base` | `#0B0806` | The warm black behind the painting only. Never text. |

There is no accent colour. Oxblood is a second ink, not an accent: darker than
`--soft`, never a fill, and no state is carried by it alone. Contrast comes
from ink on paper, and from the paper against the painting. The website icon is
a warm-graded painting, not a UI surface: its colours are artwork tones,
measured on the master in §Name and mark, and they never leave the icon.

### Product extension

The Webapp, claim, verify, status and demo surfaces use the same paper/ink core
plus neutral steps for cards, rules and machine text. No new hue; the only
saturated colour is oxblood, and it is either an error or a rule.

| Token | Value | Use |
|---|---|---|
| `--card` | `#F2E9D4` | A raised paper panel; one step lighter than the page, 1.10:1 against paper. Pair it with `--line`; never rely on the fill alone as a boundary. |
| `--paper-light` | `#F6EFDF` | The lightest paper; one highlight, never a second background. |
| `--panel` | `#DDD0AE` | A recessed sand panel: credentials, the report. One step darker than the page, 1.16:1. Pair it with `--line`. |
| `--line` | `rgba(28,24,19,.18)` | A structural rule, composited `#C5BBA4` on paper (1.44:1). Never a border on every box, never text. |
| `--line-soft` | `rgba(28,24,19,.10)` | A division inside a panel, composited `#D5CBB2` on paper (1.22:1). Never text. |
| `--placeholder` | `#5D5244` | Italic field placeholder on the marketing veil; 5.75:1 on paper, 5.52:1 on the 1440 veil, 5.06:1 on the darkest rendered field pixel (`#DCD2B8`, 390), 6.31:1 on `--card`. |
| `--placeholder-on-paper` | `#5D5244` | Opaque paper fields only. The same value as `--placeholder`: the old `#776B5A` measured 3.93:1 on `#EADFC4` and was retired. |
| `--error` | `#6E2A2A` | Error text and the invalid underline only; 7.82:1 on paper, 8.57:1 on card. |
| `--term` | `#17130F` | Terminal field; warm black, never `#000`. |
| `--term-edge` | `#2A241D` | Terminal border; one step off the field. |
| `--term-ink` | `#EFE7D8` | Terminal body text; 15.04:1 on `--term`. |
| `--term-dim` | `#A79C8B` | Terminal secondary text; 6.84:1 on `--term`. |
| `--term-line` | `rgba(239,231,216,.16)` | Terminal rule. Never text. |
| `--term-command` | `#FFF8EA` | The command a user copies; not pure white; 17.48:1 on `--term`. |
| `--term-ok` | `#D8CBB5` | A confirmed line in the terminal; 11.55:1 on `--term`. |
| `--term-prompt` | `#8F8677` | The shell prompt; 5.14:1 on `--term`. |

### Legacy surfaces

One surface is not on odile.fyi and has not migrated: the demo template
(`demo/local/template.html`). It keeps the old paper until its own card lands,
paints the v0 values in its own `:root`, and the lint needs those values
stated. Never use them on `web/` or `docs/brand/` surfaces.

The prototype (`prototype/userflow.html`) was the second surface. The one-root
cut of 2026-11-14 (`24ee323`) left `prototype/` out of the public tree, so the
surface is gone, not un-migrated: no commit reachable from `main` carries
`prototype/userflow.html`, and `git ls-tree HEAD prototype` is empty. It is a
record in this sheet, not a build target — there is no path on this tree to
open. The status template (`templates/status.html`) left this list on
2026-11-13, when ODL-467 published it at `/status`: it paints `--paper` and
`--card`, and the two rows it carries are the deck's.

| Token | Value | Use |
|---|---|---|
| `--paper-v0` | `#F6F0E4` | The old paper; demo template only. |
| `--card-v0` | `#FBF6EA` | The old raised panel; demo template only. |
| `--error-v0` | `#8F3418` | The old error red; demo template only. |
| `--placeholder-v0` | `#776B5A` | The old opaque-field placeholder; demo template only. |

### Contrast pairs

Measured with the WCAG 2.x relative-luminance formula in sRGB, not eyeballed.
A pair is a foreground on a composited background: where a veil or a panel
changes the surface, the ratio is measured against that surface.

| Pair (foreground on background) | Ratio | Minimum | Use |
|---|---|---|---|
| `--ink` on `--paper` | 13.33:1 | 4.5 | Wordmark, headings, body |
| `--ink` on `--card` | 14.61:1 | 4.5 | Body on a raised panel |
| `--ink` on `--panel` | 11.52:1 | 4.5 | Body in a recessed panel |
| `--soft` on `--paper` | 7.55:1 | 4.5 | Description, secondary text |
| `--soft` on `--card` | 8.27:1 | 4.5 | Product secondary text |
| `--soft` on `--panel` | 6.53:1 | 4.5 | Secondary text in a panel |
| `--oxblood` on `--paper` | 7.82:1 | 4.5 | Rules and numerals; the text beside them is ink |
| `--oxblood` on `--card` | 8.57:1 | 4.5 | Labels on a raised panel |
| `--oxblood` on `--panel` | 6.76:1 | 4.5 | Labels in a recessed panel |
| `--placeholder` `#5D5244` on `--paper` | 5.75:1 | 4.5 | Marketing field |
| `--placeholder` `#5D5244` on `#DDD3B9` | 5.11:1 | 4.5 | Worst measured field (1440, backdrop blocked) |
| `--placeholder-on-paper` on `--paper` | 5.75:1 | 4.5 | Opaque product field |
| `--placeholder-on-paper` on `--card` | 6.31:1 | 4.5 | Opaque card field |
| `--ink` on `#E5DBC0` | 12.80:1 | 4.5 | Type on the 1440 veil |
| `--soft` on `#E5DBC0` | 7.25:1 | 4.5 | Description on the 1440 veil |
| `--placeholder` `#5D5244` on `#E5DBC0` | 5.52:1 | 4.5 | Field on the 1440 veil |
| `--ink` on `#E6D8BA` | 12.52:1 | 4.5 | Type on the 390 veil |
| `--soft` on `#E6D8BA` | 7.09:1 | 4.5 | Description on the 390 veil |
| `--error` on `#E6D8BA` | 7.35:1 | 4.5 | Error on the 390 veil |
| `--ink` on worst measured veil `#D5CBB3` | 10.95:1 | 4.5 | Wordmark, 390, rendered pixel |
| `--soft` on worst measured veil `#D7CDB4` | 6.32:1 | 4.5 | Footnote, 1440, rendered pixel |
| `--error` on worst measured field `#DCD2B9` | 6.89:1 | 4.5 | Error under the field, 1440, rendered pixel |
| `--error` on `#DDD3B9` | 6.95:1 | 4.5 | Error on the worst field |
| `--placeholder` `#5D5244` on worst measured field `#DCD2B8` | 5.06:1 | 4.5 | Field, 390, rendered pixel |
| `--edge` composite `#7C766A` on `--card` | 3.73:1 | 3.0 | Input underline on a card |
| `--edge` composite `#797263` on `--paper` | 3.60:1 | 3.0 | Input underline, control boundary |
| `--edge` composite `#736B59` on `--panel` | 3.45:1 | 3.0 | Control boundary in a panel |
| `--error` on `--paper` | 7.82:1 | 4.5 | Error text |
| `--error` on `--card` | 8.57:1 | 4.5 | Error text on a panel |
| `--paper` on `--ink` | 13.33:1 | 4.5 | Primary button label |
| `--paper` on `--ink-hover` | 11.59:1 | 4.5 | Primary button hover |
| `--term-ink` on `--term` | 15.04:1 | 4.5 | Terminal body |
| `--term-dim` on `--term` | 6.84:1 | 4.5 | Terminal secondary |
| `--term-prompt` on `--term` | 5.14:1 | 4.5 | Prompt |
| `--term-command` on `--term` | 17.48:1 | 4.5 | Command |
| `--term-ok` on `--term` | 11.55:1 | 4.5 | Confirmed line |
| `--line` composite on `--paper` | 1.44:1 | not text | Structural only; never carries meaning |
| `--line-soft` composite on `--paper` | 1.22:1 | not text | Division only; never carries meaning |
| `--card` on `--paper` | 1.10:1 | not text | Raised panel fill; pair with `--line` |
| `--panel` on `--paper` | 1.16:1 | not text | Recessed panel fill; pair with `--line` |

Disabled controls are exempt under WCAG 1.4.3: `--ink` at 38 % over `--paper`
computes 2.30:1 with paper text. The reason must be visible within 8 px of the
control; opacity alone never communicates "disabled".

**Measure the composited surface.** A token that passes on paper can fail on a
veil: the old `#776B5A` placeholder measured 4.59:1 on the ivory paper and
4.11:1 on the 390 veil, and on `#EADFC4` it falls to 3.93:1 — which is why the
placeholder is now `#5D5244`. A contrast number is only valid for the surface
named beside it.

## Accessibility tokens

Use roles, not raw colours. Every role below resolves to a token in §Palette;
the contrast pair is the one measured for that surface.

| Role | Token or value | Rule |
|---|---|---|
| Text, primary | `--ink` on `--paper` / `--card` | ≥4.5:1; measured 13.33 / 14.61 |
| Text, secondary | `--soft` on `--paper` / `--card` | ≥4.5:1; measured 7.55 / 8.27 |
| Text, placeholder | `--placeholder` on the veil; `--placeholder-on-paper` on opaque paper | Only on the named surface; measured 5.52 on the 1440 veil, 5.41 on the 390 veil, worst 5.06 on a rendered field |
| Text, error | `--error` on `--paper` / `--card` | ≥4.5:1; measured 7.82 / 8.57; text and underline only |
| Surface, page | `--paper` | Never `#FFF`; one page per screen |
| Surface, raised | `--card` | One step lighter; pair with `--line` |
| Surface, highlight | `--paper-light` | One highlight per screen, never a second background |
| Boundary, structural | `--line` / `--line-soft` | Decoration only; never the only signal |
| Boundary, control | `--edge` | ≥3:1 against the adjacent surface; 3.60 on paper; the canonical field's four-sided boundary renders 3.61:1 at 390 and 3.61:1 at 1440 (§Component states, *Text input*; `docs/design/COMPONENTS-SPEC.md` §2); 3.73 on card, 3.45 in a panel |
| Focus ring | 2 px solid `--ink`, offset 3 px; on `--term`, `--term-ink` | ≥3:1 against both sides; 13.33:1 on paper, 14.61:1 on card, 12.80:1 on the 1440 veil, 12.52:1 on the 390 veil; never `outline: none` without this replacement |
| Target size | 44×44 px minimum, 8 px minimum gap | WCAG 2.2 2.5.8; inline prose links are the documented exception |
| Body text | 18 px / 1.6 on public pages; 16 px minimum for notes; Webapp chat 16 px / 1.6 | Large text is 24 px regular or 18.66 px bold for the 3:1 rule |
| Measure | 36ch marketing; 60–72ch product; 66ch email; 1100 px video | A wider measure is a new decision |
| Motion | 120 / 180 / 240 ms; 0 under `prefers-reduced-motion: reduce` | §Motion |
| Zoom | 200 % text, 320 px reflow, no horizontal scroll | Test at 320×640 and a 32 px root |
| Keyboard | Every control reachable in DOM order; focus visible; overlays trap and restore; a skip link is the first focusable element when a page has more than one landmark | No hover-only action, no positive `tabindex` |

Semantics are part of the token set: one `<h1>` per screen and no heading
level skipped; `<button>` for actions, `<a href>` for navigation; a real
`<label>` for every field (visually hidden is allowed, placeholder is not a
label); `aria-invalid` and `aria-describedby` on an invalid field; `role="alert"`
on the message that appears; `lang` on the document; a page `<title>` that is
the wordmark or the screen name plus the wordmark. Pseudo-elements are
measured too: `::placeholder`, `::selection`, `::marker` and `:focus-visible`
each get a computed-style read in every review. `::selection` is `--paper` on
`--ink`; inside a terminal it is `--term-ink` on `--term` (15.04:1), because the
page pair paints `--ink` on `--term` (1.05:1) there and a copied fingerprint
would show no highlight; `::marker` inherits the body colour and gets no custom
glyph. Under
`forced-colors: active`, keep the 2 px outline and let the system colours
replace the tokens. Dark mode is not in alpha.0: `prefers-color-scheme` does not
switch the palette; the terminal is the only dark surface.

## Typography

Two type roles and two machine roles. One face never does both jobs:

- **Display — Cormorant Garamond** (SIL OFL 1.1), a variable face 300–700
  with roman and italic, subset to the characters the page uses and embedded
  as woff2. It is the brand voice at display size: the wordmark, h1/h2/h3 and
  the demo sign-in's h1. It never sets a sentence at reading size. No font host
  is ever contacted.
- **Text — the platform's text serif**, `"Iowan Old Style", "Palatino Linotype",
  Palatino, Georgia, "DejaVu Serif", serif`, at 18 px / 400 / 1.6 for public
  prose and 16 px for notes. It is a system stack: no file, no request, no
  swap. The resolved face is the platform's own — Iowan Old Style on macOS,
  Palatino Linotype or Georgia on Windows, DejaVu Serif on Linux (measured on
  this box). A line break may move between platforms; the measure band is the
  contract, not the pixel width.
- **Interface — the Webapp bundle's own UI sans stack** (OpenDyslexic first,
  then the platform sans): `"OpenDyslexic", "Segoe WPC", "Segoe UI",
  -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display",
  system-ui, sans-serif, …`. It sets the
  sidebar, labels, buttons, composer and chat prose at the vendor's sizes:
  13–14 px labels, 17 px composer, 16 px / 1.6 chat with a 60–72ch measure.
  The Webapp's `--dt-font-sans` resolves to this stack; Cormorant is reached
  only by `p.wordmark` and the skin's headings.
- **Machine — the system mono stack**, unchanged: `ui-monospace, SFMono-Regular,
  Menlo, Consolas, "Liberation Mono", monospace`.

```css
--display: "Cormorant Garamond", "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
--text:    "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "DejaVu Serif", serif;
--ui:      "OpenDyslexic", "Segoe WPC", "Segoe UI", -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", system-ui, sans-serif;
--mono:    ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
```

Every `font-family` declaration names the full stack; the semantic role
(`--display`, `--text`, `--ui`) is copied, never a bare `serif` or `sans-serif`
alone. If the embedded display face fails, its fallback stack carries the
headings at the same sizes and measures. The text face has no embedded file,
so it cannot swap and does not move the first paint.

| Role | Face | Size | Weight | Line height | Tracking | Colour | Measure |
|---|---|---|---|---|---|---|---|
| Wordmark | Display | `clamp(5rem, 7.1vw, 6.7rem)` — 80.0 / 102.24 px | 500 | .88 | −.03em | `--ink` | one line |
| Product header wordmark | Display | `1.5rem` — 24 px on the document pages; `2rem` — 32 px on the report pages, the first-visit pages and the demo sign-in | 500 | .88 | −.03em | `--ink` | one line |
| Marketing description | Text | 18 px | 400 | 1.6 | 0 | `--soft` | 36ch |
| Home hero trust strip (superseded 2026-12-02) | Text | 16 px | 400 | 1.6 | 0 | `--soft`; 2 px `--error` left rule, 16 px padding-left | 38ch — v3 has no rule and a 40ch measure; see *Landing notice* |
| Home step numeral (retired 2026-12-02) | Display | `1.45rem` — 23.2 px | 500 | 1 | 0 | `--error` | one numeral — no page draws one; see the note below |
| Marketing field text | Text | 16.8 px | 400 | 1.4 | 0 | `--ink` | field width |
| Marketing placeholder | Text italic | same | 400 | 1.4 | 0 | `--placeholder` | field width |
| Primary button | Text | 10 px caps | 600 | 1 | .28em | `--paper` on `--ink` | one line |
| Confirmation line | Text italic | 19.52 px | 400 | 1.4 | 0 | `--ink` | 30ch |
| Confirmation sub-line | Text italic | 16 px | 400 | 1.6 | 0 | `--soft` | 36ch |
| Confirmation email address | Text | 16 px | 400 | 1.5 | 0 | `--ink` | 36ch, wrap anywhere |
| Marketing error | Text italic | 16 px | 400 | 1.5 | 0 | `--error` | field width |
| Page title (h1) | Display | `clamp(2.5rem, 5vw, 4.1rem)` — 40 / 65.6 px | 500 | 1.02 | −.025em | `--ink` | 18ch |
| Landing h1 | Display | `clamp(2.9rem, 4.6vw, 4.2rem)` — 46.4 / 66.24 px (67.2 at ≥1461); at ≤560 `clamp(2.4rem, 10.6vw, 3.1rem)` — 49.6 at 560, 41.34 at 390, 38.4 at 320 | 500 | .96 | −.028em | `--ink` | 15ch (14ch at ≤980) |
| Landing lede, split (§The landing page) | Display | `clamp(1.5rem, 2.3vw, 2rem)` — 24 / 32 px | 500 | 1.18 | −.01em | `--soft` | 26ch |
| Landing lede, one column | Text | 18 px | 400 | 1.5 | 0 | `--soft` | 34ch |
| Landing notice (trust strip) | Text | 18 px at ≥981; 16 px at ≤980 | 400 | 1.6 | 0 | `--soft` | 40ch (38 at the split), `text-wrap:balance` |
| Landing display sentence | Display | `clamp(2.2rem, 3.4vw, 3.05rem)` — 35.2 / 48.8 px | 500 | 1.06 | −.02em | `--ink` | 20ch |
| Landing section lede (`L1`) | Text | 20 px | 400 | 1.5 | 0 | `--ink` | 40ch |
| Landing step label | Display | 26 px (24 px at ≤980) | 500 | 1.15 | −.02em | `--ink` | one line |
| Landing primary action | Text | 12 px caps | 600 | 1 | .28em | `--paper` on `--ink` | one line |
| Section title (h2) — report pages | Display | `clamp(1.9rem, 3vw, 2.6rem)` — 30.4 / 41.6 px | 500 | 1.04 | −.02em | `--ink` | 48ch |
| Section title (h2) — document pages | Display | `1.34rem` — 21.44 px | 600 | 1.2 | 0 | `--ink` | 48ch |
| Subsection (h3) — document pages | Display | `1.125rem` — 18 px | 600 | 1.4 | 0 | `--ink` | 52ch |
| Subsection (h3) — report pages | Display | `1.45rem` — 23.2 px | 500 | 1.1 | −.01em | `--ink` | 52ch |
| Product body | Text | 18 px | 400 | 1.6 | 0 | `--ink` | 60–72ch |
| Product help | Text | 16 px | 400 | 1.6 | 0 | `--soft` | 60ch |
| Empty / loading line | Text | 17 px | 400 | 1.6 | 0 | `--ink` | 60ch |
| Notice / callout | Text | 16 px | 400 | 1.6 | 0 | `--soft`; strong `--ink` | 60ch |
| Status lede | Text | 18 px | 400 | 1.6 | 0 | `--soft` | 66ch, `text-wrap:balance` |
| Status figure (mono) | Mono | `clamp(2rem, 4.5vw, 3.1rem)` — 32 / 49.6 px | 400 | 1 | −.02em | `--ink` | one measured figure per screen; tabular figures |
| Table label (mono caps) | Mono | `.72rem` — 11.52 px column; `.78rem` — 12.48 px row | 600 | 1.3 / 1.4 | .12em | `--soft` | one line, uppercase |
| Document table column label (text caps) | Text | `.76rem` — 12.16 px | 600 | 1.5 | .05em | `--soft` | one line, uppercase; the document table's column head — not a control, so the .12–.24em caps range does not govern it, and not the mono caps role, which stays for tables of machine values |
| Console tab | Text | `1rem` — 16 px | 400 (the current tab 600) | 1.4 | 0 | `--ink` | one line; 44 px target; the current tab carries a 2 px `--ink` underline and `aria-current="page"`, never colour alone |
| Console state chip | Mono | `.78125rem` — 12.5 px | 400 | 1.5 | 0 | `--ink`, `--error` or `--soft` | one word plus its tone; the word is the signal |
| Label (caps) | Text | 10 px caps | 600 | 1 | .24em | `--soft` | one line |
| Micro-label (caps) | Text | 9 px caps | 600 | 1 | .20em | `--soft` | one line |
| Mono body | Mono | 12.5 px | 400 | 1.55 | 0 | `--ink` or `--term-ink` | 72ch, no wrap inside a token |
| Mono value | Mono | 12.5 px | 400 | 1.5 | 0 | `--ink` | right-aligned, `overflow-wrap:anywhere` |
| Recovery code (machine value) | Mono | `clamp(1.05rem,4.2vw,1.35rem)` — 16.8 / 21.6 px | 400 | 1.5 | .06em | `--ink` on `--panel` | wraps anywhere; `user-select:all`; measured 11.52:1 on the panel |
| Terminal command | Mono | 12.5 px | 400 | 1.55 | 0 | `--term-command` | 72ch |
| Email heading (HTML only) | Text (system serif) | 24 px | 500 | 1.1 | −.02em | `--ink` | 48ch |
| Email body | Text (system serif) | 17 px | 400 | 1.55 | 0 | `--ink` | 66ch |
| Email footer | Text (system serif) | 12.5 px | 400 | 1.5 | 0 | `--soft` | 66ch |
| Video wordmark | Display | 102 px at 1440; 27.6 px at 390 | 500 | .88 | −.03em | `--ink` | one line |
| Video sentence | Display | 64 px at 1440; 17.3 px at 390 | 500 | 1.15 | 0 | `--soft` | ≤1100 px |
| Video address | Mono | 52 px at 1440; 14.1 px at 390 | 400 | 1.5 | 0 | `--ink` | one line each |
| Webapp UI label | UI | 13–14 px | 400 | 1.5 | 0 | `--ink` / `--soft` | one line |
| Webapp composer | UI | 17 px | 400 | 1.55 | 0 | `--ink` | field width |
| Webapp chat prose | UI | 16 px | 400 | 1.6 | 0 | `--ink` | 60–72ch |

Rules that are not in the table:

- **Capitals are always letterspaced.** Primary buttons .28em; compact
  controls .12–.24em depending on the row; lowercase is never tracked, except
  the display faces' optical negative tracking (wordmark −.03em, h1 −.025em,
  the report h2 −.02em, h3 −.01em). The document h2 and every form field are
  untracked: no `input`, `textarea` or `select` rule declares `letter-spacing`,
  and `tools/brand_lint.py` fails on one.
- **Retired 2026-12-02: the home step numeral.** The `Home step numeral` row
  above described the editorial page's `<ol>` counter in `--error`. The v3
  landing's steps are a definition list whose term is a 26 px Display label, so
  the element is gone and the role goes with it; no page draws a numeral. The
  oxblood "numerals" in §Palette's token row and in its contrast pair are kept
  for the pages that still draw one.
- **The landing is the one page at display scale, and it adds three rows,
  not a shell.** Its `<h1>` is the *Landing h1* row, its four section
  sentences are the *Display sentence* row in a `<p>`, and its step terms are
  the *Step label* row; its `<h2>` stays the 10 px caps label, because the
  sheet has two h2 roles and a 48.8 px `<h2>` would be a third. The product
  pages keep the original page-title row and the document or report shell. The
  landing takes the document shell's **24 px wordmark** and neither of its two
  `h2` roles: its section title is the 10 px caps label. A paragraph on the
  landing is always the text face — the 32–48.8 px lines are titles, never
  reading sentences.
- **Two section-title roles, and each travels with the wordmark.** A paper page
  takes one shell, never a mix. The **document** shell — a 24 px wordmark and
  the `1.34rem`/600 h2 — is the default for a page read as a document or
  filled as a form (claim, ceremony, faq, privacy, terms, register, forgot,
  account, the console `admin` — `web/admin.html`, the page an operator reads
  as a form — and the
  `/signin` form `app.py` renders, which declares the same
  24 px mark and `1.34rem`/600 h2 in its own shell):
  a section is separated from 18 px prose by weight, not by size, because the
  step is only 1.19×, and that is why the weight is 600 rather than the h1's
  500. The **report** shell — a 32 px wordmark and the
  `clamp(1.9rem,3vw,2.6rem)`/500 h2 — is for the pages whose sections are
  blocks of machine values (`/verify`, `/verify-public`, the verify page
  template, `/status`, `/roadmap`), the two first-visit pages and the demo
  sign-in: the step is 2.3× at 1440, so 500 carries it. `web/first-visit.html`
  takes it because it is embedded beside the verify page in the signed
  installer; `web/first-visit-preview.html` is its read-only snapshot, which
  `app.py` serves at `/first-visit-preview` — the demo host calls it the
  retired preview and does not link it — and it carries the same shell because
  it renders that screen. At 390 the
  wordmark is 1.12× its h2 on the document pages and 1.05× on the report
  pages; at 1440 the report h2 overtakes the wordmark (41.6 vs 32). The page
  title is the page's voice and the wordmark is the masthead in both. A new
  paper page takes the document shell unless it is the report family; the lint
  holds every page under `web/` and `templates/` to the pairing — it reads
  `.brand` as the rule's last simple selector wherever the rule is scoped, and
  it holds an h2 written in px to the same 1.2 rem floor.
- **No faux bold, no outline type, no gradient text, no all-caps sentence.**
  The 9 px micro-label is a label, never a paragraph.
- **The display face is never used for a sentence at reading size.** If the
  text is a paragraph, a note, a label, a field or a button, it is the text
  face — or the interface face on the Webapp. The video card's 390 rendition
  is the same 64 px display line at 27.1 %: a picture, not a reading-size page.
- **Minimums:** body text 18 px on a public page (16 px for notes); Webapp
  chat prose 16 px; UI labels 13 px; mono 12 px; labels 9 px. Prose never
  falls below 14 px on a 390-wide card.
- **Numbers are old-style in prose and tabular in mono.** Machine values
  (hashes, fingerprints, IPs, versions, measurements) are always mono; prose
  numbers are the text face. A short machine value — a SHA-256 fingerprint, an
  IP, a version, a commit hash — never wraps mid-token: wrap the row, not the
  token. A value longer than its panel wraps inside its own field with
  `overflow-wrap:anywhere` and is never set below 12 px to fit: the 96-hex
  SEV-SNP measurement is 795 px at the 13.76 px mono and cannot fit the 674 px
  `/verify` panel at 1440 or the 316 px one at 390, so it wraps there and the
  page never widens.
- **The description is held to 36ch.** At 18 px that is about 325–415 px
  depending on the platform face, and three lines at 1440; product prose is
  60–72ch. A measure outside those bands is a new decision, not a tweak.
- **An embedded text face is the exception, not the rule.** Embed one only if
  the platform stack fails the wrap/measure test on two platforms; then it is
  one OFL text face on every page, and the signed pages are re-cut in the
  release card.

## Spacing and layout

### The scale

A 4 px base. Use `4 / 8 / 12 / 16 / 24 / 32 / 48 / 64` px (tokens
`--space-1` … `--space-16`). No arbitrary margin.

| Step | Token | Use |
|---|---|---|
| 4 | `--space-1` | Icon-to-text, hairline gaps |
| 8 | `--space-2` | Label to field (new work; the waitlist page keeps 6), error to field, inline groups |
| 12 | `--space-3` | Compact padding, stacked metadata |
| 16 | `--space-4` | Form gap, panel padding, paragraph gap |
| 24 | `--space-6` | Panel padding, section gap inside a card |
| 32 | `--space-8` | Block gap, compact grid gap |
| 48 | `--space-12` | Section gap on product pages, two-column grid gap |
| 64 | `--space-16` | Page section gap, large empty space |

Three optical exceptions exist in the shipped waitlist page and are frozen
there: 6 px from a label to its field (4 + 2), 22 px from the wordmark to the
description (20 + 2) and 34 px from the description to the action (32 + 2). New
work uses 8, 24 and 32; the three exceptions may be rounded in the next
waitlist-page edit without re-measuring. A hanging indent inside a control's own row is not a
margin: a sub-line set under the text of the choice it explains sits at that
control's geometry — an 18 px box and the 12 px gap, 30 px — which is derived,
not chosen.

### Containers and breakpoints

- **Marketing column (waitlist page):** 520 px, inset `clamp(22px, 6vw, 76px)`
  from the left on wide screens and 22 px at ≤820. Optically centred vertically
  at ≥821; top-aligned at ≤820 with `padding-top: clamp(28px, 7vh, 54px)`.
- **Home page (v3, the split):** one page edge, `--rail: 1240px` inside
  `--cap: 1440px`, inset by `clamp(20px, 4vw, 56px)` — 156 px at 1440 and 20 px
  at 390. The masthead, the hero's copy, every section's first line and the
  footer's first link sit on that edge; the page does not otherwise centre a
  column. The one object that leaves the text rail is the plate, whose right
  edge sits on the paper inset (1384 px at 1440) and on the same line as the
  header's door pair. Sections sit `clamp(64px, 6vw, 88px)` apart above 560 px
  — 86.4 at 1440, 64 from 561 to 1066, 88 only above 1467 — and a flat 56 at
  ≤560. Each section's top edge carries a 1 px `--line`; the sand band's two
  1 px `--ink` rules replace that line. **Superseded 2026-12-02:** the
  editorial home page's single 760 px column, 520 px type block, 64/48 px
  rhythm and "the only rules are the trust strip's and the footer's" are not
  v3's; the trust strip has no
  rule, and no section is a card.
- **Product page:** one column, max 760 px; the stage max 1180 px. Wide
  two-column grids use a 48 px gap (the shipped prototype measures 54/50/40;
  round to 48 in new work). Page inset 18 px at ≤560 and 24 px above (the
  prototype's 26 px rounds to 24).
- **Operator app shell (the console).** The admin console (`/admin*`) is the first app surface: a 1180 px stage, the page column 760 px for prose and forms, inset 24 px above 560 and 18 px at ≤560, and its own masthead — a 24 px wordmark, three 44 px tab links, Sign out. At ≤700 the masthead wraps to two rows (wordmark + Sign out, then the tabs) and the filter fields stack. Its data table asks its own column with `@container tablecol (max-width: calc(42rem - 1px))` — 672 px at a 16 px root, so it stacks at 390 and at 1440 with 200 % text (1344 px at a 32 px root) — and measures 0 px page overflow at 320/390/1440 in every state of `docs/design/admin-console/`. The threshold is 42 rem, not the document table's 35 rem, because the console's six columns carry 16 px cells and 12.5 px mono values and do not fit 560 px without a scroll; the wrapper is the named query container `tablecol`. It is not a sixth viewport breakpoint.
- **Breakpoints:** 560 px (small-screen padding; report tables stack), 700 px
  (compact product; the prototype rail), 820 px (marketing wash and top
  alignment), 900 px (demo workspace rail), 980 px (two-column product grid).
  Five are enough; a sixth is a new decision. A data table may carry the
  breakpoint that fits it instead of a viewport one: the console's account
  table stacks when its own column — measured in the reader's text — is
  narrower than its 560 px minimum. The wrapper is a query container, and the
  rule is `@container tablecol (max-width: calc(35rem - 1px))`: `35rem` is
  560 px at a 16 px root, so the query's threshold is 559 px there (the same
  607 px viewport, and the smallest rem value that keeps the 561–607 band
  closed) and 1119 px at a 32 px root, where the six columns' min-content is
  856.94 px and the auto layout scrolled the wrapper 297 px at 608, 5 at 900
  (t_036dd607; 0 after). It is the 560 px breakpoint read against the table's
  column, not a sixth one; the log keeps its 66ch column and the viewport
  breakpoint.
- **Measure:** 36ch marketing, 60–72ch product, 66ch email, 1100 px video.
- **Above the fold:** the rule is measured at 390×844, the reference handset.
  There the marketing page's one action is visible without scrolling (the
  waitlist page's button ends at 399.58 px, and the home page's ends at 517 px with
  its trust strip at 334–436 px and its plate's foot at 831 px); a form page's
  action follows its own
  fields — the console's `Re-point the email` ends at 704 px with a
  77-character admin email (64-character local part) and at 876.78 px with
  the longest email the form accepts (254 characters, `app.valid_email`'s
  limit), and the claim form's `Claim my machine` begins at 889.03 px and ends
  at 933.03 px, one short scroll under its four-note *Who holds what* block.
  Marketing carries at most three blocks before its one action; the claim
  ceremony carries at most seven, and a fourth pre-action block is a decision
  to move it after the action or cut it. **320×640 is not a fold width.** At
  320 the sheet holds *Overflow* below and the ≤560 small-screen scale, not
  this rule, and the console is the measured case: with the 77-character
  `Signed in as` line its action ends at 781.78 px, at 983.36 px when the
  email is the form's 254-character maximum, and with an ordinary
  16-character email at 695.39 px, because the button sits 16 px under its
  second field and the reader meets it in the same scroll as that field. A
  later card does not move the number or re-open the width. The *primary below
  the fold* prohibition in §Do / Don't is the decoration case — a primary
  pushed under ornament — and these measured cases are the pages' own fields
  and their own trust block, not ornament. The trust moment — no one at
  Odile holds the disk key, the seal is the key, and there is no reboot wait —
  sits above the fold on the home page's hero and the claim screens. The support-grant
  sentence is the grant's own row: ODL-217 proved the grant and ODL-474 landed
  the A10 row, so a tenant's `/verify` names a live grant by its id, expiry and
  key fingerprint rather than showing a bare FAIL, and a machine with no grant
  says `no grant`.
- **Overflow:** no horizontal overflow at 320, 390, 720 or 1440 px in any
  state. A 249-character email scrolls inside its field and a 248-character
  confirmation email address wraps in its line; the page never widens. Fields
  and panels get `min-width: 0` and `overflow-wrap: anywhere` before they get
  a scrollbar.
- **Direction and language:** alpha.0 ships English only. There is no RTL layout
  and no second language. The embedded Cormorant subset carries the display
  characters; the text face is the platform's own, so a new script is a new
  subset for the display face, not a new face. The 4 px scale
  and the containers are direction-neutral: an RTL build is a layout decision,
  not a token rewrite.

## Component states

States are designed, not implied. Each row gives the exact value a builder
copies.

| Component | State | Values |
|---|---|---|
| Primary button | Default | 44 px min-height; padding 0 24 px; 1 px `--ink` border; `--ink` fill; label `--paper`, 10 px caps, 600, .28em; radius 0 |
| Primary button | Landing variant | 52 px min-height; padding 0 32 px; label `--paper`, 12 px caps, 600, .28em; full width at ≤560; the same fill, hover, focus-visible, active and disabled values as Default. It is the landing's only filled object, and the closed door's waitlist submit takes the same variant |
| Primary button | Width | 340 px at ≥561 on a single-column form; full width at ≤560. The landing surfaces' 340 px block at the product page's own inset breakpoint: 820 px is the marketing wash and top alignment (§Containers and breakpoints), not a form rule, and at 561–820 the claim column is 513–672 px, where full width would be a bar |
| Primary button | Hover | Fill and border `--ink-hover` `#2A241C`; no transform, no shadow |
| Primary button | Active | Hover values; no movement; the label does not shift |
| Primary button | Focus-visible | 2 px `--ink` outline, 3 px offset (13.33:1 on paper) |
| Primary button | Disabled | Opacity .38; `cursor: not-allowed`; no hover; the reason is a real element 8 px under the control — `.94rem` italic `--soft`, tied by `aria-describedby` — never opacity alone (`docs/design/COMPONENTS-SPEC.md` §4.2) |
| Primary button | Busy | Height stays 44 px; the label stays; `aria-busy="true"` on the form or on the state's `main`. **A submit without script is a page:** the server answers with an `h1` that names the state, one line saying what the page does (`This page refreshes every five seconds.`), and the 2 px rule — track `--line`, fill `--ink`, filled once in 1.2 s linear, never a loop; `aria-hidden="true"` on the rule, because the heading is the state. Reduced motion: `animation: none`, the fill static at 50 %. `web/first-visit.html`'s *Restoring your data…* is the shipped visual reference; it carries `aria-busy="true"` on the state's `main` only after ODL-1049's migration (the attribute is the target, not yet shipped); a form the server re-renders mid-write carries the same rule above its action and its submit `disabled` with its reason. No spinner, no skeleton, no percentage, never a blank frame (ODL-1048) |
| Secondary button | Default | Transparent; 1 px `--edge` border; `--ink` label; same height, padding and type as the primary |
| Secondary button | Hover | `rgba(28,24,19,.05)` fill; border `--ink`; no movement |
| Secondary button | Focus / disabled | Focus ring as primary; disabled opacity .38 with a visible reason |
| Quiet / link button | Default | No box; 10 px caps, 600, `.20em`, `--ink`; underline 1 px `--edge`, offset `.22em`; 44 px min-height. This is the canonical form of the role: a page's border-bottom quiet control is the same role drawn another way and is superseded (ODL-1048) |
| Quiet / link button | Hover | Underline `--ink`; no colour change; no fill — a `<button class="quiet">` stays transparent (t_fd8b4275) |
| Skip link | Default | `.skip{position:absolute;left:-9999px;top:0}`: the link leaves the layout at rest and is still the first focusable element — `<a class="skip" href="#main">Skip to content</a>` before `<main id="main">`, because the page has more than one landmark (§Accessibility tokens, Keyboard); no positive `tabindex`; it is never a second primary action |
| Skip link | Focus-visible | `left:24px` (`18px` at ≤560); `top:12px`; `z-index:10`; 44 px min-height; padding 12 px 16 px; `--ink` fill, `--paper` label at 10 px caps / 600 / `.20em` / line-height 1.2 in the `--text` face (the link role, not the `.28em` filled-control role; the generated `/roadmap` page is the one named exception — `ui-monospace`, matching that page's own mono micro-labels), `text-decoration:none`; ring 2 px `--ink` at 3 px offset (13.33:1 on paper). `:focus-visible` only — never `:focus` alone, so a pointer click does not paint the bar. Measured at 1440: 170.7 × 44 at (24, 12); at 390 and 320: the same 170.7 × 44 at (18, 12), overlapping the 66 × 52 wordmark across its 66 px width — accepted, the bar is visible only while focused, sits above it at `z-index:10` and `elementFromPoint` returns the link itself |
| Text input | Default | 44 px min-height; `--paper` fill; **1 px `--edge` border on all four sides**; padding 9 px 2 px 11 px; text 1.05rem/1.4 `--ink`; radius 0; the label above, 8 px away; the boundary measures 3.61:1 on paper at 390 and 1440 — the underline-only field is superseded (ODL-1048; `docs/design/COMPONENTS-SPEC.md` §2, §6.2) |
| Text input | Placeholder | Italic; `--placeholder` on the veil; `--placeholder-on-paper` on opaque paper; opacity 1; measured per §Contrast pairs |
| Text input | Focus | 2 px `--ink` outline, 3 px offset; border `--ink`; the outline is never removed, and a field shows it on `:focus` as well as `:focus-visible` |
| Text input | Filled | Same as default; the label does not disappear |
| Text input | Error | Border `--error` on all four sides; message 8 px below the field, `.94rem` italic `--error`; `aria-invalid="true"`; `aria-describedby` points at the message; `role="alert"` |
| Text input | Read-only | `readonly`, not `disabled`: the value stays `--ink`, the field stays focusable and selectable, and nothing else changes; it carries no reason. The claim and ceremony pages' email field is the shipped case |
| Text input | Disabled | Opacity .38; `cursor: not-allowed`; the reason is a real element 8 px under the field — `.94rem` italic `--soft`, tied by `aria-describedby` — never opacity alone, never a hover |
| Text input | Long value | The field scrolls horizontally inside itself; the page does not widen; 249 characters was the measured worst case |
| Password reveal | Default (masked) | `<button type="button" class="quiet reveal" aria-controls="<input id>" hidden>Show password</button>` placed immediately after the field's error slot — one control per password field: 8 px under the field when no error shows, 8 px under the error when one shows, 8 px above the next control. The quiet / link button role, never a second primary action and never a filled button: transparent, no box, border 0, radius 0; label `--ink` on `--paper` (13.33:1), 600 10 px/1 `--text`, `text-transform:uppercase`, `.20em`, rendered `SHOW PASSWORD`; underline 1 px `--edge` at `.22em` offset (3.60:1 token; 3.61:1 rendered boundary). Size 131.8 × 44 px at 390 and 1440 (`min-height:44px` — the ≥44 × 44 px target). Glyph: none — no eye, lock, shield or other icon, and no icon-only control; the label is the control (§Iconography). The first-party script removes `hidden` only when the controlled field exists; with script disabled the button stays `hidden` — absent, not broken. Serves §Brand review row 2 (`Every password field carries a reveal — one control that shows what was typed and hides it again`) |
| Password reveal | State model | Label swap, no `aria-pressed`: masked, DOM text `Show password`, visible label and accessible name `SHOW PASSWORD`, field `type="password"`; revealed, DOM text `Hide password`, visible label and accessible name `HIDE PASSWORD`, field `type="text"`. `aria-controls` names the field; no `aria-label`; `aria-pressed` is omitted. The script toggles only the field's `type` and the button's text — never the value, `autocomplete`, `name`, `id`, `minlength`, `maxlength` or ARIA, and never `-webkit-text-security`. The field is `type="password"` at rest and after Hide; its `autocomplete` hint stays `new-password` or `current-password` in both states. One script per page, first-party `<script src="/reveal.js" defer></script>`, no inline script, no `on*`, no cookie, no third-party request; each page's CSP names `script-src 'self'` (`docs/design/COMPONENTS-SPEC.md` §3) |
| Password reveal | Focus-visible | 2 px `--ink` outline (focus-visible ring), 3 px offset — 13.33:1 on paper; measured 768 ring pixels `#1C1813` on keyboard focus at 390 and 1440, 0 unfocused; `:focus-visible` only. The button follows its field in DOM order (Tab: field → reveal), is activated by Enter or Space, and keeps focus on itself while the label swaps |
| Password reveal | Hover / active | Hover: underline turns `--ink`, colour stays `--ink`, no background, transform, box-shadow or movement; active equals hover (measured `transform:none`, `box-shadow:none`, background `rgba(0,0,0,0)`) |
| Password reveal | Reduced motion | The role declares no transition or animation (measured `transition-duration: 0s`, 0 animations under `prefers-reduced-motion: reduce`); the label swaps and the field reveals immediately — the state still changes |
| Password reveal | Placement | One control per password field, after its error slot: `/register` 2 (`#password`, `#password2`); `/forgot` 2 (`#password`, `#password2`); `/account` 2 across its two forms (`#current_password`, `#delete_password`); `/first-visit` 6 across its four states (setup `#password`/`#password2`, sign-in `#password`, reset `#password`/`#password2`, replace `#password`). A builder copies the markup, CSS and script from `docs/design/COMPONENTS-SPEC.md` §3; the measured reference is `docs/evidence/design-quality-reveal-control.md` |
| Textarea | Default / focus | 84 px min-height; 1 px `--edge` border; `--card` fill; padding 12 px 14 px; mono 12.5 px/1.55; focus ring as input |
| Textarea | Error | Border `--error`; message and ARIA as input |
| Checkbox | Default | 18×18 px visual inside a `<label class="check">` that is the row and the target, at least 44 px tall; 1 px `--edge`; `--paper` fill; radius 0; text 16 px/1.5 `--soft` at weight **400** (the field label's 600 is not inherited); 8 px after the field it belongs to (`docs/design/COMPONENTS-SPEC.md` §6.5) |
| Checkbox | Checked | 1 px `--ink`; a 10×10 px `--ink` square, centred; no native white or black |
| Checkbox | Focus | 2 px `--ink` ring on the label, 3 px offset |
| Radio | Default | 18×18 px visual, radius 50 %, in a label of at least 44 px height; 1 px `--edge` ring; `--paper` fill; the wrapping `<label>` is the target, so the row — not the 18 px box — carries the 44 px |
| Radio | Checked | 1 px `--ink` ring and a 10×10 px `--ink` dot, centred; no native white or black |
| Radio | Focus | 2 px `--ink` ring on the label, 3 px offset; `forced-colors` keeps the ring and paints the ring and dot `ButtonText`. The group is a `<fieldset>` with its `<legend>` and one wrapping `<label>` per option; a radio is drawn, never the platform's control |
| Link | Default | `--ink`; underline 1 px; `text-underline-offset: 2px`; visited stays `--ink`; never colour alone |
| Link | Hover | Underline thickens to 2 px; colour stays `--ink` |
| Link | Focus-visible | 2 px `--ink` outline, 3 px offset |
| Focus (global) | Any control | 2 px solid `--ink`, 3 px offset; on `--term`, 2 px `--term-ink`; target ≥3:1 against both sides; visible on keyboard only (`:focus-visible`) while inputs also show it on `:focus` |
| Disabled (global) | Any control | Opacity .38; `cursor: not-allowed`; no hover or active state; a visible reason within 8 px; WCAG 1.4.3 exempts the text, not the explanation |
| Error (global) | Invalid field | `--error` text and underline only; never a red fill, never a red primary button; iconless, because the message is the signal |
| Tab nav | Default | A real link: 16 px/400 `--ink`, 44 px min-height and min-width, a 2 px transparent bottom border; hover underline `--edge`; focus ring as Link |
| Tab nav | Current | 600 weight and a 2 px `--ink` bottom border on the masthead's hairline, plus `aria-current="page"`; no fill, no colour change |
| Data table | Default | A visible caption at both widths in the Product help role (the stack keeps it; only the header row leaves the visual flow); one `th scope="col"` per column in the document-table label role; 16 px/1.5 cells with a 1 px `--line` row hairline; the first cell is the row's link (44 px), the last cell one quiet 44 px secondary action |
| Data table | Stacked (its own column < 42 rem) | The header row moves off-screen, each row is a block, every cell carries its 13 px `--soft` label, and the caption and scoped headers stay in the DOM; 0 px page overflow |
| Filter bar | Default | A `--card` band with a 1 px `--line`, 16 px 24 px padding (18 px at ≤560); a 10 px caps label above each 44 px control; a plain GET form; one secondary Filter and a quiet Clear; at ≤560 the fields and the button are full width |
| State chip | ok / bad / pending | 12.5 px mono in a 1 px border, 2 px 8 px padding; ok = `--ink` on `--card` with `--edge`; bad = `--error` text and border on paper; pending = `--soft` with `--line` on paper. The word is the signal; tone is supplementary |
| Empty | Empty state | One sentence naming what is missing (`No session yet.` in the terminal; the claim screen's `No key yet.` is retired with the key step and re-cut in t_13cacab8), one action, nothing else. Optional contained artwork per §Art direction. Never a bare "No data" |
| Loading | Page | Paper field, wordmark, one status line in the empty/loading role (`Loading…` is enough; the line says what is happening, never a claim); no spinner, skeleton or shimmer. A wait longer than 400 ms gets the 2 px progress rule; reduced motion shows it static. Never a blank white frame |
| Loading | Region | A 2 px `--line` rule that fills once in 1.2 s linear; `aria-busy="true"` on the region; no layout shift |
| Success | Confirmation | The form is removed, not hidden; `role="status"`; no toast, no confetti, no second action |
| Notice / callout | Info | 2 px `--edge` left rule, 14 px padding-left, `.98rem` `--soft`, strong `--ink`; no fill, no shadow |
| Form-level error | Rate limit, refused write | A page, not a string: one `.94rem` italic `--error` line, `role="alert"`, `id="notice"`, 16 px under the last field and directly above the action; the state's own form and its one action stay, so the retry is the same button; the line never takes `#error` or the field's `aria-describedby` (that slot belongs to the field's own message); never a bare `text/plain` body, and never two alerts on one state |

## Iconography

- **There is no icon family.** No icon set, no line-icon library, no emoji, no
  flag, no eye, no lock, no shield, no key icon. The website icon (§Name and
  mark) is a painted head, not an icon, and it appears in browser chrome only.
- **Functional glyphs, when a glyph is unavoidable:** 1 px `--ink` stroke on a
  16, 20 or 24 px box, square caps, no fill, no two-tone, optically centred at
  20 px and aligned to the text baseline + 2 px. The default box is 20 px.
- **The permitted glyph set is text:** `→` (U+2192) for a forward action,
  `←` for back, `·` (U+00B7) for a separator, `—` (U+2014) for a dash, `×`
  (U+00D7) for close, `$` for a shell prompt. Set them in the surrounding
  face, not as images.
- **No icon-only control.** A glyph button carries a visible label or a
  minimum 44×44 px target plus `aria-label`; the label is preferred.
- **No decorative glyphs.** A rule separates; a glyph is an action. No stars,
  sparkles, checks, dots or arrows used as ornament.
- **Website icon exception:** the raster set in §Name and mark. It is the only
  image outside a page's one artwork, and it is never drawn as a glyph.

## Motion

Motion explains a state change; it never entertains. These are the only
durations:

| Token | Duration | Use |
|---|---|---|
| `--motion-fast` | 120 ms | Colour and opacity on a control |
| `--motion-base` | 180 ms | Hover and background (the shipped button uses `.18s`) |
| `--motion-panel` | 240 ms | Panel, drawer or overlay entering; 250 ms is the shipped prototype drawer and may be rounded to 240 |
| `--motion-progress` | 1200 ms, linear, once | The loading rule; never loops |

- **Easing:** `cubic-bezier(.2, 0, 0, 1)` for enter/exit; `linear` for the
  progress rule. No spring, no bounce, no elastic, no `ease-in-out` by default.
- **Nothing translates further than 8 px.** A panel may translate ≤8 px; text
  never slides, scales or fades word by word. No parallax, no marquee, no
  carousel, no auto-playing video, no looping animation. The one exception is
  the loading progress rule, which fills its own track once — a fill, not a
  translation.
- **Maximum 300 ms for a transition.** A transition longer than 300 ms is a new
  decision. The 1.2 s progress rule is a fill, not a transition, and is the
  only timing above 300 ms.
- **Reduced motion:** under `prefers-reduced-motion: reduce`, set
  `transition: none` and `animation: none` on every element, `scroll-behavior:
  auto`, and render the progress rule static at 50 %. The state still changes;
  only the tween is removed. This is tested in every visual review, including
  the drawer and the terminal transcript.
- **Video is exempt from `prefers-reduced-motion`** because the viewer controls
  playback, but the cut itself uses hard cuts and holds, never an animated
  transition (§Video).

## Art direction

Classical painting, modern restraint. The painting is a room the type sits in,
not wallpaper. One artwork per page, and one painted head in the browser tab:
two paintings in the system, never on the same surface. Public domain,
uncredited in the interface except where the licence requires it; the icon's
credit sits in the HTML comment beside its link.

### The Ruysch backdrop

- **Artwork:** Rachel Ruysch, *Still-Life with Flowers*, c. 1717 — public
  domain. Provenance lives in an HTML comment on the pages that carry it. No second
  image on the page, no collage, no carousel, no frame on the waitlist page, no
  gold border, no vignette. **One frame exists in the system:** the home page's
  plate is framed in a 4 px `--ink` rule with a 16 px `--card` mat (§The landing
  page). It is
  the only frame; no second rule, no shadow, no gold, no bevel anywhere else.
- **File:** `web/bg-ruysch.webp`, 1400×875, WebP quality 68, 96,726 bytes
  (97 KB). Served `cache-control: public, max-age=31536000, immutable`. One
  request, first-party. The painting is decorative: no alt text; the credit is
  in the HTML comment and in `/about` if that page is built.
- **Grade:** warm the highlights, lower the saturation slightly, keep the blacks
  warm. Measured targets for the shipped file: mean HSV saturation 0.414; the
  top decile mean is (216,198,166); every luminance band above the 10th
  percentile has R > B (the 10–25 % band is R−B 1.8; the 25–100 % bands are
  R−B 26–76); the deepest decile stays neutral within 1 level (9,9,8). Do not
  add a filter that makes the painting look new, and do not brighten the
  deepest decile.
- **Crop at ≥821 px:** `center / cover`; at 1440×900 the whole plate is shown
  (scale 1.0286; 1400×875 → 1440×900) with nothing cropped. Keep it that way.
- **Crop at ≤820 px:** `center 42% / cover` — x 50 %, y 42 %. The rendered
  image is 1350×844 and at x 50 % the source window is x 498–902 — the middle
  29 % of the plate; 71.1 % of the width is cropped and the height is whole.
  The 42 % is vertical: it keeps the bouquet's lower half in view, and it never
  moves the crop horizontally. The bouquet must remain visible at the bottom;
  never crop it out, never flip the image, never move the position left of
  centre.
- **Crop between 821 and 1439 px:** the same `center / cover`. At 1024×1366
  the scale is 1.561 and the source window is x 372–1028 — the middle 47 % of
  the width, height whole. Keep the position at centre; the bouquet stays in
  the right half of the frame at every width above 820.
- **Veil on the waitlist page, ≥821 px:** one radial gradient,
  `radial-gradient(78% 96% at 4% 46%, #EADFC4 0%, rgba(234,223,196,.985) 26%, rgba(234,223,196,.88) 43%, rgba(234,223,196,.50) 58%, rgba(234,223,196,.12) 70%, rgba(234,223,196,0) 78%)`.
  At 1440 the type sits on `#E5DBC0`, 4–10 RGB levels darker than paper.
- **Veil on the waitlist page, ≤820 px:** one linear wash,
  `linear-gradient(180deg, rgba(234,223,196,.90) 0%, rgba(234,223,196,.95) 22%, rgba(234,223,196,.93) 62%, rgba(234,223,196,.62) 84%, rgba(234,223,196,.30) 100%)`.
  At 390 the type sits on `#E6D8BA`, 4–10 RGB levels darker than paper.
- **The veil is the contract.** Never put body text directly on the painting.
  Paper behind every word, the bouquet visible at the edge. Contrast is
  measured against the composited surface, never against `--paper`.
- **The only gradient is the paper light.** No decorative gradient, no mesh, no
  glow, no gradient text.
- **On the home page the plate is an object on paper (v3, superseding the
  editorial hero).** The painting is not the room and there is no veil, no
  scrim, no `center / cover` and no full-bleed on this page: the hero is a
  split, the type sits on `--paper` in the left column, and the whole canvas
  sits in the right one inside a 4 px `--ink` frame and a 16 px `--card` mat.
  The frame is the only frame in the system, the mat is the only `--card` fill
  on the page, and nothing is cropped at any width (§The landing page has the
  measured box at 1440, 390 and 320).
  **Superseded 2026-12-02:** the editorial home page's `min-height: 100svh`
  hero, its Ruysch `center / cover`, its absolutely positioned veil, and the
  masthead's paper scrim (`rgba(234,223,196,.985) 0%, .98 88%, 0 100%`) were
  measured with the plate full-bleed beneath them; v3 has no surface to scrim.
  The two veil recipes above are the **waitlist page's** and are unchanged —
  measured on that page, `--soft` on the composited room is 6.59:1 at 390×844,
  6.27 at 320×568, 6.26 at 390×600, 6.58 at 720×900, 5.94 at 844×390 and
  6.12 at 1440×900.

### The website icon

The browser icon is the second painting, and the only one allowed outside a
page: Lucas Cranach the Elder, *Saints Christina and Ottilia* (Katharinenaltar,
Dresden, 1506), cut to Saint Ottilia's head. It never appears on a page; the
Ruysch never appears in the tab. The file set, the one rendition and the
credit are §Name and mark.

### Product surfaces

Product surfaces are paper, not gallery. The Webapp, claim, verify,
status, demo and email pages use the paper field and ink type. One contained
artwork is allowed in an empty state or onboarding: longest side ≤320 px at 390
and ≤480 px at 1440, at least 24 px from text, never behind controls, tables or
terminal output, no frame, no shadow, no caption (the home page's framed plate
is not an empty state and is the system's only frame — §The landing page).

The hosted demo sign-in carries one **plate
band** instead: a detail crop of the same Ruysch file above the landing line,
full column width, `clamp(120px,14vw,140px)` (120 px at 390, 140 px at 1440 and
84 px below 360 px, where the fold needs the room), `object-position: center
50%`, decorative (`alt=""`), no frame, no caption, never behind text, controls,
tables or terminal output. HQ's page that answers `demo.odile.fyi/verify` when
the name falls back to HQ (`web/verify-public.html`, the demo role's copy of the
retired `web/verify.html`) keeps the verify band it carried: the same crop above
the first section, `clamp(120px,18vw,180px)` (a flat 120 px at ≤560),
`object-position: center 70%`, measured 180 × 712 px at 1440 and 120 × 354 px at
390. The sign-in is the one band carried **inline**, as a `data:image/webp` URI and
not a second file: the demo host serves that page from one file behind
`handle /login*` and has no static route for `web/bg-ruysch.webp`, so a sibling
image would need a Caddy route and a restart. It is the same 96,726-byte file,
not a re-cut, so the grade targets above hold byte for byte. A machine's
`/verify` is paper only — a tenant's and the demo tenant's alike: the page
program (`verify/verify.py`, `templates/verify.html`) carries no static route
for the painting, and the machine's own report page is a document before it is a
room. Measured on the live demo tenant, 2026-11-18: `demo.odile.fyi/verify`
200, 43,159 B, 0 `<img>`. No other product surface
carries the painting, and no painting is used behind product controls. On phones
a note keeps its rule and loses its fill, so the only filled object on the
screen is the primary action.

No stock photography, no AI-generated art, no second painting on a page, no
decorative gradients. The only gradient is the paper light that carries the
painting.

## The landing page

Two pages share this section. The **home page** (`web/home.html`) is the
multi-section landing: a header, a split hero with the framed plate, four
sections on paper and a footer (the closed door adds the waitlist band as the
last section before it). The **waitlist page** (`web/index.html`) is the
one-column page this sheet described until 2026-12-02: wordmark, description,
field, button, confirmation. Production's `/` serves the waitlist until Savio
approves the flip; the bench serves the home page behind `ODILE_HOME=home` only
(`deploy/bench/odile-bench.service.in`), so the bench never renders the closed
door.

The home page's copy is `docs/product/HOMEPAGE.md` §4, letter for letter
(Product lead, `t_9478160a`; **v1.5** `4134a813…`, whose §4.3 and §4.4 record
the v3 placement — `H2` under the headline and `L1` as §1's intro — and
reworded no sentence, whose change log moved the door's label
and its route — `Sign in` at `/signin` — and no §4 sentence, and whose v1.5 row
moved §4.5's W2 line and §5's W2 row to `confirm your email`, the word the page
has shipped since ODL-1006 (`15129fa`), and §7's waitlist sentence with them;
section order is its §2 and every URL its §6). No sentence on the page or the
comp is outside that deck, and a later seat that needs one sends it back
rather than writing it on the page. The spec behind these rows is
`docs/design/HOMEPAGE-SPEC.md` §2–§9 and the comp is `docs/design/homepage-v3/`.
The comp renders §4 from `template.html`, so a word moves in both or in neither.

### The home page — the quiet split (v3)

**This re-cut supersedes the editorial home page of 2026-12-02.** That page was
a full-bleed Ruysch hero with the veil, a paper scrim across the masthead, one
760 px column below it and a `--card` waitlist panel. Savio called it ugly and
noisy at 09:02; two frontier reads then preferred the held page's *presence* over
the quiet draft's *calm*, and the defect list that followed (a dead band above
and below the hero, a three-line headline, the plate reading as a postage stamp,
tiny actions) is what this cut answers — without putting back the machine
window, the section numbers, the badges, the mono labels or the PASS
certificate that made the first comp noise.

The superseded rows are kept, marked, in the four places they bound the page:
§Name and mark (the header geometry), §Spacing and layout (the 760 px column
and the 64/48 px rhythm), §Art direction (the hero-only room and the scrim) and
§Typography (the editorial h1). A reader of an older commit can still see what
each rule was; a builder reads this section.

#### Document

- `<title>` is `Odile — your own computer, with an agent inside it.`; the meta
  description and `og:description` carry the approved lede, `og:title` is
  `Odile`.
- `robots: noindex` while the page is bench-only; the production flip changes
  it to `index`. The CSP is `web/index.html`'s: `default-src 'none';
  style-src 'unsafe-inline'; img-src 'self' data:; font-src data:;
  form-action 'self'; base-uri 'none'`. The page carries no script at this
  cut, no cookie, no third-party request.
- One `<h1>` (the hero) and one `<header>`; five named regions in the open
  state (`hero-h`, `own-h`, `how-h`, `conf-h`, `demo-h`) and six in the closed
  state (`wait-h`), each `aria-labelledby` resolving to its own heading. The
  first tab stop is the skip link to `#main`, with the sheet's exact `.skip`
  rules (156 px inset at 1440, 20 px at 390; `top: 12px` on focus; 175 × 44).

#### The page grid

- **One left edge.** `--rail: 1240px` inside `--cap: 1440px`, inset by
  `clamp(20px, 4vw, 56px)`: `--page-inset` is 156 px at 1440 and 20 px at 390.
  The wordmark, the hero's copy, every section's first line and the footer's
  first link sit on it: at 1440 the glyphs of all four start at 156, and the
  wordmark's and the footer link's boxes begin at 150 because each carries a
  6 px hit box with a −6 px margin.
- **Two right edges, on purpose.** Prose ends on its measure and never reaches
  a rail. The two things read as *objects* — the header's door pair and the
  plate's frame — end together on the paper inset: 1384 px at 1440, 370 at 390,
  300 at 320, measured as the rightmost dark pixel of each (both 1383 at 1440).
  The plate overhangs the text rail by 100 px at 1440; nothing else does.
- **The 1440 cap.** Above 1440 the page stops growing and the paper margins
  grow: at 1680 the wordmark is at 270 and the plate ends at 1504, and at 1920
  they are 390 and 1624. The h1 stays 400 px wide and two lines at every one of
  those widths.
- **The 4 px scale** (4/8/12/16/24/32/48/64/88) is the only one used. Two
  numbers are not improvised: the plate's 4 px frame and 16 px mat.
- **One column at ≤980** — the existing 980 px breakpoint, not a new one.
  At the switch the copy cell is 417 px and the h1 box 332 (two lines, 89 px
  tall; `probe.json` `widths.open.981`); below that the two columns starve and
  the hero stacks.

#### Header

- **One row at ≥981:** 65 px (64 px box + the 1 px `--line`), the wordmark on
  the page inset, the nav right-aligned in its own group, the door pair on the
  paper inset, every box 44 px tall, 32 px between the boxes and 24 px between
  the nav's links.
- **Two rows at ≤980:** 117 px — wordmark and door pair on row 1, the nav
  spanning both columns on row 2, `gap: 12px 20px`, `padding: 8px 0`. The 12 px
  is the wordmark's clear-space floor (§Name and mark), so the nav may not come
  closer.
- **The nav never collapses into a menu.** All three links are visible at
  every width, so nothing hides and nothing needs a toggle: `How it works` →
  `#how-it-works`, `Privacy` → `/privacy`, `FAQ` → `/faq`. DOM order
  is wordmark → nav → door; at ≤980 the door pair is *drawn* on row 1, so the
  nav's links come before the account pair in tab order — the desktop reading
  order, accepted.
- The wordmark is `1.5rem` (24 px) Cormorant 500, `−.03em`, `.88`, `--ink`
  (§Name and mark): the document shell's masthead, not the page's voice — the
  `<h1>` is the voice. It is not repeated in the footer.
- The nav is 16 px/1.6 `--soft` with a 1 px `--edge` underline at 3 px offset;
  hover takes both to `--ink`. The footer's link row is the page's second nav
  and there is no third.
- **The door pair** is two 10 px caps / 600 / `.20em` controls in the quiet
  role, 44 px tall: the door's action (`Register` at `/register` when
  `register_open()` is true, `Join waitlist` at `#waitlist` when it is not)
  carries a 1 px `--ink` underline, `Sign in` a 1 px `--edge` one. Neither is
  filled — the hero holds the page's only fill. Neither label is hard-coded.
- The header scrolls away; it is not sticky.

#### Hero — the split

- **A split, not an overlay.** At ≥981 the hero is two columns,
  `minmax(0,.74fr) minmax(0,1fr)`: the copy on paper at the page inset, the
  plate on paper filling the right column. At 1440 that is 605 px of copy cell
  (406 px of text) and an 828 px art cell holding a 760 px plate. Below 981 the
  copy comes first and the plate follows it.
- **The hero is as tall as its content** — 618 px at 1440, 754 at 390. There is
  no `min-height: 100svh`, no `max-height`, and no centred column floating in a
  paper band: the copy block and the plate are centred against each other. The
  editorial hero was 836 px tall with 224 px of paper above and below a 388 px
  plate, and that is the "dead band" the defect list named.
- **Order: `<h1>`, the `H2` line, the `T1` notice, the actions.** The trust
  strip sits *above* the action so the reason to press is read first. Blocks
  are 24 px apart; the actions are 32 px below.
- **h1** — the landing's page-title role (§Typography, *Landing h1*):
  `clamp(2.9rem, 4.6vw, 4.2rem)` at ≥561 and `clamp(2.4rem, 10.6vw, 3.1rem)`
  at ≤560, / .96 / −.028em, `--ink`, `15ch` (`14ch` at ≤980),
  `text-wrap: balance`. The two stops compute 46.4 px from 561 to 1008, 66.24
  at 1440, 67.2 at ≥1461 and, below the breakpoint, 49.6 at 560 (the branch's
  cap, so the size steps up 3.2 px across 561 → 560), 41.34 at 390, 38.4 at
  320. That is the comp's value; a Builder who carries only the first formula
  gets 46.4 px at 390. Two lines at every width measured, 320–1920.
- **The `H2` line has two faces.** At ≥981 it is the Display face at
  `clamp(1.5rem, 2.3vw, 2rem)` (32 px at 1440) / 1.18 / −.01em in `--soft`,
  26 ch — the hero speaks in one face and the text face begins at the trust
  strip. At ≤980 it is the text face at 18 px/1.5 in `--soft`, 34 ch, because a
  32 px line there pushes the plate's foot past the 390 × 844 fold and the
  whole plate is worth more than the one-face hero on a phone.
- **The `T1` notice is 18 px/1.6 at ≥981 and 16 px at ≤980**, `--soft`, 40 ch
  (38 at the split), `text-wrap: balance` — four even lines at both widths,
  35/33/33/39 characters at 1440. The step exists because at 16 px beside a
  66 px h1 and a 760 px plate the page's key claim read as fine print (three
  model reads named it), and 18 px is the sheet's body floor; in one column it
  stays 16 px, because 18 px pushes the plate's foot past the 390 × 844 fold.
  It carries no rule: the editorial strip's 2 px oxblood left rule was the
  accent rail the first comp was criticised for, and the strip is above the
  action, where it is read.
- **Actions:** the filled primary is the page's only filled object — 52 px
  tall, `0 32px` padding, 12 px caps / 600 / `.28em` in `--paper` on `--ink`,
  159 × 52 at 1440 and full width at ≤560. `Live demo` is the quiet link
  (10 px caps / `.20em`, 44 px, 1 px `--edge` underline, mono `→` at 13 px) to
  `https://demo.odile.fyi/login`; at ≤560 it keeps its own width — a full-width
  underline under a full-width button reads as a divider, not a link.
- The hero never contains a form in either door state.

#### The framed plate

- **One frame, one mat.** The plate is 4 px solid `--ink` with a 16 px `--card`
  mat, both literal CSS on the `<img>` (`border`, `padding`, `background`), both
  on the 4 px scale. No second rule, no inner border, no shadow, no gold, no
  bevel. The `--card` mat is the only `--card` fill on the page, and the ink
  rule bounds it, so the 1.10:1 fill never stands alone.
- **The whole canvas, at every width.** The source is 1400 × 875 and the
  `width`/`height` attributes hold that aspect; the plate box is 760 × 490 at
  1440 (720 × 450 of painting), 350 × 234 at 390 (310 × 194) and 280 × 190 at
  320 (240 × 150) — the painting is 1.6:1 in all three (the box's outer edge is
  1.55 / 1.50 / 1.47 because the 4 px frame and 16 px mat are fixed), nothing
  cropped. Never `object-fit: cover`, never a `background-image`, never a crop
  at 320–390.
- **It ends on the paper inset**, on the same line as the header's door pair
  (1384 / 370 / 300), and it fills its column up to 760 px; below 981 it is
  `min(100%, 720px)` so a tablet does not get a 900 px picture band.
- **It is an object on paper, not a room.** No veil, no scrim, no gradient, no
  body text on the painting: the type sits on `--paper` in the other column.
- **Decorative.** `alt=""`; the credit is the HTML comment above it (Rachel
  Ruysch, *Still-Life with Flowers*, c. 1717, public domain, the whole canvas,
  one 4 px ink rule, a 16 px card mat, decorative, no caption). No visible
  caption — the deck has no sentence for one.

#### Sections

Paper from the hero's edge down. Each section's top edge carries a 1 px
`--line`; the sand band's two 1 px `--ink` rules replace that line. The air is
`clamp(64px, 6vw, 88px)` top and bottom above 560 px (86.4 at 1440, 64 from
561 to 1066), a flat 56 at ≤560. The section title is the 10 px caps
label in `<h2>` and the sentence under it is a Display `<p>` — the sheet has two
`<h2>` roles (1.34rem/600 and the report clamp) and a 48.8 px `<h2>` would be a
third. Four compositions, no two alike; no card, icon, badge, counter or
numeral on the page.

- **Your own computer** — two columns `.9fr / 1.1fr`, 80 px apart at 1440 (32
  at 390): the label and `One machine per person. Nothing is shared.` (Display,
  13 ch) on the left; `L1` as the lede (20 px/1.5 `--ink`, 40 ch) and `F3` and
  `F4` (19 px/1.58 `--soft`, 36 ch, 20 px apart) on the right. `L1` is the
  section's lead sentence and the page's only `L1` (deck v1.5 §4.4).
- **How it works** — a definition list, not a numbered one: `<ol class="steps">`
  with a 1 px `--ink` rule on top, four `<li>` on `280px minmax(0,1fr)`, 48 px
  gap, 24 px padding, a 1 px `--line` under each. The label is Display 26 px
  (24 at ≤980); the line is 18 px/1.6 `--soft` at 46 ch. **No numerals:** the
  editorial page's `::before` counter in `--error` is retired with the list
  that carried it, and the order is the `<ol>`'s. The single `--ink` rule above
  the list is the one strong rule in the section; it marks the sequence.
- **Confidential computing** — a full-bleed sand band: `--panel` fill, a 1 px
  `--ink` rule on both long edges, `clamp(64px, 6vw, 88px)` of padding (86.4
  at 1440, 56 at ≤560), `.9fr / 1.1fr`
  inside. The label and `Memory is encrypted by the CPU.` (12 ch) on the left,
  `P2` and `P3` then `P4` with `Check the machine` as the inline link to
  `/verify` on the right (18 px, `--soft`, underline `--edge`). No second verify
  link. `--soft` on `--panel` is 6.53:1 and `--ink` 11.52:1.
- **Live demo** — the page's one centred composition, 720 px: the label, one
  20 px sentence at 50 ch, the caveat in 16 px italic `--soft` at 44 ch, then
  the ghost action (`Open the demo →`, 52 px, 1 px `--ink` border, ink fill on
  hover). It is the page's only non-filled button and its last section.
- **Join the waitlist** (closed door only) — the last section before the
  footer, `max-width: 720px`, **no panel**: the label, `The waitlist hears
  first.` at 19 px, then a 560 px form with a *visible* `Email address` label
  (10 px caps `.20em` `--soft`) above a 46 px field (no box, a 1 px `--edge`
  underline) and the filled submit at 52 px; one column below 561 px. The
  visible label is the one difference from the waitlist page's hidden label —
  this band has the room, and a labelled field is the calmer screen; the field
  keeps every shipped attribute and the honeypot (§The waitlist page). It posts
  to `/waitlist`; the confirmation is that page's `/?t=<token>` state,
  unchanged. No band renders in the open state.
- **Footer** — a 1 px `--line` rule, then **one row of five links** (`FAQ`,
  `Privacy`, `Terms`, `Status`, `Verify`) at 16 px/1.6 `--soft`, 44 px boxes,
  24 px gaps, with 24 px of air above and below; 16 px of air and a 3 + 2 grid
  below 561 px. No sentence and **no second wordmark** (deck §4.9).

#### The three type roles this page adds

The landing is the only page at display scale, so it adds three rows to
§Typography and takes nothing else:

1. **Landing h1** — `clamp(2.9rem, 4.6vw, 4.2rem)` at ≥561 and `clamp(2.4rem, 10.6vw, 3.1rem)` at ≤560 (46.4 px at the floor, 66.24 at
   1440, 67.2 at ≥1461; 49.6 at 560, 41.34 at 390, 38.4 at 320) —
   / .96 / −.028em, `--ink`, 15ch. The product
   pages keep the original `clamp(2.5rem, 5vw, 4.1rem)` page-title row; this is
   a second, marketing-only row, not a replacement.
2. **Display sentence** — `clamp(2.2rem, 3.4vw, 3.05rem)` (35.2 / 48.8 px) /
   1.06 / −.02em, `--ink`, 20ch. It sets the four section sentences and is
   never a reading paragraph: every sentence that is read at length is the text
   face.
3. **Step label** — Display 26 px (24 at ≤980) / 1.15 / −.02em, `--ink`, one
   line. It is the definition list's term, and the reason the steps need no
   numerals: a term at 26 px in the display face does the work a numeral did.

#### Both door states

| | Bench (`ODILE_REGISTER=open`) | Production (closed) |
|---|---|---|
| Header action | `Register` → `/register` | `Join waitlist` → `#waitlist` |
| Hero action | `Register` → `/register` | `Join waitlist` → `#waitlist` |
| Waitlist band | absent | last section before the footer |
| Everything else | identical | identical |

The label and the band come from the server's `register_open()`; the page
hard-codes neither. The bench is the review surface, so the closed state is
proved by a unit render of the same template, not by a live page.

#### Measured on the comps

`docs/design/homepage-v3/probe.json`, `device_scale_factor` 1: no horizontal
overflow at 320, 360, 390, 560, 820, 980, 981, 1024, 1280 or 1440 in either
door state; h1 66.24 px / 406 × 127 px at 1440 and 41.34 / 276 × 79 at 390, two
lines at every width from 320 to 1920; the primary action ends at 599 px at
1440 and 517 at 390 with the notice at 400–515 and 334–436; the plate
624–1384 × 129–619 at 1440 and 20–370 × 597–831 at 390, whole and uncropped,
with the header's door pair ending on the same right edge; contrast sampled off
the render, not the token table — 13.33:1 for ink roles on paper, 7.55:1 for
`--soft` roles on paper, 11.52:1 and 6.53:1 in the band, 13.33:1 for the button
label; scripts 0, cookies none, requests none, one `<img>`, one `<h1>`; every
control has the 2 px ink ring at 3 px and the skip link is the first tab stop;
reduced motion is 0 s.

### The waitlist page

This page is unchanged: one 520 px column, the full-bleed painting on the
`<body>`, the 80 px wordmark, the description, the email field and button, and
the confirmation. It is the only page that keeps the 80 px wordmark and the
three frozen optical gaps (6, 22 and 34 px). Production's `/` serves it until
the flip.

#### Backdrop

Rachel Ruysch, full-bleed, with the paper veil from §Art direction. At 1440 the
whole plate shows; at 390 the vertical wash carries the type and the bouquet
emerges at the bottom. The `<body>` background is `--backdrop-base`, with the
image `center / cover no-repeat fixed`; at ≤820 the attachment becomes
`scroll` and the position `center 42%` (x 50 %, y 42 %).

#### Wordmark

80.0 px Cormorant 500 in `--ink` at 390; 102.24 px at 1440. Top of the column,
22 px above the description. Line height .88, tracking −.03em.

#### Description

18 px text serif 400 in `--soft`, 1.6 line height, 36ch measure (about
325–415 px depending on the platform face), left-aligned. It is a subset of the
approved sentences in `docs/CLAIMS.md`; no new trust sentence may be introduced
here.

#### Email field and button

- The canonical field (§Component states, *Text input*): a 1 px `--edge` border on all four sides on the `--paper` fill, min-height 44 px, text 16.8 px/1.4, placeholder italic in `--placeholder-on-paper` `#5D5244` (5.75:1 on paper; the field's own `--paper` fill carries the placeholder at 5.75:1 on this page too, whatever the veil behind it). The shipped page draws an underline-only field and pads `8px 2px 11px`; ODL-1049 re-cuts it to the boundary and the 9 px the component standard names, and the 44 px min-height holds either way.
- The button is a solid `--ink` block, 340 px wide at ≥821 and full width at
  ≤820, 44 px tall, paper-coloured caps at .28em, padding 0 24 px (the shipped
  15/24/14/26 puts the label in the same optical position; ODL-1049 takes the
  standard). It is the only filled object on the page.
- On an error the underline turns `--error` and the message sits directly
  beneath the field, in the same red, at `.94rem` italic. The field gets
  `aria-invalid="true"` and `aria-describedby`; the message has `role="alert"`.
- The label is visually hidden but real: `<label class="vh" for="email">Email
  address</label>`. The placeholder is not the label.
- A honeypot field sits outside the tab order (`tabindex="-1"`,
  `aria-hidden="true"`).

### Confirmation

The form is removed, not hidden: no field, no button. Three quiet lines take
its place — "You're on the list." (19.52 px italic), "Stay tuned for your
invite." (14.4 px italic `--soft`), then the email in roman 14.08 px. There
is no remove link: an email address stays on the list until an unsubscribe
flow exists. A signed-up visitor is never asked to sign up again and is never
handed a destructive action from the confirmation.

### Document

`<title>` is `Odile` on the waitlist page and `You're on the list — Odile` on
the confirmation. `robots: index` on the waitlist, `noindex` on the
confirmation. The meta description and `og:description` carry the same approved
sentence as the visible lede. The page carries no script at this cut, no
cookie, no third-party request.

## Voice

Declarative, unhurried, no exclamation marks, no numbers that were not
measured. Three short sentences, then your email. The agent says *I*; the
company says *Odile* or *we* only where the company is the actor. The abbess
test: would an abbess say this to the household? If it is chummy, salesy,
apologetic or excited, no.

### Five before/after pairs from shipped surfaces

These are transcriptions, not inventions, quoted as rendered text (HTML tags
omitted). The Before column quotes retired copy at the commit that shipped it
(or its parent, where the named commit is the fix); the After column quotes the
file that renders the fixed sentence at HEAD. Each pair fixed a real defect: a
claim that was not in the deck, a timeline that could not be true, or a model
stated twice.

The provenance is the sealed boot. The v3.4 prototype
(`prototype/userflow.html`) carried the key paste, the host-key modal, the
"minute thirty" kicker and the passphrase sentence — all retired when
t_13cacab8 re-cut it to the sealed boot (`84a4fa9`, merged pre-flip at
`94ee0477`); the one-root cut of 2026-11-14 (`24ee323`) then left `prototype/`
out of the public tree. ODL-462 landed the access and first-run rows in
`docs/CLAIMS.md` (pre-flip `3355f2c`), so the sealed-boot sentences now render
on `web/`. Where a v3.4 screen left the tree, its pair names the public surface
that carries the fixed sentence and the Why records the move. In this lineage
those four After strings are carried by the one-root cut `24ee323`; pair 1's
sentence arrived later, at `d2938b3`. The old pair 4 — the verify
screen's "99.0% target · 30-day" status line — is dropped: the line left the
tree with the prototype, `/status` publishes a computed uptime from heartbeats
instead, and the target is the §1 reliability row in
`docs/product/CLAIMS-RECUT-STRICT.md`.

| # | Surface | Before (retired, at the named commit) | After (shipped at HEAD) | Why |
|---|---|---|---|---|
| 1 | Landing lede, `<meta name=description>`, `og:description` (`web/index.html`) | "Your always-on agent with full privacy. Runs on confidential models and its own confidential computer." (`69c4444^`) | "Full agent with full privacy. Always-on agents running on confidential computers and powered by confidential models." | "full privacy" and "always-on" were in no `docs/CLAIMS.md` row, so `69c4444` routed the lede through the machine and access rows; **Savio reinstated his own sentence on 2026-11-14** (deck v3.9d), and it is now a §1 row verbatim where he wrote it. It renders at HEAD (commit `d2938b3`). A1's decided row landed in `docs/CLAIMS.md` with ODL-462 (pre-flip `3355f2c`); its custody sentence renders on the claim and ceremony pages, not in the lede. |
| 2 | Claim page, browser rule (`web/claim.html`) | Label: "First connect, and every boot after" — "SSH asks The authenticity of host … can't be established. Compare the fingerprint to the PASS line and type yes only then." (`714d0e0^`) | "You need a browser. Not a terminal." | Two host-key models in one screen; `714d0e0` split the first connect from a later boot. The sealed boot retires the terminal path entirely; the host-key modal was retired by t_13cacab8 (`84a4fa9`, merged `94ee0477`), and the prototype itself left the tree on 2026-11-14 (`24ee323`). The claim page carries the §3 audience row at HEAD. |
| 3 | FAQ, reboot answer (`web/faq.html`) | "It worked while you slept." (`714d0e0^`) | "A repeating job — the morning brief, a watchdog — runs when the machine comes back up if it was due while it was down." | If the machine waited for its owner at 03:14 and the brief ran at 07:03, it did not work while anyone slept. The v3.4 fix, "It ran when you unlocked." (retired), was still false under the seal: there is no unlock step. The shipped FAQ states the scheduler's actual guarantee (A11) at HEAD; the brief screen left the tree with the prototype. |
| 4 | Ceremony page, "The machine" notes (`web/ceremony.html`) | "If the key file leaks, the machine can be opened: give it its own passphrase and keep a second offline copy." (`714d0e0^`) | "There is no passphrase to type." | "Can be opened" is true only while the machine is running; `714d0e0` said so and kept the passphrase, and its second-copy clause was trimmed at `932a008` for having no `docs/CLAIMS.md` row. The sealed boot retires the passphrase (A4: the disk key is sealed to the measured boot), and the ceremony page carries the public half at HEAD; the claim screen left the tree with the prototype. |
| 5 | Claim page, lede (`web/claim.html`) | "The product, minute thirty" (`714d0e0`) | "Claiming is a form and a confirmation. Then the machine builds itself." | The arithmetic was never measured: 3 minutes of claim, ~5 of build and ~20 of setup came to about minute 28, so the v3.4 fix ("first ten minutes" → "minute thirty", both retired) still carried a clock. The sealed boot cut the clock and re-cut the kicker to `The product, first run` (`84a4fa9`, merged `94ee0477`); the claim page now says what the step is (the v3.9 row in `docs/CLAIMS.md`), and the screen left with the prototype (`24ee323`). |

A sixth pair belongs to the video and is recorded there: the end card's
"Repo: the link in the post" became "Repo: `<REPO_URL>`" so the address can be
typed (ODL-325, §Video).

### Formats

- **Sentences:** one idea per sentence; three short sentences before an
  email; no semicolon chains longer than one clause; no exclamation mark; no
  emoji; no "successfully", "revolutionary", "seamless", "effortless",
  "delight", "empower" or "supercharge".
- **The roadmap's status sentence is a composed status line.** It joins
  computed facts — the open gate(s), the next close, the next gate, the
  in-flight and blocked counts — with connectives, and is exempt from the
  one-idea-per-sentence rule for the same reason a table row is: it is a row
  of facts, not prose. The line is computed, never edited, and the page is
  unlisted.
- **Numbers:** only measured numbers. A target is labelled "target"; a range is
  `3–5`; a percentage keeps one decimal when it is measured (`99.0%`); money is
  `$49/month`, `$12`; a count is a numeral (`10 machines`, `3 minutes`).
- **Dates and times:** `6 November 2026` (no ordinal, no comma); owner-facing
  times carry the zone (`07:02 Asia/Hong_Kong`); operator times are UTC
  (`09:41 UTC`). Never "today" in a document that outlives the day.
- **Address:** the reader is *you*; the agent is *I*; the company is *Odile* or
  *we* only when the company acts. Never "the user" in public copy.
- **Punctuation:** prose ends with a full stop; labels and buttons do not. No
  Oxford comma by default; use one where it removes ambiguity.
- **Capitalisation:** sentence case for headings; title case only for the
  wordmark and proper names; caps are a type treatment, never a writing style.

### Lexicon

**Use:** kept, house, owner, key, page, room, ring, sight, quiet, yours, the
machine.

**Never:** platform, instance, ecosystem, seamless, effortless, magic, delight,
journey, empower, supercharge, fortress, vault, impenetrable, unhackable,
bank-grade, military-grade, zero-knowledge, trustless, blessed, sacred.

Reserved words, one meaning each:

| Word | Means | Never |
|---|---|---|
| key | the boot key in the measured command line, a public key with no private half; the disk key, sealed to the measured boot | the sign-in, a token, an API key, a session |
| NEAR AI key | the machine's one inference credential, one per user, written at install and read by the agent; named in full on first use, *the key* after that in the same passage | the boot key, the sign-in, a token, a session |
| token | a machine-to-machine credential Odile issues (the setup token) | anything the owner keeps |
| password | the single Webapp gate, hashed on the machine | a disk passphrase |
| passphrase / unlock | retired: there is no passphrase to type and no unlock step; the disk key is sealed to the measured boot | the sign-in, a password reset |
| recovery code | the code that resets a lost sign-in on the machine | the backup password, a key |
| recovery file | **retired (v3.13)**: the way back is one recovery code; the machine derives its backup key from it and keeps the key in `/etc/odile/repo-key` (0600) | the recovery code, a key |
| recovery kit | the machine's own document attached to the ready email: its facts and the `Measurement:` line the reader keeps | the key to the backup, a key |
| brief | the job the agent delivers | a chat message |

**Retired terms.** Four words leave the product's voice at this cut (ODL-1046,
enforced by `tools/lexicon_lint.py`, ODL-1047). The retirement is of the label
and of the product's own voice; the deck is untouched.

| Retired | Use instead | Boundary |
|---|---|---|
| log in | sign in — the action and the control label (`Sign in`) | the deck's three sentences stay verbatim: `docs/CLAIMS.md` §1 *Access*'s two `can log in` rows and the FAQ heading `Can Odile log in to my machine?` |
| instance | the machine | a column, field or file name is an identifier, not prose (`seed_tokens.instance_id` in `web/privacy.html`'s inventory) |
| click | follow, open, choose, select — and *the link* for the thing itself | a code comment is not copy |
| repeat the password; repeat it; repeat the new password | `Confirm password`, the confirmation field's label (§Brand review, row 6) | the field is the confirmation field in every state, registration, reset and new sign-in alike |

The lint reads `web/`, `templates/` and the string constants of `app.py`,
`installer/first_visit.py` and `verify/verify.py`; it strips `<style>`,
`<script>` and comments first, and it allow-lists the three deck sentences by
prefix. A hit prints the term, the file and the line.

**Email:** the account's identifier is its *email*. *Address* is the machine's
IP address or its URL; *email address* is the legal term. Never use a bare
*address* for the account's email.

The forbidden list in `docs/CLAIMS.md` §2 governs every public sentence; this
lexicon sits on top of it and never overrides it.

## Email

Status: the four account email templates are built —
`templates/emails/invite.txt` (Savio sends it personally in alpha.0),
`templates/emails/confirm.txt` (queued by the A2 account path, ODL-341),
`templates/emails/ready.txt` (filled by `odilectl/claim.py` and queued once per
tenant when the machine's own report answers) and
`templates/emails/upgrade-booked.txt` (filled by `odilectl/health.py` and queued
once per `upgrade_windows` booking, ODL-950). `app.py` composes four more account
bodies with no template file — `REPOINT_CONFIRM_BODY` and
`REPOINT_NOTICE_BODY`, for the email an operator re-pointed, and
`CHANGE_OLD_BODY` and `CHANGE_NEW_BODY`, for the email its owner moves, one
message to each inbox and both confirming — on the same rules: one action,
the sign-off, the alpha footer. The brief is built on the same bar:
`templates/brief.txt` is its message frame, filled and sent on the tenant by
`scripts/send_brief.py` (wiring: ODL-469). `tools/brand_lint.py` scans every
`*.txt` template under `templates/emails/` and `templates/brief.txt`
(`support.md` is the reply template, outside the account set and outside the
lint).

**alpha.0, the current release.** There is no price: Odile pays for the machine
and the inference, and the price and the paid cohort are alpha.1's (A8). There
is no support desk with a person on it: the invitation's fallback is a reply to
Savio's message, the ready email's is the guide (and the first-visit sign-in
page's reset link), the booking
receipt's is a reply to `help@odile.fyi` before its window, and no template
promises a desk, a reader or a response time. (`ROADMAP-ALPHA0` §1.)
The deck's "read by a person" row is a public-page row; no alpha email relies
on it.

### Rules for every email

- **Plain text first.** HTML only when a link needs it. No image by default; no
  tracking pixel; no third-party font, stylesheet or request. The message is
  sent through `mail.odile.fyi` and carries the message, never the disk.
- **One column, 560 px max; body 17 px / 1.55; measure 66ch; left-aligned.**
  Paper `#EADFC4`, ink `#1C1813`, soft `#4A4136`. In HTML use the system serif
  fallback (`Georgia, serif`) — a web font in email is a request and a flash;
  the display face is for the page, not the inbox.
- **Plain text wraps at 78 characters, and the reader gets the wrapped
  template.** 66ch is the HTML body's measure; the plain-text body is hard-
  wrapped by the file, so the file is the instrument. A prose line is at most 78
  characters as written, and at most 78 once a `{{WINDOW}}` or `{{DEADLINE}}`
  value is filled — the value is at most 29 characters (`03:10 UTC on 15
  December 2026`), so a line carrying one has to leave room for it. A line whose
  long token is a URL stays one line: a link must stay whole, and a `Label value`
  line is a value, not prose. The email address a body names is the same kind
  of token: it sits whole on its own line, so the prose around it keeps the
  band whatever its length.
- **One action.** A link is a link: ink, underlined, 1 px; never a filled
  button drawn as an image. Each template has one action: the invitation's
  register link, the confirmation's confirm link, the ready email's tokenless
  first-visit link, where the owner signs in, the booking receipt's reply before
  the window (its `Reply-To` is `help@odile.fyi`), and the brief's machine link
  (`Open the machine → <url>`). A printed value
  is a fact, not a second action: the ready email prints the machine's address
  once, in its first line. The first-visit guide is a named address in a
  sentence, not a second action. The measurement is the `Measurement:` line in
  the recovery kit attached to the message. An email address never appears in
  the body, with one exception: the message to the email an account is leaving
  names the email address it moves to, in its one sentence — that inbox has to
  read where the account goes, or its confirmation confirms nothing; the message
  to the new email names no email address. A token travels only inside its
  action URL, never as a bare value.
- **Subject line:** sentence case; the subject is a plain name for the
  message — a phrase or one sentence — never a headline, a colon-and-preamble,
  an emoji, an exclamation or "Newsletter #3"; it need not be the body's first
  sentence.
- **Preheader:** the first sentence of the body; no "View in browser", no
  "Having trouble reading this?"; personalisation is the email address and the
  machine slug only.
- **Sign-off and footer.** Every account email closes `— Odile` and then the
  line `Private alpha · Odile pays for the machine and the inference · no
  price` — every one, the booking receipt included, because its one action is a
  reply: a message that asks the reader to write back names who is writing. No
  footer carries a price, a cohort size or a clock. **The confirmation is the
  one exception:** it closes at `— Odile` with no footer line, because its only
  job is the link and the landing after the click carries the state (ODL-1001,
  4 December 2026). The brief carries its date,
  the time of the run in the owner's zone, the machine's slug and one line
  naming `mail.odile.fyi` (§Brief email). When an unsubscribe flow exists, its
  link lives in the footer, never on the confirmation page.
- **No saint, no feast, no painting, no ring.** Email is a page, not a room.

### The four templates

| Template | From | Subject | The one action | Footer |
|---|---|---|---|---|
| `invite.txt` | Savio, personally, in alpha.0; `Odile <invite@mail.odile.fyi>` from A7, with a six-character invitation code, shown as one block (`ABCDEF`) | `Your Odile machine` | Register at the link, and bring one real task | the alpha footer |
| `confirm.txt` | `Odile <invite@mail.odile.fyi>`, Reply-To `help@odile.fyi` | `Confirm your email address` | Open the link to confirm | **none** — the one exception (below) |
| `ready.txt` | `Odile <invite@mail.odile.fyi>`, Reply-To `help@odile.fyi` | `Your machine is waiting.` (the `READY_SUBJECT` constant) | Sign in with the password you chose when you registered | the alpha footer |
| `upgrade-booked.txt` | `Odile <invite@mail.odile.fyi>`, Reply-To `help@odile.fyi` | `Your upgrade is booked` (the `UPGRADE_SUBJECT` constant) | Reply before the window if it is wrong | the alpha footer |

The invitation is a person's message in alpha.0: the body below is its text, the
sign-off stays `— Odile`, and the `From` becomes the transactional sender when
A7 mails the invitation. The bench's register door is open by design
(`ROADMAP-ALPHA0` G12) and its form asks for the invitation code, so the
invitation carries that code — six characters, shown as one block (`ABCDEF`) —
as a printed value beside the register link; the register link stays the one
action. There is one password, and the invitation and the ready email name it:
the machine's sign-in is the password chosen at registration (D-1, D-15), and
the ready email's `Sign in` line is D-18's step. The register page
(ODL-341) carries D-15 before the password is chosen, and the account page
(ODL-583) carries D-17 in one line under the form. The ready email carries no
report, measurement, PASS or reset sentence (ODL-1017, D1-A): the report stays
at `/verify`, named by the first-visit guide, and the reset page is the
first-visit sign-in page's one link (ODL-1018). The which-password pair is gone,
so no template carries a second credential or a second reduction of one. An
email may quote published rows only, so every privacy, security or reliability
sentence in the invitation and the ready email is a deck row or a subset of one.

### Invitation (`invite.txt`)

```text
Hello,

You asked for a computer that keeps working when you close the tab. A machine
is reserved for you in the private alpha.

Register here: https://test.odile.fyi/register

Your invitation code: {{CODE}}

Use the email address this invitation reached. Your Odile password opens your
machine and your account page. No one at Odile holds a key to your machine.

Bring one real thing you would do by hand this week — a page of notes to turn
into a brief, a page to watch, a meeting to write up. After five short
questions, that is the first thing you will ask it for.

Nothing to install. No key to make, no terminal required. Nothing to pay:
Odile pays for the machine and the inference during the alpha.

When your machine is ready, we email you its address. If anything goes wrong,
reply to this email — there is no support desk in the alpha.

— Odile

Private alpha · Odile pays for the machine and the inference · no price
```

The register link is the bench's account host, `https://test.odile.fyi/register`,
where every alpha.0 tester is. It is written out because the invitation is a
person's message and must be sendable as it stands. The template carries the
invitation code the register form asks for — six characters, shown as one block
(`Your invitation code: {{CODE}}` in the file, `Your invitation code: ABCDEF`
filled) — a printed value and not a second action; A7 only changes the `From`
to the transactional sender. The two-character `code_prefix` is the
console's identifier for that code — the first two characters of the six, the
value the console lists and the event row records — never the value a reader
redeems; an 8-character prefix would store four. The A9 re-cut names
`https://odile.fyi/register` in production.

### Confirmation (`confirm.txt`)

```text
Hello,

Open this link to confirm your email:

{{CONFIRM}}

If you did not register, ignore this message.

— Odile
```

`{{CONFIRM}}` names the configured account host, not the request's `Host`
header: `https://test.odile.fyi/confirm?t=<64 hex>` on the bench and
`https://odile.fyi/confirm?t=<64 hex>` in production
(`docs/product/DECISION-password-reset.md` §3.1). The link is single-use; the
**GET spends the token** (Product Lead, 4 December 2026, card `t_95d40a00`), so
a mail scanner's prefetch now confirms the email — the named, accepted
consequence of dropping the intermediate button. The email states no expiry,
because no clock is measured. The message carries no machine sentence and no
footer: it is the one account email whose only job is the link, and the landing
after the click says what the machine is doing.

### Ready (`ready.txt`)

```text
Your machine is ready: {{URL}}

Sign in: {{URL}}/first-visit — the password you chose when you registered.

The first-visit guide is at {{GUIDE}}

— Odile

Private alpha · Odile pays for the machine and the inference · no price
```

The ready email's body never carries a passphrase, a key, the sign-in or a
report. It carries the machine's address, the tokenless first-visit page where
the owner signs in, and one navigation link to the guide. The template is
`templates/emails/ready.txt`; `odilectl/claim.py` fills its two values
(`{{URL}}`, `{{GUIDE}}`) and queues one message per tenant. The report stays at
`/verify`, which prints the machine's own 96-hex launch digest — not the release
pin (`odile-verify.pin`), which stays the build-time expectation a rebuild is
compared with — and the first-visit guide names it. The `Measurement:` line in
the recovery kit attached to the message is the value the reader compares with
`/verify` before signing in. The reset page is reached from the first-visit
sign-in page's one link, which ODL-1018 adds; the email no longer carries it.
The guide carries the four steps — open, check the report, sign in, start — and
no command. The recovery kit attached to the message is the machine's own
document and is re-cut by its own card; the certificate fingerprint is on the
account page, reported by the machine.

### Upgrade booking (`upgrade-booked.txt`)

```text
Your machine will be replaced at {{WINDOW}}.
It takes about 20 minutes, and then your data comes back from your backup.

This is a security update: if you do nothing, it is applied after
{{DEADLINE}}.

What happens
- Your machine is replaced, not updated in place. The same
address keeps working.
- Afterwards you type the recovery code you saved at your first sign-in,
then sign in.
- The agent is offline until the restore finishes.

If that window is wrong, reply to this email before
{{WINDOW}}.

— Odile

Private alpha · Odile pays for the machine and the inference · no price
```

The receipt is queued once per `upgrade_windows` row and never per retry: a
replayed `request_id` answers the same row and sends no second message
(`odilectl/health.py`). `{{WINDOW}}` renders as `03:10 UTC on 1 December 2026` —
a date as `1 December 2026`, with the zone named, because the account has no
zone. The `This is a security update` paragraph is present only when the served
`release.json` carries an `upgrade` block, with `{{DEADLINE}}` rendered
`03:10 UTC on 15 December 2026` (the block's `security_deadline`, else
`generated_at` + 14 days); without the block the paragraph is absent, so the two
rendered faces differ by that paragraph alone. The body is
`docs/backlog.yaml` ODL-950's block, re-cut by v3.13 — the recovery code
replaces the recovery file in the restore bullet, and nothing else moved — and
the block still ends in the sign-off and the footer this sheet gives every
account email; "about 20 minutes" is
Savio's approved estimate (ADR-005 §5.3, 24 November 2026) and the receipt's
only duration. The one action is the reply — `Reply-To` is `help@odile.fyi`,
because in alpha.0 the window is a scheduled operator run and a reply before it
reaches the operator. The receipt signs and carries the alpha footer, as the
other three do.

### Every privacy, security or reliability sentence, and its row

The map is the card's evidence (ODL-581): a sentence added without a row is a
defect, and a row for a sentence the template no longer carries is the same
defect inverted. Every entry is a deck row (`D-*`: a §1 row or a recorded
reduction) or a subset of one. None quotes a held clause from
`docs/CLAIMS.md` §1a; the invitation carries D-1's first sentence alone, and
the two clauses the map's cells exclude from both templates stay off them:
D-1's app-layer clause, published with ODL-925, and D-3's sign-in clause, still
held.

| Template | Sentence | Approved in `docs/CLAIMS.md` |
|---|---|---|
| invite | "You asked for a computer that keeps working when you close the tab." | §1 The machine: "It keeps working when you close the tab." |
| invite | "A machine is reserved for you in the private alpha." | §1 First run: "A machine is reserved for you. When you claim it, it is built and starts itself." (the reservation clause; the alpha's trigger is the confirmation) |
| invite | "Your Odile password opens your machine and your account page." | §1 Access, D-1: "Your Odile password opens your machine and your account page." (the first sentence; the choice clause and the app-layer clause stay off the invitation) |
| invite | "No one at Odile holds a key to your machine." | §1 Access, D-3: "No one at Odile holds a key to your machine: no standing key, no root password, no disk passphrase." (the first sentence; the sign-in clause is held, §1a) |
| invite | "Nothing to install." | §1 First run, D-18: "Claiming is a form and a confirmation. Then the machine builds itself: you check the report, sign in with the password you chose when you registered, and start." (a subset: there is no install step) |
| invite | "No key to make, no terminal required." | §1 Access, A2: "The boot key in the command line is a public key with no private half. It is plumbing, not a credential." (a subset: nothing for the user to generate) |
| confirm | "After you confirm, the machine is built and starts itself." | §1 First run: "A machine is reserved for you. When you claim it, it is built and starts itself." (the clause, with the alpha's trigger) |
| ready | "Sign in: {{URL}}/first-visit — the password you chose when you registered." | §1 First run, D-18: "…you check the report, sign in with the password you chose when you registered, and start." (the sign-in clause) |
| upgrade-booked | "It takes about 20 minutes, and then your data comes back from your backup." | §2 Reliability: "Backed up nightly. Rebuildable in under an hour — without a key." (the rebuild and the restore from the backup; the estimate sits inside the hour) |
| upgrade-booked | "The agent is offline until the restore finishes." | §2 Reliability: the same row, which is the rebuild window — the machine the agent runs on is being replaced |
| upgrade-booked | "The same address keeps working." | §1 Access: "Your slug is yours for the life of the tenant, so the URL stays the same." (the address clause) |
| upgrade-booked | "Afterwards you type the recovery code you saved at your first sign-in, then sign in." | §1 Access, A9 (v3.13): "One recovery code is the way back: it resets your sign-in and opens your backup. Your first visit shows it once; keep it off the machine."; §5, "What happens if the machine dies?": "We rebuild it; you type your recovery code on the rebuilt machine" |

The money, support and readiness sentences are not privacy, security or
reliability claims: "Nothing to pay: Odile pays for the machine and the
inference during the alpha" and "there is no support desk in the alpha" are
`ROADMAP-ALPHA0` §1's own two facts, and "When your machine is ready, we email
you its address" is the invitation's flow step — the notice the ready email
fulfils — so it needs no row. No template says "the only sign-in is yours"
(held, §1a), "the disk key is sealed to the measured boot" (held, §1a), or
"Claiming takes 3 minutes" (dropped, never clocked).

The booking receipt's four remaining sentences are the served document and the
receipt's own flow: `Your machine will be replaced at {{WINDOW}}.` names the
window HQ recorded; `Your machine is replaced, not updated in place.` is the
booking's method — the §2 Reliability rebuild, said to the owner — and its
bullet's second sentence, `The same address keeps working.`, is the §1 Access row
above; `This is a security update: if you do nothing, it is applied after
{{DEADLINE}}.` exists only when `release.json` carries an `upgrade` block and
names that document's date; and `If that window is wrong, reply to this email
before {{WINDOW}}.` is its one action. The deck's upgrade sentence is ODL-955's
(the heartbeat row, "…and an upgrade's release and booked window"), which lands
their public form; the receipt's words are `docs/backlog.yaml` ODL-950's, so the
template adds no public claim of its own.

### Brief email

`templates/brief.txt` is the frame; `scripts/send_brief.py` fills it and sends
it from the tenant, one message per day.

- **From:** `Odile <brief-<slug>@mail.odile.fyi>` — the machine's own address.
- **Subject:** `<Weekday>, <D Month> — your brief` (e.g. `Friday, 20 November — your brief`).
- **Body:** plain text, past tense, number first: what ran, when, how much.
  Three items at most, each with the evidence line the owner can open. No
  tracking pixel; no HTML wrapper unless a link requires one. The one action is
  `Open the machine → <url>`; the sign is `— Odile`.
- **The first line is the run's own clock, never a fixed greeting.** `Good
  morning.` before 12:00, `Good afternoon.` from 12:00, `Good evening.` from
  18:00, in the owner's zone — so a catch-up that lands at 15:02 does not open
  with "Good morning." and then name 15:02 three lines later. The sender fills
  the greeting; the template never carries a fixed one.
- **Footer:** the date, the time of the run in the owner's zone, the machine's
  slug, then one line naming the sender: `Brief emails go out through our own
  mail server at mail.odile.fyi; it carries the message, never your disk.`
  (§4.10).
- **Lateness is Hermes's verdict, not the machine's state.** A brief whose
  dispatch record says `late` or `catch_up` carries one sentence naming the
  local time and the delay — `This one ran at 07:14 — 14 minutes after its
  07:00 slot.`; past 90 minutes the delay reads in hours and minutes (`3 hours
  2 minutes`). An on-time brief carries no such sentence. No brief says "while
  you slept", and the retired `It ran when the machine came back up.` does not
  return: the sealed machine has no unlock step, and the dispatch record is the
  only source of lateness.

## Account and machine pages

The account site — `/register`, check-your-email, `/confirm`, `/account`,
`/signin`, `/forgot`, the signed-in 404 — is a paper document; the machine's
first-hour pages — `/verify`, `/first-visit`, the reset and recovery pages — are
the report shell. Both take the shell in §Typography; neither takes the
marketing veil, the painting or the confirmation copy. The comp is
`docs/design/first-hour/`, the spec is `docs/design/FIRST-HOUR-SPEC.md`.

- **The h1 is the state.** `Register an account`, `Check your email.`,
  `Building.`, `Your machine is ready.`, `That page is not here.`, `Sign in`,
  `Verify`. No kicker, eyebrow or status pill above it. Sentence case
  (§Voice, capitalisation).
- **One lede, one action.** A state carries at most one sentence of lede at
  18 px `--soft`; the one filled control is the next action. Every other
  control is a secondary (1 px `--edge`, transparent) or a quiet link (10 px
  caps, `.20em`, a 1 px underline, 44 px). The failed build's **Try again** is
  the only filled control on that state; the signed-in 404's way back is
  filled; `/verify` has no filled control, because it is a check.
- **The machine record is the one panel.** `--card` `#F2E9D4`, padding 24
  (16 at ≤560), no border, no shadow, radius 0. It carries four rows at most:
  the address (12.5 px mono, ink), the trial's last day (18 px, ink), when the
  machine reports it the certificate (12.5 px mono digest and a 16 px `--soft`
  line naming the time it was reported), and, when the machine answers, a 44 px
  quiet **Check the report** link. Labels are
  16 px `--soft`; a 1 px `--line` separates rows; no status colour, no pill, no
  icon. At ≥980 it is the right 260 px of a 760 px `1fr 48px 260px` grid,
  top-aligned with the h1; below 980 it follows the action, 32 px down. It is
  absent on the failed state and the signed-in 404, which carry the trial date
  as a 16 px note instead.
- **Register is one thing.** H1 `Register an account`; the five fields (code,
  email, password, confirm password, consent) and the honeypot; no lede, no
  pre-submit promise, no money notice. The password's hint `At least 16
  characters.` is persistent, 16 px under its label and tied by
  `aria-describedby`. Fields paint as typed without a POST: `:user-invalid`
  gives the `--error` underline, `:user-valid` the ink one, with `novalidate`
  so the platform bubble never replaces the brand's line. No live checklist.
  The confirmation promise is the next screen's, not this one's.
- **Check your email reads in the reader's order:** the email first
  (`Confirmation email sent to <email>.`), then
  `Follow the link within 24 hours to confirm your email address.` — the number
  comes from `app.CONFIRM_TTL_HOURS` (`app.py:123`, `24` today), the one source
  the page substitutes into `{{CONFIRM_TTL}}`, so the sentence cannot drift from
  the TTL the token enforces — then `After confirming, sign in here.` One quiet
  action; no resend on this screen.
- **Confirm has no button.** The GET spends the token; a first open lands on
  the account's building state, or on the machine's `/login` when the machine
  is already ready. A second open is the already-confirmed page; an expired
  link is 410 and an unknown one 404. Every answer is the h1 — `This email is
  already confirmed.`, `That confirmation link has expired.`, `That
  confirmation link is not valid.` — with one quiet action (sign in, open the
  machine when ready, or **Register again**), no second line and no `--error`.
  The mail scanner's prefetch confirms the email; that is the
  accepted cost of the one-click link.
- **Building is the post-confirm destination.** H1 `Building.`; the lede names
  the slow part (the first boot prepares the encrypted disk); the note
  `You can close this page. We email you when the machine is ready.`; the record
  and the secondary **Send the email again**. No spinner, no progress rule, no
  percentage: the page is a state, not a clock.
- **Ready carries one filled action.** **Open your machine** goes to the
  machine's `/first-visit`; the report is the record's link; the D-17 line
  `Your Odile password opens your machine too.` follows. The settings
  sections — reset, email, delete (D-16) — sit 64 px below the state above
  560 px and 48 px at ≤560 (the comp's `build.py:143`, `:214`), each a
  21.44 px/600 h2: the reset section carries the two recovery-code reset links
  alone, the email and delete sections their notes and a **secondary** button;
  delete is last and never filled.
- **`/verify` is the report card.** `--panel` `#DDD0AE`, padding 24. The state
  line takes the status-figure role — mono `clamp(2rem,4.5vw,3.1rem)`, 400,
  1.0, −.02em — and is always a word: PASS in `--ink` (11.52:1 on the panel),
  FAIL in `--error` (6.76:1); colour is never the only signal. The 96-hex
  measurement is 12.5 px mono and wraps inside its cell. One quiet action per
  state: **Open the first-visit page** on PASS, **Write to help@odile.fyi** on
  FAIL. The demo plate band is the only artwork, and only on the hosted
  fallback; a machine's `/verify` is paper only.
- **The first visit is a sign-in, then one showing.** The report shell, one
  password field with the hint `The password you chose when you registered.`,
  the quiet link `Forgot it? Use your recovery code.` to `/first-visit/reset`,
  and one filled **Sign in**; no sign-in name, no pre-warning and no note. A
  wrong password is a form-level line (`id=notice`, `role=alert`) above the
  button. The recovery page is headed `Save your recovery code`, labels one
  artefact (`Your recovery code`), carries D-6's row once, and gates its one
  exit: **Open your workspace** is a primary button, visible and greyed at
  `.38` until the saved tick and filled once it is set. There is no download
  and no second artefact.
- **Emails.** The three first-hour emails follow §Email; the confirmation is
  the one named exception to the footer rule, and the invitation's code is
  six characters, shown as one block (`ABCDEF`).
- **First-party script only; no cookie, no third-party request.** The forms
  are server-rendered and complete with script disabled; the only pre-submit
  feedback today is CSS and the persistent hint.

## Video

The video is a paper surface with a 1440×900 canvas; H.264 High, 25 fps, no
audio stream. X shows it at 390×244 (27.1 %). The cards are the branded surface; the screen recording is evidence
and may be white, but no blank load frame ships. The video is posted, not
embedded: no `<video>` element, iframe or player on a public page; the file is
uploaded to the post.

### Card values

| Element | 1440×900 | 390×244 (27.1 %) |
|---|---|---|
| Canvas | 1440×900 | 390×244 |
| Page | `#EADFC4` | `#EADFC4` |
| Wordmark | `Odile`, 102 px, 500, −.03em, .88, `--ink` | 27.6 px; 21 px ink height |
| Sentence / claim | 64 px, 500, 1.15, `--soft`, ≤1100 px | 17.3 px; 14 px ink height |
| Address | 52 px mono, 1.5, `--ink`, one line each | 14.1 px |
| Inset | 96 px; nothing inside it | 26 px |
| Caption plate | `--paper` block, padding 24 px 32 px, max-width 1140 px, 64 px `--ink`, 1–2 lines | 309 px wide; 17.3 px type; 26 px inset |

“Ink height” is the measured height of the rendered glyphs in the exported
PNG, not the CSS font size. The end-card blocks are left-aligned on the inset:
wordmark at the top, claim vertically centred, addresses at the foot with
24 px between the two lines. Until the public URL exists, the master carries
the literal `Repo: <REPO_URL>` and is replaced with one command; never
`the link in the post`.

### Cards

- **Title card (0:00–0:03):** paper; wordmark top-left; one sentence at 64 px
  in `--soft`; one address at 52 px mono, bottom-left at y=746 —
  `Odile: https://odile.fyi/judge`, the same measure and foot as the end
  card's Demo line, so the first frame answers where to go; no plate, no other
  line. The opening sentence is "A real Linux machine, not a chat window." —
  verbatim from `docs/CLAIMS.md`.
- **Caption card:** paper; one sentence at the same 64 px in `--soft`; no
  wordmark, no plate. It may separate two shots with no clear empty area. The
  opening uses "Odile's demo machine. One public password." so no plate covers
  the sign-in card.
- **End card (8 s hold):** paper; wordmark; the claim "Inference runs on NEAR
  AI's confidential cloud, inside a hardware enclave." at 64 px in `--soft`,
  broken after `confidential` so `enclave.` never sits alone; two addresses at
  52 px mono — `Demo: https://odile.fyi/judge` (the page that carries the
  password, the boundary and the route to `/verify`) and `Repo: <REPO_URL>`; no
  logo lockup, no tagline, no ring.
- **End-card address pair:** before the fix the card read `Repo: the link in
  the post`; the final cut prints the real `<REPO_URL>` so it can be typed.
  That is a public-behaviour change, not a new colour or face (ODL-325).
- **Caption plate positions:** bottom-left at y=560 (390: y=152) for the
  workspace, preview, scheduled-jobs and tab-close shots; top-left at y=48
  (390: y=13) for the prompt, answer, terminal and verifier shots. It must not
  cover the proof: the file line at y=73–130, the `Last` line at y=167 and the
  PASS line at y=732 stay visible.
- **Motion:** hard cuts only; no dissolve, fade, zoom, animated text or loop.
  Cards hold at least 3 s; the opening title is 3 s, the mid-cut title and the
  end card 8 s. The cut is silent — no music, no voiceover; the captions are
  the voice.
- **The 390 test:** downscale a finished frame to 390×244; every prose line is
  at least 17 px (14 px ink) and every address at least 14 px; no line crosses
  the 26 px inset. Read the frame on a phone before posting.
- **Palette:** source `#EADFC4` / `#1C1813` (13.33:1). The shipped cut was
  encoded from the old paper `#F6F0E4`; the next cut is encoded from this paper
  and its decode measured again. Judge the source, not an eyedropper on the
  encode. No pure white, no black, no gold, no blue, no second hue.

## Product surfaces

| Surface | Art | Type | Palette |
|---|---|---|---|
| Marketing / waitlist | One full-bleed painting, paper veil, no other image | Display for the wordmark and headings; text serif for the description; caps for buttons | Core |
| Claim, verify, status | Paper field. The hosted demo sign-in and HQ's `demo.odile.fyi/verify` fallback page carry one contained plate band (a detail of the Ruysch) above the first section; every machine's `/verify` — tenant and demo tenant — is paper only | Text serif for prose; display for headings; mono for credentials and machine values | Core + product extension |
| Webapp | First run, workspace, brief, verify, reboot, support and status; paper field; one contained artwork allowed in an empty state or onboarding, never behind text or controls | UI sans for interface and chat prose; display for the wordmark and headings; mono for terminal and metadata | Core + product extension |
| Demo (`demo/local`) | Paper field; no painting; a reproduction of the surface, not the machine | Display + text serif + mono | Core + product extension |
| Hosted demo sign-in (`demo.odile.fyi/login`) | Paper field; one contained plate band — the same Ruysch, `center 50%`, 84 px at 320, 120 px at 390 and 140 px at 1440, inlined as a data URI between the landing line and the boundary note; the 32 px wordmark, the h1 role for `The demo machine`, the landing line, the boundary note with its 2 px oxblood rule, one filled **Sign in** and one quiet `Check the boot report →` to the same host's `/verify`; no card | Display for the wordmark and h1; text serif for the landing line, the boundary note and the button; the one arrow glyph in mono | Core + product extension |
| First-visit preview (`odile.fyi/first-visit-preview`) | Paper field; no painting; the reviewed first-visit form in a read-only state, with one disabled primary and its reason within 8 px | Display for the wordmark and h1; text serif for prose; mono for the masked values | Core + product extension |
| Email | Plain text first; HTML only when a link needs it, no images by default | System serif fallback; mono for values | Core |
| Account site (`/register`, check-your-email, `/confirm`, `/account`, `/signin`, `/forgot`, the signed-in 404) | Paper field; no painting; the account states carry one `--card` machine record | Document shell; text serif for prose; display for headings; mono for the machine address | Core |
| Machine first hour (`/verify`, `/first-visit`, reset and recovery) | Paper field; the report card is `--panel`; a tenant page carries no painting | Report shell; text serif for prose; mono for machine values and the recovery code | Core + product extension |
| Video | Paper cards and caption plates; no painting; the recording is evidence | Cormorant embedded; mono for addresses | Core |
| Prototype | May simulate the product; same tokens and art rules | Display + text serif + mono | Core + product extension |
| Console (admin, `/admin*`) | Paper field; no painting; the app shell above | Document type roles (24 px wordmark, page-title h1, `1.34rem`/600 h2); text serif for prose; mono for machine values and chips | Core |

The screen's field inventory and validation copy belong to the product spec;
every field and error uses §Component states. Density is calm: a panel has one
job; a rule separates, it does not decorate.
The product surfaces never use the marketing veil, the painting as a backdrop,
the wordmark at display size, or the confirmation copy.

## Odile Mobile (the phone surface)

> Superseded 2026-12-10 (t_eb52d186, DECISION-odile-mobile §12)
>
> The renderer this section specifies is retired by ODL-1040. The phone surface
> is the v1.0.0 shell at `/` — one app, one origin, one agent — and `GET /m`
> and every path under it answer `302 /` with `Cache-Control: no-store`; the
> next layer at `/m/` is ODL-1041's installable + Web Push + branding layer,
> with no vendor UI. The prose below is ODL-1028's cut, kept as the record, not
> deleted, the way ADR-010 is kept.
>
> **Still true, and the rule for ODL-1041's layer:** the manifest
> `theme_color` and `background_color` are `--paper` `#EADFC4`; light only —
> no dark mode in alpha.0, the terminal the one dark surface; the one painted
> head and the icon set — the `web/` set, `icon-maskable-512.png` at 75 % on
> paper inside the 80 % safe circle, the 180 px `apple-touch-icon` with its
> paper matte and the 64 px tab entry — with no second artwork; the install
> and notification sheets' copy, and their shape (paper, one hairline, the
> `1.34rem`/600 `h2`, one filled action and one quiet one, no artwork); and
> the copy rule that "Hermes Mini" is never user-visible — not in the
> manifest, the title, the application name, the notification or the delivery
> target.
>
> **Retired with the renderer:** the plugin's header (the agent's name as the
> `h1`, the status label, the chats and tools controls); the chat and the
> composer; the 320 px `--card` drawer, its rows and its `Desktop version`
> link; the handoff link's `/m/` target and the drawer's `Desktop version`
> return (the desktop shim's phone-width link now lands on the one responsive
> shell); the plugin's `/login` re-cut; and the viewport meta the plugin set —
> the 200 % floor it stated is §Accessibility tokens' rule, not the renderer's.

Odile Mobile is `/m/` on the tenant's own origin — the pinned plugin, branded
as Odile. It is a product surface in the Webapp's role, not a fifth shell: the
palette, type roles, targets and motion above apply whole. These are the
decisions the phone adds; the comps and measurements are
`docs/design/mobile/` and the surface record is `docs/brand/MOBILE.md`.

- **Light only.** The manifest `theme_color` and `background_color` are
  `--paper` `#EADFC4`; the document carries `color-scheme: light`; the
  plugin's appearance switch is hidden and every `data-theme` resolves to
  paper. Dark mode stays out of alpha.0, and the terminal remains the only
  dark surface.
- **One painted head, at every size.** The same warm-graded Cranach head:
  the website icon set (`web/`) plus `icon-maskable-512.png` (the 512 master
  at 75 % on paper, inside the 80 % safe circle), the 180 px
  `apple-touch-icon` with its paper matte and the 64 px tab entry. No second
  artwork: the agent avatar is the tenant's own picture, its missing state is
  a paper medallion, and the status-bar badge is a white-alpha functional
  glyph (a speech bubble), not a mark.
- **Header.** A paper bar, one hairline, `min-height: 56px` plus
  `env(safe-area-inset-top)`. The agent's own name is the screen's `h1` in
  Cormorant 24 px / 500 / −.01em; the status is the 11 px caps `--soft`
  label; the chats and tools controls are 44×44 px. No glass, no blur, no
  shadow, no avatar halo, no floating pill.
- **Chat.** The user's words are the inked block: `--ink` fill, `--paper`
  text, 12/12/2/12 px corners. The agent writes on the paper: flat prose at
  16 px / 1.6, 60–72 ch where the width allows. Code is the one dark panel
  (`--term`, 13 px mono, scrolls inside itself); a table is a paper panel at
  14 px tabular, scrolling inside its wrapper; neither may widen the page.
  Stamps are 11 px caps `--soft`; a message's action row is 44 px.
- **Composer.** One `--paper-light` field with a 1 px `--line` edge and a
  2 px corner, 16 px text (so iOS does not zoom). Send is the screen's one
  filled action: a 44×44 px `--ink` square carrying the text glyph `→`.
  Attach and dictation are 44 px functional glyphs. Bottom padding carries
  `env(safe-area-inset-bottom)`; no floating pill, no fade, no shadow.
- **Drawer.** A 320 px `--card` column with one hairline and no shadow; the
  wordmark at 24 px; rows at 52 px (44 px minimum); the active row is
  `--paper-light` with a 2 px oxblood left rule **and** `aria-current`, so
  colour is not the only signal. The footer carries `Desktop version`
  (`/?view=desktop`), `Install Odile on your phone` and the 44 px
  notification bell as quiet 16 px rows. No appearance switch, no restart
  control.
- **Sheets.** Install and notifications rise from the bottom on paper, 12 px
  top corners, one hairline; the `1.34rem`/600 `h2`; one filled action and
  one quiet one. Neither sheet carries artwork: the painted head stays in
  browser chrome, not on a page.
- **Login (`/login`).** A paper page, no card and no dot grid: the 32 px
  wordmark, the display `h1` `Sign in`, the lede `Your own computer, with an
  agent inside it.`, the measured-boot sentence with its 2 px oxblood rule,
  labelled username and password fields at 48 px, one filled `Sign in`, and
  the quiet `Check the boot report →`. It replaces the vendor template; it is
  not the vendor template with a colour override. No Nous or Hermes wordmark,
  no amber.
- **Handoff.** On `/`, a quiet `Odile on your phone` link (16 px, 44 px
  target, `→`) for tablets and phone-width windows; in the phone drawer,
  `Desktop version` is the return link. One link, never a filled second
  action; `/m/` opens directly on a desktop.
- **Viewport.** `viewport-fit=cover` and
  `interactive-widget=resizes-content`; no `maximum-scale`, no
  `user-scalable=no` — 200 % text is the floor, and a 16 px field is what
  stops iOS zooming a focused input.
- **Copy.** The product is Odile / Odile Mobile; the agent's name comes from
  the tenant profile. "Hermes Mini" is never user-visible: not in the
  manifest, the title, the application name, the drawer, the notification,
  the login or the delivery target. The install, login, push and switch
  sentences are the Designer's (the copy deck is `docs/brand/MOBILE.md`);
  none is a new public claim.

## Interaction

- **One primary action per screen.** A second filled button is a decision the
  user did not ask to make; it is secondary, tertiary or absent.
- **Destructive actions are never the filled button.** Revoke, delete and
  cancel are quiet, underlined or outlined, and say what they destroy.
- **Focus order follows reading order.** No positive `tabindex`; overlays trap
  Tab, close on Escape and restore the opener; a modal never opens on load.
- **Nothing is hover-only.** Every hover state has a focus equivalent; every
  drag has a keyboard path.
- **No toast for a page change.** The confirmation replaces the form; a saved
  panel changes in place and announces with `role="status"`.
- **Script is first-party, and the page stands without it.** A public page may
  carry JavaScript served from its own origin as a same-origin file —
  `<script src="…">`, no inline script, no `on*` attribute, no third-party
  origin. The rules that did not move still govern it: no cookie, no third-party
  request, server-side validation is the authority. Every task completes with
  script disabled; script may shorten a step or add feedback on top of the
  server-rendered page, never carry a state a reader needs to finish. A page
  that adds script re-cuts its own CSP in that card to `script-src 'self'` at
  most — never `'unsafe-inline'`, never a third-party origin — and a page with
  no script keeps `default-src 'none'`.
- **The error is in place.** The message appears where the mistake is, 8 px
  under the field, not in a summary at the top; the field keeps its value.
- **The empty state is an invitation.** One sentence, one action, no apology,
  no illustration unless it earns its place.

## Brand review

Every visual change gets a review against `docs/brand/REVIEW.md`. The Designer
seat owns this sheet and the review, and changes it directly — palette,
typeface, artwork, surface rules. A change to `BRAND.md` is the Designer's call,
with a row in the change log below and verifier review; Savio approves only when
the change alters a public sentence in `docs/CLAIMS.md`. A `Brand: pass` comment
from the Designer is required before the verifier merges a visual card.

The review names the surface, the `BRAND.md` blob it measured, the two
viewport sizes, the states exercised and the rule behind each finding. “Looks
nice” is not a finding. A pass with an open **Must** is not a pass. A conflict
between brand and accessibility is resolved in favour of accessibility and
recorded in the change log. `tools/brand_lint.py` also fails when one of the
required sections disappears or an unfinished marker is left in the sheet.

### The twelve convention rows

The five tests in `docs/brand/REVIEW.md` certify the sheet: paper, art, type,
product, voice. They did not certify the *convention* a surface ships, and the
record says so — 677 `Brand: pass` against 112 `Brand: fail` at the 2026-12-11
analysis, every fail a sheet rule or a false sentence, never a dated control.
From this cut a `Brand: pass` records twelve convention rows besides the five
tests: each row pass or fail, each with the value, box or screenshot it was
decided on, and a row that was not measured is not a pass. The record is
`docs/brand/REVIEW.md`'s `Conventions:` block; a pass without it is not a pass.

| # | Row | The rule it tests | Where the rule lives |
|---|---|---|---|
| 1 | Field boundary visible | **A field's boundary is visible without focus and on all four sides.** The outline is drawn with `--edge` or stronger on the paper behind it and measures ≥3:1 against that paper (§Accessibility tokens, *Boundary, control*: 3.60 on paper); an underline alone is not a boundary, and a surface that carries only `border-bottom` fails the row at every width. The canonical field — the boundary, its fill (`--paper`), its 9/2/11 padding and its label above — is `docs/design/COMPONENTS-SPEC.md`'s (ODL-1048), and §Component states' *Text input* row now carries them (ODL-1048). The measured baseline at this cut: `/register` computes `border-top/right/left: 0px none` and `border-bottom: 1px solid rgba(28,24,19,.55)` on 354 × 44.5 px fields at 390 and 560 × 44.5 at 1440. | §Component states, *Text input*; §Accessibility tokens, *Boundary, control*; new rule in this section (ODL-1046) |
| 2 | Password reveal | **Every password field carries a reveal — one control that shows what was typed and hides it again.** A public page may carry first-party script (§Interaction, *Script is first-party, and the page stands without it*), and the reveal is that script: Chromium's password mask cannot be lifted by any author declaration (measured 2026-12-12 — an author `-webkit-text-security: none`, `!important` included, changes none of the 1,782 pixels that separate the mask from the revealed value; the `type="text"` workaround masks identically but drops the field's password role, so a password manager cannot fill it), so the rejected CSS-only pattern stays retired in `docs/design/COMPONENTS-SPEC.md` §3 and the reveal keeps the field's password role and `autocomplete` hint; the control's exact markup, state model, size and placement are §Component states, *Password reveal* (ODL-1115). **The row-2 exception is closed** (Savio removed the blanket script ban on 2026-12-29, chat 06:00 UTC, t_5bc6fee7; the trigger — a granted script on a password page — fired): 0 of 16 `web/` pages and 0 of `templates/verify.html` carries a reveal at this cut, so the four password surfaces — `/register`, `/forgot`, `/account`, `/first-visit` — fail this row until the reveal build lands, the named follow-up card t_97f7ac4d. | §Interaction, *Script is first-party, and the page stands without it*; §Component states, *Text input* and *Password reveal*; new rule in this section (ODL-1046; measured by ODL-1048; exception closed 2026-12-29; control pinned by ODL-1115) |
| 3 | Error in place, on the same field | The message is the field's own: `role="alert"` on the message, `aria-invalid="true"` and `aria-describedby` pointing at it on the same field, and the message 8 px **under** the field — never a summary at the top and never inside the field's own box. A form-level error (a rate limit, a refused write) is the page's `id=notice` slot and not a second alert on the field. | §Interaction, *The error is in place*; §Component states, *Text input Error*, *Error (global)* and *Form-level error*; §Accessibility tokens, *Semantics are part of the token set* |
| 4 | One primary action per screen | Exactly one filled control in every state; everything else is secondary, quiet, outlined or absent. A second filled button is a decision the user did not ask to make. | §Interaction, *One primary action per screen*; §Component states, *Primary button* |
| 5 | Every target ≥44 px | Every control's target is ≥44 × 44 px with ≥8 px between targets; the inline prose link is the one documented exception. A checkbox's 18 × 18 px visual sits inside a label of at least 44 px, so the row — not the 18 px box — carries the target. | §Accessibility tokens, *Target size*; §Component states, *Checkbox* and *Radio* |
| 6 | The label names its action, and the confirmation field is `Confirm password` | **A control's label names the action it performs** — `Create account`, `Sign in`, `Send the code` — and `Submit`, `Go`, `Continue`, `OK` and `Send` are retired as a control's whole label, because they name the mechanism instead of the outcome. **The confirmation field is labelled `Confirm password`**, in its label and in every sentence that names it; `Repeat the password`, `Repeat it` and `Repeat the new password` are retired. The second password field is the confirmation field whether it confirms a registration, a reset or a new sign-in, and it keeps that label in every state. | §Lexicon, *Retired terms*; §Component states, *Primary button*; new rule in this section (ODL-1046) |
| 7 | Every noun from §Lexicon | Every noun is the lexicon's — the machine, the agent, the account, the workspace, *email* for the mailbox — and none of the four retired terms appears in the product's voice: `log in`, `instance`, `click`, `repeat the password`. Two boundaries are the lexicon's own: the deck's three `can log in` sentences stay verbatim, and a column, file or field name is an identifier, not prose. | §Lexicon, *Use*, *Never* and *Retired terms*; `docs/CLAIMS.md` §2 |
| 8 | Loading and disabled states designed, not implied | The busy state is declared: the control keeps its height and its label, sets `aria-busy="true"`, and the 2 px rule travels once (static at 50 % under reduced motion). A disabled control carries its reason within 8 px, never opacity alone. A form whose submit has neither state fails the row. | §Component states, *Primary button Busy*, *Primary button Disabled*, *Disabled (global)* and *Loading*; §Motion |
| 9 | Destructive actions quiet | Revoke, delete and cancel are never the filled button: quiet, underlined or outlined, and they say what they destroy. | §Interaction, *Destructive actions are never the filled button* |
| 10 | The empty state names the next action | One sentence naming what is missing, one action, nothing else — never a bare “No data”, never three competing actions. | §Interaction, *The empty state is an invitation*; §Component states, *Empty* |
| 11 | Nothing hover-only | Every hover state has a `:focus-visible` equivalent, every drag has a keyboard path, and no action exists only under a pointer. The measured value is the ring on each keyboard stop, not the presence of a `:hover` rule. | §Interaction, *Nothing is hover-only*; §Accessibility tokens, *Keyboard*; §Component states, *Focus (global)* |
| 12 | No “click” in copy | **Copy names the thing to do, not the pointing device:** *the link*, *follow*, *open*, *choose*, *select* — never *click*, *click here*, *tap*, *hit* or *press the button*, in a sentence or on a control. The shipped sentence this row retired (`web/register.html:179`) opened on `Click …`; its replacement names the window from the constant (`Follow the link within 24 hours…`, ODL-1047) rather than typing a number. | §Voice, *Formats* (punctuation: a label is a name, not a sentence); §Lexicon, *Retired terms*; new rule in this section (ODL-1046) |

Nine of the twelve were already rules here — one primary action (4), the target
size (5), the error's place and its ARIA (3), the destructive rule (9), the
empty state (10), the hover rule (11), the busy and disabled rows (8) and the
lexicon (7). This cut writes the four the sheet did not carry — the field's
visible boundary (1), the reveal and its exception (2), the confirmation label
(6) and “click” (12) — and adds them to §Lexicon's retired terms. The rows cost
nothing to read and nothing to add to a card: the baseline that proves the gate
can fail is `docs/evidence/design-quality-conventions.md`, measured on
`/register` at the head it names.

One row lagged §Component states by a card and no longer does: ODL-1048
re-cut the *Text input default* row to the four-sided boundary, measured the
boundary at 390 and 1440 (3.61:1, §2 of the components spec), and landed the
values in both places. Row 1 and *Text input* now state the same field.

**An exception does not turn a fail into a pass.** The verdict line reads
`fail — exception` and carries four things: the row, the reason, the owner and
the re-open trigger (a measurement, a browser capability or the card that closes
it). A surface may take a `Brand: pass` with a failing row only when the
exception is written in the verdict *and* in `docs/design/DESIGN-DEBT.md` with
its closing card; a fail with no exception is not a pass, and an exception with
no owner or no trigger is a fail. The exception is re-opened when its trigger
fires, not when someone remembers it.

## Change log

Every edit to this sheet adds a row here. `By` is the seat that made the call;
`Review` is the verifier's card or comment. A row that alters a public sentence
names the `docs/CLAIMS.md` row that moved with it.

| Date | Change | By | Review |
|---|---|---|---|
| 2026-11-06 | Ownership: `BRAND.md` is the Designer's sheet — Designer decides, change-log row and verifier review; Savio only when a change alters a public sentence in `docs/CLAIMS.md` (D-003). | Savio (direction), chief-of-staff (edit) | verifier, ODL-302 |
| 2026-11-06 | **The name** added: the story layer, the six rules (house, key, boundary, kept, readable, the agent's voice), and the ring rule (never filled, doubled, gapped or animated). No palette, typeface or artwork change; no public sentence changed. | Designer | verifier, t_bcec799c |
| 2026-11-07 | Opening and **Contents** added: the sheet is declared a build contract, and every section is indexed with the question it answers. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Name and mark** completed: wordmark clear space (0.5 × type size, measured to other elements), minimum size (32 px; 16 px ring), ring geometry (32 viewBox, r 7.5, stroke 1.6) and canvas padding (7.7 / 3.9 px), the no-lockup rule and the video-card exception. Pronunciation added. No visual change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Palette**: contrast-pair table added (29 measured pairs, including the worst veil and the terminal) and the composited-surface rule stated; no token value changed. `--placeholder` remains `#6B5F50` and `--placeholder-on-paper` `#776B5A`. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Accessibility tokens** added: role table, focus ring, 44 px target, measure bands, zoom/reflow, semantic markup and pseudo-element measurement. No new colour. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Typography** completed: 27 roles across marketing, product, email and video; exact serif and mono fallback stacks; minimum sizes and tracking rules. Corrected the button to 44 px and the wordmark floor to 80 px at 390 — both already shipped; no face or size token changed. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Spacing and layout** added: tokenised 4 px scale, the three frozen optical exceptions (6, 22, 34 px), container widths, the 560/700/820/900/980 breakpoints, measure and above-the-fold rules; shipped off-scale gaps (54/50/40) and inset (26) round to 48 and 24 in new work. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Component states** added: primary and secondary buttons, quiet action, input, textarea, checkbox, link, focus, disabled, error, empty, loading, success and notice, each with values. Error uses text plus underline, never a fill. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Iconography** added: no icon family; 1 px stroke on 16/20/24 px boxes; the permitted text glyphs; no icon-only control; favicon ring exception. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Motion** completed: 120/180/240 ms, `cubic-bezier(.2,0,0,1)`, 300 ms maximum, ≤8 px travel, the 1.2 s progress rule, and the reduced-motion recipe. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Art direction** completed: Ruysch file, licence, measured grade targets, the 1440 whole-plate and 390 source-window crop, the exact radial and linear veil stops, and product-artwork limits. No image or grade change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **The landing page** renamed from "The four surfaces" and completed: element-by-element values, the hidden label, honeypot, error ARIA and confirmation structure. No visual change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Voice** completed: six real before/after pairs with commit provenance, formats for numbers, dates, money and address, and the reserved-word lexicon. No new public claim. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Email** added: invite and ready email specifications, subject lines, body structure, the plain-text and 560 px HTML rules, the brief format and the no-tracking-pixel rule. Not yet built; `emails/` is the landing place. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Video** added: title, caption and end cards, the 1440 and 390 values, caption-plate positions, holds, hard cuts, the silent cut and the 390 test; the `Repo:` pair recorded. No public claim changed. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Product surfaces** and **Interaction** consolidated: the demo row added, density and the one-primary, destructive, focus, hover, toast and no-JS rules stated. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Brand review** updated: a pass names the measured `BRAND.md` blob and both viewports; the lint now fails on a missing required section or an unfinished marker. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Do / Don't** replaced the bare prohibition list with 15 pairs; the absolute prohibitions that have no pair are kept as a short closing list. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Spacing and layout**: the direction and language decision stated — V0.1 is English only, no RTL layout, the font subset follows the page's characters, and the 4 px scale and containers are direction-neutral. This is the written "not applicable" the gap report lists. No visual change. | Designer | verifier, ODL-328 |
| 2026-11-07 | Final read-through after a cold-reader build test: veil and card contrast pairs added (29 total), the 821–1439 crop rule, `center 42%` clarified as x 50 %/y 42 %, three spacing exceptions (6/22/34), empty/loading/notice type roles, email link and ready-field rules, video file/position/ink-height rules, dark-mode N/A and `::selection`/`::marker`/forced-colors. No colour, face or surface change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Voice** pair 5 corrected: the quoted after is now the HEAD sentence ("Give it its own passphrase."); the second-copy clause trimmed in `prototype/REVIEW.md` R1-S6f is named in the Why column. No public sentence added; an unapproved clause is no longer quoted as shipped. | Designer | verifier, ODL-328 |
| 2026-11-07 | **Video**: the posted-not-embedded rule stated — no `<video>`, iframe or player on a public page; the file is uploaded to the post. This is the written "not applicable" the gap report lists. No visual change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **The landing page**: the shipped field padding `8px 2px 11px` named against the 9 px component standard; new work uses 9 px and the 44 px min-height holds either way. No visual change. | Designer | verifier, ODL-328 |
| 2026-11-07 | **The judge path** shipped on the existing tokens: a sixth public surface at `/judge` (one filled primary, one quiet secondary, credentials in mono), two quiet links on the landing page and in its success state, the verify page re-ordered so the command comes before the report, and the README's first screen. No new colour, face or artwork. The access row now reads "a tenant machine"; the demo rows are `docs/CLAIMS.md` v3.4. | Designer | verifier, ODL-329 |
| 2026-11-07 | **Video cards**: the title card gains one 52 px mono address line at the end-card foot (`Odile: https://odile.fyi/judge`) and the end card's Demo address moves from `demo.odile.fyi` to the judge page, so both ends carry one address. The cut is rebuilt with the same command and re-verified (`failures: []`); new bytes and sha256 pinned in `DEMO-SCRIPT.md` §3b, `CUT-REPORT.md` and `HACKATHON-SUBMISSION.md` §2. | Designer | verifier, ODL-329 |
| 2026-11-10 | **Palette**: old paper `#EADFC4`, oxblood `#6E2A2A` as the second ink, placeholder `#5D5244` (the old `#776B5A` measured 3.93:1 on the new paper and was retired), recessed `--panel` `#DDD0AE` for credentials and the report, `--card` and `--paper-light` re-based on the new paper. Every pair re-measured on the composited surface; the four legacy values named for the un-migrated prototype and templates. **Art direction**: the same Ruysch, one contained plate band allowed on `/judge` and `/verify`. No public sentence changed. | Designer | verifier, t_a1235fb0 |
| 2026-11-10 | **Propagation after review**: the role table, component-state focus, landing field and line pairs re-stated from the shipped old-paper values; the plate clamps corrected to the shipped CSS (`clamp(140px,20vw,170px)` / flat 150 px at ≤560 on judge); `--panel` applied to the `/judge` credential panel, the use its row already declared; `docs/brand/REVIEW.md` and `docs/brand/st-odile.html` moved to `#EADFC4`, `#F2E9D4`, `#6E2A2A`. No token value changed; no public sentence changed. | Designer | verifier, t_a1235fb0 |
| 2026-11-08 | **Status surface** recorded on the existing tokens: three typography roles (status lede `1.14rem`/1.5 `--soft`, balanced at 66ch; status figure mono `clamp(2rem,4.5vw,3.1rem)` tabular, one per screen; table label mono caps `.72rem`/`.78rem`), and the container row corrected from 700 px/≤700 to the shipped 760 px frame and 18 px inset at ≤560 (verify.html measures 712 px content; judge keeps 700). No colour, face or artwork change; no public sentence changed. | Designer | verifier, t_cc01a297 |
| 2026-11-08 | **Product surfaces**: the hosted demo's sign-in page (`demo.odile.fyi/login`) is recorded as a product surface — paper, no painting, the 32 px wordmark above one card — and as the one exception to the no-JavaScript rule: it carries a password handler for Hermes's `/auth/password-login` because the endpoint accepts JSON only. It sets no cookie of its own and makes no third-party request; `web/` stays script-free. The demo's empty state uses the existing empty/loading role (17 px/1.55 Cormorant, `--ink`, 60ch) with the two commands in mono. No colour, face or artwork change; no public sentence changed. | Designer | verifier, ODL-390 |
| 2026-11-10 | **The demo door** takes the 2026-11-09 palette: old paper `#EADFC4`, card `#F2E9D4`, oxblood `#6E2A2A` — the page's own tokens, with no door-only values. The steer's measured ground: the old `#F6F0E4` sat ΔE 2.66 from Claude's ivory `#F0EEE6` (the same colour to the eye); old paper is ΔE 11.62 from it, and the old error's hue 44.5° shared the terracotta's 44.2° while the oxblood is 27.1°. The coral the steer named was in the rejected painting variant, not on the shipped page. The composer's `Ask Odile` is re-applied when the vendor shell overwrites it. No public sentence changed. | Designer | verifier, ODL-390 |
| 2026-11-10 | **Typography**: the hash-wrap rule split by length — a short machine value (a fingerprint, an IP, a version, a commit hash) never wraps mid-token; a value longer than its panel wraps inside its own field with `overflow-wrap:anywhere`, is never set below 12 px to fit, and never widens the page. The 96-hex SEV-SNP measurement measures 795 px at the 13.76 px mono against the 674 px `/verify` panel (316 px at 390), so it wraps; the attestation table has done so since ODL-322. No token, face or public sentence changed. | Designer | verifier, ODL-458 |
| 2026-11-10 | **Selection**: the terminal pair recorded — `::selection` inside a terminal is `--term-ink` on `--term` (15.04:1). The page pair (`--paper` on `--ink`) paints `--ink` on `--term` (1.05:1) there, so a copied fingerprint showed no highlight. No token, face or public sentence changed. | Designer | verifier, ODL-458 |
| 2026-11-10 | **Email**: the ready email is built — `templates/emails/ready.txt`, filled by `odilectl/claim.py` and queued once per tenant. It carries the machine URL, the expected measurement from the release pin and one link to the first-visit guide; the IPv4/host/release/setup-token block and the four-step sentence are gone, because the strict bar removes the terminal, the key and the passphrase from the user's path. The one-action rule now says the machine URL is a printed value, not a second action; the From row on both email tables is the runbook's transactional sender `invite@mail.odile.fyi`; the "not built, no `emails/` directory" status is corrected. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-459 |
| 2026-11-10 | **Email and the row cut**: the ready email's one action is the machine's first-visit URL, which carries the single-use setup token; the token travels only in that URL, and the guide link is the one navigation link (the earlier 2026-11-10 ready-email row is superseded on the link point). The never-carries rule is scoped to the body; the attached recovery file is its own surface (its re-cut is a follow-up card). The claim and ceremony pages are re-cut to the decided v3.9 rows (claim A8; ceremony A2/A3/A4 and "the verify page shows PASS or FAIL"). A10 is held from the public pages until ODL-217 proves the grant, so the trust-moment rule no longer promises the grant and ODL-474 returns it. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-459 |
| 2026-11-11 | **Product surfaces**: the `/verify` plate band is the demo's — `/judge` and the demo's `/verify` carry it; a tenant's `/verify` is paper only. The tenant page is served by the machine's first-visit process, which has no static route for the painting, and the machine's own report page is a document before it is a room; the 120 px band would also push the access report further below the 390 fold. Measured sizes unchanged where the band renders. `docs/brand/REVIEW.md`'s art test is scoped to match. No palette, face or public sentence changed. | Designer | verifier, ODL-473 |
| 2026-11-11 | **Claim and ceremony**: the 4 px scale applied — section gap 48, paragraph 16, form gap 16, notice 24 with a 16 px inset, foot 32/16, section 32/24 at ≤560; the error message is 8 px under its field (form gap 16 offset by −8); the closed-link and claimed pages' confirmation line is the sheet's italic 1.22 rem role at weight 400. The header carries the wordmark alone: the duplicate `← odile.fyi` link (same destination) is removed from both pages. **Component states** gains the primary button's width row: 340 px at ≥561 on the claim form, full width at ≤560 — the landing's block at the product page's inset breakpoint, because 100 % above 560 would be a 672 px bar and the 820 px breakpoint belongs to the marketing wash. (Round 2 corrects the row from ≥821/≤820, which the page never implemented.) `/verify` and the first-visit page keep their copy of the shell — 24 px wordmark, `1.34rem`/600 h2 — because both are embedded byte for byte in the signed installer (`VERIFY_PAGE_SHA256`, `FIRST_VISIT_PAGE_SHA256`), and a change there needs `embed_verify.py`/`embed_first_visit.py`, a re-sign and a release re-cut. That shell scale stays the S1b debt ODL-243 recorded, now named with its blocking step. No palette, face or public sentence changed. | Designer | verifier, t_d1216f0c |
| 2026-11-11 | **Voice**: the roadmap page's status sentence is recorded as a composed status line — computed facts joined by connectives, exempt from the one-idea-per-sentence rule like a table row. The line is computed, never edited, and the page is unlisted. No palette, face or public sentence changed. | Designer | verifier, ODL-494 |
| 2026-11-11 | **The embedded shell** (S1b): `/verify` and the first-visit page take the sheet's shell — the 32 px wordmark (was 24 px), the h2 role `clamp(1.9rem,3vw,2.6rem)`/500/−.02em (was `1.34rem`/600), and the claim page's 4 px pass (section 48/24, section 32/24 at ≤560, paragraph 16, foot 32/16, report card 24, table cells 12/16, `pre` 16, gaps 24). `.caption` and `.state` take the 9 px/.20em micro-label, not the `.72rem`/.12em mono table label. On the first-visit done and reset-done pages the one filled control is the recovery download (ink fill, `--paper` label, .28em); `Open your workspace` is quiet, and the one-time warning sits above the download. Both pages are embedded byte for byte, so the act is a release: installer re-signed (`4aee80c5…`, 554,867 bytes), `release/` re-cut as `2026.11.11-8`. S1b stays open on the /faq shell pages (claim, ceremony, /faq, /privacy, /terms) — 24 px wordmark, `1.34rem`/600 h2; the /judge wordmark item (24 px; its h2 was the judge's own `1.45rem`/500 role) is retired with the page at `cd35286` (ODL-901) and the `/abuse` item is retired with its page at `242fca8` (ODL-903); /roadmap took the sheet in ODL-494. No palette, face or public sentence changed. | Designer | verifier, t_12e0c690 |
| 2026-11-12 | **The sealed boot reaches the sheet.** **The name**'s first rule moves its custody line from "the owner holds the key" to "the owner holds the only sign-in", and the "One key" bullet becomes **"The seal is the key"**: *key* is the boot key in the measured command line — a public key with no private half (A2) — and the seal it belongs to (A5); the owner's credential is the sign-in (A1); the way back is the recovery code and the recovery file (A9). The lexicon carries the same model — the `key` row re-cut, `passphrase / unlock` retired, `recovery code` and `recovery file` added; `password` stays the single Webapp gate. The invite email's three body rows quote the decided §1 and §3 rows, and its "what happens next" strip drops the 20-minute ceremony; the brief's headline rule is `It ran when the machine came back up.`; the Email status line and the invite's provenance no longer say the copy is the prototype's mock. The trust-moment rule (§Spacing and layout) and its Do/Don't pair read "no one at Odile holds the disk key, the seal is the key, there is no reboot wait". **Also re-cut in the same change:** `docs/brand/ST-ODILE.md` §1, §3, §4, §5, §11, §12 and §13 (§5's "the first boot is the owner's" becomes "the first run is the owner's"; the owner checks the report and sets the sign-in, not the installer; §12's landing row now names ODL-462 as the lede's re-cut), and the six voice pairs are labelled as pre-sealed-boot transcriptions — pair 1 re-quoted at HEAD, pair 5 quoted at its trim commit `932a008` (= HEAD), and pairs 2, 3, 5 and 6's Whys corrected to the sealed-boot facts; the re-quote at the post-landing HEAD is `t_96bdaf09`, gated on ODL-462 and t_13cacab8. One line in `docs/craft/designer.md` (principle 7) named the same stale trust facts and moved with them. Every replacement is a decided row in `docs/product/CLAIMS-RECUT-STRICT.md`: §2 A1/A2/A4/A5/A9/A11, §3, §1's machine row ("A machine is reserved for you…") and §4.1's "no user key, no operator key"; the deck is v3.8a, and **ODL-462** lands those rows in `docs/CLAIMS.md` and the public pages. The prototype and the specimen still rendered the v3.4 ceremony — the key paste, the host-key modal, the "minute thirty" kicker and the claim screen's "No key yet." — and t_13cacab8 re-cut them (merged `94ee0477`; the one-root cut of 2026-11-14, `24ee323`, then left `prototype/` out of the public tree — see the 2026-11-15 row). No palette, face, artwork or surface rule changed; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_a6caad4c |
| 2026-11-13 | **Product surfaces**: the read-only first-visit preview (`odile.fyi/first-visit-preview`) is recorded — paper, no painting, one disabled primary with its reason within 8 px; the hosted demo sign-in gains one quiet navigation link to it. The demo workspace's titlebar carries one quiet `Verify this machine` link to `https://demo.odile.fyi/verify` — the demo's own page, same host, one hop (re-cut 2026-11-16, ODL-564): 44 px, ink on the vendor shell, left of the app controls; at ≤560 px the visible label is `Verify` and the anchor keeps the full aria-label, and the vendor tab's max-width yields the room so the title never passes under the link. The demo Webapp takes the page palette from the existing tokens — `--paper`, `--card`, `--panel`, `--ink`, `--soft`, `--line` and oxblood as the destructive ink; its primary is ink, its sans role is the embedded Cormorant subset, and its machine face stays the vendor mono stack. No new colour, face or public sentence. | Designer | verifier, ODL-500 |
| 2026-11-13 | **The status page leaves the legacy list.** ODL-467 publishes `templates/status.html` at `odile.fyi/status` with the page palette — `--paper` `#EADFC4` and `--card` `#F2E9D4`, measured `rgb(234,223,196)` at 390 and 1440 — and the report's row labels take the sheet's table-label role (`.78rem`, 600, `.12em`, uppercase). §Legacy surfaces now names two surfaces (the prototype and the demo template), and the two v0 paper tokens say "prototype and demo template only". The page's lede, meta description and Terms' Availability row carry the deck's v3.9a status and reliability sentences verbatim; those two `docs/CLAIMS.md` §1 rows moved with this card (change log v3.9a). No new colour, face or artwork. | Designer | verifier, ODL-467 |
| 2026-11-13 | **The demo sign-in is the front door.** `demo.odile.fyi/login` is re-cut from one card to a page: the 32 px wordmark, the h1 role for `The demo machine`, the landing line (`Your own computer, with an agent inside it.`), Savio's boundary sentence in the notice position with its 2 px oxblood rule, one filled **Sign in**, and one quiet `Check the boot report →` link to the same host's `/verify`. The card, the first-visit-preview link and the Hermes version credit are removed. The error line's slot under the button is reserved for one line — the longest shipped message at 390 and 1440 — so the action does not move when it appears. No painting: the judge page one click earlier carries the plate, and the door repeats none of it. No new colour, face or public sentence: the landing line is §1 *The machine*, Savio's sentence is § *The demo machine*. | Designer | verifier, t_330cea5c |
| 2026-11-13 | **The demo sign-in carries the plate.** Savio's order of 2026-11-13 (*"Add an artwork on the page."*) supersedes the earlier 2026-11-13 front-door row's "No painting: the judge page one click earlier carries the plate". `demo.odile.fyi/login` gains one contained plate band — the same Ruysch, `center 50%`, 84 px at 320, 120 px at 390 and 140 px at 1440 — between the landing line and the boundary note, in the judge page's reading order (wordmark, h1, line, plate, boundary note, one action). The band is **inlined** as a `data:image/webp` URI, the same 96,726-byte file, not a re-cut, because the demo host serves the page from one file and has no static route for the painting; the page measures 167,426 bytes. The page's colour balance moves — a dark warm block takes 120 px of the column's 611 px height at 390 — while the paper field, the tokens and every text pair are unchanged (ink 13.33:1, soft 7.55:1, oxblood 7.82:1 on paper, measured at 390 and 1440). No new colour, face or public sentence: the landing line is §1 *The machine*, Savio's sentence is § *The demo machine*. | Designer | verifier, t_9896a577 |
| 2026-11-13 | **The website icon.** Savio: "use the attached image as the Odile website icon." The ring is retired as the favicon; every page under `web/` carries `favicon.ico`, `icon-32.png` and an opaque-paper `apple-touch-icon.png`, served first-party with an immutable cache, with `icon-192.png` and `icon-512.png` in the set. The mark is Saint Ottilia's head from Lucas Cranach the Elder, *Saints Christina and Ottilia* (Katharinenaltar, Dresden), 1506 — public domain, Wikimedia Commons; `web/icon-source.txt` records the reproduction's URL, its sha256 and the crop box, and `web/icon-source-supplied.jpg` keeps Savio's 480×480 attachment byte-identical. **One rendition, every size.** Savio, 2026-11-13: "Why create the 16 px sign? Simply shrinking seems to keep branding more consistent and easier to maintain, rather than spinning up a weirdly different looking sign. I personally think simply shrinking looks fine." The 16 px sign and the four-ink cut are both retired: the crop is warm-graded once at 512 px and downsampled with LANCZOS to 16/32/48/180/192/512, so the ICO's three entries are the same master and the 16 px entry is the 512 px render at 16 (a test asserts it). The grade is measured on the master — saturation 0.34, hue 41°, R−B 12/29/56 across the luminance bands — and so is the 16 px read: face 172 luminance against 59 in the corners, skin R−B 64, no eye-band cell below 140, the eyes a shadow about 20 levels under the cheek. The four-ink cut had given up the skin hue the face needs at 16 px and read as a skull; the warm grade keeps it. §Name and mark, §Iconography and §Art direction name the one exception: a painted saint in browser chrome, never on a page. `/verify` and the first-visit page are re-embedded, the installer is re-signed (`ef559548…`) and the release re-cut (`2026.11.13-6`, manifest `881bc481…`; the icon-only rebuild moves no embedded page blob). The cut is `-6`, not `-5`: `main` re-signed the `-4` pair after the three live addresses left the tree, and ODL-514 took and deployed `2026.11.13-5`. **Also re-cut in the same change:** `docs/brand/ST-ODILE.md` (intro, §9, §10, §12, §13), `docs/brand/st-odile.html` (the story paragraph and the colophon icon row) and `docs/brand/REVIEW.md` (the art test's icon bullet) — the retired no-saint rule, the one-painting line, the ring-as-mark bullet and the two-rendition sentence now mirror this sheet. `docs/brand/GAP-2026-11-07.md` and `docs/brand/REVIEW-demo-entry.md` are dated records and keep the ring where they quote it. No public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-504 |
| 2026-11-14 | **Voice, the lexicon**: *NEAR AI key* is recorded — the machine's one inference credential, one per user, written at install and read by the agent, named in full on first use. It is the term `docs/CLAIMS.md` v3.9c and `web/privacy.html` already carry as the meter's replacement (ODL-205, card t_7f339817), so the sheet names the shipped word instead of leaving it outside the reserved table. The `token` row drops the retired *metering token*. No palette, face, artwork or public sentence changed. | Designer | verifier, t_7f339817 |
| 2026-11-14 | **Typography re-cut into roles.** Cormorant Garamond is the **display face** — wordmark, h1/h2/h3 and the demo sign-in's h1 — and never sets a sentence at reading size. Public prose moves to the platform's **text serif** (Iowan Old Style / Palatino Linotype / Georgia / DejaVu Serif) at 18 px / 400 / 1.6; notes 16 px; the landing description stays 36ch, product prose 60–72ch. The Webapp's `--dt-font-sans` resolves to the bundle's own UI sans stack (OpenDyslexic first, then the platform sans) at the vendor's sizes, with chat prose 16 px / 1.6 and a 60–72ch measure; `p.wordmark` and the h1/h2/h3 heading selector are the only Cormorant left in the chrome. No new colour, no new image, no public sentence: this supersedes the type clause of ODL-503 (t_0127daed) and the type decision of t_dc4559ee. | Designer | verifier, t_99262fa2 |
| 2026-11-14 | **The website icon reaches the machine's own surfaces.** Savio, 2026-11-13: "Could the favicon also apply on the Hermes agent web interface page after logging in (e.g. https://demo.odile.fyi/ logged in)? Currently it shows the Hermes favicon." The five reviewed files now travel inside the signed installer; the machine writes them to its own icon root and its page server answers the five site paths — `/favicon.ico`, `/icon-32.png`, `/icon-192.png`, `/icon-512.png`, `/apple-touch-icon.png` — with the reviewed types and the immutable cache, HEAD with no body and a missing file a 404, so a tenant's `/verify` and first-visit page carry the tab first-party. The Webapp's tab is Odile's too: the installer copies `odile-favicon.ico` and `odile-apple-touch-icon.png` into the bundle root and points the shell's three tab links (`rel=icon`, `rel=apple-touch-icon`, `rel=shortcut icon`) at them, strip-then-write the way the brand script is written, so a rebuild is repaired on the next run and a second run changes nothing; the re-assert helper a rebuild triggers (`deploy/image/odile-webapp-brand.py`) carries the same three links, so an update puts the tab back with the name. The vendor's `apple-touch-icon.png` stays in the bundle as a vendor file; the About hero's "Powered by Hermes" is the remaining vendor credit, and the gateway's server-rendered `GET /login` is the one surface that still shows the vendor's, because v0.23.0 exposes no seam for it. The demo host's own sign-in page drops the retired ring's `data:` favicon for the same three links, and its Caddy block carries the five exact icon routes, so `/login`, `/verify` and the Webapp are Odile's tab on the machine a judge sees. §Name and mark's Files and Use bullets record both, `docs/runbooks/install.md`'s What is not themed is re-cut to that one screen, and `docs/brand/ST-ODILE.md` §12's browser-chrome row names the tenant path and the Webapp tab. No new colour, face or artwork; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-505 |
| 2026-11-15 | **The `/judge` surface retires with its page; `/abuse` retires with its page.** ODL-901 (`cd35286`, merged `83eefd2`) deleted `web/judge.html` (`d00cb727…`) and `app.py` answers `/judge` with a 301 to `https://demo.odile.fyi/login`; ODL-903 (`242fca8`, merged `91aa597`) deleted `web/abuse.html` and answers `/abuse` with a 301 to `/terms`. The sheet no longer gives either one a live surface: §Product surfaces drops `judge` from the paper-field list and from the surface row (the row keeps the demo's `/verify` band and drops the judge's one filled primary and quiet secondary, which the hosted sign-in row already carries), §Art direction keeps only the demo's `/verify` (`clamp(120px,18vw,180px)`, 180 × 712 px at 1440 / 120 × 354 px at 390, `center 70%`) and the hosted sign-in (`clamp(120px,14vw,140px)`, 140 × 520 px at 1440 / 120 × 354 px at 390, `center 50%`, inlined) in the plate-band rule and its measured sizes, §Containers drops the judge page's 700 px column, and §Do/Don't's one-painting row names the two surviving bands. The 2026-11-11 S1b note keeps claim, ceremony, `/faq`, `/privacy` and `/terms` open and marks the `/judge` wordmark (ODL-901) and `/abuse` (ODL-903) items retired. **Also re-cut in the same change on the HQ operating record** (local-only, `.git/info/exclude`): `docs/brand/REVIEW.md`'s art test and `docs/brand/ST-ODILE.md` §9 now name the two bands. The canonical judge entry is `https://demo.odile.fyi/login`; no new brand copy prints `/judge`, and the 301 is kept for the posted cut's two printed cards (§Video's `Odile:` and `Demo:` address lines) and the pinned quote. No palette, typeface, artwork or public sentence changed (`docs/CLAIMS.md` v3.9f already names the 301). | Designer | verifier, t_2f1f9d46 |
| 2026-11-15 | **The demo sign-in page's tab is first-party from its own root.** `demo.odile.fyi/login` carries the three `rel=icon` links and the credit comment beside them (the credit line is byte-identical to the one on the eleven `web/` pages), and the three committed `web/` renditions — `favicon.ico`, `icon-32.png`, `apple-touch-icon.png` — sit beside the page in `/srv/odile-demo`; the demo block's one `@tabicons` static handle answers those three paths from that root with `image/x-icon` / `image/png` and the one-year immutable cache, so the demo's tab does not depend on the first-visit service. `/icon-192.png` and `/icon-512.png` stay the page server's for the Webapp shell. §Name and mark's Files bullet is scoped to match. The sign-in page's body, palette, type and copy are unchanged; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_6b25f6e5 |
| 2026-11-15 | **Voice, the pairs re-quoted at HEAD.** The six pairs become five, each After quoted from the file that renders it at HEAD: pair 1 the landing lede (`web/index.html`, `d2938b3`, deck v3.9d); pair 2 the claim page's browser rule (`web/claim.html`, §3), replacing the retired host-key modal; pair 3 the FAQ's reboot answer (`web/faq.html`, A11), replacing the retired brief headline; pair 4 the ceremony page's passphrase rule (`web/ceremony.html`, A4), replacing the retired claim screen's key-leak sentence; pair 5 the claim lede (`web/claim.html`, v3.9), replacing the retired "minute thirty" kicker. The old pair 4 (the demo's "99.0% target · 30-day") is dropped: the line left the tree with the prototype, `/status` publishes a computed uptime from heartbeats instead, and the target is the §1 reliability row. The vintage note is replaced by the landed provenance — ODL-462 pre-flip `3355f2c` and t_13cacab8's re-cut (`84a4fa9`, merged pre-flip `94ee0477`), which retired the four v3.4 items — and by the one-root cut `24ee323` (2026-11-14), which carries each of the four After strings in pairs 2–5; pair 1's sentence arrived later, at `d2938b3`. **Also re-cut:** the overflow state names the 249-character email that scrolls inside its field and the 248-character confirmation address that wraps in its line, not "a long key"; the invite's provenance says the prototype's mock left the tree; `docs/brand/ST-ODILE.md` §12's landing and prototype rows name the landed sentences and the one-root cut (HQ-only, outside this commit). No palette, face, artwork or surface rule changed; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_96bdaf09 |
| 2026-11-16 | **Product surfaces**: the demo workspace's `Verify this machine` link is the demo's own page on the demo's own host — `https://demo.odile.fyi/verify` — so a judge reaches the report in one hop and HQ's host never appears in the address bar. The 2026-11-13 product-surfaces row is re-cut to that target; the link's 44 px box, its ≤560 visible label `Verify` with the full aria-label, ink on the vendor shell and the tenant's relative `/verify` are unchanged. Both chrome copies (`deploy/demo-host/webapp-chrome.js`, `deploy/image/webapp-chrome.js`, byte-identical, sha256 `f73b90d2…`, 26,836 B) carry the constant once, and the comment above it names the demo's own page. On the demo host the installed script and the bundle's `odile-demo-chrome.js` are the same bytes, and `GET /odile-demo-chrome.js` with a judge session serves that constant. Measured in a browser at 1440×900 and 390×844: `href` `https://demo.odile.fyi/verify`, box 188 × 44 px at x 1184 and 55 × 44 px at x 267, ink `rgb(28,24,19)` on paper `rgb(234,223,196)` 13.33:1, the 2 px ink focus ring at 3 px offset, `scrollWidth == clientWidth` at both widths, and one hop to the page (200, 43,159 B, sha256 `3cdd7427…`, one `<!--demo-check-->` pair). `deploy/demo-host/deploy_demo_icons.py` uploads the chrome — the re-assert helper's source — and reads the served script, so the link the browser runs is measured, not assumed. No palette, face, artwork or surface rule changed; no public sentence in `docs/CLAIMS.md` changed (v3.10e already records the 302). | Designer | verifier, ODL-564 |
| 2026-11-18 | **Email, the alpha.0 account set.** §Email is re-cut to the three templates A2 sends: `invite.txt` (Savio's personal invitation on the bench; the transactional sender from A7), `confirm.txt` (the address confirmation, naming the configured account host), and `ready.txt` (now the machine URL, the report URL, the measurement, the first-visit link, the reset page and the guide). The v5 footer `Founding alpha · 10 machines · $49/month` and "Claiming takes 3 minutes" leave; the footer is `Private alpha · Odile pays for the machine and the inference · no price`, and the no-desk sentence says alpha.0 has no support desk with a person on it. The templates name the machine's sign-in only; the which-password pair is carried by the register page's PR/FAQ §3 sentence and the account page's one line, and the ready email's `Set your sign-in` is their reduction (`docs/product/DECISION-password-reset.md` §3.5). Each template's privacy, security and reliability sentences are mapped to their `docs/CLAIMS.md` rows in the section. `tools/brand_lint.py` scans `templates/emails/*.txt`, so the rule the section states is the gate it runs. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-581 |
| 2026-11-18 | **The `/verify` plate band names its surface.** The band the sheet called "the demo's `/verify`" is HQ's demo-role page — `web/verify-public.html`, which answers `demo.odile.fyi/verify` only when the name falls back to HQ — and it keeps that band unchanged (`clamp(120px,18vw,180px)`, 180 × 712 px at 1440 / 120 × 354 px at 390, `center 70%`). A machine's `/verify` is paper only on every machine, a tenant's and the demo tenant's alike: the page is `verify/verify.py` + `templates/verify.html` under `odile-verify.service` on loopback (t_4fcd465f), whose server carries no static route for the painting, and its rows are a document before they are a room. Measured on the live demo tenant 2026-11-18: `demo.odile.fyi/verify` 200, 43,159 B, 0 `<img>`; the demo block's `/verify` proxies 8098, the machine's page. The hosted demo sign-in keeps its inline band (140 × 520 px at 1440 / 120 × 354 px at 390) unchanged. §Product surfaces, the surface table and §Do/Don't's one-painting row are re-cut to match, and `docs/brand/REVIEW.md`'s art test names the same surfaces (HQ-only). No palette, face or public sentence changed. | Designer | verifier, t_4fcd465f |
| 2026-11-19 | **Two live scope sentences name alpha.0.** The dark-mode sentence in §Accessibility tokens and the direction-and-language sentence in §Spacing and layout now name alpha.0, the current release; the decisions are unchanged, and the dated 2026-11-07 row keeps the number it recorded. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-918 |
| 2026-11-19 | **Legacy surfaces: the prototype retires from the list.** The one-root cut of 2026-11-14 (`24ee323`) left `prototype/` out of the tree, so `git ls-tree HEAD prototype` is empty and no commit reachable from `main` carries `prototype/userflow.html`: the prototype is a record in this sheet, not a file a builder can open. §Legacy surfaces now names one surface — the demo template (`demo/local/template.html`) — and the prototype is named as gone rather than un-migrated; the three Use cells that said "prototype and demo template only" now say "demo template only", as `--error-v0` already did. The table keeps its four rows, so `tools/brand_lint.py` still reports 4 legacy-only and stays green; the lint's `prototype/*.html` glob and the comments that name it a carrier are unchanged, and the glob matches nothing at HEAD. A first cut of this row said "read it at that commit"; `24ee323` is a root commit and does not carry the file, so the pointer is dropped. This corrects the 2026-11-13 status row's "now names two surfaces" and agrees with `docs/brand/ST-ODILE.md` §12's prototype row, which already calls the surface a record. No palette, typeface or artwork re-value; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_41439551 |
| 2026-11-19 | **Email, the §Email nits from ODL-581's brand pass.** The subject rule is reworded to the rule the three-row table actually keeps — a plain name for the message, a phrase or one sentence, never a headline, a colon-and-preamble, an emoji, an exclamation or "Newsletter #3", and it need not be the body's first sentence. The ready email's guide line moves from `Open the first-visit guide: {{GUIDE}}` to `The first-visit guide is at {{GUIDE}}`: a named address in a sentence, not a second imperative, leaving `Set your sign-in` as the ready email's only imperative URL. The invitation's "When your machine is ready, we email you its address" is named in the non-claim paragraph as a flow step — the notice the ready email fulfils — so every sentence in the three templates has a row or a named place. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-912 |
| 2026-11-20 | **The grant sentence returns.** ODL-217 proved the grant and ODL-474 landed the A10 row, so the trust-moment rule no longer holds the support grant back: §Spacing and layout and the Do/Don't pair now say the grant is the page's own row — a tenant's `/verify` (`verify/verify.py` + `templates/verify.html`) names a live grant by its id, expiry, reason and key fingerprint in its `support access` row, read from `odile-support status`, instead of showing a bare FAIL, and a machine with no grant renders `no grant`. The page's tenant block also carries the published scoped row `No one at Odile can log in unless you grant it.` (`docs/CLAIMS.md` §1 *Access*), so the sentence above the rows and the row that proves it agree. No palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed (the A10 row shipped with ODL-474). | Designer | verifier, t_e23f3288 |
| 2026-11-20 | **Component states: the skip link is a component, not a rule copied out of a commit.** §Accessibility tokens' Keyboard row asked for a skip link, but the sheet gave no values, so the carriers drifted: at this cut `web/roadmap.html` shipped `.20em` mono and revealed on `:focus`, its ring supplied only by the page's generic `a:focus-visible` rule, while t_eaa22faa's four page files at `1856358` — `web/first-visit.html`, `web/verify.html`/`web/verify-public.html` and `templates/verify.html` — ship `--text`, `:focus-visible` and the ring in the skip-link rule itself. The new row group pins the shipped rule (off screen at `left:-9999px; top:0` and first focusable; 24 px inset, 18 px at ≤560; `top:12px`; `z-index:10`; 44 px high at 12/16 padding; `--ink` fill; `--paper` label at 10 px caps / 600 / `.20em` / 1.2 in the text face; 2 px `--ink` ring at 3 px) and the three decisions the carriers were guessing: `:focus-visible` never `:focus`, no positive `tabindex`, never a second primary action. Measured on those four carriers at 1440, 390 and 320: 170.7 × 44 at (24, 12) and (18, 12), no horizontal overflow; the 390 bar covers the wordmark and `elementFromPoint` returns the link itself, recorded as accepted. The roadmap copy was still mono and `:focus`-revealed at that cut; t_2281fb61 has since re-cut it (merge `a08ec1f`) to `:focus-visible` with the ring in its own rule, keeping its page-local `ui-monospace` label, which the new row names as the one exception. No palette, face, artwork or public sentence changed. | Designer | verifier, t_36a2ae5a |
| 2026-11-22 | **Email, the brief is built and its late sentence is the dispatch verdict.** `templates/brief.txt` is the brief's message frame, filled and sent from the tenant by `scripts/send_brief.py` (the tenant wiring is ODL-469), so §Email's status names it as built and `tools/brand_lint.py` scans it with the account templates. §Brief email's footer names the fourth footer line — `Brief emails go out through our own mail server at mail.odile.fyi; it carries the message, never your disk.` (§4.10) — and the retired `It ran when the machine came back up.` is replaced by the one sentence a `late` or `catch_up` dispatch carries, naming the local time and the delay (`This one ran at 07:14 — 14 minutes after its 07:00 slot.`), with none on an on-time brief: the sealed machine has no unlock step, and the dispatch record is the only source of lateness. The first line is the run's own greeting — morning before 12:00, afternoon from 12:00, evening from 18:00 in the owner's zone — so a 15:02 catch-up cannot open with "Good morning."; §Email's one-action rule names the brief's machine link. The greeting rule is the sheet's; the surface follows it on this card's next head. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed (§4.10 is unchanged). | Designer | verifier, ODL-235 |
| 2026-11-22 | **Email, the copy map after B-once.** B-once (Savio, 20 November 2026) and the one recovery code (`docs/product/DECISION-one-recovery-code.md` §4) retire the pair the map quoted, so the sheet is re-pointed — and the invitation's template re-cut with it, while the ready template's cut is ODL-925's: the sign-in chosen at first visit, the operator having never seen it, the after-PASS gate, the claim page's set-the-sign-in step, the machine-stored hash with no account at HQ and the machine-only reset that said HQ never resets it. The invitation's sign-in paragraph becomes D-1 and D-3 (one password; no key held), its "Nothing to install." cell cites D-18, and `templates/emails/invite.txt` carries the same sentences (D-1's first two, D-3's first). The ready email loses the `{{FIRST_VISIT}}` action line and its single-use setup token: the action names the tokenless `{{URL}}/first-visit` and the password chosen at registration (D-15, D-18), the after-PASS line becomes D-7's reduction (`Check the report before you sign in; it says PASS or FAIL.`), "That password opens your machine too." is D-10's, and the reset line is D-4, D-6 and D-19's. §Email's one-action rule, the template table, the ready prose and the guide's four steps name the tokenless page and "sign in", not "set the sign-in"; the map's held-clause rule is unchanged. The §Ready block equals ODL-925's shipped `templates/emails/ready.txt` at `459daf4` byte for byte — the duplicated PASS/FAIL lead-in is dropped from the quote and its map cell with it, D-7 staying cited by the check line below `Sign in`. No palette, face or artwork change; no public sentence in `docs/CLAIMS.md` changed (the rows are v3.11's). | Designer | verifier, ODL-928 |
| 2026-11-23 | **Typography: the section title has two roles, one for each shell.** The sheet's single h2 row described only the report pages, and another rule shipped on the paper pages. Measured on the tree render at 1440×900 and 390×844: claim, ceremony, faq, privacy, terms, register, forgot and account compute h2 21.44 px / 600 / 1.2 / `letter-spacing: normal` (3, 3, 7, 8, 7, 0, 0 and 1 sections — register and forgot carry the rule and render none), while /verify, /verify-public and /roadmap compute 41.6 px / 500 / −0.832 px at 1440 and 30.4 px / 500 / −0.608 px at 390; `/status` and the verify page template carry the same display rule. At this cut eight files under `web/` carry the 1.34 rem/600 rule — ODL-578 added `forgot.html`'s bare `h2` and `account.html`'s scoped `.account h2`, and merged at `8eb1ceb` — and the `/signin` shell in `app.py` declares the same h2 for the form page it renders. No page overflows at either width (`scrollWidth == clientWidth`), and the document pages are identical at both. The three pages built after the 2026-11-11 S1b note — register and account (11-22) and forgot (11-23) — chose the small role again, so S1b's plan to migrate the /faq shell pages up is resolved the other way: the `1.34rem`/600 role is the sheet's document section title, the report pages keep the display role, and that is the only shell the byte-for-byte embedded verify page can carry without a release. The two rows and the *Two section-title roles* rule are the sheet; `tools/brand_lint.py` now fails on a page that pairs a 24 px wordmark with the display h2 (or a 32 px wordmark with the document h2), on an h2 between 1.2 rem and the document size in rem or in px, on a `.brand` rule whatever its parent selector, and on a page that mixes the two roles. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_7f1fb414 |
| 2026-11-23 | **Name and mark: the product header wordmark is 24 px, and the page minimum follows it.** `.brand` computes 24 px in Cormorant 500 / −.03em on claim, ceremony, faq, privacy, terms, register, forgot and account, and 32 px on /verify, /verify-public, /roadmap, /status, first-visit and first-visit-preview (2 rem; the verify page template likewise). `/status` was the one page that mixed the two — a 24 px wordmark over the display h2 — and it takes 2 rem in this change, so the pairing holds on every page the lint reads. Clear space at 24 px is 12 px, and the shipped pages hold it, measured from the wordmark's box to the h1's box: 12.0 px at 390 and 20.0 px at 1440 on claim, ceremony, register and forgot, 21.7 / 31.7 px on privacy, faq and terms, and 24.0 px at both widths on account. At 32 px the floor is 16 px, and two report pages were under it: `/roadmap` and `/status` cleared 12.0 / 20.0 px, so their ≤560 header margin rises from 24 to 32 px — the sheet's 4 px scale, not the 28 px a probe proposed first, which `tests/test_status.py`'s spacing check rejects — and both now clear 20.0 px at 390, 320 and 1440 (`scrollWidth == clientWidth`); `/verify` and `/verify-public` clear 26.3 / 34.3 px, and the first-visit pages 16.6 and 37.6 px. The tenant `/verify` page (`templates/verify.html`) cleared 12.0 px at ≤560 at this cut — the one exception, 4 px under the floor, because closing it moved bytes embedded in the signed installer; t_fc412bd9's `2026.11.23-5` cut raises that ≤560 margin from 24 to 32 px and re-embeds the page, so it now clears 20.0 px at 390, 320 and 1440. The 32 px figure stays where the wordmark is the demo door's and the report shell's size; it stops being the page minimum, and the video card's 27.6 px rendition stops being an exception because 24 px is now the floor. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_7f1fb414 |
| 2026-11-23 | **Typography: the password fields stop being tracked.** `input[type=password]{letter-spacing:.02em}` shipped on web/register.html, and on web/forgot.html and web/account.html at ODL-578's head (2c266a6). At 16.8 px it computes 0.336 px at 390 and 1440 — under one device pixel, invisible as a mask aid, and a positive tracking on lowercase that this sheet forbids. The declaration leaves web/register.html at this cut and the fields compute `letter-spacing: normal`, matching `/signin`, which never tracked; web/forgot.html and web/account.html lost it in ODL-578 (t_296182c8), which merged at `8eb1ceb`, so all four password fields agree. The tracking rule gains its second sentence — the document h2 and every form field are untracked — and the lint now fails on any `letter-spacing` inside an `input`, `textarea` or `select` rule. No palette, face, artwork or public sentence changed. | Designer | verifier, t_7f1fb414 |
| 2026-11-23 | **Component states: the form-level error is a page, not a string.** ODL-925's first-visit service answered its rate limit and its refused write as `text/plain` bodies — measured at 390×844 as a 47-byte page with an empty title, no `<h1>`, no link, a UA-white canvas and `rgb(0,0,0)` Times New Roman, which §Interaction's own rule and the palette both forbid. Both branches now re-render the state's own form (the sign-in, the classic setup, the reset, the recovery page) with one `.94rem` italic `--error` line, `role="alert"`, `id="notice"`, 16 px under the last field and directly above the action, and the same one action, so the retry is the same button; the field's `#error` and its `aria-describedby` stay the field's own. The new row pins those values and the two prohibitions — never a bare body, never two alerts on one state. Measured on the running service: the sign-in 429 and the refused write (500) at 390×844 and 1440×900, the recovery and reset 429s at 390×844 — each 1 `<h1>`, 1 form, 1 alert, no horizontal overflow, the notice 7.82:1 on paper. No palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed (the notice sentences are state copy, not claims). | Designer | verifier, ODL-925 |
| 2026-11-23 | **Email, the B-once pointers resolve as the card lands.** ODL-925 publishes D-1's app-layer clause (`docs/CLAIMS.md` v3.11a) and is the cut that makes `odilectl/claim.py` fill the ready email, so the four §Email pointers that could only be written in the future tense are re-cut: the ready prose drops the "once ODL-925 lands" parenthetical for the present tense, the map intro and the D-1 cell name the app-layer clause as published with ODL-925 and still off the two templates, and the D-3 cell's "held until ODL-925" becomes "held, §1a". The §Ready and §Invitation blocks are unchanged and still equal their templates byte for byte. No palette, typeface or artwork change; no sentence on a surface changed — the D-1 row moved in `docs/CLAIMS.md` v3.11a, which this card's cut records. | Designer | verifier, ODL-925 |
| 2026-11-23 | **Name and mark: the tenant `/verify` page joins the clear-space floor.** t_7f1fb414 left one measured exception: `templates/verify.html`'s header carries the wordmark alone, and its ≤560 margin of 24 px put the 32 px mark's box 12.0 px above the h1 — 4 px under the sheet's 16 px floor. t_fc412bd9 raises that rule to 32 px, the sheet's 4 px scale (28 was off-scale), and `installer/embed_verify.py` re-pinned the page inside the signed installer; the release re-cut is `2026.11.23-5` (installer `580f2ad3…`, 1,576,209 bytes), over ODL-929's `2026.11.23-4` cut, whose page — carrying this one CSS line — the installer re-embeds. Measured from the wordmark's box to the h1's box at device_scale_factor 1: 20.0 px at 390, 320 and 1440 with `scrollWidth == clientWidth`, from both the checkout template and the page `verify/verify.py` renders. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_fc412bd9 |
| 2026-11-23 | **Typography: the console joins the document shell, and the document table gets its column-label row.** ODL-582's console (`web/admin.html`) is the document shell — measured at 1440×900 and 390×844, `.brand` computes 24 px / 500 / −0.72 px and the h2 21.44 px / 600 / 1.2 / `letter-spacing: normal`, the same pair as claim, ceremony, faq, privacy, terms, register, forgot and account — so *Two section-title roles* now names it, the page an operator reads as a form; `tools/brand_lint.py` passed it because the lint holds the pairing, not the page name. The sheet's only table label was the mono caps role for machine values; `web/admin.html`'s accounts header and `web/privacy.html`'s three inventories compute `.76rem` (12.16 px) / 600 / 1.5 (18.24 px) / `.05em` (0.608 px) / `uppercase` in the text face, `--soft` at 7.55:1 on paper, with `padding: 0 14px 7px 0` and a 1 px `--line` underline, and `web/terms.html` carries the same rule (it renders no table at this cut); the type table gains one row for that column head and says what it is not — not a control, so the caps bullet's .12–.24em range stays with the controls, and not the mono caps role, which stays for tables of machine values. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_0804a3a4 |
| 2026-11-23 | **Email, the invitation loses D-1's second sentence.** The invitation is read **before** registration — its action on line 6 is `Register here: https://test.odile.fyi/register` — so "You chose it when you registered." described an event that had not happened and left a stranger wondering whether they already had an account. The paragraph is now D-1's first sentence and D-3's first, both verbatim, and §Invitation's block is re-cut to the template's own three lines; `templates/emails/invite.txt` and the block stay byte-equal, and the map's invite cell quotes the first sentence, with the choice clause and the app-layer clause off the invitation (`docs/CLAIMS.md` §1 *Access*, D-1, whose row is unchanged). The cut removes approved text rather than coining it: "You choose it when you register." would be neither a row nor a subset of one, which §Email's quote-only rule forbids. The sentence above the map is re-cut in the same commit so its count matches the cells — the choice clause is off the invitation only, while the app-layer and sign-in clauses stay off both templates. No palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_5be4968e |
| 2026-11-23 | **Spacing: *Above the fold* names the handset it measures, and 320×640 is a reflow width, not a fold width.** The bullet said "at 390×844 the primary action is visible without scrolling" without saying whether 390 was the only width; the console (`web/admin.html`, in the document shell) is the page that asks. Measured on the served page at HEAD — Chromium, 320×640 and 390×844, DSF 1, the viewport asserted in the same evaluate, a 77-character admin address (64-character local part), the 254-character maximum `app.valid_email` accepts, and an ordinary 16-character one — its one action ends at 704 px at 390×844 with the long address, above the fold, at 876.78 px at 390×844 with the 254-character one, and at 781.78 px / 983.36 px at 320×640 in the same two cases, or 695.39 px when the address is ordinary; the button sits 16 px under its second field in every case, so a 320 reader meets it in the same scroll. The rule now reads as a 390×844 rule and says so: 320×640 is held by the *Overflow* bullet and the ≤560 scale, and a later card does not move the number or re-open the width. The same render corrected the bullet's first sentence, which claimed every page's action above 844: the claim form's `Claim my machine` begins at 889.03 px and ends at 933.03 px, one short scroll under the four-note *Who holds what* block that is the trust moment the same bullet requires above the fold, and the landing's action ends at 399.58 px — so the sentence names the marketing page and permits the form case, and the *primary below the fold* cell in §Do / Don't reads as the decoration case. The two §Typography rows this card inherited — the console in the document-shell list and the document-table column-label row — landed at 1536286 (t_0804a3a4) and are unchanged here. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_995985dc |
| 2026-11-25 | **Email, the ready email's measurement is the machine's own.** §Ready's prose called `{{MEASUREMENT}}` "the expected measurement", a value the 2026-11-10 row sourced from the release pin (`e99728ef…`); no machine prints that number — the live bench boot reported `9f2bc74b…`, which its own `/verify` also prints — while `/verify` tells the reader the rebuild "must equal the measurement below and the one in your ready email", so the comparison could not hold. The clause now names the machine's own boot-record measurement (its 96-hex launch digest, the number its `/verify` page prints) and says the release pin (`odile-verify.pin`) stays the build-time expectation a rebuild is compared with; the §Email status line says the ready mail is queued once per tenant when the machine's own report answers. `odilectl/claim.py` fills the value from that record, and one builder means every later press rebuilds the same bytes (card `t_c713e767`). Measured on the live bench mail: the decoded body (`email.policy.default`, so the quoted-printable wrap is undone) prints 96 hex equal to `attestation.measurement` and the only 96-hex value on the machine's `/verify` page. The §Ready block and `templates/emails/ready.txt` are unchanged and still byte-equal; no palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed — §4.4's "Compare the measurement to the one in your ready email." is true as written. | Designer | verifier, t_c713e767 |
| 2026-11-26 | **Claim page, the retired phrase leaves the page.** The 2026-11-25 row retired "the expected measurement" from §Ready, but `web/claim.html` still carried it twice in a `.note` paragraph (`:129`, `:140`) — once under the form's "What happens next", once in the claimed page's status block — and once in the claimed page's step 2 (`:147`); in this tree that phrase names the release pin (`odilectl/claim.py:expected_measurement()`), which the mail does not print and which differs from the machine's own boot report on a real machine (pin `e99728ef…`, bench boot `9f2bc74b…`). The three sentences now say "the measurement the machine reports" — the value the mail's `Measurement` line prints and the machine's `/verify` shows — and `tests/test_claim_page.py`'s summary line follows. `ADR-image-vs-installer.md` row 9 and `PIN-POLICY.md`'s ODL-398 row say "prints the machine's own boot-record measurement". The phrase survives once in the two architecture files, at `ADR-image-vs-installer.md:122`, in its build-time sense — a signed manifest carrying image hashes and the expected measurement — and that sentence is not about the mail. Rendered from the tree through `app.render_claim` at 1440×900, 390×844 and 320×568 in the form, claimed, longest-legal-address and closed states: `scrollWidth == clientWidth` on every one, 0 scripts and no request outside the file; the note is 2 lines at 1440, 3 at 390 and 4 at 320, `.note` 16 px at 7.55:1 on paper; every control is reached by Tab with a 2 px ink ring at 3 px offset, and the button's transition is `0s` under reduced motion. No palette, typeface or artwork change; §Ready and `templates/emails/ready.txt` are unchanged and still byte-equal; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_abab3ce9 |
| 2026-11-26 | **Email, the fourth account template is named, and it signs.** `templates/emails/upgrade-booked.txt` — ODL-950's receipt, one message per `upgrade_windows` booking, subject `Your upgrade is booked`, `Reply-To: help@odile.fyi` — was the fourth account email and §Email did not describe it: the status line said three, the templates table had three rows, and the footer rule reached "all three". The sheet now has a fourth row in that table and a §Upgrade booking block byte-equal to the template; the footer bullet becomes **sign-off and footer** — every account email closes `— Odile` and then `Private alpha · Odile pays for the machine and the inference · no price`, the receipt included, because its one action is a reply: a message that asks the reader to write back names who is writing. The status line also names the two bodies `app.py` composes without a template file (`REPOINT_CONFIRM_BODY`, `REPOINT_NOTICE_BODY`), which follow the same rules; `support.md` stays the reply template, outside the account set. The template gains the sign-off and the footer; every word above them is byte-identical to `docs/backlog.yaml` ODL-950's block, and the two rendered faces still differ by exactly the deadline paragraph (two lines, gated on the served document) — measured with `odilectl.health.render_upgrade_body`. `tests/test_upgrade_booking.py`'s `CARD_BODY` carries the footer and its verbatim test is renamed rather than weakened. The map gains four rows for the receipt's sentences (§2 Reliability for the rebuild and its offline window, §1 Access for the address and the recovery file) and names its remaining four as the served document and the receipt's flow — `Your machine will be replaced at {{WINDOW}}.`, `Your machine is replaced, not updated in place.` (the §2 rebuild, said to the owner), `This is a security update…` and `If that window is wrong…` — with ODL-955's heartbeat row owning the deck's upgrade sentence. **Wrap decision:** the sheet states the plain-text band — a prose line is ≤78 characters as written and ≤78 once a `{{WINDOW}}` or `{{DEADLINE}}` value (at most 29 characters) is filled, a URL line staying whole — and records the debt: this template renders 93/96/87/81/81 and `invite.txt` 80/81/79, both re-wrapped at ≤78, words unchanged, by `t_b6c9e9ca`. No palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed. Measured in this tree: `tools/brand_lint.py` OK (26 surfaces, 21 allowed colours), `./tools/claims_lint.py` OK (27 files, 13 phrases), `tests.test_upgrade_booking` 17 tests OK. | Designer | verifier, t_d2fc0dfd |
| 2026-11-27 | **Email, the wrap band is paid.** `templates/emails/upgrade-booked.txt` and `templates/emails/invite.txt` are re-wrapped at the plain-text band: every line is ≤78 characters as written and ≤78 with `{{WINDOW}}` / `{{DEADLINE}}` filled (longest 74 in the receipt, 78 in the invitation); the words, punctuation, the three `- ` bullets, the blank lines, the `— Odile` sign-off and the alpha footer are byte-identical, and only line breaks moved. Bullet 1's wrap sits inside its sentence (`… in place. The same` / `address keeps working.`), so no continuation opens at column 0 between the `- ` lines; `tests/test_email_wrap.py` pins the band, the intact rendered date, the three items and both sheet blocks. §Invitation's and §Upgrade booking's blocks are byte-equal to the files (894 B / 587 B), `docs/backlog.yaml` ODL-950's block is byte-equal after YAML dedent, and §Upgrade booking's provenance sentence now says the block itself ends in the sign-off and the footer. §Email's wrap bullet drops the debt clause and states the band alone. No palette, typeface, artwork or surface rule changed; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, t_b6c9e9ca |
| 2026-11-27 | **Email, a change of address is two more composed bodies, and the account page carries its form.** ODL-962 adds the owner's own change of address: `web/account.html` carries the `Change your email` form, its help line and, while a change is pending, the one pending sentence; `app.py` composes two new bodies beside the re-point pair — `CHANGE_OLD_BODY`, to the address being left, and `CHANGE_NEW_BODY`, to the address being moved to (subjects `Confirm the move of your Odile account` and `Confirm your new address`). Each carries one link, the `— Odile` sign-off and the alpha footer, wrapped at the plain-text band, with the address the old body names a whole token on its own line; the new body names no address. The three answers a mailed link can give outside the account's browser (pending, changed, closed) are the account page's own paper — its `::selection` pair and embedded display face included — one heading and its detail each, with no heading repeated in the detail; the signed-in answers are the account page's own note. §Email's status sentence now counts four composed bodies — the re-point pair and this pair — instead of two. No palette, typeface, artwork or surface rule changed; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-962 |
| 2026-11-27 | **Email, the address a change of address names, and where it sits.** The same day's ODL-962 row recorded the surface and left §Email's rules untouched, and the two contradicted each other: the one-action bullet said an email address never appears in the body, while the card's copy settles the old inbox's one line as `Confirm the move of your Odile account to <new address>. If you did not ask for this, ignore this message; nothing changes.` The rule now carries its one exception — the message to the address being left names the address the account moves to, because that inbox has to read where it goes; the message to the new address still names none — and the wrap bullet names the address as a token like a URL: it sits whole on its own line, so the prose around it keeps the 78-character band whatever the address's length. Measured on the composed body before the re-wrap: 71 characters as written, 75 once a 17-character address is filled, 79 at 21, 85 at 27, all on the sentence's first line. No palette, typeface or artwork change; no public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-962 |
| 2026-11-28 | **Containers and breakpoints:** a data table's stack is its own column's width, not the viewport's. The console's account table now asks `@container tablecol (max-width: calc(35rem - 1px))` of its own wrapper (named, so a wrapper added later cannot answer for it): 35rem is the table's 560 px minimum at a 16 px root — the query's threshold there is 559 px, the same 607 px viewport, and the smallest rem value that keeps t_b3a11451's 561–607 band closed — and 1119 px at a 32 px root, where the `.76rem` header labels double, the six columns' min-content is 856.94 px, and the wrapper scrolled 297 px at 608, 205 at 700, 145 at 760, 55 at 850, 5 at 900. Measured in Chromium at device_scale_factor 1 from the page this tree's `render_admin` returns: at a 16 px root the full `th`/`td`/row geometry is identical to `ecf88c3` at 1440/981/900/720/608/607/390/320 and both table sections are pixel-identical at 1440 and 390; across twelve roots from 16 to 40 and thirty widths from 320 to 1440 (360 cases) the page and both wrappers scroll 0 and no cell overhangs its wrapper, against 74 bad cases (worst 498 px) on the same sweep of `ecf88c3`; the six-column fixed table returns at 1168 at a 32 px root (stacked at 1167, 0 scroll on both), and between 981 and 1167 it stacks although the table fits, which reads calmer at 200 % text. The log keeps its 66ch column and the 560 px viewport breakpoint. Not a sixth breakpoint. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_036dd607 |
| 2026-11-29 | **Component states: the radio joins the checkbox family, and a hanging indent is geometry.** `web/admin.html`'s delete form (ODL-964) is the first product surface to carry a radio group, and the sheet named only the checkbox: the page shipped the platform's control — measured at 390, an 18×44 box, a `#767676` ring (3.43:1 on paper) and the UA's `auto 1px` focus outline hugging the circle — beside five `web/` pages that draw the sheet's checkbox (`1 px --edge`, `--paper` fill, a 10×10 `--ink` mark, the `2 px --ink` ring at 3 px, a `forced-colors` branch). Three radio rows pin the family: an 18×18 visual at radius 50 % in a label of at least 44 px, the label the target; a 1 px `--edge` ring on `--paper`; a 1 px `--ink` ring and a 10×10 `--ink` dot when checked; the focus ring on the label at 2 px `--ink` / 3 px offset, with `forced-colors` painting the ring and dot `ButtonText`. §Spacing gains one sentence: a sub-line set under the text of the choice it explains sits at that control's geometry (18 + 12 = 30 px), which is derived, not an off-scale margin. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_ddedae5d |
| 2026-11-30 | **Email, the invitation code is twenty characters in five groups of four.** The `invite.txt` row of §The four templates and the paragraph under §Invitation both said the invitation carries "an eight-character code", which is the console's identifier for a code and not the value a reader redeems. The measurement: `app.py` mints `INVITATION_LENGTH` = `INVITATION_GROUP` × `INVITATION_GROUPS` = 20 symbols from its 32-symbol alphabet (24 letters and 8 digits, `0`/`O` and `1`/`I` dropped), `format_invitation_code` prints five groups of four, and `new_invitation_code` returns `code_prefix` as `normalised[:INVITATION_PREFIX]` = the first 8 — two groups, without the hyphen; `/register` (ODL-967) accepts the whole twenty-character code and refuses a prefix with its one sentence, and the register event's row records the prefix as `code_prefix`. The table row now names the twenty-character code in five groups of four; the paragraph separates the code a reader redeems from the prefix the console lists and the event log records. `docs/product/PRFAQ-ALPHA0.md` l.39's "From A7" row carries the same correction — twenty characters in five groups of four — and its meaning, that A7 adds the code the register form asks for, is unchanged. That file is HQ-only (untracked; `tests/test_public_tree_shape.py`'s `LOCAL_ONLY_GLOBS` holds `docs/product/PRFAQ-*`), so the edit is on disk at HQ and recorded in this card's handoff, not in this tree, and it is a factual correction to a number made under the Designer's brand authority rather than a Product Lead re-cut of the row. A length is not a public claim, so no `docs/CLAIMS.md` row moved and Savio is not asked. No palette, typeface, artwork or surface rule changed. | Designer | verifier, t_b3471910 |
| 2026-12-02 | **The landing is re-cut into the home page.** `web/home.html` (bench-only, `ODILE_HOME=home`, `noindex`) is the multi-section landing: one row at ≥821 and two at ≤820 for a header of wordmark, nav (`How it works` → `#how-it-works`, `Privacy` → `/privacy`, `FAQ` → `/faq`) and the door pair, then a 100svh hero that carries the Ruysch and the veil, four paper sections (the closed door's band is the fifth) and a footer. The copy is `docs/product/HOMEPAGE.md` §4 (v1.3 `7cb57a4b…`; §4.3/§4.4 record the H2 + L1 placement and no sentence changed), section order §2, URLs §6; the `<title>` is `Odile — your own computer, with an agent inside it.` and the meta description is the approved lede. **What moved:** the painting is the hero's room only, the body below it is paper and the veil is absolute inside the hero (the wash extends to `(max-width:820px),(max-height:520px)` with .86/.80 last stops); the header nav is admitted (the "no nav on a marketing page" prohibition now names the waitlist page, and the home body still has no second nav but the footer's row); the wordmark on the home page is the 24 px document-shell masthead and the h1 is the page's voice, so the 80 px wordmark is the waitlist page's alone; the home page takes the document shell's `1.34rem`/600 section titles; the hero's one filled object is the door's action (the header's `Register` / `Join waitlist` is a quiet 10 px caps control, as is `Log in`), and the trust strip (16 px/1.6 `--soft`, 38ch, 2 px oxblood rule) sits above the action; sections share one left-aligned 760 px column at the hero's inset, 64/48 px apart; the closed door adds one `--card` waitlist band with the shipped field attributes, honeypot and `/waitlist` post. Measured at 390×844 and 1440×900 on the comps (`docs/design/homepage/`): no horizontal overflow at 320, 390, 720, 844 or 1440; hero h1 40.0/65.6 px; the action ends at 542 / 697 px; the trust strip ends at 466 / 621 px and measures 6.59 / 6.12:1 on the composited room, with 6.27 / 6.26 / 6.58 / 5.94 at 320×568, 390×600, 720×900 and 844×390; the wordmark clears the nav by 12.0 px at 390 and 26.0 px at 1440 and the h1 by 88.0 / 182.7 px; every control has the 2 px ink ring at 3 px and the skip link is the first tab stop; reduced motion is 0 s. **Also re-cut:** §Name and mark (size and position), §Typography (the two home roles and the home page in the document shell), §Spacing and layout (the home column and the home fold figure), §Art direction (the hero-only room) and §Do/Don't (the nav sentence). The waitlist page, its confirmation, the palette, the faces and the artwork are unchanged, and no `docs/CLAIMS.md` row moved: T1 is its §1 Access row verbatim and every other sentence is a §1 row, a subset, or the flow `web/register.html` already states. | Designer | verifier, t_e16abb72 |
| 2026-12-02 | **The home page's masthead carries a paper scrim.** The header was absolute over the painting, and at 1440 the door pair sat on the painting's dark corner — measured 1.01:1 (ink `#1C1813` on the floral black), effectively invisible, while the wordmark and nav measured 8.76 and 7.46 over the pool. The masthead now carries the paper scrim, the same paper light as the veil: `rgba(234,223,196,.985) 0%, .98 88%, 0 100%` across the banner's height (60 px at ≥821, 108 at ≤820); the plate is whole and full-bleed beneath it and keeps its `center / cover` scale, so the 1440×900 crop is unchanged, and the ≤820 wash's first stop is 1.0 paper at the hero's top so the scrim's foot and the wash meet on paper. Measured on the comps after the change, at 390×844 and 1440×900: wordmark and nav 13.2; the door pair 13.2 and 12.83; h1 11.96 and 8.19; trust strip 6.59 and 6.12. No palette, face or copy change; no `docs/CLAIMS.md` row moved. | Designer | verifier, t_e16abb72 |
| 2026-12-02 | **The landing's sheet rows match the artifact.** Review round 1 corrected the sheet to the page and the comp, with no change to the shipped page: the footer's rule sits 64 px below the last section at both widths, then 32 px of air above the links and 64 px below them at ≥821 (24 and 48 at ≤820); the step numeral declares `0` tracking, because −.01em on a single glyph is invisible and the artifact computed `normal`; the copy deck pin moves to v1.3 `7cb57a4b…` (§4.3/§4.4 record the H2 + L1 placement; no sentence changed); the section count names the closed door's band as the fifth; and the change-log rows below the 2026-11-30 row sit inside the table instead of after a blank line, where they rendered as loose paragraphs with visible pipes. | Designer | verifier, t_e16abb72 |
| 2026-12-02 | **The landing's sheet rows are re-cut for the quiet split (v3).** The home page's rows now describe the comp at `docs/design/homepage-v3/`: a **split hero** (the copy on paper at the page edge, the whole Ruysch in the right column), a **framed plate** (4 px `--ink` frame, 16 px `--card` mat, the whole canvas at every width, its right edge on the paper inset so it ends on the same line as the header's door pair), **four section compositions** that are not alike (a two-column spread, a **definition list** with 26 px Display labels and no numerals, an ink-ruled `--panel` **sand band**, a **centred demo**), the closed door's waitlist band as a section on paper with a visible label, and a footer of five links with no second wordmark. **New values** (the sheet's rows and theirs alone): the *Landing h1* `clamp(2.9rem,4.6vw,4.2rem)`/.96/−.028em/15ch, the *Display sentence*, the *Step label*, the landing's lede and notice rows, and one *Primary button — Landing variant* (52 px, 12 px caps, `.28em`). **Superseded, not deleted:** the hero-only/full-bleed room and the masthead's paper scrim (§Art direction), the 760 px single column with its 64/48 px rhythm (§Spacing and layout), the editorial h1 (§Typography), the trust strip's 2 px oxblood rule and the `--card` waitlist panel (§The landing page), and the wordmark's 88.0/182.7 px clear-space figures (§Name and mark); the **Home step numeral** row is retired because the element is gone. **Measured** on the comps (`probe.json`, `device_scale_factor` 1): no horizontal overflow at 320/360/390/560/820/980/981/1024/1280/1440 in both door states; the h1 is 66.24 px at 1440 and 41.34 at 390 and two lines at every width from 320 to 1920 (`text-wrap: balance`); the primary action ends at 599 / 517 px with the notice at 400–515 / 334–436 (18 px at the split, 16 px in one column); the plate is 760 × 490 at 1440 and 350 × 234 at 390, uncropped, and the header's door pair ends on the same right edge (1384 / 370, both 1383 in the render); the editorial hero's 224 px dead bands above and below the plate are gone (the hero is content-height, 618 px, not 836); contrast is sampled off the render with the text hidden, not read off the token table — 13.33:1 and 7.55:1 on paper, 11.52:1 and 6.53:1 in the band, 13.33:1 for the button label; scripts 0, cookies none, requests none; reduced motion 0 s. The copy is `docs/product/HOMEPAGE.md` v1.3 `7cb57a4b…` — the Product Lead's placement answer (`H2` under the headline, `L1` as §1's intro) leaves every visible string where the comp already had it — and no `docs/CLAIMS.md` row moved. The public-page model pass is `docs/design/homepage-v3/vision/` (Sonnet 5.5 pairwise both orders, Opus 5.5 defect list; no tenant frame). | Designer | verifier, t_09971430 |
| 2026-12-02 | **Typography: the subsection has a document role.** The sheet's one h3 row (`1.45rem`/500/1.1/−.01em) is the report shell's subsection; on a document page it would print 23.2 px above the 21.44 px h2 — a subsection larger than its section. `web/privacy.html`'s twelve h3 subheads were cut at `1rem`/600/1.4 in `d801430`, where 16 px Cormorant renders an x-height of 6 px against the 18 px body's 10 px, so the subhead was smaller than the prose it introduced; `bc25305` re-cuts them at `1.125rem` (18 px)/600/1.4. Measured from the tree render at 390×844 and 1440×900, both widths compute h2 21.44 px/600/1.2, h3 18 px/600/25.2 px with 20 px above and 6 px below, and body 18 px/400/1.6 — the subsection is one 1.19× step under the section title and level with the prose, separated by weight and the display face, the same weight-not-size step the document h2 uses. At 390 and 1440 the five inventory tables fit their 354 px and 712 px columns (`scrollWidth == clientWidth`) and the page does not widen. `web/terms.html` carries the same sub-role as an inline `<p><strong>` at 18 px/700 in the text face, so the pair now agrees on size. No palette, typeface, artwork or public sentence changed. | Designer | verifier, t_74538e73 |
| 2026-12-04 | **The first hour's account and machine pages, and the email re-cut.** A new §Account and machine pages pins the comp's rules: the h1 is the state (no eyebrow); one lede and one filled action per state; the machine record is the one `--card` panel (760 px `1fr 48px 260px` at ≥980, 24/16 px padding, 12.5 px mono address, three rows, no colour); `/register` is one thing with a persistent password hint and `:user-invalid`/`:user-valid` and no pre-submit copy; check-your-email reads address → instruction → sign in; the confirmation GET spends the token and has no button (landing, already-confirmed, 410, 404); building is the post-confirm destination; the ready state's settings are secondary; `/verify`'s state line uses the status-figure role and one quiet action per answer; the first visit's recovery page is the one showing (code role `clamp(1.05rem,4.2vw,1.35rem)` mono on `--panel`, the download is the filled control). **§Email** is re-cut: the invitation code is **six characters, shown four and two** (was twenty in five; Product Lead, 2026-12-04T05:05Z, `t_20f63b09` comment 5852; the console's stored prefix drops 8→2 with it), the confirmation's block loses the machine sentence and the **footer is its one named exception**, and the scanner sentence is inverted — the GET spends the token, so a prefetch confirms the address. The confirmation block is byte-equal to `templates/emails/confirm.txt` at the ODL-1003 cut. Measured on the comp at 390×844 and 1440×900: 33 states, no overflow at 320/390/1440, one filled control per state, every role ≥4.5:1, 0 scripts. Review round 1 corrected two of this row's surfaces: §Invitation's `code_prefix` now reads two characters, the first two (it had kept “eight-character … the first two groups” under a two-group code), and the confirm answers state the answer in the h1 instead of a `.status-line` — the success line was painted `--error` and the h1 instructed a reader whose work was already done. Review round 2 corrected one value in the same row's surfaces: the ready state's settings gap now names both stops (64 px below the state above 560, 48 px at ≤560; the comp computes both at `build.py:143` and `:214`, and `probe.json` measures 667→715 = 48 at 390), where the sheet had said 64 px flat. No palette, face or artwork change; no `docs/CLAIMS.md` row moved (D-15's register home moves to the first visit, recorded by the Product Lead on `t_20f63b09`). | Designer | verifier, ODL-1001 |
| 2026-12-02 | **The landing's sheet rows are made to compute what the comp computes.** Review round 2 found the h1 and section-air rows, the frame prohibition and one evidence sentence stating values the artifact does not produce, plus three imprecise measured sentences. Corrected; no page pixel moved — `probe.json` re-runs identical across 10 widths × 2 door states and the 12 frames are byte-identical to `docs/brand/shots/homepage-v3/`. **The h1 row now carries its second stop:** `clamp(2.9rem,4.6vw,4.2rem)` above 560 px (46.4 from 561 to 1008, 66.24 at 1440, 67.2 at ≥1461) **and** `clamp(2.4rem,10.6vw,3.1rem)` at ≤560 — 49.6 at 560, 41.34 at 390, 38.4 at 320 — in §Typography, §The landing page, the three type roles and the spec's superseded table, type table and §6 note; a Builder carrying only the first formula set 46.4 px at 390 and got the round-1 three-line headline back. **The section and band air is one rule:** `clamp(64px,6vw,88px)` above 560 px (86.4 at 1440, 64 from 561 to 1066, 88 only above 1467), a flat 56 at ≤560 — in §Spacing and layout, §The landing page (twice, including the sand band) and the spec's three sites, replacing "88 at ≥981 and 64 at ≤980" and "88 at 1440, 64 at 390". **The split's reason is measured:** at the 981 switch the copy cell is 417 px and the h1 box 332 (two lines, 89 px tall; `probe.json` `widths.open.981`), not the 480 px floor that did not reproduce. **The ratio belongs to the painting:** 1.6:1 in all three boxes, with the box's outer edge 1.55 / 1.50 / 1.47 because the 4 px frame and 16 px mat are fixed. **The evidence sentence now matches its JSON:** the held page won both image orders in rounds 1–3 (7–5, then 7–6 twice) and only the final run moved with the order (recut first, held second, 6–7 both ways) — `README.md` and spec §11.3 say so. **And the frame prohibition is narrowed:** §Art direction says "no frame on the waitlist page" and §Do/Don't says "a second frame", because the home page's plate is the system's one frame. | Designer | verifier, t_09971430 |
| 2026-12-04 | **Email, the six-character invitation code is shown as one block.** Savio changed the display only (2026-12-04T13:22Z, relayed on `t_95d40a00`): `ABCDEF`, not `ABCD-EF`. The length stays six (30 bits) and `INVITATION_PREFIX` stays two; `format_invitation_code` returns the normalised code and `INVITATION_GROUP` is retired, while `normalise_invitation_code` still strips a typed hyphen or space, so `ABCD-EF` and every 20-character code already minted still redeem by `code_hash`. This row corrects the three places the first-hour row above left at "shown four and two" (§The four templates' `invite.txt` row, §Invitation's paragraph, and §Account and machine pages), and the prefix sentence now reads "the first two characters of the six". No palette, face, artwork or surface rule moved, and no `docs/CLAIMS.md` sentence changed. | Designer | verifier, ODL-1002 |
| 2026-12-04 | **The mailbox is “email”.** The vocabulary the Product Lead set on `t_586bb3f5` is applied to §Email's two blocks that name the mailbox: the confirmation opens “to confirm your **email**” (the subject stays *Confirm your email address*, the full term), and the invitation opens “Use the **email address** this invitation reached” — not “the email”, which there would name the message. Unchanged: the machine's URL is still “its address”, the invitation's later “we email you its address”, and §Upgrade booking's “The same address keeps working”. No footer, price, cohort or `docs/CLAIMS.md` row moves; the confirmation's footerless exception is untouched. The two blocks are byte-equal to `templates/emails/{confirm,invite}.txt` at the ODL-1003 cut. | Designer | builder, ODL-1003 |
| 2026-12-04 | **Email is the account's identifier.** Savio asked (2026-12-04T13:22Z) whether product copy could say “email” rather than “address”, which reads as a physical or wallet address; the Product Lead's call on `t_586bb3f5` is option A — product copy says *email* for the mailbox, *IP address* for the machine's IPv4, *its address* for its URL, *email address* in the legal pages and the full-term compounds — and ODL-1006 applies it to the console, `app.py`'s subjects, titles, bodies, notices and refusals, the home page, the waitlist confirmation, the privacy notice and the terms. The Lexicon gains the rule; §Above the fold's console measurements, §Overflow's waitlist line, §Email's live prose, §Account and machine pages' quoted strings and §Voice's three-sentence rule move with it, while “named addresses” (URLs) and every “machine's address” stay. No palette, type, art or surface rule moved, and three deck-quoted privacy sentences (the waitlist retention line, the mail-log line and the EEA contact) moved to the full legal term with the deck's `v3.12d` row — no claim, store or column changed. | Designer | verifier, ODL-1006 |
| 2026-12-07 | **Email, the invitation carries its code.** `templates/emails/invite.txt` gains one block between the register link and the address paragraph — `Your invitation code: {{CODE}}` — and §Invitation's block is re-cut byte-equal to the file. The paragraph under §Invitation is corrected in the same row: the template, not a future A7 re-cut, carries the code the register form asks for, and the code is a printed value beside the link, not a second action; “the bench registers openly … carries no code” was false with ODL-967's register gate. The comp renders the filled body at 390 and 1440 (`probe.json` email-invite scrollH 1277→1330 at 390 and 1091→1143 at 1440; 320 1435→1488; no overflow, and no other leaf moved) and `copy_missing` stays `{}`. No palette, typeface, artwork or surface rule moved; no `docs/CLAIMS.md` sentence changed (a printed code is a value, not a claim). | Designer | verifier, ODL-1013 |
| 2026-12-07 | **Email, the ready email says how to open the machine, and nothing else.** D1-A on `t_98bdc4fb` (Savio, founder walk 2026-12-07T07:42Z): the message he received asked four things — report link, measurement, sign-in, reset — and explained PASS. `templates/emails/ready.txt` is now `Your machine is ready: {{URL}}`, the one `Sign in: {{URL}}/first-visit — the password you chose when you registered.` line (D-18), `The first-visit guide is at {{GUIDE}}`, the sign-off and the unchanged alpha footer; `{{MEASUREMENT}}` leaves the template. The report does not leave the product: `/verify` still answers PASS or FAIL and the first-visit guide names it; the reset page is the first-visit sign-in page's one link (ODL-1018). §Email's one-action rule, the four-template table and the §Ready prose are re-cut to the bytes, the §Ready block is byte-equal to the file, and the five `ready` map rows whose sentences the template no longer carries are removed (the map's rule runs both ways). No palette, face, artwork or surface rule moved, and no `docs/CLAIMS.md` sentence changed. | Designer | verifier, ODL-1017 |
| 2026-12-07 | **The first visit says one thing and asks one action.** §Product surfaces' first-visit paragraph is re-cut to ODL-1018's page: the `Sign-in name` row and the `{{USERNAME}}` slot leave both forms (the service posts its fixed `.env` name and the page renders none), the sign-in state loses the pre-warning lede and the `no 2FA in alpha.0` note and carries one hint and one quiet link to `/first-visit/reset`, the recovery page is headed `Save these two things`, labels both artefacts, and keeps the deck's §4.2 row as its one explanation. **Open your workspace** becomes a primary button, visible and disabled until the saved tick, and the filled control is the next action — the download before the tick, the exit after it. Measured on the comp at 320/390/1440 and on the served page at 390/1440: no overflow, every role ≥4.5:1, one filled control per frame once the tick is set, 0 scripts. No palette, face or artwork change; no `docs/CLAIMS.md` row moved (§4.2 is carried verbatim). The `First-visit preview` row's type cell drops `the sign-in name` beside the row the preview no longer prints. | Designer | verifier, ODL-1018 |
| 2026-12-07 | **Email, the sheet and the code prose name the recovery kit as the measurement's home.** Round 4 of `t_98bdc4fb` (the contract lens): §Email's one-action rule gains one sentence — “The measurement is the `Measurement:` line in the recovery kit attached to the message.” — and its alpha.0 fallback names the guide and the first-visit sign-in page's reset link where it named the reset page and the guide (ODL-1018 re-cuts the sign-in note to it); §Ready's prose names the kit's `Measurement:` line as the value the reader compares with `/verify` before signing in, calls the attached document the recovery kit, and says the recovery file is the download the first visit offers, a different file (`templates/recovery-kit.md`'s own note); `/verify` stays the page that prints the value. The Lexicon gains a `recovery kit` row beside `recovery file`. The code prose names the kit in `odilectl/claim.py` (the pin comment, `expected_measurement`'s docstring and the `ClaimError` string), `odilectl/health.py` (the guest-ready probe and `machine_measurement`) and `app.py` (`pinned_measurement`), and `docs/architecture/PIN-POLICY.md`'s ODL-398 closure row says the email's body prints neither value and the kit attached to the message prints both: comments, three docstrings, one error string, one lexicon row and one table cell, with no behaviour change. No palette, face, artwork or surface rule moved; no `docs/CLAIMS.md` sentence changed; the §Ready block and `templates/emails/ready.txt` are unchanged and still byte-equal. | Designer | verifier, ODL-1024 |
| 2026-12-07 | **Odile Mobile (the phone surface)** is recorded: `/m/` is a product surface in the Webapp's role — light only on `#EADFC4`, one painted head (the `web/` set plus a maskable 512 at 75 % on paper), a flat paper header with the agent's name as the `h1`, an ink user block and assistant prose on paper, a paper composer with one filled `→` send, a 320 px `--card` drawer with `Desktop version` and `Install Odile on your phone`, paper install/notification sheets, the re-cut `/login` (no Nous wordmark, no amber, no card), and the quiet `Odile on your phone` handoff on `/`. The viewport drops `maximum-scale` and `user-scalable=no` so 200 % text is reachable. "Hermes Mini" is named as never user-visible in the manifest, title, application name, drawer, notification, login and delivery target; the login, install, push and switch copy is the Designer's microcopy. The comps, the probe (390/320, 200 %, safe areas, coarse pointer, targets, contrast, focus) and the asset hashes are `docs/design/mobile/` and `docs/brand/MOBILE.md`. No palette value, typeface, artwork or public sentence changed. | Designer | verifier, ODL-1028 |
| 2026-12-09 | **The recovery file retires.** v3.13 (ADR-backup §8/§8.1, `t_6b4d8cc5`) deletes the file from every surface the sheet describes, and the six live sites that still taught it are re-cut to what the service now does. The lexicon's `recovery file` row reads **retired (v3.13)**: one recovery code is the way back, the machine derives its backup key from it and keeps it in `/etc/odile/repo-key` (0600), and the kit is neither the file nor the key; §The name's way-back sentence drops the file; §Ready names the account page, not a download, as the fingerprint's home; §Upgrade booking's bullet types the code (`saved` text is the v3.13 row, not ODL-950's block verbatim), and its map row cites A9's v3.13 text and §5's rebuilt-machine answer; the machine record carries four rows at most, the certificate among them (12.5 px mono digest and a 16 px `--soft` line naming the time the machine reported it, never the server's clock), and the first-visit page is headed `Save your recovery code`, one artefact, D-6's row once, one exit greyed at `.38` until the tick — no download, no second artefact. No public sentence moved: `docs/CLAIMS.md`'s v3.13 row and §1a's retired-sentence table were frozen by `t_2ba7816a`. Measured on the merged tree: `tools/brand_lint.py` OK and `tools/claims_lint.py` OK; the account page's certificate row re-measured after the mono rule (201.5 px of the record at 1440). | Designer | verifier, t_6b4d8cc5 |
| 2026-12-09 | **The console becomes the first operator-app surface.** Five roles are added and no palette value, face or artwork moves: the **app-shell container** (1180 px stage, 760 px page column, 24 px wordmark, the 390 wrap), the **tab-nav role** (three 44 px links, the current one 600 weight with a 2 px ink underline and `aria-current`, never colour alone), the **data-table row-action role** (a visible caption, `scope`d headers, the first cell as the row link, one quiet 44 px secondary action in the last cell, and the table's own 42 rem stack at 390 and at 1440/200 % text), the **filter-bar role** (a plain-GET `--card` band, labels above 44 px controls, a secondary Filter and a quiet Clear) and the **chip role** (12.5 px mono, the state word as the signal, `--error` / `--soft` tone supplementary). The values, the exact strings and the 390/1440 stacking rules are `docs/design/ADMIN-CONSOLE-SPEC.md`; the comp is `docs/design/admin-console/` (42 states, `probe.json`, `vision/raw.json`, `references.json`). Measured on the comp at 1440×900, 390×844 and 320×640, DSF 1: 0 px horizontal overflow in every state, every control at least 44×44 px at 390 and 320, 0 scripts, every table captioned with one `scope` per column, every state's two references named, and the lowest role contrast 7.55:1 (`--soft` on paper). No public sentence moved; `docs/CLAIMS.md` is untouched. | Designer | verifier, ODL-1033 |
| 2026-12-10 | **Odile Mobile: the section gains its dated supersede, and no value moves.** §Odile Mobile recorded ODL-1028's cut with `/m/` as the pinned Hermes Mini plugin; ODL-1040 (`DECISION-odile-mobile` §12) retires that renderer — `/m` and every path under it answer `302 /` with `Cache-Control: no-store`, and the next layer is ODL-1041's installable + Web Push + branding layer with no vendor UI — so the section now opens with `> Superseded 2026-12-10 (t_eb52d186, DECISION-odile-mobile §12)` and the two named lists ADR-010's header carries: **still true, and the rule for ODL-1041's layer** (the manifest `theme_color`/`background_color` `--paper` `#EADFC4`; light only; the one painted head and the icon set; the install and notification sheets' copy and shape; "Hermes Mini" never user-visible) and **retired with the renderer** (the plugin's header, chat, composer, 320 px drawer with `Desktop version`, the handoff link's `/m/` target, the plugin's `/login` re-cut, the viewport meta it set — the 200 % floor stays §Accessibility tokens'). The old prose is kept as the record, the way ADR-010 is kept, and `docs/design/mobile/README.md`'s opening sentence gains the same dated qualifier so its "`BRAND.md` §Odile Mobile is the rule" points at the surviving layer rules, not the retired renderer. No palette value, typeface, artwork or public sentence changed — nothing in `docs/CLAIMS.md` moves, and `make check`'s claims and brand lints stay green. | Designer | verifier, t_63f33052 |
| 2026-12-12 | **Component states: the field's boundary, the confirmation field and the busy state are re-cut to the measured components spec.** §Component states' *Text input* becomes the four-sided `--edge` boundary on the `--paper` fill (rendered 3.61:1 at 390 and 1440; the underline-only field is superseded), gains a *Read-only* row, and names the disabled reason's exact element; *Primary button Busy* becomes the page a no-JS form answers (an `h1` that names the state, one line, the 2 px rule — track `--line`, fill `--ink`, once in 1.2 s, static at 50 % under reduced motion), and *Disabled* names the `.94rem` italic `--soft` reason 8 px under the control, tied by `aria-describedby`; *Checkbox* is the `<label class="check">` row at weight 400, 8 px after its field; the quiet role's `.22em` underline is canonical and the border-bottom variant is superseded; the data table keeps its caption at both widths. §Accessibility tokens' control-boundary cell carries the measured 3.61 (was 3.42/3.32); §The waitlist page's field takes the canonical boundary and `0 24 px` padding; §Brand review row 2's exception reason names the measured mask; the row-1 note that lagged this section is closed. The confirmation field is labelled `Confirm password` and the noun is *the confirmation field* (§Lexicon, *Retired terms*). The values, the markup and the owned-property list are `docs/design/COMPONENTS-SPEC.md`, measured on the reference implementation at 390×844 and 1440×900. No palette value, typeface or artwork changed; no public sentence in `docs/CLAIMS.md` moved. | Designer | verifier, ODL-1048 |
| 2026-12-12 | **Brand review: the verdict gains twelve convention rows.** The five tests certified the sheet and not the convention a surface ships — 677 `Brand: pass` against 112 `Brand: fail` at the 2026-12-11 analysis, every fail a sheet rule or a false sentence, never a dated control — so §Brand review now carries the twelve rows the Designer records for every visual card, each naming the rule it tests and the sheet section it tests: the field boundary (1); the password reveal, or a documented exception (2); the error in place with its ARIA triad (3); one primary action (4); 44 px targets (5); the label naming its action and the confirmation field labelled `Confirm password` (6); every noun from §Lexicon (7); loading and disabled designed, not implied (8); destructive actions quiet (9); the empty state naming the next action (10); nothing hover-only (11); no “click” in copy (12). Rows 1, 2, 6 and 12 are new rules written in full, and §Lexicon gains *Retired terms* — `log in`, `instance`, `click`, `repeat the password` — with the deck's three `can log in` sentences and machine identifiers named as boundaries, for `tools/lexicon_lint.py` (ODL-1047) to enforce. An exception reads `fail — exception` and carries the row, the reason, the owner and the re-open trigger; a fail with no exception is not a pass. The measured baseline — `/register` at commit `25259b89`, rows 1, 2, 3, 5, 6, 7, 8 and 12 failing, 4, 9, 10 and 11 passing — is `docs/evidence/design-quality-conventions.md`; the register of the surfaces that fail today is `docs/design/DESIGN-DEBT.md`. No palette, typeface, artwork or public sentence changed. | Designer | verifier, ODL-1046 |
| 2026-12-12 | **Contents indexes §Odile Mobile.** The table listed every section but the phone surface's, which ODL-1028 added at `## Odile Mobile (the phone surface)` while the sheet's own rule says every section is indexed; the row now names that heading and the question it answers — the cut, what ODL-1041's layer keeps after ODL-1040 and what retired with the renderer. No palette value, typeface, artwork or public sentence changed; nothing in `docs/CLAIMS.md` moves. | Designer | verifier, t_c67bc832 |
| 2026-12-12 | **The sheet's live landing and register rows are made to match the pages they describe.** Measured at `main` `b71dd1d`: §The landing page's door-pair rule named an account control the page has not shipped since ODL-1047, §Account and machine pages quoted a confirmation sentence the page has not rendered since the same cut, and the home page's copy citation pinned a deck version that no longer names the file on disk (ODL-1054). Now: the door pair's second control reads `Sign in` and keeps its 1 px `--edge` underline beside the door's action and its 1 px `--ink` one; the copy citation names `docs/product/HOMEPAGE.md` **v1.4** `bdae6ad6…` — the sha256 the file hashes to at HQ — whose §4.3/§4.4 placement record stands, whose v1.4 row moved the door label and its route to `Sign in` / `/signin` and changed no §4 sentence, and whose §2 section order and §6 URLs the page still follows letter for letter, save one word the sheet now measures and names: §4.5's W2 line ships as `We email you a link to confirm your email.` where the deck and the comp still read `confirm the address` (ODL-1006, `15129fa`, moved the page alone; the re-cut is `t_199b6333`); `web/home.html:223` reads `Sign in` at `/signin`; the deck's §2 header row, §4.2 C3 row, §5 labels row and §6 rows read it too, and its only `/login` lines are the demo host's two absolute URLs; the `L1` row names the same version (§4.4); the register flow's reading-order row quotes the sentence the success state renders — `Follow the link within 24 hours to confirm your email address.` — and names `app.CONFIRM_TTL_HOURS` (`app.py:123`, `24` today) as the one source of the number, substituted into the page's `{{CONFIRM_TTL}}`; and its field list names the shipped label `Confirm password`. **Two rows of ODL-1046's cut are re-worded in the same edit, with their rules unchanged:** §Lexicon's retired-terms row separates the confirmation label's three forms with semicolons, and §Brand review's row 12 names the retired sentence as `Click …` instead of re-printing it, so no live row in the sheet carries a retired string. No palette, typeface, artwork or surface rule moved; no `docs/CLAIMS.md` sentence changed (the deck's E1 sentence is untouched); the diff is `BRAND.md` alone. | Designer | verifier, ODL-1057 |
| 2026-12-12 | **The comp follows the deck's v1.5 word, and the sheet stops claiming an exception.** `docs/design/homepage-v3/template.html:259` and the two comps `build.py` renders from it now carry §4.5's W2 line as `docs/product/HOMEPAGE.md` v1.5 has it — `We email you a link to confirm your email. The machine is ordered after you confirm.` — the word the page has shipped since ODL-1006 (`15129fa`); the comp was the last live surface still carrying the retired bare-*address* noun for the account's mailbox. The copy citation above therefore reads §4, letter for letter, with its exception clause retired, and the three live citations of the deck name **v1.5** `4134a813…`: this sheet's copy citation and its `L1` row, `docs/design/HOMEPAGE-SPEC.md`'s header (whose `no sentence moved since v1.1` clause now names v1.5's W2 line as the sentence that moved), and `docs/design/homepage-v3/README.md`'s opening. `build.py` was re-run for both states and `probe.py` re-run against the HQ deck: before the edit `checks.copy_open` and `checks.copy_closed` named the W2 sentence in `prose_not_in_deck`; after it both read `deck: docs/product/HOMEPAGE.md`, `prose_not_in_deck: []`, `labels_not_in_deck: []`, and no wrap or geometry row moved at any of the ten widths. No palette value, typeface, artwork, surface rule or other live rule moved, and no `docs/CLAIMS.md` sentence changed — the line is procedural, not a claim. | Designer | verifier, ODL-1059 |
| 2026-12-29 | **The account page keeps the two recovery-code resets and drops the password-change form.** §Account and machine pages' Ready sentence now names the settings sections the comp ships — reset, email and delete (D-16) — with the reset section carrying the two recovery-code reset links alone (the `/forgot` link and the machine's reset link) and no password-change form or note, and the email and delete sections carrying their notes and a **secondary** button. The comp's account-ready state and direction A are re-cut (`docs/design/first-hour/`, `probe.json` `summary.copy_missing: {}`, 33 states), the spec's §12/§17 measurements re-read, and ODL-1110 removes the route and form (the POST route, the `account-password-err` slot and the change-form reduction retired in v3.13az, card `t_479aacae`). No palette, typeface, artwork, surface rule or `docs/CLAIMS.md` sentence changed. | Designer | verifier, ODL-1110 |
| 2026-12-29 | **The blanket script ban is removed.** Savio, chat 2026-12-29 06:00 UTC: “Also remove the no-JS rule.” §Interaction's *No JavaScript on a public page* is replaced by *Script is first-party, and the page stands without it*: a public page may carry same-origin JavaScript as a `<script src>` file — no inline script, no `on*` attribute, no third-party origin — while no cookie, no third-party request and server-side validation as the authority stay; every task completes with script disabled, and a page that adds script re-cuts its own CSP in that card to `script-src 'self'` at most, a page with no script keeping `default-src 'none'`. The closing absolute prohibition, §Component states' busy row, §Document CSP, the home page's nav rule, the waitlist document rule, the register's checklist rule, §Account and machine pages, the surfaces table's Prototype row, `docs/design/COMPONENTS-SPEC.md` §3 and §4.1, `docs/design/DESIGN-DEBT.md` (row 2, closed 2026-12-29), `docs/design/FIRST-HOUR-SPEC.md` §3/§8/§15/§18/§21, `docs/design/HOMEPAGE-SPEC.md` and its `homepage-v3/README.md` (one record word), `docs/design/ADMIN-CONSOLE-SPEC.md` §4.3 and §16, `docs/craft/designer.md` principle 11, `docs/FAQ.md`'s escalation ladder (the no-script clause dropped), `docs/architecture/ADR-support-grant.md` (ADR-012: a dated supersession note and the S1-C4 scope clause) and `docs/product/FIRST-RUN-SIX-ACTS.md` (§3's HQ rule, PF-04, §11 and the claim/ready acceptance bullets) are re-cut to the same rule. The HQ-only working notes `AGENTS.md`'s Rules line still carries the old ban at this cut; its re-cut is blocked pending approval (the harness protects agent-instruction files), named in the handoff and routed to the human gate card t_da582731. **Row 2's exception is closed** and every password field carries a reveal; the reveal is a first-party script and its build is the named follow-up t_97f7ac4d. No script is added to any page by this row, and the enforcement — ban assertions and per-page CSP — moves to t_b35d441e. No palette, typeface or artwork changed; no public sentence in `docs/CLAIMS.md` moved. | Designer | verifier, t_5bc6fee7 |
| 2026-12-29 | **Component states: the password reveal is pinned.** A *Password reveal* row group gives the one control every password field carries (row 2): `<button type="button" class="quiet reveal" aria-controls="<input id>" hidden>Show password</button>` placed after the field's error slot; the quiet / link button role with no glyph — no eye, lock, shield or icon — label `--ink` 600 10 px/1 caps `.20em`, 131.8 × 44 px at 390 and 1440 (≥44 × 44 px), 8 px gaps to the field, its error and the next control; label swap only (visible and accessible name `SHOW PASSWORD` masked, `HIDE PASSWORD` revealed; no `aria-pressed`), field `type="password"` at rest and after Hide and `type="text"` only while revealed, `autocomplete` and ARIA untouched; 2 px `--ink` focus ring at 3 px offset; hover underline `--ink` and active equals hover; no transition or animation (reduced motion respected); absent (`hidden`) with script disabled; one per password field on `/register` (2), `/forgot` (2), `/account` (2 across its two forms) and `/first-visit` (6 across its four states). The values, markup, CSS and script are `docs/design/COMPONENTS-SPEC.md` §3; the reference measurements are `docs/evidence/design-quality-reveal-control.md`. No palette value, typeface, artwork or public sentence in `docs/CLAIMS.md` changed. | Designer | verifier, ODL-1115 |
| 2026-12-29 | **The quiet and secondary roles keep their own hover on a `<button>`.** `web/odile.css`'s filled-button hover/active selector read `button:not(:disabled):hover` / `:active` (0,2,1), which outranked `.quiet:hover` and `.secondary:hover` (0,2,0), so on hover and active a `<button class="quiet reveal">` (the ODL-1115 password reveal on `/register`, `/forgot`, `/account` and `/first-visit`) and `/account`'s `<button class="secondary">` controls (Sign out, Send the email again, Change the email, Delete the account) painted `--ink-hover` fill with a `--paper` label instead of their own rows. The selector now skips both roles — `button:not(:disabled):not(.quiet):not(.secondary):hover` and `:active` (the `.button`, `.primary` and `.download` hover/active rules are unchanged) — so §Component states *Quiet / link button Hover* (underline `--ink`, no colour change, no fill; the row now says *no fill*) and *Secondary button Hover* (`rgba(28,24,19,.05)` fill, border `--ink`, no movement) hold for `<button>` elements again. Measured on the served app and the tenant `/first-visit` service at 390×844 and 1440×900, Chromium 1208, DSF 1: the reveal stays `rgba(0,0,0,0)` background with `rgb(28,24,19)` label and underline, `transform:none`, `box-shadow:none`, `transition:0s` on hover and active on all four surfaces, and `/account`'s secondary hover paints `rgba(28,24,19,.05)` fill, `rgb(28,24,19)` border and label; the reveal control keeps 131.8 × 44 px, 8 px gaps, 13.33:1 and the 768 px focus ring; 0 px horizontal overflow at both widths. The `.quiet.reveal:hover,.quiet.reveal:active` declaration shipped by t_97f7ac4d is kept beside it as the reveal's own statement of *Password reveal Hover / active* (same declared values, harmless, tested); `docs/design/COMPONENTS-SPEC.md` §3.1 carries it as the third rule (`two rules` → `three`), its Gaps row notes `/first-visit`'s 16 px button → next field gap (the page's `.field{margin:0 0 16px}` rhythm; ≥8 px, row 5 holds) while `/register` and `/account` measure 8 px, and §6.1's button quote carries the new selector. `installer/embed_first_visit.py` re-embedded `web/odile.css` into the signed installer and release `2026.12.29-1` was re-cut with a fresh stamp; the five bundle-digest homes, the pin and the runbook ledger paragraphs moved mechanically with it. No palette value, typeface, artwork or `docs/CLAIMS.md` sentence changed; the change is one sheet selector, one row clarification and the spec text. | Designer | verifier, t_fd8b4275 |

## Do / Don't

| Do | Don't |
|---|---|
| One filled button per screen; everything else quiet. | Two filled buttons, or a primary below the fold under ornament. |
| Paper `#EADFC4`, ink `#1C1813`, soft `#4A4136`, oxblood rules `#6E2A2A`. | Pure white `#FFF` or neutral black `#000`; both fight the paper. |
| One painting on a page: full-bleed on the waitlist page, framed on the home page, one contained detail band on the demo's verify and the demo sign-in; one painted head in the tab. | A second image on a page, a collage, a carousel, a second frame, a vignette, a gold border. |
| The wordmark alone, live text in Cormorant 500. | A lockup, a monogram, a tagline beside it, or the wordmark set in a sans. |
| Put the trust moment above the fold on the tenant surfaces: no one at Odile holds the disk key, the seal is the key, there is no reboot wait, and a live grant is named on `/verify` by its id, expiry and key fingerprint. | Bury it under decoration or explain the flow with a disclaimer. |
| 44×44 px targets and a 2 px ink focus ring at 3 px offset. | 32 px links, `outline: none`, or focus signalled by colour alone. |
| Error text and the invalid underline in `--error`, with the message 8 px under the field. | A red fill, a red primary button, or an error carried only by colour. |
| Empty states with one sentence and one action (`No session yet.` in the terminal). | "No data", a shrug, or an empty panel with three competing actions. |
| Loading on paper with the wordmark and one status line; no blank white frame. | A spinner over a white screen, a skeleton shimmer, or a 4.4 s blank load. |
| The agent says *I*; the company says *Odile*; the owner is *you*. | "We" for the agent, emoji, exclamation marks or performed warmth. |
| Numbers that were measured; a target labelled target. | "Always-on", "99.9%", "full privacy", "unhackable". |
| Plain-text email first; one link; no image; no tracking pixel. | An HTML card with images, a web font, a second CTA or a pixel. |
| Captions and cards on paper; the voice is the caption. | Text over the UI, a dissolve, a zoom, a loop or a voiceover. |
| A link that is a link: ink, underlined, one action. | A filled button drawn as an image, or a link styled as a second primary. |
| One job per console view, the row's first cell as its link, and one secondary action at the row's end; a state chip carries its word. | A single scroll page with page-level destructive forms, a row with no destination, or a state carried by colour alone. |
| The confirmation removes the form and offers no control. | A remove link, a still-active form, or a "sign up again" button. |

The absolute prohibitions that have no pair: no nav on the waitlist page — the
home page's one header nav is the exception, and the home body has no second nav
except the footer's link row — no eyebrow, no artwork caption, no accent
colour; no email address in a link or a URL (the token does
that job); no saint on a page — the one painted head is the browser icon — no
crozier, Latin or feast-day promotion, and no blindness used as a metaphor; no
cookie or third-party request on a public page, and no inline or third-party
script.
