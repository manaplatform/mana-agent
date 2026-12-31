# Architecture

Durable approval and clarification handling is provided by the bounded
`human_inbox` module. Its optimistic-versioned repository is authoritative;
identity resolution, signed responses, delivery adapters, audit, and
checkpoint/resume are separate typed boundaries. It reuses the execution
supervisor and transactional policy pipeline rather than routing around either.
See [Durable Human-in-the-Loop Inbox](32-durable-human-inbox.md).

Consequential tool execution is mediated by the durable policy-gated action layer described in [Policy-Gated Transactional Actions](31-policy-gated-transactional-actions.md). Tool-call generation and authorization are separate states; preview, deterministic policy, exact approval when required, observable verification, idempotency, and compensation evidence form the execution boundary.

## Teach Mode pipeline

Teach Mode follows `explicit start → semantic raw events → redaction →
normalization → parameterization → typed flow → review → safe replay →
observable verification`. It reuses the shared user data directory,
computer-control permission scopes, execution event hub, model tool selection,
API, and persistent automation service. It does not introduce a separate
executor or scheduler. Typed extension protocols and trust boundaries are
described in [Teach Mode](26-teach-mode.md#architecture-and-extension-points).

## Fleet verification boundary

`mana_agent.fleet` owns worker capability inventory, health, deterministic
selection, persisted runs, matrices, and ordered Fleet events. It does not own
a second command runner: every selected provider is validated and executed by
`ExecutionManager`. Authenticated reverse-worker transport supplies worker
identity and signed capabilities. See [Mana Fleet](24-fleet.md).

`mana-agent` is a Python CLI + service stack that performs repository analysis and
LLM-driven “agentic” workflows. The architecture is organized around three
axes:

1. **Evidence gathering** (search/read/indexing)
2. **Decision + orchestration** (flow + work queue + tool managers/workers)
3. **Artifacts + presentation** (generated files, reports, HTML/console UI)

Realtime Internal AUTO and DEBUG use one supervised coding assignment. Its
model can move between discovery, edits, diagnostics and verification after
each settled tool group. Explicit PLAN and staged policies use their existing
approval workflow. Optional adaptive multi-agent execution can delegate
independent work to additional Coding slots; a clear local edit still uses
one coding owner. Board snapshots remain authoritative in TaskBoard, file
evidence, locks, and verification receipts. The broadcast interface publishes
scoped deltas and never authorizes execution. Main coding review runs on a
background worker and delivers requested and decided events through that
interface.

### Demand-driven Internal Coding

The gateway records the validated coding model assignment and the native
worker uses it across the assignment and authorized resumes. The native engine
reuses the offered tool binding while capabilities and offered schemas are
unchanged. Current job observations flow through tool results and the existing
context selector. Provider-accepted messages and the corresponding call IDs
remain part of the continuation.

For an unknown target, the model can run scoped text, symbol or hybrid search.
For a known target, it can read the exact range, edit from sufficient current
context, or run a diagnostic immediately. There is no required evidence count,
repository index or investigation phase. Safe diagnostics and verification
failures can lead back to a patch within the same assignment.

ToolRunner checks the scope and records a fresh receipt even if a read can
reuse retained lines. Reuse is scoped to one assignment and its resumes.
The source snapshot is still checked by digest. Clipped content, a changed
revision or missing coverage needs a fresh read. Exact structured searches
over explicit files can reuse current results after validating those files.
Searches over directory or repository scopes still run when their membership
cannot be attested. Existing Evidence Board access applies to prior tasks.

The existing scheduler uses registered tool effects and explicit dependencies.
For groups that may require approval, ready reads with independent known
scopes can finish before suspension. Potentially mutating, overlapping and
unknown operations stay ordered. The supervisor checkpoints the read results
and pauses at the exact action. A dependent check waits for a settled
successful edit and required verification continues to bind to the latest
source revision.
Realtime groups rely on existing operation deadlines and supervisor
cancellation. The group adds no separate investigation timer.

The existing Activity surfaces report model wait, repository operations,
edits and checks with correlated timing. Measure receipt-to-first-action and
receipt-to-first-edit separately. Compare paired, suitable localized workloads
against the pinned predecessor with identical acceptance criteria. Performance
targets are 60% fewer unnecessary model calls, 70% fewer redundant reads and
50% lower time to the first meaningful action. These targets remain
unmeasured until a separately authorized evaluation runs.

## Major Components

### Computer-control integration boundary

`mana_agent.integrations.computer_control` is the sole desktop automation
boundary for every frontend. Typed model actions pass through operation schema
validation, client policy, independent Mana/OS permissions, action-bound
confirmation, an application adapter or OS provider, cooperative
timeout/cancellation, live events, and sanitized audit logging. Platform
providers contain platform behavior; the core service contains no
platform-specific conditional tree. Unknown or invalid model decisions stop
without a default tool/provider/action. See
[`22-computer-control.md`](22-computer-control.md).

### Pluggable memory boundary

Scoped sharing is implemented by the capsule service inside this same boundary; it is not a second application memory system. Central ACL decisions, trusted namespaces, reauthorization after provider retrieval, staging/merge, lineage, retention, and audit rules are described in [Scoped shared-memory capsules](30-scoped-memory-capsules.md).

All application consumers import `mana_agent.memory.MemoryService`. The service
owns one validated **AI/semantic** backend selected centrally by
`memory/factory.py`; callers do not import internal or Mem0 implementations.
Canonical asynchronous add, search, get, update, delete, clear, health, and
close operations use provider-neutral models and a structured scope containing
user, agent, session, workspace, repository, conversation, and task identities.

`MemoryService.capabilities` separates domains:

* **AI memory** (conversation, semantic search, external multi-agent runtime
  adapter) — selected by mode/provider.
* **System state** (run evidence, coding-flow checkpoints/turn history) —
  always local durable stores so agent routes do not depend on hosted provider
  mapping for file-read evidence or plan continuation.

The `internal/mana` adapter remains the default for AI/semantic records and
wraps the existing local store without rewriting it. The optional
`external/mem0` and `external/supermemory` adapters are lazy, normalize provider
responses and failures, map scope fields in one mapper, apply timeouts, and
reuse their clients for the service lifecycle. Invalid configuration stops
before execution; external failure never rewrites **semantic AI memory** to an
internal provider backend. Local system stores remain available regardless.

`ChatStack` owns one canonical service instance and rebinds its identity scope
when the frontend opens a session; this does not construct a backend or create a
session. Successful chat turns are written with session/workspace/repository/
conversation scope only when capsules are disabled. With capsules enabled,
successful durable task results become compact private capsules and follow-up
turns recall only a model-selected related task after authorization. Session history remains authoritative and a
reported degraded-memory path may continue without recall, but never writes to
a different provider.

New providers implement `MemoryBackend`, add an isolated provider package, and
register one validated mode/provider branch in the factory. Provider-specific
types must not escape the adapter.

### CLI / command surface

- **`src/mana_agent/commands/`**: command entry points and “chat command” helpers.
  For example, `/analyze` format parsing and the numbered menu are centralized in
  `src/mana_agent/commands/analyze_formats.py` as the single source of truth for
  artifact filenames under `.mana/`.
  See: `src/mana_agent/commands/analyze_formats.py:1-174`.

Interactive commands are defined once in `mana_agent.chat_commands` and rendered
by CLI, Textual, Desktop/API, and connector adapters. `SessionService` owns the
canonical workspace-session identity and `BackgroundProcessManager` owns
persistent registered services. The Desktop `ConversationService` is now a
compatibility adapter over canonical sessions; its legacy storage is migrated
once and is not maintained in parallel.

### Chat gateway (runtime owner)

All chat frontends connect through **`src/mana_agent/gateway/`**:

- **`AgentChatGateway`** (`chat_gateway.py`): session management, stack ownership,
  `process_turn` / `send`, rich context for TUI.
- **`ChatGatewayConfig` + `build_chat_stack`**: construct AskService, ChatService,
  CodingAgent, ToolWorker, QueueManager (same stack the old chat CLI built).
- **`process_chat_turn`** (`turn_engine.py`): model decision routing, auto-chat
  modes, coding agent / auto-execute, web research, and classic ask path.
- **`GatewayRoutingAuthority`** (`routing.py`): the sole task-aware wrapper around
  the deployed evidence router; persists each request/decision and emits events.
- **`LaneCoordinator`** (`lane_coordinator.py`): the authoritative live task
  state machine, budget/concurrency owner, and repository/file lock manager.

Before a coding stack or multi-agent coding runtime starts, the shared
`WorkspaceService.prepare_repository` boundary resolves the selected working
directory and actual Git root, validates persisted workspace ownership, reuses
normal repositories and worktrees, or safely initializes an authorized non-Git
directory without staging or committing files. Repository persistence is
reconciled under the same preparation lock. Codex receives the repository root
and selected working directory separately and only performs defensive Git
validation; it does not initialize repositories itself.

Frontends (CLI flags/I/O, TUI, Telegram, Desktop) collect config and render
results; they should not rebuild CodingAgent independently.

### Adaptive model-routing boundary

All inference lanes resolve through the gateway-owned instance of `mana_agent.model_routing.ModelRouter`. Every invocation has a persisted request and decision. The gateway inventories repository language/framework/build and changed-scope metadata once per fingerprint, then the router validates profile capabilities, context, availability, latency, budget and verification reserve before applying its deterministic evidence score. Legacy logical levels seed profiles but never bypass the router. Invalid or missing decisions stop execution.

Simple single-model execution is the default. The main model may request decomposition or candidate competition, but the router can reject or reduce that request. Parallel candidates require positive evidence, two materially qualified models, isolation, an independent verifier, ownership safety, concurrency, latency, and reserved budget. Candidate executors use separate managed worktrees or patch roots; normalized diffs and executed check evidence go to the independently routed verifier. The winner alone may be promoted. See [Evidence-based model routing](model-routing.md).

After routing selects the final provider/model, the shared
`mana_agent.context_cost` service resolves its capability and Decimal pricing
profile, estimates the serialized payload and expected calls, validates context
and output capacity, and creates a durable reservation. Provider usage then
reconciles that reservation; missing usage is explicitly estimated. Gateway
lanes and the execution supervisor persist policy limits and estimate metadata
without treating a lane cap as model capacity. See
[Model-aware token accounting](model-token-accounting.md).

Supervised realtime Internal AUTO and DEBUG apply adaptive selection before
native inference constructs the provider request. The coding loop keeps Working
Context and accepted history in its existing checkpoint. The governor records
forecasts and usage. The Supervisor still owns leases, required verification,
and result publication. See [Adaptive context evaluation](evals/p1-e2.md).

### Prompting and task memory

- Task prompts carry the user request, any explicitly selected mode, and
  available task memory. The model chooses the operation from the registered
  tool definitions and the observed task state.

- **`src/mana_agent/spirit/`** is the versioned Mana Spirit: persistent identity
  and temperament (`curious`, `bold`, `calm`). `spirit/routing.py` coordinates
  the existing model router without replacing it: resolve Spirit → Base Self →
  task intake → `ModelRouter` → Runtime Self → compile the same Spirit for the
  selected model. Routing chooses how Mana thinks; it does not choose who Mana
  is. Spirit semantics do not change per model, retry, or candidate. Durable
  records store `spirit_id` and `spirit_version` only. Spirit is not a policy,
  memory, security, or coding layer.
- **`src/mana_agent/prompting/builder.py`** assembles the stable prompt (Spirit,
  rules, tool policy, skill index hints, verification rules) and the ephemeral
  prompt (per-call task context, retrieved snippets, recent summaries).
  See: `src/mana_agent/prompting/builder.py`.

### Managed agent worktrees (isolated coding checkouts)

Parallel coding work must not silently mutate the user's primary checkout.
Mana-Agent therefore allocates a **managed Git worktree** for eligible multi-agent
coding/tool routes:

```text
Taskboard → QueueManager → WorkspaceManager → isolated Git worktree
  → CodingAgent → Verifier → Reviewer → merge_candidate
```

- **`src/mana_agent/multi_agent/worktrees/manager.py`** (`WorkspaceManager`) owns the full lifecycle:
  create/reuse/resume, status transitions, branch naming (`mana/<task-slug>`), dirty detection,
  reconciliation against `git worktree list --porcelain`, safe remove, and explicit merge.
- Worktree checkouts live outside the source tree under
  `~/.mana/repositories/<repository-id>/worktrees/`.
- Metadata (task, agent, branch, base revision, path, status) is persisted under
  `~/.mana/repositories/<repository-id>/managed_worktrees/`.
- Execution roots are passed explicitly via `TaskBoardItem.execution_repo_root`,
  `QueueJob.execution_repo_root`, and `ExecutionContext.execution_repo_root`. Tools never rely on
  mutating process `cwd`.
- Successful work becomes a **merge candidate** only. Merge requires validated user intent
  (`mana-agent worktree merge <task-id> --yes`) and the existing Git safety policy.
- Dirty, failed, interrupted, or review-rejected workspaces are retained for inspection;
  destructive cleanup requires explicit force intent.

CLI: `mana-agent worktree list|create|status|resume|diff|merge|remove`.

Disable with `MANA_MANAGED_WORKTREES_ENABLED=false` when the existing non-worktree coding path is required.

### Coding orchestration (work queue + decision lifecycle)

The adaptive scope, evidence, delegation, communication, and stop contracts are
described in [`adaptive-coding-runtime.md`](adaptive-coding-runtime.md).

- **`src/mana_agent/multi_agent/runtime/agent_work_queue.py`** is the orchestration spine.
  It defines:
  - `WorkItem`: a unit of work (tool call + gate + priority + dependencies +
    fingerprint)
  - `AgentWorkQueue`: a dependency-aware, fingerprint-deduplicated queue
  - `EventBus` + `TaskBoard`: status transitions and a live renderable progress view
  - `WorkQueueRunner`: `claim -> execute -> classify -> broadcast -> sniff`
  - `JobSniffer`: a hook for the coding-agent to emit follow-up jobs
  See: `src/mana_agent/multi_agent/runtime/agent_work_queue.py:1-1969`.

Key lifecycle details from the implementation:

1. **Queue submission**: jobs are enqueued via `AgentWorkQueue.submit()`.
   Fingerprints prevent redundant work for idempotent kinds (discover/search/read).
2. **Claiming**: the runner claims the highest-priority job whose dependencies are
   satisfied.
3. **Execution + classification**: execution is done through an injected
   `execute(item) -> WorkResult`. Runner classifies results into `done/failed/retry`.
4. **Sniffed follow-ups**: when a job finishes successfully, the sniffer may enqueue
   additional jobs.
5. **Mutation phase + verification gate**: edit jobs compile/execute registered
   mutation tools, then verification is summarized from the execution trace.
   If required deliverables are missing or verification fails, the run is blocked
   without fabricating content.

### Tool worker and tool manager processes

This architecture assumes tool execution is delegated to a “worker” client.
The queue runner itself stays deterministic by injecting the worker executor:

- `QueueManager` owns a `worker_client` and builds a worker executor using
  `make_worker_executor()` (imported in `QueueManager.run`).
  See: `src/mana_agent/multi_agent/runtime/agent_work_queue.py` around `QueueManager.run`.

### Mutation commands (the contract for edits)

Mutation tool execution uses a typed command contract:

- The queue executor calls `execute_registered_mutation_command(repo_root, command)`.
  This validates the `MutationCommand` and routes to safe repository mutation tools
  (`write_file`, `create_file`, `delete_file`, `apply_patch`, `apply_patch_batch`).
  See: `src/mana_agent/multi_agent/runtime/agent_work_queue.py` `execute_registered_mutation_command`.

### Repository access and mutation tools

- **Patch application**: `src/mana_agent/tools/apply_patch.py` implements a Codex-style
  patch format with strict path validation and optional read-before-patch safety.
  It also writes patch history under the configured logs directory.
  See: `src/mana_agent/tools/apply_patch.py:1-447`.

### Native inference and repository retrieval

`mana_agent.llm` owns typed messages, requests, responses, usage, streaming events,
provider encoding, and explicit continuation receipts. OpenAI uses Responses;
OpenRouter, NVIDIA, xAI and custom endpoints use Chat Completions; Anthropic uses
Messages. Protocol selection and provider request settings are explicit configuration.
The engine never executes tools, chooses agents, updates TaskBoard, or finalizes goals.

One evidence registry supplies capabilities to routing, configuration and accounting.
The configured Main model selects among eligible execution candidates. Deterministic
code validates the selection, execution mode, budgets, isolation and verifier authority.
Missing capability evidence blocks the operation with a settings action.

`SearchService` uses existing repository text search and reads. It needs no index,
embedding model, or API credential. Index commands perform local chunk/symbol
analysis only. The retired workspace semantic mode returns an actionable error.
Independent memory-provider search remains available through its own contracts.

See [native engine configuration, recovery and acceptance](native-llm-engine.md).

### Skills and progressive skill loading

- **`src/mana_agent/skills/manager.py`** loads skills from:
  - project-local `skills/`
  - global user skills under `~/.mana/skills/`
  - built-in skills bundled in the package

It also supports building a skill index and reading individual skills.
See: `src/mana_agent/skills/manager.py:1-441`.

The trusted Experience-to-Skill Workshop is isolated under
`src/mana_agent/builtin_skills/skill_creator/`. It runs only after the normal
act, verify, summarize, and outcome-recording lifecycle:

```text
Task outcome -> deterministic eligibility -> typed model draft -> validation
  -> ~/.mana/skill-proposals/ -> explicit review -> ~/.mana/skills/
```

The evaluator and confidence calculation are deterministic. The model-dependent
generator returns a typed `SkillDraft`; recorded task events remain the evidence
authority. `ProposalStorage` performs locked atomic writes and keeps proposals
and quarantine outside active skill loading. Installation revalidates, preserves
provenance, updates the active index, and refuses silent overwrite. Workshop
errors emit shared execution events without changing the original task status.

### UI and rendering layer

- **`src/mana_agent/ui/banner.py`** renders the CLI banner and compact mode headers.
  See: `src/mana_agent/ui/banner.py:1-56`.

- **`src/mana_agent/renderers/html_report.py`** renders HTML for analyze/describe/report
  flows using helper primitives (sections, badges, tables, details blocks, copy buttons).
  See: `src/mana_agent/renderers/html_report.py:1-613`.

## Loop-Driven Architecture & TaskBoard State Authority

Mana-Agent enforces a strict architectural triad where **Autonomous Loop decides and executes, TaskBoard records and exposes authoritative task state and progress, and Execution Supervisor enforces runtime lifecycle and safety**:

```mermaid
flowchart TD
    User([User Request / Goal]) --> Loop["Autonomous Loop (Execution Brain)"]
    Loop --> Evaluator["Continuation Evaluator (Model-Directed Decisions)"]
    Loop <--> TB["TaskBoard (State & Progress Authority)"]
    Loop <--> Sup["Execution Supervisor (Leases, Fences & Checkpoints)"]
    Loop --> Steps["Tool Execution / Specialist Agents"]
    Steps --> Evidence["Collect Evidence & Verify"]
    Evidence --> TB
    Evidence --> Loop
    Evaluator -->|"CONTINUE / REPLAN"| Loop
    Evaluator -->|"FINALIZE (Verified Goal)"| Verified([Verified Completion])
```

### Architectural Responsibilities

1. **Autonomous Loop — Execution Brain (`AutonomousExecutionController`)**:
   - Owns the execution cycle and selects the next action.
   - Evaluates progress against the original user goal using model-directed decisions (`CONTINUE`, `REPLAN`, `FINALIZE`, `WAIT_FOR_USER`, `BLOCKED`).
   - Reads TaskBoard state to understand completed and remaining work.
   - Automatically continues pursuing the user's goal until verified completion or a legitimate stopping condition.
   - Evaluates goal satisfaction independently of whether TaskBoard has pending items (does not stop prematurely just because items are crossed off).

2. **TaskBoard — Task State and Progress Authority (`TaskBoard`)**:
   - Acts as a supporting task-management workspace and the single source of truth for task progress, subtasks, dependencies, blockers, and verification records.
   - Supports CRUD operations, crossing off, reopening, and live progress reporting.
   - Never independently controls the execution loop, selects tools, or makes autonomous continuation decisions.

3. **Execution Supervisor — Runtime Lifecycle & Safety Boundary (`ExecutionSupervisor`)**:
   - Enforces runtime leases, attempts, heartbeat, fences, cancellation, checkpoints, and recovery.
   - Synchronizes lifecycle events with TaskBoard without creating competing authoritative states.

### Model-Directed TaskBoard Operations

The model interacts with TaskBoard through registered tools (`taskboard_create_task`, `taskboard_update_task`, `taskboard_delete_task`, `taskboard_mark_completed`, `taskboard_verify_task`, `taskboard_reopen_task`, `taskboard_mark_blocked`, `taskboard_add_subtask`, `taskboard_get_progress`):
- `taskboard_create_task`: Create tasks and subtasks dynamically.
- `taskboard_mark_completed`: Mark task completed with execution summary.
- `taskboard_verify_task`: Verify task with independent executed verification results.
- `taskboard_reopen_task`: Reopen tasks when verification fails or replanning occurs.
- **Verification Invariant**: A checked-off task is never equated with verified completion. Verification requires independent executed evidence.

## Unified Routing and Autonomous Loop Execution

Mana-Agent integrates routing directly into the `AutonomousExecutionController`. The Autonomous Loop operates as the single execution authority for all user requests, eliminating independent routing execution flows and fragmented execution controllers.

### 1. Single Execution Authority & Strategy Hints
All requests enter the universal Autonomous Loop regardless of complexity. Routing operates as an internal Loop capability, translating request classifications into strategy hints:
- `simple`: Direct conversational answers or single-turn questions.
- `coding`: File edits, patch applications, and native coding engine workflows.
- `multi_task`: Compound requests requiring DAG decomposition into TaskBoard child tasks.
- `research`: Repository searches, semantic index queries, and discovery.
- `tool`: Specific tool invocations, shell executions, and MCP actions.
- `batch`: Bulk file operations and batch processing.
- `gitops`: Version control operations and PR management.

### 2. The 10-Step Unified Execution Cycle
The Loop continuously coordinates execution through a unified 10-step cycle:
1. **Receive user request**: Registers task in Execution Supervisor and emits `loop.turn_received`.
2. **Analyze intent and context**: Ingests workspace context, relevant memories, and previous turn state.
3. **Select or revise execution strategy**: Model selects the initial strategy from hints or dynamically updates strategy during execution without restarting the loop.
4. **Decompose work when necessary**: For compound or multi-task requests, decomposes work into ordered subtasks with dependencies and acceptance criteria.
5. **Create or update TaskBoard entries**: Authoritatively registers subtasks on the TaskBoard.
6. **Select ready actions and tools**: Identifies subtasks whose dependencies are completely satisfied.
7. **Execute operations**: Executes operations sequentially, in parallel (with file-conflict avoidance), or in batches.
8. **Collect results and update execution state**: Gathers execution evidence, records touched files, and updates TaskBoard and metrics.
9. **Verify results and goal satisfaction**: Evaluates completion contracts and independent verification evidence.
10. **Continue, replan, recover, or finish**: Employs typed continuation decisions (`CONTINUE`, `REPLAN`, `FINALIZE`, `WAIT_FOR_USER`, `BLOCKED`).

### 3. Unified TUI Activity Representation
The disconnected tool cards and disparate progress streams are replaced with a single continuously updated activity stream:
```text
◌ User turn received
✓ Autonomous Loop initialized
◌ Iteration 1 — Analyze request
✓ Strategy: multi_task
✓ TaskBoard updated
◌ Iteration 2 — Execute ready tasks
  ↳ Tool A — Running
  ↳ Tool B — Running
✓ Parallel operations completed
◌ Iteration 3 — Verify results
✓ Goal satisfied
✓ Execution completed
```


## Data Flow (end-to-end)

### A. Analyze / describe / report artifacts
1. A CLI/command handler selects an analyze/describe/report mode.
2. Services run analysis and generate artifact payloads.
3. Renderers convert payloads into Markdown/HTML artifacts.
4. Output format selection is shared via `commands/analyze_formats.py`.

### B. Ask (indexed Q&A)
1. `AskService.ask()` chooses semantic index search when present.
2. Repository retrieval calls existing text/symbol search tools directly, independent of analysis indexes.
3. `QnAChain` produces the final answer from retrieved snippets.
See: `src/mana_agent/services/ask_service.py:1-448`.

### C. Coding / mutation workflows (agentic loop)
1. The gateway validates the selected workflow and opens a supervised
   assignment. Internal AUTO and DEBUG let the model select each action.
2. Working Context and the assignment checkpoint keep settled source,
   changes, diagnostics, and verification results available for later
   decisions. ToolRunner enforces each operation's scope and permission.
3. A legacy queue preview uses the planner's decision. An unavailable
   planner leaves the checklist empty and cannot trigger execution.
4. Completion depends on the required current verification receipts and
   observed changes.

See [the adaptive coding runtime](adaptive-coding-runtime.md).

## Repository Layout

```text
src/mana_agent/
  agent/                 # task decisions, repository investigation, and verification
  analysis/              # static analysis + chunk helpers
  commands/              # CLI/chat command surface and output format contracts
  config/                # settings, runtime config
  dependencies/          # dependency graph support
  describe/              # repository description flow
  multi_agent/runtime/                   # prompt chains, agents, tool managers/workers, queue
  parsers/               # source parsing entry points
  prompting/             # stable/ephemeral prompt assembly and memory snapshots
  renderers/            # HTML rendering and export helpers
  services/             # ask/analyze/report orchestration services
  skills/               # skill loading and skill index matching
  builtin_skills/       # trusted non-user-loadable capabilities (skill-creator)
  tools/                # repository access + safe mutation tools
  ui/                   # console UI helpers
  utils/                # guards, IO, discovery, helper glue
  llm/                  # Native inference, providers, capability evidence and probes
```

## Related Docs

- [Overview](./01-overview.md)
- [Live Canvas and A2UI](./live-canvas.md)
- [Project Diagram](./07-diagram.md)
- [README](../README.md)
- [Resilient Execution Supervisor](./29-resilient-execution.md)

## Public activity projection

The existing `ExecutionEventHub` is the public activity publication path for
Textual, Rich, Desktop, REST, and WebSocket consumers. `chat/activity.py`
normalizes aliases, preserves ownership and operation correlation, and filters
and redacts public fields before delivery and journaling. `activity_context.py`
carries original attempt authorization; parent-side IPC callbacks validate that
context without exposing lease credentials. Recorded TaskBoard and supervisor
changes publish observations after persistence. The Autonomous Loop still
chooses and executes; TaskBoard still owns progress; the supervisor still owns
lifecycle and safety. Activity is a read-only projection, not another controller.

Public sequence is conversation order, while producer sequence remains separate.
Portable file locks serialize journal append/allocation; ordered callbacks drain
outside those locks. Consumers recover forward pages from a contiguous cursor.
UI projections retain active operations plus bounded recent history inside Main
Activity and Coding Activity. Internal coding events use Coding Activity; there
is no separate archive panel. See [regression contracts and verification](regressions/agent-activity-visibility.md).
