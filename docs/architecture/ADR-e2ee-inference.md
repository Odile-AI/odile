# ADR-013 — `near-e2ee`: E2EE v4 inference through a Hermes model-provider plugin

**Status:** Accepted · 25 December 2026 · Architect · card `t_83ac8dce` (ODL-1082)
**Measured addendum (25 December 2026, answering the verifier's note on
`t_810794d3`):** `Qwen/Qwen3-VL-30B-A3B-Instruct` **is TEE-attested for E2EE v4**
— the model attestation verifies `UpToDate` (TDX quote + Hopper GPU payload,
`dstack-nvidia-0.5.15`) and `verify_response()` returns
`signature_kind == "provider_tee"` for a text prompt, for an image content part,
and in ephemeral mode (SDK 0.5.0, the tenant key). The allowlist is therefore
**three ids**: `deepseek-ai/DeepSeek-V4.1-Flash-1214`, `z-ai/glm-5.3-flash`,
`Qwen/Qwen3-VL-30B-A3B-Instruct`; the vision lane is allowlisted and covered
(§4.3).
**Number:** ADR-013. `docs/architecture/` holds 001–012 (004 `ADR-backup.md`, 005
`ADR-upgrades-and-model.md`, 006 `ADR-account-credential.md`, 007
`ADR-007-destroyed-slug.md`, 008 `ADR-008-gateway-single-owner.md`, 009
`ADR-009-machine-pool.md`, 010 `ADR-010-odile-mobile.md`, 011
`ADR-011-hermes-v1.0.0.md`, 012 `ADR-support-grant.md`); 013 is free and the file
keeps the card's name.
**Answers:** the trust boundary of NEAR E2EE v4 inference, the Hermes
model-provider plugin contract (`near-e2ee`), the fail-closed rules the builder
tests, the tenant config that proves every lane uses the provider, and the
interfaces ODL-1083 / ODL-1084 / ODL-957 build against.
**Binds:** `plugins/model-providers/near-e2ee/` (`plugin.yaml`, `__init__.py`,
`README.md`); `installer/odile_install.py` (`TENANT_CONFIG_TEMPLATE` and the
`plugins:` block, plus the embedded plugin tree and the SDK install);
`templates/config.yaml`; `deploy/image/config.yaml`; ODL-957's
`tools/cut_model.py` and `update/odile_update.py model`.
**Related:** `docs/product/DECISION-near-e2ee-middle-layer.md` (card
`t_810794d3`, option A chosen); `docs/ops/evidence/2026-12-25-near-e2ee-middle-layer/README.md`;
ADR-005 §4 (`docs/architecture/ADR-upgrades-and-model.md` — the direct route, no
Odile proxy); `docs/MVP-V0.1.md` §5, §6.8, §7; `docs/CLAIMS.md` §Inference;
`docs/AGENT-ORG.md` §3; cards ODL-1083, ODL-1084, ODL-1085, ODL-1086, ODL-957.
**Decision owner:** Architect. **No escalation to Savio for this ADR:** no new
provider, no new network path or host (the same `cloud-api.near.ai`, the same
per-user key, the same direct route), no new standing credential, no access-model
change, no price. The one *new public sentence* E1 needs is not this ADR's and
is not approved here — it is Savio's decision on ODL-1085 (§11).
**What this ADR does not change:** the access model (no operator key, no
escrow, no new standing credential on a tenant); ADR-005 §4's direct route (no
Odile service in front of NEAR, no Odile proxy); the three `docs/CLAIMS.md`
§Inference rows (they stay verbatim until Savio answers ODL-1085). **No code, no
secret, no price, no provider change, no access-model change.** The
`docs/MVP-V0.1.md` §6.8 correction itself lands in ODL-1086; §10 states what the
row must read after E1.
**New public sentence — NOT APPROVED (Savio, ODL-1085).** The draft under
review there, quoted here only as the decision's pending copy and never as a
claim:
> "Your prompts are encrypted on your machine and decrypted inside the enclave.
> NEAR AI's gateway sees the request's metadata, not your prompt."

---

## 0. The short answer

1. **The route becomes end-to-end encrypted to the model enclave and keeps every
   other property.** The tenant's `model.provider` moves from `custom` to
   `near-e2ee`, a Hermes model-provider plugin in this repository
   (`plugins/model-providers/near-e2ee/`), in-process in the agent's gateway:
   no daemon, no port, no local proxy, no new credential, no Odile service in
   the line. The prompt the gateway could read in clear is now ciphertext; the
   model enclave still reads it.
2. **The trust boundary moves exactly one quarter-turn.** Before: machine →
   gateway (TLS terminates; prompt, messages, tool definitions and tool results
   visible) → model enclave. After: machine → gateway (ciphertext plus the
   routing metadata it still sees) → model enclave (decrypts, runs, encrypts
   the whole reply with a per-execution key). NEAR AI's gateway is no longer a
   reader of the prompt; it remains a router that sees metadata and can drop,
   refuse or delay. §3 and §3.4 write both down, including everything v4 does
   **not** hide.
3. **The provider id is `near-e2ee`.** `env_vars = ("NEAR_AI_API_KEY",
   "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY")` (a general Hermes user's own key
   first, the tenant's existing key second); `base_url =
   "https://cloud-api.near.ai/v1"` for route resolution only — the transport is
   the SDK, never a plain OpenAI client; `strict_client = True`; in-process only.
4. **The client is a sync adapter over the SDK's async `InferenceClient`.**
   `create_client(**client_kwargs)` returns a sync object whose
   `chat.completions.create(**kwargs)` drives
   `nearai_inference_sdk.InferenceClient(e2ee=True, e2ee_version=4,
   signing_algo="ed25519", max_retries=0)` on one dedicated event-loop thread
   and returns OpenAI-shaped `ChatCompletion` / chunk objects after the receipt
   verifies. The shipped mode is the default KMS-derived model key;
   `model_key_mode="ephemeral"` was measured on
   `deepseek-ai/DeepSeek-V4.1-Flash-1214` and is the documented option, not
   chosen here (§3.4). The SDK is pinned at **`nearai-inference-sdk==0.5.0`**
   and installed by Hermes's install consent gate (general user) or by the
   signed tenant installer (tenant).
5. **The allowlist is fixed, with no discovery and no aliasing.** The admitted
   canonical model ids are `deepseek-ai/DeepSeek-V4.1-Flash-1214`,
   `z-ai/glm-5.3-flash` and `Qwen/Qwen3-VL-30B-A3B-Instruct` (measured
   2026-12-25; the last is the vision lane's model). A request for any other
   model is refused before any request is sent. Two ids that failed
   `policy.model_attestation_required` — `anthropic/claude-opus-4-8`,
   `openai/gpt-5.4` — are named as refused. Adding an id is a measured change,
   not configuration.
6. **Nothing reaches Hermes before the receipt verifies.** No assistant text,
   no reasoning text, no tool-call delta, no `finish_reason` is emitted until
   `verify_response(completion_id)` returns `signature_kind == "provider_tee"`
   for the exact request/response bytes the enclave ran. A stream is buffered
   in memory and replayed only after the authenticated stream end
   (`encrypted_end`, `chunk_count`) and the receipt both verify. A failure,
   a missing receipt, or `signature_kind == "gateway"` raises and emits nothing.
7. **Fail closed, never plaintext.** `strict_client = True` makes a
   client-creation error propagate instead of falling back to the standard
   OpenAI client; the SDK client has `max_retries=0` and the adapter never
   retries; audio transcription and image edits are refused locally (v4 rejects
   multipart uploads with `400 Bad Request`); the vision lane and every
   auxiliary route are pinned to `near-e2ee` by the config keys in §6.
8. **E2EE v4 does not hide metadata.** The gateway still sees `model`,
   `stream`, the request ciphertext's padded size, `X-Model-Pub-Key`,
   `X-Client-Pub-Key`, `X-Key-Mode`, the header set, timing, and the outer
   `id`/`object`/`created`/`model`/`service_tier`/`usage` fields; replay
   protection is per proxy process; the default long-lived model key gives no
   per-request forward secrecy, and the ephemeral option gives a
   process-lifetime key, not per-request. §3.4 lists it all.
9. **The claims deck does not move in this card.** The three §Inference rows
   stay verbatim until Savio answers ODL-1085; the draft sentence in the header
   is flagged, not claimed. §10 states what `docs/MVP-V0.1.md` §6.8's NEAR AI
   row must read after E1; ODL-1086 lands that dated correction.
10. **Reversible in one merge at the repo, one re-cut at the tenant.** Delete
    the plugin directory, revert `model.provider` to `custom` and the
    `custom_providers` block to the template — one merge plus a signed release
    re-cut (installer, manifest, signatures, `odile-verify.pin`). It stops
    being cheap after the first tenant on E1 keeps prompts the gateway no
    longer saw.

---

## 1. The invariants at risk

Each sentence is falsifiable and names what can test it.

1. **I1 — Odile is never in the prompt path** (ADR-005 §4; `docs/CLAIMS.md`
   §Inference row 3: "Your prompts go from your machine to the enclave. They do
   not pass through Odile's servers."). The plugin runs in the tenant's own
   gateway process; nothing on HQ connects to a tenant; no Odile process, port
   or endpoint sits in the line; the SDK calls `cloud-api.near.ai` directly.
   **Preserved** — and it is the reason option A is a plugin and not a service.
2. **I2 — The user is the only keyholder** (R4, D14; `docs/CLAIMS.md` §1). No
   operator key, no escrow, no new standing credential. The provider reads the
   key Hermes resolves from `NEAR_AI_API_KEY` or the tenant's existing
   `HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`; the plugin holds no key at rest,
   writes no file, adds no credential. **Preserved.**
3. **I3 — A prompt leaves the machine only as ciphertext the enclave can read.**
   This is the property E1 exists for. Today it is **false at the gateway**
   (the gateway decrypts TLS and reads the prompt in clear; §2.1). After E1 it
   must be true on every route that can send a prompt: the main turn, the
   vision lane, and every auxiliary task. A single route left on `custom` or on
   an `auto` fallback chain is a false claim, not a partial win.
4. **I4 — There is no local proxy** (`TENANT_CONFIG_TEMPLATE`: "there is no
   local proxy"). A daemon or loopback port would make that sentence false and
   add a second process to protect, supervise and support. **Preserved:** the
   plugin is in-process; `templates/config.yaml`'s sentence stays literally
   true.
5. **I5 — The model attestation is fetchable and checkable** (`docs/CLAIMS.md`
   §Inference row 2). E1 does not remove that surface; it adds the client-side
   check: the SDK verifies the gateway and model attestations **before** sending
   and binds the answer with a `provider_tee` receipt after. No new host is
   contacted.
6. **I6 — No answer and no tool action on an unverified reply.** New in E1 and
   the reason the card is not a thin HTTP wrapper: an agent receives a tool
   call only after the receipt for the bytes the enclave ran verifies. A fail
   anywhere in the chain produces an error, never text and never a tool call.
7. **I7 — No silent fallback to plaintext.** A profile that raises and falls
   back to the standard OpenAI client would send the prompt the old way while
   the config says `near-e2ee`. `strict_client = True` closes that path; the
   adapter constructs no `openai.OpenAI` / `openai.AsyncOpenAI` / `httpx`
   client of its own; the tenant config writes no `fallback_providers` and no
   second provider credential. **Preserved only if every rule in §5 is tested.**
8. **I8 — The claims deck is the only public copy.** The three §Inference rows
   stay verbatim until ODL-1085; no page, template or help file changes in this
   card. **Preserved.**

---

## 2. What is true today (measured 2026-12-25)

### 2.1 Before — the live route

- `TENANT_CONFIG_TEMPLATE` (`installer/odile_install.py:14881` at the
  2026-12-25 head; `templates/config.yaml:42-54`) writes `model.provider:
  "custom"`, `model.base_url: "https://cloud-api.near.ai/v1"`, and a
  `custom_providers` block "Near AI" with `base_url:
  https://cloud-api.near.ai/v1`, `key_env:
  HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY`, `model: {model}`. The template also
  pins `auxiliary.vision.model: Qwen/Qwen3-VL-30B-A3B-Instruct`
  (`VISION_MODEL`, `installer/odile_install.py:414`) and `plugins.enabled: []`
  (`:14967`).
- Hermes builds a plain `openai.OpenAI` client for `custom` and POSTs an
  OpenAI Chat Completions JSON body to `https://cloud-api.near.ai/v1`: no
  `X-Encryption-Version`, no `encrypted_request`, no attestation fetch on the
  request path, no receipt check. **NEAR's gateway decrypts TLS and reads every
  prompt in clear** — system prompt, chat history, memory, tool definitions,
  tool results, sampling parameters. Only the model process sits in its
  enclave. The answer arrives under TLS with no proof it came from an attested
  enclave.

### 2.2 What E2EE v4 works with today

Measured 2026-12-25 with the tenant's existing key and `nearai-inference-sdk`
0.5.0 (evidence:
`docs/ops/evidence/2026-12-25-near-e2ee-middle-layer/README.md`):

- `deepseek-ai/DeepSeek-V4.1-Flash-1214`: gateway + model attestations
  `UpToDate`; the prepared request's outer keys are exactly `model` / `stream` /
  `encrypted_request`; `verify_response()` returns
  `signature_kind = provider_tee`; `model_key_mode="ephemeral"` also works.
- `z-ai/glm-5.3-flash`: passes the same way.
- `anthropic/claude-opus-4-8` and `openai/gpt-5.4`: fail
  `policy.model_attestation_required` — only TEE-attested models can use E2EE.
- `Qwen/Qwen3-VL-30B-A3B-Instruct` (the vision model the template pins),
  measured 2026-12-25 with the same SDK and key: the model attestation
  verifies `UpToDate` (TDX quote + Hopper GPU payload, `dstack-nvidia-0.5.15`);
  a text prompt answered `qwen-e2ee-ok` with `provider_tee`; an image content
  part answered `Red` with `provider_tee`; `model_key_mode="ephemeral"` also
  verifies `provider_tee`. Admitted to the allowlist (§4.3).
- A loopback prototype (`near_v4_shim.py`, the reference harness on this host)
  carried a Hermes prompt and a `terminal` tool roundtrip through the SDK, both
  `provider_tee`; Hermes's `reasoning_effort` was rejected by NEAR's vLLM with
  HTTP 400 and the prototype dropped it. The prototype verified streaming
  receipts **after** forwarding — prototype-only; production holds tool calls
  and text until verification (§5 R1).
- The SDK 0.5.0 wheel's `InferenceClient` (as shipped in 0.5.0): async-only
  (`openai.AsyncOpenAI` + `httpx.AsyncClient` transport); `max_retries=0` by
  default; `verify_response(id)` returns a `VerifiedModelCompletionResult`
  (`signature_kind == "provider_tee"`) or a `VerifiedGatewayCompletionResult`
  (`signature_kind == "gateway"`) and uses the retained encrypted wire bytes;
  its v4 prepared request sets `x-encryption-version: 4`, `x-signing-algo`,
  `x-client-pub-key`, `x-model-pub-key`, `x-no-aliasing: true` and, in
  ephemeral mode, `x-key-mode: ephemeral`; with `e2ee=True` a model without
  model evidence raises `policy.model_attestation_required`.

### 2.3 Hermes hooks in the pin (`odile/v1.0.6`)

| Hook | Where in the pin | What it means here |
|---|---|---|
| `ProviderProfile.create_client()` | `providers/base.py:609`; main agent `agent/agent_runtime_helpers.py:1408` (`create_openai_client` calls it at `:1528`); auxiliary lane `agent/auxiliary_client.py:4978`, called at `:5047` | the one transport seam; consulted by the main turn and the auxiliary lane |
| `strict_client` | `providers/base.py:886`; re-raise in `agent_runtime_helpers.py:1431` and `agent/auxiliary_client.py:4994` | a client-creation error propagates instead of falling back to the standard OpenAI client |
| discovery | `providers/__init__.py:965` `_discover_providers`; `:642` `_plugin_disabled` (applied in `_import_plugin_dir` `:683`) | `$HERMES_HOME/plugins/model-providers/<name>/` loads on the next provider lookup; only `plugins.disabled` vetoes it |
| registration mirrors to auth | `providers/__init__.py:129` `_sync_auth_registry`, called at `:189` and `:994` | an in-process profile is a `PROVIDER_REGISTRY` api-key provider |
| `plugins.isolation` | `hermes_cli/config_defaults.py:1672` (`"in_process"`) | default is in-process |
| host isolation refuses a `create_client` override | `hermes_cli/plugin_host_child.py:704` `_host_unsupported_reason`, message at `:708` | under `isolation: host` the profile is refused; `resolve_provider` raises `Unknown provider 'near-e2ee'` (`hermes_cli/auth.py:1596`) — fail closed, never plaintext |
| install by subdirectory | `hermes_cli/plugins_cmd.py:320` `_resolve_git_url` | `hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee` |
| Python dependency consent gate | `hermes_cli/plugins_cmd_install.py:135` `_install_plugin_python_deps`; `pm/plugin_declarations.py:148` `read_python_declaration` (`:196` reads `python_dependencies`) | `python_dependencies` in `plugin.yaml` is honoured at install |
| async wrapper | `agent/auxiliary_client.py:4456` `_to_async_client`, `:4699` `_route_client`, `:1824` `_maybe_wrap_anthropic` | a sync client **without** `HERMES_SKIP_TRANSPORT_WRAP` / `HERMES_ASYNC_CLIENT` is rebuilt into a plain `AsyncOpenAI` on an `async_mode=True` auxiliary route — a plaintext leak path (§4.6) |
| fallback chains | `agent/auxiliary_client.py:4378` `_try_discovery_chain`, `:4402` `_resolve_auto_route`, `:5250` `_VISION_AUTO_PROVIDER_ORDER`, `:5379` `_vision_auto_route`; `hermes_cli/runtime_provider.py:1353` `_openrouter_fallback` | an un-pinned `auto` auxiliary route can walk to OpenRouter / Nous / DeepInfra — which is why §6 pins every task |
| auxiliary config | `agent/auxiliary_client.py:5900` `_resolve_task_provider_model`, `:5413` `resolve_vision_provider_client`; `hermes_cli/config_defaults.py:720` the `auxiliary:` block | `auxiliary.<task>.provider` selects the provider; `provider: auto` is a sentinel, not a pin |

---

## 3. The prompt path, before and after

### 3.1 Before (today)

```
machine (Hermes gateway, openai.OpenAI client)
   │  HTTPS POST /v1/chat/completions — plain JSON:
   │    model, messages (system prompt, history, memory),
   │    tools (names, descriptions, JSON schemas), tool results, sampling
   ▼
NEAR AI gateway  ── TLS terminates here; reads everything in clear ──┐
   │  plaintext request                                              │
   ▼                                                                 │
model enclave (decrypts, runs, returns) ◄── same order ──────────────┘
   │  plaintext response over TLS; no receipt checked
   ▼
machine  →  Hermes acts on text / tool calls
```

### 3.2 After (with `near-e2ee`)

```
machine (Hermes gateway, near-e2ee sync adapter over the SDK 0.5.0)
   │  1. verify gateway + model attestations (UpToDate) before sending
   │  2. encrypt the whole inner request into a Padme-padded v4 envelope
   │  HTTPS POST /v1/chat/completions — outer body exactly:
   │    model, stream, encrypted_request (hex)   [unknown outer keys 400]
   │    headers: X-Encryption-Version: 4, X-Signing-Algo: ed25519,
   │             X-Client-Pub-Key, X-Model-Pub-Key, x-no-aliasing: true
   │             (in ephemeral mode also: X-Key-Mode: ephemeral)
   ▼
NEAR AI gateway  ── reads metadata only (below); routes ciphertext ──┐
   │                                                                  │
   ▼                                                                  │
model enclave (decrypts inside the TEE, runs, encrypts the whole ─────┘
   reply with a per-execution symmetric key; emits encrypted_end)
   │  3. SDK decrypts; checks chunk_seq, encrypted_end + chunk_count
   │  4. adapter calls verify_response(completion_id)
   │       -> signature_kind == "provider_tee" required, else raise
   ▼
machine  →  Hermes acts on text / tool calls — only after step 4 passes
```

### 3.3 What the gateway still sees

The gateway is a router and must see enough to route. Nothing below is a
prompt, message, tool definition, tool result or sampling option.

| What | Value at the gateway | Why it is visible |
|---|---|---|
| outer `model` | the canonical model id | routing; bound in the request AAD and matched against the inner `model` |
| outer `stream` | `true` or `false` | routing; bound in the AAD and matched against the inner `stream` |
| outer `encrypted_request` | hex of the v4 frame, Padme-padded | the ciphertext; its **length** reveals a Padme bucket, not the prompt |
| `X-Encryption-Version` | `4` | protocol selection |
| `X-Signing-Algo` | `ed25519` (or `ecdsa`) | key/signer selection |
| `X-Client-Pub-Key` | the client's per-request reply key (public) | reply encryption; per-request, not a stable identifier of the person |
| `X-Model-Pub-Key` | the model's key pin (public) | pins the key the client verified in the attestation; in ephemeral mode, the process key |
| `X-Key-Mode` | `ephemeral` when the ephemeral option is on; absent in the shipped default mode | the mode the client requested |
| `x-no-aliasing` | `true` | the SDK's prepared v4 request requires the exact canonical id; it does not alias |
| `Authorization` | the machine's own NEAR API key | the gateway authenticates and bills it; one key per user, unchanged |
| connection metadata | source IP, TLS session, timing | the network path |
| response outer fields | `id`, `object`, `created`, `model`, `service_tier`, numeric `usage` | metadata; the SDK builds output only from the encrypted frames |

### 3.4 What E2EE v4 does not hide

Named so no public sentence (ODL-1085) and no README can read stronger than the
protocol. Sources: NEAR's E2EE v4 guide, the 2026-12-11 announcement, and the
wire protocol specification `docs/e2ee.md` in `nearai/inference-proxy`.

- **Routing metadata:** `model`, `stream`, `X-Model-Pub-Key`,
  `X-Client-Pub-Key`, `X-Key-Mode`, `X-Encryption-Version`,
  `X-Signing-Algo`, `x-no-aliasing`; the outer `id`, `object`, `created`,
  `model`, `service_tier` and numeric `usage` of every response and chunk.
- **Padded sizes and timing:** Padme padding hides the exact plaintext length
  only to a bucket (a 256-byte block up to 4 KiB, 256-byte multiples above),
  and request/response timing, chunk counts and stream duration remain visible.
  A small prompt and a large prompt are distinguishable; a conversation's
  cadence is visible.
- **Who is talking and when:** the machine's IP address, the time of each
  request, the API key's identity, and the request rate. The gateway can
  correlate requests to one key.
- **Per-replica replay protection:** a replay cache keyed on the reply key's
  hash and the request nonce, in memory per proxy process, TTL 660 s with a
  ±300 s timestamp window; it **does not span replicas sharing a KMS key**.
  Replay is deduplicated per proxy process, not fleet-wide.
- **The default long-lived model key's lifetime:** the default mode encrypts to
  a KMS-derived long-lived model key — a key whose lifetime spans many
  executions and is not per request. A later compromise of that key exposes
  captured requests encrypted to it. **The ephemeral-key option**
  (`model_key_mode="ephemeral"`) generates a signer per TEE proxy process at
  startup, rotates it on restart, and the client pins it through
  `X-Model-Pub-Key` and the ephemeral attestation binding. It shrinks key
  exposure to one live process; **it is still not per-request forward
  secrecy** ("a later compromise of the live process key can expose captures
  from that process's lifetime"). NEAR's KMS keys remain the default; ephemeral
  is opt-in and requires the proxy to carry ephemeral signers
  (`503 ephemeral_model_key_unavailable` otherwise; a pin the proxy can no
  longer serve answers `409 stale_model_key` with `x-should-retry: false`).
  **The plugin ships the default mode** (both allowlisted ids were proved
  there); ephemeral was measured on `deepseek-ai/DeepSeek-V4.1-Flash-1214` and
  is the documented option. Switching to it is a constructor change that
  carries a measurement of every allowlisted id in that mode and the 409/503
  handling in §9 — not a config key.
- **The fact and mode of encryption** (v4 vs plain vs v3) and the error shape
  on failure.
- **Prefix-cache isolation is separate from encryption.** The gateway isolates
  v4 chat traffic per organization by default; a per-session `cache_salt`
  inside the encrypted body is the stronger option and is not sent by this
  plugin (no `cache_salt` in the contract).
- **Server-side tools:** `web_context_search` is permitted under v4 on
  streaming `n = 1` requests; the plugin never sends it (Hermes's own function
  tools travel encrypted inside the envelope).
- **What the plugin adds:** the request body the client sends is the SDK's v4
  envelope and nothing else; the adapter never writes the prompt, the reply or
  the wire bytes to disk or a log.

---

## 4. The provider contract

### 4.1 Registration and profile fields

`plugins/model-providers/near-e2ee/` — `plugin.yaml` declares `name: near-e2ee`,
`kind: model-provider`, `version`, `description`, and
`python_dependencies: ["nearai-inference-sdk==0.5.0"]` (an exact pin; no
`pyproject.toml` beside it, so `plugin.yaml` is the one declaration
`read_python_declaration` reads). `__init__.py` calls
`register_provider(profile)` at import. The directory name, the manifest `name`
and the profile `name` are all `near-e2ee`.

| Field | Fixed value | Why |
|---|---|---|
| `name` | `"near-e2ee"` | the provider id in `model.provider`, the plugin directory, the manifest |
| `aliases` | `()` | no second name; nothing short or vendor-ish resolves to it |
| `display_name` | `"NEAR AI (end-to-end encrypted)"` | the picker label; no new public claim |
| `description` | one line naming E2EE v4 to the model enclave | picker subtitle |
| `api_mode` | `"chat_completions"` | the only wire the adapter implements |
| `auth_type` | `"api_key"` | reuses the NEAR key env var; no login flow |
| `env_vars` | `("NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY")` | general Hermes user's own key first; the tenant's existing key second; no `*_BASE_URL` entry |
| `base_url` | `"https://cloud-api.near.ai/v1"` | route resolution and hostname only; the transport is the SDK |
| `strict_client` | `True` | a client-creation error propagates (`providers/base.py:886`) |
| `fallback_models` | the allowlist (§4.3) | the picker can offer only attested ids |
| `model_aliases` | `{}` | no short-name alias to an id |
| `supports_model_listing` | `False` | `fetch_models()` returns `None` without a network call (`providers/base.py:677`) |
| `discover_models()` | returns `None` | Hermes falls back to `fallback_models`; discovery cannot add a model |
| `default_aux_model` | `"z-ai/glm-5.3-flash"` | an allowlisted id for auxiliary tasks that set no model |
| `hidden` | `False` | a listed provider; no gating |
| `supports_streaming` | leave default | an `api_key` profile, not an external-process one |

The plugin **does not** override `normalize_model_id`, does not set
`hostnames` to capture other providers, and does not call `/models` at import or
at request time. `fallback_models` is the one list the picker shows and the
one list the request gate checks.

### 4.2 `create_client()` and the sync adapter

`create_client(**client_kwargs)` tolerates Hermes's changing kwargs (the base
docstring says so) and picks: `api_key` (required, non-empty), `base_url` (if
present, must equal `https://cloud-api.near.ai/v1` after stripping a trailing
slash; anything else raises), `timeout` (optional, seconds). It must raise, not
return `None`, on any failure — with `strict_client = True` the error
propagates.

1. **SDK version gate.** `importlib.metadata.version("nearai-inference-sdk")`
   must equal `0.5.0`; any other version raises before a client is built. A
   crypto client whose compatibility was measured at one version does not run
   another silently.
2. **One dedicated event-loop thread per process.** A daemon thread named
   `near-e2ee` runs one `asyncio` loop, started lazily; every SDK construction
   and every SDK call runs on it via `asyncio.run_coroutine_threadsafe`. The
   calling Hermes thread blocks on the future. The SDK object
   (`InferenceClient(api_key, base_url="https://cloud-api.near.ai/v1",
   e2ee=True, e2ee_version=4, signing_algo="ed25519", max_retries=0)`) is
   constructed **inside** the loop thread. `model_key_mode` is omitted (the
   default KMS-derived model key; the ephemeral option is §3.4). One SDK object
   per sync client; `close()` closes it on the loop and never leaks a thread
   per rebuild.
3. **The client object.** It exposes `base_url` (the string above, because
   Hermes's routing labels read it) and `api_key` is **not** an attribute; its
   `repr`/`str` carry neither the key nor kwargs. It exposes
   `chat.completions.create(**kwargs)` only — plus explicit refusal methods
   for the endpoints it does not serve (§5 U1).
4. **`chat.completions.create(**kwargs)`** — the one entry point, for
   `stream=False` and `stream=True`:
   - `model` must be exactly one of the allowlist strings; any other value
     raises `ValueError` **before** any submission to the loop thread, before any
     SDK object is touched, before any network I/O (§5 A1).
   - `reasoning_effort` is removed — top level and inside `extra_body` when
     `extra_body` is a dict (§4.5).
   - `stream` is honoured; `timeout`, when given, is popped and enforced by the
     adapter (§ below), not forwarded; all other kwargs are passed through
     unchanged to the SDK's async `chat.completions.create` (messages, tools,
     tool_choice, temperature, max_tokens, extra_body, …). The SDK serialises
     the whole inner body into `encrypted_request`.
   - **No retry:** one submission per call; `max_retries=0` is passed to the
     SDK, `with_options(max_retries=…)` is never called, and the adapter never
     loops on a failure. A failed receipt may still be a billed request; the
     plugin does not hide a second one behind a retry.
   - **Non-streaming:** `completion = await client.chat.completions.create(…)`;
     `receipt = await client.verify_response(completion.id)`;
     `getattr(receipt, "signature_kind", None) == "provider_tee"` and
     `getattr(receipt, "id", None) == completion.id` or raise; only then return
     `completion` (an OpenAI `ChatCompletion`, or an object with the same
     fields: `id`, `object`, `created`, `model`, `choices[].message`,
     `choices[].finish_reason`, `usage`).
   - **Streaming:** open the SDK's async stream, then **drain it into a list**
     before yielding anything. Capture `completion_id` from the first chunk's
     `id`. Any exception during the drain (decrypt failure, `encrypted_abort`,
     transport, truncation, missing `encrypted_end` or `chunk_count` mismatch —
     the SDK raises for all of these) discards the buffer and raises. When the
     iterator ends: a missing `completion_id` raises; then
     `receipt = await client.verify_response(completion_id)` must return
     `signature_kind == "provider_tee"` (and the same `id`), else raise. Only
     then yield the buffered `ChatCompletionChunk` objects in order — text,
     reasoning text, tool-call deltas (`delta.tool_calls` with index, id,
     function.name and argument fragments), `finish_reason`, and `usage` when
     the chunk carries it — and end the iterator. **No chunk exists before the
     receipt verifies; a failure yields zero chunks** (§5 R1, R2).
   - **The stream's end is the SDK's authenticated end:** the adapter does not
     synthesise `[DONE]`, a `finish_reason` or a usage chunk; Hermes sees what
     the enclave returned, and an unauthenticated end never yields a chunk.
   - **Timeout / cancellation:** a `timeout` kwarg bounds the whole call
     (create, drain, verify) with `asyncio.wait_for`; a timeout or a cancelled
     iterator closes the SDK stream and raises. A timeout emits nothing.
   - **No content, key or header in logs:** the adapter logs at most the model
     id, stream boolean, HTTP status class, `signature_kind`, chunk count and
     elapsed time. Never the prompt, the reply, `authorization`, the key, the
     request or response bytes, or `client_kwargs`. The key is passed in
     memory, never on an argv, never in a file the plugin writes.

### 4.3 The allowlist — TEE-attested only, no discovery, no aliasing

```
ALLOWLIST = (
    "deepseek-ai/DeepSeek-V4.1-Flash-1214",
    "z-ai/glm-5.3-flash",
    "Qwen/Qwen3-VL-30B-A3B-Instruct",
)
```

- **Exact canonical ids, exact string equality.** No prefix, suffix, case-fold,
  vendor strip or alias. `model_aliases = {}` on the profile; the tenant
  config writes no `model_aliases` entry for these ids; the SDK's v4 request
  carries `x-no-aliasing: true` and binds the outer `model` in the request AAD
  (the SDK sends it; the plugin does not remove or override it).
- **How each id got here (measured 2026-12-25, SDK 0.5.0, the tenant's key):**
  `deepseek-ai/DeepSeek-V4.1-Flash-1214` and `z-ai/glm-5.3-flash` each showed
  gateway + model attestations `UpToDate`, outer keys exactly `model` /
  `stream` / `encrypted_request`, and `verify_response()` =
  `provider_tee`. `Qwen/Qwen3-VL-30B-A3B-Instruct`, the vision lane's model,
  showed a model attestation `UpToDate` (TDX quote + Hopper GPU payload,
  `dstack-nvidia-0.5.15`) and `verify_response()` = `provider_tee` for a text
  prompt, for an image content part, and in `ephemeral` mode. `ephemeral` mode
  was also measured `provider_tee` on `deepseek-ai/DeepSeek-V4.1-Flash-1214`.
- **What is refused (named, so the tests use them):**
  `anthropic/claude-opus-4-8` and `openai/gpt-5.4` — measured to fail
  `policy.model_attestation_required` (the attestation endpoint answers no
  provider supports a report for them). Any other id is refused the same way:
  the gate does not ask NEAR, it raises before the request exists.
- **How an id is added:** by a code change to `ALLOWLIST` whose evidence records
  a measurement of that exact canonical id with the constructor the plugin
  sends (the default mode; if the plugin later switches to ephemeral, the
  switch carries a measurement of every allowlisted id in that mode) — gateway
  and model attestations verified (`UpToDate`) and
  `signature_kind == "provider_tee"` — plus the provider's own attestation
  state. Configuration cannot add one; discovery cannot add one; a switch
  document cannot add one (§7.2).
- **The vision lane is allowlisted.** `Qwen/Qwen3-VL-30B-A3B-Instruct` is the
  third id, so the vision lane's requests are chat completions with an image
  content part inside `encrypted_request` (v4 encrypts the whole body) and are
  covered end to end; the tenant template pins `auxiliary.vision.provider:
  near-e2ee` and `auxiliary.vision.model: Qwen/Qwen3-VL-30B-A3B-Instruct`, so
  the lane resolves to the E2EE transport. If a later vision model is named
  that is not in `ALLOWLIST`, the provider refuses it before any request and
  the lane fails closed rather than sending the image in clear.

### 4.4 The SDK pin and where it is installed

- **Pin:** `nearai-inference-sdk==0.5.0` — exact, because the crypto client's
  behaviour was measured at that version (and `plugin.yaml`'s
  `python_dependencies` asks for upper bounds; an exact pin is the tightest
  one). The plugin's version gate (§4.2 rule 1) refuses any other installed
  version.
- **General Hermes user:** `hermes plugins install
  Odile-AI/odile/plugins/model-providers/near-e2ee` clones the subdirectory
  (`hermes_cli/plugins_cmd.py:320`) and the install consent gate reads
  `python_dependencies` (`hermes_cli/plugins_cmd_install.py:135`;
  `pm/plugin_declarations.py:148`) and installs the pinned wheel into Hermes's
  own Python environment after consent (`--yes-deps` for a headless install).
  Declining leaves the plugin installed but disabled — no plaintext, no E2EE.
- **Odile tenant:** the signed installer embeds
  `plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` with
  sha256 pins (parity checked by `--self-test`), writes them to
  `$HERMES_HOME/plugins/model-providers/near-e2ee/`, and installs
  `nearai-inference-sdk==0.5.0` into the Hermes Python environment that runs
  the gateway (ODL-1084 resolves the interpreter the way Hermes's own launcher
  does and records the path and `pip show` output in its evidence; Hermes
  never auto-installs `python_dependencies`, so the installer must). The
  install is idempotent and asserted by the installer's self-test: a
  converged re-run says `same`.
- **Cost to state, not hide:** the wheel pulls a wide dependency set
  (`cryptography`, `pyhpke`, `dcap-qvl`, `sigstore`, `wasmtime`, `eth-account`,
  `openai`, `anthropic`, `httpx`/`httpx2` and more per its `METADATA`), and
  requires Python ≥ 3.12. It is installed once per machine, not per request.

### 4.5 `reasoning_effort`

Hermes sends `reasoning_effort` from `agent.reasoning_effort` (the tenant
template sets `"high"`); NEAR's vLLM answered HTTP 400 on it in the
measurement. The contract: **the adapter removes `reasoning_effort`** — the
top-level kwarg and a `reasoning_effort` key inside `extra_body` — before the
SDK call, and sends no substitute. A per-model translation (for example
`chat_template_kwargs.enable_thinking`) is allowed **only** after a live probe
records HTTP 200 for that exact model and translation; none is fixed by this
ADR, and the template keeps `agent.reasoning_effort: "high"` so ODL-957's effort
key and models that accept it are unchanged. The test asserts the SDK call
receives no `reasoning_effort` key.

### 4.6 The transport-wrap flags (the plaintext hole a builder does not see)

Hermes's auxiliary lane can ask for an async client (`async_mode=True`). Its
`_to_async_client` (`agent/auxiliary_client.py:4456`, reached from
`_route_client` at `:4699`) rebinds any sync client it does not recognise as
`openai.AsyncOpenAI(api_key=<sync_client.api_key>,
base_url=<sync_client.base_url>)` — **a plain client to
`cloud-api.near.ai/v1`**. `_maybe_wrap_anthropic` (`:1824`) likewise rewrites
an unrecognised client on an Anthropic-speaking endpoint.

The sync client class therefore declares both:

- `HERMES_SKIP_TRANSPORT_WRAP = True` — no wire adapter re-wraps it.
- `HERMES_ASYNC_CLIENT = NearE2eeAsyncClient` — a class whose
  `__init__(sync_client)` returns an async view exposing
  `await chat.completions.create(**kwargs)` that submits the same coroutine to
  the same event-loop thread and applies the same allowlist gate, buffer-then-
  verify ordering and `provider_tee` check. It constructs no OpenAI/httpx/anthropic
  client and never exposes an API key.

With those two class attributes present, `_to_async_client` returns
`async_cls(sync_client)` (the pin's own seam test,
`tests/agent/test_provider_client_seam.py`, pins both flags and the strict-client
behaviour). Without them, a single `async_mode=True` auxiliary call sends the
prompt in clear through `AsyncOpenAI` — so the plugin test asserts the
attributes exist **and** that `_to_async_client` on the plugin's client returns
the near-e2ee async view, not an `AsyncOpenAI`.

---

## 5. The fail-closed rules and the test for each

Each row is a rule the builder implements and a test that can fail. "Before any
request" means before the SDK is called and before any socket is opened. The
receipt rule in one sentence: **no assistant text and no tool-call delta before
`verify_response()` returns `signature_kind == "provider_tee"` for the bytes
the enclave ran.**

| # | Rule | Behaviour on the failure | The test (no real key) |
|---|---|---|---|
| A1 | Model not on the allowlist | `ValueError` before any request; error names the allowlist, not the upstream | `create(model="anthropic/claude-opus-4-8", …)` and `create(model="openai/gpt-5.4", …)` raise; a patched SDK constructor / socket fails the test if reached; a near-miss id raises too |
| A2 | No discovery, no aliasing | `fetch_models()` returns `None` with no network; `discover_models()` returns `None`; `model_aliases == {}`; `fallback_models == ALLOWLIST`; `supports_model_listing is False` | assert the fields and that no `/models` call happens (patch `urllib.request`/socket) |
| R1 | No text and no tool-call delta before the receipt verifies | non-stream: verify before returning; stream: buffer all chunks, verify, then yield in order; `signature_kind == "provider_tee"` required | a fake SDK stream with text + `tool_calls` deltas: assert nothing is yielded until `verify_response` resolves, and the chunk order after; `signature_kind="gateway"` raises and yields zero chunks; a raising `verify_response` yields zero chunks; a missing receipt raises |
| R2 | Stream end is authenticated | truncated stream / missing `encrypted_end` / `chunk_count` mismatch / `encrypted_abort` raises; zero chunks emitted | fake SDK raises mid-stream or on end: `list(create(stream=True))` raises and the partial buffer never reaches Hermes |
| R3 | No plaintext fallback | `strict_client is True`; `create_client` errors propagate; the adapter builds no OpenAI/httpx client; the async view is the plugin's, not `AsyncOpenAI` | profile field assert; mirror `test_provider_client_seam.py` through `create_openai_client` and `_api_key_profile_supplied_client`; assert `_to_async_client(client, model)[0]` is `NearE2eeAsyncClient`; assert no `openai.AsyncOpenAI` / `openai.OpenAI` instantiated (patch) |
| F1 | In-process only | under `plugins.isolation: host` the profile is refused; the provider is then unknown and raises, and the tenant config has no fallback chain | assert `_host_unsupported_reason(profile)` is the non-None string; a config with `model.provider: near-e2ee` and no fallback raises `AuthError` (`Unknown provider 'near-e2ee'`) rather than building a client |
| U1 | Audio transcription and image edits refused | the client has explicit refusal methods on `audio.transcriptions.create`, `images.edits.create`, `images.generations.create`, `embeddings.create`, `completions.create` raising a clear error naming the endpoint and "E2EE v4 does not cover audio transcription or image edits" (v4 rejects multipart uploads with 400); no request is attempted | assert each raises before any SDK call; the message names the endpoint and the reason |
| S1 | SDK version and base URL | `create_client` raises when the installed SDK is not `0.5.0`, when `api_key` is empty, or when `base_url` is not `https://cloud-api.near.ai/v1` | patch `importlib.metadata.version` / pass a wrong `base_url` / empty key: raises |
| E1 | `reasoning_effort` never reaches NEAR's vLLM | top-level and `extra_body` keys removed before the SDK call | fake SDK captures kwargs: no `reasoning_effort`; Hermes-style kwargs with `reasoning_effort="high"` produce 200-shaped call |
| V1 | All lanes resolve to `near-e2ee` | config keys in §6.1; an un-pinned `auto` route is a failure of the card | test renders `TENANT_CONFIG_TEMPLATE` / reads `templates/config.yaml` and asserts the keys; a YAML read asserts no `custom_providers` Near AI entry, no `fallback_providers`, `model.provider == "near-e2ee"`, and `auxiliary.<task>.provider == "near-e2ee"` for every task in the list |
| C1 | No secret, prompt or reply in logs | the adapter logs only model id, stream flag, status class, `signature_kind`, chunk count, elapsed | `assertLogs` around a success and a failure: no key, no prompt text, no reply text, no `authorization` |

---

## 6. The tenant config after E1 and the auxiliary lanes

### 6.1 The keys that prove it

The tenant config after ODL-1084 (the `TENANT_CONFIG_TEMPLATE` replacement;
`templates/config.yaml` and `deploy/image/config.yaml` stay byte-identical to
it):

```yaml
model:
  default: "{model}"
  provider: "near-e2ee"
  base_url: "https://cloud-api.near.ai/v1"

agent:
  reasoning_effort: "high"

auxiliary:
  transient_retries: 0
  vision:
    provider: "near-e2ee"
    model: "Qwen/Qwen3-VL-30B-A3B-Instruct"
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
```

- **No `custom_providers` block** — the Near AI plain entry is gone from the
  template; the only route is the plugin. `model.base_url` stays at NEAR's
  endpoint because it is the same value the profile carries and route
  resolution reads it; `create_client` refuses any other value, so it cannot
  redirect the adapter.
- **`auxiliary.<task>.provider: "near-e2ee"` for every task in the pin's
  `auxiliary:` block** (`hermes_cli/config_defaults.py:720`). The tasks above
  are the whole block that can make a model call (`vision`, `compression`,
  `approval`, `review`, `mcp`, `title_generation`, `memory_query_rewrite`,
  `tts_audio_tags`, `voice_chat`, `triage_specifier`, `kanban_decomposer`,
  `profile_describer`, `goal_judge`, `group_router`, `curator`, `monitor`,
  `background_review`, `moa_reference`, `moa_aggregator`). `model: ""
  (default)` falls to the profile's `default_aux_model` (`z-ai/glm-5.3-flash`,
  allowlisted); `vision.model` is the Qwen id, which is allowlisted and
  measured (§4.3).
- **`auxiliary.transient_retries: 0`** — Hermes's default `2` re-sends a
  transient-failure auxiliary call on the same provider; a request the enclave
  may already have run would be billed twice. The plugin itself never retries
  (§4.2); the config removes Hermes's retry on the auxiliary lane for the same
  reason.
- **No `fallback_providers`, no `fallback_model`, no other provider's key**
  in the tenant environment — so no fallback chain exists for
  `resolve_runtime_with_fallback` (`hermes_cli/runtime_provider.py:1474`) to
  walk.
- **`plugins.enabled: []` stays** (the list the general plugin manager owns)
  and `plugins.disabled` stays empty: model-provider plugins are discovered by
  `providers/__init__.py` and vetoed only by `plugins.disabled`
  (`providers/__init__.py:642`), not by `plugins.enabled`.

### 6.2 Why `auto` is not enough

`auxiliary.<task>.provider` defaults to `"auto"`, which is a sentinel: it walks
to the main provider first, then configured fallbacks, then the discovery chain
(`_try_discovery_chain`, `auxiliary_client.py:4378`), and for vision the
aggregator order `_VISION_AUTO_PROVIDER_ORDER = ("openrouter", "nous",
"deepinfra")` (`:5250`, `_vision_auto_route` `:5379`). On a tenant with no other
key that walk ends with nothing; on a general Hermes user who has an OpenRouter
key, or on any machine where the main provider errors, an un-pinned vision or
auxiliary call can send the prompt or the image to a provider outside the
enclave in clear. Pinning every task to `near-e2ee` is what makes "every lane
is E2EE" a config fact rather than an inference from the main route.

### 6.3 The installer re-run migration (idempotent)

- The managed `model` and `auxiliary` blocks are replaced key by key by the
  existing `merge_block`; owner-added Hermes keys inside the blocks survive.
- **The `custom_providers` block must be removed** on a re-run of an existing
  tenant: an old tenant carries `custom_providers: - name: Near AI …` and
  leaving it would leave a plain route reachable by config drift. Today
  `merge_config` (`installer/odile_install.py:16632`) merges every key in
  `MANAGED_KEYS` (`:387`) from `desired_blocks[key]`; removing the block from
  the template without changing that raises or keeps the old block. ODL-1084
  changes the rule: when the template has no `custom_providers` block the
  installer drops the block it wrote, and a second run says `same`; a config the
  installer never wrote is still replaced wholesale. This is a migration with a
  test: apply twice, compare equal the second time.
- **The plugin directory and the SDK install** are idempotent by content (write
  only on sha256 difference; `pip show` / import check before installing) and
  checked by `--self-test`.
- **Rollback:** re-running an older installer restores the old template (the
  plugin directory may stay; it is inert unless `model.provider` names it).

---

## 7. Interfaces this ADR affects

### 7.1 `installer/odile_install.py` (ODL-1084's card)

- `TENANT_CONFIG_TEMPLATE` (starts at `:14881` at the 2026-12-25 head; pointer
  by symbol, not line, as ADR-005 Revision 13 does): `model.provider` becomes
  `"near-e2ee"`, the `custom_providers` block leaves, `auxiliary` pins every
  task and `transient_retries: 0`, the comments describe the new path truly
  ("there is no local proxy" stays true; the receipt gate is named). The
  `plugins:` block (`:14967`) keeps `enabled: []`, `disabled: []` and its
  `merge_plugins_block` behaviour.
- The installer embeds the plugin tree (`plugin.yaml`, `__init__.py`,
  `README.md`) with sha256 pins, writes it to
  `$HERMES_HOME/plugins/model-providers/near-e2ee/`, and installs
  `nearai-inference-sdk==0.5.0` into the Hermes environment; `--self-test`
  checks parity and the pin.
- `MANAGED_KEYS` / `merge_config` gain the `custom_providers` removal rule
  (§6.3).
- Every tenant-side byte changes, so the release is re-cut and re-signed:
  `tools/recut_release.py`, `installer/odile_install.py.sig`, `release/`,
  `release/manifest.json` and `odile-verify.pin`.
- `templates/config.yaml` and `deploy/image/config.yaml` stay byte-identical
  with the embedded template (`--self-test`); `deploy/image/install-stack.sh`
  installs the SDK if the image installs Hermes before the installer runs.

### 7.2 ODL-957's model-switch document and applier

Today ODL-957's applier writes three keys — `model.default`,
`custom_providers[0].model`, `agent.reasoning_effort` (ADR-005 §4.5) — and its
byte-compatibility test compares against the template's
`custom_providers[0].model`. After E1 that block does not exist. The re-cut
contract:

- **Document:** `model/<slug>.json` schema 1 is unchanged (slug, model,
  optional reasoning_effort, generated_at, notes; the same signature and
  validation). `tools/cut_model.py` additionally refuses to cut a document
  whose `model` is not in the `near-e2ee` `ALLOWLIST` — it reads the constant
  from the repo's `plugins/model-providers/near-e2ee/__init__.py` on HQ (the
  single source), so a switch cannot name a model the provider will refuse.
- **Applier (`odile-update model apply`):** requires `model.provider:
  "near-e2ee"` in the live config (a switch document never reintroduces the
  plain `custom` route; a config still on `custom` is refused and the
  installer re-run is the way onto E1). It writes `model.default`
  (double-quoted, the template's shape) and `agent.reasoning_effort` only when
  the document carries one; it **does not write or require
  `custom_providers[0].model`**; post-checks `model.default` reads back equal;
  a second apply says `same`. Its byte-compatibility test is re-cut against
  the E1 template (`render_tenant_config` with the document's model and
  effort). A document naming a non-allowlisted model that somehow verifies is
  still refused at request time by the plugin before any request — the applier
  check is usability, the provider gate is the control.
- ADR-005 §4.5/§4.6's `custom_providers[0].model` rows are re-cut in the same
  card that lands this (ODL-957's re-cut or a dated correction there).

### 7.3 What it unblocks, and what comes after

- **Unblocks ODL-1083** (the plugin; depends on ODL-1082): it builds the
  directory, the sync client, the allowlist and the tests against §4–§5.
- **Unblocks ODL-1084** (the tenant; depends on ODL-1082 and ODL-1083): it
  implements §6–§7.1 and proves a `provider_tee` turn on the bench.
- **ODL-1085** (Savio, the sentence) is independent and already open; **ODL-1086**
  (the landing: claims row, MVP corrections, privacy page) depends on both
  ODL-1085 and ODL-1084.
- **ODL-957** (A4, blocked) is not unblocked by this card; this ADR fixes the
  interface it must be re-cut against before it runs.

---

## 8. Options: cost, reversibility, privacy-first test

### 8.1 Cost and reversibility

| Option | Shape | Cost | Reversibility | Fails closed |
|---|---|---|---|---|
| **A — Hermes model-provider plugin** (Product Lead's choice, `t_810794d3`) | one directory in this repo, `kind: model-provider`, `create_client()` → sync adapter over the SDK | L (plugin) + M (installer, release cut, bench probe) + S (this ADR); no daemon, no port, no new credential | one merge: delete the plugin dir, revert `model.provider` to `custom` and restore the `custom_providers` block; for a tenant, a release re-cut and re-sign | yes: `strict_client = True`, allowlist gate, receipt gate, no fallback |
| **B — keep the loopback shim** (`near_v4_shim.py` as the product) | a local HTTP server (`aiohttp`) Hermes reaches at loopback; `model.base_url` rewritten to it | the prototype exists; hardening + a second daemon to install, supervise, bind and authenticate on every tenant; the local socket needs its own access control; the template's "no local proxy" becomes false | one merge, but it leaves the daemon, the port and the supervisor behind | yes, if the shim is the only route — but the prototype verifies streaming receipts **after** forwarding tool calls, so it fails R1 until rebuilt |
| **C — upstream into Hermes core** | a PR to the Hermes repository | unbounded and not our release cycle; Hermes's plugin policy puts vendor integrations in standalone plugins; our pin (`odile/v1.0.6`) has no E2EE and moves forward-only | not ours to reverse | n/a — depends on upstream review and a pin move |

### 8.2 The privacy-first test, per option

| Lens | A — plugin | B — loopback shim | C — upstream |
|---|---|---|---|
| **Key custody** | the machine generates a per-request client key in its own process; it encrypts to the model enclave key read from the attestation; the NEAR key is the existing one, read from the env var; no Odile key exists in the path; the plugin holds nothing at rest | same key custody for the NEAR key, plus a second local process holding it in memory and a loopback socket to protect; the prototype has no client auth | same as A if it lands, but the code that holds the key is core's and its pin is not ours |
| **Operator access** | no change: no operator key, no escrow, no grant; the plugin runs as the tenant's own user in the gateway; a support grant still reads the machine, but prompts leave it encrypted | no change at HQ; a new root daemon is one more thing a support grant reads and must know | no change at HQ; no control over upstream policy |
| **Data path** | machine → `cloud-api.near.ai` (ciphertext + metadata) → model enclave; no Odile service, no second process, no port | machine → loopback (plaintext inside the machine) → shim → NEAR (E2EE) → enclave; an extra local hop and a second network surface | the same as A, later, when and if merged |
| **Proof** | gateway + model attestations verified before sending; `provider_tee` receipt verified before any text or tool call; allowlist refuses un-attested models before a request; bench probe records it (ODL-1084) | same SDK receipt in principle; today the shim forwards streamed text before verifying and has no allowlist | depends on upstream review and our pin; not testable here |
| **Reboot / failure / support** | reboot: nothing persisted, next call re-attests; failure: no answer, no tool action, no plaintext fallback; lost key: existing recovery/rebuild; support: unchanged path, prompts still E2EE | the daemon must be supervised and restarted, a stopped shim breaks inference, `model.base_url` can drift to loopback; support must debug a second process | not ours to ship or support |

---

## 9. Failure modes and the control for each

| Failure | What happens | Control |
|---|---|---|
| a model outside the allowlist is requested (config, picker, aux route, switch document) | `ValueError` before any request; error names the allowlist | A1 gate on every `create` and async-view call; `ALLOWLIST` one list |
| attestation stale or failing (gateway or model not `UpToDate`) | the SDK raises before sending; nothing sent, nothing emitted | SDK 0.5.0 default policy; no custom `accepted_tcb_statuses`, no verifier override |
| a non-TEE model is requested (`anthropic/claude-opus-4-8`, `openai/gpt-5.4`) | SDK `policy.model_attestation_required`; the plugin surfaces it; no plaintext retry | allowlist refusal happens earlier; the SDK is the second lock |
| receipt missing, `verify_response` raises, or `signature_kind == "gateway"` | buffer discarded; raise; zero chunks, zero text, zero tool-call deltas | R1: verify before return/yield; `signature_kind == "provider_tee"` and `id` match |
| stream truncated / `encrypted_end` missing / `chunk_count` mismatch / `encrypted_abort` | SDK raises; the adapter discards the buffer; zero chunks | R2: drain-then-verify, no partial emission |
| ephemeral key stale (`409 stale_model_key`), replica without the key (`503 ephemeral_replica_unavailable`), no ephemeral signers (`503 ephemeral_model_key_unavailable`) | not reachable while the plugin ships the default mode; if a later measured change turns on `model_key_mode="ephemeral"`, the call raises — **no automatic replay, no fallback to the default key mode**; the next call re-attests | default mode shipped; `max_retries=0`; no retry loop in the adapter |
| Hermes sends `reasoning_effort` | stripped before the SDK call; the request returns 200 | E1; the template keeps `agent.reasoning_effort` |
| audio transcription or image edit requested | local refusal with a clear message; v4 would answer 400 on multipart anyway; nothing sent | U1 refusal methods; no `audio`/`images` implementation |
| an auxiliary route would fall back to OpenRouter / Nous / DeepInfra, or `_to_async_client` would rebuild an `AsyncOpenAI` | the pin prevents the walk; the async view prevents the rebuild | §6.1 keys; §4.6 flags; `HERMES_ASYNC_CLIENT` |
| the plugin is absent, `plugins.disabled` names it, or `plugins.isolation: host` refuses it | `resolve_provider("near-e2ee")` raises `Unknown provider`; no fallback chain exists on the tenant; no request | R3/F1; the template writes no `fallback_providers` |
| SDK version drift, wrong `base_url`, empty `api_key` | `create_client` raises (strict → propagates); no request | S1 |
| the caller retries a failed turn | the plugin never retries; Hermes's own retry is a new, billable request; a failed receipt may still have been billed — stated, not hidden | `max_retries=0`; `auxiliary.transient_retries: 0`; no auto-replay on 409/503 |
| timeout or cancellation while buffering | SDK stream closed; raise; zero chunks | `asyncio.wait_for`; drain-discard-raise |
| reboot | nothing persisted; attestation cache is process memory; next call re-attests | no disk write in the plugin; SDK caches in memory only |
| installer re-run on an E1 or pre-E1 tenant | managed blocks replaced; `custom_providers` removed; plugin and SDK ensured; second run `same` | §6.3 migration rule; `--self-test` |

---

## 10. What `docs/MVP-V0.1.md` §6.8's NEAR AI row must read after E1

The dated correction lands in **ODL-1086** (this card's `touches` is this file
only; `docs/MVP-V0.1.md` is not edited here). The row in §6.8's "What each
party can see" table today reads:

| Party | Memory | Disk | Prompts | Files | Can log in? |
|---|---|---|---|---|---|
| NEAR AI | — | — | plaintext inside TEE | — | No |

After E1 it must read (the same six columns; the Prompts cell is the one that
moves):

| Party | Memory | Disk | Prompts | Files | Can log in? |
|---|---|---|---|---|---|
| NEAR AI | — | — | ciphertext and routing metadata at the gateway; plaintext inside the model enclave | — | No |

The dated note under the table that ODL-1086 lands, once ODL-1085 is answered
and ODL-1084 is measured, flags the old cell as the record:

> **Dated correction — [the date ODL-1086 lands] (E1, `near-e2ee`).** The NEAR
> AI row above read "plaintext inside TEE" until `near-e2ee` shipped. With
> `near-e2ee` (ODL-1084), the gateway receives the request as ciphertext and
> still sees the routing metadata named in `docs/architecture/ADR-e2ee-inference.md`
> §3.3; the model enclave decrypts and runs the prompt, and the reply is
> authenticated with a `provider_tee` receipt before the agent acts on it. The
> "Odile" row and the "Network observer" row are unchanged; the
> "The user" row is unchanged.

The same ODL-1086 pass carries the dated notes on §5's "Per-response inference
attestation" row (the client-side receipt retires the proxy assumption; the
DECISION's §What we stop doing) and on §7's "Prompts run in a TEE" ladder row
(per-response binding is no longer V0.2). None of these changes a claim row:
`docs/CLAIMS.md` §Inference's three rows stay verbatim until Savio answers
ODL-1085, and the landing follows that answer.

---

## 11. What must not change, and what is Savio's

- **Not changed:** the access model (no operator key, no escrow, no new
  standing credential); ADR-005 §4's direct route (no Odile service in front of
  NEAR; no proxy); the tenant template's "there is no local proxy"; the three
  `docs/CLAIMS.md` §Inference rows; no price, no provider, no secret, no code
  in this card.
- **Savio's:** the new §Inference sentence (ODL-1085, the draft in the header —
  **not approved**); any public copy change; the privacy-page cell "In clear:
  no outside the enclave" stays as it is until ODL-1086 lands against his
  answer.
- **Product Lead's:** the milestone cut and the option-A choice
  (`docs/product/DECISION-near-e2ee-middle-layer.md`); the claims deck text
  once Savio answers.
- **Architect's (this ADR):** the provider id, the allowlist, the fail-closed
  rules, the transport flags, the tenant key set, the installer and ODL-957
  interfaces.

---

## 12. Reversibility of this decision

- **Two-way until the first tenant runs E1.** The plugin directory, the
  template keys and the allowlist are one merge; a tenant reverts by reverting
  `model.provider` and restoring the `custom_providers` block, or by an older
  installer re-run (§6.3).
- **One-way after that in one sense only:** prompts already sent through E1
  were encrypted and the gateway did not read them; reverting does not un-send
  them, and a tenant moved back to `custom` would again send prompts the
  gateway can read. The decision is therefore cheap to withdraw *before* the
  first E1 tenant and a deliberate product change after it (a release re-cut
  and a re-sign either way).
- **The SDK pin is the sharpest edge:** `nearai-inference-sdk==0.5.0` and the
  exact-version gate mean an SDK upgrade is a code change with a new
  measurement, not a dependency bump.

---

## 13. Evidence

- Measured, 2026-12-25: `docs/ops/evidence/2026-12-25-near-e2ee-middle-layer/README.md`
  (plain route; SDK 0.5.0 attestations, outer keys, `provider_tee`, the two
  refusals, `model_key_mode="ephemeral"`; the loopback prototype's Hermes
  prompt and `terminal` tool roundtrip).
- Measured, 2026-12-25 (this card, answering the verifier's note on
  `t_810794d3`; `nearai-inference-sdk==0.5.0` in a throwaway venv, the
  tenant's key, `InferenceClient(e2ee=True, e2ee_version=4,
  signing_algo="ed25519")`): `GET /v1/attestation/report?model=Qwen/Qwen3-VL-30B-A3B-Instruct&provider=near&signing_algo=ecdsa&nonce=<fresh>`
  with `x-no-aliasing: true` returned HTTP 200 with one model attestation
  (`dstack-nvidia-0.5.15`, TDX quote + Hopper GPU payload); the completion
  answered `qwen-e2ee-ok` with `verify_response()` `signature_kind =
  provider_tee` and `tcb_status = UpToDate`; a chat completion carrying an
  image content part answered `Red` with `provider_tee`;
  `model_key_mode="ephemeral"` verified `provider_tee` on the same model.
  `openai/gpt-5.4` on the same endpoint returned HTTP 503 "No provider found
  that supports attestation reports for model: openai/gpt-5.4" and the SDK
  refused the completion.
- `nearai-inference-sdk` 0.5.0 `METADATA`, `nearai_inference_sdk/core/inference_client.py`
  (`InferenceClient`, `verify_response`, `_send_completion`), `core/e2ee_request.py`
  (`x-no-aliasing: true`, the v4 headers), `core/e2ee_v4.py` (`encrypted_end`,
  `chunk_count`, `encrypted_abort`), `types/inference_client.py`
  (`VerifiedModelCompletionResult.signature_kind`, `VerifiedGatewayCompletionResult`).
- NEAR's E2EE v4 guides and wire specification:
  https://docs.near.ai/cloud/guides/e2ee-chat-completions ,
  https://near.ai/blog/e2ee-v4-whole-body-encrypted-inference (2026-12-11),
  `docs/e2ee.md` in `nearai/inference-proxy` (request/response framing, replay
  cache, ephemeral binding, response AAD).
- Pinned Hermes `odile/v1.0.6`: the hooks in §2.3, and
  `tests/agent/test_provider_client_seam.py` (the `create_client` seam,
  `strict_client`, `HERMES_SKIP_TRANSPORT_WRAP`, `HERMES_ASYNC_CLIENT`).
- `installer/odile_install.py` (`TENANT_CONFIG_TEMPLATE` at `:14881`,
  `plugins:` at `:14967`, `MANAGED_KEYS` at `:387`, `merge_config` at `:16632`,
  `VISION_MODEL` at `:414`); `templates/config.yaml:42-54`;
  `docs/architecture/ADR-upgrades-and-model.md` §4.4–§4.6;
  `docs/MVP-V0.1.md` §5, §6.8, §7; `docs/CLAIMS.md` §Inference.
