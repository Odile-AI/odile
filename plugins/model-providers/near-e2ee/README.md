# near-e2ee — NEAR AI E2EE v4 inference provider for Hermes

`near-e2ee` is a Hermes **model-provider plugin** (`kind: model-provider`). It
sends every chat completion through NEAR AI's E2EE v4 protocol using the
official `nearai-inference-sdk` (`nearai-inference-sdk==0.5.0`): the SDK verifies
the gateway and model TEE attestations before sending, encrypts the whole
request body to the model enclave, decrypts the reply and authenticates the
stream end. The adapter returns nothing to Hermes — no assistant text, no
reasoning text, no tool-call delta, no `finish_reason` — until
`verify_response()` reports a `provider_tee` receipt for the exact completion
the enclave ran.

It runs **in-process** in the agent's own gateway: no daemon, no port, no local
proxy, no new service and no new credential. The upstream contract is
`docs/architecture/ADR-e2ee-inference.md` (ADR-013) in the Odile repository.

## Install

The plugin sets `python_runtime: external` in `plugin.yaml`: Hermes installs no
Python package for it and runs no dependency-consent prompt. For a general
Hermes install, install the pinned SDK into the Hermes runtime environment
first, then install the plugin from this repository's plugin subdirectory:

```sh
# the Hermes dependency venv (`hermes doctor` prints it as
# `Runtime venv staged (...)`):
VENV="$(hermes doctor | sed -n 's/.*Runtime venv staged (\([^)]*\)).*/\1/p')"
"$HERMES_HOME/tools/uv-0.13.5-linux-x64/uv" pip install --no-config --no-cache \
    --python "$VENV/bin/python" nearai-inference-sdk==0.5.0
hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee
```

- `nearai-inference-sdk==0.5.0` is the exact pin in `plugin.yaml`
  (`python_dependencies`) and the version the plugin's runtime gate requires.
  The wheel requires Python ≥ 3.12 and pulls a wide dependency set
  (`cryptography`, `pyhpke`, `dcap-qvl`, `sigstore`, `wasmtime`, `eth-account`,
  `openai`, `anthropic`, `httpx`, …). It is installed once per machine, not per
  request. On an Odile tenant the signed installer does this step itself, into
  the Hermes dependency venv `$HERMES_HOME/installs/<key>/facts.json` names.
- `hermes plugins install` clones the subdirectory flat into
  `$HERMES_HOME/plugins/near-e2ee/`. Hermes's provider discovery also loads a
  directory placed at `$HERMES_HOME/plugins/model-providers/near-e2ee/` (the
  path the Odile installer writes). Because the manifest declares
  `python_runtime: external`, Hermes installs nothing and asks no dependency
  question; the SDK step above is the only package install.
- The plugin refuses to run against any installed SDK version other than
  `0.5.0`, both at `create_client()` and at request time.

## Configure

```yaml
model:
  default: "deepseek-ai/DeepSeek-V4.1-Flash-1214"
  provider: "near-e2ee"
  base_url: "https://cloud-api.near.ai/v1"

auxiliary:
  transient_retries: 0
  vision:
    provider: "near-e2ee"
    model: "Qwen/Qwen3-VL-30B-A3B-Instruct"
  # pin every auxiliary task you enable the same way:
  # compression, approval, review, mcp, title_generation, … → provider: near-e2ee
```

Put the NEAR API key in the environment as **`NEAR_AI_API_KEY`** (checked
first) or as **`HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`** (the variable an
existing Odile tenant already carries). The plugin holds no key at rest, writes
no key to disk, and never logs it.

- `base_url` is route resolution only; the transport is the SDK. It must be
  `https://cloud-api.near.ai/v1` (a trailing slash is accepted). Any other
  `base_url` is refused by `create_client()` with an error — it cannot redirect
  the plugin to plaintext.
- **Model set — measured seed plus catalog-derived eligibility.** The provider
  id stays `near-e2ee`; the display label is **NEAR AI (E2EE)**. The seed
  (`SEED_MODELS`, also `fallback_models`) is the 11 canonical TEE-attested
  E2EE chat ids measured on 2026-12-29:
  `deepseek-ai/DeepSeek-V4.1-Flash-1017`,
  `deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated`,
  `deepseek-ai/DeepSeek-V4.1-Flash-1214`,
  `deepseek-ai/DeepSeek-V4.1-Flash-1214-abliterated`,
  `moonshotai/kimi-k3.1-pro`, `moonshotai/kimi-k3.1-pro-abliterated`,
  `Qwen/Qwen3.6-35B-A3B-FP8`, `Qwen/Qwen3.8-27B`,
  `Qwen/Qwen3.8-27B-abliterated`, `Qwen/Qwen3-VL-30B-A3B-Instruct`,
  `z-ai/glm-5.3-flash`. 10 returned `provider_tee` on 2026-12-29;
  `z-ai/glm-5.3-flash` passed on 2026-12-25 and was transiently overloaded
  that day. Beyond the seed, `fetch_models()` reads NEAR's public
  `GET https://cloud-api.near.ai/v1/model/list?limit=100` (no key, no prompt)
  and accepts a canonical `modelId` only when `metadata.providerType ==
  "vllm"`, `metadata.attestationSupported is True`, `metadata.isReady is not
  False`, `"text"` is in both output and input modalities, every input
  modality is `text` or `image`, and `metadata.supportedFeatures` is a
  non-empty list. Over the 2026-12-29 catalog that predicate yields the same
  11 ids; it excludes the 5 non-chat endpoints (FLUX image-out, whisper
  audio-in, embedding, reranker, privacy-filter) and the 2 third-party ids
  (`moonshotai/kimi-k3` on chutes, `z-ai/glm-5.3` on tinfoil — the SDK's E2EE
  gate is `providerType == vllm` in 0.5.0 and 0.6.0). Any catalog or parse
  failure returns `None` so Hermes merges with `fallback_models` (the seed).
  Hermes's own provider-catalog disk cache is the cache; the plugin writes no
  new disk file and keeps a last-known-good set in process memory only.
  Aliases, case folds and prefixes are never accepted (`model_aliases={}`,
  `discover_models()` returns `None`, and `x-no-aliasing: true` is sent by
  the SDK).
- **Allowlist gate:** `_validate_model` accepts a seed id with no network, or
  an id in the last-known-good catalog set; on a miss it refreshes the public
  catalog once with a bounded timeout and re-checks. An id outside the seed
  still raises `ValueError` before any SDK object is constructed or any
  inference request is sent (a failed catalog fetch refuses an id outside the
  seed and still accepts a seed id). The SDK remains the per-request gate:
  it verifies gateway and model attestations under `e2ee=True` and the
  adapter returns nothing until `verify_response()` reports `provider_tee`.
- **Fixed-catalog picker and server gate (on a Hermes that declares
  `ProviderProfile.fixed_catalog`):** the plugin sets `fixed_catalog: True` on
  its profile — only when the installed Hermes's `ProviderProfile` dataclass
  declares that field, so the same plugin bytes still load on stock Hermes.
  When it is declared, the model picker shows only the `near-e2ee` row and
  offers no "Add provider", "Add custom model…" or typed-id row, the
  model-visibility dialog offers no "Add provider" or custom-model add row,
  and `/api/model/set` (main and auxiliary) and `switch_model` refuse any
  other provider or any id outside the provider's resolved model list — the
  same catalog-merged-with-seed list the picker row renders — without writing
  config. On a Hermes that does not declare `fixed_catalog` the plugin ignores
  the field and the plugin-side validation above still applies.
- **No fallback credentials or chains.** Do not write `fallback_providers`,
  `fallback_model`, or a second provider's key.
- **Auxiliary lanes and vision:** pin every `auxiliary.<task>.provider` to
  `near-e2ee` and set `auxiliary.transient_retries: 0` (a retry would bill a
  second request). Never set `auxiliary.vision.base_url`: Hermes treats a task
  `base_url` on a plugin provider by downgrading it to `custom` and building a
  plain OpenAI client to that URL, which is the unencrypted route.
  - Text auxiliary tasks with an explicit provider fail closed when the
    provider yields no client.
  - **Vision caveat on a general Hermes install:** the pinned Hermes
    `_resolve_call_client` vision branch falls back to the `auto` vision order
    (OpenRouter → Nous → DeepInfra) when `near-e2ee` yields no client. If
    `OPENROUTER_API_KEY`, `DEEPINFRA_API_KEY` or Nous auth is present in the
    environment, an image can leave to that aggregator in clear until the
    Hermes-side guard lands. Remove aggregator credentials from the environment
    and keep the plugin available; on an Odile tenant the installer writes none
    and the walk ends with `AuxiliaryClientUnavailable`. Do not claim "every
    lane is E2EE" for the vision lane on a general install before then.
- `reasoning_effort` is removed before the SDK call — top level and inside
  `extra_body` — because NEAR's vLLM rejects that field with HTTP 400. No
  substitute field is sent (a per-model translation needs its own measured
  probe). Keeping `agent.reasoning_effort: "high"` in config is harmless.
- **In-process only.** The default `plugins.isolation` is `in_process`. Under
  `plugins.isolation: host`, Hermes refuses a provider profile that overrides
  `create_client()` (it cannot ship a live SDK client to the plugin host), so
  `near-e2ee` is unavailable and the main lane fails closed with an unknown
  provider rather than falling back to a plain client. Do not run this provider
  under `isolation: host`.

## What fails closed

- **Allowlist gate:** an id outside the seed and the catalog-eligible set
  raises before the SDK is touched and before any inference request.
- **Receipt gate:** the SDK's `verify_response(completion_id)` must return
  `signature_kind == "provider_tee"` and the same completion id. A missing
  receipt, a raising `verify_response()`, a `gateway` receipt or an id mismatch
  raises and emits zero text and zero tool-call deltas. A stream is drained and
  authenticated by the SDK first (missing `encrypted_end`, `chunk_count`
  mismatch, `encrypted_abort`, truncation or a decrypt error raises and discards
  the buffer), then the receipt is checked, and only then are the buffered
  chunks replayed in order.
- **No retry:** `max_retries=0` is passed to the SDK and the adapter never
  retries. A failed receipt may still be a billed request; retrying is the
  caller's explicit new request.
- **`strict_client: True`:** a `create_client()` failure (wrong SDK version,
  wrong `base_url`, empty key, bad timeout) propagates to Hermes instead of
  falling back to the standard plain OpenAI client.
- **Uncovered endpoints:** `audio.transcriptions`, `images.edits`,
  `images.generations`, `embeddings` and `completions` raise a clear
  `NotImplementedError` naming the endpoint and "E2EE v4 does not cover audio
  transcription or image edits". E2EE v4 rejects multipart uploads with HTTP
  400; no request is attempted. Only chat completions are served.
- **Timeouts/cancellation:** a `timeout` bounds create, drain and verify; on
  timeout or cancellation the SDK stream is closed and nothing is emitted.
- **No plaintext rebuild:** the client declares
  `HERMES_SKIP_TRANSPORT_WRAP = True` and `HERMES_ASYNC_CLIENT =
  NearE2eeAsyncClient`; Hermes's auxiliary async wrap returns this plugin's
  async view instead of constructing an `openai.AsyncOpenAI`. The adapter
  itself constructs no `openai`/`httpx`/`anthropic` client and never exposes an
  API key.

## What E2EE v4 hides and what it leaves

E2EE v4 encrypts the whole chat request body — messages, system prompt,
history, tool definitions, tool results and sampling parameters — to the model
enclave's attested key, and encrypts the whole reply with a per-execution key.
The NEAR AI gateway routes ciphertext; it does not read the prompt or the
reply. The adapter adds nothing to the wire: the request body is the SDK's v4
envelope (`model`, `stream`, `encrypted_request`) and no prompt, reply or wire
bytes are written to disk or to a log.

E2EE v4 does **not** hide:

- **Routing metadata:** the outer `model` and `stream`, the outer
  `encrypted_request` ciphertext and its length, the request headers
  `X-Encryption-Version`, `X-Signing-Algo`, `X-Client-Pub-Key`,
  `X-Model-Pub-Key`, `x-no-aliasing`, `X-Key-Mode` when ephemeral mode is on,
  the `Authorization` header carrying the machine's own NEAR key, and the
  response's outer `id`, `object`, `created`, `model`, `service_tier` and
  numeric `usage` fields.
- **Padded sizes and timing:** Padme padding hides the exact plaintext length
  only to a bucket (a 256-byte block up to 4 KiB, 256-byte multiples above).
  Request and response timing, chunk counts and stream duration remain visible;
  a small prompt and a large prompt are distinguishable, and a conversation's
  cadence is visible.
- **Who is talking and when:** the source IP, the time of each request, the API
  key's identity and the request rate. The gateway can correlate requests to
  one key.
- **Replay scope:** replay protection is a cache keyed on the reply key's hash
  and the request nonce, held in memory per proxy process with a 660 s TTL and
  a ±300 s timestamp window. It does not span replicas sharing a KMS key.
- **Key lifetime:** the shipped default mode encrypts to a KMS-derived,
  long-lived model key whose lifetime spans many executions — there is no
  per-request forward secrecy, and a later compromise of that key exposes
  captured requests encrypted to it. NEAR's `model_key_mode="ephemeral"` option
  (a signer per TEE proxy process, rotated on restart, pinned through
  `X-Model-Pub-Key`) shrinks the exposure to one live process but is still not
  per-request forward secrecy. **This plugin ships the default mode**; switching
  to ephemeral is a constructor change that requires measuring every allowlisted
  model in that mode plus `409 stale_model_key` / `503 ephemeral_*` handling.
- **The fact and mode of encryption** (v4 versus plain versus v3) and the error
  shape on failure.
- **Prefix-cache isolation is separate from encryption.** The gateway isolates
  v4 chat traffic per organization by default; this plugin sends no `cache_salt`.
- **Server-side tools:** the plugin never sends `web_context_search`; Hermes's
  own function tools travel inside the encrypted envelope.

The adapter's log lines carry only the model id, the stream flag, the
`signature_kind`, the chunk count and the elapsed time — never the prompt, the
reply, the key or the header set.

## Tests

```sh
/usr/bin/python3 -E -m unittest tests.test_near_e2ee_plugin -v
```

The module is hermetic (no real key, fake SDK) and covers registration and the
profile fields, chunk shaping for text, reasoning and tool calls, the ordering
rule (nothing before the verified receipt), receipt failure/missing/mismatch
and the `gateway` refusal, stream truncation, the allowlist refusal, the
uncovered-endpoint refusal, `strict_client`, transport-wrap flags,
`reasoning_effort` removal and the log-content rule.
