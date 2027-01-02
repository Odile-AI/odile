#!/usr/bin/python3
"""Tests for the `near-e2ee` Hermes model-provider plugin (ADR-013 / ODL-1083).

The plugin speaks NEAR AI's E2EE v4 through `nearai-inference-sdk` and must
fail closed: no answer and no tool-call delta until `verify_response()` returns
`signature_kind == "provider_tee"`, only TEE-attested models on an exact
allowlist, no plaintext fallback.

These tests are hermetic: no real key, no network. `providers` is stubbed with
the subset of `ProviderProfile` the pin exposes, and `nearai_inference_sdk` is a
fake whose constructor/`create`/`verify_response` calls are recorded. A second
class runs against the live Hermes checkout when one is present (skipped in a
public clone).

    /usr/bin/python3 -E -m unittest tests.test_near_e2ee_plugin -v
"""

from __future__ import annotations

import asyncio
import dataclasses
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = ROOT / "plugins" / "model-providers" / "near-e2ee"
PLUGIN_INIT = PLUGIN_DIR / "__init__.py"
HERMES_CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT", "/root/.hermes/hermes-agent"))

SEED_MODELS_LITERAL = (
    "deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated",
    "deepseek-ai/DeepSeek-V4.1-Flash-1214",
    "deepseek-ai/DeepSeek-V4.1-Flash-1214-abliterated",
    "moonshotai/kimi-k3.1-pro",
    "moonshotai/kimi-k3.1-pro-abliterated",
    "Qwen/Qwen3.6-35B-A3B-FP8",
    "Qwen/Qwen3.8-27B",
    "Qwen/Qwen3.8-27B-abliterated",
    "Qwen/Qwen3-VL-30B-A3B-Instruct",
    "z-ai/glm-5.3-flash",
)
CATALOG_FIXTURE = ROOT / "tests" / "fixtures" / "near-model-list-2026-12-29.json"
BASE_URL_LITERAL = "https://cloud-api.near.ai/v1"
FAKE_KEY = "test-key-not-real"


# ── the stub `providers` package and the one plugin import ──────────────────


@dataclass
class _StubProviderProfile:
    """The pinned ProviderProfile surface the plugin may rely on.

    A plain dataclass: an unknown keyword argument is a TypeError, so a field
    the pin does not carry cannot slip through the stub.
    """

    name: str
    api_mode: str = "chat_completions"
    aliases: tuple = ()
    display_name: str = ""
    description: str = ""
    signup_url: str = ""
    hidden: bool = False
    env_vars: tuple = ()
    base_url: str = ""
    models_url: str = ""
    auth_type: str = "api_key"
    supports_streaming: object = None
    supports_health_check: bool = True
    supports_model_listing: bool = True
    fallback_models: tuple = ()
    model_aliases: dict = field(default_factory=dict)
    hostname: str = ""
    default_headers: dict = field(default_factory=dict)
    fixed_temperature: object = None
    default_max_tokens: object = None
    unsupported_response_formats: tuple = ()
    default_aux_model: str = ""
    model_capabilities: dict = field(default_factory=dict)
    strict_client: bool = False

    def create_client(self, **client_kwargs):
        return None

    def fetch_models(self, *, api_key=None, base_url=None, timeout=8.0):
        if not self.supports_model_listing:
            return None
        raise AssertionError("near-e2ee must not fetch a model listing over the network")

    def discover_models(self, **kwargs):
        return None

    def normalize_model_id(self, model, *, api_key=""):
        return None


@dataclass
class _StubProviderProfileWithFixedCatalog(_StubProviderProfile):
    """The pinned fork's ProviderProfile surface: it declares `fixed_catalog`.

    ODL-1105 adds the field on odile/v1.0.6. The plugin must pass
    `fixed_catalog=True` only when the installed base declares it, so this
    stub proves the declaring path while `_StubProviderProfile` proves the
    stock path.
    """

    fixed_catalog: bool = False


def _load_plugin_once(base_cls=None, module_name: str = "near_e2ee_plugin_under_test"):
    registrations: list = []
    base_mod = types.ModuleType("providers.base")
    base_mod.ProviderProfile = base_cls or _StubProviderProfile
    providers_pkg = types.ModuleType("providers")
    providers_pkg.__path__ = []
    providers_pkg.base = base_mod

    def register_provider(profile):
        registrations.append(profile)

    providers_pkg.register_provider = register_provider
    sys.modules["providers"] = providers_pkg
    sys.modules["providers.base"] = base_mod
    try:
        spec = importlib.util.spec_from_file_location(
            module_name,
            PLUGIN_INIT,
            submodule_search_locations=[str(PLUGIN_DIR)],
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop("providers.base", None)
        sys.modules.pop("providers", None)
    return module, registrations


PLUGIN, REGISTRATIONS = _load_plugin_once()


# ── fake SDK and OpenAI-shaped fixtures ──────────────────────────────────────


def ok_receipt(completion_id):
    return types.SimpleNamespace(id=completion_id, signature_kind="provider_tee")


class FakeAsyncStream:
    def __init__(self, harness, chunks):
        self.harness = harness
        self.chunks = list(chunks)
        self.index = 0
        self.closed = False
        self.aclose_called = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.harness.chunk_delay:
            await asyncio.sleep(self.harness.chunk_delay)
        if self.harness.stream_error_at is not None and self.index == self.harness.stream_error_at:
            raise self.harness.stream_error or RuntimeError("stream truncated")
        if self.index >= len(self.chunks):
            raise StopAsyncIteration
        chunk = self.chunks[self.index]
        self.index += 1
        return chunk

    async def aclose(self):
        self.closed = True
        self.aclose_called = True


class FakeSDK:
    """A stand-in `nearai_inference_sdk.InferenceClient` recording every call."""

    def __init__(
        self,
        *,
        completion=None,
        chunks=None,
        receipt="provider-tee",
        verify_error=None,
        create_error=None,
        stream_error_at=None,
        stream_error=None,
        verify_gate=None,
        verify_started=None,
        chunk_delay=0.0,
    ):
        self.constructed = []
        self.create_calls = []
        self.verify_calls = []
        self.closed = False
        self.completion = completion
        self.chunks = list(chunks or [])
        self.receipt = receipt
        self.verify_error = verify_error
        self.create_error = create_error
        self.stream_error_at = stream_error_at
        self.stream_error = stream_error
        self.verify_gate = verify_gate
        self.verify_started = verify_started or threading.Event()
        self.chunk_delay = chunk_delay
        self.streams = []
        self.module = types.ModuleType("nearai_inference_sdk")
        self.module.InferenceClient = self._make_client_class()

    def install(self):
        sys.modules["nearai_inference_sdk"] = self.module
        return self

    def _make_client_class(self):
        harness = self

        class InferenceClient:
            def __init__(self, **kwargs):
                harness.constructed.append(kwargs)
                self.chat = types.SimpleNamespace(
                    completions=types.SimpleNamespace(create=self._create)
                )

            async def _create(self, **kwargs):
                harness.create_calls.append(kwargs)
                if harness.create_error is not None:
                    raise harness.create_error
                if kwargs.get("stream"):
                    stream = FakeAsyncStream(harness, harness.chunks)
                    harness.streams.append(stream)
                    return stream
                return harness.completion

            async def verify_response(self, completion_id):
                harness.verify_calls.append(completion_id)
                if harness.verify_gate is not None:
                    harness.verify_started.set()
                    while not harness.verify_gate.is_set():
                        await asyncio.sleep(0.002)
                if harness.verify_error is not None:
                    raise harness.verify_error
                receipt = harness.receipt
                if receipt == "provider-tee":
                    return ok_receipt(completion_id)
                if callable(receipt):
                    return receipt(completion_id)
                return receipt

            async def aclose(self):
                harness.closed = True

        return InferenceClient


def make_completion(
    completion_id="chatcmpl-1",
    *,
    content="hello",
    reasoning=None,
    tool_calls=None,
    finish_reason="stop",
    usage=None,
):
    message = types.SimpleNamespace(
        role="assistant",
        content=content,
        reasoning_content=reasoning,
        tool_calls=tool_calls,
    )
    choice = types.SimpleNamespace(index=0, message=message, finish_reason=finish_reason)
    return types.SimpleNamespace(
        id=completion_id,
        object="chat.completion",
        created=1234,
        model="deepseek-ai/DeepSeek-V4.1-Flash-1214",
        choices=[choice],
        usage=usage
        or types.SimpleNamespace(prompt_tokens=3, completion_tokens=4, total_tokens=7),
    )


def make_chunk(
    completion_id="chatcmpl-1",
    *,
    content=None,
    reasoning=None,
    tool_calls=None,
    finish_reason=None,
    usage=None,
    with_choices=True,
):
    delta = types.SimpleNamespace(
        role=None, content=content, reasoning_content=reasoning, tool_calls=tool_calls
    )
    choices = (
        [types.SimpleNamespace(index=0, delta=delta, finish_reason=finish_reason)]
        if with_choices
        else []
    )
    return types.SimpleNamespace(
        id=completion_id,
        object="chat.completion.chunk",
        created=1234,
        model="deepseek-ai/DeepSeek-V4.1-Flash-1214",
        choices=choices,
        usage=usage,
    )


def tool_call_delta(index=0, *, call_id=None, name=None, arguments=None):
    function = types.SimpleNamespace(
        **({"name": name} if name is not None else {}),
        **({"arguments": arguments} if arguments is not None else {}),
    )
    return types.SimpleNamespace(
        index=index,
        id=call_id,
        type="function" if call_id else None,
        function=function,
    )


def sample_chunks(completion_id="chatcmpl-1"):
    return [
        make_chunk(completion_id, reasoning="thinking it through"),
        make_chunk(completion_id, content="hel"),
        make_chunk(completion_id, content="lo"),
        make_chunk(
            completion_id,
            tool_calls=[
                tool_call_delta(
                    index=0,
                    call_id="call_1",
                    name="terminal",
                    arguments='{"command":',
                )
            ],
        ),
        make_chunk(
            completion_id,
            tool_calls=[tool_call_delta(index=0, arguments='"printf e2ee-tool-ok"')],
        ),
        make_chunk(completion_id, finish_reason="tool_calls"),
        make_chunk(
            completion_id,
            with_choices=False,
            usage=types.SimpleNamespace(
                prompt_tokens=11, completion_tokens=7, total_tokens=18
            ),
        ),
    ]


class PluginTestCase(unittest.TestCase):
    def setUp(self):
        self._orig_version = PLUGIN._installed_sdk_version
        PLUGIN._installed_sdk_version = lambda: "0.6.0"
        self._saved_last_known_good = PLUGIN._LAST_KNOWN_GOOD
        PLUGIN._LAST_KNOWN_GOOD = ()
        self._saved_modules = {
            name: sys.modules.get(name) for name in ("nearai_inference_sdk",)
        }
        self._clients = []

    def tearDown(self):
        for client in self._clients:
            try:
                client.close()
            except Exception:
                pass
        PLUGIN._installed_sdk_version = self._orig_version
        PLUGIN._LAST_KNOWN_GOOD = self._saved_last_known_good
        for name, previous in self._saved_modules.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous

    def install_sdk(self, **kwargs):
        harness = FakeSDK(**kwargs)
        harness.install()
        return harness

    def make_client(self, **kwargs):
        params = {"api_key": FAKE_KEY}
        params.update(kwargs)
        client = PLUGIN.create_client(**params)
        self._clients.append(client)
        return client

    def non_stream(self, client, model=None, **kwargs):
        body = {
            "model": model or SEED_MODELS_LITERAL[0],
            "messages": [{"role": "user", "content": "say hello"}],
        }
        body.update(kwargs)
        return client.chat.completions.create(**body)


# ── registration and the provider profile ────────────────────────────────────


class RegistrationTests(unittest.TestCase):
    def test_import_registers_exactly_one_profile_named_near_e2ee(self):
        self.assertEqual(len(REGISTRATIONS), 1)
        profile = REGISTRATIONS[0]
        self.assertIs(profile, PLUGIN.PROFILE)
        self.assertIsInstance(profile, PLUGIN.ProviderProfile)
        self.assertEqual(profile.name, "near-e2ee")

    def test_profile_fields_match_the_adr(self):
        profile = PLUGIN.PROFILE
        self.assertEqual(profile.name, "near-e2ee")
        self.assertEqual(profile.aliases, ())
        self.assertEqual(profile.display_name, "NEAR AI (E2EE)")
        self.assertIn("E2EE", profile.description)
        self.assertIn("v4", profile.description)
        self.assertEqual(profile.api_mode, "chat_completions")
        self.assertEqual(profile.auth_type, "api_key")
        self.assertEqual(
            profile.env_vars,
            ("NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"),
        )
        self.assertEqual(profile.base_url, BASE_URL_LITERAL)
        self.assertIs(profile.strict_client, True)
        self.assertEqual(profile.fallback_models, SEED_MODELS_LITERAL)
        self.assertEqual(profile.model_aliases, {})
        self.assertIs(profile.supports_model_listing, True)
        self.assertEqual(profile.default_aux_model, "z-ai/glm-5.3-flash")
        self.assertIs(profile.hidden, False)

    def test_seed_models_are_the_eleven_measured_ids(self):
        self.assertEqual(PLUGIN.SEED_MODELS, SEED_MODELS_LITERAL)
        self.assertIs(PLUGIN.ALLOWLIST, PLUGIN.SEED_MODELS)
        self.assertEqual(len(PLUGIN.SEED_MODELS), 11)

    def test_discovery_cannot_add_a_model(self):
        profile = PLUGIN.PROFILE
        self.assertIsNone(profile.discover_models())
        # `fetch_models` reads the public catalog and returns None on failure so
        # Hermes falls back to `fallback_models`; it cannot add an alias.
        with mock.patch.object(PLUGIN, "_fetch_catalog_ids", return_value=None):
            self.assertIsNone(profile.fetch_models(api_key=FAKE_KEY))

    def test_no_aliasing_and_no_normalize_override(self):
        profile = PLUGIN.PROFILE
        self.assertEqual(profile.model_aliases, {})
        self.assertEqual(profile.aliases, ())
        # The profile inherits the pinned base hooks rather than capturing ids;
        # fetch_models is the catalog override the decision names.
        self.assertIs(
            type(profile).normalize_model_id,
            _StubProviderProfile.normalize_model_id,
        )
        self.assertIs(type(profile).discover_models, _StubProviderProfile.discover_models)
        self.assertIsNot(type(profile).fetch_models, _StubProviderProfile.fetch_models)

    def test_host_isolation_refuses_this_profile(self):
        # `_host_unsupported_reason` refuses a profile whose class overrides
        # create_client(); that override is required to own the E2EE transport.
        profile = PLUGIN.PROFILE
        self.assertIsNot(
            type(profile).create_client, _StubProviderProfile.create_client
        )

    def test_stock_hermes_without_fixed_catalog_still_loads_and_passes_no_flag(self):
        # The default stub mimics a stock/older Hermes: its ProviderProfile has
        # no `fixed_catalog` field, so passing the keyword would be a TypeError
        # at import. The plugin loaded (module-level PLUGIN) and must not carry
        # a fixed_catalog attribute on that base.
        self.assertEqual(len(REGISTRATIONS), 1)
        self.assertFalse(hasattr(PLUGIN.PROFILE, "fixed_catalog"))
        self.assertNotIn("fixed_catalog", {f.name for f in dataclasses.fields(_StubProviderProfile)})

    def test_fork_hermes_declaring_fixed_catalog_gets_the_flag_true(self):
        # On the odile/v1.0.6 fork the dataclass declares the field; the same
        # plugin bytes must pass fixed_catalog=True.
        module, registrations = _load_plugin_once(
            base_cls=_StubProviderProfileWithFixedCatalog,
            module_name="near_e2ee_plugin_fixed_catalog",
        )
        self.assertEqual(len(registrations), 1)
        self.assertIs(module.PROFILE.fixed_catalog, True)
        self.assertIs(module.PROFILE.fixed_catalog, registrations[0].fixed_catalog)
        self.assertEqual(module.PROFILE.fallback_models, SEED_MODELS_LITERAL)


# ── client creation, version gate, loop thread, transport flags ──────────────


class ClientCreationTests(PluginTestCase):
    def test_create_client_passes_the_required_constructor_to_the_sdk(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client(base_url=BASE_URL_LITERAL + "/", timeout=30)
        self.assertEqual(client._timeout, 30.0)
        result = self.non_stream(client)
        self.assertIs(result, harness.completion)
        self.assertEqual(len(harness.constructed), 1)
        kwargs = harness.constructed[0]
        self.assertEqual(kwargs.get("api_key"), FAKE_KEY)
        self.assertEqual(kwargs.get("base_url"), BASE_URL_LITERAL)
        self.assertIs(kwargs.get("e2ee"), True)
        self.assertEqual(kwargs.get("e2ee_version"), 4)
        self.assertEqual(kwargs.get("signing_algo"), "ed25519")
        self.assertEqual(kwargs.get("max_retries"), 0)
        self.assertNotIn("model_key_mode", kwargs)

    def test_accepts_absent_base_url_and_trailing_slash(self):
        harness = self.install_sdk(completion=make_completion())
        PLUGIN.create_client(api_key=FAKE_KEY)
        self.make_client(base_url=BASE_URL_LITERAL + "/")
        self.assertEqual(harness.constructed, [])

    def test_refuses_wrong_base_url_before_any_sdk_construction(self):
        harness = self.install_sdk(completion=make_completion())
        for bad in (
            "https://openrouter.ai/api/v1",
            "https://cloud-api.near.ai/v1/other",
            "",
        ):
            with self.assertRaises(ValueError) as raised:
                PLUGIN.create_client(api_key=FAKE_KEY, base_url=bad)
            self.assertIn(BASE_URL_LITERAL, str(raised.exception))
        self.assertEqual(harness.constructed, [])

    def test_refuses_empty_or_missing_api_key(self):
        harness = self.install_sdk(completion=make_completion())
        for bad in (None, "", "   ", 42):
            with self.assertRaises(ValueError):
                PLUGIN.create_client(api_key=bad)
        self.assertEqual(harness.constructed, [])

    def test_refuses_wrong_or_missing_sdk_version(self):
        harness = self.install_sdk(completion=make_completion())
        PLUGIN._installed_sdk_version = lambda: "0.4.9"
        with self.assertRaises(PLUGIN.NearE2eeError) as raised:
            PLUGIN.create_client(api_key=FAKE_KEY)
        self.assertIn("0.6.0", str(raised.exception))
        self.assertIn("0.4.9", str(raised.exception))

        def missing():
            raise importlib.metadata.PackageNotFoundError("nearai-inference-sdk")

        PLUGIN._installed_sdk_version = missing
        with self.assertRaises(PLUGIN.NearE2eeError) as raised:
            PLUGIN.create_client(api_key=FAKE_KEY)
        self.assertIn("nearai-inference-sdk", str(raised.exception))
        self.assertIn("0.6.0", str(raised.exception))
        self.assertEqual(harness.constructed, [])

    def test_the_real_version_probe_names_the_pinned_distribution(self):
        PLUGIN._installed_sdk_version = self._orig_version
        with mock.patch.object(
            PLUGIN.importlib.metadata, "version", return_value="0.6.0"
        ) as called:
            self.assertEqual(PLUGIN._installed_sdk_version(), "0.6.0")
        called.assert_called_once_with("nearai-inference-sdk")

    def test_the_gate_and_manifest_pin_sdk_version_0_6_0(self):
        self.assertEqual(PLUGIN.SDK_VERSION, "0.6.0")
        manifest = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
        self.assertIn("  - nearai-inference-sdk==0.6.0\n", manifest)
        # PQC opt-in (the `pq` extra / ml-dsa) is not enabled by this card.
        self.assertNotIn("pq", manifest)
        self.assertNotIn("ml-dsa", manifest)

    def test_refuses_invalid_timeout(self):
        self.install_sdk(completion=make_completion())
        for bad in (0, -1, "10", True):
            with self.assertRaises(ValueError):
                PLUGIN.create_client(api_key=FAKE_KEY, timeout=bad)

    def test_accepts_hermes_httpx_timeout_object(self):
        harness = self.install_sdk(completion=make_completion())
        timeout = types.SimpleNamespace(connect=30.0, read=600.0, write=1800.0, pool=30.0)
        client = self.make_client(timeout=timeout)
        self.assertEqual(client._timeout, 1800.0)
        self.assertIs(self.non_stream(client), harness.completion)
        # A timeout object with no positive phase is refused.
        with self.assertRaises(ValueError):
            PLUGIN.create_client(
                api_key=FAKE_KEY,
                timeout=types.SimpleNamespace(connect=None, read=None, write=None, pool=None),
            )

    def test_client_hides_the_key_and_kwargs(self):
        self.install_sdk(completion=make_completion())
        client = self.make_client()
        self.assertFalse(hasattr(client, "api_key"))
        self.assertEqual(client.base_url, BASE_URL_LITERAL)
        for text in (repr(client), str(client)):
            self.assertNotIn(FAKE_KEY, text)
            self.assertNotIn("timeout", text)
        view = PLUGIN.NearE2eeAsyncClient(client)
        self.assertFalse(hasattr(view, "api_key"))
        self.assertNotIn(FAKE_KEY, repr(view))

    def test_declares_the_hermes_transport_seam_flags(self):
        self.assertIs(PLUGIN.NearE2eeClient.HERMES_SKIP_TRANSPORT_WRAP, True)
        self.assertIs(
            PLUGIN.NearE2eeClient.HERMES_ASYNC_CLIENT, PLUGIN.NearE2eeAsyncClient
        )
        self.install_sdk(completion=make_completion())
        client = self.make_client()
        wrapped = PLUGIN.NearE2eeClient.HERMES_ASYNC_CLIENT(client)
        self.assertIsInstance(wrapped, PLUGIN.NearE2eeAsyncClient)

    def test_one_event_loop_thread_per_process_and_reuse_after_close(self):
        self.install_sdk(completion=make_completion())
        first = self.make_client()
        self.non_stream(first)
        loop_threads = [
            thread for thread in threading.enumerate() if thread.name == "near-e2ee"
        ]
        self.assertEqual(len(loop_threads), 1)
        first.close()
        second = self.make_client()
        self.non_stream(second)
        second.close()
        again = [
            thread for thread in threading.enumerate() if thread.name == "near-e2ee"
        ]
        # One thread for this plugin module, not one per sync client rebuild.
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0].ident, loop_threads[0].ident)

    def test_close_closes_the_sdk_and_later_calls_fail(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        self.non_stream(client)
        client.close()
        self.assertTrue(harness.closed)
        with self.assertRaises(PLUGIN.NearE2eeError):
            self.non_stream(client)

    def test_close_before_first_call_needs_no_sdk(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        client.close()
        client.close()
        self.assertEqual(harness.constructed, [])


# ── allowlist gate (A1/A2) ───────────────────────────────────────────────────


class AllowlistTests(PluginTestCase):
    """Seed + catalog-derived eligibility (ODL-1105, DECISION-near-e2ee-model-set)."""

    def _snapshot_payload(self):
        return json.loads(CATALOG_FIXTURE.read_text(encoding="utf-8"))

    def _fake_urlopen(self, payload):
        body = json.dumps(payload).encode("utf-8")

        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return body

        return mock.patch.object(
            PLUGIN.urllib.request, "urlopen", return_value=_Response()
        )

    def test_catalog_predicate_over_frozen_snapshot_yields_exactly_the_seed(self):
        ids = PLUGIN.eligible_catalog_ids(self._snapshot_payload())
        self.assertEqual(ids, SEED_MODELS_LITERAL)
        self.assertEqual(len(ids), 11)
        excluded = (
            "moonshotai/kimi-k3",
            "z-ai/glm-5.3",
            "black-forest-labs/FLUX.2-klein-4B",
            "openai/whisper-large-v3",
            "Qwen/Qwen3-Embedding-0.6B",
            "Qwen/Qwen3-Reranker-0.6B",
            "openai/privacy-filter",
        )
        for model in excluded:
            self.assertNotIn(model, ids)

    def test_fetch_models_returns_catalog_ids_and_none_on_failure(self):
        payload = self._snapshot_payload()
        with self._fake_urlopen(payload):
            self.assertEqual(PLUGIN.PROFILE.fetch_models(), list(SEED_MODELS_LITERAL))
        with mock.patch.object(
            PLUGIN.urllib.request, "urlopen", side_effect=OSError("catalog down")
        ):
            self.assertIsNone(PLUGIN.PROFILE.fetch_models())
        with self._fake_urlopen({"unexpected": True}):
            self.assertIsNone(PLUGIN.PROFILE.fetch_models())

    def test_non_seed_models_are_refused_before_any_sdk_call(self):
        refused = (
            "anthropic/claude-opus-4-8",
            "openai/gpt-5.4",
            "deepseek-ai/DeepSeek-V4.1-Flash-1214 ",
            "deepseek-ai/deepseek-v4.1-flash-1214",
            "deepseek-ai/DeepSeek-V4.1-Flash",
            "z-ai/glm-5.3-flash ",
            "Qwen/Qwen3-VL-30B",
            "unknown/model",
            "",
            None,
        )
        for model in refused:
            with self.subTest(model=model):
                harness = self.install_sdk(completion=make_completion())
                client = self.make_client()
                with mock.patch.object(
                    PLUGIN, "_fetch_catalog_ids", return_value=None
                ), mock.patch.object(
                    PLUGIN, "_submit_sync", side_effect=AssertionError("loop submitted")
                ), mock.patch.object(
                    PLUGIN, "_submit_future", side_effect=AssertionError("loop submitted")
                ):
                    with self.assertRaises(ValueError) as raised:
                        client.chat.completions.create(
                            model=model,
                            messages=[{"role": "user", "content": "hi"}],
                        )
                message = str(raised.exception)
                self.assertIn(repr(model), message)
                for allowed in SEED_MODELS_LITERAL:
                    self.assertIn(allowed, message)
                self.assertEqual(harness.constructed, [])
                self.assertEqual(harness.create_calls, [])

    def test_alias_three_party_and_non_chat_ids_are_refused_even_with_live_catalog(self):
        for model in (
            "deepseek-v4.1-flash-1214",          # alias of a seed id
            "deepseek-ai/deepseek-v4.1-flash-1214",  # case fold
            "moonshotai/kimi-k3",                 # 3P (chutes)
            "z-ai/glm-5.3",                       # 3P (tinfoil)
            "Qwen/Qwen3-Reranker-0.6B",           # non-chat catalog endpoint
            "openai/privacy-filter",              # non-chat catalog endpoint
        ):
            with self.subTest(model=model):
                harness = self.install_sdk(completion=make_completion())
                client = self.make_client()
                with self._fake_urlopen(self._snapshot_payload()) as urlopen:
                    with self.assertRaises(ValueError):
                        client.chat.completions.create(
                            model=model,
                            messages=[{"role": "user", "content": "hi"}],
                        )
                    self.assertEqual(urlopen.call_count, 1)
                self.assertEqual(harness.constructed, [])
                self.assertEqual(harness.create_calls, [])

    def test_catalog_fetch_failure_accepts_a_seed_id_and_refuses_an_unknown_id(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        # Seed id needs no catalog read at all.
        with mock.patch.object(
            PLUGIN, "_fetch_catalog_ids", side_effect=AssertionError("catalog fetched")
        ):
            result = self.non_stream(client, model=SEED_MODELS_LITERAL[0])
        self.assertIs(result, harness.completion)
        # Outside the seed with the catalog down: refused before the SDK is touched.
        with mock.patch.object(PLUGIN, "_fetch_catalog_ids", return_value=None):
            with self.assertRaises(ValueError):
                client.chat.completions.create(
                    model="vendor/not-offered", messages=[{"role": "user", "content": "hi"}]
                )
        self.assertEqual(len(harness.create_calls), 1)

    def test_a_catalog_eligible_id_is_accepted_after_one_refresh_and_remembered(self):
        payload = self._snapshot_payload()
        payload["models"].append({
            "modelId": "vendor/next-e2ee-chat",
            "metadata": {
                "providerType": "vllm",
                "attestationSupported": True,
                "isReady": True,
                "architecture": {"inputModalities": ["text"], "outputModalities": ["text"]},
                "supportedFeatures": ["tools"],
            },
        })
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        with self._fake_urlopen(payload) as urlopen:
            result = self.non_stream(client, model="vendor/next-e2ee-chat")
            self.assertEqual(urlopen.call_count, 1)
        self.assertIs(result, harness.completion)
        self.assertEqual(harness.create_calls[0]["model"], "vendor/next-e2ee-chat")
        # The in-memory last-known-good serves the next request without a fetch.
        with mock.patch.object(
            PLUGIN, "_fetch_catalog_ids", side_effect=AssertionError("catalog fetched")
        ):
            result = self.non_stream(client, model="vendor/next-e2ee-chat")
        self.assertIs(result, harness.completion)
        self.assertEqual(PLUGIN._LAST_KNOWN_GOOD, (*SEED_MODELS_LITERAL, "vendor/next-e2ee-chat"))

    def test_a_miss_refreshes_the_catalog_once(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        with mock.patch.object(
            PLUGIN, "_fetch_catalog_ids", return_value=tuple(SEED_MODELS_LITERAL)
        ) as fetch:
            with self.assertRaises(ValueError):
                client.chat.completions.create(
                    model="unknown/model", messages=[{"role": "user", "content": "hi"}]
                )
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(harness.create_calls, [])

    def test_async_view_applies_the_same_catalog_gate(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        view = PLUGIN.NearE2eeAsyncClient(client)
        with mock.patch.object(PLUGIN, "_fetch_catalog_ids", return_value=None), \
                mock.patch.object(
                    PLUGIN, "_submit_future", side_effect=AssertionError("loop submitted")
                ):
            with self.assertRaises(ValueError):
                asyncio.run(
                    view.chat.completions.create(
                        model="openai/gpt-5.4",
                        messages=[{"role": "user", "content": "hi"}],
                    )
                )
        self.assertEqual(harness.constructed, [])

    def test_every_seed_model_is_accepted_without_a_catalog_fetch(self):
        for model in SEED_MODELS_LITERAL:
            with self.subTest(model=model):
                harness = self.install_sdk(completion=make_completion())
                client = self.make_client()
                with mock.patch.object(
                    PLUGIN, "_fetch_catalog_ids", side_effect=AssertionError("catalog fetched")
                ):
                    result = self.non_stream(client, model=model)
                self.assertIs(result, harness.completion)
                self.assertEqual(harness.create_calls[0]["model"], model)



# ── uncovered endpoints (U1) ─────────────────────────────────────────────────


class UncoveredEndpointTests(PluginTestCase):
    def _calls(self, client):
        return {
            "audio.transcriptions": lambda: client.audio.transcriptions.create(
                model="whisper-1", file=None
            ),
            "images.edits": lambda: client.images.edits.create(model="m", image=None),
            "images.generations": lambda: client.images.generations.create(prompt="p"),
            "embeddings": lambda: client.embeddings.create(model="m", input="x"),
            "completions": lambda: client.completions.create(model="m", prompt="x"),
        }

    def test_refusal_methods_raise_clearly_and_touch_no_sdk(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        for endpoint, call in self._calls(client).items():
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(PLUGIN.NearE2eeUnsupportedError) as raised:
                    call()
                message = str(raised.exception)
                self.assertIn(endpoint, message)
                self.assertIn(
                    "E2EE v4 does not cover audio transcription or image edits", message
                )
                self.assertIsInstance(raised.exception, NotImplementedError)
        self.assertEqual(harness.constructed, [])
        self.assertEqual(harness.create_calls, [])

    def test_async_view_refusals_raise_the_same_error(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        view = PLUGIN.NearE2eeAsyncClient(client)
        endpoints = {
            "audio.transcriptions": view.audio.transcriptions.create,
            "images.edits": view.images.edits.create,
            "images.generations": view.images.generations.create,
            "embeddings": view.embeddings.create,
            "completions": view.completions.create,
        }
        for endpoint, call in endpoints.items():
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(PLUGIN.NearE2eeUnsupportedError) as raised:
                    asyncio.run(call(model="m"))
                self.assertIn(endpoint, str(raised.exception))
                self.assertIn(
                    "E2EE v4 does not cover audio transcription or image edits",
                    str(raised.exception),
                )
        self.assertEqual(harness.constructed, [])


# ── receipt gate: non-streaming (R1) ─────────────────────────────────────────


class NonStreamingReceiptTests(PluginTestCase):
    def test_returns_the_completion_only_after_provider_tee_receipt(self):
        completion = make_completion(content="hello", reasoning="because", finish_reason="tool_calls")
        harness = self.install_sdk(completion=completion)
        client = self.make_client()
        result = self.non_stream(client)
        self.assertIs(result, completion)
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])
        self.assertEqual(result.choices[0].message.content, "hello")
        self.assertEqual(result.choices[0].message.reasoning_content, "because")
        self.assertEqual(result.choices[0].finish_reason, "tool_calls")
        self.assertEqual(result.usage.total_tokens, 7)

    def test_gateway_receipt_is_refused_and_no_completion_returned(self):
        harness = self.install_sdk(
            completion=make_completion(),
            receipt=types.SimpleNamespace(id="chatcmpl-1", signature_kind="gateway"),
        )
        client = self.make_client()
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            self.non_stream(client)
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])

    def test_missing_receipt_is_refused(self):
        self.install_sdk(completion=make_completion(), receipt=None)
        client = self.make_client()
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            self.non_stream(client)

    def test_receipt_id_mismatch_is_refused(self):
        self.install_sdk(
            completion=make_completion("chatcmpl-1"),
            receipt=types.SimpleNamespace(id="chatcmpl-other", signature_kind="provider_tee"),
        )
        client = self.make_client()
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            self.non_stream(client)

    def test_verify_response_failure_raises(self):
        self.install_sdk(
            completion=make_completion(), verify_error=RuntimeError("receipt unavailable")
        )
        client = self.make_client()
        with self.assertRaises(RuntimeError):
            self.non_stream(client)

    def test_completion_without_an_id_never_skips_the_receipt(self):
        harness = self.install_sdk(completion=make_completion(completion_id=""))
        client = self.make_client()
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            self.non_stream(client)
        self.assertEqual(harness.verify_calls, [])

    def test_blocks_until_verify_response_resolves(self):
        gate = threading.Event()
        started = threading.Event()
        completion = make_completion(content="held until receipt")
        self.install_sdk(completion=completion, verify_gate=gate, verify_started=started)
        client = self.make_client()
        result = {}

        def call():
            try:
                result["completion"] = self.non_stream(client)
            except BaseException as exc:  # pragma: no cover - failure path
                result["error"] = exc

        thread = threading.Thread(target=call)
        thread.start()
        self.assertTrue(started.wait(5), "verify_response was never called")
        time.sleep(0.05)
        self.assertEqual(result, {})
        self.assertEqual(started.is_set(), True)
        gate.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertIs(result.get("completion"), completion)


# ── receipt gate: streaming (R1/R2) ──────────────────────────────────────────


class StreamingReceiptTests(PluginTestCase):
    def test_stream_reemits_text_reasoning_tool_calls_finish_and_usage_in_order(self):
        chunks = sample_chunks()
        harness = self.install_sdk(chunks=chunks)
        client = self.make_client()
        stream = client.chat.completions.create(
            model=SEED_MODELS_LITERAL[0],
            messages=[{"role": "user", "content": "run printf"}],
            tools=[{"type": "function", "function": {"name": "terminal"}}],
            stream=True,
        )
        received = list(stream)
        self.assertEqual(len(received), len(chunks))
        for got, expected in zip(received, chunks):
            self.assertIs(got, expected)
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])
        self.assertTrue(harness.streams[0].aclose_called)
        # The BUFFERED stream carries every shape Hermes reads.
        self.assertEqual(received[0].choices[0].delta.reasoning_content, "thinking it through")
        self.assertEqual(received[1].choices[0].delta.content, "hel")
        self.assertEqual(received[2].choices[0].delta.content, "lo")
        tool_delta = received[3].choices[0].delta.tool_calls[0]
        self.assertEqual(tool_delta.index, 0)
        self.assertEqual(tool_delta.id, "call_1")
        self.assertEqual(tool_delta.function.name, "terminal")
        self.assertEqual(tool_delta.function.arguments, '{"command":')
        self.assertEqual(
            received[4].choices[0].delta.tool_calls[0].function.arguments,
            '"printf e2ee-tool-ok"',
        )
        self.assertEqual(received[5].choices[0].finish_reason, "tool_calls")
        self.assertEqual(received[6].usage.total_tokens, 18)
        self.assertEqual(received[6].choices, [])

    def test_no_chunk_is_reachable_before_the_receipt_verifies(self):
        chunks = sample_chunks()
        gate = threading.Event()
        started = threading.Event()
        self.install_sdk(chunks=chunks, verify_gate=gate, verify_started=started)
        client = self.make_client()
        result = {}

        def consume():
            seen = []
            try:
                stream = client.chat.completions.create(
                    model=SEED_MODELS_LITERAL[0],
                    messages=[{"role": "user", "content": "run printf"}],
                    stream=True,
                )
                result["stream_object"] = True
                for chunk in stream:
                    seen.append(chunk)
                result["seen"] = seen
            except BaseException as exc:  # pragma: no cover - failure path
                result["error"] = exc

        thread = threading.Thread(target=consume)
        thread.start()
        self.assertTrue(started.wait(5), "verify_response was never called")
        time.sleep(0.05)
        # While verify_response is blocked, Hermes has neither a chunk nor even
        # a stream object to iterate: the receipt resolves first.
        self.assertNotIn("seen", result)
        self.assertNotIn("stream_object", result)
        self.assertEqual(result, {})
        gate.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertNotIn("error", result)
        self.assertEqual(result["seen"], chunks)

    def test_gateway_receipt_raises_and_emits_zero_chunks(self):
        self.install_sdk(
            chunks=sample_chunks(),
            receipt=types.SimpleNamespace(id="chatcmpl-1", signature_kind="gateway"),
        )
        client = self.make_client()
        received = []
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])

    def test_verify_failure_raises_and_emits_zero_chunks(self):
        self.install_sdk(
            chunks=sample_chunks(),
            verify_error=RuntimeError("receipt unavailable"),
        )
        client = self.make_client()
        received = []
        with self.assertRaises(RuntimeError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])

    def test_missing_receipt_raises_and_emits_zero_chunks(self):
        self.install_sdk(chunks=sample_chunks(), receipt=None)
        client = self.make_client()
        received = []
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])

    def test_receipt_id_mismatch_raises_and_emits_zero_chunks(self):
        self.install_sdk(
            chunks=sample_chunks("chatcmpl-1"),
            receipt=types.SimpleNamespace(id="chatcmpl-2", signature_kind="provider_tee"),
        )
        client = self.make_client()
        received = []
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])

    def test_stream_without_a_completion_id_raises_before_verify(self):
        chunks = [make_chunk("", content="no id")]
        harness = self.install_sdk(chunks=chunks)
        client = self.make_client()
        received = []
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])
        self.assertEqual(harness.verify_calls, [])

    def test_changing_completion_id_mid_stream_discards_the_buffer(self):
        chunks = [
            make_chunk("chatcmpl-1", content="hel"),
            make_chunk("chatcmpl-2", content="lo"),
        ]
        harness = self.install_sdk(chunks=chunks)
        client = self.make_client()
        received = []
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])
        self.assertEqual(harness.verify_calls, [])
        self.assertTrue(harness.streams[0].aclose_called)

    def test_truncated_stream_discards_the_buffer_and_closes_the_stream(self):
        chunks = sample_chunks()
        harness = self.install_sdk(
            chunks=chunks,
            stream_error_at=2,
            stream_error=RuntimeError("encrypted_abort"),
        )
        client = self.make_client()
        received = []
        with self.assertRaises(RuntimeError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            ):
                received.append(chunk)
        self.assertEqual(received, [])
        self.assertEqual(harness.verify_calls, [])
        self.assertTrue(harness.streams[0].aclose_called)

    def test_timeout_emits_nothing_and_closes_the_stream(self):
        harness = self.install_sdk(chunks=sample_chunks(), chunk_delay=0.3)
        client = self.make_client()
        received = []
        with self.assertRaises(TimeoutError):
            for chunk in client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
                timeout=0.05,
            ):
                received.append(chunk)
        self.assertEqual(received, [])
        self.assertEqual(harness.verify_calls, [])
        self.assertTrue(harness.streams and harness.streams[0].aclose_called)
        # timeout is the adapter's, never forwarded to the SDK call
        self.assertNotIn("timeout", harness.create_calls[0])

    def test_non_stream_timeout_raises(self):
        gate = threading.Event()
        started = threading.Event()
        self.install_sdk(
            completion=make_completion(), verify_gate=gate, verify_started=started
        )
        client = self.make_client()
        with self.assertRaises(TimeoutError):
            self.non_stream(client, timeout=0.05)
        gate.set()


# ── reasoning_effort, async view, logging, no plaintext client (E1/R3/C1) ────


class RequestShapingTests(PluginTestCase):
    def test_reasoning_effort_is_removed_before_the_sdk_call(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        result = self.non_stream(
            client,
            reasoning_effort="high",
            temperature=0.2,
            extra_body={"reasoning_effort": "high", "top_k": 5},
        )
        self.assertIs(result, harness.completion)
        sent = harness.create_calls[0]
        self.assertNotIn("reasoning_effort", sent)
        self.assertNotIn("reasoning_effort", sent.get("extra_body", {}))
        self.assertEqual(sent["extra_body"], {"top_k": 5})
        self.assertEqual(sent["temperature"], 0.2)
        self.assertIs(sent["stream"], False)

    def test_reasoning_effort_only_extra_body_is_dropped_whole(self):
        harness = self.install_sdk(completion=make_completion())
        client = self.make_client()
        self.non_stream(client, reasoning_effort="high", extra_body={"reasoning_effort": "high"})
        sent = harness.create_calls[0]
        self.assertNotIn("reasoning_effort", sent)
        self.assertNotIn("extra_body", sent)

    def test_streaming_also_drops_reasoning_effort(self):
        harness = self.install_sdk(chunks=sample_chunks())
        client = self.make_client()
        stream = client.chat.completions.create(
            model=SEED_MODELS_LITERAL[0],
            messages=[{"role": "user", "content": "hi"}],
            stream=True,
            reasoning_effort="high",
            extra_body={"reasoning_effort": "high"},
        )
        self.assertEqual(len(list(stream)), len(sample_chunks()))
        sent = harness.create_calls[0]
        self.assertNotIn("reasoning_effort", sent)
        self.assertNotIn("extra_body", sent)
        self.assertIs(sent["stream"], True)

    def test_hermes_style_request_returns_the_200_shaped_completion(self):
        harness = self.install_sdk(completion=make_completion(content="ok", finish_reason="stop"))
        client = self.make_client()
        result = self.non_stream(
            client,
            reasoning_effort="high",
            max_tokens=64,
            tools=[{"type": "function", "function": {"name": "terminal"}}],
            tool_choice="auto",
        )
        self.assertEqual(result.choices[0].message.content, "ok")
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])


class AsyncViewTests(PluginTestCase):
    def test_async_view_returns_the_verified_completion(self):
        completion = make_completion(content="async-ok")
        harness = self.install_sdk(completion=completion)
        client = self.make_client()
        view = PLUGIN.NearE2eeAsyncClient(client)
        self.assertEqual(view.base_url, BASE_URL_LITERAL)
        result = asyncio.run(
            view.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                reasoning_effort="high",
            )
        )
        self.assertIs(result, completion)
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])
        self.assertNotIn("reasoning_effort", harness.create_calls[0])

    def test_async_view_stream_buffers_then_verifies(self):
        chunks = sample_chunks()
        gate = threading.Event()
        started = threading.Event()
        harness = self.install_sdk(chunks=chunks, verify_gate=gate, verify_started=started)
        client = self.make_client()
        view = PLUGIN.NearE2eeAsyncClient(client)

        async def consume():
            stream = await view.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            )
            return [chunk async for chunk in stream]

        loop = asyncio.new_event_loop()
        box = {}

        def run():
            try:
                box["chunks"] = loop.run_until_complete(consume())
            except BaseException as exc:  # pragma: no cover - failure path
                box["error"] = exc

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(started.wait(5))
        time.sleep(0.05)
        self.assertEqual(box, {})
        gate.set()
        thread.join(5)
        loop.close()
        self.assertNotIn("error", box)
        self.assertEqual(box["chunks"], chunks)
        self.assertEqual(harness.verify_calls, ["chatcmpl-1"])

    def test_async_view_refuses_a_gateway_receipt(self):
        self.install_sdk(
            chunks=sample_chunks(),
            receipt=types.SimpleNamespace(id="chatcmpl-1", signature_kind="gateway"),
        )
        client = self.make_client()
        view = PLUGIN.NearE2eeAsyncClient(client)
        with self.assertRaises(PLUGIN.NearE2eeReceiptError):
            asyncio.run(
                view.chat.completions.create(
                    model=SEED_MODELS_LITERAL[0],
                    messages=[{"role": "user", "content": "hi"}],
                    stream=True,
                )
            )


class LoggingTests(PluginTestCase):
    def test_success_logs_no_secret_prompt_or_reply(self):
        prompt = "SECRET-PROMPT-ZZZ"
        reply = "SECRET-REPLY-ZZZ"
        self.install_sdk(completion=make_completion(content=reply))
        client = self.make_client()
        with self.assertLogs("near-e2ee", level="DEBUG") as captured:
            result = self.non_stream(
                client, messages=[{"role": "user", "content": prompt}]
            )
        self.assertEqual(result.choices[0].message.content, reply)
        output = "\n".join(captured.output)
        self.assertIn("signature_kind=provider_tee", output)
        self.assertIn(SEED_MODELS_LITERAL[0], output)
        for forbidden in (FAKE_KEY, prompt, reply, "authorization", "Bearer"):
            self.assertNotIn(forbidden, output)

    def test_failure_logs_no_secret_prompt_or_reply_or_exception_body(self):
        prompt = "SECRET-PROMPT-ZZZ"
        self.install_sdk(
            chunks=sample_chunks(),
            verify_error=RuntimeError("SECRET-REPLY-ZZZ"),
        )
        client = self.make_client()
        with self.assertLogs("near-e2ee", level="DEBUG") as captured:
            with self.assertRaises(RuntimeError):
                self.non_stream(
                    client, messages=[{"role": "user", "content": prompt}], stream=True
                )
        output = "\n".join(captured.output)
        for forbidden in (
            FAKE_KEY,
            prompt,
            "SECRET-REPLY-ZZZ",
            "authorization",
            "Bearer",
            "error_type",
        ):
            self.assertNotIn(forbidden, output)


class NoPlaintextClientTests(unittest.TestCase):
    def test_the_plugin_never_imports_or_constructs_openai_or_httpx(self):
        saved = {name: sys.modules.get(name) for name in ("openai", "httpx")}
        sys.modules["openai"] = None
        sys.modules["httpx"] = None
        registrations = []
        base_mod = types.ModuleType("providers.base")
        base_mod.ProviderProfile = _StubProviderProfile
        providers_pkg = types.ModuleType("providers")
        providers_pkg.__path__ = []
        providers_pkg.base = base_mod
        providers_pkg.register_provider = registrations.append
        sys.modules["providers"] = providers_pkg
        sys.modules["providers.base"] = base_mod
        try:
            spec = importlib.util.spec_from_file_location(
                "near_e2ee_plugin_no_plaintext_test", PLUGIN_INIT
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop("providers.base", None)
            sys.modules.pop("providers", None)
            for name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous
        self.assertEqual(len(registrations), 1)
        self.assertEqual(registrations[0].name, "near-e2ee")
        # The same module can also run without them: a fake SDK carries the call.
        previous_sdk = sys.modules.get("nearai_inference_sdk")
        try:
            sys.modules["openai"] = None
            sys.modules["httpx"] = None
            harness = FakeSDK(completion=make_completion()).install()
            module._installed_sdk_version = lambda: "0.6.0"
            client = module.create_client(api_key=FAKE_KEY)
            result = client.chat.completions.create(
                model=SEED_MODELS_LITERAL[0],
                messages=[{"role": "user", "content": "hi"}],
            )
            self.assertIs(result, harness.completion)
            self.assertEqual(harness.verify_calls, ["chatcmpl-1"])
            client.close()
        finally:
            for name in ("openai", "httpx"):
                if saved.get(name) is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = saved[name]
            if previous_sdk is None:
                sys.modules.pop("nearai_inference_sdk", None)
            else:
                sys.modules["nearai_inference_sdk"] = previous_sdk


# ── the pinned Hermes seam, when a checkout is present ───────────────────────


def have_hermes_checkout() -> bool:
    return (HERMES_CHECKOUT / "providers" / "base.py").is_file()


_SEAM_PROBE = r"""
import json, os, sys, types
checkout, plugin_src, home = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, checkout)
os.environ["HERMES_HOME"] = home

# The live checkout imports openai only lazily, except inside
# _to_async_client; a poison module proves our flags are consulted before any
# plaintext OpenAI client is constructed.
fake_openai = types.ModuleType("openai")
class _NoPlaintextOpenAI:
    def __init__(self, *args, **kwargs):
        raise AssertionError("plaintext OpenAI client constructed")
fake_openai.OpenAI = _NoPlaintextOpenAI
fake_openai.AsyncOpenAI = _NoPlaintextOpenAI
sys.modules["openai"] = fake_openai

state = {"constructed": [], "create": [], "verify": []}

class FakeClient:
    def __init__(self, **kwargs):
        state["constructed"].append(kwargs)
        self.chat = types.SimpleNamespace(
            completions=types.SimpleNamespace(create=self._create)
        )
    async def _create(self, **kwargs):
        state["create"].append(kwargs)
        return types.SimpleNamespace(id="chatcmpl-seam", choices=[])
    async def verify_response(self, completion_id):
        state["verify"].append(completion_id)
        return types.SimpleNamespace(id=completion_id, signature_kind="provider_tee")
    async def aclose(self):
        pass

sdk_module = types.ModuleType("nearai_inference_sdk")
sdk_module.InferenceClient = FakeClient
sys.modules["nearai_inference_sdk"] = sdk_module

import providers
profile = providers.get_provider_profile("near-e2ee")
profiles = [p for p in providers.list_providers() if p.name == "near-e2ee"]
plugin_module = sys.modules[type(profile).__module__]
plugin_module._installed_sdk_version = lambda: "0.6.0"
# No network in the probe: the catalog fetch degrades to None -> fallback_models.
plugin_module._fetch_catalog_ids = lambda *args, **kwargs: None

from hermes_cli.plugin_host_child import _host_unsupported_reason
host_reason = _host_unsupported_reason(profile)

from agent.auxiliary_client import _to_async_client, _maybe_wrap_anthropic
from agent.agent_runtime_helpers import create_openai_client, _provider_supplied_client

client = profile.create_client(api_key="test-key-not-real", base_url="https://cloud-api.near.ai/v1")
completion = client.chat.completions.create(
    model="deepseek-ai/DeepSeek-V4.1-Flash-1017",
    messages=[{"role": "user", "content": "seam probe"}],
)
async_view, model_name = _to_async_client(client, "deepseek-ai/DeepSeek-V4.1-Flash-1017")
wrapped_anthropic = _maybe_wrap_anthropic(client, "m", "k", "https://cloud-api.near.ai/v1")

agent = types.SimpleNamespace(
    provider="near-e2ee",
    _client_log_context=lambda: "",
    _build_keepalive_http_client=lambda *a, **k: None,
)
supplied = _provider_supplied_client(
    agent, {"api_key": "test-key-not-real", "base_url": "https://cloud-api.near.ai/v1"}
)

# strict_client: a create_client failure propagates from create_openai_client
plugin_module._installed_sdk_version = lambda: "9.9.9"
strict_error = None
try:
    create_openai_client(
        agent,
        {"api_key": "test-key-not-real", "base_url": "https://cloud-api.near.ai/v1"},
        reason="probe",
        shared=False,
    )
except Exception as exc:
    strict_error = type(exc).__name__

print(json.dumps({
    "profile_name": getattr(profile, "name", None),
    "profile_count": len(profiles),
    "display_name": getattr(profile, "display_name", None),
    "strict_client": bool(getattr(profile, "strict_client", False)),
    "fallback_models": list(getattr(profile, "fallback_models", ())),
    "env_vars": list(getattr(profile, "env_vars", ())),
    "base_url": getattr(profile, "base_url", None),
    "aliases": list(getattr(profile, "aliases", ())),
    "model_aliases": dict(getattr(profile, "model_aliases", {})),
    "supports_model_listing": getattr(profile, "supports_model_listing", None),
    "fetch_models": profile.fetch_models(api_key="test-key-not-real"),
    "discover_models": profile.discover_models(),
    "host_reason": host_reason,
    "async_view_is_plugin": isinstance(async_view, plugin_module.NearE2eeAsyncClient),
    "async_view_model": model_name,
    "anthropic_wrapped_is_same": wrapped_anthropic is client,
    "supplied_is_plugin_client": isinstance(supplied, type(client)),
    "completion_id": getattr(completion, "id", None),
    "verify_calls": state["verify"],
    "strict_error": strict_error,
    "constructed_kwargs": state["constructed"][:1],
}))
"""


_PIN_FIXED_CATALOG_PROBE = r"""
import dataclasses, importlib.util, json, os, sys
tree, plugin_dir, home = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, tree)
os.environ["HERMES_HOME"] = home
from providers.base import ProviderProfile
declares = any(f.name == "fixed_catalog" for f in dataclasses.fields(ProviderProfile))
spec = importlib.util.spec_from_file_location(
    "near_e2ee_pin_probe",
    os.path.join(plugin_dir, "__init__.py"),
    submodule_search_locations=[plugin_dir],
)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
print("ODL-PIN " + json.dumps({
    "declares": declares,
    "fixed_catalog": getattr(module.PROFILE, "fixed_catalog", None),
    "fallback_models": list(module.PROFILE.fallback_models),
}))
"""


def _git(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(
        ["git", "-C", str(HERMES_CHECKOUT), *args],
        capture_output=True, text=True, timeout=timeout, env=env,
    )


def _installer_pin() -> str:
    text = (ROOT / "installer" / "odile_install.py").read_text(encoding="utf-8")
    found = re.search(r'^HERMES_COMMIT = "([0-9a-f]{40})"', text, re.MULTILINE)
    if not found:
        raise AssertionError("installer/odile_install.py carries no HERMES_COMMIT")
    return found.group(1)


@unittest.skipUnless(have_hermes_checkout(), "needs the live Hermes checkout")
class PinnedForkFixedCatalogTests(unittest.TestCase):
    """On the fork commit the installer pins, the profile declares fixed_catalog.

    The live checkout can sit on a newer branch, so materialise the installer's
    HERMES_COMMIT from its object store (the pattern in
    tests/test_vision_no_auto_fallback.py). A checkout that lacks the pin
    fails; a public clone with no checkout skips.
    """

    def test_the_pinned_fork_profile_is_fixed_catalog(self):
        pin = _installer_pin()
        tree_root = Path(tempfile.mkdtemp(prefix="odile-fixed-catalog-pin-"))
        tree = tree_root / "tree"
        try:
            present = _git("cat-file", "-e", pin + "^{commit}")
            self.assertEqual(
                present.returncode, 0,
                f"the checkout {HERMES_CHECKOUT} does not carry the pinned Hermes commit {pin}; "
                f"fetch it first (git -C {HERMES_CHECKOUT} fetch odile odile/v1.0.6)",
            )
            added = _git("worktree", "add", "--detach", str(tree), pin)
            self.assertEqual(added.returncode, 0, added.stderr.strip())
            home = tree_root / "home"
            home.mkdir()
            (home / "config.yaml").write_text(
                'model:\n  default: "deepseek-ai/DeepSeek-V4.1-Flash-1214"\n'
                '  provider: "near-e2ee"\n  base_url: "https://cloud-api.near.ai/v1"\n',
                encoding="utf-8",
            )
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "PYTHONPATH"}
            result = subprocess.run(
                [sys.executable, "-E", "-c", _PIN_FIXED_CATALOG_PROBE,
                 str(tree), str(PLUGIN_DIR), str(home)],
                capture_output=True, text=True, timeout=120, env=env, cwd=str(tree_root),
            )
            self.assertEqual(
                result.returncode, 0,
                f"pin probe failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}",
            )
            payload = json.loads(result.stdout.strip().splitlines()[-1].split("ODL-PIN ", 1)[1])
            self.assertIs(payload["declares"], True)
            self.assertIs(payload["fixed_catalog"], True)
            self.assertEqual(payload["fallback_models"], list(SEED_MODELS_LITERAL))
        finally:
            _git("worktree", "remove", "--force", str(tree))
            shutil.rmtree(tree_root, ignore_errors=True)


@unittest.skipUnless(have_hermes_checkout(), "needs the live Hermes checkout")
class PinnedHermesSeamTests(unittest.TestCase):
    """The registration and seam against the real Hermes tree when present."""

    def test_profile_registers_and_hermes_refuses_host_isolation_and_wraps(self):
        with tempfile.TemporaryDirectory() as home:
            target = Path(home) / "plugins" / "model-providers" / "near-e2ee"
            target.mkdir(parents=True)
            for name in ("__init__.py", "plugin.yaml", "README.md"):
                source = PLUGIN_DIR / name
                if source.is_file():
                    (target / name).write_bytes(source.read_bytes())
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["HERMES_HOME"] = home
            # Hermes v1.1.2's hermes_cli.plugin_host_child imports
            # hermes_bootstrap at module top; without this the probe's import
            # starts the borrowed-home PM sync and relaunches into the bare
            # store interpreter (no ruamel). The seam needs no install: keep
            # the probe on this interpreter, hermetic.
            env["HERMES_DISABLE_LAZY_INSTALLS"] = "1"
            # The live checkout imports its own Hermes modules; our plugin loads
            # from the scratch home. `-E` keeps a worker's PYTHONPATH out.
            result = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-c",
                    _SEAM_PROBE,
                    str(HERMES_CHECKOUT),
                    str(PLUGIN_DIR),
                    home,
                ],
                capture_output=True,
                text=True,
                cwd=checkout_cwd(),
                timeout=180,
                env=env,
            )
        self.assertEqual(
            result.returncode,
            0,
            "seam probe failed:\nstdout:\n%s\nstderr:\n%s"
            % (result.stdout, result.stderr),
        )
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["profile_name"], "near-e2ee")
        self.assertEqual(payload["profile_count"], 1)
        self.assertIs(payload["strict_client"], True)
        self.assertEqual(payload["fallback_models"], list(SEED_MODELS_LITERAL))
        self.assertEqual(
            payload["env_vars"],
            ["NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"],
        )
        self.assertEqual(payload["base_url"], BASE_URL_LITERAL)
        self.assertEqual(payload["aliases"], [])
        self.assertEqual(payload["model_aliases"], {})
        self.assertIs(payload["supports_model_listing"], True)
        self.assertIsNone(payload["fetch_models"])
        self.assertEqual(payload["display_name"], "NEAR AI (E2EE)")
        self.assertIsNone(payload["discover_models"])
        self.assertIn("create_client", payload["host_reason"])
        self.assertIs(payload["async_view_is_plugin"], True)
        self.assertEqual(payload["async_view_model"], SEED_MODELS_LITERAL[0])
        self.assertIs(payload["anthropic_wrapped_is_same"], True)
        self.assertIs(payload["supplied_is_plugin_client"], True)
        self.assertEqual(payload["completion_id"], "chatcmpl-seam")
        self.assertEqual(payload["verify_calls"], ["chatcmpl-seam"])
        self.assertIsNotNone(payload["strict_error"])
        kwargs = payload["constructed_kwargs"][0]
        self.assertEqual(kwargs.get("api_key"), "test-key-not-real")
        self.assertEqual(kwargs.get("base_url"), BASE_URL_LITERAL)
        self.assertIs(kwargs.get("e2ee"), True)
        self.assertEqual(kwargs.get("e2ee_version"), 4)
        self.assertEqual(kwargs.get("signing_algo"), "ed25519")
        self.assertEqual(kwargs.get("max_retries"), 0)


def checkout_cwd() -> str:
    parent = HERMES_CHECKOUT.parent
    return str(parent if parent.is_dir() else ROOT)


if __name__ == "__main__":
    unittest.main()
