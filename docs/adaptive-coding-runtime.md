# Adaptive Coding Runtime

## Supervised AUTO and DEBUG

After the gateway validates an AUTO or DEBUG decision, realtime Internal
Coding receives one Coding-lane assignment. The native loop chooses its tools
from the authority of that assignment. When adaptive multi-agent execution is
enabled and Main names independent assignments, the same owner can run up to
four Coding slots. Consultation and Tools-model analysis remain optional
model selections. It can read, edit, run a diagnostic,
or verify immediately. TaskBoard retains progress and tool receipts, and the
Execution Supervisor fences the attempt and confirms completion. Explicit PLAN
retains its exact-revision approval boundary. External Codex, explicit Batch,
and existing staged tasks keep their staged execution contracts.

### Main review

In realtime Internal AUTO and DEBUG, Main reviews the validated mission on a
background worker and publishes `review.requested` and `review.decided` on the
broadcast hub. The Coder starts ordinary work without waiting for that mission
decision. The Main role uses its configured model assignment and makes a
separate decision even when both roles use the same model. The Coder chooses
tools and implementation details. ToolRunner validates and executes authorized
calls and records their results.

Main reviews settled stalls, extended inspection after current source is
available, sensitive tool proposals, and proposed completion. Stall review also
runs in the background; the Coder consumes the settled decision from broadcast
at the next loop boundary. Ordinary tool calls proceed without a supervisory
model round trip. Review covers destructive file operations, Git writes,
external effects, and unclassified commands before dispatch. Those sensitive
actions and completion proposals still wait for their own Main decision before
the gated step. The existing authorization and exact human approval still
govern execution. An approved action resumes through its original scoped
receipt. When adaptive multi-agent execution is enabled, the assignment waits
for the background mission decision before dispatching independent Coding
slots.

Main receives the task goal, recent operation outcomes, source versions,
and check receipts. It can ask the Coder to continue or replan, request
material user input, report a blocker, or accept a completion proposal.
Main can return a completion proposal to the same Coder with a correlated
tool result. The gateway independently verifies current source and acceptance
receipts before recording success. Help and version commands do not qualify
as acceptance receipts.

Review decisions record the Main model, parent and child attempts, and the
observed state on the existing task. Mission and stall reviews may settle after
the Coder has continued; sensitive-action and completion reviews still fence
the checkout they observed. If a required review fails or the checkout or task
changes during a gated review, the assignment retains its settled checkpoint.
Resume it in the owning chat after the reported condition is resolved.

Each review point uses its own decision contract. Mission, sensitive-action,
and completion reviews use `CodingReviewDecision`. Stall reviews use
`StallReviewDecision` and the START_EDIT, CHECK_ONE_FACT, or BLOCKED
directive. Mission instructions do not ask for stall fields. Native Main
mission and stall reviews may use one bounded schema repair. An invalid
decision still fails closed and names the rejected schema fields.

### Implementation readiness and stalled inspection

Realtime Internal AUTO and DEBUG give the Coder a compact observation of
current exact source ranges, recent diagnostics, applied changes, and pending
verification. Scoped direct, batch, compound, and retained reads can establish
exact coverage with current revision and line-range proof. Search previews and
evidence excerpts still inform investigation. A change to the source, checkout,
scope, or objective can invalidate prior readiness. Utility rankings are
independent of this observation. ToolRunner still validates each selection and
its authority.

New information can help the model while the assignment is still waiting for
an edit, a useful diagnostic, or an acceptance result. The runtime tracks
those outcomes separately and counts a parallel result group as one settled
model decision. During a persistent stall, the Coder sees the located targets,
current source and checks, and the results of recent ineffective strategies.
The existing Main review receives the first escalation for that episode.
The Coder keeps its authorized tools and can return to investigation when a
missing fact would affect its decision. Read-only and explicit PLAN workflows
keep their own progress contracts.

The timing record distinguishes the Coder's edit selection, a successful
mutation, and verified completion. Provider activity measures request wait and
provider-context preparation separately. Coding telemetry also records local
context preparation, evidence processing, retained range reuse, and recovery
processing. Main mission and reviews have their own request and timing records.
[Offline replay and regression commands](regressions/unified-adaptive-coding.md#offline-replay-of-implementation-readiness-and-recovery)

### Checkpoints and verification

Automatic coding recovery selects checkpoints from the current chat. To
recover a coding workflow after restarting the terminal, open its owning
chat using `mana-agent chat --root-dir <checkout> --session <session-id>`.
When its saved state permits operator recovery, use `/task resume <task-id>`
in that chat. Session ownership is checked before requeueing the task or
acquiring a lease.

`verify_coding_change` runs selected arguments in the assigned checkout for
realtime write tasks. Read-only verification uses the isolated Docker verifier.
A failed check returns its exit code, observed diagnostics and retained output
references to Coding, which can repair the implementation in the same attempt.
Passing acceptance checks must match the current versions of the changed and
observed drift paths, along with their recorded check inputs. A failed command
on the same observed inputs returns the earlier diagnostic unless the model
supplies a concrete repeat reason. An unfinished check or one with an
uncertain outcome requires supervisor reconciliation before another execution.
The native terminal decision can report completion, identify a blocker, or
ask for material clarification. Production capability changes additionally
require source-backed runtime reachability and existing integration verification.

Realtime Internal coding can choose scoped reads, batch reads, text or
symbol searches, top-level listings, Git observations, edits, and diagnostics
from the assignment's registered tools. Inspection uses the tool's registered
arguments in normal execution and recovery.
Read a known file or line range directly. When the location is unknown, search
by filename, symbol, or text using literal repository-relative paths or targeted
globs. The model can choose any currently offered action after a result. A Git
history lookup, authorized shell command, edit, or check can lead back to search
and read in the same assignment. An edit can also be the first action when the
available evidence supports it. Explicit investigation and understanding remain
available through their assigned task paths.

`repo_search` and `list_files` use `rg` and `rg --files` through the
existing command runtime. Without ripgrep, a case-sensitive literal query
over explicitly selected Git checkout files can use `git grep`. Other
selections use a portable fallback, including regular expressions that
need Python syntax. Search runs in the assigned checkout, with protected
paths, skipped directories, and symbolic links excluded. It covers
eligible untracked files and preserves the structured tools' search
coverage across ignore rules. Coding Activity summaries show the selected search
or read, returned match counts, actual line ranges, truncated results, and cached
reads where available. Native operation details retain redacted command
arguments, exit code, duration, and a bounded result preview. Each next action
appears as it starts. [Interleaving regression and verification](regressions/unified-adaptive-coding.md#interleaved-source-inspection-and-public-progress)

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
search. An executed, complete, goal-relevant empty search can narrow an
investigation within its selected scope. Repeating the same negative search
adds no evidence. Coding can report a concrete blocker when it cannot continue.

Scoped tool receipts retain bounded match locations and provenance. Read or
cite current source when verifying a finding.

In realtime AUTO and DEBUG write assignments, the model chooses between
available reads, searches, edits, diagnostics, verification, and compound
investigation on each turn. Source coverage informs that choice. Each tool
admission checks its arguments and the assignment's authority. Compound
investigation validates the literal scope of every nested operation and
uses direct calling. The same choice applies with utility scoring disabled
and when other tools can be called from a hosted program. Explicit
investigation and read-only PLAN use their existing paths.

### Progress, recovery, and resources

The loop assesses settled, task-bound receipts before compacting them for the
model. A relevant source range, symbol, or relationship can advance work
within an unchanged file. The assessor links findings to the task goal,
selected targets, or observed diagnostic evidence. Equivalent evidence earns
one credit across supported tools. Repetition tracks actions and information
gain on the observed source state, including multi-action cycles.

Focused checks preserve diagnostic identities and source locations. The
assessor confirms changes in a test failure set when the command, environment,
selected inputs, and complete per-test inventory support comparison. Cosmetic output
changes can accompany the same failure. A mutation can advance implementation
while independent verification remains outstanding.

The configured no-progress threshold counts consecutive groups with
corroborated ineffective results. It requests another model decision while
the tools remain available within their existing scope.

The runtime returns observations and the registered tool definitions. The
model chooses every next action, including whether to measure existing
behavior, investigate a hypothesis, or edit. A baseline result states the
criterion it exercised. Settled source ranges, source versions, diagnostics,
and verification receipts are kept in the assignment's Working Context and
checkpoint. The model can retrieve the corresponding scoped artifacts.
Checkout and source changes invalidate stale observations. Progress counts
are runtime measurements. The evidence for a decision comes from the actual
positions, contents, changes, and check results retained for the task.

A call missing the required search scope receives a correction before dispatch.
Independent valid calls can run in the same group. A call whose
`depends_on` prerequisite was rejected receives a dependency failure, and
`after` treats rejection as a settled outcome. All calls retain their
original result IDs.

Reading a covered range in the same revision reuses the scoped source and its
provenance without earning progress credit. Source identity is independent of
the tool that first observed it, so `read_file`, `read_symbol`, batch reads,
investigation, retained artifacts and authorized shell inspection share the
same current coverage when authorization, worktree and revision match. The
bounded assignment cache keeps version-checked source past the ordinary
operation-cache TTL. If compression omitted retained text, the runtime
restores the minimum relevant authorized ranges before the next model
request. `context_read_artifact` remains available for explicit historical or
selector-based recovery. Continued inspection
and passing baselines leave recovery active. A meaningful diagnostic or settled change
clears the episode. The selected edit or check uses its existing authority
checks, and completion requires qualifying acceptance evidence on the final
revision. Pending approvals and settled receipts stay attached to their
original call IDs on resume. Staged workflows retain their bounded recovery
policy.

`repo_batch_search` and `batch_search_files` put each query, scope, and
optional `context` from 0 through 10 inside an item of `patterns`. Provider
corrections give this shape and the range when a batch call is malformed.
[Scoring, regression fixtures, and rollout evidence](evals/p0-e1.md)

The realtime Internal coding coordinator and its child omit the default
assignment deadline. Explicit deadlines and deadlines inherited from another
active workflow still apply. Supervisor leases, cancellation, provider
requests, individual operation limits, and independent verification retain
their existing controls. An eligible stopped realtime task can adopt the new
policy during a same-task resume after normal receipt and checkpoint checks.

Failures include stable tool error codes and recovery guidance. A correction
is keyed to the normalized operation and relevant observed source version.
The versioned progress state travels with the existing native checkpoint.
Resume binds it to the original task, repository, and worktree. Workspace
drift invalidates affected source anchors and prior stall deductions. The
supervisor continues to own reconciliation of uncertain side effects.
Structured inspection tools remain available after a shell selection fails.
For advanced `rg` or `grep` use direct `argv` with `-e` and name the source
files after `--`. The command policy and exact approval flow still apply.
Malformed provider replies, invalid dependencies, and authorization failures
reject the group before dispatch. A connection failure before provider
acceptance can retry once. When the native context governor rejects the request
for window capacity, the loop can compact large, unaccepted source results
with their evidence references and retry once. The provider-accepted prefix
and tool-call correlation stay intact.

In supervised realtime Internal AUTO and DEBUG, the configured model-turn and
tool-call estimates are usage milestones. Coding Activity reports when an
estimate is reached, and the model can continue selecting useful authorized
reads, edits, and checks on the same assignment. TaskBoard retains model request
and admitted tool counts across retries. A resumed approval uses the original
call's count, and reused receipts add no new operation. The context governor and
execution lane still reconcile provider calls against current capacity and
authorized token and spending limits. Required verification remains part of
completion. Staged, Batch, and general autonomous workflows retain their own
budget policies.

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
alone, Coding requests one correction from the same model. The model retains
completed operations and their tool results.
A second reply without a tool call stops the attempt. See the
[missing tool call regression](regressions/unified-adaptive-coding.md#missing-tool-call-in-a-native-coding-response).

When an assignment changes production runtime behavior, completion requires a
passing check and one source-backed wiring chain in execution order. Every edge
target must match the next edge's source. If a report breaks the chain, Coding
returns the disconnected edge pairs to the model for one correction. The
correction uses the existing edit and check receipts.

Native file reads default to the whole source within the smaller of the
remaining model context allowance and the 48,000-byte tool-content ceiling.
Batch reads share that allowance. The result distinguishes full and scoped
reads from budget-truncated ranges, returns the actual line boundaries and
file hash, and provides the next line when needed. Files beyond the
2,000,000-byte source-provenance limit require a narrower artifact or search.

Native Coding maintains file summaries under
`~/.mana/repository/<repo-id>/evidence/`. Evidence maintenance uses the
authorized read or mutation snapshot. A matching verified revision returns
the current record through a read-only lookup. A settled mutation refreshes
its record, and a later external change invalidates that revision. Current
summaries are filtered to relevant authorized files.

Exact source is retained in ToolRunner artifacts. Reuse checks the task,
session, repository, checkout, range, and live digest. Historical Evidence
Board links remain readable. On recovery, the supervisor resumes the saved
Coding assignment when action receipts reconcile.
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

Coding telemetry records evidence lookup and refresh time, file reuse, avoided
reads, investigations, model requests before the first edit selection, and
timing for the first edit selection and successful mutation. The existing
model, tool, and verification events measure their own work.

### Part 1 verification and follow-on compatibility

The realtime regression fixtures cover direct editing, repair after failed
verification, scoped recovery, operation identity, accounting, cancellation,
approval replay, provider continuation, and stale source.

The realtime recovery cases pass the previous no-progress cutoff and cross the
default assignment duration before selecting an edit and reaching verified
completion. Other fixtures cover older checkpoints, explicit expiry, and the
leases and operation receipts used during a resume.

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

### Verification diagnostics and repair

The model chooses checks from the acceptance criteria, changed behavior, relevant
tests, runtime entry points, and package configuration. Start with the smallest
check that exercises the affected behavior. Broaden the selection for required
checks, shared interfaces, security boundaries, and cross-package behavior.
Use a known test directly or use [scoped test discovery](repository-intelligence.md#scoped-test-discovery)
when coverage is unclear. Compilation, linting, type checking, runtime and
integration tests remain ordinary model-selected commands.

Set `purpose` to `baseline` or `diagnostic` when reproducing a failure or
investigating the environment. Acceptance is the default for saved and new
checks. Use `criterion` to record the requirement exercised by the check and
`inputs` to name repository-relative fixtures, configuration files or other
known inputs. The host also captures regular files passed directly in command
arguments. Required acceptance checks must pass against the current checkout.
Tool version queries, collection-only runs and recognized empty test runs
cannot establish completion. Production capability changes still require the
existing source-backed wiring chain and a current check beyond recognized
static analysis. A passing receipt establishes the observed command result.
Coverage of project behavior still depends on the selected test and its inputs.

Checkout verification records the exact pending action and the observed
versions of changed files and check inputs. When approval resumes, changed
inputs require a fresh check and bound approval. Checkout action keys include
the Coding task ID and command position. A settled setup command can reuse its
own receipt while a later check waits. A pending check created before input
binding was recorded requires reselection.

Matching command, setup, and environment identities allow the loop to compare
baseline and current receipts. Outcomes include a failure after an observed
pass, a pass after a failure, and different results on the same observed
inputs. An identical baseline diagnostic supports the statement that the
failure was already observed. The comparison is limited to recorded inputs
and does not establish the cause of a regression or prove that a test is flaky.

Checkout checks capture stdout and stderr under the existing ToolRunner
limits and retain redacted output in the scoped context artifact store. Use
`context_read_artifact` with `output_artifact_ref` and a text query or page
offset. The output is an observation of the recorded command invocation.
The receipt carries capture and preview truncation independently, so the model
can tell when a display preview was shortened and when the available artifact
itself is incomplete. Setup output stays associated with its own action receipt
and survives a subsequent approval pause.

The extractor groups observed Python and pytest exceptions, TypeScript and
ESLint results, Jest and Vitest failures, Node.js exceptions, Go and Rust
diagnostics, and common C, C++, Java and PHP compiler or runtime messages.
It accepts common JSON formats emitted by an already selected command and
uses a bounded text fallback for other formats. Stable diagnostic identities
ignore line and timing noise where possible. The model can inspect source, use
retained context, or choose another authorized operation without leaving the
current assignment. No diagnostic is recorded as a verified root cause.

### Exact patches and recovery

Realtime native patches use exact context. Supply the source hash from a
current read when available. On stale or ambiguous context, refresh the
affected range with `read_file` or `read_symbol` and submit a corrected patch.
An exact approval remains bound to the reviewed patch and its previewed
source hashes. A native batch of disjoint patches uses one exact action.
Files are checked again before replacement. A write failure after an earlier
replacement reports the affected file and known changes, leaving reconciliation
to the existing receipts and Supervisor. Independent external writers are
outside the scheduler's lock and multi-file operations cannot be filesystem
transactions across arbitrary processes. Staged and external coding retain
their existing workflows.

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

1. Independent reads and searches can run concurrently. The scheduler starts at
   most the configured number of workers and unblocks dependents as their
   prerequisites settle. The frozen ready-queue policy is FIFO with index
   tie-break after P1-E1 calibration.
2. The scheduler uses registered operation effects and canonical file and directory scopes. Host-proven read-only commands may be scheduled as reads. Unknown commands, Git changes, verification, and incomplete scopes conservatively claim the checkout. Parent and child paths, patch targets, case aliases, and both sides of a move conflict.
3. Ordering edges allow diagnostics after a failed command. Success edges prevent an acceptance check after a failed prerequisite and preserve independent siblings. Explicit dependencies are validated before dispatch. The same prerequisites apply to approval-capable groups, which keep serial dispatch and the existing inbox suspension.
4. Disjoint writes can be scheduled independently where the host permits it. ToolRunner retains the workspace mutation lock. Local graph repair marks the pending success-dependent branch after failure. Ordering-only successors and independent calls can continue as their prerequisites settle.
5. Cancellation and the group deadline stop new dispatch, signal compatible workers and subprocesses, and wait for running threads to settle. A timed-out or cancelled wait does not prove the operation stopped without side effects. Uncertain receipts still require reconciliation.
6. Scheduling reuse applies to independent exact file reads. It requires the
   same normalized tool and arguments, source revision, workspace and current
   ToolRunner authority. ToolRunner admits the call again and checks the file
   digest before returning cached data. A recovered attempt receives its own
   authority and can consult freshly reconciled prior observations. The gateway
   checks durable verification operation receipts against the current required
   scope and checkout inputs.

### Batch Filesystem Layer

High-throughput batch tools allow models to perform multiple operations in a single tool call:
- `batch_read_files`: Concurrently reads multiple repository files with per-file SHA-256 hashes, line range slicing, and size caps. `files` must contain at least one path or range object.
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
    tool_utility_mode="shadow",
)
```

### Activity Box and TUI Streaming

All operations stream structured events into a single persistent `CodingActivityBox` in the TUI:
- Active operation groups (parallel groups, batch counts).
- Per-tool duration and status icons (`✓`, `◌`, `✗`, `■`).
- Active concurrency meter.
- Current activity, such as reading, editing, debugging, or verifying.
- Automatic error signature recording into `GlobalMemory`.

### Part 3 evaluation

The immediate reference is `9d13758481b824329fd378901c0a93eee3ffa310`.
The paired repository-intelligence runs used the same eight disposable
fixtures, fixture manifest, model/tool call budgets and default approval
policy. Scripted runs completed and independently satisfied all eight
fixture checks in both versions. The live runs used `gpt-6-luna` with the
same output budget and no automatic approval grants.

| Measurement | Part 2 reference | Part 3 candidate |
| --- | ---: | ---: |
| Scripted fixture checks passed | 8 / 8 | 8 / 8 |
| Scripted runtime completions | 8 / 8 | 8 / 8 |
| Scripted model and tool calls | 38 / 30 | 38 / 30 |
| Scripted serialized input bytes | 519,115 | 462,989 |
| Scripted median assignment duration | 0.201 s | 0.202 s |
| Live objective fixture edits | 8 / 8 | 8 / 8 |
| Live runtime completions | 0 / 8 | 0 / 8 |
| Live runtime waiting / failed | 7 / 1 | 8 / 0 |
| Live provider input tokens | 610,523 | 525,946 |
| Live provider output tokens | 6,311 | 6,121 |
| Live model and tool calls | 59 / 47 | 55 / 46 |
| Live structural calls | 0 | 0 |
| Live median time to first relevant evidence | 6.36 s | 10.63 s |
| Live median time to first edit | 10.84 s | 14.40 s |
| Live median assignment duration | 19.42 s | 28.20 s |

The initial Part 3 live run used 631,118 provider input tokens. The subsequent
run with compact tool schemas and receipt projections used 525,946 tokens,
13.9% below Part 2. The sampled live duration was longer. The live runs
left approval boundaries unresolved and provide no evidence of a live
completion gain or model adoption of structural tools. Scripted structural
calls and the scoped package test-discovery regression exercise the capability.

A separate deterministic replay used identical command outputs with the
checkout receipt builder. Part 2 dropped the early TypeScript and Python
assertion diagnostics. Part 3 preserved both and provided an output reference
for all four samples. Part 2 accepted a zero-executed-test sample, and Part 3
classified it as unavailable. The scheduler ordered a scoped search before
the conflicting child edit in the candidate. Independent sibling reads
completed in both variants. The large TypeScript replay's warm median was
about 5 ms for Part 2 and 21 ms for Part 3 in the sampled run. Fresh-process
CLI imports took 6.19 and 3.54 seconds in the scripted runs, and 3.55 and
3.79 seconds in the live runs. These single startup samples include process
and filesystem cache differences. The probes use recorded outputs
and an in-memory artifact sink. The gateway integration regression tests
actual output retention, exact approval, repair and completion.

```bash
PYTHONPATH=src venv/bin/python scripts/benchmark_verification_intelligence.py --split calibration --output /tmp/p1-e0-calibration
PYTHONPATH=src venv/bin/python scripts/benchmark_verification_intelligence.py --split held-out --output /tmp/p1-e0-held-out
PYTHONPATH=src venv/bin/python scripts/benchmark_adaptive_scheduling.py --split calibration --output /tmp/p1-e1-calibration
PYTHONPATH=src venv/bin/python scripts/benchmark_adaptive_scheduling.py --split held-out --output /tmp/p1-e1-held-out
PYTHONPATH=/path/to/part-2/src venv/bin/python scripts/benchmark_repository_intelligence.py --variant candidate --rounds 1 --output /tmp/mana-part3-reference.json
PYTHONPATH=src venv/bin/python scripts/benchmark_repository_intelligence.py --variant candidate --rounds 1 --output /tmp/mana-part3-candidate.json
```

For a live comparison, use `--live`, the same configured
`MANA_PART2_EVAL_KEY`, and the same default approval policy in isolated
state directories. Keep the original main-branch baseline as well as the
immediate Part 2 reference for Part 4. The full SWE-bench comparison,
version changes and release preparation belong to Part 4.
