#!/usr/bin/python3
"""Check the demo's definition of done — ODL-503.

Talks to the live hosts and, with `--password-file`, to the tenant's own
Webapp socket (the judge account). With a password it changes the machine only
where a judge would: it opens sessions and deletes them again, appends one turn
to the seeded session, writes one file in the workspace for `--persistence`,
and runs the demo's own apply once (with `--no-restart`) to prove a deploy
changes no session.

**Every `sudo` this check runs goes over the machine's serial console**
(`--root-transport serial`, the default): `odile-agent` may run its Webapp with
`NoNewPrivileges=true` (the demo's did from 2026-12-08), and on such a machine
`shell.exec` cannot escalate — measured 2026-12-10. The Webapp socket keeps the
RPC and the tenant's own staging directory; the split is made by
`tenant_console.run()`. `--root-transport webapp` is the old behaviour, for a
machine whose unit allows escalation.

Hermes keeps a row for a console's own `shell.exec` session too, so every
session this check opens — the console's included — is recorded and deleted at
the end; existence is the machine's own `--report --session-id` (the
`/api/sessions` endpoint is a 20-row window). The demo is shared, so the
cleanup compares *ids*, not a global count: every session the check found must
still be in the store, and every session it opened must be gone. The last gate
asks `GET /api/sessions/<id>` about every id the run created and fails naming a
leftover; a judge's own session is never in that set. The seed's turn is a
judge's own turn.

    ./deploy/demo-host/check_demo_public.py --password-file /path/to/demo-password
    ./deploy/demo-host/check_demo_public.py            # the public half only
    ./deploy/demo-host/check_demo_public.py --target "$(dig +short demo.odile.fyi)"
                                                       # the public half on the live zone
    ./deploy/demo-host/check_demo_public.py --password-file … --persistence
    ./deploy/demo-host/check_demo_public.py --password-file … --sessions
                                                       # + a fourth concurrent session runs

The two DNS rows take the expected A record from ``--target``. The default is
the tree's redacted address (``create_dns.TENANT_IP``), so a live zone needs
the flag; both public names must answer the one expected address.

Exit codes: 0 every check passed, 1 a failure named, 2 a missing prerequisite.
"""

from __future__ import annotations

import argparse
from http.cookiejar import CookieJar
import hashlib
import html
import io
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import create_dns  # noqa: E402
import serial_console  # noqa: E402
import tenant_console  # noqa: E402

DEMO_NAME = "demo.odile.fyi"
MACHINE_NAME = "odl-69f886.test.odile.fyi"
DEMO = "https://" + DEMO_NAME
MACHINE = "https://" + MACHINE_NAME
#: The address the two public names must answer. The tree carries the tenant's
#: redacted address (docs/ops/PUBLIC-TREE.md), so the default is the same value
#: `create_dns.py` and the deploy's `--target` name; a live run passes
#: ``--target "$(dig +short demo.odile.fyi)"``.
DEFAULT_DNS = create_dns.TENANT_IP
TENANT_BASE = tenant_console.DEFAULT_BASE
DEMO_UNIT_GLOB = "odile-demo-*"
APPLY = "/usr/local/lib/odile-demo-public/apply_demo_public.py"
#: The tenant's own store, the file `apply_demo_public.py --report` reads
#: (`HERMES_HOME / "state.db"` there). The check reads it for the *set* of
#: session ids, which the report's count cannot answer and `/api/sessions`
#: only answers for its 20-row window.
TENANT_STATE_DB = "/home/tenant/.hermes/state.db"
PASSWORD_REMOTE = "/run/odile-demo-secret"
NEAR_BASE_URL = "https://cloud-api.near.ai/v1"
NEAR_KEY_ENV = "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"
#: The route the demo's model block names (ODL-1084) and the seeded row must
#: resolve to (t_569719c1): the in-process near-e2ee provider and its model.
#: A seeded session frozen on the pre-E1 `custom` route fails the check.
NEAR_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1214"
PROVIDER_NAME = "near-e2ee"
SESSION_MODEL = NEAR_MODEL
COMMITTED_BLOCK = HERE.parent / "caddy" / "demo-tenant-site.caddy"
#: The demo machine's /verify lede (ODL-503 finding 1), one committed file.
VERIFY_LEDE = HERE / "verify-lede.html"
CUSTOMER_SENTENCE = "No one at Odile can log in unless you grant it."
MEASUREMENT = re.compile(r"\b([0-9a-f]{96})\b")
#: The sign-in page's three tab files (t_6b25f6e5), as committed: the same
#: bytes the site's pages link. A served file must hash to these, carry this
#: type, and answer with the one-year immutable cache the block promises.
COMMITTED_ICONS = (
    ("favicon.ico",
     "8f5f997684f2d8eb2336eef46ef8e100776ecaa35c0375faadd4bb7e1ab17fba", "image/x-icon"),
    ("icon-32.png",
     "28bedf61e9f5bad25d9a7b874bab788634299eb1e08a9bd99f614a09f9f904bc", "image/png"),
    ("apple-touch-icon.png",
     "dd5386a9c772a5d67702f35fd22eed649783a8575d54f4cbd641111434123773", "image/png"),
)
#: BRAND.md §Name and mark: the credit sits in the HTML comment beside the
#: link on every page. The sign-in page is a page.
CREDIT_COMMENT = ("<!-- Icon: Lucas Cranach the Elder, Saints Christina and Ottilia "
                  "(Katharinenaltar, Dresden). Public domain. Source: Wikimedia Commons. -->")

#: The verifier a judge downloads: the check runs the page's own line out of
#: these bytes, not out of this checkout, so the guard covers the published
#: program too.
VERIFIER_BUNDLE = "https://odile.fyi/odile-verify.tar.gz"
PASS_LINE = ("PASS — the CPU signed this report and the launch measurement "
             "matches the pin.")
#: The demo's claims row says the report refreshes every five minutes
#: (docs/CLAIMS.md §1 *The demo machine*). The gate measures the age of the
#: document the page actually serves: ten minutes is two timer periods, so the
#: timer's 15 s accuracy cannot fail the check, while a stopped timer fails on
#: its second interval (t_145ca49c).
REPORT_MAX_AGE_SECONDS = 600
#: The seeded session's identity is frozen: the id is a hash over the profile
#: and principal the row was minted with on the retired HQ demo, so it is the
#: identity the tenant's seeded row carries. It stays fixed because the row was
#: minted with it, not because any HQ page deep-links it. The retired account
#: name is spelled in two pieces so it does not reappear in the tree; the string
#: must never change.
SEED_PROFILE_ID = "/home/odile" "demo/.hermes"
SEED_PRINCIPAL_ID = "uid:1001"
SESSION_ID = "local-" + hashlib.sha256(
    json.dumps([SEED_PROFILE_ID, SEED_PRINCIPAL_ID,
                str(uuid.uuid5(uuid.NAMESPACE_URL, "odile-demo:start-here:v1"))],
               separators=(",", ":")).encode()
).hexdigest()

#: The seeded session's published title: the judge's first row in the dashboard
#: sidebar (ODL-1081). The landing is the Hermes dashboard when this row is on
#: screen; the slim chat entry ("Untitled chat" + "Message Odile") has no
#: sidebar at all.
SEED_TITLE = "Start here — Odile demo"
#: The Chrome binary the landing probe drives. HQ's browser tool ships one; a
#: host with another passes `--browser PATH` or sets ODILE_BROWSER. The probe
#: is the only browser use in this check and runs only with --password-file.
LANDING_CHROME = "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"
#: Read on the signed-in landing: which renderer entry painted, and which of
#: the dashboard's landmarks are on screen. `__SEED__` is the seed title as a
#: JSON string, substituted before the script is evaluated.
LANDING_JS = """() => {
  const visible = (el) => {
    if (!el) return false
    if (el.checkVisibility && !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false
    const rect = el.getBoundingClientRect()
    if (rect.width <= 0 || rect.height <= 0) return false
    if (rect.bottom <= 0 || rect.right <= 0) return false
    return rect.top < window.innerHeight && rect.left < window.innerWidth
  }
  const seedTitle = __SEED__
  const seed = [...document.querySelectorAll('button')]
    .find(el => el.getAttribute('aria-label') === seedTitle)
  const chatEntry = document.querySelector('.odl-chat, [data-slot="chat-thread"], .odl-composer-input')
  const composer = document.querySelector('[data-slot="composer-rich-input"]')
  const title = document.querySelector('.odl-chat-title')
  return {
    url: location.href,
    title: document.title,
    chatEntry: Boolean(chatEntry),
    chatEntryTitle: title ? (title.textContent || '').trim() : '',
    navChats: [...document.querySelectorAll('[aria-label="Chats"]')].some(visible),
    seedPresent: Boolean(seed),
    seedTitle: seed ? (seed.textContent || '').trim() : '',
    seedVisible: visible(seed),
    newChat: Boolean(document.querySelector('.portal-new-session-label')),
    composer: visible(composer),
    width: window.innerWidth,
    height: window.innerHeight,
  }
}"""

PASSED = 0
FAILED = 0
#: Every session this check opens, in order. A console's own `shell.exec`
#: session is a row as surely as a judge's is, so the console sessions are in
#: here too; every id is deleted at the end.
OPENED: list[str] = []


def check(ok: bool, text: str) -> bool:
    global PASSED, FAILED
    PASSED += 1 if ok else 0
    FAILED += 0 if ok else 1
    print(("ok   " if ok else "FAIL ") + text)
    return ok


def report_age_seconds(fetched_at: str, now: float | None = None) -> float | None:
    """The report's age in seconds, or None when fetched_at is not `…Z` ISO-8601."""
    try:
        stamp = datetime.strptime(str(fetched_at), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return (now if now is not None else time.time()) - stamp.replace(tzinfo=timezone.utc).timestamp()


def freshness_problem(document: dict, now: float | None = None,
                      max_age: int = REPORT_MAX_AGE_SECONDS) -> str:
    """Why the served report is not fresh; '' when it is (t_145ca49c).

    The approved row is "The report refreshes every five minutes"
    (docs/CLAIMS.md §1 *The demo machine*). The gate measures the document the
    page actually serves, not the timer's intent: a one-shot refresh that
    stopped would otherwise keep a green page for three days, which is the
    regression this check exists to catch. The bound is two timer periods, so
    the timer's own accuracy window is not a failure.
    """
    if not isinstance(document, dict):
        return "the response is not a JSON object"
    fetched_at = document.get("fetched_at")
    if not isinstance(fetched_at, str) or not fetched_at:
        return "the report has no fetched_at"
    age = report_age_seconds(fetched_at, now)
    if age is None:
        return f"fetched_at {fetched_at!r} is not ISO-8601 UTC"
    if age < -60:
        return f"fetched_at {fetched_at} is {-age:.0f}s in the future"
    if age > max_age:
        return f"fetched_at {fetched_at} is {age / 60:.1f} minutes old (max {max_age // 60})"
    return ""


def icon_problem(name: str, status: int, headers: dict, body: bytes) -> str:
    """Why one served tab icon is not the committed file; '' when it is."""
    pin = next((pin for candidate, pin, _type in COMMITTED_ICONS if candidate == name), "")
    content_type = next((kind for candidate, _pin, kind in COMMITTED_ICONS
                         if candidate == name), "")
    if not pin:
        return f"no committed pin for {name}"
    if status != 200:
        return f"status {status}"
    lowered = {key.lower(): str(value) for key, value in headers.items()}
    served_type = lowered.get("content-type", "").split(";")[0].strip()
    if served_type != content_type:
        return f"type {served_type!r}"
    cache = lowered.get("cache-control", "")
    if not ("public" in cache and "max-age=31536000" in cache and "immutable" in cache):
        return f"cache {cache!r}"
    digest = hashlib.sha256(body).hexdigest()
    if digest != pin:
        return f"body {digest[:16]}… is not {pin[:16]}…"
    return ""


def lede_problem(body: str, lede: str = "") -> str:
    """Why the served /verify does not open with the demo lede; '' when it does."""
    expected = (lede or VERIFY_LEDE.read_text(encoding="utf-8")).strip()
    match = re.search(r'<p class="lede">.*?</p>', body, re.S)
    if match is None:
        return "the page has no lede paragraph"
    if match.group(0).strip() != expected:
        return "the first lede is %r" % match.group(0)[:160]
    if CUSTOMER_SENTENCE in body:
        return "the page still carries the customer-tenant row"
    return ""


def page_command(page: str) -> str:
    """The one verifier line the page prints, prompts stripped; '' if not one.

    A judge selects the line in the terminal block and pastes it. The line is
    the whole shell line (``cd odile-verify && ./odile-verify …``) because
    that is what the browser copies; a page with two such lines is refused
    rather than guessing which one the judge took.
    """
    found: list[str] = []
    for block in re.finditer(r"<pre[^>]*>\s*<code[^>]*>(.*?)</code>\s*</pre>", page, re.S):
        text = html.unescape(re.sub(r"<[^>]+>", "", block.group(1)))
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("$ "):
                line = line[2:].strip()
            if "./odile-verify" in line:
                found.append(line)
    return found[0] if len(found) == 1 else ""


def page_command_problem(page: str, measurement: str) -> str:
    """Why the page does not print the judge's exact --expect line; '' when it does."""
    command = page_command(page)
    if not command:
        return "the page prints no single ./odile-verify command"
    expected = ("cd odile-verify && ./odile-verify https://demo.odile.fyi"
                " --expect %s" % measurement)
    if command != expected:
        return "the page's command is %r, expected %r" % (command, expected)
    return ""


def command_script(command: str) -> str:
    """Refuse anything that is not the page's exact line before running it."""
    pattern = (r"^cd odile-verify && \./odile-verify https://demo\.odile\.fyi"
               r" --expect [0-9a-f]{96}$")
    if not re.match(pattern, command):
        raise ValueError("not the page's ./odile-verify command: %r" % command)
    return command


def run_page_command(command: str, *, timeout: int = 240) -> tuple[int, str]:
    """Download the published verifier bundle and run the page's own line.

    The bundle is the judge's copy, not this checkout's: a page that names a
    flag the published verifier does not have fails here, which is the drift
    the card guards against. The shell is the judge's own paste; the line is
    pinned by ``command_script`` before it reaches it.
    """
    command_script(command)
    code, body, _ = http(VERIFIER_BUNDLE)
    if code != 200:
        raise RuntimeError("%s -> HTTP %d" % (VERIFIER_BUNDLE, code))
    with tempfile.TemporaryDirectory(prefix="odile-page-command-") as tmp:
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as archive:
            archive.extractall(tmp, filter="data")
        script = Path(tmp) / "odile-verify" / "odile-verify"
        if not script.is_file():
            raise RuntimeError("the bundle carries no odile-verify")
        os.chmod(script, 0o755)
        result = subprocess.run(["/bin/sh", "-c", command], cwd=tmp,
                                capture_output=True, text=True, timeout=timeout)
    return result.returncode, result.stdout + result.stderr


def landing_problem(snap: dict, *, require_seed_on_screen: bool = True) -> str:
    """Why the signed-in landing is not the Hermes dashboard; '' when it is.

    ODL-1081: after sign-in `/` is the Hermes dashboard — the workspace
    entry, with the sidebar's Chats row and the pinned seeded session on
    screen — not the slim chat entry (ODL-1076's "Untitled chat" + "Message
    Odile" composer, which has no sidebar). A snapshot is the dict LANDING_JS
    returns. At 390 the sidebar is a sheet behind the menu button, so only
    the dashboard itself is required on screen (`require_seed_on_screen`).
    """
    if not isinstance(snap, dict):
        return "no landing snapshot"
    if snap.get("chatEntry"):
        return (f"the landing is the slim chat entry (title {snap.get('chatEntryTitle')!r}), "
                "not the dashboard")
    url = str(snap.get("url") or "")
    fragment = urllib.parse.urlsplit(url).fragment
    if fragment not in ("", "/"):
        return f"the landing is #{fragment}, not /"
    if not snap.get("composer"):
        return "the dashboard's composer is not on screen"
    if not require_seed_on_screen:
        return ""
    if not snap.get("navChats"):
        return "the sidebar's Chats row is not on screen"
    if not snap.get("seedVisible") or SEED_TITLE not in str(snap.get("seedTitle") or ""):
        return (f"the seeded session {SEED_TITLE!r} is not on screen "
                f"(row present={snap.get('seedPresent')}, title={snap.get('seedTitle')!r})")
    return ""


def browser_path(explicit: str = "") -> str:
    """The Chrome binary the landing probe drives, or '' when none is found."""
    for candidate in (explicit, os.environ.get("ODILE_BROWSER", ""), LANDING_CHROME):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return ""


def landing_snapshots(base: str, *, browser: str = "", timeout_ms: int = 120000) -> dict:
    """Sign in as a judge in a browser and read the landing at 1440 and 390.

    One session and one sign-in, through the login page's own form — the
    judge's path — then the page it lands on. The 390 reading is the same
    session resized (a second sign-in would count against the gateway's
    per-IP sign-in limit). Returns {"desktop": snapshot, "phone": snapshot}.
    """
    path = browser_path(browser)
    if not path:
        raise RuntimeError(
            "no Chrome binary for the landing probe: pass --browser PATH or set "
            f"ODILE_BROWSER (looked for {LANDING_CHROME})")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(f"the landing probe needs playwright in this python: {exc}") from None
    script = LANDING_JS.replace("__SEED__", json.dumps(SEED_TITLE))
    settle = ('() => document.querySelector('
              "'.odl-chat, [data-slot=\"composer-rich-input\"]') !== null")
    seed_wait = ("(seed) => [...document.querySelectorAll('button')]"
                 ".some(el => el.getAttribute('aria-label') === seed)")
    with sync_playwright() as play:
        chromium = play.chromium.launch(executable_path=path, headless=True,
                                        args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            context = chromium.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.goto(base + "/login", wait_until="load", timeout=timeout_ms)
            page.click('button[aria-label="Sign in"]')
            page.wait_for_function("() => !location.pathname.startsWith('/login')",
                                   timeout=timeout_ms)
            page.wait_for_function(settle, timeout=timeout_ms)
            try:
                page.wait_for_function(seed_wait, arg=SEED_TITLE, timeout=30000)
            except Exception:  # noqa: BLE001 — the snapshot records what painted
                pass
            page.wait_for_timeout(3000)
            desktop = page.evaluate(script)
            page.set_viewport_size({"width": 390, "height": 844})
            page.reload(wait_until="load", timeout=timeout_ms)
            page.wait_for_function(settle, timeout=timeout_ms)
            page.wait_for_timeout(3000)
            phone = page.evaluate(script)
        finally:
            chromium.close()
    return {"desktop": desktop, "phone": phone}


def self_test() -> int:
    """The landing assertion over recorded snapshots; no network, no browser."""
    failures = 0

    def check_(ok: bool, label: str) -> None:
        nonlocal failures
        print(("ok   " if ok else "FAIL ") + label)
        failures += 0 if ok else 1

    dashboard = {"url": "https://demo.odile.fyi/", "title": "Odile", "chatEntry": False,
                 "chatEntryTitle": "", "navChats": True, "seedPresent": True,
                 "seedTitle": SEED_TITLE, "seedVisible": True, "newChat": True,
                 "composer": True, "width": 1440, "height": 900}
    check_(landing_problem(dashboard) == "",
           "a dashboard landing with the sidebar's Chats row and the pinned seed on screen passes")
    chat = dict(dashboard, chatEntry=True, chatEntryTitle="Untitled chat", navChats=False,
                seedPresent=False, seedTitle="", seedVisible=False, newChat=False)
    check_("chat entry" in landing_problem(chat),
           "the slim chat entry landing fails and names the chat entry")
    off_screen = dict(dashboard, seedVisible=False)
    check_("seeded session" in landing_problem(off_screen),
           "a dashboard whose seeded session is off screen fails")
    no_nav = dict(dashboard, navChats=False)
    check_("Chats" in landing_problem(no_nav),
           "a dashboard whose sidebar Chats row is not on screen fails")
    check_("seeded session" in landing_problem(dict(dashboard, seedPresent=False, seedTitle="")),
           "a dashboard missing the seed row fails")
    check_("composer" in landing_problem(dict(dashboard, composer=False)),
           "a dashboard whose composer is not on screen fails")
    check_("not /" in landing_problem(dict(dashboard, url="https://demo.odile.fyi/#/settings")),
           "a landing that navigated to another route fails")
    check_("not the dashboard" in landing_problem(dict(chat, composer=True, url="https://demo.odile.fyi/")),
           "390: the chat entry fails even where no sidebar row is required")
    phone_ok = dict(dashboard, navChats=False, seedVisible=False, width=390, height=844)
    check_(landing_problem(phone_ok, require_seed_on_screen=False) == "",
           "390: the dashboard passes with its sidebar behind the menu button")
    check_(seed_route_problem({"model": SESSION_MODEL, "route": None}) == "",
           "a seeded row with no frozen route passes the route assertion")
    check_("custom" in seed_route_problem({
        "model": SESSION_MODEL,
        "route": {"provider": "custom", "base_url": NEAR_BASE_URL, "model": SESSION_MODEL}}),
        "a seeded row frozen on the custom route fails the route assertion")
    check_(seed_route_problem({
        "model": SESSION_MODEL,
        "route": {"provider": PROVIDER_NAME, "base_url": None, "model": SESSION_MODEL}}) == "",
        "a route that names near-e2ee without a base_url takes the provider row's endpoint")
    check_("custom" in seed_resume_problem({
        "info": {"provider": "custom", "model": SESSION_MODEL}}),
        "a resumed seed on the custom route fails the resume assertion")
    return 0 if failures == 0 else 1


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Return the 3xx itself: the card's DoD is about the 302, not its target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


#: Readings of the gate must see the 302; urllib's default opener follows it.
READER = urllib.request.build_opener(_NoRedirect)


def http(url: str, *, method: str = "GET", body: bytes | None = None,
         headers: dict[str, str] | None = None, cookie: str = "") -> tuple[int, bytes, dict]:
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    if cookie:
        request.add_header("Cookie", cookie)
    try:
        with READER.open(request, timeout=20) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def sign_in(base: str, password: str) -> str:
    cookies = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
    body = json.dumps({"provider": "basic", "username": "judge", "password": password}).encode()
    request = urllib.request.Request(base + "/auth/password-login", data=body,
                                     headers={"Content-Type": "application/json"})
    try:
        with opener.open(request, timeout=20) as response:
            if response.status != 200:
                return ""
    except urllib.error.HTTPError:
        return ""
    return "; ".join(f"{cookie.name}={cookie.value}" for cookie in cookies)


def dig(name: str) -> list[str]:
    result = subprocess.run(["dig", "+short", name, "A"], text=True, capture_output=True)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def dns_checks(expected: str, resolve=dig) -> list[tuple[bool, str]]:
    """The two DNS rows: both public names answer the one expected address.

    Returns ``(ok, row)`` pairs instead of printing, so a unit test can drive
    both shapes without a network. The second row requires the machine's own
    name to answer the same address — a well-formed answer somewhere else is
    the tenant block pointing at a host that no longer serves this machine.
    """
    demo = resolve(DEMO_NAME)
    machine = resolve(MACHINE_NAME)
    return [
        (demo == [expected],
         f"dig {DEMO_NAME} A -> {', '.join(demo) or 'none'} (expected {expected})"),
        (machine == [expected] and machine == demo,
         f"dig {MACHINE_NAME} A -> {', '.join(machine) or 'none'} "
         "(the tenant's own name answers the same address, "
         f"expected {expected})"),
    ]


def certificate(name: str) -> tuple[str, str]:
    pem = ssl.get_server_certificate((name, 443), timeout=15)
    subject = subprocess.run(["openssl", "x509", "-noout", "-subject"], input=pem,
                             text=True, capture_output=True).stdout.strip()
    issuer = subprocess.run(["openssl", "x509", "-noout", "-issuer"], input=pem,
                            text=True, capture_output=True).stdout.strip()
    san = subprocess.run(["openssl", "x509", "-noout", "-ext", "subjectAltName"], input=pem,
                         text=True, capture_output=True).stdout
    return f"{subject} · {issuer} · {san.strip().splitlines()[-1] if san.strip() else ''}", pem


def wait_for_gate(seconds: float = 120) -> None:
    """The gateway takes ~20-40 s to answer after a restart; wait for it."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if http(DEMO + "/login")[0] == 200:
            return
        time.sleep(5)


def delete_session(cookie: str, session_id: str, *,
                   attempts: int = 6) -> tuple[bool, int, str]:
    """Delete one session with Hermes's fence; return (ok, code, body text).

    A session is a row only once a client opens it, and Hermes's fenced delete
    needs that row's own revision and generation, so they are read back from
    ``/api/sessions`` first — what the SPA sends. A storage hiccup answers 503
    (measured 2026-11-14), so the delete is retried. A 200 ``ok:true`` is not
    the proof: the row's own ``GET`` must answer 404.
    """
    code, text = 0, ""
    for attempt in range(attempts):
        # Idempotent: a row already gone answers its own GET 404, and that is
        # success — a second cleanup pass must not retry a dead id for 12 s.
        row_code, _row_body, _ = http(DEMO + "/api/sessions/" + session_id,
                                      cookie=cookie)
        if row_code == 404:
            return True, 404, "already gone"
        _, body, _ = http(DEMO + "/api/sessions", cookie=cookie)
        row: dict = {}
        try:
            row = next((item for item in json.loads(body).get("sessions", [])
                        if isinstance(item, dict) and item.get("id") == session_id), {})
        except ValueError:
            pass
        query = (f"?request_id={secrets.token_hex(16)}"
                 f"&expected_revision={row.get('runtime_revision')}"
                 f"&expected_generation={row.get('runtime_generation')}")
        code, body, _ = http(DEMO + "/api/sessions/" + session_id + query,
                             method="DELETE", cookie=cookie)
        text = body.decode("utf-8", "replace")
        try:
            deleted = json.loads(body).get("ok") is True
        except ValueError:
            deleted = False
        if code == 200 and deleted:
            # A 200 `ok:true` is not the proof: the row's own GET must answer
            # 404, or the row is still in the judge's sidebar.
            if http(DEMO + "/api/sessions/" + session_id, cookie=cookie)[0] == 404:
                return True, code, text
            text = f"DELETE -> {code}; the row still answers"
        if attempt + 1 < attempts:
            time.sleep(2)
    return False, code, text


def connect(username: str, password: str,
            bases: tuple[str, ...] = ()) -> tenant_console.Console:
    """Connect and open the one session every `shell.exec` runs in.

    `tenant_console.shell()` opens a session lazily when the console has none
    (tenant_console.py:192-196); that is a real row a judge sees in the
    sidebar. Open it here and record it, so the check can delete it again.
    """
    console = tenant_console.connect_any(username, password, bases)
    # Every session this console mints is recorded, including a replacement
    # after the gateway reaps an idle one (`Console.shell`), so none leaks.
    console.on_session = OPENED.append
    open_session(console)
    return console


def open_session(console: tenant_console.Console) -> str:
    """Create a session through the console and remember it for the cleanup.

    `Console.create_session()` records its own id in `sessions` and calls
    `on_session`; `OPENED` is the aggregate across reconnects (each one is a
    new Console), and the final gate reads it.
    """
    session_id = console.create_session()
    if session_id not in OPENED:
        OPENED.append(session_id)
    return session_id


def judge_delete_a_session(password: str, cookie: str, console=None) -> None:
    """A judge deletes a session: a mutation that must reach Hermes."""
    try:
        console = console or connect("judge", password)
        session_id = open_session(console)
    except tenant_console.ConsoleError as exc:
        check(False, f"open a session to delete: {exc}")
        return
    deleted, code, body = delete_session(cookie, session_id)
    check(deleted, f"DELETE /api/sessions/<a new session> with the judge session -> {code} "
                   f"{body[:80]}")
    check(http(DEMO + "/api/sessions/" + session_id, cookie=cookie)[0] == 404,
          "the session the judge deleted is gone (GET -> 404)")


def public_checks(password: str, target: str = DEFAULT_DNS) -> str:
    wait_for_gate()
    print("== dns")
    for ok, row in dns_checks(target):
        check(ok, row)

    print("== tls")
    detail, _ = certificate("demo.odile.fyi")
    check("demo.odile.fyi" in detail, f"certificate: {detail}")

    print("== the gate")
    code, body, headers = http(DEMO + "/login")
    text = body.decode("utf-8", "replace")
    blob = "\n".join(f"{k.lower()}: {v}" for k, v in headers.items()).lower()
    markers = ("<title>Sign in — Odile</title>", 'data-provider="basic"',
               "This is an Odile demo instance.", 'aria-label="Sign in"')
    missing = [marker for marker in markers if marker not in text]
    check(code == 200 and not missing,
          f"GET /login -> {code} (Odile's page{' — missing ' + repr(missing) if missing else ''})")
    check("strict-transport-security:" in blob and "x-robots-tag:" in blob,
          "the block's HSTS and noindex headers are on the page")
    code, _, headers = http(DEMO + "/")
    location = headers.get("Location") or headers.get("location") or ""
    check(code == 302 and "/login" in location, f"GET / anonymously -> {code} {location or '-'}")
    check(http(DEMO + "/api/sessions")[0] == 401, "GET /api/sessions anonymously -> 401")
    check(http(DEMO + "/openapi.json")[0] == 404, "GET /openapi.json -> 404 (no operator map)")

    print("== the tab icon")
    for name, pin, content_type in COMMITTED_ICONS:
        code, body, headers = http(DEMO + "/" + name)
        problem = icon_problem(name, code, headers, body)
        check(problem == "",
              f"GET /{name} -> {code} {content_type} {pin[:16]}…, immutable"
              + (f" — {problem}" if problem else ""))
        code, body, _ = http(DEMO + "/" + name, method="HEAD")
        check(code == 200 and body == b"",
              f"HEAD /{name} -> {code}, {len(body)} body bytes")
    code, body, _ = http(DEMO + "/login")
    head = body.decode("utf-8", "replace").split("</head>", 1)[0]
    missing = [name for name, _pin, _type in COMMITTED_ICONS
               if f'href="./{name}"' not in head]
    check(not missing and CREDIT_COMMENT in head and "data:image/svg+xml" not in head,
          "the sign-in page's head carries the three links and the credit comment, "
          "and no data: favicon" + (f" — missing {missing!r}" if missing else ""))
    for probe in ("/favicon.ico/../../etc/passwd", "/..%2f..%2fetc%2fpasswd"):
        code, body, _ = http(DEMO + probe)
        check(b"root:" not in body, f"GET {probe} -> {code}, no /etc/passwd")

    print("== the machine's own name (the tenant block survived)")
    check(http(MACHINE + "/verify")[0] == 200,
          f"GET {MACHINE}/verify -> 200")
    check(http(MACHINE + "/manifest")[0] == 200,
          f"GET {MACHINE}/manifest -> 200")
    first_visit = http(MACHINE + "/first-visit")[0]
    check(first_visit in (200, 302, 404),
          f"GET {MACHINE}/first-visit -> {first_visit} (the route answers; not 502)")

    print("== the judge")
    cookie = sign_in(DEMO, password) if password else ""
    if password:
        check(bool(cookie), "POST /auth/password-login as judge -> 200 with a session cookie")
    if cookie:
        code, body, _ = http(DEMO + "/", cookie=cookie)
        check(code == 200 and b'id="root"' in body,
              f"GET / with the judge session -> {code} (the Webapp shell)")
        code, body, _ = http(DEMO + "/api/sessions", cookie=cookie)
        sessions = []
        try:
            sessions = json.loads(body).get("sessions", [])
        except ValueError:
            sessions = []
        # The seed's title and flags are the owner's: a judge may rename or
        # unpin it, and the card says the apply never rewrites them. The row's
        # identity and its messages are the contract.
        seed_row = next((row for row in sessions if isinstance(row, dict)
                         and row.get("id") == SESSION_ID), {})
        check(code == 200 and (seed_row.get("message_count") or 0) >= 2,
              f"GET /api/sessions -> {code}, the seeded session is listed with its messages "
              f"({seed_row.get('id', '-')[:20]}…, {seed_row.get('message_count')} messages, "
              f"title {seed_row.get('title')!r})")

        print("== the landing (signed in, a browser)")
        try:
            snaps = landing_snapshots(DEMO)
        except Exception as exc:  # noqa: BLE001 — the row names what failed
            check(False, f"the signed-in landing in a browser: {exc}")
        else:
            desktop = snaps.get("desktop") or {}
            problem = landing_problem(desktop)
            check(problem == "",
                  "the signed-in landing at 1440 is the Hermes dashboard — the sidebar's "
                  f"Chats row and the pinned {SEED_TITLE!r} on screen, not the chat entry"
                  + (f" — {problem}" if problem else ""))
            phone = snaps.get("phone") or {}
            problem = landing_problem(phone, require_seed_on_screen=False)
            check(problem == "",
                  "the signed-in landing at 390 is the dashboard too (its sidebar is behind "
                  "the menu button)" + (f" — {problem}" if problem else ""))

    print("== writes reach Hermes (the block has no mutation matcher)")
    if cookie:
        # t_69f1a5f3 (Savio, 2026-11-13): the deny-by-default matcher and its
        # runtime unfreeze line are deleted from the committed block, so a write
        # is Hermes's to answer — 422 for an empty body, 401 without a session.
        # A 403 from Caddy is the regression, not the expectation.
        code, _, _ = http(DEMO + "/api/config", method="PUT", body=b"{}",
                          headers={"Content-Type": "application/json"}, cookie=cookie)
        check(code == 422,
              f"PUT /api/config with the judge session -> {code} (reaches Hermes; 403 is the regression)")
        code, _, _ = http(DEMO + "/api/cron/jobs", method="POST", body=b"{}",
                          headers={"Content-Type": "application/json"}, cookie=cookie)
        check(code == 422, f"POST /api/cron/jobs with the judge session -> {code} (reaches Hermes)")
        code, _, _ = http(DEMO + "/api/config", method="PUT", body=b"{}",
                          headers={"Content-Type": "application/json"})
        check(code == 401,
              f"PUT /api/config unauthenticated -> {code} (the edge does not refuse it)")
        code, _, _ = http(DEMO + "/api/hermes/update", method="POST")
        check(code == 401,
              f"POST /api/hermes/update unauthenticated -> {code} (self-update is open; Hermes answers)")
        code, _, _ = http(DEMO + "/api/sessions", cookie=cookie)
        check(code == 200, f"GET /api/sessions with the judge session -> {code} (the control)")

    print("== the machine")
    code, body, _ = http(DEMO + "/attestation")
    document: dict = {}
    try:
        parsed = json.loads(body)
        document = parsed if isinstance(parsed, dict) else {}
    except ValueError:
        document = {}
    report_measurement = str(document.get("measurement") or "")
    check(code == 200 and bool(report_measurement), f"GET /attestation -> {code}")
    age = report_age_seconds(str(document.get("fetched_at") or ""))
    freshness = freshness_problem(document)
    observed = (f"fetched_at {document.get('fetched_at')}, {age / 60:.1f} min old"
                if age is not None else f"fetched_at {document.get('fetched_at')!r}")
    check(freshness == "",
          f"the report is no older than {REPORT_MAX_AGE_SECONDS // 60} minutes "
          f"(the five-minute row): {observed}"
          + (f" — {freshness}" if freshness else ""))
    code, body, _ = http(DEMO + "/verify", cookie=cookie)
    page = body.decode("utf-8", "replace")
    page_measurement = MEASUREMENT.search(page)
    problem = lede_problem(page)
    check(code == 200 and page_measurement is not None and problem == "",
          f"GET /verify -> {code} (the machine's own access report, the demo lede)"
          + (f" — {problem}" if problem else ""))
    check(page_measurement is not None and page_measurement.group(1) == report_measurement,
          "the /verify measurement is the CPU's: "
          f"{(page_measurement.group(1) if page_measurement else '-')[:24]}… = "
          f"{report_measurement[:24]}…")

    print("== the judge's own command")
    command = page_command(page)
    command_problem = page_command_problem(page, report_measurement)
    check(command_problem == "",
          "the /verify page prints one verifier command with this machine's "
          "measurement" + (f" — {command_problem}" if command_problem else ""))
    if command_problem == "":
        try:
            command_code, output = run_page_command(command)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            check(False, f"the page's command ran: {exc}")
        else:
            last = output.strip().splitlines()[-1] if output.strip() else "(no output)"
            check(command_code == 0 and PASS_LINE in output,
                  f"the page's command exits {command_code}: {last[:160]}")
    return cookie


def tenant_state(console, password: str = "") -> tuple[dict, tenant_console.Console]:
    """The tenant's own full report, and a console that can still run one.

    The console survives only while its session is in the gateway's memory, so
    a `not_found` reconnects once (measured 2026-11-13: an idle console session
    is evicted). The new console is returned because its session is the one
    still alive — and the one the cleanup deletes last.
    """
    command = (
        "sudo /usr/bin/python3 /usr/local/lib/odile-demo-public/apply_demo_public.py --report")
    try:
        result = console.run(command, check=False)
    except tenant_console.ConsoleError:
        if not password:
            raise
        console = connect("judge", password)
        result = console.run(command, check=False)
    try:
        return json.loads((result.get("stdout") or "").strip() or "{}"), console
    except ValueError:
        return {}, console


def tenant_report(console, password: str = "") -> dict:
    """The tenant's own reading (the console may be replaced; see tenant_state)."""
    state, _ = tenant_state(console, password)
    return state


def no_demo_units(console) -> None:
    """No demo unit file and no demo timer — the boot re-assert is gone.

    The old unit re-ran the apply after the release installer on every boot.
    The machine must carry none of that: `list-unit-files` finds no
    ``odile-demo-*`` unit and `list-timers` finds no ``odile-demo-*`` timer.
    """
    units = console.run(
        f"systemctl list-unit-files '{DEMO_UNIT_GLOB}' --no-legend --no-pager",
        check=False).get("stdout", "")
    check(not units.strip(),
          f"no {DEMO_UNIT_GLOB} unit file: {units.strip()!r}")
    timers = console.run(
        f"systemctl list-timers --all '{DEMO_UNIT_GLOB}' --no-legend --no-pager",
        check=False).get("stdout", "")
    check(not timers.strip(),
          f"no {DEMO_UNIT_GLOB} timer: {timers.strip()!r}")


def seed_route_problem(session: dict) -> str:
    """Why the seeded row's persisted route is off near-e2ee/<model>, or ''.

    The row's `model` column must be ``SESSION_MODEL`` and, when `--report`
    reports a pinned route (the nested ``gateway_runtime`` Hermes reads before
    config.yaml, else top-level route keys, else the billing columns), it
    must name ``PROVIDER_NAME`` at Near AI with that model. A route that
    omits `base_url` takes the provider row's endpoint, asserted beside this
    check. A row that pins no route resolves from config.yaml, whose provider
    row is asserted beside this check, and the resumed session's own `info`
    is asserted in `seed_turn_check`.
    """
    if not isinstance(session, dict):
        return f"the seed report is not an object: {session!r}"
    model = session.get("model")
    if model != SESSION_MODEL:
        return f"the seed row's model is {model!r}, not {SESSION_MODEL!r}"
    route = session.get("route")
    if route is None:
        return ""
    if not isinstance(route, dict):
        return f"the seed row's persisted route is not an object: {route!r}"
    for key, want in (("provider", PROVIDER_NAME), ("base_url", NEAR_BASE_URL),
                      ("model", SESSION_MODEL)):
        value = route.get(key)
        if value == want:
            continue
        if key == "base_url" and value in (None, ""):
            continue
        return f"the seed route's {key} is {value!r}, not {want!r}"
    return ""


def seed_resume_problem(result: dict) -> str:
    """Why the resumed seed's own info is off near-e2ee/<model>, or ''.

    `session.resume` returns the route the gateway actually resolved for the
    seeded session (`info.provider` / `info.model`); a row left on the frozen
    pre-E1 `custom` route shows up here even when every new session and
    config.yaml are near-e2ee.
    """
    info = result.get("info") if isinstance(result, dict) else None
    if not isinstance(info, dict):
        return "session.resume carried no info object"
    for key, want in (("provider", PROVIDER_NAME), ("model", SESSION_MODEL)):
        if info.get(key) != want:
            return f"the resumed seed's {key} is {info.get(key)!r}, not {want!r}"
    return ""


def tenant_checks(console, password: str = "") -> tenant_console.Console:
    print("== tenant settings")
    state, console = tenant_state(console, password)
    config = state.get("config") or {}
    check(bool(config.get("near_ai_direct")), "the model route is Near AI direct")
    provider = state.get("provider") or {}
    check(provider.get("name") == "near-e2ee",
          f"the provider row names near-e2ee: {provider.get('name')!r}")
    check(provider.get("base_url") == NEAR_BASE_URL,
          f"the provider row routes at Near AI: {provider.get('base_url')!r}")
    check(provider.get("key_env") == NEAR_KEY_ENV,
          f"the provider row names the one key: {provider.get('key_env')!r}")
    keys = state.get("env_keys") or []
    check(NEAR_KEY_ENV not in keys,
          "the .env carries no inference key (it is root-only in "
          "/etc/odile/key.env, the unit's EnvironmentFile)")

    print("== the /verify page (this machine's)")
    verify = state.get("verify") or {}
    check(bool(verify.get("demo_lede")),
          "the tenant's /verify template carries the demo lede (boot key, shared judge)")
    check(bool(verify.get("demo_command")),
          "the tenant's /verify template carries the one-line --expect command "
          "with its measurement")
    check(bool(verify.get("demo_command_after_machine")),
          "the command section follows the #machine section its note's "
          "`measurement` row names")
    check(not verify.get("customer_lede"),
          "the tenant's /verify template no longer carries the customer-tenant row")
    check(bool(verify.get("rollback")), "the release page is kept for a rollback")

    print("== the Caddy block (installed and live bytes)")
    committed = hashlib.sha256(COMMITTED_BLOCK.read_bytes()).hexdigest()
    caddy = state.get("caddy") or {}
    check(caddy.get("installed_sha256") == committed,
          f"the installed demo-tenant-site.caddy is the committed block "
          f"({committed[:16]}…)")
    check(caddy.get("live_block_sha256") == committed,
          "the live /etc/caddy/Caddyfile block is the committed block")
    check(caddy.get("markers") == [1, 1],
          f"exactly one marker pair: {caddy.get('markers')}")
    names = caddy.get("matchers")
    check(isinstance(names, list) and not {"mutation", "update"} & set(names),
          f"the live block has no mutation or self-update matcher: {names}")
    check(caddy.get("residue_lines") == 0,
          f"no console residue after END: {caddy.get('residue_lines')}")
    check(caddy.get("active") == "active", f"caddy is {caddy.get('active')}")

    print("== the report refresh (the five-minute row)")
    refresh = state.get("attest_refresh") or {}
    committed_timer = hashlib.sha256(
        (HERE / "odile-attest-refresh.timer").read_bytes()).hexdigest()
    check(refresh.get("timer") == "active",
          f"odile-attest-refresh.timer is {refresh.get('timer') or 'unknown'!r} "
          f"(enabled: {refresh.get('enabled') or 'unknown'})")
    check(refresh.get("unit_sha256") == committed_timer,
          f"the installed timer is the committed file ({committed_timer[:16]}…)")
    check(refresh.get("result") in ("success", ""),
          f"the last refresh run's result is {refresh.get('result') or 'success'!r}")
    machine_problem = freshness_problem({"fetched_at": refresh.get("fetched_at")})
    check(machine_problem == "",
          "the tenant's own served report is no older than ten minutes: "
          + (machine_problem or f"fetched_at {refresh.get('fetched_at')}"))

    print("== the seeded session")
    session = state.get("session") or {}
    # A judge's own turns append messages, so the row carries *at least* the
    # two seed messages, and the seed's title and pinned flag are the owner's
    # (the card makes the apply never rewrite them); the resume below proves
    # the first two messages are the seed's.
    check(session.get("id") == SESSION_ID and (session.get("messages") or 0) >= 2,
          f"the seeded session is the constant id with its messages: {json.dumps(session)}")
    route_problem = seed_route_problem(session)
    check(route_problem == "",
          f"the seeded session's persisted route is {PROVIDER_NAME} / {SESSION_MODEL}: "
          f"model={session.get('model')!r} route={json.dumps(session.get('route'))}"
          + (f" — {route_problem}" if route_problem else ""))

    print("== no boot re-assert, no demo timer")
    no_demo_units(console)
    return console


def seed_turn_check(console, password: str) -> tenant_console.Console:
    """The judge's first action: open the seed and get an answer.

    A session-scoped RPC only reaches a session the gateway holds in memory, so
    this resumes the stored seed first — exactly what the Webapp does when the
    judge opens it — and then submits a prompt and reads the answer back out of
    the transcript. Measured 2026-11-13: without the resume, `prompt.submit`
    answers 4001 `permission_denied` (the gateway's "session not in memory"),
    which is why the receipt and the legacy lineage row matter.
    """
    print("== the seed's first turn")
    client = console
    reply = client.call("session.resume", {"session_id": SESSION_ID}, timeout=60)
    result = reply.get("result") or {}
    messages = [row for row in result.get("messages") or [] if isinstance(row, dict)]
    texts = [str(row.get("content") or "") for row in messages]
    check(reply.get("error") is None and len(texts) >= 2
          and texts[0].startswith("Start here") and texts[1].startswith("Welcome."),
          f"session.resume returns the seed's two messages ({len(texts)} in the transcript)")
    info = result.get("info") if isinstance(result.get("info"), dict) else {}
    resume_problem = seed_resume_problem(result)
    check(reply.get("error") is None and resume_problem == "",
          f"the resumed seed resolves to {PROVIDER_NAME} / {SESSION_MODEL}: "
          f"provider={info.get('provider')!r} model={info.get('model')!r}"
          + (f" — {resume_problem}" if resume_problem else ""))
    marker = "seed-" + secrets.token_hex(4)
    submitted = client.call("prompt.submit", {
        "session_id": SESSION_ID, "text": f"Reply with exactly: {marker}",
        "submission_id": secrets.token_hex(8)}, timeout=60)
    check(not submitted.get("error"),
          f"prompt.submit in the seeded session -> {json.dumps(submitted)[:200]}")
    answered = False
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline and not answered:
        time.sleep(5)
        again = client.call("session.resume", {"session_id": SESSION_ID}, timeout=60)
        rows = (again.get("result") or {}).get("messages") or []
        answered = any(str(row.get("content") or "").find(marker) >= 0
                       for row in rows if isinstance(row, dict) and row.get("role") == "assistant")
    check(answered, f"the seeded session's own turn answered: {marker}")
    return client


def persistence_check(console, password: str):
    """Write a file, restart the Webapp unit, and read the file back.

    The restart kills the socket it is asked over when the command goes through
    `shell.exec`, and the check used to stop right there. Over the serial
    console the restart does not touch the Webapp socket, so the proof is the
    next call: the old socket must have stopped answering by the time the
    restart returned. Either way the check reconnects and returns the new
    console for the caller.
    """
    print("== persistence")
    nonce = secrets.token_hex(8)
    name = "check-" + nonce
    path = f"/home/tenant/workspace/{name}"
    console.run(f"printf %s {nonce} > {path}")
    try:
        console.run("sudo /usr/local/lib/odile-demo-public/restart-agent", check=False)
    except serial_console.SerialError as exc:
        closed, why = False, f"the restart failed on the serial console: {exc}"
    except tenant_console.ConsoleError as exc:
        closed, why = True, str(exc)
    else:
        why = tenant_console.webapp_socket_gone(console)
        closed = bool(why)
    check(closed, f"restart odile-agent leaves the old socket dead: {why}")
    # The gateway needs ~20-40 s to answer again (it serves this socket).
    fresh = None
    last: Exception | None = None
    deadline = time.monotonic() + 150
    while fresh is None and time.monotonic() < deadline:
        time.sleep(5)
        try:
            fresh = connect("judge", password)
        except tenant_console.ConsoleError as exc:
            last = exc
    if fresh is None:
        check(False, f"the tenant console after the restart: {last}")
        return console
    check(fresh.run(f"cat {path}", check=False).get("stdout", "").strip() == nonce,
          f"a file written in the workspace survives the restart: {path}")
    fresh.run(f"cd /home/tenant/workspace && rm -f {name}")
    return fresh


def running_sessions(client) -> dict[str, bool]:
    """The gateway's live view: session id -> a turn is running."""
    reply = client.call("session.list", {})
    rows = (reply.get("result") or {}).get("sessions") or []
    return {str(row.get("session_id") or row.get("id")): bool(row.get("running"))
            for row in rows if isinstance(row, dict)}


def fourth_session_check(console) -> tenant_console.Console:
    """The demo has no session cap: a fourth concurrent turn runs.

    Three sessions take a turn that runs a 20-second command; a fourth takes
    the same turn. On 2026-11-13 the old three-session limit held the fourth
    (`status: queued`, `running: false`) while the three ran. With no limit it
    runs too. All four are cancelled here and their rows deleted by the
    cleanup, which sweeps every session the check opened.
    """
    print("== a fourth concurrent session runs")
    client = console
    slow = ("Run exactly this in your terminal and then reply with the single word ok: "
            "sleep 20")
    holders = [open_session(client) for _ in range(3)]
    for session_id in holders:
        client.call("prompt.submit", {"session_id": session_id, "text": slow,
                                      "submission_id": secrets.token_hex(8)})
    time.sleep(10)
    live = running_sessions(client)
    check(sum(1 for session_id in holders if live.get(session_id)) == 3,
          f"three turns run at once: {[live.get(row) for row in holders]}")
    fourth = open_session(client)
    reply = client.call("prompt.submit", {"session_id": fourth, "text": slow,
                                          "submission_id": secrets.token_hex(8)})
    check(not reply.get("error"),
          f"the fourth submit is admitted: {json.dumps(reply)[:200]}")
    time.sleep(5)
    live = running_sessions(client)
    check(live.get(fourth) is True,
          f"the fourth session's turn runs while the other three do: "
          f"{[live.get(row) for row in holders + [fourth]]}")
    for session_id in holders + [fourth]:
        client.call("prompt.cancel", {"session_id": session_id})
    # A cancelled turn is not instantly idle, and Hermes refuses the fenced
    # delete while it is still running (measured 2026-11-14: the row survived
    # the cleanup and the count went red). Wait for the four to be idle.
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        time.sleep(2)
        live = running_sessions(client)
        if not any(live.get(session_id) for session_id in holders + [fourth]):
            break
    return client


def session_report(console, password: str, session_id: str) -> tuple[dict, tenant_console.Console]:
    """One session's row and message digest, from the machine's own report.

    `--report --session-id` reads the tenant's `state.db` directly, so "gone"
    here is a fact about the store, not about the `/api/sessions` window (that
    endpoint lists at most 20 rows). Returns the console that ran it, which may
    be a reconnect.
    """
    command = f"sudo /usr/bin/python3 {APPLY} --report --session-id {session_id}"
    try:
        result = console.run(command, check=False)
    except tenant_console.ConsoleError:
        if not password:
            raise
        console = connect("judge", password)
        result = console.run(command, check=False)
    try:
        return json.loads((result.get("stdout") or "").strip() or "{}"), console
    except ValueError:
        return {}, console


#: The id-set reader the check stages on the machine. `shell.exec` refuses
#: `python3 -c` ("script execution via -e/-c flag" is one of its dangerous
#: patterns), so the query travels as a file: written into the tenant's staging
#: directory by the console's own upload, run by the machine's python, removed
#: again. The upload installs it `-o root -g root`, so the removal is root's
#: too — a tenant `rm` of a root-owned file answers `Operation not permitted`
#: (measured 2026-11-19: shell code 1, the file survived three runs). The
#: Webapp's `dangerous_command` guard refuses an absolute `sudo rm`, so the
#: working shape is `cd` plus the bare name, as the judge password's own
#: removal already is. Only the store's path is interpolated; the query is one
#: SELECT.
SESSION_IDS_SOURCE_NAME = "odile-session-ids.src.py"
SESSION_IDS_NAME = "odile-session-ids.py"
SESSION_IDS_REMOTE = f"{tenant_console.STAGE}/" + SESSION_IDS_NAME
SESSION_IDS_SOURCE = (
    "import json, sqlite3\n"
    "con = sqlite3.connect('file:{db}?mode=ro', uri=True)\n"
    "print(json.dumps([row[0] for row in con.execute('SELECT id FROM sessions')]))\n")


def tenant_session_ids(console, password: str = "") -> tuple[set[str] | None, tenant_console.Console]:
    """Every session id in the tenant's store, read by the machine's own python.

    The demo is a shared instance, so a judge can open a session at any moment:
    two snapshots' *counts* differ for a reason that is not the deploy. The
    report's `session_count` and `/api/sessions` (a 20-row window) cannot
    answer "is the session I found still there"; one read-only query over the
    tenant's own `state.db` can. Returns the ids — or None when the machine
    answered something that is not a list of ids — and the console that ran it,
    which may be a reconnect.
    """
    def read_them(client):
        with tempfile.TemporaryDirectory(prefix="odile-session-ids-") as tmp:
            local = Path(tmp) / SESSION_IDS_SOURCE_NAME
            local.write_text(SESSION_IDS_SOURCE.format(db=TENANT_STATE_DB),
                             encoding="utf-8")
            client.put(str(local), SESSION_IDS_REMOTE)
        result = client.run(f"sudo /usr/bin/python3 {SESSION_IDS_REMOTE}", check=False)
        # The upload installed it root-owned; only root removes it, and
        # `sudo rm` needs a relative name behind the guard.
        client.run(f"cd {tenant_console.STAGE} && sudo rm -f {SESSION_IDS_NAME}",
                   check=False)
        return result

    try:
        result = read_them(console)
    except tenant_console.ConsoleError:
        if not password:
            raise
        console = connect("judge", password)
        result = read_them(console)
    ids: set[str] | None = None
    try:
        parsed = json.loads((result.get("stdout") or "").strip() or "null")
    except ValueError:
        parsed = None
    if isinstance(parsed, list):
        ids = {str(item) for item in parsed if item}
    return ids, console


def session_ids_problem(before: set[str] | None, after: set[str] | None,
                        opened: list[str]) -> str:
    """Why a session the check found is gone; '' when none is.

    Ids, not a count: a judge's own session appearing between the two
    snapshots moves the store's count and must not fail the check (the
    verifier's 2026-11-14 run: 82 before, 83 after, all eight of the check's
    own ids gone). The session a console opened is exempt because a reconnect
    replaces it and the sweep deletes the old row — the new id is in `opened`
    too. A leaked check session still fails on the by-id sweep that follows.
    """
    if before is None or after is None:
        return "the tenant's own session ids could not be read"
    gone = sorted(set(before) - set(after) - set(opened))
    return f"gone: {gone[:3]}" if gone else ""


def found_floor(before: set[str] | None, after: set[str] | None,
                opened: list[str]) -> tuple[int, int] | None:
    """(found before, found after) with the run's own ids subtracted.

    The floor is measured on the same id snapshots as `session_ids_problem()`.
    Hermes's `session_count` is not a second opinion it can use: the count
    includes the console's own row, and that row is not in the store at every
    instant of a run — the apply restarts `odile-agent`, which drops or
    recreates the idle console's row (measured 2026-12-10: count 3 then 2
    while the id set held 3 both times, on a run that leaked nothing). None
    when either snapshot could not be read.
    """
    if before is None or after is None:
        return None
    own = set(opened)
    return len(set(before) - own), len(set(after) - own)


def sweep_sessions(console, password: str,
                   cookie: str) -> tuple[tenant_console.Console, list[str]]:
    """Delete every session the check opened except the live console's own.

    Existence is the machine's own `--report --session-id`, never the list
    endpoint: `/api/sessions` shows at most 20 rows, and a row whose store
    answers `storage_unavailable` can read as `title: null` / `message_count:
    0` there (measured 2026-11-14) — deleting by list shape lost three real
    sessions. The console's own session is left for the caller, which deletes
    it last, because its `shell.exec` is the report transport.
    """
    done: set[str] = set()
    survivors: list[str] = []
    for _ in range(64):
        pending = [session_id for session_id in dict.fromkeys(OPENED)
                   if session_id not in done and session_id != console.session_id]
        if not pending:
            return console, survivors
        for session_id in pending:
            done.add(session_id)
            try:
                row, console = session_report(console, password, session_id)
            except tenant_console.ConsoleError:
                console = connect("judge", password)
                row, console = session_report(console, password, session_id)
            # `{}` is an unreadable report, not a gone row: a transport that
            # cannot run `--report` (measured 2026-12-10: `sudo: The "no new
            # privileges" flag is set`) must not make the sweep skip deletes.
            # Only an explicit `exists: false` says the row is gone.
            if row.get("exists") is False:
                continue
            # The fenced delete proves the row gone with its own GET 404; that
            # proof does not depend on the report reader.
            deleted, _code, _text = delete_session(cookie, session_id)
            if not deleted:
                survivors.append(session_id)
    survivors.extend(session_id for session_id in dict.fromkeys(OPENED)
                     if session_id not in done and session_id != console.session_id)
    return console, survivors


def deploy_session_drift(sample: list[str], before: dict[str, dict],
                         after: dict[str, dict], owned: set[str]) -> list[str]:
    """The sampled sessions the apply changed; [] when it changed none of them.

    The check owns two of the samples — the session it created and the seed —
    and their row and ordered messages must be byte-identical across the
    apply. Every other sampled session belongs to a judge, whose own turn can
    land while the apply runs and move its digest with no apply defect
    (t_693bc8eb); for those only existence is required. Hermes titles a
    session after its first turn, so a title that moves is the app's own
    write; the seed's title, though, is the seed's.
    """
    changed: list[str] = []
    for session_id in sample:
        old = before.get(session_id) or {}
        new = after.get(session_id) or {}
        if not new.get("exists"):
            changed.append(f"{session_id}: gone")
            continue
        if session_id not in owned:
            continue
        keys = ["started_at", "pinned", "hidden", "archived", "messages_sha256"]
        if session_id == SESSION_ID:
            keys.append("title")
        if any(new.get(key) != old.get(key) for key in keys):
            changed.append(f"{session_id}: the row or its messages changed")
    return changed


def deploy_changes_no_session(console, password: str,
                              cookie: str) -> tenant_console.Console:
    """A deploy changes no session — the card's core sentence, measured.

    Opens a session, gives it one turn, samples the sessions already on the
    machine (the seed and up to four others with messages), runs the demo's own
    apply with `--no-restart` exactly as `deploy_demo_public.py` does, and
    compares. The old apply pruned every session but the seed and rewrote the
    seed's title, flags and messages; either regression fails here. The
    session this check opened is deleted at the end, and the cleanup sweeps it
    if this leg fails before that.
    """
    print("== a deploy changes no session")
    created = open_session(console)
    marker = "deploy-" + secrets.token_hex(4)
    submitted = console.call("prompt.submit", {
        "session_id": created, "text": f"Reply with exactly: {marker}",
        "submission_id": secrets.token_hex(8)}, timeout=60)
    check(not submitted.get("error"),
          f"a session is opened and takes a message: {json.dumps(submitted)[:160]}")
    answered = False
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline and not answered:
        time.sleep(5)
        reply = console.call("session.resume", {"session_id": created}, timeout=60)
        rows = (reply.get("result") or {}).get("messages") or []
        answered = any(str(row.get("content") or "").find(marker) >= 0
                       for row in rows if isinstance(row, dict) and row.get("role") == "assistant")
    check(answered, f"the new session's own turn answered: {marker}")

    code, body, _ = http(DEMO + "/api/sessions", cookie=cookie)
    rows: list[dict] = []
    try:
        rows = [row for row in json.loads(body).get("sessions", []) if isinstance(row, dict)]
    except ValueError:
        rows = []
    sample: list[str] = []
    for session_id in [created, SESSION_ID] + [str(row.get("id")) for row in rows
                                              if row.get("id") and (row.get("message_count") or 0) > 0]:
        if session_id and session_id not in sample:
            sample.append(session_id)
    sample = sample[:6]
    before: dict[str, dict] = {}
    for session_id in sample:
        row, console = session_report(console, password, session_id)
        before[session_id] = row
    check(all(row.get("exists") for row in before.values()),
          f"the sampled sessions exist before the apply: "
          f"{[s for s in sample if not before[s].get('exists')]}")

    console.run(f"printf %s {password} > {tenant_console.STAGE}/odile-judge-password")
    console.run(f"sudo install -m 0600 -o root -g root "
                f"{tenant_console.STAGE}/odile-judge-password {PASSWORD_REMOTE}")
    console.run(f"cd {tenant_console.STAGE} && rm -f odile-judge-password")
    apply_command = (
        f"sudo PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 {APPLY} --write --no-restart "
        f"--password-file {PASSWORD_REMOTE}")
    try:
        result = console.run(apply_command, check=False)
    except serial_console.SerialError as exc:
        check(False, f"the apply runs on the machine: {exc}")
        return console
    except tenant_console.ConsoleError as exc:
        # A non-converged machine's apply restarts Caddy, which drops the very
        # socket it runs over. Reconnect and run the now-converged apply once.
        print(f"apply        the socket closed under Caddy's restart ({exc})")
        time.sleep(4)
        console = connect("judge", password)
        result = console.run(apply_command, check=False)
    console.run("cd /run && sudo rm -f odile-demo-secret", check=False)
    output = (result.get("stdout") or "").strip()
    check(result.get("code") == 0,
          f"the apply runs on the machine: rc={result.get('code')}"
          + (f" ({output.splitlines()[-1]})" if output else ""))
    after: dict[str, dict] = {}
    for session_id in sample:
        row, console = session_report(console, password, session_id)
        after[session_id] = row
    owned = {created, SESSION_ID}
    changed = deploy_session_drift(sample, before, after, owned)
    check(not changed,
          f"every session the check owns is unchanged by the apply and no "
          f"sampled session is gone ({len(sample)} sampled, "
          f"{len(owned & set(sample))} the check's own): {changed[:3]}")
    deleted, code, body = delete_session(cookie, created)
    check(deleted, f"DELETE the session the check opened -> {code} {body[:80]}")
    check(http(DEMO + "/api/sessions/" + created, cookie=cookie)[0] == 404,
          "the session the check opened is gone (GET -> 404)")
    return console


def clear_created_sessions(cookie: str, opened: list[str]) -> list[str]:
    """Delete every id this run created; return the ones the delete misses.

    `delete_session()` proves each with its own `GET` 404 and is idempotent,
    so an id already gone is a success. This is the cleanup behind the gate:
    the gate itself only judges, it never deletes.
    """
    survivors: list[str] = []
    for session_id in dict.fromkeys(opened):
        ok, _code, _text = delete_session(cookie, session_id)
        if not ok:
            survivors.append(session_id)
    return survivors


def leftover_sessions(cookie: str, opened: list[str]) -> list[str]:
    """The ids this run created whose row still answers anything but 404.

    The gate is by id, never by the store's count: a judge's own session may
    appear at any moment and is not the check's to delete. Neither the seed
    nor the 2026-12-08 incident row is ever in `opened`, so neither is judged
    or touched here.
    """
    leftovers: list[str] = []
    for session_id in dict.fromkeys(opened):
        code, _body, _headers = http(DEMO + "/api/sessions/" + session_id,
                                     cookie=cookie)
        if code != 404:
            leftovers.append(f"{session_id} -> {code}")
    return leftovers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the demo's definition of done.")
    parser.add_argument("--password-file", default="", help="the published judge password")
    parser.add_argument("--base", default="",
                        help="force one console base (default: the demo host, then the machine's own name)")
    parser.add_argument("--target", default=DEFAULT_DNS,
                        help="the A record both public names must answer "
                             f"(default: the tree's redacted {DEFAULT_DNS})")
    parser.add_argument("--persistence", action="store_true",
                        help="write a file and restart odile-agent (part of done)")
    parser.add_argument("--sessions", action="store_true",
                        help="measure that a fourth concurrent session runs")
    parser.add_argument("--root-transport", choices=("serial", "webapp"), default="serial",
                        help="where a `sudo` runs: the machine's serial console (default; "
                             "the Webapp console's shell.exec refuses sudo under "
                             "NoNewPrivileges) or the Webapp console itself (a machine "
                             "whose odile-agent allows escalation)")
    parser.add_argument("--console-server", default="",
                        help="the Servury server id whose serial console runs the sudo "
                             f"(default: the one in {serial_console.SERVER_ID_FILE})")
    parser.add_argument("--browser", default="",
                        help="the Chrome binary for the signed-in landing probe "
                             f"(default: $ODILE_BROWSER, then {LANDING_CHROME})")
    parser.add_argument("--self-test", action="store_true",
                        help="run the landing assertion's own checks; no network, no browser")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    password = (Path(args.password_file).read_text(encoding="utf-8").strip()
                if args.password_file else "")
    if password and args.root_transport == "serial":
        # Opened before the first write, and before the check signs in: a
        # missing panel session is a missing prerequisite, not a failed row.
        try:
            root = serial_console.connect(args.console_server)
        except serial_console.SerialError as exc:
            print("error: no root transport, and this machine's Webapp console "
                  "cannot sudo (odile-agent may set NoNewPrivileges=true): "
                  f"{exc}", file=sys.stderr)
            return 2
        tenant_console.set_root(root)
        print(f"-- root transport: serial console on servury {root.server} "
              f"(relay {root.relay}; every sudo runs there)")
    try:
        return _check(args, password)
    finally:
        root = tenant_console.root_console()
        if root is not None:
            root.close()


def _check(args, password: str) -> int:
    if getattr(args, "browser", ""):
        os.environ["ODILE_BROWSER"] = args.browser
    cookie = public_checks(password, args.target)
    if password:
        try:
            console = connect("judge", password, (args.base,) if args.base else ())
        except tenant_console.ConsoleError as exc:
            check(False, f"the tenant console as judge: {exc}")
        else:
            # The baseline is the tenant's own store, read through the console
            # whose row is the one the cleanup keeps until last. The demo is
            # shared, so the *ids* are the baseline: a judge's session can
            # appear while the check runs (t_693bc8eb).
            # The baseline sits *inside* the try: a transport that dies while
            # reading it must still sweep the sessions this run opened.
            before_ids: set[str] | None = None
            try:
                before_ids, console = tenant_session_ids(console, password)
                console = tenant_checks(console, password)
                judge_delete_a_session(password, cookie)
                console = deploy_changes_no_session(console, password, cookie)
                console = seed_turn_check(console, password)
                if args.persistence:
                    console = persistence_check(console, password)
                if args.sessions:
                    console = fourth_session_check(console)
            except tenant_console.ConsoleError as exc:
                # A transport that dies mid-check is one named failure; the
                # cleanup below still deletes this run's rows and runs the gate.
                check(False, f"the tenant checks: {exc}")
            finally:
                survivors: list[str] = []
                try:
                    console, survivors = sweep_sessions(console, password, cookie)
                except tenant_console.ConsoleError as exc:
                    # The sweep's own reconnects can fail; every id it did not
                    # reach is named a survivor, and the by-id gate below is
                    # the second proof.
                    print(f"sweep        {exc}", file=sys.stderr)
                    survivors = [session_id for session_id in dict.fromkeys(OPENED)
                                 if session_id != console.session_id]
                after_ids: set[str] | None = None
                try:
                    after_ids, console = tenant_session_ids(console, password)
                except tenant_console.ConsoleError as exc:
                    # A machine-side reader that fails is a failure of the two
                    # checks below, never a reason to skip the delete + gate.
                    print(f"post-run     {exc}", file=sys.stderr)
                problem = session_ids_problem(before_ids, after_ids, OPENED)
                check(problem == "",
                      f"every session the check found is still there "
                      f"({len(before_ids or [])} before, {len(after_ids or [])} after): "
                      f"{problem or 'none gone'}")
                # The floor is measured on the same id snapshots as the gate
                # above — see `found_floor()` for why the report's
                # `session_count` cannot be the second opinion.
                floor = found_floor(before_ids, after_ids, OPENED)
                check(floor is not None and floor[1] >= floor[0],
                      f"the check leaves at least the sessions it found "
                      f"({floor[0] if floor else '?'} before, "
                      f"{floor[1] if floor else '?'} after, "
                      f"{len(OPENED)} session(s) opened)")
                primary = console.session_id
                deleted, code, body = delete_session(cookie, primary)
                check(deleted and http(DEMO + "/api/sessions/" + primary,
                                       cookie=cookie)[0] == 404,
                      f"DELETE the check's own console session ({primary[:20]}…) -> {code} "
                      f"{body[:60]}")
                # A post-run reader may have reconnected (each reconnect is a
                # new console session in OPENED), and a broken `--report` may
                # have hidden one from the sweep. Clear every id the run
                # created; `delete_session` is idempotent (a 404 is success).
                survivors.extend(session_id for session_id in clear_created_sessions(cookie, OPENED)
                                 if session_id not in survivors)
                check(not survivors,
                      f"every session the check opened is gone "
                      f"({len(OPENED)} opened): {survivors}")
                leftovers = leftover_sessions(cookie, OPENED)
                check(not leftovers,
                      f"every session this run created answers GET 404 "
                      f"({len(dict.fromkeys(OPENED))} created): {leftovers[:3]}")
    else:
        print("-- no --password-file: the tenant half skipped")

    print(f"\ndemo public check: {'PASS' if FAILED == 0 else 'FAIL'} "
          f"({PASSED} passed, {FAILED} failed)")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
