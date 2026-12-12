#!/usr/bin/env python3
"""Build the two quiet-split comps from template.html.

    /usr/bin/python3 docs/design/homepage-v3/build.py

Both states come from one template; only the door label, the door href and the
waitlist band differ. Each state also carries the two references it was checked
against as `<meta name="reference">` in its own head (ODL-1022), so the pair is
readable from the comp rather than from a verdict.

The comps are self-contained: the Cormorant subset is copied from
web/index.html and the Ruysch plate is inlined from web/bg-ruysch.webp, so the
page opens from disk with no request.
"""
import base64
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
FONT_SOURCE = REPO / "web" / "index.html"
PAINTING = REPO / "web" / "bg-ruysch.webp"

# The two references each state was checked against before this cut (ODL-1022).
# Both are landing pages doing this page's job — one claim, one door — measured
# 12 December 2026 at 1440x900 and 390x844, device_scale_factor 1, after
# `document.fonts.ready`. The numbers behind each line are in
# `docs/evidence/design-quality-comp-disposition.md`; a re-measure replaces the
# value, it does not add a third key.
REFERENCES = {
    "vercel": "Vercel / (12 Dec 2026) — one claim at 64 px/1.0, 48 px at 390, "
              "with the door pair beside it: a quiet account link and one filled action",
    "linear": "Linear / (12 Dec 2026) — the claim as one sentence at 44 px, 24 px at 390, "
              "and one filled action in the fold at both widths, 0 px overflow",
}

# One pair per state, named. A surface with no pair is not ready.
PAIRS = {
    "open": ("vercel", "linear"),
    "closed": ("vercel", "linear"),
}

META_ANCHOR = '<meta name="color-scheme" content="light">'


def font_face() -> str:
    source = FONT_SOURCE.read_text()
    match = re.search(r"@font-face\{.*?\}", source, re.S)
    if not match:
        raise SystemExit("no @font-face in web/index.html")
    return match.group(0)


def named(html: str, state: str) -> str:
    """Write the state's two references into its own bytes; refuse a bare one."""
    pair = PAIRS.get(state)
    if not pair or len(pair) != 2 or any(key not in REFERENCES for key in pair):
        raise SystemExit(f"home-{state}: no named reference pair — the surface is "
                         "not ready (ODL-1022; docs/design/HOMEPAGE-SPEC.md)")
    if META_ANCHOR not in html:
        raise SystemExit(f"home-{state}: the template lost its color-scheme meta")
    tags = "".join(f'\n<meta name="reference" content="{REFERENCES[key]}">' for key in pair)
    return html.replace(META_ANCHOR, META_ANCHOR + tags, 1)


def render(door_label: str, waitlist: str, state: str) -> str:
    template = (HERE / "template.html").read_text()
    painting = base64.b64encode(PAINTING.read_bytes()).decode()
    html = (
        template.replace("__FONT__", font_face())
        .replace("__BG__", "data:image/webp;base64," + painting)
        .replace("__DOOR_LABEL__", door_label)
        .replace(
            "__DOOR_HREF__", "/register" if door_label == "Register" else "#waitlist"
        )
        .replace("__WAITLIST__", waitlist)
    )
    return named(html, state)


def main() -> None:
    waitlist = (HERE / "waitlist.html").read_text()
    (HERE / "home-open.html").write_text(render("Register", "", "open"))
    (HERE / "home-closed.html").write_text(render("Join waitlist", waitlist, "closed"))
    print("wrote home-open.html and home-closed.html, each with its reference pair")


if __name__ == "__main__":
    main()
