#!/usr/bin/env python3
"""Measure the admin-console comp: overflow, geometry, targets, focus, contrast, copy.

    /usr/bin/python3 docs/design/admin-console/probe.py > docs/design/admin-console/probe.json

Contrast is measured on the render, not read off the token table: every glyph is
made transparent, the page is shot, and the modal pixel behind each role's own
box is sampled. The copy census resolves every visible prose string against the
tree's own approved sources (the console spec, CLAIMS.md, BRAND.md, app.py,
web/admin.html and the email templates); the spec carries the comp's microcopy.
Every state's two references are read from its own `<meta name="reference">`
head, so a comp with no named pair is visible in the measurement.
"""
import asyncio
import json
import pathlib
import re
from collections import Counter

from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
STATES = sorted(p.stem for p in (HERE / "states").glob("*.html"))
DIRECTIONS = sorted(p.stem for p in (HERE / "directions").glob("*.html"))
WIDTHS = ((1440, 900), (390, 844), (320, 640))
REF_META = re.compile(r'<meta name="reference" content="([^"]+)">')

GEOMETRY = """() => {
  const box = (s) => { const e=document.querySelector(s); if(!e) return null;
    const b=e.getBoundingClientRect();
    return [Math.round(b.left),Math.round(b.top+scrollY),Math.round(b.width),Math.round(b.height)]; };
  const cs = (e) => e ? getComputedStyle(e) : null;
  const visible = e => {const r=e.getBoundingClientRect(); return r.width>0&&r.height>0&&r.left>=0;};
  const buttons = [...document.querySelectorAll('button')].filter(visible)
    .map(e=>{const r=e.getBoundingClientRect();const c=getComputedStyle(e);
      return {name:(e.innerText||'').trim().slice(0,32), w:Math.round(r.width), h:Math.round(r.height),
              y:Math.round(r.top+scrollY), fill:c.backgroundColor};});
  const filled = buttons.filter(b=>b.fill==='rgb(28, 24, 19)');
  const controls = [...document.querySelectorAll('a, button, input, select')]
    .filter(visible).map(e=>{const r=e.getBoundingClientRect();
      return {name:(e.innerText||e.name||e.id||'').trim().slice(0,32),
              w:Math.round(r.width), h:Math.round(r.height),
              tag:e.tagName};});
  const fields = [...document.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(visible)
    .map(e=>{const r=e.getBoundingClientRect();const d=e.getAttribute('aria-describedby');
      const err=d?document.getElementById(d):null;const eb=err?err.getBoundingClientRect():null;
      return {name:e.name||e.id, h:Math.round(r.height),
      label:(document.querySelector('label[for="'+e.id+'"]')||{}).innerText||null,
      invalid:e.getAttribute('aria-invalid'), describedby:e.getAttribute('aria-describedby'),
      err_gap:eb?Math.round(eb.top-r.bottom):null,
      err_box:eb?[Math.round(eb.left),Math.round(eb.top+scrollY),Math.round(eb.width),Math.round(eb.height)]:null,
      value:(e.value||'').slice(0,40)};});
  const th = [...document.querySelectorAll('th')];
  const tabs = [...document.querySelectorAll('.tabs a')];
  // The filter bar is the GET form; the Invitations view's mint is also a
  // `.filters` POST form, so a bare `.filters` picks the wrong band.
  const filterForm = document.querySelector('form.filters[method="get"]')
    || document.querySelector('form.filters:not([method="post"])');
  const boxEl = (e) => { if(!e) return null; const b=e.getBoundingClientRect();
    return [Math.round(b.left),Math.round(b.top+scrollY),Math.round(b.width),Math.round(b.height)]; };
  return {
    viewport:[innerWidth,innerHeight],
    scrollW:document.documentElement.scrollWidth,
    clientW:document.documentElement.clientWidth,
    scrollH:document.body.scrollHeight,
    h1: document.querySelector('h1') ? {text:document.querySelector('h1').textContent.replace(/\\s+/g,' ').trim(),
              size:cs(document.querySelector('h1')).fontSize, lh:cs(document.querySelector('h1')).lineHeight,
              family:cs(document.querySelector('h1')).fontFamily.split(',')[0], box:box('h1')} : null,
    tabs: tabs.map(e=>({text:(e.innerText||'').trim(), current:e.getAttribute('aria-current'),
             box:(()=>{const b=e.getBoundingClientRect();return [Math.round(b.left),Math.round(b.top+scrollY),Math.round(b.width),Math.round(b.height)]})()})),
    counts: box('.counts'),
    filters: boxEl(filterForm),
    filter_form: filterForm ? {method:filterForm.method, action:filterForm.getAttribute('action'),
        label:filterForm.getAttribute('aria-label'),
        inputs:[...filterForm.querySelectorAll('input,select')].map(i=>i.name)} : null,
    table: document.querySelector('table') ? {box:box('table'), rows:document.querySelectorAll('tbody tr').length,
        caption:(document.querySelector('caption')||{}).textContent||null,
        th_scope:th.filter(t=>t.getAttribute('scope')==='col').length, th:th.length} : null,
    pager: box('.pager'),
    record: box('.record'),
    buttons, filledCount: filled.length, controls,
    small: controls.filter(c=>c.h<43.5||c.w<43.5),
    fields,
    h1count: document.querySelectorAll('h1').length,
    scripts: document.querySelectorAll('script').length,
    imgs: document.querySelectorAll('img').length,
    alerts: document.querySelectorAll('[role=alert]').length,
    statuses: document.querySelectorAll('[role=status]').length,
    ext: [...document.querySelectorAll('[src],[href]')].map(e=>e.getAttribute('src')||e.getAttribute('href'))
      .filter(u=>u && /^https?:/.test(u)),
    fonts: document.fonts.size,
    rootFont: getComputedStyle(document.documentElement).fontSize,
  };
}"""

FOCUS_JS = """() => {const e=document.activeElement;
  if(!e || e===document.body) return ['BODY','', '', '']; const c=getComputedStyle(e);
  return [e.tagName,(e.innerText||e.name||e.id||'').trim().slice(0,28),
          c.outlineWidth, c.outlineStyle];}"""

# At 200 % text the table stacks: the header row is moved off-canvas, so the
# `th` role has no box on the image. The same role is then the 13 px label the
# stacked cell paints in its own `::before`; its colour is read from the
# pseudo-element and its background from the cell's own box.
LABEL_JS = """() => {
  const td = [...document.querySelectorAll('td[data-label]')]
    .find(e => (e.getAttribute('data-label') || '').length);
  if(!td) return null;
  const b=td.getBoundingClientRect();
  if(!b.width||!b.height) return null;
  const c=getComputedStyle(td,'::before');
  return {rect:[Math.round(b.left),Math.round(b.top+scrollY),
                Math.round(b.width),Math.round(b.height)], colour:c.color};}"""

CONTRAST_ROLES = [
    ("h1", "h1"), (".counts", "counts"), (".note", "note"),
    ("caption", "caption"), ("th", "table-label"), ("td", "table-cell"),
    (".chip.ok", "chip-ok"), (".chip.bad", "chip-bad"),
    (".chip.pending", "chip-pending"), ("a.row-link", "row-link"),
    ("a.rowaction", "row-action"), (".pager a", "pager-link"),
    ("button:not(.secondary)", "primary-label"), ("button.secondary", "secondary-label"),
    ("a.quiet", "quiet-label"), ("label", "field-label"),
    (".err", "error-line"), ("p.ok", "ok-line"), (".notice", "notice"),
    (".record dt", "record-label"), (".record dd", "record-value"),
    (".record dd.identity", "identity"), (".backup", "backup-line"),
    (".foot a", "foot-link"),
]


async def sample_backgrounds(page, roles):
    hidden = await page.add_style_tag(content="*{color:transparent!important;text-decoration-color:transparent!important;caret-color:transparent!important}*::before,*::after{color:transparent!important;text-decoration-color:transparent!important}")
    await page.wait_for_timeout(80)
    png = await page.screenshot(full_page=True)
    # Removing the tag is the revert: no residual `!important` rule may outlive
    # the shot, or a later `getComputedStyle(…, '::before')` reads the reset.
    await hidden.evaluate("e => e.remove()")
    from io import BytesIO
    from PIL import Image
    im = Image.open(BytesIO(png)).convert("RGB")
    out = {}
    for name, info in roles.items():
        if not info.get("rect"):
            out[name] = None
            continue
        x, y, w, h = info["rect"]
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(im.width, x + max(1, w)), min(im.height, y + max(1, h))
        if x1 <= x0 or y1 <= y0:
            out[name] = None
            continue
        crop = im.crop((x0, y0, x1, y1))
        out[name] = Counter(crop.getdata()).most_common(1)[0][0]
    return out


def lum(rgb):
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def parse(css):
    nums = [int(float(x)) for x in re.findall(r"[\d.]+", css)[:3]]
    return tuple(nums)


COPY_JS = """() => {
  const norm = (t) => t.replace(/\\s+/g, ' ').trim();
  const prose = [];
  for (const e of document.querySelectorAll('p, h1, h2, caption')) {
    if (e.querySelector('p, h1, h2')) continue;
    prose.push(norm(e.innerText || e.textContent));
  }
  const labels = [...document.querySelectorAll('a, button, label, dt, th')]
    .filter(e => !e.querySelector('a, button'))
    .map(e => norm(e.innerText || e.textContent)).filter(t => t.length > 0);
  return {prose, labels};
}"""

SOURCES = ["docs/design/ADMIN-CONSOLE-SPEC.md", "docs/CLAIMS.md", "BRAND.md",
           "app.py", "web/admin.html"]
SOURCE_GLOBS = ["web/*.html", "templates/emails/*.txt"]
VALUES = [
    (re.compile(r"\{\{[A-Za-z_]+\}\}"), " "),
    (re.compile(r"https?://\S+"), " "),
    (re.compile(r"/[a-z][a-z0-9/<>{}-]*"), " "),
    (re.compile(r"[\w.+-]+@[\w.-]+"), " "),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\b"), " "),
    (re.compile(r"\b\d{2}:\d{2}:\d{2}\b"), " "),
    (re.compile(r"\b\d{1,2} (january|february|march|april|may|june|july|august|september|"
                r"october|november|december) \d{4}\b"), " "),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), " "),
    (re.compile(r"\$[\d.]+"), " "),
    (re.compile(r"[\u201c\u201d\"]"), ""),
    (re.compile(r"\b\d+[a-z]?\b"), " n "),
    (re.compile(r"[0-9a-f]{6,}"), " "),
    (re.compile(r"%d"), " n "),
]
TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> str:
    text = text.lower().replace("\\", "").replace("'", "").replace("\u2019", "")
    for rx, rep in VALUES:
        text = rx.sub(rep, text)
    return " ".join(TOKEN.findall(text))


def find(rel: str) -> pathlib.Path | None:
    path = REPO / rel
    return path if path.exists() else None


def load_sources() -> str:
    chunks = []
    for rel in SOURCES:
        path = find(rel)
        if path is not None:
            chunks.append(path.read_text())
    for pattern in SOURCE_GLOBS:
        for path in sorted(REPO.glob(pattern)):
            chunks.append(re.sub(r"<[^>]+>", " ", path.read_text(errors="replace")))
    return tokens(" ".join(chunks))


SOURCE = load_sources()


def copy_census(prose, labels):
    def sentences(text):
        return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    def missing(items):
        out = []
        for whole in items:
            for t in sentences(whole):
                needle = tokens(t)
                if len(needle) < 2:
                    continue
                if needle in SOURCE:
                    continue
                out.append(t)
        return out
    return {"prose_not_in_sources": missing(prose),
            "labels_not_in_sources": missing(labels)}


async def main() -> None:
    out = {"states": {}, "directions": {}, "contrast": {}, "checks": {},
           "copy": {}, "references": {}}
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=CHROME,
            args=["--no-sandbox", "--force-color-profile=srgb", "--disable-lcd-text",
                  "--font-render-hinting=none"],
        )
        for name in STATES:
            out["references"][name] = REF_META.findall(
                (HERE / "states" / f"{name}.html").read_text())
            out["states"][name] = {}
            for width, height in WIDTHS:
                page = await browser.new_page(viewport={"width": width, "height": height},
                                              device_scale_factor=1)
                await page.goto((HERE / "states" / f"{name}.html").as_uri())
                await page.evaluate("document.fonts.ready")
                await page.wait_for_timeout(120)
                g = await page.evaluate(GEOMETRY)
                g["overflow"] = g["scrollW"] - g["clientW"]
                out["states"][name][str(width)] = g
                if width == 390:
                    await page.keyboard.press("Tab")
                    await page.wait_for_timeout(40)
                    stops = [await page.evaluate(FOCUS_JS)]
                    for _ in range(80):
                        await page.keyboard.press("Tab")
                        await page.wait_for_timeout(15)
                        stop = await page.evaluate(FOCUS_JS)
                        if stop[0] == "BODY" or stop == stops[0]:
                            break
                        stops.append(stop)
                    out["checks"].setdefault("tab_order", {})[name] = stops
                await page.close()

            page = await browser.new_page(viewport={"width": 1440, "height": 900},
                                          device_scale_factor=1)
            await page.goto((HERE / "states" / f"{name}.html").as_uri())
            await page.evaluate("document.fonts.ready")
            await page.wait_for_timeout(120)
            roles = {}
            for sel, label in CONTRAST_ROLES:
                info = await page.evaluate(
                    """(s) => {const e=document.querySelector(s); if(!e) return null;
                       const b=e.getBoundingClientRect(); if(!b.width||!b.height) return null;
                       return {rect:[Math.round(b.left),Math.round(b.top+scrollY),
                                     Math.round(b.width),Math.round(b.height)],
                               colour:getComputedStyle(e).color};}""", sel)
                if info:
                    info["label"] = label
                    roles[label] = info
            bgs = await sample_backgrounds(page, roles)
            # A role moved off-canvas (the stacked table's header row at
            # 200 % text) has a box but no pixel: re-read the same role from
            # the stacked cell's own label before recording a null.
            if bgs.get("table-label") is None:
                info = await page.evaluate(LABEL_JS)
                if info:
                    info["label"] = "table-label"
                    roles["table-label"] = info
                    bgs = await sample_backgrounds(page, roles)
            out["contrast"][name] = {}
            for label, info in roles.items():
                bg = bgs.get(label)
                out["contrast"][name][label] = {
                    "fg": info["colour"],
                    "bg": "#%02X%02X%02X" % bg if bg else None,
                    "ratio": round(ratio(parse(info["colour"]), bg), 2) if bg else None,
                }
            copy = await page.evaluate(COPY_JS)
            out["copy"][name] = copy_census(copy["prose"], copy["labels"])
            await page.close()

        for name in DIRECTIONS:
            out["directions"][name] = {}
            for width, height in ((1440, 900), (390, 844)):
                page = await browser.new_page(viewport={"width": width, "height": height},
                                              device_scale_factor=1)
                await page.goto((HERE / "directions" / f"{name}.html").as_uri())
                await page.evaluate("document.fonts.ready")
                await page.wait_for_timeout(120)
                g = await page.evaluate(GEOMETRY)
                g["overflow"] = g["scrollW"] - g["clientW"]
                if name.startswith("b-"):
                    g["delete_form_y"] = await page.evaluate(
                        "() => {const f=document.querySelector('#delete form');if(!f) return null;"
                        "const b=f.getBoundingClientRect();return Math.round(b.top+scrollY);}")
                    g["accounts_table_y"] = await page.evaluate(
                        "() => {const t=document.querySelector('#accounts');if(!t) return null;"
                        "const b=t.getBoundingClientRect();return Math.round(b.top+scrollY);}")
                out["directions"][name][str(width)] = g
                await page.close()

        page = await browser.new_page(viewport={"width": 390, "height": 844},
                                      device_scale_factor=1, reduced_motion="reduce")
        await page.goto((HERE / "states" / "accounts-eleven.html").as_uri())
        await page.wait_for_timeout(120)
        out["checks"]["reduced_transition"] = await page.evaluate(
            "getComputedStyle(document.querySelector('button.secondary')).transitionDuration")
        out["checks"]["reduced_scroll"] = await page.evaluate(
            "getComputedStyle(document.documentElement).scrollBehavior")
        await page.close()

        # The filter contract: every sort/pager link preserves q and state.
        page = await browser.new_page(viewport={"width": 1440, "height": 900},
                                      device_scale_factor=1)
        await page.goto((HERE / "states" / "accounts-filter-live.html").as_uri())
        await page.wait_for_timeout(80)
        out["checks"]["filter_contract"] = await page.evaluate(
            """() => ({sort_hrefs:[...document.querySelectorAll('th a')].map(a=>a.getAttribute('href')),
                       clear:[...document.querySelectorAll('a.quiet')].map(a=>a.getAttribute('href')),
                       form:(()=>{const f=document.querySelector('form.filters[method="get"]');return {
                             method:f.method, action:f.getAttribute('action'),
                             names:[...f.querySelectorAll('[name]')].map(e=>e.name)};})()})""")
        await page.close()
        await browser.close()

    lows = []
    for state, roles in out["contrast"].items():
        for role, m in roles.items():
            if m["ratio"] is not None and m["ratio"] < 4.5 and role not in ("h1",):
                lows.append([state, role, m["ratio"], m["fg"], m["bg"]])
    large_lows = [[s, r, m["ratio"]] for s, roles in out["contrast"].items()
                  for r, m in roles.items() if r == "h1" and m["ratio"] is not None and m["ratio"] < 3.0]
    over = [[s, str(w), g["overflow"]] for s, ws in out["states"].items()
            for w, g in ws.items() if g["overflow"] > 0]
    small = [[s, str(w), c["tag"], c["name"], c["w"], c["h"]] for s, ws in out["states"].items()
             for w, g in ws.items() if w in ("390", "320") for c in g["small"]]
    table_bad = []
    for s, ws in out["states"].items():
        for w, g in ws.items():
            if g["table"] and (g["table"]["th_scope"] != g["table"]["th"] or not g["table"]["caption"]):
                table_bad.append([s, w, g["table"]])
    out["summary"] = {
        "states": len(STATES),
        "measured_frames": len(STATES) * len(WIDTHS),
        "committed_frames": len(STATES) * 2,
        "contrast_below_4_5": lows,
        "h1_below_3": large_lows,
        "overflow": over,
        "targets_under_44": small,
        "filled_control_over_one": [[s, str(w), g["filledCount"]] for s, ws in out["states"].items()
                                    for w, g in ws.items() if g["filledCount"] > 1],
        "scripts": sorted({g["scripts"] for ws in out["states"].values() for g in ws.values()}),
        "h1_missing": [s for s, ws in out["states"].items() if ws["1440"]["h1count"] != 1],
        "table_bad": table_bad,
        "copy_missing": {s: v for s, v in out["copy"].items()
                         if v["prose_not_in_sources"] or v["labels_not_in_sources"]},
        "reference_missing": [s for s, refs in out["references"].items() if len(refs) != 2],
        "filter_param_missing": [[s, w, g["filter_form"]["inputs"]]
                                 for s, ws in out["states"].items() for w, g in ws.items()
                                 if g["filter_form"] and not g["filter_form"]["inputs"]],
        "focus_not_ringed": {s: [stop for stop in stops
                                 if stop[0] not in ("BODY",) and stop[2] not in ("2px",)]
                             for s, stops in out["checks"].get("tab_order", {}).items()},
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
