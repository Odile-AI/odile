# Homepage v3 — the quiet split, Designer's comp

The comp for `web/home.html`, cut 2 December 2026 after Savio's 09:02 correction
of the editorial page ("ugly", "noise") and the round-1 vision pass on the v3
draft. Direction A of `t_10711dfd`; the spec is
[`../HOMEPAGE-SPEC.md`](../HOMEPAGE-SPEC.md); the sheet is
`BRAND.md` §The landing page. The copy is `docs/product/HOMEPAGE.md` v1.5
(`4134a813…`, §4.3/§4.4 record the `H2` + `L1` placement the Product Lead
confirmed on `t_77d10dfd`; v1.5 moves §4.5's W2 line and §5's W2 row to
`confirm your email`, the page's word since ODL-1006, and §7's waitlist
sentence with them);
no sentence on the page is outside its §4.

## What is here

| File | What it is |
|---|---|
| `template.html` | the one template both door states are built from — no slot is hard-coded |
| `waitlist.html` | the closed door's band, injected as `__WAITLIST__` |
| `build.py` | renders `home-open.html` / `home-closed.html`; copies the Cormorant subset out of `web/index.html` and inlines `web/bg-ruysch.webp` as a data URI |
| `home-open.html`, `home-closed.html` | the two comps, self-contained: they open from disk with no request |
| `probe.py` → `probe.json` | the measurement record: geometry, wrap, targets, contrast sampled off the render, keyboard walk, resources, each state's named reference pair (`references`, `checks.reference_missing`) — and copy provenance: every prose string against `docs/product/HOMEPAGE.md`, every label against its §5 furniture row (`prose_not_in_deck: []` in both states) |
| `shoot.py` → `shots/` | the 1440/390/320 frames, viewport and full page, both states |
| `vision/raw.json` | the public-page model pass on **this comp** (Sonnet 5.5 pairwise, both orders; one Opus 5.5 defect list) |
| `vision/raw-round1.json` … `-round3.json` | the same pass on each earlier cut, kept so every fix can be traced to the defect it answers |

```sh
/usr/bin/python3 docs/design/homepage-v3/build.py
/usr/bin/python3 docs/design/homepage-v3/probe.py > docs/design/homepage-v3/probe.json
/usr/bin/python3 docs/design/homepage-v3/shoot.py
```

`shoot.py` needs Playwright for `/usr/bin/python3` and the Chromium at
`/root/.hermes/tools/chromium-1208/chrome-linux64/chrome`; change `CHROME` in
`shoot.py` and `probe.py` if the binary moves.

## The shots are untracked on purpose

`shoot.py` writes PNGs into `shots/` beside `probe.json`. They are **not**
committed: `docs/design/homepage-v3/shots/` is a working directory, and the
leak scanner reads PNG bytes as text. The card's rendered record lives at
`docs/brand/shots/homepage-v3/` (HQ-only), and `probe.json` — the numbers, not
the pixels — is the committed evidence. A clone that runs `shoot.py` gets the
same frames back because the comps are self-contained.

Frame names: `<state>-<width>.png` is exactly the viewport (1440 × 900,
390 × 844, 320 × 640), `<state>-<width>-full.png` is exactly
`document.scrollHeight`. Every frame is `device_scale_factor` 1, so the frame
name is a true statement about the pixels; a scale-2 capture under a 390 name
would not be.

## What changed from the v3 draft, and why

The draft was calm but had no presence. The 2 December Opus defect list named
five things; four were real and are fixed here, one is the deck's and is
recorded in the spec §11.

| Defect (round 1) | Fix |
|---|---|
| A dead band of empty paper above and below the hero | The hero is content-height (618 px at 1440, was 836) with the copy and plate centred against each other; the plate grew 608 → 760 wide and the frame is an object, not a hairline |
| An awkward three-line headline wrap | `max-width: 15ch` + `text-wrap: balance` → two lines at every width from 320 to 1920 (measured) |
| The plate reading as a postage stamp | 4 px ink frame + 16 px `--card` mat (the draft's mat colour was an undefined `var(--card)`, so it painted nothing), the plate filling its column, its right edge on the same line as the header's door pair |
| Tiny CTAs | The landing's primary action is 12 px caps in a 52 px block (was 10 px in 46); `Live demo`'s underline no longer stretches the full phone width |
| The body serif reading like a fallback | Not fixed in CSS — it is the Linux leg of the platform text stack. The body was raised to 19 px at a 52 ch measure so it reads deliberately, and the open item is in the spec §11. |
| The key claim reading as fine print beside the plate (rounds 2–4) | The hero's notice is 18 px at ≥981 (16 px in one column, where the fold needs the room) — the sheet's body floor, 7.55:1, in the same role and colour. |

The one-frame-split idea, the four section compositions, the sand band, the
step definition list and the centred demo are v3's and are unchanged. Nothing
from the rejected first comp came back: no machine window, no section numbers,
no badge, no mono label, no certificate, no shadow, no accent rail.

## The model passes

Four runs: `raw-round1` on the draft, `raw-round2` on the re-cut before the wrap
and type fixes, `raw-round3` before the notice size, and `raw.json` on the comp
as shipped to the Builder. All are public pages only — the bench page the
editorial comp shipped (`docs/ops/homepage-v2/shots/live-1440-fold.png`) and
this comp — so Sonnet 5.5 and Opus 5.5 may see them. No tenant frame was sent;
tenant surfaces stay with Qwen3-VL.

Read them as the wave's rule says: **the pairwise number is a signal, the defect
list is the instruction.** The held page won both image orders in rounds 1–3
(7–5, then 7–6 twice); only the final run moved with the order — the recut
first, the held second, 6–7 both ways. Sonnet's *reason* did not move: the held
page has the presence, this comp has the hierarchy, and both are called abstract.
Opus held 4/10 and its list is stable. Five of its six remaining findings are
not the page's to change, and the spec §11.3 names each with its reason: no
product is visible and "full agent" is undefined (the Product Lead's answer), the
notice is the deck's `T1` verbatim, the text face is the platform stack, and the
two-row phone header is the script-free answer. The sixth — `Live demo`'s weight — is
a recorded Should: giving it a fill would put two primaries on the screen that
Direction A's grammar deliberately keeps to one.

## What this is not

- Not a shippable page: the Builder owns `web/home.html` (`t_a7052e95`).
- Not a new copy deck: every sentence is `docs/product/HOMEPAGE.md` §4 or a
  subset. The one open placement question is spec §11.1.
- Not a production flip: production's `/` stays the waitlist until Savio
  approves it (`HOMEPAGE.md` §10).
