#!/usr/bin/env python3
"""Measure the comp without eyes: overflow, wrap, targets, landmarks, contrast.

    /usr/bin/python3 docs/design/homepage-v3/probe.py > docs/design/homepage-v3/probe.json

Contrast is measured on the rendered page, not read off the token table: the
text is made transparent, the pixel behind each role's own box is sampled, and
the ratio is computed against that pixel with the role's computed colour. Each
state's two named references (ODL-1022) are read out of its own
`<meta name="reference">` head into `references`, and a state without a pair
appears in `checks.reference_missing`.
"""
import asyncio
import json
import pathlib
import re
from collections import Counter

from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
WIDTHS = (320, 360, 390, 560, 820, 980, 981, 1024, 1280, 1440)

GEOMETRY = """() => {
  const box = (s) => { const e=document.querySelector(s); if(!e) return null;
    const b=e.getBoundingClientRect();
    return [Math.round(b.left),Math.round(b.top+scrollY),Math.round(b.width),Math.round(b.height)]; };
  const lines = (s) => { const e=document.querySelector(s); if(!e) return null;
    const g=document.createRange(); g.selectNodeContents(e);
    return [...g.getClientRects()].map(x=>Math.round(x.width)); };
  const text = (s) => { const e=document.querySelector(s); return e?e.textContent.replace(/\\s+/g,' ').trim():null; };
  const controls = [...document.querySelectorAll('a,button,input')]
    .filter(e=>{const r=e.getBoundingClientRect(); return r.width>0 && r.height>0;})
    .map(e=>{const r=e.getBoundingClientRect();
      return {name:(e.innerText||e.name||e.tagName).trim().slice(0,28),
              w:Math.round(r.width),h:Math.round(r.height),
              x:Math.round(r.left),y:Math.round(r.top+scrollY)};});
  const regions = [...document.querySelectorAll('main section')].map(s=>{
    const id=s.getAttribute('aria-labelledby');
    return [id, !!(id && document.getElementById(id))];});
  const h1=document.querySelector('h1');
  return {
    viewport:[innerWidth,innerHeight],
    scrollW:document.documentElement.scrollWidth,
    scrollH:document.body.scrollHeight,
    header:box('.masthead'), hero:box('.hero'), plate:box('.plate'), plateImg:box('.plate img'),
    h1:box('h1'), h1lines:lines('h1'), h1size:getComputedStyle(h1).fontSize,
    lede:box('.lede'), ledeLines:lines('.lede'), trust:box('.trust'),
    actions:box('.actions'), btn:box('.btn'), btnFont:getComputedStyle(document.querySelector('.btn')).fontSize,
    own:box('.own'), steps:box('.steps'), band:box('.band'), demo:box('.demo'),
    wait:box('#waitlist'), foot:box('footer'),
    h1count:document.querySelectorAll('h1').length,
    regions, controls,
    small:controls.filter(c=>c.h<43.5||c.w<43.5),
    scripts:document.querySelectorAll('script').length,
    imgs:document.querySelectorAll('img').length,
    ext:[...document.querySelectorAll('[src],[href]')]
        .map(e=>e.getAttribute('src')||e.getAttribute('href'))
        .filter(u=>u&&/^https?:/.test(u)),
    fonts:document.fonts.size,
  };
}"""

CONTRAST = """() => {
  const roles = [['h1','h1'],['.lede','.lede'],['.trust','.trust'],
    ['.kicker','.kicker'],['.display','.display'],['.own .facts .lede-fact','.lede-fact'],
    ['.own .facts p:not(.lede-fact)','fact'],['.step h3','.step-h3'],['.step p','.step-p'],
    ['.band .display','.band-display'],['.band .proof-body p','.band-p'],
    ['.demo p:not(.caveat)','.demo-p'],['.demo .caveat','.caveat'],
    ['.btn','.btn'],['.quiet','.quiet'],['.ghost','.ghost'],
    ['.nav a','.nav'],['.door .enter','.door-enter'],['.foot a','.foot-a']];
  const out = {};
  for (const [sel,name] of roles) {
    const e = document.querySelector(sel); if(!e) continue;
    const b = e.getBoundingClientRect();
    out[name] = {rect:[Math.round(b.left),Math.round(b.top+scrollY),Math.round(b.width),Math.round(b.height)],
                 colour:getComputedStyle(e).color,
                 bg:getComputedStyle(e).backgroundColor};
  }
  const img = document.querySelector('.plate img');
  if (img) { out['plate-mat'] = {colour:null, bg:getComputedStyle(img).backgroundColor,
    border:getComputedStyle(img).borderTopColor}; }
  return out;
}"""


# The deck's furniture row (`docs/product/HOMEPAGE.md` §5, last row): the only
# strings on the page that are labels rather than sentences. Everything else in
# a <p>, <h1>, <h2>, <h3>, <title> or meta description has to be the deck's own
# words, so a paraphrase fails here instead of at the claims review.
FURNITURE = {
    "odile", "how it works", "privacy", "faq", "register", "join waitlist",
    "sign in", "live demo", "your own computer", "how it works",
    "confidential computing", "open the demo", "email address", "terms",
    "status", "verify", "join the waitlist", "skip to content",
}
DECK_NAME = ("docs", "product", "HOMEPAGE.md")


def find_deck() -> pathlib.Path | None:
    """The copy deck, without naming an operator checkout: walk up from the comp.

    The deck is HQ-only, so it is not in this branch's tree — it is one or more
    levels above the worktree. A clone that has neither gets `deck: absent` and
    the provenance rows stay empty, which is the honest answer, not a pass.
    """
    for parent in (HERE, *HERE.parents):
        candidate = parent.joinpath(*DECK_NAME)
        if candidate.exists():
            return candidate
    return None


DECK = find_deck()

# Each state's two named references, read from its own head (ODL-1022), so a
# comp carrying no pair is visible in the measurement rather than in prose.
REF_META = re.compile(r'<meta name="reference" content="([^"]+)">')

COPY_JS = """() => {
  const norm = (t) => t.replace(/\s+/g, ' ').replace(/\u2192/g, '').trim();
  const prose = [...document.querySelectorAll('p, h1, h2, h3, title')]
    .filter(e => !e.querySelector('a, button, input, label'))
    .map(e => norm(e.textContent)).filter(t => t.length > 0);
  for (const m of document.querySelectorAll('meta[name=description], meta[property="og:description"]'))
    prose.push(norm(m.getAttribute('content') || ''));
  const labels = [...document.querySelectorAll('a, button, label, .door a')]
    .map(e => norm(e.textContent)).filter(t => t.length > 0);
  return {prose, labels};
}"""


def copy_provenance(prose: list[str], labels: list[str]) -> dict:
    """Every prose string is in the deck; every label is in the deck's furniture row."""
    if DECK is None:
        return {"deck": "absent (HQ-only)", "prose_not_in_deck": [], "labels_not_in_deck": []}
    deck = " ".join(DECK.read_text().lower().split())
    out_prose, out_labels = [], []
    for t in prose:
        low = " ".join(t.lower().split())
        if low not in deck:
            out_prose.append(t)
    for t in labels:
        low = " ".join(t.lower().split())
        if low not in FURNITURE and low not in deck:
            out_labels.append(t)
    return {"deck": "docs/product/HOMEPAGE.md", "prose_not_in_deck": out_prose,
            "labels_not_in_deck": out_labels}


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
    nums = [int(x) for x in css.replace("rgba(", "").replace("rgb(", "").rstrip(")").replace(",", " ").split()]
    return tuple(nums[:3])


async def sample_backgrounds(page, roles):
    """Hide every glyph, shoot the page, and read the modal pixel behind each box."""
    await page.add_style_tag(
        content="*{color:transparent!important;text-decoration-color:transparent!important}"
    )
    await page.wait_for_timeout(120)
    png = await page.screenshot(full_page=True)
    await page.add_style_tag(content="*{color:revert!important;text-decoration-color:revert!important}")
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
        counts = Counter(crop.getdata())
        out[name] = counts.most_common(1)[0][0]
    return out


async def main() -> None:
    out = {"widths": {}, "checks": {}, "contrast": {}, "references": {}}
    for state in ("open", "closed"):
        out["references"][state] = REF_META.findall(
            (HERE / f"home-{state}.html").read_text())
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=CHROME,
            args=["--no-sandbox", "--force-color-profile=srgb", "--disable-lcd-text",
                  "--font-render-hinting=none"],
        )
        for state in ("open", "closed"):
            out["widths"][state] = {}
            for width in WIDTHS:
                page = await browser.new_page(
                    viewport={"width": width, "height": 900 if width > 560 else 844},
                    device_scale_factor=1,
                )
                await page.goto((HERE / f"home-{state}.html").as_uri())
                await page.evaluate("document.fonts.ready")
                await page.wait_for_timeout(250)
                g = await page.evaluate(GEOMETRY)
                g["overflow"] = g["scrollW"] - g["viewport"][0]
                out["widths"][state][width] = g
                await page.close()

        page = await browser.new_page(viewport={"width": 1440, "height": 900},
                                      device_scale_factor=1)
        await page.goto((HERE / "home-open.html").as_uri())
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(250)
        await page.keyboard.press("Tab")
        await page.wait_for_timeout(80)
        out["checks"]["first_focus"] = await page.evaluate(
            """() => {const e=document.activeElement;const c=getComputedStyle(e);
                 const b=e.getBoundingClientRect();
                 return {tag:e.tagName,text:(e.innerText||'').trim(),outline:[c.outlineWidth,c.outlineStyle,c.outlineColor],
                         offset:c.outlineOffset,box:[Math.round(b.width),Math.round(b.height)],
                         top:Math.round(b.top)};}"""
        )
        # every tab stop, in order (the skip link is already focused)
        stops = [[
            out["checks"]["first_focus"]["tag"],
            out["checks"]["first_focus"]["text"][:24],
            out["checks"]["first_focus"]["outline"][0],
        ]]
        for _ in range(24):
            await page.keyboard.press("Tab")
            stops.append(await page.evaluate(
                """() => {const e=document.activeElement;
                     return [e.tagName,(e.innerText||e.name||'').trim().slice(0,24),
                             getComputedStyle(e).outlineWidth];}"""
            ))
        out["checks"]["tab_order"] = stops
        out["checks"]["resources"] = await page.evaluate(
            "performance.getEntriesByType('resource').map(r=>r.name).filter(n=>!/^data:/.test(n))"
        )
        out["checks"]["cookies"] = await page.evaluate("document.cookie")
        roles = await page.evaluate(CONTRAST)
        bgs = await sample_backgrounds(page, roles)
        for name, info in roles.items():
            out["contrast"][name] = {
                "fg": info.get("colour"),
                "bg": "#%02X%02X%02X" % bgs[name] if bgs.get(name) else None,
                "ratio": round(ratio(parse(info["colour"]), bgs[name]), 2)
                if info.get("colour") and bgs.get(name) else None,
            }
        await page.close()

        page = await browser.new_page(viewport={"width": 390, "height": 844},
                                      device_scale_factor=1, reduced_motion="reduce")
        await page.goto((HERE / "home-open.html").as_uri())
        await page.wait_for_timeout(200)
        out["checks"]["reduced_transition"] = await page.evaluate(
            "getComputedStyle(document.querySelector('.btn')).transitionDuration"
        )
        out["checks"]["reduced_scroll"] = await page.evaluate(
            "getComputedStyle(document.documentElement).scrollBehavior"
        )
        await page.close()

        for state in ("open", "closed"):
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            await page.goto((HERE / f"home-{state}.html").as_uri())
            await page.wait_for_timeout(200)
            copy = await page.evaluate(COPY_JS)
            out["checks"][f"copy_{state}"] = copy_provenance(
                copy["prose"], copy["labels"])
            await page.close()
        out["checks"]["reference_missing"] = [
            state for state, refs in out["references"].items() if len(refs) != 2]
        await browser.close()
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
