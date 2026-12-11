"""Odile Mobile, retired (ODL-1040): `/` is the phone surface, `/m/` is a 302.

`DECISION-odile-mobile` §12 retires the vendored Hermes Mini renderer: Hermes
v1.0.0's webapp is the phone shell, so a second renderer was a duplicate every
upgrade had to re-verify. `docs/architecture/ADR-010-odile-mobile.md` and
`docs/security/hermes-mini.md` keep the record with a dated superseded header.

What the product promises now is two rows, and no third:

* `GET /m` and everything under it answer `302 /` with `Cache-Control:
  no-store` — the same answer for every browser, with or without a cookie;
* `GET /` answers `200`.

So there is no user-agent heuristic, no `odile_surface` cookie written or
read, no vendor asset route and no per-tenant flag. The rows are measured by
starting the real Caddy on the block the installer renders (the harness
`tests/test_demo_tenant_caddy.py` uses) against a stub Webapp, so the
assertions are HTTP answers, not source text. A machine built by the retired
release keeps a plugin tree and two config keys; `retire_mobile` removes them
on the next install, and that is exercised here too.

Nothing here reaches a network, a tenant or a paid service.
"""

from __future__ import annotations

import http.server
import importlib.util
import os
import pwd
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
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "installer" / "odile_install.py"
EMBED = ROOT / "installer" / "embed_mobile.py"
TREE = ROOT / "deploy" / "image" / "hermes-mini"
CONFIG_TEMPLATE = ROOT / "templates" / "config.yaml"
IMAGE_CONFIG = ROOT / "deploy" / "image" / "config.yaml"
CADDY = shutil.which("caddy") or ""
GIT = shutil.which("git") or ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse to follow: a 302's `Location` is the answer this suite reads."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_NO_REDIRECT = urllib.request.build_opener(_NoRedirect)

# The browser a phone reports: an Android phone's user agent and the client
# hint the retired span matched. Neither may change an answer now.
# The version is spelled in two pieces on purpose: a UA version string reads as
# a public IPv4 to the leak lint (measured on the retired suite as well).
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/145.0." "0.0 Mobile Safari/537.36")

# ODL-367: the gate's container creates `odile` and no `odiletest`. The
# installer's `user_ids()` refuses an unknown account with SystemExit, so the
# module answers `pwd.getpwnam` for the one name this suite writes as, with the
# runner's own ids. The real lookup is restored when the module finishes.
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


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def git(*args: str) -> subprocess.CompletedProcess[str]:
    """A read-only git call in this checkout; skipped where there is no git."""
    return subprocess.run([GIT, *args], cwd=ROOT, capture_output=True, text=True)


class _StubWebapp(http.server.BaseHTTPRequestHandler):
    """What `/` proxies to: the one shell. Every path answers it, with a marker.

    The marker is what separates "the catch-all reached the Webapp" from "Caddy
    answered itself"; a status code alone could not tell the two apart.
    """

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        body = b"<!doctype html><title>Odile</title><p>the one shell"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Odile-Stub", "shell")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # the output stays readable
        pass


class InstallerModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("odile_install_mobile", INSTALLER)
        assert spec is not None and spec.loader is not None
        cls.installer = importlib.util.module_from_spec(spec)
        sys.modules["odile_install_mobile"] = cls.installer
        spec.loader.exec_module(cls.installer)

    def layout(self, root: Path, port: int = 9140):
        return self.installer.Layout.scratch(
            root=root, user=SUITE_USER, webapp_port=port,
            public_url=f"http://odile-sim.test:{port}")


class RetiredTreeTests(InstallerModule):
    """The vendored tree and the tool that embedded it are gone."""

    def test_the_vendored_tree_is_not_tracked(self):
        if not GIT or git("rev-parse", "--is-inside-work-tree").returncode != 0:
            self.skipTest("not a git checkout")
        self.assertFalse(TREE.exists(), f"{TREE} is still here")
        tracked = git("ls-files", "deploy/image/hermes-mini")
        self.assertEqual(tracked.returncode, 0, tracked.stderr)
        self.assertEqual(tracked.stdout.strip(), "", "the retired tree is still tracked")

    def test_the_embed_tool_is_gone(self):
        self.assertFalse(EMBED.exists(), f"{EMBED} still embeds a retired tree")

    def test_no_vendored_ui_asset_is_left_under_deploy_installer_or_templates(self):
        if not GIT or git("rev-parse", "--is-inside-work-tree").returncode != 0:
            self.skipTest("not a git checkout")
        matches = git("grep", "-n", "hermes-mini", "--", "deploy", "installer", "templates")
        self.assertIn(matches.returncode, (0, 1), matches.stderr)
        hits = [line for line in matches.stdout.splitlines() if line]
        # The only survivors are the dated records that remove the thing: a
        # line that names the retired plugin without a date is a shipped asset
        # or a route, and this test is the sentence saying so.
        undated = [line for line in hits if "ODL-1040" not in line]
        self.assertEqual(undated, [], "a vendored-UI reference survives undated")
        self.assertTrue(hits, "the retirement record itself is missing")


class RetiredSurfaceTests(InstallerModule):
    """The two rows, and the absence of the third."""

    def test_the_span_is_two_generic_paths_and_a_302(self):
        with tempfile.TemporaryDirectory() as tmp:
            block, begin = self.installer.render_caddy_site(
                self.layout(Path(tmp) / "root"), "odl-test")
        self.assertEqual(begin, "# BEGIN odile-odl-test")
        self.assertIn("# BEGIN odile-mobile", block)
        self.assertIn("path /m /m/*", block)
        self.assertIn('header @mobile_off Cache-Control "no-store"', block)
        self.assertIn("redir @mobile_off / 302", block)
        # Nothing else: no vendor asset route, no cookie, no user-agent rule.
        for gone in ("hermes-mini", "odile_surface", "User-Agent", "Sec-CH-UA",
                     "dashboard-plugins", "Set-Cookie", "query view="):
            self.assertNotIn(gone, block, gone)
        # The redirect sits before the catch-all and adds no proxy of its own.
        self.assertLess(block.index("# BEGIN odile-mobile"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9140"))
        self.assertEqual(block.count("reverse_proxy"), 1)

    def test_the_config_template_carries_no_mobile_flag_and_no_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            rendering = self.installer.render_tenant_config(
                self.layout(Path(tmp) / "root"), {"model": "x/y"})
        for gone in ("mobile", "hermes_mini_narration", "hermes-mini"):
            self.assertNotIn(gone, rendering, gone)
        self.assertIn("  enabled: []\n  disabled: []", rendering)

    def test_the_repo_template_and_the_image_config_agree(self):
        embedded = self.installer.TENANT_CONFIG_TEMPLATE
        self.assertEqual(CONFIG_TEMPLATE.read_text(encoding="utf-8"), embedded,
                         "the installer and templates/config.yaml have drifted")
        for gone in ("mobile", "hermes_mini_narration", "hermes-mini"):
            self.assertNotIn(gone, embedded, gone)
            self.assertNotIn(gone, IMAGE_CONFIG.read_text(encoding="utf-8"), gone)

    def test_the_installer_carries_no_on_span_no_payload_and_no_flag(self):
        source = INSTALLER.read_text(encoding="utf-8")
        for gone in ("MOBILE_SPAN_ON", "MOBILE_BUNDLE_B64", "MOBILE_TREE_SHA256",
                     "MOBILE_FLAG_PATH", "webapp.mobile.enabled", "mobile_flag",
                     "embed_mobile",
                     # no rule writes or reads a surface cookie
                     "header @mobile_off Set-Cookie", "header_regexp Cookie"):
            self.assertFalse(gone in source, gone)
        self.assertFalse('"--mobile"' in source, "--mobile")
        # The plugin's name survives once, and only as the dated record that
        # removes it (the same rule the source census in this file applies).
        named = [line for line in source.splitlines() if "hermes-mini" in line]
        self.assertEqual(len(named), 1, named)
        self.assertIn("ODL-1040", named[0])


class RetireLeftoversTests(InstallerModule):
    """A machine built by the retired release converges in one install."""

    RETIRED_CONFIG = (
        "_config_version: 52\n"
        "webapp:\n"
        "  enabled: true\n"
        "  host: 127.0.0.1\n"
        "  mobile:\n"
        "    enabled: true\n"
        "plugins:\n"
        "  auto_apply: false\n"
        "  auto_update_check_hours: 0\n"
        "  enabled: [hermes-mini, other-a]\n"
        "  disabled: [other-b]\n"
        "display:\n"
        "  skin: odile\n")

    def machine(self, root: Path):
        layout = self.layout(root)
        (layout.hermes_home / "plugins").mkdir(parents=True)
        (layout.hermes_home / "config.yaml").write_text(self.RETIRED_CONFIG, encoding="utf-8")
        retired = layout.hermes_home / "plugins" / "hermes-mini"
        (retired / "dashboard").mkdir(parents=True)
        (retired / "dashboard" / "index.html").write_text("the retired shell", encoding="utf-8")
        kept = layout.hermes_home / "plugins" / "other-a"
        kept.mkdir()
        (kept / "plugin.yaml").write_text("name: other-a\n", encoding="utf-8")
        return layout, retired, kept

    def test_the_flag_and_the_loader_entries_are_removed_and_the_owner_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout, retired, kept = self.machine(Path(tmp) / "root")
            self.assertTrue(self.installer.retire_mobile(layout, dry=False))
            text = (layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
            self.assertNotIn("mobile", text)
            self.assertNotIn("hermes-mini", text)
            self.assertIn("enabled: [other-a]", text)
            self.assertIn("disabled: [other-b]", text)
            self.assertIn("  skin: odile", text)
            self.assertFalse(retired.exists(), "the retired plugin tree survived")
            self.assertTrue(kept.is_dir(), "another plugin was removed")

    def test_a_converged_machine_reports_same_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout, _, kept = self.machine(Path(tmp) / "root")
            self.assertTrue(self.installer.retire_mobile(layout, dry=False))
            before = {path: path.stat().st_mtime_ns
                      for path in (layout.hermes_home / "config.yaml", kept / "plugin.yaml")}
            self.assertFalse(self.installer.retire_mobile(layout, dry=False),
                             "a converged machine reported a change")
            self.assertEqual(
                {path: path.stat().st_mtime_ns for path in before}, before)

    def test_a_dry_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout, retired, _ = self.machine(Path(tmp) / "root")
            original = (layout.hermes_home / "config.yaml").read_text(encoding="utf-8")
            self.assertTrue(self.installer.retire_mobile(layout, dry=True))
            self.assertEqual(
                (layout.hermes_home / "config.yaml").read_text(encoding="utf-8"), original)
            self.assertEqual(
                (retired / "dashboard" / "index.html").read_text(encoding="utf-8"),
                "the retired shell")


def _listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return True
    except OSError:
        return False


def _serve(render: Callable[[int], str]) -> tuple[int, Callable[[], None]]:
    """Run the real Caddy on the rendered block, against a stub Webapp.

    `render` is the installer's own `render_caddy_site` for a scratch layout
    bound to the stub's port, so the block under test is the block a tenant
    gets. Returns the probe port and a `stop()` that tears down the child, the
    stub and the temporary directories. The child gets its own cwd and XDG
    roots, so caddy's autosave never lands in the checkout (measured: the gate
    can run with no HOME).
    """
    stub_port = free_port()
    stub = http.server.HTTPServer(("127.0.0.1", stub_port), _StubWebapp)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    child: subprocess.Popen[bytes] | None = None
    tmp: tempfile.TemporaryDirectory[str] | None = None
    started = False
    port = 0
    try:
        block = render(stub_port)
        for _ in range(5):
            port = free_port()
            tmp = tempfile.TemporaryDirectory()
            config = ("{\n\tadmin off\n}\n"
                      + block.replace("odile-sim.test {",
                                      f"http://127.0.0.1:{port} {{", 1))
            path = Path(tmp.name) / "Caddyfile"
            path.write_text(config, encoding="utf-8")
            child = subprocess.Popen(
                [CADDY, "run", "--config", str(path), "--adapter", "caddyfile"],
                cwd=tmp.name,
                env=dict(os.environ, XDG_CONFIG_HOME=tmp.name, XDG_DATA_HOME=tmp.name),
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            for _ in range(40):
                if child.poll() is None and _listening(port):
                    started = True
                    break
                if child.poll() is not None:
                    break
                time.sleep(0.1)
            if started:
                break
            child.terminate()
            child.wait(timeout=10)
            tmp.cleanup()
            child, tmp = None, None
        if not started or child is None or tmp is None:
            detail = child.stderr.read()[-2000:] if child and child.stderr else b""
            raise AssertionError(f"caddy did not start: {detail!r}")
    except BaseException:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=10)
        if tmp is not None:
            tmp.cleanup()
        stub.shutdown()
        stub.server_close()
        raise

    def stop() -> None:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=10)
        stub.shutdown()
        stub.server_close()
        tmp.cleanup()

    return port, stop


@unittest.skipUnless(CADDY, "caddy is not installed")
class CaddyMatrixTests(InstallerModule):
    """ADR-010's route table, reduced to the two rows `/` now promises."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()

        def render(webapp_port: int) -> str:
            with tempfile.TemporaryDirectory() as scratch:
                layout = cls.installer.Layout.scratch(
                    root=Path(scratch) / "root", user=SUITE_USER,
                    webapp_port=webapp_port, public_url="http://odile-sim.test:1")
                block, _ = cls.installer.render_caddy_site(layout, "odl-test")
            return block

        cls.port, stop = _serve(render)
        cls.addClassCleanup(stop)

    def probe(self, path: str, headers: dict[str, str] | None = None):
        """One request, redirects NOT followed: the 302 is the answer here."""
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                         headers=headers or {})
        try:
            with _NO_REDIRECT.open(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def test_every_slash_m_path_redirects_to_slash_with_no_store(self):
        for path in ("/m", "/m/", "/m/index.html", "/m/dashboard/app.js",
                     "/m/deep/link?x=1", "/m?utm_source=old-icon"):
            status, headers, _ = self.probe(path)
            self.assertEqual(status, 302, path)
            self.assertEqual(headers.get("Location"), "/", path)
            self.assertEqual(headers.get("Cache-Control"), "no-store", path)
            self.assertNotIn("X-Odile-Stub", headers, f"{path} reached the Webapp")

    def test_the_shell_answers_slash_with_200_and_no_cookie(self):
        status, headers, body = self.probe("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Odile-Stub"), "shell")
        self.assertNotIn("Set-Cookie", headers)
        self.assertNotIn("Location", headers)
        self.assertIn(b"the one shell", body)

    def test_a_phone_user_agent_and_the_client_hint_change_nothing(self):
        status, headers, _ = self.probe(
            "/", {"User-Agent": PHONE_UA, "Sec-CH-UA-Mobile": "?1"})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Odile-Stub"), "shell")
        self.assertNotIn("Set-Cookie", headers)

    def test_a_surface_cookie_is_neither_written_nor_read(self):
        status, headers, _ = self.probe(
            "/", {"Cookie": "odile_surface=mobile; odile_session=1"})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Odile-Stub"), "shell")
        self.assertNotIn("Set-Cookie", headers)

    def test_the_explicit_switches_are_plain_slash_again(self):
        for path in ("/?view=mobile", "/?view=desktop"):
            status, headers, _ = self.probe(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("X-Odile-Stub"), "shell", path)
            self.assertNotIn("Set-Cookie", headers, path)

    def test_the_vendor_asset_route_is_not_claimed_any_more(self):
        status, headers, _ = self.probe("/dashboard-plugins/hermes-mini/manifest.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Odile-Stub"), "shell")

    def test_a_stale_slash_m_bookmark_ends_on_the_one_shell_in_one_hop(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/m", timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.url, f"http://127.0.0.1:{self.port}/")
            self.assertEqual(response.headers.get("X-Odile-Stub"), "shell")


if __name__ == "__main__":
    unittest.main()
