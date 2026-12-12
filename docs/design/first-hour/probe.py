#!/usr/bin/env python3
"""Measure the first-hour comp: overflow, targets, contrast, focus, copy.

    /usr/bin/python3 docs/design/first-hour/probe.py > docs/design/first-hour/probe.json

Contrast is measured on the render, not read off the token table: every glyph is
made transparent, the page is shot, and the modal pixel behind each role's own
box is sampled. The copy census resolves every visible prose string against
the tree's own approved sources (CLAIMS.md, BRAND.md, the shipped pages and
templates, `app.py`, `installer/first_visit.py`, `verify/verify.py`); anything
a source does not carry is listed by state. The corpus never walks up into a
parent clone, so the census answers the same question in a worktree and a clean
checkout (t_63ac883d). Every state's
two references (ODL-1022) are read from its own `<meta name="reference">` head
into `references`, so a comp with no named pair is visible in the measurement.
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
  const h1 = document.querySelector('h1');
  const lede = document.querySelector('.lede');
  const cs = (e) => e ? getComputedStyle(e) : null;
  const visible = e => {const r=e.getBoundingClientRect(); return r.width>0&&r.height>0;};
  const buttons = [...document.querySelectorAll('button, a.button, a.download')].filter(visible)
    .map(e=>{const r=e.getBoundingClientRect();const c=getComputedStyle(e);
      return {name:(e.innerText||'').trim().slice(0,32), w:Math.round(r.width), h:Math.round(r.height),
              y:Math.round(r.top+scrollY), fill:c.backgroundColor};});
  const filled = buttons.filter(b=>b.fill==='rgb(28, 24, 19)');
  const controls = [...document.querySelectorAll('a.quiet, a.button, button, a.download, a.report-link, p.note a, .foot a')]
    .filter(visible).map(e=>{const r=e.getBoundingClientRect();
      return {name:(e.innerText||'').trim().slice(0,32), w:Math.round(r.width), h:Math.round(r.height)};});
  const fields = [...document.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(visible)
    .map(e=>{const r=e.getBoundingClientRect();return {name:e.name||e.id, h:Math.round(r.height),
      label:(document.querySelector('label[for="'+e.id+'"]')||{}).innerText||null,
      invalid:e.getAttribute('aria-invalid'), describedby:e.getAttribute('aria-describedby')};});
  return {
    viewport:[innerWidth,innerHeight],
    scrollW:document.documentElement.scrollWidth,
    scrollH:document.body.scrollHeight,
    h1: h1 ? {text:h1.textContent.replace(/\\s+/g,' ').trim(), size:cs(h1).fontSize,
              lh:cs(h1).lineHeight, family:cs(h1).fontFamily.split(',')[0],
              box:box('h1')} : null,
    lede: lede ? {size:cs(lede).fontSize, lh:cs(lede).lineHeight, box:box('.lede')} : null,
    record: box('.record'), reportCard: box('.report-card'), code: box('.code'),
    grid: box('.grid'), settings: box('.settings'),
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
    textWidth: (() => { const p=document.querySelector('.lede, .note, p'); if(!p) return null;
      const r=document.createRange(); r.selectNodeContents(p); const b=r.getBoundingClientRect();
      return Math.round(b.width); })(),
  };
}"""

CONTRAST_ROLES = [
    ("h1", "h1"), (".lede", "lede"), (".note", "note"), (".trial", "trial"),
    (".err", "err"), (".record dt", "record-label"),
    (".record dd", "record-value"), (".record .machine", "machine"),
    (".report-state", "report-state"), (".caption", "caption"),
    (".mail-body", "mail-body"), (".mail-meta", "mail-meta"),
    ("button:not(.secondary)", "primary-label"), ("a.button", "primary-label"),
    ("a.download", "primary-label"), (".quiet", "quiet-label"),
    ("button.secondary", "secondary-label"), (".code", "code"),
    (".foot a", "foot-link"), (".check-text label", "consent-label"),
    ("label[for=email]", "field-label"),
]


async def sample_backgrounds(page, roles):
    await page.add_style_tag(content="*{color:transparent!important;text-decoration-color:transparent!important}")
    await page.wait_for_timeout(80)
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
  for (const e of document.querySelectorAll('p, h1, h2, .check-text label, .consent')) {
    if (e.querySelector('p, h1, h2')) continue;
    prose.push(norm(e.innerText || e.textContent));
  }
  for (const e of document.querySelectorAll('div.mail-body')) {
    for (const part of (e.innerText || '').split(/\\n\\s*\\n/)) {
      if (part.trim()) prose.push(norm(part));
    }
  }
  const labels = [...document.querySelectorAll('a, button, label, dt, th')]
    .filter(e => !e.querySelector('a, button'))
    .map(e => norm(e.innerText || e.textContent)).filter(t => t.length > 0);
  return {prose, labels};
}"""

SOURCES = ["docs/CLAIMS.md", "BRAND.md", "app.py",
           "installer/first_visit.py", "verify/verify.py"]
SOURCE_GLOBS = ["web/*.html", "templates/emails/*.txt", "templates/*.html"]
# The operator's 2026-12-04 walk of the live register flow (Savio, via the
# chief-of-staff note on this card): his own sentences are approved copy for
# this wave, and they are not in the tree yet. The first block is the walk as
# recorded and is kept beside the second rather than rewritten — it is the
# record of what he read. The second block is what ODL-1047 ships in place of
# two of those lines (`Confirm password`, and the confirmation sentence with
# the derived 24-hour window), added 2026-12-12 with this comp's migration so
# the census resolves the words the comp now carries.
OPERATOR = """
Register an Account. Confirmation email sent to the address. Click the link
within to confirm your email address. After confirming, sign in here. Address
confirmed. Your machine is being built. Go to your account. At least 16
characters.
Confirm password. Follow the link within 24 hours to confirm your email
address.
"""


VALUES = [
    (re.compile(r"\{\{[A-Za-z_]+\}\}"), " "),
    (re.compile(r"https?://\S+"), " "),
    (re.compile(r"/[a-z][a-z0-9/-]*"), " "),
    (re.compile(r"[\w.+-]+@[\w.-]+"), " "),
    (re.compile(r"[a-z0-9-]+\.test\.odile\.fyi"), " "),
    (re.compile(r"\b\d{1,2} (january|february|march|april|may|june|july|august|september|"
                r"october|november|december) \d{4}\b"), " "),
    (re.compile(r"\b03:\d\d utc on \d{1,2} [a-z]+ \d{4}\b"), " "),
    (re.compile(r"\b[0-9a-f]{16,}\b"), " "),
    (re.compile(r"\b[a-z0-9]{4}(?: [a-z0-9]{4}){3}\b"), " "),
    (re.compile(r"%d"), " n "),
    (re.compile(r"\b\d+\b"), " n "),
    (re.compile(r"sign-in name odile\b"), " sign-in name "),
]
TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> str:
    text = text.lower().replace("\u2019", "'").replace("\\", " ")
    for rx, rep in VALUES:
        text = rx.sub(rep, text)
    return " ".join(TOKEN.findall(text))




def find(rel: str) -> pathlib.Path | None:
    """Resolve a source in the tree this comp ships in, never in a parent clone.

    Walking up from a worktree found HQ's untracked `docs/product/PRFAQ-ALPHA0.md`,
    which still carried the retired ready-email copy: a worktree census passed
    the state a clean checkout fails (t_63ac883d). The census reads the bytes
    the comp ships with, so a clone and HQ answer the same question.
    """
    path = REPO / rel
    return path if path.exists() else None


def load_sources() -> str:
    chunks = []
    for rel in SOURCES:
        path = find(rel)
        if path is not None:
            chunks.append(path.read_text())
    chunks.append(OPERATOR)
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
    out = {"states": {}, "directions": {}, "contrast": {}, "checks": {}, "copy": {},
           "references": {}}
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
                g["overflow"] = g["scrollW"] - g["viewport"][0]
                out["states"][name][str(width)] = g
                if width == 390:
                    ring = """() => {const e=document.activeElement;
                       const c=getComputedStyle(e);
                       const drawn=e.closest('.check')||e.closest('.consent');
                       const host=(parseFloat(c.opacity)===0 && drawn)
                         ? getComputedStyle(drawn) : c;
                       return [e.tagName,(e.innerText||e.name||'').trim().slice(0,24),
                               host.outlineWidth,host.outlineStyle];}"""
                    await page.keyboard.press("Tab")
                    await page.wait_for_timeout(40)
                    stops = [await page.evaluate(ring)]
                    for _ in range(40):
                        await page.keyboard.press("Tab")
                        await page.wait_for_timeout(20)
                        stop = await page.evaluate(ring)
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
                g["overflow"] = g["scrollW"] - g["viewport"][0]
                out["directions"][name][str(width)] = g
                await page.close()

        page = await browser.new_page(viewport={"width": 390, "height": 844},
                                      device_scale_factor=1)
        await page.goto((HERE / "states" / "register-empty.html").as_uri())
        await page.wait_for_timeout(120)
        await page.fill("#email", "not-an-email")
        await page.keyboard.press("Tab")
        await page.wait_for_timeout(80)
        invalid = await page.evaluate(
            """() => {const e=document.querySelector('#email');
               return {user_invalid:e.matches(':user-invalid'),
                       border:getComputedStyle(e).borderBottomColor};}""")
        await page.fill("#email", "you@example.com")
        await page.keyboard.press("Tab")
        await page.wait_for_timeout(80)
        valid = await page.evaluate(
            """() => {const e=document.querySelector('#email');
               return {user_valid:e.matches(':user-valid'),
                       border:getComputedStyle(e).borderBottomColor};}""")
        await page.focus("#consent")
        ring = await page.evaluate(
            """() => {const l=document.querySelector('.check');
               return [getComputedStyle(l).outlineWidth, getComputedStyle(l).outlineStyle,
                       getComputedStyle(l).outlineColor];}""")
        out["checks"]["user_invalid"] = {"invalid": invalid, "valid": valid, "consent_ring": ring}
        await page.close()

        page = await browser.new_page(viewport={"width": 390, "height": 844},
                                      device_scale_factor=1, reduced_motion="reduce")
        await page.goto((HERE / "states" / "account-ready.html").as_uri())
        await page.wait_for_timeout(120)
        out["checks"]["reduced_transition"] = await page.evaluate(
            "getComputedStyle(document.querySelector('button.secondary')).transitionDuration")
        out["checks"]["reduced_scroll"] = await page.evaluate(
            "getComputedStyle(document.documentElement).scrollBehavior")
        await page.close()
        await browser.close()

    lows = []
    for state, roles in out["contrast"].items():
        for role, m in roles.items():
            if m["ratio"] is not None and m["ratio"] < 4.5:
                lows.append([state, role, m["ratio"], m["fg"], m["bg"]])
    over = [[s, str(w), g["overflow"]] for s, ws in out["states"].items()
            for w, g in ws.items() if g["overflow"] > 0]
    small = [[s, str(w), c["name"], c["w"], c["h"]] for s, ws in out["states"].items()
             for w, g in ws.items() if w == "390" for c in g["small"]]
    out["summary"] = {
        "states": len(STATES),
        "frames": len(STATES) * 2,
        "contrast_below_4_5": lows,
        "overflow": over,
        "targets_under_44": small,
        "filled_control_over_one": [[s, str(w), g["filledCount"]] for s, ws in out["states"].items()
                                    for w, g in ws.items() if g["filledCount"] > 1],
        "scripts": sorted({g["scripts"] for ws in out["states"].values() for g in ws.values()}),
        "h1_missing": [s for s, ws in out["states"].items() if ws["1440"]["h1count"] != 1],
        "copy_missing": {s: v for s, v in out["copy"].items()
                         if v["prose_not_in_sources"] or v["labels_not_in_sources"]},
        "reference_missing": [s for s, refs in out["references"].items() if len(refs) != 2],
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
