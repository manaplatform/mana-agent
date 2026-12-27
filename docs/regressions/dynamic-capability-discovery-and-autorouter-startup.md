# Dynamic Capability Discovery and AutoRouter Startup Fix

## 1. Symptom and Trigger

When starting `mana-agent` with third-party or unlisted models (such as `openrouter/~deepseek/deepseek-flash-latest`), chat startup immediately aborted with the following failure:

```text
Chat startup failed.
No configured model satisfies the routing capability,
reliability, latency, and budget constraints.

Rejected candidates:
openrouter/~deepseek/deepseek-flash-latest

Reasons:
- Text or token-limit evidence is absent or expired.
- Required capabilities are unsupported: structured_output.
- No fallback action was executed.
```

### Scope and Reproduction Conditions
- Triggered when configuring a primary chat or routing model that does not have pre-cached descriptor facts in the local model cache or whose provider does not report native `structured_output` support.
- Triggered because `resolve_model_for_role` mandated `structured_output` for `AgentRole.MAIN` and `AgentRole.HEAD_DECISION`, and the router required token limit facts even for unconstrained tasks (`assignment_only`).

### Expected Behavior
- Missing or stale capability metadata should trigger dynamic provider discovery and/or authorized minimal probes.
- Ordinary chat startup and AutoRouter should function using any model capable of text generation, utilizing multi-strategy decision output (native structured output, tool-calling output, or schema-validated text decisions).
- Rejections must be informative and actionable, detailing exact capability states (`SUPPORTED`, `UNSUPPORTED`, `UNKNOWN`, `STALE`), probe authorization status, and recovery commands.

### Actual Behavior
- Models without explicit pre-cached facts were treated as permanently unsupported.
- Ordinary chat failed to open because native `structured_output` was an invariant requirement for the main role.
- OpenRouter and other candidate providers were skipped during provider metadata refresh.

---

## 2. Root Cause Analysis

1. **Mandatory Native Structured Output on Main Role:**
   `resolve_model_for_role` in `src/mana_agent/multi_agent/runtime/model_levels.py` unconditionally added `structured_output` to `required_capabilities` for `AgentRole.MAIN` and `AgentRole.HEAD_DECISION`. Similarly, `_route_entry_turn` and multi-task planning in `src/mana_agent/gateway/chat_gateway.py` enforced `required_capabilities=frozenset({"structured_output"})`.
2. **Binary Missing-as-Unsupported Assumption:**
   In `ModelProfile.fact(cap)` and `_winner()`, absent or expired facts collapsed into `UNKNOWN` with no lifecycle differentiation, and router candidate evaluation rejected models lacking pre-verified context limits even when no token limits were requested (`assignment_only` tasks).
3. **Incomplete Provider Discovery in Gateway Routing:**
   `_refresh_configured_metadata` in `GatewayRoutingAuthority` only checked `mana_ai_provider` (which defaults to `"openai"`), ignoring third-party providers configured via `mana_model_profiles` (e.g. `openrouter`).
4. **Hardcoded Fallbacks in Profile Helpers:**
   `profiles_for_pinned_models` and `profiles_from_legacy_configuration` in `src/mana_agent/model_routing/profiles.py` guessed static defaults (`16_384` context, `4_096` max output tokens, `can_tool_call=True`, `can_structured_output=True`) when descriptors were missing, masking real discovery gaps while failing when descriptors were inspected.
5. **Single Output Strategy in Native Engine:**
   `NativeLLMEngine.decide()` strictly called OpenAI Responses or structured outputs API, lacking fallback strategies for models with only tool-calling or text-generation capabilities.

---

## 3. Permanent Fix

1. **4-State Evidence Lifecycle (`SUPPORTED`, `UNSUPPORTED`, `UNKNOWN`, `STALE`):**
   - Added `CapabilityState.STALE = "STALE"` to `src/mana_agent/llm/capabilities.py`.
   - Fact expiration transitions facts to `STALE` with timestamp and policy tracking.
   - Helper methods `is_stale`, `is_unknown`, `is_unsupported` distinguish proven absence from missing information.
2. **Dynamic Provider Discovery & Candidate Refresh:**
   - Updated `GatewayRoutingAuthority._refresh_configured_metadata` to collect all providers from pinned profiles, default providers, and qualified model IDs (`provider/...`).
   - Added `ModelDiscoveryService.refresh_model` (async and sync) in `src/mana_agent/llm/discovery.py` to refresh model catalog records and extract catalog pricing.
   - Added `_ensure_candidate_evidence` in `src/mana_agent/model_routing/router.py` to automatically refresh stale/unknown candidate metadata and run authorized runtime probes before evaluating eligibility.
3. **Multi-Strategy Decision Output in Native Engine:**
   - Refactored `decide()` and `decide_sync()` in `src/mana_agent/llm/engine.py`:
     1. **Native Structured Output:** Used when `native_structured_output` is supported or strictly required (`require_native_structured_output=True`).
     2. **Tool-Calling Output:** Emits a synthetic `record_decision` function call and unpacks arguments when `tool_calling` is supported.
     3. **Validated Text Decision:** Appends strict JSON schema instructions to prompt, strips markdown code fences, validates against schema, and performs a bounded 1-attempt repair when text generation is supported.
4. **Decoupled Chat Gateway and Main Role:**
   - Removed mandatory `structured_output` from `AgentRole.MAIN` and `AgentRole.HEAD_DECISION` in `src/mana_agent/multi_agent/runtime/model_levels.py`.
   - Updated chat gateway route entry turns to accept models with verified text generation or tool calling.
5. **Bounded, Permitted Capability Probes:**
   - In `src/mana_agent/llm/probes.py`, added per-(provider, model, capability) probe locks (`_get_probe_lock`) to prevent probe storms across concurrent requests.
   - Added support for `input_text` and `output_text` minimal probes.
   - Separated feature incompatibility (HTTP 400/422 → `UNSUPPORTED`) from transient or auth failures (HTTP 401/403/429/500 → `UNKNOWN`).
6. **Actionable Rejection Diagnostics:**
   - Updated `CandidateRejection` and `RoutingFailure` in `src/mana_agent/model_routing/models.py` with structured diagnostics: required capabilities, available capabilities, unknown capabilities, stale capabilities, unsupported capabilities, verification permission, and next recovery action.
   - Updated CLI startup error formatting in `src/mana_agent/commands/chat_cli.py`.

---

## 4. "Do Not Reintroduce" Rules

- **Do not mandate `structured_output` for `AgentRole.MAIN` or general chat routing.** Models with text generation or tool calling must remain eligible via validated text or tool-call decisions.
- **Do not treat missing capability evidence as confirmed `UNSUPPORTED`.** Missing metadata is `UNKNOWN` and expired evidence is `STALE`; both must permit discovery or authorized verification before rejection.
- **Do not guess context window limits or token limits.** Never restore static defaults (`16_384` / `4_096`) for unknown models. Models with unknown limits remain eligible for tasks with no token constraints (`assignment_only`), but must fail closed when explicit budget limits are enforced.
- **Do not silently swap models or downgrade strict native structured output requests.** If an operation explicitly sets `require_native_structured_output=True`, it must fail closed if native output is unsupported.
- **Do not run paid probes without authorization.** Check `mana_capability_probe_permissions` and concurrency locks before dispatching network verification requests.

---

## 5. Verification Commands (User-Owned)

Under repository Rule 40, test execution is user-owned. To verify this fix, execute:

```bash
python -m pytest tests/test_dynamic_capability_discovery.py -v
```

Additional targeted suites:
```bash
python -m pytest tests/test_model_routing.py tests/llm/test_contracts.py tests/test_model_capabilities.py -q
```

## Entry routing reason regression

On 2026-11-16, OpenRouter completed an entry routing call for `deepseek/deepseek-v4.1-flash`. Mana then stopped the turn with `routing reason is required`. The saved activity establishes the validation failure. It does not contain the returned field value.

`EntryRoutingOutput` declared `reason` as a required string and accepted empty or whitespace-only values. The gateway trimmed the field and rejected the result after decoding, and its correction guidance omitted this validation error. A complete routing decision requires a brief top-level reason on every route.

The [gateway router](../../src/mana_agent/gateway/entry_routing.py) now advertises a nonempty string and strips whitespace before native decision validation. The native engine can ask for one correction using the selected model and response format. An unstructured router adapter can use the gateway's existing correction to supply a missing or blank reason. A decision with a persistently invalid reason stops the turn before dispatch. The change affects model output validation and requires no migration of saved decisions.

**Do not reintroduce** an unconstrained routing reason or a synthesized explanation that lets an incomplete model decision dispatch.

Run `venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/llm/test_engine.py -k entry_route_reason` to check missing and blank reasons, correction through each native response strategy, and terminal failure after one correction. Then restart Mana and resend the original request with the same routing model. The agent did not run the tests or replay the live request.

### Nested coding workflow and reason length

On 2026-12-27, the Qwen Token Plan session recorded two `response_schema_invalid`
rejections before any task started. The first response omitted `required_sources`
and put workflow fields at the decision root. The correction failed because
`coding_workflow.reason` exceeded 240 characters. The outer nullable-object
schema check reported a generic ambiguity, and the typed diagnostic named the
field without including its limit.

The entry prompt and its one correction now specify which fields belong
inside `coding_workflow` and state the reason limit. Tool validation still
checks the registered schema and the typed decision. When the nullable
object check fails, the typed field diagnostic takes precedence and includes
the configured length bound without exposing rejected text. The gateway's
unstructured adapter retry now carries the route and the safe field diagnostic
in place of the rejected workflow payload.
**Do not reintroduce** correction feedback that hides the actionable field
under a generic union error or supplies missing model decisions. Run
`venv/bin/python -m pytest -q tests/llm/test_engine.py tests/gateway/test_entry_routing.py -k 'qwen_token_plan_entry_route or entry_route_reason_correction or entry_route_workflow_reason_correction'`.
Live replay remains unverified.

### Repeated top-level workflow fields

The reported `entry_route` error identified `mode` and `objective` as extra
arguments after the single correction. The initial prompt and correction now
show a complete coding decision with both fields inside `coding_workflow`.
The model must supply the actual user message IDs, the route reason, and the
top-level capability flag. A second flat response still stops routing.

Run `venv/bin/python -m pytest -q tests/llm/test_engine.py -k flat_mode_and_objective`
to check the examples against the typed schema and exercise both a corrected
response and repeated rejection. Restart Mana and resend the original request
to check the selected model's live response.

## Expired capability evidence before entry routing

On 2026-11-17, a chat turn stopped at `entry_route` with `openrouter/deepseek/deepseek-v4.1-flash: output_text=STALE`. The local capability records for the model had expired. A recent model picker cache still listed the model with text output and token limits, but that list was not bound to the inference connection and could not renew its capability evidence.

`NativeLLMEngine.decide()` chose the response format and checked capability evidence before calling `generate()`. With expired evidence, that check could reject the turn before generation reached its built-in catalog refresh. The refresh also used budget accessors that allow stale values, so it could skip renewal when only the token limits had expired.

The [native inference engine](../../src/mana_agent/llm/engine.py) now runs its existing metadata refresh before a decision chooses a response format. The refresh checks for current text and token limit evidence and keeps the existing catalog cache and connection scope. Inference still requires current evidence. Refresh only reads model metadata; it does not run capability probes or substitute another model. There is no configuration or cache migration.

**Do not reintroduce** decision capability checks ahead of metadata refresh, or treat a cached token limit as current solely because it has a numerical value.

Run `venv/bin/python -m pytest -q tests/llm/test_engine.py -k entry_route_refreshes_capability_evidence` to check same-model recovery, expired token limits, and failure before inference when text output is still unverified. Restart Mana and resend the original request to verify the live provider path. On the current build, select the model in terminal **Model routing** or Desktop **Models & Providers** to trigger discovery. The agent did not run the tests or replay the live request.

### Automatic discovery from model settings

The terminal wizard previously required an exact model ID in a separate tab to
refresh evidence. An authenticated model list could be current while evidence
needed for tool use was missing or expired. Separately, a provider pricing
object with one missing field produced a zero price for that field. A new
gateway also refreshed all configured providers and inventoried the repository
before it knew what context the task needed.

The settings selectors now request background discovery for their active
assignments. Provider credentials and endpoint bind each observation. Fresh
evidence is reused, and settings schedule a check at expiry. The shared registry
retains observed token limits, protocol metadata, capabilities and prices.
Routing treats absent prices as unknown, keeps retries on the assigned provider,
and accepts repository context supplied by the caller. Persisted explicit
overrides still apply. Previously cached prices without provenance require one
metadata refresh to establish current evidence.

**Do not reintroduce** mandatory inventory at gateway startup, model-name
capability grants, implicit zero prices, or automatic paid probes from settings.
Fixtures cover stale and current evidence, exact endpoint matching, absent price
fields, provider-bound routing and inline TUI and Desktop behavior. Run
`venv/bin/python -m pytest -q tests/llm/test_selected_model_capabilities.py tests/llm/test_discovery_and_probes.py tests/test_model_routing.py tests/gateway/test_routing_authority.py tests/test_tui_startup.py`
and `npm --prefix apps/desktop run build && npm --prefix apps/desktop run test:e2e -- tests/model-selector.spec.ts`.
Runtime verification remains pending.

### Chat startup fails before provider inference

On 2026-12-27 the latest CLI log stopped after `Chat command started`. An
isolated startup using the saved settings reproduced `NameError: name
'routing_capability_evidence' is not defined` before any network connection.
The routing evidence helpers were imported inside candidate rejection and
called from the separate candidate refresh method. With that corrected, startup
also reached a missing `GatewayRoutingAuthority` import while wiring the P3
execution observer. Candidate refresh and the gateway module now import the
symbols they use. The isolated startup then opened a TUI session with
`qwen3.8-flash` and registered the routing observer with no network attempts.
**Do not reintroduce** a configured-profile path that depends on
imports scoped to the rejection handler or an observer type check without its
runtime import. Run
`venv/bin/python -m pytest -q tests/test_model_routing.py tests/gateway/test_chat_gateway.py -k 'startup_routes_configured_candidate or gateway_constructs_minimally'`.

### Isolated tests lost routing evidence after capability grants were removed

On 2026-12-27 the suite failed gateway, CLI, and coding startup with
`Text capability evidence is absent or expired`. Isolated tests use an empty
Mana home, so configured models such as `openai/gpt-4.1-mini` had no observed
facts. Routing now requires current connection-bound evidence and no longer
grants text or tool support from a model name. Production still discovers or
rejects missing evidence. Tests seed current fixture facts onto the same
Settings connection binding that routing reads, then remove those facts after
each test. Pinning a model still does not create capability evidence.

The same run also showed outdated assertions: retries stay on the assigned
provider, persisted routing history omits model configuration, settings list
models by ID, Luna catalog renewal applies on the official OpenAI endpoint,
pinned candidates reuse observed catalog prices only when the Settings
credential matches discovery, realtime coding tools advertise `after` and
`depends_on`, adaptive recovery asks for `submit_coding_result` with the
concrete blocker, and the internal coding prompt asks the model to choose
the most useful available action from the current goal and evidence.

Role routing that skipped the gateway also saw an empty candidate list when
isolated user config had no persisted chat model. `route_model` now uses the
Settings default model identity in that case, matching gateway startup. It
still requires current capability evidence for that model.

**Do not reintroduce** model-name capability grants in production routing,
isolated tests that construct a gateway without current connection-bound
evidence, or a role-routing path that drops the Settings default model when
user config is empty. Run
`venv/bin/python -m pytest -q tests/gateway/test_chat_gateway.py::test_gateway_constructs_minimally tests/llm/test_selected_model_capabilities.py tests/gateway/test_routing_authority.py::test_retry_records_failure_and_creates_a_new_decision tests/test_model_routing.py::test_history_persistence_redacts_secrets tests/llm/test_engine.py::test_luna_entry_route_refreshes_despite_recent_model_list tests/test_ask_entry_router.py tests/test_mcp.py`.

## Stale tool calling with a fresh catalog

At 22:18 Tehran time on 2026-11-19, entry routing stopped before inference
with `openrouter/anthropic/claude-haiku-5.5: tool_calling=STALE`. The model
catalog already advertised tools and matched the configured connection. The
registry merged those fresh facts first, then imported equivalent expired
facts from its saved connection profile. Deduplication kept the last copy
merged. The refresh skipped fetching another catalog because the cache was
recent. In addition, the preflight considered only text and token limits,
so a separately expired tool capability could skip refresh as well.

The registry now keeps the newest observation for equivalent facts. The
native decision preflight includes the required response capability, such
as tool calling for a composite decision on OpenRouter Messages. A fresh
cache can recover the same model without another catalog request. If
current metadata still does not confirm a required capability, routing
stops before inference. No cache migration is needed.

Do not let import order replace a newer capability fact. Include the
capability required by the decision format in preflight freshness checks.

```sh
venv/bin/python -m pytest -q tests/llm/test_registry.py tests/llm/test_engine.py -k 'older_equivalent_observations or refreshes_required_tool_calling or entry_route_refreshes_capability_evidence'
```

The saved catalog reproduced the failure before the fix. After the fix,
the same cache reported current support and entry routing succeeded with a
mock inference response on the configured model. Live inference remains
unverified.

## A refreshed model list with expired Luna capabilities

On 2026-12-07, Desktop's `ping` turn stopped at `entry_route` with
`openai/gpt-6-luna: output_text=STALE`. The authenticated provider record
identified the model but supplied no capability fields. The known text and
token-limit evidence came from an expired public catalog. A public catalog
request from the affected machine took about four seconds. The foreground
refresh allowed it at most two seconds after loading the provider list and
then accepted the recent list as sufficient reason to skip further refreshes.

The native preflight now uses the existing shared refresh whenever required
evidence is missing or expired. Discovery starts both reads within the same
ten-second deadline, applies public metadata only to matching provider and
model records, and retains the original expiry if enrichment fails. When a
refresh explicitly omits previously observed facts, bootstrap defaults do not
replace them. Routing closes the progress row as failed if it cannot establish
current evidence.
The model, provider, approval policy, and existing cache schema stay in use.

**Do not reintroduce** a freshness shortcut based only on a model's presence in
the provider list. A timed-out catalog request cannot renew expired evidence.

```sh
venv/bin/python -m pytest -q tests/llm/test_engine.py -k luna_entry_route_refreshes
venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py -k invalid_entry_decision
```

Restart Desktop and replay `ping` on the same configured model to verify the
live connection.

## Expired Luna refresh timeout during entry routing

On 2026-12-18, a Desktop coding turn stopped at `entry_route` before any
response. The first attempt reported
`openai/gpt-6-luna: output_text=STALE`. The retry then failed with
`Model decision failed: entry_route. No response was generated. Reason:`
and no detail after the colon.

`gpt-6-luna` text and token-limit evidence comes from the public models.dev
catalog. That catalog cache had expired on 2026-12-16. OpenAI's own model
records identify the model and do not renew those capability fields. The
foreground metadata refresh shared a ten-second deadline, while the catalog
HTTP read itself allowed fifteen seconds. Activity for the failed turns shows
the capability check ending at that ten-second boundary. The retry raised
`TimeoutError` with an empty message, and entry routing copied that empty
string into `Reason:`.

The shared refresh deadline is now twenty seconds, which covers the catalog
HTTP timeout. A refresh timeout keeps a non-empty error. If the refresh
returns without current evidence, routing reports the stale capability and
that automatic renewal did not complete. Blank exception messages fall back
to the exception type. Expired evidence is still not treated as current, and
a timed-out catalog still cannot renew it.

On 2026-12-18, Ubuntu CI on Python 3.10 failed
`test_metadata_refresh_has_a_total_deadline`. `asyncio.wait_for` raised
`asyncio.TimeoutError` with an empty message. Python 3.10 keeps that class
distinct from builtin `TimeoutError`, so the refresh path did not rewrite
the timeout and the test's `timed out after` match saw `''`. Later Python
versions alias the two classes, which is why 3.11+ jobs could pass. The
refresh deadline now treats both timeout classes as the same failure,
rewrites a blank message, and the engine metadata path catches both.

**Do not reintroduce** a metadata timeout handler that checks only builtin
`TimeoutError` on Python 3.10, or a refresh deadline that can surface an
empty `TimeoutError` message.

On 2026-12-18, a later `ping` on the same expired Luna evidence succeeded
after the twenty-second deadline, but the first-turn capability check still
waited about eight seconds for a cold models.dev download. Interactive chat
and Desktop now start that public catalog read in the background when chat
opens. Foreground refresh joins the in-flight warmup. Composer readiness
still does not wait for the catalog, and expired evidence remains stale
until the refresh renews it.

**Do not reintroduce** a metadata deadline shorter than the catalog HTTP
timeout, an entry-route failure whose `Reason:` is blank, a first-turn
catalog download that chat could have started while the composer was idle,
or a Python 3.10 timeout handler that ignores `asyncio.TimeoutError`.

```sh
venv/bin/python -m pytest -q tests/llm/test_engine.py -k 'luna_entry_route_refreshes or refresh_timeout_keeps_a_reason or blank_routing_exception'
venv/bin/python -m pytest -q tests/test_tui_startup.py -k 'metadata_refresh_has_a_total_deadline or terminal_entry_opens_tui'
venv/bin/python -m pytest -q tests/llm/test_discovery_and_probes.py -k 'warm_public_catalog or expired_public_catalog'
```

Restart Mana and resend the original request on `openai/gpt-6-luna`. The
agent did not run these tests or replay the live turn.
