#!/usr/bin/python3
"""Build the Odile Mobile comps (ODL-1028).

One template, one state body per surface; every state is a self-contained
file that opens from disk with no request (the Cormorant subset and the painted
head are inlined). The states are the design record; probe.py measures them and
shoot.py frames them.

    /usr/bin/python3 docs/design/mobile/build.py
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
WEB = ROOT / "web"
OUT = HERE / "states"

# ---------------------------------------------------------------- the assets

def _font_face() -> str:
    html = (WEB / "index.html").read_text()
    m = re.search(
        r"@font-face\{[^}]*src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\) format\(\"woff2\"\)",
        html,
    )
    if not m:
        raise SystemExit("build.py: the Cormorant subset is not in web/index.html")
    return (
        '@font-face{font-family:"Cormorant Garamond";font-style:normal;'
        "font-weight:300 700;font-display:optional;"
        f'src:url(data:font/woff2;base64,{m.group(1)}) format("woff2");}}'
    )


FONT = _font_face()
# The painted head is the repo's own file by relative path: no request, and
# the generated comps stay small (the font is the one inlined asset).
ICON = "../../../../web/icon-192.png"

# ---------------------------------------------------------------- the glyphs
# Functional glyphs only: 1 px ink stroke on a 20 px box, square caps, no fill
# (BRAND.md §Iconography). The close and the forward arrow are text.

def svg(paths: str, box: str = "0 0 20 20") -> str:
    return (
        f'<svg viewBox="{box}" aria-hidden="true">'
        + "".join(f'<path d="{d}"/>' for d in paths.split("|"))
        + "</svg>"
    )


MENU = svg("M3 5h14|M3 10h14|M3 15h14")
TOOLS = svg("M3 6h8|M15 6h2|M3 14h2|M9 14h8|M11 4v4|M7 12v4")
PLUS = svg("M10 3v14|M3 10h14")
MIC = svg("M10 3a2 2 0 0 1 2 2v4a2 2 0 0 1-4 0V5a2 2 0 0 1 2-2z|M4 9v1a6 6 0 0 0 12 0V9|M10 16v2")
BELL = svg("M10 3a4 4 0 0 1 4 4c0 5 2 6 2 6H4s2-1 2-6a4 4 0 0 1 4-4z|M8.5 16a1.6 1.6 0 0 0 3 0")
CLOCK = svg("M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14z|M10 6v4l2.5 1.5")
PENCIL = svg("M4 16l1-4L14 3l3 3-9 9z|M12 5l3 3")
SEARCH = svg("M9 3a6 6 0 1 0 0 12A6 6 0 0 0 9 3z|M13.5 13.5L17 17")
HOME = svg("M3 9l7-6 7 6v8h-5v-5H8v5H3z")
COPY = svg("M7 6h9v10H7z|M4 3h9v2|M4 5v9")
DOWNLOAD = svg("M10 3v9|M6 8l4 4 4-4|M3 16h14")

STATUS = "Ready"

# ---------------------------------------------------------------- the states


def bar(name: str = "Odile", status: str = STATUS, menu_expanded: str = "false") -> str:
    return f"""<header class="bar">
  <button class="iconbtn" type="button" aria-label="Chats" aria-controls="drawer" aria-expanded="{menu_expanded}" id="menuBtn">{MENU}</button>
  <div class="ident">
    <button class="identity-btn" type="button" aria-label="Inbox"><img class="avatar" src="{ICON}" alt="" width="32" height="32"></button>
    <div class="ident-text">
      <h1>{name}</h1>
      <p class="status label" aria-live="polite">{status}</p>
    </div>
  </div>
  <button class="iconbtn" type="button" aria-label="Tools" aria-expanded="false" aria-controls="tray" id="toolsBtn">{TOOLS}</button>
</header>"""


def composer(draft: str = "", placeholder: str = "Message Odile", focused: bool = False) -> str:
    focus = " autofocus" if focused else ""
    return f"""<footer class="composer" id="composer">
  <div class="field">
    <button class="iconbtn" type="button" aria-label="Add a file">{PLUS}</button>
    <label class="visually-hidden" for="input">Message</label>
    <textarea id="input" rows="1" placeholder="{placeholder}" enterkeyhint="enter"{focus}>{draft}</textarea>
    <button class="iconbtn" type="button" aria-label="Dictate">{MIC}</button>
    <button class="send" type="button" aria-label="Send">&#8594;</button>
  </div>
</footer>"""


def user(text: str, stamp: str) -> str:
    return f"""<article class="msg user">
  <div class="bubble"><p>{text}</p></div>
  <p class="stamp label">{stamp}</p>
</article>"""


CODE = """<div class="code"><pre><code><span class="tok-com"># last run</span>
odile backup --status
<span class="tok-str">ok</span>  1,284 files · <span class="tok-num">3.1 GB</span></code></pre><button class="copy" type="button" aria-label="Copy code">{COPY}</button></div>"""

TABLE = """<div class="table-wrap"><table>
  <caption class="label">Recent backups</caption>
  <thead><tr><th scope="col">When</th><th scope="col" class="num">Files</th><th scope="col" class="num">Size</th></tr></thead>
  <tbody>
    <tr><td>02:00 today</td><td class="num">1,284</td><td class="num">3.1 GB</td></tr>
    <tr><td>02:00 yesterday</td><td class="num">1,279</td><td class="num">3.0 GB</td></tr>
    <tr><td>02:00 5 Dec</td><td class="num">1,271</td><td class="num">3.0 GB</td></tr>
  </tbody>
</table></div>"""


def agent(body: str, stamp: str, action: str = "Copy") -> str:
    return f"""<article class="msg agent">
  <div class="bubble">
    {body}
  </div>
  <div class="actions"><button type="button">{action}</button></div>
  <p class="stamp label">{stamp}</p>
</article>"""


CHAT = (
    user("Back up the machine's files and tell me what moved.", "09:41")
    + agent(
        "<p>The 02:00 backup ran. 1,284 files, 3.1 GB, encrypted on the machine before it left.</p>"
        + CODE
        + TABLE,
        "09:42",
        "Copy",
    )
)

LONG_CHAT = (
    user("What is this key, and does it survive a reboot?", "09:41")
    + agent(
        "<p>The key is <span class=\"tok\">" + "thequickbrownfoxjumpsoverthelazydog" * 8 + "</span>.</p>"
        + "<p>It is sealed to the measured boot, so a reboot opens it without a passphrase.</p>",
        "09:42",
        "Copy",
    )
)

LOG = f'<main class="log" id="log" aria-label="Messages">{CHAT}</main>'
LOG_LONG = f'<main class="log" id="log" aria-label="Messages">{LONG_CHAT}</main>'


def app(name: str = "Odile", log: str = LOG, comp: str | None = None, overlay: str = "", menu_expanded: str = "false") -> str:
    if comp is None:
        comp = composer()
    return f"""<div class="app">
  <a class="skip" href="#log">Skip to messages</a>
  {bar(name, menu_expanded=menu_expanded)}
  {log}
  {comp}
</div>
{overlay}"""


DRAWER = f"""<div class="scrim" aria-hidden="true"></div>
<aside class="drawer" id="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title" tabindex="-1">
  <div class="drawer-head">
    <p class="wordmark" id="drawer-title">Odile</p>
    <button class="iconbtn" type="button" aria-label="Close chats">&#215;</button>
  </div>
  <div class="drawer-list">
    <button class="row" type="button" aria-current="page">
      {HOME}<span class="row-text"><span class="row-title">Odile</span></span>
    </button>
    <button class="row" type="button">{CLOCK}<span class="row-text"><span class="row-title">Scheduled</span></span></button>
    <button class="row" type="button">{PENCIL}<span class="row-text"><span class="row-title">New chat</span></span></button>
    <button class="row" type="button">{SEARCH}<span class="row-text"><span class="row-title">Search</span></span></button>
    <p class="drawer-group label">Chats</p>
    <button class="row" type="button">
      {HOME}<span class="row-text"><span class="row-title">Weather, San Francisco</span><span class="label">8:13 AM</span></span>
    </button>
    <button class="row" type="button">
      {HOME}<span class="row-text"><span class="row-title">Koalas page</span><span class="label">8:12 AM</span></span>
    </button>
    <button class="row" type="button">
      {HOME}<span class="row-text"><span class="row-title">The backup ran</span><span class="label">Yesterday</span></span>
    </button>
  </div>
  <div class="drawer-foot">
    <a class="foot-link" href="/?view=desktop">Desktop version <span class="arrow" aria-hidden="true">&#8594;</span></a>
    <button class="foot-link" type="button">Install Odile on your phone <span class="arrow" aria-hidden="true">{DOWNLOAD}</span></button>
    <div class="foot-row">
      <span></span>
      <button class="iconbtn" type="button" aria-label="Notifications off" title="Notifications off">{BELL}</button>
    </div>
  </div>
</aside>"""

INSTALL = f"""<div class="scrim" aria-hidden="true"></div>
<section class="sheet" role="dialog" aria-modal="true" aria-labelledby="install-title" tabindex="-1">
  <h2 id="install-title">Keep Odile on your phone</h2>
  <p class="body">One tap from the home screen. The same agent, the same machine.</p>
  <button class="button" type="button">Add to home screen</button>
  <button class="quiet" type="button">Not now</button>
</section>"""

INSTALL_IOS = f"""<div class="scrim" aria-hidden="true"></div>
<section class="sheet" role="dialog" aria-modal="true" aria-labelledby="install-title" tabindex="-1">
  <h2 id="install-title">Keep Odile on your phone</h2>
  <p class="body">One tap from the home screen. The same agent, the same machine.</p>
  <ol class="steps">
    <li>Tap Share in Safari.</li>
    <li>Tap Add to Home Screen.</li>
    <li>Tap Add.</li>
  </ol>
  <button class="quiet" type="button">Close</button>
</section>"""

PUSH = f"""<div class="scrim" aria-hidden="true"></div>
<section class="sheet" role="dialog" aria-modal="true" aria-labelledby="push-title" tabindex="-1">
  <h2 id="push-title">Notifications</h2>
  <p class="body">Approvals and replies, even when the app is closed.</p>
  <p class="note">The lock screen says that Odile needs you, not what was said.</p>
  <button class="button" type="button">Turn on notifications</button>
  <button class="quiet" type="button">Not now</button>
</section>"""

PUSH_BLOCKED = f"""<div class="scrim" aria-hidden="true"></div>
<section class="sheet" role="dialog" aria-modal="true" aria-labelledby="push-title" tabindex="-1">
  <h2 id="push-title">Notifications</h2>
  <p class="body">Notifications are off in your browser.</p>
  <p class="note">Turn them on in Settings, then come back.</p>
  <button class="button" type="button">Try again</button>
  <button class="quiet" type="button">Close</button>
</section>"""


def login(error: str = "", invalid: bool = False) -> str:
    inv = ' aria-invalid="true" aria-describedby="form-error"' if invalid else ""
    err = f'<p class="error" id="form-error" role="alert">{error}</p>'
    if not invalid:
        err = '<p class="error" id="form-error" role="alert"></p>'
    return f"""<main class="login">
  <div class="column">
    <p class="wordmark">Odile</p>
    <h1>Sign in</h1>
    <p class="lede">Your own computer, with an agent inside it.</p>
    <p class="boundary">The disk key is sealed to the measured boot, and no one at Odile holds it.</p>
    <form method="post" action="/auth/password-login" data-provider="basic">
      <div class="pair">
        <label for="username">Username</label>
        <input id="username" name="username" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" required{inv}>
      </div>
      <div class="pair">
        <label for="password">Password</label>
        <input id="password" name="password" type="password" autocomplete="current-password" required{inv}>
      </div>
      {err}
      <button class="button" type="submit">Sign in</button>
    </form>
    <a class="proof" href="/verify">Check the boot report <span class="arrow" aria-hidden="true">&#8594;</span></a>
  </div>
</main>"""


HANDOFF = f"""<div class="desk">
  <div class="desk-bar">
    <p class="wordmark">Odile</p>
    <a class="handoff-link" href="/?view=mobile">Odile on your phone <span class="arrow" aria-hidden="true">&#8594;</span></a>
  </div>
  <div class="desk-body">
    <aside class="desk-side">
      <a class="handoff-link" href="/?view=mobile">Odile on your phone <span class="arrow" aria-hidden="true">&#8594;</span></a>
    </aside>
    <main class="desk-main">
      <h1>The backup ran</h1>
      <p>1,284 files, 3.1 GB, encrypted on the machine. The next one starts at 02:00.</p>
    </main>
  </div>
</div>"""

STATES = {
    "login": (login(), "Sign in — Odile"),
    "login-error": (
        login("That username or password did not match.", invalid=True),
        "Sign in — Odile",
    ),
    "chat": (app(), "Odile"),
    "chat-long": (app(name="Bartholomew the Keeper", log=LOG_LONG), "Bartholomew the Keeper — Odile"),
    "composer": (app(comp=composer("Draft: the sealing key and the reboot", focused=True)), "Odile"),
    "drawer": (app(overlay=DRAWER, menu_expanded="true"), "Chats — Odile"),
    "install": (app(overlay=INSTALL), "Odile"),
    "install-ios": (app(overlay=INSTALL_IOS), "Odile"),
    "push": (app(overlay=PUSH), "Odile"),
    "push-blocked": (app(overlay=PUSH_BLOCKED), "Odile"),
    "handoff": (HANDOFF, "The backup ran — Odile"),
}

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light">
<title>__TITLE__</title>
<meta name="reference" content="__REFERENCE__">
<!-- Icon: Lucas Cranach the Elder, Saints Christina and Ottilia (Katharinenaltar,
     Dresden). Public domain. Source: Wikimedia Commons. -->
<link rel="stylesheet" href="../font.css">
<link rel="stylesheet" href="../comp.css">
<style>
/* The comp's own state rules, after the sheet. */
.visually-hidden{position:absolute!important;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
__EXTRA__
</style>
</head>
<body class="__BODY__">
__STATE__
</body>
</html>
"""

REFERENCES = {
    "login": "Hermes Agent /login at 390 (measured, before) + Odile demo sign-in (deploy/demo-host/login.html)",
    "login-error": "Hermes Agent /login at 390 (measured, before) + Odile demo sign-in (deploy/demo-host/login.html)",
    "chat": "the mobile spike /m/ at 390 (measured, layout reference) + Apple Messages (HIG: pinned composer, 44 pt targets)",
    "chat-long": "the mobile spike /m/ at 390 (measured, layout reference) + Apple Messages (HIG)",
    "composer": "the mobile spike /m/ at 390 (measured, layout reference) + Apple Messages (HIG)",
    "drawer": "the mobile spike drawer at 390 (measured) + Apple HIG Navigation (44 pt rows) / Material 3 drawer (48 dp)",
    "install": "Chrome Android install sheet (Material 3) + Apple HIG Add to Home Screen",
    "install-ios": "Apple HIG Add to Home Screen + Chrome Android install sheet (Material 3)",
    "push": "Material 3 notification permission sheet + Apple HIG notifications (installed app only)",
    "push-blocked": "Material 3 notification permission sheet + Apple HIG notifications",
    "handoff": "Tenant desktop / at 390 (measured, spike) + Apple HIG Adaptivity (compact width)",
}


def main() -> None:
    (HERE / "font.css").write_text(FONT + "\n")
    OUT.mkdir(exist_ok=True)
    for name, (body, title) in STATES.items():
        extra = ""
        if name == "composer":
            # The keyboard-open viewport: the compose state is shot twice.
            extra = ""
        page = (
            TEMPLATE.replace("__TITLE__", title)
            .replace("__REFERENCE__", REFERENCES.get(name, ""))

            .replace("__EXTRA__", extra)
            .replace("__BODY__", "app-shell" if name not in ("login", "login-error", "handoff") else "page")
            .replace("__STATE__", body)
        )
        (OUT / f"{name}.html").write_text(page)
        print(f"states/{name}.html  {len(page):,} B")

    tpl = (HERE / "odile-mobile.css.tpl").read_text()
    if "__FONT__" not in tpl:
        raise SystemExit("build.py: odile-mobile.css.tpl has no __FONT__ slot")
    runtime = tpl.replace("__FONT__", re.search(r"base64,([A-Za-z0-9+/=]+)", FONT).group(1))
    (HERE / "odile-mobile.css").write_text(runtime)
    print(f"odile-mobile.css  {len(runtime):,} B")


if __name__ == "__main__":
    main()
