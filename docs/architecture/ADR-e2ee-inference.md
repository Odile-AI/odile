# ADR-013 — `near-e2ee`: E2EE v4 inference through a Hermes model-provider plugin

**Status:** Accepted · 25 December 2026 · Architect · card `t_83ac8dce` (ODL-1082)
**Measured addendum (25 December 2026, answering the verifier's note on
`t_810794d3`):** `Qwen/Qwen3-VL-30B-A3B-Instruct` **is TEE-attested for E2EE v4**
— the model attestation verifies `UpToDate` (TDX quote + Hopper GPU payload,
`dstack-nvidia-0.5.15`) and `verify_response()` returns
`signature_kind == "provider_tee"` for a text prompt, for an image content part,
and in ephemeral mode (SDK 0.5.0, the tenant key). The allowlist is therefore
**three ids**: `deepseek-ai/DeepSeek-V4.1-Flash-1214`, `z-ai/glm-5.3-flash`,
`Qwen/Qwen3-VL-30B-A3B-Instruct`; the vision lane is allowlisted (§4.3).
**Superseded 2026-12-29 — see the 29 December correction below and §4.3.**
**Correction, 25 December 2026 (verifier round 1 on `t_83ac8dce`):** the
vision model is allowlisted, but the pinned Hermes does **not** fail the vision
lane closed on config alone — `agent/auxiliary_client.py::_resolve_call_client`
falls back to `provider="auto"` (OpenRouter → Nous → DeepInfra) when the pinned
provider yields no client. §6.2 states the measured behaviour, the two controls
(the tenant writes no aggregator credential; a Hermes-side guard card) and the
general-user caveat; §5 V1 is split into V1a (config + env) and V1b (the
guard's test). Three factual corrections ride the same round: §4.4 (a declined
consent aborts the install; `hermes plugins install` lands flat) and §7.2
(ODL-957's `models:` / `discover_models` / `x-no-aliasing` items move to the
provider profile).
**Correction, 27 December 2026 (ODL-1095, recording ODL-1084's shipped
manifest at the Hermes pin `d654ed7c`).** `plugins/model-providers/near-e2ee/plugin.yaml`
declares `python_runtime: external`: Hermes installs no Python package for the
plugin and runs no dependency-consent prompt (`pm/plugin_declarations.py:97`
`PythonDeclaration.external` → `install_requirements == ()`,
`installs_packages == False`). Without the flag the planner workspace-solves
`nearai-inference-sdk==0.5.0` against `ruamel.yaml==0.18.16`, disables the
plugin and rebuilds a clean venv without the SDK (`Unknown provider
'near-e2ee'`); with it `venv_is_current` is True and a `hermes chat` turn
returns `provider_tee`. §4.1, §4.4 and §7.1 are re-cut; the old §4.4
consent-gate paragraph is marked superseded, and the plugin's SDK version gate
(§4.2 rule 1) still refuses any installed version but `0.5.0`.
**Correction, 29 December 2026 (ODL-1106, recording the Product Lead's decision
`t_a9c6055b`, option A — `docs/product/DECISION-near-e2ee-model-set.md`).**
The provider label becomes **`NEAR AI (E2EE)`** (provider id `near-e2ee`
unchanged), and the fixed three-id allowlist is replaced by **catalog-derived
eligibility over a measured 11-id seed**: a model is eligible iff it is in the
measured seed (`SEED_MODELS`, the offline floor and `fallback_models`; 11
canonical ids, §4.3) or passes NEAR's public `/v1/model/list` predicate
(`providerType == "vllm"`, `attestationSupported`, chat-capable), read through
Hermes's provider-catalog path. §4.1, §4.3, §5 A1/A2, §9, §11 and §13 are
re-cut; §2.2's 2026-12-25 measurement stands as history with a dated pointer
to the 2026-12-29 sweep. **The trust gate is unchanged** — SDK gateway + model
attestation verification per request, the `provider_tee` receipt before any
text or tool call, no retry, no plaintext fallback. No claim, price,
access-model or provider change.
**Number:** ADR-013. `docs/architecture/` holds 001–012 (004 `ADR-backup.md`, 005
`ADR-upgrades-and-model.md`, 006 `ADR-account-credential.md`, 007
`ADR-007-destroyed-slug.md`, 008 `ADR-008-gateway-single-owner.md`, 009
`ADR-009-machine-pool.md`, 010 `ADR-010-odile-mobile.md`, 011
`ADR-011-hermes-v1.0.0.md`, 012 `ADR-support-grant.md`); 013 is free and the file
keeps the card's name.
**Answers:** the trust boundary of NEAR E2EE v4 inference, the Hermes
model-provider plugin contract (`near-e2ee`), the fail-closed rules the builder
tests, the tenant config that pins every lane to the provider (and the one lane
the pin does not close alone, §6.2), and the interfaces ODL-1083 / ODL-1084 /
ODL-957 build against.
**Binds:** `plugins/model-providers/near-e2ee/` (`plugin.yaml`, `__init__.py`,
`README.md`); `installer/odile_install.py` (`TENANT_CONFIG_TEMPLATE` and the
`plugins:` block, plus the embedded plugin tree and the SDK install);
`templates/config.yaml`; `deploy/image/config.yaml`; ODL-957's
`tools/cut_model.py` and `update/odile_update.py model`.
**Related:** `docs/product/DECISION-near-e2ee-middle-layer.md` (card
`t_810794d3`, option A chosen); `docs/ops/evidence/2026-12-25-near-e2ee-middle-layer/README.md`;
ADR-005 §4 (`docs/architecture/ADR-upgrades-and-model.md` — the direct route, no
Odile proxy); `docs/MVP-V0.1.md` §5, §6.8, §7; `docs/CLAIMS.md` §Inference;
`docs/AGENT-ORG.md` §3; cards ODL-1083, ODL-1084, ODL-1085, ODL-1086, ODL-957,
and the vision guard card `t_931413f9`.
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
   chosen here (§3.4). The manifest declares `python_runtime: external` so
   Hermes installs no package for the plugin and leaves the runtime venv alone
   (§4.1); the SDK is pinned at **`nearai-inference-sdk==0.5.0`** and installed
   into the Hermes runtime environment by the signed tenant installer (tenant)
   or by the general Hermes user before the first turn (§4.4). The plugin's own
   version gate still refuses any installed version but `0.5.0`.
5. **The model set is a measured 11-id seed plus catalog-derived eligibility,
   with no aliasing.** The seed (`SEED_MODELS`, the offline floor and
   `fallback_models`, §4.3) holds the 11 canonical NEAR E2EE chat ids measured
   on 2026-12-29; a model is also eligible iff NEAR's public catalog
   (`GET https://cloud-api.near.ai/v1/model/list?limit=100`) marks it
   `providerType == "vllm"`, `attestationSupported` and chat-capable (the same
   11 ids today), read through Hermes's provider-catalog path (1 h cache,
   `fallback_models` on failure). A request for any other model is refused
   before any request is sent. Two ids that failed
   `policy.model_attestation_required` — `anthropic/claude-opus-4-8`,
   `openai/gpt-5.4` — are named as refused, as are the 2
   `attestationSupported` 3P ids the SDK's `vllm` gate refuses and the 5
   non-chat catalog endpoints. Adding a model to the seed is a measured
   change; a model NEAR lists in its catalog needs no code change. The trust
   gate is unchanged: the SDK verifies gateway and model attestations per
   request and the plugin requires a `provider_tee` receipt before any text
   or tool call.
6. **Nothing reaches Hermes before the receipt verifies.** No assistant text,
   no reasoning text, no tool-call delta, no `finish_reason` is emitted until
   `verify_response(completion_id)` returns `signature_kind == "provider_tee"`
   for the exact request/response bytes the enclave ran. A stream is buffered
   in memory and replayed only after the authenticated stream end
   (`encrypted_end`, `chunk_count`) and the receipt both verify. A failure,
   a missing receipt, or `signature_kind == "gateway"` raises and emits nothing.
7. **Fail closed, never plaintext — with one measured exception in the pin.**
   `strict_client = True` makes a client-creation error propagate instead of
   falling back to the standard OpenAI client; the SDK client has
   `max_retries=0` and the adapter never retries; audio transcription and image
   edits are refused locally (v4 rejects multipart uploads with `400 Bad
   Request`); every auxiliary task is pinned to `near-e2ee` by the config keys
   in §6.1. **The vision lane is not closed by the pin alone:** when the pinned
   provider yields no client, the pin's `_resolve_call_client` walks the
   aggregator order (OpenRouter → Nous → DeepInfra). On a tenant the walk ends
   in `AuxiliaryClientUnavailable` because the installer writes no aggregator
   credential (asserted); on a general Hermes user with an aggregator key it
   sends the image to the aggregator in clear until the guard card's fork
   commit lands. §6.2 states the control, the residual and why
   `auxiliary.vision.base_url` must never be set.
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
   an `auto` fallback chain is a false claim, not a partial win. The pin makes
   this true for the main and text-auxiliary lanes through `strict_client` and
   the explicit-provider rule; the vision lane needs the control in §6.2 (an
   aggregator credential in the environment defeats the config pin) — the
   claim is not made for the vision lane on a general Hermes user until the
   guard lands.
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
   second provider credential. **Preserved only if every rule in §5 is tested**
   — including V1b, the vision guard's test, which is red on the pin (§6.2).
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

**Dated pointer, 29 December 2026.** The 2026-12-25 measurements above are
history on the three-id allowlist the ADR originally admitted. The current
model set is §4.3's rule (a measured 11-id seed plus catalog-derived
eligibility); the 2026-12-29 all-models sweep is
`docs/ops/evidence/2026-12-29-e2ee-all-models/README.md` and
`README-abliterated.md` (`results.json`, `abliterated-results.json`,
`model-list-2026-12-29.json`): 65 catalog models, 18 `attestationSupported`
(16 `vllm` + 2 3P), 11 chat candidates, 10 returned `provider_tee` on
2026-12-29 and `z-ai/glm-5.3-flash` returned `provider_tee` on 2026-12-25 and a
transient HTTP 429 on 2026-12-29.

### 2.3 Hermes hooks in the pin (`odile/v1.0.6`)

Pin read: the constants `HERMES_BRANCH = "odile/v1.0.6"` and `HERMES_COMMIT =
8c27bbbb313d81e103d155748a7186166a96909c` in `installer/odile_install.py`
(`HERMES_VERSION_PREFIX = "Hermes Agent v1.0.6"`); `deploy/image/install-stack.sh`
carries the same three as `EXPECTED_VERSION`, `HERMES_BRANCH`, `HERMES_COMMIT`.
Every file this ADR cites is
byte-identical at that commit and at the branch ref
`d5b7476554b388074bd440802ccfc9ac4303fbc5` (`git diff` over
`agent/auxiliary_client.py`, `providers/__init__.py`, `providers/base.py`,
`hermes_cli/plugins_transaction.py`, `hermes_cli/plugins_cmd.py`,
`hermes_cli/plugins_cmd_install.py`, `hermes_cli/config_defaults.py` and
`hermes_cli/plugin_host_child.py` is empty).

| Hook | Where in the pin | What it means here |
|---|---|---|
| `ProviderProfile.create_client()` | `providers/base.py:609`; main agent `agent/agent_runtime_helpers.py:1408` (`create_openai_client` calls it at `:1528`); auxiliary lane `agent/auxiliary_client.py:4978`, called at `:5047` | the one transport seam; consulted by the main turn and the auxiliary lane |
| `strict_client` | `providers/base.py:886`; re-raise in `agent_runtime_helpers.py:1431` and `agent/auxiliary_client.py:4994` | a client-creation error propagates instead of falling back to the standard OpenAI client |
| discovery | `providers/__init__.py:965` `_discover_providers`; `:642` `_plugin_disabled` (applied in `_import_plugin_dir` `:683`); `:543` `_user_plugins_dir`, `:554-558` `_installed_plugins_dir`, `:607-632` `_scan_home_layer` | two destinations load on the next provider lookup: `$HERMES_HOME/plugins/model-providers/<name>/` (the tenant installer's write) and the **flat** `$HERMES_HOME/plugins/<name>/` — `hermes plugins install` clones flat, "NOT under `model-providers/`", and `_scan_home_layer` imports a flat dir declaring `kind: model-provider`; only `plugins.disabled` vetoes either |
| registration mirrors to auth | `providers/__init__.py:129` `_sync_auth_registry`, called at `:189` and `:994` | an in-process profile is a `PROVIDER_REGISTRY` api-key provider |
| `plugins.isolation` | `hermes_cli/config_defaults.py:1672` (`"in_process"`) | default is in-process |
| host isolation refuses a `create_client` override | `hermes_cli/plugin_host_child.py:704` `_host_unsupported_reason`, message at `:708` | under `isolation: host` the profile is refused; the main lane raises `Unknown provider 'near-e2ee'` (`hermes_cli/auth.py:1596`) — fail closed on the main lane; the vision lane's walk is §6.2 |
| install by subdirectory | `hermes_cli/plugins_cmd.py:320` `_resolve_git_url` | `hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee` clones the subdirectory **flat** into `$HERMES_HOME/plugins/near-e2ee/` |
| Python dependency consent gate | `hermes_cli/plugins_transaction.py:29-43` `publish_plugin(require_consent=True)`; `hermes_cli/plugins_cmd.py:920` `_default_on`; `plugins_cmd_install.py:135` `_install_plugin_python_deps`, `:588-598`; `pm/plugin_declarations.py:97` `PythonDeclaration.external`, `:148` `read_python_declaration` (`:196` reads `python_dependencies`) | the hook exists, but the shipped manifest declares `python_runtime: external`: `PythonDeclaration.external` makes `install_requirements == ()` and `installs_packages` False, so `hermes plugins install` asks no dependency question and installs nothing (measured at the pin `d654ed7c`, ODL-1084); the plugin's own SDK gate (§4.2 rule 1) refuses any version but `0.5.0`. **Without the flag** (pre-ODL-1084), a default-on `kind: model-provider` plugin ran the consent gate before publication and honoured `python_dependencies`; a decline (or a headless run without `--yes-deps`) raised `PluginOperationError("Install declined: … Nothing was installed.")`, `--no-deps` was refused, and at the pin `d654ed7c` the planner workspace-solved `nearai-inference-sdk==0.5.0` against `ruamel.yaml==0.18.16`, disabled the plugin and rebuilt a clean venv without the SDK (`Unknown provider 'near-e2ee'`) |
| async wrapper | `agent/auxiliary_client.py:4456` `_to_async_client`, `:4699` `_route_client`, `:1824` `_maybe_wrap_anthropic` | a sync client **without** `HERMES_SKIP_TRANSPORT_WRAP` / `HERMES_ASYNC_CLIENT` is rebuilt into a plain `AsyncOpenAI` on an `async_mode=True` auxiliary route — a plaintext leak path (§4.6) |
| fallback chains | `agent/auxiliary_client.py:4378` `_try_discovery_chain`, `:4402` `_resolve_auto_route`, `:5250` `_VISION_AUTO_PROVIDER_ORDER`, `:5379` `_vision_auto_route`; `hermes_cli/runtime_provider.py:1353` `_openrouter_fallback` | an un-pinned `auto` auxiliary route can walk to OpenRouter / Nous / DeepInfra — which is why §6.1 pins every task |
| **vision auto-walk (the hole §6.2 closes)** | `agent/auxiliary_client.py:7109` `_resolve_call_client`, vision branch `:7118-7131`; `:5037-5040` the no-key return; `:5114-5118` the unknown-provider return; `:5293` `_resolve_strict_vision_backend` | when the pinned vision provider yields no client (plugin absent / `plugins.disabled` / `isolation: host`, **or** no NEAR key), the branch calls `resolve_vision_provider_client(provider="auto", …)` and walks main → OpenRouter → Nous → DeepInfra; the text branch raises instead (`:7139-7155`). Measured on the pin: with the §6.1 keys and `OPENROUTER_API_KEY` set, the route is `openrouter` (§6.2) |
| `base_url` is not a control | `agent/auxiliary_client.py:5836` `_preserve_provider_with_base_url`; `:5960-5962` `_resolve_task_provider_model` | an `auxiliary.vision.base_url` downgrades the plugin provider to `custom` and builds a plain `openai.OpenAI` client to `cloud-api.near.ai/v1` — never set it (§6.2) |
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
  **The plugin ships the default mode** (the ids measured on 2026-12-25 were
  proved there); ephemeral was measured on `deepseek-ai/DeepSeek-V4.1-Flash-1214`
  and is the documented option. Switching to it is a constructor change that
  carries a measurement of every seed id in that mode and the 409/503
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
`kind: model-provider`, `python_runtime: external`, `version`, `description`,
and `python_dependencies: ["nearai-inference-sdk==0.5.0"]` (an exact pin; no
`pyproject.toml` beside it, so `plugin.yaml` is the one declaration
`read_python_declaration` reads). **`python_runtime: external` is
load-bearing:** `pm/plugin_declarations.py:97` (`PythonDeclaration.external`)
makes `install_requirements == ()` and `installs_packages` False, so Hermes
installs nothing for the plugin, leaves the Hermes runtime venv alone, and runs
no Python-dependency consent prompt on `hermes plugins install`. The
`python_dependencies` pin remains the manifest's statement of what the plugin
needs; the plugin's own SDK version gate (§4.2 rule 1) still refuses any
installed version but `0.5.0`, both at `create_client()` and at request time.
Measured on the pinned Hermes `d654ed7c` (2026-12-27, ODL-1084): without the
flag the plugin manager workspace-solved `nearai-inference-sdk==0.5.0` against
`ruamel.yaml==0.18.16`, disabled the plugin and rebuilt a clean venv without the
SDK (`Unknown provider 'near-e2ee'`); with the flag `venv_is_current` is True
and a `hermes chat` turn returns `provider_tee`. `__init__.py` calls
`register_provider(profile)` at import. The directory name, the manifest `name`
and the profile `name` are all `near-e2ee`.

| Field | Fixed value | Why |
|---|---|---|
| `name` | `"near-e2ee"` | the provider id in `model.provider`, the plugin directory, the manifest |
| `aliases` | `()` | no second name; nothing short or vendor-ish resolves to it |
| `display_name` | `"NEAR AI (E2EE)"` | the picker label; no new public claim; the provider id stays `near-e2ee` (correction below, 2026-12-29) |
| `description` | one line naming E2EE v4 to the model enclave | picker subtitle |
| `api_mode` | `"chat_completions"` | the only wire the adapter implements |
| `auth_type` | `"api_key"` | reuses the NEAR key env var; no login flow |
| `env_vars` | `("NEAR_AI_API_KEY", "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY")` | general Hermes user's own key first; the tenant's existing key second; no `*_BASE_URL` entry |
| `base_url` | `"https://cloud-api.near.ai/v1"` | route resolution and hostname only; the transport is the SDK |
| `strict_client` | `True` | a client-creation error propagates (`providers/base.py:886`) |
| `fallback_models` | the 11-id measured seed (`SEED_MODELS`, §4.3) | the offline floor; the picker's curated list when the catalog fails or before a live answer; every id is measured or an attested chat candidate |
| `model_aliases` | `{}` | no short-name alias to an id |
| `supports_model_listing` | `True` | `fetch_models()` is overridden (§4.3): one public catalog GET and the eligibility predicate; with `False` the base returns `None` without a network call (`providers/base.py:677`) |
| `fetch_models()` | override `fetch_models(*, api_key=None, base_url=None, timeout=8.0)` → `GET https://cloud-api.near.ai/v1/model/list?limit=100`, §4.3 predicate; `None` on any failure | the one catalog read; public, no API key, no prompt data; Hermes merges it with `fallback_models` (§4.3) |
| `discover_models()` | returns `None` | Hermes falls back to `fallback_models` when the live catalog is empty; discovery adds no model |
| `fixed_catalog` | `True` when the installed `ProviderProfile` declares the field; absent on a Hermes without it | generic field, default `False` (Hermes fork): the picker offers only this provider and the server gate accepts only an id in the provider's resolved model list (§4.3); `near-e2ee` sets it true only where the dataclass field exists, so the same bytes load on stock Hermes |
| `default_aux_model` | `"z-ai/glm-5.3-flash"` | a seed id for auxiliary tasks that set no model |
| `hidden` | `False` | a listed provider; no gating |
| `supports_streaming` | leave default | an `api_key` profile, not an external-process one |

**Correction, 29 December 2026 (ODL-1106, recording the Product Lead's decision
`t_a9c6055b`):** the `display_name` row read `"NEAR AI (end-to-end encrypted)"`
until this amendment; the label is now `"NEAR AI (E2EE)"`, and the provider id,
directory name, manifest `name` and `model.provider` are unchanged
(`near-e2ee`). Hermes's refusal line — which interpolates `display_name` —
therefore reads "NEAR AI (E2EE) rejected the request…". The same amendment
replaces the three-id allowlist with §4.3's rule (measured 11-id seed plus
catalog-derived eligibility) and adds the generic `fixed_catalog` field.

The plugin **does not** override `normalize_model_id`, does not set `hostnames`
to capture other providers, and sends no catalog request at import or on a seed
id. The one catalog read is `fetch_models()`'s public `GET https://cloud-api.near.ai/v1/model/list?limit=100`
— without the API key or any prompt data, and no `/models` request at import.
The picker shows, and the request gate checks, the provider's **resolved model
list**: the seed plus the catalog-eligible ids from `fetch_models` (Hermes's
provider-catalog merge), never `fallback_models` alone. Hermes's
provider-catalog path is the cache of record
(`$HERMES_HOME/provider_models_cache.json`, 1 h TTL, stale-while-revalidate,
`fallback_models` on failure); the plugin keeps a last-known-good eligible set
in process memory only and writes no disk file. `fallback_models` (the seed) is
the offline floor: what the picker shows when the catalog fails and what
`_validate_model` always accepts.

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
   - `model` must be an eligible id (§4.3) — a seed id, or a catalog-eligible
     id (on a seed miss the catalog is refreshed once, bounded, before
     refusing); any other value raises `ValueError` **before** any submission
     to the loop thread, before any SDK object is touched, before any
     inference network I/O (§5 A1). The gate is unchanged; the only network
     call a refusal can make is the one public catalog GET on a seed miss.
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

### 4.3 The model set — measured seed plus catalog-derived eligibility

**The rule (Product Lead decision, 29 December 2026, `t_a9c6055b`, option A;
`docs/product/DECISION-near-e2ee-model-set.md`).** A model is eligible through
`near-e2ee` iff it is in the **measured seed** — the offline floor and
`fallback_models` — **or** NEAR's public catalog lists it and it passes the
predicate below. The seed is not a ceiling: a model NEAR lists later becomes
usable without a code change or a release.

```
SEED_MODELS = (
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
```

**The 11 ids, measured** (SDK 0.5.0, `e2ee=True` v4, ed25519, the tenant's key):
10 returned `provider_tee` on 2026-12-29; `z-ai/glm-5.3-flash` returned
`provider_tee` on 2026-12-25 and a transient HTTP 429 `service_overloaded` on
2026-12-29 (ODL-1089).

| id | measurement |
|---|---|
| `deepseek-ai/DeepSeek-V4.1-Flash-1017` | `provider_tee`, 2026-12-29 |
| `deepseek-ai/DeepSeek-V4.1-Flash-1017-abliterated` | `provider_tee`, 2026-12-29 |
| `deepseek-ai/DeepSeek-V4.1-Flash-1214` | `provider_tee`, 2026-12-25 and 2026-12-29 |
| `deepseek-ai/DeepSeek-V4.1-Flash-1214-abliterated` | `provider_tee`, 2026-12-29 |
| `moonshotai/kimi-k3.1-pro` | `provider_tee`, 2026-12-29 |
| `moonshotai/kimi-k3.1-pro-abliterated` | `provider_tee`, 2026-12-29 |
| `Qwen/Qwen3.6-35B-A3B-FP8` | `provider_tee`, 2026-12-29 |
| `Qwen/Qwen3.8-27B` | `provider_tee`, 2026-12-29 |
| `Qwen/Qwen3.8-27B-abliterated` | `provider_tee`, 2026-12-29 |
| `Qwen/Qwen3-VL-30B-A3B-Instruct` | `provider_tee`, 2026-12-25 and 2026-12-29 (text, image and ephemeral on 2026-12-25) |
| `z-ai/glm-5.3-flash` | `provider_tee`, 2026-12-25; HTTP 429 `service_overloaded` (transient), 2026-12-29 |

- **Catalog-derived eligibility.** `NearE2eeProfile.fetch_models(*, api_key=None, base_url=None, timeout=8.0)` — the §4.1 override — sends `GET https://cloud-api.near.ai/v1/model/list?limit=100` (public: no API key is sent, no prompt or reply data) and keeps a catalog entry iff **all** of:
  - `metadata.providerType == "vllm"`;
  - `metadata.attestationSupported is True`;
  - `metadata.isReady is not False`;
  - `"text" in architecture.outputModalities`;
  - `"text" in architecture.inputModalities`;
  - `set(architecture.inputModalities) <= {"text", "image"}`;
  - `metadata.supportedFeatures` is a non-empty list;
  - canonical `modelId` only.

  Hermes may pass the resolved key as the `api_key` kwarg; the override ignores
  it and sends no `Authorization` header. Any fetch, parse or shape failure
  returns `None`; Hermes then falls back to `fallback_models` (the seed). The
  one new request is a public GET to the same host the gateway already contacts
  on every inference call; it carries the machine's IP and time, no key, no
  prompt and no reply data — no new host, no credential, no Odile service.
- **The predicate over the 2026-12-29 snapshot (65 catalog models).** It yields
  exactly the 11 seed ids: the 16 `providerType: vllm` + `attestationSupported`
  endpoints split into these 11 chat candidates and 5 non-chat endpoints.
  `attestationSupported` is true on 18; the other 2 are 3P, below.
- **Cache.** Hermes's provider-catalog path is the cache: a 1 h TTL
  (`_PROVIDER_MODELS_CACHE_TTL = 3600`), stale-while-revalidate (serve the
  stale row and refresh in a daemon thread; up to
  `_PROVIDER_MODELS_STALE_SERVE_MAX`), a 60 s TTL for a curated fallback row
  (`_PROVIDER_MODELS_FALLBACK_TTL`), and `fallback_models` on failure — one
  file at `$HERMES_HOME/provider_models_cache.json` (`hermes_cli/models.py`
  `provider_model_ids`, `cached_provider_model_ids`, `probe_profile_catalog`,
  `merge_profile_catalog`). The plugin writes **no new disk file**; it keeps
  the last-known-good eligible set in process memory only (gone at reboot).
- **The fixed-catalog gate (§4.1 `fixed_catalog`).** On a Hermes that declares
  the field, the picker and the server gate (`/api/model/set` for main and
  auxiliary, `switch_model`) read the provider's **resolved model list** — the
  same list `/api/model/options` renders for `near-e2ee` (the catalog merge:
  live eligible ids plus `fallback_models`, through Hermes's provider-catalog
  cache) — never a hard-coded three and not `fallback_models` alone. When the
  resolved list is the seed floor only the seed is accepted. A refused pick
  writes nothing (`model.provider` and `model.default` unchanged).
- **Exact canonical ids, exact string equality.** No prefix, suffix, case-fold,
  vendor strip or alias. `model_aliases = {}` on the profile; the tenant
  config writes no `model_aliases` entry for these ids; the SDK's v4 request
  carries `x-no-aliasing: true` and binds the outer `model` in the request AAD
  (the SDK sends it; the plugin does not remove or override it).
- **What is excluded, stated not hidden:**
  - the **2 `attestationSupported` 3P ids** — `moonshotai/kimi-k3` (chutes) and
    `z-ai/glm-5.3` (tinfoil): the SDK's `supports_near_model_attestation` gate
    requires `providerType == vllm` and `attestationSupported`
    (`nearai_inference_sdk/core/cloud_api.py:77`; with `e2ee=True` a non-match
    raises `policy.model_attestation_required`) in both **0.5.0 and 0.6.0**; no
    `near-e2ee` list can make them usable without an SDK change;
  - the **5 non-chat `vllm` endpoints** the predicate excludes:
    `black-forest-labs/FLUX.2-klein-4B` (outputs image),
    `openai/whisper-large-v3` (input audio),
    `Qwen/Qwen3-Embedding-0.6B` (outputs embedding),
    `Qwen/Qwen3-Reranker-0.6B` (no `supportedFeatures`), and
    `openai/privacy-filter` (no `supportedFeatures`; probed HTTP 400 "Endpoint
    not found");
  - **aliases** (`x-no-aliasing: true`), and any id NEAR's catalog does not
    carry. `anthropic/claude-opus-4-8` and `openai/gpt-5.4` — measured to fail
    `policy.model_attestation_required` on 2026-12-25 — remain named refusals
    for the tests.
- **How a model becomes usable** (replaces "how an id is added"): a model is
  usable when it is in the seed, or when NEAR lists it in its public catalog
  and it satisfies the predicate — no code change, no configuration, no
  discovery document and no release. Adding an id to the **seed** (the offline
  floor and the picker's outage fallback) is a code change whose evidence
  records a measurement of that exact canonical id with the constructor the
  plugin sends (gateway and model attestations `UpToDate`,
  `signature_kind == "provider_tee"`); a seed miss may cost one public catalog
  GET before a refusal; a catalog-eligible id is then still subject to the SDK
  gate. Configuration, `discover_models()` and a switch document cannot add a
  model to the seed.
- **The vision lane's model is in the seed.** `Qwen/Qwen3-VL-30B-A3B-Instruct`
  is a seed id, so a vision request the plugin handles is a chat completion
  with an image content part inside `encrypted_request` (v4 encrypts the whole
  body) and is covered end to end; the tenant template pins
  `auxiliary.vision.provider: near-e2ee` and `auxiliary.vision.model:
  Qwen/Qwen3-VL-30B-A3B-Instruct`. While the plugin is present, a vision model
  that is not eligible (§4.3) raises in `chat.completions.create` before any
  request. **Eligibility is not the same as the lane failing closed when the
  plugin is unavailable:** the pin's vision branch then walks the aggregator
  order (§6.2) — the measured behaviour, the controls and the guard card are
  there.
- **The trust gate is unchanged.** The catalog only pre-filters what the picker
  offers and what `_validate_model` refuses early. Every request still goes
  through the SDK's `e2ee=True` path: gateway and model attestation
  verification under the default TCB policy (`UpToDate`) before sending; the
  plugin requires `signature_kind == "provider_tee"` with the matching id
  before any text or tool call; `max_retries=0`, no retry in the adapter, no
  plaintext fallback. A catalog entry that is wrong cannot make a request work
  or go in clear: the SDK is the gate and refuses a model it cannot attest
  before any prompt is sent.

### 4.4 The SDK pin and where it is installed

- **Pin:** `nearai-inference-sdk==0.5.0` — exact, because the crypto client's
  behaviour was measured at that version. `plugin.yaml` declares it under
  `python_dependencies` beside `python_runtime: external`; the plugin's version
  gate (§4.2 rule 1) refuses any other installed version.
- **General Hermes user:** the manifest sets `python_runtime: external`, so
  `hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee`
  clones the subdirectory (`hermes_cli/plugins_cmd.py:320` `_resolve_git_url`)
  **flat** into `$HERMES_HOME/plugins/near-e2ee/` — the pin's own comment:
  "`hermes plugins install` clones a plugin — flat, one directory per plugin,
  NOT under `model-providers/`" (`providers/__init__.py:554-558`). Discovery
  imports a flat directory that declares `kind: model-provider` too
  (`_scan_home_layer`, `:607-632`), and Hermes's provider discovery also loads
  a directory at `$HERMES_HOME/plugins/model-providers/near-e2ee/`. It installs
  **with no dependency prompt and no package install**: `PythonDeclaration.external`
  (`pm/plugin_declarations.py:97`) makes `install_requirements == ()` and
  `installs_packages` False, so the consent gate does not run. The user installs
  the pinned SDK into the Hermes runtime environment **before the first turn** —
  the exact step ODL-1084's plugin README states:

  ```sh
  # the Hermes dependency venv (`hermes doctor` prints it as
  # `Runtime venv staged (...)`):
  VENV="$(hermes doctor | sed -n 's/.*Runtime venv staged (\([^)]*\)).*/\1/p')"
  "$HERMES_HOME/tools/uv-0.13.5-linux-x64/uv" pip install --no-config --no-cache \
      --python "$VENV/bin/python" nearai-inference-sdk==0.5.0
  hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee
  ```

  That `pip install` is the only package install; it pulls the wheel's wide
  dependency set (next bullet) once per machine. The README carries this step,
  the §6.2 general-user vision caveat (no "every lane is E2EE" claim for the
  vision lane until the guard lands; upstream Hermes does not carry the guard),
  the in-process note (§4.6), and a plain warning never to set
  `auxiliary.vision.base_url` (it downgrades the provider to `custom`, §6.2).
  The plugin refuses to run against any installed SDK version other than
  `0.5.0`, at `create_client()` and at request time.

  **Superseded 2026-12-27 (ODL-1095):** the paragraph below recorded the
  pre-ODL-1084 contract, when the manifest carried `python_dependencies` without
  `python_runtime: external`. On the shipped manifest none of it runs: no
  `--yes-deps` line exists, no consent prompt is shown and no decline can abort
  the install.

  > A model-provider plugin is default-on
  > (`hermes_cli/plugins_cmd.py:920` `_default_on`), so
  > `publish_plugin(require_consent=True)` runs `_install_plugin_python_deps`
  > before publication (`hermes_cli/plugins_transaction.py:29-43`), which reads
  > `python_dependencies` (`pm/plugin_declarations.py:148`) and installs the
  > pinned wheel into Hermes's own Python environment after consent (`hermes
  > plugins install --yes-deps …` for a headless run). **A decline — or a
  > headless run without `--yes-deps` — aborts the install:** it raises
  > `PluginOperationError("Install declined: … Nothing was installed.")` before
  > publication (`plugins_transaction.py:36-43`); nothing is installed, and the
  > user retries with `--yes-deps`. `--no-deps` is refused outright for an
  > active model-provider with Python dependencies
  > (`hermes_cli/plugins_cmd_install.py:588-598`). The plugin's README carries
  > the `--yes-deps` line, the general-user caveat from §6.2 (no "every lane is
  > E2EE" claim for the vision lane until the guard lands), and a plain warning
  > never to set `auxiliary.vision.base_url` (it downgrades the provider to
  > `custom`, §6.2).
- **Odile tenant:** the signed installer embeds
  `plugins/model-providers/near-e2ee/{plugin.yaml,__init__.py,README.md}` with
  sha256 pins (parity checked by `--self-test`), writes them to
  `$HERMES_HOME/plugins/model-providers/near-e2ee/` (both destinations are
  discovered; this is the installer's own write), and installs
  `nearai-inference-sdk==0.5.0` into the Hermes dependency venv the pinned
  Hermes launcher activates — the environment `installs/<key>/facts.json`
  names — using the pinned `uv` under `$HERMES_HOME/tools` and verifying the
  installed version after (ODL-1084's evidence records the path and `pip show`
  output). The install is idempotent and asserted by the installer's self-test:
  a converged re-run says `same`. Hermes installs nothing for the plugin
  (`python_runtime: external`), so the installer is the one place a tenant's SDK
  comes from.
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
  the same event-loop thread and applies the same eligibility gate (§4.3),
  buffer-then-verify ordering and `provider_tee` check. It constructs no
  OpenAI/httpx/anthropic client and never exposes an API key.

With those two class attributes present, `_to_async_client` returns
`async_cls(sync_client)` (the pin's own seam test,
`tests/agent/test_provider_client_seam.py`, pins both flags and the strict-client
behaviour). Without them, a single `async_mode=True` auxiliary call sends the
prompt in clear through `AsyncOpenAI` — so the plugin test asserts the
attributes exist **and** that `_to_async_client` on the plugin's client returns
the near-e2ee async view, not an `AsyncOpenAI`.

---

## 5. The fail-closed rules and the test for each

Each row is a rule a builder implements and a test that can fail (A1–C1 are
ODL-1083's; V1a is ODL-1084's; V1b is the guard card's, red on the pin). "Before any
request" means before the SDK is called and before any socket is opened. The
receipt rule in one sentence: **no assistant text and no tool-call delta before
`verify_response()` returns `signature_kind == "provider_tee"` for the bytes
the enclave ran.**

| # | Rule | Behaviour on the failure | The test (no real key) |
|---|---|---|---|
| A1 | Model not eligible (§4.3): an unknown id, an alias, a 3P id, a non-chat catalog id, or an id outside the seed when the catalog fetch fails | `ValueError` before any SDK call; error names the eligible set, not the upstream; a seed miss may cost one public catalog GET before the refusal; a catalog-eligible id is then still subject to the SDK gate | `tests/test_near_e2ee_plugin.py`: `create(model="anthropic/claude-opus-4-8", …)`, `create(model="openai/gpt-5.4", …)`, an alias of an eligible id, a 3P id (`moonshotai/kimi-k3`, `z-ai/glm-5.3`), a non-chat catalog id (`Qwen/Qwen3-Reranker-0.6B`) and an unknown id with the catalog fetch failing each raise; a patched SDK constructor / socket fails the test if reached; a near-miss id raises too |
| A2 | `discover_models()` returns `None`, no aliasing, and the catalog read is public and seed-gated | `discover_models()` returns `None`; `model_aliases == {}`; `fallback_models == SEED_MODELS`; `supports_model_listing is True`; `fetch_models` reads only `https://cloud-api.near.ai/v1/model/list` without an API key or any prompt data, and sends no request at import or on a seed id | `tests/test_near_e2ee_plugin.py`: assert the fields; patch `urllib.request`/socket and assert `fetch_models` calls only that URL with no `Authorization` header and no prompt/body data, no request happens at import or when a seed id validates; `discover_models()` returns `None` |
| R1 | No text and no tool-call delta before the receipt verifies | non-stream: verify before returning; stream: buffer all chunks, verify, then yield in order; `signature_kind == "provider_tee"` required | a fake SDK stream with text + `tool_calls` deltas: assert nothing is yielded until `verify_response` resolves, and the chunk order after; `signature_kind="gateway"` raises and yields zero chunks; a raising `verify_response` yields zero chunks; a missing receipt raises |
| R2 | Stream end is authenticated | truncated stream / missing `encrypted_end` / `chunk_count` mismatch / `encrypted_abort` raises; zero chunks emitted | fake SDK raises mid-stream or on end: `list(create(stream=True))` raises and the partial buffer never reaches Hermes |
| R3 | No plaintext fallback | `strict_client is True`; `create_client` errors propagate; the adapter builds no OpenAI/httpx client; the async view is the plugin's, not `AsyncOpenAI` | profile field assert; mirror `test_provider_client_seam.py` through `create_openai_client` and `_api_key_profile_supplied_client`; assert `_to_async_client(client, model)[0]` is `NearE2eeAsyncClient`; assert no `openai.AsyncOpenAI` / `openai.OpenAI` instantiated (patch) |
| F1 | In-process only | under `plugins.isolation: host` the profile is refused; the main/text lane then raises `AuthError` (`Unknown provider 'near-e2ee'`) and the tenant config has no fallback chain; the vision lane in that state is V1b — on a tenant the walk finds no aggregator credential and ends in `AuxiliaryClientUnavailable`, and the guard makes it raise by code | assert `_host_unsupported_reason(profile)` is the non-None string; a config with `model.provider: near-e2ee` and no fallback raises `AuthError` (`Unknown provider 'near-e2ee'`) rather than building a client on the main lane; V1b covers the vision lane |
| U1 | Audio transcription and image edits refused | the client has explicit refusal methods on `audio.transcriptions.create`, `images.edits.create`, `images.generations.create`, `embeddings.create`, `completions.create` raising a clear error naming the endpoint and "E2EE v4 does not cover audio transcription or image edits" (v4 rejects multipart uploads with 400); no request is attempted | assert each raises before any SDK call; the message names the endpoint and the reason |
| S1 | SDK version and base URL | `create_client` raises when the installed SDK is not `0.5.0`, when `api_key` is empty, or when `base_url` is not `https://cloud-api.near.ai/v1` | patch `importlib.metadata.version` / pass a wrong `base_url` / empty key: raises |
| E1 | `reasoning_effort` never reaches NEAR's vLLM | top-level and `extra_body` keys removed before the SDK call | fake SDK captures kwargs: no `reasoning_effort`; Hermes-style kwargs with `reasoning_effort="high"` produce 200-shaped call |
| V1a | All lanes pinned and the tenant env carries no aggregator credential (ODL-1084) | config keys in §6.1; an un-pinned `auto` route or an aggregator credential in the tenant env is a failure of the card | render `TENANT_CONFIG_TEMPLATE` / read `templates/config.yaml` and assert the keys: no `custom_providers` Near AI entry, no `fallback_providers`, no `auxiliary.vision.base_url`, `model.provider == "near-e2ee"`, `auxiliary.<task>.provider == "near-e2ee"` for every task in the list; and the tenant env the installer writes/updates carries no `OPENROUTER_API_KEY`, no `DEEPINFRA_API_KEY` and no Nous auth (`$HERMES_HOME/auth.json`) |
| V1b | An explicit vision provider never walks the aggregator order (the guard card; **red today**) | with `OPENROUTER_API_KEY` set in the env and `near-e2ee` unavailable (plugin absent from a scratch `HERMES_HOME`, or no NEAR key), `call_llm(task="vision")` / `_resolve_call_client` **raises** `AuxiliaryClientUnavailable` — no OpenRouter client, no request | `tests/test_vision_no_auto_fallback.py` against the pinned checkout, the `tests/test_cron_resume_after_restart.py` pattern (skip when the checkout is absent): scratch `HERMES_HOME` with the §6.1 keys, plugin absent, `OPENROUTER_API_KEY` set — **red on the pin** `8c27bbbb…` (returns `openai.OpenAI` at `https://openrouter.ai/api/v1/`, measured §13), **green once the guard card's re-pin lands**; also `auxiliary.vision.provider: auto` still walks and a configured `auxiliary.vision.fallback_chain` is honoured |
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
  a seed id); `vision.model` is the Qwen id, which is a seed id and
  measured (§4.3).
- **`auxiliary.transient_retries: 0`** — Hermes's default `2` re-sends a
  transient-failure auxiliary call on the same provider; a request the enclave
  may already have run would be billed twice. The plugin itself never retries
  (§4.2); the config removes Hermes's retry on the auxiliary lane for the same
  reason.
- **No `fallback_providers`, no `fallback_model`, no other provider's key —
  and no aggregator credential** (`OPENROUTER_API_KEY`, `DEEPINFRA_API_KEY`,
  Nous auth in `$HERMES_HOME/auth.json`) — in the tenant environment or the
  env file the installer writes. No fallback chain exists for
  `resolve_runtime_with_fallback` (`hermes_cli/runtime_provider.py:1474`) to
  walk, and the pin's vision auto-walk (§6.2) finds no aggregator to end in.
  `--self-test` and V1a assert the absence; this is the tenant's half of the
  vision control until the guard card lands.
- **`auxiliary.vision.base_url` is never written** — a task `base_url`
  downgrades the plugin provider to `custom` and builds a plain
  `openai.OpenAI` client to `cloud-api.near.ai/v1` (§6.2); V1a asserts the
  key is absent.
- **`plugins.enabled: []` stays** (the list the general plugin manager owns)
  and `plugins.disabled` stays empty: model-provider plugins are discovered by
  `providers/__init__.py` and vetoed only by `plugins.disabled`
  (`providers/__init__.py:642`), not by `plugins.enabled`.

### 6.2 Why `auto` is not enough — and the one lane the pin does not fail closed

`auxiliary.<task>.provider` defaults to `"auto"`, which is a sentinel: it walks
to the main provider first, then configured fallbacks, then the discovery chain
(`_try_discovery_chain`, `auxiliary_client.py:4378`), and for vision the
aggregator order `_VISION_AUTO_PROVIDER_ORDER = ("openrouter", "nous",
"deepinfra")` (`:5250`, `_vision_auto_route` `:5379`). Pinning every task to
`near-e2ee` (`§6.1`) is what makes the config explicit — but the pin behaves
differently on the text tasks and on vision when the pinned provider yields no
client.

**Text auxiliary tasks (`task != "vision"`).** An explicit provider with no
client consults only `auxiliary.<task>.fallback_chain` and then raises
`AuxiliaryClientUnavailable` (`agent/auxiliary_client.py:7139-7155`); there is
no aggregator walk. With every task pinned to `near-e2ee` and no
`fallback_chain` / `fallback_providers` written (§6.1), the text lane fails
closed.

**The vision lane is different in the pin — measured 2026-12-25 at the
installer's pin (`HERMES_COMMIT = 8c27bbbb…`, `odile/v1.0.6`).**
`_resolve_call_client` (`:7109`) on its vision branch (`:7118-7131`) calls
`resolve_vision_provider_client(provider=resolved_provider, …)` and, when that
returns `client is None` with `resolved_provider != "auto"` and no
`resolved_base_url`, **calls `resolve_vision_provider_client(provider="auto",
…)`** — `_vision_auto_route` (`:5379`) tries the main provider, then
`_VISION_AUTO_PROVIDER_ORDER = ("openrouter", "nous", "deepinfra")` (`:5250`)
through `_resolve_strict_vision_backend` (`:5293`), which needs only
`OPENROUTER_API_KEY` / Nous auth / `DEEPINFRA_API_KEY`. `client is None` is
reachable in two cases: (a) the plugin is unavailable — absent,
`plugins.disabled`, `plugins.isolation: host` — so `near-e2ee` is unknown
(`_resolve_registry_branch` returns `(None, None)`, `:5114-5118`); (b) the
profile is registered but no NEAR key resolves (`_resolve_api_key_branch`:
`if not api_key: return None, None`, `:5037-5040`). Reproduced at the pin with
only the §6.1 keys, the plugin absent and `OPENROUTER_API_KEY` set:

```
Vision provider near-e2ee unavailable, falling back to auto vision backends
ROUTE effective_provider='openrouter' client=OpenAI base_url=URL('https://openrouter.ai/api/v1/') model='Qwen/Qwen3-VL-30B-A3B-Instruct'
```

**So the pin alone does not make the vision lane fail closed.** What holds,
and what does not:

- **On an Odile tenant** the posture is two parts: (a)
  `auxiliary.vision.provider: near-e2ee` + `auxiliary.vision.model:
  Qwen/Qwen3-VL-30B-A3B-Instruct`, and (b) **no aggregator credential in the
  tenant's Hermes environment** — the installer writes none (§6.1) and
  `--self-test` / V1a assert the absence. With no aggregator credential the
  walk finds nothing and the call ends in `AuxiliaryClientUnavailable`; the
  image is not sent. Stated as what it is: an environment control asserted by
  the installer, not a property of the pin.
- **On a general Hermes user's machine** — the audience of `hermes plugins
  install` — the same config with `OPENROUTER_API_KEY`, Nous auth or
  `DEEPINFRA_API_KEY` present **does send the image to the aggregator in
  clear** (measured above). Until the guard lands, the plugin README carries
  the caveat and "every lane is E2EE" is **not** claimed for the vision lane
  on a general install.
- **The real control is the Hermes-side guard — card `t_931413f9`** (E1,
  assignee builder; depends on this ADR and is linked as a parent of
  ODL-1084): a fork commit on the newest Hermes release branch (ADR-011 §3.6)
  that, in `agent/auxiliary_client.py::_resolve_call_client`'s vision branch,
  replaces the unconditional `resolve_vision_provider_client(provider="auto",
  …)` walk with the text branch's rule — an explicit provider with no client
  consults only `auxiliary.<task>.fallback_chain` (absent in §6.1) and raises
  `AuxiliaryClientUnavailable`; the `auto` walk stays only for `provider:
  auto`. It ships with a Hermes test, the repo test V1b (red at the pin, green
  at the new pin), and the re-pin (`HERMES_COMMIT` in
  `installer/odile_install.py`, `deploy/image/install-stack.sh`, the
  `--self-test` pin assertion). After the guard's pin the tenant's and an
  Odile-fork user's vision lane fails closed by code; upstream Hermes does not
  carry it and this ADR does not promise it does.

- **`auxiliary.vision.base_url` is not a remedy and must never be set.**
  Probed at the pin: a task `base_url` sends `_resolve_task_provider_model`
  down the `base_url` branch (`:5960-5962`), where
  `_preserve_provider_with_base_url` (`:5836`) returns False for a plugin
  provider → `custom`, and the provider builds a plain `openai.OpenAI` client
  to `https://cloud-api.near.ai/v1` — the pre-E1 plaintext route. V1a asserts
  the key is absent from the tenant config.

```
ROUTE effective_provider='custom' client=OpenAI base_url=URL('https://cloud-api.near.ai/v1/') model='Qwen/Qwen3-VL-30B-A3B-Instruct'
```

**Dated note, 2026-12-26 — the guard landed (card `t_931413f9`).** Fork commit
`eb1bc390c3882b63c3059910f2ef18a4f9c8c024` on `odile/v1.0.6` (parent
`bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a`) is the tenant pin: `HERMES_COMMIT`
in `installer/odile_install.py` (with the `--self-test` pin assertion naming
it), `deploy/image/install-stack.sh` and `deploy/image/bench.py`, cut as
release `2026.12.26-1` (committed, not deployed). Measured at the pin: with the
plugin absent and `OPENROUTER_API_KEY` set, an explicit
`auxiliary.vision.provider` raises `AuxiliaryClientUnavailable` and builds no
OpenRouter client; `provider: auto` still walks; a configured
`auxiliary.vision.fallback_chain` is honoured (Hermes-side test 5 passed; V1b
`tests/test_vision_no_auto_fallback.py` red at the pre-guard pin `8c27bbbb`,
green at `eb1bc390`). On this pin the explicit vision lane fails closed by code;
the general-user caveat above described the previous pin.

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
  `README.md`, including the README's general-user external-runtime SDK step)
  with sha256 pins, writes it to
  `$HERMES_HOME/plugins/model-providers/near-e2ee/`, and installs
  `nearai-inference-sdk==0.5.0` into the Hermes dependency venv named by
  `installs/<key>/facts.json`; `--self-test` checks parity and the pin.
- The installer writes no aggregator credential and `--self-test` asserts the
  Hermes env it writes carries no `OPENROUTER_API_KEY`, `DEEPINFRA_API_KEY` or
  Nous auth (§6.1, V1a) — the tenant half of the vision control; the guard
  landed 2026-12-26 (§6.2).
- The release is cut against the **guarded** Hermes pin: the guard card
  (`t_931413f9`, §7.3) re-pins `HERMES_COMMIT` in `installer/odile_install.py`,
  the `--self-test` pin assertion (the `("--branch", HERMES_BRANCH,
  "--commit", HERMES_COMMIT)` check and the `odile/v1.0.6` /
  `Hermes Agent v1.0.6` string checks) and `deploy/image/install-stack.sh`;
  ODL-1084 depends on it and cuts the signatures once.
  **Dated note, 2026-12-27 (ODL-1084, recorded by ODL-1095):** ODL-1084 landed
  this and cut release `2026.12.27-1`; the Hermes commit pin stays at
  `d654ed7cc60942cda64b76f2de542096498b9bdb` (moved by the 2026.12.26-4 cut,
  unchanged here). `HERMES_INSTALL_SHA256` is re-pinned in the same re-cut to
  `3ed57075cda8a8301b3f39347852db0dbaad6fdd9c2f3c92c8719fd7b93cb084` (74,213 B;
  the previous 72,258 B pin was refused by the live host; the diff is output
  rendering only, no new command, URL, `eval` or privilege). The embedded
  `plugin.yaml` carries `python_runtime: external` (sha256
  `598b4d1b3bf44f335f05d6f1cd0bb52f33b6857ead69e7901c36ecae3d2c3c47`), the
  embedded `README.md` carries the external-runtime SDK step (sha256
  `c6bf4834e1a64ca8354e0edfa8f84dcc8b7301ae672d2b9895982edc88ac6d12`), and the
  three plugin file pins live in `NEAR_E2EE_PLUGIN_FILES`; `--self-test` passes
  parity on all three.
- `MANAGED_KEYS` / `merge_config` gain the `custom_providers` removal rule
  (§6.3).
- Every tenant-side byte changes, so the release is re-cut and re-signed:
  `tools/recut_release.py`, `installer/odile_install.py.sig`, `release/`,
  `release/manifest.json` and `odile-verify.pin`.
- The plugin README (shipped in ODL-1084's re-cut) carries the general-user
  contract: `python_runtime: external` and the exact SDK install step (the
  `uv pip install … nearai-inference-sdk==0.5.0` command into the Hermes
  runtime venv, then `hermes plugins install
  Odile-AI/odile/plugins/model-providers/near-e2ee`), the §6.2 vision caveat,
  the in-process note (§4.6), and "never set `auxiliary.vision.base_url`"; it
  carries no `--yes-deps` line (superseded, §4.4).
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
  whose `model` is not eligible under §4.3 — the plugin's rule, not the seed
  alone: a seed id is accepted offline, and a catalog-only id iff it passes
  the same public-catalog predicate (for example `GET https://cloud-api.near.ai/v1/model/list?limit=100`;
  a fetch failure leaves the seed only — the same fail-closed rule as
  `_validate_model`). It reads `SEED_MODELS` and the predicate from
  `plugins/model-providers/near-e2ee/__init__.py` on HQ (the single source) —
  never a hard-coded list or the constant `ALLOWLIST` alone.
- **Applier (`odile-update model apply`):** requires `model.provider:
  "near-e2ee"` in the live config (a switch document never reintroduces the
  plain `custom` route; a config still on `custom` is refused and the
  installer re-run is the way onto E1). It writes `model.default`
  (double-quoted, the template's shape) and `agent.reasoning_effort` only when
  the document carries one; it **does not write or require
  `custom_providers[0].model`**; post-checks `model.default` reads back equal;
  a second apply says `same`. Its byte-compatibility test is re-cut against
  the E1 template (`render_tenant_config` with the document's model and
  effort). A document naming a model not eligible under §4.3 that somehow
  verifies is still refused at request time by the plugin before any request —
  the applier check is usability, the provider gate is the control.
- **ODL-957's DoD bullet 5 is re-cut with the same card.** It also pins the
  TEE-only set *"`models:` names only the pinned model, `discover_models:
  false`, and `x-no-aliasing: true` under `custom_providers[0]`"* — that block
  is removed by E1 (§6.1, §6.3). The three items move to the provider profile:
  `fallback_models` = the seed (§4.3), `supports_model_listing = True` with
  the `fetch_models` catalog override, `discover_models() → None` (no
  discovery document), `model_aliases = {}` (§4.1), and `x-no-aliasing: true`
  is sent by the SDK's v4 request (§3.2, §4.3) — not a config key at all. ODL-957's template-pin DoD item and its byte-compatibility
  test are re-cut against the E1 template (no `custom_providers`; the profile
  is the one list).
- ADR-005 §4.5/§4.6's `custom_providers[0].model` rows are re-cut in the same
  card that lands this (ODL-957's re-cut or a dated correction there).

### 7.3 What it unblocks, and what comes after

- **Unblocks ODL-1083** (the plugin; depends on ODL-1082): it builds the
  directory, the sync client, the eligibility rule and the tests against §4–§5.
- **Unblocks ODL-1084** (the tenant; depends on ODL-1082, ODL-1083 and the
  guard card `t_931413f9`): it implements §6–§7.1, carries V1a, and proves a
  `provider_tee` turn on the bench.
- **The vision guard card `t_931413f9`** (E1, builder; depends on this ADR and
  is a parent of ODL-1084): the Hermes-side guard of §6.2 — a fork commit on
  the newest release branch that makes an explicit unavailable vision provider
  raise `AuxiliaryClientUnavailable` instead of walking the aggregator order,
  its Hermes test, the repo test V1b, and the re-pin (`HERMES_COMMIT`,
  `deploy/image/install-stack.sh`, the `--self-test` pin assertion). Until it
  lands, the tenant posture is §6.2's two-part control and the general-user
  caveat stands. **Dated note, 2026-12-26:** it landed — fork commit
  `eb1bc390c3882b63c3059910f2ef18a4f9c8c024` on `odile/v1.0.6` (parent
  `bd3e2cacecf7754ae5c2ba0d514647d2a8ec732a`), the tenant pin in
  `installer/odile_install.py` (its `--self-test` pin assertion names the
  commit), `deploy/image/install-stack.sh` and `deploy/image/bench.py`,
  release `2026.12.26-1` committed. V1b (`tests/test_vision_no_auto_fallback.py`)
  is red at the pre-guard pin `8c27bbbb` and green at `eb1bc390`, and the
  Hermes-side test passes at the fork commit. The tenant posture is §6.2's
  two-part control plus the code guard; ODL-1084 is unblocked to cut the
  tenant release once against this pin.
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
| **A — Hermes model-provider plugin** (Product Lead's choice, `t_810794d3`) | one directory in this repo, `kind: model-provider`, `create_client()` → sync adapter over the SDK | L (plugin) + M (installer, release cut, bench probe) + S (this ADR) + S (the vision guard card `t_931413f9`: one fork commit and a re-pin); no daemon, no port, no new credential | one merge: delete the plugin dir, revert `model.provider` to `custom` and restore the `custom_providers` block; for a tenant, a release re-cut and re-sign; the guard commit reverts with the pin | yes on the main and text-auxiliary lanes: `strict_client = True`, eligibility gate, receipt gate, no fallback; the vision lane needs the guard (§6.2) |
| **B — keep the loopback shim** (`near_v4_shim.py` as the product) | a local HTTP server (`aiohttp`) Hermes reaches at loopback; `model.base_url` rewritten to it | the prototype exists; hardening + a second daemon to install, supervise, bind and authenticate on every tenant; the local socket needs its own access control; the template's "no local proxy" becomes false | one merge, but it leaves the daemon, the port and the supervisor behind | yes, if the shim is the only route — but the prototype verifies streaming receipts **after** forwarding tool calls, so it fails R1 until rebuilt |
| **C — upstream into Hermes core** | a PR to the Hermes repository | unbounded and not our release cycle; Hermes's plugin policy puts vendor integrations in standalone plugins; our pin (`odile/v1.0.6`) has no E2EE and moves forward-only | not ours to reverse | n/a — depends on upstream review and a pin move |

### 8.2 The privacy-first test, per option

| Lens | A — plugin | B — loopback shim | C — upstream |
|---|---|---|---|
| **Key custody** | the machine generates a per-request client key in its own process; it encrypts to the model enclave key read from the attestation; the NEAR key is the existing one, read from the env var; no Odile key exists in the path; the plugin holds nothing at rest | same key custody for the NEAR key, plus a second local process holding it in memory and a loopback socket to protect; the prototype has no client auth | same as A if it lands, but the code that holds the key is core's and its pin is not ours |
| **Operator access** | no change: no operator key, no escrow, no grant; the plugin runs as the tenant's own user in the gateway; a support grant still reads the machine, but prompts leave it encrypted | no change at HQ; a new root daemon is one more thing a support grant reads and must know | no change at HQ; no control over upstream policy |
| **Data path** | machine → `cloud-api.near.ai` (ciphertext + metadata) → model enclave; no Odile service, no second process, no port | machine → loopback (plaintext inside the machine) → shim → NEAR (E2EE) → enclave; an extra local hop and a second network surface | the same as A, later, when and if merged |
| **Proof** | gateway + model attestations verified before sending; `provider_tee` receipt verified before any text or tool call; the eligibility gate refuses ineligible models before a request; bench probe records it (ODL-1084); the pin's vision auto-walk is a measured residual (§6.2) closed by the guard card | same SDK receipt in principle; today the shim forwards streamed text before verifying and has no eligibility gate | depends on upstream review and our pin; not testable here |
| **Reboot / failure / support** | reboot: nothing persisted, next call re-attests; failure: no answer, no tool action, no plaintext fallback; lost key: existing recovery/rebuild; support: unchanged path, prompts still E2EE | the daemon must be supervised and restarted, a stopped shim breaks inference, `model.base_url` can drift to loopback; support must debug a second process | not ours to ship or support |

---

## 9. Failure modes and the control for each

| Failure | What happens | Control |
|---|---|---|
| a model not eligible (§4.3) is requested (config, picker, aux route, switch document) — an unknown id, an alias, a 3P id, a non-chat catalog id, or an id outside the seed when the catalog fetch fails | `ValueError` before any SDK call; error names the eligible set; a seed miss may cost one public catalog GET before the refusal | A1 gate on every `create` and async-view call; seed ∪ last-known-good catalog-eligible |
| catalog fetch failure or timeout (`GET https://cloud-api.near.ai/v1/model/list`) | the last-known-good set, else the seed — never an empty picker, never an unseeded id; an id outside the seed is refused before the SDK | Hermes provider-catalog path (`fallback_models` on failure, 1 h TTL, stale-while-revalidate); plugin in-memory last-known-good only (no disk file); `_validate_model` refreshes once, bounded, then refuses an unseeded id; `fetch_models` returns `None` on any error |
| an ineligible id is requested (unknown, alias, 3P, non-chat, or outside the seed during a catalog outage) | refusal before the SDK; no request sent | A1; exact canonical string equality; `x-no-aliasing: true` |
| a catalog-listed model is refused by the SDK (attestation missing, stale, or not `providerType == vllm`) | no request sent, nothing emitted; `policy.model_attestation_required` or the stale-attestation error surfaces | SDK 0.5.0 `e2ee=True` gate (`supports_near_model_attestation` requires `providerType == vllm` and `attestationSupported`); the catalog only pre-filters; default TCB policy `UpToDate`; no retry, no plaintext fallback |
| attestation stale or failing (gateway or model not `UpToDate`) | the SDK raises before sending; nothing sent, nothing emitted | SDK 0.5.0 default policy; no custom `accepted_tcb_statuses`, no verifier override |
| a non-TEE model is requested (`anthropic/claude-opus-4-8`, `openai/gpt-5.4`) | SDK `policy.model_attestation_required`; the plugin surfaces it; no plaintext retry | the eligibility gate refuses ids not in the seed or catalog-eligible before any SDK call; the SDK is the second lock |
| receipt missing, `verify_response` raises, or `signature_kind == "gateway"` | buffer discarded; raise; zero chunks, zero text, zero tool-call deltas | R1: verify before return/yield; `signature_kind == "provider_tee"` and `id` match |
| stream truncated / `encrypted_end` missing / `chunk_count` mismatch / `encrypted_abort` | SDK raises; the adapter discards the buffer; zero chunks | R2: drain-then-verify, no partial emission |
| ephemeral key stale (`409 stale_model_key`), replica without the key (`503 ephemeral_replica_unavailable`), no ephemeral signers (`503 ephemeral_model_key_unavailable`) | not reachable while the plugin ships the default mode; if a later measured change turns on `model_key_mode="ephemeral"`, the call raises — **no automatic replay, no fallback to the default key mode**; the next call re-attests | default mode shipped; `max_retries=0`; no retry loop in the adapter |
| Hermes sends `reasoning_effort` | stripped before the SDK call; the request returns 200 | E1; the template keeps `agent.reasoning_effort` |
| audio transcription or image edit requested | local refusal with a clear message; v4 would answer 400 on multipart anyway; nothing sent | U1 refusal methods; no `audio`/`images` implementation |
| a **text** auxiliary route would fall back to OpenRouter / Nous / DeepInfra, or `_to_async_client` would rebuild an `AsyncOpenAI` | an explicit provider with no client consults only `auxiliary.<task>.fallback_chain` and raises `AuxiliaryClientUnavailable` (`:7139-7155`); every task is pinned and no chain exists; the async view prevents the rebuild | §6.1 keys; §4.6 flags; `HERMES_ASYNC_CLIENT`; V1a |
| the **vision** lane's pinned provider yields no client (plugin absent / `plugins.disabled` / `isolation: host`, or no NEAR key) | the pin's `_resolve_call_client` walks `provider="auto"` → OpenRouter → Nous → DeepInfra (`:7124-7128`, `:5250`). On a tenant the walk ends in `AuxiliaryClientUnavailable` because the installer writes no aggregator credential (measured); on a general Hermes user with `OPENROUTER_API_KEY` / Nous / DeepInfra auth the image goes to the aggregator in clear (measured: `effective_provider='openrouter'`) | tenant: §6.1 (no aggregator credential, V1a); both: the guard card `t_931413f9` + V1b; meanwhile the README caveat and no "every lane is E2EE" claim for the vision lane on a general install. **Not** `auxiliary.vision.base_url` (downgrades to `custom`, plain OpenAI to `cloud-api.near.ai`) |
| the plugin is absent, `plugins.disabled` names it, or `plugins.isolation: host` refuses it | main lane: `resolve_provider("near-e2ee")` raises `Unknown provider`, no request; vision lane: the row above | R3/F1; the template writes no `fallback_providers`; §6.2 |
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
- **The 2026-12-29 rule change:** the Product Lead's decision
  (`docs/product/DECISION-near-e2ee-model-set.md`, option A, card
  `t_a9c6055b`, implementing Savio's 06:28Z directive) sets the label
  `NEAR AI (E2EE)` and the model set (measured 11-id seed plus catalog-derived
  eligibility); the Architect owns this ADR-013 amendment (ODL-1106). No claim,
  price, access-model or provider change; the trust gate is unchanged.
- **Architect's (this ADR):** the provider id, the eligible model set (§4.3),
  the fail-closed rules, the transport flags, the tenant key set, the installer
  and ODL-957 interfaces, and the vision-lane control choice (§6.2: the tenant
  env plus the guard card `t_931413f9`, not `auxiliary.vision.base_url`).

---

## 12. Reversibility of this decision

- **Two-way until the first tenant runs E1.** The plugin directory, the
  template keys and the eligibility rule are one merge; a tenant reverts by
  reverting `model.provider` and restoring the `custom_providers` block, or by
  an older installer re-run (§6.3). The seed stays the 11 measured ids, so a
  revert leaves all 11 usable with no catalog call.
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

- Measured, 2026-12-29 (all-models sweep; SDK 0.5.0, `e2ee=True` v4, the Odile
  key): `docs/ops/evidence/2026-12-29-e2ee-all-models/README.md`,
  `README-abliterated.md`, `results.json`, `abliterated-results.json`,
  `model-list-2026-12-29.json` — `GET https://cloud-api.near.ai/v1/model/list?limit=100`
  returned 65 models, `attestationSupported` true on 18 (16
  `providerType: vllm` + 2 3P); the chat predicate yields 11 ids; 10 returned
  `provider_tee` on 2026-12-29 and `z-ai/glm-5.3-flash` returned `provider_tee`
  on 2026-12-25 and a transient HTTP 429 on 2026-12-29; the 2 3P ids failed the
  SDK's `vllm` gate (`APIConnectionError`, `policy.model_attestation_required`);
  `supports_near_model_attestation` requires `providerType == vllm` in 0.5.0
  (`nearai_inference_sdk/core/cloud_api.py:77`) and in 0.6.0 (wheel fetched
  from PyPI 2026-12-29).
- Decision memo: `docs/product/DECISION-near-e2ee-model-set.md` (Option A,
  Product Lead, card `t_a9c6055b`, 2026-12-29; Savio's 06:28Z directive). The
  picker probe behind `fixed_catalog`:
  `docs/ops/evidence/2026-12-29-model-picker-e2ee-only/README.md`
  (`build_model_options_payload`, the two picker buttons, `nous.guest: true`,
  re-measured on the pin `d654ed7c`).
- Pinned Hermes `d654ed7c` provider-catalog path: `hermes_cli/models.py:1709`
  `provider_model_ids`, `:1538` `_profile_live_catalog`, `:1571`
  `probe_profile_catalog`, `:1583` `merge_profile_catalog`, `:1750`
  `_PROVIDER_MODELS_CACHE_TTL = 3600`, `:1754`
  `_PROVIDER_MODELS_STALE_SERVE_MAX`, `:1757`
  `_PROVIDER_MODELS_FALLBACK_TTL = 60`, `:1977` `cached_provider_model_ids`;
  `providers/base.py:644` `fetch_models`, `:677` the `supports_model_listing`
  guard, `:206` `ProviderProfile`.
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
- Measured, 2026-12-27 (ODL-1084, recorded by ODL-1095): on the pinned Hermes
  `d654ed7cc60942cda64b76f2de542096498b9bdb`, the manifest without
  `python_runtime: external` made the planner workspace-solve
  `nearai-inference-sdk==0.5.0` against `ruamel.yaml==0.18.16`, disable the
  plugin and rebuild a clean venv without the SDK (`Unknown provider
  'near-e2ee'`); with the flag `venv_is_current` is True and a real `hermes chat`
  turn returns `provider_tee`. Embedded pins: `plugin.yaml`
  `598b4d1b3bf44f335f05d6f1cd0bb52f33b6857ead69e7901c36ecae3d2c3c47`,
  `__init__.py` `99bb81a20e0c8a7210b085f9629511463376e3bbfc0c0c6ebe8f72a030e06910`,
  `README.md` `c6bf4834e1a64ca8354e0edfa8f84dcc8b7301ae672d2b9895982edc88ac6d12`;
  `HERMES_INSTALL_SHA256`
  `3ed57075cda8a8301b3f39347852db0dbaad6fdd9c2f3c92c8719fd7b93cb084` (74,213 B).
  Evidence: `docs/ops/evidence/ODL-1084/README.md`,
  `docs/ops/evidence/ODL-1095/README.md`.
- `nearai-inference-sdk` 0.5.0 `METADATA`, `nearai_inference_sdk/core/inference_client.py`
  (`InferenceClient`, `verify_response`, `_send_completion`), `core/e2ee_request.py`
  (`x-no-aliasing: true`, the v4 headers), `core/e2ee_v4.py` (`encrypted_end`,
  `chunk_count`, `encrypted_abort`), `types/inference_client.py`
  (`VerifiedModelCompletionResult.signature_kind`, `VerifiedGatewayCompletionResult`).
- Measured, 2026-12-25 (verifier round 1 on `t_83ac8dce`), at the installer's
  pin `HERMES_COMMIT = 8c27bbbb313d81e103d155748a7186166a96909c` on
  `odile/v1.0.6` (`agent/auxiliary_client.py` bytes equal to the branch ref
  `d5b7476554b388074bd440802ccfc9ac4303fbc5`), scratch `HERMES_HOME` with the
  §6.1 keys, the plugin absent, `OPENROUTER_API_KEY` set:
  `_resolve_task_provider_model("vision")` → `near-e2ee`,
  `Qwen/Qwen3-VL-30B-A3B-Instruct`, no base_url; the warning `Vision provider
  near-e2ee unavailable, falling back to auto vision backends`;
  `_resolve_call_client("vision", …)` → `effective_provider='openrouter'
  client=OpenAI base_url=URL('https://openrouter.ai/api/v1/')
  model='Qwen/Qwen3-VL-30B-A3B-Instruct'`. Adding `auxiliary.vision.base_url:
  https://cloud-api.near.ai/v1` instead yields `effective_provider='custom'
  client=OpenAI base_url=URL('https://cloud-api.near.ai/v1/')` — the pre-E1
  plaintext route. Pinned code read for this: `agent/auxiliary_client.py:7109`
  `_resolve_call_client`, `:7118-7131` its vision branch, `:5250`
  `_VISION_AUTO_PROVIDER_ORDER`, `:5379` `_vision_auto_route`, `:5293`
  `_resolve_strict_vision_backend`, `:5037-5040` the no-key return,
  `:5114-5118` the unknown-provider return, `:7139-7155` the text branch's
  explicit-provider raise, `:5836` `_preserve_provider_with_base_url`,
  `:5960-5962` `_resolve_task_provider_model`; `providers/__init__.py:554-558`
  (flat install) and `:607-632` `_scan_home_layer`;
  `hermes_cli/plugins_transaction.py:29-43`;
  `hermes_cli/plugins_cmd.py:920` `_default_on`;
  `hermes_cli/plugins_cmd_install.py:588-598`.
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
