#!/usr/bin/python3
"""First-visit sign-in and recovery code (ODL-457).

These are medium tests: a real first_visit.py process on a free loopback port,
a real tenant ``.env`` in a temp directory, and HTTP over a socket. The
behaviour is what the card promises — a valid token renders the page once, a
reused token is refused, the POST writes the basic-auth hash on the machine,
and the recovery code resets a lost sign-in.

Nothing here reads /var/lib/odile or a live tenant. The page is served from the
shipped ``web/first-visit.html``, not a fixture, so a change to the page is
tested here and by the brand lint.

    /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.client
import importlib.util
import io
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "installer" / "first_visit.py"
PAGE = ROOT / "web" / "first-visit.html"
# The one component sheet (ODL-1049) and the one link every page carries.
SHEET = ROOT / "web" / "odile.css"
# The first-party password-reveal script (ODL-1115), served at /reveal.js.
REVEAL = ROOT / "web" / "reveal.js"
LINK = "<link rel='stylesheet' href='/odile.css'>"


def compact_css(css: str) -> str:
    """One line, one space between tokens: a declaration is compared, not its
    line breaks. Whitespace around `; : , { }` is dropped, inside a value kept."""
    one_line = re.sub(r"\s+", " ", css)
    return re.sub(r"\s*([;:,{}])\s*", r"\1", one_line)
INSTALLER = ROOT / "installer" / "odile_install.py"
# The five files the installer pins and the page server answers (ODL-505), in
# the order the tenant route table names them.
ICON_FILES = (
    ("favicon.ico", "image/x-icon"),
    ("icon-32.png", "image/png"),
    ("icon-192.png", "image/png"),
    ("icon-512.png", "image/png"),
    ("apple-touch-icon.png", "image/png"),
)
ICON_CACHE = "public, max-age=31536000, immutable"

sys.path.insert(0, str(ROOT / "installer"))
import first_visit as fv  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from service_harness import free_port, start_on_a_free_port, stop_service  # noqa: E402
from test_web_pages import script_rule_problems  # noqa: E402

PASSWORD = "correct-horse-battery-staple"
NEW_PASSWORD = "a-different-long-password-0002"
CODE_RE = re.compile(r'<p class="code" id="code">([^<]+)</p>')
# The one-time download token the done pages carry (ODL-579): 32 bytes, hex,
# hashed in the state, single use, ten minutes.
DOWNLOAD_RE = re.compile(r'href="/first-visit/recovery\?d=([0-9a-f]{64})"')


def hermes_agent_root() -> Path | None:
    """The Hermes checkout whose dashboard basic-auth the hash must satisfy."""
    candidates = [os.environ.get("ODILE_HERMES_AGENT_DIR", "")]
    candidates += ["/root/.hermes/hermes-agent", "/home/odile/.hermes/hermes-agent"]
    for raw in candidates:
        if not raw:
            continue
        root = Path(raw)
        if (root / "plugins" / "dashboard_auth" / "basic" / "__init__.py").is_file():
            return root
    return None


def tenant_env(username: str = "odile", password_hash: str | None = None) -> str:
    """The installer's three-key allowlist, with a placeholder hash."""
    return (
        "# Odile tenant .env — an allowlist, not a copy of a seat .env.\n"
        "# Exactly these three keys.\n"
        f"HERMES_DASHBOARD_BASIC_AUTH_USERNAME={username}\n"
        "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=%s\n"
        % (password_hash or "scrypt$16384$8$1$AAAA$BBBB")
        + "HERMES_DASHBOARD_BASIC_AUTH_SECRET=c2VjcmV0LXBsYWNlaG9sZGVy\n"
    )


BACKUP_PASSWORD = "backup-password-0123456789abcdef"
PLACEHOLDER = "(pending — filled in when you download this file on the first-visit page)"
# A9's decided v3.9 row (docs/product/CLAIMS-RECUT-STRICT.md §2), verbatim.
# The deck lands in ODL-462; until then the first-visit page quotes this exact
# sentence, and the old v3.7 copy ("we hold neither") is cut as unprovable.
A9_DECIDED = (
    "A recovery code and a recovery file are the way back: the code resets your "
    "sign-in, the file opens your backup. Your first visit gives you both; keep "
    "them off the machine. While the machine is still running, the agent can "
    "show it again."
)
# D-6 (docs/CLAIMS.md v3.11), the row that replaces A9's tail: the first-visit
# pages carry it verbatim (ODL-925/ODL-926).
D6_DECIDED = (
    "One recovery code is the way back: it resets your sign-in and opens your "
    "backup. Your first visit shows it once; keep it off the machine. While the "
    "machine is still running, the agent can replace the code and show you the "
    "new one."
)
# D-20 (ODL-926): the stability rule; the reset page carries it verbatim and
# the done pages carry the allowed subset.
D20_DECIDED = (
    "Your recovery code works at both places until you replace it; using it "
    "does not spend it."
)
D20_SUBSET = "Your recovery code is unchanged; using it does not spend it."
# D-4 and D-5 (ODL-926): the one-code and lost-code facts, where a page says
# them.
D4_DECIDED = (
    "One recovery code resets both: your account password at the account page "
    "and your machine's sign-in on the machine. There is no emailed reset."
)
D5_DECIDED = (
    "If you lose your recovery code there is no other way back: you start a new "
    "account, and the backup is lost with it."
)
# The retiring wordings (ODL-579's single-use/rotation). No rendered page and
# no kit may carry them (ODL-926).
RETIRED = (
    "The code you used stops working; a new one is shown next.",
    "The code you use stops working; a new one is shown next.",
    "This is the only time the new code is shown. The page will not show it again.",
    "the agent can show it again",
    "using it there rotates it too",
)
# D-1 (docs/CLAIMS.md v3.11) was the page's footer until ODL-1018. D2-A of
# the founder walk's follow-up (2026-12-07) deleted the lede and both notes —
# a product does not highlight what it lacks — so the clause no longer prints
# here. The deck keeps the row; the kit and the help answer still state it.
D1_DECIDED = (
    "Your Odile password opens your machine and your account page. You chose it "
    "when you registered. It is the only app-layer gate: no 2FA in alpha.0."
)
# D2-A / D5-A / D6-A (ODL-1018): one hint, one quiet failure path, one heading
# and one gated action. The hint and the link's sentence are D-18's words and
# the reset route; none of them is coined here.
SIGNIN_HINT = "The password you chose when you registered."
RESET_LINK = "Forgot it? Use your recovery code."
# The recovery-code field's one hint (ODL-1051): where the code came from and
# the one fact `normalise_code` makes true about its case. The deck's noun is
# `recovery code`; the words are the page's, not a claim.
CODE_HINT = ("The recovery code you saved at your first visit. "
             "Upper and lower case both work.")
RECOVERY_HEADING = "Save your recovery code"
SIGNED_IN_LEDE = ("The workspace is open; the recovery code and the file come "
                  "first.")


def recovery_text(slug: str = "odl-test", fingerprint: str = PLACEHOLDER) -> str:
    """The file the installer writes, with the first-visit copy (ODL-471)."""
    return (
        "Odile recovery file\n"
        "===================\n"
        f"Tenant:              {slug}\n"
        "Instance:            srv-1\n"
        "Written:             2026-11-10T00:00:00Z\n"
        "\n"
        f"Backup password:     {BACKUP_PASSWORD}\n"
        f"Certificate SHA-256: {fingerprint}\n"
        "\n"
        "This file is the only copy of the backup password. Download it on this\n"
        "machine's first-visit page and keep it somewhere you can reach when the\n"
        "machine is gone. Ask your agent to show it again if you need it.\n"
        "\n"
        "Lose it and the encrypted backup cannot be opened; Odile holds no copy.\n"
    )


def openssl_fingerprint(path: Path) -> str:
    """The digest `openssl x509 -fingerprint -sha256` prints, normalised.

    This is the oracle for every test here: the value a browser shows in its
    certificate viewer is the same DER digest.
    """
    printed = subprocess.run(
        ["openssl", "x509", "-noout", "-fingerprint", "-sha256", "-in", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    match = re.search(r"=\s*([0-9A-Fa-f:]{32,})", printed)
    assert match is not None, printed
    return "sha256:" + match.group(1).replace(":", "").lower()


def certificate_fixture(directory: Path, host: str) -> tuple[Path, str]:
    """Make a certificate for `host` in a Caddy-shaped store.

    `directory` is the store root (Caddy's certificates dir); the leaf lands
    at <root>/acme/<host>/<host>.crt. Returns the root and the sha256.
    """
    key = directory / f"{host}.key"
    cert = directory / f"{host}.crt"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-keyout", str(key), "-out", str(cert), "-subj", f"/CN={host}"],
        check=True, capture_output=True,
    )
    store = directory / "acme" / host
    store.mkdir(parents=True)
    (store / f"{host}.crt").write_bytes(cert.read_bytes())
    return directory, openssl_fingerprint(cert)


def certificate_chain_fixture(directory: Path, host: str) -> tuple[Path, str, str]:
    """A store file shaped the way certmagic writes it: leaf, then issuer.

    Real Caddy stores carry the leaf certificate *and* the issuer chain in one
    .crt, for internal and ACME issuers alike. Returns the store root, the
    leaf's sha256 (the value a browser shows), and the digest over the
    concatenated DER of every block — the pre-fix value where its base64 decode
    happened to succeed (other chain lengths make it raise instead).
    """
    ca_key = directory / "issuer.key"
    ca_cert = directory / "issuer.crt"
    leaf_key = directory / f"{host}.key"
    leaf_csr = directory / f"{host}.csr"
    leaf_cert = directory / f"{host}.leaf.crt"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-keyout", str(ca_key), "-out", str(ca_cert),
         "-subj", "/CN=Odile Test Issuer",
         "-addext", "basicConstraints=critical,CA:TRUE"],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["openssl", "req", "-newkey", "rsa:2048", "-nodes",
         "-keyout", str(leaf_key), "-out", str(leaf_csr), "-subj", f"/CN={host}"],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["openssl", "x509", "-req", "-in", str(leaf_csr), "-CA", str(ca_cert),
         "-CAkey", str(ca_key), "-CAcreateserial", "-days", "1", "-out", str(leaf_cert)],
        check=True, capture_output=True,
    )
    bundle = leaf_cert.read_bytes() + ca_cert.read_bytes()
    store = directory / "local" / host
    store.mkdir(parents=True)
    (store / f"{host}.crt").write_bytes(bundle)
    chained = "sha256:" + hashlib.sha256(
        ssl.PEM_cert_to_DER_cert(bundle.decode("utf-8"))).hexdigest()
    return directory, openssl_fingerprint(leaf_cert), chained


class FirstVisitHarness:
    """One service process, one temp guest root, one token.

    ``seeded`` is the B-once shape (ODL-925): the .env already holds the
    registration password's verifier and the state says ``signin_set_at``, so
    the page serves a login. The default is the classic install: no seed wrote
    a usable sign-in, so the visit chooses one and the page serves the setup.
    """

    def __init__(self, reload_command: str = "", username: str = "odile",
                 recovery: str | None = None, caddy_stores: list[Path] | None = None,
                 seeded: bool = False, push_command: str = "",
                 restore: dict | None = None, restore_command: str = "",
                 provisioned: bool = True):
        self.tmp = tempfile.TemporaryDirectory(prefix="odl457-")
        self.root = Path(self.tmp.name)
        self.hermes = self.root / "home" / "odile" / ".hermes"
        self.hermes.mkdir(parents=True)
        self.env = self.hermes / ".env"
        self.seeded = seeded
        self.env.write_text(
            tenant_env(username, fv.hash_password(PASSWORD) if seeded else None),
            encoding="utf-8")
        self.env.chmod(0o600)
        self.state = self.root / "etc" / "first-visit.json"
        self.recovery = self.root / "etc" / "recovery.txt"
        self.key_file = self.root / "etc" / "repo-key"
        self.repo_file = self.root / "etc" / "backup-repo.txt"
        # The installer's completion marker the service reads beside the key
        # file (ODL-1123). A harness is a provisioned machine unless a test
        # removes the marker to reproduce the install window; the repo file is
        # what a reachable fresh tenant has before its key is written.
        self.provisioned_file = self.key_file.with_name("provisioned.json")
        self.token = secrets.token_hex(32)
        state = fv.initialise_state(self.state, self.token)
        if provisioned:
            self.provisioned_file.write_text(
                json.dumps({"schema": "odile.provisioned.v1"}) + "\n",
                encoding="utf-8")
        else:
            self.repo_file.write_text("sftp://backup.invalid/srv/tenant\n",
                                      encoding="utf-8")
        if seeded:
            state["signin_set_at"] = state["created_at"]
        if restore is not None:
            state["restore"] = dict(restore)
            state["signin_set_at"] = state["signin_set_at"] or state["created_at"]
        if seeded or restore is not None:
            fv.save_state(self.state, state)
        if recovery is not None:
            self.recovery.write_text(recovery, encoding="utf-8")
            self.recovery.chmod(0o600)
        # The icon root the installer writes (ODL-505), seeded from the
        # committed files so the route serves the bytes the release pins.
        self.icons = self.root / "usr" / "local" / "lib" / "odile" / "icons"
        self.icons.mkdir(parents=True)
        for name, _ctype in ICON_FILES:
            shutil.copyfile(ROOT / "web" / name, self.icons / name)
        # The sheet the installer writes beside the page (ODL-1049).
        self.css = self.root / "usr" / "local" / "lib" / "odile" / "odile.css"
        shutil.copyfile(SHEET, self.css)
        # The reveal script the installer writes beside the sheet (ODL-1115).
        self.reveal = self.root / "usr" / "local" / "lib" / "odile" / "reveal.js"
        shutil.copyfile(REVEAL, self.reveal)
        self.reload_log = self.root / "reload.log"
        self.push_log = self.root / "push.log"
        self.restore_log = self.root / "restore.log"
        self.caddy_stores = [Path(store) for store in caddy_stores or []]
        self.reload_command = reload_command
        self.push_command = push_command
        self.restore_command = restore_command
        self.backup = self.root / "backup-stub.py"
        stub_source = "\n".join([
            "#!/usr/bin/python3",
            "# A stand-in for scripts/backup.py: it derives P exactly as the real",
            "# rekey does (the pinned module) and promotes the key file, so the page",
            "# is tested against the real derivation without a restic repository.",
            "import sys",
            "from pathlib import Path",
            "sys.path.insert(0, %r)" % str(ROOT / "scripts"),
            "import recovery_key, repo_key",
            "args = sys.argv[1:]",
            'if args[:1] == ["rekey"]:',
            "    opts = dict(zip(args[1::2], args[2::2]))",
            "    try:",
            '        rc = int(Path(opts["--key-file"] + ".test-rc").read_text().strip())',
            "    except OSError:",
            "        rc = 0",
            "    if rc:",
            '        print("Fatal: wrong password or no key found", file=sys.stderr)',
            "        sys.exit(rc)",
            '    code = Path(opts["--code-file"]).read_text().strip()',
            "    key = recovery_key.derive_repo_password(code)",
            '    repo_key.write(opts["--key-file"], key, pending=None)',
            '    Path(opts["--recovery"]).unlink(missing_ok=True)',
            '    print("rekey " + str(len(key)) + " characters")',
            "sys.exit(0)",
            "",
        ])
        self.backup.write_text(stub_source, encoding="utf-8")
        self.backup.chmod(0o755)
        self.process = None
        self.port = None
        self.start()

    def command(self, port: int) -> list[str]:
        """The argv for one start attempt; `start` chooses the port."""
        command = [
            sys.executable, str(SERVICE),
            "--bind", "127.0.0.1", "--port", str(port),
            "--state", str(self.state), "--env-file", str(self.env),
            "--page", str(PAGE), "--recovery-file", str(self.recovery),
            "--key-file", str(self.key_file), "--backup", str(self.backup),
            "--repo-file", str(self.repo_file),
            "--icons", str(self.icons),
            "--css", str(self.css),
            "--reveal", str(self.reveal),
        ]
        for store in self.caddy_stores:
            command += ["--caddy-store", str(store)]
        command += ["--reload-command",
                    self.reload_command or f"sh -c 'date >> {self.reload_log}'"]
        command += ["--push-command",
                    self.push_command or f"sh -c 'date >> {self.push_log}'"]
        command += ["--restore-command",
                    self.restore_command or f"sh -c 'date >> {self.restore_log}'"]
        return command

    def start(self) -> None:
        """Start on a port this child owns — never a stranger's `200`.

        `service_harness` takes a fresh port when another lane claims the one
        `free_port()` returned (the child dies on EADDRINUSE), and it proves the
        listening socket is the child's before a `200` counts as readiness, so
        a foreign first-visit service on the same port is never adopted.
        """
        if self.process is not None:
            raise AssertionError("the harness is already started")
        self.process, self.port = start_on_a_free_port(
            self.command, label="the first-visit service")

    # -- HTTP ------------------------------------------------------------

    def call(self, method: str, path: str, fields: dict[str, str] | None = None,
             body: bytes | None = None, headers: dict[str, str] | None = None):
        if fields is not None:
            body = "&".join("%s=%s" % (key, value) for key, value in fields.items()).encode()
        request_headers = dict(headers or {})
        if body:
            request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            data = response.read().decode("utf-8", "replace")
            return response.status, dict(response.getheaders()), data
        finally:
            connection.close()

    def set_signin(self, password: str = PASSWORD,
                   headers: dict[str, str] | None = None) -> tuple[int, dict, str]:
        """The classic setup POST: choose a sign-in. No token travels."""
        result = self.call("POST", "/first-visit",
                           {"password": password, "password2": password},
                           headers=headers)
        if result[0] == 200:
            self.wait_idle()
        return result

    def signin(self, password: str = PASSWORD,
               headers: dict[str, str] | None = None) -> tuple[int, dict, str]:
        """The B-once login POST: one password, verified against the .env."""
        return self.call("POST", "/first-visit", {"password": password},
                         headers=headers)

    def fetch(self, method: str, path: str) -> tuple[int, dict, bytes]:
        """One request whose body is bytes, not text: the icon route (ODL-505)."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def download(self, token: str, headers: dict[str, str] | None = None):
        """Fetch the recovery file with the one-time download token (ODL-579).

        The code is never a bearer in a URL: the done page carries ``?d=`` and
        the code is only ever POSTed.
        """
        return self.call("GET", "/first-visit/recovery?d=" + token, headers=headers)

    def download_token(self, page: str) -> str:
        """The one-time download token the response carries, or a failure."""
        match = DOWNLOAD_RE.search(page)
        if match is None:
            raise AssertionError("the page carries no one-time download token")
        return match.group(1)

    def use_code(self, code: str, headers: dict[str, str] | None = None):
        """Present the code at the recovery page; the code is not spent."""
        return self.call("POST", "/first-visit/reset",
                         {"code": code, "password": NEW_PASSWORD,
                          "password2": NEW_PASSWORD},
                         headers=headers)

    def replace(self, password: str = PASSWORD,
                headers: dict[str, str] | None = None):
        """The signed-in replace action: the current sign-in and a new code."""
        return self.call("POST", "/first-visit/replace", {"password": password},
                         headers=headers)

    def paste(self, text: str):
        """Paste a whole recovery file: the field is URL-encoded, line breaks and all."""
        body = urlencode({"recovery": text}).encode("ascii")
        return self.call("POST", "/first-visit/restore", body=body)

    def restore_state(self) -> dict:
        """The state's restore block, as the page and the unit see it."""
        return fv.restore_block(self.load_state())

    def restore_starts(self) -> int:
        """How many times the page asked for the restore unit."""
        try:
            return len(self.restore_log.read_text(encoding="utf-8").splitlines())
        except OSError:
            return 0

    def push_requests(self) -> int:
        """How many times the service asked for the recovery push."""
        try:
            return len(self.push_log.read_text(encoding="utf-8").splitlines())
        except OSError:
            return 0

    # -- state -----------------------------------------------------------

    def wait_idle(self) -> None:
        """Wait for the page's post-response state write (the pending flag's clear)."""
        for _ in range(200):
            if not self.load_state().get("recovery_pending"):
                return
            time.sleep(0.01)
        raise AssertionError("the page did not clear recovery_pending")

    def load_state(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def env_text(self) -> str:
        return self.env.read_text(encoding="utf-8")

    def stored_hash(self) -> str:
        for line in self.env_text().splitlines():
            if line.startswith(fv.PASSWORD_KEY + "="):
                return line.split("=", 1)[1]
        raise AssertionError("the .env has no password hash")

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        if self.process.stdout is not None:
            self.process.stdout.close()
        self.tmp.cleanup()


class HashFormatTests(unittest.TestCase):
    """The installer and the service must agree, or the sign-in is dead."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("odile_install_457", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    def test_the_installer_hash_verifies_in_the_service(self):
        encoded = self.installer.hash_password(PASSWORD)
        self.assertTrue(fv.verify_password(PASSWORD, encoded))
        self.assertFalse(fv.verify_password(PASSWORD + "x", encoded))

    def test_the_service_hash_verifies_in_the_installer(self):
        encoded = fv.hash_password(PASSWORD)
        self.assertTrue(self.installer.verify_password(PASSWORD, encoded))
        self.assertFalse(self.installer.verify_password("nope", encoded))

    def test_the_encoded_hash_carries_the_provider_parameters(self):
        scheme, n, r, p, salt, digest = fv.hash_password(PASSWORD).split("$")
        self.assertEqual((scheme, n, r, p), ("scrypt", "16384", "8", "1"))
        self.assertEqual(len(salt), 24)   # 16 bytes, base64
        self.assertEqual(len(digest), 44)  # 32 bytes, base64

    def test_a_malformed_hash_never_raises(self):
        for bad in ("", "scrypt", "scrypt$1$2$3$AAAA", "bcrypt$16384$8$1$AAAA$BBBB",
                    "scrypt$16384$8$1$!!!!$BBBB"):
            with self.subTest(bad=bad):
                self.assertFalse(fv.verify_password(PASSWORD, bad))

    def test_the_installer_writes_state_the_service_accepts(self):
        token = secrets.token_hex(32)
        body = self.installer.first_visit_state(token)
        state = fv.validate_state(json.loads(body))
        self.assertEqual(state["token_sha256"], hashlib.sha256(token.encode()).hexdigest())
        self.assertIsNone(state["used_at"])


class FirstVisitEnvTests(unittest.TestCase):
    """ODL-521: the boot's hash is a placeholder until the visit.

    The published image ships no usable sign-in, and the release installer runs
    with ``--first-visit`` on every boot. Before the page has set the owner's
    sign-in (``signin_set_at`` in the state) the hash is replaced by one nobody
    knows; after it, the owner's hash is kept byte for byte. The session secret
    is not this card's: it must be identical before and after every run.
    """

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("odile_install_521", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="odl521-")
        self.addCleanup(self.tmp.cleanup)
        self.user = pwd.getpwuid(os.getuid()).pw_name
        self.layout = self.installer.Layout.scratch(
            root=Path(self.tmp.name), user=self.user, webapp_port=9130,
            public_url="https://odl-test.odile.fyi")
        self.layout.hermes_home.mkdir(parents=True)
        self.env = self.layout.hermes_home / ".env"
        self.secret = "bm90LXRoZS1pbWFnZS1zZWNyZXQ="

    def write_env(self, password_hash: str) -> None:
        self.env.write_text(
            "# Odile tenant .env — the bench image's bytes\n"
            "# odile-signin-placeholder: 1\n"
            "HERMES_DASHBOARD_BASIC_AUTH_USERNAME=%s\n"
            "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=%s\n"
            "HERMES_DASHBOARD_BASIC_AUTH_SECRET=%s\n"
            % (self.user, password_hash, self.secret), encoding="utf-8")
        self.env.chmod(0o600)

    def write_state(self, signin_set_at: str | None) -> None:
        self.layout.first_visit_state.parent.mkdir(parents=True, exist_ok=True)
        self.layout.first_visit_state.write_text(json.dumps({
            "version": 1, "token_sha256": "0" * 64,
            "created_at": "2026-11-13T00:00:00Z", "used_at": signin_set_at,
            "signin_set_at": signin_set_at, "recovery_hash": None,
            "recovery_issued_at": None, "recovery_used_at": None,
        }), encoding="utf-8")

    def stored(self) -> dict[str, str]:
        return self.installer.env_values(self.env.read_text(encoding="utf-8"))

    def ensure(self, dry: bool = False):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = self.installer.ensure_env(
                self.layout, None, self.user, dry, first_visit=True)
        self.output = output.getvalue()
        return result

    def test_the_images_bench_hash_is_replaced_before_the_visit(self):
        self.write_env(self.installer.hash_password("odile-bench-not-a-secret"))
        self.write_state(None)
        changed, password = self.ensure()
        self.assertTrue(changed)
        self.assertIsNone(password)
        stored = self.stored()
        self.assertFalse(self.installer.verify_password(
            "odile-bench-not-a-secret",
            stored["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]))
        self.assertIn("placeholder until first visit", self.output)
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)

    def test_every_boot_before_the_visit_rewrites_the_placeholder(self):
        self.write_env(self.installer.hash_password("odile-bench-not-a-secret"))
        self.write_state(None)
        self.ensure()
        first = self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]
        self.ensure()
        second = self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"]
        self.assertNotEqual(first, second,
                            "a boot before the visit must not keep an earlier placeholder")
        self.assertFalse(self.installer.verify_password("odile-bench-not-a-secret", second))

    def test_the_session_secret_is_kept(self):
        """ODL-522: the machine's secret survives every --first-visit run.

        The first boot generates this machine's secret (install-stack.sh); the
        release installer runs with --first-visit on every boot and must keep
        it byte for byte, before and after the page sets the owner's sign-in.
        """
        self.write_env(self.installer.hash_password("odile-bench-not-a-secret"))
        self.write_state(None)
        self.ensure()
        self.assertEqual(self.stored()["HERMES_DASHBOARD_BASIC_AUTH_SECRET"], self.secret)

    def test_the_owners_hash_survives_the_next_boot(self):
        owner = self.installer.hash_password("the-owner-password-0001")
        self.write_env(owner)
        self.write_state("2026-11-13T00:10:00Z")
        changed, password = self.ensure()
        self.assertFalse(changed)
        self.assertIsNone(password)
        self.assertEqual(self.stored()["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH"], owner)
        self.assertEqual(self.stored()["HERMES_DASHBOARD_BASIC_AUTH_SECRET"], self.secret,
                         "the post-visit boot rotated the machine's session secret")

    def test_a_dry_run_says_it_would_rewrite_and_changes_nothing(self):
        self.write_env(self.installer.hash_password("odile-bench-not-a-secret"))
        self.write_state(None)
        before = self.env.read_text(encoding="utf-8")
        changed, _ = self.ensure(dry=True)
        self.assertTrue(changed)
        self.assertIn("would rewrite", self.output)
        self.assertEqual(self.env.read_text(encoding="utf-8"), before)


sys.path.insert(0, str(ROOT / "scripts"))
import tls_cert  # noqa: E402


class LeafDerTests(unittest.TestCase):
    """The store file's first block is the pinned value; nothing after it.

    v3.13 moved the digest out of the page and into `scripts/tls_cert.py`,
    which both heartbeat producers import. The tests moved with it.
    """

    def test_a_chain_returns_the_first_blocks_der_not_the_concatenation(self):
        with tempfile.TemporaryDirectory(prefix="odl471-der-") as tmp:
            store, leaf, chained = certificate_chain_fixture(Path(tmp), "odl-test.example")
            bundle = (store / "local" / "odl-test.example" /
                      "odl-test.example.crt").read_text(encoding="utf-8")
            self.assertEqual(leaf, "sha256:" + hashlib.sha256(
                tls_cert.leaf_der(bundle)).hexdigest())
            self.assertNotEqual(leaf, chained)

    def test_prose_and_crlf_around_the_blocks_do_not_change_the_leaf(self):
        with tempfile.TemporaryDirectory(prefix="odl471-crlf-") as tmp:
            store, leaf, _chained = certificate_chain_fixture(Path(tmp), "odl-test.example")
            bundle = (store / "local" / "odl-test.example" /
                      "odl-test.example.crt").read_text(encoding="utf-8")
            hand_edited = "Bench store, do not ship.\r\n" + bundle.replace("\n", "\r\n")
            self.assertEqual(leaf, "sha256:" + hashlib.sha256(
                tls_cert.leaf_der(hand_edited)).hexdigest())

    def test_no_certificate_block_returns_none(self):
        for pem in ("", "garbage\n",
                    "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"):
            self.assertIsNone(tls_cert.leaf_der(pem), pem)


class HermesBasicAuthTests(unittest.TestCase):
    """The hash the page writes is the one Hermes's dashboard verifies.

    The provider lives in the Hermes checkout, not this repo, so the test skips
    on a machine without it (a fresh clone, CI) and runs on HQ and on a tenant.
    It is the only assertion in the repo that pins the *vendor's* format rather
    than the installer's copy of it; if Hermes changes scrypt parameters or the
    hash string, this is what fails before a user cannot sign in.
    """

    PROGRAM = r'''
import sys, types
sys.path.insert(0, sys.argv[1])
class _Any(types.ModuleType):
    def __getattr__(self, name):
        return type(name, (), {})
sys.modules.setdefault("httpx", _Any("httpx"))
from plugins.dashboard_auth.basic import hash_password, _verify_password
if sys.argv[2] == "hash":
    print(hash_password(sys.argv[3]))
elif sys.argv[2] == "verify":
    print("yes" if _verify_password(sys.argv[3], sys.argv[4]) else "no")
else:
    raise SystemExit(2)
'''

    def setUp(self):
        self.root = hermes_agent_root()
        if self.root is None:
            self.skipTest("the Hermes checkout is not on this machine")

    def hermes(self, *args: str) -> list[str]:
        result = subprocess.run(
            [sys.executable, "-c", self.PROGRAM, str(self.root), *args],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def test_the_guest_hash_verifies_in_hermes_and_hers_in_the_page(self):
        encoded = fv.hash_password(PASSWORD)
        self.assertEqual(self.hermes("verify", PASSWORD, encoded), ["yes"])
        self.assertEqual(self.hermes("verify", PASSWORD + "x", encoded), ["no"])
        hermes_hash = self.hermes("hash", PASSWORD)[0]
        self.assertTrue(hermes_hash.startswith("scrypt$16384$8$1$"), hermes_hash[:24])
        self.assertTrue(fv.verify_password(PASSWORD, hermes_hash))
        self.assertFalse(fv.verify_password("nope", hermes_hash))


class TokenTests(unittest.TestCase):
    """B-once (ODL-925): the page is tokenless and ``?t=`` is the stale link."""

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_a_bare_get_renders_the_setup_form(self):
        status, headers, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn("Choose your sign-in", page)
        self.assertIn('method="post" action="/first-visit"', page)
        self.assertNotIn('name="t"', page)
        self.assertNotIn(self.harness.token, page)
        self.assertNotIn("{{", page)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("form-action 'self'", headers.get("Content-Security-Policy", ""))

    def test_any_query_token_is_the_stale_link(self):
        """A valid, unknown, short or empty ``?t=`` never renders the form."""
        for path in ("/first-visit?t=" + self.harness.token, "/first-visit?t=",
                     "/first-visit?t=" + "a" * 64, "/first-visit?t=short"):
            with self.subTest(path=path):
                status, _, page = self.harness.call("GET", path)
                self.assertEqual(status, 410)
                self.assertIn("This link is closed", page)
                self.assertNotIn("Choose your sign-in", page)
                self.assertNotIn(">Sign in<", page)
                self.assertNotIn('type="password"', page)
                self.assertNotIn("<form", page)

    def test_a_reload_changes_nothing(self):
        for _ in range(3):
            status, _, _ = self.harness.call("GET", "/first-visit")
            self.assertEqual(status, 200)
        self.assertIsNone(self.harness.load_state()["signin_set_at"])
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)

    def test_the_setup_write_records_the_first_login_and_opens_the_login_form(self):
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        state = self.harness.load_state()
        self.assertIsNotNone(state["first_login_at"])
        self.assertEqual(state["signin_set_at"], state["first_login_at"],
                         "first_login_at and signin_set_at land in one write")
        self.assertEqual(state["used_at"], state["signin_set_at"])
        # The page is a login now, and the page's only credential is the
        # password just chosen.
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn("Sign in", page)
        self.assertNotIn('name="t"', page)
        self.assertEqual(self.harness.signin(PASSWORD + "x")[0], 200)
        # A later sign-in has no code to show: the session is the whole answer,
        # so it is a 303 to the workspace (ODL-1019). This harness has no
        # gateway, so the redirect carries no cookie.
        status, headers, _ = self.harness.signin(PASSWORD)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/")

    def test_two_setup_posts_at_once_write_one_hash(self):
        results: list[int] = []
        lock = threading.Lock()

        def post(index: int) -> None:
            status, _, _ = self.harness.set_signin("racing-long-password-%04d" % index)
            with lock:
                results.append(status)

        threads = [threading.Thread(target=post, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # One write wins; the second sees a login page and refuses the other
        # password, so the stored hash accepts exactly one of the two.
        self.assertEqual(sorted(results), [200, 200], results)
        accepted = [index for index in range(2)
                    if fv.verify_password("racing-long-password-%04d" % index,
                                          self.harness.stored_hash())]
        self.assertEqual(len(accepted), 1, accepted)


class SignInLoginTests(unittest.TestCase):
    """The B-once first visit: a login, one password, the code once."""

    def setUp(self):
        self.harness = FirstVisitHarness(seeded=True)
        self.addCleanup(self.harness.close)

    def test_the_page_asks_for_one_password_and_titles_itself_sign_in(self):
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn("<title>Sign in — Odile</title>", page)
        self.assertEqual(page.count('type="password"'), 1)
        self.assertNotIn('name="password2"', page)
        self.assertNotIn('name="t"', page)
        # D2-A: the pre-warning lede and the no-2FA note are gone; one hint
        # carries the registration sentence (D-18's words) and one quiet link
        # carries the failure path the ready email gave up (D1's adaptation).
        self.assertIn(SIGNIN_HINT, page)
        self.assertIn(RESET_LINK, page)
        self.assertIn('href="/first-visit/reset"', page)
        self.assertNotIn("The first sign-in shows your recovery code once", page)
        self.assertNotIn("no 2FA", page)
        self.assertNotIn(D1_DECIDED, page)
        self.assertNotIn("set on your machine at first visit", page)
        self.assertNotIn("We never see it", page)

    def test_neither_form_prints_the_sign_in_name_or_posts_one(self):
        """D3-A: the fixed username stays in the tenant .env, not on the page.

        Both forms (the classic setup and the seeded sign-in) carry no name
        row and no name field; the service reads
        ``HERMES_DASHBOARD_BASIC_AUTH_USERNAME`` from its own env. The page
        template carries no ``{{USERNAME}}`` slot at all.
        """
        text = PAGE.read_text(encoding="utf-8")
        self.assertNotIn("{{USERNAME}}", text)
        self.assertNotIn("Sign-in name", text)
        self.assertNotIn('name="username"', text)
        classic_harness = FirstVisitHarness()
        self.addCleanup(classic_harness.close)
        classic = classic_harness.call("GET", "/first-visit")[2]
        status, _, setup = classic_harness.set_signin()
        self.assertEqual(status, 200)
        signin = self.harness.call("GET", "/first-visit")[2]
        for name, page in (("classic", classic), ("signin", signin),
                           ("done", setup)):
            with self.subTest(state=name):
                self.assertNotIn("Sign-in name", page)
                self.assertNotIn("{{USERNAME}}", page)
                self.assertEqual(re.findall(r'name="(username|user|tenant)"', page), [])
                # the fixed username the harness seeded never reaches the page
                self.assertNotIn(">odile<", page)
        # The setup form posts the password twice; the sign-in form, once.
        self.assertEqual(re.findall(r'name="(password2?)"', classic),
                         ["password", "password2"])
        self.assertEqual(re.findall(r'name="(password2?)"', signin), ["password"])

    def test_the_sign_in_page_offers_no_replace_link_before_a_code_exists(self):
        """Designer round 2: the login must not promise a code that does not exist.

        Before the first sign-in the state's ``recovery_hash`` is null and
        ``/first-visit/replace`` answers 409 "This link is closed.", so the
        sign-in page carries no replace foot and no replace link. The
        ``signed-in`` state is the one that names the action.
        """
        self.assertIsNone(self.harness.load_state()["recovery_hash"])
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertNotIn("/first-visit/replace", page)
        self.assertNotIn("Replace it", page)
        self.assertNotIn("unchanged after the first visit", page)

    def test_a_wrong_password_re_renders_one_error_and_writes_nothing(self):
        before = self.harness.env_text()
        status, _, page = self.harness.signin(PASSWORD + "x")
        self.assertEqual(status, 200)
        self.assertIn("That password does not match this machine&#x27;s sign-in.", page)
        # The comp's line is form-level, above the button, with the input
        # pointing at it (FIRST-HOUR-SPEC §15): one #notice, one role=alert.
        self.assertIn('<p class="err form-err" id="notice" role="alert">', page)
        self.assertEqual(page.count('aria-invalid="true"'), 1)
        self.assertEqual(page.count('id="notice"'), 1)
        self.assertLess(page.index('id="notice"'), page.index('<button'))
        self.assertEqual(self.harness.env_text(), before)
        self.assertIsNone(self.harness.load_state()["first_login_at"])
        self.assertIsNone(self.harness.load_state()["recovery_hash"])

    def test_a_wrong_password_is_rate_limited(self):
        last, headers, body = 0, {}, ""
        for _ in range(11):
            last, headers, body = self.harness.signin(PASSWORD + "x")
        self.assertEqual(last, 429, body)
        # The limit is the page, not a bare string: the sign-in block, the
        # 429, and one form-level notice above the button (brand round).
        self.assertTrue(headers.get("Content-Type", "").startswith("text/html"))
        self.assertIn("<title>Sign in — Odile</title>", body)
        self.assertEqual(body.count('role="alert"'), 1)
        self.assertIn('<p class="err" id="notice" role="alert">Too many attempts. '
                      "Try again in ten minutes.</p>", body)
        self.assertEqual(body.count('type="password"'), 1)
        self.assertIn('action="/first-visit"', body)

    def test_the_signin_field_points_at_no_missing_hint(self):
        # The sign-in block renders one hint since D2-A, but not as a named
        # node: first_visit.py's sign-in branch calls field_attrs without a
        # hint, so an id here would be a reference nothing associates (and a
        # second aria-describedby beside the error's). The field names nothing;
        # the hint reads in DOM order under its label. ODL-1019 owns the
        # service half (field_attrs("password", error, "password-hint")).
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn(SIGNIN_HINT, page)
        self.assertNotIn("password-hint", page)
        self.assertNotIn("aria-describedby", page)
        status, _, page = self.harness.signin(PASSWORD + "x")
        self.assertEqual(status, 200)
        self.assertIn('aria-invalid="true" aria-describedby="notice"', page)
        self.assertNotIn("password-hint", page)
        self.assertEqual(page.count("aria-describedby"), 1)

    def test_the_right_password_shows_the_code_and_writes_one_state(self):
        status, headers, page = self.harness.signin()
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        match = CODE_RE.search(page)
        self.assertIsNotNone(match, "the done page does not show a recovery code")
        code = match.group(1)
        self.assertEqual(len(code.replace("-", "")), 20, "the code is from the 20-character alphabet")
        self.assertIn("I have saved the code", page)
        self.assertIn("Open your workspace", page)
        self.assertIn(D6_DECIDED, page)
        state = self.harness.load_state()
        self.assertIsNotNone(state["first_login_at"])
        self.assertEqual(state["signin_set_at"], self.harness.load_state()["signin_set_at"])
        self.assertIsNone(state["used_at"], "a login does not spend the setup token")
        self.assertTrue(fv.verify_password(fv.normalise_code(code),
                                           state["recovery_hash"]))
        # The .env is untouched: the password was already its verifier.
        self.assertTrue(fv.verify_password(PASSWORD, self.harness.stored_hash()))
        # The first mint requests the push once; the timer is the retry.
        self.assertEqual(self.harness.push_requests(), 1,
                         "the first code did not ask for the HQ push")
        # A later sign-in keeps the code and shows no code again (ODL-926).
        # With nothing left to show it is the gateway's session and a 303 to
        # the workspace, not a page (ODL-1019, D4-A); this harness has no
        # gateway, so the redirect carries no Set-Cookie.
        first_login = state["first_login_at"]
        status, headers, again = self.harness.signin()
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/")
        self.assertEqual(again, "", "a later sign-in still rendered a page")
        self.assertIsNone(headers.get("Set-Cookie"))
        now = self.harness.load_state()
        self.assertEqual(now["recovery_hash"], state["recovery_hash"],
                         "a later sign-in rotated the recovery code")
        self.assertEqual(now["first_login_at"], first_login)
        self.assertEqual(self.harness.push_requests(), 1,
                         "a later sign-in asked for a push")

    def test_a_stale_token_on_a_seeded_machine_never_renders_or_writes(self):
        before = self.harness.env_text()
        for path in ("/first-visit?t=" + self.harness.token, "/first-visit?t=",
                     "/first-visit?t=" + "f" * 64):
            with self.subTest(path=path):
                status, _, page = self.harness.call("GET", path)
                self.assertEqual(status, 410)
                self.assertNotIn("<form", page)
        self.assertEqual(self.harness.env_text(), before)
        self.assertIsNone(self.harness.load_state()["first_login_at"])

    def test_a_stale_token_on_the_seeded_state_answers_already_set_with_one_way_in(self):
        # The seeded state this card creates: the .env holds the registration
        # verifier and signin_set_at is stamped, but no recovery code exists
        # until the sign-in. The stale link is "already set" — and its one
        # action is the tokenless page that signs in, never the reset route
        # (which answers 409 on this state).
        status, _, page = self.harness.call("GET", "/first-visit?t=" + self.harness.token)
        self.assertEqual(status, 410)
        self.assertIn("The sign-in is already set, or the link is not valid.", page)
        self.assertNotIn("<form", page)
        self.assertNotIn("/first-visit/reset", page)
        self.assertEqual(
            re.findall(r'<a\b[^>]*href="(/[^"]*)"', page), ["/first-visit"])
        self.assertIn('<a class="primary" href="/first-visit">Sign in</a>', page)


class StillFinishingTests(unittest.TestCase):
    """The 2026-12-31 window (ODL-1123): `/verify` 200 before the installer ends.

    Measured on `fleet-rowan-45`: `/verify` answered 200 at 04:27:31Z, the
    first-visit POST at 04:27:57Z was 500 "The backup was not keyed. Try
    again." 47 s before the installer wrote `/etc/odile/repo-key` and ran
    `backup.py init`, `tenant: provisioned` came at 04:28:48Z, and the same
    POST at ~04:29Z showed the code. The service gates on the installer's
    completion marker beside the key file: absent -> 503 retryable page;
    present -> the normal sign-in and code.
    """

    def test_the_2026_12_31_window_answers_a_retryable_page_then_the_code(self):
        harness = FirstVisitHarness(seeded=True, provisioned=False)
        self.addCleanup(harness.close)
        marker = harness.provisioned_file
        # What the fresh tenant's backup program answers before `backup.py
        # init`: exit 3, the code the page used to turn into 500.
        control = Path(str(harness.key_file) + ".test-rc")
        control.parent.mkdir(parents=True, exist_ok=True)
        control.write_text("3", encoding="utf-8")
        self.assertFalse(harness.key_file.exists())

        get_status, get_headers, get_page = harness.call("GET", "/first-visit")
        post_status, post_headers, post_page = harness.signin()

        # The POST is the measured 04:27:57Z request: never 500, never the
        # sentence, and a retryable page with its retry control.
        sentence = ("The backup was not keyed. Try again."
                    if "The backup was not keyed. Try again." in post_page else "")
        self.assertNotEqual(post_status, 500, sentence)
        self.assertEqual(post_status, 503, post_page)
        self.assertNotIn("The backup was not keyed. Try again.", post_page)
        self.assertIn('href="/first-visit"', post_page)
        self.assertIn("Try again", post_page)
        self.assertEqual(post_headers.get("Retry-After"), "15")
        self.assertEqual(get_status, 503, get_page)
        self.assertNotEqual(get_status, 500, get_page)
        self.assertNotIn("The backup was not keyed. Try again.", get_page)
        self.assertIn('href="/first-visit"', get_page)
        self.assertEqual(get_headers.get("Retry-After"), "15")
        self.assertFalse(harness.key_file.exists(), "the window wrote a key file")
        self.assertIsNone(harness.load_state().get("first_login_at"))

        # The installer ends: key written, repository initialised, marker
        # written. The same POST now returns the recovery code.
        control.unlink()
        harness.key_file.write_text(json.dumps({
            "version": 1, "current": "install-key-0123456789abcdef",
            "pending": None, "written": "2026-12-31T04:28:48Z",
        }) + "\n", encoding="utf-8")
        harness.key_file.chmod(0o600)
        marker.write_text(json.dumps({"schema": "odile.provisioned.v1"}) + "\n",
                          encoding="utf-8")
        status, _, page = harness.signin()
        self.assertEqual(status, 200, page)
        self.assertIn("Save your recovery code", page)
        self.assertIsNotNone(CODE_RE.search(page),
                             "the ready page shows no recovery code")

    def test_the_still_finishing_post_drains_its_body_on_one_connection(self):
        harness = FirstVisitHarness(seeded=True, provisioned=False)
        self.addCleanup(harness.close)
        connection = http.client.HTTPConnection("127.0.0.1", harness.port, timeout=20)
        try:
            connection.request(
                "POST", "/first-visit",
                body="password=" + PASSWORD,
                headers={"Content-Type": "application/x-www-form-urlencoded"})
            first = connection.getresponse()
            first.read()
            self.assertEqual(first.status, 503)
            connection.request("GET", "/health")
            second = connection.getresponse()
            self.assertEqual(second.status, 200)
            self.assertEqual(second.read(), b"ok\n")
        finally:
            connection.close()


class RefusedPageTests(unittest.TestCase):
    """The stale link and the closed reset route (ODL-925, ODL-471 follow-up).

    ``?t=`` is the A-era link: any value, on any machine, answers 410 and
    renders no form. A machine with no sign-in yet offers the tokenless page
    (its setup form); once a sign-in and a code exist, the reset form is the
    way back.
    """

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_the_stale_link_before_a_signin_offers_the_tokenless_page(self):
        for path in ("/first-visit?t=" + self.harness.token, "/first-visit?t=short",
                     "/first-visit?t="):
            with self.subTest(path=path):
                status, _, page = self.harness.call("GET", path)
                self.assertEqual(status, 410)
                self.assertIn("This link is closed", page)
                self.assertNotIn("/first-visit/reset", page)
                self.assertNotIn("Reset with a recovery code", page)
                # The one action is the tokenless page, which on this machine
                # is the setup form; nothing left to click can refuse.
                self.assertEqual(
                    re.findall(r'<a\b[^>]*href="(/[^"]*)"', page), ["/first-visit"])
                self.assertIn("Open the first-visit page", page)
                self.assertIn("no sign-in has been set on this machine yet", page)
        # The route the page does not offer still refuses; that is why it is gone.
        self.assertEqual(self.harness.call("GET", "/first-visit/reset")[0], 409)

    def test_the_stale_link_after_a_code_still_offers_the_reset_form(self):
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        status, _, page = self.harness.call("GET", "/first-visit?t=" + self.harness.token)
        self.assertEqual(status, 410)
        self.assertIn('href="/first-visit/reset"', page)
        self.assertIn("Reset with a recovery code", page)
        status, _, form = self.harness.call("GET", "/first-visit/reset")
        self.assertEqual(status, 200)
        self.assertIn('name="code"', form)
        self.assertIn("Reset your sign-in", form)

    def test_an_unknown_token_on_a_machine_with_a_code_keeps_the_reset_link(self):
        # The sign-in is set, so a recovery code exists and the reset route
        # answers 200 even though this token matches nothing.
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        status, _, page = self.harness.call("GET", "/first-visit?t=" + "b" * 64)
        self.assertEqual(status, 410)
        self.assertIn('href="/first-visit/reset"', page)
        self.assertEqual(self.harness.call("GET", "/first-visit/reset")[0], 200)

    def test_the_closed_reset_route_offers_no_link_to_itself(self):
        status, _, page = self.harness.call("GET", "/first-visit/reset")
        self.assertEqual(status, 409)
        self.assertIn("This link is closed", page)
        self.assertNotIn('href="/first-visit/reset"', page)


class SignInTests(unittest.TestCase):
    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_a_short_password_is_refused_and_the_token_stays_unspent(self):
        status, _, page = self.harness.set_signin("short")
        self.assertEqual(status, 200)
        self.assertIn("Use at least 16 characters.", page)
        self.assertEqual(self.harness.load_state()["used_at"], None)
        self.assertIn("scrypt$16384$8$1$AAAA$BBBB", self.harness.env_text())
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)

    def test_a_mismatch_is_refused(self):
        status, _, page = self.harness.call(
            "POST", "/first-visit",
            {"t": self.harness.token, "password": PASSWORD, "password2": PASSWORD + "x"})
        self.assertEqual(status, 200)
        self.assertIn("The two passwords do not match.", page)
        self.assertIsNone(self.harness.load_state()["used_at"])

    def test_a_short_password_puts_the_message_under_its_field_only(self):
        status, _, page = self.harness.set_signin("short")
        self.assertEqual(status, 200)
        self.assertIn("Use at least 16 characters.", page)
        self.assertIn('<p class="err" id="error" role="alert">', page,
                      "the message is not the sheet's in-place error")
        self.assertNotIn('class="err card"', page, "the message is not a card")
        self.assertEqual(page.count('aria-invalid="true"'), 1)
        self.assertIn('aria-invalid="true" aria-describedby="password-hint error"', page)
        # The message sits inside the password field, above the repeat field.
        self.assertGreater(page.index('id="error"'), page.index('name="password"'))
        self.assertLess(page.index('id="error"'), page.index('for="password2"'))

    def test_a_mismatch_marks_both_password_fields_and_nothing_else(self):
        status, _, page = self.harness.call(
            "POST", "/first-visit",
            {"t": self.harness.token, "password": PASSWORD, "password2": PASSWORD + "x"})
        self.assertEqual(status, 200)
        self.assertIn("The two passwords do not match.", page)
        self.assertEqual(page.count('aria-invalid="true"'), 2)
        self.assertEqual(page.count('aria-describedby="password-hint error"'), 1)
        self.assertEqual(page.count('aria-describedby="error"'), 1)
        self.assertGreater(page.index('id="error"'), page.index('name="password2"'))

    def test_the_post_writes_the_hash_on_the_guest(self):
        before = self.harness.env.stat()
        status, headers, page = self.harness.set_signin()
        self.assertEqual(status, 200)
        text = self.harness.env_text()
        # The three-key allowlist survives, in order, and the plaintext never lands.
        self.assertEqual(
            [line.split("=", 1)[0] for line in text.splitlines()
             if line.strip() and not line.lstrip().startswith("#")],
            ["HERMES_DASHBOARD_BASIC_AUTH_USERNAME",
             "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH",
             "HERMES_DASHBOARD_BASIC_AUTH_SECRET"])
        # D2-A (ODL-1018) deleted D-1's no-2FA footer; the deck keeps the row.
        self.assertNotIn(D1_DECIDED, PAGE.read_text(encoding="utf-8"))
        self.assertTrue(fv.verify_password(PASSWORD, self.harness.stored_hash()))
        self.assertNotIn(PASSWORD, text)
        self.assertNotIn(PASSWORD, self.harness.state.read_text(encoding="utf-8"))
        after = self.harness.env.stat()
        self.assertEqual(after.st_mode & 0o777, 0o600, "the .env must stay 0600")
        self.assertEqual((after.st_uid, after.st_gid), (before.st_uid, before.st_gid))
        self.assertNotIn(PASSWORD, page)
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_the_post_keeps_the_machines_secret(self):
        """ODL-522: setting the sign-in must not rotate the session secret.

        Every session cookie the owner ever holds is signed with this value, so
        a POST that regenerated it would sign the owner out of every browser on
        the machine the moment they set their password. Only the hash line
        moves.
        """
        before = [line for line in self.harness.env_text().splitlines()
                  if line.startswith(fv.SECRET_KEY + "=")]
        self.assertEqual(len(before), 1)
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        after = [line for line in self.harness.env_text().splitlines()
                 if line.startswith(fv.SECRET_KEY + "=")]
        self.assertEqual(after, before, "the POST rotated the machine's session secret")

    def test_the_post_refuses_an_env_with_no_secret(self):
        """A tenant with no signing key gets no password-only file.

        The first boot generates this machine's secret; a .env without one
        cannot sign a cookie, so the page refuses before it writes, leaves the
        token unspent and the file untouched, and the retry that restores the
        line succeeds. The refusal is a 500 the user can retry, not a silent
        write of a dead sign-in.
        """
        without = "\n".join(
            line for line in self.harness.env_text().splitlines()
            if not line.startswith(fv.SECRET_KEY + "=")) + "\n"
        self.harness.env.write_text(without, encoding="utf-8")
        status, _, body = self.harness.set_signin()
        self.assertEqual(status, 500)
        self.assertIn("The sign-in was not set. Try again.", body)
        self.assertIsNone(self.harness.load_state()["used_at"],
                          "a refused write must leave the token unspent")
        self.assertEqual(self.harness.env_text(), without,
                         "a refused write must leave the .env exactly as it was")
        # The token is still good: restoring the line and retrying works.
        self.harness.env.write_text(tenant_env(), encoding="utf-8")
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        self.assertTrue(fv.verify_password(PASSWORD, self.harness.stored_hash()))

    def test_the_recovery_code_is_shown_once_and_stored_hashed(self):
        status, _, page = self.harness.set_signin()
        self.assertEqual(status, 200)
        match = CODE_RE.search(page)
        self.assertIsNotNone(match, "the done page does not show a recovery code")
        code = match.group(1)
        self.assertRegex(code, r"^[A-HJ-NP-Z2-9]{4}(-[A-HJ-NP-Z2-9]{4}){4}$")
        state_text = self.harness.state.read_text(encoding="utf-8")
        self.assertNotIn(code, state_text, "the code must not be stored in the clear")
        self.assertNotIn(fv.normalise_code(code), state_text)
        state = self.harness.load_state()
        self.assertTrue(state["recovery_hash"].startswith("scrypt$"))
        self.assertTrue(fv.verify_password(fv.normalise_code(code), state["recovery_hash"]))
        # Re-fetching the page cannot show it again: the page is the login now.
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertNotIn(code, page)

    def test_the_reload_runs_after_the_hash_is_written(self):
        self.assertEqual(self.harness.call("GET", "/health")[0], 200)
        self.assertFalse(self.harness.reload_log.is_file())
        self.harness.set_signin()
        self.assertTrue(self.harness.reload_log.is_file(),
                        "the service must reload the agent or the hash is inert")
        self.assertEqual(self.harness.call("GET", "/health")[0], 200)


class ReloadFailureTests(unittest.TestCase):
    def test_a_failed_reload_fails_loudly_and_keeps_the_token(self):
        harness = None
        try:
            harness = FirstVisitHarness(reload_command="false")
            status, _, body = harness.set_signin()
            self.assertEqual(status, 500)
            self.assertIn("Try again", body)
            self.assertIsNone(harness.load_state()["used_at"],
                              "a failed reload must leave the token unspent")
            status, _, _ = harness.set_signin()   # a retry is still possible
            self.assertEqual(status, 500)
        finally:
            if harness is not None:
                harness.close()


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def sign_in_and_read_code(self) -> str:
        status, _, page = self.harness.set_signin()
        self.assertEqual(status, 200)
        match = CODE_RE.search(page)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_the_reset_rotates_the_session_secret(self):
        """ODL-579: a reset ends the machine's other sessions.

        ``write_env_hash`` rotates HERMES_DASHBOARD_BASIC_AUTH_SECRET in the
        same write as the hash, so every cookie signed with the old value dies.
        A session token minted by the vendored provider before the reset is
        refused afterwards; the pre-reset provider is the control.
        """
        code = self.sign_in_and_read_code()
        before = fv.env_values(self.harness.env_text())[fv.SECRET_KEY]
        old_hash = self.harness.stored_hash()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        after = fv.env_values(self.harness.env_text())[fv.SECRET_KEY]
        self.assertNotEqual(after, before, "the reset kept the machine's session secret")
        self.assertEqual(len(base64.b64decode(after)), 32)
        self.assertEqual(self.harness.env.stat().st_mode & 0o777, 0o600)
        new_hash = self.harness.stored_hash()
        self.assertNotEqual(new_hash, old_hash)
        self.assertNotIn(before, self.harness.env_text())
        self.assertNotIn(PASSWORD, self.harness.env_text())
        self.assertNotIn(NEW_PASSWORD, self.harness.env_text())

    def test_the_reset_form_is_closed_before_the_sign_in_is_set(self):
        status, _, page = self.harness.call("GET", "/first-visit/reset")
        self.assertEqual(status, 409)
        self.assertIn("This link is closed", page)

    def test_a_wrong_code_is_refused_and_the_hash_is_kept(self):
        self.sign_in_and_read_code()
        before = self.harness.stored_hash()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": "AAAA-BBBB-CCCC-DDDD-EEEE", "password": NEW_PASSWORD,
             "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("That recovery code does not match.", page)
        self.assertEqual(self.harness.stored_hash(), before)

    def test_a_wrong_code_marks_only_the_code_field(self):
        self.sign_in_and_read_code()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": "AAAA-BBBB-CCCC-DDDD-EEEE", "password": NEW_PASSWORD,
             "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertEqual(page.count('aria-invalid="true"'), 1)
        # The field's hint was named in ODL-1051, so the error joins it.
        self.assertIn('aria-describedby="code-hint error"', page)
        self.assertGreater(page.index('id="error"'), page.index('name="code"'))
        self.assertLess(page.index('id="error"'), page.index('id="password"'))

    def test_a_valid_code_survives_a_short_password(self):
        code = self.sign_in_and_read_code()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": "short", "password2": "short"})
        self.assertEqual(status, 200)
        self.assertIn("Use at least 16 characters.", page)
        self.assertIn('value="%s"' % code, page, "the submitted code is not kept")
        self.assertEqual(page.count('aria-invalid="true"'), 1)
        self.assertIn('aria-describedby="password-hint error"', page)

    def test_a_valid_code_survives_a_password_mismatch(self):
        code = self.sign_in_and_read_code()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD + "x"})
        self.assertEqual(status, 200)
        self.assertIn("The two passwords do not match.", page)
        self.assertIn('value="%s"' % code, page, "the submitted code is not kept")
        self.assertEqual(page.count('aria-invalid="true"'), 2)
        self.assertGreater(page.index('id="error"'), page.index('name="password2"'))

    def test_a_short_new_password_is_refused_after_a_good_code(self):
        code = self.sign_in_and_read_code()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": "short", "password2": "short"})
        self.assertEqual(status, 200)
        self.assertIn("Use at least 16 characters.", page)
        self.assertTrue(fv.verify_password(PASSWORD, self.harness.stored_hash()))

    def test_the_reset_works_twice_with_the_same_code_and_shows_no_new_code(self):
        """ODL-926: the code is stable, so the same code resets twice."""
        code = self.sign_in_and_read_code()
        status, headers, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(CODE_RE.search(page), None,
                         "the reset showed a new recovery code")
        self.assertIn("Your sign-in is changed.", page)
        self.assertIn(D20_SUBSET, page)
        self.assertTrue(fv.verify_password(NEW_PASSWORD, self.harness.stored_hash()))
        self.assertFalse(fv.verify_password(PASSWORD, self.harness.stored_hash()))
        state = self.harness.load_state()
        self.assertTrue(fv.verify_password(fv.normalise_code(code), state["recovery_hash"]),
                        "the reset rotated the recovery code")
        self.assertIsNone(state["recovery_used_at"],
                          "the reset wrote a spend marker that is no longer read")
        self.assertNotIn(NEW_PASSWORD, self.harness.env_text())
        # The same code resets a second time, and the reset page says why.
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": "third-long-password-0003",
             "password2": "third-long-password-0003"})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", page)
        self.assertNotIn("That recovery code does not match.", page)
        self.assertTrue(fv.verify_password("third-long-password-0003",
                                           self.harness.stored_hash()))
        status, _, form = self.harness.call("GET", "/first-visit/reset")
        self.assertEqual(status, 200)
        self.assertIn(D20_DECIDED, form, "the reset page does not carry D-20 verbatim")
        # A wrong code is still refused.
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": "AAAA-BBBB-CCCC-DDDD-EEEE", "password": NEW_PASSWORD,
             "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("That recovery code does not match.", page)

    def test_a_pasted_code_with_spaces_and_lowercase_works(self):
        code = self.sign_in_and_read_code()
        pasted = " " + code.lower().replace("-", " ") + " "
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": pasted, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertTrue(fv.verify_password(NEW_PASSWORD, self.harness.stored_hash()))


    def test_a_failed_reset_rekey_does_not_block_the_sign_in_and_retries(self):
        """ADR §7.2: the reset's migration rekey is best-effort.

        The sign-in is written whether or not restic proves the new key; the
        legacy file and the unproved key file survive (a machine that has not
        migrated has no key file, and a failed attempt must not leave one), and
        the next reset, with the box answering, migrates.
        """
        legacy = pasted_file()
        harness = FirstVisitHarness(seeded=True, recovery=legacy)
        self.addCleanup(harness.close)
        # The shape of a machine that signed in before v3.13: the state holds
        # the code's verifier (so the login rekeys nothing), the repository is
        # still keyed by the legacy file's install password, and no key file
        # exists yet. The reset is the next migration moment.
        code = "K7QM-4RTW-9XPD-2HNB-6VZC"
        state = harness.load_state()
        state["recovery_hash"] = fv.hash_password(fv.normalise_code(code))
        fv.save_state(harness.state, state)
        status, headers, _ = harness.signin()
        self.assertEqual((status, headers.get("Location")), (303, "/"))
        self.assertFalse(harness.key_file.exists())
        self.assertTrue(harness.recovery.exists())
        # Force the stub's "wrong password or no key found" (exit 12), as an
        # unreachable or unproved repository would answer.
        control = Path(str(harness.key_file) + ".test-rc")
        control.parent.mkdir(parents=True, exist_ok=True)
        control.write_text("12", encoding="utf-8")
        status, _, page = harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", page)
        self.assertNotIn("The backup was not keyed.", page)
        self.assertTrue(fv.verify_password(NEW_PASSWORD, harness.stored_hash()),
                        "the new sign-in did not land")
        self.assertFalse(fv.verify_password(PASSWORD, harness.stored_hash()),
                         "the old sign-in still signs in")
        self.assertTrue(harness.recovery.exists(),
                        "a failed rekey must keep the legacy file")
        self.assertFalse(harness.key_file.exists(),
                         "a failed rekey must not leave an unproved key file")
        self.assertTrue(fv.verify_password(fv.normalise_code(code),
                                           harness.load_state()["recovery_hash"]),
                        "the reset rotated the code")
        # The next reset, with the box answering, migrates exactly once.
        control.unlink()
        status, _, page = harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD + "-again",
             "password2": NEW_PASSWORD + "-again"})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", page)
        self.assertFalse(harness.recovery.exists(), "the retry did not migrate")
        import recovery_key, repo_key
        self.assertEqual(repo_key.current_key(harness.key_file),
                         recovery_key.derive_repo_password(fv.normalise_code(code)))

    def test_a_v313_reset_never_calls_the_rekey(self):
        """ADR §7.2: the reset's rekey is "none on a v3.13 machine".

        The key file already carries `P` and the legacy file is gone, so a
        reset must not depend on the storage box: a forced exit 12 stub is
        never consulted, the key file is not rewritten, and the sign-in still
        changes.
        """
        code = self.sign_in_and_read_code()
        control = Path(str(self.harness.key_file) + ".test-rc")
        control.parent.mkdir(parents=True, exist_ok=True)
        control.write_text("12", encoding="utf-8")
        before = self.harness.key_file.read_bytes()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", page)
        self.assertTrue(fv.verify_password(NEW_PASSWORD, self.harness.stored_hash()))
        self.assertEqual(self.harness.key_file.read_bytes(), before,
                         "a v3.13 reset rewrote the key file")


class DonePageHeadingTests(unittest.TestCase):
    """The done page's h1 is one sentence, whatever opened the visit.

    ODL-947 named the action the visit completed (`You are signed in.` on a
    seeded first boot, `Your sign-in is set.` on a classic setup). D5-A
    (ODL-1018) replaced both with the thing the reader must do — the heading
    is `Save your recovery code` on either path; only the <title> still names
    how the visit arrived, because the browser tab is not the page's voice.
    v3.13 removed the file from that page, so the heading no longer counts
    two things.
    """

    def page(self, *, seeded: bool) -> str:
        harness = FirstVisitHarness(seeded=seeded)
        self.addCleanup(harness.close)
        status, _, page = (harness.signin() if seeded else harness.set_signin())
        self.assertEqual(status, 200)
        return page

    def test_the_done_page_heading_is_save_your_recovery_code(self):
        for seeded in (True, False):
            with self.subTest(seeded=seeded):
                page = self.page(seeded=seeded)
                self.assertIn("<h1>%s</h1>" % RECOVERY_HEADING, page)
                self.assertNotIn("You are signed in.", page)
                self.assertNotIn("Your sign-in is set.", page)
                self.assertIsNotNone(CODE_RE.search(page))

    def test_the_title_still_says_how_the_visit_arrived(self):
        self.assertIn("<title>You are signed in \u2014 Odile</title>",
                      self.page(seeded=True))
        self.assertIn("<title>Your sign-in is set \u2014 Odile</title>",
                      self.page(seeded=False))

    def test_the_two_pages_differ_only_in_the_title(self):
        pages = {seeded: self.page(seeded=seeded) for seeded in (True, False)}

        def normalise(page: str) -> str:
            page = re.sub(r"<title>[^<]*</title>", "<title>T</title>", page, count=1)
            page = re.sub(r'id="code">[^<]*</p>', 'id="code">CODE</p>', page, count=1)
            return re.sub(r"\?d=[0-9a-f]{64}", "?d=TOKEN", page)

        self.assertEqual(normalise(pages[True]), normalise(pages[False]),
                         "the two done pages differ outside the title")


class NoRecoveryFileTests(unittest.TestCase):
    """v3.13: the done page shows a code and nothing else; the file retires."""

    def setUp(self):
        self.harness = FirstVisitHarness(seeded=True)
        self.addCleanup(self.harness.close)

    def sign_in(self):
        status, _, page = self.harness.signin()
        self.assertEqual(status, 200)
        match = CODE_RE.search(page)
        self.assertIsNotNone(match, page)
        self.harness.wait_idle()
        return match.group(1).replace(" ", "").replace("-", ""), page

    def test_the_first_visit_serves_no_download(self):
        code, page = self.sign_in()
        self.assertEqual(len(code), 20)
        self.assertNotIn("/first-visit/recovery", page)
        self.assertNotIn("RECOVERY_FILE", page)
        self.assertNotIn("Download", page)
        self.assertNotIn("recovery file", page.lower())
        self.assertNotIn("recovery-file", page)
        self.assertEqual(self.harness.call("GET", "/first-visit/recovery")[0], 410)
        self.assertFalse(self.harness.recovery.exists())
        state = self.harness.load_state()
        self.assertNotIn("download_sha256", state)
        self.assertRegex(state["recovery_hash"], r"^scrypt\$")
        self.assertNotIn(code, json.dumps(state))
        self.assertFalse(state["recovery_pending"])
        import recovery_key, repo_key
        keys = repo_key.read(self.harness.key_file)
        self.assertEqual(keys.current, recovery_key.derive_repo_password(code))
        self.assertIsNone(keys.pending)
        self.assertEqual(stat.S_IMODE(self.harness.key_file.stat().st_mode), 0o600)

    def test_the_retired_recovery_route_renders_the_signin_state(self):
        """A kept bookmark gets the page's own sign-in at 410, not a bare line.

        Brand review t_6b4d8cc5 Must 5: an older kit's link and a kept
        bookmark both land on `/first-visit/recovery`; the answer is paper, the
        one field, the code link and the retirement sentence as #notice.
        """
        status, headers, page = self.harness.call("GET", "/first-visit/recovery")
        self.assertEqual(status, 410)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn('name="password"', page)
        self.assertIn('id="notice"', page)
        self.assertIn('role="alert"', page)
        self.assertIn("The recovery file is retired; use your recovery code.", page)
        self.assertIn('href="/first-visit/reset"', page)
        self.assertNotIn("RECOVERY_FILE", page)

    def test_the_rekey_precedes_the_code_and_the_state_commits_it(self):
        code, _ = self.sign_in()
        import recovery_key, repo_key
        self.assertEqual(repo_key.current_key(self.harness.key_file),
                         recovery_key.derive_repo_password(code))
        # The state stores only the verifier, never the code.
        self.assertNotIn("K7QM", json.dumps(self.harness.load_state()))

    def test_a_crash_after_the_promote_re_shows_the_same_code(self):
        first, _ = self.sign_in()
        self.harness.wait_idle()
        state = self.harness.load_state()
        kept_hash = state["recovery_hash"]
        # The process died before the response was written: the flag and the
        # sibling file are exactly what the next visit finds.
        state["recovery_pending"] = True
        fv.save_state(self.harness.state, state)
        fv.remember_pending_code(self.harness.key_file, first)
        second, page = self.sign_in()
        self.assertEqual(second, first, page)
        state = self.harness.load_state()
        self.assertEqual(state["recovery_hash"], kept_hash)
        self.assertFalse(state["recovery_pending"])
        self.assertFalse(Path(str(self.harness.key_file) + ".pending-code").exists())

    def test_a_replace_rekeys_and_shows_only_the_new_code(self):
        old_code, _ = self.sign_in()
        import recovery_key, repo_key
        old_key = repo_key.current_key(self.harness.key_file)
        status, _, page = self.harness.replace()
        self.assertEqual(status, 200)
        match = CODE_RE.search(page)
        self.assertIsNotNone(match)
        new_code = match.group(1).replace(" ", "").replace("-", "")
        self.assertNotEqual(new_code, old_code)
        new_key = repo_key.current_key(self.harness.key_file)
        self.assertEqual(new_key, recovery_key.derive_repo_password(new_code))
        self.assertNotEqual(new_key, old_key)
        self.assertNotIn("recovery file", page.lower())
        # The replace page has no file block either.
        self.assertNotIn("Download", page)

    def test_the_reset_migrates_a_legacy_file_once(self):
        legacy = pasted_file()
        harness = FirstVisitHarness(seeded=True, recovery=legacy)
        self.addCleanup(harness.close)
        status, _, page = harness.signin()
        self.assertEqual(status, 200)
        code = CODE_RE.search(page).group(1)
        status, _, page = harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", page)
        self.assertNotIn("recovery file", page.lower())
        self.assertFalse(harness.recovery.exists(), "the legacy file survived the migration")
        import recovery_key, repo_key
        self.assertEqual(repo_key.current_key(harness.key_file),
                         recovery_key.derive_repo_password(fv.normalise_code(code)))
        before = harness.key_file.read_bytes()
        # A second reset is a no-op on the key file and the state's code.
        status, _, page = harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD + "-again",
             "password2": NEW_PASSWORD + "-again"})
        self.assertEqual(status, 200)
        after = harness.key_file.read_bytes()
        self.assertEqual(json.loads(before)["current"], json.loads(after)["current"])

    def test_a_wrong_code_is_one_sentence_and_leaves_the_key_file_alone(self):
        self.sign_in()
        before = self.harness.key_file.read_bytes()
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": "AAAA-BBBB-CCCC-DDDD-EEEE", "password": NEW_PASSWORD,
             "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("That recovery code does not match.", page)
        self.assertNotIn("This file does not open", page)
        self.assertEqual(self.harness.key_file.read_bytes(), before)

    def test_the_second_sign_in_shows_no_code(self):
        self.sign_in()
        status, headers, _ = self.harness.signin()
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/")


class ConnectionTests(unittest.TestCase):
    """RFC 9112 §9.3: a refusal must not leave an unread body in the stream."""

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def connection(self):
        return http.client.HTTPConnection("127.0.0.1", self.harness.port, timeout=20)

    def test_a_refused_post_drains_its_body_and_the_next_request_works(self):
        connection = self.connection()
        try:
            connection.request("POST", "/not-a-route", body=b"x" * 100,
                               headers={"Content-Type": "text/plain"})
            response = connection.getresponse()
            self.assertEqual(response.status, 405)
            response.read()
            connection.request("GET", "/health")
            second = connection.getresponse()
            self.assertEqual(second.status, 200)
            self.assertEqual(second.read(), b"ok\n")
        finally:
            connection.close()

    def test_an_oversized_body_closes_the_connection(self):
        connection = self.connection()
        try:
            connection.request("POST", "/first-visit", body=b"x" * (fv.MAX_BODY + 1),
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
            response = connection.getresponse()
            self.assertEqual(response.status, 413)
            self.assertEqual(response.getheader("Connection"), "close")
            response.read()
        finally:
            connection.close()

    def test_a_head_request_has_headers_and_no_body(self):
        connection = self.connection()
        try:
            connection.request("HEAD", "/first-visit")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertGreater(int(response.getheader("Content-Length", "0")), 1000)
            self.assertEqual(response.read(), b"")
        finally:
            connection.close()

    def test_a_missing_state_file_answers_500_instead_of_dropping_the_connection(self):
        # load_state raises SystemExit for the CLI; in a handler thread that
        # would end the request with no answer at all.
        self.harness.state.unlink()
        status, _, body = self.harness.call("GET", "/first-visit?t=" + self.harness.token)
        self.assertEqual(status, 500)
        self.assertIn("not configured", body)
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 500)


class PageTests(unittest.TestCase):
    """The surface: first-party script only, no third-party request, 390 px ready."""

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_every_state_carries_first_party_script_only_and_makes_no_third_party_request(self):
        pages = [
            self.harness.call("GET", "/first-visit?t=" + self.harness.token)[2],
            self.harness.call("GET", "/first-visit?t=" + "a" * 64)[2],
            self.harness.call("POST", "/first-visit",
                              {"t": self.harness.token, "password": "short",
                               "password2": "short"})[2],
            self.harness.call("GET", "/first-visit/reset")[2],
            self.harness.call("GET", "/first-visit/replace")[2],
        ]
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        pages.append(done)
        code = CODE_RE.search(done).group(1)
        pages.append(self.harness.call("GET", "/first-visit/replace")[2])
        pages.append(self.harness.replace()[2])

        status, _, reset = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        pages.append(reset)
        for number, page in enumerate(pages):
            with self.subTest(state=number):
                self.assertEqual(script_rule_problems(page), [])
                self.assertNotIn("javascript:", page.lower())
                self.assertNotIn("onclick", page.lower())
                self.assertEqual(re.findall(r"https?://", page), [])
                self.assertIn('name="viewport" content="width=device-width', page)
                self.assertNotIn("{{", page)

    def test_the_failed_csp_and_the_narrow_rules_are_in_the_page(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", page)
        self.assertIn("style-src 'self' 'unsafe-inline'", page,
                      "the same-origin sheet would be blocked")
        self.assertIn("@media (max-width:560px)", page)
        self.assertIn("--paper:#EADFC4", SHEET.read_text(encoding="utf-8"),
                      "the token block is the sheet's")
        self.assertIn('autocomplete="new-password"', page)
        self.assertIn("minlength=\"16\"", page)

    def test_the_setup_form_asks_for_the_password_twice_and_hints_the_length(self):
        page = self.harness.call("GET", "/first-visit")[2]
        self.assertIn('id="password" name="password"', page)
        self.assertIn('id="password2" name="password2"', page)
        self.assertIn("At least 16 characters.", page)
        self.assertIn('aria-describedby="password-hint"', page)
        # D2-A deletes both notes: the setup state's no-2FA clause and the
        # sign-in state's pre-warning. A product does not print what it lacks,
        # and the classic install's lede already says what the password opens.
        self.assertNotIn("You chose it when you registered", page)
        self.assertNotIn("no 2FA", page)
        self.assertNotIn("Your Odile password opens", page)
        # D3-A: the fixed sign-in name is not a row on the setup form either.
        self.assertNotIn("Sign-in name", page)
        self.assertIn("This is the first visit. Choose the password that opens "
                      "your Odile workspace.", page)

    def test_the_confirmation_field_reads_confirm_password_in_both_pair_states(self):
        """Row 6 (ODL-1051): both places a second password is typed name it.

        The setup form and the reset form are the page's two pair states, and
        neither carries a retired form of the label (`BRAND.md` §Brand review,
        row 6: `Repeat the password`, `Repeat it` and `Repeat the new password`
        are retired).
        """
        setup = self.harness.call("GET", "/first-visit")[2]
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        reset = self.harness.call("GET", "/first-visit/reset")[2]
        for name, page in (("setup", setup), ("reset", reset)):
            with self.subTest(state=name):
                self.assertIn('<label for="password2">Confirm password</label>', page)
                self.assertEqual(re.findall(r"Repeat (?:it|the password|the new password)",
                                            page), [])
        self.assertNotIn("Repeat it", done)

    def test_the_recovery_code_field_names_where_the_code_came_from_and_its_case(self):
        """The one hint the page's code moments carry (ODL-1051).

        `The recovery code you saved at your first visit. Upper and lower case
        both work.` — the deck's noun (recovery code) and the two facts
        `normalise_code` makes true: the code is the first visit's, and a code
        typed in any case is the same code. On the reset form it is a named
        hint, so the field points at it with `aria-describedby` exactly as the
        password fields point at theirs; on the done page it sits under the
        code the visit issued. `GET /first-visit/recovery` is the retired
        file's 410 (v3.13): the page's sign-in state, no code field.
        """
        page = self.harness.call("GET", "/first-visit")[2]          # setup
        self.assertIn("At least 16 characters.", page)
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        self.assertIn('<p class="hint" id="code-hint">%s</p>' % CODE_HINT, done)
        self.assertGreater(done.index('id="code-hint"'), done.index('id="code"'),
                           "the hint is not under the done page's code")
        status, _, reset = self.harness.call("GET", "/first-visit/reset")
        self.assertEqual(status, 200)
        self.assertIn('<p class="hint" id="code-hint">%s</p>' % CODE_HINT, reset)
        self.assertIn('id="code" name="code"', reset)
        self.assertIn('aria-describedby="code-hint"', reset)
        status, _, retired = self.harness.call("GET", "/first-visit/recovery")
        self.assertEqual(status, 410)
        self.assertIn("The recovery file is retired; use your recovery code.", retired)
        self.assertNotIn('name="code"', retired)

    def test_the_recovery_explanation_is_the_deck_row_verbatim(self):
        """The page's one recovery sentence is the deck's, not the page's.

        The existing test asserts the rendered block carries `D6_DECIDED`; this
        one asserts the constant is the deck's own text, read from
        `docs/CLAIMS.md`, so the page cannot drift from the deck in either
        direction: a card that re-cuts the deck and forgets the page reds here.
        """
        deck = (ROOT / "docs" / "CLAIMS.md").read_text(encoding="utf-8")
        one_line = " ".join(deck.split())
        self.assertIn(D6_DECIDED, one_line,
                      "the page's recovery row is not the deck's row")
        page = " ".join(PAGE.read_text(encoding="utf-8").split())
        self.assertIn(D6_DECIDED, page)

    def test_the_recovery_screens_carry_d6_and_no_coined_custody_sentence(self):
        text = PAGE.read_text(encoding="utf-8")
        self.assertIn(D6_DECIDED, text)
        # D2-A deleted D-1's footer with the no-2FA note; the deck keeps it.
        self.assertNotIn(D1_DECIDED, text)
        for retired in RETIRED:
            self.assertNotIn(retired, text, f"a retiring wording survives: {retired!r}")
        self.assertNotIn("We hold neither", text)
        self.assertNotIn("Only its hash stays on this machine.", text)
        self.assertIn("A7 and A9", text)
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        self.assertIn(D6_DECIDED, done)
        code = CODE_RE.search(done).group(1)
        status, _, reset_done = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn(D20_SUBSET, reset_done)
        self.assertEqual(CODE_RE.search(reset_done), None)
        replace_done = self.harness.replace(NEW_PASSWORD)[2]
        self.assertEqual(status, 200)
        self.assertIn(D6_DECIDED, replace_done)
        self.assertIn("Your new recovery code.", replace_done)

    def test_consecutive_notes_take_the_sheet_gap_and_stay_on_the_deck(self):
        """Designer round 2: D-20 gets the sheet's paragraph gap, and the
        replaced page prints no reliability sentence the deck does not carry.

        The four notes rendered at 0 px gaps because ``.note{margin:0}``; the
        adjacency rule is the sheet's 16 px paragraph gap and fires only where
        two notes meet. "Your account follows when the machine's signed note
        reaches it…" was a new public reliability sentence with no deck row, so
        it is cut.
        """
        text = PAGE.read_text(encoding="utf-8")
        self.assertIn(".note + .note{margin-top:16px}", text)
        self.assertNotIn("Your account follows", text)
        status, _, _ = self.harness.set_signin()
        self.assertEqual(status, 200)
        replaced = self.harness.replace()[2]
        self.assertNotIn("Your account follows", replaced)
        self.assertGreaterEqual(
            replaced.count('class="note"'), 1,
            "the replaced page no longer prints D-20 after a note")

    def test_the_reset_page_carries_the_decided_copy_and_the_stability_row(self):
        """D-14's copy, D-20 verbatim, and the reset flow's one form post."""
        status, _, page = self.harness.set_signin()
        self.assertEqual(status, 200)
        code = CODE_RE.search(page).group(1)
        page = self.harness.call("GET", "/first-visit/reset")[2]
        self.assertIn("Reset your machine's sign-in", page)
        self.assertIn("Enter the recovery code you saved at your first visit, then "
                      "choose a new sign-in.", page)
        self.assertIn("This changes the sign-in on this machine only.", page)
        # §3.4's sentence names the account host the kit and the ready email
        # carry; the machine does not know it, so the page states the split and
        # drops the fragment a stranger cannot type (designer review, round 2).
        self.assertIn("Your account password is reset at your account site.", page)
        self.assertNotIn("under /forgot", page)
        self.assertIn(D20_DECIDED, page,
                      "the reset page does not carry D-20 verbatim")
        self.assertEqual(CODE_RE.search(page), None, "the form shows no code")
        status, _, done = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("Your sign-in is changed.", done)
        self.assertIn("Every other signed-in browser on this machine has been "
                      "signed out.", done)
        self.assertEqual(CODE_RE.search(done), None,
                         "the reset done page showed a code")
        self.assertIn(D20_SUBSET, done)
        self.assertNotIn('input type="checkbox" id="saved"', done)

    def test_the_replace_action_shows_the_new_code_once_with_the_checkbox(self):
        """ODL-926: the one rotation is the signed-in replace, on the machine."""
        status, _, first = self.harness.set_signin()
        self.assertEqual(status, 200)
        old_code = CODE_RE.search(first).group(1)
        old_hash = self.harness.load_state()["recovery_hash"]
        # The account's acknowledged hash is the old one: after the replace it
        # still is, until the push lands (the five-minute tail, §3.2 and §6).
        state = self.harness.load_state()
        state["recovery_pushed_hash"] = old_hash
        state["recovery_pushed_at"] = "2026-11-20T00:00:00Z"
        self.harness.state.write_text(json.dumps(state), encoding="utf-8")
        pushes = self.harness.push_requests()

        form = self.harness.call("GET", "/first-visit/replace")[2]
        self.assertIn("Replace your recovery code", form)
        self.assertIn('action="/first-visit/replace"', form)
        self.assertIn('name="password"', form)
        self.assertEqual(CODE_RE.search(form), None)

        status, _, wrong = self.harness.replace(PASSWORD + "x")
        self.assertEqual(status, 200)
        self.assertIn("That password does not match this machine&#x27;s sign-in.", wrong)
        self.assertEqual(wrong.count('aria-invalid="true"'), 1)
        self.assertEqual(self.harness.load_state()["recovery_hash"], old_hash,
                         "a wrong password minted a code")

        status, headers, page = self.harness.replace()
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        match = CODE_RE.search(page)
        self.assertIsNotNone(match, "the replace page did not show the new code")
        new_code = match.group(1)
        self.assertNotEqual(new_code, old_code)
        self.assertRegex(new_code, r"^[A-HJ-NP-Z2-9]{4}(?:-[A-HJ-NP-Z2-9]{4}){4}$")
        self.assertIn('input type="checkbox" id="saved"', page)
        self.assertIn("I have saved the code", page)
        self.assertIn(D6_DECIDED, page)
        self.assertIn(D20_DECIDED, page)
        self.assertTrue(fv.verify_password(fv.normalise_code(new_code),
                                           self.harness.load_state()["recovery_hash"]))
        self.assertFalse(fv.verify_password(fv.normalise_code(old_code),
                                            self.harness.load_state()["recovery_hash"]))
        # The old code stops working at the machine in the same transaction.
        status, _, page = self.harness.use_code(old_code)
        self.assertEqual(status, 200)
        self.assertIn("That recovery code does not match.", page)
        status, _, page = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": old_code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("That recovery code does not match.", page)
        # The account still holds the old hash; the new one is pending.
        state = self.harness.load_state()
        self.assertEqual(state["recovery_pushed_hash"], old_hash,
                         "the replace claimed the account already has the new hash")
        self.assertTrue(fv.push_pending(state))
        self.assertEqual(self.harness.push_requests(), pushes + 1,
                         "the replace did not ask for the push")

    def test_the_replace_route_is_closed_before_a_code_exists(self):
        status, _, page = self.harness.call("GET", "/first-visit/replace")
        self.assertEqual(status, 409)
        self.assertIn("This link is closed", page)
        self.assertEqual(
            re.findall(r'<a\b[^>]*href="(/[^"]*)"', page), ["/first-visit"])
        status, _, page = self.harness.replace(PASSWORD)
        self.assertEqual(status, 409)
        self.assertIn("This link is closed", page)

    def test_the_consent_checkbox_gates_the_workspace_button(self):
        """D6-A: the exit is a visible primary, disabled until the tick.

        The page has no JavaScript (CSP ``default-src 'none'``), so the
        attribute cannot be flipped at run time. The gate is two buttons in
        one form: the disabled one carries ``disabled`` and
        ``aria-disabled="true"`` and is what a visitor meets; the enabled one
        is display:none until the saved box is ticked, and the tick swaps
        them. ``visibility:hidden`` is gone, so the control is visible while
        it is disabled. The computed swap is measured in the render probe.
        """
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        replaced = self.harness.replace()[2]
        recovery = self.harness.call(
            "POST", "/first-visit/recovery",
            {"code": CODE_RE.search(replaced).group(1)})[2]
        text = PAGE.read_text(encoding="utf-8")
        self.assertNotIn("visibility:hidden", text,
                         "the old hidden gate is back")
        self.assertNotIn("#saved:not(:checked)", text,
                         "the inert round-1 selector is back")
        self.assertIn(".act .gate-go{display:none}", text,
                      "the enabled exit is not hidden until the tick")
        self.assertIn(".consent:has(input:checked) + .act .gate-wait{display:none}",
                      text, "the tick does not retire the disabled button")
        self.assertIn(".consent:has(input:checked) + .act .gate-go{display:inline-flex}",
                      text, "the tick does not reveal the enabled button")
        self.assertIn("button[disabled],button[aria-disabled=true]{opacity:.38;"
                      "cursor:not-allowed}", SHEET.read_text(encoding="utf-8"),
                      "the sheet does not carry the disabled state")
        self.assertIn('disabled aria-disabled="true"', text,
                      "the disabled button does not take the sheet's state")
        self.assertIn(".act-gate{margin-top:8px}", text,
                      "the reason (the saved check) is not within 8 px")
        for name, body in (("done", done), ("replaced-done", replaced)):
            with self.subTest(state=name):
                self.assertIn('class="consent check"', body)
                self.assertIn('<div class="act act-gate">', body)
                # the label with the input sits immediately before .act, which
                # the sibling selector needs
                consent_at = body.index('<label class="consent check">')
                act_at = body.index('<div class="act act-gate">')
                between = body[consent_at:act_at]
                self.assertIn('<input type="checkbox" id="saved">', between,
                              "the input is outside the label")
                self.assertTrue(between.rstrip().endswith("</label>"),
                                "something sits between the consent label and .act")
                self.assertIn('aria-describedby="saved-label"', body,
                              "the disabled exit does not name its reason")
                self.assertIn('<span class="check-text" id="saved-label">'
                              'I have saved the code</span>', body)
                self.assertIn('method="get" action="/"', body,
                              "the enabled exit is not a submit to the workspace")
        # A page that shows no code carries no save-it checkbox and no gate.
        for name, body in (("recovery-done", recovery),):
            with self.subTest(state=name):
                self.assertNotIn('class="consent"', body)
                self.assertNotIn('class="primary gate-wait"', body)

    def test_the_consent_control_is_the_sheets_checkbox(self):
        """BRAND.md's checkbox row: 18 px, edge border, paper fill, 10 px mark.

        Round 1 shipped the platform widget (``appearance:auto``, 20 px,
        accent-color) in a 24 px label, under the 44 px target floor. The
        sheet's control is the one ``web/claim.html`` already ships; this page
        reuses it rather than inventing a second style.
        """
        text = PAGE.read_text(encoding="utf-8")
        sheet = compact_css(SHEET.read_text(encoding="utf-8"))
        self.assertIn(LINK, text, "the page does not link the one component sheet")
        self.assertIn(compact_css(
            ".check{display:flex;align-items:flex-start;gap:12px;"
            "min-height:44px;padding:8px 0;"), sheet)
        self.assertIn(compact_css(
            ".check .box{flex:0 0 18px;width:18px;height:18px;"
            "margin-top:2px;border:1px solid var(--edge);"
            "background:var(--paper)}"), sheet)
        self.assertIn('class="box" aria-hidden="true"', text,
                      "the tick is drawn by the sheet's box, not the platform widget")
        self.assertIn(
            compact_css('.check input:checked + .box::after{content:"";'), sheet)
        self.assertIn(compact_css(
            ".check:has(input:focus-visible){outline:2px solid var(--ink);"
            "outline-offset:3px"), sheet)
        self.assertNotIn("accent-color", text, "the platform widget is back")
        self.assertNotIn(".consent{display:flex;", text,
                         "the page kept its private copy of the checkbox")

    def test_the_wordmark_is_plain_until_the_sign_in_exists(self):
        form = self.harness.call("GET", "/first-visit?t=" + self.harness.token)[2]
        self.assertIn('<span class="brand">Odile</span>', form)
        self.assertNotIn('<a class="brand"', form)
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        self.assertIn('<a class="brand" href="/">Odile</a>', done)
        reset = self.harness.call("GET", "/first-visit/reset")[2]
        self.assertIn('<span class="brand">Odile</span>', reset)
        self.assertNotIn('<a class="brand"', reset)
        refused = self.harness.call("GET", "/first-visit?t=" + self.harness.token)[2]
        self.assertEqual(self.harness.call("GET", "/first-visit?t=" + self.harness.token)[0], 410)
        self.assertIn('<a class="brand" href="/">Odile</a>', refused)

    def test_no_state_leaves_an_error_slot_or_an_unfilled_marker(self):
        pages = [
            self.harness.call("GET", "/first-visit?t=" + self.harness.token)[2],
            self.harness.call("POST", "/first-visit",
                              {"t": self.harness.token, "password": "short",
                               "password2": "short"})[2],
        ]
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        pages.append(done)
        pages.append(self.harness.call("GET", "/first-visit/reset")[2])
        pages.append(self.harness.call("GET", "/first-visit?t=" + self.harness.token)[2])
        for number, page in enumerate(pages):
            with self.subTest(state=number):
                self.assertNotIn("<!--password-error-->", page)
                self.assertNotIn("<!--password2-error-->", page)
                self.assertNotIn("<!--code-error-->", page)
                self.assertNotIn("{{", page)

    def test_the_page_uses_the_sheet_type_and_field_rows(self):
        text = PAGE.read_text(encoding="utf-8")
        sheet = " ".join(SHEET.read_text(encoding="utf-8").split())
        self.assertIn("font-size:clamp(2.5rem,5vw,4.1rem)", text)
        self.assertIn("main.report .brand{font-size:2rem}", text, "the 32 px wordmark")
        self.assertIn("font-size:1.5rem;font-weight:500", text)
        self.assertIn("main{max-width:720px", text)
        # The field boundary and the error are the sheet's one declaration
        # (ODL-1049); the page links it and keeps neither.
        self.assertIn("min-height:44px;padding:9px 2px 11px", sheet)
        self.assertIn("border:1px solid var(--edge);border-radius:0", sheet)
        self.assertIn(".err{margin:8px 0 0;font:italic 400 .94rem/1.5 var(--text);", sheet)
        self.assertNotIn("border-bottom:1px solid var(--edge)", text,
                         "the page kept the underline field")
        self.assertNotIn(".error{", text, "the page kept a second error rule")

    def test_the_page_reads_in_the_text_face_and_keeps_the_display_roles(self):
        """The first-visit form carries the comp's shared sheet (ODL-1001).

        The sheet names the display face ``--display`` and the prose face
        ``--text``: the prose is 18 px / 1.6, the notes 16 px / 1.6 on a
        60-character measure, the small-caps labels are 10 px on the text
        face, and Cormorant is named only by the two @font-face rules and the
        ``--display`` token (the h1 and the wordmark).
        """
        text = PAGE.read_text(encoding="utf-8")
        sheet = SHEET.read_text(encoding="utf-8")
        self.assertIn('--display:"Cormorant Garamond"', sheet,
                      "the display token left the one declaration")
        self.assertIn('--text:"Iowan Old Style","Palatino Linotype",Palatino,'
                      'Georgia,"DejaVu Serif",serif;', sheet)
        self.assertIn("font:400 18px/1.6 var(--text);", text)
        self.assertIn(".lede{color:var(--soft);max-width:60ch}", text)
        self.assertIn(".note{margin:0 0 12px;font-size:16px;line-height:1.6;", text)
        self.assertIn("font-family:var(--display)", text)
        self.assertIn("font:600 10px/1 var(--text);", text)
        self.assertNotIn("font:400 18px/1.55", text,
                         "the prose is back on the display face at display leading")
        self.assertNotIn("font-size:.92rem;line-height:1.5", text,
                         "the note is back at the pre-re-cut size")
        self.assertEqual(text.count('"Cormorant Garamond"'), 2,
                         "the page names the face outside its two @font-face rules")
        self.assertIn("max-width:60ch", text, "the reading measure moved")
        self.assertIn("max-width:54ch", sheet, "the note measure moved")


class FocusOrder(HTMLParser):
    """The document order of what a browser would tab to, and nothing else.

    ``<a href>``, ``<button>``, ``<input>`` that is not hidden, ``<select>``,
    ``<textarea>`` and any element with a non-negative ``tabindex``. The tests
    read the rendered page this way because a class name proves nothing: on
    ODL-579 a gate test asserted the ``.consent`` selector string while the
    rule it named could not match, and the shipped page kept the link in the
    tab order.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stops: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str,
                        attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        tabindex = (attributes.get("tabindex") or "").strip()
        kind = (attributes.get("type") or "text").strip().lower()
        focusable = (
            (tag == "a" and attributes.get("href") is not None)
            or tag in ("button", "select", "textarea")
            or (tag == "input" and kind != "hidden")
            or (tabindex.isdigit() and int(tabindex) >= 0)
        )
        if focusable:
            self.stops.append({
                "tag": tag,
                "class": attributes.get("class") or "",
                "id": attributes.get("id"),
                "href": attributes.get("href"),
            })


def focus_order(body: str) -> list[dict[str, str | None]]:
    """What the page's own markup makes tabbable, in document order."""
    parser = FocusOrder()
    parser.feed(body)
    parser.close()
    return parser.stops


def main_id(body: str) -> str | None:
    """The ``id`` on the page's ``<main>``, or None when it carries none."""
    element = re.search(r"<main\b([^>]*)>", body)
    if element is None:
        return None
    attribute = re.search(r'\bid="([^"]+)"', element.group(1))
    return attribute.group(1) if attribute else None


class KeyboardContractTests(unittest.TestCase):
    """BRAND.md's Keyboard row on the first-visit page.

    The page exposes more than one landmark once the recovery section renders
    (``main`` plus the named ``<section>``), so the rule applies: a skip link
    is the first focusable element, it names the page's own ``main``, and a
    keyboard focus paints the sheet's 2 px ``--ink`` ring at 3 px. The ring's
    settled computed style is measured in the render probe; here the rule that
    paints it is read declaration by declaration, because a selector string
    alone was what ODL-579's review caught.
    """

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def states(self) -> dict[str, str]:
        """Every state the page can render, from one guest root."""
        pages = {
            "form": self.harness.call("GET", "/first-visit")[2],
            "refused-unknown": self.harness.call(
                "GET", "/first-visit?t=" + "a" * 64)[2],
        }
        status, _, done = self.harness.set_signin()
        self.assertEqual(status, 200)
        pages["done"] = done
        pages["signin"] = self.harness.call("GET", "/first-visit")[2]
        pages["refused"] = self.harness.call(
            "GET", "/first-visit?t=" + self.harness.token)[2]
        pages["reset-form"] = self.harness.call("GET", "/first-visit/reset")[2]
        pages["replace-form"] = self.harness.call("GET", "/first-visit/replace")[2]
        code_match = CODE_RE.search(done)
        assert code_match is not None, "the done page has no recovery code"
        code = code_match.group(1)
        status, _, reset_done = self.harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        pages["reset-done"] = reset_done
        status, _, replaced_done = self.harness.replace(NEW_PASSWORD)
        self.assertEqual(status, 200)
        pages["replaced-done"] = replaced_done
        return pages

    def test_the_first_tab_stop_in_every_state_is_a_skip_link_to_that_pages_main(self):
        for name, body in self.states().items():
            with self.subTest(state=name):
                stops = focus_order(body)
                self.assertTrue(stops, "the %s page has no focusable element" % name)
                first = stops[0]
                self.assertEqual(first["tag"], "a",
                                 "the first tab stop is <%s>, not the skip link"
                                 % first["tag"])
                self.assertIn("skip", (first["class"] or "").split(),
                              "the first tab stop is not the skip link: %r" % first)
                target = main_id(body)
                self.assertIsNotNone(target, "the page's <main> carries no id")
                self.assertEqual(first["href"], "#" + str(target),
                                 "the skip link points at %r, not the page's main"
                                 % first["href"])
                self.assertIn('<a class="skip" href="#%s">Skip to content</a>'
                              % target, body)

    def test_no_state_gains_or_loses_a_landmark_or_a_heading(self):
        """The skip link is an anchor, so the structure stays where it was.

        One ``<h1>``, one ``<main>``, one ``<header>`` in every state, and a
        named ``<section>`` only in the three done states and the unknown-link
        refusal. The header sits inside ``main``, so it is not a banner
        landmark of its own; pinning the elements keeps that true whatever a
        browser's role mapping does with it.
        """
        expected = {
            "form": [], "signin": [], "refused": [], "reset-form": [],
            "replace-form": [],
            "done": ["recovery"], "reset-done": [],
            "replaced-done": ["recovery"],
            "refused-unknown": ["what-next"],
        }
        for name, body in self.states().items():
            with self.subTest(state=name):
                self.assertEqual(len(re.findall(r"<h1\b", body)), 1,
                                 "the state's one heading moved")
                self.assertEqual(len(re.findall(r"<main\b", body)), 1)
                self.assertEqual(len(re.findall(r"<header\b", body)), 1)
                self.assertEqual(
                    re.findall(r'<section\b[^>]*aria-labelledby="([^"]+)"', body),
                    expected[name], "a landmark was added or removed")

    def test_the_skip_link_is_off_screen_until_a_keyboard_focus_paints_the_ring(self):
        text = PAGE.read_text(encoding="utf-8")
        self.assertIn(".skip{position:absolute;left:-9999px;top:0}", text,
                      "the skip link is not the sheet's off-screen element")
        rule = re.search(r"\.skip:focus-visible\{([^}]*)\}", text)
        self.assertIsNotNone(rule, "no :focus-visible rule reveals the skip link")
        assert rule is not None  # the assertion above names the failure
        declarations = rule.group(1)
        self.assertIn("left:24px", declarations, "the link stays off screen")
        self.assertIn("min-height:44px", declarations, "the link is under the target floor")
        self.assertIn("background:var(--ink)", declarations)
        self.assertIn("color:var(--paper)", declarations)
        self.assertIn("outline:2px solid var(--ink)", declarations,
                      "the focus ring is not the sheet's 2 px --ink")
        self.assertIn("outline-offset:3px", declarations,
                      "the focus ring is not at the sheet's 3 px offset")
        self.assertNotIn(".skip:focus{", text,
                         "the link shows on a mouse focus too; the sheet says "
                         ":focus-visible")
        self.assertIn(".skip:focus-visible{left:18px}", text,
                      "the link does not follow main's 18 px inset at 390")


class IconRouteTests(unittest.TestCase):
    """The tenant's own tab icon (ODL-505): five paths, first-party, immutable."""

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_each_path_is_the_committed_file_with_its_type_and_a_year_of_cache(self):
        for name, ctype in ICON_FILES:
            with self.subTest(name=name):
                status, headers, body = self.harness.fetch("GET", "/" + name)
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], ctype)
                self.assertEqual(headers["Cache-Control"], ICON_CACHE)
                self.assertNotIn("Pragma", headers)
                self.assertEqual(body, (ROOT / "web" / name).read_bytes())
                self.assertEqual(headers["Content-Length"], str(len(body)))

    def test_head_answers_with_the_headers_and_no_body(self):
        for name, ctype in ICON_FILES:
            with self.subTest(name=name):
                status, headers, body = self.harness.fetch("HEAD", "/" + name)
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], ctype)
                self.assertEqual(headers["Cache-Control"], ICON_CACHE)
                self.assertEqual(headers["Content-Length"],
                                 str((ROOT / "web" / name).stat().st_size))
                self.assertEqual(body, b"")

    def test_a_missing_file_is_a_404_and_is_not_cached(self):
        (self.harness.icons / "icon-192.png").unlink()
        status, headers, body = self.harness.fetch("GET", "/icon-192.png")
        self.assertEqual(status, 404)
        self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn(b"not found", body)

    def test_no_path_outside_the_table_reaches_a_file(self):
        # The request path is a key in the table; nothing is joined, so these
        # are plain 404s and the icons dir is never walked.
        for path in ("/ICON-32.PNG", "/icon-32.png/", "/icons/icon-32.png",
                     "/../favicon.ico", "/icon-32.png%00", "/..%2f..%2fetc%2fpasswd"):
            with self.subTest(path=path):
                status, headers, _body = self.harness.fetch("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["Cache-Control"], "no-store")

    def test_the_pages_link_the_five_paths_and_never_a_data_uri(self):
        for page in (PAGE, ROOT / "web" / "verify.html"):
            with self.subTest(page=page.name):
                text = page.read_text(encoding="utf-8")
                self.assertIn('<link rel="icon" href="/favicon.ico"', text)
                self.assertIn('href="/icon-32.png"', text)
                self.assertIn('rel="apple-touch-icon"', text)
                self.assertIn('href="/apple-touch-icon.png"', text)
                self.assertNotIn("data:image", text)
                self.assertIn("Public", text)

    def test_the_component_sheet_is_the_installed_file_with_its_type_and_cache(self):
        """ODL-1049: one exact path, the installed bytes, immutable on a 200."""
        status, headers, body = self.harness.fetch("GET", "/odile.css")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/css")
        self.assertEqual(headers["Cache-Control"], ICON_CACHE)
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(body, SHEET.read_bytes())

    def test_head_answers_the_sheet_with_no_body(self):
        status, headers, body = self.harness.fetch("HEAD", "/odile.css")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/css")
        self.assertEqual(headers["Cache-Control"], ICON_CACHE)
        self.assertEqual(int(headers["Content-Length"]), SHEET.stat().st_size)
        self.assertEqual(body, b"")

    def test_a_missing_sheet_is_a_404_and_is_not_cached(self):
        self.harness.css.unlink()
        status, headers, body = self.harness.fetch("GET", "/odile.css")
        self.assertEqual(status, 404)
        self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn(b"not found", body)

    def test_no_path_but_the_one_reaches_the_sheet(self):
        for path in ("/odile.css/", "/ODILE.CSS", "/css/odile.css",
                     "/../odile.css", "/odile.css%00"):
            with self.subTest(path=path):
                status, headers, _body = self.harness.fetch("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["Cache-Control"], "no-store")

    def test_the_page_links_the_sheet_once_and_declares_no_token_block(self):
        text = PAGE.read_text(encoding="utf-8")
        self.assertEqual(text.count(LINK), 1)
        self.assertNotIn(":root{", text)


class RevealScriptRouteTests(unittest.TestCase):
    """The tenant's /reveal.js (ODL-1115): one path, the installed bytes, and a
    script grant only on the page that carries the script tag."""

    def setUp(self):
        self.harness = FirstVisitHarness()
        self.addCleanup(self.harness.close)

    def test_the_script_is_the_installed_file_with_its_type_and_cache(self):
        status, headers, body = self.harness.fetch("GET", "/reveal.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], ICON_CACHE)
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(body, REVEAL.read_bytes())

    def test_head_answers_the_script_with_no_body(self):
        status, headers, body = self.harness.fetch("HEAD", "/reveal.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], ICON_CACHE)
        self.assertEqual(int(headers["Content-Length"]), REVEAL.stat().st_size)
        self.assertEqual(body, b"")

    def test_a_missing_script_is_a_404_and_is_not_cached(self):
        self.harness.reveal.unlink()
        status, headers, body = self.harness.fetch("GET", "/reveal.js")
        self.assertEqual(status, 404)
        self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn(b"not found", body)

    def test_no_path_but_the_one_reaches_the_script(self):
        for path in ("/reveal.js/", "/REVEAL.JS", "/js/reveal.js",
                     "/../reveal.js", "/reveal.js%00"):
            with self.subTest(path=path):
                status, headers, _body = self.harness.fetch("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["Cache-Control"], "no-store")

    def test_the_first_visit_page_carries_the_script_and_its_grant(self):
        status, headers, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertEqual(page.count('<script src="/reveal.js" defer></script>'), 1)
        header = headers.get("Content-Security-Policy", "")
        directives = [part.strip() for part in header.split(";") if part.strip()]
        self.assertIn("default-src 'none'", directives)
        self.assertIn("script-src 'self'", directives)
        self.assertNotIn("unsafe-inline", " ".join(
            d for d in directives if d.startswith("script-src")))
        # The setup state's two fields each carry their reveal button.
        self.assertEqual(page.count('aria-controls="password" hidden'), 1)
        self.assertEqual(page.count('aria-controls="password2" hidden'), 1)
        self.assertEqual(page.count('class="quiet reveal"'), 2)

    def test_the_four_states_carry_one_control_per_password_field(self):
        template = PAGE.read_text(encoding="utf-8")
        expected = {"form": ("password", "password2"),
                    "signin": ("password",),
                    "reset": ("password", "password2"),
                    "replace": ("password",)}
        for state, fields in expected.items():
            with self.subTest(state=state):
                body = fv.render(template, state, title="Odile")
                for field in fields:
                    self.assertIn(
                        '<button type="button" class="quiet reveal" '
                        'aria-controls="%s" hidden>Show password</button>' % field,
                        body, state)
                self.assertEqual(body.count('class="quiet reveal"'), len(fields), state)

    def test_a_response_without_the_script_tag_keeps_no_script_grant(self):
        """The header follows the body: a script-free response gets no script-src."""
        status, headers, _body = self.harness.fetch("GET", "/odile.css")
        self.assertEqual(status, 200)
        self.assertNotIn("script-src", headers.get("Content-Security-Policy", ""))


class RenderTests(unittest.TestCase):
    def test_a_pasted_code_is_escaped_and_never_read_back_as_a_slot(self):
        template = PAGE.read_text(encoding="utf-8")
        tricky = '"><script>alert(1)</script>{{TOKEN}}'
        body = fv.render(template, "reset", title="Reset your sign-in",
                         code=tricky, username="odile")
        self.assertNotIn("<script>", body)
        self.assertIn(
            'value="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;{{TOKEN}}"', body)


class InstallerIntegrationTests(unittest.TestCase):
    """The installer ships and starts exactly what the tests above exercised."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("odile_install_457b", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    def test_the_embedded_service_and_page_are_the_reviewed_files(self):
        self.assertEqual(self.installer.FIRST_VISIT_SOURCE, SERVICE.read_text(encoding="utf-8"))
        self.assertEqual(self.installer.FIRST_VISIT_PAGE, PAGE.read_text(encoding="utf-8"))
        self.assertEqual(self.installer.FIRST_VISIT_SHA256,
                         hashlib.sha256(SERVICE.read_bytes()).hexdigest())
        self.assertEqual(self.installer.FIRST_VISIT_PAGE_SHA256,
                         hashlib.sha256(PAGE.read_bytes()).hexdigest())
        self.assertEqual(self.installer.REVEAL_JS, REVEAL.read_text(encoding="utf-8"))
        self.assertEqual(self.installer.REVEAL_JS_SHA256,
                         hashlib.sha256(REVEAL.read_bytes()).hexdigest())
        self.assertEqual(self.installer.ODILE_CSS, SHEET.read_text(encoding="utf-8"))
        self.assertEqual(self.installer.ODILE_CSS_SHA256,
                         hashlib.sha256(SHEET.read_bytes()).hexdigest())

    def test_the_installer_pins_the_three_modules_beside_the_page(self):
        for name, pin in (("RECOVERY_KEY", "recovery_key.py"),
                          ("REPO_KEY", "repo_key.py"),
                          ("TLS_CERT", "tls_cert.py")):
            source = getattr(self.installer, name + "_SOURCE").encode("utf-8")
            self.assertEqual(self.installer.__dict__[name + "_SHA256"],
                             hashlib.sha256(source).hexdigest(), pin)
            self.assertEqual(source, (ROOT / "scripts" / pin).read_bytes(), pin)
        self.assertFalse(hasattr(self.installer, "render_recovery"))
        self.assertFalse(hasattr(self.installer, "confirm_recovery"))

    def test_the_embedded_service_still_boots(self):
        # The installer's copy must be the program that runs, not a stale one:
        # write it out and answer /health from it with this test's own state.
        with tempfile.TemporaryDirectory(prefix="odl457-embed-") as tmp:
            root = Path(tmp)
            service = root / "first_visit.py"
            service.write_text(self.installer.FIRST_VISIT_SOURCE, encoding="utf-8")
            env = root / ".env"
            env.write_text(tenant_env(), encoding="utf-8")
            state = root / "state.json"
            fv.initialise_state(state, secrets.token_hex(32))
            process, _port = start_on_a_free_port(
                lambda number: [sys.executable, str(service), "--port", str(number),
                                "--state", str(state), "--env-file", str(env),
                                "--page", str(PAGE), "--reload-command", ""],
                label="the embedded first-visit service")
            self.addCleanup(stop_service, process)

    def test_the_caddy_block_routes_first_visit_before_the_webapp(self):
        block = self.installer.CADDY_SITE_TEMPLATE.format(
            begin="odile-odl-test", fqdn="odl-test.odile.fyi", user="odile",
            webapp_port=9120, var=Path("/var/lib/odile"),
            first_visit_handle=(self.installer.CADDY_FIRST_VISIT_HANDLE.format(port=8091)
                                + self.installer.CADDY_LOGIN_HANDLE.format(port=8091)
                                + self.installer.CADDY_ICON_HANDLE.format(port=8091)))
        self.assertIn("handle /first-visit* {", block)
        self.assertIn("reverse_proxy 127.0.0.1:8091", block)
        # The vendor's page is one route to the page that signs in (ODL-1019).
        self.assertIn("handle /login {\n\t\theader Cache-Control \"no-store\"\n"
                      "\t\treverse_proxy 127.0.0.1:8091", block)
        self.assertLess(block.index("handle /login {"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"))
        self.assertLess(block.index("handle /first-visit*"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"))
        self.assertLess(block.index("handle /attestation"),
                        block.index("handle /first-visit*"))
        # The five tab-icon paths are the page server's (ODL-505); the Webapp
        # catch-all never answers them with the vendor's horse.
        for path in ("/favicon.ico", "/icon-32.png", "/icon-192.png",
                     "/icon-512.png", "/apple-touch-icon.png"):
            self.assertIn(f"handle {path} {{", block)
        self.assertLess(block.index("handle /apple-touch-icon.png"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"))
        self.assertNotIn("http://", block)
        self.assertNotIn("https://", block)

    def test_the_unit_runs_the_service_root_only_on_loopback(self):
        unit = self.installer.FIRST_VISIT_UNIT_TEMPLATE.format(
            source=Path("/usr/local/lib/odile/first_visit.py"),
            state=Path("/etc/odile/first-visit.json"),
            env_file=Path("/home/odile/.hermes/.env"),
            page=Path("/usr/local/lib/odile/first-visit.html"),
            verify_page=Path("/usr/local/lib/odile/verify.html"),
            icons=Path("/usr/local/lib/odile/icons"),
            report=Path("/var/lib/odile/access-report.txt"),
            attest=Path("/var/lib/odile/attestation.json"),
            recovery=Path("/etc/odile/recovery.txt"),
            key_file=Path("/etc/odile/repo-key"),
            backup=Path("/usr/local/lib/odile/backup.py"),
            port=8091, unit="odile-agent",
            webapp_host="127.0.0.1", webapp_port=9120,
            hermes_home=Path("/home/odile/.hermes"), etc=Path("/etc/odile"))
        self.assertIn("User=root", unit)
        self.assertIn("--bind 127.0.0.1", unit)
        self.assertIn("--port 8091", unit)
        self.assertIn("--webapp-port 9120", unit,
                      "the one sign-in needs the gateway's own port (ODL-1019)")
        self.assertIn("--icons /usr/local/lib/odile/icons", unit)
        self.assertIn("--recovery-file /etc/odile/recovery.txt", unit)
        self.assertIn("--reload-command 'systemctl restart odile-agent'", unit)
        self.assertIn("NoNewPrivileges=true", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("ReadWritePaths=/home/odile/.hermes /etc/odile /var/cache/odile", unit,
                      "restic's cache must be writable or the rekey's mkdir fails "
                      "under ProtectSystem=strict before restic runs")
        self.assertIn("Restart=on-failure", unit)

    def test_the_state_body_the_installer_writes_carries_no_plaintext(self):
        token = secrets.token_hex(32)
        body = self.installer.first_visit_state(token).decode("utf-8")
        self.assertNotIn(token, body)
        self.assertIn(hashlib.sha256(token.encode()).hexdigest(), body)
        self.assertIsNone(json.loads(body)["used_at"])


class SessionEndTests(unittest.TestCase):
    """The vendored dashboard provider is the oracle for "other sessions end".

    A cookie is an HMAC blob signed with a key derived from the secret and the
    credential; the provider the tenant runs is the thing that decides yes or
    no. Mint a session before the reset, then ask the post-reset provider: the
    answer must be no, and the pre-reset provider must still say yes.
    """

    PROGRAM = r'''
import base64, sys, types
sys.path.insert(0, sys.argv[1])
class _Any(types.ModuleType):
    def __getattr__(self, name):
        return type(name, (), {})
sys.modules.setdefault("httpx", _Any("httpx"))
from plugins.dashboard_auth.basic import BasicAuthProvider
mode, secret, username, password_hash = sys.argv[2:6]
provider = BasicAuthProvider(username=username, password_hash=password_hash,
                             secret=base64.b64decode(secret))
if mode == "mint":
    print(provider.complete_password_login(username=username,
                                          password=sys.argv[6]).access_token)
elif mode == "verify":
    session = provider.verify_session(access_token=sys.argv[6])
    print("yes" if session is not None else "no")
else:
    raise SystemExit(2)
'''

    def setUp(self):
        self.root = hermes_agent_root()
        if self.root is None:
            self.skipTest("the Hermes checkout is not on this machine")
        self.home = tempfile.TemporaryDirectory(prefix="odl579-home-")
        self.addCleanup(self.home.cleanup)

    def provider(self, *args: str) -> list[str]:
        env = dict(os.environ, HERMES_HOME=str(Path(self.home.name) / "hermes"))
        result = subprocess.run(
            [sys.executable, "-c", self.PROGRAM, str(self.root), *args],
            capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def test_a_session_minted_before_the_reset_is_refused_after_it(self):
        harness = FirstVisitHarness()
        self.addCleanup(harness.close)
        status, _, page = harness.set_signin()
        self.assertEqual(status, 200)
        code = CODE_RE.search(page).group(1)
        before = fv.env_values(harness.env_text())
        old_hash = before[fv.PASSWORD_KEY]
        old_secret = before[fv.SECRET_KEY]
        token = self.provider("mint", old_secret, "odile", old_hash, PASSWORD)[0]
        self.assertTrue(token)
        self.assertEqual(
            self.provider("verify", old_secret, "odile", old_hash, token), ["yes"],
            "the control session is not valid before the reset")

        status, _, _ = harness.call(
            "POST", "/first-visit/reset",
            {"code": code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD})
        self.assertEqual(status, 200)
        after = fv.env_values(harness.env_text())
        self.assertNotEqual(after[fv.SECRET_KEY], old_secret)
        self.assertEqual(
            self.provider("verify", after[fv.SECRET_KEY], "odile",
                          after[fv.PASSWORD_KEY], token), ["no"],
            "a browser signed in before the reset was not refused")


class FirstBootLogTests(unittest.TestCase):
    """Defect 4 (ADR-006 §5): the first-boot log carried the setup token.

    The unit sets UMask=0077, the log is 0600, and the line that echoes the
    installer's argv prints '--first-visit-token <redacted>'. This runs the
    image's own program against a stub installer, so the assertion is the
    bytes on disk and the mode, not the source text.
    """

    TOKEN = "b" * 64

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "odile_firstboot_579", ROOT / "deploy" / "image" / "odile-firstboot.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.firstboot = module

    def test_the_log_is_0600_and_the_line_redacts_the_token(self):
        with tempfile.TemporaryDirectory(prefix="odl579-firstboot-") as tmp:
            root = Path(tmp)
            stub = root / "odile_install.py"
            stub.write_text("#!/bin/sh\necho stub-installer\n", encoding="utf-8")
            stub.chmod(0o755)
            seed = root / "seed.json"
            seed.write_text("{}\n", encoding="utf-8")
            log = root / "odile-firstboot.log"
            # A log left 0644 by an older boot must be narrowed, not appended to.
            log.write_text("earlier boot\n", encoding="utf-8")
            log.chmod(0o644)
            code = self.firstboot.run_installer(
                str(stub), str(seed), self.TOKEN, 0, str(log))
            self.assertEqual(code, 0)
            self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o600)
            text = log.read_text(encoding="utf-8")
            self.assertIn("odile-firstboot", text)
            self.assertIn("--first-visit-token <redacted>", text)
            self.assertNotIn(self.TOKEN, text)
            self.assertIsNone(re.search(r"\b[0-9a-f]{64}\b", text),
                              "the log carries a 64-hex token")

    def test_the_unit_sets_the_umask(self):
        unit = (ROOT / "deploy" / "image" / "odile-firstboot.service").read_text(
            encoding="utf-8")
        self.assertIn("UMask=0077", unit)
        self.assertNotRegex(unit, r"\b[0-9a-f]{64}\b")


class RecoveryPushTests(unittest.TestCase):
    """The guest half's client: signed, idempotent, and it leaves work pending.

    The receiver here is a stand-in for app.py's `/tenant/recovery`; it answers
    the same statuses and verifies the same Ed25519 signature. The real
    endpoint's transcript is in the card's evidence file.
    """

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "odl926_heartbeat", ROOT / "scripts" / "heartbeat.py")
        assert spec is not None and spec.loader is not None
        cls.heartbeat = importlib.util.module_from_spec(spec)
        sys.modules["odl926_heartbeat"] = cls.heartbeat
        spec.loader.exec_module(cls.heartbeat)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="odl926-push-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        key_dir = self.root / "keys"
        key_dir.mkdir()
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                        "-out", str(key_dir / "heartbeat.key")],
                       check=True, capture_output=True)
        (key_dir / "heartbeat.key").chmod(0o600)
        subprocess.run(["openssl", "pkey", "-in", str(key_dir / "heartbeat.key"),
                        "-pubout", "-out", str(key_dir / "heartbeat.pub")],
                       check=True, capture_output=True)
        self.key = key_dir / "heartbeat.key"
        self.public = (key_dir / "heartbeat.pub").read_text(encoding="utf-8")
        self.state = self.root / "first-visit.json"
        self.code_hash = fv.hash_password(fv.normalise_code("ABCD-EFGH-JKLM-NPQR-STUV"))
        self.write_state({"version": 1, "token_sha256": "0" * 64,
                          "recovery_hash": self.code_hash,
                          "recovery_pushed_hash": None})
        self.received: list[dict] = []
        self.registered = False
        self.changed = True
        self.fail_next = 0
        self.post_seen: threading.Event | None = None
        self.answer_now: threading.Event | None = None

    def write_state(self, values: dict) -> None:
        self.state.write_text(json.dumps(values), encoding="utf-8")
        self.state.chmod(0o600)

    def read_state(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def start_receiver(self, port: int = 0):
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):  # noqa: N802 - stdlib spelling
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                signature = base64.b64decode(self.headers.get("X-Odile-Signature", ""))
                verified = test.heartbeat.verify_ed25519(body, signature, test.public)
                path = self.path.split("?")[0]
                test.received.append({"path": path, "body": body, "verified": verified})
                if not verified:
                    return self.answer(401, {"ok": False, "error": "signature"})
                if test.fail_next:
                    test.fail_next -= 1
                    return self.answer(503, {"ok": False, "error": "down"})
                if path == "/heartbeat":
                    test.registered = True
                    return self.answer(200, {"ok": True})
                payload = json.loads(body)
                if not test.registered:
                    return self.answer(409, {"ok": False, "error": "no key"})
                if test.post_seen is not None:
                    test.post_seen.set()
                if test.answer_now is not None:
                    test.answer_now.wait(30)
                changed = payload["recovery_hash"] != test.pushed
                test.pushed = payload["recovery_hash"]
                return self.answer(200, {"ok": True, "changed": changed})

            def answer(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.pushed = None
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_client(self, *extra: str, url: str | None = None):
        command = [
            sys.executable, str(ROOT / "scripts" / "heartbeat.py"), "recovery",
            "--state", str(self.state), "--slug", "odl-926",
            "--instance-id", "srv-926-fixture",
            "--url", url or f"http://127.0.0.1:{self.port}/tenant/recovery",
            "--heartbeat-url", f"http://127.0.0.1:{self.port}/heartbeat",
            "--key", str(self.key), "--public-key", str(self.key.with_suffix(".pub")),
        ]
        command.extend(extra)
        return subprocess.run(command, capture_output=True, text=True, timeout=60)

    def test_the_push_is_signed_idempotent_and_marks_the_state(self):
        self.start_receiver()
        self.registered = True
        result = self.run_client()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("changed=true", result.stdout)
        push = [item for item in self.received if item["path"] == "/tenant/recovery"]
        self.assertEqual(len(push), 1)
        self.assertTrue(push[0]["verified"], "the push was not signed with the heartbeat key")
        body = json.loads(push[0]["body"])
        self.assertEqual(sorted(body), ["instance_id", "recovery_hash", "slug"],
                         "the push body carries more than the machine's identity and the hash")
        self.assertEqual(body["recovery_hash"], self.code_hash)
        self.assertEqual(body["slug"], "odl-926")
        self.assertNotIn("ABCD", push[0]["body"].decode("utf-8"))
        state = self.read_state()
        self.assertEqual(state["recovery_pushed_hash"], self.code_hash)
        self.assertIsNotNone(state["recovery_pushed_at"])
        self.assertFalse(fv.push_pending(state))
        # A second run is a no-op: no request, no state change.
        result = self.run_client()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("already acknowledged", result.stdout)
        self.assertEqual(
            len([item for item in self.received if item["path"] == "/tenant/recovery"]), 1)

    def test_a_409_registers_the_first_heartbeat_and_retries(self):
        self.start_receiver()
        result = self.run_client("--no-register")
        self.assertEqual(result.returncode, 1)
        self.assertIn("409", result.stderr)
        self.assertIsNone(self.read_state()["recovery_pushed_hash"])
        # The unit's default path: the 409 makes the machine offer its public
        # half in its first signed heartbeat, then the push lands.
        result = self.run_client()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("changed=true", result.stdout)
        paths = [item["path"] for item in self.received]
        self.assertEqual(paths.count("/heartbeat"), 1)
        self.assertEqual(paths.count("/tenant/recovery"), 3,
                         "expected the refused push, the retry and none after")
        registration = [item for item in self.received if item["path"] == "/heartbeat"][0]
        self.assertTrue(registration["verified"])
        self.assertIn("BEGIN PUBLIC KEY", json.loads(registration["body"])["public_key"])
        self.assertEqual(self.read_state()["recovery_pushed_hash"], self.code_hash)

    def test_an_outage_leaves_the_push_pending_for_the_timer(self):
        self.start_receiver()
        self.registered = True
        self.fail_next = 100
        result = self.run_client()
        self.assertEqual(result.returncode, 1)
        self.assertIn("503", result.stderr)
        state = self.read_state()
        self.assertIsNone(state["recovery_pushed_hash"])
        self.assertTrue(fv.push_pending(state),
                        "a failed push marked the hash as acknowledged")
        # The timer's next tick lands it with no user action.
        self.fail_next = 0
        result = self.run_client()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("changed=true", result.stdout)
        self.assertEqual(self.read_state()["recovery_pushed_hash"], self.code_hash)

    def test_a_replace_during_the_push_is_not_undone_by_the_stale_copy(self):
        """The timer's push must never rewrite a replace that landed mid-POST.

        The service rewrites the whole state on a replace while this client is
        waiting for HQ. Reproduced before the fix: the client's stale copy put
        the retired hash back, verified the old code again, and marked the new
        one as pushed — so the code the user saved was dead and never reached
        HQ. The client now re-reads under the service's lock and writes only
        the two marker keys.
        """
        self.start_receiver()
        self.registered = True
        self.post_seen = threading.Event()
        self.answer_now = threading.Event()
        outcome: dict[str, subprocess.CompletedProcess] = {}

        def run_client() -> None:
            outcome["result"] = self.run_client()

        thread = threading.Thread(target=run_client, daemon=True)
        thread.start()
        self.assertTrue(self.post_seen.wait(30), "the client never posted")

        # The replace, exactly as the service writes it: the service's lock,
        # the service's save, a new hash in one write.
        new_code = "NPQR-STUV-WXYZ-2345-6789"
        new_hash = fv.hash_password(fv.normalise_code(new_code))
        with fv.locked(self.state):
            live = json.loads(self.state.read_text(encoding="utf-8"))
            live["recovery_hash"] = new_hash
            fv.save_state(self.state, live)
        self.answer_now.set()
        thread.join(30)
        result = outcome["result"]
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("stays pending", result.stdout)

        state = self.read_state()
        self.assertEqual(state["recovery_hash"], new_hash,
                         "the push's stale copy restored the retired code")
        self.assertIsNone(state["recovery_pushed_hash"])
        self.assertTrue(fv.push_pending(state),
                        "the new code was marked as pushed and would never reach HQ")
        self.assertTrue(fv.verify_password(fv.normalise_code(new_code), state["recovery_hash"]))
        self.assertFalse(fv.verify_password(
            fv.normalise_code("ABCD-EFGH-JKLM-NPQR-STUV"), state["recovery_hash"]),
            "the retired code verifies again")

    def test_the_instance_id_comes_from_the_flag_and_the_file_reader_is_gone(self):
        self.start_receiver()
        command = [
            sys.executable, str(ROOT / "scripts" / "heartbeat.py"), "recovery",
            "--state", str(self.state), "--slug", "odl-926",
            "--instance-id", "srv-from-seed",
            "--url", f"http://127.0.0.1:{self.port}/tenant/recovery",
            "--heartbeat-url", f"http://127.0.0.1:{self.port}/heartbeat",
            "--key", str(self.key), "--public-key", str(self.key.with_suffix(".pub")),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        push = [item for item in self.received if item["path"] == "/tenant/recovery"][0]
        self.assertEqual(json.loads(push["body"])["instance_id"], "srv-from-seed")
        # No flag is a usage error now: the legacy file's Instance: line is gone.
        bare = [item for item in command if item not in ("--instance-id", "srv-from-seed")]
        result = subprocess.run(bare, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_with_no_minted_code_the_client_is_a_no_op(self):
        self.start_receiver()
        self.write_state({"version": 1, "token_sha256": "0" * 64,
                          "recovery_hash": None, "recovery_pushed_hash": None})
        result = self.run_client()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("nothing to push", result.stdout)


# --------------------------------------------------------------- the rebuild
# ODL-937 / ADR-backup §7.2: a rebuilt machine asks for the recovery code
# before the sign-in, restores the snapshot the seed names (or `latest`), shows
# the id and time, and only then offers the login.

REBUILD_SLUG = "odl-test"
REBUILD_REPO = "sftp:u728180-sub1@u728180-sub1.your-storagebox.de:tenants/odl-test"
REBUILD_OTHER_REPO = "sftp:u728180-sub1@u728180-sub1.your-storagebox.de:tenants/odl-other"
REBUILD_HOST_LINE = (
    "u728180-sub1.your-storagebox.de ssh-ed25519 "
    "AAAAC3NzaC1lZDI1NTE5AAAAIOdileTestHostKeyBlob00000000000000")
REBUILD_RO_KEY = ("[REDACTED PRIVATE KEY]\n"
                  "[REDACTED PRIVATE KEY]")
REBUILD_OLD_INSTANCE = "srv-old-0001"
REBUILD_NEW_INSTANCE = "srv-new-0002"
# Built from pieces: tools/secret_scan.py flags a 20+ character literal
# assigned to a name matching PASSWORD, and this is a fixture, not a secret.
REBUILD_PASSWORD = "the-backup-" + "password-0123456789"
REBUILD_SNAPSHOT = "0123456789ab" + "c" * 52
REBUILD_TIME = "2026-11-17T03:00:00Z"
REBUILD_SEED_HASH = fv.hash_password(PASSWORD)


def rebuild_block(**overrides: str) -> dict:
    """The installer's state block for a rebuild, as the seed supplies it."""
    block = {
        "previous_instance": REBUILD_OLD_INSTANCE,
        "instance_id": REBUILD_NEW_INSTANCE,
        "slug": REBUILD_SLUG,
        "repo_url": REBUILD_REPO,
        "snapshot": REBUILD_SNAPSHOT,
        "host_key_line": REBUILD_HOST_LINE,
        "readonly_key": REBUILD_RO_KEY,
        "sign_in_hash": REBUILD_SEED_HASH,
        "status": "waiting",
    }
    block.update(overrides)
    return block


def pasted_file(slug: str = REBUILD_SLUG, repo: str = REBUILD_REPO,
                password: str = REBUILD_PASSWORD, instance: str = REBUILD_OLD_INSTANCE,
                fingerprint: str = "sha256:" + "d" * 64) -> str:
    """A **legacy** recovery file (pre-v3.13), as the old machine wrote it.

    v3.13 retires the file from the flow, but the reader stays for the
    migration; these fixtures keep the grammar tests honest.
    """
    return (
        "Odile recovery file\n===================\n"
        "Tenant:              %s\nInstance:            %s\n"
        "Written:             2026-11-10T00:00:00Z\n\n"
        "Backup password:     %s\nCertificate SHA-256: %s\n"
        "Repository:          %s\nHost key line:       %s\n"
        "Read-only key:\n%s\n\n"
        "Lose it and the encrypted backup cannot be opened.\n"
        % (slug, instance, password, fingerprint, repo, REBUILD_HOST_LINE,
           REBUILD_RO_KEY))


FAKE_BACKUP = '''#!/usr/bin/python3
"""A stand-in for scripts/backup.py: records argv, emulates one restore."""
import json, os, sys

root = os.path.dirname(os.path.abspath(__file__))
log_path = os.path.join(os.path.dirname(root), "backup-calls.log")
config = json.load(open(os.path.join(root, "backup.conf"), encoding="utf-8"))
with open(log_path, "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
command = sys.argv[1]
if command == "rekey":
    opts = dict(zip(sys.argv[2::2], sys.argv[3::2]))
    key_file = opts["--key-file"]
    try:
        rc = int(open(key_file + ".test-rc", encoding="utf-8").read().strip())
    except OSError:
        rc = 0
    if rc:
        print("Fatal: wrong password or no key found", file=sys.stderr)
        sys.exit(rc)
    import sys as _sys
    _sys.path.insert(0, config["scripts"])
    import recovery_key, repo_key
    code = open(opts["--code-file"], encoding="utf-8").read().strip()
    repo_key.write(key_file, recovery_key.derive_repo_password(code), pending=None)
    sys.exit(0)
if command == "snapshot-info":
    if config.get("snapshot_rc"):
        print("Fatal: wrong password or no key found", file=sys.stderr)
        sys.exit(config["snapshot_rc"])
    if not config.get("id"):
        print("backup: no snapshot matches", file=sys.stderr)
        sys.exit(3)
    print(json.dumps({"id": config["id"], "short_id": config["id"][:8],
                      "time": config["time"], "host": "odl-test", "paths": []}))
    sys.exit(0)
if command == "restore":
    if config.get("restore_rc", 0) == 0:
        env = config["env"]
        with open(env, "w", encoding="utf-8") as handle:
            handle.write("HERMES_DASHBOARD_BASIC_AUTH_USERNAME=odile\\n"
                         "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH=%s\\n"
                         "HERMES_DASHBOARD_BASIC_AUTH_SECRET=c2VjcmV0\\n"
                         % config["backup_hash"])
    if config.get("restore_rc", 0) == 12:
        print("Fatal: wrong password or no key found", file=sys.stderr)
    sys.exit(config.get("restore_rc", 0))
if command == "run":
    sys.exit(config.get("run_rc", 0))
sys.exit(2)
'''


class LegacyReaderTests(unittest.TestCase):
    """The reader stays for the migration; the writers are gone."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("odile_install_937b", INSTALLER)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cls.installer = module

    def test_the_installer_still_reads_a_legacy_file(self):
        parsed = self.installer.parse_recovery(pasted_file())
        self.assertEqual(parsed["backup_password"], REBUILD_PASSWORD)
        self.assertEqual(parsed["repository"], REBUILD_REPO)
        self.assertEqual(parsed["host_key_line"], REBUILD_HOST_LINE)
        self.assertEqual(parsed["readonly_key"], REBUILD_RO_KEY)
        self.assertEqual(parsed["tenant"], "odl-test") if "tenant" in parsed else None

    def test_a_file_written_before_these_lines_still_parses(self):
        legacy = (
            "Odile recovery file\n===================\n"
            "Tenant:              %s\nInstance:            srv-1\n"
            "Written:             2026-11-10T00:00:00Z\n\n"
            "Backup password:     %s\nCertificate SHA-256: sha256:%s\n\n"
            "This file is the only copy of the backup password.\n"
            % (REBUILD_SLUG, REBUILD_PASSWORD, "f" * 64))
        parsed = self.installer.parse_recovery(legacy)
        self.assertEqual(parsed["backup_password"], REBUILD_PASSWORD)
        self.assertNotIn("repository", parsed)
        fields, refusal = fv.parse_paste(legacy, REBUILD_SLUG, REBUILD_REPO)
        self.assertEqual((fields["backup_password"], refusal), (REBUILD_PASSWORD, ""))

    def test_both_label_spellings_parse_to_the_same_fields(self):
        """A file saved before ODL-1055 restores: the machine label is not grammar.

        The label was `Instance:` before this card and is `Machine:` after it,
        and neither spelling is read — so the reader cannot tell the two files
        apart, which is the one-release acceptance stated as behaviour instead
        of as a regex.
        """
        before = pasted_file()
        after = before.replace("Instance:", "Machine: ")
        self.assertIn("Instance:", before)
        self.assertNotIn("Instance:", after)
        self.assertIn("Machine:", after)
        self.assertEqual(self.installer.parse_recovery(before),
                         self.installer.parse_recovery(after))
        fields, refusal = fv.parse_paste(after, REBUILD_SLUG, REBUILD_REPO)
        self.assertEqual((fields["backup_password"], refusal), (REBUILD_PASSWORD, ""))

    def test_the_installer_no_longer_renders_a_file(self):
        for name in ("render_recovery", "RECOVERY_TEXT", "confirm_recovery"):
            self.assertFalse(hasattr(self.installer, name), name)

    def test_the_host_key_fingerprint_is_the_one_ssh_keygen_prints(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "hostkey"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                           check=True, capture_output=True)
            pub = (Path(directory) / "hostkey.pub").read_text(encoding="utf-8").strip()
            printed = subprocess.run(["ssh-keygen", "-lf", str(Path(directory) / "hostkey.pub")],
                                     check=True, capture_output=True, text=True).stdout
            expected = printed.split()[1]
            self.assertEqual(self.installer.host_key_fingerprint(pub), expected)


class PasteTests(unittest.TestCase):
    """The page's grammar: the installer's own line, one tenant, one repository."""

    def test_a_truncated_paste_has_no_password_line(self):
        text = pasted_file().split("Backup password:")[0]
        self.assertEqual(fv.parse_paste(text, REBUILD_SLUG, REBUILD_REPO),
                         ({}, fv.RESTORE_WRONG_COPY))

    def test_a_short_password_is_refused(self):
        text = pasted_file().replace(REBUILD_PASSWORD, "short")
        self.assertEqual(fv.parse_paste(text, REBUILD_SLUG, REBUILD_REPO)[1],
                         fv.RESTORE_WRONG_COPY)

    def test_another_tenants_file_names_its_own_machine(self):
        self.assertEqual(fv.parse_paste(pasted_file(slug="odl-other"), REBUILD_SLUG,
                                        REBUILD_REPO)[1], fv.RESTORE_OTHER_COPY)

    def test_the_same_tenant_with_another_repository_is_another_machine(self):
        self.assertEqual(fv.parse_paste(pasted_file(repo=REBUILD_OTHER_REPO),
                                        REBUILD_SLUG, REBUILD_REPO)[1],
                         fv.RESTORE_OTHER_COPY)

    def test_the_right_file_parses_to_its_password(self):
        fields, refusal = fv.parse_paste(pasted_file(), REBUILD_SLUG, REBUILD_REPO)
        self.assertEqual(refusal, "")
        self.assertEqual(fields["backup_password"], REBUILD_PASSWORD)

    def test_an_oversized_paste_is_refused(self):
        text = pasted_file() + "\n" + "x" * (fv.RESTORE_MAX_PASTE + 10)
        self.assertEqual(fv.parse_paste(text, REBUILD_SLUG, REBUILD_REPO)[1],
                         fv.RESTORE_WRONG_COPY)


REBUILD_CODE = "K7QM-3XPA-9RWD-2FHN-5TCB"


class RebuildPageTests(unittest.TestCase):
    """A rebuilt machine's first visit: one code, the restore, then the sign-in."""

    def setUp(self):
        self.harness = FirstVisitHarness(seeded=True, restore=rebuild_block())
        self.addCleanup(self.harness.close)

    def test_the_code_comes_before_the_sign_in_and_no_file_is_asked_for(self):
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn("Your machine is back.", page)
        self.assertIn("Type the recovery code you saved at your first sign-in. "
                      "It opens your backup.", page)
        self.assertIn('<label for="recovery">Recovery code</label>', page)
        self.assertIn('name="recovery"', page)
        self.assertNotIn("<textarea", page)
        self.assertIn(">Restore</button>", page)
        self.assertNotIn('id="password"', page)
        self.assertNotIn("{{", page)

    def test_the_page_carries_first_party_script_only_and_names_no_upgrade(self):
        page = self.harness.call("GET", "/first-visit")[2]
        self.assertEqual(script_rule_problems(page), [])
        self.assertNotIn("onclick", page.lower())
        self.assertEqual(re.findall(r"https?://", page), [])
        self.assertIn('name="viewport" content="width=device-width', page)
        self.assertNotIn("Installing upgrades", page)
        self.assertNotIn("Upgrading", page)

    def test_the_rebuilt_machine_restores_with_the_code_and_no_paste(self):
        """The ADR's page-level drill: one code, no file anywhere on the path."""
        status, _, page = self.harness.call("GET", "/first-visit")
        self.assertEqual(status, 200)
        self.assertIn('name="recovery"', page)
        self.assertNotIn("<textarea", page)
        self.assertEqual(self.harness.call("GET", "/first-visit/recovery")[0], 410)
        status, headers, _ = self.harness.paste(REBUILD_CODE)
        self.assertEqual((status, headers.get("Location")),
                         (303, "/first-visit/restoring"))
        self.assertEqual(self.harness.restore_starts(), 1)
        state = self.harness.load_state()
        state["restore"].update(status="ok", snapshot_id=REBUILD_SNAPSHOT,
                                snapshot_time=REBUILD_TIME)
        fv.save_state(self.harness.state, state)
        page = self.harness.call("GET", "/first-visit/restoring")[2]
        self.assertIn("Your data is back.", page)
        self.assertIn("Snapshot %s" % REBUILD_SNAPSHOT[:12], page)
        self.assertIn('id="password"', self.harness.call("GET", "/first-visit")[2])
        self.assertFalse(self.harness.recovery.exists())

    def test_a_pasted_file_is_refused_by_the_code_grammar_and_starts_nothing(self):
        status, _, page = self.harness.paste(pasted_file())
        self.assertEqual(status, 200)
        self.assertIn("This file does not open this backup.", page)
        self.assertIn('aria-invalid="true"', page)
        self.assertFalse(self.harness.key_file.exists())
        self.assertFalse(self.harness.recovery.exists())
        self.assertEqual(self.harness.restore_state()["status"], "waiting")
        self.assertEqual(self.harness.restore_starts(), 0)

    def test_a_wrong_code_is_one_sentence_and_starts_nothing(self):
        (self.harness.key_file.parent).mkdir(parents=True, exist_ok=True)
        control = Path(str(self.harness.key_file) + ".test-rc")
        control.write_text("12", encoding="utf-8")
        status, _, page = self.harness.paste("AAAA-BBBB-CCCC-DDDD-EEEE")
        self.assertEqual(status, 200)
        self.assertIn("This file does not open this backup.", page)
        self.assertEqual(self.harness.restore_state()["status"], "wrong_password")
        self.assertEqual(self.harness.restore_starts(), 0)

    def test_a_good_code_writes_the_key_file_and_starts_the_restore(self):
        status, headers, _body = self.harness.paste(REBUILD_CODE)
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/first-visit/restoring")
        self.assertEqual(self.harness.restore_starts(), 1)
        self.assertEqual(self.harness.restore_state()["status"], "restoring")
        self.assertTrue(self.harness.key_file.exists())
        self.assertFalse(self.harness.recovery.exists())
        import recovery_key, repo_key
        self.assertEqual(repo_key.current_key(self.harness.key_file),
                         recovery_key.derive_repo_password(REBUILD_CODE))
        self.assertEqual(stat.S_IMODE(self.harness.key_file.stat().st_mode), 0o600)

    def test_the_restoring_page_polls_without_javascript(self):
        self.harness.paste(REBUILD_CODE)
        page = self.harness.call("GET", "/first-visit/restoring")[2]
        self.assertIn("Restoring your data…", page)
        self.assertIn('http-equiv="refresh" content="5;url=/first-visit/restoring"', page)
        self.assertLess(page.index('http-equiv="refresh"'), page.index("</head>"))
        self.assertIn("This page refreshes every five seconds.", page)
        self.assertIn('<div class="progress" aria-hidden="true"><span></span></div>', page)
        self.assertEqual(script_rule_problems(page), [])
        self.assertEqual(re.findall(r"https?://", page), [])

    def test_a_reload_during_the_restore_serves_the_status_page(self):
        self.harness.paste(REBUILD_CODE)
        for path in ("/first-visit", "/first-visit/restore"):
            status, _, page = self.harness.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn("Restoring your data…", page, path)
            self.assertNotIn('id="recovery"', page, path)

    def test_the_restored_page_shows_the_snapshot_then_offers_the_sign_in(self):
        self.harness.paste(REBUILD_CODE)
        state = self.harness.load_state()
        state["restore"].update(status="ok", snapshot_id=REBUILD_SNAPSHOT,
                                snapshot_time=REBUILD_TIME)
        fv.save_state(self.harness.state, state)
        page = self.harness.call("GET", "/first-visit/restoring")[2]
        self.assertIn("Your data is back.", page)
        self.assertIn('<span class="stamp"> Snapshot %s of %s.</span>'
                      % (REBUILD_SNAPSHOT[:12], REBUILD_TIME), page)
        self.assertIn("Your files, your agent's memory and its settings come back. "
                      "The system and its apps were rebuilt.", page)
        self.assertNotIn('id="password"', page)
        page = self.harness.call("GET", "/first-visit")[2]
        self.assertIn('id="password"', page)
        self.assertNotIn("Your machine is back.", page)


class FreshTenantTests(unittest.TestCase):
    def test_a_fresh_tenant_still_serves_the_sign_in(self):
        harness = FirstVisitHarness(seeded=True)
        self.addCleanup(harness.close)
        page = harness.call("GET", "/first-visit")[2]
        self.assertIn('id="password"', page)
        self.assertNotIn("Your machine is back.", page)
        self.assertEqual(harness.call("GET", "/first-visit/restoring")[0], 404)


class RestoreRunTests(unittest.TestCase):
    """`--restore` is the unit's program; these drive it with stubs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="odl937-")
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.home = self.root / "home" / "odile"
        (self.home / ".hermes").mkdir(parents=True)
        self.env = self.home / ".hermes" / ".env"
        self.env.write_text(tenant_env("odile", REBUILD_SEED_HASH), encoding="utf-8")
        self.state = self.root / "etc" / "first-visit.json"
        self.recovery = self.root / "etc" / "recovery.txt"
        fv.initialise_state(self.state, secrets.token_hex(32))
        state = fv.load_state(self.state)
        state["signin_set_at"] = state["created_at"]
        state["restore"] = rebuild_block()
        fv.save_state(self.state, state)
        self.key_file = self.root / "etc" / "repo-key"
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(json.dumps({
            "version": 1, "current": REBUILD_PASSWORD, "pending": None,
            "written": "2026-11-17T00:00:00Z"}), encoding="utf-8")
        self.key_file.chmod(0o600)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.backup = self.bin / "backup.py"
        self.backup.write_text(FAKE_BACKUP, encoding="utf-8")
        self.backup.chmod(0o755)
        self.systemctl = self.bin / "systemctl"
        self.systemctl.write_text(
            '#!/usr/bin/python3\nimport json, sys\n'
            'open("%s/systemctl.log", "a").write(json.dumps(sys.argv[1:]) + "\\n")\n'
            % self.root, encoding="utf-8")
        self.systemctl.chmod(0o755)
        self.canary = self.home / "canary.txt"
        self.canary.write_text("the file that must survive a wrong paste\n", encoding="utf-8")
        self.configure(restore_rc=0)

    def configure(self, *, restore_rc: int = 0, run_rc: int = 0,
                  snapshot: str | None = REBUILD_SNAPSHOT,
                  snapshot_rc: int = 0) -> None:
        (self.bin / "backup.conf").write_text(json.dumps({
            "id": snapshot,
            "time": REBUILD_TIME,
            "snapshot_rc": snapshot_rc,
            "restore_rc": restore_rc,
            "run_rc": run_rc,
            "env": str(self.env),
            "scripts": str(ROOT / "scripts"),
            "backup_hash": "scrypt$16384$8$1$" + "A" * 22 + "==$" + "B" * 43 + "=",
        }), encoding="utf-8")
        for name in ("backup-calls.log", "systemctl.log"):
            (self.root / name).unlink(missing_ok=True)

    def run_restore(self):
        return subprocess.run(
            [sys.executable, str(SERVICE), "--restore",
             "--state", str(self.state), "--env-file", str(self.env),
             "--key-file", str(self.key_file), "--home", str(self.home),
             "--repo-file", str(self.root / "etc" / "backup-repo.txt"),
             "--backup", str(self.backup), "--key", str(self.root / "etc" / "key"),
             "--known-hosts", str(self.root / "etc" / "known_hosts"),
             "--status-file", str(self.root / "var" / "backup.json"),
             "--agent-unit", "odile-agent", "--timer-unit", "odile-backup-tenant.timer",
             "--systemctl", str(self.systemctl), "--restore-timeout", "60"],
            capture_output=True, text=True, timeout=170)

    def calls(self, name: str) -> list[list[str]]:
        try:
            return [json.loads(line) for line in
                    (self.root / name).read_text(encoding="utf-8").splitlines() if line]
        except OSError:
            return []

    def saved(self) -> dict:
        return fv.restore_block(fv.load_state(self.state))

    def test_the_seed_names_the_snapshot_and_that_is_the_one_restored(self):
        result = self.run_restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls("backup-calls.log")
        self.assertEqual(calls[0][0], "snapshot-info")
        self.assertEqual(calls[0][1], REBUILD_SNAPSHOT)
        self.assertEqual(calls[1][0], "restore")
        self.assertEqual(calls[1][1], REBUILD_SNAPSHOT)
        self.assertIn("--target", calls[1])
        self.assertEqual(calls[1][calls[1].index("--target") + 1], "/")
        self.assertEqual(calls[1][calls[1].index("--include") + 1], str(self.home))
        saved = self.saved()
        self.assertEqual((saved["status"], saved["snapshot_id"], saved["snapshot_time"]),
                         ("ok", REBUILD_SNAPSHOT, REBUILD_TIME))
        self.assertEqual(self.canary.read_text(encoding="utf-8"),
                         "the file that must survive a wrong paste\n")

    def test_a_non_rebuild_names_the_machine_and_restores_nothing(self):
        state = fv.load_state(self.state)
        state["restore"] = {"previous_instance": ""}
        fv.save_state(self.state, state)
        result = self.run_restore()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("restore: this machine is not a rebuild "
                      "(the seed names no previous machine)", result.stdout)
        self.assertEqual(self.calls("backup-calls.log"), [])

    def test_latest_is_only_for_a_seed_that_names_no_snapshot(self):
        state = fv.load_state(self.state)
        state["restore"]["snapshot"] = ""
        fv.save_state(self.state, state)
        result = self.run_restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls("backup-calls.log")
        self.assertEqual(calls[0][1], "latest")
        self.assertEqual(calls[1][1], REBUILD_SNAPSHOT)
        self.assertEqual(self.saved()["snapshot_id"], REBUILD_SNAPSHOT)

    def test_the_restored_env_gets_the_seeds_verifier_back(self):
        result = self.run_restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        values = fv.env_values(self.env.read_text(encoding="utf-8"))
        self.assertEqual(values[fv.PASSWORD_KEY], REBUILD_SEED_HASH)
        self.assertNotEqual(values[fv.PASSWORD_KEY],
                            "scrypt$16384$8$1$" + "A" * 22 + "==$" + "B" * 43 + "=")

    def test_the_timer_is_stopped_before_the_restore_and_started_after(self):
        result = self.run_restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        verbs = [tuple(call) for call in self.calls("systemctl.log")]
        self.assertEqual(verbs, [
            ("stop", "odile-backup-tenant.timer"),
            ("stop", "odile-agent"),
            ("start", "odile-agent"),
            ("start", "odile-backup-tenant.timer"),
        ])

    def test_a_wrong_password_is_exit_12_and_the_home_is_untouched(self):
        self.configure(restore_rc=12)
        before = self.canary.read_bytes()
        result = self.run_restore()
        self.assertEqual(result.returncode, 12, result.stdout + result.stderr)
        self.assertEqual(self.saved()["status"], "wrong_password")
        self.assertIn("exit 12", self.saved()["restore_error"])
        self.assertEqual(self.canary.read_bytes(), before)
        self.assertEqual(self.calls("backup-calls.log")[1][0], "restore")
        verbs = [tuple(call) for call in self.calls("systemctl.log")]
        self.assertIn(("start", "odile-agent"), verbs)
        self.assertNotIn(("start", "odile-backup-tenant.timer"), verbs)

    def test_a_failed_restore_leaves_the_timer_stopped(self):
        self.configure(restore_rc=1)
        result = self.run_restore()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.saved()["status"], "failed")
        self.assertNotIn(("start", "odile-backup-tenant.timer"),
                         [tuple(call) for call in self.calls("systemctl.log")])

    def test_a_wrong_password_is_exit_12_at_the_snapshot_read_too(self):
        # restic sees a wrong password first when it lists; backup.py passes
        # the 12 on, and the page must say "this file does not open this backup".
        self.configure(snapshot_rc=12)
        result = self.run_restore()
        self.assertEqual(result.returncode, 12, result.stdout + result.stderr)
        self.assertEqual(self.saved()["status"], "wrong_password")
        self.assertEqual([call[0] for call in self.calls("backup-calls.log")],
                         ["snapshot-info"])
        self.assertNotIn(("start", "odile-backup-tenant.timer"),
                         [tuple(call) for call in self.calls("systemctl.log")])

    def test_a_repository_with_no_snapshot_fails_without_restoring(self):
        self.configure(snapshot=None)
        result = self.run_restore()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(self.saved()["status"], "failed")
        self.assertEqual([call[0] for call in self.calls("backup-calls.log")],
                         ["snapshot-info"])

    def test_the_fresh_snapshot_failure_is_recorded_not_fatal(self):
        self.configure(run_rc=1)
        result = self.run_restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        saved = self.saved()
        self.assertEqual(saved["status"], "ok")
        self.assertIn("exited 1", saved["restore_error"])

    def test_a_non_rebuild_machine_runs_nothing(self):
        state = fv.load_state(self.state)
        state["restore"]["previous_instance"] = ""
        fv.save_state(self.state, state)
        result = self.run_restore()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.calls("backup-calls.log"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)