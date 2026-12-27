"""`near-e2ee` — Hermes model-provider plugin for NEAR AI E2EE v4 inference.

Every chat completion goes through ``nearai-inference-sdk`` v0.5.0's async
``InferenceClient(e2ee=True, e2ee_version=4, signing_algo="ed25519",
max_retries=0)``: the SDK verifies the gateway and model TEE attestations
before sending, encrypts the whole request body to the model enclave, decrypts
the answer and authenticates stream end. This module adapts that async-only
client to Hermes's synchronous OpenAI-shaped seam and holds every assistant
text, reasoning text and tool-call delta in memory until
``verify_response()`` returns a ``provider_tee`` receipt for the exact
completion the enclave ran.

Contract: docs/architecture/ADR-e2ee-inference.md (ADR-013).
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import logging
import threading
import time
from types import SimpleNamespace
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile

log = logging.getLogger("near-e2ee")
log.addHandler(logging.NullHandler())

PROVIDER_NAME = "near-e2ee"
BASE_URL = "https://cloud-api.near.ai/v1"
SDK_PACKAGE = "nearai-inference-sdk"
SDK_VERSION = "0.5.0"

#: TEE-attested canonical model ids only (measured 2026-12-25, SDK 0.5.0).
#: Exact string equality; adding an id is a measured code change, never config.
ALLOWLIST = (
    "deepseek-ai/DeepSeek-V4.1-Flash-1214",
    "z-ai/glm-5.3-flash",
    "Qwen/Qwen3-VL-30B-A3B-Instruct",
)

_UNCOVERED_REASON = "E2EE v4 does not cover audio transcription or image edits"
_REFUSED_ENDPOINTS = (
    "audio.transcriptions",
    "images.edits",
    "images.generations",
    "embeddings",
    "completions",
)


class NearE2eeError(RuntimeError):
    """A fail-closed error from the near-e2ee transport."""


class NearE2eeReceiptError(NearE2eeError):
    """The reply has no verifiable ``provider_tee`` receipt; nothing is returned."""


class NearE2eeUnsupportedError(NotImplementedError):
    """An endpoint E2EE v4 does not cover was requested."""


# ── SDK version gate ─────────────────────────────────────────────────────────


def _installed_sdk_version() -> str:
    return importlib.metadata.version(SDK_PACKAGE)


def _check_sdk_version() -> None:
    """A crypto client measured at one version does not run another silently."""
    try:
        found = _installed_sdk_version()
    except importlib.metadata.PackageNotFoundError as exc:
        raise NearE2eeError(
            f"near-e2ee requires {SDK_PACKAGE}=={SDK_VERSION}, but it is not installed"
        ) from exc
    if found != SDK_VERSION:
        raise NearE2eeError(
            f"near-e2ee requires {SDK_PACKAGE}=={SDK_VERSION}, but {found!r} is installed"
        )


def _build_sdk_client(api_key: str) -> Any:
    """Construct the real SDK client; called on the dedicated event-loop thread."""
    from nearai_inference_sdk import InferenceClient

    return InferenceClient(
        api_key=api_key,
        base_url=BASE_URL,
        e2ee=True,
        e2ee_version=4,
        signing_algo="ed25519",
        max_retries=0,
    )


# ── one dedicated event-loop thread per process ──────────────────────────────

_LOOP_LOCK = threading.Lock()
_LOOP_STATE: dict[str, Any] = {"loop": None, "thread": None}


def _ensure_loop() -> asyncio.AbstractEventLoop:
    with _LOOP_LOCK:
        loop = _LOOP_STATE["loop"]
        thread = _LOOP_STATE["thread"]
        if (
            loop is not None
            and not loop.is_closed()
            and thread is not None
            and thread.is_alive()
        ):
            return loop
        loop = asyncio.new_event_loop()
        ready = threading.Event()

        def _run() -> None:
            asyncio.set_event_loop(loop)
            ready.set()
            loop.run_forever()

        thread = threading.Thread(target=_run, name="near-e2ee", daemon=True)
        thread.start()
        ready.wait()
        _LOOP_STATE["loop"] = loop
        _LOOP_STATE["thread"] = thread
        return loop


def _submit_sync(coro_factory):
    """Run ``coro_factory()`` on the loop thread and block for its result."""
    loop = _ensure_loop()
    future = asyncio.run_coroutine_threadsafe(coro_factory(), loop)
    return future.result()


def _submit_future(coro_factory):
    """Submit ``coro_factory()`` to the loop thread; return the concurrent future."""
    loop = _ensure_loop()
    return asyncio.run_coroutine_threadsafe(coro_factory(), loop)


# ── validation and request shaping ───────────────────────────────────────────


def _validate_model(model: Any) -> str:
    """Exact allowlist membership, checked before any SDK or network access."""
    if not isinstance(model, str) or model not in ALLOWLIST:
        allowed = ", ".join(ALLOWLIST)
        raise ValueError(
            f"model {model!r} is not in the near-e2ee TEE-attested allowlist ({allowed})"
        )
    return model


def _resolve_timeout(call_timeout: Any, default_timeout: Any) -> float | None:
    """Accept seconds or an httpx.Timeout-shaped object (Hermes passes one).

    An httpx.Timeout carries per-phase limits and cannot be mapped to one
    whole-call bound exactly; the largest positive phase limit is used so the
    adapter never cuts a call shorter than Hermes's own read/write allowance.
    """
    value = call_timeout if call_timeout is not None else default_timeout
    if value is None:
        return None
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value > 0
    ):
        return float(value)
    if not isinstance(value, (str, bytes)):
        parts = [getattr(value, name, None) for name in ("connect", "read", "write", "pool")]
        numeric = [
            float(part)
            for part in parts
            if isinstance(part, (int, float)) and not isinstance(part, bool) and part > 0
        ]
        if numeric:
            return max(numeric)
    raise ValueError(
        f"near-e2ee: timeout must be a positive number of seconds, got {value!r}"
    )


def _prepare_kwargs(kwargs: dict, *, stream: bool) -> dict:
    """Shape the inner request body: drop reasoning_effort, mark stream."""
    prepared = dict(kwargs)
    prepared.pop("reasoning_effort", None)
    extra_body = prepared.get("extra_body")
    if isinstance(extra_body, dict):
        cleaned = {k: v for k, v in extra_body.items() if k != "reasoning_effort"}
        if cleaned:
            prepared["extra_body"] = cleaned
        else:
            prepared.pop("extra_body", None)
    prepared["stream"] = bool(stream)
    return prepared


# ── receipt verification and stream cleanup ──────────────────────────────────


async def _verify_receipt(sdk: Any, completion_id: str) -> Any:
    if not completion_id:
        raise NearE2eeReceiptError(
            "near-e2ee: response carried no completion id; no receipt to verify"
        )
    receipt = await sdk.verify_response(completion_id)
    kind = getattr(receipt, "signature_kind", None)
    if kind != "provider_tee":
        raise NearE2eeReceiptError(
            f"near-e2ee: receipt for {completion_id} is not a TEE receipt "
            f"(signature_kind={kind!r}); refusing the reply"
        )
    receipt_id = getattr(receipt, "id", None)
    if receipt_id != completion_id:
        raise NearE2eeReceiptError(
            f"near-e2ee: receipt id {receipt_id!r} does not match completion id "
            f"{completion_id!r}; refusing the reply"
        )
    return receipt


async def _close_stream(stream: Any) -> None:
    if stream is None:
        return
    aclose = getattr(stream, "aclose", None)
    if callable(aclose):
        try:
            result = aclose()
            if asyncio.iscoroutine(result) or isinstance(result, asyncio.Future):
                await result
        except Exception:
            pass
        return
    close = getattr(stream, "close", None)
    if callable(close):
        try:
            result = close()
            if asyncio.iscoroutine(result) or isinstance(result, asyncio.Future):
                await result
        except Exception:
            pass


# ── refusal resources for endpoints E2EE v4 does not cover ───────────────────


def _unsupported_error(endpoint: str) -> NearE2eeUnsupportedError:
    return NearE2eeUnsupportedError(
        f"near-e2ee: {endpoint} is not supported; {_UNCOVERED_REASON} "
        "(NEAR's gateway rejects multipart uploads with HTTP 400). "
        "near-e2ee serves chat completions only."
    )


class _RefusingResource:
    def __init__(self, endpoint: str) -> None:
        self._endpoint = endpoint

    def create(self, **kwargs: Any) -> Any:
        raise _unsupported_error(self._endpoint)


class _AsyncRefusingResource:
    def __init__(self, endpoint: str) -> None:
        self._endpoint = endpoint

    async def create(self, **kwargs: Any) -> Any:
        raise _unsupported_error(self._endpoint)


def _refusal_namespace(resource_cls, endpoints: tuple[str, ...]) -> Any:
    """Nested modules (``audio.transcriptions``) for the refused endpoints."""
    tree: dict[str, Any] = {}
    for endpoint in endpoints:
        parts = endpoint.split(".")
        node = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = resource_cls(endpoint)

    def build(mapping: dict[str, Any]) -> SimpleNamespace:
        return SimpleNamespace(
            **{
                key: build(value) if isinstance(value, dict) else value
                for key, value in mapping.items()
            }
        )

    return build(tree)


# ── buffered chunk views (nothing is emitted before verify_response) ─────────


class _BufferedChunks:
    """A sync iterator over already-verified chunks; ``close`` drops the rest."""

    def __init__(self, chunks: list[Any]) -> None:
        self._chunks = list(chunks)
        self._index = 0
        self.final_response = None

    def __iter__(self):
        return self

    def __next__(self):
        if self._index >= len(self._chunks):
            raise StopIteration
        chunk = self._chunks[self._index]
        self._index += 1
        return chunk

    def close(self) -> None:
        self._chunks = []
        self._index = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class _AsyncBufferedChunks:
    """An async iterator over already-verified chunks."""

    def __init__(self, chunks: list[Any]) -> None:
        self._inner = _BufferedChunks(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._inner)
        except StopIteration:
            raise StopAsyncIteration

    async def aclose(self) -> None:
        self._inner.close()

    def close(self) -> None:
        self._inner.close()


# ── the sync client Hermes receives ──────────────────────────────────────────


class _Completions:
    def __init__(self, owner: "NearE2eeClient") -> None:
        self._owner = owner

    def create(self, **kwargs: Any) -> Any:
        return self._owner._create_sync(kwargs)


class _Chat:
    def __init__(self, owner: "NearE2eeClient") -> None:
        self.completions = _Completions(owner)


class NearE2eeClient:
    """Synchronous OpenAI-shaped client over the async E2EE v4 SDK.

    ``api_key`` is deliberately not an attribute; the key is passed to the SDK
    in memory and never appears in repr/str.
    """

    HERMES_SKIP_TRANSPORT_WRAP = True

    def __init__(self, *, api_key: str, timeout: float | None = None) -> None:
        self._api_key = api_key
        self._timeout = timeout
        self._sdk: Any = None
        self._closed = False
        self.base_url = BASE_URL
        self.chat = _Chat(self)
        self.audio = SimpleNamespace(
            transcriptions=_RefusingResource("audio.transcriptions")
        )
        self.images = SimpleNamespace(
            edits=_RefusingResource("images.edits"),
            generations=_RefusingResource("images.generations"),
        )
        self.embeddings = _RefusingResource("embeddings")
        self.completions = _RefusingResource("completions")

    def __repr__(self) -> str:
        return f"<NearE2eeClient base_url={self.base_url!r}>"

    __str__ = __repr__

    # -- SDK lifecycle -------------------------------------------------------

    def _sdk_instance(self) -> Any:
        """Build the SDK lazily, on the event-loop thread, after the gate."""
        if self._closed:
            raise NearE2eeError("near-e2ee: client is closed")
        if self._sdk is None:
            self._sdk = _build_sdk_client(self._api_key)
        return self._sdk

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        sdk = self._sdk
        self._sdk = None
        if sdk is None:
            return

        async def _aclose() -> None:
            aclose = getattr(sdk, "aclose", None)
            if callable(aclose):
                result = aclose()
                if asyncio.iscoroutine(result) or isinstance(result, asyncio.Future):
                    await result
                return
            close = getattr(sdk, "close", None)
            if callable(close):
                close()

        future = _submit_future(_aclose)
        try:
            future.result(timeout=5)
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False

    # -- create --------------------------------------------------------------

    def _create_sync(self, kwargs: dict) -> Any:
        model = _validate_model(kwargs.get("model"))
        stream = bool(kwargs.get("stream", False))
        timeout = _resolve_timeout(kwargs.pop("timeout", None), self._timeout)
        prepared = _prepare_kwargs(kwargs, stream=stream)
        prepared["model"] = model
        if stream:
            chunks = _submit_sync(lambda: self._stream_verified(prepared, timeout))
            return _BufferedChunks(chunks)
        return _submit_sync(lambda: self._complete_verified(prepared, timeout))

    async def _complete_verified(self, body: dict, timeout: float | None) -> Any:
        start = time.monotonic()
        model = body.get("model")

        async def run() -> Any:
            sdk = self._sdk_instance()
            completion = await sdk.chat.completions.create(**body)
            completion_id = getattr(completion, "id", None)
            if not completion_id:
                raise NearE2eeReceiptError(
                    "near-e2ee: completion carried no id; no receipt to verify"
                )
            await _verify_receipt(sdk, completion_id)
            return completion

        try:
            if timeout is not None:
                completion = await asyncio.wait_for(run(), timeout)
            else:
                completion = await run()
        except asyncio.TimeoutError:
            log.error(
                "near-e2ee completion failed model=%s stream=False elapsed=%.2fs",
                model,
                time.monotonic() - start,
            )
            raise TimeoutError(
                f"near-e2ee: request timed out after {timeout}s"
            ) from None
        except BaseException:
            log.error(
                "near-e2ee completion failed model=%s stream=False elapsed=%.2fs",
                model,
                time.monotonic() - start,
            )
            raise
        log.info(
            "near-e2ee completion model=%s stream=False signature_kind=provider_tee elapsed=%.2fs",
            model,
            time.monotonic() - start,
        )
        return completion

    async def _stream_verified(self, body: dict, timeout: float | None) -> list[Any]:
        start = time.monotonic()
        model = body.get("model")

        async def run() -> list[Any]:
            sdk = self._sdk_instance()
            stream = await sdk.chat.completions.create(**body)
            chunks: list[Any] = []
            completion_id: str | None = None
            try:
                async for chunk in stream:
                    chunk_id = getattr(chunk, "id", None)
                    if chunk_id:
                        if completion_id is None:
                            completion_id = chunk_id
                        elif chunk_id != completion_id:
                            raise NearE2eeReceiptError(
                                f"near-e2ee: chunk id {chunk_id!r} does not match "
                                f"{completion_id!r}; discarding the stream"
                            )
                    chunks.append(chunk)
            except BaseException:
                try:
                    await _close_stream(stream)
                except BaseException:
                    pass
                raise
            await _close_stream(stream)
            if not completion_id:
                raise NearE2eeReceiptError(
                    "near-e2ee: stream ended without a completion id; no receipt to verify"
                )
            await _verify_receipt(sdk, completion_id)
            return chunks

        try:
            if timeout is not None:
                chunks = await asyncio.wait_for(run(), timeout)
            else:
                chunks = await run()
        except asyncio.TimeoutError:
            log.error(
                "near-e2ee completion failed model=%s stream=True elapsed=%.2fs",
                model,
                time.monotonic() - start,
            )
            raise TimeoutError(
                f"near-e2ee: request timed out after {timeout}s"
            ) from None
        except BaseException:
            log.error(
                "near-e2ee completion failed model=%s stream=True elapsed=%.2fs",
                model,
                time.monotonic() - start,
            )
            raise
        log.info(
            "near-e2ee completion model=%s stream=True signature_kind=provider_tee "
            "chunks=%d elapsed=%.2fs",
            model,
            len(chunks),
            time.monotonic() - start,
        )
        return chunks


# ── the async view Hermes's auxiliary lane receives ──────────────────────────


class _AsyncCompletions:
    def __init__(self, owner: "NearE2eeAsyncClient") -> None:
        self._owner = owner

    async def create(self, **kwargs: Any) -> Any:
        return await self._owner._create(kwargs)


class _AsyncChat:
    def __init__(self, owner: "NearE2eeAsyncClient") -> None:
        self.completions = _AsyncCompletions(owner)


class NearE2eeAsyncClient:
    """Async view over the same sync client; no key, no OpenAI/httpx client."""

    def __init__(self, sync_client: NearE2eeClient) -> None:
        self._sync = sync_client
        self.base_url = sync_client.base_url
        self.chat = _AsyncChat(self)
        self.audio = SimpleNamespace(
            transcriptions=_AsyncRefusingResource("audio.transcriptions")
        )
        self.images = SimpleNamespace(
            edits=_AsyncRefusingResource("images.edits"),
            generations=_AsyncRefusingResource("images.generations"),
        )
        self.embeddings = _AsyncRefusingResource("embeddings")
        self.completions = _AsyncRefusingResource("completions")

    def __repr__(self) -> str:
        return f"<NearE2eeAsyncClient base_url={self.base_url!r}>"

    __str__ = __repr__

    async def _create(self, kwargs: dict) -> Any:
        model = _validate_model(kwargs.get("model"))
        stream = bool(kwargs.get("stream", False))
        timeout = _resolve_timeout(kwargs.pop("timeout", None), self._sync._timeout)
        prepared = _prepare_kwargs(kwargs, stream=stream)
        prepared["model"] = model
        if stream:
            chunks = await self._await_loop(
                lambda: self._sync._stream_verified(prepared, timeout)
            )
            return _AsyncBufferedChunks(chunks)
        return await self._await_loop(
            lambda: self._sync._complete_verified(prepared, timeout)
        )

    async def _await_loop(self, coro_factory) -> Any:
        future = _submit_future(coro_factory)
        return await asyncio.wrap_future(future)

    def close(self) -> None:
        self._sync.close()

    async def aclose(self) -> None:
        self._sync.close()


NearE2eeClient.HERMES_ASYNC_CLIENT = NearE2eeAsyncClient


# ── create_client and the ProviderProfile ────────────────────────────────────


def create_client(**client_kwargs: Any) -> NearE2eeClient:
    """Create the sync E2EE client from Hermes's ``client_kwargs``.

    Tolerates keys Hermes adds over time; picks ``api_key``, validates
    ``base_url`` and ``timeout``, gates the SDK version. Always raises on a
    failure (never returns None) — with ``strict_client`` it propagates.
    """
    api_key = client_kwargs.get("api_key")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError(
            "near-e2ee requires a non-empty api_key (set NEAR_AI_API_KEY or "
            "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY)"
        )
    api_key = api_key.strip()

    base_url = client_kwargs.get("base_url")
    if base_url is not None:
        normalized = str(base_url).strip().rstrip("/")
        if normalized != BASE_URL:
            raise ValueError(
                f"near-e2ee only serves {BASE_URL}; refusing base_url={base_url!r}"
            )

    timeout = _resolve_timeout(client_kwargs.get("timeout"), None)
    _check_sdk_version()
    return NearE2eeClient(api_key=api_key, timeout=timeout)


class NearE2eeProfile(ProviderProfile):
    """The Hermes provider profile: E2EE v4 only, in-process, fail closed."""

    def create_client(self, **client_kwargs: Any) -> Any:
        return create_client(**client_kwargs)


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
