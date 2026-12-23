#!/usr/bin/python3
"""The fresh-install dependency inventory (builder track B4).

Source: npm, "kik, left-pad, and npm" —
https://blog.npmjs.org/post/141577284765/kik-left-pad-and-npm — a dependency
can vanish from the registry it was pinned to; an exact version is a name, not
a copy.

These tests pin the inventory a fresh Odile install depends on: the
standard-library-only runtime, the exact `name=version` OS pins from one dated
Debian snapshot, the one third-party program (Hermes `install.sh`) pinned by
SHA-256, and the Hermes fork commit. A floating package or an unpinned import
cannot enter the shipped runtime or the installer's package step without a
deliberate edit here. They are offline on purpose; availability of each remote
artifact is measured in
docs/ops/evidence/2026-12-23-builder/dependency_probe.txt.

    /usr/bin/python3 -m unittest tests.test_runtime_dependencies -v
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
INSTALLER_PATH = ROOT / "installer" / "odile_install.py"

#: Files and directories that run on HQ or on a tenant, from the tracked tree.
#: `tools/` is excluded: its icon helper is a build-time developer tool using
#: Pillow, not part of the service or the fresh install.
RUNTIME_PATHS = (
    "app.py",
    "attest.py",
    "manage.py",
    "status/status.py",
    "odile-verify",
    "verify/verify.py",
)
RUNTIME_DIRS = ("installer", "odilectl", "scripts", "seed", "status", "support", "update")


def load_installer():
    """The installer is a program, not a package: register it before exec so
    the frozen dataclasses resolve their annotations (as test_audit does)."""
    spec = importlib.util.spec_from_file_location("odile_runtime_installer", INSTALLER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["odile_runtime_installer"] = module
    spec.loader.exec_module(module)
    return module


INSTALLER = load_installer()


class InstallerPinTests(unittest.TestCase):
    """Every remote artifact on the fresh-install path carries a pin."""

    def test_the_one_third_party_program_is_pinned_by_sha256(self):
        self.assertEqual(INSTALLER.INSTALLER_URL,
                         "https://hermes-agent.nousresearch.com/install.sh")
        self.assertRegex(INSTALLER.HERMES_INSTALL_SHA256, r"^[0-9a-f]{64}$")
        # The commit and its fork branch travel as one pin: install.sh refuses
        # a commit that is not an ancestor of the branch it clones.
        self.assertEqual(INSTALLER.HERMES_REPO_URL,
                         "https://github.com/Odile-AI/hermes-agent.git")
        self.assertEqual(INSTALLER.HERMES_BRANCH, "odile/v1.0.6")
        self.assertRegex(INSTALLER.HERMES_COMMIT, r"^[0-9a-f]{40}$")

    def test_a_changed_install_script_is_refused_before_execution(self):
        script = b"#!/usr/bin/env bash\necho odile\n"
        digest = hashlib.sha256(script).hexdigest()
        with mock.patch.object(INSTALLER, "HERMES_INSTALL_SHA256", digest):
            self.assertEqual(INSTALLER.verify_install_script(script), digest)
            with self.assertRaises(SystemExit) as raised:
                INSTALLER.verify_install_script(script + b"\n")
        self.assertIn("does not match its pinned hash", str(raised.exception))

    def test_os_packages_are_exact_pins_from_one_dated_snapshot(self):
        self.assertEqual(INSTALLER.OS_SUITE, "trixie")
        self.assertRegex(INSTALLER.OS_SNAPSHOT, r"^\d{8}T\d{6}Z$")
        self.assertGreater(len(INSTALLER.OS_PACKAGE_PINS), 0)
        for name, version in INSTALLER.OS_PACKAGE_PINS.items():
            self.assertRegex(name, r"^[a-z0-9][a-z0-9+.-]*$")
            self.assertTrue(version, "%s has no version pin" % name)
            self.assertRegex(version, r"^\S+$", "%s has a floating or compound pin" % name)
            self.assertNotRegex(version, r"[*?<>|]", "%s is not an exact version" % name)
            self.assertRegex(version, r"\d", "%s has no version number" % name)
        # One source line, the dated snapshot; nothing reads the host's own
        # apt list or a second mirror.
        sources = INSTALLER.apt_sources()
        debs = [line for line in sources.splitlines()
                if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(
            debs,
            ["deb [check-valid-until=no] "
             "https://snapshot.debian.org/archive/debian/%s %s main"
             % (INSTALLER.OS_SNAPSHOT, INSTALLER.OS_SUITE)],
        )
        # The browser libraries are part of the required table, not optional.
        self.assertLessEqual(set(INSTALLER.BROWSER_LIBRARY_PINS),
                             set(INSTALLER.OS_PACKAGE_PINS))


class RuntimeImportTests(unittest.TestCase):
    """The shipped runtime imports the standard library and the repo only.

    A third-party import in app.py, odilectl, the installer or an embedded
    script is a dependency that a fresh HQ or tenant does not install; the
    left-pad failure mode is a dependency you did not know you had.
    """

    @staticmethod
    def runtime_files() -> list[Path]:
        paths = [ROOT / name for name in RUNTIME_PATHS]
        for directory in RUNTIME_DIRS:
            for path in (ROOT / directory).rglob("*.py"):
                if path.is_file() and "__pycache__" not in path.parts:
                    paths.append(path)
        return sorted(set(paths))

    @staticmethod
    def local_modules() -> set[str]:
        names = {path.stem for path in ROOT.glob("*.py")}
        for directory in RUNTIME_DIRS + ("tools", "deploy"):
            names.add(directory)
            for path in (ROOT / directory).glob("*.py"):
                names.add(path.stem)
            for path in (ROOT / directory).glob("*/__init__.py"):
                names.add(path.parent.name)
        return names

    def test_shipped_runtime_imports_only_the_standard_library_and_this_repo(self):
        stdlib = set(sys.stdlib_module_names)
        local = self.local_modules()
        offenders: dict[str, set[str]] = {}
        files = self.runtime_files()
        self.assertGreater(len(files), 20)
        for path in files:
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError as exc:
                self.fail("cannot parse %s: %s" % (path.relative_to(ROOT), exc))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif (isinstance(node, ast.ImportFrom) and node.level == 0
                      and node.module):
                    names = [node.module.split(".")[0]]
                for name in names:
                    if name in stdlib or name in local:
                        continue
                    if (path.parent / ("%s.py" % name)).exists() or (path.parent / name).is_dir():
                        continue
                    offenders.setdefault(name, set()).add(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, {},
                         "third-party imports on the shipped runtime: %r" % offenders)


if __name__ == "__main__":
    unittest.main()
