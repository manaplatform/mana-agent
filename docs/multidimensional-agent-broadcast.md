# Multidimensional agent broadcast

This runbook covers the default 1 Main + 4 Coding + 8 Tools topology, the
shared board broadcast interface, and peer consultation. Production turns
still enter through `AgentChatGateway`, lane admission, and the realtime
Internal AUTO/DEBUG loop. External Codex keeps its inner loop. PLAN stays
staged.

## Main supervision and dispatch

Mission review runs alongside the original coder. A late split is accepted
only before mutation at a settled boundary. A local edit can finish without
starting more coders. For split work each job has one owner. Running file
scopes fence overlapping assignments. Other eligible assignments can start
while an earlier assignment waits for its scope.
Main can declare dependencies between assignments. A dependent assignment
becomes runnable only after its predecessors complete successfully. An
approval pause leaves unrelated assignments eligible.
Main may use `after_observation_from` when an assignment needs a usable
result from another assignment. The job waits without an inference request
or tool worker. A committed result wakes the scheduler. The recipient
rechecks the grant, binding and source before attaching the result at a
provider decision boundary. Literal `wait_for_sibling_source` remains
available to already running Coding assignments.
The native supervisor still checks sensitive operations and completion.
Mission and stall reviews run in the background. A newer stall observation
can supersede older advice. When required work needs an occupied global,
provider, or slot permit, admission requests cooperative cancellation of
the optional review that prevents it from starting. That review keeps the
permit until inference and cancellation cleanup settle. Late advice
must still match the active attempt and current revision. A review delivered
while Coding awaits inference enters the next decision after the complete
assistant and tool result group. A resumed checkpoint can restore that order
only when the saved Main decision and original provider fingerprint match.

Stalled reviews use START_EDIT, CHECK_ONE_FACT or BLOCKED with a target,
objective, reason and summary. Generic replies and option letters are rejected.
CHECK_ONE_FACT names one missing fact. BLOCKED names what would allow
progress to resume. Both offer guidance to Coding at a settled boundary.
Mission reviews keep the CodingReviewDecision fields and do not return those
stall directives. Only mission reviews may split the task.
Advisory review failures do not stop authorized Coding work. A stale advisory
decision is discarded when the source revision changes, and Main can review
again without waiting for a new recovery episode.
Re-evaluate when a relevant target arrives during recovery. Peer replies
are delivered between decisions. Use wait_for_first only if no useful work
can continue in parallel. A selected peer is routed under its registered
slot identity and configured model. A consultation can select two eligible
peer IDs when the invitation allowance permits. Peers receive the authorized evidence
references from the request and may cite only those refs.
The tool interpreter uses a scoped settled receipt and the requested Tools
slot. Actual executions remain with ToolRunner. Slots are capacity, not
guaranteed simultaneous calls.

## Dynamic Coding assignments and result dependencies

The realtime Internal AUTO and DEBUG Gateway can start with one Coding
assignment and materialize additional TaskBoard children while the pool is
running. Background Main stall decisions can submit follow-ups. Write-capable
Coding assignments can select `submit_coding_followup` through ToolRunner.
Dynamic admission requires a configured Coding pool. Without one, the
existing single assignment keeps its resumable checkpoint on the mission.
When a pooled assignment blocks after editing or checking the checkout, the
mission reports the observed changes and settled checks alongside the blocker.
Main can review an active Coding attempt while it saves a checkpoint. The
review still checks the lease, source revisions and pending user guidance.
The host binds each accepted submission to its parent, decision, attempt and
mission revision. A repeated identity and payload returns the existing
admission. An update carries the current version and preserves the local ID
and idempotency key. A claimed assignment retains its accepted specification.
Conflicting identities, cycles, out-of-scope writes, unavailable slots and
a full queue produce explicit rejections. The TaskBoard manifest
and Broadcast wake event commit together. The scheduler also reconciles the
manifest directly when it starts or resumes.

The Gateway capacity regression exercises four Coding calls, eight Tools calls
and a Main stall review at the same time. The stall review could disappear if
its liveness check saw the child in `CHECKPOINTING`. The review guard accepts
that state for the same leased child, while repository effects still require
`RUNNING`. The single-assignment completion regressions also exercise partial
verification through both the direct and pooled Gateway paths.

**Do not reintroduce** registry-only pool admission, a running-only gate for
background reviews of a checkpointing child, or discarded receipts from
blocked pooled assignments. Keep the tool-denial contract at sibling read
delivery and preserve the review identifier and blocking flag through public
activity projection. The revoked-join regression changes producer ownership
before delivery and requires `SHARED_READ_UNAVAILABLE`. The TUI activity
regression keeps the advisory review row visible and leaves the foreground
label available for the Coding provider.

The four Coding slots limit concurrent assignments. The coordinator assigns
an unpinned child when it claims a slot and retains that owner on resume.
Repository scope conflicts still serialize at the assignment and lane
boundaries. A preselected isolated check can copy its bound inputs between
ToolRunner writes and run against the private snapshot while Coding continues.
An approval parks its branch. Other branches can run and any
responses are routed to the exact saved child and inbox item.

Use `depends_on` for verified predecessor completion. Use
`after_observation` with a producer local ID, a result kind, a canonical
registered tool, an outcome and exact selectors for early readiness. Selectors
can include job or operation identity, a literal path, query, scope, symbol,
line interval, Git view, verification criterion, observed effect and required
result fields. Source intervals denote validated ranges. Search previews and
ranked candidates retain their own provenance. Saved
`after_observation_from` edges continue to accept a successful, current
source body or registered projection from the named producer.

The scheduler reads committed ToolQueueStore receipts by mission, producer,
attempt and tool. ToolRunner rechecks the recipient and binding before
attaching data to the model. A changed or inaccessible candidate can be
replaced by another matching receipt. Pending approved actions revalidate
their admission observation before resuming. Explicit sibling waits support
the same typed selector. Large and fragmented bodies expose grant-checked
character ranges through `context_read_artifact`.

The Gateway checks the latest admission manifest and unsettled operations
before closing admission under the mission's live supervisor fence. It
integrates verified outcomes from all materialized children and applies the
existing completion checks to the resulting checkout. Provider requests,
reviews, approval grants and verification retain their existing owners.

## Defaults and configuration

No team activation command is required. The Gateway resolves the profile on
startup. A configured backend, a disabled feature and a lower configured
limit take precedence over the defaults. Internal is selected when the
backend is unset. Model access still requires a valid route and credentials.

To set the three feature switches together explicitly, run in the project
environment and restart the Gateway.

```bash
python -c 'from mana_agent.config.agent_broadcast import configure_team_profile; print(configure_team_profile(enabled=True))'
```

Pass `enabled=False` to disable all three features. This leaves saved
capacity and model settings intact.

A concrete 1/4/8 profile:

```toml
MANA_ADAPTIVE_MULTI_AGENT_ENABLED = true
MANA_AGENT_CONSULTATION_ENABLED = true
MANA_AGENT_BROADCAST_ENABLED = true
MANA_CODING_SLOTS = 4
MANA_TOOLS_MODEL_SLOTS = 8
MANA_LANE_GLOBAL_WORKER_LIMIT = 8
MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS = 13
MANA_AGENT_MAX_CONCURRENT_TOOLS = 8
MANA_MODEL_MAIN = "MODEL_LEVEL_3_HIGH_REASONING"
MANA_MODEL_CODING = "MODEL_LEVEL_2_CODING"
MANA_MODEL_TOOL = "MODEL_LEVEL_1_FAST_TOOL"
```

Per-slot overrides live in `MANA_AGENT_SLOT_OVERRIDES`, for example
`{"coding-2": {"model": "other-coding-model", "provider": "openai"}}`.
Ineligible slots are reported; providers are not swapped silently.

Desktop settings expose the same flags under Agent & Execution. The TUI
configure screen has matching switches.

## Status inspection

Logical slots, active model calls, and executor workers are distinct.
`load_agent_broadcast_config().status()` reports assignments, ineligible
slots, and degraded capacity. Coding pool status lists claimed slots and
the model routes or unavailability it has observed for them. Gateway task
inspection also exposes pending assignment reasons, peak assignments and
current Tools requests by slot, alongside actual model and tool admission.

For an operational rollback of optional team behavior, use the saved feature
switches and restart the Gateway. Keep the file-evidence locking repair when
rolling back team behavior. An interrupted effect still requires the existing
supervisor reconciliation before re-execution.

Activity remains in the existing Activity and Coding Activity panels.
Broadcast notifications never grant tool authority.
Review rows label background mission and stall work separately from waits
for a sensitive operation or final acceptance. A required review fences
its operation and downstream dependencies. Independent scoped reads can
settle while it runs. Provider request events include the model slot and
review identity where applicable.
Optional board deltas use the active Gateway's Broadcast setting and the
child's mission scope. Required Main review signals use the internal review
channel to support action and completion gates.

## Board inventory

| Surface | Producer | Owner | Events | Consumers | Revision | Recovery |
| --- | --- | --- | --- | --- | --- | --- |
| TaskBoard | TaskBoard.save | TaskBoard / supervisor | `task.updated` | coding slots, Main | task metadata | reload TaskBoard |
| File evidence | FileEvidenceStore.mark_stale | FileEvidenceStore | `evidence.stale` | coding slots | file sha256 | reread source |
| Source coverage | Coding read path | SourceCoverageIndex | `coding.source_coverage` | eligible coding slots | worktree, revision, digest, authorization | invalidate on mutation |
| Adaptive progress | native coding assignment | assignment | progress deltas | owner loop | source revision | checkpoint |
| Verification receipts | isolated check / supervisor | supervisor | terminal receipts | Main completion review | input versions | rerun check |
| Locks | LaneCoordinator | LaneCoordinator | lock acquired/released | scheduler | lease | supervisor fencing |
| Consultation | DecisionRoom / ConsultationService | coding owner | requested/reply/answered/closed | owner | blocker revision | restore unseen scoped replies at the next valid model boundary |
| MessageBus discussions | agents | MessageBus | questions/answers | addressed agents | discussion id | DiscussionStore |
| Memory | verified repair observer | scoped memory | none as authority | later assignments | source digest | invalidate stale |
| Queues | ToolRunner | admitted owner | operation receipts | coding loop | attempt id | reconcile receipts |
| Control | supervisor / user | supervisor | cancellation, permission | all scoped subscribers | attempt generation | settle in-flight work |
| Main coding review | Main / control | coding assignment | `review.requested`, `review.decided` | Coder, Main | review id | consume settled coordinator decisions and reconcile saved review records |

Authoritative stores stay in place. Consumers take a scoped snapshot plus a
revision cursor. Expired history rebuilds from current state.
Native deterministic jobs persist readiness before they wait for a worker.
ToolRunner revalidates each admitted job on claim. A finished observation
can enter another Coding assignment at its next model decision when the
recipient can access the tool and the original file inputs and producer
attempt are current. For sibling delivery, the current implementation
requires literal file inputs with a verifiable revision and a retained
result body for source content. Other authorized outcomes can carry a
historical status. Larger and fragmented retained results expose an
observation ID for paging through `context_read_artifact`. Each page is
checked against the current producer, recipient and source versions.
It returns a JSON fragment and marks incomplete retained coverage.

Equivalent literal `read_file` and `repo_search` calls from the same mission
use one active producer job. Each selected call still has its own receipt.
An in-process follower waits without using a worker, then checks the
producer's receipt, scope and source before reusing it. A current caller
can replace a read producer after the supervisor confirms its retirement.

Coding can cite a current tool result's `consultation_evidence_ref`.
The consultation collector checks each cited path revision and the
admitted tool's scope before using the advice, including on resume.
Recorded invitations count toward the assignment's consultation limits.

A supervised split Coding assignment can select `wait_for_sibling_source`
when progress depends on a sibling's result for one literal file. It waits
at a provider boundary without an inference or tool permit. Committed results
wake the assignment and are checked against the current source and grants
before being returned. The provider receives a result for the original
wait call. An interrupted attempt resumes with an explicit interrupted
result and can still consume the current scoped inbox.

A skipped selection has a separate `tool.not_dispatched`
event with zero executions. The original provider receives its own ordered
tool results. Independent approval waits suspend their own child and resume
through the exact inbox claim. Verified siblings are integrated from their
supervisor results. If siblings are still running, receipt of an approval
wakes the coordinator and resubmits the matching branch as soon as its
dependencies, scope and slot allow it.

On the direct OpenAI Responses endpoint, an ordered prefix of completed
function items can start bounded, authorized literal-file reads or searches
before the response ends. A preceding effect or dependency ends early
dispatch. The completed response must preserve every finalized call, and
source versions are checked again at consumption. Other transports retain
their normal complete-turn boundary.
[Responses function calling and streaming](https://developers.openai.com/api/docs/guides/function-calling#streaming)

The Gateway task inspection surface lists current native jobs, lease age,
queue reasons, worker outcomes and time with queued work and free workers.
The worker metric measures dispatch delay within the shared pool. It excludes
provider latency and time spent awaiting authorization.

See [the registry inventory](regressions/realtime-broadcast-tool-coverage.md)
for the per-tool routes and evidence gaps.
See [the realtime Broadcast traceability matrix](regressions/realtime-broadcast-traceability.md)
for the full Gateway acceptance scope and the evidence required for each path.

## Comparison commands

Scripted, no paid inference:

```bash
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k main_coding_review
python -m pytest -q tests/multi_agent/test_consultation.py tests/gateway/test_multidimensional_broadcast.py tests/coding/test_adaptive_progress.py
python -m pytest -q tests/gateway/test_coding_performance_regressions.py
python -m pytest -q -s tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_multidimensional_broadcast.py tests/evals/test_broadcast_comparison.py -k measured_gateway
```

The comparison issues the same eight-file batch and verifies the same edit
under disabled, adaptive and full profiles. Local adapters use the native
inference boundary with scripted delay. The samples report observed provider
and source-read overlap, duplicate executions, first result, edit,
verification and wall time. Retain the printed JSON per profile for the
full acceptance gate. Production provider latency requires separate evidence.

The comparison prints per-case measurements for disabled, adaptive and full
profiles. It builds the production Gateway with scripted offline providers
and records durable tool settlements, reused receipts and shared worker
peak when the shared pool is enabled. First observed edit includes time to
the next model callback. A historical baseline
requires running the same harness in a separate checkout at the reference SHA.
Compare outcomes, call counts and unresolved cases. Measure real provider
latency separately on an authorized run. No live speedup has been established.

## Rollback

1. Set `MANA_ADAPTIVE_MULTI_AGENT_ENABLED`, `MANA_AGENT_CONSULTATION_ENABLED`,
   and `MANA_AGENT_BROADCAST_ENABLED` back to false.
2. Let in-flight coding assignments settle or cancel through the existing
   supervisor. Do not replay mutations or paid model calls.
3. Resume through the original gateway owner and the saved Coding child.
4. Keep the existing `MANA_LANE_GLOBAL_WORKER_LIMIT` and explicit
   `MANA_LANE_CONTRACTS` overrides unless the operator changes them.

Adaptive execution and consultation can be disabled independently.

## Do not reintroduce

Keep the mission work set revisable until the Gateway closes admission.
Require a typed receipt match to satisfy a precise dependency. Keep
notification, delivery, action authorization and completion as distinct
boundaries.

Do not start a second MainAgent lifecycle on the gateway path. Do not spend
the 24-message discussion budget on machine progress events. Do not treat
peer advice as verification. Do not add a consultation, Tools inference, or
coordinator round trip to a simple known edit. Do not block ordinary Coder
turns on mission or stall review; publish those decisions on the broadcast
hub and consume them at the next loop boundary. Keep sensitive-action and
completion reviews as gates before the irreversible or terminal step. Do not
ask a mission review for stall directives or other StallReviewDecision fields.


## Exact observations and mission resume

A typed sibling dependency binds the producer, tool, source view, path,
revision, and any symbol, line range or search subquery. Required fields are
checked against the selected delivered row or its authorized envelope. Each
field set must fit one representation. Adjacent or overlapping exact
intervals in a compatible result can supply a single requested slice.
Conflicting overlaps make that source proof unavailable. Legacy producer-only
dependencies can still use result paging.

For `repo_batch_read` and `batch_read_files`, a successful operation can
settle with an aggregate `partial` outcome. A file dependency can use a
complete row from that receipt when its own range, fields, revision and view
qualify. The row must supply the requested fields when the batch is partial.
An envelope dependency still sees the aggregate outcome. When an older receipt
lacks a row outcome, the runtime uses available authorized retained content to
prove completeness. Ambiguous rows remain unavailable.

Before a native Coding decision, the runtime restores focused source from the
authorized settled receipt. The live inbox and direct-read resume use the
same bounded restoration path. The host admits only the missing intervals
through the existing `read_file` binding and reuses eligible settled
restoration receipts after another restart. A resumed provider turn retains
its original tool-call order and correlation. Oversized, stale or unavailable
source surfaces a typed reason. Manual pages remain available.

Artifact positions count JSON characters. Source byte boundaries are carried
only for validated UTF-8 slices, including CRLF, when redaction preserves the
source bytes. A current authorized snapshot can serve multiple reads. Otherwise
a proven boundary lets ToolRunner seek to uncovered lines. If a seek cannot be
proven, the reader records its fallback reason and uses the bounded current
snapshot path. Structural evidence refresh can wait for a later full snapshot.

A typed text search dependency can use `search_options` with `glob`, `globs`,
`exclude_dirs`, `regex`, `case_sensitive`, `context` and `limit`. Use a
`path` for one target or `scope` with `query` for the selected search scope.
Each batch subquery retains its own options and zero-based `subquery_index`.
Search execution and receipt matching share filter normalization. A specific
`glob` is combined with `globs`. The default catch-all `glob` is superseded
by a nonempty `globs` list. The default limits are 100 for `repo_search`,
20 per `repo_batch_search` item and 50 per `batch_search_files` item.
An omitted options object selects the tool defaults for a query-based
dependency. An exact operation or job ID can identify a result with any
provable options when the dependency omits the options object. Supplied options
must match even with an exact ID.

An empty search can satisfy a dependency only with exhaustive coverage and a
current literal file or bounded directory scope. Directory fingerprints cover
entry and file changes and local ignore metadata. Readiness, explicit waits,
delivery and replay all use the same option predicate. Older search selectors
can recover options from the committed arguments for the corresponding query
and scope. The scheduler keeps independent assignments runnable under the
existing lane and provider limits.

The mission coordinator subscribes before reconciliation. Its closing
checkpoint records distinct TaskBoard row versions, supervisor attempt
positions, inbox approval versions, ToolQueue operation versions and the
Broadcast watermark. Resume
reconciles from the owning stores and processes accepted follow-ups before
integration. Consultation replies are advisory. The next valid native
decision receives unseen authorized replies while retaining the position of
previously delivered replies.
