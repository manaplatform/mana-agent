# Coding runtime: Codex (External Mode)

The [hierarchical execution extension](regressions/hierarchical-tool-execution.md)
keeps Codex's inner tool loop intact. Its operation records carry backend
provenance; combined output and turn-wide observed diffs retain their actual
scope. Native internal tools execute through the deterministic ToolRunner gate.

Mana-Agent supports dual selectable coding engines: `external` (OpenAI Codex app-server, preserved as default) and `internal` (Mana-Agent native AI orchestration with OpenAI Programmatic Tool Calling).
In External Mode, one Codex turn owns repository inspection, coding
decisions, planning, edits, review, and proportional verification. Mana-Agent
retains the outer chat route, worktree allocation, permissions, event streaming,
result normalization, and explicit merge control.

For unresolved bugs, Codex may yield a structured debugging report at a turn boundary. The Main Model can research through authorized Mana tools and resume the original Codex thread with source references. This pending handoff does not trigger a forced mutation retry or mark the worktree as a merge candidate. Codex still owns all decisions inside its coding turn. See [coding research](regressions/coding-bug-research.md).

The official Codex SDK is currently TypeScript (`@openai/codex-sdk`) and wraps
the Codex CLI. There is no official `openai-codex` Python package or
`AsyncCodex` client. Mana-Agent therefore integrates from Python through the
official `codex app-server` JSON-RPC protocol, which exposes thread and turn
lifecycle methods, streaming notifications, and `turn/interrupt` cancellation.
See the [Codex app-server documentation](https://learn.chatgpt.com/docs/app-server).

## Responsibility boundary

```text
Shared model route selects a coding turn
  → Mana-managed isolated worktree for writes
    → one authoritative Codex thread and turn
      → inspect, decide, plan, edit, review, verify
        → normalized events and result
          → explicit merge candidate
```

The frontend compatibility class is `CodexCodingAgentShim`. It preserves the
existing `generate`, `generate_dir_mode`, and `generate_auto_execute` call
surface, but does not invoke the legacy Mana planner, tool worker, or queue
executor. Its checklist preview deliberately returns no Mana checklist because
the plan belongs to the Codex turn.

Every Codex turn obtains a fresh task-aware decision from the gateway routing
authority before `thread/start` or `turn/start`. The routed model replaces the
configured Codex model hint for that invocation, and the decision ID/mode are
recorded with Codex lifecycle events. A retry or resumed task must obtain a new
decision; Codex never chooses an arbitrary backup model.

There is no runtime fallback. A turn selected for Codex stays on Codex: if the
app-server is unavailable, authentication fails, the protocol fails, or the
result is invalid, the turn stops with an explicit Codex error. Coding never
falls back to an internal engine. An underspecified edit request must be
clarified by Codex; the shim instructs it not to invent a repository change.

Writing tasks require a separate clean Git worktree. The Codex prompt prohibits
commits, pushes, publishing, credential access, and permission elevation.
Approval requests become failed task results for Mana-Agent to surface; the
backend never self-approves them.

## Installation and authentication

Install the official Codex CLI using an OpenAI-supported installation method.
Mana-Agent runs do not require `codex login`; they use the provider credential
already selected in Mana-Agent configuration:

```bash
mana-agent codex status --repo .
mana-agent codex doctor --repo .
```

For each app-server process, Mana-Agent creates an owner-only runtime directory
under `~/.mana/runtime/codex/`, writes a generated `config.toml` selecting the
custom `mana_runtime` Responses provider, and passes its API key only through
the child environment. It removes the directory after shutdown. It does not
read or modify `~/.codex/config.toml` or `~/.codex/auth.json`, and it never
falls back to a global Codex login when the Mana provider configuration is
missing, invalid, or not Responses-compatible.

## Configuration

Add these values to `~/.mana/config.toml`:

```toml
MANA_CODING_BACKEND = "codex"
MANA_CODEX_ENABLED = true
MANA_CODEX_BIN = "codex"
MANA_CODEX_MAX_WORKERS = 2
MANA_CODEX_STREAM_EVENTS = true
MANA_CODEX_WORKTREE_ISOLATION = false
MANA_CODEX_TASK_TIMEOUT_SECONDS = 1800
MANA_CODEX_ALLOW_NETWORK = false
MANA_CODEX_MODEL = ""
# Optional pin for the Codex coding model. Empty = use CLI/gateway model
# (or the active main model). Do not leave a stale OpenAI id here (e.g.
# gpt-5.6-luna) when MANA_AI_PROVIDER is nvidia/DeepSeek — SWE-bench isolation
# rewrites this, but interactive runs honor the pin.
```

In external mode, coding requests require the enabled Codex provider. A selected
backend failure stops without silently selecting the internal engine. Sandbox
network access retains its configured policy. Main Model research uses Mana's
separately authorized search/browser tools and does not grant network access to
the Codex sandbox.

Codex write turns run in the selected repository root by default, so edits are
made directly in the checkout opened by Mana-Agent. Set
`MANA_CODEX_WORKTREE_ISOLATION = true` only when a workflow requires an
isolated managed worktree under Mana's state directory.

### Staged AUTO and DEBUG inspection

On 2026-12-28, NetPeek DEBUG repair `task_20261228_000033` reported
`coding_backend=codex` at startup. Its execution journal showed internal
read-only repository work and no Codex turn. Staged AUTO and DEBUG dispatched
fresh inspection through `PlanService.inspect` regardless of the configured
engine. Codex was called only when the planner reached a patch proposal.

When the staged planner requests fresh repository evidence, the external
engine now starts a Codex turn with a read-only sandbox and networking
disabled. Codex chooses its inspection tools and cites source locations. Mana
checks the citations through authorized repository reads before using the
findings. Each inspection has its own decision identity within the supervised
task. Codex errors and out-of-scope citations block the workflow. Mana still
owns plan scope, exact patch approval, patch application, and verification.
Explicit PLAN preparation and Batch retain their existing dispatch.

**Do not reintroduce** native inspection for fresh repository evidence in
routed AUTO and DEBUG with the external engine selected.

User-owned check is
`python -m pytest -q tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_debug_plan_mode_contract.py -k 'codex or external_debug or auto_records_internal_plan or auto_uses_the_required_worktree'`.
The agent did not run the tests or replay the live NetPeek task.

## Runtime contracts

- `mana_agent.coding` contains provider-neutral task, workspace, result, event,
  registry, and orchestrator contracts.
- `mana_agent.integrations.codex` owns the app-server process, protocol,
  prompts, event mapping, result parsing, health checks, per-run provider
  configuration/environment isolation, and backend.
- The gateway stack is the shared CLI, TUI, API, and Desktop selection surface.
- `CodexCodingAgentShim` provides the frontend coding-agent surface and publishes
  the normalized live event contract.
- `CodexWorkerPool` bounds concurrency and serializes tasks whose declared file
  scopes overlap. Empty scopes are treated conservatively as overlapping.
- Each logical coding task starts one Codex thread. Repair turns may reuse that
  thread when the caller retains its thread ID; unrelated tasks must not.

Codex owns task-specific verification and reports its commands and results in
`CodingTaskResult`. Mana-Agent preserves that evidence and leaves the completed
write worktree as a merge candidate; it does not run a second coding planner or
silently merge the branch.

## Live execution events

Codex publishes ordered, task- and turn-associated events for backend and
turn lifecycle, approved reasoning summaries, plans, tools, commands, files,
patches, tests, warnings, failures, timing, and provider-reported usage. The
Codex adapter normalizes protocol notifications immediately and does not expose
raw payloads to the TUI. Missing usage values remain absent. Event IDs are
deduplicated, output previews are bounded, and credentials are redacted before
rendering or persistence.

The Textual chat renders these events as one live execution panel per frontend
turn. Updates are scheduled through the existing thread-safe chat history,
preserve scroll position when the user is inspecting older output, and collapse
to a compact completed status without copying diagnostics into the assistant's
final answer.

## Public activity summaries

Codex remains responsible for its inner coding loop. Its observable command,
file, tool, and lifecycle events use the shared activity projection. Supported
native OpenAI bindings opt in to public reasoning summaries; summary sections
are assembled privately and published only when complete. Raw reasoning deltas,
bridge `reasoning_content`, unknown providers/transports, encrypted continuation
state, and raw protocol payloads remain private. No extra summarizer call or
engine switch is introduced. Backend completion does not establish verified goal
completion. See [activity provenance and regression rules](regressions/agent-activity-visibility.md).
