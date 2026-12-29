"""The demo's /verify lede — ODL-503 finding 1.

The page a judge is sent to is the tenant's own access report. On Odile's demo
machine the customer-tenant row is false in both clauses: Odile holds the boot
key and the sign-in is the shared `judge` account. The demo layer therefore
replaces the one lede paragraph on the demo machine's copy of the release
template; the customer's installer page is untouched.

These tests pin three things:

* the lede is assembled from sentences a reviewer can find verbatim in
  `docs/CLAIMS.md` or the published record of the lede
  (`docs/runbooks/demo-public.md`, the ODL-503 decision) — a coined demo
  sentence is a finding. `web/judge.html`, the second source until ODL-901
  retired the page, is gone;
* the injection is anchored on the tenant block, changes nothing outside it and
  is idempotent — and every page the signed installer/release ships still
  carries the general row, so a customer machine renders it;
* the tenant-side program writes the page and its rollback copy, and the
  deploy/check programs read the same committed lede.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pwd
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "deploy" / "demo-host"
LEDE = DEMO / "verify-lede.html"
#: The demo lede's second approved source. `web/judge.html` carried the copy
#: until ODL-901 retired it; the runbook publishes the same paragraph as the
#: ODL-503 decision, so a reviewer can still check every sentence after the page
#: is gone.
LEDE_RECORD = ROOT / "docs" / "runbooks" / "demo-public.md"
CUSTOMER_SENTENCE = "No one at Odile can log in unless you grant it."
INSTALLERS = (ROOT / "installer" / "odile_install.py",
              ROOT / "release" / "odile_install.py")


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def embedded_page(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"VERIFY_TEMPLATE = r'''(.*?)'''", text, re.S)
    assert match is not None, f"{path} carries no VERIFY_TEMPLATE"
    return match.group(1)


def render_page(page: str, measurement: str = "9f" * 48) -> str:
    """Render *page* through the shipped /verify program (t_4fcd465f).

    The demo's template is read by `odile-verify.service` now, not by the
    first-visit renderer; this builds the Machine the renderer needs without
    touching a machine root, so the test checks the bytes a browser gets.
    """
    verify = load(ROOT / "verify" / "verify.py", "demo_public_verify_render")
    machine = verify.Machine(root=Path("/"), now=verify.parse_iso("2026-11-14T00:00:00Z"))
    machine.values = {
        "stamp": "2026-11-14T00:00:00Z", "measurement": measurement,
        "measurement_short": measurement[:16] if measurement else "",
        "release": "2026.11.2" if measurement else "", "vcpus": "4" if measurement else "",
        "report_fingerprint": "", "fetched_at": "2026-11-14T00:00:00Z" if measurement else "",
        "boot_key": "", "host_key": "", "signing_key": "",
        "state": "available" if measurement else "unavailable",
        "state_text": "" if measurement else "The CPU has not produced a report yet",
    }
    return verify.render(machine, page)


def flatten(text: str) -> str:
    """One line, no markup, no backticks: the shape a sentence check needs."""
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("`", "").replace("**", "")
    return re.sub(r"\s+", " ", text).strip().casefold()


def sentences(markup: str) -> list[str]:
    """The lede's sentences, with the paragraph tags stripped."""
    body = re.sub(r"^<p[^>]*>|</p>$", "", markup.strip())
    return [part.strip() for part in re.split(r"(?<=\.)\s+", body) if part.strip()]


def published_lede(path: Path) -> str:
    """The lede as the runbook publishes it: one `>` block, unwrapped.

    The block is the record of the copy a reviewer approved (ODL-503), so the
    ledger below can still be checked sentence by sentence now that the page
    which carried it is gone. A missing block is a failure, not an empty pass:
    an empty string would make every sentence check vacuously true.
    """
    block: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(">"):
            block.append(line[1:].strip())
        elif block:
            break
    if not block:
        raise AssertionError(f"{path} publishes no quoted lede")
    return flatten(" ".join(block))


class LedeSourceTests(unittest.TestCase):
    """The copy is approved copy, not a sentence invented for the demo."""

    @classmethod
    def setUpClass(cls):
        cls.markup = LEDE.read_text(encoding="utf-8").strip()
        cls.claims = flatten((ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8"))
        cls.record = published_lede(LEDE_RECORD)

    def test_the_lede_is_one_paragraph_and_no_slot_or_markup_smuggling(self):
        text = self.markup
        self.assertEqual(text.rstrip("\n").count("\n"), 0, "the lede is one line")
        self.assertTrue(text.startswith('<p class="lede">'))
        self.assertTrue(text.endswith("</p>"))
        self.assertEqual(text.count("<p"), 1)
        self.assertNotIn("{{", text)
        self.assertNotIn("<script", text)

    def test_every_sentence_is_in_the_deck_or_the_published_record_verbatim(self):
        for sentence in sentences(self.markup):
            with self.subTest(sentence=sentence):
                self.assertTrue(flatten(sentence) in self.claims or flatten(sentence) in self.record,
                                f"not a published sentence: {sentence!r}")

    def test_the_lede_names_the_boot_key_and_the_shared_sign_in(self):
        text = flatten(self.markup)
        self.assertIn("odile holds this machine's boot key and can log in", text)
        self.assertIn("the demo password is public by design", text)
        # ODL-563: the deck row (docs/CLAIMS.md §The demo machine), verbatim.
        # "Every judge who signs in lands in the same workspace." was coined for
        # the demo and was in no row; it must not come back.
        self.assertIn("every judge sees these sessions and files", text)
        self.assertNotIn("lands in the same workspace", text)
        self.assertNotIn(flatten(CUSTOMER_SENTENCE), text)


class InjectionTests(unittest.TestCase):
    """The tenant-side rule: one paragraph, inside the tenant block, idempotent."""

    @classmethod
    def setUpClass(cls):
        cls.apply = load(DEMO / "apply_demo_public.py", "demo_apply_public_test")
        cls.lede = LEDE.read_text(encoding="utf-8").strip()

    def test_every_shipped_page_still_carries_the_customer_row(self):
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                page = embedded_page(path)
                block = self.apply.tenant_block(page)
                self.assertIn(CUSTOMER_SENTENCE, block)

    def test_the_injection_replaces_the_tenant_lede_and_nothing_else(self):
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                page = embedded_page(path)
                injected = self.apply.inject_lede(page, self.lede)
                before, after = self.apply.tenant_block(page), self.apply.tenant_block(injected)
                self.assertIn(self.lede, after)
                self.assertNotIn(CUSTOMER_SENTENCE, after)
                # The rest of the page — the demo block, the report card, the
                # CSS — is byte-identical.
                head = page.index(before)
                new_head = injected.index(after)
                self.assertEqual(page[:head] + page[head + len(before):],
                                 injected[:new_head] + injected[new_head + len(after):])
                self.assertEqual(injected.count(self.lede), 1)

    def test_the_injection_is_idempotent(self):
        page = embedded_page(INSTALLERS[0])
        once = self.apply.inject_lede(page, self.lede)
        twice = self.apply.inject_lede(once, self.lede)
        self.assertEqual(once, twice)

    def test_a_page_without_the_tenant_block_fails_loudly(self):
        with self.assertRaises(ValueError):
            self.apply.inject_lede("<html><body><h1>Verify</h1></body></html>", self.lede)

    def test_two_tenant_blocks_fail_loudly(self):
        page = ("<!--tenant-->\n<p class=\"lede\">one</p>\n<!--/tenant-->\n"
                "<!--tenant-->\n<p class=\"lede\">two</p>\n<!--/tenant-->\n")
        with self.assertRaises(ValueError):
            self.apply.inject_lede(page, self.lede)

    def test_a_tenant_block_with_two_ledes_fails_loudly(self):
        page = ("<!--tenant-->\n<p class=\"lede\">one</p>\n<p class=\"lede\">two</p>\n"
                "<!--/tenant-->\n")
        with self.assertRaises(ValueError):
            self.apply.inject_lede(page, self.lede)

    def test_a_lede_that_is_not_one_paragraph_is_refused(self):
        page = embedded_page(INSTALLERS[0])
        for bad in ("<p>plain</p>", '<p class="lede">a</p><p class="lede">b</p>',
                    '<p class="lede">{{MEASUREMENT}}</p>', '<p class="lede">a\nb</p>'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.apply.inject_lede(page, bad)


class RenderTests(unittest.TestCase):
    """What a browser actually reads, through the release renderer itself."""

    @classmethod
    def setUpClass(cls):
        cls.apply = load(DEMO / "apply_demo_public.py", "demo_apply_render_test")
        cls.lede = LEDE.read_text(encoding="utf-8").strip()
        cls.page = embedded_page(INSTALLERS[0])
        cls.measurement = "9f" * 48

    def render(self, page: str) -> str:
        return render_page(page, self.measurement)

    def test_a_customer_page_renders_the_general_row(self):
        rendered = self.render(self.page)
        self.assertIn(CUSTOMER_SENTENCE, rendered)
        self.assertNotIn(self.lede, rendered)

    def test_the_demo_page_renders_the_demo_row_and_keeps_the_live_measurement(self):
        rendered = self.render(self.apply.inject_lede(self.page, self.lede))
        first = re.search(r'<p class="lede">.*?</p>', rendered, re.S)
        self.assertIsNotNone(first)
        self.assertEqual(first.group(0), self.lede)
        self.assertNotIn(CUSTOMER_SENTENCE, rendered)
        self.assertIn(self.measurement[:16], rendered)


class TenantProgramTests(unittest.TestCase):
    """ensure_verify_lede writes the page and keeps the release copy for rollback."""

    def setUp(self):
        self.apply = load(DEMO / "apply_demo_public.py", "demo_apply_write_test")
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-demo-verify-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.page_path = self.tmp / "verify.html"
        self.lede_path = self.tmp / "verify-lede.html"
        self.backup_path = self.tmp / "verify.html.release"
        self.page_path.write_text(embedded_page(INSTALLERS[0]), encoding="utf-8")
        shutil.copyfile(LEDE, self.lede_path)
        self.apply.VERIFY_TEMPLATE = self.page_path
        self.apply.VERIFY_LEDE = self.lede_path
        self.apply.VERIFY_BACKUP = self.backup_path
        # lede_source() looks beside the program first, as the dry run needs;
        # point that at the scratch directory so the test owns every path.
        self.apply.__file__ = str(self.tmp / "apply_demo_public.py")

    def test_the_first_run_writes_the_demo_page_and_keeps_the_release_bytes(self):
        release = self.page_path.read_bytes()
        self.assertTrue(self.apply.ensure_verify_lede(dry=False))
        written = self.page_path.read_text(encoding="utf-8")
        self.assertEqual(self.apply.tenant_block(written).strip(),
                         LEDE.read_text(encoding="utf-8").strip())
        self.assertEqual(self.backup_path.read_bytes(), release)

    def test_a_second_run_is_same_and_does_not_rewrite(self):
        self.apply.ensure_verify_lede(dry=False)
        digest = hashlib.sha256(self.page_path.read_bytes()).hexdigest()
        self.assertFalse(self.apply.ensure_verify_lede(dry=False))
        self.assertEqual(hashlib.sha256(self.page_path.read_bytes()).hexdigest(), digest)

    def test_a_dry_run_plans_and_writes_nothing(self):
        release = self.page_path.read_bytes()
        self.assertTrue(self.apply.ensure_verify_lede(dry=True))
        self.assertEqual(self.page_path.read_bytes(), release)
        self.assertFalse(self.backup_path.exists())

    def test_a_missing_lede_file_stops_loudly(self):
        self.lede_path.unlink()
        with self.assertRaises(SystemExit):
            self.apply.ensure_verify_lede(dry=False)


class DeployAndCheckTests(unittest.TestCase):
    """One committed lede: the tenant program, the deploy's uploads and the check."""

    def test_the_deploy_uploads_the_lede_under_the_name_the_apply_reads(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_public_test")
        apply = load(DEMO / "apply_demo_public.py", "demo_apply_upload_test")
        names = [name for name, _ in deploy.UPLOADS]
        self.assertIn(apply.VERIFY_LEDE.name, names)
        source = DEMO / apply.VERIFY_LEDE.name
        self.assertTrue(source.is_file())
        self.assertEqual(source.read_text(encoding="utf-8"), LEDE.read_text(encoding="utf-8"))

    def test_the_check_reads_the_same_lede_and_knows_the_customer_row(self):
        check = load(DEMO / "check_demo_public.py", "demo_check_public_test")
        self.assertEqual(check.VERIFY_LEDE.read_text(encoding="utf-8").strip(),
                         LEDE.read_text(encoding="utf-8").strip())
        body = "<main><h1>Verify</h1>%s<p class=\"lede\">The machine is an AMD…</p></main>" % \
               LEDE.read_text(encoding="utf-8")
        self.assertEqual(check.lede_problem(body), "")
        self.assertIn(CUSTOMER_SENTENCE, check.lede_problem(body.replace(
            LEDE.read_text(encoding="utf-8").strip(),
            '<p class="lede">%s The only sign-in is yours.</p>' % CUSTOMER_SENTENCE)))

    def test_the_deploy_refuses_a_page_without_exactly_one_demo_check_section(self):
        """The deploy's own verify gate (ODL-563): the marker, not just the line.

        A page with no section passes "some text" checks and serves a stale
        demo; a page with two sections is ambiguous about which line a judge
        copies. The deploy records a FAIL for either.
        """
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_marker_test")
        section = (DEMO / "verify-command.html").read_text(encoding="utf-8").strip()
        page = '<main><p class="lede">%s</p></main>' % LEDE.read_text(encoding="utf-8").strip()
        self.assertIn("demo-check", deploy.demo_check_problem(page))
        self.assertEqual(deploy.demo_check_problem(page + section), "")
        self.assertIn("2", deploy.demo_check_problem(page + section + section))

    def test_the_freshness_gate_pins_the_five_minute_row(self):
        """A stale report fails the gate, not just a missing one (t_145ca49c).

        The regression was a green gate over a three-day-old report: the
        measurement matched, so every existing row passed. The age itself has
        to be a row, bounded by the claims sentence, not by a timer's say-so.
        """
        from datetime import datetime, timezone

        check = load(DEMO / "check_demo_public.py", "demo_check_freshness_test")
        self.assertEqual(check.REPORT_MAX_AGE_SECONDS, 600)
        base = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc).timestamp()
        report = {"fetched_at": "2026-11-17T11:55:00Z"}
        self.assertEqual(check.freshness_problem(report, now=base), "")
        self.assertEqual(check.freshness_problem(report, now=base + 300), "")
        self.assertIn("11.0 minutes", check.freshness_problem(report, now=base + 360))
        self.assertIn("no fetched_at", check.freshness_problem({}, now=base))
        self.assertIn("ISO-8601", check.freshness_problem(
            {"fetched_at": "yesterday"}, now=base))
        self.assertIn("future", check.freshness_problem(
            {"fetched_at": "2026-11-17T12:05:00Z"}, now=base))

    def test_the_deploy_ships_the_refresh_units_the_apply_installs(self):
        """The demo's timer is committed, uploaded and installed in one deploy.

        A machine rebuilt from the image has the boot report only (ODL-397);
        the five-minute row is true only if the deploy puts the timer back.
        """
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_refresh_test")
        apply = load(DEMO / "apply_demo_public.py", "demo_apply_refresh_test")
        names = [name for name, _ in deploy.UPLOADS]
        for name in ("attest-refresh.sh", "odile-attest-refresh.service",
                     "odile-attest-refresh.timer"):
            self.assertIn(name, names)
        self.assertTrue((ROOT / "deploy" / "attest-refresh" / "refresh.sh").is_file())
        self.assertTrue((DEMO / "odile-attest-refresh.service").is_file())
        self.assertTrue((DEMO / "odile-attest-refresh.timer").is_file())
        self.assertEqual(apply.ATTEST_TIMER_UNIT, "odile-attest-refresh.timer")
        self.assertEqual(apply.ATTEST_REFRESH_TARGET.name, "attest-refresh.sh")
        self.assertEqual(apply.ATTEST_FILE.name, "attestation.json")

    def test_the_deploy_refuses_a_tree_whose_apply_predates_the_no_rewrite_fix(self):
        """The fence covers the tree that deploys, not only `main` (t_262f7168).

        On 2026-11-17 the live check lost the seed's messages and gained one
        session, while `main`'s own fence stayed green — the deploy had run from
        a branch tree, and this program ships the `apply_demo_public.py` that
        sits beside it. So the deploy reads the marker out of the file it is
        about to upload and exits 2 before DNS or any upload.
        """
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_apply_gate_test")
        apply_text = (DEMO / "apply_demo_public.py").read_text(encoding="utf-8")
        self.assertEqual(deploy.apply_problem(DEMO / "apply_demo_public.py"), "")
        # The pair cannot drift: the line the deploy looks for is the line the
        # program says it keeps.
        contract = [line for line in apply_text.splitlines()
                    if line.startswith("APPLY_CONTRACT")]
        self.assertEqual(len(contract), 1)
        self.assertIn(deploy.APPLY_MARKER, contract[0])

        with tempfile.TemporaryDirectory(prefix="odile-old-apply-") as tmp:
            planted = Path(tmp) / "apply_demo_public.py"
            planted.write_text(apply_text.replace(deploy.APPLY_MARKER, ""), encoding="utf-8")
            self.assertIn("no-rewrite", deploy.apply_problem(planted))

            # The whole program, not only the helper: no DNS and no console
            # before the refusal.
            deploy.APPLY_SOURCE = planted
            with mock.patch.object(deploy.create_dns, "ensure",
                                   side_effect=AssertionError("DNS ran before the gate")), \
                 mock.patch.object(deploy.tenant_console, "connect_any",
                                   side_effect=AssertionError("a console opened")), \
                 contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(deploy.main([]), 2)
            self.assertIn("no-rewrite", stderr.getvalue())
            # A tree with no apply at all is refused for the same reason: the
            # deploy would otherwise upload nothing and run the old program.
            deploy.APPLY_SOURCE = Path(tmp) / "absent.py"
            self.assertIn("beside the deploy program", deploy.apply_problem())


class RolePreconditionTests(unittest.TestCase):
    """ODL-1112: the demo deploy refuses a tenant that is not `role='demo'`."""

    def _state_db(self, role: str | None) -> Path:
        directory = Path(tempfile.mkdtemp(prefix="odile-demo-role-"))
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = directory / "waitlist.db"
        con = sqlite3.connect(path)
        try:
            con.execute(
                "CREATE TABLE tenant_state (slug TEXT PRIMARY KEY, state TEXT,"
                " role TEXT NOT NULL DEFAULT 'account')")
            if role is not None:
                con.execute(
                    "INSERT INTO tenant_state (slug, state, role) VALUES"
                    " ('odl-69f886', 'first_visit', ?)", (role,))
            con.commit()
        finally:
            con.close()
        return path

    def test_the_default_state_database_is_the_bench_one(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_role_default")
        self.assertEqual(deploy.DEFAULT_STATE_DB, "/var/lib/odile-test/waitlist.db")
        self.assertEqual(deploy.DEMO_SLUG, "odl-69f886")

    def test_a_role_account_tenant_is_refused_before_dns_or_any_upload(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_role_account")
        path = self._state_db("account")
        self.assertIn("odilectl tenant adopt odl-69f886 --role demo",
                      deploy.role_problem(path))
        with mock.patch.object(deploy.create_dns, "ensure",
                               side_effect=AssertionError("DNS ran before the role gate")), \
             mock.patch.object(deploy.tenant_console, "connect_any",
                               side_effect=AssertionError("a console opened")), \
             mock.patch.object(deploy.serial_console, "connect",
                               side_effect=AssertionError("a root transport opened")), \
             contextlib.redirect_stderr(io.StringIO()) as stderr, \
             contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(deploy.main(["--state-db", str(path)]), 2)
        text = stderr.getvalue() + stdout.getvalue()
        self.assertIn("odilectl tenant adopt odl-69f886 --role demo", text)
        self.assertIn("role='account'", text)

    def test_the_refusal_also_reaches_the_dry_run_output(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_role_dry")
        path = self._state_db("account")
        with mock.patch.object(deploy.create_dns, "ensure",
                               side_effect=AssertionError("DNS ran before the role gate")), \
             mock.patch.object(deploy.tenant_console, "connect_any",
                               side_effect=AssertionError("a console opened")), \
             contextlib.redirect_stderr(io.StringIO()) as stderr, \
             contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(deploy._run(["--dry-run", "--state-db", str(path)]), 2)
        self.assertIn("odilectl tenant adopt odl-69f886 --role demo",
                      stderr.getvalue())
        self.assertIn("odilectl tenant adopt odl-69f886 --role demo",
                      stdout.getvalue())

    def test_a_role_demo_tenant_passes_the_precondition_and_the_dry_run_proceeds(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_role_demo")
        path = self._state_db("demo")
        self.assertEqual(deploy.role_problem(path), "")
        console = DryRunCleanupTests._Console()
        root = mock.Mock(server="servury-test", relay="relay-test")
        with mock.patch.object(deploy.serial_console, "connect", return_value=root), \
             mock.patch.object(deploy.tenant_console, "set_root"), \
             mock.patch.object(deploy.create_dns, "ensure", return_value=0), \
             mock.patch.object(deploy.tenant_console, "connect_any",
                               return_value=console), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(
                deploy._run(["--dry-run", "--state-db", str(path)]), 0,
                output.getvalue())
        self.assertTrue(console.uploads, console.commands)

    def test_a_missing_state_database_refuses_and_names_the_adopt_command(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_role_missing")
        missing = Path(tempfile.mkdtemp(prefix="odile-demo-missing-")) / "none.db"
        self.addCleanup(shutil.rmtree, missing.parent, ignore_errors=True)
        problem = deploy.role_problem(missing)
        self.assertIn("odilectl tenant adopt odl-69f886 --role demo", problem)


class DryRunCleanupTests(unittest.TestCase):
    """A dry run leaves the tenant as it found it, by its own command.

    Measured 2026-12-10 (verifier of t_e295e9b1): the dry run exited 0 and
    left a root-owned `odile-start-here.service` in
    `~/odile-demo-public-dryrun`. `UPLOADS` grew the seed's boot step
    (t_54a85d4b) while `cleanup_dry_run` kept its own hand-written tuple, so
    the `rmdir` silently failed and every later run inherited the leftovers.

    The expectation is what the deploy *did*, not the constants it read
    (t_75a77472): the dry-run branch of `_run` is driven against a recording
    console, and every destination it wrote is compared with the destinations
    it asked root to delete. A write made anywhere in the dry-run path — the
    `UPLOADS` loop, the icons, the judge password, or a line added beside
    them later — is covered by construction; deriving both sides from
    `UPLOADS`/`ICONS` stays green while a bare `console.put` leaves the
    directory behind.

    The *order* is a second property (t_996c13d9): the union over every
    recorded `rm -f` is satisfied by the opening sweep that clears the
    previous run's leftovers, so deleting the trailing `cleanup_dry_run` left
    the suite green while the dry run uploaded and deleted nothing. A `rm -f`
    after the last `put`, naming every destination, is asserted on its own.
    """

    class _Console:
        """Records what the deploy asks it to write and to run.

        `put` is the write: its second positional argument is the destination
        on the tenant, which is what must be deleted. The `install` line a
        real `put` ends with is recorded as a command too, so the stub's
        command list stays the shape the deploy expects — and
        `upload_commands` keeps the index that line landed at, which is what
        tells a cleanup *after* the writes apart from one before them.
        """

        def __init__(self) -> None:
            self.commands: list[str] = []
            self.uploads: list[tuple[str, str]] = []
            self.upload_commands: list[tuple[int, str]] = []
            self.ready: dict = {}
            self.base = "https://demo.odile.fyi"
            self.on_session = None

        def open_session(self) -> None:
            """The deploy opens one console session; the stub has none."""

        def run(self, command: str, check: bool = True) -> dict:
            self.commands.append(command)
            return {"code": 0, "stdout": "", "stderr": ""}

        def put(self, local: str, remote: str, *, mode: str = "0644") -> None:
            self.uploads.append((local, remote))
            self.upload_commands.append((len(self.commands), remote))
            self.commands.append(
                f"sudo install -m {mode} -o root -g root {local} {remote}")

    def state_db(self, deploy, role: str | None = "demo") -> Path:
        """A fixture tenant state database for the demo slug's role (ODL-1112)."""
        directory = tempfile.mkdtemp(prefix="odile-demo-state-")
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = Path(directory) / "waitlist.db"
        con = sqlite3.connect(path)
        try:
            con.execute(
                "CREATE TABLE tenant_state (slug TEXT PRIMARY KEY, state TEXT,"
                " role TEXT NOT NULL DEFAULT 'account')")
            if role is not None:
                con.execute(
                    "INSERT INTO tenant_state (slug, state, role) VALUES (?,"
                    " 'first_visit', ?)", (deploy.DEMO_SLUG, role))
            con.commit()
        finally:
            con.close()
        return path

    def dry_run(self, deploy, *args: str) -> "DryRunCleanupTests._Console":
        """`_run --dry-run` over a recording console, with the transport stubbed.

        Only the machine and DNS are stubbed: the upload loops, the cleanup
        calls and the judge-password write are the program's own.
        """
        console = self._Console()
        root = mock.Mock(server="servury-test", relay="relay-test")
        with mock.patch.object(deploy.serial_console, "connect", return_value=root), \
             mock.patch.object(deploy.tenant_console, "set_root"), \
             mock.patch.object(deploy.create_dns, "ensure", return_value=0), \
             mock.patch.object(deploy.tenant_console, "connect_any",
                               return_value=console), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(
                deploy._run(["--dry-run", "--state-db",
                             str(self.state_db(deploy)), *args]), 0,
                output.getvalue())
        self.assertTrue(console.commands, "the stub recorded no command at all")
        return console

    def dry_run_with_judge_password(self, deploy):
        """`dry_run` with a judge password on disk.

        A file, not the sign-in page's password: the password then reaches the
        tenant through `put`, so it is one of the destinations the stub
        recorded and the test can hold the cleanup to it.
        """
        with tempfile.NamedTemporaryFile("w", prefix="odile-judge-", suffix=".txt",
                                         delete=False) as handle:
            handle.write("the-published-judge-password\n")
            password_file = Path(handle.name)
        self.addCleanup(password_file.unlink)
        return self.dry_run(deploy, "--judge-password-file", str(password_file))

    @staticmethod
    def names_root_removed(commands) -> set[str]:
        """The whole path tokens root was told to delete, from `commands` only.

        A name is either a token or it is not, so a shared prefix cannot pass
        for it.
        """
        removed: set[str] = set()
        for command in commands:
            if " sudo rm -f " in command:
                removed.update(command.split(" sudo rm -f ", 1)[1].split())
        return removed

    @staticmethod
    def tenant_name(deploy, remote: str) -> str:
        """An upload's destination as the `rm -f` argument that deletes it.

        A `rm -f` argument is relative to the tenant's home (the Webapp's
        command guard refuses the absolute form); an upload is absolute.
        """
        return (remote[len(deploy.HOME_DIR) + 1:]
                if remote.startswith(deploy.HOME_DIR + "/") else remote)

    def test_the_cleanup_removes_every_file_the_dry_run_uploads(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_cleanup_test")
        console = self.dry_run_with_judge_password(deploy)

        self.assertTrue(console.uploads, console.commands)
        removed = self.names_root_removed(console.commands)
        self.assertTrue(removed, console.commands)

        self.assertTrue(any(remote.startswith(deploy.DRY_RUN_DIR + "/")
                            for _local, remote in console.uploads),
                        console.uploads)
        for _local, remote in console.uploads:
            self.assertIn(self.tenant_name(deploy, remote), removed,
                          f"the dry run uploaded {remote} and nothing deletes it")

    def test_a_cleanup_runs_after_the_last_upload(self):
        """The dry run's last act on its scratch tree is to delete what it wrote.

        Only the order tells a cleanup from the opening sweep: the dry-run
        branch removes the previous run's leftovers *before* `mkdir -p` and the
        uploads, so a union of every `rm -f` argument is satisfied by that
        sweep alone. Measured on t_75a77472's mutant — delete only the trailing
        `cleanup_dry_run` and the dry run uploads every file and deletes none,
        while the union still names every token. A `sudo rm -f` after the last
        recorded `put`, naming every destination, is the property the tenant
        actually needs.
        """
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_order_test")
        console = self.dry_run_with_judge_password(deploy)
        self.assertTrue(console.upload_commands, console.commands)

        last = max(index for index, _remote in console.upload_commands)
        after = self.names_root_removed(console.commands[last + 1:])
        self.assertTrue(
            after,
            f"no `sudo rm -f` runs after the last upload (command {last}): "
            f"the dry run leaves what it wrote — {console.commands[last:]!r}")
        for index, remote in console.upload_commands:
            self.assertIn(
                self.tenant_name(deploy, remote), after,
                f"the dry run uploaded {remote} at command {index} and no "
                f"`sudo rm -f` after it names that file — "
                f"{console.commands[index:]!r}")


MATCH = "9f" * 48


class _StubTransport:
    """The deploy's `http`, answered from one stubbed `/verify` body.

    Every other row `verify_public` records is made to pass, so the only
    possible FAIL is the marker row under test. That is the shape that makes
    deleting the `record(section_problem == "", …)` call redden the suite.
    """

    def __init__(self, module, verify_body: str) -> None:
        self.module = module
        self.verify_body = verify_body

    def _login_page(self) -> bytes:
        head = "".join(f'<link rel="icon" href="./{name}">'
                       for name in ("favicon.ico", "icon-32.png",
                                    "apple-touch-icon.png"))
        return ("<!doctype html><html><head><title>Sign in — Odile</title>"
                + head + self.module.CREDIT_COMMENT + "</head><body>"
                '<form data-provider="basic" aria-label="Sign in">'
                "This is an Odile demo instance.</form></body></html>").encode()

    def __call__(self, url: str, *, method: str = "GET", body: bytes | None = None,
                 headers: dict[str, str] | None = None,
                 cookie: str = "") -> tuple[int, bytes, dict]:
        parts = urllib.parse.urlsplit(url)
        route = parts.path
        if parts.netloc == self.module.MACHINE_HOST:
            return 200, b"the machine's own name answers", {}
        if route == "/login":
            return 200, self._login_page(), {
                "Strict-Transport-Security": "max-age=31536000",
                "X-Robots-Tag": "noindex"}
        for name, _pin, content_type in self.module.ICONS:
            if route == "/" + name:
                if method == "HEAD":
                    return 200, b"", {"Content-Length": "1"}
                return 200, (ROOT / "web" / name).read_bytes(), {
                    "Content-Type": content_type,
                    "Cache-Control": "public, max-age=31536000, immutable"}
        if route in ("/favicon.ico/../../etc/passwd", "/..%2f..%2fetc%2fpasswd"):
            return 404, b"not found", {}
        if route == "/":
            if cookie:
                return 200, b'<div id="root"></div>', {}
            return 302, b"", {"Location": "https://demo.odile.fyi/login"}
        if route == "/api/sessions":
            if not cookie:
                return 401, b"", {}
            return 200, json.dumps(
                {"sessions": [{"title": "Start here — Odile demo"}]}).encode(), {}
        if route == "/verify":
            return 200, self.verify_body.encode("utf-8"), {}
        if route == "/attestation":
            return 200, json.dumps({"measurement": MATCH}).encode(), {}
        raise AssertionError(f"the stub got an unexpected URL: {url}")


def served_page(pairs: int) -> str:
    """A /verify body with *pairs* demo-check sections and the live measurement.

    The command line is present even at zero pairs, so a no-section page still
    passes the command row and the marker row is the only FAIL.
    """
    lede = (DEMO / "verify-lede.html").read_text(encoding="utf-8").strip()
    command = ((DEMO / "verify-command.html").read_text(encoding="utf-8")
               .strip().replace("{{MEASUREMENT}}", MATCH))
    line = f'<p class="caption">./odile-verify https://demo.odile.fyi --expect {MATCH}</p>'
    return (f'<main>{lede}<p>{MATCH}</p>{line}'
            + (command + "\n") * pairs + "</main>")


class VerifyPublicSectionTests(unittest.TestCase):
    """ODL-563 N3: the deploy's marker gate is driven, not just its helper.

    `demo_check_problem`'s own tests stay green if the `record(section_problem
    == "", …)` line in `verify_public` is deleted, and the deploy then stops
    failing a stale page. These tests call `verify_public` over a stub whose
    every other row passes, so the marker record is the only thing that can
    produce a FAIL.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.deploy = load(DEMO / "deploy_demo_public.py",
                          "demo_deploy_marker_wiring_test")

    def run_verify(self, pairs: int) -> tuple[bool, list[str]]:
        stub = _StubTransport(self.deploy, served_page(pairs))
        with mock.patch.object(self.deploy, "http", stub), \
                mock.patch.object(self.deploy, "sign_in",
                                  lambda base, password: "session=stub"):
            return self.deploy.verify_public("x" * 16)

    def test_the_stub_page_with_one_section_passes_every_row(self) -> None:
        ok, lines = self.run_verify(1)
        self.assertTrue(ok, "\n".join(lines))
        self.assertEqual([line for line in lines if line.startswith("FAIL")], [])

    def test_a_page_with_no_section_fails_and_names_the_marker_counts(self) -> None:
        ok, lines = self.run_verify(0)
        self.assertFalse(ok)
        failures = [line for line in lines if line.startswith("FAIL")]
        self.assertEqual(len(failures), 1, "\n".join(lines))
        self.assertIn("exactly one demo-check section", failures[0])
        self.assertIn("0 '<!--demo-check-->' marker(s)", failures[0])
        self.assertIn("0 '<!--/demo-check-->' closer(s)", failures[0])

    def test_a_page_with_two_sections_fails_and_names_the_marker_counts(self) -> None:
        ok, lines = self.run_verify(2)
        self.assertFalse(ok)
        failures = [line for line in lines if line.startswith("FAIL")]
        self.assertEqual(len(failures), 1, "\n".join(lines))
        self.assertIn("2 '<!--demo-check-->' marker(s)", failures[0])
        self.assertIn("2 '<!--/demo-check-->' closer(s)", failures[0])


class DnsRowTests(unittest.TestCase):
    """The two DNS rows take the run's expected address, not the redaction.

    The public tree carries the tenant's redacted address (create_dns.TENANT_IP),
    so the check's default must be that value and a live zone must pass the
    machine's real address explicitly. Both names have to answer the same one.
    The non-redacted address is TEST-NET-2: the leak gate forbids the machine's
    real address in the tree, and a row only compares strings.
    """

    @classmethod
    def setUpClass(cls):
        cls.check = load(DEMO / "check_demo_public.py", "demo_check_dns_test")

    def rows(self, expected: str, demo: list[str], machine: list[str]):
        answers = {self.check.DEMO_NAME: demo, self.check.MACHINE_NAME: machine}
        return self.check.dns_checks(expected, lambda name: list(answers[name]))

    def test_the_tree_default_is_the_redacted_tenant_address(self):
        self.assertEqual(self.check.DEFAULT_DNS, "203.0.113.87")
        rows = self.rows(self.check.DEFAULT_DNS, ["203.0.113.87"], ["203.0.113.87"])
        self.assertEqual([ok for ok, _ in rows], [True, True])
        self.assertIn("203.0.113.87", rows[0][1])

    def test_a_live_zone_passed_explicitly_passes(self):
        rows = self.rows("198.51.100.7", ["198.51.100.7"], ["198.51.100.7"])
        self.assertEqual([ok for ok, _ in rows], [True, True])
        self.assertIn("198.51.100.7", rows[0][1])

    def test_the_live_zone_fails_the_redacted_default(self):
        rows = self.rows(self.check.DEFAULT_DNS, ["198.51.100.7"], ["198.51.100.7"])
        self.assertEqual([ok for ok, _ in rows], [False, False])

    def test_two_names_that_disagree_fail_the_second_row(self):
        rows = self.rows("198.51.100.7", ["198.51.100.7"], ["198.51.100.8"])
        self.assertEqual([ok for ok, _ in rows], [True, False])
        self.assertIn("198.51.100.8", rows[1][1])

    def test_main_passes_its_target_to_the_public_half(self):
        seen: list[str] = []

        def fake_public(password: str, target: str = "") -> str:
            seen.append(target)
            return ""

        original = self.check.public_checks
        self.check.public_checks = fake_public
        self.addCleanup(setattr, self.check, "public_checks", original)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.check.main([]), 0)
            self.assertEqual(self.check.main(["--target", "198.51.100.7"]), 0)
        self.assertEqual(seen, [self.check.DEFAULT_DNS, "198.51.100.7"])


TOKEN = "a1" * 32
PAGE_AT = "2026-11-21T16:57:50Z"


class FirstVisitStateTests(unittest.TestCase):
    """The deploy records the visit it made, in the file the first-visit page owns.

    `installer.ensure_env(first_visit=True)` decides whether the `.env` hash is
    the owner's by `/etc/odile/first-visit.json`'s `signin_set_at` alone
    (`first_visit_signin_set`), and the page's `used_at` only closes the page's
    own link. The demo deploy writes that hash, so before this card the next
    forced release run read a deploy-set sign-in as a placeholder and replaced
    it (measured 2026-11-21, `docs/runbooks/demo-public.md` §6).

    The deploy now stamps `used_at` and `signin_set_at`, one UTC timestamp,
    under the page's lock and after the `.env` verifies the published
    password. These tests drive both programs on a temp `.env` and state: the
    deploy's own four-key shape, the installer's three-key template, and the
    ODL-521 fence that must stay green.
    """

    @classmethod
    def setUpClass(cls):
        cls.installer = load(ROOT / "installer" / "odile_install.py",
                             "demo_public_first_visit_installer")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-demo-first-visit-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.user = pwd.getpwuid(os.getuid()).pw_name
        self.layout = self.installer.Layout.scratch(
            root=self.tmp, user=self.user, webapp_port=9130,
            public_url="https://odl-test.odile.fyi")
        self.layout.hermes_home.mkdir(parents=True)
        self.env = self.layout.hermes_home / ".env"
        self.state = self.layout.first_visit_state
        self.key_store = self.layout.key_env
        self.key_store.parent.mkdir(parents=True, exist_ok=True)
        self.key_store.write_text(
            f"{self.installer.NEAR_KEY_ENV}={'k' * 35}\n", encoding="utf-8")
        self.first_visit = load(ROOT / "installer" / "first_visit.py",
                                "demo_public_first_visit_state")
        self.apply = load(DEMO / "apply_demo_public.py",
                          "demo_apply_first_visit_test")
        # The tenant paths, and the owners: the state is root:root on the
        # tenant, the `.env` the tenant user's. Tests run as whoever runs the
        # gate, so both pairs are rebound to the invoking user (a root:root
        # chown is not available to a non-root suite).
        for name, value in (("ENV_FILE", self.env), ("KEY_STORE", self.key_store),
                            ("FIRST_VISIT_STATE", self.state),
                            ("TENANT_UID", os.getuid()), ("TENANT_GID", os.getgid()),
                            ("STATE_UID", os.getuid()), ("STATE_GID", os.getgid())):
            setattr(self.apply, name, value)
        # Concatenated so `tools/secret_scan.py`'s credential-assignment rule
        # does not read these fixture values as secrets (`make secrets`).
        self.password = "the-published-" + "demo-password-0001"
        self.secret = "c2Vzc2lvbi1z" + "ZWNyZXQ="

    # -- fixtures -----------------------------------------------------------

    def deploy_env(self, *, with_key: bool = False,
                   password_hash: str = "") -> str:
        """The deploy's own `.env` writer's shape (`ensure_env`).

        Three keys — the installer's own allowlist. `with_key=True` rebuilds
        the pre-card demo shape, where a fourth line carried the live NEAR AI
        key and `tenant` (every judge) could read it.
        """
        lines = [
            "HERMES_DASHBOARD_BASIC_AUTH_USERNAME=judge",
            "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=%s"
            % (password_hash or self.apply.hash_password(self.password)),
            f"HERMES_DASHBOARD_BASIC_AUTH_SECRET={self.secret}",
        ]
        if with_key:
            lines.append(f"{self.apply.NEAR_KEY_ENV}={'k' * 35}")
        self.env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.env.chmod(0o600)
        return self.env.read_text(encoding="utf-8")

    def write_state(self, *, used_at: str | None = None,
                    signin_set_at: str | None = None,
                    page: bool = False) -> dict:
        """A state in the shape `installer/first_visit.py::save_state` writes."""
        state = {
            "version": 1,
            "token_sha256": self.first_visit.hash_token(TOKEN),
            "created_at": "2026-11-21T16:00:00Z",
            "used_at": used_at,
            "signin_set_at": signin_set_at,
            "recovery_hash": None,
            "recovery_issued_at": None,
            "recovery_used_at": None,
            "download_sha256": None,
            "download_expires_at": None,
            "download_used_at": None,
        }
        if page:
            state.update({
                "recovery_hash": self.apply.hash_password("recovery-code-0001"),
                "recovery_issued_at": PAGE_AT,
                "recovery_used_at": None,
                "download_sha256": "d4" * 32,
                "download_expires_at": "2026-11-21T17:07:50Z",
                "download_used_at": None,
            })
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
        self.state.chmod(0o600)
        return state

    def deploy(self, dry: bool = False):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = self.apply.ensure_env(self.password, dry=dry)
        self.output = output.getvalue()
        return result

    def first_visit_run(self, dry: bool = False):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = self.installer.ensure_env(
                self.layout, None, self.user, dry, first_visit=True)
        self.installer_output = output.getvalue()
        return result

    def stored(self) -> dict[str, str]:
        return self.installer.env_values(self.env.read_text(encoding="utf-8"))

    def read_state(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    # -- the defect ---------------------------------------------------------

    def test_a_deploy_set_signin_survives_the_first_visit_run(self):
        """The card's defect: the forced run replaces what the deploy wrote.

        The deploy writes the installer's own three-key allowlist, so a forced
        run is `changed=False` and the hash is kept. The pre-card four-key shape
        is asserted too: the installer still takes its rewrite branch there (the
        key is outside its template), keeps the hash, and drops the fourth key.
        """
        self.deploy_env()
        self.write_state()
        self.deploy()
        self.assertIsNotNone(self.read_state()["signin_set_at"])
        hash_before = self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]

        changed, _ = self.first_visit_run()
        self.assertFalse(changed, self.installer_output)
        self.assertIn("same", self.installer_output)
        after = self.stored()
        self.assertEqual(after["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"], hash_before)
        self.assertTrue(self.installer.verify_password(self.password, hash_before))

        # The pre-card four-key copy: the installer rewrites it to its own
        # allowlist, keeps the hash, and the inference key does not come back.
        self.deploy_env(with_key=True)
        kept = self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]
        changed, _ = self.first_visit_run()
        self.assertTrue(changed, self.installer_output)
        self.assertIn("outside the allowlist: 1", self.installer_output)
        self.assertEqual(self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"], kept)
        self.assertTrue(self.installer.verify_password(self.password, kept))
        self.assertNotIn(self.apply.NEAR_KEY_ENV, self.stored(),
                         "the fourth key survived the installer's three-key template")

    def test_the_deploy_leaves_the_inference_key_root_only(self):
        """The `.env` carries no inference key; the unit's key store is the source.

        A `.env` line is readable by `tenant` — every judge on the demo — and it
        overrides the unit's `EnvironmentFile=` at Hermes's dotenv load. The
        deploy therefore writes the installer's three-key allowlist and no
        inference credential; `inference_key()` reads `/etc/odile/key.env`,
        which systemd passes into the gateway's own environment.
        """
        self.deploy_env(with_key=True)  # the pre-card shape, four keys
        changed, _ = self.deploy()
        self.assertTrue(changed)
        keys = set(self.stored())
        self.assertEqual(keys, set(self.installer.TENANT_ENV_KEYS))
        self.assertNotIn(self.apply.NEAR_KEY_ENV, keys)
        self.assertEqual(self.apply.inference_key(), "k" * 35)

        # Idempotent: the deploy's own shape is `same` and writes nothing.
        changed, hash_changed = self.deploy()
        self.assertFalse(changed)
        self.assertFalse(hash_changed)
        self.assertIn("same", self.output)

    def test_a_missing_key_store_is_a_loud_error(self):
        """No root-only key means no gateway key: refuse, never write an empty one."""
        self.deploy_env()
        self.key_store.unlink()
        with self.assertRaises(SystemExit) as raised:
            self.deploy()
        self.assertIn(str(self.key_store), str(raised.exception))
        self.assertNotIn(self.apply.NEAR_KEY_ENV,
                         self.env.read_text(encoding="utf-8"))

    def test_without_the_stamp_the_image_hash_still_dies(self):
        """The ODL-521 fence: no `signin_set_at` means the hash is a placeholder.

        A deploy that never recorded a visit leaves both timestamps null, and a
        hash that verifies a known password is still replaced on the next run.
        This must stay green: absent state is fail-closed, never keep.
        """
        self.deploy_env()
        self.write_state()
        stored = self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]
        self.assertTrue(self.installer.verify_password(self.password, stored))

        changed, password = self.first_visit_run()
        self.assertTrue(changed)
        self.assertIsNone(password)
        self.assertIn("placeholder until first visit", self.installer_output)
        self.assertFalse(self.installer.verify_password(
            self.password, self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]))

    # -- the stamp itself ---------------------------------------------------

    def test_the_stamp_is_idempotent_and_preserves_the_page_state(self):
        self.deploy_env()
        page = self.write_state(page=True)
        self.deploy()
        first = self.state.read_bytes()
        state = self.read_state()
        self.assertEqual(state["used_at"], state["signin_set_at"])
        self.assertRegex(state["signin_set_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for key, value in page.items():
            if key in ("used_at", "signin_set_at"):
                continue
            self.assertEqual(state[key], value, f"the stamp moved {key}")
        # Byte for byte, not just by value: the write is the page's own
        # serialisation with only the two timestamps filled, so no other key's
        # bytes, order or nesting moved.
        expected = dict(page, used_at=state["used_at"],
                        signin_set_at=state["signin_set_at"])
        self.assertEqual(first, (json.dumps(expected, indent=2, sort_keys=True)
                                 + "\n").encode("utf-8"))
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

        self.deploy()
        self.assertIn("same", self.output)
        self.assertEqual(self.state.read_bytes(), first,
                         "the second run rewrote the state")

    def test_the_stamp_does_not_move_a_visit_the_page_recorded(self):
        self.deploy_env()
        self.write_state(used_at=PAGE_AT, signin_set_at=PAGE_AT, page=True)
        original = self.state.read_bytes()
        self.deploy()
        state = self.read_state()
        self.assertEqual(state["used_at"], PAGE_AT)
        self.assertEqual(state["signin_set_at"], PAGE_AT)
        self.assertEqual(self.state.read_bytes(), original)

    def test_a_missing_state_is_reported_not_invented(self):
        """No state: a `warn` row and the `.env`, never a deploy-invented file.

        The schema needs the 64-hex setup-token hash only the installer owns,
        and `ensure_first_visit` exits on a state without one, so a file this
        program created would break the next boot. The installer then replaces
        the hash — the fail-closed half.
        """
        self.deploy_env()
        self.assertFalse(self.state.exists())
        self.deploy()
        self.assertIn("warn", self.output)
        self.assertIn("first-visit", self.output)
        self.assertFalse(self.state.exists(), "the deploy invented a state file")
        self.assertFalse(self.state.with_name(self.state.name + ".lock").exists(),
                         "the deploy created the state's lock beside a missing state")
        changed, _ = self.first_visit_run()
        self.assertTrue(changed)
        self.assertFalse(self.installer.verify_password(
            self.password, self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]))

    def test_a_malformed_state_is_reported_not_repaired(self):
        """Malformed is not missing: `warn`, byte-identical, and never repaired.

        §6 names only the *missing* state as the case the page steps recover
        (a release run carrying the token re-creates it). A malformed one is
        worse, and this pins the three consequences that paragraph states: the
        deploy can only warn, the page's own service refuses to load the file,
        and the release run's `ensure_first_visit` stops by name after
        `ensure_env` has already replaced the hash.
        """
        self.deploy_env()
        self.state.parent.mkdir(parents=True, exist_ok=True)
        malformed = b"{not json\n"
        self.state.write_bytes(malformed)
        self.state.chmod(0o600)
        self.deploy()
        rows = [line for line in self.output.splitlines() if line.startswith("warn")]
        self.assertEqual(len(rows), 1, self.output)
        self.assertIn("first-visit", rows[0])
        self.assertIn("not JSON", rows[0])
        self.assertEqual(self.state.read_bytes(), malformed,
                         "the deploy repaired the state")

        with self.assertRaises(SystemExit) as caught:
            self.first_visit.load_state(self.state)
        self.assertIn("Expecting property name", str(caught.exception))

        with self.assertRaises(SystemExit) as caught:
            self.installer.ensure_first_visit(self.layout, TOKEN, dry=True)
        self.assertIn("Expecting property name", str(caught.exception))

        # The other malformed shape §6 names: valid JSON, no 64-hex token.
        not_a_state = json.dumps({"version": 1, "token_sha256": "nothex"}).encode()
        self.state.write_bytes(not_a_state)
        with self.assertRaises(SystemExit) as caught:
            self.installer.ensure_first_visit(self.layout, TOKEN, dry=True)
        self.assertIn("is not a first-visit state", str(caught.exception))
        self.deploy()
        self.assertEqual(self.state.read_bytes(), not_a_state,
                         "the deploy repaired the state")

        changed, _ = self.first_visit_run()
        self.assertTrue(changed)
        self.assertFalse(self.installer.verify_password(
            self.password, self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]))

    def test_the_stamp_spends_the_setup_token(self):
        """`used_at` with the sign-in: no alternate reset path from `/attestation`."""
        self.deploy_env()
        before = self.write_state()
        self.assertEqual(self.first_visit.check_token(before, TOKEN), "ok")
        self.deploy()
        after = self.read_state()
        self.assertEqual(self.first_visit.check_token(after, TOKEN), "used")
        self.assertEqual(self.first_visit.check_token(after, "b2" * 32), "unknown")

    def test_a_dry_run_prints_the_would_be_row_and_writes_nothing(self):
        self.deploy_env()
        self.write_state()
        original = self.state.read_bytes()
        self.deploy(dry=True)
        self.assertIn("would write", self.output)
        self.assertIn("first-visit state", self.output)
        self.assertEqual(self.state.read_bytes(), original)


class CustomerRowTests(unittest.TestCase):
    """The customer row is the grant row main landed — one sentence (ODL-932).

    The DoD's grep is line-based, so the runbook's A1 quote passed it while the
    sentence was wrapped across two lines. These pin the row where it belongs —
    in the shipped release page's tenant block and in the three demo programs —
    and sweep the demo's copy-bearing files with whitespace flattened, so a
    wrapped reintroduction of the retired row fails instead of slipping through.
    """

    #: The retired A1 row and its page variant, whitespace-flattened: a
    #: sentence wrapped over two lines is the same sentence.
    RETIRED = re.compile(r"No\s+one\s+at\s+Odile\s+can\s+log\s+in\s+to\s+"
                         r"(?:a\s+tenant(?:\s+machine)?|your\s+machine)")
    RETIRED_CLAUSE = re.compile(r"the\s+only\s+sign-in\s+is\s+yours", re.I)
    #: The demo's copy-bearing files. The test module itself carries the A1
    #: page variant as a hostile body (`lede_problem` must reject it), so the
    #: clause sweep stops at the runbook and the programs.
    COPY_FILES = (DEMO / "apply_demo_public.py", DEMO / "check_demo_public.py",
                  DEMO / "deploy_demo_public.py", LEDE_RECORD)

    @staticmethod
    def flat(path: Path) -> str:
        return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))

    def test_the_three_demo_programs_carry_one_customer_sentence(self):
        apply = load(DEMO / "apply_demo_public.py", "demo_apply_row_test")
        check = load(DEMO / "check_demo_public.py", "demo_check_row_test")
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_row_test")
        self.assertEqual({apply.CUSTOMER_SENTENCE, check.CUSTOMER_SENTENCE,
                          deploy.CUSTOMER_SENTENCE, CUSTOMER_SENTENCE},
                         {CUSTOMER_SENTENCE})

    def test_the_shipped_release_page_carries_the_one_customer_sentence(self):
        apply = load(DEMO / "apply_demo_public.py", "demo_apply_row_page_test")
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                block = apply.tenant_block(embedded_page(path))
                self.assertIn(apply.CUSTOMER_SENTENCE, block)

    def test_the_report_reads_customer_lede_off_the_page_it_was_given(self):
        """`--report`'s customer_lede flips with the file, so it is not a constant."""
        apply = load(DEMO / "apply_demo_public.py", "demo_apply_row_report_test")
        tmp = Path(tempfile.mkdtemp(prefix="odile-demo-row-report-"))
        self.addCleanup(shutil.rmtree, tmp)
        page = tmp / "verify.html"
        page.write_text(embedded_page(INSTALLERS[0]), encoding="utf-8")
        shutil.copyfile(LEDE, tmp / "verify-lede.html")
        shutil.copyfile(DEMO / "verify-command.html", tmp / "verify-command.html")
        apply.VERIFY_TEMPLATE = page
        apply.VERIFY_LEDE = tmp / "verify-lede.html"
        apply.VERIFY_COMMAND = tmp / "verify-command.html"
        apply.VERIFY_BACKUP = tmp / "verify.html.release"
        apply.__file__ = str(tmp / "apply_demo_public.py")
        self.assertTrue(apply.verify_state()["customer_lede"],
                        "the release page the report reads carries no grant row")
        lede = (tmp / "verify-lede.html").read_text(encoding="utf-8").strip()
        page.write_text(apply.inject_lede(page.read_text(encoding="utf-8"), lede),
                        encoding="utf-8")
        self.assertFalse(apply.verify_state()["customer_lede"],
                         "the injected demo page still reports the customer row")

    def test_no_retired_a1_row_survives_a_wrapped_scan(self):
        for path in self.COPY_FILES + (Path(__file__),):
            with self.subTest(path=str(path)):
                self.assertIsNone(self.RETIRED.search(self.flat(path)),
                                  f"{path} still quotes the retired A1 row")
        for path in self.COPY_FILES:
            with self.subTest(path=str(path), clause="only-sign-in"):
                self.assertIsNone(self.RETIRED_CLAUSE.search(self.flat(path)),
                                  f"{path} still quotes the A1 page variant")

    def test_the_wrapped_scan_catches_what_the_line_grep_missed(self):
        """The runbook's exact shape: the A1 row split after `No one at`."""
        wrapped = ("The page must not open with the customer row (\"No one at\n"
                   "Odile can log in to a tenant machine. The only sign-in is yours.\")")
        self.assertNotRegex(wrapped,
                            r"No one at Odile can log in to (a tenant|your) machine")
        flattened = re.sub(r"\s+", " ", wrapped)
        self.assertRegex(flattened, self.RETIRED)
        self.assertRegex(flattened, self.RETIRED_CLAUSE)


class SeedBootStepTests(unittest.TestCase):
    """The seed's one boot step: the installed program with --session-only.

    t_54a85d4b measured the demo without its "Start here" session for hours
    after the 2026-12-09 boot: the image's first boot never touches state.db
    and the release setup converges once, so nothing but a deploy wrote it
    back. The boot step is the installed program, and it can write the seed
    and nothing else (t_ee5aac66's owner rule).
    """

    def setUp(self):
        self.apply = load(DEMO / "apply_demo_public.py", "demo_apply_seed_boot_test")
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-seed-boot-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.db = self.tmp / "state.db"
        con = sqlite3.connect(self.db)
        con.executescript(self.apply.SCHEMA)
        con.commit()
        con.close()
        self.start = self.tmp / "start-here.md"
        self.start.write_text("Welcome to the demo.\n", encoding="utf-8")
        self.original = (self.apply.STATE_DB, self.apply.START_HERE)
        setattr(self.apply, "STATE_DB", self.db)
        setattr(self.apply, "START_HERE", self.start)
        self.addCleanup(self._restore)

    def _restore(self):
        setattr(self.apply, "STATE_DB", self.original[0])
        setattr(self.apply, "START_HERE", self.original[1])

    def _run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("os.chown"):
            code = self.apply.main(["--write", "--session-only"])
        return code, out.getvalue()

    def test_the_unit_runs_the_installed_program_and_only_the_seed(self):
        unit = (DEMO / "odile-start-here.service").read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/bin/python3 /usr/local/lib/odile-demo-public/"
                      "apply_demo_public.py --write --session-only", unit)
        self.assertIn("WantedBy=multi-user.target", unit)
        self.assertIn("ConditionPathExists=/home/tenant/.hermes/state.db", unit)
        self.assertFalse(self.apply.SEED_UNIT_NAME.startswith("odile-demo-"),
                         "check_demo_host.sh asserts the retired odile-demo-* family is absent")
        self.assertEqual(self.apply.SEED_UNIT_TARGET,
                         Path("/etc/systemd/system/odile-start-here.service"))

    def test_the_deploy_uploads_the_unit_the_apply_installs(self):
        deploy = load(DEMO / "deploy_demo_public.py", "demo_deploy_seed_boot_test")
        self.assertEqual(deploy.SEED_UNIT_NAME, self.apply.SEED_UNIT_NAME)
        self.assertIn((self.apply.SEED_UNIT_NAME, 0o644), deploy.UPLOADS)

    def test_session_only_needs_no_password_and_writes_the_seed_once(self):
        code, out = self._run()
        self.assertEqual(code, 0, "the boot step must not need the published password")
        self.assertIn("write", out)
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT count(*) FROM sessions WHERE id = ?",
                                         (self.apply.SESSION_ID,)).fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT count(*) FROM messages WHERE session_id = ?",
                                         (self.apply.SESSION_ID,)).fetchone()[0], 2)
        finally:
            con.close()
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("same", out)

    def test_session_only_keeps_a_judge_session_and_the_seed_title_and_turns(self):
        self._run()
        other = "local-" + "a" * 64
        con = sqlite3.connect(self.db)
        try:
            con.execute("INSERT INTO sessions (id, source, started_at, title) VALUES (?,?,?,?)",
                        (other, "gui", 1.0, "judge's own"))
            con.execute("UPDATE sessions SET title = ?, pinned = 0, archived = 1 WHERE id = ?",
                        ("a judge renamed this", self.apply.SESSION_ID))
            con.execute("INSERT INTO messages (session_id, role, content, timestamp, active,"
                        " compacted) VALUES (?,?,?,?,1,0)",
                        (self.apply.SESSION_ID, "user", "a later turn", 1500.0))
            con.commit()
        finally:
            con.close()
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("same", out)
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(
                con.execute("SELECT title, pinned, archived FROM sessions WHERE id = ?",
                            (self.apply.SESSION_ID,)).fetchone(),
                ("a judge renamed this", 0, 1))
            self.assertEqual(con.execute("SELECT count(*) FROM messages WHERE session_id = ?",
                                         (self.apply.SESSION_ID,)).fetchone()[0], 3)
            self.assertEqual(con.execute("SELECT count(*) FROM sessions WHERE id = ?",
                                         (other,)).fetchone()[0], 1)
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
