"""The tenant demo's Caddy block is unfrozen.

Savio, 2026-11-13: *"Remove everything about freezing in our project codebase
(self-update block included)"*. The block carried a deny-by-default mutation
matcher, neutralised at runtime by a first path line naming a path no request
uses; both are deleted, so a judge's writes reach Hermes and a self-update is
open. The ops note that described the runtime workaround is deleted with it.

Three properties, in the order a reader needs them:

* the committed block carries no mutation matcher, no self-update matcher and
  no unfreeze line -- and neither does the Caddyfile the apply renders from it;
* the keeps survive: Odile's ``/login`` page, the machine's own ``/verify`` and
  ``/attestation``, the ``@apidocs`` 404 and the reverse proxy to the gateway;
* Caddy itself agrees. The rendered block is started against a stub gateway, so
  an unauthenticated ``POST /api/hermes/update`` and a judge's
  ``PUT /api/config`` come back as the stub's 401 (with its marker header) --
  not as Caddy's 403, which was the freeze's signature.
"""

from __future__ import annotations

import http.server
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_BLOCK = ROOT / "deploy" / "caddy" / "demo-tenant-site.caddy"
APPLY = ROOT / "deploy" / "demo-host" / "apply_demo_public.py"
BEGIN = "# BEGIN odile-demo-public"
END = "# END odile-demo-public"
GATEWAY = "127.0.0.1:9130"

#: The machine's own Caddyfile above the demo's block. `admin off` is the
#: machine's setting (apply_demo_public.py's docstring), not the block's; the
#: block comment says so and must stay true.
BASE = "# the machine's own Caddyfile\n{\n\tadmin off\n}\n"

#: Spelled in two pieces on purpose: the freeze tokens are gone from the tree,
#: and the repo-wide fence (t_dd815e89) greps for them whole, so this file must
#: not be the one place they reappear.
FORBIDDEN = ("@mut" + "ation", "@upd" + "ate", "__dis" + "abled__")


def apply_module():
    """The apply program, loaded so its own `splice()` renders the block."""
    spec = importlib.util.spec_from_file_location("odile_apply_demo_public", APPLY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def rendered() -> str:
    """The Caddyfile a deploy writes: the committed block spliced in place."""
    module = apply_module()
    return module.splice(BASE, SITE_BLOCK.read_text(encoding="utf-8"), BEGIN, END)


INSTALLER = ROOT / "installer" / "odile_install.py"
TENANT_ASSETS_ROOT = "/usr/local/lib/odile/webapp"
TENANT_GATEWAY_PORT = 9120


def installer_module():
    """The installer program, loaded so its own renderer renders the tenant block."""
    name = "odile_installer_tenant_caddy"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, INSTALLER)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def tenant_rendered() -> str:
    """The Caddyfile a fresh tenant gets: the installer's own rendered block."""
    installer = installer_module()
    with tempfile.TemporaryDirectory(prefix="odile-tenant-caddy-") as tmp:
        layout = installer.Layout.scratch(
            root=Path(tmp) / "root", user="odile",
            webapp_port=TENANT_GATEWAY_PORT,
            public_url="https://odl-test.odile.fyi")
        block, begin = installer.render_caddy_site(layout, "odl-test")
    assert begin == "# BEGIN odile-odl-test"
    return block


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class ShapeTests(unittest.TestCase):
    def test_the_committed_block_carries_no_freeze(self) -> None:
        text = SITE_BLOCK.read_text(encoding="utf-8")
        for token in FORBIDDEN:
            self.assertNotIn(token, text, f"the committed block still names {token!r}")

    def test_the_rendered_caddyfile_carries_no_freeze(self) -> None:
        text = rendered()
        for token in FORBIDDEN:
            self.assertNotIn(token, text, f"the rendered Caddyfile still names {token!r}")
        self.assertEqual(text.count(BEGIN), 1)
        self.assertEqual(text.count(END), 1)
        self.assertIn(BASE.rstrip("\n"), text, "the machine's own Caddyfile is kept")

    def test_the_keeps_survive(self) -> None:
        text = rendered()
        for keep in ("handle /login*", "handle /verify", "handle /attestation",
                     f"reverse_proxy {GATEWAY}", "@apidocs path /openapi.json"):
            self.assertIn(keep, text, f"the block lost {keep!r}")
        # t_6b25f6e5: the sign-in page's three tab files sit beside the page,
        # so one exact handle serves them from Caddy's own file server with the
        # committed immutable cache. The two sizes only the Webapp's shell links
        # stay ODL-505's page-server routes, exact, with no Cache-Control of
        # Caddy's own — the service sends the immutable on a 200 and the
        # no-store on its 404.
        self.assertIn("@tabicons path /favicon.ico /icon-32.png /apple-touch-icon.png\n"
                      "\thandle @tabicons {", text)
        handle = ("\thandle @tabicons {\n"
                  "\t\troot * /srv/odile-demo\n"
                  '\t\theader Cache-Control "public, max-age=31536000, immutable"\n')
        self.assertIn(handle, text, "the block lost the three static tab-icon routes")
        self.assertIn("\t\t@favicon path /favicon.ico\n"
                      "\t\theader @favicon Content-Type image/x-icon\n"
                      "\t\tfile_server", text)
        for icon in ("/icon-192.png", "/icon-512.png"):
            self.assertIn(f"handle {icon} {{\n\t\treverse_proxy 127.0.0.1:8091",
                          text, f"the block lost the {icon} route")
            self.assertNotIn(f"handle {icon} {{\n\t\theader", text)
        # `admin off` stays the machine's setting; the block must not re-enable
        # the admin endpoint (nor rely on a hot reload that is not there).
        self.assertIn("admin off", text)
        self.assertNotRegex(text, r"(?m)^\s*admin\s+on\b")

    def test_the_asset_route_is_caddy_first(self) -> None:
        # ODL-989: the built shell's /assets/* is Caddy's file server over the
        # image's staged copy, Brotli first with gzip fallback, and immutable —
        # never the Python worker behind the catch-all.
        text = rendered()
        handle = ("\thandle /assets/* {\n"
                  "\t\troot * /usr/local/lib/odile/webapp\n"
                  "\t\tfile_server {\n"
                  "\t\t\tprecompressed br gzip\n"
                  "\t\t}\n"
                  '\t\theader Cache-Control "public, max-age=31536000, immutable"\n'
                  "\t}")
        self.assertIn(handle, text, "the block lost the Caddy-first /assets/* route")
        self.assertEqual(text.count("handle /assets/*"), 1)


@unittest.skipUnless(shutil.which("caddy"), "caddy is not installed")
class CaddyValidateTests(unittest.TestCase):
    def test_caddy_validates_the_rendered_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo-tenant-site.Caddyfile"
            path.write_text(rendered(), encoding="utf-8")
            result = subprocess.run(
                ["caddy", "validate", "--config", str(path), "--adapter", "caddyfile"],
                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("Valid configuration", result.stdout + result.stderr)


class _StubGateway(http.server.BaseHTTPRequestHandler):
    """Every request answers 401, the gateway's own refusal, with a marker.

    The marker is what separates "Caddy forwarded it" from "Caddy answered it":
    Hermes's unauthenticated 401 and this stub's 401 are the same status, and a
    test that only read the status could pass with the block answering itself.
    """

    def answer(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        body = b'{"detail":"Unauthorized","stub":true}'
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Odile-Stub", "gateway")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

    def log_message(self, format: str, *args) -> None:  # the test output stays readable
        pass


def assert_checkout_root_gains_no_caddy(case: unittest.TestCase) -> None:
    """Caddy's autosave belongs in the test's temp dir, never the checkout.

    Caddy resolves its config dir from ``$XDG_CONFIG_HOME`` and falls back to
    ``$HOME/.config``; with neither set it uses ``./caddy`` relative to its
    cwd (measured on caddy 2.6.2). The gate can run with no ``HOME``, so a
    bare ``Popen`` left an untracked 3,270-byte ``caddy/autosave.json`` in the
    checkout root and ``git add -A`` committed it. The child is started with
    its cwd and both XDG roots inside its own temporary directory; this turns
    any regression into a test failure instead of a dirty tree.
    """
    for base in dict.fromkeys((ROOT, Path.cwd())):
        stray = base / "caddy"
        case.assertFalse(
            stray.exists(),
            f"caddy wrote its autosave into the checkout: {stray}")


def start_caddy(case: unittest.TestCase,
                site_root: Path | None = None
                ) -> tuple[subprocess.Popen[bytes], int, tempfile.TemporaryDirectory[str], int]:
    """Start the real Caddy on the rendered block; return it and its port.

    `site_root` rewrites the block's page root to a scratch directory, so a
    test can serve the committed sign-in page and the committed tab files
    without touching `/srv/odile-demo`, and the `/assets/*` root to the same
    scratch directory so the built bundle can be served from `<site_root>/assets`.
    The gateway is a stub that answers 401 with its own marker.
    """
    stub_port = free_port()
    stub = http.server.HTTPServer(("127.0.0.1", stub_port), _StubGateway)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    case.addCleanup(stub.shutdown)
    child: subprocess.Popen[bytes] | None = None
    for _ in range(5):
        port = free_port()
        config = rendered().replace("demo.odile.fyi {", f"http://127.0.0.1:{port} {{", 1)
        config = config.replace(GATEWAY, f"127.0.0.1:{stub_port}")
        if site_root is not None:
            config = config.replace("root * /srv/odile-demo", f"root * {site_root}")
            config = config.replace("root * /usr/local/lib/odile/webapp",
                                    f"root * {site_root}")
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "Caddyfile"
        path.write_text(config, encoding="utf-8")
        # The child's own cwd and XDG roots: caddy's autosave (`./caddy` with
        # no HOME, `$HOME/.config/caddy` otherwise) lands inside the test's
        # temporary directory, so a gate never dirties the checkout and two
        # concurrent suites never share one autosave file.
        child = subprocess.Popen(
            ["caddy", "run", "--config", str(path), "--adapter", "caddyfile"],
            cwd=tmp.name,
            env=dict(os.environ, XDG_CONFIG_HOME=tmp.name, XDG_DATA_HOME=tmp.name),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        for _ in range(40):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    assert_checkout_root_gains_no_caddy(case)
                    return child, port, tmp, stub_port
            except OSError:
                if child.poll() is not None:
                    break
                time.sleep(0.1)
        child.terminate()
        child.wait(timeout=10)
        tmp.cleanup()
    detail = child.stderr.read()[-2000:] if child and child.stderr else b""
    raise AssertionError(f"caddy did not start: {detail!r}")


@unittest.skipUnless(shutil.which("caddy"), "caddy is not installed")
class CaddyForwardsWritesTests(unittest.TestCase):
    """Start the real Caddy on the rendered block and probe the writes."""

    def start(self) -> tuple[subprocess.Popen[bytes], int, tempfile.TemporaryDirectory[str], int]:
        return start_caddy(self)

    def probe(self, port: int, method: str, path: str, body: bytes | None = None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method=method, data=body,
            headers={"Content-Type": "application/json"} if body else {})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers)
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers)
        except urllib.error.URLError:
            return 0, {}

    def test_a_write_reaches_the_gateway_not_caddy(self) -> None:
        child, port, tmp, _ = self.start()
        try:
            writes = (
                ("POST", "/api/hermes/update", None),
                ("PUT", "/api/config", b"{}"),
                ("POST", "/api/cron/jobs", b"{}"),
                ("DELETE", "/api/sessions/local-abc", None),
                ("PATCH", "/api/config", b"{}"),
            )
            for method, path, body in writes:
                status, headers = self.probe(port, method, path, body)
                self.assertNotEqual(status, 403, f"{method} {path} is still refused by Caddy")
                self.assertEqual(status, 401, f"{method} {path} -> {status}")
                self.assertEqual(headers.get("X-Odile-Stub"), "gateway",
                                 f"{method} {path} did not reach the gateway")
            status, _ = self.probe(port, "GET", "/api/sessions")
            self.assertEqual(status, 401, "the control read reaches the gateway")
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_the_api_browser_is_still_hidden(self) -> None:
        child, port, tmp, _ = self.start()
        try:
            self.assertEqual(self.probe(port, "GET", "/openapi.json")[0], 404)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()


@unittest.skipUnless(shutil.which("caddy"), "caddy is not installed")
class CaddyServesTheTabIconsTests(unittest.TestCase):
    """The rendered block itself answers the three tab files, first-party.

    This is t_6b25f6e5's DoD executed, not parsed: the committed block runs
    over a scratch root holding the committed sign-in page and the committed
    three files, and the routes are probed the way a browser and a HEAD do.
    """

    ICONS = ("favicon.ico", "icon-32.png", "apple-touch-icon.png")

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="odile-demo-tab-"))
        self.addCleanup(shutil.rmtree, self.root)
        for name in self.ICONS:
            shutil.copyfile(ROOT / "web" / name, self.root / name)
        shutil.copyfile(ROOT / "deploy" / "demo-host" / "login.html",
                        self.root / "login.html")
        # A file outside the served set: no request may reach it.
        (self.root / "secret.txt").write_text(
            "root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")

    def probe(self, port: int, method: str, path: str):
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def test_a_get_answers_the_committed_bytes_with_their_types(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            for name in self.ICONS:
                expected = (ROOT / "web" / name).read_bytes()
                status, headers, body = self.probe(port, "GET", f"/{name}")
                self.assertEqual(status, 200, name)
                self.assertEqual(headers.get("Content-Type", "").split(";")[0],
                                 "image/x-icon" if name.endswith(".ico") else "image/png",
                                 name)
                self.assertEqual(body, expected, name)
                cache = headers.get("Cache-Control", "")
                self.assertIn("public", cache, name)
                self.assertIn("max-age=31536000", cache, name)
                self.assertIn("immutable", cache, name)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_a_head_answers_with_no_body(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            for name in self.ICONS:
                status, headers, body = self.probe(port, "HEAD", f"/{name}")
                self.assertEqual(status, 200, name)
                self.assertEqual(body, b"", name)
                self.assertEqual(int(headers.get("Content-Length", "0")),
                                 len((ROOT / "web" / name).read_bytes()), name)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_the_sign_in_page_is_one_page_with_the_three_links(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            status, _headers, body = self.probe(port, "GET", "/login")
            page = body.decode("utf-8", "replace")
            self.assertEqual(status, 200)
            for name in self.ICONS:
                self.assertIn(f'href="./{name}"', page)
            self.assertIn("Icon: Lucas Cranach the Elder", page)
            self.assertNotIn("data:image/svg+xml", page)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_no_path_reaches_a_file_outside_the_served_set(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            self.assertEqual(self.probe(port, "GET", "/secret.txt")[0], 401,
                             "an unsuffixed path is the gateway's, not the root's")
            for path in ("/favicon.ico/../../secret.txt",
                         "/..%2f..%2fsecret.txt",
                         "/icon-32.png/%2e%2e/secret.txt",
                         "/favicon.ico%2f..%2fsecret.txt"):
                _status, _headers, body = self.probe(port, "GET", path)
                self.assertNotIn(b"root:x:", body, path)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()


@unittest.skipUnless(shutil.which("caddy"), "caddy is not installed")
class CaddyServesAssetsTests(unittest.TestCase):
    """ODL-989: the rendered block serves /assets/* from Caddy, Brotli first.

    The committed block runs over a scratch root holding one hashed shell asset
    with its `.br` and `.gz` sidecars, the way `install-stack.sh` stages them,
    and every client offer is probed: Brotli wins, gzip is the fallback,
    identity is the raw file, and a missing name is Caddy's empty 404 — never
    the stub gateway's 401 marker.
    """

    NAME = "main-abc123.js"

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="odile-assets-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "assets").mkdir()
        self.identity = b"console.log('shell');\n" * 8
        self.brotli = b"\x8b\x02\x80\x10precompressed-brotli-bytes"
        self.gzip = b"\x1f\x8b\x08\x00gzip-bytes"
        (self.root / "assets" / self.NAME).write_bytes(self.identity)
        (self.root / "assets" / f"{self.NAME}.br").write_bytes(self.brotli)
        (self.root / "assets" / f"{self.NAME}.gz").write_bytes(self.gzip)

    def probe(self, port: int, path: str, encoding: str):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            headers={"Accept-Encoding": encoding})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def assert_immutable(self, headers: dict) -> None:
        cache = headers.get("Cache-Control", "")
        self.assertIn("public", cache)
        self.assertIn("max-age=31536000", cache)
        self.assertIn("immutable", cache)

    def test_brotli_is_preferred_when_offered(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "br")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Encoding"), "br")
            self.assertEqual(body, self.brotli, "Caddy did not serve the .br sidecar")
            self.assert_immutable(headers)
            self.assertEqual(headers.get("X-Odile-Stub"), None,
                             "the asset reached the gateway instead of Caddy")
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_gzip_is_the_fallback_and_identity_is_raw(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "gzip")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Encoding"), "gzip")
            self.assertEqual(body, self.gzip)
            self.assert_immutable(headers)
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "identity")
            self.assertEqual(status, 200)
            self.assertNotIn("Content-Encoding", headers)
            self.assertEqual(body, self.identity)
            self.assert_immutable(headers)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_a_missing_asset_is_caddys_404_not_the_gateway(self) -> None:
        child, port, tmp, _ = start_caddy(self, site_root=self.root)
        try:
            status, headers, body = self.probe(port, "/assets/nope.js", "br")
            self.assertEqual(status, 404)
            self.assertEqual(body, b"")
            self.assertIsNone(headers.get("X-Odile-Stub"),
                              "a missing asset reached the gateway")
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()


class TenantCaddyfileShapeTests(unittest.TestCase):
    """ODL-989's follow-up: the tenant's own Caddyfile carries the /assets handler.

    A fresh tenant's /etc/caddy/Caddyfile is written by the signed release
    installer, not by the demo's block, so the handler is pinned on the
    installer's own rendered site block: Caddy's file server over the staged
    root, Brotli first with gzip fallback, immutable, before the catch-all.
    """

    def test_the_rendered_tenant_caddyfile_carries_the_assets_handler(self) -> None:
        block = tenant_rendered()
        handle = ("\thandle /assets/* {\n"
                  "\t\troot * /usr/local/lib/odile/webapp\n"
                  "\t\tfile_server {\n"
                  "\t\t\tprecompressed br gzip\n"
                  "\t\t}\n"
                  '\t\theader Cache-Control "public, max-age=31536000, immutable"\n'
                  "\t}")
        self.assertIn(handle, block,
                      "the tenant's Caddyfile lost the Caddy-first /assets/* route")
        self.assertEqual(block.count("handle /assets/*"), 1)
        self.assertLess(block.index("# END odile-mobile"),
                        block.index("handle /assets/*"),
                        "the /assets/* route sits after the /m span")
        self.assertLess(block.index("handle /assets/*"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"),
                        "the /assets/* route must sit before the Webapp catch-all")
        self.assertEqual(block.count("reverse_proxy"), 1,
                         "the /assets/* route adds a proxy the Python worker would answer")
        self.assertIn("handle {\n\t\treverse_proxy 127.0.0.1:9120", block)


@unittest.skipUnless(shutil.which("caddy"), "caddy is not installed")
class TenantCaddyServesAssetsTests(unittest.TestCase):
    """The rendered tenant block, run on the real Caddy, answers /assets/* itself.

    The block is the installer's own render for a scratch layout; only the site
    address, the gateway port and the assets root are rewritten to this test's
    temporary directory and its 401-marker stub gateway. That stub is the proof
    a missing asset never reaches the worker: a proxied request carries its
    ``X-Odile-Stub`` header, a Caddy answer does not.
    """

    NAME = "main-abc123.js"

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="odile-tenant-assets-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "assets").mkdir()
        self.identity = b"console.log('shell');\n" * 8
        self.brotli = b"\x8b\x02\x80\x10precompressed-brotli-bytes"
        self.gzip = b"\x1f\x8b\x08\x00gzip-bytes"
        (self.root / "assets" / self.NAME).write_bytes(self.identity)
        (self.root / "assets" / f"{self.NAME}.br").write_bytes(self.brotli)
        (self.root / "assets" / f"{self.NAME}.gz").write_bytes(self.gzip)

    def start(self, assets_root: Path):
        stub_port = free_port()
        stub = http.server.HTTPServer(("127.0.0.1", stub_port), _StubGateway)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        self.addCleanup(stub.shutdown)
        child: subprocess.Popen[bytes] | None = None
        for _ in range(5):
            port = free_port()
            config = (tenant_rendered()
                      .replace("odl-test.odile.fyi {", f"http://127.0.0.1:{port} {{", 1)
                      .replace(f"127.0.0.1:{TENANT_GATEWAY_PORT}",
                               f"127.0.0.1:{stub_port}")
                      .replace(f"root * {TENANT_ASSETS_ROOT}", f"root * {assets_root}"))
            tmp = tempfile.TemporaryDirectory()
            path = Path(tmp.name) / "Caddyfile"
            path.write_text(config, encoding="utf-8")
            child = subprocess.Popen(
                ["caddy", "run", "--config", str(path), "--adapter", "caddyfile"],
                cwd=tmp.name,
                env=dict(os.environ, XDG_CONFIG_HOME=tmp.name, XDG_DATA_HOME=tmp.name),
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            for _ in range(40):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        assert_checkout_root_gains_no_caddy(self)
                        return child, port, tmp, stub_port
                except OSError:
                    if child.poll() is not None:
                        break
                    time.sleep(0.1)
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()
        detail = child.stderr.read()[-2000:] if child and child.stderr else b""
        raise AssertionError(f"caddy did not start: {detail!r}")

    def probe(self, port: int, path: str, encoding: str = "br"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            headers={"Accept-Encoding": encoding})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def assert_immutable(self, headers: dict) -> None:
        cache = headers.get("Cache-Control", "")
        self.assertIn("public", cache)
        self.assertIn("max-age=31536000", cache)
        self.assertIn("immutable", cache)
        self.assertEqual(headers.get("Server"), "odile")

    def assert_the_stub_gateway_answers(self, port: int) -> None:
        """The 401 marker proves the gateway is alive, so a missing marker means Caddy."""
        status, headers, _body = self.probe(port, "/api/sessions", "identity")
        self.assertEqual(status, 401)
        self.assertEqual(headers.get("X-Odile-Stub"), "gateway")

    def test_brotli_is_preferred_with_the_immutable_header(self) -> None:
        child, port, tmp, _ = self.start(self.root)
        try:
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "br")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Encoding"), "br")
            self.assertEqual(body, self.brotli, "Caddy did not serve the .br sidecar")
            self.assert_immutable(headers)
            self.assertIsNone(headers.get("X-Odile-Stub"),
                              "the asset reached the gateway instead of Caddy")
            self.assert_the_stub_gateway_answers(port)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_gzip_is_the_fallback_and_identity_is_raw(self) -> None:
        child, port, tmp, _ = self.start(self.root)
        try:
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "gzip")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Encoding"), "gzip")
            self.assertEqual(body, self.gzip)
            self.assert_immutable(headers)
            self.assertIsNone(headers.get("X-Odile-Stub"))
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "identity")
            self.assertEqual(status, 200)
            self.assertNotIn("Content-Encoding", headers)
            self.assertEqual(body, self.identity)
            self.assert_immutable(headers)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_a_missing_asset_is_caddys_404_not_the_gateway(self) -> None:
        child, port, tmp, _ = self.start(self.root)
        try:
            status, headers, body = self.probe(port, "/assets/nope.js", "br")
            self.assertEqual(status, 404)
            self.assertEqual(body, b"")
            self.assertIsNone(headers.get("X-Odile-Stub"),
                              "a missing asset reached the gateway")
            self.assertEqual(headers.get("Server"), "odile")
            self.assert_the_stub_gateway_answers(port)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()

    def test_a_classic_install_with_no_staged_tree_answers_caddys_404(self) -> None:
        """No staged /usr/local/lib/odile/webapp: the worker never sees /assets/*."""
        child, port, tmp, _ = self.start(self.root / "no-such-tree")
        try:
            status, headers, body = self.probe(port, f"/assets/{self.NAME}", "br")
            self.assertEqual(status, 404, "an unstaged asset is Caddy's own 404")
            self.assertEqual(body, b"")
            self.assertIsNone(headers.get("X-Odile-Stub"),
                              "an unstaged asset reached the gateway")
            self.assertEqual(headers.get("Server"), "odile")
            self.assert_the_stub_gateway_answers(port)
        finally:
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
