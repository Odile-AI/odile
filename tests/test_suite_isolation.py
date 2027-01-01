#!/usr/bin/python3
"""The suite never reads the host's live recycle lock (ODL-1126).

On 2026-12-31 a bench recycle held `/var/lib/odile/recycle.lock` and redded
main twice in one day: `test_register.WorkerTests` (`t_5320825b`) and
`test_disk_care.ReleaseRetentionTest` (`t_d351c864`). Each fixture was patched
one at a time; the module defaults (`pool.LOCK_PATH`,
`RECYCLE_LOCK_PATH=-/var/lib/odile/recycle.lock`) still named the live path
for every test that did not patch them.

This module is the one guard:

* importing it installs a per-run temporary path as both defaults, before any
  test in the process runs (`pool.LOCK_PATH` and `RECYCLE_LOCK_PATH`), and
  wraps `odilectl.pool` so a test that assigns the live path back gets a loud
  `AssertionError` naming it;
* `LiveLockGuardTests` scans every `tests/test*.py` module's AST and fails
  naming the test that sets either path to the host lock (including
  `mock.patch.object`, `setattr`, env dicts and `RECYCLE_LOCK_PATH=<live>`);
* the same scan fails naming any test module that imports a lock-driving
  `odilectl` module (`cli`, `provision`, `claim`, `recycle`, `pool`) or runs
  `hermes-disk-care.sh` without importing this guard — so a new module cannot
  reach the host default just by importing `odilectl.cli` (the `test_keys`
  regression the first pass missed);
* `SuiteDefaultsTests` proves the defaults are a fresh temp path per run and
  are in place at import time in every module that drives either lock.

A test that needs a specific lock still patches its own temp path, as before.
"""

from __future__ import annotations

import ast
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from odilectl import pool  # noqa: E402

LIVE_LOCK_PATH = Path("/var/lib/odile/recycle.lock")
LIVE_LOCK_TEXT = os.path.normpath(str(LIVE_LOCK_PATH))


def _new_temp_lock_path() -> Path:
    """A fresh temporary directory this process removes on exit."""
    import atexit
    import shutil

    directory = Path(tempfile.mkdtemp(prefix="odile-suite-lock-"))
    atexit.register(shutil.rmtree, directory, True)
    return directory / "recycle.lock"


ISOLATED_LOCK_PATH = _new_temp_lock_path()


def _normpath(value: object) -> str | None:
    try:
        text = os.fspath(value)
    except TypeError:
        return None
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return os.path.normpath(text)


def _is_live_path(value: object) -> bool:
    return _normpath(value) == LIVE_LOCK_TEXT


def _current_test_id() -> str:
    frame = sys._getframe(1)
    while frame is not None:
        owner = frame.f_locals.get("self")
        if isinstance(owner, unittest.TestCase):
            return owner.id()
        frame = frame.f_back
    return "<module-level>"


class _GuardedPoolModule(types.ModuleType):
    """Refuses assigning the host recycle lock back to `pool.LOCK_PATH`."""

    def __setattr__(self, name: str, value: object) -> None:
        if name == "LOCK_PATH" and _is_live_path(value):
            raise AssertionError(
                f"{_current_test_id()} sets pool.LOCK_PATH back to the host "
                f"recycle lock {LIVE_LOCK_PATH}; point it at a temp path instead"
            )
        super().__setattr__(name, value)


def isolate_locks() -> Path:
    """Point both lock defaults at this process's per-run temporary path."""
    os.environ["RECYCLE_LOCK_PATH"] = str(ISOLATED_LOCK_PATH)
    pool.LOCK_PATH = ISOLATED_LOCK_PATH
    if not isinstance(pool, _GuardedPoolModule):
        pool.__class__ = _GuardedPoolModule
    return ISOLATED_LOCK_PATH


isolate_locks()

_LIVE_NAMES = frozenset({"LIVE_LOCK_PATH", "LIVE_LOCK_PATH_STR", "LIVE_LOCK_TEXT"})


def _literal_text(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _literal_text(node.left)
        right = _literal_text(node.right)
        if left is not None and right is not None:
            return left + right
        return None
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                return None
        return "".join(parts)
    return None


def _dotted(node: ast.AST | None) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif isinstance(node, ast.Call):
        parts.append(_dotted(node.func))
    return ".".join(reversed(parts))


def _is_live_value(node: ast.AST | None) -> bool:
    if node is None:
        return False
    text = _literal_text(node)
    if text is not None:
        return os.path.normpath(text) == LIVE_LOCK_TEXT
    if isinstance(node, ast.Name) and node.id in _LIVE_NAMES:
        return True
    if isinstance(node, ast.Attribute) and node.attr in _LIVE_NAMES:
        return True
    if isinstance(node, ast.Call):
        function = _dotted(node.func).rsplit(".", 1)[-1]
        if function in {"Path", "PurePath", "PosixPath", "str", "fspath"}:
            if node.args:
                return _is_live_value(node.args[0])
            return any(keyword.arg is None and _is_live_value(keyword.value)
                       for keyword in node.keywords)
    return False


def _constant_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _scope(path: Path, node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    parts: list[str] = []
    current: ast.AST = node
    while current in parents:
        current = parents[current]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            parts.append(current.name)
    if parts:
        return f"{path.name}:{'.'.join(reversed(parts))}"
    return f"{path.name} (module level)"


def _patch_new(call: ast.Call, start: int) -> ast.AST | None:
    if len(call.args) > start:
        return call.args[start]
    for keyword in call.keywords:
        if keyword.arg == "new":
            return keyword.value
    return None


def _violations_in(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    found: dict[tuple[str, str, int], str] = {}

    def add(node: ast.AST, setting: str) -> None:
        scope_name = _scope(path, node, parents)
        found[(scope_name, setting, node.lineno)] = (
            f"{scope_name} (line {node.lineno}) sets {setting} "
            f"to the host recycle lock {LIVE_LOCK_TEXT}"
        )

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if value is None:
                continue
            for target in targets:
                if (isinstance(target, ast.Attribute) and target.attr == "LOCK_PATH"
                        and _is_live_value(value)):
                    add(node, "pool.LOCK_PATH")
                if (isinstance(target, ast.Attribute)
                        and target.attr == "RECYCLE_LOCK_PATH" and _is_live_value(value)):
                    add(node, "RECYCLE_LOCK_PATH")
                if (isinstance(target, ast.Subscript)
                        and _constant_str(target.slice) == "RECYCLE_LOCK_PATH"
                        and _is_live_value(value)):
                    add(node, "RECYCLE_LOCK_PATH")
                if (isinstance(target, ast.Name) and target.id == "RECYCLE_LOCK_PATH"
                        and _is_live_value(value)):
                    add(node, "RECYCLE_LOCK_PATH")
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (_constant_str(key) == "RECYCLE_LOCK_PATH"
                        and _is_live_value(value)):
                    add(node, "RECYCLE_LOCK_PATH")
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if (isinstance(target, ast.Subscript)
                        and _constant_str(target.slice) == "RECYCLE_LOCK_PATH"):
                    add(node, "RECYCLE_LOCK_PATH (removes the per-run override)")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "RECYCLE_LOCK_PATH" in node.value and "=" in node.value:
                for token in node.value.replace(";", " ").split():
                    if token.startswith("RECYCLE_LOCK_PATH="):
                        value = token.split("=", 1)[1].strip("'\"")
                        if os.path.normpath(value) == LIVE_LOCK_TEXT:
                            add(node, "RECYCLE_LOCK_PATH")
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name in {"mock.patch.object", "patch.object"}:
                attr = _constant_str(node.args[1]) if len(node.args) > 1 else None
                if attr is None:
                    attr = next((_constant_str(kw.value) for kw in node.keywords
                                 if kw.arg == "attribute"), None)
                new = _patch_new(node, 2)
                if attr == "LOCK_PATH" and _is_live_value(new):
                    add(node, "pool.LOCK_PATH")
                if attr == "RECYCLE_LOCK_PATH" and _is_live_value(new):
                    add(node, "RECYCLE_LOCK_PATH")
            elif name in {"mock.patch", "patch"}:
                target = _constant_str(node.args[0]) if node.args else None
                if target:
                    tail = target.rsplit(".", 1)[-1]
                    new = _patch_new(node, 1)
                    if tail == "LOCK_PATH" and _is_live_value(new):
                        add(node, "pool.LOCK_PATH")
                    if tail == "RECYCLE_LOCK_PATH" and _is_live_value(new):
                        add(node, "RECYCLE_LOCK_PATH")
            elif name == "setattr" and len(node.args) >= 3:
                attr = _constant_str(node.args[1])
                if attr == "LOCK_PATH" and _is_live_value(node.args[2]):
                    add(node, "pool.LOCK_PATH")
                if attr == "RECYCLE_LOCK_PATH" and _is_live_value(node.args[2]):
                    add(node, "RECYCLE_LOCK_PATH")
            elif name.endswith(".setdefault") and len(node.args) >= 2:
                if (_constant_str(node.args[0]) == "RECYCLE_LOCK_PATH"
                        and _is_live_value(node.args[1])):
                    add(node, "RECYCLE_LOCK_PATH")
            elif name.endswith(".pop") and node.args:
                if _constant_str(node.args[0]) == "RECYCLE_LOCK_PATH":
                    add(node, "RECYCLE_LOCK_PATH (removes the per-run override)")
            if name == "dict":
                for keyword in node.keywords:
                    if (keyword.arg == "RECYCLE_LOCK_PATH"
                            and _is_live_value(keyword.value)):
                        add(node, "RECYCLE_LOCK_PATH")

    return [found[key] for key in sorted(found)]


def live_lock_violations(tests_dir: Path) -> list[str]:
    """Test sources that set either recycle-lock path to the host path."""
    own = Path(__file__).name
    findings: list[str] = []
    for path in sorted(Path(tests_dir).glob("test*.py")):
        if path.name == own:
            continue
        findings.extend(_violations_in(path))
    return findings


LOCK_DRIVER_MODULES = frozenset({
    "odilectl.cli",
    "odilectl.provision",
    "odilectl.claim",
    "odilectl.recycle",
    "odilectl.pool",
})
LOCK_DRIVER_NAMES = frozenset({"cli", "provision", "claim", "recycle", "pool"})
DISK_CARE_SCRIPT = "hermes-disk-care.sh"
GUARD_NAME = "test_suite_isolation"


def _imports_guard(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name == GUARD_NAME
                   or alias.name.endswith("." + GUARD_NAME)
                   for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == GUARD_NAME or module.endswith("." + GUARD_NAME):
                return True
            if module == "tests" and any(alias.name == GUARD_NAME
                                         for alias in node.names):
                return True
    return False


def _lock_drivers(tree: ast.AST, source: str) -> list[str]:
    drivers: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in LOCK_DRIVER_MODULES:
                    drivers.add(alias.name)
                elif alias.name == "odilectl":
                    continue
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module in LOCK_DRIVER_MODULES:
                drivers.add(module)
            elif module == "odilectl":
                for alias in node.names:
                    if alias.name in LOCK_DRIVER_NAMES:
                        drivers.add("odilectl." + alias.name)
    if DISK_CARE_SCRIPT in source:
        drivers.add(DISK_CARE_SCRIPT)
    return sorted(drivers)


def unwired_lock_driver_violations(tests_dir: Path) -> list[str]:
    """Test modules that reach a recycle lock without importing the guard."""
    own = Path(__file__).name
    findings: list[str] = []
    for path in sorted(Path(tests_dir).glob("test*.py")):
        if path.name == own:
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        drivers = _lock_drivers(tree, source)
        if drivers and not _imports_guard(tree):
            findings.append(
                f"{path.name} reaches the recycle lock via "
                f"{', '.join(drivers)} but does not import {GUARD_NAME}; "
                f"import the guard at module load so the per-run temp default "
                f"is installed before its tests run"
            )
    return findings


class SuiteDefaultsTests(unittest.TestCase):
    """The per-run defaults are installed before any test runs."""

    def test_the_process_defaults_are_a_per_run_temp_path(self) -> None:
        self.assertEqual(pool.LOCK_PATH, ISOLATED_LOCK_PATH)
        self.assertNotEqual(pool.LOCK_PATH, LIVE_LOCK_PATH)
        self.assertEqual(os.environ.get("RECYCLE_LOCK_PATH"), str(ISOLATED_LOCK_PATH))
        self.assertNotEqual(os.environ.get("RECYCLE_LOCK_PATH"), str(LIVE_LOCK_PATH))

    def test_two_runs_get_two_different_temp_paths(self) -> None:
        code = (
            "import sys; sys.path.insert(0, 'tests');"
            "import test_suite_isolation as iso;"
            "print(iso.ISOLATED_LOCK_PATH)"
        )
        seen = []
        for _ in range(2):
            done = subprocess.run(
                ["/usr/bin/python3", "-E", "-B", "-c", code],
                cwd=str(ROOT), capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            seen.append(done.stdout.strip())
        self.assertNotEqual(seen[0], seen[1], "two runs shared one temp lock path")
        for path in seen:
            self.assertNotEqual(path, str(LIVE_LOCK_PATH))
            self.assertTrue(path.endswith("recycle.lock"), path)

    def test_each_locking_module_installs_the_defaults_before_its_tests_run(self) -> None:
        code = (
            "import json, os, sys\n"
            "from tests import {module}\n"
            "from odilectl import pool\n"
            "print(json.dumps({{'pool': str(pool.LOCK_PATH),"
            " 'disk_care': os.environ.get('RECYCLE_LOCK_PATH')}}))\n"
        )
        for module in ("test_pool", "test_register", "test_disk_care", "test_keys"):
            with self.subTest(module=module):
                env = dict(os.environ)
                env.pop("RECYCLE_LOCK_PATH", None)
                done = subprocess.run(
                    ["/usr/bin/python3", "-E", "-B", "-c", code.format(module=module)],
                    cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                values = json.loads(done.stdout.strip().splitlines()[-1])
                self.assertNotEqual(values["pool"], str(LIVE_LOCK_PATH), module)
                self.assertIsNotNone(values["disk_care"], module)
                self.assertNotEqual(values["disk_care"], str(LIVE_LOCK_PATH), module)
                self.assertEqual(values["pool"], values["disk_care"], module)


class LiveLockGuardTests(unittest.TestCase):
    """One check fails loudly, naming the test, when either path goes live."""

    def test_no_test_module_sets_either_lock_to_the_live_path(self) -> None:
        findings = live_lock_violations(ROOT / "tests")
        self.assertEqual(
            findings, [],
            "a test module points a recycle lock back at the host path:\n  "
            + "\n  ".join(findings),
        )

    def test_every_lock_driving_module_imports_the_guard(self) -> None:
        findings = unwired_lock_driver_violations(ROOT / "tests")
        self.assertEqual(
            findings, [],
            "a test module reaches the pool lock without the guard:\n  "
            + "\n  ".join(findings),
        )

    def test_the_guard_names_a_module_that_imports_cli_without_the_guard(self) -> None:
        source = (
            "import unittest\n"
            "from odilectl import cli\n"
            "class MutantTests(unittest.TestCase):\n"
            "    def test_runs_cli(self):\n"
            "        pass\n"
        )
        findings = self.scan_unwired(source)
        self.assertTrue(
            any("test_mutant.py" in found and "odilectl.cli" in found
                for found in findings),
            findings,
        )

    def test_the_guard_names_a_module_that_runs_the_disk_care_script_unwired(self) -> None:
        source = (
            "import subprocess\n"
            "SCRIPT = 'deploy/disk-care/hermes-disk-care.sh'\n"
            "class MutantTests:\n"
            "    def test_runs_the_sweeper(self):\n"
            "        subprocess.run([SCRIPT])\n"
        )
        findings = self.scan_unwired(source)
        self.assertTrue(
            any("test_mutant.py" in found
                and "hermes-disk-care.sh" in found
                for found in findings),
            findings,
        )

    def test_a_lock_driving_module_with_the_guard_is_accepted(self) -> None:
        source = (
            "from odilectl import cli\n"
            "try:\n"
            "    from tests import test_suite_isolation\n"
            "except ImportError:\n"
            "    import test_suite_isolation\n"
            "class GoodTests:\n"
            "    pass\n"
        )
        self.assertEqual(self.scan_unwired(source), [])

    def scan_unwired(self, source: str, name: str = "test_mutant.py") -> list[str]:
        directory = Path(tempfile.mkdtemp(prefix="odile-isolation-unwired-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(directory, ignore_errors=True))
        (directory / name).write_text(source, encoding="utf-8")
        return unwired_lock_driver_violations(directory)

    def scan(self, source: str, name: str = "test_mutant.py") -> list[str]:
        directory = Path(tempfile.mkdtemp(prefix="odile-isolation-scan-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(directory, ignore_errors=True))
        (directory / name).write_text(source, encoding="utf-8")
        return live_lock_violations(directory)

    def test_the_guard_names_a_test_that_patches_pool_lock_path_to_the_live_path(self) -> None:
        source = (
            "from pathlib import Path\n"
            "from unittest import mock\n"
            "from odilectl import pool\n"
            "class MutantTests:\n"
            "    def test_restores_the_live_pool_lock(self):\n"
            "        with mock.patch.object(pool, 'LOCK_PATH',\n"
            "                Path('/var/lib/odile/recycle.lock')):\n"
            "            pass\n"
        )
        findings = self.scan(source)
        self.assertTrue(findings, "the guard missed a live pool.LOCK_PATH patch")
        self.assertTrue(
            any("test_restores_the_live_pool_lock" in found for found in findings),
            findings,
        )

    def test_the_guard_names_a_test_that_assigns_the_live_pool_lock(self) -> None:
        source = (
            "import unittest\n"
            "from pathlib import Path\n"
            "from odilectl import pool\n"
            "class MutantTests(unittest.TestCase):\n"
            "    def test_assigns_the_live_lock(self):\n"
            "        pool.LOCK_PATH = Path('/var/lib/odile/recycle.lock')\n"
        )
        findings = self.scan(source)
        self.assertTrue(any("test_assigns_the_live_lock" in found for found in findings), findings)

    def test_the_guard_names_a_test_that_sets_the_disk_care_lock_to_the_live_path(self) -> None:
        source = (
            "import os\n"
            "import unittest\n"
            "class MutantTests(unittest.TestCase):\n"
            "    def test_env_live_lock(self):\n"
            "        os.environ['RECYCLE_LOCK_PATH'] = '/var/lib/odile/recycle.lock'\n"
            "    def test_dict_live_lock(self):\n"
            "        env = {'RECYCLE_LOCK_PATH': '/var/lib/odile/recycle.lock'}\n"
            "        return env\n"
        )
        findings = self.scan(source)
        self.assertTrue(any("test_env_live_lock" in found for found in findings), findings)
        self.assertTrue(any("test_dict_live_lock" in found for found in findings), findings)

    def test_the_guard_refuses_removing_the_disk_care_override(self) -> None:
        source = (
            "import os\n"
            "class MutantTests:\n"
            "    def test_drops_the_override(self):\n"
            "        os.environ.pop('RECYCLE_LOCK_PATH')\n"
        )
        findings = self.scan(source)
        self.assertTrue(any("test_drops_the_override" in found for found in findings), findings)

    def test_a_temp_fixture_and_a_docstring_mention_are_accepted(self) -> None:
        source = (
            '"""A docstring may name /var/lib/odile/recycle.lock."""\n'
            "import os\n"
            "from pathlib import Path\n"
            "from unittest import mock\n"
            "from odilectl import pool\n"
            "class GoodTests:\n"
            "    def test_uses_a_temp_lock(self):\n"
            "        with mock.patch.object(pool, 'LOCK_PATH', Path('tmp/recycle.lock')):\n"
            "            os.environ['RECYCLE_LOCK_PATH'] = 'tmp/recycle.lock'\n"
        )
        self.assertEqual(self.scan(source), [])

    def test_the_runtime_guard_refuses_the_live_pool_lock_and_names_the_test(self) -> None:
        original = pool.LOCK_PATH
        try:
            with self.assertRaises(AssertionError) as caught:
                pool.LOCK_PATH = LIVE_LOCK_PATH
            self.assertIn(self.id(), str(caught.exception))
            self.assertIn(str(LIVE_LOCK_PATH), str(caught.exception))
            self.assertEqual(pool.LOCK_PATH, original)
        finally:
            if pool.LOCK_PATH != original:
                pool.LOCK_PATH = original


if __name__ == "__main__":
    unittest.main()
