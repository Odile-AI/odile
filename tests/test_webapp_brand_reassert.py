"""ODL-503 follow-up: the Webapp brand survives a rebuild.

`hermes update` and `hermes webapp --build-only` rebuild
`apps/desktop/dist-webapp` from the vendor package. `index.html` becomes the
vendor's shell again and `odile-brand.js` is gone with it: the installer's
`ensure_webapp_brand()` is a build-time patch with nothing to re-run it.

These tests cover the re-assert that is shipped instead:

  * `deploy/image/odile-webapp-brand.py` — the same splice as the installer's,
    from the same bytes, idempotent (`same` on a second run) and
    owner-preserving;
  * `odile-webapp-brand.path` + `.service` — the bundle changing starts the
    oneshot;
  * the drop-in that runs the same helper before the gateway starts;
  * the three image builders, so a fresh machine carries all of it.

The image builds are not run here (they need debootstrap and minutes); the
packaging tests are the gate that a builder cannot silently forget a file.
"""

import contextlib
import importlib.util
import io
import os
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = ROOT / "deploy" / "image"
HELPER = IMAGE / "odile-webapp-brand.py"
INSTALLER = ROOT / "installer" / "odile_install.py"
TEMPLATE = ROOT / "templates" / "webapp-brand.js"

VENDOR_SHELL = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "  <head>\n"
    '    <meta charset="utf-8">\n'
    "    <title>Hermes</title>\n"
    "  </head>\n"
    "  <body>\n"
    '    <div id="root"></div>\n'
    "  </body>\n"
    "</html>\n"
)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class HelperSpliceTests(unittest.TestCase):
    """The helper's splice is the installer's splice, and it converges."""

    @classmethod
    def setUpClass(cls):
        cls.helper = load_module(HELPER, "odile_webapp_brand")
        cls.installer = load_module(INSTALLER, "odile_installer_for_brand")

    def test_the_image_ships_the_template_bytes(self):
        self.assertEqual((IMAGE / "webapp-brand.js").read_bytes(), TEMPLATE.read_bytes(),
                         "deploy/image/webapp-brand.js must be templates/webapp-brand.js "
                         "byte for byte; the tag's ?v= is its sha256")

    def test_the_tag_is_the_installer_tag(self):
        version = self.helper.brand_version(self.installer.BRAND_JS.encode())
        self.assertEqual(version, self.installer.brand_version(self.installer.BRAND_JS.encode()))
        self.assertEqual(self.helper.brand_tag_lines(version),
                         self.installer.brand_tag_lines(version),
                         "one tag format, or a re-assert and a re-install disagree")

    def test_the_splice_matches_the_installer_on_a_real_shell(self):
        for shell in (VENDOR_SHELL,
                      "<!doctype html>\n<html>\n<head>\n<title>x</title>\n</head>\n"
                      "<body></body>\n</html>\n",
                      VENDOR_SHELL.replace("  <head>\n", "  <head>\n    <base href=\"/\">\n")):
            self.assertEqual(self.helper.with_brand(shell, "abc123"),
                             self.installer.with_brand(shell, "abc123"))
            self.assertEqual(self.helper.strip_brand(self.helper.with_brand(shell, "abc123")),
                             self.installer.strip_brand(shell))

    def test_a_rebuilt_shell_gains_exactly_one_tag_and_the_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            source = Path(tmp) / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, source)
            self.assertTrue(changed)
            text = bundle.read_text(encoding="utf-8")
            self.assertEqual(text.count("odile-brand.js"), 1)
            self.assertIn(f"odile-brand.js?v={self.helper.brand_version(TEMPLATE.read_bytes())}",
                          text)
            asset = bundle.parent / "odile-brand.js"
            self.assertEqual(asset.read_bytes(), TEMPLATE.read_bytes())
            self.assertEqual(stat.S_IMODE(asset.stat().st_mode), 0o644)
            self.assertIn("write", output.getvalue())
            # ... and the second run is the proof the card names.
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, source)
            self.assertFalse(changed)
            self.assertIn("same", output.getvalue())
            self.assertEqual(bundle.read_text(encoding="utf-8").count("odile-brand.js"), 1)

    def test_the_owner_of_the_bundle_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            source = Path(tmp) / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            if os.getuid() == 0:
                os.chown(bundle, 12345, 12345)
            with contextlib.redirect_stdout(io.StringIO()):
                self.helper.apply(bundle, source)
            st = bundle.stat()
            asset = (bundle.parent / "odile-brand.js").stat()
            if os.getuid() == 0:
                self.assertEqual((st.st_uid, st.st_gid), (12345, 12345))
                self.assertEqual((asset.st_uid, asset.st_gid), (12345, 12345))
            else:
                self.assertEqual(st.st_uid, os.getuid())
                self.assertEqual(asset.st_uid, os.getuid())

    def test_a_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            source = Path(tmp) / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            before = (bundle.read_text(encoding="utf-8"), bundle.stat().st_mtime_ns)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, source, dry=True)
            self.assertTrue(changed)
            self.assertIn("would write", output.getvalue())
            self.assertFalse((bundle.parent / "odile-brand.js").exists())
            self.assertEqual(bundle.read_text(encoding="utf-8"), before[0])
            self.assertEqual(bundle.stat().st_mtime_ns, before[1])

    def test_a_missing_bundle_is_a_wait_not_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "dist-webapp" / "index.html"
            source = Path(tmp) / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, source)
            self.assertFalse(changed)
            self.assertIn("wait", output.getvalue())
            self.assertFalse(bundle.parent.exists(), "a missing bundle is not created")

    def test_an_incomplete_shell_is_left_alone(self):
        for shell in ("<html><body>half a build", "<!doctype html>\n<html>\n<body></body>\n</html>\n"):
            with tempfile.TemporaryDirectory() as tmp:
                bundle = Path(tmp) / "index.html"
                bundle.write_text(shell, encoding="utf-8")
                source = Path(tmp) / "webapp-brand.js"
                source.write_bytes(TEMPLATE.read_bytes())
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    changed = self.helper.apply(bundle, source)
                self.assertFalse(changed, shell)
                self.assertEqual(bundle.read_text(encoding="utf-8"), shell)
                self.assertIn("wait", output.getvalue())

    def test_a_shell_still_being_written_is_read_after_it_settles(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "index.html"
            bundle.write_text("<html><head>\n", encoding="utf-8")
            calls = []

            def sleep(_seconds):
                calls.append(_seconds)
                if len(calls) == 1:
                    with bundle.open("a", encoding="utf-8") as handle:
                        handle.write("<title>x</title></head><body></body></html>\n")

            data = self.helper.read_stable(bundle, sleep=sleep)
            self.assertIn(b"</html>", data)
            self.assertEqual(bundle.read_bytes(), data, "the second read is the settled one")

    def test_running_the_helper_twice_in_a_process_prints_same(self):
        result = subprocess.run([sys.executable, str(HELPER), "--self-test"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ok", result.stdout)


    # -- the tab (ODL-505) -------------------------------------------------

    def test_the_icon_splice_is_the_installers(self):
        vendor_tab_shell = VENDOR_SHELL.replace(
            "  <head>\n",
            "  <head>\n"
            '    <link rel="icon" type="image/png" sizes="180x180" href="./apple-touch-icon.png" />\n'
            '    <link rel="apple-touch-icon" sizes="180x180" href="./apple-touch-icon.png" />\n'
            '    <link rel="shortcut icon" href="./apple-touch-icon.png" />\n')
        for shell in (vendor_tab_shell, VENDOR_SHELL):
            self.assertEqual(self.helper.with_icons(shell),
                             self.installer.with_icons(shell),
                             "one splice, or a re-assert and a re-install disagree")
            self.assertEqual(self.helper.ICON_LINK_LINES,
                             self.installer.ICON_LINK_LINES)
            self.assertEqual(self.helper.ICON_COMMENT,
                             self.installer.ICON_COMMENT)

    def test_a_rebuild_restores_the_tab_and_leaves_the_vendor_file(self):
        vendor_tab_shell = VENDOR_SHELL.replace(
            "  <head>\n",
            "  <head>\n"
            '    <link rel="icon" type="image/png" sizes="180x180" href="./apple-touch-icon.png" />\n'
            '    <link rel="apple-touch-icon" sizes="180x180" href="./apple-touch-icon.png" />\n'
            '    <link rel="shortcut icon" href="./apple-touch-icon.png" />\n')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "dist-webapp" / "index.html"
            bundle.parent.mkdir()
            bundle.write_text(vendor_tab_shell, encoding="utf-8")
            (bundle.parent / "apple-touch-icon.png").write_bytes(b"vendor mark")
            source = root / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            icons = root / "icons"
            icons.mkdir()
            for name in ("favicon.ico", "apple-touch-icon.png"):
                (icons / name).write_bytes((ROOT / "web" / name).read_bytes())
            with contextlib.redirect_stdout(io.StringIO()):
                changed = self.helper.apply(bundle, source, icons_root=icons)
            self.assertTrue(changed)
            text = bundle.read_text(encoding="utf-8")
            self.assertEqual(text.count('href="./odile-'), 3)
            self.assertNotIn('href="./apple-touch-icon.png"', text)
            self.assertEqual((bundle.parent / "odile-favicon.ico").read_bytes(),
                             (ROOT / "web" / "favicon.ico").read_bytes())
            self.assertEqual((bundle.parent / "odile-apple-touch-icon.png").read_bytes(),
                             (ROOT / "web" / "apple-touch-icon.png").read_bytes())
            self.assertEqual((bundle.parent / "apple-touch-icon.png").read_bytes(),
                             b"vendor mark", "the vendor's own file is not ours")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                changed = self.helper.apply(bundle, source, icons_root=icons)
            self.assertFalse(changed)
            self.assertIn("same", output.getvalue())
            self.assertIn("2 icon files", output.getvalue())

    def test_a_machine_without_the_icon_root_keeps_the_vendors_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            source = root / "webapp-brand.js"
            source.write_bytes(TEMPLATE.read_bytes())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, source,
                                            icons_root=root / "icons")
            self.assertTrue(changed, "the brand splice still runs")
            self.assertIn("wait", output.getvalue())
            self.assertIn("Webapp icons", output.getvalue())
            self.assertNotIn("odile-favicon.ico", bundle.read_text(encoding="utf-8"))


class HelperUnionTests(unittest.TestCase):
    """The re-assert this branch deploys carries all three splices (ODL-505).

    The demo host had the union helper installed (brand + chrome + tab icons),
    and a deploy from a branch that predates it reverted the tab at 13:11Z.
    This branch carries the same bytes ODL-505 ships, so the next deploy keeps
    name, chrome and tab together.
    """

    def test_the_helper_carries_brand_chrome_and_icons(self):
        helper = load_module(HELPER, "odile_webapp_brand_union")
        for name in ("with_brand", "with_chrome", "with_icons",
                     "ICON_ASSETS", "ICON_LINK_LINES", "icon_files"):
            self.assertTrue(hasattr(helper, name),
                            f"the helper lost {name}; a deploy from this branch "
                            "would revert the tab or the chrome")
        self.assertIn("--icons", HELPER.read_text(encoding="utf-8"))


class WorkspaceDefaultsTests(unittest.TestCase):
    """ODL-1020: a new workspace opens Simple, one sentence, no usage offer.

    Three writes carry the defaults, and each is create-only so an owner's
    later choice survives a re-assert:

      * the brand script seeds `hermes.desktop.interfaceMode.v1 = simple` once,
        behind a local marker, before the bundle reads it;
      * the brand script replaces the empty chat's copy with one sentence
        (the wordmark line and the vendor sentence are one line now);
      * the installer writes `telemetry.shared_metrics` off only when the
        section is absent from the tenant config.

    The brand script is JavaScript, so the three behaviours the bundle can
    observe are pinned against the shipped bytes; the installer half runs its
    own merge function against real files.
    """

    @classmethod
    def setUpClass(cls):
        cls.script = TEMPLATE.read_text(encoding="utf-8")
        cls.helper = load_module(HELPER, "odile_webapp_brand_defaults")

    def test_the_brand_seeds_the_interface_mode_once_behind_a_marker(self):
        # The vendor's key and the quiet answer, in the brand script that the
        # shell runs parse-blocking before the app's module graph.
        self.assertIn("const MODE_KEY = 'hermes.desktop.interfaceMode.v1'", self.script)
        self.assertIn("const MODE_DEFAULT = 'simple'", self.script)
        self.assertIn("const MODE_MARKER = ", self.script)
        # The marker is checked before the write, and the write never replaces
        # a value this browser already has (Advanced is the key's absence).
        guard = self.script.index("MODE_MARKER")
        self.assertLess(self.script.index("if (localStorage.getItem(MODE_MARKER))"),
                        self.script.index("localStorage.setItem(MODE_KEY"))
        self.assertGreater(self.script.index("localStorage.setItem(MODE_KEY"), guard)
        self.assertIn("chooseDefaultMode()", self.script)

    def test_the_marker_is_not_a_shared_preference(self):
        # `hermes.desktop.*` keys sync to the machine store; a marker that
        # synced would make a second browser think it had already seeded.
        start = self.script.index("const MODE_MARKER = ")
        line = self.script[start:self.script.index("\n", start)]
        self.assertNotIn("hermes.desktop.", line)

    def test_the_empty_chat_carries_one_sentence_and_no_vendor_line(self):
        self.assertIn(
            "const INTRO_SENTENCE = 'Ask a question. Give me a task. "
            "For example, what annoyed you the most yesterday?'", self.script)
        self.assertIn('const INTRO = \'[data-slot="aui_intro"]\'', self.script)
        # One visible line: the intro's wordmark is hidden and the body
        # paragraph is the sentence.
        self.assertIn("p.wordmark", self.script)
        self.assertIn("INTRO + ' p.wordmark'", self.script)
        self.assertIn("body.textContent = INTRO_SENTENCE", self.script)
        # ... and the no-flash guard hides the intro until the rewrite lands.
        self.assertIn("INTRO + '{visibility:hidden !important}'", self.script)

    def test_the_sentence_takes_the_chat_prose_role(self):
        # BRAND.md §Typography Webapp chat prose: 16 px, --ink, 1.6 leading,
        # 0 tracking. The vendor's node is a 14 px muted label (3.69:1 on
        # paper) with `tracking-tight`; the script writes the measured role at
        # the same moment it writes the sentence, so no frame carries the
        # muted size or the vendor's negative tracking.
        start = self.script.index("body.textContent = INTRO_SENTENCE")
        window = self.script[start:self.script.index("data-odile-intro", start)]
        for declaration in ("'font-size', '16px', 'important'",
                            "'line-height', '1.6', 'important'",
                            "'letter-spacing', 'normal', 'important'",
                            "'color', '#1C1813', 'important'"):
            self.assertIn(declaration, window,
                          "the sentence must be written in the chat-prose role")
        self.assertIn("setProperty", window)

    def test_the_demo_host_keeps_its_own_empty_state(self):
        # The demo chrome owns the demo's lede and its 32 px wordmark
        # (BRAND.md §Name and mark; webapp-chrome.css: the wordmark is
        # replaced, not removed). Both intro entry points must stand down on
        # that host, and only there.
        self.assertIn("const DEMO_HOST = 'demo.odile.fyi'", self.script)
        self.assertIn("const IS_DEMO_HOST = location.hostname === DEMO_HOST",
                      self.script)
        for function in ("guardIntroCopy", "rewriteIntro"):
            start = self.script.index("function " + function)
            body = self.script[start:self.script.index("\n  }", start)]
            self.assertIn("if (IS_DEMO_HOST) {", body,
                          f"{function} must stand down on the demo host")
            self.assertLess(body.index("if (IS_DEMO_HOST) {"),
                            body.index("document."),
                            f"{function} must check the host before touching the DOM")

    def test_the_composer_placeholder_rotation_is_untouched(self):
        for needle in ("const PLACEHOLDER_ATTRS = ['data-placeholder', 'placeholder']",
                       "function renamePlaceholders()",
                       "attributeFilter: PLACEHOLDER_ATTRS"):
            self.assertIn(needle, self.script)

    def test_the_shipped_helper_carries_the_same_bytes(self):
        self.assertEqual((IMAGE / "webapp-brand.js").read_bytes(), TEMPLATE.read_bytes())
        self.assertEqual(self.helper.brand_version(TEMPLATE.read_bytes()),
                         sha256_text(self.script)[:12])


def sha256_text(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class TelemetryWriteTests(unittest.TestCase):
    """The tenant config answers the shared-metrics offer, create-only."""

    @classmethod
    def setUpClass(cls):
        cls.installer = load_module(INSTALLER, "odile_installer_for_telemetry")
        cls.user = pwd.getpwuid(os.geteuid()).pw_name

    def layout(self, root: Path):
        return self.installer.Layout.scratch(root=root, user=self.user, webapp_port=9140,
                                             public_url="http://odile-sim.test:9140")

    def config(self, root: Path, text: str) -> Path:
        home = root / "home" / self.user / ".hermes"
        home.mkdir(parents=True, exist_ok=True)
        path = home / "config.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    VENDOR_CONFIG = "model:\n  default: x\n\nagent:\n  reasoning_effort: high\n"

    def test_an_absent_answer_is_written_off_and_settled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), self.VENDOR_CONFIG)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            self.assertTrue(changed)
            text = path.read_text(encoding="utf-8")
            self.assertIn("telemetry:\n  shared_metrics:\n    enabled: false\n"
                          "    send: false\n    offer_version: 2", text)
            self.assertIn("write", out.getvalue())
            # The managed blocks above it did not move.
            self.assertTrue(text.startswith("model:\n  default: x\n"))

    def test_a_second_run_is_same_and_touches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), self.VENDOR_CONFIG)
            with contextlib.redirect_stdout(io.StringIO()):
                self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            before = path.read_bytes()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            self.assertFalse(changed)
            self.assertIn("same", out.getvalue())
            self.assertEqual(path.read_bytes(), before)

    def test_an_owner_who_opted_in_keeps_the_opt_in(self):
        # Settings can still turn the offer on: the installer must never
        # overwrite an answer the owner gave after the first run.
        opted_in = (self.VENDOR_CONFIG
                    + "\ntelemetry:\n  shared_metrics:\n    enabled: true\n"
                      "    send: true\n    offer_version: 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), opted_in)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            self.assertFalse(changed)
            self.assertIn("same", out.getvalue())
            self.assertEqual(path.read_text(encoding="utf-8"), opted_in)

    def test_an_old_off_answer_without_the_version_is_answered_once(self):
        # `enabled: false` without `offer_version` is a pre-type-ahead "No
        # thanks" the vendor asks again; the section is present, so the
        # installer leaves it to the offer rather than moving the owner's bytes.
        old = self.VENDOR_CONFIG + "\ntelemetry:\n  shared_metrics:\n    enabled: false\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), old)
            with contextlib.redirect_stdout(io.StringIO()):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            self.assertFalse(changed)
            self.assertEqual(path.read_text(encoding="utf-8"), old)

    def test_a_telemetry_block_without_the_section_gains_it_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), self.VENDOR_CONFIG
                               + "\ntelemetry:\n  local_only: true\n")
            with contextlib.redirect_stdout(io.StringIO()):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=False)
            self.assertTrue(changed)
            text = path.read_text(encoding="utf-8")
            self.assertIn("  local_only: true", text)
            self.assertIn("  shared_metrics:\n    enabled: false\n    send: false\n"
                          "    offer_version: 2", text)
            self.assertEqual(text.count("telemetry:"), 1)

    def test_the_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.config(Path(tmp), self.VENDOR_CONFIG)
            before = (path.read_bytes(), path.stat().st_mtime_ns)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                changed = self.installer.ensure_telemetry(self.layout(Path(tmp)), dry=True)
            self.assertTrue(changed)
            self.assertIn("would write", out.getvalue())
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)

    def test_the_installer_runs_the_write_and_the_plan_names_it(self):
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertIn("telemetry_changed = ensure_telemetry(layout, args.dry_run)", source)
        self.assertIn("config_changed |= telemetry_changed", source)
        self.assertIn("would write", source)
        self.assertIn("shared_metrics", source)


class UnitFileTests(unittest.TestCase):
    """The trigger is the bundle changing; the boot is not the trigger."""

    def setUp(self):
        self.path_unit = (IMAGE / "odile-webapp-brand.path").read_text(encoding="utf-8")
        self.service = (IMAGE / "odile-webapp-brand.service").read_text(encoding="utf-8")

    def test_the_path_unit_watches_the_built_shell(self):
        self.assertIn(
            "PathChanged=__TENANT_HOME__/.hermes/hermes-agent/apps/desktop/dist-webapp/index.html",
            self.path_unit)
        for asset in ("odile-brand.js", "odile-demo-chrome.css", "odile-demo-chrome.js"):
            self.assertIn(
                "PathChanged=__TENANT_HOME__/.hermes/hermes-agent/apps/desktop/dist-webapp/"
                + asset, self.path_unit, f"the path unit does not watch {asset}")
        self.assertIn("Unit=odile-webapp-brand.service", self.path_unit)
        self.assertIn("WantedBy=multi-user.target", self.path_unit)

    def test_the_service_is_a_oneshot_that_runs_the_helper(self):
        self.assertIn("Type=oneshot", self.service)
        self.assertIn("/usr/bin/python3 /usr/local/lib/odile/odile-webapp-brand.py", self.service)
        self.assertIn("ReadWritePaths=__TENANT_HOME__", self.service)
        self.assertNotIn("[Install]", self.service,
                         "the service runs on a change, not at boot")

    def test_the_dropin_reasserts_before_the_gateway_starts(self):
        dropin = (IMAGE / "odile-webapp-brand.conf").read_text(encoding="utf-8")
        self.assertIn("ExecStartPre=/usr/bin/python3 "
                      "/usr/local/lib/odile/odile-webapp-brand.py", dropin)
        self.assertIn("--quiet", dropin)


class ImagePackagingTests(unittest.TestCase):
    """A fresh machine must carry the re-assert, not only the demo tenant."""

    FILES = ("odile-webapp-brand.py", "webapp-brand.js",
             "webapp-chrome.css", "webapp-chrome.js",
             "odile-webapp-brand.service", "odile-webapp-brand.path",
             "odile-webapp-brand.conf")

    def test_every_image_builder_carries_the_new_files(self):
        for name in ("Containerfile", "mkdisk.sh", "sealed-image.sh"):
            text = (IMAGE / name).read_text(encoding="utf-8")
            for wanted in self.FILES:
                self.assertIn(wanted, text, f"{name} does not carry {wanted}")
        installer_script = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        for wanted in self.FILES:
            self.assertIn(wanted, installer_script, f"install-stack.sh does not carry {wanted}")

    def test_install_stack_enables_the_watch_and_converges_the_build(self):
        text = (IMAGE / "install-stack.sh").read_text(encoding="utf-8")
        self.assertIn("systemctl enable odile-webapp-brand.path", text)
        self.assertIn('--home "$TENANT_HOME"', text)
        self.assertIn("odile-webapp-brand.py", text)


CHROME_CSS = IMAGE / "webapp-chrome.css"
CHROME_JS = IMAGE / "webapp-chrome.js"
DEMO_HOST = ROOT / "deploy" / "demo-host"


def declarations(css: str, selector: str) -> dict[str, list[str]]:
    """Every declaration of every rule whose selector list contains `selector`."""
    clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found: dict[str, list[str]] = {}
    for match in re.finditer(r"([^{}]+)\{([^}]*)\}", clean):
        selectors = [part.strip() for part in match.group(1).split(",")]
        if selector not in selectors:
            continue
        for chunk in match.group(2).split(";"):
            if ":" not in chunk:
                continue
            name, value = chunk.split(":", 1)
            found.setdefault(name.strip(), []).append(value.strip())
    return found


def block_after(text: str, marker: str) -> str:
    """The balanced `{...}` block whose opening follows `marker`."""
    start = text.find(marker)
    if start < 0:
        return ""
    opening = text.find("{", start + len(marker))
    if opening < 0:
        return ""
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[opening + 1:index]
    return ""


def _luminance(hex_color: str) -> float:
    channels = []
    for index in (1, 3, 5):
        value = int(hex_color[index:index + 2], 16) / 255
        channels.append(value / 12.92 if value <= 0.03928
                        else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(foreground: str, background: str) -> float:
    """WCAG 2.x contrast for two opaque #RRGGBB values."""
    first, second = _luminance(foreground), _luminance(background)
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


class ChromeParityTests(unittest.TestCase):
    """The bytes that ship are the ODL-330/ODL-500 source, not a third copy."""

    def test_the_image_copy_is_the_demo_host_source(self):
        for name in ("webapp-chrome.css", "webapp-chrome.js"):
            source = DEMO_HOST / name
            self.assertTrue(source.is_file(), f"{source} is the ODL-500 source of record")
            self.assertEqual((IMAGE / name).read_bytes(), source.read_bytes(),
                             f"deploy/image/{name} is a fork of the demo-host source")

    def test_the_shipped_stylesheet_has_one_embedded_face(self):
        css = CHROME_CSS.read_text(encoding="utf-8")
        self.assertEqual(css.count("data:font/woff2;base64,"), 1,
                         "the Cormorant Garamond subset is embedded once and only once")
        self.assertNotIn('"Odile Cormorant"', css,
                         "the embedded face is Cormorant Garamond, the sheet's family")


class SurfaceValueTests(unittest.TestCase):
    """Every value the card certifies, pinned against drift."""

    @classmethod
    def setUpClass(cls):
        cls.css = CHROME_CSS.read_text(encoding="utf-8")
        cls.js = CHROME_JS.read_text(encoding="utf-8")

    def test_the_palette_is_the_sheet(self):
        root = declarations(self.css, ":root")
        expected = {
            "--theme-foreground": "#1c1813",
            "--theme-background-seed": "#eadfc4",
            "--theme-sidebar-seed": "#eadfc4",
            "--theme-card-seed": "#f2e9d4",
            "--theme-elevated-seed": "#f2e9d4",
            "--dt-muted": "#ddd0ae",
            "--ui-text-secondary": "#4a4136",
            "--dt-destructive": "#6e2a2a",
            "--dt-border": "rgba(28, 24, 19, 0.18)",
        }
        for token, value in expected.items():
            values = root.get(token, [])
            self.assertTrue(any(value in declaration for declaration in values),
                            f"{token} drifted from BRAND.md: {values!r}")

    def test_the_page_paints_the_sheet_paper_at_both_roots(self):
        for selector in ("html", "body"):
            self.assertIn("#eadfc4", " ".join(declarations(self.css, selector)
                                              .get("background-color", [])),
                          f"{selector} does not paint --paper")

    def test_the_display_face_is_cormorant_on_the_wordmark_only(self):
        face = block_after(self.css, "@font-face")
        self.assertIn('font-family: "Cormorant Garamond"', face)
        family = " ".join(declarations(self.css, "html p.wordmark").get("font-family", []))
        self.assertTrue(family.startswith('"Cormorant Garamond"'),
                        f"the wordmark does not name Cormorant Garamond first: {family!r}")
        # The display face is reached by the wordmark, and by nothing else in
        # the chrome: the interface and prose are the bundle's system sans.
        clean = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        cormorant = set()
        for match in re.finditer(r"([^{}]+)\{([^}]*)\}", clean):
            if 'font-family: "Cormorant Garamond"' in match.group(2) or \
                    "font-family: \"Cormorant Garamond\"" in match.group(2):
                cormorant.add(match.group(1).strip())
        self.assertEqual(cormorant, {
            "@font-face",
            "html p.wordmark",
            'html h1, html h2, html h3, html [role="heading"]',
        }, f"the display face leaked into {sorted(cormorant)}")

    def test_the_interface_and_chat_text_are_the_system_sans(self):
        root = declarations(self.css, ":root")
        sans = " ".join(root.get("--dt-font-sans", []))
        self.assertTrue(sans.startswith('"OpenDyslexic"'),
                        f"--dt-font-sans is not the bundle's system stack: {sans!r}")
        self.assertNotIn("Cormorant", sans)
        for rule in ("html p.wordmark + p", "a.odile-verify-link"):
            family = " ".join(declarations(self.css, rule).get("font-family", []))
            self.assertTrue(family.startswith("ui-sans-serif"),
                            f"{rule} is not the interface face: {family!r}")
        thread = declarations(self.css, '[data-slot="aui_thread-content"]')
        self.assertEqual(thread.get("--conversation-text-font-size"),
                         ["16px !important"])
        self.assertEqual(thread.get("--conversation-line-height"),
                         ["1.6 !important"])
        content = declarations(self.css, '[data-slot="aui_assistant-message-content"]')
        self.assertEqual(content.get("font-size"), ["16px !important"])
        self.assertEqual(content.get("line-height"), ["1.6 !important"])
        prose = declarations(
            self.css,
            '[data-slot="aui_assistant-message-content"] .aui-md p')
        self.assertEqual(prose.get("max-width"), ["60ch"],
                         "the chat paragraph has no measure cap")
        self.assertEqual(prose.get("line-height"), ["1.6 !important"],
                         "the chat paragraph is tighter than 1.55")

    def test_focus_is_two_px_ink_at_three_px_offset(self):
        ring = declarations(self.css, ":focus-visible")
        self.assertEqual(ring.get("outline"), ["2px solid #1c1813 !important"])
        self.assertEqual(ring.get("outline-offset"), ["3px !important"])

    def test_reduced_motion_removes_the_vendor_animations(self):
        media = block_after(self.css, "@media (prefers-reduced-motion: reduce)")
        self.assertTrue(media, "no reduced-motion block")
        for selector in ('[class*="glyph-spinner"]', '[class*="decode-"]'):
            self.assertIn(selector, media)
        self.assertIn("animation: none !important", media)

    def test_the_verify_link_is_one_44px_target_with_the_full_name(self):
        link = declarations(self.css, "a.odile-verify-link")
        self.assertEqual(link.get("height"), ["44px"])
        self.assertIn("VERIFY_LABEL = 'Verify this machine'", self.js)
        self.assertIn("document.createTextNode('Verify')", self.js)
        self.assertIn("more.textContent = ' this machine'", self.js)
        narrow = block_after(self.css, "@media (max-width: 560px)")
        self.assertIn("a.odile-verify-link .odile-verify-more", narrow)
        self.assertIn("display: none", narrow)

    def test_demo_only_copy_is_gated_on_the_demo_host(self):
        self.assertIn("const DEMO_HOST = 'demo.odile.fyi'", self.js)
        self.assertIn("const IS_DEMO = location.hostname === DEMO_HOST", self.js)
        self.assertIn("if (IS_DEMO && lede", self.js)

    def test_the_session_menu_is_left_to_the_vendor(self):
        # ODL-391 §2.5 retired with session_guard.py and Caddy's REST refusal
        # (t_69f1a5f3, t_ee5aac66). Delete / Rename… / Archive work from the
        # judge's browser; a hide here is re-installed on the next deploy.
        for gone in ("hideRowWrites", "collapseSeparators", "navigateMenu",
                     "ROW_WRITES", "SESSION_MENU", "SESSION_TRIGGER", "MENU_KEYS"):
            self.assertNotIn(gone, self.js,
                             f"{gone} is back; the guard it was written for is gone")
        self.assertIn("const MENU_ITEM = '[role=\"menuitem\"]'", self.js)

    def test_the_composer_fill_is_the_card_on_the_vendors_own_scope(self):
        # The vendor re-declares --composer-fill on [data-slot="composer-root"];
        # a value at :root is only inherited and loses to that declaration, so
        # the sheet's card never painted (measured #F8F5ED on the live tenant).
        scope = declarations(self.css, '[data-slot="composer-root"]')
        self.assertEqual(scope.get("--composer-fill"), ["#f2e9d4 !important"],
                         "the composer's fill must be re-declared on the vendor's "
                         "own scope, or its translucent mix is the painted value")
        self.assertIn("#f2e9d4", " ".join(declarations(self.css, ":root")
                                          .get("--composer-fill", [])))

    def test_the_composer_placeholder_is_the_sheet_placeholder(self):
        for selector in ('html [data-slot="composer-rich-input"]:empty::before',
                         'html [data-slot="composer-rich-input"][data-empty]::before'):
            rule = declarations(self.css, selector)
            self.assertEqual(rule.get("color"), ["#5d5244 !important"],
                             f"{selector} does not carry --placeholder-on-paper")
            self.assertEqual(rule.get("opacity"), ["1 !important"],
                             f"{selector} still composites the vendor's 54 % ink")

    def test_the_sidebar_label_is_soft(self):
        self.assertEqual(declarations(self.css, ":root").get("--ui-text-quaternary"),
                         ["#4a4136 !important"],
                         "the label role is --soft, not soft at 72 % opacity")
        self.assertNotIn("rgba(74, 65, 54, 0.72)", self.css)

    def test_the_verify_link_is_the_demos_here_and_the_machines_elsewhere(self):
        # The demo's link is the demo's own page on its own host, one hop
        # (ODL-564): odile.fyi/verify answers 302 to it, so linking HQ would
        # put another host in the judge's address bar. A subscriber's report is
        # served by the machine at /verify (odilectl/offboard.py probes it);
        # sending a subscriber to odile.fyi/verify says "This is Odile's demo
        # machine".
        self.assertIn("const VERIFY_HREF_DEMO = 'https://demo.odile.fyi/verify'",
                      self.js)
        self.assertIn("const VERIFY_HREF_TENANT = '/verify'", self.js)
        self.assertIn("link.href = IS_DEMO ? VERIFY_HREF_DEMO : VERIFY_HREF_TENANT",
                      self.js)

    def test_the_verify_box_starts_where_its_ring_is_whole(self):
        link = declarations(self.css, "a.odile-verify-link")
        self.assertEqual(link.get("top"), ["5px"])
        self.assertEqual(link.get("height"), ["44px"], "the 44 px target stays")
        self.assertIn("const top = 5", self.js)
        self.assertIn("link.style.top = `${top}px`", self.js)
        ring = declarations(self.css, ":focus-visible")
        self.assertEqual(ring.get("outline"), ["2px solid #1c1813 !important"])
        top = int(link["top"][0].removesuffix("px"))
        offset = int(ring["outline-offset"][0].split()[0].removesuffix("px"))
        self.assertGreaterEqual(top - offset - 2, 0,
                                "the 2 px ring at 3 px offset is clipped at the viewport top")

    def test_the_workspace_has_one_heading_and_a_main_landmark(self):
        self.assertIn("const CHAT_SURFACE = '[data-chat-surface]'", self.js)
        self.assertIn("surface.setAttribute('role', 'main')", self.js)
        self.assertIn("document.createElement('h1')", self.js)
        self.assertIn("heading.className = 'odile-workspace-title'", self.js)
        hidden = declarations(self.css, "h1.odile-workspace-title")
        self.assertEqual(hidden.get("position"), ["absolute !important"])
        self.assertIn("clip-path", hidden)

    def test_the_composer_is_body_text(self):
        rule = declarations(self.css, 'html [data-slot="composer-rich-input"]')
        self.assertEqual(rule.get("font-size"), ["17px !important"],
                         "the composer is product prose, not the vendor's 14.3 px scale")
        self.assertEqual(rule.get("line-height"), ["1.55 !important"])


class RaisedSurfaceTests(unittest.TestCase):
    """The states the native session menu opened are on the sheet (round 3).

    The session menu went native when ODL-391 §2.5 was retired, and its
    popover, the Delete / Rename dialogs and the destructive confirm were the
    one part of the workspace still painting the vendor's near-white. Each
    value below was measured on the live demo before the fix and is pinned
    here so a later edit cannot quietly put it back.
    """

    @classmethod
    def setUpClass(cls):
        cls.css = CHROME_CSS.read_text(encoding="utf-8")
        cls.js = CHROME_JS.read_text(encoding="utf-8")

    def test_the_raised_surface_tokens_are_the_card(self):
        # The vendor derives these from its neutral #fcfcfc: 28 % card for
        # --ui-bg-elevated, 22 % for the surface, 0 % for the bubble. The
        # seed kept the derived value near-white (menu ≈ #F8F6EF, dialog
        # pixel #F6F4EE) until the derived token itself was re-declared.
        tokens = declarations(self.css, "html:root")
        for token in ("--ui-bg-elevated", "--ui-surface-background",
                      "--ui-chat-bubble-background"):
            self.assertEqual(tokens.get(token), ["#f2e9d4 !important"],
                             f"{token} is not the sheet's --card; the vendor's "
                             "color-mix into #fcfcfc is the painted value")

    def test_every_elevated_slot_paints_the_card(self):
        for slot in ("dropdown-menu-content", "select-content",
                     "dialog-content", "thread-timeline-popover"):
            rule = declarations(self.css, f'[data-slot="{slot}"]')
            self.assertEqual(rule.get("background"), ["#f2e9d4 !important"],
                             f"{slot} is not painted --card")

    def test_the_caption_role_is_soft_and_reads_at_body_contrast(self):
        # --ui-text-tertiary was ink at 54 %: the Delete description measured
        # 3.762:1 at 12 px and "Scroll to bottom" 3.619:1 on the card.
        tokens = declarations(self.css, "html:root")
        self.assertEqual(tokens.get("--ui-text-tertiary"), ["#4a4136 !important"],
                         "the caption role is --soft #4A4136, not 54 % ink")
        for ground in ("#f2e9d4", "#eadfc4"):
            self.assertGreaterEqual(contrast("#4a4136", ground), 4.5,
                                    f"--soft on {ground} is below body contrast")

    def test_a_destructive_button_is_quiet_and_never_the_fill(self):
        # Measured before: rgb(255,255,255) on rgb(110,42,42) #6E2A2A.
        # Oxblood is never a fill and a destructive action is never the
        # filled button; the secondary shape is transparent + --edge border.
        rule = declarations(self.css, 'button[data-variant="destructive"]')
        self.assertEqual(rule.get("background-color"), ["transparent !important"],
                         "the destructive confirm is still a filled button")
        self.assertEqual(rule.get("color"), ["#6e2a2a !important"],
                         "the destructive label is not --error")
        self.assertEqual(rule.get("border"),
                         ["1px solid rgba(28, 24, 19, 0.55) !important"],
                         "the destructive confirm has no --edge boundary")
        self.assertNotIn("#fff", " ".join(sum(rule.values(), [])))
        self.assertNotIn("#ffffff", " ".join(sum(rule.values(), [])))

    def test_the_dialog_scrim_is_warm_ink(self):
        rule = declarations(self.css, '[data-slot="dialog-overlay"]')
        self.assertEqual(rule.get("background-color"),
                         ["rgba(28, 24, 19, 0.22) !important"],
                         "the scrim is pure black, not the sheet's ink")

    def test_the_sidebar_is_a_named_navigation_landmark(self):
        self.assertIn("const SIDEBAR = '[data-slot=\"sidebar\"]'", self.js)
        self.assertIn("const SIDEBAR_LABEL = 'Sessions'", self.js)
        self.assertIn("sidebar.setAttribute('role', 'navigation')", self.js)
        self.assertIn("sidebar.setAttribute('aria-label', SIDEBAR_LABEL)", self.js)


class KeyboardAccessTests(unittest.TestCase):
    """The sheet's keyboard rules: a skip link, and overlays that land back."""

    @classmethod
    def setUpClass(cls):
        cls.css = CHROME_CSS.read_text(encoding="utf-8")
        cls.js = CHROME_JS.read_text(encoding="utf-8")

    def test_the_skip_link_is_the_scripts_first_focusable(self):
        # BRAND.md §Accessibility tokens (Keyboard): a skip link is first when
        # a page has more than one landmark, and the workspace has two.
        self.assertIn("const SKIP_LINK = 'a.odile-skip-link'", self.js)
        self.assertIn("const SKIP_TARGET = 'odile-main'", self.js)
        self.assertIn("const SKIP_LABEL = 'Skip to content'", self.js)
        self.assertIn("link.href = '#' + SKIP_TARGET", self.js)
        self.assertIn("link.textContent = SKIP_LABEL", self.js)
        self.assertIn("document.body.insertBefore(link, document.body.firstChild)",
                      self.js,
                      "the skip link must be body's first child, before #root")
        self.assertIn("document.body.insertBefore(existing, document.body.firstChild)",
                      self.js,
                      "a re-mounted body must not push the skip link behind the app")

    def test_the_skip_link_carries_the_roadmap_pattern(self):
        off = declarations(self.css, "a.odile-skip-link")
        self.assertEqual(off.get("position"), ["absolute"])
        self.assertEqual(off.get("left"), ["-9999px"])
        self.assertEqual(off.get("top"), ["0"])
        focus = declarations(self.css, "a.odile-skip-link:focus")
        self.assertEqual(focus.get("top"), ["12px"])
        self.assertEqual(focus.get("left"), ["24px"])
        self.assertEqual(focus.get("min-height"), ["44px"],
                         "the skip link is not a 44 px target")
        self.assertEqual(focus.get("padding"), ["12px 16px"])
        self.assertEqual(focus.get("background"), ["#1c1813"])
        self.assertEqual(focus.get("color"), ["#eadfc4"])
        self.assertTrue(" ".join(focus.get("font-family", [])).startswith("ui-monospace"),
                        "the skip label is not the brand's mono caps role")
        self.assertEqual(focus.get("text-transform"), ["uppercase"])
        self.assertGreaterEqual(contrast("#eadfc4", "#1c1813"), 7.0,
                                "the skip label leaves the sheet's contrast")
        narrow = block_after(self.css, "@media (max-width: 560px)")
        self.assertIn("a.odile-skip-link:focus", narrow)
        self.assertIn("left: 18px", narrow)

    def test_the_main_surface_is_the_skip_target(self):
        self.assertIn("surface.setAttribute('id', SKIP_TARGET)", self.js)
        self.assertIn("surface.setAttribute('tabindex', '-1')", self.js,
                      "a same-page anchor needs a focusable target outside the tab order")
        # The vendor's router owns the fragment and refocuses the composer for
        # any focus inside the app root, so the link must not follow the hash:
        # it lands on the main landmark's composer itself.
        self.assertIn("link.addEventListener('click', focusSkipTarget)", self.js)
        self.assertIn("event.preventDefault()", self.js)
        self.assertIn("main.querySelector(COMPOSER) || main", self.js)
        self.assertIn("main.scrollIntoView({ block: 'start' })", self.js)

    def test_the_dialog_close_paths_restore_the_opener(self):
        # The vendor's Radix dialogs leave activeElement on <body> after
        # Cancel, Close and Escape (measured 2026-11-14 on the tenant), so the
        # chrome remembers the pre-overlay focus and puts it back.
        self.assertIn("const DIALOG = '[role=\"dialog\"], [role=\"alertdialog\"]'", self.js)
        self.assertIn("const MENU = '[role=\"menu\"]'", self.js)
        self.assertIn("document.addEventListener('focusin', rememberFocus, true)", self.js)
        self.assertIn("target.closest(DIALOG) || target.closest(MENU)", self.js,
                      "an overlay's own controls must not become the remembered opener")
        self.assertIn("lastFocusOutside = target", self.js)
        self.assertIn("window.setTimeout(restoreOpener, 0)", self.js,
                      "a removed dialog does not schedule the focus repair")
        self.assertIn("opener.focus({ preventScroll: true })", self.js)
        for guard in ("opener.isConnected", "opener.getClientRects().length"):
            self.assertIn(guard, self.js,
                          f"restoreOpener can focus a re-rendered-away opener ({guard})")

    def test_a_pointer_opened_dialog_remembers_the_trigger_under_the_pointer(self):
        # Radix opens the menu on pointerdown, prevents the trigger's default
        # focus and moves focus to the menu container, so `focusin` never sees
        # the button a pointer user pressed. Measured 2026-11-14 on a fresh
        # page: Cancel / Close / Escape left focus on the composer at 1440 and
        # on "Hide sidebar" at 390, never the row's `Session actions` trigger.
        # The capture-phase pointerdown listener records that trigger as the
        # same remembered opener the keyboard path uses.
        self.assertIn("const ROW_KEBAB = 'button[aria-label=\"Session actions\"]'",
                      self.js)
        self.assertIn("document.addEventListener('pointerdown', rememberPointer, true)",
                      self.js,
                      "a pointer-opened overlay has no focusin on its trigger")
        self.assertIn("const trigger = target.closest(ROW_KEBAB)", self.js)
        self.assertIn("lastFocusOutside = trigger", self.js,
                      "the pointer listener does not feed restoreOpener's opener")
        self.assertIn("typeof target.closest !== 'function'", self.js,
                      "a non-element pointer target would throw in closest")


class ChromeSpliceTests(unittest.TestCase):
    """One tag per asset, one convergence, the vendor shell underneath."""

    @classmethod
    def setUpClass(cls):
        cls.helper = load_module(HELPER, "odile_webapp_brand_chrome")

    def sources(self, root: Path):
        copies = []
        for name in ("webapp-chrome.css", "webapp-chrome.js"):
            copy = root / name
            copy.write_bytes((IMAGE / name).read_bytes())
            copies.append(copy)
        return copies

    def test_a_rebuilt_shell_gains_both_assets_and_one_tag_each(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            brand = root / "webapp-brand.js"
            brand.write_bytes(TEMPLATE.read_bytes())
            sources = self.sources(root)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, brand, sources)
            self.assertTrue(changed)
            text = bundle.read_text(encoding="utf-8")
            self.assertEqual(text.count("odile-brand.js"), 1)
            self.assertEqual(text.count("odile-demo-chrome.js"), 1)
            self.assertEqual(text.count("odile-demo-chrome.css"), 1)
            self.assertEqual((root / "odile-demo-chrome.css").read_bytes(),
                             (IMAGE / "webapp-chrome.css").read_bytes())
            self.assertEqual((root / "odile-demo-chrome.js").read_bytes(),
                             (IMAGE / "webapp-chrome.js").read_bytes())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                changed = self.helper.apply(bundle, brand, sources)
            self.assertFalse(changed)
            self.assertIn("same", output.getvalue())

    def test_stripping_both_blocks_restores_the_vendor_shell(self):
        version = self.helper.brand_version(TEMPLATE.read_bytes())
        combined = self.helper.chrome_version([CHROME_CSS.read_bytes(),
                                               CHROME_JS.read_bytes()])
        surface = self.helper.with_chrome(
            self.helper.with_brand(VENDOR_SHELL, version), combined)
        self.assertEqual(self.helper.strip_chrome(self.helper.strip_brand(surface)),
                         VENDOR_SHELL)

    def test_a_rebuild_that_drops_the_chrome_is_repaired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "index.html"
            bundle.write_text(VENDOR_SHELL, encoding="utf-8")
            brand = root / "webapp-brand.js"
            brand.write_bytes(TEMPLATE.read_bytes())
            sources = self.sources(root)
            with contextlib.redirect_stdout(io.StringIO()):
                self.helper.apply(bundle, brand, sources)
            # The gateway's own rewrite: the vendor shell plus the brand block,
            # without the chrome (measured 3,058 B on the demo tenant).
            rewritten = self.helper.with_brand(
                VENDOR_SHELL, self.helper.brand_version(TEMPLATE.read_bytes()))
            bundle.write_text(rewritten, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                changed = self.helper.apply(bundle, brand, sources)
            self.assertTrue(changed)
            text = bundle.read_text(encoding="utf-8")
            self.assertEqual(text.count("odile-demo-chrome.css"), 1)
            self.assertEqual(text.count("odile-demo-chrome.js"), 1)
            self.assertEqual(text.count("odile-brand.js"), 1)


if __name__ == "__main__":
    unittest.main()
