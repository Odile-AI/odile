"""Tests for the ODL-339 test bench deployer.

The bench is a second environment on the same box: its own release tree,
database, seed config, three units on 8082/8083/8098 and a ``test.odile.fyi``
Caddy block. These tests hold the four properties that make it safe to run on a
live host next to production:

* the environment file is the bench's own values — never 8080/8081 and never
  /var/lib/odile;
* the units render from a template into one release root, and the seed unit
  loads the bench config and the shared seed key through LoadCredential;
* splicing the Caddy block is idempotent (the second splice is byte-identical)
  and leaves the production site exactly as it was;
* a first apply installs, a second apply prints ``nothing to do`` and runs no
  mutating command, and one rollback returns the previous release;
* the console's one root verb is installed with the site (a drop-in beside
  ``odile-bench.service`` and a 0440 sudoers rule), the rule admits the argv
  ``app.destroy_command()`` builds for the bench, and a malformed rule never
  reaches ``/etc/sudoers.d``.

The filesystem tests run the real ``main()`` against a throwaway tree with the
module paths rebound and ``run`` replaced by a recorder, so they never touch
the live host, systemd, Caddy or Cloudflare.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "deploy" / "bench" / "deploy_bench.py"
SITE_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench.service.in"
SEED_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-seed.service.in"
HEARTBEAT_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-heartbeat.service.in"
PROBE_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-probe.service.in"
TIMER_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-probe.timer.in"
ROADMAP_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-roadmap.service.in"
ROADMAP_TIMER_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-roadmap.timer.in"
BLOCK = ROOT / "deploy" / "bench" / "bench.caddy"
DELETE_DROPIN_TEMPLATE = ROOT / "deploy" / "bench" / "odile-bench-delete.conf"
DELETE_SUDOERS_TEMPLATE = ROOT / "deploy" / "bench" / "odile-delete-bench.sudoers"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy = load("odile_deploy_bench", SCRIPT)
#: The host's worker config the tracked drop-in/sudoers templates pin. The test
#: fixture rebinds WORKER_CONFIG to a temp file for main(), so assertions on
#: the literal templates keep comparing against the real path.
DEFAULT_WORKER_CONFIG = deploy.WORKER_CONFIG
#: The seed module the deployer ships, and therefore the loader it validates a
#: bench config with. Imported here so the tests can ask the same authority.
SEED_MODULE_PATH = ROOT / "seed" / "seed.py"
seedmod = load("odile_seed_for_bench_tests", SEED_MODULE_PATH)

_APP = None


def load_app():
    """app.py's own `destroy_command()`: the argv the console would run.

    The sudoers rule is compared against the program's argv, not a copy of the
    string in this test, so an app-side change (a new flag, a moved config)
    fails here until the rule admits it.
    """
    global _APP
    if _APP is None:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        spec = importlib.util.spec_from_file_location("odile_app_bench_delete",
                                                      ROOT / "app.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _APP = module
    return _APP

# A live-shaped Caddyfile: the global `admin off`, the production site with
# its own seed region and catch-all, and a second site block with its own
# `handle {`. The bench block must not touch any of it.
PRODUCTION_CADDY = """\
{
\tadmin off
}

odile.fyi {
\tencode zstd gzip

\theader {
\t\tServer odile
\t}

\tlog {
\t\toutput discard
\t}

\t# BEGIN odile-seed
\t@seed path /seed
\thandle @seed {
\t\treverse_proxy 127.0.0.1:8081
\t}

\thandle {
\t\treverse_proxy 127.0.0.1:8080
\t}
\t# END odile-seed
}

gw.odile.fyi {
\thandle {
\t\treverse_proxy 127.0.0.1:9119
\t}
}
"""

PRODUCTION_CONFIG = {
    "near_api_key": "near-fixture-key",
    "model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "support_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFIXTURE support@odile.fyi",
    "backup_repo_url": "sftp:odile-backup@backup.odile.fyi:/tenants/{slug}",
    "hermes_version": "2026.11.1",
    "mail_relay": {"host": "smtp.mail.odile.fyi", "port": 587,
                   "username": "{slug}@mail.odile.fyi", "secret": "relay-fixture",
                   "tls_ca": ("-----BEGIN CERTIFICATE-----\n"
                              "MIIBhTCCASugAwIBAgIUBENCHCA000000000000000000\n"
                              "-----END CERTIFICATE-----\n")},
}


def managed_region(text: str) -> str:
    lines = text.splitlines()
    begins = [i for i, line in enumerate(lines) if line.strip() == deploy.BEGIN]
    ends = [i for i, line in enumerate(lines) if line.strip() == deploy.END]
    assert len(begins) == 1 and len(ends) == 1, (begins, ends)
    return "\n".join(lines[begins[0]:ends[0] + 1])


class EnvFileTests(unittest.TestCase):
    def test_the_env_file_carries_the_bench_values(self) -> None:
        lines = [line for line in deploy.render_env().splitlines()
                 if line and not line.startswith("#")]
        self.assertEqual(lines, [
            "ODILE_BIND=127.0.0.1",
            "ODILE_PORT=8082",
            "ODILE_DB=/var/lib/odile-test/waitlist.db",
            "ODILE_ATTEST=/var/lib/odile-test/attestation.json",
            "ODILE_ROADMAP=/var/lib/odile-test/roadmap.html",
            "ODILE_SEED_BIND=127.0.0.1",
            "ODILE_SEED_PORT=8083",
            "ODILE_SEED_BACKUP_PAIRS=/var/lib/odile-test/seed-backup-pairs.json",
        ])

    def test_the_env_file_names_no_production_value_and_no_secret(self) -> None:
        text = deploy.render_env()
        body = "\n".join(line for line in text.splitlines()
                         if line and not line.startswith("#"))
        self.assertNotIn("8080", body)
        self.assertNotIn("8081", body)
        self.assertNotIn("/var/lib/odile/", body)
        self.assertNotIn("/root/.odile", body,
                         "a secret path belongs in a unit, not a 0644 file")
        self.assertNotIn("near", body.lower())
        self.assertNotIn("secret", body.lower())

    def test_the_env_file_is_stable_and_parameterised(self) -> None:
        first = deploy.render_env()
        self.assertEqual(first, deploy.render_env(),
                         "a second render must be byte-identical or every deploy writes")
        other = deploy.render_env(state=Path("/srv/other"), app_port=9082, seed_port=9083)
        self.assertIn("ODILE_PORT=9082", other)
        self.assertIn("ODILE_SEED_PORT=9083", other)
        self.assertIn("ODILE_DB=/srv/other/waitlist.db", other)


class UnitRenderTests(unittest.TestCase):
    def test_the_site_unit_runs_the_release_current(self) -> None:
        unit = deploy.render_unit(SITE_TEMPLATE)
        self.assertNotIn("{{", unit)
        self.assertIn("User=odile", unit)
        self.assertIn("WorkingDirectory=/opt/odile-test/current", unit)
        self.assertIn("StateDirectory=odile-test", unit)
        self.assertIn("EnvironmentFile=/etc/odile-bench/bench.env", unit)
        self.assertIn("ExecStart=/usr/bin/python3 /opt/odile-test/current/app.py", unit)
        self.assertIn("WantedBy=multi-user.target", unit)
        self.assertNotIn("ODILE_DB=", unit,
                         "the values live in bench.env, one file an operator can read")

    def test_the_seed_unit_loads_the_bench_config_and_the_shared_key(self) -> None:
        unit = deploy.render_unit(SEED_TEMPLATE)
        self.assertNotIn("{{", unit)
        self.assertIn("LoadCredential=seed-config:/root/.odile/seed-config.test.json", unit)
        self.assertIn("LoadCredential=seed-key:/root/.odile/seed-signing.pem", unit)
        self.assertNotIn("seed-config.json\n", unit,
                         "the bench must not load production's seed config")
        self.assertIn("Environment=ODILE_SEED_KEYS=/var/lib/odile-test/seed-keys.json", unit)
        self.assertIn("ExecStart=/usr/bin/python3 /opt/odile-test/current/seed/seed.py serve", unit)
        self.assertIn("StateDirectory=odile-test", unit)

    def test_the_heartbeat_unit_is_the_bench_receiver_on_the_bench_database(self) -> None:
        # ODL-980 follow-up: /heartbeat must be answered by a receiver of the
        # bench's own, pointed at /var/lib/odile-test/waitlist.db. Production's
        # store on /var/lib/odile is never a bench guest's target.
        unit = deploy.render_unit(HEARTBEAT_TEMPLATE)
        self.assertNotIn("{{", unit)
        self.assertIn("User=odile", unit)
        self.assertIn("WorkingDirectory=/opt/odile-test/current", unit)
        self.assertIn("StateDirectory=odile-test", unit)
        self.assertIn("EnvironmentFile=/etc/odile-bench/bench.env", unit)
        self.assertIn(
            "ExecStart=/usr/bin/python3 /opt/odile-test/current/scripts/heartbeat.py "
            f"serve --db /var/lib/odile-test/waitlist.db --host 127.0.0.1 "
            f"--port {deploy.HEARTBEAT_PORT}", unit)
        self.assertNotIn("/var/lib/odile/waitlist.db", unit)
        self.assertNotIn(":8099", unit)
        self.assertIn("WantedBy=multi-user.target", unit)
        self.assertIn(deploy.UNIT_HEARTBEAT_NAME, deploy.UNIT_NAMES)

    def test_the_register_unit_drains_the_queue_as_root(self) -> None:
        # ODL-341: the app runs as `odile`, the provider/DNS/key credentials do
        # not, so the queue's only order happens in this root oneshot.
        unit = deploy.render_unit(deploy.WORKER_SERVICE)
        self.assertNotIn("{{", unit)
        self.assertIn("User=root", unit)
        self.assertIn("ExecStart=/usr/bin/python3 -m odilectl.provision --worker --apply", unit)
        self.assertIn("--config /root/.odile/config.test.yaml", unit)
        self.assertIn("ReadWritePaths=/var/lib/odile-test /var/lib/odile /root/.odile", unit)
        for grant in ("/var/tmp/bb", "/var/tmp/odile-build", "/srv/odile-releases"):
            self.assertIn(grant, unit)
        timer = deploy.render_unit(deploy.WORKER_TIMER)
        self.assertIn("Unit=odile-bench-register", timer)
        self.assertIn("WantedBy=timers.target", timer)

    def test_the_register_unit_can_write_the_cryptsetup_lock_directory(self) -> None:
        """Measured 2026-12-09T04:27:53Z: `Cannot format device /dev/loop0p3.`

        `ProtectSystem=strict` mounts `/run` read-only, and cryptsetup 2.x takes
        a per-device lock file under `/run/cryptsetup`. The recycle's
        `luksFormat` therefore refused the draw's disk twice, and a sandbox
        probe reproduced it green with only that path writable. The directory
        does not survive a reboot (`/run` is tmpfs) and a `ReadWritePaths=`
        path that does not exist is a 226/NAMESPACE start failure, so the unit
        owns it as a `RuntimeDirectory=`.
        """
        unit = parse_unit_text(deploy.render_unit(deploy.WORKER_SERVICE))
        grants = unit["Service"]["ReadWritePaths"][0].split()
        self.assertIn("/run/cryptsetup", grants)
        # The loop claim's flock lives in /run/lock (/var/lock is a symlink).
        self.assertIn("/run/lock", grants)
        self.assertEqual(unit["Service"].get("RuntimeDirectory"), ["cryptsetup"])
        self.assertEqual(unit["Service"].get("RuntimeDirectoryPreserve"), ["yes"])
        self.assertIn("ProtectSystem=strict", deploy.render_unit(deploy.WORKER_SERVICE))

    def test_the_register_unit_can_rotate_the_near_credential(self) -> None:
        # ODL-242 rotates the management credential in place: `keys.py` writes a
        # `.near-account.*` temp file beside it and `os.replace`s it. The
        # worker's ProtectHome=read-only made that directory read-only, and the
        # registration died with EROFS at 2026-11-24T03:52:15Z. The unit must
        # grant the credential's own directory, taken from the config the
        # worker is handed, so a moved config moves the grant with it.
        unit = deploy.render_unit(deploy.WORKER_SERVICE)
        grants = next(line for line in unit.splitlines()
                      if line.startswith("ReadWritePaths=")
                      ).split("=", 1)[1].split()
        self.assertEqual(deploy.WORKER_CONFIG.parent, Path("/root/.odile"),
                         "the live worker's credential directory")
        self.assertIn("/root/.odile", grants)
        # The two grants that were already there stay.
        self.assertIn("/var/lib/odile-test", grants)
        self.assertIn("/var/lib/odile", grants)

    def test_rendering_twice_is_identical_and_follows_the_values(self) -> None:
        first = deploy.render_unit(SITE_TEMPLATE)
        self.assertEqual(first, deploy.render_unit(SITE_TEMPLATE))
        other = deploy.render_unit(
            SITE_TEMPLATE, root=Path("/srv/bench"), state=Path("/var/lib/bench-state"),
            etc=Path("/etc/bench"), config=Path("/srv/config.json"),
            seed_key=Path("/srv/seed.pem"))
        self.assertIn("WorkingDirectory=/srv/bench/current", other)
        self.assertIn("StateDirectory=bench-state", other)
        self.assertIn("EnvironmentFile=/etc/bench/bench.env", other)
        self.assertNotIn("/opt/odile-test", other)


class SpliceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.block = BLOCK.read_text(encoding="utf-8")

    def test_the_fragment_is_one_marked_site_block(self) -> None:
        lines = [line.strip() for line in self.block.splitlines() if line.strip()]
        self.assertEqual(lines[0], deploy.BEGIN)
        self.assertEqual(lines[-1], deploy.END)
        self.assertEqual(self.block.count("test.odile.fyi {"), 1)
        self.assertEqual(self.block.count("reverse_proxy 127.0.0.1:8082"), 1)
        self.assertEqual(self.block.count("reverse_proxy 127.0.0.1:8083"), 1)
        self.assertNotIn("127.0.0.1:8080", self.block,
                         "the bench must never proxy to production's app port")
        deploy.check_site_block(deploy.splice_caddyfile(PRODUCTION_CADDY, self.block))

    def test_the_second_splice_is_byte_identical(self) -> None:
        once = deploy.splice_caddyfile(PRODUCTION_CADDY, self.block)
        twice = deploy.splice_caddyfile(once, self.block)
        self.assertEqual(once, twice)
        self.assertEqual(managed_region(once), managed_region(twice))
        self.assertEqual(once.count("test.odile.fyi {"), 1)

    def test_the_production_site_is_untouched(self) -> None:
        once = deploy.splice_caddyfile(PRODUCTION_CADDY, self.block)
        self.assertTrue(once.startswith(PRODUCTION_CADDY.rstrip("\n") + "\n\n"))
        self.assertIn(PRODUCTION_CADDY.rstrip("\n"), once)
        self.assertEqual(once.count("\nodile.fyi {"), 1)
        self.assertEqual(once.count("reverse_proxy 127.0.0.1:8081"), 1)
        self.assertEqual(once.count("reverse_proxy 127.0.0.1:8080"), 1)
        self.assertNotIn("127.0.0.1:8080", managed_region(once))

    def test_a_stale_block_is_replaced_not_duplicated(self) -> None:
        stale = PRODUCTION_CADDY + "\n" + self.block.replace("8082", "9999")
        once = deploy.splice_caddyfile(stale, self.block)
        self.assertNotIn("9999", once)
        self.assertEqual(once.count("test.odile.fyi {"), 1)
        self.assertEqual(once, deploy.splice_caddyfile(once, self.block))

    def test_the_block_routes_heartbeats_to_the_bench_receiver(self) -> None:
        # ODL-980 follow-up: production's two handlers, pointed at the bench's
        # own receiver. Without them a guest's POST reached app.py and its 405
        # left the body on the pooled upstream connection.
        self.assertEqual(self.block.count("@odile_heartbeat path /heartbeat"), 1)
        self.assertEqual(self.block.count("@odile_heartbeat_health path /heartbeat/health"), 1)
        self.assertEqual(self.block.count("rewrite * /health"), 1)
        self.assertEqual(self.block.count(f"reverse_proxy 127.0.0.1:{deploy.HEARTBEAT_PORT}"), 2)
        self.assertNotIn("127.0.0.1:8099", self.block)
        deploy.check_site_block(deploy.splice_caddyfile(PRODUCTION_CADDY, self.block))

    def test_duplicate_and_unbalanced_markers_are_refused(self) -> None:
        marked = deploy.splice_caddyfile(PRODUCTION_CADDY, self.block)
        with self.assertRaises(ValueError):
            deploy.splice_caddyfile(marked + "\n" + self.block, self.block)
        with self.assertRaises(ValueError):
            deploy.splice_caddyfile(PRODUCTION_CADDY + "\n" + deploy.BEGIN + "\n", self.block)

    def test_a_block_that_lost_a_route_is_refused(self) -> None:
        broken = self.block.replace(
            "\t@seed path /seed\n\thandle @seed {\n\t\treverse_proxy 127.0.0.1:8083\n\t}\n\n", "")
        with self.assertRaises(ValueError):
            deploy.check_site_block(deploy.splice_caddyfile(PRODUCTION_CADDY, broken))
        # The heartbeat pair is load-bearing too: a block that lost either
        # handler must not be written, or the POST falls back to app.py.
        for handler in ("@odile_heartbeat path /heartbeat\n", "@odile_heartbeat_health "):
            broken = self.block.replace(handler, "")
            with self.assertRaises(ValueError, msg=handler):
                deploy.check_site_block(deploy.splice_caddyfile(PRODUCTION_CADDY, broken))


class Recorder:
    """A fake host: records every command and simulates systemctl, caddy, curl."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.enabled = {name: "disabled" for name in deploy.UNIT_NAMES}
        self.active = {name: "inactive" for name in deploy.UNIT_NAMES}
        self.validate_rc = 0
        #: visudo's answer and what it was asked to parse. `ensure_delete_verb`
        #: validates the rule through a 0440 temp file before it lands, so the
        #: path is not the destination and the text is the candidate rule.
        self.visudo_rc = 0
        self.visudo_checks: list[tuple[Path, str]] = []
        self.production = {url: f"production bytes for {url}"
                           for url in deploy.PRODUCTION_URLS}

    def __call__(self, command, check=False, timeout=None, env=None):
        self.calls.append(list(command))
        program = command[0]
        if program == "visudo":
            path = Path(command[-1])
            self.visudo_checks.append(
                (path, path.read_text(encoding="utf-8") if path.is_file() else ""))
            return self._done(command, self.visudo_rc, "")
        if program == "systemctl":
            verb = command[1]
            if verb == "is-enabled":
                return self._done(command, 0, self.enabled.get(command[2], ""))
            if verb == "is-active":
                return self._done(command, 0, self.active.get(command[2], ""))
            if verb == "enable":
                name = command[-1]
                self.enabled[name] = "enabled"
                self.active[name] = "active"
                return self._done(command, 0, "")
            if verb in ("start", "restart"):
                self.active[command[2]] = "active"
                return self._done(command, 0, "")
            if verb == "show":
                if "Result" in command:
                    return self._done(command, 0, "success")
                return self._done(command, 0, "NRestarts=0")
            return self._done(command, 0, "")
        if program == "caddy":
            return self._done(command, self.validate_rc, "")
        if program == "curl":
            url = command[-1]
            if url == deploy.APP_HEALTH:
                return self._done(command, 0, "200" if "-w" in command else "ok")
            if url == deploy.SEED_ROUTE_URL:
                return self._done(command, 0, "405")
            if url == deploy.LANDING_URL:
                return self._done(command, 0, "200")
            if url in self.production:
                if "-w" in command:
                    return self._done(command, 0, "200")
                return self._done(command, 0, self.production[url])
            return self._done(command, 0, "000")
        return self._done(command, 0, "")

    @staticmethod
    def _done(command, returncode, stdout):
        return subprocess.CompletedProcess(args=command, returncode=returncode,
                                           stdout=stdout, stderr="")

    def mutating(self) -> list[list[str]]:
        return [call for call in self.calls
                if (call[0] == "systemctl" and call[1] in
                    ("daemon-reload", "enable", "start", "restart", "stop"))
                or (call[0] == "caddy" and call[1] == "restart")]


class DeployerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "opt/odile-test"
        self.releases = self.root / "releases"
        self.current = self.root / "current"
        self.previous = self.root / "previous"
        self.state = base / "var/lib/odile-test"
        self.etc = base / "etc/odile-bench"
        self.env_file = self.etc / "bench.env"
        self.unit_site = base / "etc/systemd/system/odile-bench.service"
        self.unit_seed = base / "etc/systemd/system/odile-bench-seed.service"
        self.unit_heartbeat = base / "etc/systemd/system/odile-bench-heartbeat.service"
        self.unit_probe = base / "etc/systemd/system/odile-bench-probe.service"
        self.timer_probe = base / "etc/systemd/system/odile-bench-probe.timer"
        self.unit_roadmap = base / "etc/systemd/system/odile-bench-roadmap.service"
        self.timer_roadmap = base / "etc/systemd/system/odile-bench-roadmap.timer"
        self.unit_register = base / "etc/systemd/system/odile-bench-register.service"
        self.timer_register = base / "etc/systemd/system/odile-bench-register.timer"
        self.unit_dropin = base / "etc/systemd/system/odile-bench.service.d/delete-verb.conf"
        self.sudoers = base / "etc/sudoers.d/odile-delete-bench"
        self.caddyfile = base / "etc/caddy/Caddyfile"
        self.config = base / "root/.odile/seed-config.test.json"
        self.prod_config = base / "root/.odile/seed-config.json"
        self.worker_config = base / "root/.odile/config.test.yaml"
        self.seed_key = base / "root/.odile/seed-signing.pem"
        self.token = base / "root/.odile/cloudflare_dns_token"
        self.db = self.state / "waitlist.db"
        self.roadmap = self.state / "roadmap.html"
        self.attest = self.state / "attestation.json"
        self.source = base / "src"
        for directory in (self.etc, self.caddyfile.parent, self.unit_site.parent,
                          self.sudoers.parent,
                          self.config.parent, self.state, self.source,
                          self.source / "seed", self.source / "web"):
            directory.mkdir(parents=True, exist_ok=True)
        (self.source / "app.py").write_text("print('app')\n", encoding="utf-8")
        (self.source / "attest.py").write_text("print('attest')\n", encoding="utf-8")
        # The deployer validates the bench seed config with the seed module it
        # ships (`seed/seed.py`'s own `load_config`), so the fixture ships the
        # real one rather than a stub.
        shutil.copyfile(SEED_MODULE_PATH, self.source / "seed" / "seed.py")
        (self.source / "web" / "index.html").write_text("<h1>Odile</h1>\n", encoding="utf-8")
        self.prod_config.write_text(json.dumps(PRODUCTION_CONFIG), encoding="utf-8")
        os.chmod(self.prod_config, 0o600)
        # ODL-1118: the bench worker's flat config starts without the pairs key,
        # so the deploy adds it on apply and converges on the second run.
        self.worker_config.write_text("provider: fixture\n", encoding="utf-8")
        os.chmod(self.worker_config, 0o600)
        self.seed_key.write_text("fixture key\n", encoding="utf-8")
        self.token.write_text("fixture token\n", encoding="utf-8")
        self.caddyfile.write_text(PRODUCTION_CADDY, encoding="utf-8")
        # The roadmap cache exists, so the deployer prints `same` instead of
        # running the private generator (covered by its own test below).
        self.roadmap.write_text("bench roadmap\n", encoding="utf-8")
        self.recorder = Recorder()
        self.saved = {name: getattr(deploy, name) for name in (
            "ROOT", "RELEASES", "CURRENT", "PREVIOUS", "STATE", "DB_PATH",
            "ATTEST_PATH", "ROADMAP_PATH", "ROADMAP_SOURCE",
            "ETC", "ENV_FILE", "UNIT_SITE", "UNIT_SEED", "UNIT_HEARTBEAT", "UNIT_PROBE",
            "TIMER_PROBE", "UNIT_ROADMAP", "TIMER_ROADMAP",
            "UNIT_REGISTER", "TIMER_REGISTER", "CADDYFILE",
            "UNIT_DROPIN_DELETE", "SUDOERS_FILE",
            "CONFIG_FILE", "PROD_CONFIG", "WORKER_CONFIG", "SEED_KEY_FILE", "TOKEN_FILE",
            "DNS_IP", "ROADMAP_CANDIDATES", "run", "require_root",
            "service_ids", "chown", "resolve_a", "primary_ipv4",
            "port_holders", "is_bench_unit", "terminate",
            "PROBE_SECONDS", "CERT_SECONDS", "DNS_SECONDS")}
        deploy.ROOT = self.root
        deploy.RELEASES = self.releases
        deploy.CURRENT = self.current
        deploy.PREVIOUS = self.previous
        deploy.STATE = self.state
        deploy.DB_PATH = self.db
        deploy.ATTEST_PATH = self.attest
        deploy.ROADMAP_PATH = self.roadmap
        deploy.ROADMAP_SOURCE = self.state / "roadmap-source"
        deploy.ETC = self.etc
        deploy.ENV_FILE = self.env_file
        deploy.UNIT_SITE = self.unit_site
        deploy.UNIT_SEED = self.unit_seed
        deploy.UNIT_HEARTBEAT = self.unit_heartbeat
        deploy.UNIT_PROBE = self.unit_probe
        deploy.TIMER_PROBE = self.timer_probe
        deploy.UNIT_ROADMAP = self.unit_roadmap
        deploy.TIMER_ROADMAP = self.timer_roadmap
        deploy.UNIT_REGISTER = self.unit_register
        deploy.TIMER_REGISTER = self.timer_register
        deploy.UNIT_DROPIN_DELETE = self.unit_dropin
        deploy.SUDOERS_FILE = self.sudoers
        deploy.CADDYFILE = self.caddyfile
        deploy.CONFIG_FILE = self.config
        deploy.PROD_CONFIG = self.prod_config
        deploy.WORKER_CONFIG = self.worker_config
        deploy.SEED_KEY_FILE = self.seed_key
        deploy.TOKEN_FILE = self.token
        deploy.DNS_IP = ""
        deploy.ROADMAP_CANDIDATES = ((), (), ())
        deploy.run = self.recorder
        deploy.require_root = lambda: None
        deploy.service_ids = lambda: (0, 0)
        deploy.chown = lambda path, ids: None
        deploy.primary_ipv4 = lambda: "203.0.113.139"
        deploy.resolve_a = lambda name: ["203.0.113.139"]
        # The live host's ports belong to the real bench; the fixture owns
        # its own answer, and the guard has its own tests below.
        deploy.port_holders = lambda port: []
        deploy.PROBE_SECONDS = 0.01
        deploy.CERT_SECONDS = 0.01
        deploy.DNS_SECONDS = 0.01

    def tearDown(self) -> None:
        for name, value in self.saved.items():
            setattr(deploy, name, value)
        self.tmp.cleanup()

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = deploy.main(list(argv))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
                if isinstance(exc.code, str):
                    err.write(exc.code)
        return code, out.getvalue(), err.getvalue()

    def apply(self, *argv: str) -> tuple[int, str, str]:
        return self.run_main("--source", str(self.source), *argv)

    def test_dry_run_names_every_write_and_writes_nothing(self) -> None:
        self.roadmap.unlink()
        code, out, err = self.run_main("--dry-run", "--source", str(self.source),
                                       "--dns-ip", "203.0.113.9")
        self.assertEqual(code, 0, err)
        for label in ("would create", "would write", "would copy", "would point",
                      "would probe", "bench: planned"):
            self.assertIn(label, out)
        # Every destination the apply would touch is named.
        for path in (self.root, self.env_file, self.unit_site, self.unit_seed,
                     self.unit_heartbeat, self.config, self.db, self.caddyfile):
            self.assertIn(str(path), out)
        self.assertIn(f"would write  test.odile.fyi A 203.0.113.9", out)
        self.assertIn(f"skip         {self.roadmap}", out)
        # And nothing was written, linked or restarted.
        self.assertFalse(self.root.exists())
        self.assertFalse(self.env_file.exists())
        self.assertFalse(self.config.exists())
        self.assertFalse(self.db.exists())
        self.assertFalse(self.current.is_symlink())
        self.assertEqual(self.caddyfile.read_text(encoding="utf-8"), PRODUCTION_CADDY)
        self.assertEqual(self.recorder.mutating(), [])

    def test_apply_installs_then_the_second_apply_is_nothing_to_do(self) -> None:
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        self.assertIn("bench: deployed", out)

        # The environment file: the bench's values, 0644.
        self.assertEqual(self.env_file.read_text(encoding="utf-8"), deploy.render_env())
        self.assertEqual(self.env_file.stat().st_mode & 0o777, 0o644)
        # The units: rendered from the committed templates.
        self.assertEqual(self.unit_site.read_text(encoding="utf-8"),
                         deploy.render_unit(SITE_TEMPLATE))
        self.assertEqual(self.unit_seed.read_text(encoding="utf-8"),
                         deploy.render_unit(SEED_TEMPLATE))
        self.assertEqual(self.unit_heartbeat.read_text(encoding="utf-8"),
                         deploy.render_unit(HEARTBEAT_TEMPLATE))
        self.assertEqual(self.unit_probe.read_text(encoding="utf-8"),
                         deploy.render_unit(PROBE_TEMPLATE))
        self.assertEqual(self.timer_probe.read_text(encoding="utf-8"),
                         deploy.render_unit(TIMER_TEMPLATE))
        self.assertEqual(self.unit_roadmap.read_text(encoding="utf-8"),
                         deploy.render_unit(ROADMAP_TEMPLATE))
        self.assertEqual(self.timer_roadmap.read_text(encoding="utf-8"),
                         deploy.render_unit(ROADMAP_TIMER_TEMPLATE))
        self.assertEqual(self.unit_register.read_text(encoding="utf-8"),
                         deploy.render_unit(deploy.WORKER_SERVICE))
        self.assertEqual(self.timer_register.read_text(encoding="utf-8"),
                         deploy.render_unit(deploy.WORKER_TIMER))
        self.assertIn("OnCalendar=*:0/5", self.timer_probe.read_text(encoding="utf-8"))
        self.assertIn("OnCalendar=*:0/2", self.timer_register.read_text(encoding="utf-8"))
        self.assertIn("OnCalendar=*:0/15", self.timer_roadmap.read_text(encoding="utf-8"))
        self.assertIn(["systemctl", "enable", "--now",
                       "odile-bench-roadmap.timer"], self.recorder.calls)
        self.assertIn(["systemctl", "start", "odile-bench-roadmap.service"],
                      self.recorder.calls)
        self.assertIn(["systemctl", "enable", "--now", "odile-bench-register.timer"],
                      self.recorder.calls)
        self.assertIn(["systemctl", "enable", "--now", "odile-bench-probe.timer"],
                      self.recorder.calls)
        # The bench database: its own path, empty, 0600 — production is not copied.
        self.assertTrue(self.db.is_file())
        self.assertEqual(self.db.stat().st_size, 0)
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.db, Path("/var/lib/odile/waitlist.db"))
        # The seed config: 0600, derived, and not a byte copy of production.
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        bench = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(bench["environment"], "bench")
        self.assertTrue(bench["backup_repo_url"].endswith("/tenants/test-{slug}"))
        self.assertNotEqual(hashlib.sha256(self.config.read_bytes()).hexdigest(),
                            hashlib.sha256(self.prod_config.read_bytes()).hexdigest())
        # One release, `current` points at it, no `previous` on a first apply.
        self.assertTrue(self.current.is_symlink())
        link = os.readlink(self.current)
        self.assertTrue(link.startswith("releases/"))
        self.assertTrue((self.root / link).is_dir())
        self.assertFalse(self.previous.is_symlink())
        # Caddy: the block was appended once and the production part is unchanged.
        self.assertEqual(self.caddyfile.read_text(encoding="utf-8"),
                         deploy.splice_caddyfile(PRODUCTION_CADDY, BLOCK.read_text(encoding="utf-8")))
        self.assertGreaterEqual(len(list(self.caddyfile.parent.glob("Caddyfile.bak-bench-*"))), 1)
        self.assertEqual(self.recorder.active[deploy.UNIT_SITE_NAME], "active")
        self.assertEqual(self.recorder.active[deploy.UNIT_HEARTBEAT_NAME], "active")

        # The second apply: same bytes, no restart, one line the DoD names.
        self.recorder.calls.clear()
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        self.assertIn("bench: nothing to do", out)
        self.assertEqual(self.recorder.mutating(), [])
        self.assertEqual(self.caddyfile.read_text(encoding="utf-8"),
                         deploy.splice_caddyfile(PRODUCTION_CADDY, BLOCK.read_text(encoding="utf-8")))

    # -- the bench console's delete verb: ODL-964's shape on the bench config

    def test_apply_installs_the_delete_verb_beside_the_bench_unit(self) -> None:
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        # The drop-in is a sibling directory of odile-bench.service, never
        # production's odile.service.d.
        self.assertEqual(self.unit_dropin,
                         self.unit_site.parent / "odile-bench.service.d"
                         / "delete-verb.conf")
        self.assertEqual(self.unit_dropin.read_text(encoding="utf-8"),
                         DELETE_DROPIN_TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(self.unit_dropin.stat().st_mode & 0o777, 0o644)
        self.assertFalse((self.unit_site.parent / "odile.service.d"
                          / "delete-verb.conf").exists())
        # The rule is 0440 and is byte-for-byte the tracked template.
        self.assertEqual(self.sudoers.read_text(encoding="utf-8"),
                         DELETE_SUDOERS_TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(self.sudoers.stat().st_mode & 0o777, 0o440)
        # visudo parsed the candidate through a 0440 temp file *before* it
        # landed: the path it read is not the installed path, and the text it
        # read is the rule that is now installed.
        self.assertEqual(len(self.recorder.visudo_checks), 1)
        checked, text = self.recorder.visudo_checks[0]
        self.assertNotEqual(checked, self.sudoers)
        self.assertTrue(checked.name.startswith(".odile-delete-bench."))
        self.assertEqual(text, self.sudoers.read_text(encoding="utf-8"))
        # A changed drop-in is a changed unit: systemd rereads it.
        self.assertIn(["systemctl", "daemon-reload"], self.recorder.calls)

    def test_the_dropin_moves_exactly_the_knobs_a_setuid_child_needs(self) -> None:
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        unit = parse_unit_text(self.unit_dropin.read_text(encoding="utf-8"))
        self.assertEqual(one(unit, "Service", "NoNewPrivileges"), "no")
        self.assertEqual(one(unit, "Service", "ProtectHome"), "read-only")
        self.assertEqual(
            sorted(one(unit, "Service", "CapabilityBoundingSet").split()),
            sorted(["CAP_SETUID", "CAP_SETGID", "CAP_DAC_OVERRIDE",
                    "CAP_NET_BIND_SERVICE"]))
        self.assertEqual(one(unit, "Service", "ReadWritePaths"), "/root/.odile")
        environment = one(unit, "Service", "Environment")
        self.assertEqual((environment[0], environment[-1]), ('"', '"'))
        self.assertIn("ODILE_DESTROY_CMD=", environment)
        self.assertIn(f"--config {DEFAULT_WORKER_CONFIG} destroy", environment)

    def test_the_sudoers_rule_admits_the_argv_the_bench_app_builds(self) -> None:
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        # The argv is the one the drop-in names, resolved by app.py itself.
        unit = parse_unit_text(self.unit_dropin.read_text(encoding="utf-8"))
        assignment = one(unit, "Service", "Environment").strip('"')
        name, _, command = assignment.partition("=")
        self.assertEqual(name, "ODILE_DESTROY_CMD")
        app = load_app()
        saved = os.environ.get(app.DESTROY_CMD_ENV)
        os.environ[app.DESTROY_CMD_ENV] = command
        try:
            argv = app.destroy_command()
        finally:
            if saved is None:
                os.environ.pop(app.DESTROY_CMD_ENV, None)
            else:
                os.environ[app.DESTROY_CMD_ENV] = saved
        self.assertEqual(argv[:2], ["sudo", "-n"])
        self.assertEqual(argv[3:5], ["-m", "odilectl"])
        # The bench's own control plane, not odilectl's production default.
        self.assertEqual(argv[argv.index("--config") + 1],
                         str(DEFAULT_WORKER_CONFIG))
        # The rule: one alias, one program/verb prefix and a trailing `*` for
        # the verb's own arguments, and one user line naming that alias only.
        lines = self.sudoers.read_text(encoding="utf-8").splitlines()
        aliases = [line for line in lines if line.startswith("Cmnd_Alias ")]
        self.assertEqual(len(aliases), 1)
        prefix, _, admitted = aliases[0].partition("=")
        self.assertEqual(prefix.strip(), "Cmnd_Alias ODILE_BENCH_DELETE")
        tokens = shlex.split(admitted.strip())
        self.assertEqual(tokens[-1], "*")
        self.assertEqual(tokens[:-1], argv[2:])
        self.assertIn("odile ALL=(root) NOPASSWD: ODILE_BENCH_DELETE", lines)

    def test_the_dry_run_names_both_delete_verb_files(self) -> None:
        code, out, err = self.apply("--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn(f"would write  {self.unit_dropin}", out)
        self.assertIn(f"would write  {self.sudoers}", out)
        self.assertFalse(self.unit_dropin.exists())
        self.assertFalse(self.sudoers.exists())
        self.assertEqual([call for call in self.recorder.calls
                          if call[0] == "visudo"], [])

    def test_a_second_apply_converges_the_delete_verb(self) -> None:
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        before = (self.unit_dropin.read_bytes(), self.sudoers.read_bytes())
        self.recorder.calls.clear()
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        self.assertIn(f"same         {self.unit_dropin}", out)
        self.assertIn(f"same         {self.sudoers}", out)
        self.assertIn("bench: nothing to do", out)
        self.assertEqual((self.unit_dropin.read_bytes(),
                          self.sudoers.read_bytes()), before)
        self.assertEqual([call for call in self.recorder.calls
                          if call[0] == "visudo"], [])

    def test_a_malformed_rule_is_removed_and_never_lands(self) -> None:
        self.recorder.visudo_rc = 1
        code, out, err = self.apply()
        self.assertEqual(code, 1)
        self.assertIn("did not parse", err)
        self.assertFalse(self.sudoers.exists())
        self.assertEqual(list(self.sudoers.parent.glob(".odile-delete-bench.*")),
                         [])

    def test_the_bench_rule_is_its_own_and_not_productions(self) -> None:
        production_rule = (ROOT / "deploy" / "console" / "odile-delete.sudoers"
                           ).read_text(encoding="utf-8")
        bench_rule = DELETE_SUDOERS_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(f"--config {DEFAULT_WORKER_CONFIG}", bench_rule)
        self.assertNotIn("--config", production_rule)
        self.assertNotEqual(bench_rule, production_rule)
        self.assertEqual(self.unit_dropin.parent.name, "odile-bench.service.d")
        self.assertNotEqual(self.unit_dropin.parent.name, "odile.service.d")

    def test_a_deploy_that_ships_a_newer_seed_merges_the_key_it_needs(self) -> None:
        # ODL-949: the bench config was written before ODL-469 made
        # `mail_relay.tls_ca` required, the shipped seed exited 2 at start, and
        # the deploy ended on `GET https://test.odile.fyi/seed answered 502`.
        stale = deploy.bench_config(PRODUCTION_CONFIG)
        del stale["mail_relay"]["tls_ca"]
        self.config.write_text(json.dumps(stale, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        os.chmod(self.config, 0o600)

        code, out, err = self.apply()

        self.assertEqual(code, 0, err)
        self.assertIn("bench: deployed", out)
        self.assertIn("mail_relay.tls_ca", out)
        self.assertIn(str(self.prod_config), out)
        seedmod.load_config(str(self.config))          # the unit's own loader
        merged = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(merged["environment"], "bench")
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        # The next apply converges and restarts nothing.
        self.recorder.calls.clear()
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        self.assertIn("bench: nothing to do", out)
        self.assertEqual(self.recorder.mutating(), [])

    def test_a_config_the_seed_refuses_stops_the_apply_before_any_restart(self) -> None:
        # The guard precedes the first mutating step: a config the shipped seed
        # refuses leaves the running units (and the old release) alone, rather
        # than restarting them onto a seed that exits 2.
        broken = deploy.bench_config(PRODUCTION_CONFIG)
        broken["mail_relay"]["tls_ca"] = "not a PEM certificate"
        self.config.write_text(json.dumps(broken, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        os.chmod(self.config, 0o600)

        code, out, err = self.apply()

        self.assertEqual(code, 1)
        self.assertIn("mail_relay.tls_ca", err)
        self.assertIn("fix: ", err)
        self.assertNotIn("bench:", out)
        self.assertEqual(self.recorder.mutating(), [])
        self.assertFalse(self.current.is_symlink())

    def test_one_rollback_returns_the_previous_release(self) -> None:
        self.assertEqual(self.apply()[0], 0)
        first = os.readlink(self.current)
        (self.source / "app.py").write_text("print('app v2')\n", encoding="utf-8")
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        second = os.readlink(self.current)
        self.assertNotEqual(first, second)
        self.assertEqual(os.readlink(self.previous), first)

        self.recorder.calls.clear()
        code, out, err = self.run_main("--rollback")
        self.assertEqual(code, 0, err)
        self.assertIn("bench: rolled back", out)
        self.assertEqual(os.readlink(self.current), first)
        self.assertEqual(os.readlink(self.previous), second)
        self.assertIn(f"active       {deploy.UNIT_SITE_NAME} active", out)
        self.assertEqual(self.recorder.mutating(), [
            ["systemctl", "restart", deploy.UNIT_SITE_NAME],
            ["systemctl", "restart", deploy.UNIT_SEED_NAME],
            ["systemctl", "restart", deploy.UNIT_HEARTBEAT_NAME],
        ])

    def test_rollback_dry_run_names_the_flip_and_changes_nothing(self) -> None:
        self.assertEqual(self.apply()[0], 0)
        first = os.readlink(self.current)
        (self.source / "app.py").write_text("print('app v2')\n", encoding="utf-8")
        self.assertEqual(self.apply()[0], 0)
        second = os.readlink(self.current)
        code, out, err = self.run_main("--rollback", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("rollback", out)
        self.assertIn("would point", out)
        self.assertEqual(os.readlink(self.current), second)
        self.assertEqual(os.readlink(self.previous), first)

    def test_rollback_without_a_previous_release_is_refused(self) -> None:
        self.assertEqual(self.apply()[0], 0)
        code, out, err = self.run_main("--rollback")
        self.assertEqual(code, 2)
        self.assertIn("no", err)
        self.assertIn(str(self.previous), err)

    def test_a_rejected_caddyfile_is_restored(self) -> None:
        self.recorder.validate_rc = 1
        code, out, err = self.apply()
        self.assertEqual(code, 1)
        self.assertIn("restored it", err)
        self.assertEqual(self.caddyfile.read_text(encoding="utf-8"), PRODUCTION_CADDY)

    def test_dns_is_created_once_and_then_reads_same(self) -> None:
        address = {"value": ""}
        calls = []

        def resolve(name):
            return [address["value"]] if address["value"] else []

        def api(token, method, path, body=None):
            calls.append((method, path, body))
            if path.startswith("/zones?"):
                return {"success": True, "result": [{"id": "zone1", "name": "odile.fyi"}]}
            if method == "GET":
                return {"success": True, "result": []}
            address["value"] = body["content"]
            return {"success": True, "result": {"id": "record1"}}

        deploy.resolve_a = resolve
        deploy.cloudflare_api = api
        code, out, err = self.apply("--dns-ip", "203.0.113.9")
        self.assertEqual(code, 0, err)
        self.assertIn("create       test.odile.fyi A 203.0.113.9 (DNS-only)", out)
        create = [call for call in calls if call[0] == "POST"]
        self.assertEqual(len(create), 1)
        self.assertEqual(create[0][2]["proxied"], False)
        self.assertEqual(create[0][2]["content"], "203.0.113.9")

        calls.clear()
        code, out, err = self.apply("--dns-ip", "203.0.113.9")
        self.assertEqual(code, 0, err)
        self.assertIn("same         test.odile.fyi A 203.0.113.9 (DNS-only)", out)
        self.assertEqual(calls, [])


class BenchConfigTests(unittest.TestCase):
    def test_the_bench_config_is_derived_without_mutating_production(self) -> None:
        before = json.dumps(PRODUCTION_CONFIG, sort_keys=True)
        bench = deploy.bench_config(PRODUCTION_CONFIG)
        self.assertEqual(json.dumps(PRODUCTION_CONFIG, sort_keys=True), before)
        self.assertEqual(set(bench), set(PRODUCTION_CONFIG) | {"environment"})
        self.assertEqual(bench["near_api_key"], PRODUCTION_CONFIG["near_api_key"])
        self.assertEqual(bench["mail_relay"], PRODUCTION_CONFIG["mail_relay"])
        self.assertNotEqual(bench["backup_repo_url"], PRODUCTION_CONFIG["backup_repo_url"])
        self.assertEqual(bench["environment"], "bench")


class SeedConfigUpgradeTests(unittest.TestCase):
    """ODL-949: an existing bench config is upgraded, not left to fail at start.

    The bench config is derived once, when it is created. When `main`'s
    `seed/seed.py` later refuses a config without a key (ODL-469's
    `mail_relay.tls_ca`), the shipped service exits 2 at start and the deploy
    ends on `GET /seed 502`. The repair merges only the required keys the file
    lacks, from production; an operator's own keys are never rewritten, and a
    value that is present but wrong is named with a fix rather than replaced.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.config = base / "root/.odile/seed-config.test.json"
        self.prod = base / "root/.odile/seed-config.json"
        self.config.parent.mkdir(parents=True)
        self.saved = (deploy.CONFIG_FILE, deploy.PROD_CONFIG, deploy.chown)
        deploy.CONFIG_FILE = self.config
        deploy.PROD_CONFIG = self.prod
        deploy.chown = lambda path, ids: None
        self.bench = deploy.bench_config(PRODUCTION_CONFIG)
        self.write(self.prod, PRODUCTION_CONFIG)

    def tearDown(self) -> None:
        deploy.CONFIG_FILE, deploy.PROD_CONFIG, deploy.chown = self.saved
        self.tmp.cleanup()

    @staticmethod
    def write(path: Path, document: dict) -> None:
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)

    def ensure(self, dry: bool = False) -> tuple[bool | None, str | None, str]:
        """(changed, refusal, stdout); a refusal is what SystemExit carried."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                return deploy.ensure_config(dry, ROOT), None, out.getvalue()
            except SystemExit as exc:
                self.assertIsInstance(exc.code, str)
                return None, str(exc.code), out.getvalue()

    def test_a_missing_required_key_is_merged_and_the_shipping_seed_accepts_it(self) -> None:
        stale = json.loads(json.dumps(self.bench))
        del stale["mail_relay"]["tls_ca"]
        self.write(self.config, stale)

        changed, refusal, out = self.ensure()

        self.assertIsNone(refusal)
        self.assertTrue(changed)
        self.assertIn("mail_relay.tls_ca", out)
        self.assertIn(str(self.prod), out)
        # The authority is the module this deploy ships, not a copy of its rules.
        seedmod.load_config(str(self.config))
        merged = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(merged["mail_relay"]["tls_ca"],
                         PRODUCTION_CONFIG["mail_relay"]["tls_ca"])
        # Merged, not re-derived: the bench's own values survive untouched.
        self.assertEqual(merged["environment"], "bench")
        self.assertTrue(merged["backup_repo_url"].endswith("/tenants/test-{slug}"))
        self.assertEqual(merged["mail_relay"]["host"], PRODUCTION_CONFIG["mail_relay"]["host"])
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        # And the next run converges instead of merging again.
        changed, refusal, out = self.ensure()
        self.assertEqual((changed, refusal), (False, None))
        self.assertIn("same", out)

    def test_an_operator_edited_config_that_still_loads_is_left_byte_identical(self) -> None:
        edited = json.loads(json.dumps(self.bench))
        edited["model"] = "the-operator-chose-this-model"
        edited["mail_relay"]["tls_ca"] = ("-----BEGIN CERTIFICATE-----\n"
                                          "OPERATOROWNCA\n"
                                          "-----END CERTIFICATE-----\n")
        edited["odile_operator_note"] = "hand-edited on the bench"
        self.write(self.config, edited)
        before = self.config.read_bytes()

        changed, refusal, out = self.ensure()

        self.assertEqual((changed, refusal), (False, None))
        self.assertIn("same", out)
        self.assertEqual(self.config.read_bytes(), before)
        seedmod.load_config(str(self.config))

    def test_an_operator_edited_value_the_seed_refuses_is_named_with_a_working_fix(self) -> None:
        broken = json.loads(json.dumps(self.bench))
        broken["mail_relay"]["tls_ca"] = "not a PEM certificate"
        self.write(self.config, broken)
        before = self.config.read_bytes()

        changed, refusal, out = self.ensure()

        self.assertIsNone(changed)
        self.assertIn(str(self.config), refusal or "")
        self.assertIn("mail_relay.tls_ca", refusal or "")
        self.assertIn("not a PEM certificate", refusal or "")  # the seed's own message
        self.assertIn("fix: ", refusal or "")
        # Refused, not rewritten: the operator's file is theirs until they say so.
        self.assertEqual(self.config.read_bytes(), before)
        # The printed line is the repair, and it works.
        fix = [line for line in (refusal or "").splitlines() if line.startswith("fix: ")][0]
        subprocess.run(fix[len("fix: "):], shell=True, check=True)
        seedmod.load_config(str(self.config))
        changed, refusal, _ = self.ensure()
        self.assertEqual((changed, refusal), (False, None))

    def test_a_required_key_production_lacks_is_named_and_not_invented(self) -> None:
        production = json.loads(json.dumps(PRODUCTION_CONFIG))
        del production["mail_relay"]["tls_ca"]
        self.write(self.prod, production)
        stale = json.loads(json.dumps(self.bench))
        del stale["mail_relay"]["tls_ca"]
        self.write(self.config, stale)

        changed, refusal, _ = self.ensure()

        self.assertIsNone(changed)
        self.assertIn("mail_relay.tls_ca", refusal or "")
        self.assertIn(str(self.prod), refusal or "")
        self.assertNotIn("tls_ca", json.loads(self.config.read_text(encoding="utf-8"))["mail_relay"])

    def test_the_dry_run_names_the_merge_and_writes_nothing(self) -> None:
        stale = json.loads(json.dumps(self.bench))
        del stale["mail_relay"]["tls_ca"]
        self.write(self.config, stale)
        before = self.config.read_bytes()

        changed, refusal, out = self.ensure(dry=True)

        self.assertEqual((changed, refusal), (True, None))
        self.assertIn("would merge", out)
        self.assertIn("mail_relay.tls_ca", out)
        self.assertEqual(self.config.read_bytes(), before)

    def test_the_dry_run_refuses_what_the_apply_refuses(self) -> None:
        broken = json.loads(json.dumps(self.bench))
        broken["mail_relay"]["tls_ca"] = "not a PEM certificate"
        self.write(self.config, broken)

        changed, refusal, _ = self.ensure(dry=True)

        self.assertIsNone(changed)
        self.assertIn("mail_relay.tls_ca", refusal or "")

    def test_a_merge_the_seed_still_refuses_is_refused_before_the_file_is_written(self) -> None:
        # The verifier's repro (2026-11-23): production's own value is wrong, so
        # the merge cannot repair the file. The apply must refuse like the dry
        # run — before `write_atomic` — and leave the operator's bytes alone.
        production = json.loads(json.dumps(PRODUCTION_CONFIG))
        production["mail_relay"]["tls_ca"] = "not a PEM certificate"
        self.write(self.prod, production)
        stale = json.loads(json.dumps(self.bench))
        del stale["mail_relay"]["tls_ca"]
        self.write(self.config, stale)
        before = self.config.read_bytes()

        _, dry_refusal, _ = self.ensure(dry=True)
        changed, refusal, out = self.ensure()

        self.assertIsNone(changed)
        self.assertEqual(refusal, dry_refusal)
        self.assertIn("mail_relay.tls_ca", refusal or "")
        self.assertIn("not a PEM certificate", refusal or "")
        # The bad value is production's, so the fix is there — not a copy of it.
        self.assertIn("merged from", refusal or "")
        self.assertIn(f"fix: fix mail_relay.tls_ca in {self.prod}", refusal or "")
        self.assertIn("merge", out)
        self.assertEqual(self.config.read_bytes(), before)

    def test_a_refusal_that_names_no_required_path_names_its_own_field(self) -> None:
        # `near_api_key` is validated by the shipping loader but is not a path
        # the deployer merges. The refusal must name the field the message
        # names, say it is present-but-wrong, and not offer the relay's PEM.
        broken = json.loads(json.dumps(self.bench))
        broken["near_api_key"] = ""
        self.write(self.config, broken)
        before = self.config.read_bytes()

        changed, refusal, _ = self.ensure()

        self.assertIsNone(changed)
        self.assertIn("near_api_key", refusal or "")
        self.assertIn("present but the seed refuses its value", refusal or "")
        self.assertNotIn("relay's own PEM", refusal or "")
        self.assertNotIn("absent from both configs", refusal or "")
        self.assertEqual(self.config.read_bytes(), before)
        fix = [line for line in (refusal or "").splitlines() if line.startswith("fix: ")][0]
        subprocess.run(fix[len("fix: "):], shell=True, check=True)
        seedmod.load_config(str(self.config))
        changed, refusal, _ = self.ensure()
        self.assertEqual((changed, refusal), (False, None))

    def test_a_fresh_derivation_is_validated_before_it_is_written(self) -> None:
        production = json.loads(json.dumps(PRODUCTION_CONFIG))
        del production["mail_relay"]["tls_ca"]
        self.write(self.prod, production)

        changed, refusal, _ = self.ensure()

        self.assertIsNone(changed)
        self.assertIn("mail_relay.tls_ca", refusal or "")
        self.assertIn(str(self.prod), refusal or "")
        self.assertFalse(self.config.exists())

    def test_the_required_list_is_exactly_what_the_shipping_seed_refuses(self) -> None:
        """Alarm on drift: `main` gaining a key must fail this test, not a deploy."""
        minimal: dict = {}
        for path in deploy.REQUIRED_CONFIG_PATHS:
            node = minimal
            for name in path[:-1]:
                node = node.setdefault(name, {})
            source = PRODUCTION_CONFIG
            for name in path:
                source = source[name]
            node[path[-1]] = source
        self.write(self.config, minimal)
        # Everything the deployer merges is enough for the shipping loader…
        seedmod.load_config(str(self.config))
        # …and every name on the list is a key that loader genuinely refuses.
        for required in deploy.REQUIRED_CONFIG_PATHS:
            without = json.loads(json.dumps(minimal))
            node = without
            for name in required[:-1]:
                node = node[name]
            del node[required[-1]]
            self.write(self.config, without)
            with self.assertRaises(seedmod.ConfigError, msg=".".join(required)):
                seedmod.load_config(str(self.config))


class WorkerConfigTests(unittest.TestCase):
    """ODL-1118: the register worker writes pairs where the bench seed reads them.

    `odilectl provision --worker` reads `seed_backup_pairs` from
    `/root/.odile/config.test.yaml` and falls back to the production path when
    the key is absent, while `odile-bench-seed.service` reads
    `ODILE_SEED_BACKUP_PAIRS` from bench.env. The deploy pins the two together:
    an absent key is appended (0600, existing bytes kept), a key naming another
    path is refused with nothing written, and the expected path is the rendered
    env line rather than a second literal.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.path = base / "root/.odile/config.test.yaml"
        self.path.parent.mkdir(parents=True)
        self.original = b"provider: fixture\nreseller_key: fixture\n"
        self.path.write_bytes(self.original)
        os.chmod(self.path, 0o600)
        self.saved = deploy.WORKER_CONFIG
        deploy.WORKER_CONFIG = self.path

    def tearDown(self) -> None:
        deploy.WORKER_CONFIG = self.saved
        self.tmp.cleanup()

    @staticmethod
    def env_pairs_path() -> str:
        prefix = "ODILE_SEED_BACKUP_PAIRS="
        values = [line[len(prefix):] for line in deploy.render_env().splitlines()
                  if line.startswith(prefix)]
        assert len(values) == 1, values
        return values[0]

    def ensure(self, dry: bool = False) -> tuple[bool | None, str | None, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                return deploy.ensure_worker_config(dry), None, out.getvalue()
            except SystemExit as exc:
                self.assertIsInstance(exc.code, str)
                return None, str(exc.code), out.getvalue()

    def test_the_worker_config_pairs_path_is_the_env_path(self) -> None:
        expected = self.env_pairs_path()

        changed, refusal, out = self.ensure()

        self.assertIsNone(refusal)
        self.assertTrue(changed)
        self.assertIn("add", out)
        raw = self.path.read_bytes()
        self.assertTrue(raw.startswith(self.original),
                        "the existing config bytes are kept as a prefix")
        self.assertEqual(raw, self.original +
                         f"seed_backup_pairs: {expected}\n".encode("utf-8"))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        # The worker's own loader resolves the same path the bench env names.
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from odilectl.config import Config
        self.assertEqual(Config.load(self.path).path_value("seed_backup_pairs"),
                         Path(expected))
        # A second run converges.
        changed, refusal, out = self.ensure()
        self.assertEqual((changed, refusal), (False, None))
        self.assertIn("same", out)

    def test_a_worker_config_naming_another_pairs_file_is_refused(self) -> None:
        expected = self.env_pairs_path()
        configured = "/var/lib/odile/seed-backup-pairs.json"
        self.path.write_text(
            f"provider: fixture\nseed_backup_pairs: {configured}\n",
            encoding="utf-8")
        os.chmod(self.path, 0o600)
        before = self.path.read_bytes()

        changed, refusal, out = self.ensure()

        self.assertIsNone(changed)
        self.assertIn(configured, refusal or "")
        self.assertIn(expected, refusal or "")
        self.assertIn(str(self.path), refusal or "")
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_dry_run_names_the_added_line_and_writes_nothing(self) -> None:
        expected = self.env_pairs_path()

        changed, refusal, out = self.ensure(dry=True)

        self.assertEqual((changed, refusal), (True, None))
        self.assertIn("would add", out)
        self.assertIn(expected, out)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_a_missing_worker_config_is_named(self) -> None:
        self.path.unlink()

        changed, refusal, out = self.ensure()

        self.assertIsNone(changed)
        self.assertIn(str(self.path), refusal or "")


class PortGuardTests(unittest.TestCase):
    """ODL-936: a foreign holder is refused, a deleted worktree's orphan is reaped."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.saved = (deploy.port_holders, deploy.is_bench_unit, deploy.terminate)
        deploy.is_bench_unit = lambda pid: False
        self.terminated: list[int] = []
        deploy.terminate = lambda pid: self.terminated.append(pid)

    def tearDown(self) -> None:
        deploy.port_holders, deploy.is_bench_unit, deploy.terminate = self.saved
        self.tmp.cleanup()

    @staticmethod
    def holder(cwd: Path, pid: int = 4242) -> list[dict]:
        return [{"pid": pid, "command": "python3 -m http.server 8082",
                 "cwd": str(cwd)}]

    def test_a_live_foreign_holder_is_refused_and_named(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                deploy.ensure_port_free(False, (8082,),
                                        holders=lambda port: self.holder(self.base))
        self.assertEqual(caught.exception.code, 2)
        message = err.getvalue()
        self.assertIn("pid 4242", message)
        self.assertIn("python3 -m http.server 8082", message)
        self.assertIn("not odile-bench", message)
        self.assertEqual(self.terminated, [])
        self.assertNotIn("would reap", out.getvalue())

    def test_an_orphan_whose_worktree_is_gone_is_reaped(self) -> None:
        worktree = self.base / ".worktrees" / "t_gone"
        (worktree / "sub").mkdir(parents=True)
        cwd = worktree / "sub"
        shutil.rmtree(worktree)
        state = {"held": True}

        def holders(port: int) -> list[dict]:
            return self.holder(cwd) if state["held"] else []

        def terminate(pid: int) -> None:
            self.terminated.append(pid)
            state["held"] = False

        deploy.terminate = terminate
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            changed = deploy.ensure_port_free(False, (8082,), holders=holders)
        self.assertTrue(changed)
        self.assertIn("whose worktree is gone", out.getvalue())
        self.assertIn("reap", out.getvalue())
        self.assertEqual(self.terminated, [4242])

    def test_the_dry_run_names_the_reap_and_kills_nothing(self) -> None:
        worktree = self.base / ".worktrees" / "t_gone"
        worktree.mkdir(parents=True)
        cwd = worktree / "sub"
        worktree.rename(self.base / "moved")  # cwd's parent is gone
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            changed = deploy.ensure_port_free(True, (8082,),
                                              holders=lambda port: self.holder(cwd))
        self.assertTrue(changed)
        self.assertIn("would reap", out.getvalue())
        self.assertEqual(self.terminated, [])

    def test_the_benchs_own_holder_is_the_healthy_case(self) -> None:
        deploy.is_bench_unit = lambda pid: True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            changed = deploy.ensure_port_free(False, (8082,),
                                              holders=lambda port: self.holder(self.base))
        self.assertFalse(changed)
        self.assertIn("held by odile-bench", out.getvalue())
        self.assertEqual(self.terminated, [])


class ProbeTickTests(unittest.TestCase):
    """ODL-936: one line every tick; red feeds the HQ alert path."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.script = self.base / "check_bench.sh"
        self.script.write_text("#!/bin/sh\n", encoding="utf-8")
        self.saved = (deploy.PROBE_SCRIPT, deploy.PROBE_TIMEOUT, deploy.run,
                      deploy.open_bench_alert, deploy.resolve_bench_alert,
                      deploy.port_holders, deploy.is_bench_unit, deploy.terminate,
                      deploy.wait_for_bench)
        deploy.PROBE_SCRIPT = self.script
        # The tick looks at the live port before it probes; keep the test off
        # this host's 8082 unless a test puts a holder there.
        deploy.port_holders = lambda port: []
        # ODL-353 follow-up: the tick waits for the bench's listener before it
        # probes. Already bound is the steady state, so the wait costs nothing
        # and prints nothing — the wait's own class asserts the rest.
        deploy.wait_for_bench = lambda *args, **kwargs: 0.0
        deploy.is_bench_unit = lambda pid: False
        self.terminated: list[int] = []
        deploy.terminate = lambda pid: self.terminated.append(pid)
        self.opened: list[str] = []
        self.resolved: list[int] = []
        deploy.open_bench_alert = lambda line, now: self.opened.append(line)
        deploy.resolve_bench_alert = lambda now: (self.resolved.append(now), True)[1]

    def tearDown(self) -> None:
        (deploy.PROBE_SCRIPT, deploy.PROBE_TIMEOUT, deploy.run,
         deploy.open_bench_alert, deploy.resolve_bench_alert,
         deploy.port_holders, deploy.is_bench_unit, deploy.terminate,
         deploy.wait_for_bench) = self.saved
        self.tmp.cleanup()

    def tick(self, returncode: int, text: str) -> tuple[int, str]:
        def fake_run(command, **kwargs):
            return subprocess.CompletedProcess(
                args=command, returncode=returncode,
                stdout=text if returncode == 0 else "",
                stderr="" if returncode == 0 else text)

        deploy.run = fake_run
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.probe_tick()
        return code, out.getvalue()

    def test_a_red_probe_prints_its_one_line_and_raises_the_alert(self) -> None:
        line = ("bench probe: FAIL https://test.odile.fyi/ -> 404 server: none "
                "(want 200 with server: odile-bench); 127.0.0.1:8082 pid 77 "
                "/usr/bin/python3 seed/seed.py serve")
        code, out = self.tick(1, line)
        self.assertEqual(code, 1)
        self.assertEqual(out.count(line), 1)
        self.assertEqual(self.opened, [line])
        self.assertEqual(self.resolved, [])

    def test_a_green_probe_prints_one_line_and_resolves_the_alert(self) -> None:
        line = ("bench probe: OK https://test.odile.fyi/ -> 200 server: odile-bench; "
                "127.0.0.1:8082 pid 9 /usr/bin/python3 /opt/odile-test/current/app.py")
        code, out = self.tick(0, line)
        self.assertEqual(code, 0)
        self.assertEqual(out.count(line), 1)
        self.assertEqual(self.opened, [])
        self.assertEqual(len(self.resolved), 1)

    def test_a_missing_probe_is_its_own_exit_and_names_the_path(self) -> None:
        deploy.PROBE_SCRIPT = self.base / "missing.sh"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.probe_tick()
        self.assertEqual(code, 2)
        self.assertIn(str(deploy.PROBE_SCRIPT), out.getvalue())

    def test_the_timer_path_needs_no_root(self) -> None:
        deploy.PROBE_SCRIPT = self.script
        deploy_run = deploy.run
        deploy.run = lambda command, **kwargs: subprocess.CompletedProcess(
            args=command, returncode=0, stdout="bench probe: OK line\n", stderr="")
        calls = []
        saved_root = deploy.require_root
        deploy.require_root = lambda: calls.append("root")
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = deploy.main(["--probe-tick"])
        finally:
            deploy.require_root = saved_root
            deploy.run = deploy_run
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])

    def test_a_free_port_adds_no_line_to_the_probe(self) -> None:
        deploy.resolve_bench_alert = lambda now: False  # no open alert
        line = ("bench probe: OK https://test.odile.fyi/ -> 200 server: odile-bench; "
                "127.0.0.1:8082 pid 9 /usr/bin/python3 /opt/odile-test/current/app.py")
        code, out = self.tick(0, line)
        self.assertEqual(code, 0)
        self.assertEqual(out, line + "\n")

    def test_the_tick_reaps_a_deleted_worktrees_orphan_and_starts_the_unit(self) -> None:
        """The 2026-11-21 orphan must die with its worktree, not with a deploy."""
        worktree = self.base / ".worktrees" / "t_gone"
        (worktree / "sub").mkdir(parents=True)
        cwd = worktree / "sub"
        shutil.rmtree(worktree)
        state = {"held": True}
        deploy.port_holders = lambda port: (
            [{"pid": 4242, "command": "seed.py serve", "cwd": str(cwd)}]
            if state["held"] else []
        )

        def terminate(pid: int) -> None:
            self.terminated.append(pid)
            state["held"] = False

        deploy.terminate = terminate
        line = ("bench probe: OK https://test.odile.fyi/ -> 200 server: odile-bench; "
                "127.0.0.1:8082 pid 9 /usr/bin/python3 /opt/odile-test/current/app.py")
        commands: list[list[str]] = []

        def fake_run(command, **kwargs):
            commands.append(command)
            if command[-1] == deploy.APP_HEALTH:
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout="ok\n", stderr="")
            if command[0] == deploy.SYSTEMCTL and command[1:2] == ["is-active"]:
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout="active\n", stderr="")
            if command[0] == deploy.SYSTEMCTL and command[1:2] == ["start"]:
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout="", stderr="")
            return subprocess.CompletedProcess(
                args=command, returncode=0, stdout=line + "\n", stderr="")

        deploy.run = fake_run
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.probe_tick()
        shown = out.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(self.terminated, [4242])
        self.assertIn("whose worktree is gone", shown)
        self.assertIn([deploy.SYSTEMCTL, "start", deploy.UNIT_SITE_NAME], commands)
        self.assertEqual(shown.count(line), 1)
        self.assertLess(shown.index("whose worktree is gone"), shown.index(line))
        self.assertEqual(self.opened, [])
        self.assertEqual(len(self.resolved), 1)

    def test_the_tick_leaves_a_foreign_holder_to_the_deployers_refusal(self) -> None:
        """A stranger on 8082 is not the tick's to kill: it probes red and alerts."""
        deploy.port_holders = lambda port: [{
            "pid": 5151, "command": "python3 -m http.server 8082",
            "cwd": str(self.base)}]
        line = ("bench probe: FAIL https://test.odile.fyi/ -> 200 server: odile-bench, "
                "account page: no (want 200, server: odile-bench, the join form); "
                "127.0.0.1:8082 pid 5151 python3 -m http.server 8082")
        code, out = self.tick(1, line)
        self.assertEqual(code, 1)
        self.assertEqual(self.terminated, [])
        self.assertEqual(out.count(line), 1)
        self.assertIn("pid 5151", out)
        self.assertEqual(self.opened, [line])
        self.assertEqual(self.resolved, [])


class ProbeWaitsForTheBindTests(unittest.TestCase):
    """ODL-353 follow-up — the Persistent catch-up tick must not race the bind.

    On 2026-11-25T04:55:41Z the timer caught up the tick it missed during the
    reboot in the same second ``odile-bench.service`` (``Type=simple``) first
    bound 127.0.0.1:8082, so the tick's one line was ``bench probe: FAIL … 502``
    and the boot record's only failed unit was this one. The tick now waits
    (bounded) for the bench's listener before it probes; a bench that never
    binds still probes red and still raises the alert, because the wait is a
    measurement of the bench, never a substitute for the probe.
    """

    class Clock:
        """A monotonic clock whose sleep moves it; the tests never sleep."""

        def __init__(self, step: float = 0.2) -> None:
            self.now = 0.0
            self.step = step
            self.sleeps: list[float] = []

        def __call__(self) -> float:
            return self.now

        def sleep(self, seconds: float) -> None:
            self.sleeps.append(seconds)
            self.now += seconds

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.script = Path(self.tmp.name) / "check_bench.sh"
        self.script.write_text("#!/bin/sh\n", encoding="utf-8")
        self.saved = (deploy.PROBE_SCRIPT, deploy.run, deploy.port_holders,
                      deploy.open_bench_alert, deploy.resolve_bench_alert,
                      deploy.wait_for_bench)
        deploy.PROBE_SCRIPT = self.script
        deploy.port_holders = lambda port: []
        self.opened: list[str] = []
        deploy.open_bench_alert = lambda line, now: self.opened.append(line)
        deploy.resolve_bench_alert = lambda now: False

    def tearDown(self) -> None:
        (deploy.PROBE_SCRIPT, deploy.run, deploy.port_holders,
         deploy.open_bench_alert, deploy.resolve_bench_alert,
         deploy.wait_for_bench) = self.saved
        self.tmp.cleanup()

    def test_the_wait_returns_the_moment_the_listener_answers(self) -> None:
        clock = self.Clock()
        answers = [False, False, True]
        waited = deploy.wait_for_bench(1.0, listener=lambda port: answers.pop(0),
                                       clock=clock, sleep=clock.sleep)
        self.assertAlmostEqual(waited, 0.4)
        self.assertEqual(clock.sleeps, [0.2, 0.2])
        self.assertAlmostEqual(clock.now, 0.4)

    def test_the_wait_gives_up_at_its_deadline_and_returns_none(self) -> None:
        clock = self.Clock()
        waited = deploy.wait_for_bench(1.0, listener=lambda port: False,
                                       clock=clock, sleep=clock.sleep)
        self.assertIsNone(waited)
        self.assertGreaterEqual(clock.now, 1.0)
        self.assertGreater(len(clock.sleeps), 0)

    def test_an_already_bound_port_costs_no_sleep(self) -> None:
        clock = self.Clock()
        waited = deploy.wait_for_bench(1.0, listener=lambda port: True,
                                       clock=clock, sleep=clock.sleep)
        self.assertEqual(waited, 0.0)
        self.assertEqual(clock.sleeps, [])

    def test_the_tick_waits_before_it_probes_and_says_how_long(self) -> None:
        order: list[str] = []
        line = ("bench probe: OK https://test.odile.fyi/ -> 200 server: odile-bench; "
                "127.0.0.1:8082 pid 9 /usr/bin/python3 /opt/odile-test/current/app.py")

        def wait(*args, **kwargs):
            order.append("wait")
            return 1.4

        def fake_run(command, **kwargs):
            order.append("probe")
            return subprocess.CompletedProcess(args=command, returncode=0,
                                               stdout=line + "\n", stderr="")

        deploy.wait_for_bench = wait
        deploy.run = fake_run
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.probe_tick()
        shown = out.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(order, ["wait", "probe"])
        self.assertIn("127.0.0.1:8082 accepting after 1.4s", shown)
        self.assertLess(shown.index("accepting after 1.4s"), shown.index(line))

    def test_a_bench_that_never_binds_still_probes_red_and_alerts(self) -> None:
        line = ("bench probe: FAIL https://test.odile.fyi/ -> 502 server: odile-bench; "
                "127.0.0.1:8082 no listener")
        deploy.wait_for_bench = lambda *args, **kwargs: None
        deploy.run = lambda command, **kwargs: subprocess.CompletedProcess(
            args=command, returncode=1, stdout="", stderr=line + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.probe_tick()
        shown = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("did not accept a connection within", shown)
        self.assertEqual(shown.count(line), 1)
        self.assertEqual(self.opened, [line])
        self.assertLess(shown.index("did not accept a connection"), shown.index(line))


def parse_unit_text(text: str) -> dict[str, dict[str, list[str]]]:
    """A rendered systemd unit as {section: {key: [values]}}.

    systemd repeats a key rather than making a list, so values are kept in
    order; `#` and `;` start a comment line and blank lines are skipped.
    """
    data: dict[str, dict[str, list[str]]] = {}
    section: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            data.setdefault(section, {})
            continue
        key, _, value = line.partition("=")
        if section is None:
            raise AssertionError(f"{raw!r} is outside a section")
        data[section].setdefault(key.strip(), []).append(value.strip())
    return data


def one(unit: dict[str, dict[str, list[str]]], section: str, key: str) -> str:
    values = unit.get(section, {}).get(key, [])
    if len(values) != 1:
        raise AssertionError(f"[{section}] {key} has {len(values)} values: {values}")
    return values[0]


def option(argv: list[str], name: str) -> str:
    """The value after `name`, failing when the flag is absent."""
    if name not in argv:
        raise AssertionError(f"{name} is not in {argv}")
    return argv[argv.index(name) + 1]


class RoadmapUnitTests(unittest.TestCase):
    """ODL-980 — the bench's roadmap page is refreshed by its own unit.

    Before this card the only writer was `ensure_roadmap()`, which returned
    early whenever the file existed, so the bench served an 18 November render
    through every deploy. These tests are the fence on the three properties
    that make the unit a refresh rather than another cache: it reads the live
    HQ checkout, it writes the bench's own two paths (never production's), and
    its timer is the fifteen-minute `Persistent` shape HQ uses.
    """

    def setUp(self) -> None:
        self.unit = parse_unit_text(deploy.render_unit(ROADMAP_TEMPLATE))
        self.timer = parse_unit_text(deploy.render_unit(ROADMAP_TIMER_TEMPLATE))

    def service(self, key: str) -> str:
        return one(self.unit, "Service", key)

    def test_type_and_user(self) -> None:
        # A oneshot because the timer owns the schedule; root because the board
        # database is under /root/.hermes and the page under the bench's state.
        self.assertEqual(self.service("Type"), "oneshot")
        self.assertEqual(self.service("User"), "root")

    def test_working_directory_is_the_hq_checkout(self) -> None:
        self.assertEqual(self.service("WorkingDirectory"), "%h/odile")

    def test_exec_start_runs_the_hq_generator_on_the_hq_backlog(self) -> None:
        argv = shlex.split(self.service("ExecStart"))
        self.assertEqual(argv[0], "/usr/bin/python3")
        self.assertEqual(argv[1], "%h/odile/tools/roadmap_page.py")
        self.assertEqual(option(argv, "--backlog"), "%h/odile/docs/backlog.yaml")
        # The bench's own file, which is what ODILE_ROADMAP points app.py at.
        self.assertEqual(option(argv, "--out"), "/var/lib/odile-test/roadmap.html")
        self.assertEqual(option(argv, "--source-file"),
                         "/var/lib/odile-test/roadmap-source")

    def test_exec_start_pre_refreshes_the_footer_source_file(self) -> None:
        pre = shlex.split(self.service("ExecStartPre"))
        self.assertEqual(pre[:2], ["/bin/sh", "-c"])
        body = pre[2]
        self.assertRegex(body, r"git\s+-C\s+%h/odile\s+rev-parse\s+--short\s+HEAD")
        self.assertRegex(body, r">\s*/var/lib/odile-test/roadmap-source(?:\s|$)")
        self.assertNotIn("/opt/odile-test", body)

    def test_nothing_reads_the_deployed_tree_or_production_state(self) -> None:
        for section, keys in self.unit.items():
            for key, values in keys.items():
                for value in values:
                    self.assertNotIn("/opt/odile-test", value, f"[{section}] {key}")
                    # /var/lib/odile is production's state; the bench has its own.
                    # /var/lib/odile/recycle is the shared, disk-backed recycle
                    # scratch (ADR-009), bound into the worker's private /var/tmp.
                    self.assertNotRegex(value, r"/var/lib/odile/(?!test|recycle)", f"[{section}] {key}")

    def test_the_state_path_and_the_board_directory_stay_writable(self) -> None:
        # ProtectSystem=strict makes /var read-only; ProtectHome=read-only needs
        # the board directory writable for SQLite's -shm beside the WAL database.
        writable = self.unit["Service"]["ReadWritePaths"]
        self.assertIn("/var/lib/odile-test", writable)
        self.assertIn("/root/.hermes/kanban/boards/odile", writable)
        self.assertEqual(self.service("ProtectSystem"), "strict")

    def test_the_timer_is_fifteen_minutes_and_persistent(self) -> None:
        self.assertEqual(one(self.timer, "Timer", "OnCalendar"), "*:0/15")
        self.assertEqual(one(self.timer, "Timer", "Persistent"), "true")
        self.assertEqual(one(self.timer, "Timer", "RandomizedDelaySec"), "0")
        self.assertEqual(one(self.timer, "Timer", "Unit"),
                         "odile-bench-roadmap.service")
        self.assertEqual(one(self.timer, "Install", "WantedBy"), "timers.target")

    def test_rendering_twice_is_identical(self) -> None:
        self.assertEqual(deploy.render_unit(ROADMAP_TEMPLATE),
                         deploy.render_unit(ROADMAP_TEMPLATE))
        self.assertEqual(deploy.render_unit(ROADMAP_TIMER_TEMPLATE),
                         deploy.render_unit(ROADMAP_TIMER_TEMPLATE))


SERVER_SOURCE = '''\
import argparse, pathlib
parser = argparse.ArgumentParser()
parser.add_argument("--backlog"); parser.add_argument("--out")
parser.add_argument("--source-file"); parser.add_argument("--template")
args = parser.parse_args()
source = pathlib.Path(args.source_file).read_text(encoding="utf-8").strip()
pathlib.Path(args.out).write_text("rendered source %s\\n" % source, encoding="utf-8")
'''


def git_fixture(root: Path, filename: str = "README") -> str:
    """A one-commit checkout under `root`; returns its short HEAD."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("GIT_")}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": env.get("GIT_AUTHOR_NAME", "Bench Fixture"),
                "GIT_AUTHOR_EMAIL": env.get("GIT_AUTHOR_EMAIL", "bench@odile.fyi"),
                "GIT_COMMITTER_NAME": env.get("GIT_COMMITTER_NAME", "Bench Fixture"),
                "GIT_COMMITTER_EMAIL": env.get("GIT_COMMITTER_EMAIL", "bench@odile.fyi")})
    root.mkdir(parents=True, exist_ok=True)
    (root / filename).write_text("fixture\n", encoding="utf-8")
    for command in (["git", "init", "-q", "-b", "main"],
                    ["git", "add", "-A"],
                    ["git", "commit", "-q", "-m", "fixture"]):
        subprocess.run(command, cwd=root, check=True, env=env, capture_output=True)
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                          check=True, env=env, capture_output=True,
                          text=True).stdout.strip()


class RoadmapCacheTests(unittest.TestCase):
    """ODL-980 — a deploy regenerates a missing or stale cache, and says so."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.page = self.base / "state/roadmap.html"
        self.source = self.base / "state/roadmap-source"
        self.page.parent.mkdir(parents=True)
        self.generator = self.base / "roadmap_page.py"
        self.generator.write_text(SERVER_SOURCE, encoding="utf-8")
        self.backlog = self.base / "backlog.yaml"
        self.backlog.write_text("milestones: []\n", encoding="utf-8")
        self.template = self.base / "roadmap.html"
        self.template.write_text("<html></html>\n", encoding="utf-8")
        self.hq = self.base / "hq"
        self.sha = git_fixture(self.hq)
        self.saved = (deploy.ROADMAP_PATH, deploy.ROADMAP_SOURCE,
                      deploy.ROADMAP_CANDIDATES, deploy.HQ_CHECKOUT,
                      deploy.ROADMAP_REFRESH_SECONDS)
        deploy.ROADMAP_PATH = self.page
        deploy.ROADMAP_SOURCE = self.source
        deploy.ROADMAP_CANDIDATES = ((self.generator,),
                                     (self.backlog,),
                                     (self.template,))
        deploy.HQ_CHECKOUT = self.hq

    def tearDown(self) -> None:
        (deploy.ROADMAP_PATH, deploy.ROADMAP_SOURCE, deploy.ROADMAP_CANDIDATES,
         deploy.HQ_CHECKOUT, deploy.ROADMAP_REFRESH_SECONDS) = self.saved
        self.tmp.cleanup()

    def stale(self) -> None:
        self.page.write_text("18 November render\n", encoding="utf-8")
        old = time.time() - deploy.ROADMAP_REFRESH_SECONDS - 60
        os.utime(self.page, (old, old))

    def capture(self, dry: bool) -> tuple[bool, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            changed = deploy.ensure_roadmap(dry)
        return changed, out.getvalue()

    def test_a_fresh_cache_is_left_alone(self) -> None:
        self.page.write_text("fresh\n", encoding="utf-8")
        changed, shown = self.capture(False)
        self.assertFalse(changed)
        self.assertIn("same", shown)
        self.assertEqual(self.page.read_text(encoding="utf-8"), "fresh\n")
        self.assertFalse(self.source.exists())

    def test_a_stale_cache_is_regenerated_from_the_hq_checkout(self) -> None:
        self.stale()
        changed, shown = self.capture(False)
        self.assertTrue(changed, shown)
        self.assertIn(f"source {self.sha}", shown)
        self.assertEqual(self.page.read_text(encoding="utf-8"),
                         f"rendered source {self.sha}\n")
        self.assertEqual(self.source.read_text(encoding="utf-8").strip(), self.sha)

    def test_a_missing_cache_is_generated(self) -> None:
        changed, shown = self.capture(False)
        self.assertTrue(changed, shown)
        self.assertTrue(self.page.is_file())

    def test_the_dry_run_names_the_generation_and_writes_nothing(self) -> None:
        self.stale()
        changed, shown = self.capture(True)
        self.assertTrue(changed)
        self.assertIn("would generate", shown)
        self.assertIn(f"source {self.sha}", shown)
        self.assertEqual(self.page.read_text(encoding="utf-8"), "18 November render\n")
        self.assertFalse(self.source.exists())

    def test_no_generator_on_the_host_names_the_503(self) -> None:
        deploy.ROADMAP_CANDIDATES = ((), (), ())
        changed, shown = self.capture(False)
        self.assertFalse(changed)
        self.assertIn(f"skip         {self.page}", shown)
        self.assertIn("503", shown)


class ReleaseRecordTests(unittest.TestCase):
    """ODL-980 — the deployed tree's short sha is recorded with the release."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.saved = (deploy.RELEASES, deploy.HQ_CHECKOUT)
        deploy.RELEASES = self.base / "releases"

    def tearDown(self) -> None:
        (deploy.RELEASES, deploy.HQ_CHECKOUT) = self.saved
        self.tmp.cleanup()

    def test_short_sha_reads_a_checkout_and_refuses_a_plain_directory(self) -> None:
        checkout = self.base / "checkout"
        sha = git_fixture(checkout)
        self.assertEqual(deploy.short_sha(checkout), sha)
        plain = self.base / "plain"
        plain.mkdir()
        self.assertIsNone(deploy.short_sha(plain))

    def test_the_release_record_carries_the_deployed_short_sha(self) -> None:
        source = self.base / "checkout"
        (source / "seed").mkdir(parents=True)
        (source / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
        sha = git_fixture(source, "app.py")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            digest, changed = deploy.ensure_release(False, source)
        self.assertTrue(changed, out.getvalue())
        record = (deploy.RELEASES / digest / "RELEASE").read_text(encoding="utf-8")
        self.assertIn(f"sha={sha}\n", record)
        self.assertIn(f"id={digest}\n", record)

    def test_a_tree_that_is_not_a_checkout_records_unknown(self) -> None:
        source = self.base / "plain"
        (source / "seed").mkdir(parents=True)
        (source / "app.py").write_text("print('app')\n", encoding="utf-8")
        (source / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            digest, changed = deploy.ensure_release(False, source)
        self.assertTrue(changed, out.getvalue())
        record = (deploy.RELEASES / digest / "RELEASE").read_text(encoding="utf-8")
        self.assertIn("sha=unknown\n", record)

    def test_a_converged_release_refreshes_a_record_that_lacks_the_sha(self) -> None:
        # Measured 2026-12-01T11:45Z: the bench's `current` pointed at a release
        # whose bytes came from a *worktree* by a deployer cut before this card,
        # so its record had no `sha=` line. The HQ checkout then carried the same
        # bytes (main had merged that work), the deployer printed `same` and the
        # footer named a revision the record did not — the invariant this card
        # adds, broken by convergence. A converged release must converge its
        # record too, or the only cure is deleting a release by hand.
        source = self.base / "checkout"
        (source / "seed").mkdir(parents=True)
        (source / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
        sha = git_fixture(source, "app.py")
        with contextlib.redirect_stdout(io.StringIO()):
            digest, _ = deploy.ensure_release(False, source)
        record_path = deploy.RELEASES / digest / "RELEASE"
        record_path.write_text(
            "source=/elsewhere/.worktrees/other\nid=%s\nfiles=2\nbytes=24\n"
            "deployed_at=2026-12-01T11:15:14Z\n" % digest, encoding="utf-8")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            digest2, changed = deploy.ensure_release(False, source)
        self.assertTrue(changed, out.getvalue())
        self.assertEqual(digest2, digest)
        record = record_path.read_text(encoding="utf-8")
        self.assertIn(f"source={source}\n", record)
        self.assertIn(f"sha={sha}\n", record)
        # The bytes were first copied at 11:15:14Z; a record refresh must not
        # claim they were copied now.
        self.assertIn("deployed_at=2026-12-01T11:15:14Z\n", record)
        self.assertIn(f"refresh      {record_path}", out.getvalue())

        # And a second apply is the convergence, not another rewrite.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            digest3, changed = deploy.ensure_release(False, source)
        self.assertFalse(changed, out.getvalue())
        self.assertEqual(digest3, digest)
        self.assertIn("same", out.getvalue())
        self.assertEqual(record_path.read_text(encoding="utf-8"), record)

    def test_the_dry_run_names_a_record_refresh_and_writes_nothing(self) -> None:
        source = self.base / "checkout"
        (source / "seed").mkdir(parents=True)
        (source / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
        git_fixture(source, "app.py")
        with contextlib.redirect_stdout(io.StringIO()):
            digest, _ = deploy.ensure_release(False, source)
        record_path = deploy.RELEASES / digest / "RELEASE"
        before = f"source=/elsewhere\nid={digest}\nfiles=2\nbytes=24\n"
        record_path.write_text(before, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _, changed = deploy.ensure_release(True, source)
        self.assertTrue(changed)
        self.assertIn("would refresh", out.getvalue())
        self.assertEqual(record_path.read_text(encoding="utf-8"), before)


class ReleaseHookTests(unittest.TestCase):
    """A release cut from a checkout carries the HQ-only sealed-unlock hook.

    Measured 2026-12-09T04:24:55Z: `sealed-initrd.sh exited 2: sealed-initrd:
    missing hook /opt/odile-test/releases/<id>/spike/sealed-unlock/initramfs/
    bb-sealed-unlock`. The hook lives under `/spike`, which `.git/info/exclude`
    keeps out of the repository, and a release copy is `git ls-files` — so the
    release never carried the file both `sealed-initrd.sh` and
    `sealed-image.sh` install. The bench worked around it with a host-only
    `pool_recycle_root`; this test makes the release carry the bytes instead.
    """

    HOOKS = ("spike/sealed-unlock/initramfs/bb-sealed-unlock",
             "spike/sealed-unlock/initramfs/check-sealed-boot.sh")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.saved = deploy.RELEASES
        deploy.RELEASES = self.base / "releases"
        self.source = self.base / "checkout"
        (self.source / "seed").mkdir(parents=True)
        (self.source / "seed" / "seed.py").write_text("print('seed')\n", encoding="utf-8")
        (self.source / "app.py").write_text("print('app')\n", encoding="utf-8")
        git_fixture(self.source)
        # The hook is HQ-only: it exists in the source tree and in no commit.
        for relative in self.HOOKS:
            path = self.source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# %s\n" % Path(relative).name, encoding="utf-8")

    def tearDown(self) -> None:
        deploy.RELEASES = self.saved
        self.tmp.cleanup()

    def test_a_release_copies_the_hook_the_image_builders_install(self) -> None:
        self.assertNotIn("spike/sealed-unlock/initramfs/bb-sealed-unlock",
                         subprocess.run(["git", "-C", str(self.source), "ls-files"],
                                        capture_output=True, text=True).stdout)
        with contextlib.redirect_stdout(io.StringIO()):
            digest, changed = deploy.ensure_release(False, self.source)
        self.assertTrue(changed)
        for relative in self.HOOKS:
            copied = deploy.RELEASES / digest / relative
            self.assertTrue(copied.is_file(),
                            "%s is missing from the release (%s)" % (relative, copied))
            self.assertEqual(copied.read_bytes(), (self.source / relative).read_bytes())

    def test_a_changed_hook_makes_a_new_release(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            first, _ = deploy.ensure_release(False, self.source)
        hook = self.source / self.HOOKS[0]
        hook.write_text("# a new hook\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            second, changed = deploy.ensure_release(False, self.source)
        self.assertTrue(changed)
        self.assertNotEqual(first, second,
                            "the release id ignored the hook's bytes")

    def test_a_source_without_the_hook_still_deploys(self) -> None:
        # A fixture tree (and a public checkout) has no /spike; the release is
        # the tracked tree plus whatever the source carries, so this stays a
        # deploy and not a refusal.
        for relative in self.HOOKS:
            (self.source / relative).unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            digest, changed = deploy.ensure_release(False, self.source)
        self.assertTrue(changed)
        self.assertTrue((deploy.RELEASES / digest / "app.py").is_file())


if __name__ == "__main__":
    unittest.main()
