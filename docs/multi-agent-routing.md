# Multi-Agent Routing

Production chat enters through `AgentChatGateway`, lane admission, and the
Autonomous Loop. The legacy `MainAgent` API remains a separate compatible entry;
the gateway does not start another MainAgent lifecycle. Both paths share the
registered execution boundary and existing TaskBoard/supervisor state.

## Hierarchy

Repository execution now follows MainAgent → CodingAgent → deterministic
ToolRunnerAgent (persisted role alias `tool_worker`). Other listed specialists
retain advisory/domain responsibilities; VerifierAgent delegates repository
execution through CodingAgent while retaining verification judgment. See the
[authority, compatibility, and user-owned acceptance contract](regressions/hierarchical-tool-execution.md).

```text
MainAgent / admitted gateway task owner
  ├── CodingAgent
  │     └── ToolRunnerAgent (deterministic registered execution)
  └── HeadDecisionAgent
        ├── PlannerAgent
        ├── ResearchAgent
        ├── ToolAgent ── domain ToolRunner
        ├── VerifierAgent ── repository checks delegated to CodingAgent
        ├── ReviewerAgent
        └── SummarizerAgent
```

## TaskBoard

TaskBoard state is persisted in `.mana/taskboard/state.json`; append-only events
are written to `.mana/taskboard/history.jsonl`. Tasks store status, risk,
assigned agents, required capabilities, files, queue jobs, plan, evidence,
assumptions, blockers, discussions, decisions, and verification results. Compound
roots additionally persist child IDs, decomposition ID mappings, and aggregate
progress; children persist explicit TaskBoard dependencies, entry route, lane,
acceptance criteria, routing evidence, verification, artifacts, approvals, and
result summary. Older TaskBoard JSON remains loadable because these fields have
empty backward-compatible defaults.

## Communication And Decisions

Agents exchange concise structured messages through `MessageBus`. Complex,
mutation, ambiguous, or higher-risk requests open a `DecisionRoom`, where
HeadDecisionAgent records the selected route, rationale summary, risks,
assumptions, rejected options, assigned agents, and verification needs.

Production CLI, TUI, and Desktop AUTO/DEBUG turns stay on `AgentChatGateway`.
The gateway does not start a second MainAgent lifecycle. Optional adaptive
multi-agent execution can address up to four Coding slots and eight advisory
Tools model slots. Peer consultation is a model-selected, read-only operation.
Board updates can publish through the shared broadcast interface. See
[Multidimensional agent broadcast](multidimensional-agent-broadcast.md).

## Queue And Tools

CodingAgent submits selected operations to ToolRunner. Internal sequential,
parallel, batch, and programmatic calls share the same boundary. Legacy
QueueManager jobs remain FIFO with priority ordering; ToolsManager adapts them
to the same runner. Both paths serialize mutations against the assigned workspace.
ToolsManager retains the existing repository-safe commands and blocks dangerous shell operations such as
`rm -rf /`, `.env` reads, `printenv`, `git reset --hard`, and `git clean -fd`.

## Gateway specialist lanes

The production `AgentChatGateway` is the outer resource owner for CLI, TUI, Desktop, API, connector, and automation turns. It coordinates the `artifact`, `media`, `canvas`, `coding`, `research`, `review`, `verify`, `release`, and `operations` lanes before dispatching into the existing agent/taskboard/queue runtime. There is no second orchestration entry point.

Lane contracts define ownership, handoffs, tool capabilities, model restrictions, per-lane concurrency, subagent limits, token/cost budgets, priority, repository/write requirements, lock policy, timeout, and retry policy. The coordinator also applies global, provider/model, repository-mutation, and per-session limits. Capacity-constrained work remains queued and interactive priority precedes background priority without changing task identity.

Routing budgets are consumption-aware. Before each decision, the gateway feeds
the shared ledger's remaining task-token and session-cost values into
`RoutingBudgets`. Subagents, workers, competitions, reviewers, verifiers, and
retries receive bounded child ledgers; allocations cannot exceed the parent's
remaining reservation unless the existing routing decision explicitly permits
a controlled override. The verification reserve remains governed by
`MANA_ROUTING_VERIFICATION_RESERVE_RATIO`.

Every shared model-client call accounts protected system/safety instructions
and the current request separately from history, retrieval, schemas, and tool
results. Degradation removes idle schemas and exact duplicates before
reversible result compression and old-history eviction. It never slices the
final prompt. Enforce-mode failures stop before a provider call rather than
selecting a fallback model or tool.

Active-task fingerprints include normalized intent, repository, workspace, session, target files, lane, and parent relationship. Equivalent active work attaches to the existing task. Review and verification remain distinct lane stages in the same lineage and therefore are not collapsed into their coding stage.

## Compound request orchestration

`AgentChatGateway` exposes `multi_task` as a first-class, tool-free entry route.
Its structured planner decomposes a compound goal, persists one root and its
children in the existing TaskBoard, and schedules the validated DAG with bounded
concurrency. Every child returns to the same typed entry-routing authority and
then enters its selected specialist lane; the parent never claims child tools or
capabilities. QueueManager, lane capacity, workspace/repository/file locks,
permission approvals, cancellation, budgets, and verification remain in force.
Main coding review runs in the background and publishes requested and decided
events on the broadcast hub.

Independent read-only children may overlap. Dependencies wait for successful
prerequisites, mutations remain lock-serialized, and capability failures or
approval waits remain local to the owning child. The root aggregates structured
child status and never reports full success after partial completion. `/tasks`,
`/task`, Desktop/TUI events, WebSocket events, and traces use the same persisted
root/child identities. No second task store, scheduler, frontend path, or public
orchestration entry point is introduced.

Child workers inherit the parent turn’s ContextVars (via `contextvars.copy_context`)
so routes that depend on process-local identity—especially `computer`—do not fail
with “authenticated client context” errors merely because they run on a thread-pool
worker. Identity is never synthesized for a missing parent scope.

Stopped multi-task roots that still list a checkpoint may be recovered with
`retry_task` or `replan_task` under the same durable task ID (decision
`checkpoint_id` empty), not only via `resume_checkpoint`. That avoids rejecting
a valid same-work restart when partial progress should not continue. When the
lane projection is missing but the durable supervisor task remains, recovery
rehydrates the gateway row before requeue. Blocked multi-task roots (lane
`blocked`, supervisor often `waiting` without a human-inbox wait) are recovery
candidates so a later chat turn can auto-select them without `/tasks`. Chat
turns use this decision matrix: existing checkpointed work → resume; failed
safe work → retry; blocked/reverted multi-task job → replan/retry under the
same root and reopen incomplete children so the job restarts from the first
unfinished step; otherwise create a new task. The `/task` control command does
not create tasks (`/task create`, `/task Execute`, and other reserved verbs or
non-id tokens are rejected). `/task cancel|pause|resume|retry|replan` may omit
the id only when exactly one candidate is available.

Multi-task budget coordination is parent-envelope based: after decomposition the
root reserves capacity for orchestration plus every planned child, then expands
that envelope before each child lane reservation so siblings do not starve under
a goal-only parent budget. When a live multi-task child revises its reservation
from a real provider-call forecast (coding/Codex, media, etc.), the same parent
envelope is expanded first so mid-run growth is not rejected by parent-remaining
checks. Child preflight sizing uses model and optional lane capacity only;
depleted shared session remaining from parent planning does not hard-fail child
admission. Actual provider calls still pass through the session context
governor. Missing or insufficient parent envelope capacity fails closed as a
blocked multi-task budget decision with no fallback route.

Lane-coordinator parent envelopes apply to every parent/child lane relationship,
not only multi-task: `reserve` and `recalculate_budget` grow the active parent
(and active ancestors) so the child’s required total plus active sibling
reservations fit under the parent reserved budget. Child growth therefore adds
into the parent envelope rather than aborting with a parent-remaining error.
Terminal parents (failed/completed/cancelled) do not constrain children, which
matches reserve-time policy for follow-ups under a finished task. Immutable
lane, session, and global caps still stop expansion with no fallback route.

## Verification

VerifierAgent records verification requirements for every mutation route and
stores `VerificationResult` rows on the TaskBoard. Existing command paths still
run their concrete tests or analyze flows after the mandatory multi-agent route
has been recorded.

## CLI Behavior

- Bare `mana-agent` records a MainAgent route and opens chat directly; there is
  no root application-mode menu. Explicit legacy mode flags still dispatch
  through the same route boundary.
- `mana-agent chat` records command start and each substantive user turn through MainAgent.
- `/analyze` inside chat records an analyze route before running the analyzer.
- `/plan` inside chat records a planning route before generating a plan answer.
- `mana-agent analyze` records an analyze route before generating artifacts.
- `mana-agent plan` records a planning route before rendering/saving the plan.
- `mana-agent continue` records a continuation route before resuming a run.
- `mana-agent skills init/list/show` record skill-command routes before reading
  or writing skill files.
- Coding/edit turns record a coding route with PlannerAgent, CodingAgent,
  QueueManager, ToolAgent, VerifierAgent, ReviewerAgent, and SummarizerAgent.

The live runtime now lives under `mana_agent.multi_agent.runtime`; the previous
top-level LLM runtime package path is retired.

There is no `--no-multi-agent` flag, `MANA_MULTI_AGENT=0` bypass, or config key
that disables multi-agent routing.
