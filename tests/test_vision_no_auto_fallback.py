#!/usr/bin/python3
"""V1b — an explicit vision provider never walks the auto vision aggregator order.

ADR-013 §5 / §6.2 (card t_931413f9). At the pre-guard pin ``8c27bbbb31`` the
vision branch of ``agent/auxiliary_client.py::_resolve_call_client`` falls back to
``resolve_vision_provider_client(provider="auto", …)`` whenever the pinned
provider yields no client. With ``OPENROUTER_API_KEY`` set in the environment
and the ``near-e2ee`` plugin absent (no ``plugins/`` directory in a scratch
``HERMES_HOME``), that walk builds a plain ``openai.OpenAI`` client to
``https://openrouter.ai/api/v1/`` and ``call_llm(task="vision")`` sends the
image to the aggregator in clear.

These tests drive the real module from the pinned Hermes checkout in a
subprocess with a scratch ``HERMES_HOME`` carrying the ADR §6.1 keys, no
``plugins/`` directory and ``OPENROUTER_API_KEY`` set:

* an explicit unavailable provider raises ``AuxiliaryClientUnavailable``, builds
  no client and attempts no request (``_resolve_call_client`` and
  ``call_llm(task="vision")``);
* ``auxiliary.vision.provider: auto`` still walks and resolves OpenRouter;
* a configured ``auxiliary.vision.fallback_chain`` is honoured.

**Red at the pre-guard pin ``8c27bbbb…``** (the explicit cases return an
OpenRouter client or the wrong route label) and **green at the guarded pin**
``eb1bc390c3…`` on ``odile/v1.0.6`` (the t_931413f9 re-pin) and at the later
pin the installer's ``HERMES_COMMIT`` names now (``d654ed7cc6…``, ODL-1088).

``CHECKOUT`` follows ``tests/test_cron_resume_after_restart.py``: the
``HERMES_CHECKOUT`` environment variable, defaulting to the live checkout
``/root/.hermes/hermes-agent``. An explicit ``HERMES_CHECKOUT`` tree is used as
given (a detached worktree at the old or the new pin). With no override, the
test materialises the commit ``installer/odile_install.py::HERMES_COMMIT`` names
from that checkout's git object store, so the gate tests the tree the installer
pins even when the live checkout runs a newer release branch. It skips only when
the checkout is absent (a public clone); a checkout that is present but does not
carry the pin fails, not skips.

The Hermes runtime interpreter is found among ``HERMES_TEST_PYTHON`` /
``HERMES_PYTHON``, the ``installs/*/environments/*/venv`` interpreters under
``HERMES_HOME`` (or the checkout's parent) and the checkout's own ``.venv``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer" / "odile_install.py"
CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))

# ADR-013 §6.1: the tenant keys. The plugin is absent (the scratch HERMES_HOME
# has no plugins/ directory); OPENROUTER_API_KEY is set by the probe's env.
TENANT_CONFIG = """\
model:
  default: "deepseek-ai/DeepSeek-V4.1-Flash-1214"
  provider: "near-e2ee"
  base_url: "https://cloud-api.near.ai/v1"

agent:
  reasoning_effort: "high"

auxiliary:
  transient_retries: 0
  vision:
    provider: "{vision_provider}"
    model: "Qwen/Qwen3-VL-30B-A3B-Instruct"{vision_extra}
  compression:
    provider: "near-e2ee"
  approval:
    provider: "near-e2ee"
  review:
    provider: "near-e2ee"
  mcp:
    provider: "near-e2ee"
  title_generation:
    provider: "near-e2ee"
  memory_query_rewrite:
    provider: "near-e2ee"
  tts_audio_tags:
    provider: "near-e2ee"
  voice_chat:
    provider: "near-e2ee"
  triage_specifier:
    provider: "near-e2ee"
  kanban_decomposer:
    provider: "near-e2ee"
  profile_describer:
    provider: "near-e2ee"
  goal_judge:
    provider: "near-e2ee"
  group_router:
    provider: "near-e2ee"
  curator:
    provider: "near-e2ee"
  monitor:
    provider: "near-e2ee"
  background_review:
    provider: "near-e2ee"
  moa_reference:
    provider: "near-e2ee"
  moa_aggregator:
    provider: "near-e2ee"

plugins:
  auto_apply: false
  auto_update_check_hours: 0
  enabled: []
  disabled: []
"""

FALLBACK_CHAIN = """
    fallback_chain:
      - provider: openrouter
        model: "Qwen/Qwen3-VL-30B-A3B-Instruct\""""

# Run in the Hermes runtime interpreter, from the pinned tree. The OpenAI chat
# completions entry point is replaced with a recorder that raises, so a call
# that reaches the wire fails loudly instead of sending a real request.
PROBE = r'''
import json
import sys

tree = sys.argv[1]
mode = sys.argv[2]
sys.path.insert(0, tree)

import openai
from openai.resources.chat.completions import AsyncCompletions, Completions

requests_attempted = []


def _no_request(*args, **kwargs):
    requests_attempted.append(True)
    raise RuntimeError("odile-v1b: request attempted")


Completions.create = _no_request
AsyncCompletions.create = _no_request

import agent.auxiliary_client as aux

built = []
real_create = aux._create_openai_client


def _spy_create(**kwargs):
    built.append(str(kwargs.get("base_url", "")))
    return real_create(**kwargs)


aux._create_openai_client = _spy_create

result = {"mode": mode}
try:
    rp, rm, rbu, rk, ram = aux._resolve_task_provider_model("vision")
    result["resolved_provider"] = rp
    result["resolved_model"] = rm
    result["resolved_base_url"] = rbu
    if mode == "call_llm":
        aux.call_llm(task="vision", messages=[{"role": "user", "content": [
            {"type": "text", "text": "describe this image"}]}])
        result["raised"] = None
    else:
        route = aux._resolve_call_client(
            "vision", provider=None, model=None, base_url=None, api_key=None,
            resolved_provider=rp, resolved_model=rm, resolved_base_url=rbu,
            resolved_api_key=rk, resolved_api_mode=ram, main_runtime=None, async_mode=False)
        result["raised"] = None
        result["effective_provider"] = route.effective_provider
        result["route_resolved_provider"] = route.resolved_provider
        result["base_url"] = str(getattr(route.client, "base_url", ""))
        result["client_class"] = type(route.client).__name__
except BaseException as exc:  # the exception under test, or a refused request
    result["raised"] = type(exc).__name__
    result["message"] = str(exc)[:300]
result["built"] = built
result["requests"] = requests_attempted
print("ODL-PROBE " + json.dumps(result))
'''


def _clean_git_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def _git(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(CHECKOUT), *args],
        capture_output=True, text=True, timeout=timeout, env=_clean_git_env(),
    )


def have_checkout() -> bool:
    return (CHECKOUT / ".git").exists() and (CHECKOUT / "agent" / "auxiliary_client.py").is_file()


def pinned_commit() -> str:
    text = INSTALLER.read_text(encoding="utf-8")
    found = re.search(r'^HERMES_COMMIT = "([0-9a-f]{40})"', text, re.MULTILINE)
    if not found:
        raise AssertionError("installer/odile_install.py carries no HERMES_COMMIT")
    return found.group(1)


def _pinned_tree(pin: str) -> tuple[Path, Path | None]:
    """The tree to drive: an explicit HERMES_CHECKOUT as given, else the pin."""
    if os.environ.get("HERMES_CHECKOUT"):
        return CHECKOUT, None
    head = _git("rev-parse", "HEAD")
    if head.returncode == 0 and head.stdout.strip() == pin:
        return CHECKOUT, None
    present = _git("cat-file", "-e", pin + "^{commit}")
    if present.returncode != 0:
        raise AssertionError(
            f"the checkout {CHECKOUT} does not carry the pinned Hermes commit {pin}; "
            f"fetch it first (git -C {CHECKOUT} fetch odile odile/v1.0.6)")
    root = Path(tempfile.mkdtemp(prefix="odile-v1b-tree-"))
    added = _git("worktree", "add", "--detach", str(root / "tree"), pin)
    if added.returncode != 0:
        shutil.rmtree(root, ignore_errors=True)
        raise AssertionError(f"could not materialise {pin} from {CHECKOUT}: {added.stderr.strip()}")
    return root / "tree", root / "tree"


def _python_candidates(tree: Path) -> list[str]:
    names: list[str] = []
    for env_name in ("HERMES_TEST_PYTHON", "HERMES_PYTHON"):
        if os.environ.get(env_name):
            names.append(os.environ[env_name])
    hermes_roots = ([Path(os.environ["HERMES_HOME"])] if os.environ.get("HERMES_HOME") else [])
    hermes_roots += [CHECKOUT.parent, Path.home() / ".hermes"]
    seen: set[str] = set()
    for root in hermes_roots:
        for pattern in ("installs/*/environments/*/venv/bin/python3",
                        "installs/*/environments/*/venv/bin/python"):
            for path in sorted(root.glob(pattern)):
                name = str(path)
                if name not in seen:
                    seen.add(name)
                    names.append(name)
    for root in (tree, CHECKOUT):
        for rel in (".venv/bin/python3", ".venv/bin/python", "venv/bin/python3", "venv/bin/python"):
            name = str(root / rel)
            if name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _find_python(tree: Path) -> str:
    for candidate in _python_candidates(tree):
        if not os.path.isfile(candidate):
            continue
        try:
            probe = subprocess.run(
                [candidate, "-c", "import openai"],
                capture_output=True, text=True, timeout=60, cwd=str(tree), env=_clean_env(),
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if probe.returncode == 0:
            return candidate
    raise AssertionError(
        "no Hermes runtime interpreter with openai found for "
        f"{tree}; set HERMES_TEST_PYTHON to the checkout's venv python")


def _clean_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/root"),
        "LANG": "C.UTF-8",
        "TZ": "UTC",
    }


def _probe_env(scratch: Path, *, openrouter_key: bool) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(scratch),
        "HERMES_HOME": str(scratch / "hermes-home"),
        "TMPDIR": str(scratch / "tmp"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
        "PYTHONHASHSEED": "0",
        "HERMES_DISABLE_LAZY_INSTALLS": "1",
        # Any accidental egress goes to a closed loopback port, not the network.
        "HTTP_PROXY": "http://127.0.0.1:9",
        "HTTPS_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
        "NO_PROXY": "",
    }
    if openrouter_key:
        # Concatenated so a fixture value never trips the secret scan as a key.
        env["OPENROUTER_API_KEY"] = "sk-or-" + "fixture-not-a-key"
    return env


@unittest.skipUnless(have_checkout(), "needs the pinned Hermes checkout")
class VisionNoAutoFallbackTests(unittest.TestCase):
    """V1b: the guarded vision lane at the installer's pin."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pin = pinned_commit()
        cls.tree, cls.worktree = _pinned_tree(cls.pin)
        cls.python = _find_python(cls.tree)
        cls.tmp = Path(tempfile.mkdtemp(prefix="odile-v1b-"))
        cls.probe = cls.tmp / "probe.py"
        cls.probe.write_text(PROBE, encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.worktree is not None:
            _git("worktree", "remove", "--force", str(cls.worktree))
            _git("worktree", "prune")
            shutil.rmtree(cls.worktree.parent, ignore_errors=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _run_probe(self, mode: str, *, vision_provider: str = "near-e2ee",
                   vision_extra: str = "", openrouter_key: bool = True) -> dict:
        scratch = Path(tempfile.mkdtemp(dir=str(self.tmp)))
        hermes_home = scratch / "hermes-home"
        hermes_home.mkdir()
        (scratch / "tmp").mkdir()
        (hermes_home / "config.yaml").write_text(
            TENANT_CONFIG.format(vision_provider=vision_provider, vision_extra=vision_extra),
            encoding="utf-8")
        # The plugin is absent: no plugins/ directory in this scratch HERMES_HOME.
        self.assertFalse((hermes_home / "plugins").exists())
        result = subprocess.run(
            [self.python, str(self.probe), str(self.tree), mode],
            cwd=str(self.tree), capture_output=True, text=True, timeout=180,
            env=_probe_env(scratch, openrouter_key=openrouter_key),
        )
        lines = [line for line in result.stdout.splitlines() if line.startswith("ODL-PROBE ")]
        self.assertTrue(lines, f"probe printed no ODL-PROBE line\n{result.stdout}\n{result.stderr}")
        return json.loads(lines[-1][len("ODL-PROBE "):])

    def test_explicit_unavailable_vision_provider_raises_no_openrouter_client(self) -> None:
        result = self._run_probe("explicit")
        self.assertEqual(result.get("resolved_provider"), "near-e2ee")
        self.assertEqual(result.get("raised"), "AuxiliaryClientUnavailable", result)
        self.assertEqual(result.get("built"), [], "no vision client may be built")
        self.assertEqual(result.get("requests"), [], "no request may be attempted")

    def test_call_llm_task_vision_raises_before_any_request(self) -> None:
        result = self._run_probe("call_llm")
        self.assertEqual(result.get("resolved_provider"), "near-e2ee")
        self.assertEqual(result.get("raised"), "AuxiliaryClientUnavailable", result)
        self.assertEqual(result.get("built"), [], "no vision client may be built")
        self.assertEqual(result.get("requests"), [], "no request may be attempted")

    def test_auxiliary_vision_provider_auto_still_resolves(self) -> None:
        result = self._run_probe("explicit", vision_provider="auto")
        self.assertIsNone(result.get("raised"), result)
        self.assertEqual(result.get("effective_provider"), "openrouter", result)
        self.assertIn("openrouter.ai", result.get("base_url", ""))
        self.assertIn("https://openrouter.ai/api/v1", result.get("built", []))

    def test_configured_vision_fallback_chain_is_honoured(self) -> None:
        result = self._run_probe("explicit", vision_extra=FALLBACK_CHAIN)
        self.assertIsNone(result.get("raised"), result)
        self.assertEqual(result.get("effective_provider"),
                         "fallback_chain[0](openrouter)", result)
        self.assertIn("openrouter.ai", result.get("base_url", ""))
        self.assertIn("https://openrouter.ai/api/v1", result.get("built", []))


if __name__ == "__main__":
    unittest.main()
