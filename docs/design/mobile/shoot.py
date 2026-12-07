#!/usr/bin/python3
"""Frame the Odile Mobile comps (ODL-1028).

Writes PNGs into docs/design/mobile/shots/ (working directory, untracked: the
leak scanner reads PNG bytes as text). The card's record is copied to
docs/brand/shots/odile-mobile/ on the host, which is HQ-only by repo rule.

    /usr/bin/python3 docs/design/mobile/shoot.py

Every frame is device_scale_factor 1 and named for its viewport, so a
390-wide file is a true statement about the pixels.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "shots"
CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"

FRAMES = [
    ("login", 390, 844, "login"),
    ("login", 320, 640, "login"),
    ("login-error", 390, 844, "login-error"),
    ("login-error", 320, 640, "login-error"),
    ("chat", 390, 844, "chat"),
    ("chat", 320, 640, "chat"),
    ("chat-long", 390, 844, "chat-long"),
    ("chat-long", 320, 640, "chat-long"),
    ("composer", 390, 844, "composer"),
    ("composer", 320, 640, "composer"),
    ("drawer", 390, 844, "drawer"),
    ("drawer", 320, 640, "drawer"),
    ("install", 390, 844, "install"),
    ("install", 320, 640, "install"),
    ("install-ios", 390, 844, "install-ios"),
    ("install-ios", 320, 640, "install-ios"),
    ("push", 390, 844, "push"),
    ("push", 320, 640, "push"),
    ("push-blocked", 390, 844, "push-blocked"),
    ("push-blocked", 320, 640, "push-blocked"),
    ("handoff", 390, 844, "handoff"),
    ("handoff", 320, 640, "handoff"),
    ("handoff", 1024, 768, "handoff"),
]


def main() -> None:
    SHOTS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        for state, width, height, name in FRAMES:
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto((HERE / "states" / f"{state}.html").as_uri())
            page.wait_for_timeout(200)
            page.evaluate("() => document.fonts.ready")
            page.screenshot(path=str(SHOTS / f"{name}-{width}.png"))
            ctx.close()

        # safe-area simulation at the reference handset: the composer sits above
        # the 34 px home indicator, the bar clears the 47 px notch.
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        page = ctx.new_page()
        page.goto((HERE / "states" / "chat.html").as_uri())
        page.evaluate("() => document.body.classList.add('sim-safe')")
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOTS / "chat-390-safe.png"))
        ctx.close()

        # 200 % text: a 32 px root, 390 and 320.
        for width, height in ((390, 844), (320, 640)):
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto((HERE / "states" / "chat.html").as_uri())
            page.evaluate("() => { document.documentElement.style.fontSize = '32px'; }")
            page.wait_for_timeout(150)
            page.screenshot(path=str(SHOTS / f"chat-{width}-200.png"), full_page=True)
            ctx.close()

        # keyboard-open viewport (interactive-widget=resizes-content).
        for width, height in ((390, 420), (320, 380)):
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto((HERE / "states" / "composer.html").as_uri())
            page.evaluate("() => document.body.classList.add('sim-safe')")
            page.wait_for_timeout(150)
            page.screenshot(path=str(SHOTS / f"composer-{width}-keyboard.png"))
            ctx.close()

        # visible focus, keyboard-set: the primary action of the login and a
        # drawer row.
        for state, width, height, selector, name in (
            ("login", 390, 844, ".button", "login-390-focus"),
            ("drawer", 390, 844, ".row[aria-current]", "drawer-390-focus"),
        ):
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto((HERE / "states" / f"{state}.html").as_uri())
            page.keyboard.press("Tab")
            for _ in range(12):
                got = page.evaluate("(s) => document.activeElement && document.activeElement.matches(s)", selector)
                if got:
                    break
                page.keyboard.press("Tab")
            page.wait_for_timeout(100)
            page.screenshot(path=str(SHOTS / f"{name}.png"))
            ctx.close()

        browser.close()
    print(f"frames: {len(list(SHOTS.glob('*.png')))} in {SHOTS}")


if __name__ == "__main__":
    main()
