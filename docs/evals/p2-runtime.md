# P2 learning and runtime optimization

The P2 feature branch used Core version `0.19.0`. P2-E0's existing offline implementation is accepted. The OpenAI Luna pilot and empirical coverage across the agreed provider scope are deferred. [P2-E0 entry-routing evaluation](p2-e0.md)

## P2-E1 External search

Web and GitHub searches require a model-selected public query. The shared router checks the base query and GitHub qualifiers before provider submission, cache lookup, or query display. It strips protected text from the base query and rejects qualifiers that would change during sanitization. It deduplicates requests and tracks cache coverage separately for each query and qualifier set.

Search ranks title and excerpt relevance, authority derived from the result URL, provider confidence, content value, dates, and a requested version. Final ranking retains version and freshness warnings from each selected query. Tracking-only URL variants and mirrored prose are grouped. Different claims remain available for comparison. Search context includes the originating public query and source URL, and identifies provider content as untrusted data.

## P2-E2 Memory freshness

The capsule service applies scope, principal, namespace, review, and retention controls before ranking. It ranks by relevance, scope, evidence quality, and freshness, then uses most recent update and capsule ID to break ties. The token budget controls the amount of context returned. Explicit user preferences avoid recency decay within the existing retention policy. Technical records with version bindings must match the current source and dependency fingerprints. Provider results are search candidates that must resolve to a canonical capsule with current read authorization. Provider-only records remain outside capsule retrieval until they have canonical ownership and scope.

GlobalMemory supplies receipt-backed observations to the current project and exact checkout. A changed Git identity, file, dependency, or unusable binding excludes the observation from active context. Supervised Internal AUTO and DEBUG use the existing adaptive context selector for these observations. Scoped history retains older records for review and re-verification.

## P2-E3 Verified learning

The native completion path can record a repair after the Supervisor accepts task completion. A qualifying repair has a settled baseline failure and a passing acceptance check for the same command and unchanged test inputs, including the bound pytest configuration and fixtures. It must show that a previously bound source changed, that the check exercised the failing test scope, and that relevant source and dependency digests are still current. The automatic promotion path currently uses the host's complete per-file pytest observations.

Tool failures and proposed corrections can form candidates. Shell exit status, HTTP status, model output, replayed receipts, and transient provider failures grant no promotion. SQLite records a unique receipt and its learning update in one transaction. Scoped supersession and quarantine retain the audit trail, and rollback keeps the receipt consumed. Learned context is advisory and has no permission, verification, or execution authority.

## P2-E4 Compound tasks

TaskBoard saves the admitted plan and child bindings in one transaction. On checkpoint resume or retry, the gateway reuses the saved plan and reads current TaskBoard dependencies and bound evidence. An incompatible replan blocks with an identity error and leaves the last admitted graph available for recovery. Equivalent read-only tasks within a compound plan share one durable child and its validated prerequisite result. Equivalence covers the request, evidence requirements, investigation scope, acceptance criteria, dependencies, and scheduling preference.

Only admitted read-only investigations with disjoint scopes can overlap. Work with unknown effects and overlapping work is serialized using P1 scheduling overlap rules. The executor adopts direct children published by TaskBoard during execution and refreshes the graph after the last worker settles. Dependents wait for durably verified prerequisites or record a blocker. The Supervisor retains cancellation and attempt ownership. Atomic child routes continue to disallow recursive compound routing.

## P2-E5 Supervisor recovery

Recovery reads the task inventory once and shares the latest-checkpoint inventory across tasks in the same pass. It reopens settled state from disk before reconciliation and uses a version-checked write when relinking a checkpoint. Healthy positive escrow lookups reuse the coverage check while the metadata and directories remain unchanged. They still load and validate matching payloads. Negative lookups freshly inspect index coverage. An empty index entry or inventory drift enters repair, including when the saved migration cursor has already reached the end.

This optimization targets file enumeration and repeated checkpoint decoding. Performance gains, including startup, recovery p95, throughput, and cancellation latency, remain unmeasured.

## Stabilization

- The dynamic-adoption fixture used unclassified work that had to overlap an investigation, which conflicted with the scheduling guard. It now uses disjoint read-only work and the normal TaskBoard investigation admission path. The executor accepts long evidence keys through their durable child IDs and checks for newly queued work after the last future completes. Existing coverage still exercises serialized overlapping and unknown effects.
- Capsule byte penalties moved shorter and older records ahead of equally relevant, newer records even when both fit. Capsule retrieval now applies the token budget after ranking and keeps timestamp and ID ordering. The receipt-backed learning ranker still applies its context-size penalty.
- The P2 workflow previously passed literal `+` arguments to pytest. The corrected command uses shell continuations and includes the dynamic-adoption regression.
- Integration regressions cover provider records without local capsule authority, query warnings lost in final ranking, changing verifier inputs, persisted requirements with newly bound evidence, and escrow index entries that are empty despite an existing result.
- All eight Python matrix jobs on `e338e683` reported the same three failures. The Mem0 and Supermemory fixtures omitted the written capsule ID and expected provider-generated text in the response. They now round-trip the link and check the local capsule ID and summary, including a Supermemory result whose link is carried by its source document. Separately, compound-plan admission refreshed a parent at the same row version and replaced the object held by its caller. Refresh now retains same-revision references and still discovers newer committed updates. [GitHub Actions run 51998838588](https://github.com/manaplatform/mana-agent/actions/runs/51998838588)

**Do not reintroduce** overlapping unknown effects, ranking capsule size ahead of recency for equivalent matches, replacing TaskBoard objects at the same persisted revision, or treating provider scope, a changed verifier, or an empty index entry as authoritative evidence.

## Offline validation

For the separate validation pass, run from a clean candidate checkout with repository development dependencies installed.

```bash
python scripts/benchmark_entry_routing_confidence.py --require-clean --output "$REPORT_DIR/p2-e0"
python scripts/benchmark_external_search.py --split calibration --require-clean --output "$REPORT_DIR/p2/calibration"
python scripts/benchmark_external_search.py --split held-out --require-clean --output "$REPORT_DIR/p2/held-out"
python -m pytest -q tests/test_search_decision.py tests/test_search_router.py \
  tests/gateway/test_turn_engine_search.py tests/test_ask_agent.py \
  tests/memory/test_scoped_capsules.py tests/test_global_learning_memory.py \
  tests/gateway/test_followup_and_memory_integration.py \
  tests/gateway/test_evidence_driven_orchestration.py tests/gateway/test_multi_task_orchestration.py \
  tests/execution_supervisor/test_escrow_index.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py \
  tests/gateway/test_chat_startup_recovery.py tests/execution_supervisor/test_startup_recovery_runtime.py \
  tests/execution_supervisor/test_result_escrow_recovery.py
```

The external search replay compares the actual routers with identical scripted provider responses from a frozen, judged fixture. It uses the accepted P1-E2 commit `58330fefb1597a50f2869966f13252544b71b059` and records the split, dataset digest, both source revisions, and per-case results. It reports NDCG@5, MRR, recall, duplicate and outdated result rates, local routing latency, and provider request counts. It reports missed numerical targets separately from rank and request-count regressions. The small corpus and scripted responses limit conclusions to offline contracts.

The runtime regression cases cover changed source and dependency bindings, receipt replay and withdrawal, equivalent and conflicting investigations, and index invalidation across writers. Matched workload qualification for memory applicability, deduplicated work, makespan, and Supervisor resource use and latency remains pending. Those measurements should pair against P1-E2 with matched inputs and report authorization violations, verification regressions, and lost outcomes independently of efficiency. The offline steps require no API credentials or SWE-bench.
