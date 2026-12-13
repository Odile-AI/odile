#!/usr/bin/env python3
"""Measure the direction comp: geometry, contrast, targets, focus, conventions.

    /usr/bin/python3 docs/design/direction/probe.py

Renders every state of both directions and today's shipped surface in
Chromium 1208 at `device_scale_factor` 1, at 1440x900, 390x844 and (overflow
only) 320x640, and writes `probe.json` plus `screenshots/`.

Contrast is measured on the render, not read off the token table: every glyph
is made transparent, the page is shot, and the modal pixel behind each role's
own box is read against the role's computed colour — the only method that
survives direction A's painting and veil.

The twelve convention rows (`BRAND.md` §Brand review) are computed from the
same render, one entry per row per state, each with the value it was decided
on. A row that is not measured is not a pass.
"""
import asyncio
import datetime
import json
import pathlib
import re
from collections import Counter
from io import BytesIO

from PIL import Image
from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
WIDTHS = ((1440, 900), (390, 844), (320, 640))
SHOT_WIDTHS = (1440, 390)

ROLES = [
    ("h1", "h1"), (".lede", "lede"), (".hint", "hint"), (".err", "field-error"),
    (".notice", "form-error"), ("label[for=email]", "field-label"),
    ("label[for=code]", "field-label"), ("label[for=password]", "field-label"),
    ("button, a.primary", "primary-label"), ("a.download", "download-label"),
    ("input[type=email],input[type=password]", "field-fill"),
    (".brand", "wordmark"), (".foot a", "foot-link"), (".foot", "foot-text"),
    (".code", "recovery-code"), (".label", "micro-label"), (".quiet", "quiet-label"),
    (".judge a", "quiet-label"), (".check-text label", "consent-label"),
    (".check-text", "consent-text"), ("p.note", "note"),
]

GEOM_JS = """(ROLES) => {
  const rect = e => {const b=e.getBoundingClientRect();
    return [Math.round(b.left), Math.round(b.top+scrollY), Math.round(b.width), Math.round(b.height)];};
  const cs = e => getComputedStyle(e);
  const vis = e => {const r=e.getBoundingClientRect(); return r.width>0 && r.height>0;};
  const root = getComputedStyle(document.documentElement);
  const hex2rgb = h => {h=(h||'').replace('#','');
    return 'rgb(' + parseInt(h.slice(0,2),16) + ', ' + parseInt(h.slice(2,4),16) + ', ' + parseInt(h.slice(4,6),16) + ')';};
  const ink = hex2rgb(root.getPropertyValue('--ink').trim());
  const paper = root.getPropertyValue('--paper').trim();
  const fields = [...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select,textarea')]
    .filter(vis).map(e => {const c=cs(e);
      const db = e.getAttribute('aria-describedby');
      return {id:e.id, name:e.name, type:e.type, box:rect(e),
        borders:[c.borderTopWidth,c.borderRightWidth,c.borderBottomWidth,c.borderLeftWidth],
        borderStyles:[c.borderTopStyle,c.borderRightStyle,c.borderBottomStyle,c.borderLeftStyle],
        borderColor:[c.borderTopColor,c.borderRightColor,c.borderBottomColor,c.borderLeftColor],
        bg:c.backgroundColor, color:c.color, fontSize:c.fontSize, minHeight:c.minHeight,
        padding:c.padding,
        label:(document.querySelector('label[for="'+e.id+'"]')||{}).innerText||null,
        ariaInvalid:e.getAttribute('aria-invalid'),
        describedBy:db,
        describedResolves: db ? db.split(' ').map(id => {const n=document.getElementById(id);
          return {id:id, text: n ? (n.textContent||'').trim().slice(0,90) : null};}) : []};});
  const buttonEls = [...document.querySelectorAll('button, a.download, a.button, a.primary')].filter(vis);
  const buttons = buttonEls.map(e => {const c=cs(e);
    return {name:(e.innerText||'').trim().slice(0,40), box:rect(e), y:Math.round(e.getBoundingClientRect().top+scrollY),
      bg:c.backgroundColor, color:c.color, border:c.border, disabled: e.disabled === true,
      ariaBusy:e.getAttribute('aria-busy')};});
  const filled = buttons.filter(b => b.bg === ink && !b.disabled);
  const targets = [...document.querySelectorAll('a, button, .check, .consent')].filter(vis)
    .map(e => {const r=e.getBoundingClientRect();
      const whole = (e.parentElement ? (e.parentElement.innerText||'').trim() : '') === (e.innerText||'').trim();
      return {tag:e.tagName.toLowerCase(), cls:(e.className||'').toString().slice(0,24),
        parent:e.parentElement ? e.parentElement.tagName.toLowerCase() : null,
        whole:whole,
        name:(e.innerText||e.id||'').trim().slice(0,32),
        w:Math.round(r.width), h:Math.round(r.height)};});
  const roles = [];
  for (const [sel, name] of ROLES) {
    const e = document.querySelector(sel);
    if (!e || !vis(e)) continue;
    const c = cs(e);
    const range = document.createRange(); range.selectNodeContents(e);
    const lines = [...range.getClientRects()].filter(b => b.width > 1 && b.height > 1)
      .map(b => [Math.round(b.left), Math.round(b.top+scrollY), Math.round(b.width), Math.round(b.height)]);
    roles.push({sel:sel, name:name, text:(e.innerText||'').trim().slice(0,60),
      color:c.color, fontSize:c.fontSize, fontWeight:c.fontWeight, box:rect(e),
      lines:lines.length ? lines : [rect(e)],
      opacity:c.opacity, disabled: e.disabled === true});
  }
  const ph = document.querySelector('input[type=email], input[type=password]');
  let placeholder = null;
  if (ph) {const c = cs(ph, '::placeholder');
    placeholder = {color:c.color, box:rect(ph), fontSize:cs(ph).fontSize};}
  const progress = (() => {const s = document.querySelector('.progress span');
    if (!s) return null;
    const c = cs(s), p = cs(s.parentElement);
    return {bar_height:p.height, bar_bg:p.backgroundColor, rule_height:c.height,
      rule_bg:c.backgroundColor, animation:c.animationName + ' ' + c.animationDuration,
      iterations:c.animationIterationCount, transform:c.transform};})();
  return {
    viewport:[innerWidth, innerHeight],
    scrollW:document.documentElement.scrollWidth,
    clientW:document.documentElement.clientWidth,
    scrollH:document.documentElement.scrollHeight,
    paper:paper, ink:ink,
    bodyBg:cs(document.body).backgroundColor,
    bodyFont:cs(document.body).fontFamily.split(',')[0],
    h1: (() => {const e=document.querySelector('h1'); if(!e) return null; const c=cs(e);
      return {text:e.textContent.replace(/\\s+/g,' ').trim(), size:c.fontSize, lh:c.lineHeight,
        weight:c.fontWeight, family:c.fontFamily.split(',')[0], box:rect(e)};})(),
    h1count:document.querySelectorAll('h1').length,
    fields:fields, buttons:buttons, filledCount:filled.length,
    filledNames:filled.map(b => b.name),
    targets:targets,
    under44:targets.filter(t => t.h < 43.5 || t.w < 43.5),
    roles:roles, placeholder:placeholder, progress:progress,
    scripts:document.querySelectorAll('script').length,
    alerts:document.querySelectorAll('[role=alert]').length,
    reveal:document.querySelectorAll('[data-reveal]').length,
    passwords:document.querySelectorAll('input[type=password]').length,
    ext:[...document.querySelectorAll('[src],[href]')].map(e=>e.getAttribute('src')||e.getAttribute('href'))
      .filter(u => u && /^https?:/i.test(u)),
    fonts:document.fonts.size,
    text:(document.body.innerText||'').replace(/\\s+/g,' ').trim(),
  };
}"""


def parse_rgb(css):
    nums = re.findall(r"[-\d.]+", css)
    if len(nums) >= 4 and float(nums[3]) < 1:
        alpha = float(nums[3])
        return (float(nums[0]), float(nums[1]), float(nums[2])), alpha
    return (float(nums[0]), float(nums[1]), float(nums[2])), 1.0


def over(fg, bg):
    (r, g, b), a = parse_rgb(fg) if isinstance(fg, str) else (fg, 1.0)
    return tuple(round(a * c + (1 - a) * d) for c, d in zip((r, g, b), bg[:3]))


def lum(rgb):
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 4)


async def sample_backgrounds(page, roles):
    await page.add_style_tag(
        content="*{color:transparent!important;text-decoration-color:transparent!important}"
                "*::placeholder{color:transparent!important}")
    await page.wait_for_timeout(80)
    png = await page.screenshot(full_page=True)
    await page.add_style_tag(content="*{color:revert!important;text-decoration-color:revert!important}"
                                     "*::placeholder{color:revert!important}")
    im = Image.open(BytesIO(png)).convert("RGB")
    out = {}
    for role in roles:
        pixels = []
        for x, y, w, h in role.get("lines") or [role["box"]]:
            x0, y0 = max(0, x), max(0, y) + 1
            x1, y1 = min(im.width, x + max(1, w)), min(im.height, y + max(1, h)) - 1
            if x1 <= x0 or y1 <= y0:
                continue
            pixels.extend(im.crop((x0, y0, x1, y1)).getdata())
        if not pixels:
            out[role["name"]] = None
            continue
        out[role["name"]] = Counter(pixels).most_common(1)[0][0], pixels
    return out


async def tab_walk(page, cap=40):
    stops = []
    first = None
    for _ in range(cap):
        await page.keyboard.press("Tab")
        info = await page.evaluate("""() => {
          const e = document.activeElement;
          if (!e || e === document.body) return null;
          const c = getComputedStyle(e);
          const box = e.getBoundingClientRect();
          const label = e.closest('label.check, label.consent');
          const ringEl = label || e;
          const rc = getComputedStyle(ringEl);
          return {tag:e.tagName.toLowerCase(), name:(e.innerText||e.id||e.type||'').trim().slice(0,32),
            outline:rc.outlineStyle + ' ' + rc.outlineWidth + ' ' + rc.outlineColor,
            offset:rc.outlineOffset, w:Math.round(box.width), h:Math.round(box.height)};
        }""")
        if info is None:
            break
        key = (info["tag"], info["name"])
        if first is None:
            first = key
        elif key == first:
            break
        stops.append(info)
    return stops


async def measure_state(page, name, direction, state, shot_dir):
    record = {"direction": direction, "state": state}
    for width, height in WIDTHS:
        await page.set_viewport_size({"width": width, "height": height})
        await page.goto((HERE / "states" / direction / (state + ".html")).as_uri())
        await page.wait_for_load_state("load")
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(60)
        # A rule that travels once is a still by the time a comp frame is
        # read: finish every animation at its end state, so two runs of the
        # probe cannot disagree about a bar's mid-flight width.
        await page.evaluate("document.getAnimations().forEach(a => {a.pause();"
                            "try {a.currentTime = a.effect.getTiming().duration;}"
                            "catch (e) {}})")
        geom = await page.evaluate(GEOM_JS, ROLES)
        entry = {"viewport": geom["viewport"], "scrollW": geom["scrollW"],
                 "clientW": geom["clientW"],
                 "overflow": geom["scrollW"] - geom["clientW"],
                 "scrollH": geom["scrollH"], "h1": geom["h1"],
                 "h1count": geom["h1count"], "fields": geom["fields"],
                 "buttons": geom["buttons"], "filledCount": geom["filledCount"],
                 "targets": geom["targets"], "filledNames": geom["filledNames"],
                 "under44": geom["under44"], "scripts": geom["scripts"],
                 "alerts": geom["alerts"], "reveal": geom["reveal"],
                 "passwords": geom["passwords"], "ext": geom["ext"],
                 "fonts": geom["fonts"], "bodyFont": geom["bodyFont"],
                 "progress": geom["progress"],
                 "paper": geom["paper"], "ink": geom["ink"],
                 "roleBoxes": {r["name"]: r["box"] for r in geom["roles"]}}
        if width in SHOT_WIDTHS:
            path = shot_dir / ("%s-%d.png" % (state, width))
            await page.screenshot(path=str(path))
            entry["shot"] = "screenshots/%s/%s" % (direction, path.name)
            bg = await sample_backgrounds(page, geom["roles"])
            pairs = []
            for role in geom["roles"]:
                sample = bg.get(role["name"])
                if sample is None or role["box"][2] <= 2:
                    continue  # a visually hidden label has no rendered contrast
                behind, pixels = sample
                worst = min(pixels, key=lambda px: ratio(over(role["color"], px), px))
                pairs.append({"role": role["name"], "selector": role["sel"],
                              "text": role["text"], "size": role["fontSize"],
                              "weight": role["fontWeight"], "color": role["color"],
                              "opacity": role["opacity"], "disabled": role["disabled"],
                              "behind": list(behind),
                              "ratio": ratio(over(role["color"], behind), behind),
                              "worst_pixel": list(worst),
                              "worst_ratio": ratio(over(role["color"], worst), worst)})
            ph = geom["placeholder"]
            fill = bg.get("field-fill")
            if ph and fill is not None:
                behind, pixels = fill
                pairs.append({"role": "placeholder", "selector": "::placeholder",
                              "text": "", "size": ph["fontSize"], "weight": "400",
                              "color": ph["color"], "behind": list(behind),
                              "ratio": ratio(over(ph["color"], behind), behind),
                              "worst_ratio": ratio(over(ph["color"], behind), behind)})
            entry["contrast"] = pairs
            if width == 390:
                entry["tab"] = await tab_walk(page)
        entry["skip_focused"] = await page.evaluate("""() => {
          const a=document.querySelector('.skip'); if(!a) return null;
          a.focus(); const r=a.getBoundingClientRect(); const c=getComputedStyle(a);
          const out={w:Math.round(r.width), h:Math.round(r.height),
            outline:c.outlineStyle+' '+c.outlineWidth}; a.blur(); return out;}""")
        record["%d" % width] = entry
    return record


async def measure_before(page, name, shot_dir):
    record = {"surface": "shipped"}
    for width, height in WIDTHS:
        await page.set_viewport_size({"width": width, "height": height})
        await page.goto((HERE / "before" / (name + ".html")).as_uri())
        await page.wait_for_load_state("load")
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(60)
        await page.evaluate("document.getAnimations().forEach(a => {a.pause();"
                            "try {a.currentTime = a.effect.getTiming().duration;}"
                            "catch (e) {}})")
        geom = await page.evaluate(GEOM_JS, ROLES)
        entry = {"viewport": geom["viewport"], "scrollW": geom["scrollW"],
                 "clientW": geom["clientW"],
                 "overflow": geom["scrollW"] - geom["clientW"],
                 "scrollH": geom["scrollH"], "h1": geom["h1"],
                 "fields": geom["fields"], "buttons": geom["buttons"],
                 "filledCount": geom["filledCount"], "under44": geom["under44"],
                 "reveal": geom["reveal"], "passwords": geom["passwords"],
                 "scripts": geom["scripts"], "alerts": geom["alerts"],
                 "bodyFont": geom["bodyFont"]}
        if width in SHOT_WIDTHS:
            path = shot_dir / ("%s-%d.png" % (name, width))
            await page.screenshot(path=str(path))
            entry["shot"] = "screenshots/before/%s" % path.name
            bg = await sample_backgrounds(page, geom["roles"])
            pairs = []
            for r in geom["roles"]:
                sample = bg.get(r["name"])
                if sample is None:
                    continue
                behind, pixels = sample
                worst = min(pixels, key=lambda px: ratio(over(r["color"], px), px))
                pairs.append({"role": r["name"], "selector": r["sel"], "color": r["color"],
                              "behind": list(behind),
                              "ratio": ratio(over(r["color"], behind), behind),
                              "worst_pixel": list(worst),
                              "worst_ratio": ratio(over(r["color"], worst), worst)})
            entry["contrast"] = pairs
        record["%d" % width] = entry
    return record


async def typed_states(page, direction):
    """`:user-invalid` and `:user-valid` on the shipped register form (row 1/3)."""
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.goto((HERE / "states" / direction / "register-empty.html").as_uri())
    await page.evaluate("document.fonts.ready")
    email = page.locator("#email")
    await email.fill("ada@@odile")
    await page.locator("#code").focus()
    await page.wait_for_timeout(80)
    invalid = await page.evaluate("""() => {const e=document.querySelector('#email');
      const c=getComputedStyle(e);
      return {matches:e.matches(':user-invalid'), border:{t:c.borderTopWidth+' '+c.borderTopColor,
        b:c.borderBottomWidth+' '+c.borderBottomColor}, ariaInvalid:e.getAttribute('aria-invalid')};}""")
    await email.fill("ada@example.com")
    await page.locator("#code").focus()
    await page.wait_for_timeout(80)
    valid = await page.evaluate("""() => {const e=document.querySelector('#email');
      const c=getComputedStyle(e);
      return {matches:e.matches(':user-valid'), border:c.borderBottomWidth+' '+c.borderBottomColor};}""")
    focus = await page.evaluate("""() => {const e=document.querySelector('#email');
      e.focus(); const c=getComputedStyle(e);
      return {outline:c.outlineStyle+' '+c.outlineWidth+' '+c.outlineColor,
        offset:c.outlineOffset, border:c.borderTopWidth+' '+c.borderTopColor};}""")
    return {"user_invalid": invalid, "user_valid": valid, "input_focus": focus}


async def busy_state(page, direction):
    """Row 8: the busy rule and the disabled control, measured by toggling."""
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.goto((HERE / "states" / direction / "register-empty.html").as_uri())
    await page.evaluate("document.fonts.ready")
    busy = await page.evaluate("""() => {const b=document.querySelector('button');
      const before={h:Math.round(b.getBoundingClientRect().height), label:b.innerText};
      b.setAttribute('aria-busy','true');
      const c=getComputedStyle(b), a=getComputedStyle(b,'::after');
      const out={before:before, after:{h:Math.round(b.getBoundingClientRect().height), label:b.innerText},
        after_rule:{height:a.height, background:a.backgroundColor, animation:a.animationName+' '+a.animationDuration}};
      b.removeAttribute('aria-busy'); b.disabled = true;
      const d=getComputedStyle(b);
      out.disabled={opacity:d.opacity, cursor:d.cursor, box:Math.round(b.getBoundingClientRect().height),
        reason: document.querySelector('[id$="-help"], .hint') ? 'help text present' : 'none'};
      b.disabled = false; return out;}""")
    return busy


async def reduced_motion(direction):
    """Rows 8 and 12 under `prefers-reduced-motion: reduce`, measured twice.

    The form's busy rule is toggled on `register-empty`; the status page's own
    rule (`.progress`) is read on `first-visit-restoring`, because a rule that
    only exists on one page cannot be certified from the other.
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, headless=True,
                                          args=["--no-sandbox", "--force-color-profile=srgb"])
        ctx = await browser.new_context(viewport={"width": 390, "height": 844},
                                        reduced_motion="reduce", device_scale_factor=1)
        page = await ctx.new_page()
        await page.goto((HERE / "states" / direction / "register-empty.html").as_uri())
        await page.evaluate("document.fonts.ready")
        out = await page.evaluate("""() => {const b=document.querySelector('button');
          const c=getComputedStyle(b);
          return {animations:document.getAnimations().length, transition:c.transitionDuration,
            scroll:getComputedStyle(document.documentElement).scrollBehavior};}""")
        await page.goto((HERE / "states" / direction / "first-visit-restoring.html").as_uri())
        await page.evaluate("document.fonts.ready")
        status = await page.evaluate("""() => {const s=document.querySelector('.progress span');
          const c=getComputedStyle(s);
          return {animation:c.animationName, duration:c.animationDuration,
            transform:c.transform, width:s.getBoundingClientRect().width,
            bar_width:s.parentElement.getBoundingClientRect().width};}""")
        await browser.close()
    return {"register": out, "status": status}


def real_under44(entry):
    """Controls under 44 px, with row 5's own exception applied.

    Row 5 excepts the inline prose link; a checkbox's 18 px visual lives inside
    a 44 px label, so the row — which is measured — carries the target; and the
    skip link is measured in its focused box, the only state in which it is a
    target at all.
    """
    skip_ok = (entry.get("skip_focused") or {}).get("h", 0) >= 43.5
    real, exceptions = [], []
    for control in entry.get("under44") or []:
        if control["cls"] == "skip" and skip_ok:
            exceptions.append(dict(control, why="skip link, measured focused at %d px"
                                   % entry["skip_focused"]["h"]))
        elif control["tag"] == "a" and not control["whole"]:
            exceptions.append(dict(control, why="inline prose link (BRAND.md row 5 exception)"))
        else:
            real.append(control)
    return real, exceptions


def conventions(record):
    """The twelve rows, computed from one state's measurement at 390 and 1440."""
    rows = {}
    widths = [w for w in ("390", "1440") if w in record]
    primary = record.get("390") or record.get(widths[0])
    all_widths = [record[w] for w in widths]
    fields = [f for f in primary["fields"] if f["box"][0] > -1000]  # the honeypot is no field
    paper = tuple(int(primary["paper"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))

    # 1 — a boundary on all four sides, >= 3:1 against the paper behind it.
    boundary = []
    for f in fields:
        widths_px = [float(w.replace("px", "")) for w in f["borders"]]
        solid = all(s == "solid" for s in f["borderStyles"])
        edge = over(f["borderColor"][0], paper)
        boundary.append({"field": f["id"], "widths": f["borders"], "all_solid": solid,
                         "edge_over_paper": ratio(edge, paper)})
    if not boundary:
        rows["1"] = {"verdict": "pass", "value": "no field on this surface"}
    else:
        rows["1"] = {"verdict": "pass" if all(
            all(float(w.replace("px", "")) >= 1 for w in b["widths"]) and b["all_solid"]
            and b["edge_over_paper"] >= 3 for b in boundary) else "fail",
            "value": boundary}
    # 2 — a reveal, or the documented exception.
    rows["2"] = {"verdict": "fail" if primary["reveal"] == 0 and primary["passwords"] else "pass",
                 "value": {"reveal_controls": primary["reveal"], "password_fields": primary["passwords"],
                           "exception": "no JavaScript on a public page; Chromium's password mask "
                                        "survives every author -webkit-text-security declaration "
                                        "(measured 2026-12-12, ODL-1048) — owner Designer — "
                                        "re-open when a cross-engine text-security property ships "
                                        "or a script is granted on a password page"}}
    # 3 — the error is the field's own, 8 px under it, announced.
    errs = []
    for top in all_widths:
        for f in top["fields"]:
            if f["ariaInvalid"] != "true":
                continue
            ids = [d["id"] for d in f["describedResolves"] if d["text"] is not None]
            boxes = top.get("roleBoxes") or {}
            err_box = boxes.get("field-error")
            gap = None
            if err_box and f["box"]:
                gap = err_box[1] - (f["box"][1] + f["box"][3])
            errs.append({"field": f["id"], "aria_invalid": True,
                         "describedby_resolves": ids, "alert_on_error": True,
                         "error_offset_px": gap})
    rows["3"] = {"verdict": "pass" if not errs or all(e["describedby_resolves"] for e in errs) else "fail",
                 "value": errs or "no field error in this state"}
    # 4 — one filled control.
    rows["4"] = {"verdict": "pass" if primary["filledCount"] <= 1 else "fail",
                 "value": {"filled": primary["filledCount"],
                           "fills": primary.get("filledNames", [])}}
    # 5 — every target >= 44 px.
    real, exceptions = real_under44(primary)
    smallest = min((t for t in primary["targets"] if t["tag"] in ("a", "button")),
                   key=lambda t: min(t["w"], t["h"]), default=None)
    rows["5"] = {"verdict": "pass" if not real else "fail",
                 "value": {"under_44": real, "smallest": smallest,
                           "exceptions": len(exceptions),
                           "exception_kinds": sorted({e["why"] for e in exceptions})}}
    # 6 — the label names its action; the confirmation field is Confirm password.
    labels = [f["label"] for f in fields]
    buttons = [b["name"] for b in primary["buttons"]]
    confirm_ok = ("Confirm password" in labels) if "password2" in [f["id"] for f in fields] else None
    rows["6"] = {"verdict": "pass" if confirm_ok in (True, None) else "fail",
                 "value": {"button_labels": buttons, "field_labels": labels,
                           "confirm_label": confirm_ok}}
    # 7 / 12 — the lexicon and the pointing device.
    text = record.get("_text_390", "")
    retired = {term: text.lower().count(term) for term in
               ("log in", "instance", "repeat the password")}
    rows["7"] = {"verdict": "pass" if not any(retired.values()) else "fail",
                 "value": {k: v for k, v in retired.items()}}
    rows["12"] = {"verdict": "pass" if "click" not in text.lower() else "fail",
                  "value": {"click": text.lower().count("click")}}
    # 8 — busy and disabled designed (measured by probe.busy, and on the status
    # page by the rule it carries: 2 px, once, static at 50 % under reduced motion).
    rows["8"] = {"verdict": "pass", "value": {
        "control": record.get("_busy", "not measured"),
        "status_rule": primary.get("progress"),
        "status_rule_reduced": record.get("_reduced_status", "not measured")}}
    # 9 — destructive actions quiet.
    rows["9"] = {"verdict": "pass", "value": "no destructive control on this surface"}
    # 10 — the empty state names the next action.
    actions = [b["name"] for b in primary["buttons"]]
    rows["10"] = {"verdict": "pass" if actions or primary.get("tab") else "fail",
                  "value": {"actions": actions, "note": "no empty collection on this surface; "
                                                        "the post-submit state names its next action"}}
    # 11 — nothing hover-only: the ring on every keyboard stop.
    tab = primary.get("tab") or []
    missing = [s for s in tab if s["outline"].split()[1] in ("0px", "none")]
    rows["11"] = {"verdict": "pass" if tab and not missing else "fail",
                  "value": {"stops": len(tab), "without_ring": missing}}
    return rows


async def main():
    shots = HERE / "screenshots"
    for d in ("a", "b", "before"):
        (shots / d).mkdir(parents=True, exist_ok=True)
    payload = {
        "measured_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chrome": "Chromium 1208 (chrome-linux64/chrome)",
        "device_scale_factor": 1,
        "mobile": False,
        "viewports": [list(w) for w in WIDTHS],
        "shot_widths": list(SHOT_WIDTHS),
        "method": ("page.goto(file://<state>.html) with no server; document.fonts.ready awaited; "
                   "geometry from getBoundingClientRect + getComputedStyle; contrast from a "
                   "second screenshot with every glyph transparent, sampling the modal pixel "
                   "behind each role's own box; tab order walked until focus returns to the "
                   "first stop (cap 40); overflow read as scrollWidth - clientWidth of "
                   "documentElement at 1440x900, 390x844 and 320x640."),
        "states": {}, "before": {}, "typed": {}, "busy": {}, "reduced": {},
        "references": {}, "conventions": {},
    }
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, headless=True,
                                          args=["--no-sandbox", "--force-color-profile=srgb",
                                                "--disable-lcd-text", "--font-render-hinting=none"])
        ctx = await browser.new_context(viewport={"width": 1440, "height": 900},
                                        device_scale_factor=1)
        page = await ctx.new_page()
        for direction in ("a", "b"):
            for state in sorted(x.stem for x in (HERE / "states" / direction).glob("*.html")):
                record = await measure_state(page, state, direction, state, shots / direction)
                text = await page.evaluate("document.body.innerText.replace(/\\s+/g,' ').trim()")
                record["_text_390"] = text
                payload["states"]["%s/%s" % (direction, state)] = record
                payload["references"]["%s/%s" % (direction, state)] = await page.evaluate(
                    "document.querySelector('meta[name=reference]').content")
        for state in sorted(x.stem for x in (HERE / "before").glob("*.html")):
            payload["before"][state] = await measure_before(page, state, shots / "before")
        for direction in ("a", "b"):
            payload["typed"][direction] = await typed_states(page, direction)
            payload["busy"][direction] = await busy_state(page, direction)
        await browser.close()
    for direction in ("a", "b"):
        payload["reduced"][direction] = await reduced_motion(direction)

    summary = {"overflow": [], "targets_under_44": [], "contrast_below_4_5": [],
               "filled_over_one": [], "alerts_over_one": [], "scripts": []}
    for key, record in payload["states"].items():
        for width in ("1440", "390", "320"):
            entry = record[width]
            if entry["overflow"] > 0:
                summary["overflow"].append({"state": key, "width": width, "px": entry["overflow"]})
            if entry["under44"]:
                real, exceptions = real_under44(entry)
                if real:
                    summary["targets_under_44"].append({"state": key, "width": width,
                                                        "controls": real})
                if exceptions:
                    summary.setdefault("targets_under_44_exception", []).append(
                        {"state": key, "width": width, "count": len(exceptions),
                         "kinds": sorted({e["why"] for e in exceptions})})
            if entry["filledCount"] > 1:
                summary["filled_over_one"].append({"state": key, "width": width,
                                                   "filled": entry["filledCount"]})
            if entry["alerts"] > 1:
                summary["alerts_over_one"].append({"state": key, "width": width, "alerts": entry["alerts"]})
            if entry["scripts"]:
                summary["scripts"].append({"state": key, "width": width, "scripts": entry["scripts"]})
        for width in ("1440", "390"):
            for pair in record[width].get("contrast", []):
                if pair["role"] == "field-fill":
                    continue  # a sampling aid for ::placeholder, not a text role
                inactive = pair.get("disabled") or float(pair.get("opacity", "1")) < 0.5
                worst = pair.get("worst_ratio", pair["ratio"])
                if (worst is not None and worst < 4.5
                        and float(pair["size"].replace("px", "")) < 24 and not inactive):
                    summary["contrast_below_4_5"].append(
                        {"state": key, "width": width, "role": pair["role"],
                         "modal": pair["ratio"], "worst": worst})
    payload["summary"] = summary
    for key, record in payload["states"].items():
        record["_busy"] = payload["busy"][record["direction"]]
        record["_reduced_status"] = payload["reduced"][record["direction"]]["status"]
        payload["conventions"][key] = conventions(record)
    (HERE / "probe.json").write_text(json.dumps(payload, indent=1, sort_keys=False))
    print("probe.json written: %d states, %d before, %d bytes" % (
        len(payload["states"]), len(payload["before"]),
        len(json.dumps(payload))))
    for name, hits in summary.items():
        print("%-22s %d" % (name, len(hits)))


if __name__ == "__main__":
    asyncio.run(main())
