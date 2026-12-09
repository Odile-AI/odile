"""Odile Mobile — the tenant install, the /m span and the flag (ODL-1029).

ADR-010 is the contract: `docs/architecture/ADR-010-odile-mobile.md` §3-§5 is
the file list, the route table and the flag's fail-closed behaviour, and
Security's verdict (`docs/security/hermes-mini.md` C1-C12) is the patch set this
card applies to the vendored tree. These tests are the in-repo half; the
route table is also measured on Caddy 2.6.2 in
`docs/evidence/odile-mobile-build.md`.

Nothing here reaches a network, a real tenant or a paid service.
"""

import contextlib
import dataclasses
import functools
import http.client
import http.server
import importlib.util
import io
import json
import mimetypes
import os
import pwd
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Importing the vendored plugin must not leave bytecode in the shipped tree.
sys.dont_write_bytecode = True
INSTALLER = ROOT / "installer" / "odile_install.py"
EMBED = ROOT / "installer" / "embed_mobile.py"
TREE = ROOT / "deploy" / "image" / "hermes-mini"
DASH = TREE / "dashboard"
MANIFEST = ROOT / "scripts" / "manifest.py"
BACKUP = ROOT / "scripts" / "backup.py"
CADDY = shutil.which("caddy") or ""
# The pinned Hermes core, when this machine has it: one test runs the real
# loader gate on the installer's output (review round 1, must 1). A machine
# without the checkout skips only that test; the semantic ones never skip.
HERMES_CORE = Path(os.environ.get("HERMES_CORE", "/root/.hermes/hermes-agent"))
HERMES_GATE = (HERMES_CORE / "hermes_cli" / "plugins_discovery.py").is_file()

# MOBILE.md §9.10: the probe that certified the comps must be re-run on the
# built surface. These tests drive the shipped dashboard in Chromium (the same
# binary the comps were measured with), a loopback stub for the two JSON calls
# the drawer renders from, and CDP safe-area insets; nothing leaves the host.
CHROME = Path(os.environ.get("ODILE_CHROME",
                             "/root/.hermes/tools/chromium-1208/chrome-linux64/chrome"))
BUILT_SESSION_ROWS = {"sessions": [
    {"id": "s1", "title": "Weather, San Francisco", "source": "tui",
     "message_count": 3, "last_active": 4102444800},
    {"id": "s2", "title": "Koalas page", "source": "tui",
     "message_count": 2, "last_active": 4102444700},
]}


def browser_available() -> bool:
    return importlib.util.find_spec("playwright") is not None and CHROME.is_file()


class BuiltSurfaceServer(http.server.ThreadingHTTPServer):
    """The shipped dashboard plus the two JSON reads the drawer needs."""

    daemon_threads = True


def built_surface_server() -> BuiltSurfaceServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            pass

        def _json(self, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            path = self.path.split("?", 1)[0]
            if path in ("/status", "/api/status"):
                return self._json({})
            if path == "/api/sessions":
                return self._json(BUILT_SESSION_ROWS)
            if path == "/api/plugins/hermes-mini/app-chats":
                return self._json({"ids": [row["id"] for row in BUILT_SESSION_ROWS["sessions"]]})
            if path.startswith("/api/"):
                # The shell boots around a missing gateway: a JSON object keeps
                # every api() caller on its success path.
                return self._json({})
            return super().do_GET()

    server = BuiltSurfaceServer(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(DASH)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/145.0." "0.0 Mobile Safari/537.36")

RENDERED_FACE_MEASURE = """() => {
  const wm = document.querySelector('.wordmark');
  const h = document.querySelector('h1');
  return {
    faces: [...document.fonts].map(f => [f.family, f.display, f.status]),
    check: document.fonts.check('24px "Cormorant Garamond"'),
    wordmark: wm ? +wm.getBoundingClientRect().width.toFixed(2) : null,
    h1: h ? +h.getBoundingClientRect().width.toFixed(2) : null,
    h1text: h ? h.textContent.trim().slice(0, 24) : null,
  };
}"""


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class FaceStub(http.server.ThreadingHTTPServer):
    """The gateway's two shapes at the proxy's upstream: the tree and JSON."""

    daemon_threads = True


def face_stub_server(dash: Path) -> FaceStub:
    prefix = "/dashboard-plugins/hermes-mini/"

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            path = self.path.split("?", 1)[0]
            if path.startswith(prefix):
                target = (dash / (path[len(prefix):] or "index.html")).resolve()
                if str(target).startswith(str(dash.resolve())) and target.is_file():
                    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                    return self._send(200, target.read_bytes(), ctype)
                return self._send(404, b"not found", "text/plain")
            if path == "/api/sessions":
                return self._send(200, json.dumps(BUILT_SESSION_ROWS).encode("utf-8"),
                                  "application/json")
            if path.startswith("/api/") or path == "/status":
                return self._send(200, b"{}", "application/json")
            return self._send(200, b"desktop", "text/html")

    server = FaceStub(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


BUILT_MEASURE = r"""
() => {
  const vis = (el) => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const rect = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: +r.x.toFixed(1), y: +r.y.toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1),
             top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1) };
  };
  const name = (el) => el.id || el.getAttribute('data-id') || el.getAttribute('aria-label')
    || (el.className && String(el.className).split(/\s+/)[0]) || el.tagName.toLowerCase();
  const controls = [...document.querySelectorAll('button, a[href], input, textarea, select, [role=button], [role=radio], [role=menuitem]')].filter(vis);
  const sizes = controls.map((el) => Math.min(el.getBoundingClientRect().width, el.getBoundingClientRect().height));
  const drawer = document.getElementById('drawer');
  const rows = [...document.querySelectorAll('.drawer .chat-row, .drawer .drawer-new')].map(rect);
  const field = document.querySelector('.composer .row');
  return {
    page: {
      innerWidth: window.innerWidth, innerHeight: window.innerHeight,
      scrollWidth: document.documentElement.scrollWidth,
      overflowX: document.documentElement.scrollWidth - window.innerWidth,
    },
    theme: document.querySelector('meta[name="theme-color"]').content,
    rootFont: getComputedStyle(document.documentElement).fontSize,
    targets: controls.map((el) => ({ el: name(el), w: rect(el).w, h: rect(el).h })),
    targetMin: sizes.length ? +Math.min(...sizes).toFixed(1) : null,
    under44: controls.map((el) => ({ el: name(el), ...rect(el) }))
      .filter((t) => Math.min(t.w, t.h) < 44),
    drawer: {
      open: drawer ? drawer.classList.contains('open') : false,
      rows,
      sched: rect(document.getElementById('schedBtn')),
      bell: rect(document.getElementById('pushBtn')),
      identity: rect(document.querySelector('.identity .identity-btn')),
      desktop: rect(document.getElementById('odileDesktopLink')),
      signOut: rect(document.getElementById('odileSignOut')),
    },
    safeArea: {
      insets: {
        top: parseFloat(getComputedStyle(document.querySelector('.topbar')).paddingTop),
        bottom: parseFloat(getComputedStyle(document.querySelector('.composer')).paddingBottom),
      },
      nameTop: document.querySelector('.identity .name')?.getBoundingClientRect().top ?? null,
      composerBottom: document.querySelector('.composer')?.getBoundingClientRect().bottom ?? null,
      fieldBottom: field ? +field.getBoundingClientRect().bottom.toFixed(1) : null,
      gapToHomeIndicator: field ? +(window.innerHeight - field.getBoundingClientRect().bottom).toFixed(1) : null,
    },
    coarse: matchMedia('(pointer: coarse)').matches,
    hoverNone: matchMedia('(hover: none)').matches,
    drawerControls: drawer ? [...drawer.querySelectorAll('button, input, a[href]')].filter(vis).map(name) : [],
  };
}
"""


def measure_built_surface() -> dict:
    """MOBILE.md §9.10 on the built dashboard: 390/320, 200 %, safe areas,
    keyboard, coarse pointer. Returns the numbers `--measure-built` prints."""
    if not browser_available():
        raise unittest.SkipTest(f"needs playwright and {CHROME}")
    from playwright.sync_api import sync_playwright

    server = built_surface_server()
    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    out: dict = {"chrome": str(CHROME), "url": url, "widths": {}}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), args=["--no-sandbox"])
            try:
                for width, height in ((390, 844), (320, 640)):
                    record: dict = {}
                    context = browser.new_context(viewport={"width": width, "height": height},
                                                  device_scale_factor=1, has_touch=True)
                    page = context.new_page()
                    cdp = context.new_cdp_session(page)
                    cdp.send("Emulation.setSafeAreaInsetsOverride",
                             {"insets": {"top": 47, "bottom": 34, "left": 0, "right": 0}})
                    page.goto(url)
                    page.wait_for_selector("#drawerNew", state="attached")
                    page.wait_for_timeout(500)  # boot: identity, sessions, theme
                    page.click("#menuBtn")
                    page.wait_for_selector("#drawer.open")
                    page.wait_for_function("document.querySelectorAll('#drawerList .chat-row').length > 0")
                    page.wait_for_timeout(450)  # the 340 ms slide, so the boxes are on screen
                    record["built"] = page.evaluate(BUILT_MEASURE)

                    # Keyboard: Tab from the top; the drawer's visible controls
                    # must all be reached (the trap skips hidden ones).
                    page.evaluate("() => document.body.focus()")
                    reached, seen = [], set()
                    for _ in range(len(record["built"]["drawerControls"]) + 3):
                        page.keyboard.press("Tab")
                        got = page.evaluate("""() => {
                          const el = document.activeElement;
                          if (!el || el === document.body) return null;
                          return el.id || el.getAttribute('data-id') || el.getAttribute('aria-label')
                            || (el.className && String(el.className).split(/\\s+/)[0]) || el.tagName.toLowerCase();
                        }""")
                        if got and got not in seen:
                            seen.add(got)
                            reached.append(got)
                    record["keyboardWalk"] = {"reached": reached,
                                              "visible": record["built"]["drawerControls"]}

                    # 200 % text: the probe's own 32 px root.
                    page.evaluate("() => { document.documentElement.style.fontSize = '32px'; }")
                    page.wait_for_timeout(150)
                    record["text200"] = page.evaluate(BUILT_MEASURE)
                    page.evaluate("() => { document.documentElement.style.fontSize = ''; }")

                    # The stored dark choice must not move the certified theme colour.
                    page.evaluate("() => localStorage.setItem('hermesMiniTheme', 'dark')")
                    page.reload()
                    page.wait_for_selector("#drawerNew", state="attached")
                    page.wait_for_timeout(500)
                    record["themeDark"] = page.evaluate(
                        "() => document.querySelector('meta[name=\"theme-color\"]').content")
                    context.close()

                    # Keyboard-open viewport (the composer resizes the page).
                    context = browser.new_context(viewport={"width": width, "height": 420 if width == 390 else 380},
                                                  device_scale_factor=1, has_touch=True)
                    page = context.new_page()
                    cdp = context.new_cdp_session(page)
                    cdp.send("Emulation.setSafeAreaInsetsOverride",
                             {"insets": {"top": 47, "bottom": 34, "left": 0, "right": 0}})
                    page.goto(url)
                    page.wait_for_selector("#drawerNew", state="attached")
                    page.wait_for_timeout(500)
                    record["keyboard"] = page.evaluate(BUILT_MEASURE)
                    context.close()
                    out["widths"][str(width)] = record
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return out


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha256(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


# ODL-367. The gate's container creates `odile` and no `odiletest`; HQ has
# `odiletest` (uid 1062), so a suite that leaned on the host account was green
# on HQ and red in every clean container. `installer.user_ids()` deliberately
# refuses an unknown account with SystemExit, so the tests that drive its write
# paths supply the account themselves: this module-wide fixture answers
# `pwd.getpwnam` for the one name the suite uses with the running process's own
# ids. The installer is unchanged, its chown calls succeed as the runner's user,
# and the real lookup is restored when the module finishes; nothing is added to
# /etc/passwd, so the host has no state to undo.
SUITE_USER = "odiletest"
_REAL_GETPWNAM = pwd.getpwnam


def _suite_user(name: str) -> pwd.struct_passwd:
    if name == SUITE_USER:
        uid, gid = os.getuid(), os.getgid()
        return pwd.struct_passwd(
            (name, "x", uid, gid, "Odile simulation", "/nonexistent", "/bin/bash"))
    return _REAL_GETPWNAM(name)


def setUpModule() -> None:
    global _REAL_GETPWNAM
    _REAL_GETPWNAM = pwd.getpwnam
    pwd.getpwnam = _suite_user


def tearDownModule() -> None:
    pwd.getpwnam = _REAL_GETPWNAM


class HostUserFixtureTests(unittest.TestCase):
    """ODL-367: the suite, not the host, supplies the account it writes as."""

    def test_the_installer_resolves_the_suite_user_without_an_os_account(self):
        installer = load_module(INSTALLER, "odile_install_host_user")
        layout = installer.Layout.scratch(
            root=Path("/nonexistent-odl-367"), user=SUITE_USER, webapp_port=9140,
            public_url="http://odile-sim.test:9140")
        self.assertEqual(installer.user_ids(layout), (os.getuid(), os.getgid()))


class InstallerModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.installer = load_module(INSTALLER, "odile_install_mobile")

    def layout(self, root: Path, port: int = 9140):
        return self.installer.Layout.scratch(
            root=root, user="odiletest", webapp_port=port,
            public_url=f"http://odile-sim.test:{port}")

    def args(self, root: Path, *extra: str):
        return self.installer.build_parser().parse_args(
            ["--root", str(root), "--port", "9140", "--slug", "odl-test", *extra])


class VendorPinTests(InstallerModule):
    """C10: the exact commit, vendored; never the catalog, never auto-update."""

    def test_the_tree_hash_is_the_one_the_installer_embeds(self):
        digest = self.installer.mobile_tree_digest(TREE)
        self.assertEqual(digest, self.installer.MOBILE_TREE_SHA256,
                         "the vendored tree and the embedded tree hash disagree; "
                         "run installer/embed_mobile.py")
        upstream = (TREE / "UPSTREAM").read_text(encoding="utf-8")
        self.assertIn("commit: 2e462f6904a09e8d9cac296457a6c8483570d860", upstream)
        self.assertIn("version: 0.4.3", upstream)
        self.assertIn("license: MIT", upstream)
        self.assertIn(f"tree_sha256: {digest}", upstream)

    def test_every_shipped_file_is_listed_in_upstream(self):
        upstream = (TREE / "UPSTREAM").read_text(encoding="utf-8")
        listed = {}
        for line in upstream.splitlines():
            match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            if match:
                listed[match.group(2)] = match.group(1)
        on_disk = {}
        for path in sorted(TREE.rglob("*")):
            if path.is_file() and path.name != "UPSTREAM" and "__pycache__" not in path.parts:
                on_disk[path.relative_to(TREE).as_posix()] = sha256(path.read_bytes())
        self.assertEqual(listed, on_disk, "UPSTREAM does not describe the shipped tree")

    def test_the_licence_and_the_third_party_notices_are_in_the_tree(self):
        licence = (TREE / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", licence)
        self.assertIn("Hermes Mini contributors", licence)
        notices = (TREE / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        for package in ("marked", "DOMPurify", "highlight.js", "noVNC"):
            self.assertIn(package, notices)

    def test_the_installer_never_installs_from_the_catalog(self):
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertNotIn("plugins install hermes-mini", source)
        self.assertNotIn("a8e79bf5", source)
        self.assertNotIn("a8e79bf5", (TREE / "UPSTREAM").read_text(encoding="utf-8"))
        # The catalog sha must not be anywhere in the tenant payload.
        for path in TREE.rglob("*"):
            if path.is_file() and path.name != "UPSTREAM":
                self.assertNotIn(b"a8e79bf5", path.read_bytes(),
                                 f"the catalog pin leaked into {path}")

    def test_the_plugin_requires_a_hermes_the_tenant_has(self):
        plugin = (TREE / "plugin.yaml").read_text(encoding="utf-8")
        self.assertIn('requires_hermes: ">=0.23.0"', plugin)
        self.assertIn("v0.23.3", self.installer.HERMES_VERSION_PREFIX)

    def test_the_managed_plugins_block_never_applies_or_checks(self):
        text = self.installer.render_tenant_config(
            self.layout(Path("/nonexistent-mobile-root")), {"model": "x/y"})
        # Off: nothing allowed, the one plugin denied (Hermes is opt-in).
        self.assertIn("plugins:\n  auto_apply: false\n  auto_update_check_hours: 0\n"
                      "  enabled: []\n  disabled: [hermes-mini]", text)

    def test_the_embed_tool_reproduces_the_installer(self):
        result = subprocess.run([sys.executable, str(EMBED), "--self-test"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"tree sha256 {self.installer.MOBILE_TREE_SHA256}", result.stdout)


class ReleasePinTests(InstallerModule):
    """ADR-010 §9 row 1: the signed manifest names the tree the installer ships.

    Three documents can name this tree — the release manifest's
    `plugins.hermes-mini` row (what a user compares after `sha256sum -r` over
    `$HERMES_HOME/plugins/hermes-mini`, §3), the installer's own `--manifest`
    record, and `deploy/image/hermes-mini/UPSTREAM` — and nothing compared the
    first to the other two. A re-embed (the face fix's commit `18a91eb8`) moved
    the tree, re-signed the manifest and left the row behind, so a converged
    install reported drift against the signed document while every assertion
    here stayed green.
    """

    RELEASE_MANIFEST = ROOT / "release" / "manifest.json"

    def released_row(self) -> str:
        return json.loads(self.RELEASE_MANIFEST.read_text(encoding="utf-8"))[
            "plugins"]["hermes-mini"]

    def test_the_release_manifest_names_the_tree_the_installer_ships(self):
        result = subprocess.run([sys.executable, str(INSTALLER), "--manifest"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        shipped = json.loads(result.stdout)["mobile_plugin_sha256"]
        self.assertEqual(self.released_row(), shipped,
                         "release/manifest.json's plugins.hermes-mini names a tree "
                         "the signed installer does not ship")

    def test_the_release_manifest_names_the_tree_the_image_carries(self):
        upstream = re.search(r"^tree_sha256: ([0-9a-f]{64})$",
                            (TREE / "UPSTREAM").read_text(encoding="utf-8"), re.M)
        if upstream is None:
            self.fail("UPSTREAM carries no tree_sha256 row")
        self.assertEqual(self.released_row(), upstream.group(1),
                         "release/manifest.json's plugins.hermes-mini names a tree "
                         "deploy/image/hermes-mini does not carry")

    def test_status_prints_the_signed_row_and_its_sentence_is_true(self):
        tmp = Path(tempfile.mkdtemp(prefix="odile-release-pin-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        layout = self.layout(tmp / "root")
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(layout, False)
        args = self.installer.build_parser().parse_args(
            ["--root", str(tmp / "root"), "--user", "odiletest", "--port", "9140",
             "--slug", "odl-test", "--mobile", "status"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.installer.mobile_mode(args), 0)
        printed = out.getvalue()
        self.assertIn(f"tree sha256 {self.released_row()}", printed,
                      "--mobile status does not print the row the manifest names")
        self.assertIn("(matches the embedded payload)", printed)
        # The parenthetical must be falsifiable: one drifted byte drops it.
        plugin = self.installer.mobile_plugin_dir(layout)
        (plugin / "plugin.yaml").write_text("name: hermes-mini\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.installer.mobile_mode(args), 0)
        drifted = out.getvalue()
        self.assertNotIn("(matches the embedded payload)", drifted)
        self.assertIn(f"(drifted from the embedded payload {self.released_row()[:16]}…)",
                      drifted)


class PluginInstallTests(InstallerModule):
    """C10/idempotency: one writer, by content, inside its own directory."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-mobile-install-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.layout = self.layout(self.tmp / "root")

    def test_a_fresh_install_writes_the_tree_then_reads_same(self):
        with contextlib.redirect_stdout(io.StringIO()):
            first = self.installer.ensure_mobile_plugin(self.layout, False)
        target = self.installer.mobile_plugin_dir(self.layout)
        self.assertTrue(first)
        self.assertEqual(self.installer.mobile_tree_digest(target),
                         self.installer.MOBILE_TREE_SHA256)
        files = [path for path in target.rglob("*") if path.is_file()]
        self.assertEqual(len(files), 144)  # 143 shipped files + UPSTREAM
        with contextlib.redirect_stdout(io.StringIO()) as out:
            second = self.installer.ensure_mobile_plugin(self.layout, False)
        self.assertFalse(second)
        self.assertIn("same", out.getvalue())

    def test_the_modes_are_never_setuid_and_never_group_or_other_writable(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(self.layout, False)
        target = self.installer.mobile_plugin_dir(self.layout)
        for path in [target, *target.rglob("*")]:
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertFalse(mode & stat.S_ISUID, f"setuid on {path}")
            self.assertFalse(mode & (stat.S_IWGRP | stat.S_IWOTH),
                             f"group/other writable: {path} {oct(mode)}")
            if path.is_file():
                self.assertEqual(mode, 0o644, f"file mode {path}")
            else:
                self.assertEqual(mode, 0o755, f"directory mode {path}")

    def test_a_stray_file_is_removed_only_inside_the_plugin_directory(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(self.layout, False)
        target = self.installer.mobile_plugin_dir(self.layout)
        stray = target / "dashboard" / "stray.js"
        stray.write_text("// old release\n", encoding="utf-8")
        other = self.layout.hermes_home / "plugins" / "someone-else" / "plugin.yaml"
        other.parent.mkdir(parents=True)
        other.write_text("name: someone-else\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            changed = self.installer.ensure_mobile_plugin(self.layout, False)
        self.assertTrue(changed)
        self.assertFalse(stray.exists())
        self.assertTrue(other.is_file(), "the user's other plugin was touched")
        self.assertEqual(self.installer.mobile_tree_digest(target),
                         self.installer.MOBILE_TREE_SHA256)

    def test_a_deleted_file_comes_back_from_the_payload(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(self.layout, False)
        target = self.installer.mobile_plugin_dir(self.layout)
        (target / "dashboard" / "pwa.json").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            changed = self.installer.ensure_mobile_plugin(self.layout, False)
        self.assertTrue(changed)
        self.assertEqual((target / "dashboard" / "pwa.json").read_bytes(),
                         (TREE / "dashboard" / "pwa.json").read_bytes())

    def test_a_dry_run_writes_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()):
            changed = self.installer.ensure_mobile_plugin(self.layout, True)
        self.assertTrue(changed)
        self.assertFalse(self.installer.mobile_plugin_dir(self.layout).exists())

    def test_the_manifest_hash_is_read_from_the_installed_tree(self):
        manifest = load_module(MANIFEST, "odile_manifest_mobile")
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(self.layout, False)
        digest = manifest.plugin_tree_digest(self.installer.mobile_plugin_dir(self.layout))
        self.assertEqual(digest, self.installer.MOBILE_TREE_SHA256)
        # A drifted file changes the manifest's number, not the installer's lie.
        (self.installer.mobile_plugin_dir(self.layout) / "plugin.yaml").write_text(
            "name: hermes-mini\nversion: 9.9.9\n", encoding="utf-8")
        self.assertNotEqual(
            manifest.plugin_tree_digest(self.installer.mobile_plugin_dir(self.layout)),
            self.installer.MOBILE_TREE_SHA256)


class FlagTests(InstallerModule):
    """ADR-010 §4: default off, rendered from the file, fail-closed."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-mobile-flag-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.layout = self.layout(self.tmp / "root")
        self.layout.hermes_home.mkdir(parents=True)
        self.seed = {"model": "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"}

    def write(self, text: str) -> Path:
        path = self.layout.hermes_home / "config.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_template_default_is_off(self):
        text = self.installer.render_tenant_config(self.layout, self.seed)
        self.assertIn("  mobile:\n    enabled: false", text)
        self.assertIn("  disabled: [hermes-mini]", text)
        self.assertFalse(self.installer.mobile_flag(self.layout))

    def test_absent_and_unparseable_both_mean_off(self):
        for body in ("", "webapp:\n  port: 9140\n",
                     "webapp:\n  mobile:\n    enabled: maybe\n"):
            self.write(body)
            self.assertFalse(self.installer.mobile_flag(self.layout), body)

    def test_on_then_a_later_install_reads_the_flag_it_finds(self):
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.installer.set_mobile_flag(self.layout, True, False))
        self.assertTrue(self.installer.mobile_flag(self.layout))
        rendered = self.installer.render_tenant_config(self.layout, self.seed)
        self.assertIn("    enabled: true", rendered)
        self.assertIn("  disabled: []", rendered)
        current = (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
        self.assertIsNone(self.installer.merge_config(current, rendered),
                          "a later install would turn the canary off")

    def test_the_flip_is_idempotent_and_keeps_every_other_line(self):
        base = self.installer.render_tenant_config(self.layout, self.seed)
        base = base.replace("display:\n  skin: odile\n", "")
        base += "display:\n  skin: odile\n  theme: owner-choice\ntelegram:\n  bot_token: owner\n"
        self.write(base)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.installer.set_mobile_flag(self.layout, True, False))
        flipped = (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("  theme: owner-choice", flipped)
        self.assertIn("  bot_token: owner", flipped)
        self.assertEqual(flipped.count("webapp:"), 1)
        self.assertEqual(flipped.count("plugins:"), 1)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertFalse(self.installer.set_mobile_flag(self.layout, True, False))
        self.assertIn("same", out.getvalue())

    def test_off_restores_the_deny_list_without_touching_the_owner(self):
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, True, False)
            self.installer.set_mobile_flag(self.layout, False, False)
        text = (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("    enabled: false", text)
        self.assertIn("  disabled: [hermes-mini]", text)
        self.assertFalse(self.installer.mobile_flag(self.layout))

    def test_a_config_without_the_blocks_gains_them(self):
        self.write("_config_version: 52\nmodel:\n  default: x/y\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, False, False)
        text = (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("webapp:", text)
        self.assertIn("plugins:", text)
        self.assertIn("  disabled: [hermes-mini]", text)
        self.assertIn("model:\n  default: x/y", text)

    # ADR-010 §3, corrected after review: Hermes is an opt-in loader. The
    # deny-list alone never loads a user plugin — `plugins.enabled` must name
    # it — and a name in both lists is a loud warning where the disable wins.
    def plugin_lists(self):
        text = (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
        _, blocks = self.installer.split_blocks(text)
        block = blocks.get("plugins", [])
        return (self.installer.plugin_names(block, "enabled"),
                self.installer.plugin_names(block, "disabled"))

    def test_on_puts_the_plugin_in_the_loaders_allow_list(self):
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.installer.set_mobile_flag(self.layout, True, False))
        allow, deny = self.plugin_lists()
        self.assertEqual(allow, [self.installer.MOBILE_PLUGIN])
        self.assertEqual(deny, [])

    def test_off_takes_it_out_of_the_allow_list_and_keeps_the_deny_entry(self):
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, True, False)
            self.assertTrue(self.installer.set_mobile_flag(self.layout, False, False))
        allow, deny = self.plugin_lists()
        self.assertEqual(allow, [])
        self.assertEqual(deny, [self.installer.MOBILE_PLUGIN])

    def test_the_name_never_sits_in_both_lists(self):
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        for state in (True, False, True):
            with contextlib.redirect_stdout(io.StringIO()):
                self.installer.set_mobile_flag(self.layout, state, False)
            allow, deny = self.plugin_lists()
            self.assertFalse(set(allow or []) & set(deny), f"state={state}")

    def test_status_reports_the_loader_decision_not_just_the_yaml(self):
        args = self.installer.build_parser().parse_args(
            ["--root", str(self.tmp / "root"), "--user", "odiletest", "--port", "9140",
             "--slug", "odl-test", "--mobile", "status"])
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, True, False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.installer.mobile_mode(args), 0)
        self.assertIn("loader       enabled (plugins.enabled)", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, False, False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.installer.mobile_mode(args), 0)
        self.assertIn("loader       disabled (plugins.disabled)", out.getvalue())

    def test_the_owners_other_plugins_survive_both_flips(self):
        # A second entry in either list is the owner's, not ours: a flip moves
        # hermes-mini and nothing else (review round 1, must 2).
        self.write("webapp:\n  mobile:\n    enabled: false\n"
                   "plugins:\n  auto_apply: false\n  auto_update_check_hours: 0\n"
                   "  enabled:\n    - other-a\n  disabled:\n    - other-b\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.installer.set_mobile_flag(self.layout, True, False))
        self.assertEqual(self.plugin_lists(),
                         (["other-a", self.installer.MOBILE_PLUGIN], ["other-b"]))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.installer.set_mobile_flag(self.layout, False, False))
        self.assertEqual(self.plugin_lists(),
                         (["other-a"], ["other-b", self.installer.MOBILE_PLUGIN]))

    def test_the_install_merge_keeps_the_owners_lists(self):
        # The install path is a second writer: `merge_config` merges the
        # managed `plugins` block on every run, so it must move the one name
        # and keep every other entry too.
        off = self.installer.render_tenant_config(self.layout, self.seed).replace(
            "  enabled: []\n  disabled: [hermes-mini]",
            "  enabled: [other-a]\n  disabled: [other-b]")
        self.write(off)
        merged = self.installer.merge_config(
            off, self.installer.render_tenant_config(self.layout, self.seed))
        self.assertIsNotNone(merged)
        self.write(merged)
        self.assertEqual(self.plugin_lists(), (["other-a"], ["other-b", "hermes-mini"]))
        on = off.replace("enabled: false", "enabled: true")
        self.write(on)
        merged_on = self.installer.merge_config(
            on, self.installer.render_tenant_config(self.layout, self.seed))
        self.assertIsNotNone(merged_on)
        self.write(merged_on)
        self.assertEqual(self.plugin_lists(),
                         (["other-a", "hermes-mini"], ["other-b"]))

    @unittest.skipUnless(HERMES_GATE, "the pinned Hermes core is not installed")
    def test_the_pinned_loader_gates_the_installers_output(self):
        # The YAML alone is what let the first round through. Run Hermes' own
        # gate on the exact key sets the installer writes: on must load, off
        # must be refused as disabled.
        if str(HERMES_CORE) not in sys.path:
            sys.path.insert(0, str(HERMES_CORE))
        from hermes_cli.plugins_discovery import gate_manifest
        from hermes_cli.plugins_manifest import PluginManifest
        manifest = PluginManifest(name="hermes-mini", version="0.4.3",
                                  source="user", key="hermes-mini")
        self.write(self.installer.render_tenant_config(self.layout, self.seed))
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, True, False)
        allow, deny = self.plugin_lists()
        self.assertEqual(gate_manifest(manifest, set(deny), set(allow)).action, "load")
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.set_mobile_flag(self.layout, False, False)
        allow, deny = self.plugin_lists()
        gate = gate_manifest(manifest, set(deny),
                             None if allow is None else set(allow))
        self.assertEqual(gate.action, "placeholder")
        self.assertIn("disabled via config", gate.error)


class SpanTests(InstallerModule):
    """ADR-010 §5.1: the two spans, their order, and the route table."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-mobile-span-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.layout = self.layout(self.tmp / "root")
        self.layout.hermes_home.mkdir(parents=True)
        (self.layout.hermes_home / "config.yaml").write_text(
            self.installer.render_tenant_config(self.layout, {"model": "x/y"}),
            encoding="utf-8")

    def render(self) -> str:
        block, begin = self.installer.render_caddy_site(self.layout, "odl-test")
        self.assertEqual(begin, "# BEGIN odile-odl-test")
        return block

    def test_off_is_the_exact_three_rule_span_and_never_a_glob(self):
        block = self.render()
        self.assertIn("# BEGIN odile-mobile\n\t@mobile_off {\n\t\tpath /m /m/* "
                      "/dashboard-plugins/hermes-mini /dashboard-plugins/hermes-mini/*\n\t}\n"
                      "\theader @mobile_off Cache-Control \"no-store\"\n"
                      "\tredir @mobile_off / 302\n\t# END odile-mobile", block)
        self.assertNotIn("path /m*", block)
        self.assertEqual(block.count("reverse_proxy"), 1)

    def test_on_is_the_measured_span_and_adds_one_reverse_proxy(self):
        (self.layout.hermes_home / "config.yaml").write_text(
            self.installer.mobile_config_text(
                (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8"),
                self.layout, True), encoding="utf-8")
        block = self.render()
        self.assertIn("@m_root path /m\n\tredir @m_root /m/ 308", block)
        self.assertIn("@m_dir path /m/\n\tredir @m_dir /m/index.html 302", block)
        self.assertIn("rewrite * /dashboard-plugins/hermes-mini{uri}", block)
        self.assertIn("reverse_proxy 127.0.0.1:9140", block)
        self.assertEqual(block.count("reverse_proxy"), 2)
        self.assertIn('header_up Host odile-sim.test', block)
        self.assertIn('header @m_asset X-Content-Type-Options "nosniff"', block)
        self.assertIn('header @m_asset Referrer-Policy "no-referrer"', block)
        self.assertIn("frame-ancestors 'none'", block)
        self.assertIn('Permissions-Policy "camera=(), microphone=(self), geolocation=()"', block)
        self.assertLess(block.index("# BEGIN odile-mobile"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9140"))

    def test_the_phone_rule_needs_navigation_and_does_not_match_a_fetch(self):
        (self.layout.hermes_home / "config.yaml").write_text(
            self.installer.mobile_config_text(
                (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8"),
                self.layout, True), encoding="utf-8")
        block = self.render()
        phone = block.split("@root_phone {", 1)[1].split("}", 1)[0]
        self.assertIn("method GET", phone)
        self.assertIn("path /", phone)
        self.assertIn("header Accept *text/html*", phone)
        self.assertIn("not query view=*", phone)
        self.assertIn("not header_regexp Cookie odile_surface=", phone)
        self.assertIn("not header Sec-CH-UA-Mobile ?0", phone)
        self.assertIn("iPhone|iPod|Windows Phone|Opera Mini|Android.+Mobile", phone)
        # Tablets are not in the phone class: iPad and Android tablets fall
        # through to the desktop (memo §2, client classes).
        self.assertNotIn("iPad", phone)

    def test_the_explicit_switches_consume_the_query_and_set_the_cookie(self):
        (self.layout.hermes_home / "config.yaml").write_text(
            self.installer.mobile_config_text(
                (self.layout.hermes_home / "config.yaml").read_text(encoding="utf-8"),
                self.layout, True), encoding="utf-8")
        block = self.render()
        self.assertIn("query view=desktop\n\t}\n\theader @m_view_desktop Set-Cookie", block)
        self.assertIn("redir @m_view_desktop / 302", block)
        self.assertIn("query view=mobile\n\t}\n\theader @m_view_mobile Set-Cookie", block)
        self.assertIn("redir @m_view_mobile /m/index.html 302", block)
        self.assertIn("not query view=desktop", block)
        self.assertIn("Max-Age=15552000; Secure; SameSite=Lax", block)
        self.assertNotIn("HttpOnly", block)

    def test_missing_and_duplicate_markers_are_named_not_guessed(self):
        path = self.tmp / "Caddyfile"
        path.write_text("x { }\n", encoding="utf-8")
        self.assertEqual(self.installer.mobile_span_variant(path), "missing")
        path.write_text("# BEGIN odile-mobile\n# END odile-mobile\n", encoding="utf-8")
        self.assertEqual(self.installer.mobile_span_variant(path), "off")
        path.write_text("# BEGIN odile-mobile\n# BEGIN odile-mobile\n# END odile-mobile\n",
                        encoding="utf-8")
        self.assertEqual(self.installer.mobile_span_variant(path), "duplicate")
        # A duplicated pair is a refusal, never a guess.
        with self.assertRaises(SystemExit):
            self.installer.apply_caddyfile(
                dataclasses.replace(self.layout, caddyfile=path),
                "# BEGIN odile-mobile\n# END odile-mobile", "# BEGIN odile-mobile",
                "# END odile-mobile", False)


class CaddyValidateTests(InstallerModule):
    """The rendered tenant block is valid on the tenant's pinned Caddy."""

    @unittest.skipUnless(CADDY, "caddy is not installed")
    def test_both_spans_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = self.layout(Path(tmp) / "root")
            layout.hermes_home.mkdir(parents=True)
            (layout.hermes_home / "config.yaml").write_text(
                self.installer.render_tenant_config(layout, {"model": "x/y"}),
                encoding="utf-8")
            for enabled in (False, True):
                (layout.hermes_home / "config.yaml").write_text(
                    self.installer.mobile_config_text(
                        (layout.hermes_home / "config.yaml").read_text(encoding="utf-8"),
                        layout, enabled), encoding="utf-8")
                block, _ = self.installer.render_caddy_site(layout, "odl-test")
                path = Path(tmp) / "Caddyfile"
                path.write_text(block, encoding="utf-8")
                result = subprocess.run(
                    [CADDY, "validate", "--config", str(path), "--adapter", "caddyfile"],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0,
                                 f"enabled={enabled}: {result.stdout}{result.stderr}")
                self.assertIn("Valid configuration", result.stdout)


class PwaBrandTests(unittest.TestCase):
    """The manifest, the shell and the service worker are Odile's (C11)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pwa = json.loads((DASH / "pwa.json").read_text(encoding="utf-8"))
        cls.index = (DASH / "index.html").read_text(encoding="utf-8")
        cls.sw = (DASH / "sw.js").read_text(encoding="utf-8")
        cls.app = (DASH / "app.js").read_text(encoding="utf-8")

    def test_the_manifest_is_odile_at_slash_m(self):
        self.assertEqual(self.pwa["name"], "Odile")
        self.assertEqual(self.pwa["short_name"], "Odile")
        self.assertEqual(self.pwa["start_url"], "/m/")
        self.assertEqual(self.pwa["scope"], "/m/")
        self.assertEqual(self.pwa["display"], "standalone")
        self.assertEqual(self.pwa["theme_color"], "#EADFC4")
        self.assertEqual(self.pwa["background_color"], "#EADFC4")
        sizes = {icon["sizes"] for icon in self.pwa["icons"]}
        self.assertEqual(sizes, {"192x192", "512x512"})
        for icon in self.pwa["icons"]:
            self.assertTrue((DASH / icon["src"]).is_file(), icon["src"])

    def test_the_shell_is_odile_and_links_the_overlay_after_style(self):
        self.assertIn("<title>Odile</title>", self.index)
        self.assertIn('name="application-name" content="Odile"', self.index)
        self.assertNotIn("Hermes Mini</title>", self.index)
        style = self.index.index("style.css")
        overlay = self.index.index("odile-mobile.css")
        self.assertLess(style, overlay, "the overlay must load after style.css")
        self.assertNotIn("maximum-scale", self.index)
        self.assertNotIn("user-scalable=no", self.index)
        self.assertIn('content="#EADFC4"', self.index)
        self.assertIn('name="color-scheme" content="light"', self.index)
        self.assertIn("viewport-fit=cover", self.index)

    def test_the_restart_control_is_gone_and_hidden(self):
        self.assertNotIn("restartBtn", self.index)
        self.assertIn("restart-btn", self.index.lower() + (DASH / "style.css").read_text(
            encoding="utf-8").lower())

    def test_the_drawer_carries_the_handoff_links_and_the_install_sheet(self):
        for needle in ("id=\"drawer-title\">Odile", "id=\"drawerClose\"",
                       'id="odileDesktopLink"', 'href="/?view=desktop"',
                       'id="odileInstallLink"', 'id="odileSignOut"',
                       'id="odileInstallSheet"', "Keep Odile on your phone",
                       "One tap from the home screen. The same agent, the same machine."):
            self.assertIn(needle, self.index, needle)

    def test_the_service_worker_caches_the_shell_only(self):
        self.assertIn('const CACHE = "odile-mini-v1"', self.sw)
        self.assertIn('key.startsWith("odile-mini-v")', self.sw)
        self.assertIn('if (!SHELL_SET.has(name)) return;', self.sw)
        for forbidden in ('"/api/', '"/auth/', '"/login'):
            self.assertNotIn(forbidden, self.sw.split("const CORE = [", 1)[1].split("];", 1)[0])
        self.assertIn('"odile-mobile.css"', self.sw)

    def test_the_service_worker_never_acts_on_api_and_purges_on_message(self):
        self.assertIn('if (url.pathname.startsWith(SCOPE_PATH))', self.sw)
        self.assertIn('api', self.sw.lower())
        self.assertIn('self.addEventListener("message"', self.sw)
        self.assertIn('event.data.type !== "odile-purge"', self.sw)
        self.assertIn('key.startsWith("odile-mini-")', self.sw)

    def test_push_is_content_free_and_every_kind_shows(self):
        self.assertNotIn("if (windows.some((client) => client.visibilityState === \"visible\" && client.focused)) return;",
                         self.sw)
        self.assertIn('self.addEventListener("pushsubscriptionchange"', self.sw)
        self.assertIn("actions: [],", self.sw)
        self.assertNotIn("action: \"approve\"", self.sw)
        self.assertNotIn("action: \"deny\"", self.sw)

    def test_sign_out_revokes_push_and_purges_before_the_gateway_logout(self):
        start = self.app.index("async function signOut")
        body = self.app[start:self.app.index("\n}", start)]
        unsubscribe = body.index("/push/unsubscribe")
        purge = body.index("odile-purge")
        logout = body.index("/auth/logout")
        self.assertLess(unsubscribe, logout)
        self.assertLess(purge, logout)
        self.assertIn("subscription.unsubscribe()", body)
        self.assertIn('location.assign(PREFIX + "/login")', body)
        # The 401 path purges the shell cache before it sends the browser to
        # the login page (memo §7 condition 7).
        api = self.app.index("async function apiFetch")
        branch = self.app[api:self.app.index("\n}", api)]
        self.assertIn("purgeOdileCaches()", branch)
        self.assertLess(branch.index("purgeOdileCaches()"), branch.index("location.assign"))
        helper = self.app[self.app.index("function purgeOdileCaches"):]
        self.assertIn('key.startsWith("odile-mini-")', helper)

    def test_the_two_referrer_leaks_are_closed(self):
        self.assertIn('fetch(item.url, { credentials: "same-origin", referrerPolicy: "no-referrer" })',
                      self.app)
        self.assertIn('"noopener,noreferrer"', self.app)

    def test_the_installed_name_is_odile_everywhere_it_is_visible(self):
        for path, needles in (
            ("mini_core.py", ('PRODUCT_NAME = "Odile"',)),
            ("dashboard/identity.js", ('appName.content = "Odile"',)),
            ("dashboard/app.js", ('const THREAD_TITLE = "Odile"', 'appName.content = "Odile"')),
            ("dashboard/sw.js", ('data.title || "Odile"',)),
        ):
            text = (TREE / path).read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, text, f"{path}: {needle}")

    def test_the_loader_visible_metadata_is_odile(self):
        # `hermes plugins list` prints plugin.yaml's description and the
        # Desktop Plugins hub prints the dashboard manifest's label: both are
        # read by a person (review round 1, must 3).
        plugin = (TREE / "plugin.yaml").read_text(encoding="utf-8")
        self.assertIn("description: >-\n  Odile", plugin)
        self.assertNotIn("Hermes Mini —", plugin)
        self.assertIn("author: Hermes Mini contributors", plugin)  # attribution stays
        manifest = json.loads((DASH / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["label"], "Odile")
        self.assertEqual(manifest["description"], self.pwa["description"])
        icon = (DASH / "icon-maskable.svg").read_text(encoding="utf-8")
        self.assertIn('aria-label="Odile"', icon)
        self.assertNotIn('aria-label="Hermes Mini"', icon)

    # The census §10 of the evidence doc promises. Every occurrence of the
    # upstream name in the shipped tree must be one of: upstream prose or
    # attribution, a source comment, a module docstring, or the one internal
    # stored title that is never displayed. Anything else is user-visible.
    PROSE = {"README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
             "AGENTS.md", "THIRD_PARTY_NOTICES.md", "LICENSE"}
    INTERNAL = {("plugin.yaml", "author: Hermes Mini contributors"),
                ("bridge.py", 'HOME_TITLE = "Hermes Mini"')}

    @staticmethod
    def _python_markup_rows(text: str) -> tuple[set[int], set[int]]:
        """Rows holding a comment, and rows inside the file's first string (the docstring)."""
        tokenize = __import__("tokenize")
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
        comments = {token.start[0] for token in tokens if token.type == tokenize.COMMENT}
        docstring: set[int] = set()
        first = next((token for token in tokens if token.type == tokenize.STRING), None)
        if first is not None and first.start[0] <= 3:
            docstring = set(range(first.start[0], first.end[0] + 1))
        return comments, docstring

    def test_no_user_visible_hermes_mini_and_every_hit_is_classified(self):
        hits = 0
        unclassified: list[str] = []
        for path in sorted(TREE.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            relative = path.relative_to(TREE).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if "Hermes Mini" not in text:
                continue
            comments: set[int] = set()
            docstring: set[int] = set()
            if path.suffix == ".py":
                comments, docstring = self._python_markup_rows(text)
            for number, line in enumerate(text.splitlines(), 1):
                if "Hermes Mini" not in line:
                    continue
                hits += 1
                stripped = line.strip()
                if relative in self.PROSE or (relative, stripped) in self.INTERNAL:
                    continue
                if number in comments or number in docstring:
                    continue
                if path.suffix == ".js" and stripped.startswith("//"):
                    continue
                unclassified.append(f"{relative}:{number}: {stripped[:90]}")
        self.assertGreater(hits, 30, "the census found almost nothing; did the scan break?")
        self.assertEqual(unclassified, [], "user-visible 'Hermes Mini' remains")


class BuiltSurfaceTests(unittest.TestCase):
    """MOBILE.md §9.10: the built surface, measured, not the comps re-read.

    Review round 2 found three certified values off the comp on the shipped
    dashboard (the Scheduled row at 32 px, the bell at 40 × 30, and the
    theme-colour meta rewritten to #f5f5f7/#111214 after boot). These tests
    pin the fix in the overlay and in the DOM after `applyTheme`, and keep the
    rest of the §9.10 pass (200 %, safe areas, keyboard, coarse pointer,
    targets, overflow) green with the numbers the evidence doc quotes.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.css = (DASH / "odile-mobile.css").read_text(encoding="utf-8")
        cls.app = (DASH / "app.js").read_text(encoding="utf-8")
        cls.drawer = (DASH / "drawer.js").read_text(encoding="utf-8")
        cls.measurements = measure_built_surface()

    def test_the_overlay_pins_the_comp_values(self) -> None:
        # The CSS the built surface actually loads, not a comment.
        self.assertRegex(self.css,
                         r"\.drawer \.chat-row\.drawer-inbox\s*\{[^}]*min-height:\s*52px")
        self.assertRegex(self.css, r"\.drawer \.push-btn\s*\{[^}]*width:\s*44px[^}]*height:\s*44px")
        self.assertRegex(self.css, r"\.identity \.identity-btn\s*\{[^}]*width:\s*44px[^}]*height:\s*44px")
        self.assertRegex(self.css, r"\.drawer-foot\s*\{[^}]*display:\s*block")
        self.assertRegex(self.css, r"\.composer \.row\s*\{[^}]*flex-wrap:\s*nowrap")
        self.assertNotRegex(self.css, r"\.composer \.row\s*\{[^}]*flex-wrap:\s*wrap\b")

        # The theme applier writes the certified paper colour at every choice.
        start = self.app.index("function applyTheme(choice)")
        body = self.app[start:self.app.index("\n}", start)]
        code = "\n".join(line for line in body.splitlines() if not line.strip().startswith("//"))
        self.assertIn('meta.content = "#EADFC4"', code)
        self.assertNotIn("#f5f5f7", code)
        self.assertNotIn("#111214", code)

        # The drawer's Tab trap skips the controls the overlay hides and
        # includes the handoff link, so the foot stays reachable.
        trap = self.drawer[self.drawer.index("function trapFocus"):]
        trap = trap[:trap.index("items[next].focus();")]
        self.assertIn("a[href]", trap)
        self.assertIn("node.hidden", trap)
        self.assertIn("getComputedStyle", trap)

    def assert_built_width(self, width: str) -> None:
        record = self.measurements["widths"][width]
        built = record["built"]
        self.assertEqual(built["drawer"]["sched"]["h"], 52,
                         f"{width}: Scheduled row {built['drawer']['sched']}")
        self.assertEqual((built["drawer"]["bell"]["w"], built["drawer"]["bell"]["h"]), (44, 44),
                         f"{width}: bell {built['drawer']['bell']}")
        self.assertEqual(built["theme"], "#EADFC4")
        self.assertEqual(record["themeDark"], "#EADFC4", "the stored dark choice moved the theme colour")
        self.assertLessEqual(built["page"]["overflowX"], 1, built["page"])
        self.assertEqual(built["under44"], [], f"{width}: controls under 44 px")
        self.assertGreaterEqual(built["targetMin"], 44)
        for row in built["drawer"]["rows"]:
            self.assertGreaterEqual(row["h"], 52, f"{width}: drawer row {row}")
        self.assertEqual(built["drawer"]["desktop"]["h"], 44)
        self.assertEqual(built["drawer"]["signOut"]["h"], 44)
        self.assertTrue(built["coarse"], "the phone context must report a coarse pointer")
        self.assertTrue(built["hoverNone"])

        walk = record["keyboardWalk"]
        for needed in ("drawerClose", "schedBtn", "drawerNew", "searchBtn",
                       "odileDesktopLink", "odileSignOut", "pushBtn"):
            self.assertIn(needed, walk["reached"], f"{width}: Tab never reached {needed}")
        self.assertEqual(sorted(set(walk["visible"]) - set(walk["reached"])), [],
                         f"{width}: visible drawer controls Tab never reached")

        big = record["text200"]
        self.assertLessEqual(big["page"]["overflowX"], 1, f"{width}: 200 % text {big['page']}")
        self.assertGreaterEqual(big["targetMin"], 44, f"{width}: 200 % control under the floor")
        self.assertEqual(big["drawer"]["sched"]["h"], 52, f"{width}: the row collapsed at 200 %")

        safe = built["safeArea"]
        self.assertGreaterEqual(safe["nameTop"], 53, f"{width}: name under the 47 px inset")
        self.assertGreaterEqual(safe["gapToHomeIndicator"], 34,
                                f"{width}: composer inside the home indicator")

        keyboard = record["keyboard"]
        self.assertLessEqual(keyboard["page"]["overflowX"], 1, f"{width}: keyboard viewport overflow")
        self.assertLessEqual(keyboard["safeArea"]["composerBottom"], keyboard["page"]["innerHeight"])
        self.assertGreaterEqual(keyboard["safeArea"]["gapToHomeIndicator"], 34,
                                f"{width}: field inside the home indicator with the keyboard open")

    def test_the_built_surface_at_390_is_the_comp(self) -> None:
        self.assert_built_width("390")

    def test_the_built_surface_at_320_is_the_comp(self) -> None:
        self.assert_built_width("320")


class RenderedFaceTests(InstallerModule):
    """ODL-1030 §9.2: the built shell renders the certified Cormorant face.

    Source-text tests cannot see this failure. `default-src 'self'` rejects the
    overlay's `data:` font, and `font-display: optional` loses the load race even
    once the header allows it, so the shell silently falls back to DejaVu Serif.
    This class serves the shipped dashboard behind the installer's own rendered
    Caddy span and asks Chromium which face it actually used, at both widths.
    """

    def test_the_rendered_csp_allows_the_embedded_data_font(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            layout = self.layout(Path(tmp) / "root")
            layout.hermes_home.mkdir(parents=True)
            (layout.hermes_home / "config.yaml").write_text(
                self.installer.render_tenant_config(layout, {"model": "x/y"}),
                encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.installer.set_mobile_flag(layout, True, False)
            span = self.installer.mobile_span(layout, "odl-test")
        # Additive: the overlay's only font is a base64 woff2 `data:` URL.
        self.assertIn("font-src 'self' data:", span)
        self.assertIn("default-src 'self'", span)
        self.assertIn("frame-ancestors 'none'", span)
        css = (DASH / "odile-mobile.css").read_text(encoding="utf-8")
        self.assertIn('src: url("data:font/woff2;base64,', css)
        self.assertIn("font-display: swap;", css)

    @unittest.skipUnless(CADDY and browser_available(),
                         "needs caddy, playwright and the Chromium binary")
    def test_the_built_shell_renders_cormorant_through_the_span(self) -> None:
        from playwright.sync_api import sync_playwright

        root = Path(tempfile.mkdtemp(prefix="odile-mobile-face-"))
        self.addCleanup(shutil.rmtree, root, True)
        stub = face_stub_server(DASH)
        self.addCleanup(stub.server_close)
        self.addCleanup(stub.shutdown)
        upstream_port, public_port = stub.server_address[1], free_port()
        layout = self.installer.Layout.scratch(
            root=root / "tenant", user="odiletest", webapp_port=upstream_port,
            public_url=f"http://127.0.0.1:{public_port}")
        layout.hermes_home.mkdir(parents=True)
        (layout.hermes_home / "config.yaml").write_text(
            self.installer.render_tenant_config(layout, {"model": "x/y"}),
            encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.ensure_mobile_plugin(layout, False)
            self.installer.set_mobile_flag(layout, True, False)
            self.installer.ensure_caddy_site(layout, "odl-test", False)
        text = layout.caddyfile.read_text(encoding="utf-8")
        self.assertIn("127.0.0.1 {", text)
        layout.caddyfile.write_text(
            text.replace("127.0.0.1 {", f"http://127.0.0.1:{public_port} {{", 1),
            encoding="utf-8")

        caddy = subprocess.Popen(
            [CADDY, "run", "--config", str(layout.caddyfile), "--adapter", "caddyfile"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (caddy.terminate(), caddy.wait(timeout=10),
                                 caddy.stderr and caddy.stderr.close()))
        for _ in range(150):
            try:
                conn = http.client.HTTPConnection("127.0.0.1", public_port, timeout=2)
                conn.request("GET", "/m/index.html")
                response = conn.getresponse()
                body = response.read()
                headers = dict(response.getheaders())
                conn.close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail(caddy.stderr.read() if caddy.stderr else "caddy did not start")

        # The header the browser will honour, on the response Caddy rendered.
        csp = headers.get("Content-Security-Policy", "")
        self.assertIn("font-src 'self' data:", csp)
        self.assertIn("script-src 'self' 'sha256-", csp)
        self.assertIn(b"odile-mobile.css", body)

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME),
                                        args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                for width, height in ((390, 844), (320, 640)):
                    context = browser.new_context(
                        viewport={"width": width, "height": height}, device_scale_factor=1,
                        is_mobile=True, has_touch=True, user_agent=PHONE_UA)
                    context.add_cookies([{"name": "odile_session", "value": "1",
                                          "domain": "127.0.0.1", "path": "/"}])
                    page = context.new_page()
                    cdp = context.new_cdp_session(page)
                    cdp.send("DOM.enable")
                    cdp.send("CSS.enable")
                    page.goto(f"http://127.0.0.1:{public_port}/m/index.html",
                              wait_until="load")
                    page.wait_for_function(
                        "() => [...document.fonts].every(f => f.status !== 'loading')",
                        timeout=10000)
                    state = page.evaluate(RENDERED_FACE_MEASURE)
                    self.assertEqual(state["faces"], [["Cormorant Garamond", "swap", "loaded"]],
                                     f"{width}: the face did not load through the CSP")
                    self.assertTrue(state["check"], f"{width}: document.fonts.check false")
                    document = cdp.send("DOM.getDocument", {"depth": -1})
                    for selector in (".wordmark", "h1"):
                        node = cdp.send("DOM.querySelector",
                                        {"nodeId": document["root"]["nodeId"],
                                         "selector": selector})
                        self.assertNotEqual(node["nodeId"], 0, f"{width}: no {selector}")
                        fonts = cdp.send("CSS.getPlatformFontsForNode",
                                         {"nodeId": node["nodeId"]})["fonts"]
                        self.assertTrue(fonts and all(f["isCustomFont"] for f in fonts),
                                        f"{width}: {selector} fell back: {fonts}")
                        self.assertIn("Cormorant", fonts[0]["familyName"])
                    if width == 390:
                        # The measured pair in ODL-1030 §9.2: 61/94.45 was DejaVu.
                        self.assertAlmostEqual(state["wordmark"], 49.63, delta=1.0,
                                               msg=f"wordmark {state['wordmark']} px")
                        self.assertAlmostEqual(state["h1"], 71.95, delta=1.0,
                                               msg=f"h1 {state['h1']} px")
                    else:
                        self.assertLess(state["wordmark"], 55,
                                        f"320: wordmark {state['wordmark']} px is the fallback")
                        self.assertLess(state["h1"], 80, f"320: h1 {state['h1']} px")
                    context.close()
            finally:
                browser.close()


class SecurityConditionTests(unittest.TestCase):
    """Each of ODL-1027's conditions has a test here (C1-C12)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.api = (DASH / "plugin_api.py").read_text(encoding="utf-8")
        cls.md = (DASH / "md.js").read_text(encoding="utf-8")
        cls.init = (TREE / "__init__.py").read_text(encoding="utf-8")
        cls.bridge = (TREE / "bridge.py").read_text(encoding="utf-8")

    def test_c1_the_restart_route_is_disabled_before_it_can_spawn(self):
        start = self.api.index("async def gateway_restart")
        body = self.api[start:self.api.index("\n@router", start)]
        self.assertIn('"disabled": "odile-gateway-hosted"', body)
        self.assertLess(body.index('"disabled"'), body.index("subprocess.Popen"))
        self.assertLess(body.index("_last_restart < 60"), body.index('"disabled"'))

    def test_c2_highlighting_is_capped(self):
        start = self.md.index("function highlightCode")
        body = self.md[start:self.md.index("\n}", start)]
        self.assertIn("if (text.length > 20000) return escapeHtml(text);", body)
        self.assertLess(body.index("text.length > 20000"), body.index("hljs.highlight"))
        self.assertIn("code-too-large", self.md)

    def test_c3_the_tar_guard_is_segment_based_and_cheap(self):
        plugin = load_module(TREE / "__init__.py", "hermes_mini_guard")
        self.assertNotIn(r"\btar\s+[^|;&]*-?x", self.init)
        command = "tar " * 16000 + "&& tar xf plugins/hermes-mini"
        started = time.monotonic()
        self.assertTrue(plugin._targets_plugin("terminal", {"command": command}))
        self.assertLess(time.monotonic() - started, 0.5,
                        "the tar guard is still quadratic")
        self.assertTrue(plugin._targets_plugin(
            "terminal", {"command": "tar xf plugins/hermes-mini"}))
        self.assertFalse(plugin._targets_plugin(
            "terminal", {"command": "tar cf out.tar plugins/hermes-mini"}))
        self.assertTrue(plugin._targets_plugin(
            "terminal", {"command": "cd x && tar -xzf a.tgz plugins/hermes-mini"}))

    def test_c4_approval_and_clarify_payloads_carry_no_content(self):
        plugin = load_module(TREE / "__init__.py", "hermes_mini_push_free")
        calls = []

        class Recorder:
            def notify(self, kind, title, body, session, tag, **kwargs):
                calls.append((kind, title, body, session, tag, kwargs))

        plugin._push = lambda: Recorder()
        plugin._app_chat = lambda *args, **kwargs: ("sess-1", None)
        plugin._pre_approval_request(description="rm -rf /home/odile/secret",
                                     session_id="sess-1", tool_name="terminal")
        plugin._on_human_input_request(kind="clarify", prompt="Delete the secret file?",
                                       session_id="sess-1")
        payload = json.dumps(calls)
        self.assertNotIn("rm -rf", payload)
        self.assertNotIn("Delete the secret file", payload)
        self.assertEqual([call[0] for call in calls], ["approval", "clarify"])
        self.assertEqual(calls[0][2], "Approval needed")
        self.assertEqual(calls[1][2], "A question is waiting")

    def test_c4_the_reply_and_job_payloads_are_the_generic_words(self):
        self.assertIn('"New reply"', self.init)
        self.assertNotIn("match=_clip(response, 200)", self.init)
        self.assertIn('"Scheduled job finished"', self.bridge)
        self.assertNotIn("_plain(text)[:180]", self.bridge)

    def test_c5_and_c11_the_cache_and_the_worker_stay_under_slash_m(self):
        sw = (DASH / "sw.js").read_text(encoding="utf-8")
        self.assertIn('const SCOPE_PATH = new URL("./", self.location.href).pathname;', sw)
        self.assertIn('serviceWorker.register("sw.js", { scope: "./" })',
                      (DASH / "index.html").read_text(encoding="utf-8"))

    def test_c6_every_push_shows_and_rotation_resubscribes(self):
        sw = (DASH / "sw.js").read_text(encoding="utf-8")
        push = sw[sw.index('self.addEventListener("push"'):sw.index('self.addEventListener("notificationclick"')]
        self.assertNotIn("client.focused) return;", push)
        self.assertIn("await self.registration.showNotification", push)
        self.assertIn("pushsubscriptionchange", sw)
        self.assertIn("push/subscribe", sw)

    def test_c7_every_inline_script_hash_is_in_the_rendered_csp(self):
        installer = load_module(INSTALLER, "odile_install_csp")
        page = (DASH / "index.html").read_text(encoding="utf-8")
        import base64
        import hashlib
        blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", page, re.S)
        self.assertEqual(len(blocks), 3, "the inline script count moved; recompute the CSP")
        computed = [
            "sha256-" + base64.b64encode(hashlib.sha256(block.encode("utf-8")).digest()).decode()
            for block in blocks
        ]
        self.assertEqual(tuple(computed), installer.MOBILE_SCRIPT_HASHES)
        with tempfile.TemporaryDirectory() as tmp:
            layout = installer.Layout.scratch(root=Path(tmp) / "root", user="x",
                                              webapp_port=9140, public_url="http://x.test")
            layout.hermes_home.mkdir(parents=True)
            (layout.hermes_home / "config.yaml").write_text(
                "webapp:\n  mobile:\n    enabled: true\n", encoding="utf-8")
            span = installer.mobile_span(layout, "odl-test")
        for value in computed:
            self.assertIn(value, span)
        self.assertIn("frame-ancestors 'none'", span)
        self.assertIn("object-src 'none'", span)
        self.assertIn("base-uri 'none'", span)

    def test_c8_the_two_referrer_leaks_are_closed(self):
        app = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertIn('referrerPolicy: "no-referrer"', app)
        self.assertIn('"noopener,noreferrer"', app)

    def test_c9_get_writes_are_named_and_backup_covers_the_plugin(self):
        # The two GET writes and the path disclosure are named as accepted for
        # the tenant's own user (ADR-010 §8; docs/security/hermes-mini.md C9).
        self.assertIn("_ensure_home_target", self.api)
        backup = BACKUP.read_text(encoding="utf-8")
        excludes = backup[backup.index("DEFAULT_EXCLUDES"):backup.index(")", backup.index("DEFAULT_EXCLUDES"))]
        for path in ("data", "plugins", "hermes-mini"):
            self.assertNotIn(f'"{path}"', excludes)
        self.assertIn('"restic"', backup)
        self.assertIn('"backup"', backup)
        # Push state is 0600 and the key is generated in the guest.
        push = (TREE / "push_store.py").read_text(encoding="utf-8")
        self.assertIn("0o600", push)
        self.assertIn("vapid_private.pem", push)

    def test_c12_the_aux_lanes_are_pinned_and_stt_stays_local(self):
        installer = load_module(INSTALLER, "odile_install_aux")
        text = installer.render_tenant_config(
            installer.Layout.scratch(root=Path("/nonexistent-aux"), user="x",
                                     webapp_port=1, public_url="http://x.test"),
            {"model": "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"})
        self.assertIn('hermes_mini_narration:\n    provider: "custom"\n'
                      '    model: "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated"\n'
                      '    base_url: "https://cloud-api.near.ai/v1"', text)
        self.assertNotIn("stt:", text)


class BackupAndRollbackTests(unittest.TestCase):
    def test_the_snapshot_covers_data_and_plugins(self):
        backup = BACKUP.read_text(encoding="utf-8")
        # The unit snapshots the whole home; the exclusions are rebuildable
        # trees only (ADR-010 §7).
        self.assertIn("restic", backup)
        for rebuildable in (".hermes/cache", ".hermes/logs", "node_modules"):
            self.assertIn(rebuildable, backup)
        self.assertNotIn('".hermes/data"', backup)
        self.assertNotIn('".hermes/plugins"', backup)

    def test_the_flag_off_rollback_is_one_command(self):
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--mobile", choices=["on", "off", "status"]', source)
        installer = load_module(INSTALLER, "odile_install_rollback")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            args = installer.build_parser().parse_args(
                ["--root", str(root), "--port", "9140", "--slug", "odl-test",
                 "--mobile", "status"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(installer.mobile_mode(args), 0)
            text = out.getvalue()
            self.assertIn("webapp.mobile.enabled=false", text)
            self.assertIn("span         missing", text)
            self.assertIn("probe        skipped", text)

    def test_mobile_on_and_off_rewrite_only_the_marked_span_and_the_flag(self):
        installer = load_module(INSTALLER, "odile_install_flip")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            layout = installer.Layout.scratch(
                root=root, user="odiletest", webapp_port=9140,
                public_url="http://odile-sim.test:9140")
            layout.hermes_home.mkdir(parents=True)
            layout.caddyfile.parent.mkdir(parents=True)
            original = ("odile.fyi {\n\thandle {\n\t\treverse_proxy 127.0.0.1:9999\n\t}\n}\n")
            layout.caddyfile.write_text(original, encoding="utf-8")
            (layout.hermes_home / "config.yaml").write_text(
                installer.render_tenant_config(layout, {"model": "x/y"}), encoding="utf-8")
            for mode, expected in (("on", "on"), ("off", "off"), ("off", "off")):
                args = installer.build_parser().parse_args(
                    ["--root", str(root), "--port", "9140", "--slug", "odl-test",
                     "--mobile", mode])
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(installer.mobile_mode(args), 0)
                self.assertEqual(installer.mobile_span_variant(layout.caddyfile), expected)
                text = layout.caddyfile.read_text(encoding="utf-8")
                self.assertIn(original.splitlines()[0], text)
                self.assertIn("\t\treverse_proxy 127.0.0.1:9999", text)
            self.assertEqual(installer.mobile_span_variant(layout.caddyfile), "off")


if __name__ == "__main__":
    # MOBILE.md §9.10's record, reproducible from a checkout:
    #   python3 tests/test_mobile_route.py --measure-built
    if "--measure-built" in sys.argv:
        print(json.dumps(measure_built_surface(), indent=1))
    else:
        unittest.main()
