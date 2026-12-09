#!/usr/bin/env python3
"""Shoot every state at 1440x900 and 390x844, viewport and full page.

    /usr/bin/python3 docs/design/admin-console/shoot.py

Frames are `device_scale_factor` 1, so `<state>-1440.png` is exactly the
viewport. The whole set lands in HQ's record
(`docs/brand/shots/admin-console/`, untracked); the states the spec's evidence
section names are also copied into `docs/design/admin-console/shots/` so the
card carries the pair the reviewer opens.
"""
import asyncio
import os
import pathlib
import shutil

from playwright.async_api import async_playwright

CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
SHOT_ROOT = pathlib.Path(os.environ.get(
    "ODILE_ADMIN_SHOT_ROOT",
    REPO.parents[1] / "docs" / "brand" / "shots" / "admin-console"))
SHOTS = SHOT_ROOT / "states"
ALT = SHOT_ROOT / "directions"
CARRIED = HERE / "shots"
STATES = sorted(p.stem for p in (HERE / "states").glob("*.html"))
DIRECTIONS = sorted(p.stem for p in (HERE / "directions").glob("*.html"))
# The pair the spec's evidence section names, copied into the tree.
PUBLISHED = [
    "accounts-empty", "accounts-one", "accounts-eleven", "accounts-200",
    "accounts-long-email", "accounts-filter-live", "accounts-no-match",
    "accounts-live", "accounts-sort-desc", "accounts-order-failed",
    "accounts-not-bound", "accounts-text200", "accounts-deleted",
    "accounts-deleted-no-backup",
    "invitations-empty", "invitations-one", "invitations-mixed",
    "invitations-minted", "invitations-revoke-confirm", "invitations-error-zero",
    "invitations-error-31", "invitations-error-nonnumeric",
    "invitations-no-match", "invitations-long-redeemed", "log-empty", "log-22", "log-filtered",
    "log-deleted-account", "log-text200",
    "detail-ready", "detail-failed", "detail-not-bound", "detail-unconfirmed",
    "detail-delete", "detail-delete-no-backup", "detail-delete-error",
    "detail-repoint-error",
    "detail-repoint-success", "detail-deleted", "detail-long-email",
    "forbidden-403", "signedout-redirect",
]
ARGS = ["--no-sandbox", "--force-color-profile=srgb", "--disable-lcd-text",
        "--font-render-hinting=none"]
# The detail's two actions sit below the 390 fold; their state frames are the
# same page scrolled to the section the state is about, and the full-page
# frame in HQ's set shows the whole page.
SCROLL_TO = {
    "detail-delete": "#delete",
    "detail-delete-no-backup": "#delete",
    "detail-delete-error": "#delete",
    "detail-repoint-error": "#repoint",
    "detail-repoint-success": "#repoint",
    "invitations-minted": ".issued",
}


async def shoot(browser, folder, path, name, width, height, carry=False):
    page = await browser.new_page(viewport={"width": width, "height": height},
                                  device_scale_factor=1)
    await page.goto(path.as_uri())
    await page.evaluate("document.fonts.ready")
    await page.wait_for_timeout(300)
    target = folder / f"{name}-{width}.png"
    anchor = SCROLL_TO.get(name)
    if anchor:
        # Give the page enough paper below the footer that the section can sit
        # at the top of its own frame; the extra is off-screen in every frame.
        await page.evaluate("document.body.style.paddingBottom='240px'")
        await page.evaluate("(s) => document.querySelector(s).scrollIntoView()", anchor)
        await page.wait_for_timeout(120)
    await page.screenshot(path=str(target))
    full = await page.evaluate("document.body.scrollHeight")
    if full > height:
        await page.evaluate("window.scrollTo(0,0)")
        await page.wait_for_timeout(80)
        await page.screenshot(path=str(folder / f"{name}-{width}-full.png"), full_page=True)
    if carry:
        CARRIED.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(target, CARRIED / target.name)
    print(f"{name} {width} viewport {height} scroll {full}")
    await page.close()


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    ALT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, args=ARGS)
        for name in STATES:
            for width, height in ((1440, 900), (390, 844)):
                await shoot(browser, SHOTS, HERE / "states" / f"{name}.html", name,
                            width, height, carry=name in PUBLISHED)
        for name in DIRECTIONS:
            for width, height in ((1440, 900), (390, 844)):
                await shoot(browser, ALT, HERE / "directions" / f"{name}.html", name,
                            width, height)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
