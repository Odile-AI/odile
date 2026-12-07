# First hour — the comp pack

The Designer's comp for `ODL-1001`; the spec is
[`../FIRST-HOUR-SPEC.md`](../FIRST-HOUR-SPEC.md). The build cards (`ODL-1002`,
`ODL-1003`) implement the states here; a `Brand: pass` names this directory and
the reviewed head.

| File | What it is |
|---|---|
| `build.py` | renders every state from one CSS system; the Cormorant subset is copied from `web/register.html`, so each HTML file opens from disk with no request. `PAIRS` writes each state's two references into its head as `<meta name="reference">`, and a state with no pair is refused |
| `states/<name>.html` | one file per state — 33 doors and answers, including every failure state in the card |
| `directions/` | the two directions: A (the letter) and B (the record) for the two anchor screens; B is chosen |
| `probe.py` → `probe.json` | the measurement record: overflow at 320/390/1440, h1 and action geometry, the one filled control per state, 44 px targets, contrast sampled off the render, tab order at 390, reduced motion, the copy census, and each state's named reference pair (`references`, `summary.reference_missing`) |
| `shoot.py` | writes the 1440/390 frames (HQ-only) under `docs/brand/shots/first-hour/` |
| `vision.py` → `vision/raw.json` | the Private TEE vision pass (Qwen3-VL-30B-A3B-Instruct only); no Frontier model sees a tenant or account surface |

```sh
/usr/bin/python3 docs/design/first-hour/build.py
/usr/bin/python3 docs/design/first-hour/probe.py > docs/design/first-hour/probe.json
/usr/bin/python3 docs/design/first-hour/shoot.py
/usr/bin/python3 docs/design/first-hour/vision.py docs/.../account-ready-1440.png
```

## The shot directory is untracked on purpose

The frames land under `docs/brand/shots/first-hour/` — HQ-only, beside the six
reference frames — because `tools/leak_scan.py` reads binary as text and a PNG
in the public tree fails the gate. `probe.json` is the committed record: a
clone that runs `shoot.py` gets the same frames back, because every state is a
self-contained page. Frame names: `<state>-<width>.png` is exactly the
viewport (1440 × 900, 390 × 844); `-full.png` is exactly
`document.scrollHeight`; every frame is `device_scale_factor` 1.

## The direction

`states/` is direction **B, the record**: the account's machine record is one
`--card` panel beside the state at ≥980 and under the action at 390. Direction
A (`directions/a-*.html`) names the machine in the lede and has no panel. B is
chosen because the first screen then carries the product (address, trial, state,
report) and not only its description; the spec §3 records the reference rows
copied and rejected.
