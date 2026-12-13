"""ODL-505 on the demo host: the icon is first-party there too.

The tenant installer writes `/usr/local/lib/odile/icons`, serves the five site
paths and repoints the Webapp's three tab links. The demo machine was
provisioned before that cut, so `deploy/demo-host/deploy_demo_icons.py` is the
same write over the Webapp console. These tests pin what must travel before the
machine is touched, and what the machine must end up carrying:

* the five files the deploy uploads are the reviewed ones, byte for byte;
* the sign-in page links the three paths and carries no `data:` favicon;
* the three tab files the sign-in page links sit beside the page in
  `/srv/odile-demo` (t_6b25f6e5), so Caddy answers them itself, first-party
  and immutable, and the deploy publishes those three bytes under their pins;
* the Caddy block carries the three static routes plus the two page-server
  routes, all before the Webapp catch-all;
* the `/verify` template the deploy puts is the release page with the demo's
  one lede paragraph inside its tenant block, and the injection is idempotent.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "deploy" / "demo-host"))

import apply_demo_icons  # noqa: E402
import apply_demo_public as apply  # noqa: E402
import check_demo_public as check  # noqa: E402
import deploy_demo_icons as deploy  # noqa: E402
import deploy_demo_public as deploy_public  # noqa: E402

DEMO = ROOT / "deploy" / "demo-host"
LOGIN_PAGE = DEMO / "login.html"
SITE_BLOCK = ROOT / "deploy" / "caddy" / "demo-tenant-site.caddy"
VERIFY_PAGE = ROOT / "templates" / "verify.html"
VERIFY_LEDE = DEMO / "verify-lede.html"
VERIFY_COMMAND = DEMO / "verify-command.html"


class DemoIconFilesTests(unittest.TestCase):
    def test_the_five_uploaded_files_are_the_reviewed_ones(self) -> None:
        for name, pin, content_type in deploy.ICONS:
            data = (ROOT / "web" / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), pin, name)
            self.assertIn(content_type, ("image/x-icon", "image/png"))
        self.assertEqual(len(deploy.ICONS), 5)

    def test_the_plan_covers_the_icon_root_and_both_pages(self) -> None:
        remotes = {remote for _source, remote, _mode in deploy.PUTS}
        for name, _pin, _type in deploy.ICONS:
            self.assertIn(f"{deploy.ICON_ROOT}/{name}", remotes)
        for name in deploy.TAB_ICONS:
            self.assertIn(f"{deploy.DEMO_LIB}/{name}", remotes,
                          "the one-shot must put the page-root copies before it applies the block")
        self.assertIn(f"{deploy.LIB}/first_visit.py", remotes)
        self.assertIn(f"{deploy.LIB}/first-visit.html", remotes)
        self.assertIn(f"{deploy.LIB}/odile-webapp-brand.py", remotes)
        self.assertIn(f"{deploy.DEMO_LIB}/login.html", remotes)

    def test_the_local_checks_pass_on_this_tree(self) -> None:
        deploy.local_checks()

    def test_both_deployers_read_the_one_published_password(self) -> None:
        # ODL-901 retired README.md's judge table and moved the published
        # password onto the sign-in page. Both deployers open a console on the
        # same machine as `judge`; a parser that read a second copy could
        # sign in with a stale value while the other converged.
        literal = re.search(r"var DEMO_PASSWORD = '([^']*)';",
                            LOGIN_PAGE.read_text(encoding="utf-8"))
        self.assertIsNotNone(literal)
        assert literal is not None
        self.assertEqual(deploy.published_password(), literal.group(1))
        self.assertEqual(deploy_public.published_password(), literal.group(1))


class DemoLoginIconTests(unittest.TestCase):
    def test_the_sign_in_page_links_the_three_paths(self) -> None:
        text = LOGIN_PAGE.read_text(encoding="utf-8")
        for line in deploy.LOGIN_LINKS:
            self.assertIn(line, text)
        self.assertNotIn("data:image/svg+xml", text)

    def test_the_block_serves_the_three_paths_from_the_page_root(self) -> None:
        # t_6b25f6e5: the three files the sign-in page links are beside the
        # page, so one exact handle answers them from Caddy's own file server.
        text = SITE_BLOCK.read_text(encoding="utf-8")
        catch_all = text.index("\n\thandle {\n")
        self.assertIn("@tabicons path /favicon.ico /icon-32.png /apple-touch-icon.png\n"
                      "\thandle @tabicons {", text)
        handle = ("\thandle @tabicons {\n"
                  "\t\troot * /srv/odile-demo\n"
                  '\t\theader Cache-Control "public, max-age=31536000, immutable"\n')
        self.assertIn(handle, text)
        self.assertLess(text.index(handle), catch_all)
        self.assertIn("\t\t@favicon path /favicon.ico\n"
                      "\t\theader @favicon Content-Type image/x-icon\n"
                      "\t\tfile_server", text)
        # The two sizes only the Webapp's shell links stay the page server's,
        # and the static handle must not carry a Cache-Control of its own.
        for name in ("icon-192.png", "icon-512.png"):
            route = f"handle /{name} {{\n\t\treverse_proxy 127.0.0.1:8091"
            self.assertIn(route, text)
            self.assertLess(text.index(route), catch_all)


class DemoTabPinsTests(unittest.TestCase):
    """The three bytes the sign-in page links are pinned at every hop."""

    def test_the_deploy_ships_the_committed_web_bytes_under_three_pins(self) -> None:
        self.assertEqual([name for name, _pin, _type in deploy_public.ICONS],
                         ["favicon.ico", "icon-32.png", "apple-touch-icon.png"])
        for name, pin, content_type in deploy_public.ICONS:
            data = (ROOT / "web" / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), pin, name)
            self.assertEqual(content_type,
                             "image/x-icon" if name.endswith(".ico") else "image/png")
            self.assertEqual(deploy_public.ICON_SOURCES[name], ROOT / "web" / name)
        self.assertEqual(tuple(deploy_public.ICONS), tuple(check.COMMITTED_ICONS))
        self.assertEqual(tuple(deploy_public.ICONS), tuple(apply.ICONS))

    def test_the_upload_plan_names_the_three_files_and_their_remote_paths(self) -> None:
        plan = deploy_public.icon_uploads("/tmp/odile-demo-public-dryrun")
        self.assertEqual([(source, remote) for source, remote, _mode in plan],
                         [(ROOT / "web" / name, f"/tmp/odile-demo-public-dryrun/{name}")
                          for name, _pin, _type in deploy_public.ICONS])
        self.assertEqual({mode for _source, _remote, mode in plan}, {"0644"})

    def test_the_apply_writes_them_beside_the_page_and_prints_same(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="odile-demo-tab-"))
        self.addCleanup(shutil.rmtree, tmp)
        self.addCleanup(setattr, apply, "SITE_ROOT", apply.SITE_ROOT)
        self.addCleanup(setattr, apply, "LIB", apply.LIB)
        apply.LIB = tmp
        apply.SITE_ROOT = tmp / "site"
        apply.SITE_ROOT.mkdir()
        for name, _pin, _type in apply.ICONS:
            shutil.copyfile(ROOT / "web" / name, tmp / name)
        self.assertTrue(apply.ensure_icons(dry=False))
        for name, pin, _type in apply.ICONS:
            target = apply.SITE_ROOT / name
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), pin)
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        # A second run is `same`, not a rewrite.
        self.assertFalse(apply.ensure_icons(dry=False))
        # A source that is not the reviewed bytes is refused before any write.
        (tmp / "favicon.ico").write_bytes(b"not the reviewed icon")
        with self.assertRaises(SystemExit):
            apply.ensure_icons(dry=False)

    def test_the_check_reads_the_same_pins_and_the_page_head(self) -> None:
        page = LOGIN_PAGE.read_text(encoding="utf-8")
        self.assertIn(check.CREDIT_COMMENT, page)
        self.assertEqual(check.icon_problem(
            "icon-32.png", 200,
            {"Content-Type": "image/png",
             "Cache-Control": "public, max-age=31536000, immutable"},
            (ROOT / "web" / "icon-32.png").read_bytes()), "")
        self.assertNotEqual(check.icon_problem("favicon.ico", 404, {}, b""), "")
        self.assertNotEqual(check.icon_problem(
            "icon-32.png", 200,
            {"Content-Type": "image/png", "Cache-Control": "public, max-age=31536000, immutable"},
            b"not the icon"), "")
        self.assertNotEqual(check.icon_problem(
            "icon-32.png", 200,
            {"Content-Type": "text/html", "Cache-Control": "public, max-age=31536000, immutable"},
            (ROOT / "web" / "icon-32.png").read_bytes()), "")
        self.assertNotEqual(check.icon_problem(
            "apple-touch-icon.png", 200,
            {"Content-Type": "image/png", "Cache-Control": "no-store"},
            (ROOT / "web" / "apple-touch-icon.png").read_bytes()), "")
        self.assertEqual(check.icon_problem(
            "apple-touch-icon.png", 200,
            {"Content-Type": "image/png",
             "Cache-Control": "public, max-age=31536000, immutable"},
            (ROOT / "web" / "apple-touch-icon.png").read_bytes()), "")


class DemoVerifyTemplateTests(unittest.TestCase):
    def test_the_template_is_the_release_page_with_the_demo_lede(self) -> None:
        release = VERIFY_PAGE.read_text(encoding="utf-8")
        lede = VERIFY_LEDE.read_text(encoding="utf-8")
        wanted = apply.inject_lede(release, lede)
        # The tenant template ships its own data: icon; the five site paths
        # are for the first-visit page and the browser tab of the Webapp.
        self.assertIn('href="data:image/svg+xml;base64,', wanted)
        self.assertIn("<!--tenant-->", wanted)
        self.assertEqual(apply.inject_lede(wanted, lede), wanted)
        self.assertNotEqual(wanted, release)


class DemoVerifyIconMeasurementTests(unittest.TestCase):
    """`verify()` measures `/verify` against the template the service renders.

    `/verify` is not the Webapp's page: since ODL-236's follow-up (the commit
    ``c2a06e84``) ``odile-verify.service`` renders ``templates/verify.html``
    through ``verify/verify.py``, and that template carries its own ``data:``
    tab icon. It never carried the three absolute site-path links, so the
    deploy's old ``SITE_LINKS`` requirement measured a retired renderer and
    reddened every icons run. The expectation now comes off the template, and
    these tests pin the page the program serves — not a copy of it inside the
    script: move the template's icon and the check moves with it (or reds for
    the old page).
    """

    def setUp(self) -> None:
        self.login = LOGIN_PAGE.read_text(encoding="utf-8")

    def fake_get(self, page: str):
        """Serve the two pages, the icons and the judge's shell the host answers."""
        def get(path: str, *, head: bool = False, cookie: str = ""):
            if path == "/login":
                return 200, {}, self.login.encode("utf-8")
            if path == "/verify":
                return 200, {}, page.encode("utf-8")
            if path == "/":
                shell = ('<link rel="icon" href="./odile-favicon.ico">' * 2
                         + '<link rel="apple-touch-icon" '
                           'href="./odile-apple-touch-icon.png">')
                return 200, {}, shell.encode("utf-8")
            if path == "/odile-demo-chrome.js":
                return 200, {}, (b"const VERIFY_HREF_DEMO = "
                                 b"'https://demo.odile.fyi/verify'\n")
            for name, _pin, content_type in deploy.ICONS:
                if path == f"/{name}":
                    data = (ROOT / "web" / name).read_bytes()
                    headers = {
                        "Content-Type": content_type,
                        "Cache-Control": "public, max-age=31536000, immutable",
                        "Content-Length": str(len(data)),
                    }
                    return 200, headers, b"" if head else data
            return 404, {}, b""
        return get

    def run_verify(self, page: str) -> tuple[int, str]:
        out = io.StringIO()
        with unittest.mock.patch.object(deploy, "get", self.fake_get(page)), \
                unittest.mock.patch.object(deploy, "sign_in", lambda password: "judge-cookie"), \
                contextlib.redirect_stdout(out):
            code = deploy.verify("published-demo-password")
        return code, out.getvalue()

    def converged_page(self) -> str:
        return deploy.template_bytes().decode("utf-8")

    def test_the_measured_icon_is_the_one_the_template_carries(self) -> None:
        text = VERIFY_PAGE.read_text(encoding="utf-8")
        links = re.findall(r'<link rel="icon" href="([^"]+)">', text)
        self.assertEqual(len(links), 1, "the /verify template carries one tab icon")
        self.assertTrue(links[0].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(deploy.verify_icon_link(), links[0])
        self.assertIn(deploy.verify_icon_link(), self.converged_page())

    def test_the_retired_verify_expectation_is_gone(self) -> None:
        # The three absolute links are the sign-in and first-visit pages' (and
        # Caddy's page-root handle); /verify's template never carried them.
        text = VERIFY_PAGE.read_text(encoding="utf-8")
        found = [path for path in ("/favicon.ico", "/icon-32.png", "/apple-touch-icon.png")
                 if f'href="{path}"' in text]
        self.assertEqual(found, [], "the /verify template links site paths")
        self.assertFalse(hasattr(deploy, "SITE_LINKS"),
                         "the retired /verify link copy is back in the script")
        for line in deploy.LOGIN_LINKS:
            self.assertNotIn(line, text)

    def test_the_page_the_program_serves_is_measured_ok(self) -> None:
        code, output = self.run_verify(self.converged_page())
        self.assertEqual(code, 0, output)
        self.assertIn("ok   /login links", output)
        self.assertIn("ok   GET /verify carries the data: tab icon", output)
        self.assertIn("ok   GET /verify prints the --expect line", output)
        self.assertNotIn("FAIL", output)

    def test_a_page_that_lost_the_templates_icon_reds(self) -> None:
        page = self.converged_page()
        link = f'<link rel="icon" href="{deploy.verify_icon_link()}">'
        self.assertIn(link, page)
        code, output = self.run_verify(page.replace(link, ""))
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL GET /verify carries the data: tab icon", output)

    def test_moving_the_template_icon_moves_what_verify_demands(self) -> None:
        # The mutation the card asks for: change the template's icon markup and
        # the page the old template produced is no longer what verify() measures.
        page = self.converged_page()
        link = deploy.verify_icon_link()
        for suffix in ("A", "B"):
            tmp = Path(tempfile.mkdtemp(prefix="odile-verify-icon-"))
            self.addCleanup(shutil.rmtree, tmp, True)
            copy = tmp / "verify.html"
            copy.write_text(VERIFY_PAGE.read_text(encoding="utf-8")
                            .replace(link, link + suffix, 1), encoding="utf-8")
            with unittest.mock.patch.object(deploy, "VERIFY_TEMPLATE", copy):
                self.assertNotEqual(deploy.verify_icon_link(), link, "the mutant is read")
                code, output = self.run_verify(page)
            self.assertEqual(code, 1, output)
            self.assertIn("FAIL GET /verify carries the data: tab icon", output)


class DemoIconsKeepsVerifyCommandTests(unittest.TestCase):
    """The icons deploy must not be the writer that drops the judge's command.

    ODL-563's root cause: ``deploy_demo_icons.py`` installs ``web/verify.html``
    as the release template and ``apply_demo_icons.py`` re-injected only the
    lede, so an icons deploy removed the ``<!--demo-check-->`` section the
    demo-public deploy had put there (journal 2026-11-15T01:09:17Z). The apply
    now converges both demo paragraphs, so either deploy leaves one pair.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-demo-icons-verify-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        for source in (VERIFY_LEDE, VERIFY_COMMAND):
            shutil.copyfile(source, self.tmp / source.name)
        self.page = self.tmp / "verify.html"
        # The apply module is shared with the demo-public tests; bind every
        # path it writes so the run cannot reach the live template.
        for name, value in (
            ("VERIFY_TEMPLATE", self.page),
            ("VERIFY_BACKUP", self.tmp / "verify.html.release"),
            ("__file__", str(self.tmp / "apply_demo_public.py")),
        ):
            self.addCleanup(setattr, apply, name, getattr(apply, name))
            setattr(apply, name, value)

    def converged(self) -> str:
        """The page the demo-public deploy leaves: demo lede plus one section."""
        return apply.inject_command(
            apply.inject_lede(VERIFY_PAGE.read_text(encoding="utf-8"),
                              VERIFY_LEDE.read_text(encoding="utf-8")),
            VERIFY_COMMAND.read_text(encoding="utf-8"))

    def assert_one_pair(self, text: str) -> None:
        self.assertEqual(text.count("<!--demo-check-->"), 1)
        self.assertEqual(text.count("<!--/demo-check-->"), 1)

    def test_the_icons_apply_keeps_the_pair_on_a_page_that_already_has_it(self):
        self.page.write_text(self.converged(), encoding="utf-8")
        before = self.page.read_text(encoding="utf-8")
        self.assertFalse(apply_demo_icons.converge_verify(dry=False))
        after = self.page.read_text(encoding="utf-8")
        self.assertEqual(after, before)
        self.assert_one_pair(after)

    def test_the_icons_apply_restores_the_pair_to_a_page_that_lost_it(self):
        # The state `deploy_demo_icons.py` leaves when it installs the release
        # page: the customer lede, no demo lede and no command section.
        self.page.write_text(VERIFY_PAGE.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertTrue(apply_demo_icons.converge_verify(dry=False))
        after = self.page.read_text(encoding="utf-8")
        self.assert_one_pair(after)
        self.assertIn(VERIFY_LEDE.read_text(encoding="utf-8").strip(), after)
        self.assertIn("./odile-verify https://demo.odile.fyi --expect {{MEASUREMENT}}", after)

    def test_the_deploy_uploads_the_sections_the_apply_reads_beside_it(self):
        remotes = {remote for _source, remote, _mode in deploy.PUTS}
        for name in ("verify-lede.html", "verify-command.html"):
            self.assertIn(f"{deploy.DEMO_LIB}/{name}", remotes,
                          "the apply must read this deploy's own section, not an "
                          "older installed copy")

    def test_the_deploy_compares_against_the_converged_page(self):
        # Comparing the raw release page made every run rewrite the template
        # (and drop the command until the apply re-added it). The deploy's
        # `same` target must be the page the apply leaves.
        self.assertEqual(deploy.template_bytes().decode("utf-8"), self.converged())


#: The two rows the demo always keeps: the seeded front door and the
#: 2026-12-08 incident evidence (docs/ops/OPERATING.md). No deploy may delete
#: them, so the fake store carries both and every test asserts them intact.
SEED_ROWS = {"local-931d9e32-seed", "local-2dac175e-incident"}


class IconMachine:
    """A fake tenant for the icons deploy: `session.create` mints, the fence deletes.

    The same shape as `tests/test_demo_public_sessions.py`'s `ProbeMachine`:
    a row leaves the store only through the fenced `DELETE` carrying the row's
    own revision and generation, and the row's `GET` answers 404 after. The
    two keep-rows are always present, so a cleanup that deletes more than the
    ids it minted is visible here.
    """

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {
            "local-931d9e32-seed": {"runtime_revision": 1, "runtime_generation": 2,
                                    "first_prompt": "Start here"},
            "local-2dac175e-incident": {"runtime_revision": 6, "runtime_generation": 6,
                                        "first_prompt": "Run sshx install"},
        }
        self.created = 0
        self.connect_calls = 0
        #: One entry per `connect()`: None succeeds, an exception raises. Empty
        #: means every connect succeeds. Lets a test fail the reconnect the
        #: Caddy restart forces while the first session is still live.
        self.connect_failures: list[Exception | None] = []
        self.grep = "1"
        self.deleted: list[str] = []
        self.queries: list[dict[str, str]] = []
        self.delete_codes: list[int] = []
        self.consoles: list = []
        self.puts: list[tuple[str, str, str]] = []
        self.written: dict[str, str] = {}
        self.commands: list[str] = []
        self.apply_error: Exception | None = None
        #: Simulate the machine-side apply's own convergence: after the apply
        #: runs, `/usr/local/lib/odile/verify.html` is the page the deploy
        #: compares against. The apply is driven for real in
        #: `DemoIconsKeepsVerifyCommandTests`; here it is one opaque
        #: `sudo /usr/bin/python3 …` command on the fake console.
        self.apply_converges = False
        #: The serial root transport `main` opens: every command it hands the
        #: root, and how many times it was closed. The fake console answers
        #: `run` itself, so these stay empty unless a test routes through it.
        self.root_commands: list[str] = []
        self.root_closed = 0

    def fake_serial_connect(self, server: str = "", **kwargs):
        """Stand-in for `serial_console.connect`; the panel is a live service."""
        machine = self

        class FakeRoot:
            server = "test-console-server"
            relay = "sv-test"

            def run(self, command: str, check: bool = False) -> dict:
                machine.root_commands.append(command)
                return machine.run(command)

            def close(self) -> None:
                machine.root_closed += 1

        return FakeRoot()

    def console_class(self):
        machine = self

        class FakeConsole(deploy.tenant_console.Console):
            def __init__(self, base: str) -> None:
                super().__init__(base)
                machine.consoles.append(self)

            def connect(self, username: str, password: str) -> str:
                machine.connect_calls += 1
                if machine.connect_failures:
                    failure = machine.connect_failures.pop(0)
                    if failure is not None:
                        raise failure
                self.cookie = "judge-cookie"
                return self.cookie

            def call(self, method: str, params: dict, *, timeout=None) -> dict:
                return machine.call(method, params)

            def run(self, command: str, *, check: bool = True) -> dict:
                return machine.run(command)

            def put(self, local: str, remote: str, *, mode: str = "0644") -> None:
                machine.puts.append((local, remote, mode))
                machine.written[remote] = hashlib.sha256(
                    Path(local).read_bytes()).hexdigest()

        return FakeConsole

    def call(self, method: str, params: dict, *, timeout=None) -> dict:
        if method == "session.list":
            # `webapp_socket_gone()` asks whether the socket still answers; an
            # empty answer is a live socket.
            return {"result": {}}
        if method != "session.create":
            raise AssertionError(f"unexpected rpc {method}")
        self.created += 1
        session_id = f"local-probe-{self.created}"
        self.rows[session_id] = {
            "runtime_revision": 7 + self.created,
            "runtime_generation": 3,
            "first_prompt": "Reply with exactly: ok",
        }
        return {"result": {"session_id": session_id}}

    def run(self, command: str) -> dict:
        self.commands.append(command)
        if command.startswith("sudo /usr/bin/python3"):
            if self.apply_error is not None:
                raise self.apply_error
            if self.apply_converges:
                self.written[f"{deploy.LIB}/verify.html"] = hashlib.sha256(
                    deploy.template_bytes()).hexdigest()
            return {"stdout": "converged\n", "code": 0}
        if command.startswith("sudo sha256sum"):
            remote = command.split()[-1]
            return {"stdout": self.written.get(remote, ""), "code": 0}
        if command.startswith("sudo grep -c"):
            return {"stdout": f"{self.grep}\n", "code": 0}
        if "sed -n" in command:
            return {"stdout": 'href="./odile-favicon.ico" ' * 2 + "\n", "code": 0}
        return {"stdout": "", "code": 0}

    def fetch(self, url: str, *, method: str = "GET",
              cookie: str = "") -> tuple[int, str]:
        path, _, query = url.partition("?")
        session_id = path.rsplit("/", 1)[-1]
        if method == "DELETE":
            self.queries.append(dict(part.split("=", 1)
                                     for part in query.split("&") if part))
            if session_id not in self.rows:
                return 404, '{"detail":"Session not found"}'
            if self.delete_codes:
                code = self.delete_codes.pop(0)
                if code != 200:
                    return code, '{"detail":"storage_unavailable"}'
            self.rows.pop(session_id)
            self.deleted.append(session_id)
            return 200, '{"ok": true}'
        if session_id in self.rows:
            return 200, json.dumps({"id": session_id, **self.rows[session_id]})
        return 404, '{"detail":"Session not found"}'

    def prompt_rows(self) -> list[str]:
        return [session_id for session_id, row in self.rows.items()
                if row.get("first_prompt") == "Reply with exactly: ok"]


class IconDeployHarness(unittest.TestCase):
    """One fake tenant and the console `deploy_demo_icons.main` writes through.

    No socket, no live tenant: the Webapp console, its `fetch` and the serial
    root transport are all the fake, and the judge's password is a scratch
    file. `verify()` is patched to 0 because the live page measurements have
    their own tests; this harness is about what the deploy writes.
    """

    def setUp(self) -> None:
        self.machine = IconMachine()
        self.scratch = Path(tempfile.mkdtemp(prefix="odile-icons-sessions-"))
        self.addCleanup(shutil.rmtree, self.scratch, True)
        self.password = self.scratch / "judge-pass"
        self.password.write_text("published-demo-password\n", encoding="utf-8")
        patchers = (
            unittest.mock.patch.object(deploy.tenant_console, "Console",
                                       self.machine.console_class()),
            unittest.mock.patch.object(deploy.tenant_console, "fetch", self.machine.fetch),
            unittest.mock.patch.object(deploy.tenant_console.time, "sleep", lambda *_: None),
            unittest.mock.patch.object(deploy, "verify", lambda password: 0),
            # `main` opens the machine's serial console before its first write;
            # left real, the test reaches the live Servury panel.
            unittest.mock.patch.object(deploy.serial_console, "connect",
                                       self.machine.fake_serial_connect),
        )
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        # `main` attaches the root transport process-wide; reset it so the next
        # test does not inherit this one's fake.
        self.addCleanup(deploy.tenant_console.set_root, None)

    def deploy_icons(self) -> int:
        return deploy.main(["--password-file", str(self.password)])


class IconDeploySessionTests(IconDeployHarness):
    """The icons deploy leaves no console session behind (ODL-1042 follow-up).

    The deploy used to open a session before its writes and a second one on
    the reconnect the Caddy restart forces, deleting neither — so every run
    left one or two rows in the judge's sidebar, which
    `docs/ops/OPERATING.md` § *Demo host — a test leaves no session* forbids.
    The subject is `deploy_demo_icons.main` driven against `IconMachine`: no
    socket, no live tenant. On the success path, the raise path and the
    reconnect, every id the run minted is deleted with the row's own fence and
    the row's `GET` answers 404.
    """

    def test_a_converged_run_deletes_the_session_it_opened(self) -> None:
        self.assertEqual(self.deploy_icons(), 0)
        self.assertEqual(self.machine.created, 1)
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertEqual(self.machine.queries[0]["expected_revision"], "8")
        self.assertEqual(self.machine.queries[0]["expected_generation"], "3")
        self.assertEqual(len(self.machine.queries[0]["request_id"]), 32)
        self.assertEqual(set(self.machine.rows), SEED_ROWS)
        self.assertEqual(self.machine.prompt_rows(), [])

    def test_a_run_that_raises_after_the_create_still_deletes(self) -> None:
        self.machine.apply_error = deploy.tenant_console.ConsoleError(
            "apply_demo_icons.py -> code 1: boom")
        with self.assertRaises(deploy.tenant_console.ConsoleError):
            self.deploy_icons()
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertEqual(set(self.machine.rows), SEED_ROWS)
        self.assertEqual(self.machine.prompt_rows(), [])

    def test_the_reconnect_after_the_caddy_restart_deletes_both_sessions(self) -> None:
        self.machine.apply_error = deploy.tenant_console.ConsoleError("the socket closed")
        self.assertEqual(self.deploy_icons(), 0)
        self.assertEqual(self.machine.created, 2)
        self.assertEqual(self.machine.deleted, ["local-probe-1", "local-probe-2"])
        self.assertEqual(set(self.machine.rows), SEED_ROWS)
        self.assertEqual(self.machine.prompt_rows(), [])

    def test_a_reconnect_that_cannot_sign_in_still_deletes_the_first_session(self) -> None:
        """The Caddy restart can leave the host unreachable: the first row still goes.

        The console is recorded before its sign-in, so the console that minted
        `local-probe-1` is closed even though the second one never opened a
        session — the run raises, the row does not survive.
        """
        self.machine.apply_error = deploy.tenant_console.ConsoleError("the socket closed")
        self.machine.connect_failures = [
            None, deploy.tenant_console.ConsoleError("sign-in as 'judge' -> 503")]
        with self.assertRaises(deploy.tenant_console.ConsoleError):
            self.deploy_icons()
        self.assertEqual(self.machine.connect_calls, 2)
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertEqual(set(self.machine.rows), SEED_ROWS)

    def test_a_converge_that_exits_still_deletes(self) -> None:
        """`main`'s own `SystemExit` gates are inside the cleanup too."""
        self.machine.grep = "0"
        with self.assertRaises(SystemExit):
            self.deploy_icons()
        self.assertEqual(self.machine.deleted, ["local-probe-1"])
        self.assertEqual(set(self.machine.rows), SEED_ROWS)
        self.assertEqual(self.machine.prompt_rows(), [])

    def test_a_row_that_survives_the_delete_is_exit_3(self) -> None:
        """The proof is the GET: a delete that leaves the row fails the run."""
        self.machine.delete_codes = [503] * 8
        self.assertEqual(self.deploy_icons(), 3)
        self.assertIn("local-probe-1", self.machine.rows)


class DemoIconsSecondRunWritesNothingTests(IconDeployHarness):
    """A converged machine is quiet: no upload, no restart, every line `same`.

    The deploy carried `templates/verify.html` in `PUTS` while the machine's
    copy is the *converged* page (release page + demo lede + one command
    section), so the raw release page's sha could never match: every run
    uploaded the release page in the loop, `converge_verify_template()` then
    uploaded it again before comparing, and the apply injected both paragraphs
    after that. The final bytes were right — which is why a state-level test
    stayed green — and the machine was rewritten four times a run
    (t_a884d699). `converge_verify_template()` owns the path now; these tests
    drive `main` twice against the fake console and count the machine's
    uploads, not the deploy's opinion of itself.
    """

    def setUp(self) -> None:
        super().setUp()
        # The apply's own convergence, simulated: after
        # `apply_demo_icons.py` runs, the machine's template is the converged
        # page. `DemoIconsKeepsVerifyCommandTests` drives the real apply.
        self.machine.apply_converges = True

    def run_deploy(self) -> str:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(self.deploy_icons(), 0)
        return output.getvalue()

    def test_a_fresh_machine_takes_the_verify_page_once(self) -> None:
        output = self.run_deploy()
        remote = f"{deploy.LIB}/verify.html"
        uploads = [put for put in self.machine.puts if put[1] == remote]
        self.assertEqual(len(uploads), 1, uploads)
        self.assertEqual(uploads[0][0], str(deploy.VERIFY_TEMPLATE),
                         "the upload is the release page the apply injects into")
        self.assertIn(f"{'write':<12} {remote} (", output)

    def test_a_second_run_puts_nothing_and_says_same_for_every_put(self) -> None:
        self.run_deploy()
        uploads = len(self.machine.puts)
        commands = len(self.machine.commands)
        output = self.run_deploy()
        self.assertEqual(len(self.machine.puts), uploads,
                         "a converged run uploaded again")
        for _source, remote, _mode in deploy.PUTS:
            self.assertIn(f"{'same':<12} {remote} (", output)
        self.assertIn(f"{'same':<12} {deploy.LIB}/verify.html (", output,
                      "the converged page is compared, not rewritten")
        self.assertEqual([line for line in output.splitlines()
                          if line.startswith(("write", "would write"))], [],
                         "a converged run wrote to the machine")
        second = self.machine.commands[commands:]
        apply = f"sudo /usr/bin/python3 {deploy.DEMO_LIB}/apply_demo_icons.py"
        self.assertIn(apply, second)
        self.assertNotIn(apply + " --restart", second,
                         "a converged run restarted the page server")


if __name__ == "__main__":
    unittest.main()
