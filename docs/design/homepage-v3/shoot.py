#!/usr/bin/env python3
"""Shoot the comp at 1440 and 390, viewport and full page, both door states.

    /usr/bin/python3 docs/design/homepage-v3/shoot.py

Every frame is `device_scale_factor` 1, so `<state>-<width>.png` is exactly the
viewport frame and `<state>-<width>-full.png` is exactly the scroll height.
The PNGs are deliberately untracked: they land in `shots/` beside `probe.json`,
and the HQ record for the card lives in `docs/brand/shots/homepage-v3/`. The
leak scanner reads PNG bytes as text, so binaries never enter the public tree.
"""
import asyncio
import pathlib

from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
SHOTS = HERE / "shots"
ARGS = ["--no-sandbox", "--force-color-profile=srgb", "--disable-lcd-text",
        "--font-render-hinting=none"]


async def shoot(browser, state: str, width: int, height: int) -> None:
    page = await browser.new_page(viewport={"width": width, "height": height},
                                  device_scale_factor=1)
    await page.goto((HERE / f"home-{state}.html").as_uri())
    await page.evaluate("document.fonts.ready")
    await page.wait_for_timeout(400)
    await page.screenshot(path=str(SHOTS / f"{state}-{width}.png"))
    full = await page.evaluate("document.body.scrollHeight")
    if full > height:
        await page.screenshot(path=str(SHOTS / f"{state}-{width}-full.png"),
                              full_page=True)
    print(f"{state} {width} viewport {height} scroll {full}")
    await page.close()


async def main() -> None:
    SHOTS.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, args=ARGS)
        for state in ("open", "closed"):
            await shoot(browser, state, 1440, 900)
            await shoot(browser, state, 390, 844)
            await shoot(browser, state, 320, 640)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
