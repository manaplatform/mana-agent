# Resilient Execution Supervisor

Native tool execution uses the [hierarchical ToolRunner boundary](regressions/hierarchical-tool-execution.md)
with existing action receipts, attempt fencing, and checkpoint/result authority.
Activity journals and retained-output APIs are observations, never recovery
instructions. Lost operation replies require reconciliation rather than replay.

Human input uses the durable inbox described in
[Durable Human-in-the-Loop Inbox](32-durable-human-inbox.md). A supervised branch
stores `waiting_inbox_item_id`, an explicit approval/clarification wait reason,
structured `human_inputs`, and consumed resume-claim IDs. Suspension requires the
branch's durable checkpoint, clears only that branch's worker lease, and leaves
siblings runnable. A terminal valid response queues exactly the referenced branch;
restart reconciliation can finish a response persisted before the resume write
without executing the continuation twice.
Task schema version 4 adds these human-wait fields through typed defaults, so
older task records remain readable and are upgraded on their next write.

Scoped memory capsule revision maps are part of durable task, checkpoint, and result-escrow state. Child execution records identify exactly which delegated capsule revisions they received; restart and retry preserve that map instead of rebuilding broad parent history. Result escrow records returned capsule revisions without treating task completion as shared-memory approval. See [Scoped shared-memory capsules](30-scoped-memory-capsules.md#delegation-and-execution-lifecycle).

The execution supervisor is the durable authority for long-running root tasks,
delegated children, attempts, recovery, and successful completion. It extends
the existing taskboard and gateway lanes: taskboard IDs remain the public task
identity, while each retry or reassignment receives a new attempt ID.

## Lifecycle

Unresolved coding research retains the same task/attempt authority. Search reservations,
outcomes and continuation delivery receipts are checkpointed; a started coding continuation
with uncertain effects requires reconciliation rather than replay. Main Model clarification
uses the durable human inbox and resumes its original branch. See [coding research recovery](regressions/coding-bug-research.md).

Non-terminal states are `created`, `queued`, `leased`, `running`,
`checkpointing`, `waiting`, `retry_scheduled`, `replanning`, `cancelling`, and
`completed_pending_verification`. Terminal states are `cancelled`, `failed`,
`budget_exhausted`, `recovery_review_required`, and `completed`. Every transition is validated and compare-and-set persisted.
An invalid transition emits an immutable `invalid_transition` event and raises
a typed error without executing another action.

```text
created → queued → leased → running → completed_pending_verification
                         ↘ checkpointing / waiting ↗          ↓
                         ↘ retry_scheduled → queued         completed
                         ↘ replanning → queued
                         ↘ cancelling → cancelled
                         ↘ failed
```

User-visible success comes only from `completed`; child text and lane success
claims cannot bypass `completed_pending_verification`.

## Storage, leases, and attempts

Local mode requires no external service. Atomic JSON records and immutable
JSONL events are stored under:

```text
~/.mana/execution/
  tasks/ attempts/ actions/ checkpoints/ results/ artefacts/ events/ logs/
  results_by_execution/ results_by_task/ results_by_attempt/
  results_index_meta.json recovery_reconciliation/
```

Execution result lookup uses those identity indexes. Index files store result
IDs and identity fields only. Authoritative payloads remain in `results/`.
A confirmed indexed miss does not scan unrelated result JSON. Incomplete or
corrupt index coverage is repaired before absence is reported. Legacy stores
migrate once; migration progress is persisted in `results_index_meta.json` so
routine chat startup does not rescan historical payloads.

Chat gateway, Fleet, and the lane coordinator share one process-scoped
execution supervisor for the same store. Initialization recovery is
single-flight: concurrent callers join the in-flight operation, and success is
recorded only after recovery completes. Runtime `recover()` remains available
after interruption, restart, checkpoint restoration, and authorized recovery.

Temporary files are flushed and atomically replaced. A cross-process lock
guards compare-and-set updates and lease acquisition on Windows, macOS, and
Linux. Task record reads retry brief permission denials during replacement
with bounded backoff. Recovery scans still stop on persistent read errors or
invalid task records. Execution logs rotate to one bounded previous segment.
Secret-shaped fields and payload values are redacted before persistence.

A worker must present the current task ID, attempt ID, and unguessable lease
token to start, heartbeat, checkpoint, or publish a result. Heartbeats extend a
bounded lease. Once the lease expires or is replaced, constant-time token and
attempt checks reject the stale worker's result. Only one queued task claimant
can create the active attempt. Raw lease credentials remain memory-only; task,
attempt, and escrow records persist only SHA-256 token hashes.

## Checkpoints and result escrow

Checkpoints are schema-versioned and record resumable payload, completed and
pending steps, tool results, workspace/Git references, generated files, and
verification state. Recovery uses a checkpoint only when a typed
`RecoveryDecision` explicitly selects `resume_checkpoint` and the checkpoint
still validates.

When a new gateway request has stopped task candidates, a separate strict model
decision compares the complete new request with candidate intent and progress.
It selects `resume_checkpoint`, `retry_task`, `return_verified`, `reverify`,
`start_fresh`, or `stop` and
records same-work, freshness, checkpoint-validity, repeat-safety, and
continuation-safety judgments. `resume_checkpoint` continues exact saved progress
when the checkpoint remains valid. `retry_task` reuses the exact durable task ID
when the work is stable and equivalent and a full restart under that identity is
appropriate—including when a checkpoint is listed but should not be continued;
the decision must leave `checkpoint_id` empty. `replan_task` likewise keeps the
task identity while authorizing a revised plan before the next attempt.
Current or account-backed information such as prices, mailbox state, calendar
state, news, weather, availability, and remote state must be fetched through a
fresh execution rather than restored from stale checkpoint evidence. The
runtime validates the exact selected task or task/checkpoint pair and rejects
missing, invalid, inconsistent, or unsafe decisions without choosing a fallback
action.
An approved resume supplies the executor with redacted completed steps, pending
steps, resume payload, workspace/Git references, and generated-file state; it
does not expose stored tool results or treat checkpoint data as instructions.

Child results are atomically written to `results/` before the task advertises
the result ID. The parent reads unacknowledged escrow entries and durably
acknowledges consumption. A restart after child completion but before parent
notification therefore re-delivers the same result without re-executing the
child.

Escrow records persist the `produced → stored → available → delivery_pending →
delivered → acknowledged/rejected` lifecycle. The attempt generation is stored
with every result and action. A result or action update from an older generation
is rejected even if a delayed worker still has its old process-local state.

## Retry and recovery safety

Every task and consequential action records one side-effect classification:
`read_only`, `idempotent`, `conditionally_idempotent`, `deduplicated`,
`compensatable`, `non_idempotent`, or `unknown`. Read-only work
is safely recoverable. Idempotent/deduplicated retries require a stable
idempotency key. Compensation must have been selected explicitly. Unknown work
may resume from the exact model-selected checkpoint, or restart under the same
task ID only when the strict recovery decision explicitly confirms equivalent,
non-live work whose actions are safe to repeat and no irreversible side effect
was recorded. Unapproved unknown retries and non-idempotent ambiguous work fail
for intervention. The error warns when the external action may already have
occurred.

An expired lease after execution begins is treated as ambiguous whenever the
runtime cannot safely repeat the work. The task transitions to the terminal
`recovery_review_required` state and writes a durable intervention record before
its lease evidence is cleared. That record preserves `task_id`, `execution_id`,
attempt ID, interrupted execution state, last lease owner and expiry, terminal state, and whether external
side effects are possible. Checkpoint recovery exposes it as:

```json
{"status":"blocked","reason":"AMBIGUOUS_LOST_LEASE","action":"human_review_required"}
```

It never resumes, retries, replans, or starts a duplicate execution for that
record; a human must reconcile the external outcome first.

Infrastructure, model, tool, verification, lease-loss, and replan budgets are
tracked separately. Backoff is exponential with deterministic jitter and a
configured cap. Task identity remains stable while attempts change. A typed
`RecoveryDecision` carries the source decision ID, action, category, reason,
selected agent/worker/model, checkpoint, and `safe_to_continue`; invalid or
missing decisions stop without fallback routing.

New task allocation checks both the TaskBoard projection and the authoritative
supervisor store. A missing or stale projection therefore cannot reuse a durable
task identity with a different immutable contract.

Startup recovery is idempotent. It reconnects parent-child links, re-verifies
escrowed results, marks expired attempts lost, schedules only policy-safe work,
preserves ambiguous side effects for review, and repairs the LaneCoordinator and
TaskBoard projections from supervisor state. Queue and retry state remain visible
throughout recovery.

## Authoritative ownership and projections

- `ExecutionSupervisor` owns logical task/attempt state, retry and resume
  eligibility, checkpoint validity, escrow acknowledgement, verification, and
  final completion.
- `LaneCoordinator` owns lane admission, capacity, queueing, workers, handoffs,
  file/repository locks, and resource reservations. `finish(COMPLETED)` submits
  evidence; it does not declare logical success.
- `TaskBoard` is a compatibility/UI projection. `DONE` is accepted only through
  a supervisor completion projection containing the durable result ID and passed
  verification manifest. The projection holds the TaskBoard write lock from
  cached-row lookup through persistence, so a compound scheduler's refresh
  cannot replace the row mid-update. Duplicate memory matches remain advisory
  and are never created as `SKIPPED` work.
- `ExecutionManager` owns provider-neutral sandbox/process lifecycle only. Its
  spec, handle, request, result, and events carry execution, root task, attempt,
  checkpoint, session, workspace, and repository identity; sandbox readiness or
  exit code does not establish task completion.
- `ContextCostGovernor` is the model/tool-call admission and accounting
  authority. It atomically reserves estimated concurrent spend, preserves a
  verification reserve, releases unused reservations, records actual usage once,
  and persists a content-addressed context manifest for every admitted or blocked
  model call.

TaskBoard state writes now use file flush, atomic replacement, and directory
flush. Corrupt state fails closed instead of silently becoming an empty board.
Schema-version 2 supervisor, checkpoint, and TaskBoard records load older fields
through defaulted typed models; new records add attempt generations, execution
scope/linkage, expanded checkpoint references, escrow lifecycle, and action
receipts. TaskBoard context compaction stores the complete redacted source in the
existing context artifact store and returns a hash-checked retrieval envelope.

### Compound child completion during TaskBoard refresh

The 2026-11-20 CI report showed a completed private-memory child followed by a
blocked reporting child. The assertion output omitted the reporting child's
blocker. The TaskBoard refresh path introduced in `bcc7714` can cause this
symptom when it replaces an unchanged cached row after the completion worker
has obtained that row but before the worker mutates it. Previously only the
final `save()` was locked. It iterated the replacement row, dropping the
verified update to the detached object. `MultiTaskOrchestrator` then correctly
blocked the child's completion when it could not find the verified TaskBoard
record.

`TaskBoard.project_supervisor_completion()` now uses the existing write lock
around the entire projection. Supervisor evidence requirements and stored
formats are unchanged. The regression test pauses a worker after it reads the
cached row, attempts a refresh on the scheduler thread, and checks the cached
and persisted completion against the actual supervisor receipt. The memory
workflow test also reports the child blocker if the status assertion fails.

**Do not reintroduce** a gap between the completion row lookup and its save
where refresh can replace that row.

User-owned verification (pending)

```bash
python -m pytest -q tests/gateway/test_multi_task_orchestration.py -k 'taskboard_refresh_preserves_supervised_child_completion or multi_task_child_inherits_authorized_memory_routing_context'
```

## Completion contracts

Supported contracts are `file_exists`, `directory_exists`, `git_diff_present`,
`git_commit_exists`, `command_succeeded`, `structured_result_valid`,
`remote_resource_confirmed`, and registered `custom_verifier`. File checks
enforce the allowed workspace, type, minimum size, optional checksum, and
optional modification by the active attempt. The resulting manifest records
existence, size, SHA-256, attempt provenance, and verification time.

If any check fails, the claimed result remains in escrow and the task stays
`completed_pending_verification`; it never emits final success.

## Execution-path integration

Gateway lane reservations create the supervisor record with the same taskboard
ID before Codex, an internal/model-routed agent, a local tool, Docker, SSH, or a
remote runtime starts. Lane handoffs reuse a live attempt rather than claiming a
second lease, while process restarts deliberately discard the raw in-memory
lease token and wait for safe recovery. Fleet runs are durable parents whose
platform jobs are supervised children. A2A delegation and each claimed cron or
automation run hold their own leases; Teach-generated automation jobs use that
same path. Automation retry definitions must declare side-effect safety before
more than one attempt is permitted.

The supervisor executes the agent/model/worker selected by the existing typed
routing or recovery decision. It validates those identifiers and never selects
a substitute route, default tool, fallback agent, or recovery workflow.

## Parent waits and cancellation

Parent progress supports `fail_fast`, `wait_all`, `best_effort`,
`minimum_success_count`, and `dependency_graph` policies plus an absolute
deadline (defaulting to the existing routing task timeout). Status always reports active blockers and whether the deadline has
elapsed, preventing an invisible indefinite wait.

When a task’s wall-clock deadline has already elapsed, recovery must not requeue
that task identity. Retry, checkpoint resume, and replan refuse deadline-dead
tasks; chat/gateway recovery creates a **new** task with a fresh deadline (and
lineage links) instead of failing the turn with `task wall-clock deadline
exceeded` on a dead retry. Children also cannot be attached under a deadline-dead
parent, which would inherit an already-elapsed deadline.

Cancellation propagates child-first and uses a cooperative cancellation state.
Logs, checkpoints, partial artifacts, and escrow are retained. A task that has
entered an explicitly marked irreversible side-effect phase remains active with
`blocked_by_side_effect`; the supervisor does not pretend that cancellation
reversed the external action.

### Realtime coding deadline during checkpointing

In the November 20 run (`task_20261120_000016` and coding child
`task_20261120_000017`), the child reached the configured 30-minute deadline
while saving native continuation state. It had already saved 36 checkpoints.
The supervisor correctly fenced the write, but the gateway rendered the
backend's error list and marked both tasks as waiting. The resulting status
could suggest resuming an already expired task.

Each checkpoint collects unacknowledged child results, and its lifecycle events
can check for existing terminal escrow before advertising resume eligibility.
For a live task with no indexed result, both lookups decoded historical escrow
files on every scan. The local store now reuses the identity of each validated,
unchanged result file. Matching payloads and acknowledgments are read from disk.
New, replaced, or changed files are checked again. Legacy results without an
execution index still participate in lookup, and corrupt or incompatible
escrow still raises its existing error. No stored records need migration.

If an attempt reaches its deadline, the lane reports `timed_out` and the
supervisor records the failure. The workflow reports `DEADLINE_EXPIRED`,
retains saved checkpoints and tool outcomes, and directs the operator to review
partial work before submitting a fresh task. Completion at the deadline uses
the same timeout classification. Explicit approval and clarification waits
continue through the durable inbox path.

**Do not reintroduce** repeated decoding of unchanged, unrelated escrow on
checkpoint lookups or an ordinary waiting state for a deadline-expired attempt.
Keep deadline and lease checks on tools, checkpoints, and result publication.

User verification covers the active coding path, result publication at the
deadline, historical lookup, and existing recovery contracts. The agent did
not run these tests or replay the live task.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_result_escrow_recovery.py -k 'adaptive_coding_deadline or adaptive_coding_resumes_after_a_model_wait_failure or finish_records_expired_deadline or checkpoint_escrow_scans'
venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/execution_supervisor/test_supervisor_core.py -k 'deadline or wall_clock'
```

## Operator workflows

Successful verified file generation:

```bash
mana-agent tasks status task_123
mana-agent tasks artefacts task_123
# state: completed; verification.status: passed
```

Worker loss and safe read-only recovery:

```bash
mana-agent tasks recover
mana-agent tasks status task_123
# old attempt: lost; state: retry_scheduled; checkpoint retained
```

Blocked non-idempotent retry:

```bash
mana-agent tasks retry task_123
# refuses: action may already have occurred; no retry scheduled
```

The retry command automatically creates a typed operator decision bound to the
task ID and uses the `model` retry budget by default. Use `--category` to select
a different budget, or `--decision-json` for a standalone advanced recovery
decision. Do not pass the taskboard's `decisions.json` registry: those entries
describe routing and do not authorize recovery. Automatic attachment does not
bypass side-effect, idempotency, checkpoint, or retry-budget validation.

Cancel a parent with children:

```bash
mana-agent tasks cancel task_parent --reason "request withdrawn"
mana-agent tasks tree task_parent
# cancellable descendants are cancelled child-first; irreversible work is flagged
```

Completed child waiting in escrow after restart:

```bash
mana-agent tasks status task_parent
# parent progress and unconsumed child result remain durable
mana-agent tasks recover
```

The authenticated API mirrors these operations under `/api/v1/tasks` and
publishes live events at `/api/v1/tasks/ws/events`. The Desktop Taskboard view
shows the same task/attempt IDs, leases, heartbeats, budgets, checkpoints,
children, artifacts, failures, and recovery reasons. Frequent heartbeat events
remain durable in execution logs and are aggregated to at most one live UI
update per task per minute.

## Troubleshooting

Use `tasks logs` for the immutable transition history, `tasks tree` for blocked
descendants, and `tasks artefacts` for verification evidence. Run `tasks
recover` after an operator-confirmed service interruption. Do not manually edit
task JSON. For a corrupted checkpoint, select another valid checkpoint through
the model decision layer or restart only if the side-effect policy permits it.


## Deferred OpenAI Batch operations

Explicit Batch tasks use `waiting_for_batch` with an operation ID, provider expiry,
checkpoint, and resume operation. A background provider poll is a wake observation;
it does not execute tools, choose the next action, or verify the goal. The
Supervisor releases the old lease while waiting and requires fresh authority for
the matching resume. TaskBoard remains the task/progress record, and the
Autonomous Loop advances model/tool and continuation phases.

Default active execution time is paused for eligible root waits; explicit and
active-parent deadlines are preserved. Idle polls do not consume model turns.
Human approval waits are distinct and cannot be bypassed by Batch completion.
See [Batch execution](26-openai-batch-api.md) and the
[permanent regression note](regressions/batch-and-followup-context.md) for failure,
reconciliation, result delivery, and user-owned verification details.

## Activity during recovery

Public activity carries the original supervisor attempt and generation and is
fenced using the original worker token, running state, and cancellation state.
Recovery never refreshes a stale publisher's authorization from current state.
Committed supervisor transitions remain separate from tool observations and
model explanations. The latter never count as verification evidence.

The shared journal allocates sequence numbers with its append under a portable
lock. Subscriber callbacks run outside storage/publication locks. WebSocket
replay reads every forward page through its initial high-water mark; overflow
requires durable replay from the last contiguous cursor. Private historic
records are omitted without losing cursor continuity. Storage/recovery failure
is visible as degraded activity and cannot change execution state. See
[the activity regression note](regressions/agent-activity-visibility.md) for limits
and user-owned cancellation/recovery checks.
