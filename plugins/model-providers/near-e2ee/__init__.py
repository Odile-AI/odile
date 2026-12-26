"""``near-e2ee`` — Hermes model-provider plugin for NEAR AI E2EE v4 inference.

Importing this package registers exactly one Hermes ``ProviderProfile`` named
``near-e2ee`` (``providers.register_provider(PROFILE)``), the contract fixed by
ADR-013 (``docs/architecture/ADR-e2ee-inference.md``) for the E1 inference
route:

* ``strict_client = True`` — a ``create_client()`` failure propagates and
  Hermes never falls back to the standard OpenAI client (plaintext).
* ``env_vars = ("NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY")``
  — a general Hermes user's own key first, the tenant's existing key second;
  no new credential and no ``*_BASE_URL`` entry.
* ``base_url = "https://cloud-api.near.ai/v1"`` — route resolution only; the
  transport is the SDK, never a plain OpenAI/httpx client.
* ``fallback_models = ALLOWLIST`` — the TEE-attested canonical model ids
  measured on 2026-12-25 (SDK 0.5.0). Exact string equality, no discovery
  (``supports_model_listing = False``; ``fetch_models()`` and
  ``discover_models()`` return ``None`` without a network call) and no aliasing
  (``aliases = ()``, ``model_aliases = {}``).

Isolation: ``plugins.isolation`` defaults to ``in_process``, which is where
this plugin works — in-process in the agent's gateway, no daemon, no port, no
local proxy. Under ``plugins.isolation: host`` Hermes refuses a profile that
overrides ``create_client()``: ``hermes_cli/plugin_host_child.py``'s
``_host_unsupported_reason`` answers "it overrides create_client(), which
returns a live SDK client" and the profile is refused. That is documented and
accepted, not worked around. The refusal fails closed — the main lane then
raises ``Unknown provider 'near-e2ee'`` — and the plugin never degrades to the
plain endpoint. No Hermes core edits: vendor integrations ship as standalone
plugins.

``create_client(**client_kwargs)`` is the transport seam Hermes consults
(``providers/base.py::ProviderProfile.create_client``, for the main turn and
the auxiliary lane) and delegates to the sibling ``client`` module
(``client.py``, added by the next card of the ODL-1083 split). Until that
module lands the entrypoint raises :class:`NearE2eeClientUnavailable`; it never
returns ``None`` and never builds a plain OpenAI client.
"""

from __future__ import annotations

import importlib
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile

PROVIDER_NAME = "near-e2ee"
BASE_URL = "https://cloud-api.near.ai/v1"

#: TEE-attested canonical model ids only (measured 2026-12-25, SDK 0.5.0).
#: Exact string equality; adding an id is a measured code change, never config.
ALLOWLIST = (
    "deepseek-ai/DeepSeek-V4.1-Flash-1214",
    "z-ai/glm-5.3-flash",
    "Qwen/Qwen3-VL-30B-A3B-Instruct",
)


class NearE2eeClientUnavailable(RuntimeError):
    """The near-e2ee E2EE client is not available; no plaintext fallback is built."""


class NearE2eeProfile(ProviderProfile):
    """The ``near-e2ee`` profile: E2EE v4 only, in-process, fail closed."""

    def create_client(self, **client_kwargs: Any) -> Any:
        return create_client(**client_kwargs)

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str] | None:
        """No live model listing: the allowlist is the only list offered."""
        return None

    def discover_models(self, **kwargs: Any) -> list[dict[str, Any]] | None:
        """No model discovery: nothing can add a model to the allowlist."""
        return None


def create_client(**client_kwargs: Any) -> Any:
    """Create the sync E2EE client by delegating to the sibling ``client`` module.

    Always raises on failure, never returns ``None``; with ``strict_client``
    the error propagates instead of falling back to the standard OpenAI client.
    """
    module_name = f"{__name__}.client"
    try:
        _client = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            raise NearE2eeClientUnavailable(
                "near-e2ee: the E2EE client module (client.py) is not implemented "
                "in this tree; refusing to build a plain OpenAI client"
            ) from exc
        raise
    entry = getattr(_client, "create_client", None)
    if not callable(entry):
        raise NearE2eeClientUnavailable(
            "near-e2ee: client.py defines no create_client(); refusing to build "
            "a plain OpenAI client"
        )
    return entry(**client_kwargs)


PROFILE = NearE2eeProfile(
    name=PROVIDER_NAME,
    aliases=(),
    display_name="NEAR AI (end-to-end encrypted)",
    description="NEAR AI — E2EE v4 chat completions encrypted to the TEE-attested model enclave",
    api_mode="chat_completions",
    auth_type="api_key",
    env_vars=("NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"),
    base_url=BASE_URL,
    strict_client=True,
    fallback_models=ALLOWLIST,
    model_aliases={},
    supports_model_listing=False,
    default_aux_model="z-ai/glm-5.3-flash",
    hidden=False,
)

register_provider(PROFILE)
