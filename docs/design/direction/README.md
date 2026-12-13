# The direction comp — ODL-1052

Two comps of the surfaces Savio called dated — `/register`, `/first-visit` and
the landing they arrive from — drawn to the twelve convention rows, plus a
five-source measured benchmark and a before/after pair at 390 and 1440. Nothing
here is a production page; the choice between the two directions is ODL-1053's.

| Path | What it is |
|---|---|
| `build.py` | writes `states/a/`, `states/b/` and `before/` from the shipped bytes and the two directions' CSS |
| `probe.py` | renders every state at 1440×900, 390×844 and 320×640 (overflow only) and writes `probe.json` — geometry, contrast off the composited pixel, target sizes, tab order, the twelve rows |
| `vision.py` | the model split's calls: Qwen3-VL-30B-A3B-Instruct for `/register` and `/first-visit`, `claude-sonnet-5-5` for the landing pairwise, `claude-opus-5-5` for one defect pass per direction |
| `report.py` | renders `REPORT.md` from the three JSON records; every number in the report is read, not typed |
| `references.json` | the five named sources with URLs, both viewports, a borrow line and a reject line |
| `references/` | the five sources' own frames at 1440 and 390 |
| `states/{a,b}/` | the two directions, one file per state |
| `before/` | today's `web/register.html`, `web/first-visit.html` and `web/index.html` with their slots filled |
| `screenshots/{a,b,before}/` | one viewport frame per state per width |
| `vision/raw.json` | what each model said about which bytes |

Re-run:

```sh
/usr/bin/python3 docs/design/direction/build.py
/usr/bin/python3 docs/design/direction/probe.py
/usr/bin/python3 docs/design/direction/vision.py
/usr/bin/python3 docs/design/direction/report.py > docs/design/direction/REPORT.md
```

The decision, the measured reason and each direction's cost are in
`docs/design/DIRECTION-SPEC.md`.
