#!/usr/bin/env python3
"""Build the two quiet-split comps from template.html.

    /usr/bin/python3 docs/design/homepage-v3/build.py

Both states come from one template; only the door label, the door href and the
waitlist band differ. The comps are self-contained: the Cormorant subset is
copied from web/index.html and the Ruysch plate is inlined from
web/bg-ruysch.webp, so the page opens from disk with no request.
"""
import base64
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
FONT_SOURCE = REPO / "web" / "index.html"
PAINTING = REPO / "web" / "bg-ruysch.webp"


def font_face() -> str:
    source = FONT_SOURCE.read_text()
    match = re.search(r"@font-face\{.*?\}", source, re.S)
    if not match:
        raise SystemExit("no @font-face in web/index.html")
    return match.group(0)


def render(door_label: str, waitlist: str) -> str:
    template = (HERE / "template.html").read_text()
    painting = base64.b64encode(PAINTING.read_bytes()).decode()
    return (
        template.replace("__FONT__", font_face())
        .replace("__BG__", "data:image/webp;base64," + painting)
        .replace("__DOOR_LABEL__", door_label)
        .replace(
            "__DOOR_HREF__", "/register" if door_label == "Register" else "#waitlist"
        )
        .replace("__WAITLIST__", waitlist)
    )


def main() -> None:
    waitlist = (HERE / "waitlist.html").read_text()
    (HERE / "home-open.html").write_text(render("Register", ""))
    (HERE / "home-closed.html").write_text(render("Join waitlist", waitlist))
    print("wrote home-open.html and home-closed.html")


if __name__ == "__main__":
    main()
