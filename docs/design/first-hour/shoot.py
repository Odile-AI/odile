#!/usr/bin/env python3
"""Shoot every state at 1440x900 and 390x844, viewport and full page.

    /usr/bin/python3 docs/design/first-hour/shoot.py

Frames are `device_scale_factor` 1, so `<state>-1440.png` is exactly the
viewport.  The PNGs are deliberately untracked: they land under
`docs/brand/shots/first-hour/` (HQ-only) beside the reference frames, and
`probe.json` is the committed measurement record.  The leak scanner reads PNG
bytes as text, so binaries never enter the public tree.
"""
import asyncio
import os
import pathlib

from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
# The HQ record lives beside the repo's own shots directory, which a card
# worktree reaches one level above its checkout; a public clone overrides it.
SHOT_ROOT = pathlib.Path(os.environ.get("ODILE_SHOT_ROOT", REPO.parents[1] / "docs"
                                        / "brand" / "shots" / "first-hour"))
SHOTS = SHOT_ROOT / "states"
ALT = SHOT_ROOT / "directions"
STATES = sorted(p.stem for p in (HERE / "states").glob("*.html"))
DIRECTIONS = sorted(p.stem for p in (HERE / "directions").glob("*.html"))
ARGS = ["--no-sandbox", "--force-color-profile=srgb", "--disable-lcd-text",
        "--font-render-hinting=none"]


async def shoot(browser, folder, path, name, width, height):
    page = await browser.new_page(viewport={"width": width, "height": height},
                                  device_scale_factor=1)
    await page.goto(path.as_uri())
    await page.evaluate("document.fonts.ready")
    await page.wait_for_timeout(300)
    await page.screenshot(path=str(folder / f"{name}-{width}.png"))
    full = await page.evaluate("document.body.scrollHeight")
    if full > height:
        await page.screenshot(path=str(folder / f"{name}-{width}-full.png"), full_page=True)
    print(f"{name} {width} viewport {height} scroll {full}")
    await page.close()


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    ALT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, args=ARGS)
        for name in STATES:
            for width, height in ((1440, 900), (390, 844)):
                await shoot(browser, SHOTS, HERE / "states" / f"{name}.html", name, width, height)
        for name in DIRECTIONS:
            for width, height in ((1440, 900), (390, 844)):
                await shoot(browser, ALT, HERE / "directions" / f"{name}.html", name, width, height)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
