# Realtime Broadcast requirement traceability

Baseline `398c4bb7a099575c82937e07499cb9e0c174a7d6` on `feat/realtime-broadcast-runtime`. The complete `mana-agent-realtime-broadcast-codex.md` specification applies. Later decisions enable the full team by default, select Internal for an unset backend and require durable consultation recovery. All rows feed one acceptance gate through the production Gateway. The test column defines required coverage and does not report results.

Source paths in the matrix are relative to `src/mana_agent/` unless otherwise indicated.

| Requirement | Existing implementation | Gap | Required implementation | Source files | Acceptance | Regression test |
| --- | --- | --- | --- | --- | --- | --- |
| R01. Branch and mode boundaries | Current branch matches baseline. Gateway selects staged PLAN and Internal or Codex. | Changes can cross route or approval boundaries. | Preserve local work, staged approvals, explicit backend and external Codex loop. No version, live inference, commit, push, release or deployment. | `gateway/mode_workflow.py`, `coding/selection.py` | Review local diff. PLAN awaits approval and explicit Codex still runs its own turn. | Real Gateway mode and backend isolation |
| R02. Fast result during unrelated waits | Scheduler refills its DAG on first completion. Provider results wait for the turn aggregate. | Cross-assignment consumers may wait for the slowest operation. | Wake an eligible consumer on committed fast result and refill a free tool permit. | `coding/scheduler.py`, `coding/internal_engine.py`, `gateway/mode_workflow.py`, `multi_agent/communication/broadcast.py` | With four searches and held inference, a result-specific decision starts a new operation before either hold opens. | Gateway fast-search and provider barriers |
| R03. Runtime authority | TaskBoard, ToolQueueStore, supervisor, lanes, registry and shared reads exist. | Authority is obscured by separate adapter lifecycles. | Compose existing authorities. Autonomous Loop directs action, ToolRunner executes and TaskBoard and supervisor retain their respective contracts. | `gateway/chat_gateway.py`, `gateway/lanes.py`, `repository_evidence/tool_queue.py`, `services/activity_context.py` | Startup and dispatch use the same task, admitted receipt and attempt. | Gateway authority and identity |
| R04. Typed submit and transactional readiness | Queue admits jobs. Broadcast has a separate outbox. | Job and readiness event can diverge. | Validate and persist job plus readiness in one transaction. Subscribers claim by ID using existing authority. | `repository_evidence/tool_queue.py`, `repository_evidence/schema.py`, `multi_agent/communication/broadcast.py` | Failed transaction exposes nothing. Committed readiness survives restart. | Submit rollback and outbox recovery |
| R05. Shared wake and independent admission | Native DAG and CodingPool enforce local limits. | Queue, dependency and inference changes do not wake a common ready projection. | Refill bounded model and tool pools on readiness, completion, cancellation, capacity or lease change. Hold no lock, transaction or tool permit across inference. | `coding/scheduler.py`, `multi_agent/runtime/coding_pool.py`, `gateway/lane_coordinator.py`, `llm/engine.py` | Held inference occupies its model permit and ready tools still start. | Dependency and capacity wake barriers |
| R06. Main, Coding, Tools and effective routes | CodingPool creates Coding identities and Tools projections. Some advisory roles map to `tools-1`. | Logical slots can appear eligible without a usable route or distinct identity. | Bind one Main, four Coding and eight Tools role identities to actual eligible routes and report degraded capacity. No role substitution. | `config/agent_broadcast.py`, `multi_agent/runtime/coding_pool.py`, `multi_agent/registry/agent_registry.py`, `gateway/mode_workflow.py` | Single enrolled provider can serve eligible roles. Unavailable slots remain visible and uninvoked. | Actual role and route admission |
| R07. Scoped consumer, bounded deltas and usable payload | Broadcast has callbacks and references. Native loop does not consume its inbox. | Coverage hints and activity events do not reach actual decisions as observations. | Subscribe and wake scoped actors. Supply sanitized deltas with grant-checked readable bodies. Allow authorized deterministic consumption. | `multi_agent/communication/broadcast.py`, `coding/internal_engine.py`, `coding/read_share.py`, `context_cost/artifact_store.py` | Consumer uses payload. Revoked or out-of-scope actor cannot read it through live, replay, snapshot or artifact. | Positive and negative consumption, multiple subscriptions |
| R08. Cross-agent semantic identity | Operation receipts use retry identity and shared reads have source keys. | Provider call identity and inconsistent source views can break safe joins. | Key by workspace, mission, worktree, operation, normalized arguments, view, revision, authority and environment. Fence assignment and attempt separately. | `repository_evidence/tool_queue.py`, `coding/read_share.py`, `coding/programmatic.py` | Concurrent equivalent reads join across call IDs. Git blob, diff, index and working tree stay distinct. | Duplicate race and source-view isolation |
| R09. Atomic owner claim and lease | Queue claims pending rows. Supervisor has leases. | Owner, slot, worker, generation, heartbeat and event do not settle together. | Bind actual owner using transactional compare-and-set with claim projection and event. Fence replacement workers. | `repository_evidence/tool_queue.py`, `repository_evidence/schema.py`, `execution_supervisor/` | One claimant wins and a stale publisher cannot settle after reassignment. | Claim race, heartbeat, expiry and late result |
| R10. Retained source and partial intervals | Scoped source coverage and artifact references exist. | Live context can lack exact content after compaction. | Restore complete authorized intervals from current artifacts, fetch only missing lines and invalidate on mutation or drift. | `coding/read_share.py`, `coding/programmatic.py`, `coding/internal_engine.py`, `repository_evidence/context_tools.py` | Recovered model receives real retained lines. Stale, partial and historical contents cannot masquerade as current. | Overlapping range and compaction replay |
| R11. Mutations and recovery | ToolRunner and supervisor reconcile operation identities and scope effects. | Late result and redelivery need the same authoritative fence. | Preserve safety gates and hold ownership until in-flight effects settle. Reconcile ambiguity before retry. | `multi_agent/agents/tool_runner_agent.py`, `repository_evidence/tool_queue.py`, `execution_supervisor/`, `coding/scheduler.py` | Interrupted write produces one effect or an explicit unresolved outcome. | Worker loss and unknown effect reconciliation |
| R12. Job states and blockers | Queue and supervisor expose partial lifecycle. | Wake reason and terminal event are not uniform. | Track ready, claimed, running, approval, blocked, completed, failed, cancelled and expired. Record a wake reason, recover safe abandoned jobs and emit one logical terminal outcome. | `repository_evidence/tool_queue.py`, `repository_evidence/schema.py`, `gateway/lane_coordinator.py` | Wait/cancel/expiry are distinct and a blocked job can wake legitimately. | Transition and terminal deduplication |
| R13. One canonical result across execution paths | ToolRunner settles normal and retrieval operations separately. Native DAG tracks individual calls. | Some refusals, skips, cache and nested results lack delivery semantics. | Publish at authoritative settlement. Distinguish dispatch rejection, skip, failure, no match, approval, cancellation, reuse and partial batch. Preserve parent/child and original provider call correlations. | `multi_agent/agents/tool_runner_agent.py`, `repository_evidence/tool_queue.py`, `coding/scheduler.py`, `coding/programmatic.py`, `tool_runtime/gateway.py` | Canonical publication or typed rejection per operation and one ordered response per original call. | Parameterized execution outcome and provider correlation |
| R14. Versioned and redacted events | Broadcast has compact event scope and correlation. | Child ID can fragment mission stream and metadata lacks some identities. | Include version, sequence, workspace, root/child/assignment/attempt/generation, causal/job/owner/producer identity, revision, status, timing, authorization and result ref. Keep credentials and unrestricted output private. | `multi_agent/communication/broadcast.py`, `services/activity_context.py`, `repository_evidence/tool_queue.py` | Events reconstruct missions without leaking private data. | Event contract, redaction and sibling isolation |
| R15. Durable sequence, outbox, replay and mailbox | Broadcast persists after callbacks and uses different replay matching. | Slow callbacks block progress and cursor advances at delivery. | Persist before delivery, reconcile separate stores, use scoped bounded mailboxes and consistent live/replay permissions. Paginate and acknowledge after processing. Keep material events lossless. | `multi_agent/communication/broadcast.py`, `repository_evidence/tool_queue.py`, `coding/internal_engine.py` | Slow subscriber cannot block peers. Replay recovers after delivery failure without double consumption. | Mailbox barrier, subscription-only replay, gap and revocation |
| R16. Realtime direction and Tools evidence | Main review, Coding progress and Tools analysis exist. | Context may be status-only, stale or unactionable. | Publish relevant role deltas and decisions with target, objective and evidence. Preserve `START_EDIT`, `CHECK_ONE_FACT`, `BLOCKED`. Expose bounded actual output, reject empty and stale directives and avoid redundant review. | `gateway/mode_workflow.py`, `coding/internal_engine.py`, `coding/background_review.py`, `coding/prompts.py` | Main wakes on a useful blocker change. Coding proceeds when ready and Tools sees actual evidence. | Main directive, invalid directive and Tools artifact intake |
| R17. Actor wake, no fan-out and provider order | Provider tool turns aggregate results. Consultation has invitation limits. | Broadcasting every event can trigger repeated calls or stale actions. | Coalesce by actor, preserve correlation and accepted transcript ordering, record result IDs in decision context and revalidate decisions. Act on eligible independent work during turns requiring complete results. | `multi_agent/communication/broadcast.py`, `coding/internal_engine.py`, `gateway/mode_workflow.py` | Burst wakes only eligible actors. Complete-turn provider order and unrelated progress both hold. | Burst and complete-tool-turn barriers |
| R18. Stable streaming | LLM has streaming and non-streaming paths. | Native scheduling awaits full reply and timing does not distinguish usable calls. | Dispatch only complete, final and authorized calls where protocol guarantees stability. Keep non-streaming and measure first token and usable call. | `llm/engine.py`, `llm/providers/`, `coding/internal_engine.py` | A stable call may start early. Partial JSON, unknown protocols and speculative effects cannot execute. | Streaming stability and fragmented arguments |
| R19. Incremental consultation | First usable peer ends collection. `schedule` and `drain` expose completed futures only. | Later valid replies and unconstrained wait progress are lost. | Separate request, first-answer signal and bounded collector. Join duplicate questions. Preserve `advice` and `consultation.answered` compatibility, and avoid holding executor permits while waiting. | `multi_agent/communication/consultation.py`, `gateway/mode_workflow.py`, `coding/internal_engine.py`, `coding/scheduler.py` | A reaches owner while B runs. B arrives once while consultation is relevant. | Two-peer barriers through schedule and first wait |
| R20. Consultation contents, closure and statistics | Owner-directed status events omit reply body and actual slot. | Invalid/stale and conflicting outcomes are not represented fully. | Publish requested, each reply and one close. Preserve IDs, slot, hypothesis, evidence, proposal, falsification, risks, uncertainty and revision. Close on all settled, explicit resolution, obsolete question, deadline or cancellation. Track response counts and first/last latency. | `multi_agent/communication/consultation.py`, `multi_agent/communication/broadcast.py`, `gateway/mode_workflow.py` | Invalid A does not discard valid B. Disagreeing replies remain attributed and stale advice cannot alter a newer edit. | Invalid-first, conflicting, late, timeout, resolution and revision tests |
| R21. Consultation recovery | Native continuation serializes transcript without reply acknowledgment. | Resume can lose B or duplicate A. | Persist validated scoped replies, checkpoint IDs with context, rebind to current supervisor generation, and authorize and revalidate every replay. Honor round and invitation limits and actual peer eligibility. | `multi_agent/communication/consultation.py`, `coding/internal_engine.py`, `gateway/mode_workflow.py`, `multi_agent/runtime/coding_pool.py` | Resume adds B once and preserves A. Old generations and revoked or stale evidence cannot reenter context. | Crash before and after attachment, replay and late-worker race |
| R22. Investigation and all read/search batch paths | Investigation caps four and loops. Native batch search/read and aliases have separate serial/raw paths. | Limits and child scheduling differ across entry points. | Admit at least eight in the team profile, validate before fan-out and use the shared ready queue. Release parent permits. Preserve deadlines, budgets, scope, ordering, byte limits and per-item errors. | `coding/evidence_tools.py`, `coding/programmatic.py`, `tools/repository.py`, `tool_runtime/providers.py`, `coding/prompts.py`, `coding/scheduler.py` | Eight children start with eight permits and drain with two. Child results publish promptly and ordered aggregates stay stable. | Gateway investigation, read/search aliases, limits and cancel |
| R23. Fair cross-role inference permits | CodingPool uses model limit for assignment threads. Existing routing and accounting validate some provider limits. | No fair per-request model cap across roles or independent tool permits. | Admit and release permits at actual calls across Main, Coding, Tools and consultation. Respect quotas, rates, budgets and lower operator settings. | `llm/engine.py`, `gateway/mode_workflow.py`, `gateway/lane_coordinator.py`, `multi_agent/runtime/coding_pool.py` | Four- and thirteen-model profiles show observed peaks and queue reasons. Deterministic work consumes no inference permit. | Multi-role capacity and provider floor |
| R24. Wake, idle and verified completion | Local scheduler waits on futures. CodingPool polls for slots. Supervisor owns completion. | Empty local queues do not describe the mission. | Use versioned wake or atomic subscribe-and-recheck. Distinguish provider, approval, dependency, capacity, idle and completed. Detect cycles and require verification and validated work. | `coding/scheduler.py`, `multi_agent/runtime/coding_pool.py`, `gateway/mode_workflow.py`, `execution_supervisor/` | Lost wake is recovered. Approval does not block independent work and momentary emptiness never completes a task. | Missed wake, dependency cycle and empty-queue gate |
| R25. Central instructions and contracts | Existing central prompts and registrations describe tool and role behavior. | Current text reflects serial and opt-in paths. | Update Main, Coding, Tools and schemas together. Explain material deltas, retained observations, smallest justified action and authorization. | `coding/prompts.py`, `multi_agent/runtime/prompts.py`, `gateway/mode_workflow.py`, `tool_runtime/providers.py` | Central prompt and schema match admitted behavior without forcing actions or bypassing ToolRunner. | Prompt/schema contract |
| R26. Default on and explicit settings | Settings, saved config, Desktop and TUI have separate off or smaller defaults. Backend defaults to Codex. | Startup, runtime and GUI can disagree or overwrite saved controls. | Align absent keys to three enabled flags and 4/8/13/8. Default backend to Internal, auto-initialize worker/subscriptions, preserve opt-outs, single-agent mode and selected limits. | `config/agent_broadcast.py`, `config/settings.py`, `config/user_config.py`, `coding/selection.py`, `gateway/chat_gateway.py`, `runtime/protocol.py`, `runtime/workspace_preferences.py`, `tui/configuration_app.py`, `apps/desktop/` | Fresh real Gateway startup and first eligible native turns use team without team configuration. Saved false and explicit backend hold across surfaces. | Fresh install, upgrade, preference round-trip and degraded Gateway |
| R27. Worker visibility and timing | Activity has tool events and scheduler peak counts. | Display cannot distinguish provider delay, queue, delivery and avoidable idle. | Show owner/slot/model/worker/job, current operation, heartbeat, duration, depth, block reason, actual peak and reuse/retry outcomes. Correlate context, admission, provider/token/call, tool queue/execution, delivery, decision, edit and verification. | `gateway/mode_workflow.py`, `coding/live_events.py`, `coding/scheduler.py`, `llm/engine.py`, `multi_agent/communication/broadcast.py` | Observed overlap reconstructs actual utilization and separates provider latency from runnable idle. | Activity projection and independent trace timing |
| R28. Registry-derived delivery coverage | Registry composes built-ins, task extensions, aliases and dynamic bindings. Runner and retrieval settle differently. | Presence in a catalog or UI is insufficient. | Generate coverage from effective runtime and catalog. Record path, receipt, event, consuming role, payload, revision/grants, replay and real use. Identify unsupported cases. Include direct, alias, batch, cache, no-match, write, shell, verification, approval and registered extensions. | `tool_runtime/providers.py`, `tool_runtime/registry.py`, `tool_runtime/gateway.py`, `coding/programmatic.py`, `multi_agent/agents/tool_runner_agent.py`, `tests/gateway/` | Each supported row has actual positive and negative consumption evidence. Unsupported rows identify their scope. | Registry-generated Gateway coverage matrix |
| R29. Single gate and observed performance | Existing comparison and workflow fixtures use scripted tools/models and skip parts of Gateway startup. | No complete matched run with all acceptance receipts. | Use real Gateway with offline barriers and identical disabled, adaptive and full workloads. Record peak, unique execution, model calls, duplicate work, first result/edit and independently verified outcomes. | `tests/gateway/`, `tests/evals/test_broadcast_comparison.py`, `docs/regressions/multidimensional-agent-broadcast.md` | All requirements qualify together. Comparison attributes simulated provider delay and actual measured elapsed time separately. | Full Gateway barriers and paired measurement report |
| R30. Documentation, rollback and status | Existing docs describe opt-in and older settings. | Docs, rollback and verification commands do not yet describe the final behavior. | Update schema docs, regression notes and changelog. Include exact user-owned checks, rollback, gaps and remaining waits. Keep implementation, execution, qualification and deployment statuses explicit. | `docs/05-configuration.md`, `docs/multidimensional-agent-broadcast.md`, `docs/regressions/`, `CHANGELOG.md` | Docs match implemented state and observed evidence. | Reviewed diff, commands and scope against this matrix |

## Current implementation and evidence

The acceptance baseline is `193b8713a12e96b6a5a1321a2a0c7199f78c9918`.
The branch advanced to `f682e77a` when candidate changes were saved. The table
above records requirements and the table below records implementation evidence
from the candidate source. Fixture descriptions indicate coverage to execute.
[Main review incident](debug-plan-execution-contract.md#a-required-review-stopped-native-auto-after-a-provider-response).

| Requirement | Current implementation and remaining evidence |
| --- | --- |
| R01 | The branch remains `feat/realtime-broadcast-runtime`. Re-run the staged PLAN, AUTO, DEBUG and explicit Codex contracts together. |
| R02 | `after_observation_from` queues an idle assignment behind a declared sibling's usable result. CodingPool wakes on commit and the recipient validates and attaches the result before its first model request. The AUTO/DEBUG Gateway barrier covers a held search and model request, dropped direct notification and a denied recipient. The original explicit wait remains covered separately within the fixture. These cases are unrun. Interrupted recipient resume still needs end-to-end evidence. |
| R03 | Gateway uses TaskBoard, ToolRunner, ToolQueueStore and the supervisor. Capture their identities in the same accepted Gateway run. |
| R04 | Native job readiness and receipt events stage with their workspace transaction. The rollback and recovery fixtures are unrun. |
| R05 | CodingPool refills on results, approval responses, completion and slot release. An earlier pending assignment with overlapping scope does not hold a lease. The per-node review gate leaves independent tool permits available. Unified readiness across all event sources still needs qualification. |
| R06 | Tools can name two eligible peers within the existing invitation limit. Unpinned slots use the routing authority and explicit pins and disables still apply. The new Gateway mission targets 1 Main + 4 Coding + 8 Tools. Route failure and platform evidence remain open. |
| R07 | Scoped source bodies can be paged. Listings and registered context extensions can supply declared fields. Eligible operations can supply sanitized mutation facts and command receipt references. The Gateway extension fixture uses a delivered marker to select its edit. Full output-class coverage and revocation evidence remain open. |
| R08 | The baseline six current-source tools can share a producer when the admitted inputs and source versions match. The dynamic runtime extends the same claim to bounded discovery, listing, evidence and eligible Git and extension bindings. Followers hold separate receipts, recheck authority, and use the existing execution journal when the producer has no local future. Distinct-worker-pool and symbol fixtures are unrun. Actual process-boundary, overlap and Git-view qualification remain open. |
| R09 | Claim and settlement match owner, worker, operation, call and attempt identities. Lease refresh projects heartbeat and expiry onto owned rows. An authorized follower can become the producer atomically after retirement, or follow a replacement that already won. The lease-retirement fixture exercises that path. Actual producer death and process-resume evidence remain open. |
| R10 | Existing retained range reuse and the CRLF regression remain in the gate. Compaction, cross-tool and historical boundaries need paired runtime evidence. |
| R11 | Required reviews precede protected dispatch and retain ToolRunner approval. Checkpoint recovery distinguishes unstarted reads from uncertain effects. A separate verification prerequisite keeps legitimate checks available after a malformed completion proposal. Worker-loss and ambiguous mutation evidence remain open. |
| R12 | Queue receipts preserve approval, cancellation and settlement status. CodingPool reports dependency, sibling observation, workspace scope and capacity waits. Leases and job data remain on the existing Gateway diagnostics. A unified reason for every pending state remains open. |
| R13 | The grouped review path preserves ordered provider results and emits typed dispatch refusals. The all-path outcome inventory still has gaps. |
| R14 | Activity links model requests to review phase, review ID and slot. Full generation, owner and causal-field qualification across producers remains open. |
| R15 | Broadcast registers before checking its durable tail and wakes the mission subscriber from the database commit watermark. The automatic Gateway fixture drops direct notification without calling recovery from the test. Restart and duplicate replay still need Gateway evidence. |
| R16 | Stall reviews use target, objective, specific missing fact or blocker with a wake condition. Tools analysis attaches a scope-checked receipt excerpt. Downstream routes and result use need runtime evidence. |
| R17 | Advisory guidance enters at a settled boundary. The selected wait receives one provider result with the same call ID. Hosted-provider, authority and replay barriers remain open. |
| R18 | Direct Responses can release an ordered prefix of independent finalized reads. The complete response is checked against that prefix. Provider and ToolRunner regressions are unrun. |
| R19 | The first useful reply can reach Coding while collection continues. Every accepted peer reply is persisted with its own ID. `test_gateway_delivers_a_second_peer_reply_at_the_next_decision` exercises both arrivals and one close through AUTO and DEBUG. Execution is pending. |
| R20 | Consultation attributes replies, updates latency after publication and emits one close. Current peer eligibility is checked at acceptance, live delivery and replay. Combined conflict, obsolescence and timeout qualification remains open. |
| R21 | Native checkpoints retain consumed reply IDs. Replay reads all pages through one committed watermark and checks attempt lineage, owner, peer, request and cited source. The supervisor fixture covers paged replay and revoked peers. Full Gateway crash and resume with cited-source and mixed reply cases remains open. |
| R22 | Native batch paths use the shared worker pool. All aliases, worker limits, per-item failures and alternate dispatch paths need qualification. |
| R23 | The direct admission fixture remains. The new real Gateway mission separately drives role calls through normal continuation and consultation, and eight reads through ToolRunner. It asserts full and constrained limits. Both candidate fixtures require execution and route, approval and cancellation qualification. |
| R24 | The declared observation edge joins hard dependency edges for cycle detection. Hard edges still require successful completion. A producer ending without a usable result yields a blocker. Whole-mission idle and verified completion across all waiting states remain open. |
| R25 | Coding schemas describe the optional source wait and artifact paging. Main prompts specify a wake condition for blockers. Role and extension coverage remains open. |
| R26 | Configuration and startup defaults remain enabled with an Internal backend. First-turn and saved opt-out coverage across all surfaces is pending execution. |
| R27 | Existing Activity review and foreground provider labels remain. Gateway diagnostics expose active and peak assignments, pending reasons, active Tools requests per slot, native jobs, lease age and model and tool capacity. Desktop/TUI qualification and before-and-after idle timing remain open. |
| R28 | The comparison inventories effective bindings, tool receipts and matching events. Owner inputs use task, attempt and call ID. Sibling inputs use the committed event ID and a distinct recipient. Per-registration downstream use, denial, replay and invalidation still need proof. |
| R29 | The acceptance command includes repeated scripted Gateway cases for mission overlap, mixed review, repeated reads and the existing workloads. Full workload coverage and observed before-and-after timing remain open. |
| R30 | The incident, runbook, coverage inventory and changelog record the candidate changes and rollback. Candidate checks and qualification remain user-owned. |

## Observed CI evidence

| Checkout and platform | Observed result |
| --- | --- |
| PR merge `eb957d135aa38163f2996b34b25e232e12e61fbf`, Windows Python 3.12 | `tests/coding/test_file_evidence.py::test_fifteen_concurrent_file_operations` failed on the shared index lock with Windows CRT errno 36. Job totals were 1 failed, 4,857 passed and 40 skipped. Its `file_evidence.py` blob matches the reviewed branch head. [PR Windows log](https://github.com/manaplatform/mana-agent/actions/runs/52753942700/job/163277581387) |
| Branch head `193b8713`, push | Linux Python jobs and Desktop jobs passed. The Windows Python job logged cancellation. The macOS Python job was cancelled and its log was unavailable. [Push CI](https://github.com/manaplatform/mana-agent/actions/runs/52753932480) |
| PR merge `eb957d1`, remaining jobs | Linux Python and Desktop jobs passed. The macOS Python job was cancelled and its log was unavailable. [PR CI](https://github.com/manaplatform/mana-agent/actions/runs/52753942700) |
| Reviewed PR evaluation | Contracts passed. The live-representative job was skipped. [Evaluation](https://github.com/manaplatform/mana-agent/actions/runs/52753942670) |

**Verdict: NOT YET QUALIFIED.** Verification is user-owned. Candidate Windows,
macOS and Linux checks, matched timings, and the remaining R01–R30 evidence
are pending. The CI observations above apply to the reviewed checkouts.

## Baseline implementation notes at `b69da8f3`

The current branch adds shared native tool workers and model permits,
incremental batch child settlement, Broadcast commit-before-delivery,
durable ToolRunner readiness and claim events, consultation reply replay,
and the new configuration defaults. The native Coding loop attaches
settled results from a sibling with matching authority, source versions and
artifact scope. The offline comparison and a fast-result barrier use the
production Gateway. Regression sources cover these changes in parts.
The full Gateway acceptance gate remains open.

The branch also includes recovery for settled and unstarted checkpointed
reads, early dispatch of a finalized literal-file read on supported Responses
streams, independent approval resumption, advisory review isolation and
worker diagnostics. A queued approval can wake its exact branch during
another child's in-flight model request, and successful predecessors release
declared Coding dependencies. The offline comparison includes matched
eight-file batches and records tool and provider spans when run. Callback
recovery restores explicit acknowledgments and can catch up after a missed
commit notification. The
[registry inventory](realtime-broadcast-tool-coverage.md)
records 285 built-ins and their aliases. A status-only event cannot supply
source or verification evidence.

The gate still requires proof of downstream consumption for every eligible
registration and outcome, recovery across worker loss and stale attempts,
combined mission idle and wake behavior, and measured comparisons across all
profiles. The user owns regression execution and measurements. No run results
are recorded for the current branch.

## Dynamic runtime implementation after `8dd651a1`

The baseline froze Coding assignments at pool startup and accepted the
producer identity as the observation predicate. It could release a consumer
after an unrelated read. Some command and mutation facts were available in
the inbox but could never satisfy scheduler readiness. Repository evidence
retrieval had a distinct settlement path that omitted sharing metadata.

| Workstream | Production path | Implementation limits |
| --- | --- | --- |
| P0.1 Dynamic admission | Gateway validates and persists Main and Coding follow-ups in TaskBoard. CodingPool reconciles additions and binds slots at claim. Approval resume and integration enumerate the expanded set. | An expected version can replace or withdraw an unclaimed follow-up with the same identities. |
| P0.2 Exact matching | `ObservationRequirement`, ToolQueueStore's selector lookup, the native inbox and Gateway share typed identity, scope, outcome and freshness checks. | Older receipts created without selectors keep legacy compatibility. Candidate checks can still fail when the live recipient acquires its lease. |
| P0.3 Settlement wake | Versioned source, declared projections, scoped mutation facts, command diagnostics, Git observations and verification facts can satisfy typed edges. Verification assignments require a settled isolated check for their criterion. | A selected isolated command can run before the first Coding decision. A verification assignment without that command uses the existing Coding selection path. Results with unproven revisions are limited to status. A preselected check can acquire a private snapshot while an assignment still holds a file write lease. Other conflicts remain subject to lane locking. |
| P0.4 Repository evidence | ToolRunner builds the projection after ingestion and final redaction and stages it with the one settled receipt. The inbox rechecks source anchors and supports fragment paging. | Partial coverage and missing ranges are explicit. Paging remains model-selected. Repository-wide negative coverage and automatic missing-range fetch remain open. |
| P1.5 Deduplication | ToolRunner derives a registry-backed key for bounded source, scoped discovery, listings, some Git views and retrieval. ToolQueueStore records active joins and retained reuse separately. Correlated followers revalidate on delivery. | Git status requires a bounded enumerable worktree. Arbitrary commands have no durable equivalence policy. Dynamic repository reads need host-declared revision inputs. Overlapping interval reads seek to missing bytes when retained ranges supply current byte offsets. Other representations use full source validation. |
| P1.6 Mission coordination | Gateway subscribes before materialization and reconciles durable admissions, scoped receipts, capacity, approvals and final verified child results. Quiescence checks unsettled operations and records the Broadcast watermark and closure under the supervisor fence. | The scoped supervisor recovery path handles expired child leases. A single replay cursor covering all lifecycle stores remains open. |

Apply these scenarios in the offline Gateway acceptance environment. Hold one
provider request and one approval while admitting the same independent
follow-up twice. Verify one child and one integrated outcome. Publish a
listing, another file, and a wrong query before the exact match. Change the
matched file before attachment and verify rejection. Settle a mutation, fail
its scoped check and verify that only the diagnostic dependency wakes.
Exercise a current evidence retrieval, recipient revocation, source drift and
fragment paging. Check concurrent identical reads, retained reuse, differing
Git views and stale input revisions. Race the final admission against idle
and repeat from the saved mission state.

The focused selector, paging and live pool cases are in
`tests/gateway/test_dynamic_broadcast_contract.py`. They remain unexecuted.

## Final-fix implementation at `fceb985c`

The four workstreams below were reviewed against the Gateway and ToolRunner
entry points. The cases in the acceptance column remain unverified.

| Requirement | Production implementation | Offline Gateway acceptance |
| --- | --- | --- |
| P0.1 Exact observation | ToolRunner records per-target selector rows. Scoped batch search preserves each subquery and its outcome. Scheduler readiness, explicit waits and delivery check the same predicate and recheck receipt identity and source freshness. Legacy producer-only edges remain readable. Older precise edges without row proof require a current receipt. | Hold `a.py::beta` pending after a batch returning `a.py::alpha` and `b.py::beta`. Settle the correct row and observe one claim. Repeat with unrelated range, query, attempt, Git view, revoked grants and changed source. |
| P0.2 Automatic restoration | Exact source ranges are read from versioned result fragments at the decision boundary. Retained intervals use JSON character positions and separately recorded source byte boundaries. Bounded ToolRunner reads can recover uncovered line intervals. Waits preserve typed missing scope. Continuations preserve admitted observations and correlated tool groups. Complete negative lexical results are reusable for versioned literal file scopes. | Hold an unrelated provider response, settle a source excerpt beyond the inline envelope and capture the recipient's first model input. Repeat after compaction, restart and removal of one retained interval. Confirm only the authorized missing range is selected and that its actual I/O stays within an available seek boundary. |
| P1.3 Read deduplication | Identical requests retain the durable ToolQueue claim. Equivalent working-tree reads can also join the physical snapshot while building each tool's own result. Verified intervals can be combined, and current seek offsets can avoid a whole-file fallback. Physical source claims, joins, hits and fallbacks emit separate observations. | Concurrently read lines 1–371 and 1–140 through equivalent bindings, then request 350–420. Confirm producer and follower IDs, source revision, physical reads and actual gap I/O. Repeat with CRLF, stale source, a revoked grant and separate Git views. |
| P1.4 Mission recovery | The pool reconciles the durable follow-up manifest and checks independent TaskBoard, supervisor, ToolQueue and Broadcast positions before quiescence. Lost notifications can be recovered by a bounded rescan. Admission and closure use the same mission fence. Available peer replies replay by durable identity and interrupted consultations receive a single close event. | Race durable admission against closure, drop the notification, and restart before and after the tool effect settles. Check one effect, one integration and stale-attempt fencing. Deliver A while B is active, interrupt after B commits and assert B enters the next valid model context once. |

Capture causal event IDs and timestamps for first useful result, result to
consumer, ready to start and first edit in both native AUTO and DEBUG. Count
pre-edit provider calls by role, physical reads, joins, retained hits and
restored intervals. Record queue wait, model admission and provider response
latency separately. Runtime and performance qualification remain open.

## Evidence completion after `b69da8f3`

The earlier sections describe historical checkouts. The changes below extend
the existing ToolRunner, Broadcast inbox and native recovery paths. All focused
commands and new acceptance scenarios are maintainer-owned and unexecuted.

| Requirement | Production implementation | Remaining limit and required observation |
| --- | --- | --- |
| P0.1 Batch required fields | `ObservationRequirement.matching_rows`, `_source_selector_rows` and `_source_representation` bind fields to a delivered row or its envelope. Readiness uses the same selection as waits, admission and replay. | Legacy receipts require a usable retained body or source index. Check one wake for `a.py` content, no wake for unrelated `b.py` content, and rejection of a mismatched symbol. |
| P0.2 Native resume | `native_recovery._restore_result` and the native inbox share `source_gap_recovery`. An indexed terminal receipt retains the provider call ID. Missing read operations use deterministic identities and check retired receipts before dispatch. | Recovery is bounded to eight missing intervals and an inline source budget. A previously started recovery with an unknown outcome stays unavailable. Interrupt a read of 1–200 with only 81–100 missing. Repeat after a second restart and after revoking access. |
| P1.3 Combined intervals | `ObservationRequirement.matching_rows` groups compatible rows of a committed operation. `_compacted_source` checks overlaps and emits the contributing intervals. Retained reads also check for conflicts before reconstructing current text. | A typed dependency still binds its selected receipt. Verify 1–80 plus 81–160 supplies 50–120 without a source read, then vary the gap, overlapping text, symbols and revisions. |
| P1.4 Negative directory search | `search_repository` records bounded lexical exhaustion. `scoped_namespace_versions` fingerprints the namespace. ToolQueue reuse rechecks the registration, arguments, exhaustion and current namespace. | Namespace versioning is bounded to 512 entries. Check identical empty reuse, then create, rename, edit or remove a matching file and change a search option or ignore file. |
| P1.5 Byte boundaries | `_content_offsets`, `_compacted_source`, `source_byte_boundaries` and `_read_retained_gaps` retain separate character and byte positions. Current full snapshots and qualifying retained slices have their own reuse paths. | Altered encoded text or missing boundaries may require a bounded snapshot read. Verify UTF-8 and CRLF, actual I/O for restored 1–371 followed by 350–420, and zero I/O with a current full snapshot. |

Run the focused checks from the repository root. These checks cover parts of
the changed paths. Extend the offline fixtures for any scenario without a
current assertion.

```bash
python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py
python -m pytest -q tests/coding/test_tool_runner_execution.py -k 'native_restart_restores or exact_file_search_reuse or admitted_realtime_reads'
python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_read_share.py
python -m pytest -q -s tests/gateway/test_multidimensional_broadcast.py::test_gateway_uses_fast_sibling_result_before_slow_search_and_model_settle tests/evals/test_broadcast_comparison.py::test_measured_gateway
```

In both AUTO and DEBUG, hold a slow search, a Main advisory review and an
unrelated provider response. Confirm the authorized consumer receives the fast
result and an independent ready job starts before releasing any barrier.
Record causal event IDs, physical reads and joins, missing intervals, provider
calls before the first edit, result-to-consumer latency and time to first edit.
Runtime and performance qualification remain open.

## Batch row outcomes and exact search options after `afcfaa26`

| Fix | Observed defect and production path | Acceptance assertions still needed |
| --- | --- | --- |
| P0 independent batch row outcomes | A truncated file made the envelope partial. Complete witnesses inherited its outcome in `ObservationRequirement.matching_rows`. `_source_selector_rows` now records success for complete file rows whose source revision agrees with the authorized receipt. `_prove_legacy_batch_rows` accepts older witnesses only when retained public content proves the row. Envelope and status dependencies still use the aggregate selector. | For both batch read tools and both file orders, return complete `a.py` lines 10–20 and truncated `b.py`. Require `content` and success. Observe one claim and the exact text for `a.py`, with the `b.py` and complete-batch consumers pending. Repeat after replay, grant revocation and a source change. Include failed and cancelled aggregate receipts and verify that neither can satisfy the success dependency. |
| P1 exact search options | Query, scope and subquery index could match across different search filters. `effective_text_search_options` shares execution defaults and normalization with the selector builder. `ObservationRequirement.matching_rows` compares those options and can recover a legacy selector's options from admitted arguments at the recorded index. `selected_search_result` checks exhaustive negative evidence. | Within the same scope and query, reject an empty Python-only search for a TypeScript dependency. Deliver the matching TypeScript result once. Repeat with an exact ID, without IDs, with both subqueries in one batch and after restart. Vary `glob`, `globs`, `regex`, `case_sensitive`, `exclude_dirs`, context and limit independently, and check explicit versus omitted defaults for each binding. |

**Do not reintroduce** inheritance of a partial envelope outcome by a proven
complete batch row, or sharing search evidence across different effective
options. Keep existing receipt identity, grant, attempt, worktree and version
checks at scheduling and delivery. Legacy proof is bounded by the retained,
authorized artifact and the existing inline limits.

The existing batch capacity check covers ordering and independent work, and
the source coverage checks cover truncated source and invalidation. The
existing search checks cover scoped subqueries, cache limits and freshness.
The selector check in `test_dynamic_broadcast_contract.py` uses an
envelope-only search fixture. It needs a committed row fixture with effective
options to assert the current typed search contract. The cases in the table
need end-to-end assertions for claim and delivery, including resume.

```bash
python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_coding_loop_replay.py
python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_read_share.py tests/coding/test_tool_runner_execution.py tests/test_intent_driven_discovery.py
```

These commands and the runtime and performance gates remain unexecuted.

## Full runtime acceptance

Run the following offline suite from the repository root with the project
environment active. Retain the test output and the per-case measurement
records. Qualification requires all applicable R01–R30 evidence alongside
the suite results. This command remains unexecuted.

```bash
python -m pytest -q -s \
  tests/gateway/test_debug_plan_mode_contract.py \
  tests/gateway/test_multidimensional_broadcast.py \
  tests/gateway/test_dynamic_broadcast_contract.py \
  tests/gateway/test_coding_loop_replay.py \
  tests/gateway/test_chat_gateway.py::test_gateway_initializes_effective_native_capacity \
  tests/gateway/test_chat_gateway.py::test_gateway_admits_independent_role_and_worker_load \
  tests/gateway/test_coding_performance_regressions.py \
  tests/coding/test_background_review.py \
  tests/test_internal_coding_engine_workflow.py::test_reconcile_late_mission_review_preserves_provider_receipt \
  tests/coding/test_git_approval_propagation.py::test_parallel_coding_git_reads_run_only_selected_commands \
  tests/coding/test_file_evidence.py tests/coding/test_read_share.py tests/coding/test_source_coverage.py tests/coding/test_tool_runner_execution.py \
  tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py \
  tests/test_native_model_admission.py tests/test_parallel_tool_scheduler.py \
  tests/test_execution_trace.py::test_tui_keeps_advisory_review_out_of_foreground_status \
  tests/context_cost/test_adaptive_selection.py tests/llm/test_engine.py tests/llm/test_providers.py \
  tests/test_coding_benchmarks.py::test_benchmark_sequential_vs_parallel_tool_calls \
  tests/evals/test_broadcast_comparison.py
```

Focused checks for diagnosing gate failures:

```bash
python -m pytest -q tests/coding/test_file_evidence.py::test_fifteen_concurrent_file_operations
python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_tool_runner_execution.py tests/coding/test_source_coverage.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_chat_gateway.py tests/multi_agent/test_consultation.py tests/multi_agent/test_broadcast.py
python -m pytest -q -s tests/test_coding_benchmarks.py::test_benchmark_sequential_vs_parallel_tool_calls tests/evals/test_broadcast_comparison.py::test_measured_gateway
```

For the matched comparison, run the measurement fixture in one checkout
at `193b8713` and one at the candidate revision on the same platform.
Keep the same Python version, offline inputs, tool limits and provider
profile for each pair. Save both outputs and group common scenarios by
case and profile. Report the sample count, median and range for first
settled tool, first committed edit, first verification observation and
total elapsed time. Keep failures in each profile's denominator. Compare
model calls by role, physical tool executions, joins and observed peaks
alongside the timing results. Gateway recovery and peer-resume timing
scenarios still need matched coverage.
