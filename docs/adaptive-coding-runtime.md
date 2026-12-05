# Adaptive Coding Runtime

## Supervised AUTO and DEBUG

After the gateway validates an AUTO or DEBUG decision, realtime Internal
Coding receives one Coding-lane assignment. The native loop chooses its tools
from the authority of that assignment. It can read, edit, run a diagnostic,
or verify immediately. TaskBoard retains progress and tool receipts, and the
Execution Supervisor fences the attempt and confirms completion. Explicit PLAN
retains its exact-revision approval boundary. External Codex, explicit Batch,
and existing staged tasks keep their staged execution contracts.

`verify_coding_change` runs selected arguments in the assigned checkout for
realtime write tasks. Read-only verification uses the isolated Docker verifier.
A failed check returns its exit code and bounded output to Coding, which can
repair the implementation in the same attempt. Passing checks must match the
current versions of files associated with the assignment's tool receipts and
any observed source drift.

Selecting the same command again after a settled checkout check creates a new
receipt. An unfinished check or one with an uncertain outcome still requires
supervisor reconciliation before it can run again.
The native terminal decision can report completion, identify a blocker, or
ask for material clarification. Production capability changes additionally
require source-backed runtime reachability and existing integration verification.

Realtime Internal coding can choose scoped reads, batch reads, text or
symbol searches, top-level listings, Git observations, edits, and diagnostics
from the assignment's registered tools. `evidence_need` is optional context.
Use literal repository-relative paths or targeted globs for discovery. An edit
can be the first action when the available evidence supports it. DEBUG uses
failed builds and tests to guide the next action and can return directly to
repair. AUTO investigates when the result could affect implementation or
verification.

`repo_search` and `list_files` use `rg` and `rg --files` through the
existing command runtime. Without ripgrep, a case-sensitive literal query
over explicitly selected Git checkout files can use `git grep`. Other
selections use a portable fallback, including regular expressions that
need Python syntax. Search runs in the assigned checkout, with protected
paths, skipped directories, and symbolic links excluded. It covers
eligible untracked files and preserves the structured tools' search
coverage across ignore rules. Native tool activity shows the executed
arguments, exit code, duration, and a bounded result preview.

Supply `glob` or alternative `globs`, including `**/*.{ts,tsx}`, and
optional literal `exclude_dirs`. Slashless exclusions apply at any depth.
`repo_search` defaults to case-sensitive literal matching. Set `regex`
or `case_sensitive` to change matching, and set `context` to return up to
ten surrounding lines on either side. Search status distinguishes matches,
empty results, invalid patterns, permission errors, timeouts, and execution
errors. If a backend is missing, results identify it and the backend used.
Search again with a different query or scope, or read an identified file.
Equivalent searches within the same source state are stopped before a
second command launches. A write or detected checkout drift allows a new
search. Empty results can guide the next decision, but provide no progress
credit. Coding can report a concrete blocker if recovery runs out.

The Evidence Board retains bounded observed match locations and provenance.
When coding memory is enabled, the adaptive attempt mirrors supported search
observations using their evidence references. Read or cite current source
when verifying a finding.

### Progress, recovery, and resources

The loop distinguishes exact observation identity from engineering progress.
A source revision can advance work when it relates to an explicit target,
the task goal, a diagnostic, or a followed-up scoped finding. A new failed
verification diagnostic can advance a repair. Timing, changing receipt IDs,
unrelated reads, equivalent searches, and reversions to previously observed
source do not provide progress credit. At the configured no-progress threshold
the model gets retained context and a bounded window to change its approach.
Exhausting that window leaves the typed result available for a verified
outcome or a blocker.

Failures include stable tool error codes and recovery guidance. A correction
is keyed to the normalized operation and relevant observed source version.
The pending recovery state travels with the existing native checkpoint.
Structured inspection tools remain available after a shell selection fails.
For advanced `rg` or `grep` use direct `argv` with `-e` and name the source
files after `--`. The command policy and exact approval flow still apply.
Invalid tool groups dispatch nothing. A
connection failure before provider acceptance can retry once within the
remaining model budget. When the native context governor rejects the request
for window capacity, the loop can compact large, unaccepted source results
with their evidence references and retry once. The provider-accepted prefix
and tool-call correlation stay intact.

Current budget guidance lives in the offered result tool description. The
loop reserves a final result turn and enough capacity for required
verification. It can spend remaining capacity on a focused diagnostic and
group the repair with its check. Accounting-backed renewal is offered at
configured headroom. Authorized grants and consumed calls survive resume.
When policy requires progress, eligibility needs a new observed mutation or
verification outcome. Further grants also require new receipt-backed progress.

A transactional approval suspends the exact child branch after the pending
result has been saved. The approved response can resume that call under the
new worker lease and the original checkpoint binding. An expired or denied
approval becomes a tool result the model can act on. The original call stays
settled in the accounting record, and undispatched calls in its group receive
explicit correlated results. Verification can request separate approvals for
setup and the final check. A resumed sequence reuses settled command receipts.
Read-only groups can still use the parallel scheduler.

Source inspection uses the repository tools. The adaptive loop validates
Codex patch syntax and isolated check inputs before charging a tool call.
Use a direct command argv and `cwd` of `.` or a repository-relative directory.
Realtime Internal write assignments run verification through the shell action
policy in the assigned checkout. Use `setup_argv` for configuration or build
prerequisites. Setup and the final check share the checkout and its build
outputs. A failed prerequisite stops that sequence and returns its output for
the next repair. A required build must pass against the current source versions
before the assignment can report success.

ToolRunner fingerprints observed files before and after mutating commands.
In a Git checkout this covers tracked files and non-ignored candidates. Tools
with explicit file targets still observe those paths. The capture budget limits
retained diff data. Hashing streams the file contents under the operation's
deadline and cancellation checks.

Each model turn must select an offered coding tool or submit a terminal result
with one direct `submit_coding_result` call. If the model replies with prose
alone, Coding requests one correction from the same model within the remaining
turn budget. The model retains completed operations and their tool results.
A second reply without a tool call stops the attempt. See the
[missing tool call regression](regressions/unified-adaptive-coding.md#missing-tool-call-in-a-native-coding-response).

When an assignment changes production runtime behavior, completion requires a
passing check and one source-backed wiring chain in execution order. Every edge
target must match the next edge's source. If a report breaks the chain, Coding
returns the disconnected edge pairs to the model for one correction when a turn
remains. The correction uses the existing edit and check receipts.

Native file reads default to the whole source within the smaller of the
remaining model context allowance and the 48,000-byte tool-content ceiling.
Batch reads share that allowance. The result distinguishes full and scoped
reads from budget-truncated ranges, returns the actual line boundaries and
file hash, and provides the next line when needed. Files beyond the
2,000,000-byte source-provenance limit require a narrower artifact or search.

The Repository Evidence Board saves source-backed observations as tools return
and checks their hashes before reuse. Duplicate observations reference existing
results, and invalid references return a correction diagnostic. On recovery,
the supervisor resumes the saved Coding assignment when action receipts reconcile.
If a previously observed source file changes between tools or during a model
request, Coding retains the completed operations, marks stale reads, and asks
the model to select its next action from the current workspace. It discards a
pending model response based on superseded source and requires fresh verification
for the current versions. A version that diverged from its tool receipt stays
out of the task's reported edits until a new tool receipt accounts for it.
Compatible live steering is saved before acknowledgement and invalidates an
in-flight selection. Scope changes and approval-sensitive steering require
review before further dispatch.
Command outputs covered by the checkout's current Git ignore rules are omitted
from this comparison. Tracked files and explicit file edits remain in scope.
Coding Activity labels reads, searches, edits, diagnostics, checks, and review
in one stream. See the [workspace drift regression](regressions/unified-adaptive-coding.md#workspace-changes-after-a-tool-receipt).

### Part 1 verification and follow-on compatibility

The realtime regression fixtures cover direct editing, repair after failed
verification, scoped recovery, operation identity, accounting, cancellation,
approval replay, provider continuation, and stale source.

```bash
venv/bin/python -m pytest -q tests/coding/test_adaptive_progress.py tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_checkpoint_resume_invariants.py tests/llm/test_engine.py tests/llm/test_providers.py
```

Use Eval Lab with a pinned native coding backend, model, resource limits, and
the same fixture commits before and after a change. Use objective checks on
the worktree and retain model and tool receipts for the comparison. The four
Part 1 scenarios are a known setting edit, a compilation repair, a failing
assertion repair, and discovery after the reported path moved.

The scripted comparison at `f1dad3fb` and the Part 1 candidate completed and
independently passed all four objective checks on both runs. Both runs used
20 model calls and 16 tool calls. Serialized input messages dropped from
858,344 to 277,472 bytes. These runs used scripted model responses, so the
message-byte totals do not represent provider token usage.

On the live `gpt-6-luna` comparison, all four candidate checkouts passed the
independent objective tests. Each runtime stopped at the exact verification
approval, which the noninteractive Eval Lab run left unresolved. In the
baseline, three objective tests passed before the workflow reported an inactive
attempt, and the assertion-repair case was blocked by a workspace lock.
These runs measure progress up to the approval boundary. The gateway
regression fixtures exercise approval and completion through the live
verification runner.

Native Coding can select [repository intelligence](repository-intelligence.md)
through its existing tools. Source-aware projections keep exact observation
references, and source changes continue to reconcile through the same native
checkpoint. Structural tools remain optional on each model turn.

## Unresolved bugs and external evidence in staged workflows

The Main Model can select research at coding turn/yield boundaries after evaluating a typed debugging report, local evidence, attempted fixes and installed versions. Both engines return a report as pending work. Research uses the existing autonomous controller and search providers, then returns an untrusted, sourced recommendation to the same task/backend. A fixed number of failures never triggers a search.

Default task limits are 12 search requests in four rounds, with at most three queries and three source inspections per round. Queries are sanitized; task-scoped results, consumed counters and delivery receipts survive recovery. Missing permissions or provider availability are reported to the Main Model without fallback searches. The existing integration and independent completion gates still apply. Configuration, recovery boundaries, limitations and user-owned verification are documented in [the regression note](regressions/coding-bug-research.md).

## Queue-based coding turns

Queue-based coding turns begin with one validated `ExecutionScopeDecision`. The model owns
semantic choices: intent, scope level, mutation targets, read-only related
files, evidence needs, tool families, budgets, mutation strategy, verification,
delegation, and stop conditions. Runtime code canonicalizes paths and enforces
that contract. A missing, unsafe, or invalid decision stops before tools run.

## Scope ladder

- Level 0: directly named, isolated, low-risk work; no search or delegation.
- Level 1: one bounded lookup around selected files or symbols.
- Level 2: dependency and impact investigation.
- Level 3: repository-wide architecture or cross-cutting work.

Escalation advances one level at a time through a typed child request containing
the missing fact and existing evidence references. A parent agent must approve
the new budgets; workers cannot widen their own scope.

## Root causes removed

The former queue path combined several independent expansion mechanisms. A
keyword classifier could select discovery, `QueueManager` seeded a search,
`CodingAgentSniffer` followed generic candidates/imports and appended edit plus
verification, document evidence helpers enumerated representative source and
configuration files, mutation synthesis attempted repair and legacy passes, and
a forced mutation pass could run after evidence was already sufficient. Reads
went through model workers, while path fingerprints did not share a canonical,
case-safe file identity or range coverage.

The adaptive path instead resolves model-selected paths directly, executes exact
reads through a run-scoped `EvidenceLedger`, batches known files, reuses full
reads for covered chunks, invalidates only changed files, generates one focused
mutation, retries only a failed patch hunk once, and performs the verification
strategy selected for the changed-file risk. The sniffer stops adding work once
the deliverable, mutation, focused verification, and escalation conditions are
satisfied.

Delegated work uses a task-specific `DelegationRequest` with canonical targets,
evidence references, tool/token budgets, boundaries, identities, expected
result, and stop conditions. Typed, bounded agent messages carry evidence and
requested actions without copying raw file contents.

Each run records routing/delegation calls, searches, unique reads, cache hits,
deduplicated jobs, mutations and retries, verification commands, messages,
escalations, queue/model/tool latency, and total elapsed time. Trace rows record
tool selection, requester, evidence references, cache status, expansion reason,
and the final stop reason without hidden reasoning.

## Internal Coding Engine: Parallel Tool Execution and Batch File Operations

Mana-Agent's **Internal Coding Engine** provides high-throughput, native software engineering capabilities operating inside the universal `model_directed` Autonomous Loop.

### Parallel Execution Architecture

When a model response returns multiple tool calls within a single turn, the engine uses an intelligent, dependency-aware scheduler (`DependencyGraph` and `ParallelToolExecutor`) to analyze and schedule operations:

1. **Independent Reads & Searches**: Executed concurrently under a bounded semaphore (default `max_concurrency=10`).
2. **Non-Conflicting Writes**: Target paths are inspected; mutations touching completely disjoint files execute concurrently without race conditions.
3. **Conflicting Writes**: Two or more writes touching the same file path are strictly serialized in turn order.
4. **Read-after-Write & Write-after-Read**: Dependencies on the same path are preserved to prevent stale reads and out-of-order mutations.
5. **Verification & Tests**: Test scripts, shell commands, and verification checks (`verify_project`, `run_command`) run sequentially after all preceding write operations finish.
6. **In-Flight Deduplication & Caching**: Concurrent identical reads are coalesced via single-flight deduplication. Read results are cached with TTL and automatically invalidated when any write touches the corresponding path.
7. **Partial Failure Isolation**: An error in one independent branch does not cancel successful sibling operations. Only downstream dependent children are marked as skipped.

### Batch Filesystem Layer

High-throughput batch tools allow models to perform multiple operations in a single tool call:
- `batch_read_files`: Concurrently reads multiple repository files with per-file SHA-256 hashes, line range slicing, and size caps.
- `batch_write_files`: Staged atomic writes into temporary files with optimistic concurrency check (`expected_sha256`) and transactional rollback on partial failure.
- `batch_apply_patches`: Multi-file Codex patch application with dry-run validation pass and rollback support.
- `batch_search_files`: Scoped regex or literal searches with per-query results and one shared deadline.
- `batch_list_files`: Scoped file listings with per-pattern limits and counts that indicate whether capture was complete.
- `batch_move_files`: Relocates files safely with boundary checks and rollback.
- `batch_delete_files`: Safe multi-file deletion preventing directory removal and path escapes.

### Configuration

Configured via `InternalCodingEngineConfig`:
```python
InternalCodingEngineConfig(
    enabled=True,
    max_concurrency=10,
    batch_operations_enabled=True,
    max_batch_size=50,
    max_batch_bytes=2_000_000,
    parallel_scheduling_enabled=True,
    cache_enabled=True,
    cache_ttl_seconds=300,
    rollback_on_batch_failure=True,
)
```

### Activity Box and TUI Streaming

All operations stream structured events into a single persistent `CodingActivityBox` in the TUI:
- Active operation groups (parallel groups, batch counts).
- Per-tool duration and status icons (`✓`, `◌`, `✗`, `■`).
- Active concurrency meter.
- Current activity, such as reading, editing, debugging, or verifying.
- Automatic error signature recording into `GlobalMemory`.
