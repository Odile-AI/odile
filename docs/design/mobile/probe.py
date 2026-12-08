#!/usr/bin/python3
"""Measure the Odile Mobile comps (ODL-1028).

Writes probe.json beside this file: geometry, page overflow, touch targets,
contrast sampled off the render, focus, keyboard reach, simulated safe areas
(iPhone 14: 47 px top, 34 px bottom), a 32 px-root (200 %) pass at 390 and
320, and one coarse-pointer pass (`has_touch` -> `pointer: coarse`,
`hover: none`; the same two viewports, same controls counted). The
screenshots are shoot.py's; the numbers here are the committed record.

    /usr/bin/python3 docs/design/mobile/probe.py > docs/design/mobile/probe.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
STATES = [
    "login", "login-error", "chat", "chat-long", "composer",
    "drawer", "install", "install-ios", "push", "push-blocked", "handoff",
]
WIDTHS = [(390, 844), (320, 640)]
KEYBOARD = [(390, 420), (320, 380)]

REFERENCES = {
    "login": ["Hermes Agent /login at 390 (measured, before)", "Odile demo sign-in (deploy/demo-host/login.html, measured)"],
    "login-error": ["Hermes Agent /login at 390 (measured, before)", "Odile demo sign-in (deploy/demo-host/login.html, measured)"],
    "chat": ["the mobile spike /m/ at 390 (measured, layout reference)", "Apple Messages HIG: pinned composer, 44 pt targets"],
    "chat-long": ["the mobile spike /m/ at 390 (measured, layout reference)", "Apple Messages HIG"],
    "composer": ["the mobile spike /m/ at 390 (measured, layout reference)", "Apple Messages HIG"],
    "drawer": ["the mobile spike drawer at 390 (measured)", "Apple HIG Navigation / Material 3 navigation drawer"],
    "install": ["Chrome Android install sheet (Material 3)", "Apple HIG: Add to Home Screen"],
    "install-ios": ["Apple HIG: Add to Home Screen", "Chrome Android install sheet (Material 3)"],
    "push": ["Material 3 notification permission sheet", "Apple HIG notifications (installed app only)"],
    "push-blocked": ["Material 3 notification permission sheet", "Apple HIG notifications"],
    "handoff": ["Tenant desktop / at 390 (measured, spike)", "Apple HIG Adaptivity: compact width"],
}

JS = r"""
(payload) => {
  const out = {};
  const vis = (el) => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const rect = (el) => {
    const r = el.getBoundingClientRect();
    return { x: +r.x.toFixed(1), y: +r.y.toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1) };
  };
  const sel = (el) => {
    if (!el) return '?';
    const id = el.id ? '#' + el.id : '';
    const cls = (el.className && typeof el.className === 'string') ? '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.') : '';
    return el.tagName.toLowerCase() + id + cls;
  };
  const parse = (value) => {
    const m = String(value || '').match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const parts = m[1].split(',').map((x) => parseFloat(x.trim()));
    return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
  };
  const over = (top, bottom) => {
    const a = top.a + bottom.a * (1 - top.a);
    if (a === 0) return { r: 255, g: 255, b: 255, a: 0 };
    const ch = (k) => (top[k] * top.a + bottom[k] * bottom.a * (1 - top.a)) / a;
    return { r: ch('r'), g: ch('g'), b: ch('b'), a };
  };
  const bgOf = (el) => {
    const layers = [];
    let node = el;
    while (node && node.nodeType === 1) {
      const cs = getComputedStyle(node);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') layers.push({ image: cs.backgroundImage });
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) {
        layers.push(c);
        if (c.a >= 1) break;
      }
      node = node.parentElement;
    }
    let acc = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = layers.length - 1; i >= 0; i--) {
      if (layers[i].image) continue;
      acc = over(layers[i], acc);
    }
    return acc;
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a, b) => {
    const x = lum(a), y = lum(b);
    return +(((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2));
  };

  // ---- page metrics
  out.page = {
    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    scrollWidth: document.documentElement.scrollWidth,
    scrollHeight: document.documentElement.scrollHeight,
    bodyScrollWidth: document.body.scrollWidth,
    overflowX: document.documentElement.scrollWidth - window.innerWidth,
  };

  // ---- landmark / heading order
  out.semantics = {
    h1: [...document.querySelectorAll('h1')].map((e) => e.textContent.trim()),
    headings: [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].map((e) => e.tagName + ':' + e.textContent.trim().slice(0, 40)),
    landmarks: [...document.querySelectorAll('header,main,footer,aside,nav,[role=dialog]')].map((e) => e.tagName.toLowerCase() + (e.getAttribute('role') ? '[' + e.getAttribute('role') + ']' : '')),
    lang: document.documentElement.lang,
  };

  // ---- visible text contrast
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.nodeValue && n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  const contrasts = [];
  const seen = new Set();
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const el = node.parentElement;
    if (!el || !vis(el)) continue;
    if (el.closest('.visually-hidden')) continue;
    if (['SCRIPT', 'STYLE', 'TITLE'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    if (!fg) continue;
    const bg = bgOf(el);
    const fgSolid = over(fg, bg);
    const size = parseFloat(cs.fontSize);
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const large = size >= 24 || (size >= 18.66 && weight >= 700);
    const r = ratio(fgSolid, bg);
    const key = sel(el) + '|' + node.nodeValue.trim().slice(0, 24);
    if (seen.has(key)) continue;
    seen.add(key);
    contrasts.push({ el: sel(el), text: node.nodeValue.trim().slice(0, 48), size, weight, ratio: r, need: large ? 3 : 4.5, bg: [Math.round(bg.r), Math.round(bg.g), Math.round(bg.b)] });
  }
  out.contrast = {
    min: contrasts.length ? Math.min(...contrasts.map((c) => c.ratio)) : null,
    failures: contrasts.filter((c) => c.ratio < c.need),
    pairs: contrasts,
  };

  // placeholders
  out.placeholders = [...document.querySelectorAll('input,textarea')].filter(vis).map((el) => {
    const ps = getComputedStyle(el, '::placeholder');
    const fg = parse(ps.color) || parse(getComputedStyle(el).color);
    const bg = bgOf(el);
    const fgSolid = over(fg, bg);
    return { el: sel(el), ratio: ratio(fgSolid, bg), bg: [Math.round(bg.r), Math.round(bg.g), Math.round(bg.b)] };
  });

  // ---- targets
  const interactive = [...document.querySelectorAll('button, a[href], input, textarea, select, [role=button], [role=radio], [role=menuitem]')].filter(vis);
  out.targets = interactive.map((el) => {
    const r = rect(el);
    return { el: sel(el), label: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40), w: r.w, h: r.h, ok: r.w >= 44 && r.h >= 44 };
  });
  out.targetsMin = out.targets.length ? Math.min(...out.targets.map((t) => Math.min(t.w, t.h))) : null;
  out.targetFailures = out.targets.filter((t) => !t.ok);

  // ---- focus: every control gets a visible ring
  out.focus = interactive.map((el) => {
    el.focus();
    const cs = getComputedStyle(el);
    const parent = el.closest('.field');
    const ring = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0)
      || (parent && getComputedStyle(parent).outlineStyle !== 'none');
    return { el: sel(el), ring, outline: cs.outlineWidth + ' ' + cs.outlineStyle + ' ' + cs.outlineColor, offset: cs.outlineOffset };
  });

  // ---- named pairs, for the record
  const pick = (q) => document.querySelector(q);
  const pair = (fgq, bgq, label) => {
    const f = pick(fgq), b = pick(bgq);
    if (!f || !b) return null;
    const fg = over(parse(getComputedStyle(f).color), bgOf(b));
    const bg = bgOf(b);
    return { label, ratio: ratio(fg, bg) };
  };
  out.namedPairs = [
    pair('.msg.user .bubble', '.msg.user .bubble', 'paper on ink (user bubble)'),
    pair('.msg.agent .bubble p', 'body', 'ink on paper (assistant reply)'),
    pair('.stamp', 'body', 'soft on paper (stamp)'),
    pair('.login .lede', 'body', 'soft on paper (lede)'),
    pair('.login .boundary', 'body', 'ink on paper (trust sentence)'),
    pair('.login .error', 'body', 'error on paper (error)'),
    pair('.button', '.button', 'paper on ink (primary)'),
    pair('.code pre', '.code', 'term ink on term'),
    pair('.sheet .body', '.sheet', 'soft on paper (sheet body)'),
  ].filter(Boolean);

  return out;
}
"""

FOCUS_WALK = r"""
async () => {
  const all = [...document.querySelectorAll('button, a[href], input, textarea, select, [role=button]')]
    .filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
  const order = [];
  document.body.focus();
  for (let i = 0; i < all.length + 4; i++) {
    const el = document.activeElement;
    if (el && el !== document.body) {
      order.push((el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40));
    }
    // advance
    const ev = new KeyboardEvent('keydown', { key: 'Tab', code: 'Tab', keyCode: 9, which: 9, bubbles: true });
    document.dispatchEvent(ev);
    break;
  }
  return all.length;
}
"""


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(page, width: int, height: int, root: str | None = None, sim_safe: bool = True) -> dict:
    if root:
        page.evaluate("(r) => { document.documentElement.style.fontSize = r }", root)
    if sim_safe:
        page.evaluate("() => document.body.classList.add('sim-safe')")
    page.wait_for_timeout(120)
    data = page.evaluate(JS, {})
    # keyboard walk: Tab from the top and count the controls it reaches
    n = len(data["targets"])
    page.evaluate("() => document.body.focus()")
    reached = []
    for _ in range(n + 3):
        page.keyboard.press("Tab")
        got = page.evaluate("""() => {
            const el = document.activeElement;
            if (!el || el === document.body) return null;
            return (el.getAttribute('aria-label') || el.textContent || el.id || el.tagName).trim().slice(0, 40);
        }""")
        if got:
            reached.append(got)
        if len(reached) >= n:
            break
    data["keyboardWalk"] = {"controls": n, "reached": len(set(reached)), "order": reached}
    data["safeArea"] = {
        "simulated": sim_safe,
        "topInset": 47 if sim_safe else 0,
        "bottomInset": 34 if sim_safe else 0,
        "bar": page.evaluate("""() => {
            const bar = document.querySelector('.bar'); if (!bar) return null;
            const h1 = bar.querySelector('h1'); const b = bar.getBoundingClientRect();
            return {barTop:+b.top.toFixed(1), barBottom:+b.bottom.toFixed(1), nameTop:h1?+h1.getBoundingClientRect().top.toFixed(1):null};
        }"""),
        "composer": page.evaluate("""() => {
            const c = document.querySelector('.composer'); if (!c) return null;
            const b = c.getBoundingClientRect();
            const f = c.querySelector('.field'); const fb = f ? f.getBoundingClientRect() : null;
            return {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), innerHeight:window.innerHeight,
                    fieldBottom: fb ? +fb.bottom.toFixed(1) : null,
                    gap: fb ? +(window.innerHeight-fb.bottom).toFixed(1) : +(window.innerHeight-b.bottom).toFixed(1)};
        }"""),
        "sheet": page.evaluate("""() => {
            const s = document.querySelector('.sheet'); if (!s) return null;
            const b = s.getBoundingClientRect();
            const cs = getComputedStyle(s);
            const kids = [...s.children]; const last = kids[kids.length-1];
            const lb = last ? last.getBoundingClientRect() : null;
            return {bottom:+b.bottom.toFixed(1), paddingBottom:cs.paddingBottom, innerHeight:window.innerHeight,
                    lastBottom: lb ? +lb.bottom.toFixed(1) : null,
                    gap: lb ? +(window.innerHeight-lb.bottom).toFixed(1) : null};
        }"""),
    }
    return data


def main() -> None:
    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chrome": CHROME,
        "device_scale_factor": 1,
        "root_font": "16px (100%); 32px (200% text)",
        "css_sha256": sha(HERE / "comp.css"),
        "build_sha256": sha(HERE / "build.py"),
        "states": {},
        "summary": {"overflow": [], "target_failures": [], "contrast_failures": [],
                    "focus_failures": [], "coarse_failures": []},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        for state in STATES:
            url = (HERE / "states" / f"{state}.html").as_uri()
            record = {"references": REFERENCES[state], "widths": {}}
            for width, height in WIDTHS:
                ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
                page = ctx.new_page()
                page.goto(url)
                page.wait_for_timeout(150)
                page.evaluate("() => document.fonts.ready")
                base = measure(page, width, height)
                base["width"] = width
                base["height"] = height
                record["widths"][str(width)] = base

                if base["page"]["overflowX"] > 1:
                    out["summary"]["overflow"].append({"state": state, "width": width, "px": base["page"]["overflowX"]})
                for t in base["targetFailures"]:
                    out["summary"]["target_failures"].append({"state": state, "width": width, **t})
                for c in base["contrast"]["failures"]:
                    out["summary"]["contrast_failures"].append({"state": state, "width": width, **c})
                for f in base["focus"]:
                    if not f["ring"]:
                        out["summary"]["focus_failures"].append({"state": state, "width": width, **f})

                # 200 % text: a 32 px root, same viewport
                page.evaluate("() => { document.documentElement.style.fontSize = '32px'; }")
                page.wait_for_timeout(120)
                big = page.evaluate("""() => ({
                    scrollWidth: document.documentElement.scrollWidth,
                    innerWidth: window.innerWidth,
                    overflowX: document.documentElement.scrollWidth - window.innerWidth,
                    targets: [...document.querySelectorAll('button,a[href],input,textarea')].filter((el)=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0}).map((el)=>({el:el.id||el.className, w:+el.getBoundingClientRect().width.toFixed(1), h:+el.getBoundingClientRect().height.toFixed(1)})),
                })""")
                big["targetMin"] = min([min(t["w"], t["h"]) for t in big["targets"]], default=None)
                base["text200"] = big
                if big["overflowX"] > 1:
                    out["summary"]["overflow"].append({"state": state, "width": width, "px": big["overflowX"], "at": "200% text"})
                page.evaluate("() => { document.documentElement.style.fontSize = ''; }")
                ctx.close()

            # keyboard-open viewport (composer only; the rest are still checked for overflow)
            record["keyboard"] = {}
            for width, height in KEYBOARD:
                ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
                page = ctx.new_page()
                page.goto(url)
                page.wait_for_timeout(120)
                page.evaluate("() => document.body.classList.add('sim-safe')")
                record["keyboard"][str(width)] = page.evaluate("""() => {
                    const c = document.querySelector('.composer'); const l = document.querySelector('.log');
                    const b = c ? c.getBoundingClientRect() : null;
                    return {innerHeight:window.innerHeight, overflowX:document.documentElement.scrollWidth-window.innerWidth,
                            composer: b ? {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), gap:+(window.innerHeight-b.bottom).toFixed(1)} : null,
                            logHeight: l ? +l.getBoundingClientRect().height.toFixed(1) : null};
                }""")
                ctx.close()

            # coarse pointer: has_touch flips (pointer: coarse) / (hover: none)
            # in Chromium, so every control must exist and stay 44 px in that
            # context too; a control that only appears on hover is invisible here
            record["coarse"] = {}
            for width, height in WIDTHS:
                ctx = browser.new_context(viewport={"width": width, "height": height},
                                          device_scale_factor=1, has_touch=True)
                page = ctx.new_page()
                page.goto(url)
                page.wait_for_timeout(120)
                page.evaluate("() => document.fonts.ready")
                coarse = page.evaluate("""() => {
                    const controls = [...document.querySelectorAll('button,a[href],input,textarea,select')];
                    const sizes = []; const hidden = [];
                    for (const el of controls) {
                        const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
                        const name = (el.getAttribute('aria-label') || el.textContent || el.id || el.tagName).trim().slice(0, 40);
                        if (cs.display !== 'none' && cs.visibility !== 'hidden' && Number(cs.opacity) > 0 && r.width > 0 && r.height > 0) {
                            sizes.push(Math.min(r.width, r.height));
                        } else {
                            hidden.push(name);
                        }
                    }
                    return {
                        pointerCoarse: matchMedia('(pointer: coarse)').matches,
                        hoverNone: matchMedia('(hover: none)').matches,
                        maxTouchPoints: navigator.maxTouchPoints,
                        controls: controls.length,
                        visible: sizes.length,
                        targetMin: sizes.length ? +Math.min(...sizes).toFixed(1) : null,
                        hidden,
                        overflowX: document.documentElement.scrollWidth - window.innerWidth,
                    };
                }""")
                record["coarse"][str(width)] = coarse
                if (not coarse["pointerCoarse"] or not coarse["hoverNone"]
                        or (coarse["targetMin"] or 0) < 44 or coarse["overflowX"] > 1):
                    out["summary"]["coarse_failures"].append({"state": state, "width": width, **coarse})
                ctx.close()
            out["states"][state] = record
        browser.close()

    json.dump(out, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
