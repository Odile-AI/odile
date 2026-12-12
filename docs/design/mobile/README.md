# Odile Mobile — the Designer's comps and cut (ODL-1028)

The phone surface is `/m/` on the tenant's own origin: the pinned Hermes Mini
plugin, branded as Odile. **Superseded 2026-12-10 (t_eb52d186,
DECISION-odile-mobile §12):** ODL-1040 retires that renderer — `/m` and every
path under it answer `302 /` with `Cache-Control: no-store`, and the phone
surface is the v1.0.0 shell at `/`; the next layer at `/m/` is ODL-1041's
installable + Web Push + branding layer, with no vendor UI. This directory is
the design record, and the comps below are kept. `BRAND.md` §Odile Mobile is
the rule for what survives and is ODL-1041's layer — the manifest's paper, the
one painted head and the icon set, the install and notification sheets' copy,
"Hermes Mini" never user-visible, light only — not for the retired renderer;
the surface record, the copy deck and the verdict are `docs/brand/MOBILE.md`
(HQ-only by repo rule).

## What is here

| File | What it is |
|---|---|
| `comp.css` | the comp sheet: tokens, header, chat, composer, drawer, sheets, login, handoff. The readable source of the cut; every measurement in `probe.json` is taken from it. |
| `build.py` | renders `states/*.html` — one file per state, linking `comp.css` and the generated `font.css` (the Cormorant subset), with the painted head read from `web/icon-192.png` by relative path; also writes `odile-mobile.css` from its `.tpl`. |
| `odile-mobile.css.tpl` → `odile-mobile.css` | the runtime overlay the Builder copies into the plugin as `dashboard/odile-mobile.css`, keyed to the pinned plugin's class names (2e462f6). |
| `pwa.json` | the manifest the Builder copies over `dashboard/pwa.json`: name/short name Odile, `start_url`/`scope` `/m/`, paper `theme_color`/`background_color`, the three icons, the share target kept. |
| `assets/` | the two files the website icon set does not carry: `icon-maskable-512.png` (the 512 master at 75 % on paper) and `icon-64.png`; `avatar-placeholder.png` is the paper medallion that replaces the vendor's second artwork. `build_assets.py` is deterministic; `--check` compares. |
| `states/*.html` | the eleven comps: login, login-error, chat, chat-long, composer, drawer, install, install-ios, push, push-blocked, handoff. |
| `probe.py` → `probe.json` | the measurement record: page overflow, 44 px targets, contrast sampled off the render, focus, keyboard walk, simulated iPhone 14 safe areas, the keyboard-open viewport and a 32 px-root (200 %) pass at 390 and 320. Committed. |
| `shoot.py` → `shots/` | the frames at 390/320 (plus 1024, 200 % and keyboard-open). `shots/` is untracked: the leak scanner reads PNG bytes as text. The card's rendered record lives at `docs/brand/shots/odile-mobile/` (HQ-only). |

```sh
/usr/bin/python3 docs/design/mobile/build.py
/usr/bin/python3 docs/design/mobile/assets/build_assets.py
/usr/bin/python3 docs/design/mobile/probe.py > docs/design/mobile/probe.json
/usr/bin/python3 docs/design/mobile/shoot.py
```

`probe.py` and `shoot.py` need Playwright for `/usr/bin/python3` and the
Chromium at `/root/.hermes/tools/chromium-1208/chrome-linux64/chrome`; change
`CHROME` if the binary moves. Every frame is `device_scale_factor` 1, so
`chat-390.png` is a true 390 × 844 viewport.

## The states and their references

The pair is recorded in each state's `<meta name="reference">` and in
`probe.json`; the login's before-state and the chat/drawer layout reference
were measured on the live spike (`https://mini.odile.fyi/m/`), the native
patterns are the published HIG/Material values (44 pt / 48 dp), not a pixel
claim.

| State | Pair |
|---|---|
| Login | Hermes Agent `/login` at 390 (measured, before) · the Odile demo sign-in (`deploy/demo-host/login.html`, measured) |
| Chat, composer | Hermes Mini spike `/m/` at 390 (measured, layout) · Apple Messages HIG (pinned composer, 44 pt) |
| Drawer | Hermes Mini spike drawer (measured) · Apple HIG Navigation / Material 3 drawer |
| Install | Chrome Android install sheet (Material 3) · Apple HIG Add to Home Screen |
| Push | Material 3 notification permission sheet · Apple HIG notifications (installed app only) |
| Handoff | Tenant desktop `/` at 390 (measured) · Apple HIG Adaptivity (compact width) |

## What the Builder copies

**Retired 2026-12-10 (t_eb52d186, DECISION-odile-mobile §12):** nothing here
is copied into a plugin any more; the files are kept as the record of
ODL-1028's cut.

`docs/brand/MOBILE.md` §4 (Asset inventory — paths, sizes, hashes) carries
every path, size and sha256; §9 (Builder conditions) is the apply order. The
short form: `odile-mobile.css` and the six icon files go into `dashboard/`;
`pwa.json` replaces the manifest; the login
template is replaced wholesale (the vendor page is one inline `<style>`, so it
cannot be themed from outside); `index.html` loses `maximum-scale` and
`user-scalable=no`, gains `color-scheme: light` and one paper `theme-color`,
and drops the pre-paint dark-theme script; the drawer head, the two footer
links and the two sheets are the only new markup.

## The shots

`shots/` is a working directory. `docs/brand/shots/odile-mobile/` holds the
frames the card quotes, including the two "before" frames of the live
Hermes-branded login and the spike's chat/drawer.
