# Configuration

## Spirit

Mana's persistent identity is the built-in Spirit `mana` version `1`
(curious, bold, and calm). After model selection, the adapter names the
product and the selected inference model as ordinary session metadata.
Existing configurations without a `spirit` table keep that default. An
explicit table may select a registered identifier only; temperament, policy,
memory, and coding rules are not configurable here.

```toml
[spirit]
id = "mana"
version = 1
```

Unknown Spirit identifiers fail closed. No substitute Spirit is selected.

## Durable human inbox

Inbox state lives under `~/.mana/inbox` (or the existing test/managed
`MANA_HOME`). Reviewer role and group membership is explicit in
`~/.mana/inbox/identities.json`; missing role/group membership leaves requests
pending with a configuration error. Per-request typed policies define expiry,
reminders, escalation targets, and behavior. No repository `.env` or ambient
administrator fallback changes reviewer routing. The signing key and protected
context use owner-only local storage. See
[Durable Human-in-the-Loop Inbox](32-durable-human-inbox.md#reviewer-directory).

## Scoped memory capsules

Scoped capsules are enabled with conservative review and retention defaults. The persisted `~/.mana/config.toml` keys correspond to these typed settings:

```toml
MANA_MEMORY_CAPSULES_ENABLED = true
MANA_MEMORY_CAPSULES_DEFAULT_MAX_CAPSULES = 12
MANA_MEMORY_CAPSULES_DEFAULT_MAX_TOKENS = 4000
MANA_MEMORY_CAPSULES_SHARED_WRITES_REQUIRE_REVIEW = true
MANA_MEMORY_CAPSULES_ORGANISATION_SCOPE_ENABLED = false
MANA_MEMORY_CAPSULES_USER_SCOPE_ENABLED = true
MANA_MEMORY_CAPSULES_RECORD_ACCESS_EVENTS = true
MANA_MEMORY_CAPSULES_QUARANTINE_PROMPT_INJECTION = true
MANA_MEMORY_CAPSULES_RETENTION_PRIVATE_DAYS = 7
MANA_MEMORY_CAPSULES_RETENTION_PARENT_CHILD_DAYS = 30
MANA_MEMORY_CAPSULES_RETENTION_TEAM_DAYS = 90
MANA_MEMORY_CAPSULES_RETENTION_PROJECT_DAYS = 180
MANA_MEMORY_CAPSULES_RETENTION_ORGANISATION_DAYS = 365
```

Disabling capsules preserves capsule storage and selects the existing supported memory path. It does not promote, migrate, or copy capsule data. Shared writes without review are rejected, and organisation scope remains disabled in the initial rollout. See [Scoped shared-memory capsules](30-scoped-memory-capsules.md).

## Execution supervisor

The supervisor is enabled by default and stores process-independent state below
`~/.mana/execution`. The typed settings are:

```toml
MANA_EXECUTION_SUPERVISOR_ENABLED = true
MANA_EXECUTION_SUPERVISOR_LEASE_SECONDS = 60
MANA_EXECUTION_SUPERVISOR_HEARTBEAT_SECONDS = 15
MANA_EXECUTION_SUPERVISOR_CHECKPOINT_SECONDS = 60
MANA_EXECUTION_SUPERVISOR_RETRY_BUDGET = 3
MANA_EXECUTION_SUPERVISOR_MAX_REPLANS = 2
MANA_EXECUTION_SUPERVISOR_MAX_CHILD_DEPTH = 5
MANA_EXECUTION_SUPERVISOR_MAX_CHILDREN = 20
MANA_EXECUTION_SUPERVISOR_MAX_TOTAL_SUBTASKS = 100
MANA_EXECUTION_SUPERVISOR_MAX_CONCURRENT_CHILDREN = 4
MANA_EXECUTION_SUPERVISOR_STARTUP_RECOVERY = true
MANA_EXECUTION_SUPERVISOR_VERIFY_ARTIFACTS = true
MANA_EXECUTION_SUPERVISOR_ALLOW_UNKNOWN_RETRY = false
```

Heartbeat duration must be shorter than lease duration. Unknown-side-effect
retry is false by design; enabling it is an explicit operator risk decision,
not a routing fallback. Normal Mana precedence still applies: persisted
`~/.mana/config.toml`, protected secrets where applicable, then safe defaults.
Repository `.env` files do not override these persisted settings.

Disabling the supervisor is fail-closed: execution entry points refuse to start
unsupervised work. Disabling artifact verification likewise leaves submitted
results in `completed_pending_verification`; it never converts verification-off
into an implicit success path.

## Context and cost governor

Every gateway session owns one context/cost governor shared by chat, routing,
the internal coding runtime, tool workers, and Codex. It reuses the existing
`MANA_ROUTING_*` limits; these settings control allocation and visibility:

`AskAgent` construction requires an explicit `ContextCostGovernor`. Gateway,
worker, Telegram, and TUI factories must pass the governor with the session
identity; a missing governor is a construction error and does not select an
ungoverned fallback path.

```toml
MANA_CONTEXT_GOVERNOR_ENABLED = true
MANA_CONTEXT_GOVERNOR_MODE = "observe" # observe, soft, enforce
MANA_CONTEXT_WARNING_RATIO = 0.70
MANA_CONTEXT_COMPACT_RATIO = 0.80
MANA_CONTEXT_MAX_UTILIZATION = 0.85
MANA_CONTEXT_HARD_LIMIT_RATIO = 0.95
MANA_CONTEXT_RESPONSE_RESERVE_RATIO = 0.12
MANA_CONTEXT_RESPONSE_RESERVE_TOKENS = 0
MANA_CONTEXT_TOOL_RESULT_MAX_TOKENS = 2000
MANA_CONTEXT_HISTORY_MAX_TOKENS = 8000
MANA_CONTEXT_RETRIEVAL_MAX_TOKENS = 12000
MANA_CONTEXT_LAZY_CAPABILITIES = true
MANA_CONTEXT_CAPABILITY_IDLE_STEPS = 3
MANA_CONTEXT_ARTIFACT_RETENTION_DAYS = 30
MANA_CONTEXT_COST_LOG_ENABLED = true
MANA_CONTEXT_COST_LOG_RETENTION_DAYS = 30
```

Ratios must increase strictly from warning through hard limit. Start in
`observe`, inspect `mana-agent context report --since 7d`, move to `soft` for
reversible compaction, then use `enforce` for hard rejection. Configured model
profile prices are exact; fallback prices and missing usage are labeled
estimated. A `MANA_MODEL_PROFILES` entry whose configuration contains
`pricing_fallback=true` supplies the fallback input/output rates without
creating a second task-cost budget. Redacted analytics rotate under
`~/.mana/logs/context-cost/`, while
lossless permitted tool results live under
`~/.mana/context-cache/tool-results/`; both honor `MANA_HOME`.

In supervised realtime Internal AUTO and DEBUG, warning and compaction ratios
guide context selection and reporting. Crossing a ratio or an estimated budget
does not halt authorized work. Explicit limits remain binding.
`MANA_CONTEXT_UTILITY_WEIGHTS` optionally sets a JSON object of weights for
`relevance`, `provenance`, `freshness`, `dependency`, `diagnostic`, `novelty`,
`blocker`, `verification`, or `token_cost`. Values must be finite and between
0 and 100. An empty object or an unset value uses the built-in weights.

## Teach Mode

The optional `[teach]` table controls semantic event sources, user-data storage,
retention, browser/native capture, exclusions, redaction, verification, replay,
correction checkpoints, private Flow Cards, and experimental sharing. Screenshot
and voice persistence default off, redaction defaults on, and imports always
require dry run. The complete typed keys are documented in
[Teach Mode](26-teach-mode.md#configuration).

`desktop_capture` defaults to false. `allowed_applications`,
`excluded_applications`, and event-source settings bound native monitoring; OS
privacy approval and the separate Teach grant store are still required when the
configuration enables it.

## Mana Fleet

Fleet is disabled by default with `MANA_FLEET_ENABLED=false`. Worker, timeout,
concurrency, capability TTL, log/artifact limit, retention, repair, and trust
settings are listed in [the Fleet guide](24-fleet.md#configuration). Enabling
Fleet does not register or trust a worker; enrollment and a fresh authenticated
capability inventory are still required.

## Computer control

Computer control is disabled by default and configured through the Textual
Settings → Computer control tab, Desktop → Computer Control, or the
`[computer_control]` table. Permission scopes, allowed filesystem roots, remote
restrictions, exact-action confirmations, audit retention, defaults, and the
complete example are documented in
[`22-computer-control.md`](22-computer-control.md). `MANA_COMPUTER_CONTROL_ENABLED`
is a compatibility flat switch; the validated table is authoritative.

## Experience-to-Skill Workshop

The workshop reads the `[experience_to_skill]` table from the existing user
configuration at `~/.mana/config.toml`:

```toml
[experience_to_skill]
enabled = true
auto_propose = true
minimum_confidence = 0.80
needs_attention_confidence = 0.60
minimum_successful_runs = 1
require_verification = true
require_user_acceptance = false
semantic_duplicate_threshold = 0.88
retain_rejected_days = 90
quarantine_on_validation_failure = true
```

`MANA_SKILLS_ROOT`, `MANA_SKILL_PROPOSALS_ROOT`, and
`MANA_SKILL_QUARANTINE_ROOT` override the three storage roots. Every scalar also
has a `MANA_EXPERIENCE_TO_SKILL_*` environment override documented in
[`19-experience-to-skill-workshop.md`](19-experience-to-skill-workshop.md).
Tests should set these paths to temporary directories and must not use the
developer's actual `~/.mana` state.

`mana-agent` stores and reads its managed settings from the user-level `~/.mana`
directory. Repository `.env` files and shell environment variables are not used
for Mana-managed configuration.

## First-Run Wizard

Run:

```bash
mana-agent
```

When no saved user config exists, the CLI prints the Mana banner first, then starts a keyboard-selectable setup wizard. The wizard can:

- Configure first-class providers: **OpenAI**, **OpenRouter**, **NVIDIA** (Build / NIM), **Anthropic**, **xAI (Grok)**, or a custom OpenAI-compatible endpoint.
- Enter the selected provider's API key without echoing it back (NVIDIA uses `NVIDIA_API_KEY`, never `OPENAI_API_KEY`).
- Fetch models dynamically from the selected provider's model catalog endpoint. Anthropic uses `GET /v1/models`; its base URL may be the API host root or include `/v1`.
- Select the Main, tool-worker and coding models. No repository embedding model is required.
- Assign model levels for Mana roles such as main, planner, coding, verifier, reviewer, tool, and summarizer.
- Configure web and GitHub search providers.
- Save a masked config summary for review.

### Provider URLs and saved keys

In Desktop, open **Settings → Models & Providers**, select an **Inference
provider**, and edit **API base URL**. **Use default URL** fills in the named
provider's standard endpoint. Confirm **Save API URL** to update the endpoint
and reload its model catalog with its saved key. Then choose the model
assignments and save the shared settings. In the configuration TUI, use the
**Provider** tab and leave the key input empty to reuse the saved key.

Choose **OpenAI-compatible provider** for QwenCloud and other compatible
endpoints. Its settings are `CUSTOM_BASE_URL` and `CUSTOM_API_KEY`. OpenAI
and the other named providers each keep their own URL and key. On an older
installation, a legacy custom connection is available with its original URL
and key, and Mana saves the pair separately when you change that configuration.
If OpenAI or OpenRouter still displays a QwenCloud URL from an earlier setup,
restore that provider's default URL. Confirm that its saved key is for the
destination you select, and update the key if it belongs to QwenCloud.

### xAI (Grok)

1. Create an API key in the [xAI Console](https://console.x.ai/).
2. Run `mana-agent configure` (or `mana-agent --configure`) and select **xAI (Grok)**.
3. Enter `XAI_API_KEY`; it is stored separately from OpenAI credentials. The default API base URL is `https://api.x.ai/v1` and can be overridden with `XAI_BASE_URL`.
4. Validate the connection to fetch model IDs from the OpenAI-compatible `/models` endpoint, then assign role models.
5. Mana stores model IDs with the `xai/` provider prefix and sends the upstream Grok model ID to xAI using Chat Completions.

### Anthropic (Claude)

1. Create an API key at [Anthropic Console](https://console.anthropic.com/).
2. Run `mana-agent configure` (or `mana-agent --configure`) and select **Anthropic**.
3. Set `ANTHROPIC_API_KEY` (never `OPENAI_API_KEY`) and optional `ANTHROPIC_BASE_URL` (default `https://api.anthropic.com`).
4. Refresh the model catalog from `GET {ANTHROPIC_BASE_URL}/v1/models` (or `/models` when the configured base URL already ends with `/v1`).
5. Default model is `claude-sonnet-5-5`. Other valid models include `claude-opus-5-5` and `claude-haiku-5-5`.
6. Start Mana-Agent normally; chat, tools, streaming, and multi-agent workflows use the native Messages API with top-level system prompts, `tool_use`/`tool_result` content blocks, and alternating message validation.

**Catalog refresh troubleshooting:** a 404 is reported with Anthropic-specific
guidance; do not add `/v1` twice. Catalog requests always target the versioned
Anthropic endpoint even when `ANTHROPIC_BASE_URL` is the default host root.

### NVIDIA Build / NVIDIA NIM

1. Create an API key at [NVIDIA Build](https://build.nvidia.com/).
2. Run `mana-agent configure` (or `mana-agent --configure`) and select **NVIDIA**.
3. Enter `NVIDIA_API_KEY` and keep the default base URL
   `https://integrate.api.nvidia.com/v1`, or point `NVIDIA_BASE_URL` at a
   self-hosted OpenAI-compatible NIM endpoint.
4. Validate the connection, fetch models, and assign role models.
5. Start Mana-Agent normally; chat, tools, streaming, and agent workflows use
   the selected NVIDIA-hosted model through the shared OpenAI-compatible transport.

Canonical upstream model IDs are preserved exactly (including nested org
namespaces such as `deepseek-ai/deepseek-v4-flash` or
`nvidia/nemotron-3-nano-30b-a3b`). Mana persists a provider-qualified form
(`nvidia/<upstream_id>`) while API requests send only the upstream ID.

The Build model catalog changes over time; Mana does not ship a static copy.
Unknown models remain selectable via Advanced/manual entry.

**Benchmark profile (not the product default):** for open-model agent/coding
benchmarks, a recommended configuration is
`MANA_AI_PROVIDER=nvidia` with model `deepseek-ai/deepseek-v4-pro` and
`reasoning_effort=high` (maximum-capability runs may use `reasoning_effort=max`).
A lighter baseline when available is `deepseek-ai/deepseek-v4-flash` or
`nvidia/nemotron-3-nano-30b-a3b`.

**Codex + NVIDIA:** current Codex requires the OpenAI Responses API. NVIDIA NIM
exposes Chat Completions only. Mana therefore starts a loopback Responses
compatibility bridge automatically when Codex is selected with NVIDIA (or other
Chat Completions-only hosts). Codex receives a temporary local token and never
sees `NVIDIA_API_KEY`. Mana still attributes context/cost accounting to
`provider=nvidia` with transport `codex_responses_bridge`.

Provider-specific parameters belong in explicit model configuration. For example,
a provider's documented `chat_template_kwargs` can be supplied in `extra_body`.
Mana passes these settings through without model-name guesses, forced reasoning
changes, or feature downgrades. The Codex bridge flattens configured `extra_body`
for its raw HTTP request. Capability overrides and evidence are managed in the
Capabilities settings panel; see [the native engine guide](native-llm-engine.md).

Saved files:

- `~/.mana/config.toml` for non-secret settings.
- `~/.mana/secrets.toml` for API keys and tokens. The file is written atomically
  with owner-only permissions where supported.
- `~/.mana/model_cache.json` for fetched model IDs keyed by provider/base URL.

The Memory tab stores its API key in a recommended operating-system keyring
when one is available. On headless systems without a recommended keyring
backend, it stores the key in Mana's protected `secrets.toml`; normal
`config.toml` data contains only an explicit `mana-secrets:`
`MANA_MEMORY_SECRET_REF`. Managed deployments may instead inject `MEM0_API_KEY`
or `SUPERMEMORY_API_KEY` through their secret manager/environment.

The config directory is created with private permissions where the OS allows it. Secret values are masked in display output.

## Settings Menu

The root menu includes:

- Chat with repo
- Analyze repo
- Create implementation plan
- Settings
- Exit

Settings includes:

- Change model provider/API key
- Refresh model list
- Change selected models
- Change model role levels
- Configure search providers
- Show current config summary

## Precedence

Effective settings are resolved from `~/.mana/config.toml` and
`~/.mana/secrets.toml`, then safe defaults. This repository-independent policy
prevents a project's `.env` or a shell variable from replacing credentials or
model settings selected through the Mana-Agent Settings menu.

`OPENAI_CHAT_MODEL` is the canonical chat model value. `LLM_MODEL` remains a
backward-compatible alias when `OPENAI_CHAT_MODEL` is not saved.

## Non-Interactive Use

Use `--no-interactive` in CI or scripts:

```bash
mana-agent --no-interactive chat --root-dir .
```

In non-interactive mode, Mana-Agent does not open menus or prompts. Commands that require model configuration fail clearly if the selected provider's key is missing (`OPENAI_API_KEY`, `CUSTOM_API_KEY`, `OPENROUTER_API_KEY`, `NVIDIA_API_KEY`, `ANTHROPIC_API_KEY`, or `XAI_API_KEY`).

## Memory providers

Exactly two modes are supported:

- `internal` with provider `mana` keeps memory locally managed and remains the
  compatibility-preserving default.
- `external` with provider `mem0` or `supermemory` uses the optional hosted
  provider adapter selected in configuration.

Install external support with `pip install "mana-agent[mem0]"` or
`pip install "mana-agent[supermemory]"`. Configure it in the Memory tab or set:

```bash
MANA_MEMORY_MODE=external
MANA_MEMORY_PROVIDER=mem0
MEM0_API_KEY="m0-..."
MEM0_ORG_ID=
MEM0_PROJECT_ID=
MEM0_BASE_URL=
MANA_MEMORY_TIMEOUT_SECONDS=15
MANA_MEMORY_FALLBACK_TO_INTERNAL=false
```

Or:

```bash
MANA_MEMORY_MODE=external
MANA_MEMORY_PROVIDER=supermemory
SUPERMEMORY_API_KEY="sm_..."
MANA_MEMORY_TIMEOUT_SECONDS=15
MANA_MEMORY_FALLBACK_TO_INTERNAL=false
```

Supermemory uses the v5 API with Python SDK 5.0.1 or later in the 5.x series.
Upgrade the Mana-Agent package and its `supermemory` extra together. Reuse the
existing key or keyring reference. Mana-Agent uses each existing scope name as
the v5 namespace, so hosted memories stay in place. A custom
`SUPERMEMORY_BASE_URL` must serve the v5 API routes. See the
[Supermemory v5 migration and verification notes](regressions/supermemory-v5.md).

Invalid mode/provider pairs, missing credentials, missing optional dependencies,
authentication failures, connectivity failures, and provider failures stop with
typed errors. There is no silent fallback that rewrites **semantic / conversation
AI memory** to the local provider store, and no automatic upload of existing
local memory. If a runtime explicitly permits degraded memory, it may continue
the turn without semantic memory, but it must report that state. Switch back with
`MANA_MEMORY_MODE=internal` and `MANA_MEMORY_PROVIDER=mana`.

External mode selects the hosted provider for **AI memory only**
(conversation, semantic search, and multi-agent records adapted through the
external runtime). Local **system-state stores** remain available regardless of
provider so agent routes do not crash:

| Domain | External mode backend |
| --- | --- |
| Conversation / semantic search | Hosted provider (`mem0` / `supermemory`) |
| Multi-agent task / decision records | External runtime adapter (hosted writes) |
| Run evidence (file-read cache) | Local durable store under Mana runs |
| Coding-flow checkpoints / turn history | Local SQLite system store |
| Scoped capsules metadata | Local capsule service |

`MemoryService.capabilities` declares these domains. Routes that need evidence
or coding-flow continuity call the local system stores; they do not require the
external provider to implement run evidence. Configuration errors are raised
only when no safe backend exists for a requested domain.

External memory has different privacy and retention implications because
selected content, identity scopes, and metadata leave the local machine. Review
the selected provider policy before enabling it. Local system stores never send
run evidence or coding-flow checkpoints to the hosted provider.

Chat follow-ups use the gateway-owned shared memory service in addition to the
durable session transcript. The service records successful user/assistant turn
pairs and recalls relevant records only within the active conversation scope.
A new conversation receives a new scope. The gateway explicitly permits
degraded follow-up memory: provider failures are included in turn warnings while
the transcript remains usable, and no internal semantic AI-memory fallback write
occurs.

### Memory credentials in Core CI

After draft saves began passing the original values as `expected` to detect
conflicting edits, both memory credential tests failed with `TypeError` before
reaching their persistence assertions. Their config writer mocks still accepted
the older signature. The regression now runs `ConfigurationDraft.save()` with
the real configuration writer under a temporary `MANA_HOME` and stubs the OS
keyring. It checks that Mem0 and Supermemory save a provider-specific keyring
reference and leave the API key out of both TOML files. [CI job](https://github.com/manaplatform/mana-agent/actions/runs/48782966524/job/149975918099)

**Do not reintroduce** a mock for the configuration writer in this regression.
Exercise the same guarded save and file serialization as the Memory tab.

```sh
python -m pytest -q tests/test_memory_architecture.py::test_memory_key_becomes_keyring_reference_not_plain_config
```

## Core configuration keys

Set these through the Settings menu; Mana-Agent writes them to `~/.mana`.

```bash
# OpenAI
OPENAI_API_KEY="sk-..."
OPENAI_BASE_URL="https://api.openai.com/v1"

# NVIDIA Build / NIM (isolated credentials; do not reuse OPENAI_API_KEY)
# NVIDIA_API_KEY="nvapi-..."
# NVIDIA_BASE_URL="https://integrate.api.nvidia.com/v1"
# MANA_AI_PROVIDER="nvidia"
# OPENAI_CHAT_MODEL="deepseek-ai/deepseek-v4-flash"

OPENAI_CHAT_MODEL="gpt-4.1"
LLM_MODEL="gpt-4.1"
OPENAI_TOOL_WORKER_MODEL="gpt-4.1"
OPENAI_CODING_PLANNER_MODEL="gpt-4.1"
MODEL_LEVEL_3_HIGH_REASONING="gpt-4.1"
MODEL_LEVEL_2_CODING="gpt-4.1"
MODEL_LEVEL_1_FAST_TOOL="gpt-4.1-mini"
DEFAULT_TOP_K=8
MANA_LLM_LOG_FILE=
MANA_LLM_API_MODE=auto
MANA_LLM_REASONING_EFFORT=
MANA_MANAGED_WORKTREES_ENABLED=true
MANA_CODEX_ENABLED=true
MANA_CODEX_BIN=codex
MANA_CODEX_MAX_WORKERS=2
MANA_CODEX_STREAM_EVENTS=true
MANA_CODEX_WORKTREE_ISOLATION=false
MANA_CODEX_TASK_TIMEOUT_SECONDS=1800
MANA_CODEX_ALLOW_NETWORK=false
MANA_CODEX_MODEL=
MANA_LANE_GLOBAL_WORKER_LIMIT=8
MANA_LANE_SESSION_TOKEN_BUDGET=0
MANA_LANE_GLOBAL_TOKEN_BUDGET=0
```

### Specialist lane coordinator

All frontends use the gateway's six specialist lanes. Defaults are conservative and require no configuration. `0` means unlimited for the optional session/global token caps. Provider/model concurrency can be supplied as a JSON object through `MANA_LANE_PROVIDER_LIMITS`.

Lane overrides use the existing user configuration as a table/object. Only `enabled`, `max_concurrent_jobs`, `max_subagents`, `token_budget`, `cost_budget`, `priority`, `timeout_seconds`, and `allowed_models` are configurable; invalid lane names, fields, priorities, or non-positive limits stop gateway construction with an actionable validation error.

For execution routing, Mana uses the more restrictive of the selected model's
capacity, `MANA_ROUTING_TASK_TOKEN_BUDGET` /
`MANA_ROUTING_TASK_COST_BUDGET`, remaining session/task budget, and an optional
validated lane `token_budget` / `cost_budget`. Lane caps are product policy, not
model context metadata. See [Model-aware token accounting](model-token-accounting.md).

```toml
MANA_LANE_GLOBAL_WORKER_LIMIT = 8
MANA_LANE_SESSION_TOKEN_BUDGET = 120000

[MANA_LANE_PROVIDER_LIMITS]
"openai/gpt-4.1" = 3

[MANA_LANE_CONTRACTS.coding]
max_concurrent_jobs = 2
max_subagents = 2
token_budget = 80000
cost_budget = 25.0
priority = "interactive"
timeout_seconds = 1800
allowed_models = ["openai/gpt-4.1"]
```

Coordinator events are written to the existing taskboard/event history. Normal clients show concise lane/lock progress; `lane.*`, `lock.*`, and `resource.*` metadata is intended for verbose diagnostics and the Desktop.

### Codex coding runtime

Codex is the authoritative coding runtime and is enabled by default. It requires
the official `codex` CLI; Mana-Agent communicates with `codex app-server` and
does not depend on an unofficial Python SDK. Disabling Codex makes coding turns
fail explicitly; it does not activate the legacy planner or executor. Writing
tasks require an isolated clean worktree. See
[`20-codex-integration.md`](20-codex-integration.md).

### Managed agent worktrees

`MANA_MANAGED_WORKTREES_ENABLED` (default `true`) controls whether multi-agent
coding/tool routes allocate an isolated Git worktree under
`~/.mana/repositories/<repository-id>/worktrees/` instead of mutating the primary
checkout. Explicit merge intent is still required after review
(`mana-agent worktree merge <task-id> --yes`).

Set `MANA_MANAGED_WORKTREES_ENABLED=false` to preserve the legacy in-checkout coding path.

### Transactional always-approve (bench / non-interactive)

`MANA_TRANSACTIONAL_ALWAYS_APPROVE` (default `false`) converts transactional
policy `require_approval` outcomes to `allow` so shell, local git mutations, and
destructive-but-policy-gated file actions do not wait on a human inbox grant.
`deny` outcomes still fail closed (workspace escapes, secrets, destructive
shell/git, unclassified tools). The isolated SWE-bench runner retains the default transactional approval policy. Do not enable it for normal interactive
operator sessions unless you intentionally want unattended execution.

All LLM credentials, base URLs, chat/planner/tool-worker models, role mappings,
reasoning options, and provider capability flags are resolved from
`~/.mana/config.toml` and `~/.mana/secrets.toml`. Shell variables and repository
`.env` files do not override them. Tool-worker subprocesses receive those values
through their validated initialization payload and remove conflicting LLM
configuration variables from the inherited process environment.

## Inference protocols and capability evidence

The selected provider determines the default protocol. OpenAI uses Responses,
Anthropic uses Messages, and compatible gateways use Chat Completions. Set
`MANA_LLM_API_MODE` to `responses` or `chat_completions` for a gateway that
explicitly supports that protocol. Reasoning settings are sent only when the
selected model has current evidence for their exact values.

Use the Capabilities panel in `mana-agent configure` to inspect evidence,
refresh metadata, or supply an override for an exact provider and model.
See [the native engine guide](native-llm-engine.md) for the override format and
settings-only capability probes.

## Adaptive multi-agent broadcast

Adaptive multi-agent execution, peer consultation, and board broadcast are
enabled by default when their settings are absent. The default topology has
1 Main, 4 Coding, and 8 Tools model slots. A slot is available for eligible
work subject to its route and the provider and spending limits. The
settings remain independently reversible. Internal is the default coding
backend when no backend is configured. Set `MANA_CODING_BACKEND=external`
to choose Codex explicitly.
See [Multidimensional agent broadcast](multidimensional-agent-broadcast.md).

```bash
MANA_ADAPTIVE_MULTI_AGENT_ENABLED=true
MANA_AGENT_CONSULTATION_ENABLED=true
MANA_AGENT_BROADCAST_ENABLED=true
MANA_CODING_SLOTS=4
MANA_TOOLS_MODEL_SLOTS=8
MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS=13
MANA_AGENT_MAX_CONCURRENT_TOOLS=8
MANA_LANE_GLOBAL_WORKER_LIMIT=8
MANA_CODING_BACKEND=internal
MANA_CONSULTATION_MAX_ROUNDS=1
MANA_CONSULTATION_MAX_PEERS=2
MANA_CONSULTATION_DEADLINE_SECONDS=60
```

Model permits apply at inference admission. Lower operator and provider
limits still govern. When optional Main advice occupies a permit required
by ready foreground work, the runtime requests cancellation and admits
the required request after cleanup. Tool workers have their own capacity.
An explicitly pinned Tools slot keeps its configured route. Unpinned
analysis can use another equivalent configured slot.

## Adaptive model routing

Adaptive routing is enabled by default. Explicit profiles can be supplied as a JSON/TOML list in `MANA_MODEL_PROFILES`; see [Evidence-based model routing](model-routing.md) for candidate eligibility, the Main model decision, budgets, and verification.

```bash
MANA_ADAPTIVE_ROUTING_ENABLED=true
MANA_ROUTING_COMPLEXITY_THRESHOLD=high
MANA_ROUTING_RISK_THRESHOLD=high
MANA_ROUTING_MAX_CANDIDATES=2
MANA_ROUTING_MIN_CONFIDENCE=0.55
MANA_ROUTING_TASK_TOKEN_BUDGET=1000000
MANA_ROUTING_TASK_COST_BUDGET=
MANA_ROUTING_SESSION_COST_BUDGET=
MANA_ROUTING_COMPETITION_COST_BUDGET=
MANA_ROUTING_VERIFICATION_COST_BUDGET=
MANA_ROUTING_RETRY_COST_BUDGET=
MANA_ROUTING_VERIFICATION_RESERVE_RATIO=0.15
MANA_ROUTING_BENCHMARK_WEIGHTS={}
MANA_ROUTING_LANGUAGE_PREFERENCES={}
MANA_ROUTING_EVIDENCE_RETENTION_DAYS=90
MANA_ROUTING_CIRCUIT_BREAKER_FAILURES=3
MANA_ROUTING_CIRCUIT_BREAKER_WINDOW_SECONDS=900
MANA_ROUTING_RELIABILITY_DECAY_SECONDS=3600
MANA_ROUTING_MODEL_FAILURE_PENALTY_WEIGHT=0.08
MANA_ROUTING_PROVIDER_FAILURE_PENALTY_WEIGHT=0.04
MANA_CONTEXT_ESTIMATION_SAFETY_MARGIN_RATIO=0.05
MANA_CONTEXT_DEFAULT_OUTPUT_RATIO=0.20
MANA_CONTEXT_HISTORICAL_PREDICTION_ENABLED=true
```

Invalid profile, capability, latency, or budget configuration stops selection. Disabling adaptive routing also stops model execution; it does not restore static routing.

An explicit profile includes `provider`, `model_id`, `supported_roles`, `supported_tools`, `reasoning_settings`, required `context_window` and `max_output_tokens`, optional `tokenizer`, input/cached-input/output/reasoning pricing or `logical_cost_per_1k_tokens`, `reliability_score`, `supported_languages`, `benchmark_scores`, and the `can_patch`, `can_structured_output`, `can_tool_call`, `can_verify`, and `available` flags. Duplicate provider/model IDs and invalid ranges fail validation. Unknown pricing remains unknown rather than becoming zero.

### Legacy model-level migration

`MODEL_LEVEL_*` variables contain actual model IDs. `MANA_MODEL_*` variables remain accepted and seed adaptive candidate profiles. Levels contribute initial cost, latency, reliability, and benchmark hints but do not lock a role to a model.

```bash
MODEL_LEVEL_3_HIGH_REASONING=gpt-4.1
MODEL_LEVEL_2_CODING=gpt-4.1
MODEL_LEVEL_1_FAST_TOOL=gpt-4.1-mini

MANA_MODEL_MAIN=MODEL_LEVEL_3_HIGH_REASONING
MANA_MODEL_HEAD_DECISION=MODEL_LEVEL_3_HIGH_REASONING
MANA_MODEL_PLANNER=MODEL_LEVEL_3_HIGH_REASONING
MANA_MODEL_CODING=MODEL_LEVEL_2_CODING
MANA_MODEL_VERIFIER=MODEL_LEVEL_2_CODING
MANA_MODEL_REVIEWER=MODEL_LEVEL_3_HIGH_REASONING
MANA_MODEL_TOOL=MODEL_LEVEL_1_FAST_TOOL
MANA_MODEL_SUMMARIZER=MODEL_LEVEL_1_FAST_TOOL
```

Allowed model levels:

- `MODEL_LEVEL_1_FAST_TOOL`
- `MODEL_LEVEL_2_CODING`
- `MODEL_LEVEL_3_HIGH_REASONING`

## Search Providers

The wizard can configure:

- Disabled
- Tavily
- Brave Search API
- Exa
- SerpAPI
- Google Programmable Search / Custom Search JSON API
- Custom HTTP provider

Relevant variables:

```bash
MANA_GITHUB_TOKEN=
MANA_SEARCH_ENABLE_WEB=true
MANA_SEARCH_ENABLE_GITHUB=true
MANA_SEARCH_MAX_RESULTS=8
MANA_SEARCH_TIMEOUT_SECONDS=15
MANA_SEARCH_MEMORY_TTL_DAYS=14
MANA_WEB_SEARCH_PROVIDER=tavily
MANA_WEB_SEARCH_API_KEY=
MANA_WEB_SEARCH_MAX_RESULTS=8
MANA_WEB_SEARCH_ENGINE_ID=
MANA_WEB_SEARCH_BASE_URL=
MANA_WEB_SEARCH_ENDPOINT=
```

GitHub tokens are optional. Without a token, GitHub search may still work with unauthenticated rate limits.

## Live Canvas / A2UI

Live Canvas is configured in `~/.mana/config.toml`. Defaults are intentionally bounded; inline catalogs and non-HTTPS remote images are disabled. Loopback HTTP is allowed by default for local development only.

```toml
MANA_CANVAS_ENABLED = true
MANA_CANVAS_PROTOCOL_VERSIONS = "v0.9"
MANA_CANVAS_DEFAULT_PROTOCOL_VERSION = "v0.9"
MANA_CANVAS_ALLOWED_CATALOGS = "https://mana-agent.dev/a2ui/catalogs/core/v1/catalog.json"
MANA_CANVAS_ACCEPT_INLINE_CATALOGS = false
MANA_CANVAS_ALLOW_LOCALHOST = true
MANA_CANVAS_MAX_ACTIVE_SURFACES = 16
MANA_CANVAS_MAX_COMPONENTS = 250
MANA_CANVAS_MAX_EVENT_BYTES = 262144
MANA_CANVAS_MAX_DEPTH = 24
MANA_CANVAS_SNAPSHOT_INTERVAL = 20
MANA_CANVAS_GENERATION_TIMEOUT_SECONDS = 30
MANA_CANVAS_SURFACE_EXPIRY_SECONDS = 86400
MANA_CANVAS_ACTION_TIMEOUT_SECONDS = 900
MANA_CANVAS_VALIDATION_RETRY_LIMIT = 1
MANA_CANVAS_MAX_UPDATES_PER_SECOND = 20
MANA_CANVAS_WEBSOCKET_QUEUE_SIZE = 256
MANA_CANVAS_ALLOWED_IMAGE_SCHEMES = "https"
MANA_CANVAS_ALLOWED_ARTIFACT_SCHEMES = "https,artifact"
MANA_CANVAS_DEVELOPER_DIAGNOSTICS = false
```

The built-in catalog is also served at
`http://localhost:<api-port>/api/v1/canvas/catalogs/core/v1/catalog.json`.
Only `localhost` and `127.0.0.1` may use HTTP. Setting
`MANA_CANVAS_ALLOW_LOCALHOST = false` disables these aliases. Unsupported
versions, unsafe URL schemes, missing catalogs, excessive retry limits, and
non-positive resource bounds fail configuration validation. See
[Live Canvas and A2UI](./live-canvas.md).
